# -*- coding: utf-8 -*-
"""V1 quad preset（D2 门禁项）：MuJoCo 真动力学四旋翼 + 悬停/航点闭环 + live。

判据锚点（docs/v1-release-plan.md §5-R1 冻结）：
  - preset_scene("quad") 返回 MuJoCo 四旋翼场景（thruster 执行器 + 姿态可读）；
  - python -m lulusim.live --preset quad 一条命令能起；
  - Sim(preset_scene("quad")).run(seconds=5) 无异常；
  - 悬停判定可用（±5cm，AC-H1；yan-api T3 实测 2.10cm 同源口径）；
  - 单测（含负向）——本文件。

混控/参数（与 assets/quad_platform.xml 一致，可查询 QuadController.verify_against）：
  mass=0.82kg → hover≈2.011 N/电机；X 布局 arm=0.17m、k_yaw=0.016、上限 6N。
"""
import json
import time
import urllib.request

import numpy as np
import pytest

import lulusim
from lulusim.core.types import Scene
from lulusim.live import PRESETS, LiveServer, preset_scene
from lulusim.tasks.quad import QuadController, QuadParams


# ---------------------------------------------------------------- 场景/资产面
def test_quad_preset_registered():
    assert "quad" in PRESETS
    s = preset_scene("quad")
    kinds = {e.name: e.kind for e in s.entities}
    assert kinds["drone"] == "robot"
    assert s.get("drone").asset_id == "quad"
    assert s.get("drone").params.get("gravcomp") is False   # 无人机必须受重力
    sim = lulusim.Sim(s)
    assert sim.engine_name == "mujoco"                      # auto 路由 R1 规则
    assert sim.physics_dt == pytest.approx(0.002)


def test_quad_scene_message_shape():
    """scene 消息：drone body 带可见 primitive geom（不踩 track b7 坑）、无 mesh。"""
    sim = lulusim.Sim(preset_scene("quad"))
    msg = sim.scene_message()
    assert msg["revision"] >= 1
    drone = next(b for b in msg["bodies"] if b["name"] == "drone/drone")
    assert len(drone["geoms"]) >= 13          # core+4臂+4桨盘+4脚
    shapes = {g["kind"] for g in drone["geoms"]}
    assert shapes <= {"box", "capsule", "cylinder"}
    assert all(g["mesh"] is None for g in drone["geoms"])
    assert msg["assets"] == []                # 纯 primitive：浏览器零 GLB 加载
    assert any("drone_free.x" in k for k in msg["qpos_layout"])
    assert any("drone_free.qw" in k for k in msg["qpos_layout"])


def test_quad_run_5s_no_exception_and_frames():
    """R1 判据：Sim(preset_scene('quad')).run(seconds=5) 无异常 + 帧产出。"""
    sim = lulusim.Sim(preset_scene("quad"))
    sim.run(seconds=5)
    st = sim.read_state()
    assert st.sim_time == pytest.approx(5.0, abs=0.01)
    assert st.qpos.shape == (7,)
    assert np.all(np.isfinite(st.qpos)) and np.all(np.isfinite(st.qvel))
    # 未施加指令 → 自由落体触地（起落脚撑在坪面）：资产内置 +0.06 抬升，
    # 脚底=body z-0.05；pad 顶 0.004 → 静置 z≈0.054
    assert st.xfrc[1][2] == pytest.approx(0.054, abs=0.01)


# ---------------------------------------------------------------- 悬停/航点
def test_quad_hover_convergence_under_5cm():
    """起飞→1m 定点悬停 5s：最大高度偏差 < 5cm（AC-H1；T3 实测 2.10cm 同源）。"""
    sim = lulusim.Sim(preset_scene("quad"))
    qc = QuadController(sim.robot("drone"))
    dt4 = 4 * sim.physics_dt
    n_climb = int(4.0 / dt4)
    for i in range(n_climb):                      # 爬升段不判
        qc.step([0.0, 0.0, 1.0])
        sim.step(4)
    for i in range(int(5.0 / dt4)):               # 悬停段记录
        qc.step([0.0, 0.0, 1.0], record_hover=True)
        sim.step(4)
    err = np.array(qc.hover_z_errors)
    assert err.max() < 0.05, f"悬停最大偏差 {err.max()*100:.2f}cm ≥ 5cm"
    # 姿态可读 + 水平漂移有界
    p = np.array(qc.r.get_pose()["pos"])
    assert np.hypot(p[0], p[1]) < 0.02
    q = qc.r.get_pose()["quat"]
    assert abs(q[0]) > 0.99                       # 基本水平（qw 主导）


def test_quad_waypoints_rectangle_reached():
    """矩形航线 3 航点：每点到位误差 < 2cm（showcase③ 实测 ~1cm 同源）。"""
    sim = lulusim.Sim(preset_scene("quad"))
    qc = QuadController(sim.robot("drone"))
    dt4 = 4 * sim.physics_dt
    for w in [[0, 0, 1.0]]:
        for _ in range(int(4.0 / dt4)):
            qc.step(w)
            sim.step(4)
    for w in [[1.2, 0.0, 1.0], [1.2, 1.0, 1.0], [0.0, 1.0, 1.0]]:
        for _ in range(int(6.0 / dt4)):
            qc.step(w)
            sim.step(4)
        p = np.array(qc.r.get_pose()["pos"])
        assert np.linalg.norm(p - np.array(w)) < 0.02, f"航点 {w} 未达：{p}"


def test_quad_events_channel_clean_and_alive():
    """严过关口径：全流程循环收 events=0 solver_warning + 活通道防永真自检。

    排空式通道（read_state().events 读一次即清）——循环收才是真 0；
    自检：同会话把 disp_m 收到 1e-4 必须立刻报（通道死掉测不出）。
    """
    sim = lulusim.Sim(preset_scene("quad"))
    qc = QuadController(sim.robot("drone"))
    dt4 = 4 * sim.physics_dt
    ev = []
    for _ in range(int(6.0 / dt4)):
        qc.step([0.4, 0.2, 0.9])
        sim.step(4)
        ev += list(sim.read_state().events)
    assert [e for e in ev if e["kind"] == "solver_warning"] == []
    # 活通道自检：阈值收紧 → 立刻报
    sim.set_sanity_thresholds(disp_m=1e-4, speed_mps=1e-4)
    sim.step(10)
    ev2 = list(sim.read_state().events)
    assert any(e["kind"] == "solver_warning" for e in ev2), "sanity 通道失效（永真假 0）"


# ---------------------------------------------------------------- 负向面
def test_quad_motors_off_freefall_negative():
    """N1 对照：推力=0 → 受重力下坠（gravcomp 关闭生效证明）+ 无 NaN + 落地静停。"""
    s = Scene()
    s.add_ground(size=5.0)
    s.add_quad("drone", pos=(0.0, 0.0, 1.0))
    sim = lulusim.Sim(s)
    sim.robot("drone").set_ctrl({"t1": 0.0, "t2": 0.0, "t3": 0.0, "t4": 0.0})
    sim.step(100)                                 # 0.2s
    z1 = float(sim.read_state().qpos[2])
    # 资产内置 +0.06 抬升 → 放置 z=1.0 起点 qpos 1.06；自由落体 0.2s：
    # Δz ≈ ½·9.81·0.04 = 0.196 → z ≈ 0.864（隐式积分容差）
    assert z1 == pytest.approx(1.06 - 0.5 * 9.81 * 0.04, abs=0.03)
    sim.step(2500)                                # 落地
    st = sim.read_state()
    assert np.isfinite(st.qpos).all() and np.isfinite(st.qvel).all()
    assert st.qpos[2] == pytest.approx(0.05, abs=0.011)    # 起落脚撑地（裸地面）
    assert abs(float(st.qvel[2])) < 0.05


def test_quad_thrust_clamp_observable():
    """N2 可观测 clamp：set_ctrl 超上限（10N）→ ctrl 读回 6N（state.ctrl 即证据）。

    API-033 终裁①（显式例外锁）：clamp **不产生 event**——超程后多帧步进、
    排空式循环读 events 必须恒 0。防将来有人「好心」加逐帧 clamp 告警：
    外环 125Hz × 4 电机饱和 = bounds 洪水同型（yan-api T3' 1500+ 条实证）。
    可观测证据口径 = ack 回显请求值 vs state.ctrl 实际值差值，非事件。
    """
    sim = lulusim.Sim(preset_scene("quad"))
    r = sim.robot("drone")
    r.set_ctrl({"t1": 10.0, "t2": -3.0, "t3": 2.0, "t4": 2.0})
    got = r.get_ctrl()
    assert got["t1"] == pytest.approx(6.0)        # ctrlrange 上限 clamp（G6）
    assert got["t2"] == pytest.approx(0.0)        # 下限 clamp
    st = sim.read_state()
    assert st.ctrl[0] == pytest.approx(6.0)       # 每帧 state.ctrl 可见（非静默）
    # ——API-033 锁：饱和状态下步进，循环排空读 events 恒 0（含首轮已读）
    for _ in range(30):
        sim.step(1)
        assert sim.read_state().events == [], (
            "API-033 显式例外回归：ctrl clamp 产生了事件（裁决=静默截断，"
            "读回校验走 get_ctrl/state.ctrl）")
    # 活通道反证（防本断言永真）：同场景收紧 disp_m 阈值→必须有事件通道在报
    sim.set_sanity_thresholds(disp_m=1e-4)
    r.set_ctrl({"t1": 0.0, "t2": 0.0, "t3": 0.0, "t4": 0.0})
    sim.step(10)
    drained = []
    for _ in range(5):
        drained += sim.read_state().events
    assert drained, "活通道自检失效：events 通道本身不通，上面的 0 无意义"


def test_quad_bad_actuator_name_lists_available():
    sim = lulusim.Sim(preset_scene("quad"))
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        sim.robot("drone").set_ctrl({"t9": 1.0})
    assert "t1" in str(ei.value)


def test_quad_scene_save_load_roundtrip(tmp_path):
    """add_quad 走 robot 实体：场景文件存盘→读盘→可跑（契约 §0.5 id 稳定）。"""
    s = preset_scene("quad")
    ids = {e.name: e.id for e in s.entities}
    p = s.save(tmp_path / "quad.scene.json")
    s2 = Scene.load(p)
    assert {e.name: e.id for e in s2.entities} == ids
    sim2 = lulusim.Sim(s2)
    sim2.run(seconds=1)
    assert sim2.read_state().sim_time == pytest.approx(1.0, abs=0.01)


# ---------------------------------------------------------------- live 集成
def test_live_quad_server_frames_and_set_ctrl_flight():
    """R1 判据：--preset quad 能起服务 + WS 出 scene/state + set_ctrl 飞起来。"""
    sim = lulusim.Sim(preset_scene("quad"))
    srv = LiveServer(sim, port=0).start()
    try:
        doc = json.load(urllib.request.urlopen(srv.health_url, timeout=5))
        assert doc["presets"] == list(PRESETS) and "quad" in doc["presets"]
        assert doc["engine"] == "mujoco"
        import websockets.sync.client as wsc
        with wsc.connect(srv.url) as ws:
            scene = json.loads(ws.recv())
            assert scene["type"] == "scene"
            st0 = json.loads(ws.recv())
            assert st0["type"] == "state" and len(st0["qpos"]) == 7
            z0 = float(st0["xfrc"][7:14][2])
            mg4 = 0.82 * 9.81 / 4.0
            ws.send(json.dumps({"type": "cmd", "cmd": "set_ctrl", "id": "x1",
                                "robot": "drone",
                                "target": {"t1": mg4 * 1.3, "t2": mg4 * 1.3,
                                           "t3": mg4 * 1.3, "t4": mg4 * 1.3}}))
            ack = None
            t_deadline = time.monotonic() + 5.0
            while ack is None and time.monotonic() < t_deadline:
                m = json.loads(ws.recv())     # ticker 广播帧与 ack 到达有竞争
                if m.get("type") == "ack":
                    ack = m
            assert ack is not None and ack["ok"] is True
            t_end = time.monotonic() + 1.5
            last = None
            while time.monotonic() < t_end:
                try:
                    last = json.loads(ws.recv())
                except TimeoutError:              # pragma: no cover
                    break
            assert last is not None and last["seq"] > st0["seq"]
            z1 = float(last["xfrc"][7:14][2])
            assert z1 > z0 + 0.2, f"30% 超额推力 1.5s 应爬升：z {z0}->{z1}"
            # 30% 过推（≈3.9N）< 全推 6N 上限 → 不触发 clamp；且爬升段无 NaN
            assert np.isfinite(np.array(last["qpos"])).all()
    finally:
        srv.stop()


def test_quad_gravcomp_not_applied():
    """B7 例外回归：quad 不放 gravcomp（臂类仍默认开——add_object 臂场景不回归）。"""
    sim = lulusim.Sim(preset_scene("quad"))
    assert sim.robot("drone").get_gravcomp() == {"drone": 0.0}
