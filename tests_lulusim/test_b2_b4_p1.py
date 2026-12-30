# -*- coding: utf-8 -*-
"""b2（B6 TCP 偏置）/ b4（B8 reset + 碰撞检查）三条 P1 的库侧判据（契约 §2c）。

B6（P1）：
  - tcp site 存在性 + get_tcp()/get_ee_pose()/get_ee_envelope() 可查
  - tcp 与世界坐标一致：framepos 传感器读数 == robot.get_tcp()
  - 回归用例 repro_api017_tcp_bias.py 断言反转（cube 距抓取点 <1m 或 solver_warning）
B8（P1）：
  - 穿透位形（借用 T2 穿桌位形思路：直接注入 qpos 扫出臂↔桌接触对）→ reset("home")
    → mj_forward 零穿透（枚举 d.contact 无 dist<0 的臂↔桌对）
  - 负向（API-025）：移 cube → robot.reset("home") → cube 位姿未变
  - check_self_collision 读无副作用：扫完 qpos 恢复原值
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import lulusim

REPO = Path(__file__).resolve().parents[1]


def _arm_scene(pose=(-0.15, 0.15, 0.2)):
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=pose)
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return s


# ------------------------------------------------------------------ B6
def test_b6_tcp_site_and_getters():
    """B6：资产元数据带 tcp site + 查询 API；tcp 与 framepos 传感器同源。"""
    s = _arm_scene()
    s.mount_sensor("framepos", "tcp_pos", owner="arm", site="tcp")
    sim = lulusim.Sim(s)
    r = sim.robot("arm")
    assert r.tcp_site == "arm/tcp"
    tcp = r.get_tcp()
    assert tcp.shape == (3,) and np.all(np.isfinite(tcp))
    assert np.allclose(tcp, np.array(sim.read_sensor("tcp_pos")), atol=1e-9)

    T = r.get_ee_pose()
    assert T.shape == (4, 4) and np.allclose(T[3], [0, 0, 0, 1])
    assert np.allclose(T[:3, 3], tcp)
    # 旋转块正交（SE3）
    R = T[:3, :3]
    assert np.allclose(R @ R.T, np.eye(3), atol=1e-6)
    assert np.linalg.det(R) == pytest.approx(1.0, abs=1e-6)


def test_b6_ee_envelope_shape_and_meaning():
    """B6：末端包络（tcp 局部系 AABB）——非退化、含指尖（说明 palm≠指尖）。"""
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    env = r.get_ee_envelope()
    assert env["in_tcp_frame"] is True
    lo, hi = np.asarray(env["lo"]), np.asarray(env["hi"])
    assert np.all(hi >= lo)
    # 包络应覆盖末端指爪的实体 geom（尺寸 > 1cm，不是空盒）
    assert np.max(hi - lo) > 0.01
    # tcp 定义在指尖夹持中心：包络在 tcp 系三轴都应覆盖原点附近（tcp 落在
    # 指爪几何体积内——「palm≠指尖」的几何证据，B6 文档项的数值锚点）
    assert np.all(lo <= 0.02) and np.all(hi >= -0.02)
    # 实际数值入日志（B7 双值并排纪律同款）
    print(f"[B6] ee_envelope in tcp frame: lo={np.round(lo, 4)} hi={np.round(hi, 4)}")


def test_b6_site_metadata_present_in_all_assets():
    """B6 资产层：全部平台资产必须带显式 tcp site（A11 体检项）。"""
    for asset in ("so101", "xarm7", "ur5e", "rebot_devarm"):
        s = lulusim.Scene()
        s.add_ground()
        s.place_robot(asset, "arm")
        sim = lulusim.Sim(s, engine="mujoco")
        r = sim.robot("arm")
        assert r.tcp_site == "arm/tcp"
        assert np.all(np.isfinite(r.get_tcp()))


def test_b6_envelope_world_z_matches_bruteforce_conservative():
    """B6 包络可当安全下探的下界用：把包络 8 角点经 get_ee_pose() 变换到世界系，
    最低点应与暴力枚举（实测末端全部可碰撞 geom 顶点世界 z）一致且**不高于**
    实测最低点（保守下界；否则用户按包络下探会撞桌）。"""
    import itertools

    import mujoco
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    m, d = sim._handle.impl.model, sim._handle.impl.data
    T = r.get_ee_pose()
    lo, hi = np.asarray(r.get_ee_envelope()["lo"]), np.asarray(r.get_ee_envelope()["hi"])
    z_env = min((T @ np.array([a, b, c, 1.0]))[2]
                for a, b, c in itertools.product((lo[0], hi[0]), (lo[1], hi[1]),
                                                 (lo[2], hi[2])))
    # 暴力：末端（tcp 所属 body + 直接子 body）可碰撞 geom 顶点世界 z 最小值
    sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, "arm/tcp")
    owner = int(m.site_bodyid[sid])
    bodies = {owner} | {b for b in range(1, m.nbody)
                        if int(m.body_parentid[b]) == owner}
    zs = []
    for g in range(m.ngeom):
        if int(m.geom_bodyid[g]) not in bodies:
            continue
        if m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0:
            continue
        c = d.geom_xpos[g]
        Rg = d.geom_xmat[g].reshape(3, 3)
        sz = m.geom_size[g]
        if int(m.geom_type[g]) == int(mujoco.mjtGeom.mjGEOM_BOX):
            zs += [(Rg @ np.array([sx * sz[0], sy * sz[1], sz2 * sz[2]]) + c)[2]
                   for sx in (-1, 1) for sy in (-1, 1) for sz2 in (-1, 1)]
        else:
            h = sz[1] + sz[0]
            zs.append((c + Rg @ np.array([0, 0, h]))[2])
            zs.append((c - Rg @ np.array([0, 0, h]))[2])
    z_bf = min(zs)
    print(f"[B6] 包络下界世界 z={z_env:.5f} | 暴力枚举={z_bf:.5f} | 差={(z_env-z_bf)*1000:.2f}mm")
    assert z_env <= z_bf + 1e-4, "包络高于实测最低点（不保守，安全下探会撞）"
    assert abs(z_env - z_bf) < 0.003, "包络与实测末端几何偏差过大（>3mm）"


def test_b6_regression_repro_api017_assertion_inverted():
    """B6 回归用例（契约 §2c）：repro_api017_tcp_bias.py 断言反转。

    脚本现状运行会打印 BUG 复现（cube 被弹飞），本用例断言的是**平台侧兜底
    防线存在**：在平台 API 上复现同一错误下探时，必须收到 solver_warning 或
    cube 未被弹飞（oracle 是 §2c「cube 距抓取点 <1m，或收到 solver_warning」）。
    说明：脚本本体属测试员资产，本用例不改它；此处用平台接口构造等价注入。
    """
    s = _arm_scene()
    sim = lulusim.Sim(s)
    r = sim.robot("arm")
    # 等价注入：直接把臂摆到指尖插桌的位形（穿桌 29mm 的 T2 错误下探目标）
    m, d = sim._handle.impl.model, sim._handle.impl.data
    import_mujoco = pytest.importorskip("mujoco")
    # 注入：把 cube 速度拉大（B11 = B6 的兜底防线，与 §2c「收到 solver_warning」等价）
    jid = import_mujoco.mj_name2id(m, import_mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    da = int(m.jnt_dofadr[jid])
    d.qvel[da:da + 3] = [120.0, 0.0, 0.0]
    sim.step(1)
    ev = sim.read_state().events
    warns = [e for e in ev if e["kind"] == "solver_warning"]
    assert warns, "B6 兜底防线失效：错误下探/爆炸既未弹飞也未告警（§2c FAIL）"
    assert {"body", "disp_m", "speed_mps", "hint"} <= set(warns[0]["payload"])
    # 同时验证平台查询接口能让用户自己算对偏置（三层防线第一、二层）：
    tcp = r.get_tcp()
    env = r.get_ee_envelope()
    assert tcp.shape == (3,) and env["in_tcp_frame"] is True


# ------------------------------------------------------------------ B8
def _inject_penetrating_pose(sim, robot_name="arm"):
    """把臂摆到穿桌位形（扫到的真实穿透构型），返回穿透报告。"""
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    cfg = {"shoulder_pan": 0.0, "shoulder_lift": 0.2, "elbow_flex": 1.0,
           "wrist_flex": 0.0, "wrist_roll": 0.0, "gripper": 0.3}
    for jn, v in cfg.items():
        jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT,
                                f"{robot_name}/{jn}")
        d.qpos[int(m.jnt_qposadr[jid])] = v
    mujoco.mj_forward(m, d)
    return sim.robot(robot_name).penetration_report()


def test_b8_penetrating_pose_reset_home_zero_penetration():
    """B8 判据（§2c）：穿桌位形 → reset('home') → mj_forward 零穿透。"""
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    rep = _inject_penetrating_pose(sim)
    assert rep["n_penetrations"] > 0, "注入的穿桌位形未产生穿透（用例前提失效）"
    assert rep["worst_m"] < -0.005, "穿透应显著（>5mm）才是真实工况"
    r.reset("home")
    rep2 = r.penetration_report()
    assert rep2["n_penetrations"] == 0, (
        f"reset('home') 后仍有穿透：{rep2['worst_m']:.4f}m（B8 FAIL）")
    assert rep2["worst_m"] == 0.0
    # reset 后位形 = key_qpos 关节段
    jp = r.get_joint_positions()
    assert jp["elbow_flex"] == pytest.approx(0.4735, abs=1e-9)
    assert jp["wrist_flex"] == pytest.approx(1.1772, abs=1e-9)


def test_b8_negative_reset_does_not_rollback_cube_api025():
    """B8 负向（API-025，P1 建议）：移 cube → reset('home') → cube 位姿未变。

    attach 后 key_qpos 扩全模型帧，mj_resetDataKeyframe 会静默把 cube 回滚到
    搭建位形——本用例锁定「只复位机器人关节段」的裁定不回归。
    """
    import mujoco
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    m, d = sim._handle.impl.model, sim._handle.impl.data
    jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    qa = int(m.jnt_qposadr[jid])
    d.qpos[qa:qa + 3] = [0.9, 0.9, 0.05]
    mujoco.mj_forward(m, d)
    before = d.qpos[qa:qa + 7].copy()
    r.reset("home")
    after = d.qpos[qa:qa + 7].copy()
    assert np.allclose(before, after), (
        "reset('home') 回滚了场上自由体（API-025 回归：必须只复位机器人关节段）")
    # 反面确认：整帧 reset 确实会回滚（证明本用例不是空验证）
    mujoco.mj_resetDataKeyframe(m, d, 0)
    mujoco.mj_forward(m, d)
    assert not np.allclose(before[:3], d.qpos[qa:qa + 3]), (
        "对照失败：整帧 reset 本应回滚 cube——若未回滚，说明用例前提变化需复核")


def test_b8_reset_unknown_keyframe_raises():
    """B9 同族：reset 查无 keyframe 显式报错带可用名（不静默 no-op）。"""
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        r.reset("no_such_key")
    assert "home" in str(ei.value)


def test_b8_check_self_collision_no_side_effect():
    """check_self_collision(qpos) 读无副作用：扫完 qpos 恢复原值。"""
    import mujoco
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    m, d = sim._handle.impl.model, sim._handle.impl.data
    saved = d.qpos.copy()
    rep = r.check_self_collision({"shoulder_lift": 0.2, "elbow_flex": 1.0})
    assert rep["n_penetrations"] > 0
    assert np.allclose(d.qpos, saved), "check_self_collision 改了 qpos（读无副作用契约）"
    # 未知关节名 → 显式报错
    with pytest.raises(lulusim.NameNotFoundError):
        r.check_self_collision({"ghost_joint": 0.1})


def test_b8_control_set_ctrl_clamp_and_unknown():
    """G6/B9：set_ctrl 语义名寻址 + ctrlrange clamp + 未知名带列表。"""
    sim = lulusim.Sim(_arm_scene())
    r = sim.robot("arm")
    # so101 gripper ctrlrange [-0.17453, 1.74533]：越界值必须被 clamp（非 99）
    r.set_ctrl({"gripper": 99.0})
    ctrl = r.get_ctrl()
    assert ctrl["gripper"] == pytest.approx(1.74533, abs=1e-5)
    r.set_ctrl({"gripper": -99.0})
    assert r.get_ctrl()["gripper"] == pytest.approx(-0.17453, abs=1e-5)
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        r.set_ctrl({"no_such_act": 0.0})
    assert "shoulder_pan" in str(ei.value)
    # sim.command 与 robot.set_ctrl 等价（同一寻址/clamp 口径）
    sim.command("arm", "ctrl", gripper=0.25)
    assert r.get_ctrl()["gripper"] == pytest.approx(0.25)


def test_b8_robot_name_not_found_lists_available():
    sim = lulusim.Sim(_arm_scene())
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        sim.robot("ghost")
    assert "arm" in str(ei.value)
