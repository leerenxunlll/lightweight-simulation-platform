# -*- coding: utf-8 -*-
"""RTF 测量子进程 worker：跑一个 preset 的 N 轮离线步进，输出末行 JSON。

由 v1_release_numbers.py 以
    python _v1_rtf_worker.py <preset> <repeats> <min_sim_seconds> <wall_target>
调用。独立子进程 = 引擎状态与内存口径隔离（沿用 D-04 基线方法）。

**方法学（v2，修正第一版的计时窗缺陷）**

第一版按「固定 10s 仿真窗」取 n_steps=sim_seconds/dt=2000 直接计步。实测发现
该做法在快场景下墙钟窗只有 13–19ms——正是我在 `spike/perf-baseline/REPORT.md`
§2.3 里已经判定为**不可靠**的量级（2s 仿真窗时 simplecore_line trials
0.0154/0.0253/0.0364s，轮间波动 2 倍，"OS 调度噪声淹没信号"）。后果可查：
本目录前三轮凭证 track RTF = 722 / 598 / 578×（波动 ±25%），不可对外。

修正两条：
1. **按墙钟目标定步数**：先用短探针粗估速率，再用一段 ~0.4s 墙钟的标定测量
   得到稳态速率（单靠 100 步短探针不行——实测 so101 首步含模型初始化开销，
   短探针比稳态高 33%，track 反而低 5%，两个方向都会偏），据此取 n_steps
   使**每轮墙钟 ≥ wall_target（默认 2s）**并留 1.25 安全系数；RTF 是比值、
   与步数无关，所以拉长窗口不改变定义，只降噪。
   `min_sim_seconds`（默认 10s）作为下限，保持与 D-04 基线「10s 仿真窗」可比。
   标定在 sim0 上做、做完即弃，**不计入正式轮样本**；正式轮每轮重建全新场景。
   是否真达标由 `wall_target_met` 字段如实记录，不静默通过。
2. **每轮重建全新场景**：步进中物体会沉降/静止，接触约束数 ncon 一变单步成本
   就变，轮间就不再同分布。重建场景 + 同 seed ⇒ 每轮物理工况相同（归因脚本
   同法，架构师已认可该做法）。重建与编译耗时在计时区外，不计入结果。

诚实声明：拉长墙钟会让单轮仿真时间远大于 10s（track 2s 墙钟 ≈ 1200s 仿真），
所以本表 RTF 代表**该场景在长时间连续步进下的稳态吞吐**，不是「跑 10 秒任务」
的单次耗时——后者请用 `sim_seconds_per_trial` 与 wall 换算。
"""
from __future__ import annotations

import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

MIN_STEPS = 500          # 每轮最少物理步（防探针估速过低导致窗口退化成几毫秒）


def make_sim(preset: str, hw=None, hw_path: str = "ctor"):
    """hw=None → 与原版逐位一致（向后兼容，v1 凭证复跑不受影响）。

    X4 透传（苏算子，随 HW-a 批启用）：hw 为 hw_errors dict；
    hw_path="ctor" → Sim(scene, seed, hw_errors=hw)；
    hw_path="set"  → 先建 OFF 再 set_hw_errors(**hw)（首设=recompile 路径，§8.2 补裁）。
    """
    from lulusim.live import preset_scene
    from lulusim.sim import Sim
    if hw is None:
        return Sim(preset_scene(preset), seed=0)
    if hw_path == "ctor":
        return Sim(preset_scene(preset), seed=0, hw_errors=hw)
    sim = Sim(preset_scene(preset), seed=0)
    sim.set_hw_errors(**hw)
    return sim


def trace_sha256(sim, n_steps: int) -> str:
    """白名单哈希（与 a6 同纪律）：头部元信息 → 每步 qpos/qvel/ctrl 小端字节。"""
    h = hashlib.sha256()
    h.update(f"{sim.engine_name}|{sim.engine_version}|v1rtf|0|{n_steps}|platform".encode())
    for _ in range(n_steps):
        sim.step(1)
        st = sim.read_state()
        for arr in (getattr(st, "qpos", None), getattr(st, "qvel", None),
                    getattr(st, "ctrl", None)):
            if arr is None:
                continue
            try:
                h.update(bytes(arr))
            except TypeError:
                import numpy as np
                h.update(np.asarray(arr, dtype="<f8").tobytes())
    return h.hexdigest()


def peak_working_set_mb() -> float | None:
    try:
        import ctypes
        import ctypes.wintypes as wt
        class PMC(ctypes.Structure):
            _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
        fn.restype = ctypes.c_int
        if fn(ctypes.c_void_p(k32.GetCurrentProcess()), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / 1024 / 1024
    except Exception:
        return None
    return None


def main() -> int:
    preset = sys.argv[1]
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    min_sim_s = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    wall_target = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
    # X4 hw 透传（苏算子）：argv[5]=hw_errors JSON（缺省 None=原版口径），
    # argv[6]="ctor"|"set"（注入路径，仅 hw 非空时有意义）。
    hw = json.loads(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] else None
    hw_path = sys.argv[6] if len(sys.argv) > 6 else "ctor"

    try:
        sim0 = make_sim(preset, hw, hw_path)
    except Exception as e:
        print(json.dumps({"error": f"preset {preset!r} 构建失败: "
                                   f"{type(e).__name__}: {e}"}))
        return 3                          # 3 = preset 未实现（调用方判 not_available）

    dt = float(sim0.physics_dt)
    min_steps = max(MIN_STEPS, int(round(min_sim_s / dt)))

    # ---- 估速：两段式。100 步短探针本身噪声极大（实测 so101 首步含模型
    # 初始化开销，短探针估速比稳态高 33%；track 反而低 5%——两个方向都会偏，
    # 所以不能只靠一次短探针，否则墙钟窗会退化回 §2.3 的噪声区）。
    # 先用短探针定一个"约 0.4s 墙钟"的标定量，再用标定测量定 n_steps，
    # 并留 1.25 倍安全系数。标定耗时不计入正式轮（在计时区外）。
    t0 = time.perf_counter()
    sim0.step(100)
    probe_rate = 100 / max(1e-9, time.perf_counter() - t0)
    n_calib = max(200, min(200000, int(round(0.4 * probe_rate))))
    t0 = time.perf_counter()
    sim0.step(n_calib)
    calib_seconds = max(1e-9, time.perf_counter() - t0)
    calib_rate = n_calib / calib_seconds
    n_steps = max(min_steps, int(round(wall_target * calib_rate * 1.25)))
    n_steps = min(n_steps, int(round(30.0 * calib_rate)))   # 单轮墙钟上限 ~30s

    del sim0

    rss0 = rss1 = None
    try:
        import psutil
        rss0 = psutil.Process().memory_info().rss / 1024 / 1024
    except ImportError:
        pass

    walls, steps = [], []
    for _ in range(repeats):
        sim = make_sim(preset, hw, hw_path)   # 每轮全新场景（工况同分布）
        sim.step(max(1, int(round(0.2 / dt))))    # 短预热，在计时区外
        t1 = time.perf_counter()
        sim.step(n_steps)
        walls.append(time.perf_counter() - t1)
        steps.append(n_steps)

    # 轨迹哈希用另一份全新场景（不影响上面的计时样本）
    hash_one = trace_sha256(make_sim(preset, hw, hw_path), 200)

    peak = peak_working_set_mb()
    try:
        import psutil
        rss1 = psutil.Process().memory_info().rss / 1024 / 1024
    except Exception:
        pass

    print(json.dumps({
        "preset": preset, "engine": sim.engine_name,
        "hw": hw, "hw_path": hw_path if hw is not None else None,
        "engine_version": sim.engine_version, "physics_dt": dt, "seed": 0,
        "steps": steps, "wall_seconds": [float(w) for w in walls],
        "wall_seconds_median": statistics.median(walls),
        "sim_seconds_per_trial": n_steps * dt,
        "wall_target_seconds": wall_target, "min_sim_seconds": min_sim_s,
        "probe_rate": round(probe_rate, 1),
        "calib_steps": n_calib, "calib_rate": round(calib_rate, 1),
        "calib_seconds": round(calib_seconds, 4),
        "wall_target_met": bool(min(walls) >= wall_target),
        "wall_target_miss_by": (None if min(walls) >= wall_target
                                else round(wall_target - min(walls), 3)),
        "peak_working_set_mb": round(peak, 1) if peak else None,
        "rss_after_mb": round(rss1, 1) if rss1 else None,
        "hash_sha256": hash_one,
        "method": "fresh_scene_per_trial + wall-targeted step count",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
