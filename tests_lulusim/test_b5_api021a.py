# -*- coding: utf-8 -*-
"""b5 API-021a（P1 硬门禁）验收：B11 sanity 扩展——状态量超场景物理合理界。

契约 §2c 增补判据（三方会签生效，lulu-wt-gao/docs/m1-api-contract-checklist.md）：
  - 复跑 T3 FAIL 模式 **或** 等价注入使任一 body 位置越场景界/高度超界
    （阈值可配置可查询）→ **必须收到 solver_warning**（收不到=FAIL）；
  - warning 可程序化读取（events 通道），触发时**双值并排**（实测值+阈值，
    payload 带 `threshold` 字段，会签承诺）；
  - 对照 = 正常全流程 0 告警（防机动段正常大速度误判）。

覆盖：
  - 负向 1：自由体位置越场景 bounds（越 x 界 / 高度超界）→ 必须 solver_warning；
  - 负向 2：既有 B11 位移/速度路径 payload 仍带 threshold（超集，不破坏旧断言）；
  - 正向对照：正常工况（臂场景 400 步 / 地面自由体 2m/s 机动）0 告警；
  - 阈值可配置可查询：sim.sanity_thresholds；Scene(sanity=...)；运行时
    set_sanity_thresholds 翻转判定（同一次注入，改阈值前报/改阈值后不报）；
  - 未知名 → NameNotFoundError 带可用键列表；
  - 日志双值并排（caplog 断言含「实测」与「阈值」数值）；
  - SimpleCore 同判定（双后端共用 core.sanity，不写第二套）；
  - 场景文件存盘携带 sanity 阈值（round-trip 可断言）；
  - enabled=False 时静默关闭（显式关，不是默认）。
"""
import logging

import numpy as np
import pytest

import lulusim
from lulusim.core import sanity as sanity_mod


def _arm_scene(**sanity_kw):
    kw = {}
    if sanity_kw:
        kw["sanity"] = lulusim.SanityThresholds(**sanity_kw)
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"), **kw)
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return s


def _free_dof(sim, joint_name="cube_free"):
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, joint_name)
    return m, d, int(m.jnt_qposadr[j]), int(m.jnt_dofadr[j])


def _warns(events):
    return [e for e in events if e["kind"] == "solver_warning"]


# ---------------------------------------------------------------- 阈值可查询
def test_sanity_thresholds_queryable_with_resolved_bounds():
    """sim.sanity_thresholds 程序化可读（含解析后的 bounds 6 元）。"""
    sim = lulusim.Sim(_arm_scene())
    th = sim.sanity_thresholds
    assert th["enabled"] is True
    assert th["disp_m"] == 1.0 and th["speed_mps"] == 50.0
    b = th["bounds"]
    assert isinstance(b, list) and len(b) == 6
    # ground 视觉半宽 5.0 + margin 1.0 → x/y ∈ [-6, 6]；zmin = 0 - 1
    assert b[0] == pytest.approx(-6.0) and b[1] == pytest.approx(6.0)
    assert b[2] == pytest.approx(-6.0) and b[3] == pytest.approx(6.0)
    assert b[4] == pytest.approx(-1.0)
    assert th["bounds_explicit"] is False
    assert th["headroom_m"] == 3.0 and th["bounds_margin_m"] == 1.0
    # 每次取新 dict（外部改不串内部状态）
    th["disp_m"] = 999.0
    assert sim.sanity_thresholds["disp_m"] == 1.0


# ---------------------------------------------------------------- 负向：越界必报
def test_negative_high_altitude_injection_must_warn():
    """等价注入「高度超界」（场景界 zmax 外）：必须收到 solver_warning，
    且 payload 带 threshold 双值可行程序化读、violations 逐条 measured/threshold。"""
    sim = lulusim.Sim(_arm_scene())
    th = sim.sanity_thresholds
    zmax = th["bounds"][5]
    m, d, qa, _ = _free_dof(sim)
    d.qpos[qa + 2] = zmax + 5.0            # 注入：z 飞升到界外（类 T3 z 飞升 38m）
    sim.step(1)
    w = _warns(sim.read_state().events)
    assert w, "越场景高度界未收到 solver_warning（API-021a FAIL）"
    p = w[0]["payload"]
    # 既有 B11 键保留（向后兼容旧消费者/既有断言）
    assert {"body", "disp_m", "speed_mps", "hint"} <= set(p)
    assert p["body"] == "cube"
    # API-021a 会签承诺字段：threshold 可程序化读 + 双值并排
    assert {"disp_m", "speed_mps", "bounds"} <= set(p["threshold"])
    assert p["threshold"]["bounds"][5] == pytest.approx(zmax)
    vb = [v for v in p["violations"] if v["kind"] == "bounds"]
    assert vb and vb[0]["axis"] == "z"
    assert vb[0]["measured"] > vb[0]["threshold"] == pytest.approx(zmax)
    assert vb[0]["excess"] == pytest.approx(vb[0]["measured"] - zmax)
    assert p["position_m"][2] == pytest.approx(vb[0]["measured"])


def test_negative_outside_x_bound_must_warn():
    """越 x 界（位置超场景界）：必须收到 solver_warning（含轴与双值）。"""
    sim = lulusim.Sim(_arm_scene())
    xmax = sim.sanity_thresholds["bounds"][1]
    m, d, qa, _ = _free_dof(sim)
    d.qpos[qa] = xmax + 2.0
    sim.step(1)
    w = _warns(sim.read_state().events)
    assert w, "越 x 场景界未收到 solver_warning（API-021a FAIL）"
    vb = [v for v in w[0]["payload"]["violations"] if v["kind"] == "bounds"]
    assert any(v["axis"] == "x" and v["measured"] > v["threshold"] for v in vb)


def test_negative_speed_path_still_carries_threshold():
    """既有 B11 速度路径（>50m/s）payload 为超集：新增 threshold 不破坏旧断言。"""
    sim = lulusim.Sim(_arm_scene())
    m, d, qa, da = _free_dof(sim)
    d.qvel[da:da + 3] = [120.0, 0.0, 0.0]
    sim.step(1)
    w = _warns(sim.read_state().events)
    assert w
    p = w[0]["payload"]
    assert {"body", "disp_m", "speed_mps", "hint"} <= set(p)
    assert p["speed_mps"] > 50.0
    assert p["threshold"]["speed_mps"] == pytest.approx(50.0)
    assert any(v["kind"] == "speed" and v["measured"] > v["threshold"]
               for v in p["violations"])


# ---------------------------------------------------------------- 正向对照（0 告警）
def test_positive_normal_run_zero_warning():
    """对照：正常臂场景（含抓取位姿机动）400 步 0 告警，防误报。"""
    sim = lulusim.Sim(_arm_scene())
    sim.step(400)
    assert _warns(sim.read_state().events) == []


def test_positive_normal_motion_within_bounds_zero_warning():
    """对照（防机动段正常大速度误判）：自由体 2m/s 场内滑行（<50m/s 阈值、
    bounds 内）→ 0 告警。"""
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005))
    s.add_ground()
    s.add_object("cube", pos=(-1.5, 0.0, 0.02), mass=0.06, on="ground")
    sim = lulusim.Sim(s)
    m, d, qa, da = _free_dof(sim)
    d.qvel[da:da + 2] = [2.0, 0.0]
    all_ev = []
    for _ in range(60):
        sim.step(1)
        all_ev += sim.read_state().events
    assert _warns(all_ev) == []


# ---------------------------------------------------------------- 可配置：翻转判定
def test_set_sanity_thresholds_flips_verdict_same_injection():
    """阈值可配置：同一次越界注入，改阈值后判定翻转（可配置=真生效）。"""
    sim = lulusim.Sim(_arm_scene())
    m, d, qa, _ = _free_dof(sim)
    # 注入 z = 5.0：默认 zmax=3.0 → 报
    d.qpos[qa + 2] = 5.0
    sim.step(1)
    assert _warns(sim.read_state().events), "默认阈值下应报"
    # 抬 headroom → zmax 变为 摆高 0.22 + 3.0 以上；显式给大界 → 同注入不再报
    new = sim.set_sanity_thresholds(bounds=(-10, 10, -10, 10, -1, 100))
    assert new["bounds_explicit"] is True and new["bounds"][5] == 100.0
    sim.step(1)
    assert _warns(sim.read_state().events) == [], "阈值放大后应不报（配置未生效=FAIL）"
    # 换回自动推导（bounds=None）：z=5.0 仍 > zmax → 再报
    back = sim.set_sanity_thresholds(bounds=None)
    assert back["bounds_explicit"] is False
    sim.step(1)
    assert _warns(sim.read_state().events), "恢复自动推导后应再报"


def test_scene_sanity_thresholds_configurable_at_scene_level():
    """场景级配置 Scene(sanity=...)：显式 bounds 字面使用（不叠加 margin）。"""
    s = _arm_scene(bounds=(-0.5, 0.5, -0.5, 0.5, 0.0, 0.5))
    sim = lulusim.Sim(s)
    th = sim.sanity_thresholds
    assert th["bounds"] == [-0.5, 0.5, -0.5, 0.5, 0.0, 0.5]
    assert th["bounds_explicit"] is True
    # cube 初始在 (0.45,0.35,0.02) 仍在界内；注入 x=0.6 → 越界报
    m, d, qa, _ = _free_dof(sim)
    d.qpos[qa] = 0.6
    sim.step(1)
    assert _warns(sim.read_state().events), "显式 bounds 越界未报（可配置未生效）"


def test_sanity_threshold_validation_negative():
    """负向：bounds 形状错/倒置、disp≤0 → ValueError；未知键 → NameNotFoundError 带可用键。"""
    with pytest.raises(ValueError):
        lulusim.SanityThresholds(bounds=(0, 1, 0, 1, 0))
    with pytest.raises(ValueError):
        lulusim.SanityThresholds(bounds=(1, 0, 0, 1, 0, 1))
    with pytest.raises(ValueError):
        lulusim.SanityThresholds(disp_m=0.0)
    sim = lulusim.Sim(_arm_scene())
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        sim.set_sanity_thresholds(no_such_key=1)
    for k in ("enabled", "disp_m", "speed_mps", "bounds", "bounds_margin_m",
              "headroom_m"):
        assert k in str(ei.value), f"可用键 {k} 未列出（B9 纪律）"


def test_margin_changes_resolved_bounds():
    """bounds_margin_m 改变解析 bounds（场景自动推导即生效）。"""
    sim = lulusim.Sim(_arm_scene())
    b0 = sim.sanity_thresholds["bounds"]
    new = sim.set_sanity_thresholds(bounds_margin_m=2.5)
    assert new["bounds"][1] == pytest.approx(b0[1] + 1.5)
    assert new["bounds"][1] == pytest.approx(7.5)


def test_disabled_silences_warnings_explicitly():
    """enabled=False 显式关闭（用户主动关，不是默认静默）。"""
    s = _arm_scene(enabled=False)
    sim = lulusim.Sim(s)
    assert sim.sanity_thresholds["enabled"] is False
    m, d, qa, _ = _free_dof(sim)
    d.qpos[qa + 2] = 40.0
    sim.step(1)
    assert _warns(sim.read_state().events) == []


# ---------------------------------------------------------------- 日志双值并排
def test_warning_log_prints_measured_and_threshold_side_by_side(caplog):
    sim = lulusim.Sim(_arm_scene())
    m, d, qa, _ = _free_dof(sim)
    zmax = sim.sanity_thresholds["bounds"][5]
    d.qpos[qa + 2] = zmax + 3.0
    with caplog.at_level(logging.WARNING, logger="lulusim.sanity"):
        sim.step(1)
    msgs = [r.getMessage() for r in caplog.records if "solver_warning" in r.getMessage()]
    assert msgs, "未产生日志告警（G/L2 日志双值并排 FAIL）"
    line = msgs[0]
    assert "实测" in line and "阈值" in line
    assert f"{zmax + 3.0:.4g}" in line and f"{zmax:.4g}" in line


# ---------------------------------------------------------------- 双后端同判定
def test_simplecore_same_detection():
    """SimpleCore 走同一 core.sanity 判定（不写第二套）：自由体越界必报。"""
    s = lulusim.Scene()
    s.add_track()
    s.add_object("b", pos=(0.0, 0.0, 1.0))
    sim = lulusim.Sim(s, engine="simplecore")   # object 触发 auto→mujoco，显式指定
    assert sim.engine_name == "simplecore"
    th = sim.sanity_thresholds
    assert th["bounds"] is not None
    b = sim._handle.impl.bodies["b"]
    # 注入越界位置（上界之外）
    b.z = th["bounds"][5] + 1.0
    sim.step(1)
    ev = sim.read_state().events
    w = _warns(ev)
    assert w, "SimpleCore 越界未收到 solver_warning（双后端判定不一致 FAIL）"
    assert w[0]["payload"]["threshold"]["bounds"][5] == pytest.approx(
        th["bounds"][5])
    # 关闭阈值（与 MuJoCo 同接口）
    sim.set_sanity_thresholds(enabled=False)
    b.z = th["bounds"][5] + 2.0
    sim.step(1)
    assert _warns(sim.read_state().events) == []


# ---------------------------------------------------------------- 场景文件存盘
def test_scene_file_roundtrip_carries_sanity(tmp_path):
    s = _arm_scene(disp_m=0.8, speed_mps=40.0, bounds_margin_m=1.5, headroom_m=2.0)
    p = s.save(tmp_path / "sn.json")
    s2 = lulusim.Scene.load(p)
    assert s2.sanity == s.sanity
    p2 = s2.save(tmp_path / "sn2.json")
    assert p.read_bytes() == p2.read_bytes()      # 序列化确定性
    # 读盘后阈值可直接用（解析 bounds 随 New scene）
    sim = lulusim.Sim(s2)
    assert sim.sanity_thresholds["disp_m"] == 0.8
    assert sim.sanity_thresholds["speed_mps"] == 40.0


# ---------------------------------------------------------------- 范围边界（可计算）
def test_resolve_bounds_math():
    """解析口径纯函数断言（无引擎）：实体 AABB 并集 + 外扩。"""
    s = lulusim.Scene()
    s.add_ground(size=2.0)
    s.add_obstacle("post", shape="cylinder", size=(0.05, 0.5), pos=(1.0, -0.5, 0.0))
    s.add_object("cube", pos=(0.3, 0.2, 0.02), mass=0.06)
    th = lulusim.SanityThresholds(bounds_margin_m=0.5, headroom_m=2.0)
    b = sanity_mod.resolve_bounds(s, th)
    # x∈[-2,2] ∪ post(1±0.05) ∪ cube → xmax=2；y∈[-2,2] 含 -0.5±0.05
    assert b[0] == pytest.approx(-2.5) and b[1] == pytest.approx(2.5)
    assert b[4] == pytest.approx(-0.5)
    zmax_ent = max(0.0, 0.5 + 0.5, 0.02 + 0.02)   # post 顶 0.5+0.5（pos 已抬升）
    assert b[5] == pytest.approx(zmax_ent + 2.0)
    # 空场景：无可推导实体 → None
    assert sanity_mod.resolve_bounds(lulusim.Scene(), th) is None
