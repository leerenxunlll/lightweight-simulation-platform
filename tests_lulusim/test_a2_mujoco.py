# -*- coding: utf-8 -*-
"""a2 MuJoCo 后端验收：FR-23 场景 API + G1 合并（含负向）+ B7 gravcomp 路径
+ B11 sanity（含负向）+ 协议锚点。"""
import numpy as np
import pytest

import lulusim


def _arm_scene(**kw):
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2), **kw)
    return s


def test_fr23_scene_and_sensors():
    """AC-C6 路径：纯 API 建场地+放机器人+挂传感（touch 读数=重力理论值）。"""
    s = _arm_scene()
    cube = s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    # 批复①d：自动贴面结果位姿可查询
    assert cube.pose.pos[2] == pytest.approx(0.02)
    s.mount_sensor("touch", "cube_touch", owner="cube")
    s.mount_sensor("framepos", "tcp_pos", owner="arm", site="tcp")
    sim = lulusim.Sim(s)
    assert sim.engine_name == "mujoco"
    sim.step(400)
    touch = sim.read_sensor("cube_touch")
    assert abs(touch - 0.06 * 9.81) < 0.05
    tcp = np.array(sim.read_sensor("tcp_pos"))
    assert tcp.shape == (3,) and np.all(np.isfinite(tcp))


def test_g1_effective_option_queryable():
    """批复②：生效 option 可查询 + 进 scene 消息（父默认→采纳子值）。"""
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005))
    s.add_ground()
    s.place_robot("so101", "arm")
    sim = lulusim.Sim(s)
    eff = sim.effective_option
    # so101 平台资产：impratio=10 / cone=elliptic(1) / implicitfast(3) / iter 10/20
    assert eff["impratio"] == 10.0
    assert eff["cone"] == 1
    assert eff["integrator"] == 3
    assert eff["iterations"] == 10
    assert eff["ls_iterations"] == 20
    msg = sim.scene_message()
    # 协议 v1.0-frozen：scene 消息字段严格按协议，不加非协议键
    assert "effective_option" not in msg
    assert sim.scene_meta()["effective_option"] == eff
    assert msg["engine"] == "mujoco"


def test_g1_negative_conflict_raises():
    """G1 负向：父子均非默认且不等、无 policy → 必须报错列字段。"""
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, impratio=5))     # 与 so101 的 10 冲突
    s.add_ground()
    s.place_robot("so101", "arm")
    with pytest.raises(lulusim.OptionConflictError) as ei:
        lulusim.Sim(s)
    assert "impratio" in str(ei.value)


def test_g1_explicit_policy_assertable():
    """G1 负向对偶：显式 policy 后生效值可断言。"""
    for policy, expect in (("parent", 5.0), ("child", 10.0)):
        s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005, impratio=5))
        s.add_ground()
        s.place_robot("so101", "arm", option_policy=policy)
        sim = lulusim.Sim(s)
        assert sim.effective_option["impratio"] == expect


def test_g1_timestep_conflict_always_raises():
    # 0.002 恰为 MuJoCo 默认（视作未显式）；用非默认 0.001 构造真冲突
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.001))
    s.add_ground()
    s.place_robot("so101", "arm", option_policy="child")   # timestep 无 policy 空间
    with pytest.raises(lulusim.OptionConflictError) as ei:
        lulusim.Sim(s)
    assert "timestep" in str(ei.value)


def test_b7_gravcomp_spec_path_effective():
    """B7 路径验证（ARCH-GRAV-001）：MjSpec 声明 → qfrc_gravcomp 非零物理量。
    纪律：验生效看物理量，不以读回值为据。"""
    s = _arm_scene()
    sim = lulusim.Sim(s)
    m, d = sim._handle.impl.model, sim._handle.impl.data
    import mujoco
    arm_ids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n)
               for n in ("arm/base", "arm/shoulder", "arm/upper_arm",
                         "arm/lower_arm", "arm/wrist", "arm/gripper")]
    assert all(m.body_gravcomp[i] == 1.0 for i in arm_ids)   # 读回（必要非充分）
    # 静态桌/地面不得开 gravcomp（非臂链）
    desk = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "desk")
    assert m.body_gravcomp[desk] == 0.0
    mujoco.mj_forward(m, d)
    # 至少一个臂关节的 gravcomp 广义力非零（重力矩被补偿的物理证据）
    assert np.max(np.abs(d.qfrc_gravcomp)) > 0.1


def test_b11_negative_injected_explosion_warns():
    """B11 负向（契约 §2c）：故意注入爆炸速度 → 必须收到 solver_warning。"""
    s = lulusim.Scene()
    s.add_ground()
    s.add_object("cube", pos=(0, 0, 0.5), mass=0.06)
    sim = lulusim.Sim(s)
    m, d = sim._handle.impl.model, sim._handle.impl.data
    import mujoco
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    da = int(m.jnt_dofadr[j])
    d.qvel[da:da + 3] = [120.0, 0.0, 0.0]          # >50m/s 注入
    sim.step(1)
    st = sim.read_state()
    warns = [e for e in st.events if e["kind"] == "solver_warning"]
    assert warns, "注入爆炸未收到 solver_warning（B11 FAIL）"
    p = warns[0]["payload"]
    assert p["body"] == "cube" and p["speed_mps"] > 50.0
    assert {"body", "disp_m", "speed_mps", "hint"} <= set(p)


def test_b11_normal_run_no_warning():
    """对偶：正常工况不误报。"""
    s = _arm_scene()
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    sim = lulusim.Sim(s)
    sim.step(400)
    assert not sim.read_state().events


def test_protocol_anchors_mujoco():
    """锚点：xfrc=7×bodies、world 首槽恒等、layout 长度匹配、seq 单调。"""
    s = _arm_scene()
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    sim = lulusim.Sim(s)
    msg = sim.scene_message()
    snap1 = sim.snapshot()
    assert len(snap1["xfrc"]) == 7 * len(msg["bodies"])
    assert snap1["xfrc"][:7] == [0, 0, 0, 1, 0, 0, 0]
    assert len(snap1["qpos"]) == len(msg["qpos_layout"])
    assert len(snap1["qvel"]) == len(msg["qvel_layout"])
    sim.step(10)
    snap2 = sim.snapshot()
    assert snap2["seq"] > snap1["seq"]
    assert snap2["sim_time"] > snap1["sim_time"]
    # quat 单位范数（协议 §0.3）
    q = np.array(snap2["xfrc"]).reshape(-1, 7)[:, 3:]
    assert np.allclose(np.linalg.norm(q, axis=1), 1.0, atol=1e-6)


def test_negative_name_not_found_lists_available():
    """B9：查无名字显式报错带可用名列表（不裸透 mj_name2id -1）。"""
    s = _arm_scene()
    sim = lulusim.Sim(s)
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        sim.command("arm", "ctrl", no_such_actuator=0.1)
    assert "shoulder_pan" in str(ei.value) or "arm/shoulder_pan" in str(ei.value)
    with pytest.raises(lulusim.NameNotFoundError):
        sim.read_sensor("ghost_sensor")


def test_negative_asset_not_found():
    s = lulusim.Scene()
    s.add_ground()
    s.place_robot("no_such_arm", "x")
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        lulusim.Sim(s)
    assert "so101" in str(ei.value)


def test_negative_touch_on_static_owner():
    """G3：touch 挂静态 body 恒 0 的坑 → 显式拒绝。"""
    s = _arm_scene()
    s.mount_sensor("touch", "bad_touch", owner="desk")
    with pytest.raises(lulusim.CapabilityError):
        lulusim.Sim(s)


def test_negative_edit_scene_not_silent():
    s = _arm_scene()
    sim = lulusim.Sim(s)
    with pytest.raises(lulusim.CapabilityError):
        sim._backend.edit_scene(sim._handle, [])