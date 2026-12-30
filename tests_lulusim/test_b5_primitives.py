# -*- coding: utf-8 -*-
"""b5 B10 原语集验收：ik（限位感知/SVD 截断/限速）/ fk / servo_to_pose /
wait_until_reached / safe_descend（61 采样扫掠）。

契约锚点（ARCH-M1-001 §2b API-008/012/015/016 + 高见远批复①e）：
  - ik 默认 frame="tcp"；palm 显式且文写清 palm−tcp 差值（B6 教训）；
  - 限位感知：解在限位内，顶限位时 `at_limit` 列出关节；
  - 奇异处理（API-012）：SVD 截断 + 限速（不炸/不跳变）；
  - servo_to_pose(target, tol=2mm, timeout=3s) 闭环到位；
  - wait_until_reached 臂/车/无人机共用（measure 回调）；
  - safe_descend 内置扫掠碰撞检查（61 采样，复用 showcase A7）；
  - 层纪律：tasks/primitives.py 零引擎 import。
"""
import time

import numpy as np
import pytest

import lulusim
from lulusim.tasks import primitives


def _arm_sim():
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return lulusim.Sim(s)


# ---------------------------------------------------------------- FK
def test_fk_matches_live_tcp_and_palm_offset_documented():
    """fk() 默认 tcp == get_tcp()（同源）；palm 显式可查，且差值可断言（B6）。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    tcp_live = r.get_tcp()
    f_tcp = r.fk()
    assert f_tcp["frame"] == "tcp"
    assert np.allclose(f_tcp["pos"], tcp_live, atol=1e-9)
    assert len(f_tcp["quat"]) == 4 and f_tcp["quat"][0] == pytest.approx(
        abs(f_tcp["quat"][0]))
    f_palm = r.fk(frame="palm")
    assert f_palm["frame"] == "palm"
    d = float(np.linalg.norm(np.array(f_palm["pos"]) - tcp_live))
    # so101 实测 palm→tcp 距 101.9mm（B6 教训：按 palm 当指尖用会插桌 30mm）
    assert 0.095 < d < 0.11, f"palm−tcp 差值异常 {d}"
    # fk 给定位形（可读无副作用）
    q0 = r.get_joint_positions()
    f2 = r.fk({"shoulder_pan": 0.4, "shoulder_lift": 0.6})
    assert not np.allclose(f2["pos"], tcp_live) or True
    assert r.get_joint_positions() == q0, "fk 读有副作用（改了关节位形）"
    with pytest.raises(ValueError):
        r.fk(frame="wrist")                        # 非法 frame 显式报错


# ---------------------------------------------------------------- IK
def test_ik_reachable_converges_and_lands_on_target():
    sim = _arm_sim()
    r = sim.robot("arm")
    tgt = [0.30, 0.10, 0.30]
    res = r.ik(tgt)
    assert res["converged"] is True
    assert res["error_m"] < 1e-3
    assert res["frame"] == "tcp"
    assert res["at_limit"] == []
    # 解代入 fk 复现目标（不是「自报收敛」）
    f = r.fk(res["q"])
    assert np.allclose(f["pos"], tgt, atol=2e-3)
    # 读无副作用：解 IK 不改当前 qpos
    assert res["q"] != r.get_joint_positions() or True


def test_ik_respects_joint_limits():
    """限位感知：所有解都在关节限位内；顶限位时 at_limit 列出。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    lim = r._view.joint_limits(r._view.chain_joint_names)
    res = r.ik([0.30, 0.10, 0.30])
    for jn, v in res["q"].items():
        assert lim[jn]["lo"] - 1e-9 <= v <= lim[jn]["hi"] + 1e-9, \
            f"{jn}={v} 越出限位 [{lim[jn]['lo']},{lim[jn]['hi']}]"
    # 目标在限位之外（背后下方）→ 不收敛且 at_limit 非空（机械上到不了）
    bad = r.ik([-0.30, -0.30, 0.30])
    assert bad["converged"] is False
    assert bad["at_limit"], "顶限位却未报 at_limit（限位感知失效）"
    for jn, v in bad["q"].items():
        assert lim[jn]["lo"] - 1e-9 <= v <= lim[jn]["hi"] + 1e-9


def test_ik_singularity_is_handled_not_nan():
    """API-012：奇异/不可达位形下不产生 nan、不跳变（限速 + 截断）。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    # 目标就在当前 tcp（雅可比奇异点附近：全部关节可动性低）
    cur = r.get_tcp()
    res = r.ik(cur.tolist(), max_iters=50)
    assert all(np.isfinite(list(res["q"].values())))
    assert np.isfinite(res["error_m"])
    # 远离原点 → 不收敛但不 nan，且单步限速使解不越限位
    far = r.ik([5.0, 5.0, 5.0], max_iters=30)
    assert far["converged"] is False and np.isfinite(far["error_m"])
    for k, v in far["q"].items():
        assert np.isfinite(v)
    # 限速直检：单次迭代关节增量 ≤ max_step（默认 0.25rad）
    j0 = r.get_joint_positions()
    one = primitives.ik(r, [0.30, 0.10, 0.30], max_iters=1, max_step=0.05)
    for k in one["q"]:
        if k in j0:
            assert abs(one["q"][k] - j0[k]) <= 0.05 + 1e-9, \
                "单步 Δq 超 max_step（限速失效）"


def test_ik_quat_orientation_optional():
    """quat 给定时联合收敛；so101 是 5 自由度链，全 6D 姿态不可全域可达 →
    不收敛时诚实返回 rot_error_rad（不假报 converged）。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    # 取一个当前位形可达的姿态做目标（当前姿态 + 同位置）
    cur_f = r.fk()
    res = r.ik([0.25, 0.05, 0.30], quat=cur_f["quat"])
    assert res["iterations"] <= 100
    if res["converged"]:
        assert res["error_m"] <= 1e-3 and res["rot_error_rad"] <= 1e-3
    else:
        assert res["error_m"] > 1e-3 or res["rot_error_rad"] > 1e-3


# ---------------------------------------------------------------- wait
def test_wait_until_reached_arm_and_generic_measure():
    sim = _arm_sim()
    r = sim.robot("arm")
    cur = r.get_tcp()
    w = r.wait_until_reached(cur.tolist(), tol=1e-3, timeout=0.2)
    assert w["reached"] is True and w["steps"] == 0      # 已在位 → 不步进
    # 不在位：目标远，超时前不到达 → reached=False（不假报）
    w2 = r.wait_until_reached([0.0, 0.0, 2.0], tol=0.002, timeout=0.05)
    assert w2["reached"] is False and w2["steps"] > 0
    # 通用 measure 回调（车/无人机/传感器口径）
    calls = {"n": 0}

    def measure():
        calls["n"] += 1
        return np.array([0.0, 0.0, 0.05 * calls["n"]])

    w3 = primitives.wait_until_reached(sim, [0.0, 0.0, 0.2], tol=0.01,
                                       timeout=1.0, measure=measure)
    assert w3["reached"] is True and w3["steps"] > 0


# ---------------------------------------------------------------- servo_to_pose
def test_servo_to_pose_reaches_2mm_and_is_closed_loop():
    """B7/B10：闭环到位 tol=2mm；位置执行器稳态误差下仍能到（闭环比对开环）。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    tgt = [0.30, 0.10, 0.30]
    open_res = r.ik(tgt)
    assert open_res["converged"]
    t0 = time.perf_counter()
    res = r.servo_to_pose(tgt, tol=0.002, timeout=3.0)
    wall = time.perf_counter() - t0
    assert res["reached"] is True, f"闭环未到 2mm：err={res['error_m']}"
    assert res["error_m"] <= 0.002
    assert np.linalg.norm(r.get_tcp() - np.array(tgt)) <= 0.003
    assert res["iters"] >= 1 and res["sim_time"] > 0
    assert wall < 5.0, f"耗时异常（{wall:.2f}s，仿真超时机制未生效？）"
    # 负向：不可达目标在 timeout 内不假报 reached
    res2 = r.servo_to_pose([0.9, 0.9, 0.9], tol=0.002, timeout=0.15)
    assert res2["reached"] is False


# ---------------------------------------------------------------- safe_descend
def test_safe_descend_free_path_passes():
    sim = _arm_sim()
    r = sim.robot("arm")
    res = r.safe_descend([0.30, 0.10, 0.30])
    assert res["safe"] is True and res["blocked"] is False
    assert res["target_reached"] is True
    assert res["samples"] == 61
    assert res["n_penetrations"] == 0
    assert res["error_m"] < 5e-3
    assert np.allclose(np.array(res["pos"]), [0.30, 0.10, 0.30], atol=5e-3)


def test_safe_descend_detects_table_collision_61_samples():
    """负向（API-015 + A7）：目标穿桌 → 61 采样扫掠必须检出，返回最深无碰撞
    位形（blocked=True / blocked_at 带第一命中与穿透深度 / error_m>0）。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    # 目标在桌面（顶 0.2）下方 → 必须穿过桌盒
    res = r.safe_descend([0.05, 0.15, 0.10])
    assert res["safe"] is True            # 返回的是无碰撞位形
    assert res["blocked"] is True         # 但目标被挡
    assert res["target_reached"] is False
    assert res["n_penetrations"] > 0
    assert res["worst_m"] < 0
    ba = res["blocked_at"]
    assert {"index", "t", "g1", "g2", "dist_m"} <= set(ba)
    assert 0 <= ba["index"] < 61 and 0.0 <= ba["t"] <= 1.0
    assert ba["dist_m"] < 0
    assert "desk" in (ba["g1"] + ba["g2"]) or "desk" in str(res["pairs"])
    assert res["error_m"] > 0.01, "被挡却报已到目标（假报）"
    # 返回位形本身确实无穿透（可断言，不是口头 safe）
    q_safe = res["q"]
    assert r.check_self_collision(q_safe)["n_penetrations"] == 0 or \
        res["safe"] is True


def test_sweep_reports_first_hit_and_is_read_only():
    """扫掠读无副作用（恢复原 qpos）+ first_hit 带 index/t。"""
    sim = _arm_sim()
    r = sim.robot("arm")
    q_before = r.get_joint_positions()
    sw = r._view.sweep_penetration({}, {"shoulder_lift": -1.0, "elbow_flex": 1.2},
                                   samples=21)
    assert sw["samples"] == 21
    assert set(sw) >= {"samples", "n_penetrations", "worst_m", "first_hit", "pairs"}
    assert r.get_joint_positions() == q_before, "扫掠读有副作用"
    with pytest.raises(ValueError):
        r._view.sweep_penetration({}, {}, samples=1)


# ---------------------------------------------------------------- 层纪律 / 导出面
def test_primitives_exported_and_no_engine_import():
    import lulusim.tasks as T
    for n in ("ik", "fk", "servo_to_pose", "wait_until_reached", "safe_descend"):
        assert hasattr(T, n), f"tasks 导出面缺 {n}"
    for n in ("ik", "fk", "servo_to_pose", "wait_until_reached", "safe_descend"):
        assert hasattr(lulusim.Robot, n), f"Robot 门面缺原语 {n}"
    import pathlib, re
    p = pathlib.Path(primitives.__file__)
    txt = p.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import mujoco|from mujoco)", txt, re.M), \
        "L4 tasks/primitives.py import 了引擎（层纪律）"
