# -*- coding: utf-8 -*-
"""a2 SimpleCore 后端验收：T1 循迹同判据 + B2 bounds + 协议锚点 + 负向。

确定性口径确认（批复④）：与 spike 基准同参数同种子，轨迹逐比特一致
（对照 tests/spike/trk_run 的 TRK 基准数值口径）。
"""
import math

import numpy as np
import pytest

import lulusim
from lulusim.backends.simplecore import Track, rounded_rect_track


# ---------------------------------------------------------------- B2
def test_b2_bounds_auto_derived():
    t = Track(straight_len=1.6, radius=0.4)
    xmin, xmax, ymin, ymax = t.bounds
    h = 1.6 / 2 + 0.4
    assert xmin == pytest.approx(-(h + t.margin))
    assert xmax == pytest.approx(h + t.margin)
    assert ymin == pytest.approx(-(0.4 + t.margin))
    assert ymax == pytest.approx(0.4 + t.margin)
    # 几何变化 → bounds 跟着变（B2 缺陷根因：手算易出界误判）
    t2 = Track(straight_len=3.0, radius=0.8)
    assert t2.bounds[1] > t.bounds[1]


def test_b2_explicit_bounds_respected():
    t = Track(bounds=(-1, 1, -1, 1))
    assert t.bounds == (-1, 1, -1, 1)
    t.bounds = None                      # 撤销显式 → 回自动
    assert t.bounds[1] > 1


def test_spike_default_bounds_compatible():
    """spike 默认 Track() 的 bounds 语义（-2,2,-1.5,1.5）：margin=0.5 自动推导
    对默认参数给出 (-2.0,2.0,-1.0,1.0)——y 向与 spike 手填 (-1.5,1.5) 不同。
    这里如实断言新口径（几何+margin），spike 兼容通过显式 bounds 达成。"""
    t = rounded_rect_track()
    assert t.bounds == (-2.0, 2.0, -1.0, 1.0)


# ---------------------------------------------------------------- T1 等价
def _run_t1(noise=0.0, seed=42):
    """T1 同判据（user-tests/t1_line_follow.py 移植到平台 API，控制律不变）。"""
    scene = lulusim.Scene()
    scene.add_track(straight_len=1.6, radius=0.4, line_width=0.025)
    scene.add_car("car", x=0.0, y=-0.4, yaw=0.0)
    scene.mount_sensor("gray", "gray5", owner="car", n=5, noise_std=noise, seed=seed)
    sim = lulusim.Sim(scene, seed=seed)
    assert sim.engine_name == "simplecore"

    sess = sim._handle.impl
    track, car = sess.track, sess.cars["car"]
    lap = track.lap_length
    _, _, s_prev = track.nearest_centerline_point(car.x, car.y)
    progress = 0.0
    KP, KI, KD = 200.0, 40.0, 6.0
    base_w = 0.32 / car.p.wheel_radius
    integ, e_prev, u_prev = 0.0, 0.0, 0.0
    lateral = (np.arange(5) - 2.0) * car.p.sensor_spacing
    max_dev, t_finish = 0.0, None
    traj = []
    for k in range(int(60.0 / 0.005)):
        if k % 2 == 0:
            g = np.array(sim.read_sensor("gray5"))
            dark = 1.0 - g
            wsum = float(dark.sum())
            if wsum > 0.3:
                e = float(dark @ lateral) / wsum
                integ = np.clip(integ + e * 0.01, -0.05, 0.05)
                deriv = (e - e_prev) / 0.01
                u = float(np.clip(KP * e + KI * integ + KD * deriv, -8.0, 8.0))
                e_prev, u_prev = e, u
                wl, wr = base_w - u, base_w + u
            else:
                u = float(np.clip(u_prev * 1.3, -9.0, 9.0))
                u_prev = u
                wl, wr = 0.5 * base_w - u, 0.5 * base_w + u
            sim.command("car", "wheels", wl=wl, wr=wr)
        sim.step()
        dev = track.centerline_distance(car.x, car.y)
        max_dev = max(max_dev, dev)
        _, _, s = track.nearest_centerline_point(car.x, car.y)
        ds = s - s_prev
        if ds < -lap / 2:
            ds += lap
        elif ds > lap / 2:
            ds -= lap
        progress += ds
        s_prev = s
        traj.append((car.x, car.y, car.theta, car.wl, car.wr))
        if progress >= lap - 0.01 and t_finish is None:
            t_finish = sim.time
            break
    return t_finish, max_dev, sess.world.out_of_bounds, np.array(traj)


def test_t1_line_follow_pass():
    t_finish, max_dev, oob, _ = _run_t1()
    assert t_finish is not None, "60s 未完赛"
    assert max_dev <= 0.0125, f"最大离线偏差 {max_dev*1000:.2f}mm > 12.5mm"
    assert not oob
    # spike 基准量级（qa_trk_results seed42: 16.49s / 6.77mm）
    assert 14.0 < t_finish < 20.0


def test_t1_determinism_bitwise():
    """同种子两次运行轨迹比特级一致（a6 苏算子确定性框架的库侧前提）。"""
    _, _, _, traj1 = _run_t1(noise=0.05, seed=7)
    _, _, _, traj2 = _run_t1(noise=0.05, seed=7)
    assert traj1.tobytes() == traj2.tobytes()


# ---------------------------------------------------------------- 协议锚点
def test_xfrc_world_slot():
    """锚点 1：xfrc 长度=7×bodies 且首槽位 world 恒等位姿（SimpleCore 补槽）。"""
    scene = lulusim.Scene()
    scene.add_track()
    scene.add_car("c")
    scene.add_object("b", pos=(0.5, 0.5, 1.0))
    sim = lulusim.Sim(scene, engine="simplecore")   # 显式：object 触发 auto→mujoco
    msg = sim.scene_message()
    snap = sim.snapshot()
    assert len(snap["xfrc"]) == 7 * len(msg["bodies"])
    assert snap["xfrc"][:7] == [0, 0, 0, 1, 0, 0, 0]
    assert msg["bodies"][0] == {"id": 0, "name": "world", "parent": None,
                                "geoms": [], "joint": None}


def test_layouts_match_arrays():
    scene = lulusim.Scene()
    scene.add_track()
    scene.add_car("c")
    scene.add_object("b", pos=(0, 0, 1))
    sim = lulusim.Sim(scene, engine="simplecore")
    msg = sim.scene_message()
    snap = sim.snapshot()
    assert len(snap["qpos"]) == len(msg["qpos_layout"])
    assert len(snap["qvel"]) == len(msg["qvel_layout"])


# ---------------------------------------------------------------- 负向
def test_negative_unknown_command_target():
    scene = lulusim.Scene()
    scene.add_track()
    scene.add_car("c")
    sim = lulusim.Sim(scene)
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        sim.command("ghost", "wheels", wl=1, wr=1)
    assert "c" in str(ei.value)          # 可用名列表


def test_negative_robot_on_simplecore():
    scene = lulusim.Scene()
    scene.place_robot("so101", "arm")
    with pytest.raises(lulusim.CapabilityError):
        lulusim.Sim(scene, engine="simplecore")


def test_negative_capability_calls():
    scene = lulusim.Scene()
    scene.add_track()
    scene.add_car("c")
    sim = lulusim.Sim(scene)
    with pytest.raises(lulusim.CapabilityError):
        sim._backend.raycast(sim._handle, (0, 0, 1), (0, 0, -1))
    with pytest.raises(lulusim.CapabilityError):
        sim._backend.render_rgb(sim._handle, "cam")
    with pytest.raises(lulusim.CapabilityError):
        sim._backend.edit_scene(sim._handle, [])


def test_auto_routing_rules():
    """批复①a：路由确定性可查询（R1–R3）。"""
    s1 = lulusim.Scene()
    assert lulusim.Sim(s1).engine_name == "simplecore"          # R3
    s2 = lulusim.Scene()
    s2.add_track(); s2.add_car("c")
    assert lulusim.Sim(s2).engine_name == "simplecore"          # R2
    s3 = lulusim.Scene()
    s3.add_ground(); s3.place_robot("so101", "arm")
    assert lulusim.Sim(s3).engine_name == "mujoco"              # R1