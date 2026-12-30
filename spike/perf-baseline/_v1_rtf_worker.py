# -*- coding: utf-8 -*-
"""RTF 测量子进程 worker：跑一个 preset 的 N 轮离线步进，输出末行 JSON。

由 v1_release_numbers.py 以 `python _v1_rtf_worker.py <preset> <repeats>
<sim_seconds> <warmup_seconds>` 调用。独立子进程 = 引擎状态与内存口径隔离
（沿用 D-04 基线方法）。同 seed（lulusim 默认 0），并额外落一条 trial 的
轨迹哈希（口径对齐 a6：证明这个场景本身是确定性可回归的）。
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


def trace_sha256(sim, n_steps: int) -> str:
    """白名单哈希（与 a6 同纪律）：头部元信息 → 每步 qpos/qvel/ctrl 小端字节。"""
    h = hashlib.sha256()
    eng = sim.engine_name
    h.update(f"{eng}|{sim.engine_version}|rtf|0|{n_steps}|platform".encode())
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


def main() -> int:
    preset = sys.argv[1]
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    sim_seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    warmup_s = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5

    from lulusim.live import preset_scene
    from lulusim.sim import Sim

    scene = preset_scene(preset)
    sim = Sim(scene, seed=0)
    dt = float(sim.physics_dt)
    n_warm = max(1, int(round(warmup_s / dt)))
    n_steps = max(1, int(round(sim_seconds / dt)))

    rss_before = rss_after = None
    try:
        import psutil
        p = psutil.Process()
        rss_before = p.memory_info().rss / 1024 / 1024
    except ImportError:
        pass

    try:
        sim.step(n_warm)                     # 预热（JIT/缓存/首帧编译）
    except Exception as e:                   # pragma: no cover
        print(json.dumps({"error": f"warmup failed: {e}"}))
        return 1

    walls, steps, peak = [], [], None
    for _ in range(repeats):
        t0 = time.perf_counter()
        sim.step(n_steps)
        walls.append(time.perf_counter() - t0)
        steps.append(n_steps)

    hash_one = trace_sha256(sim, 200)

    if rss_before is not None:
        import psutil
        rss_after = psutil.Process().memory_info().rss / 1024 / 1024
        try:                                # Windows 峰值工作集（ctypes 显式签名）
            import ctypes
            import ctypes.wintypes as wt
            class PMC(ctypes.Structure):
                _fields_ = [("cb", wt.DWORD),
                            ("PageFaultCount", wt.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            fn = k32.K32GetProcessMemoryInfo
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
            fn.restype = ctypes.c_int
            if fn(ctypes.c_void_p(k32.GetCurrentProcess()),
                  ctypes.byref(pmc), pmc.cb):
                peak = pmc.PeakWorkingSetSize / 1024 / 1024
        except Exception:
            peak = None

    out = {
        "preset": preset,
        "engine": sim.engine_name,
        "engine_version": sim.engine_version,
        "physics_dt": dt,
        "seed": sim.seed,
        "steps": steps,
        "wall_seconds": [float(w) for w in walls],
        "wall_seconds_median": statistics.median(walls),
        "peak_working_set_mb": round(peak, 1) if peak else None,
        "rss_after_mb": round(rss_after, 1) if rss_after else None,
        "hash_sha256": hash_one,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
