# -*- coding: utf-8 -*-
"""CPU 物理侧性能基线（PERF-BASE-001）——可重复基准脚本。

测什么（全部为 CPU 物理路径，不含渲染——渲染侧结论引用钱端方
spike/asset-convert 帧率基准：瓶颈是 draw call 不是面数，不重复造轮子）：
  mujoco_arm         showcase① 自建 4 关节臂 + 夹爪 + 桌面物块（XML 原样引用）
  mujoco_dual_arm    FR-23 场景：SO-101 + UR5e 双真实臂 attach 同世界（MjSpec 构建）
  mujoco_mobile_arm  showcase② 差速车 + 甲板臂 同一 MJCF（XML 原样引用）
  mujoco_quadrotor   showcase③ 四旋翼（XML 原样引用）+ 级联 PID 飞控每步在线
  simplecore_idle    SimpleCore 空世界纯步进（world.step 内核开销下界）
  simplecore_line    SimpleCore 循迹（1 车 + 5 路灰度 + P 控制，物理 200Hz/控制 100Hz）

方法（可复现口径）：
  - 每场景 warmup_steps 步预热（不计时）→ repeats 轮计时，每轮 sim_seconds 仿真秒；
  - 计时用 time.perf_counter 只包住物理循环（ctrl 回调计入——这是用户真实负载）；
  - steps/s = 总物理步数 / 总墙钟秒；实时倍率 = 仿真秒 / 墙钟秒；
  - 内存：每场景独立子进程运行（本脚本 --scenario <name> --json-out <path>），
    psutil 采样 RSS 峰值 + Windows PeakWorkingSetSize（进程生命周期峰值，口径更硬）；
  - 机器/版本信息随结果 JSON 落盘。

运行（一条命令跑全部场景，产物写入 results/，带 UTC 时间戳不覆盖历史）：
    python spike/perf-baseline/bench_physics.py
可选：
    --repeats 3 --sim-seconds 2.0 --warmup 0.5 --scenarios mujoco_arm,simplecore_line
凭证纪律：results/*.json 为不可覆盖凭证（时间戳命名）；本脚本重跑只新增不清空。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
REPO = HERE.parent.parent
RESULTS = HERE / "results"

# 引用上游场景定义（XML 原样 import，不复制——单一真源，上游改模型基线自动跟随）
sys.path.insert(0, str(REPO / "spike" / "showcase"))
sys.path.insert(0, str(REPO / "spike" / "simplecore"))
sys.path.insert(0, str(REPO / "assets"))

SCENARIOS = ["mujoco_arm", "mujoco_dual_arm", "mujoco_mobile_arm",
             "mujoco_quadrotor", "simplecore_idle", "simplecore_line"]


# ---------------- 环境信息 ----------------

def env_info() -> dict:
    import mujoco
    info = {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "mujoco": mujoco.__version__,
        "numpy": np.__version__,
        "cpu": platform.processor(),
        "logical_cores": os.cpu_count(),
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        import psutil
        info["psutil"] = psutil.__version__
        info["ram_total_gb"] = round(psutil.virtual_memory().total / 1e9, 1)
    except ImportError:
        info["psutil"] = None
    return info


def background_load(sample_seconds: float = 1.0) -> dict:
    """后台负载快照（R-01 整改：D-04 执行条件证据必须落凭证，不能只有文字声明）。

    采 system-wide CPU 占用（psutil.cpu_percent(interval=…)）+ 1/5/15 分钟
    负载均值 + 采样时间戳。基线采集要求后台负载 <10%（空闲条件）；
    门禁执行侧同样须在凭证/执行记录写明此状态，缺证据则该批 D-04 记
    「待验证（执行条件证据缺失）」。"""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        import psutil
        pct = psutil.cpu_percent(interval=sample_seconds)
        la = psutil.getloadavg()
        return {"cpu_percent": round(float(pct), 2),
                "loadavg_1_5_15": [round(float(x), 2) for x in la],
                "logical_cores": os.cpu_count(),
                "sampled_at_utc": ts,
                "sample_seconds": sample_seconds,
                "hint": "基线/门禁采集要求 cpu_percent < 10（空闲条件）；"
                        "超出时超阈结果须复跑再裁决（QA-M1-LIB-001 v1.4 D-04）"}
    except ImportError:
        return {"cpu_percent": None, "sampled_at_utc": ts,
                "hint": "psutil 不可用，无法采集后台负载（R-01 证据缺失）"}


def peak_working_set_mb() -> float | None:
    """Windows 进程生命周期峰值工作集（GetProcessMemoryInfo.PeakWorkingSetSize）。"""
    if sys.platform != "win32":
        return None

    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    fn = k32.K32GetProcessMemoryInfo
    fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    fn.restype = ctypes.c_int
    handle = k32.GetCurrentProcess()
    ok = fn(ctypes.c_void_p(handle), ctypes.byref(pmc), pmc.cb)
    return round(pmc.PeakWorkingSetSize / 1e6, 2) if ok else None


# ---------------- 场景构建 ----------------

def build_mujoco_xml(which: str):
    import mujoco
    if which == "mujoco_arm":
        from arm_demo import XML, HOME_Q
        model = mujoco.MjModel.from_xml_string(XML)
        data = mujoco.MjData(model)
        adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]
               for n in ["j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist"]]
        for a, v in zip(adr, HOME_Q):
            data.qpos[a] = v
        data.ctrl[:] = np.concatenate([HOME_Q, [0.0]])
        mujoco.mj_forward(model, data)
        return model, data, None  # ctrl 恒定（保持 HOME）
    if which == "mujoco_mobile_arm":
        from mobile_arm_demo import XML, HOME_Q
        model = mujoco.MjModel.from_xml_string(XML)
        data = mujoco.MjData(model)
        adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]
               for n in ["j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist"]]
        for a, v in zip(adr, HOME_Q):
            data.qpos[a] = v
        mujoco.mj_forward(model, data)
        # 轮速伺服 0 + 臂 HOME 保持（车驻/arm 收拢），ctrl 布局按执行器名寻址
        for i in range(model.nu):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i)
            data.ctrl[i] = 0.0
            if name in ("a0", "a1", "a2", "a3"):
                data.ctrl[i] = HOME_Q[int(name[1])]
        mujoco.mj_forward(model, data)
        return model, data, None
    if which == "mujoco_quadrotor":
        from quadrotor_demo import XML, FlightController, TAKEOFF_Z
        model = mujoco.MjModel.from_xml_string(XML)
        data = mujoco.MjData(model)
        mujoco.mj_forward(model, data)
        fc = FlightController(model, data)
        target = np.array([0.0, 0.0, TAKEOFF_Z])

        def ctrl_fn(_t, d):
            fc.step(target)
        return model, data, ctrl_fn  # 飞控每物理步在线（用户真实负载口径）
    raise ValueError(which)


def build_dual_arm():
    """FR-23 双真实臂场景：import 艾皮安 build_scene（单一真源）。"""
    import mujoco
    from scene_builder_demo import build_scene
    model = build_scene()
    data = mujoco.MjData(model)
    # HOME 位形（与 scene_builder_demo 口径一致）
    so_joints = ["so/shoulder_pan", "so/shoulder_lift", "so/elbow_flex",
                 "so/wrist_flex", "so/wrist_roll", "so/gripper"]
    ur_joints = ["ur/shoulder_pan_joint", "ur/shoulder_lift_joint", "ur/elbow_joint",
                 "ur/wrist_1_joint", "ur/wrist_2_joint", "ur/wrist_3_joint"]
    ur_home = np.array([-1.5708, -1.5708, 1.5708, -1.5708, -1.5708, 0.0])
    for n, v in zip(so_joints, np.zeros(6)):
        data.qpos[model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]] = v
    for n, v in zip(ur_joints, ur_home):
        data.qpos[model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]] = v
    # position 执行器 ctrl=对应关节角（nq=19 含 probe_cube freejoint 7 维，nu=12，
    # 不可整数组广播——按执行器→关节寻址逐个赋值）
    for i in range(model.nu):
        jid = model.actuator_trnid[i, 0]
        data.ctrl[i] = data.qpos[model.jnt_qposadr[jid]]
    mujoco.mj_forward(model, data)
    return model, data, None


# ---------------- 单场景计时 ----------------

def bench_mujoco(which: str, repeats: int, sim_seconds: float, warmup_steps: int) -> dict:
    import mujoco
    if which == "mujoco_dual_arm":
        model, data, ctrl_fn = build_dual_arm()
    else:
        model, data, ctrl_fn = build_mujoco_xml(which)
    dt = float(model.opt.timestep)
    n_steps = max(1, int(round(sim_seconds / dt)))

    def loop(n):
        if ctrl_fn is None:
            for _ in range(n):
                mujoco.mj_step(model, data)
        else:
            t = 0.0
            for _ in range(n):
                ctrl_fn(t, data)
                mujoco.mj_step(model, data)
                t += dt

    loop(warmup_steps)
    trials = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        loop(n_steps)
        wall = time.perf_counter() - t0
        trials.append(wall)
    walls = np.asarray(trials)
    steps_total = n_steps * repeats
    wall_total = float(walls.sum())
    median_wall = float(np.median(walls))
    return {
        "scenario": which, "engine": "mujoco", "timestep_s": dt,
        "nq": int(model.nq), "nv": int(model.nv), "nu": int(model.nu),
        "nbody": int(model.nbody), "ngeom": int(model.ngeom),
        "ctrl_load": "flight_controller_per_step" if ctrl_fn else "constant_hold",
        "warmup_steps": warmup_steps, "repeats": repeats,
        "steps_per_repeat": n_steps, "sim_seconds_per_repeat": n_steps * dt,
        # 全精度落盘（v1.3 修正：round 6 位对 0.0002s 量级空转场景产生 ~0.2%
        # 量化误差，违反「凭证可独立重算核对」纪律）
        "wall_seconds_trials": [float(w) for w in walls],
        "steps_per_s": round(steps_total / wall_total, 1),
        "steps_per_s_best": round(n_steps / float(walls.min()), 1),
        "steps_per_s_median": round(n_steps / median_wall, 1),
        "us_per_step": round(wall_total / steps_total * 1e6, 3),
        "us_per_step_median": round(median_wall / n_steps * 1e6, 3),
        "realtime_factor": round(n_steps * dt * repeats / wall_total, 1),
        "realtime_factor_median": round(n_steps * dt / median_wall, 1),
    }


def bench_simplecore(which: str, repeats: int, sim_seconds: float, warmup_steps: int) -> dict:
    from simplecore import (DiffDriveCar, CarParams, World, WorldConfig,
                            GraySensorArray, rounded_rect_track)
    track = rounded_rect_track()
    world = World(track, WorldConfig(dt=0.005))
    dt = world.cfg.dt
    n_steps = max(1, int(round(sim_seconds / dt)))
    sensors = car = None
    weights = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    if which == "simplecore_line":
        car = world.add_car(DiffDriveCar(CarParams(), x=-track.half_straight,
                                         y=-track.radius, theta=0.0))
        sensors = GraySensorArray(track, n=5, noise_std=0.0, seed=42)

    def loop(n):
        if sensors is None:
            world.step(n)  # 纯内核步进（空世界）
        else:
            per_ctrl = 2  # 控制 100Hz / 物理 200Hz（与 demo_line_follow 同口径）
            for _ in range(n // per_ctrl):
                vals = sensors.read(car.sensor_positions(5))
                darkness = 1.0 - vals
                total = float(darkness.sum())
                e = float(weights @ darkness) / total if total > 1e-6 else 0.0
                car.set_wheel_speeds(14.0 - 60.0 * e, 14.0 + 60.0 * e)
                world.step(per_ctrl)

    loop(warmup_steps)
    trials = []
    steps_done = 0
    for _ in range(repeats):
        t0 = time.perf_counter()
        loop(n_steps)
        trials.append(time.perf_counter() - t0)
        steps_done += (n_steps // 2) * 2 if sensors is not None else n_steps
    walls = np.asarray(trials)
    wall_total = float(walls.sum())
    median_wall = float(np.median(walls))
    steps_per_rep = (n_steps // 2) * 2 if sensors is not None else n_steps
    return {
        "scenario": which, "engine": "simplecore", "timestep_s": dt,
        "ctrl_load": "p_line_follow_100hz" if sensors is not None else "none_empty_world",
        "warmup_steps": warmup_steps, "repeats": repeats,
        "steps_per_repeat": (n_steps // 2) * 2 if sensors is not None else n_steps,
        "sim_seconds_per_repeat": ((n_steps // 2) * 2 if sensors is not None else n_steps) * dt,
        "wall_seconds_trials": [float(w) for w in walls],  # 全精度（v1.3）
        "steps_per_s": round(steps_done / wall_total, 1),
        "steps_per_s_best": round(steps_per_rep / float(walls.min()), 1),
        "steps_per_s_median": round(steps_per_rep / median_wall, 1),
        "us_per_step": round(wall_total / steps_done * 1e6, 3),
        "us_per_step_median": round(median_wall / steps_per_rep * 1e6, 3),
        "realtime_factor": round(steps_done * dt / wall_total, 1),
        "realtime_factor_median": round(steps_per_rep * dt / median_wall, 1),
    }


def run_one(which: str, repeats: int, sim_seconds: float, warmup_steps: int) -> dict:
    if which.startswith("mujoco"):
        r = bench_mujoco(which, repeats, sim_seconds, warmup_steps)
    else:
        r = bench_simplecore(which, repeats, sim_seconds, warmup_steps)
    try:
        import psutil
        r["rss_current_mb"] = round(psutil.Process().memory_info().rss / 1e6, 2)
    except ImportError:
        pass
    r["peak_working_set_mb"] = peak_working_set_mb()
    r["env"] = env_info()
    return r


# ---------------- 编排（每场景独立子进程 → 内存口径互不污染） ----------------

def main() -> int:
    ap = argparse.ArgumentParser(description="CPU 物理侧性能基线")
    ap.add_argument("--repeats", type=int, default=5,
                    help="计时轮数（QA-M1-LIB-001 v1.1 D-04 定稿口径 repeats>=5）")
    ap.add_argument("--criteria", type=str, default="QA-M1-LIB-001 v1.4",
                    help="判据版本号（写入凭证 params 便于追溯）")
    ap.add_argument("--sim-seconds", type=float, default=10.0,
                    help="每轮计时窗仿真秒（默认 10s：2s 窗实测调度抖动可达 2x，"
                         "10s 窗轮间波动 <10%%，见报告 §方法）")
    ap.add_argument("--warmup", type=float, default=0.5, help="预热仿真秒")
    ap.add_argument("--scenarios", type=str, default=",".join(SCENARIOS))
    ap.add_argument("--scenario", type=str, help="内部参数：单场景子进程模式")
    ap.add_argument("--json-out", type=str, help="内部参数：单场景结果落盘路径")
    args = ap.parse_args()

    if args.scenario:  # 子进程模式
        warm = int(round(args.warmup / 0.002))
        r = run_one(args.scenario, args.repeats, args.sim_seconds, warm)
        Path(args.json_out).write_text(json.dumps(r, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print(f"[{args.scenario}] {r['steps_per_s']} steps/s, "
              f"{r['realtime_factor']}x realtime, peakWS {r['peak_working_set_mb']} MB")
        return 0

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = RESULTS / f"perf_baseline_{stamp}.json"
    names = [s.strip() for s in args.scenarios.split(",") if s.strip()]
    for n in names:
        if n not in SCENARIOS:
            print(f"未知场景 {n}，可选：{SCENARIOS}", file=sys.stderr)
            return 2
    # R-01 整改：执行前后各采一次后台负载状态（D-04 执行条件证据，落凭证）
    load_before = background_load(1.0)
    print(f"[load-before] cpu_percent={load_before['cpu_percent']} "
          f"sampled_at={load_before['sampled_at_utc']}")
    results = []
    for n in names:
        tmp = RESULTS / f"_tmp_{n}.json"
        cmd = [sys.executable, str(Path(__file__).resolve()), "--scenario", n,
               "--json-out", str(tmp), "--repeats", str(args.repeats),
               "--sim-seconds", str(args.sim_seconds), "--warmup", str(args.warmup)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(proc.stdout)
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr)
            print(f"[FAIL] 场景 {n} 子进程失败", file=sys.stderr)
            return 1
        results.append(json.loads(tmp.read_text(encoding="utf-8")))
        tmp.unlink()
    load_after = background_load(1.0)
    print(f"[load-after] cpu_percent={load_after['cpu_percent']} "
          f"sampled_at={load_after['sampled_at_utc']}")
    env = env_info()
    env["background_load"] = {"before": load_before, "after": load_after,
                              "idle_condition_met": bool(
                                  (load_before["cpu_percent"] or 0) < 10.0
                                  and (load_after["cpu_percent"] or 0) < 10.0)}
    payload = {
        "benchmark": "PERF-BASE-001",
        "serialization": "full_float64_str",   # v1.3+ trials 全精度标记（legacy 判定用，替代启发式）
        "params": {"repeats": args.repeats, "sim_seconds": args.sim_seconds,
                   "warmup_seconds": args.warmup, "criteria": args.criteria},
        "env": env,
        "rendering_note": "本基线仅 CPU 物理侧；渲染帧率结论引用 spike/asset-convert "
                          "（FE-VIEWPORT-001：四臂 21–24 draw call 满帧 59.8FPS，"
                          "2 万刚体 13801 call 8.7FPS，瓶颈 draw call 非面数）",
        "results": results,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[凭证] {out_path}")
    print(f"{'场景':<20}{'steps/s':>12}{'µs/step':>10}{'实时倍率':>10}{'峰值内存MB':>12}")
    for r in results:
        print(f"{r['scenario']:<20}{r['steps_per_s']:>12}{r['us_per_step']:>10}"
              f"{r['realtime_factor']:>10}{str(r['peak_working_set_mb']):>12}")
    return 0


if __name__ == "__main__":
    sys.exit(main())