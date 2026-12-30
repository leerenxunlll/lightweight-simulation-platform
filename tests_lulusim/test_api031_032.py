# -*- coding: utf-8 -*-
"""API-031 / API-032 修复判据（架构师定稿口径 + yan-api 复测清单三条）。

API-031（penetration_report 场景接触污染，P1）：
  - contact_pairs 每 pair 带 scope 三分类（robot / robot_scene / scene）
  - penetration_report 顶层 worst_robot_m 只取机器人相关对；默认 include_scene=True
    行为不动（全量对仍在）——回归锚点复用 test_b2_b4_p1 的穿桌注入结论
  - 污染隔离正证：cube 沉入桌面 8mm（场景静止对）→ worst_m<0 但 worst_robot_m==0
  - include_scene=False 过滤：全 scene 对时 n_contacts==0
  - sweep_penetration 只查机器人相关对：场景污染 + 原地扫掠不再恒 blocked
    （复现架构师 main 实测 blocked_at=table↔cube 的根因修复）

API-032（GeomSpec size 形状感知校验，外部撞出）：
  - sphere 收标量 r / (r,)；三元组显式拒绝（错误信息含「静默丢弃」话术）
  - box/cylinder/capsule/plane 元素数校验；非正值拒绝；未知名拒绝
  - 端到端正例：add_object sphere size=0.02 标量 → MuJoCo 可跑
"""
import numpy as np
import pytest

import lulusim
from lulusim.core.types import GeomSpec


def _arm_scene(pose=(-0.15, 0.15, 0.2)):
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=pose)
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return s


def _inject_penetrating_pose(sim, robot_name="arm"):
    """臂穿桌位形（同 test_b2_b4_p1 注入模式，测试允许触碰内部句柄）。"""
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    cfg = {"shoulder_pan": 0.0, "shoulder_lift": 0.2, "elbow_flex": 1.0,
           "wrist_flex": 0.0, "wrist_roll": 0.0, "gripper": 0.3}
    for jn, v in cfg.items():
        jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, f"{robot_name}/{jn}")
        d.qpos[int(m.jnt_qposadr[jid])] = v
    mujoco.mj_forward(m, d)
    return sim.robot(robot_name).penetration_report()


def _sink_cube_into_table(sim, depth=0.008):
    """把 cube 搬到桌面中心并下沉 depth+半高——制造 table↔cube 场景静止穿透对
    （架构师复现 API-031 污染的同款工况）。"""
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    qa = int(m.jnt_qposadr[jid])
    d.qpos[qa:qa + 3] = [0.0, 0.0, 0.2 - depth]   # 顶面 0.2，cube 半高 0.02 → 沉 8mm+
    mujoco.mj_forward(m, d)


# ------------------------------------------------------------------ API-031
def test_api031_scope_attribution_robot_scene():
    """臂穿桌：穿透对全部归因 robot_scene，worst_robot_m 与 worst_m 同为负。"""
    sim = lulusim.Sim(_arm_scene())
    rep = _inject_penetrating_pose(sim)
    assert rep["n_penetrations"] > 0 and rep["worst_m"] < -0.005
    scopes = {p["scope"] for p in rep["pairs"]}
    assert scopes <= {"robot", "robot_scene"}, f"穿桌对不应混入 scene 归因：{scopes}"
    assert rep["worst_robot_m"] == pytest.approx(rep["worst_m"], abs=1e-12)


def test_api031_scene_pair_isolation_worst_robot_m():
    """污染隔离核心判据：cube 沉入桌面（纯场景对）→ worst_m<0 但 worst_robot_m==0。

    这就是外部视角「机器人被误判穿透」的根因场景——修复前两个字段同为 -0.028。
    """
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    _sink_cube_into_table(sim)
    rep = r.penetration_report()
    assert rep["worst_m"] < -0.005, "注入的场景穿透失效（用例前提）"
    assert rep["worst_robot_m"] == 0.0, (
        f"机器人判据被场景静止对污染：worst_robot_m={rep['worst_robot_m']}")
    assert all(p["scope"] == "scene" for p in rep["pairs"])
    # 默认口径不动（include_scene=True 全量对仍在，回归锚点）
    assert rep["n_contacts"] > 0 and len(rep["pairs"]) > 0
    # include_scene=False：只剩机器人相关对（此时无穿透接触也要能过滤）
    rep2 = r.penetration_report(include_scene=False)
    assert all(p["scope"] != "scene" for p in rep2["pairs"])


def test_api031_contact_pairs_filter_scene():
    """contact_pairs(include_scene=False) 在全 scene 对工况下过滤为空。"""
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    _sink_cube_into_table(sim)
    pairs_all = r.contact_pairs()
    pairs_robot = r.contact_pairs(include_scene=False)
    assert len(pairs_robot) < len(pairs_all), "include_scene=False 应过滤掉场景对"
    assert all(p["scope"] in ("robot", "robot_scene") for p in pairs_robot)
    assert any(p["scope"] == "scene" for p in pairs_all)


def test_api031_sweep_not_blocked_by_scene_pairs():
    """sweep_penetration 只查机器人相关对：场景污染 + 臂原地扫掠不再恒 blocked。

    修复前（架构师 main 实测）：table↔cube 静止对混入 → 空旷目标 blocked_at=
    table↔cube。修复后同工况 first_hit 必须为 None。
    """
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    _sink_cube_into_table(sim)
    # 前提：污染确实进了全量穿透报告
    assert r.penetration_report()["worst_m"] < 0
    cur = r.get_joint_positions()
    sw = r._view.sweep_penetration(cur, cur)          # 零位移扫掠=纯场景暴露
    assert sw["first_hit"] is None, f"场景静止对污染扫掠（API-031 回归）：{sw['first_hit']}"
    assert sw["n_penetrations"] == 0 and sw["worst_m"] == 0.0
    # safe_descend 门面同链验证：目标取当前可达处（空旷），不应 blocked
    res = r.safe_descend(np.array(r.get_tcp()) + [0.0, 0.0, -0.02])
    assert not res["blocked"] or (res["blocked_at"] or {}).get("scope") != "scene", (
        f"safe_descend 仍被场景对归因：{res['blocked_at']}")


# ------------------------------------------------------------------ API-032
def test_api032_sphere_scalar_and_tuple_ok():
    """sphere：标量 r 与 (r,) 都是合法半径写法（标量归一为 (r,)）。"""
    g1 = GeomSpec("sphere", 0.02)
    g2 = GeomSpec("sphere", (0.02,))
    assert g1.size == (0.02,) == g2.size
    # 非正半径一律拒绝
    with pytest.raises(ValueError, match="须 >0"):
        GeomSpec("sphere", 0.0)
    with pytest.raises(ValueError, match="须 >0"):
        GeomSpec("sphere", (-0.01,))


def test_api032_sphere_triple_rejected_with_silent_drop_note():
    """sphere 三元组：显式拒绝，错误信息必须点破「引擎静默丢弃，不会变椭球」。

    外部撞出原状（yan-api）：三元组曾被静默截成半径——比报错危险，必须 fail-fast。
    """
    with pytest.raises(ValueError, match="须为 1 元") as ei:
        GeomSpec("sphere", (0.1, 0.2, 0.3))
    assert "静默丢弃" in str(ei.value)


def test_api032_element_count_per_shape():
    """元素数形状感知：box 3 / cylinder 2 / capsule 2 / plane 2，标量一律拒。"""
    with pytest.raises(ValueError, match="box size 须为 3 元"):
        GeomSpec("box", (0.1, 0.1))
    with pytest.raises(ValueError, match="cylinder size 须为 2 元"):
        GeomSpec("cylinder", (0.1, 0.2, 0.3))
    with pytest.raises(ValueError, match="capsule size 须为 2 元"):
        GeomSpec("capsule", 0.05)
    with pytest.raises(ValueError, match="plane size 须为 2 元"):
        GeomSpec("plane", 5.0)
    # 正例不动
    assert GeomSpec("box", (0.1, 0.2, 0.3)).size == (0.1, 0.2, 0.3)
    assert GeomSpec("cylinder", (0.1, 0.2)).size == (0.1, 0.2)


def test_api032_unknown_shape_rejected():
    """shape 未知名：构造即报错，列出可用名（Literal 只是静态提示不拦运行时）。"""
    with pytest.raises(ValueError, match="未知 shape"):
        GeomSpec("torus", (0.1,))
    with pytest.raises(ValueError):
        GeomSpec("box", ("a", "b", "c"))   # 非数值也走显式 ValueError 而非裸 TypeError


def test_api032_add_object_sphere_scalar_end_to_end():
    """端到端正例：add_object(shape="sphere", size=0.02) 标量可跑 MuJoCo。"""
    s = lulusim.Scene()
    s.add_ground()
    s.add_object("ball", shape="sphere", size=0.02, mass=0.05, pos=(0.3, 0.3, 0.5))
    sim = lulusim.Sim(s, engine="mujoco")
    sim.run(seconds=1.0)
    pos = np.array(sim.object_pose("ball")["pos"]) if hasattr(sim, "object_pose") else None
    if pos is None:  # 门面名以现状为准，退回 state 读
        st = sim.read_state()
        import mujoco
        m, d = sim._handle.impl.model, sim._handle.impl.data
        bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "ball")
        pos = d.xpos[bid].copy()
    assert np.all(np.isfinite(pos)) and 0.01 < pos[2] < 0.5 + 1e-6
    # 半径语义：球底贴地 ≈ 0（沉陷容差 5mm）
    assert pos[2] == pytest.approx(0.02, abs=0.005)
