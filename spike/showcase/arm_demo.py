# -*- coding: utf-8 -*-
"""showcase①：多关节机械臂桌面抓放 demo（自建 4 关节臂 + 平行夹爪 MJCF）。

演示流程：关节空间运动（左右巡检姿态）→ 接近物块 → 下降 → 夹爪闭合抓取
        → 提升 → 搬运 → 放置到目标区 → 张开释放 → 归位。

模型边界（如实）：
- 自建 4 关节臂（基座 yaw + 肩/肘/腕 pitch）+ 高基座立柱，非 UR5e/xArm7
  真模型——避免 Menagerie 资产网络下载依赖；几何/惯量为演示量级。
- 夹爪复用 spike③ 已验证结构：两指对称 slide + equality 镜像 +
  noslip_iterations=20 抗蠕滑；指尖宽度收窄至 ±12mm 适配 40mm 物块。
- 抓取位姿用解析逆解（平面 2R + 腕部保持竖直），非通用 IK 求解器。
- 真实调参记录（详见 README）：
  ① MJCF 默认角度单位是「度」，必须显式 <compiler angle="radian">，
    否则弧度限位被当度数解释，关节被锁死；
  ② 初始姿态必须收拢（HOME），若从零位直冲伸展目标，暂态过冲会
    甩指尖击飞物块（实测 t≈0.14s 被击飞）；
  ③ 高基座（肩 z=0.50）+ 高桌（台面 0.40）避免大臂/肘与桌沿碰撞；
  ④ fore↔夹爪近邻自碰撞用 contact exclude 豁免（刚体装配紧邻）。

运行：
    python spike/showcase/arm_demo.py            # 离屏渲染 → out/arm_demo.mp4
    python spike/showcase/arm_demo.py --viewer   # 交互窗口（拖动视角）
"""
from __future__ import annotations

import sys
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from common import make_runner, parse_args, smooth, lerp  # noqa: E402

# ---------------- MJCF ----------------
# 臂长：L1(大臂)=0.32, L2(小臂)=0.30, 腕→palm=0.06；肩关节世界 z=0.50。
# 工作台 x∈[0.30,0.70]，台面 z=0.40。物块 40mm/60g（spike③ 口径）。
XML = """
<mujoco model="showcase_arm">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="0.002" gravity="0 0 -9.81" integrator="implicitfast"
          noslip_iterations="20"/>
  <visual>
    <global offwidth="1920" offheight="1080"/>
    <quality shadowsize="4096"/>
    <headlight diffuse="0.6 0.6 0.6" ambient="0.3 0.3 0.3"/>
  </visual>
  <default>
    <geom condim="4" friction="1.0 0.05 0.01" solref="0.004 1" solimp="0.95 0.99 0.001"/>
    <joint damping="2"/>
    <position kp="300"/>
  </default>
  <asset>
    <texture type="skybox" builtin="gradient" rgb1="0.4 0.6 0.8" rgb2="0.1 0.15 0.25"
             width="512" height="512"/>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.75 0.75 0.78"
             rgb2="0.55 0.55 0.6" width="512" height="512"/>
    <material name="grid" texture="grid" texrepeat="6 6" reflectance="0.1"/>
  </asset>
  <worldbody>
    <light pos="0.5 -0.5 2.5" dir="-0.2 0.2 -1" diffuse="0.7 0.7 0.7"/>
    <geom name="floor" type="plane" size="3 3 0.1" material="grid" friction="0.8"/>
    <!-- 工作台：台面 z=0.40 -->
    <body name="table" pos="0.50 0 0.2">
      <geom type="box" size="0.20 0.35 0.2" rgba="0.62 0.52 0.4 1"/>
    </body>
    <!-- 目标区标记 -->
    <geom name="target_pad" type="box" pos="0.45 -0.20 0.4005" size="0.05 0.05 0.0005"
          rgba="0.2 0.8 0.3 0.9" contype="0" conaffinity="0"/>
    <!-- 物块：40mm / 60g -->
    <body name="cube" pos="0.52 0.15 0.421">
      <freejoint/>
      <geom name="cube" type="box" size="0.02 0.02 0.02" mass="0.06"
            friction="1.2 0.05 0.01" rgba="0.85 0.2 0.2 1"/>
    </body>
    <!-- 机械臂：底座 + 立柱（肩关节 z=0.50） -->
    <body name="base" pos="0 0 0.05">
      <geom type="cylinder" size="0.08 0.05" rgba="0.25 0.25 0.3 1"/>
      <geom type="cylinder" size="0.05 0.175" pos="0 0 0.225" rgba="0.3 0.3 0.35 1"/>
      <body name="turret" pos="0 0 0.40">
        <joint name="j0_yaw" type="hinge" axis="0 0 1" range="-3.14 3.14" damping="5"/>
        <geom type="cylinder" size="0.06 0.04" pos="0 0 0.02" rgba="0.85 0.55 0.1 1"/>
        <!-- 肩 -->
        <body name="upper" pos="0 0 0.05">
          <joint name="j1_shoulder" type="hinge" axis="0 1 0" range="-1.6 2.2" damping="4"/>
          <geom type="capsule" fromto="0 0 0 0.32 0 0" size="0.035" rgba="0.9 0.6 0.1 1" mass="1.2"/>
          <!-- 肘 -->
          <body name="fore" pos="0.32 0 0">
            <joint name="j2_elbow" type="hinge" axis="0 1 0" range="-2.6 2.6" damping="3"/>
            <geom type="capsule" fromto="0 0 0 0.30 0 0" size="0.028" rgba="0.9 0.65 0.15 1" mass="0.8"/>
            <!-- 腕 -->
            <body name="wrist" pos="0.30 0 0">
              <joint name="j3_wrist" type="hinge" axis="0 1 0" range="-2.8 2.8" damping="1.5"/>
              <geom type="box" size="0.03 0.03 0.03" pos="0.03 0 0" rgba="0.3 0.3 0.35 1" mass="0.25"/>
              <!-- 平行夹爪：绕 y 转 -90°，palm 局部 -z 对齐世界 -z（指尖朝下） -->
              <body name="palm" pos="0.06 0 0" euler="0 -1.5707963 0">
                <geom type="box" size="0.05 0.025 0.012" rgba="0.3 0.3 0.8 1" mass="0.2"/>
                <body name="finger_left" pos="-0.05 0 -0.06">
                  <joint name="fl" type="slide" axis="1 0 0" range="0 0.035" damping="5"/>
                  <geom name="fl_tip" type="box" size="0.006 0.012 0.05"
                        friction="2.0 0.1 0.02" mass="0.08" rgba="0.2 0.7 0.2 1"/>
                </body>
                <body name="finger_right" pos="0.05 0 -0.06">
                  <joint name="fr" type="slide" axis="-1 0 0" range="0 0.035" damping="5"/>
                  <geom name="fr_tip" type="box" size="0.006 0.012 0.05"
                        friction="2.0 0.1 0.02" mass="0.08" rgba="0.2 0.7 0.2 1"/>
                </body>
              </body>
            </body>
          </body>
        </body>
      </body>
    </body>
  </worldbody>
  <contact>
    <exclude body1="base" body2="turret"/>
    <exclude body1="fore" body2="palm"/>
    <exclude body1="fore" body2="finger_left"/>
    <exclude body1="fore" body2="finger_right"/>
  </contact>
  <equality>
    <joint joint1="fl" joint2="fr" polycoef="0 1 0 0 0"
           solref="0.001 1" solimp="0.99 0.999 0.0001"/>
  </equality>
  <actuator>
    <position name="a0" joint="j0_yaw"      kp="400"  ctrlrange="-3.14 3.14" forcerange="-150 150"/>
    <position name="a1" joint="j1_shoulder" kp="1200" ctrlrange="-1.6 2.2"   forcerange="-250 250"/>
    <position name="a2" joint="j2_elbow"    kp="800"  ctrlrange="-2.6 2.6"   forcerange="-180 180"/>
    <position name="a3" joint="j3_wrist"    kp="300"  ctrlrange="-2.8 2.8"   forcerange="-150 150"/>
    <position name="grip" joint="fl"        kp="2000" ctrlrange="0 0.035"    forcerange="-40 40"/>
  </actuator>
</mujoco>
"""

# ---------------- 解析逆解（平面 2R，夹爪竖直向下） ----------------
L1, L2 = 0.32, 0.30
SHOULDER_Z = 0.50
WRIST_TO_PALM = 0.06


def ik_palm(x: float, y: float, palm_z: float):
    """给定 palm 目标（世界系，夹爪竖直向下），返回 [yaw, shoulder, elbow, wrist]。

    约定：pitch 轴局部 +y，正角使臂端下压；臂平面方向角 φ 对应 q=-φ；
    夹爪竖直向下要求臂总俯仰 +90°（+x→-z）。
    """
    yaw = np.arctan2(y, x)
    r = np.hypot(x, y)
    dz = (palm_z + WRIST_TO_PALM) - SHOULDER_Z
    d = min(np.hypot(r, dz), L1 + L2 - 1e-4)
    cos_e = (d * d - L1 * L1 - L2 * L2) / (2 * L1 * L2)
    ea = np.arccos(np.clip(cos_e, -1, 1))
    phi1 = np.arctan2(dz, r) + np.arctan2(L2 * np.sin(ea), L1 + L2 * np.cos(ea))
    shoulder = -phi1
    elbow = ea
    wrist = np.pi / 2 - shoulder - elbow
    return np.array([yaw, shoulder, elbow, wrist])


TABLE_TOP = 0.40
CUBE_HALF = 0.02
GRASP_PALM_Z = TABLE_TOP + 0.114
CARRY_PALM_Z = 0.66
CLOSE_CTRL, OPEN_CTRL = 0.032, 0.0
CUBE_POS = (0.52, 0.15)
TARGET_POS = (0.45, -0.20)
HOME_Q = np.array([0.0, -1.0, 1.6, 0.97])   # 收拢姿态（防暂态甩击）


def main() -> int:
    args = parse_args("showcase① 机械臂桌面抓放 demo")
    camera = dict(lookat=[0.35, 0.0, 0.45], distance=1.9, azimuth=115, elevation=-20)
    model, data, frame_cb, closer, runner = make_runner(XML, "arm_demo", args, camera)

    aid = {n: mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, n)
           for n in ["a0", "a1", "a2", "a3", "grip"]}
    cube_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_qadr = model.jnt_qposadr[model.body_jntadr[cube_body]]
    arm_adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]
               for n in ["j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist"]]
    # 初始 qpos 置为收拢姿态（与 HOME ctrl 一致，消除暂态过冲）
    for a, v in zip(arm_adr, HOME_Q):
        data.qpos[a] = v
    mujoco.mj_forward(model, data)

    q_grasp = ik_palm(*CUBE_POS, GRASP_PALM_Z)
    q_grasp_hi = ik_palm(*CUBE_POS, CARRY_PALM_Z)
    q_target_hi = ik_palm(*TARGET_POS, CARRY_PALM_Z)
    q_target_lo = ik_palm(*TARGET_POS, GRASP_PALM_Z + 0.005)
    # 巡检姿态：在 HOME 附近小幅摆动（不进入物块扫掠区）
    q_wave1 = HOME_Q + np.array([0.6, 0.15, -0.2, 0.05])
    q_wave2 = HOME_Q + np.array([-0.6, 0.15, -0.2, 0.05])

    state = {"q_to": HOME_Q.copy(), "grip": OPEN_CTRL}

    def move_to(q_to, grip, dur):
        q_from = state["q_to"].copy()
        state["q_to"] = np.asarray(q_to, dtype=float)
        if grip is not None:
            state["grip"] = grip

        def step(t, d):
            s = smooth(t, dur)
            q = lerp(q_from, state["q_to"], s)
            for i, n in enumerate(["a0", "a1", "a2", "a3"]):
                d.ctrl[aid[n]] = q[i]
            d.ctrl[aid["grip"]] = state["grip"]
        return step

    def hold():
        def step(t, d):
            for i, n in enumerate(["a0", "a1", "a2", "a3"]):
                d.ctrl[aid[n]] = state["q_to"][i]
            d.ctrl[aid["grip"]] = state["grip"]
        return step

    def phase(name, dur, q_to=None, grip=None):
        # 注意：回调必须在阶段开始时创建（惰性），否则所有 move_to 在脚本
        # 构建期即捕获同一 q_from=HOME，执行时目标跳变引发暂态甩击（实测教训）。
        runner.add_lazy(name, dur, lambda: hold() if q_to is None
                        else move_to(q_to, grip, dur * args.seconds))

    # ---- 演示脚本 ----
    phase("初始化·稳定", 0.8)
    phase("关节空间运动·左巡检", 1.6, q_wave1)
    phase("关节空间运动·右巡检", 1.8, q_wave2)
    phase("接近物块上方", 2.0, q_grasp_hi, OPEN_CTRL)
    phase("下降对准", 1.5, q_grasp)
    phase("夹爪闭合", 1.0, q_grasp, CLOSE_CTRL)
    phase("提升", 1.5, q_grasp_hi)
    phase("搬运至目标区", 2.0, q_target_hi)
    phase("下放", 1.5, q_target_lo)
    phase("张开释放", 1.0, q_target_lo, OPEN_CTRL)
    phase("撤离", 1.5, q_target_hi)
    phase("归位", 2.0, HOME_Q)
    phase("完成·展示", 1.2)

    runner.run()
    out = closer()

    # ---- 判定（真实数据） ----
    cube_final = data.qpos[cube_qadr:cube_qadr + 3].copy()
    dist_target = float(np.hypot(cube_final[0] - TARGET_POS[0], cube_final[1] - TARGET_POS[1]))
    on_table = abs(cube_final[2] - (TABLE_TOP + CUBE_HALF)) < 0.01
    ok = dist_target < 0.05 and on_table
    print(f"[check] 物块最终位置 {cube_final.round(4)}，距目标 {dist_target*1000:.1f}mm，"
          f"落台 {'是' if on_table else '否'} → {'通过' if ok else '未通过'}")
    print(f"[out] {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
