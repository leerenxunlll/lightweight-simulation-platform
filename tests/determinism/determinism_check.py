# -*- coding: utf-8 -*-
"""确定性回归自动化（DET-REG-001，WBS a6 / QA-M1-LIB-001 v1.1 D-01/D-02）。

一条命令跑全部（先自校准，后正向回归；自校准不过=框架不合格，正向作废）：
    python tests/determinism/determinism_check.py

口径（设计草案已发架构师，白名单哈希）：
  - 哈希对象=仿真内容白名单：每步 (qpos, qvel, ctrl, sensors) float64 小端
    tobytes 连续 SHA-256；头部先哈希 (engine, engine_version, scenario_id,
    seed, n_steps, layout)——墙钟/路径/主机名等一律不进哈希（白名单制天然免疫）。
  - 不做 round/format（十进制格式化掩盖低位差异，违背逐位一致）。
  - 防假 PASS 三断言（比对前强制）：轨迹非空、两次 n_steps 相等且等于预期、
    layout 一致。任一不满足=FAIL（不是跳过）——M0 空哈希教训入规。

自校准负向用例（已知答案，必须全部检出；任一漏检=框架不合格退出码 2）：
  N1 命令扰动：第二次运行固定步注入 ctrl +0.01 → 必须判不一致；
  N2 非确定源：seed=time.time_ns() 噪声双跑 → 必须判不一致；
  N3 空轨迹：空序列对空序列 → 必须 FAIL（不得空对空给 PASS）。

黄金集（与严过关 D-01 v1.1 对齐）：
  SimpleCore：循迹 seed42 无噪声 / seed7 σ=0.05；
  MuJoCo：M0 抓方块 seed0..9（10 种子）+ 单臂/双臂/车臂/四旋翼四路径；
  D-02 阶段一：mj_getState/mj_setState 续跑 vs 不间断逐位一致（引擎层）；
  D-02 阶段二：平台快照 API（艾皮安 a3 交付后补，当前如实标待验证）。

产物纪律：results/ 时间戳凭证只增不覆盖；out/ 机器可重建产物可覆盖。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import struct
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
REPO = HERE.parent.parent
RESULTS = HERE / "results"
OUT = HERE / "out"

sys.path.insert(0, str(REPO / "spike" / "showcase"))
sys.path.insert(0, str(REPO / "spike" / "simplecore"))
sys.path.insert(0, str(REPO / "spike" / "mujoco_grasp"))
sys.path.insert(0, str(REPO / "assets"))


# ================= 哈希规范化（canonicalization） =================

def hash_trace(engine: str, engine_version: str, scenario_id: str, seed: int,
               layout: list[str], steps: list[np.ndarray]) -> dict:
    """白名单哈希。steps: 每步一个 float64 向量（qpos+qvel+ctrl+sensors 拼序，
    顺序=layout 声明）。返回 {sha256, n_steps, layout}；空轨迹 sha256=None。"""
    n = len(steps)
    if n == 0:
        return {"sha256": None, "n_steps": 0, "layout": layout}
    h = hashlib.sha256()
    header = json.dumps({"engine": engine, "engine_version": engine_version,
                         "scenario": scenario_id, "seed": seed,
                         "n_steps": n, "layout": layout},
                        sort_keys=True, ensure_ascii=True)
    h.update(header.encode("ascii"))
    width = len(layout)
    for s in steps:
        a = np.asarray(s, dtype="<f8")  # 小端 float64，逐位
        if a.shape != (width,):
            raise ValueError(f"步向量宽度 {a.shape} != layout {width}")
        h.update(a.tobytes())
    return {"sha256": h.hexdigest(), "n_steps": n, "layout": layout}


def compare_traces(a: dict, b: dict, expected_steps: int) -> tuple[bool, str]:
    """防假 PASS 三断言 + 哈希比对。返回 (一致?, 原因)。"""
    if a["n_steps"] == 0 or b["n_steps"] == 0:
        return False, "空轨迹（不得空对空比对）"
    if a["n_steps"] != b["n_steps"]:
        return False, f"步数不等 {a['n_steps']} vs {b['n_steps']}"
    if a["n_steps"] != expected_steps:
        return False, f"步数 {a['n_steps']} != 命令序列预期 {expected_steps}"
    if a["layout"] != b["layout"]:
        return False, "layout 不一致"
    if a["sha256"] != b["sha256"]:
        return False, "哈希不一致"
    return True, "逐位一致"


# ================= 被测场景（双引擎） =================

def run_simplecore_line(seed: int, noise: float, perturb_step: int | None = None,
                        record: bool = True) -> dict:
    """SimpleCore 循迹：与 demo_line_follow 同参数，固定 30 仿真秒（不提前完赛退出，
    保证步数确定）。layout: x,y,theta,wl,wr,g0..g4,ctrl_wl,ctrl_wr。"""
    from simplecore import (DiffDriveCar, CarParams, World, WorldConfig,
                            GraySensorArray, rounded_rect_track)
    track = rounded_rect_track()
    world = World(track, WorldConfig(dt=0.005))
    car = world.add_car(DiffDriveCar(CarParams(), x=-track.half_straight,
                                     y=-track.radius, theta=0.0))
    sensors = GraySensorArray(track, n=5, noise_std=noise, seed=seed)
    weights = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    n_ctrl = int(round(30.0 / 0.01))
    layout = ["x", "y", "theta", "wl", "wr", "g0", "g1", "g2", "g3", "g4",
              "ctrl_wl", "ctrl_wr"]
    steps = []
    for i in range(n_ctrl):
        vals = sensors.read(car.sensor_positions(5))
        darkness = 1.0 - vals
        total = float(darkness.sum())
        e = float(weights @ darkness) / total if total > 1e-6 else 0.0
        cw, cv = 14.0 - 60.0 * e, 14.0 + 60.0 * e
        if perturb_step is not None and i == perturb_step:
            cw += 0.01  # N1：注入命令扰动
        car.set_wheel_speeds(cw, cv)
        world.step(2)
        if record:
            steps.append(np.array([car.x, car.y, car.theta, car.wl, car.wr,
                                   *vals, cw, cv], dtype=np.float64))
    return hash_trace("simplecore", "m0-spike", f"line_seed{seed}_noise{noise}",
                      seed, layout, steps)


def _mujoco_trace(scenario_id: str, seed: int, model, data, layout: list[str],
                  n_steps: int, ctrl_fn, perturb_step: int | None = None,
                  record: bool = True, events: list | None = None) -> dict:
    """events（架构师批复：入白名单）：当前 spike 无平台事件通道，传 []；
    a3 落地后 events 序列 (seq, sim_time, kind, 物理量 payload) 追加进哈希，
    墙钟剔除。接口预留，接入时只改采集端不改哈希器。"""
    import mujoco
    steps = []
    for i in range(n_steps):
        ctrl_fn(i, data)
        if perturb_step is not None and i == perturb_step and model.nu > 0:
            data.ctrl[0] += 0.01  # N1
        mujoco.mj_step(model, data)
        if record:
            steps.append(np.concatenate([data.qpos, data.qvel, data.ctrl]))
    tr = hash_trace("mujoco", mujoco.__version__, scenario_id, seed, layout, steps)
    if events:
        h = hashlib.sha256(tr["sha256"].encode("ascii"))
        for ev in events:  # 白名单字段，sort_keys 保证序稳定
            h.update(json.dumps({k: ev[k] for k in ("seq", "sim_time", "kind", "payload")
                                 if k in ev}, sort_keys=True).encode("ascii"))
        tr["sha256"] = h.hexdigest()
        tr["n_events"] = len(events)
    return tr


def _mj_layout(model) -> list[str]:
    import mujoco
    names = []
    for j in range(model.njnt):
        n = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j) or f"joint{j}"
        names.append(f"qpos:{n}")
    # qpos 宽度与 njnt 不等（free=7/ball=4），layout 用扁平索引声明
    layout = [f"qpos[{i}]" for i in range(model.nq)]
    layout += [f"qvel[{i}]" for i in range(model.nv)]
    layout += [f"ctrl[{i}]" for i in range(model.nu)]
    return layout


def run_mujoco_grasp(seed: int, perturb_step: int | None = None,
                     record: bool = True) -> dict:
    """M0 抓方块：初始扰动逻辑与 grasp_demo.run_trial 完全同口径（同一 rng 调用序）。"""
    import mujoco
    from grasp_demo import XML, TABLE_TOP, CUBE_HALF, PALM_OPEN_Z, GRASP_PALM_Z, \
        LIFT_PALM_Z, CLOSE_CTRL, OPEN_CTRL
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    rng = np.random.default_rng(seed)
    cube_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_qadr = model.jnt_qposadr[model.body_jntadr[cube_body]]
    data.qpos[cube_qadr:cube_qadr + 3] = [
        rng.uniform(-0.003, 0.003), rng.uniform(-0.003, 0.003),
        TABLE_TOP + CUBE_HALF + 0.001]
    yaw = rng.uniform(-0.087, 0.087)
    data.qpos[cube_qadr + 3:cube_qadr + 7] = [np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]
    mujoco.mj_forward(model, data)
    lift_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "lift_act")
    grip_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "grip_act")
    # 阶段表（与 run_trial 相同）：0.5 稳定 / 1.5 下降 / 1.0 闭合 / 1.5 提升 / 5.0 保持
    dt = float(model.opt.timestep)
    phases = [(0.5, PALM_OPEN_Z, OPEN_CTRL), (1.5, GRASP_PALM_Z, OPEN_CTRL),
              (1.0, GRASP_PALM_Z, CLOSE_CTRL), (1.5, LIFT_PALM_Z, CLOSE_CTRL),
              (5.0, LIFT_PALM_Z, CLOSE_CTRL)]
    sched = []
    for sec, pz, g in phases:
        sched += [(pz, g)] * int(round(sec / dt))
    n = len(sched)

    def ctrl_fn(i, d):
        pz, g = sched[i]
        d.ctrl[lift_id] = pz - PALM_OPEN_Z
        d.ctrl[grip_id] = g
    return _mujoco_trace(f"grasp_seed{seed}", seed, model, data,
                         _mj_layout(model), n, ctrl_fn, perturb_step, record)


def run_mujoco_showcase(which: str, seed: int = 42, seconds: float = 6.0,
                        perturb_step: int | None = None,
                        record: bool = True) -> dict:
    """showcase 单臂/车臂/四旋翼 + 双臂：固定仿真秒，ctrl 口径与 perf-baseline 一致。"""
    import mujoco
    sys.path.insert(0, str(REPO / "spike" / "perf-baseline"))
    from bench_physics import build_mujoco_xml, build_dual_arm
    if which == "dual_arm":
        model, data, ctrl_fn0 = build_dual_arm()
    else:
        model, data, ctrl_fn0 = build_mujoco_xml(f"mujoco_{which}")
    n = int(round(seconds / float(model.opt.timestep)))

    def ctrl_fn(i, d):
        if ctrl_fn0 is not None:
            ctrl_fn0(i * float(model.opt.timestep), d)
    return _mujoco_trace(f"showcase_{which}", seed, model, data,
                         _mj_layout(model), n, ctrl_fn, perturb_step, record)


# ================= D-02 阶段一：状态保存/续跑 =================

def check_state_resume() -> dict:
    """mj_getState → 新 MjData setState → 续跑 vs 不间断逐位一致。

    规格实测（本框架踩坑记录，平台快照 API 设计直接输入）：
      - mjSTATE_FULLPHYSICS（time+qpos+qvel+act）**不含求解器 warmstart**
        （qacc_warmstart/efc 状态），续跑首步约束求解初始化不同 → 逐位分叉
        （实测 500+500 步后 qpos maxdiff 6.9e-11——数值上微小但哈希必炸）；
      - mjSTATE_INTEGRATION（含 warmstart/efc 等积分器全量）**逐位一致**。
    结论：平台 save/load 快照必须用 INTEGRATION 规格（或显式补 warmstart），
    FULLPHYSICS 不够——已抄送架构师与艾皮安。
    负向两条：①不 setState 直接续跑必须不一致；②FULLPHYSICS 规格续跑
    必须检出不一致（证明「逐位」判据有区分力，容差比对会放过 6.9e-11）。"""
    import mujoco
    from grasp_demo import XML
    model = mujoco.MjModel.from_xml_string(XML)
    d_cont = mujoco.MjData(model)
    mujoco.mj_forward(model, d_cont)
    for _ in range(500):
        mujoco.mj_step(model, d_cont)

    def resume_with(spec):
        n = mujoco.mj_stateSize(model, spec)
        state = np.zeros(n)
        mujoco.mj_getState(model, d_cont, state, spec)
        d = mujoco.MjData(model)
        mujoco.mj_setState(model, d, state, spec)
        return d

    d_res = resume_with(mujoco.mjtState.mjSTATE_INTEGRATION)
    d_fp = resume_with(mujoco.mjtState.mjSTATE_FULLPHYSICS)
    d_bad = mujoco.MjData(model)  # 负向①：未恢复状态
    for _ in range(500):
        mujoco.mj_step(model, d_cont)
        mujoco.mj_step(model, d_res)
        mujoco.mj_step(model, d_fp)
        mujoco.mj_step(model, d_bad)
    pos_ok = (np.array_equal(d_cont.qpos, d_res.qpos)
              and np.array_equal(d_cont.qvel, d_res.qvel)
              and d_cont.time == d_res.time)
    neg1 = not np.array_equal(d_cont.qpos, d_bad.qpos)
    fp_diff = float(np.max(np.abs(d_cont.qpos - d_fp.qpos)))
    neg2 = not np.array_equal(d_cont.qpos, d_fp.qpos)
    return {"case": "D-02_phase1_state_resume", "engine": "mujoco",
            "spec": "mjSTATE_INTEGRATION",
            "resume_bitwise_equal": bool(pos_ok),
            "negative_no_restore_detected": bool(neg1),
            "negative_fullphysics_detected": bool(neg2),
            "fullphysics_maxdiff": fp_diff,
            "pass": bool(pos_ok and neg1 and neg2),
            "finding": "FULLPHYSICS 不含 warmstart，续跑逐位分叉（maxdiff "
                       f"{fp_diff:.2e}）；平台快照须用 INTEGRATION 规格",
            "note": "阶段二（平台快照 API save/load）待艾皮安 a3 交付后补，当前待验证"}


# ================= 自校准（负向，已知答案） =================

def self_check() -> list[dict]:
    results = []
    # N1 命令扰动（SimpleCore 与 MuJoCo 各一条）
    a = run_simplecore_line(42, 0.0)
    b = run_simplecore_line(42, 0.0, perturb_step=100)
    ok, why = compare_traces(a, b, 3000)
    results.append({"case": "N1_perturb_simplecore", "must": "FAIL",
                    "detected": not ok, "reason": why, "pass": not ok})
    a = run_mujoco_grasp(0)
    b = run_mujoco_grasp(0, perturb_step=1000)
    ok, why = compare_traces(a, b, a["n_steps"])
    results.append({"case": "N1_perturb_mujoco", "must": "FAIL",
                    "detected": not ok, "reason": why, "pass": not ok})
    # N2 非确定源：time.time_ns() 做种子
    s1, s2 = time.time_ns() % 2**31, (time.time_ns() + 1) % 2**31
    a = run_simplecore_line(s1, 0.05)
    b = run_simplecore_line(s2, 0.05)
    ok, why = compare_traces(a, b, 3000)
    # 归因核查（严过关建议采纳）：scenario_id 含 seed 会改头部哈希——固定
    # scenario_id 到同一值再比内容哈希，确认检出是来自轨迹内容而非「头不同
    # 就假 FAIL」。内容哈希不同 → 非确定源确被内容层检出。
    def _content_hash(seed: int) -> str:
        from simplecore import (DiffDriveCar, CarParams, World, WorldConfig,
                                GraySensorArray, rounded_rect_track)
        track = rounded_rect_track()
        world = World(track, WorldConfig(dt=0.005))
        car = world.add_car(DiffDriveCar(CarParams(), x=-track.half_straight,
                                         y=-track.radius, theta=0.0))
        sensors = GraySensorArray(track, n=5, noise_std=0.05, seed=seed)
        weights = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
        h = hashlib.sha256()
        for _ in range(300):
            vals = sensors.read(car.sensor_positions(5))
            d = 1.0 - vals
            t = float(d.sum())
            e = float(weights @ d) / t if t > 1e-6 else 0.0
            car.set_wheel_speeds(14.0 - 60.0 * e, 14.0 + 60.0 * e)
            world.step(2)
            h.update(np.asarray([car.x, car.y, car.theta, car.wl, car.wr],
                                dtype="<f8").tobytes())
        return h.hexdigest()[:16]
    c1, c2 = _content_hash(s1), _content_hash(s2)
    results.append({"case": "N2_nondeterministic_seed", "must": "FAIL",
                    "detected": not ok, "reason": why, "pass": not ok,
                    "attribution": {"content_hash_s1": c1, "content_hash_s2": c2,
                                    "content_differs": c1 != c2,
                                    "note": "固定头部后内容哈希仍不同 → 检出"
                                            "来自轨迹内容，非头哈希假 FAIL"}})
    # N3 空轨迹防护：record=False 双跑 → 空对空必须 FAIL
    a = run_simplecore_line(42, 0.0, record=False)
    b = run_simplecore_line(42, 0.0, record=False)
    ok, why = compare_traces(a, b, 3000)
    results.append({"case": "N3_empty_trace", "must": "FAIL",
                    "detected": not ok, "reason": why, "pass": not ok})
    a = run_mujoco_grasp(0, record=False)
    b = run_mujoco_grasp(0, record=False)
    ok, why = compare_traces(a, b, 4750)
    results.append({"case": "N3_empty_trace_mujoco", "must": "FAIL",
                    "detected": not ok, "reason": why, "pass": not ok})
    return results


# ================= 正向回归编排 =================

def cross_process_hash(scenario: str, seed: int, noise: float = 0.0) -> dict:
    """子进程重算哈希（D-02 跨进程口径）。"""
    cmd = [sys.executable, str(Path(__file__).resolve()), "--single", scenario,
           "--seed", str(seed), "--noise", str(noise)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"子进程失败: {p.stderr[-500:]}")
    return json.loads(p.stdout.strip().splitlines()[-1])


def run_single(scenario: str, seed: int, noise: float) -> dict:
    if scenario == "simplecore_line":
        return run_simplecore_line(seed, noise)
    if scenario == "grasp":
        return run_mujoco_grasp(seed)
    if scenario in ("arm", "dual_arm", "mobile_arm", "quadrotor"):
        return run_mujoco_showcase(scenario, seed)
    raise ValueError(scenario)


def golden_suite(cross_process: bool = True) -> list[dict]:
    results = []

    def add(name, scenario, seed, noise, expected, fn):
        a = fn()
        b = fn()  # 同进程双跑
        ok, why = compare_traces(a, b, expected)
        row = {"case": name, "seed": seed, "n_steps": a["n_steps"],
               "sha256_run1": a["sha256"], "sha256_run2": b["sha256"],
               "same_process_bitwise": ok, "reason": why}
        if cross_process:
            c = cross_process_hash(scenario, seed, noise)
            ok2 = (c["sha256"] == a["sha256"] and c["n_steps"] == a["n_steps"])
            row["cross_process_bitwise"] = bool(ok2)
            row["sha256_subprocess"] = c["sha256"]
            row["pass"] = bool(ok and ok2)
        else:
            row["pass"] = bool(ok)
        results.append(row)
        print(f"  [{'PASS' if row['pass'] else 'FAIL'}] {name} "
              f"({a['n_steps']} steps, {a['sha256'][:16]}…)")

    print("[黄金集] SimpleCore")
    add("simplecore_line_seed42", "simplecore_line", 42, 0.0, 3000,
        lambda: run_simplecore_line(42, 0.0))
    add("simplecore_line_seed7_noise0.05", "simplecore_line", 7, 0.05, 3000,
        lambda: run_simplecore_line(7, 0.05))
    print("[黄金集] MuJoCo 抓方块 10 种子")
    for s in range(10):
        add(f"grasp_seed{s}", "grasp", s, 0.0, 4750,
            lambda s=s: run_mujoco_grasp(s))
    print("[黄金集] MuJoCo showcase 四路径")
    for w in ("arm", "dual_arm", "mobile_arm", "quadrotor"):
        add(f"showcase_{w}", w, 42, 0.0, 3000,
            lambda w=w: run_mujoco_showcase(w))
    return results


def long_run(steps: int = 1_000_000) -> dict:
    """D-05 长稳：MuJoCo 抓方块场景 ctrl 保持，>=steps 步无 NaN/Inf，RSS 采样。"""
    import mujoco
    from grasp_demo import XML
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    rss_samples = []
    try:
        import psutil
        proc = psutil.Process()
    except ImportError:
        proc = None
    t0 = time.perf_counter()
    nan_inf = 0
    chunk = 10_000
    for k in range(steps // chunk):
        for _ in range(chunk):
            mujoco.mj_step(model, data)
        if not (np.all(np.isfinite(data.qpos)) and np.all(np.isfinite(data.qvel))):
            nan_inf += 1
        if proc is not None and k % 10 == 0:
            rss_samples.append(round(proc.memory_info().rss / 1e6, 2))
    wall = time.perf_counter() - t0
    growth = (rss_samples[-1] - rss_samples[0]) if len(rss_samples) >= 2 else None
    return {"case": "D-05_long_run", "steps": steps, "wall_s": round(wall, 2),
            "nan_inf_chunks": nan_inf, "rss_first_mb": rss_samples[0] if rss_samples else None,
            "rss_last_mb": rss_samples[-1] if rss_samples else None,
            "rss_growth_mb": growth,
            "pass": nan_inf == 0 and (growth is None or growth < 10.0)}


# ================= 主入口 =================

def main() -> int:
    ap = argparse.ArgumentParser(description="确定性回归（自校准+黄金集）")
    ap.add_argument("--single", type=str, help="内部：子进程单场景哈希")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--noise", type=float, default=0.0)
    ap.add_argument("--no-cross-process", action="store_true")
    ap.add_argument("--long", action="store_true", help="附加 D-05 长稳（100 万步）")
    ap.add_argument("--long-steps", type=int, default=1_000_000)
    args = ap.parse_args()

    if args.single:
        r = run_single(args.single, args.seed, args.noise)
        print(json.dumps(r, ensure_ascii=False))
        return 0

    import mujoco
    RESULTS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    print("=== 阶段0：框架自校准（负向已知答案，任一漏检=框架不合格） ===")
    sc = self_check()
    for r in sc:
        print(f"  [{'PASS' if r['pass'] else 'FAIL'}] {r['case']}: "
              f"检出={r['detected']}（{r['reason']}）")
    sc_ok = all(r["pass"] for r in sc)
    if not sc_ok:
        print("\n框架自校准 FAIL——正向结果全部作废，退出码 2")
        payload = {"self_check": sc, "self_check_pass": False, "golden": None}
        (RESULTS / f"determinism_{stamp}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    print("\n=== 阶段1：黄金集正向回归（同进程双跑 + 跨进程重跑） ===")
    golden = golden_suite(cross_process=not args.no_cross_process)

    print("\n=== 阶段2：D-02 状态保存/续跑（引擎层阶段一） ===")
    resume = check_state_resume()
    print(f"  [{'PASS' if resume['pass'] else 'FAIL'}] 续跑逐位一致="
          f"{resume['resume_bitwise_equal']}，负向(未恢复状态)检出="
          f"{resume['negative_no_restore_detected']}")

    long_r = None
    if args.long:
        print(f"\n=== 阶段3：D-05 长稳（{args.long_steps} 步） ===")
        long_r = long_run(args.long_steps)
        print(f"  [{'PASS' if long_r['pass'] else 'FAIL'}] {long_r['steps']} 步 "
              f"{long_r['wall_s']}s，NaN/Inf={long_r['nan_inf_chunks']}，"
              f"RSS {long_r['rss_first_mb']}→{long_r['rss_last_mb']} MB")

    all_ok = sc_ok and all(r["pass"] for r in golden) and resume["pass"] \
        and (long_r is None or long_r["pass"])
    payload = {
        "suite": "DET-REG-001", "criteria": "QA-M1-LIB-001 v1.1 D-01/D-02",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "env": {"os": platform.platform(), "python": sys.version.split()[0],
                "mujoco": mujoco.__version__, "numpy": np.__version__,
                "cpu": platform.processor()},
        "self_check": sc, "self_check_pass": sc_ok,
        "golden": golden, "state_resume": resume, "long_run": long_r,
        "d02_phase2": "待验证（依赖艾皮安 a3 平台快照 API）",
        "overall_pass": all_ok,
    }
    cred = RESULTS / f"determinism_{stamp}.json"
    cred.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    # 机器可重建产物（可覆盖）：最新哈希清单，供 CI diff
    (OUT / "latest_hashes.json").write_text(json.dumps(
        {r["case"]: r["sha256_run1"] for r in golden}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    n_pass = sum(r["pass"] for r in golden)
    print(f"\n=== 总结：自校准 {sum(r['pass'] for r in sc)}/{len(sc)}，"
          f"黄金集 {n_pass}/{len(golden)}，续跑 {'PASS' if resume['pass'] else 'FAIL'}"
          f"{'，长稳 ' + ('PASS' if long_r['pass'] else 'FAIL') if long_r else ''} ===")
    print(f"[凭证] {cred}")
    print(f"结论: {'PASS' if all_ok else 'FAIL'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())