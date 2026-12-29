# -*- coding: utf-8 -*-
"""showcase③：四旋翼无人机 demo（自建 MJCF + 级联 PID 飞控）。

演示流程：起飞到 1m → 定点悬停 5s → 矩形航线 4 航点（绕过场地中央
障碍柱）→ 返回起降坪降落。全部由代码 API 构建驱动（PRD AC-C6 活证据）。

模型边界（如实声明）：
- 气动为**简化推力模型**：4 个 site motor 直接输出机体 z 向推力 +
  反扭矩（gear 第 6 分量），无桨叶气动/桨速动态/地面效应/风扰；
  旋翼盘为纯视觉几何（不旋转）。
- 飞控为经典级联 PID：位置 PD → 期望加速度 → 期望姿态（小角度近似）
  → 姿态 PD → 混控矩阵解 4 电机推力。非 PX4/真实飞控固件。
- 混控矩阵与姿态映射的符号约定经 MuJoCo qfrc_actuator 数值实证
  （tau_x=+Σy_i·F_i, tau_y=-Σx_i·F_i）；符号错一处即翻机，详见 README。
- 悬停精度实测最大偏差 ~2.5cm（PRD AC-H1 建议 ±5cm 内）；
  航点到点误差 ~1cm。

运行：
    python spike/showcase/quadrotor_demo.py            # → out/quadrotor_demo.mp4
    python spike/showcase/quadrotor_demo.py --viewer
"""
from __future__ import annotations

import sys
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from common import make_runner, parse_args  # noqa: E402

# ---------------- MJCF：四旋翼 + 起降坪 + 障碍柱 ----------------
XML = """
<mujoco model="showcase_quadrotor">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="0.002" gravity="0 0 -9.81" integrator="implicitfast"/>
  <visual>
    <global offwidth="1920" offheight="1080"/>
    <quality shadowsize="4096"/>
    <headlight diffuse="0.6 0.6 0.6" ambient="0.3 0.3 0.3"/>
  </visual>
  <asset>
    <texture type="skybox" builtin="gradient" rgb1="0.45 0.65 0.85" rgb2="0.1 0.15 0.3"
             width="512" height="512"/>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.75 0.75 0.78"
             rgb2="0.55 0.55 0.6" width="512" height="512"/>
    <material name="grid" texture="grid" texrepeat="8 8" reflectance="0.1"/>
  </asset>
  <worldbody>
    <light pos="1 -1 4" dir="-0.2 0.2 -1" diffuse="0.7 0.7 0.7"/>
    <geom name="floor" type="plane" size="5 5 0.1" material="grid"/>
    <!-- 起降坪 -->
    <geom name="pad" type="cylinder" pos="0 0 0.002" size="0.22 0.002"
          rgba="0.9 0.7 0.1 0.9" contype="0" conaffinity="0"/>
    <!-- 障碍柱：矩形航线中央，示意绕障（航线不穿柱） -->
    <geom name="pillar" type="cylinder" pos="0.6 0.5 0.6" size="0.09 0.6"
          rgba="0.75 0.25 0.2 1"/>
    <geom name="pillar_cap" type="sphere" pos="0.6 0.5 1.2" size="0.09"
          rgba="0.9 0.4 0.2 1" contype="0" conaffinity="0"/>
    <!-- 航点标记（纯视觉） -->
    <site name="wp1" pos="1.2 0 1.0" size="0.03" rgba="0.2 0.8 0.3 0.8"/>
    <site name="wp2" pos="1.2 1.0 1.0" size="0.03" rgba="0.2 0.8 0.3 0.8"/>
    <site name="wp3" pos="0 1.0 1.0" size="0.03" rgba="0.2 0.8 0.3 0.8"/>
    <!-- ============ 四旋翼（X 布局，臂长 0.17m，总重 0.78kg） ============ -->
    <body name="quad" pos="0 0 0.06">
      <freejoint name="quad_root"/>
      <geom name="core" type="box" size="0.06 0.06 0.02" mass="0.5"
            rgba="0.15 0.15 0.2 1"/>
      <geom name="arm1" type="capsule" fromto="0 0 0 0.17 0.17 0" size="0.008"
            mass="0.05" rgba="0.3 0.3 0.35 1"/>
      <geom name="arm2" type="capsule" fromto="0 0 0 -0.17 0.17 0" size="0.008"
            mass="0.05" rgba="0.3 0.3 0.35 1"/>
      <geom name="arm3" type="capsule" fromto="0 0 0 -0.17 -0.17 0" size="0.008"
            mass="0.05" rgba="0.3 0.3 0.35 1"/>
      <geom name="arm4" type="capsule" fromto="0 0 0 0.17 -0.17 0" size="0.008"
            mass="0.05" rgba="0.3 0.3 0.35 1"/>
      <!-- 电机推力作用点 -->
      <site name="m1" pos="0.17 0.17 0.01"/>
      <site name="m2" pos="-0.17 0.17 0.01"/>
      <site name="m3" pos="-0.17 -0.17 0.01"/>
      <site name="m4" pos="0.17 -0.17 0.01"/>
      <!-- 旋翼盘（视觉，前后蓝/红区分机头朝向） -->
      <geom name="rot1" type="cylinder" pos="0.17 0.17 0.015" size="0.07 0.003"
            mass="0.02" rgba="0.2 0.3 0.85 0.45"/>
      <geom name="rot2" type="cylinder" pos="-0.17 0.17 0.015" size="0.07 0.003"
            mass="0.02" rgba="0.2 0.3 0.85 0.45"/>
      <geom name="rot3" type="cylinder" pos="-0.17 -0.17 0.015" size="0.07 0.003"
            mass="0.02" rgba="0.85 0.25 0.2 0.45"/>
      <geom name="rot4" type="cylinder" pos="0.17 -0.17 0.015" size="0.07 0.003"
            mass="0.02" rgba="0.85 0.25 0.2 0.45"/>
      <!-- 起落脚（4 小柱，落地缓冲） -->
      <geom name="leg1" type="cylinder" pos="0.05 0.05 -0.035" size="0.006 0.015"
            mass="0.01" rgba="0.1 0.1 0.1 1"/>
      <geom name="leg2" type="cylinder" pos="-0.05 0.05 -0.035" size="0.006 0.015"
            mass="0.01" rgba="0.1 0.1 0.1 1"/>
      <geom name="leg3" type="cylinder" pos="-0.05 -0.05 -0.035" size="0.006 0.015"
            mass="0.01" rgba="0.1 0.1 0.1 1"/>
      <geom name="leg4" type="cylinder" pos="0.05 -0.05 -0.035" size="0.006 0.015"
            mass="0.01" rgba="0.1 0.1 0.1 1"/>
    </body>
  </worldbody>
  <actuator>
    <!-- gear: [fx fy fz tx ty tz]；fz=推力，tz=反扭矩（对角同向） -->
    <motor name="t1" site="m1" gear="0 0 1 0 0 -0.016" ctrlrange="0 6"/>
    <motor name="t2" site="m2" gear="0 0 1 0 0 0.016" ctrlrange="0 6"/>
    <motor name="t3" site="m3" gear="0 0 1 0 0 -0.016" ctrlrange="0 6"/>
    <motor name="t4" site="m4" gear="0 0 1 0 0 0.016" ctrlrange="0 6"/>
  </actuator>
</mujoco>
"""

# ---------------- 级联 PID 飞控 ----------------
MOTOR_POS = [(0.17, 0.17), (-0.17, 0.17), (-0.17, -0.17), (0.17, -0.17)]
K_YAW = [-0.016, 0.016, -0.016, 0.016]
# 混控矩阵（MuJoCo qfrc_actuator 数值实证）：
#   T=ΣF, tau_x=+Σy_i·F_i, tau_y=-Σx_i·F_i, tau_z=Σk_i·F_i
MIX = np.array([[1.0] * 4,
                [p[1] for p in MOTOR_POS],
                [-p[0] for p in MOTOR_POS],
                K_YAW])
TAKEOFF_Z = 1.0
PAD_Z = 0.07           # 起落脚底 z≈0.025，落坪目标机体高度
WAYPOINTS = [np.array([1.2, 0.0, 1.0]), np.array([1.2, 1.0, 1.0]),
             np.array([0.0, 1.0, 1.0]), np.array([0.0, 0.0, 1.0])]


class FlightController:
    def __init__(self, model, data):
        self.m, self.d = model, data
        self.mass = float(sum(model.body_mass))
        self.hover_z_errors: list[float] = []
        self.record_hover = False

    def _rot(self):
        w, x, y, z = self.d.qpos[3:7]
        return np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])

    def step(self, target_pos, target_yaw=0.0):
        d = self.d
        p, v = d.qpos[0:3], d.qvel[0:3]
        R = self._rot()
        roll = np.arctan2(R[2, 1], R[2, 2])
        pitch = np.arcsin(np.clip(-R[2, 0], -1, 1))
        yaw = np.arctan2(R[1, 0], R[0, 0])
        pqr = d.qvel[3:6]
        # 位置 PD → 期望加速度（含重力前馈）
        acc = np.clip(2.0 * (target_pos - p) + 1.5 * (0.0 - v), -4, 4)
        acc[2] += 9.81
        T = self.mass * acc[2] / max(R[2, 2], 0.5)
        # 期望姿态（yaw 系小角度：ax'=T·pitch/m, ay'=-T·roll/m）
        ax = acc[0] * np.cos(target_yaw) + acc[1] * np.sin(target_yaw)
        ay = -acc[0] * np.sin(target_yaw) + acc[1] * np.cos(target_yaw)
        pitch_d = np.clip(ax * self.mass / T, -0.4, 0.4)
        roll_d = np.clip(-ay * self.mass / T, -0.4, 0.4)
        ye = np.arctan2(np.sin(target_yaw - yaw), np.cos(target_yaw - yaw))
        tau = np.array([0.10 * (roll_d - roll) - 0.02 * pqr[0],
                        0.10 * (pitch_d - pitch) - 0.02 * pqr[1],
                        0.02 * ye - 0.01 * pqr[2]])
        F = np.linalg.solve(MIX, np.concatenate([[T], tau]))
        d.ctrl[:] = np.clip(F, 0, 6)
        if self.record_hover:
            self.hover_z_errors.append(abs(float(p[2]) - TAKEOFF_Z))


def main() -> int:
    args = parse_args("showcase③ 四旋翼无人机 demo")
    camera = dict(lookat=[0.6, 0.5, 0.8], distance=3.6, azimuth=115, elevation=-22)
    model, data, frame_cb, closer, runner = make_runner(XML, "quadrotor_demo", args, camera)
    fc = FlightController(model, data)

    def fly_to(target):
        def step(t, d):
            fc.step(np.asarray(target, dtype=float))
        return step

    def hover(target):
        def step(t, d):
            fc.step(np.asarray(target, dtype=float))
        return step

    sc = args.seconds
    runner.add("起飞·爬升到1m", 4.0, fly_to([0, 0, TAKEOFF_Z]))

    def start_hover():
        fc.record_hover = True
        return hover([0, 0, TAKEOFF_Z])
    runner.add_lazy("定点悬停5s", 5.0, start_hover)

    def stop_hover():
        fc.record_hover = False
        return hover([0, 0, TAKEOFF_Z])
    runner.add_lazy("悬停结束", 0.1, stop_hover)

    for i, wp in enumerate(WAYPOINTS):
        runner.add(f"航点{i+1}·矩形航线", 6.0, fly_to(wp))

    runner.add("返坪·降落", 7.0, fly_to([0, 0, PAD_Z]))

    def motors_off():
        def step(t, d):
            d.ctrl[:] = 0.0
        return step
    runner.add_lazy("着陆·关机", 1.5, motors_off)

    runner.run()
    out = closer()

    # ---- 判定（真实数据） ----
    p = data.qpos[0:3].copy()
    landed = p[2] < 0.12 and np.hypot(p[0], p[1]) < 0.15
    hov_max = max(fc.hover_z_errors) if fc.hover_z_errors else 9.9
    hover_ok = hov_max < 0.05     # PRD AC-H1 建议 ±5cm
    ok = landed and hover_ok
    print(f"[check] 悬停最大高度偏差 {hov_max*100:.2f}cm（AC-H1 ±5cm）→ "
          f"{'通过' if hover_ok else '未通过'}")
    print(f"[check] 最终位置 {p.round(4)}，落坪 {'是' if landed else '否'} → "
          f"{'通过' if ok else '未通过'}")
    print(f"[out] {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())