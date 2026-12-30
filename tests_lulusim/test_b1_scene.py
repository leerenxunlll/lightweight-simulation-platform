# -*- coding: utf-8 -*-
"""b1 FR-23 场景契约验收（WBS b1 / 契约 §1 缺口表 / G1–G4）。

覆盖：
  - AC-C6：纯 API 建场地 + 放 ≥2 机器人 + 挂三类传感器（camera/touch/framepos）
  - 场景文件存取：save/load 带 schema_version，byte 级 round-trip，id 不重排
  - G1 负向基准（yan-api T4 五值组：timestep/iterations/cone/impratio/integrator）
    默认必抛 OptionConflictError 列全部字段；显式 policy 后生效值可断言
  - revision 初值=1（协议 v1.0.1 澄清）
"""
import json

import numpy as np
import pytest

import lulusim


def _scene_two_robots():
    """AC-C6：场地（地面+桌+障碍）+ 2 机器人 + 3 类传感器 + 物体。"""
    s = lulusim.Scene(
        name="c6_demo",
        options=lulusim.SolverOptions(timestep=0.005, integrator="implicitfast",
                                      impratio=10, cone="elliptic"))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.add_obstacle("post", shape="cylinder", size=(0.03, 0.15), pos=(0.6, -0.3, 0.0))
    s.place_robot("so101", "arm_a", pose=(-0.15, 0.15, 0.2))
    s.place_robot("so101", "arm_b", pose=(0.25, -0.15, 0.2))
    cube = s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    s.mount_sensor("camera", "top_cam", pos=(0.0, -1.5, 1.5))
    s.mount_sensor("touch", "cube_touch", owner="cube")
    s.mount_sensor("framepos", "arm_a_tcp", owner="arm_a", site="tcp")
    return s, cube


def test_ac_c6_two_robots_three_sensors():
    """AC-C6 脚本：≥2 机器人 + 三类传感器 + 可步进读数。"""
    s, cube = _scene_two_robots()
    assert cube.pose.pos[2] == pytest.approx(0.02)      # 自动贴面可查（批复①d）
    assert s.get("post").pose.pos[2] == pytest.approx(0.15)   # 障碍自动抬升 half_h
    sim = lulusim.Sim(s)
    assert sim.engine_name == "mujoco"
    r_a, r_b = sim.robot("arm_a"), sim.robot("arm_b")
    assert r_a.prefix == "arm_a/" and r_b.prefix == "arm_b/"
    # 两机器人命名空间独立：关节名不冲突、切片不重叠
    assert r_a.qpos_slice != r_b.qpos_slice
    assert set(r_a.joint_names) == set(r_b.joint_names)
    sim.step(200)
    tcp = np.array(sim.read_sensor("arm_a_tcp"))
    assert tcp.shape == (3,) and np.all(np.isfinite(tcp))
    assert np.allclose(tcp, r_a.get_tcp(), atol=1e-9)    # 传感器与门面同源
    touch = sim.read_sensor("cube_touch")
    assert abs(touch - 0.06 * 9.81) < 0.05
    # camera 已编译进模型且可按名寻址（渲染 API 在 a2 已验；此处只验存在）
    import mujoco
    m = sim._handle.impl.model
    cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, "top_cam")
    assert cid >= 0, "camera 传感器未进模型（mount_sensor 未落地）" 


def test_scene_save_load_roundtrip(tmp_path):
    """场景文件：schema_version 必带、byte 级 round-trip、id 不重排。"""
    s, _ = _scene_two_robots()
    p = s.save(tmp_path / "c6.json")
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["type"] == "lulusim.scene"
    assert doc["schema_version"] == 1
    assert doc["protocol_version"] == 1
    assert b"\r" not in p.read_bytes()                    # LF 换行（教训 11）

    s2 = lulusim.Scene.load(p)
    assert [e.id for e in s2.entities] == [e.id for e in s.entities]
    assert [e.name for e in s2.entities] == [e.name for e in s.entities]
    assert s2.options == s.options
    assert s2.get("cube").on == "ground"
    assert [x.name for x in s2.sensors] == [x.name for x in s.sensors]
    # 读入后继续加实体：id 只增不重排（协议 §0.5）
    new_e = s2.add_object("cube2", on="ground")
    assert new_e.id == max(e.id for e in s.entities) + 1
    # 再存盘与首次 byte 一致（确定性序列化）
    p3 = lulusim.Scene.load(p).save(tmp_path / "c6b.json")
    assert p.read_bytes() == p3.read_bytes()
    # 读入的场景可直接跑
    sim = lulusim.Sim(lulusim.Scene.load(p))
    sim.step(50)
    assert sim.time > 0


def test_scene_load_negative_schema_version(tmp_path):
    """负向：schema_version 不支持/缺失 → 显式报错（不猜字段）。"""
    s = lulusim.Scene()
    p = s.save(tmp_path / "x.json")
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["schema_version"] = 99
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        lulusim.Scene.load(p)
    doc.pop("schema_version")
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        lulusim.Scene.load(p)
    doc["schema_version"] = 1
    doc["type"] = "something.else"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        lulusim.Scene.load(p)


def test_g1_negative_t4_baseline_group():
    """G1 负向基准（yan-api T4 五值组，契约 v1.7 b1 交付须用此组）：
    timestep 0.005→0.002、iterations 10→100、cone elliptic→pyramidal、
    impratio 10→1、integrator implicitfast→euler —— 默认必抛错且列全字段。
    """
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.002, iterations=100, cone="pyramidal",
        impratio=1, integrator="euler"))
    s.add_ground()
    s.place_robot("so101", "arm")
    with pytest.raises(lulusim.OptionConflictError) as ei:
        lulusim.Sim(s)
    msg = str(ei.value)
    for f in ("timestep", "iterations", "cone", "impratio", "integrator"):
        assert f in msg, f"冲突字段 {f} 未列出（G1 负向 FAIL）"


def test_g1_t4_group_explicit_value_equals_default_not_silently_lost():
    """关键坑（API-025 同族）：显式写入恰好等于引擎默认的值不得被当「未指定」
    静默采纳子资产值——否则用户改 iterations=100 / impratio=1 毫无效果。"""
    # 场景显式 iterations=100（= MuJoCo 默认），资产 so101 是 10 → 必须报冲突
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005, iterations=100))
    s.add_ground()
    s.place_robot("so101", "arm")
    with pytest.raises(lulusim.OptionConflictError) as ei:
        lulusim.Sim(s)
    assert "iterations" in str(ei.value)

    # policy=parent → 生效值必须是用户写的 100（不是资产的 10）
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005, iterations=100))
    s.add_ground()
    s.place_robot("so101", "arm", option_policy="parent")
    sim = lulusim.Sim(s)
    assert sim.effective_option["iterations"] == 100

    # policy=child → 采纳资产值 10（并记 log）
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005, iterations=100))
    s.add_ground()
    s.place_robot("so101", "arm", option_policy="child")
    sim = lulusim.Sim(s)
    assert sim.effective_option["iterations"] == 10
    assert any("iterations" in line for line in sim.scene_meta()["option_log"])


def test_g1_unset_fields_still_adopt_child_values():
    """对偶：场景未指定的字段（None）仍采纳子资产值（原 G1 口径不回归）。"""
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005))
    s.add_ground()
    s.place_robot("so101", "arm")
    sim = lulusim.Sim(s)
    eff = sim.effective_option
    assert eff["impratio"] == 10.0 and eff["cone"] == 1 and eff["integrator"] == 3
    assert eff["iterations"] == 10 and eff["ls_iterations"] == 20


def test_revision_starts_at_one():
    """协议 v1.0.1：初始场景 revision=1（≥1 整数），消费端校验 revision>=1。"""
    s, _ = _scene_two_robots()
    sim = lulusim.Sim(s)
    msg = sim.scene_message()
    assert msg["revision"] == 1
    assert msg["version"] == 1                 # schema 版本 ≠ 内容版本
    # SimpleCore 同样
    s2 = lulusim.Scene()
    s2.add_track()
    s2.add_car("c")
    sim2 = lulusim.Sim(s2)
    assert sim2.scene_message()["revision"] == 1


def test_api029_add_object_pos_none_explicit_valueerror():
    """API-029（CTO 裁定 V1 必修）：pos=None 裸 TypeError → 显式 ValueError。"""
    s = lulusim.Scene()
    s.add_ground()
    with pytest.raises(ValueError, match="pos 不能为 None"):
        s.add_object("cube", pos=None)
    # 省略 pos 走默认 (0,0,0) 不回归
    e = s.add_object("cube2")
    assert e.pose.pos == (0.0, 0.0, 0.0)
