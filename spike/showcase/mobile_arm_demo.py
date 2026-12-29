# -*- coding: utf-8 -*-
"""showcase②：车+臂组合抓取机器人 demo（集成架构核心卖点）。

**同一 MJCF 单一物理世界**：差速小车底盘 + 甲板挂载 4 关节机械臂 + 平行夹爪，
车与臂在同一 mujoco.MjModel/MjData 中联合仿真（无跨进程桥接、无同步误差）。
本脚本同时是 PRD AC-C6「纯 API 建场景+放机器人」的活证据：场景全部由
代码 API（MJCF + ctrl）构建驱动，无任何 GUI 参与。

演示流程：小车行驶到物块旁 → 驻车 → 机械臂抓取地面物块 → 装车（放到
自身甲板货位）→ 载货运输到目标区 → 机械臂卸货到地面目标区。

模型边界（如实）：
- 差速底盘：box 车体 + 左右两轮 hinge（velocity 伺服）+ 前后万向球兜底，
  非真实轮胎模型（无侧偏/滑移动力学）；驻车 = 轮速伺服置零（伺服阻尼制动）。
- 机械臂/夹爪复用 showcase① 已验证结构（radian、noslip、contact exclude）。
- 抓取/放置位姿 = 驻车后把目标世界坐标变换到车体局部系再解析逆解。
- 行驶为 PD 到点/转向收敛控制（到达容差即停），非轨迹跟踪控制器。
- 真实调参记录（详见 README）：
  ① 四点支撑超静定：万向球与轮同高时球承担 ~87% 车重，轮法向力仅 ~5N
    → 驱动永远打滑（实测车速 0.02m/s）。万向球缩短 5mm 让轮承重后
    车速 0.33m/s 正常；
  ② HOME 收拢姿态必须朝车后（yaw=π），朝前收拢指尖蹭甲板会把车头顶起；
  ③ 固定时长行驶开环不可靠（实测差 0.2m 没到位），必须收敛式控制；
  ④ 低肩位(0.14)臂下探甲板时肘→腕连线几何上必穿甲板盒（肘在甲板外
    z>0.085 需 r>0.16）→ 高立柱基座抬肩到 0.30；
  ⑤ 高立柱与大臂根部恒重叠，必须 contact exclude arm_base↔upper，
    否则 ~40kN 接触法向力摩擦锁死 yaw（实测 efc force≈42000）；
  ⑥ 运输加减速蠕滑会把物块推出甲板 6cm → 货位加三面挡沿（后开口）；
  ⑦ 近距离高目标 IK 肘分支超关节限位 → 限位感知双分支选择 + wrist
    ±2π 归一化；肘限位 ±2.6 对 x=0.13 货位无解 → 放宽到 ±2.75。

运行：
    python spike/showcase/mobile_arm_demo.py            # → out/mobile_arm_demo.mp4
    python spike/showcase/mobile_arm_demo.py --viewer
"""
from __future__ import annotations

import sys
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from common import make_runner, parse_args, smooth, lerp  # noqa: E402

# ---------------- MJCF：单一物理世界（车+臂同一 body 树） ----------------
XML = """
<mujoco model="showcase_mobile_arm">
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
    <material name="grid" texture="grid" texrepeat="8 8" reflectance="0.1"/>
  </asset>
  <worldbody>
    <light pos="1 -1 3" dir="-0.2 0.2 -1" diffuse="0.7 0.7 0.7"/>
    <geom name="floor" type="plane" size="5 5 0.1" material="grid" friction="0.9"/>
    <geom name="pick_pad" type="box" pos="1.1 0.35 0.0005" size="0.08 0.08 0.0005"
          rgba="0.9 0.6 0.1 0.9" contype="0" conaffinity="0"/>
    <geom name="drop_pad" type="box" pos="2.6 -0.5 0.0005" size="0.08 0.08 0.0005"
          rgba="0.2 0.8 0.3 0.9" contype="0" conaffinity="0"/>
    <!-- 货物：40mm / 60g -->
    <body name="cube" pos="1.1 0.35 0.021">
      <freejoint/>
      <geom name="cube" type="box" size="0.02 0.02 0.02" mass="0.06"
            friction="1.2 0.05 0.01" rgba="0.85 0.2 0.2 1"/>
    </body>
    <!-- ============ 车 + 臂：同一 body 树 ============ -->
    <body name="chassis" pos="0 0 0.075">
      <freejoint name="car_root"/>
      <geom name="deck" type="box" size="0.20 0.15 0.025" pos="0 0 0.06"
            rgba="0.2 0.35 0.6 1" mass="3.0"/>
      <geom name="belly" type="box" size="0.14 0.12 0.03" pos="0 0 0.0"
            rgba="0.25 0.25 0.3 1" mass="1.5"/>
      <body name="wheel_l" pos="0 0.165 -0.015">
        <joint name="wl" type="hinge" axis="0 1 0" damping="0.5"/>
        <geom type="cylinder" size="0.06 0.02" euler="1.5707963 0 0"
              friction="1.5 0.05 0.01" mass="0.3" rgba="0.15 0.15 0.15 1"/>
      </body>
      <body name="wheel_r" pos="0 -0.165 -0.015">
        <joint name="wr" type="hinge" axis="0 1 0" damping="0.5"/>
        <geom type="cylinder" size="0.06 0.02" euler="1.5707963 0 0"
              friction="1.5 0.05 0.01" mass="0.3" rgba="0.15 0.15 0.15 1"/>
      </body>
      <!-- 万向球：比轮底高 5mm，平地由轮承重，倾斜时兜底 -->
      <geom name="caster_f" type="sphere" size="0.03" pos="0.17 0 -0.04"
            friction="0.05 0.005 0.001" mass="0.1" rgba="0.5 0.5 0.5 1"/>
      <geom name="caster_b" type="sphere" size="0.03" pos="-0.12 0 -0.04"
            friction="0.05 0.005 0.001" mass="0.1" rgba="0.5 0.5 0.5 1"/>
      <geom name="cargo_pad" type="box" pos="0.13 0 0.086" size="0.05 0.05 0.0005"
            rgba="0.9 0.8 0.2 0.9" contype="0" conaffinity="0"/>
      <!-- 货位三面挡沿（前+左右，高 15mm）：运输加减速蠕滑实测可把物块
           推出甲板 6cm，挡沿兜底；后方开口供夹爪进出 -->
      <geom name="cargo_rail_f" type="box" pos="0.176 0 0.0925" size="0.004 0.05 0.0075"
            rgba="0.5 0.45 0.2 1"/>
      <geom name="cargo_rail_l" type="box" pos="0.13 0.046 0.0925" size="0.05 0.004 0.0075"
            rgba="0.5 0.45 0.2 1"/>
      <geom name="cargo_rail_r" type="box" pos="0.13 -0.046 0.0925" size="0.05 0.004 0.0075"
            rgba="0.5 0.45 0.2 1"/>
      <!-- ============ 甲板机械臂（基座居中 x=0） ============ -->
      <!-- 高立柱基座：肩关节抬高到局部 z=0.30。
           低肩位(0.14)时前臂下探必撞甲板前缘(x=0.16,顶z=0.085)：
           几何上肘在甲板外(z>0.085 需 r>0.16)，腕到肘连线必穿过甲板盒。
           抬肩后肘 z>0.245，肘→腕连线在 x=0.16 处 z>0.23，全程无碰撞。 -->
      <body name="arm_base" pos="0 0 0.085">
        <geom type="cylinder" size="0.045 0.10" pos="0 0 0.10" rgba="0.25 0.25 0.3 1" mass="0.6"/>
        <body name="turret" pos="0 0 0.18">
          <joint name="j0_yaw" type="hinge" axis="0 0 1" range="-3.5 3.5" damping="5"/>
          <geom type="cylinder" size="0.045 0.03" pos="0 0 0.015" rgba="0.85 0.55 0.1 1" mass="0.3"/>
          <body name="upper" pos="0 0 0.035">
            <joint name="j1_shoulder" type="hinge" axis="0 1 0" range="-1.6 2.2" damping="4"/>
            <geom type="capsule" fromto="0 0 0 0.26 0 0" size="0.03" rgba="0.9 0.6 0.1 1" mass="0.9"/>
            <body name="fore" pos="0.26 0 0">
              <joint name="j2_elbow" type="hinge" axis="0 1 0" range="-2.75 2.75" damping="3"/>
              <geom type="capsule" fromto="0 0 0 0.24 0 0" size="0.024" rgba="0.9 0.65 0.15 1" mass="0.6"/>
              <body name="wrist" pos="0.24 0 0">
                <joint name="j3_wrist" type="hinge" axis="0 1 0" range="-2.8 2.8" damping="1.5"/>
                <geom type="box" size="0.025 0.025 0.025" pos="0.025 0 0" rgba="0.3 0.3 0.35 1" mass="0.2"/>
                <body name="palm" pos="0.05 0 0" euler="0 -1.5707963 0">
                  <geom type="box" size="0.05 0.022 0.01" rgba="0.3 0.3 0.8 1" mass="0.15"/>
                  <body name="finger_left" pos="-0.05 0 -0.05">
                    <joint name="fl" type="slide" axis="1 0 0" range="0 0.035" damping="5"/>
                    <geom name="fl_tip" type="box" size="0.006 0.012 0.04"
                          friction="2.0 0.1 0.02" mass="0.06" rgba="0.2 0.7 0.2 1"/>
                  </body>
                  <body name="finger_right" pos="0.05 0 -0.05">
                    <joint name="fr" type="slide" axis="-1 0 0" range="0 0.035" damping="5"/>
                    <geom name="fr_tip" type="box" size="0.006 0.012 0.04"
                          friction="2.0 0.1 0.02" mass="0.06" rgba="0.2 0.7 0.2 1"/>
                  </body>
                </body>
              </body>
            </body>
          </body>
        </body>
      </body>
    </body>
  </worldbody>
  <contact>
    <exclude body1="chassis" body2="wheel_l"/>
    <exclude body1="chassis" body2="wheel_r"/>
    <exclude body1="arm_base" body2="turret"/>
    <!-- 高立柱与大臂根部球端恒重叠（肩关节就在柱顶），必须豁免：
         否则接触摩擦以 ~40kN 法向力锁死 yaw 轴（实测 efc force≈42000） -->
    <exclude body1="arm_base" body2="upper"/>
    <exclude body1="fore" body2="palm"/>
    <exclude body1="fore" body2="finger_left"/>
    <exclude body1="fore" body2="finger_right"/>
    <exclude body1="chassis" body2="arm_base"/>
    <exclude body1="chassis" body2="turret"/>
  </contact>
  <equality>
    <joint joint1="fl" joint2="fr" polycoef="0 1 0 0 0"
           solref="0.001 1" solimp="0.99 0.999 0.0001"/>
  </equality>
  <actuator>
    <velocity name="wl_v" joint="wl" kv="8" ctrlrange="-12 12" forcerange="-6 6"/>
    <velocity name="wr_v" joint="wr" kv="8" ctrlrange="-12 12" forcerange="-6 6"/>
    <position name="a0" joint="j0_yaw"      kp="400"  ctrlrange="-3.5 3.5" forcerange="-150 150"/>
    <position name="a1" joint="j1_shoulder" kp="1200" ctrlrange="-1.6 2.2" forcerange="-250 250"/>
    <position name="a2" joint="j2_elbow"    kp="800"  ctrlrange="-2.75 2.75" forcerange="-180 180"/>
    <position name="a3" joint="j3_wrist"    kp="300"  ctrlrange="-2.8 2.8" forcerange="-150 150"/>
    <position name="grip" joint="fl"        kp="2000" ctrlrange="0 0.035"  forcerange="-40 40"/>
  </actuator>
</mujoco>
"""

# ---------------- 臂解析逆解（车体局部系，基座 x=0） ----------------
L1, L2 = 0.26, 0.24
SHOULDER_LOCAL_Z = 0.085 + 0.18 + 0.035   # = 0.30（车体局部，高立柱基座）
WRIST_TO_PALM = 0.05
WHEEL_R = 0.06
HALF_TRACK = 0.165


# 关节限位（与 MJCF range 一致），用于逆解分支可行性判定
J_LIMITS = np.array([[-3.5, 3.5], [-1.6, 2.2], [-2.75, 2.75], [-2.8, 2.8]])


def ik_local(x: float, y: float, palm_z: float):
    """平面 2R 解析逆解 + 腕部保持夹爪竖直；限位感知肘分支选择。

    实测教训：近距离高目标（甲板货位 x≈0.09, palm_z≈0.2~0.32）时
    elbow-up 分支 shoulder≈-2.09 超出限位 -1.6，被 clamp 后姿态崩坏
    夹不到货。必须计算双肘分支并选关节角全部在限位内的解；
    wrist 归一化到 [-π,π]（hinge 相差 2π 物理姿态等价）。
    优先 branch+（与 showcase① 地面抓取已验证构型一致），不可行才切换。
    """
    yaw = np.arctan2(y, x)
    r = np.hypot(x, y)
    dz = (palm_z + WRIST_TO_PALM) - SHOULDER_LOCAL_Z
    d = min(np.hypot(r, dz), L1 + L2 - 1e-4)
    cos_e = (d * d - L1 * L1 - L2 * L2) / (2 * L1 * L2)
    ea = np.arccos(np.clip(cos_e, -1, 1))
    beta = np.arctan2(dz, r)
    alpha = np.arctan2(L2 * np.sin(ea), L1 + L2 * np.cos(ea))
    first = None
    for sgn in (1.0, -1.0):
        shoulder = -(beta + sgn * alpha)
        elbow = sgn * ea
        wrist = np.pi / 2 - shoulder - elbow
        wrist = (wrist + np.pi) % (2 * np.pi) - np.pi   # 归一化，姿态不变
        q = np.array([yaw, shoulder, elbow, wrist])
        if first is None:
            first = q
        if np.all(q >= J_LIMITS[:, 0]) and np.all(q <= J_LIMITS[:, 1]):
            return q
    return np.clip(first, J_LIMITS[:, 0], J_LIMITS[:, 1])  # 双分支均不可行：如实降级


HOME_Q = np.array([np.pi, -1.1, 1.8, 0.87])   # 朝车后收拢（防指尖蹭甲板翘车头）
CLOSE_CTRL, OPEN_CTRL = 0.032, 0.0
CUBE0 = np.array([1.1, 0.35])
PARK_PICK = np.array([0.70, 0.35])     # 物块左 0.40m（高肩位下 0.35m 超工作半径）
PARK_DROP = np.array([2.20, -0.5])     # 卸货点左 0.40m
DROP = np.array([2.6, -0.5])
CARGO_LOCAL = (0.13, 0.0)              # 甲板货位（加长甲板 0.20 内全支撑；IK 肘限位需 x≥0.13）
CARGO_HI_Z = 0.30                      # 货位上方过渡高度
PALM_GROUND_Z = 0.019                  # 指尖底贴地（0.004+0.04+0.05-0.075 车高）
PALM_CARGO_Z = 0.199                   # 物块底贴甲板


def main() -> int:
    args = parse_args("showcase② 车臂组合抓取机器人 demo")
    camera = dict(lookat=[1.4, 0.0, 0.2], distance=3.4, azimuth=100, elevation=-24)
    model, data, frame_cb, closer, runner = make_runner(XML, "mobile_arm_demo", args, camera)

    aid = {n: mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, n)
           for n in ["wl_v", "wr_v", "a0", "a1", "a2", "a3", "grip"]}
    arm_adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)]
               for n in ["j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist"]]
    for a, v in zip(arm_adr, HOME_Q):
        data.qpos[a] = v
    car_bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "chassis")
    cube_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_qadr = model.jnt_qposadr[model.body_jntadr[cube_body]]
    mujoco.mj_forward(model, data)

    def car_xy():
        return data.xpos[car_bid][:2].copy()

    def car_yaw():
        R = data.xmat[car_bid].reshape(3, 3)
        return float(np.arctan2(R[1, 0], R[0, 0]))

    def w2l(p_world):
        dx, dy = p_world[0] - data.xpos[car_bid][0], p_world[1] - data.xpos[car_bid][1]
        c, s = np.cos(-car_yaw()), np.sin(-car_yaw())
        return np.array([c * dx - s * dy, s * dx + c * dy])

    state = {"q_to": HOME_Q.copy(), "grip": OPEN_CTRL}

    def apply_arm(d):
        for i, n in enumerate(["a0", "a1", "a2", "a3"]):
            d.ctrl[aid[n]] = state["q_to"][i]
        d.ctrl[aid["grip"]] = state["grip"]

    def arm_move(q_to, grip, dur):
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
            d.ctrl[aid["wl_v"]] = 0.0
            d.ctrl[aid["wr_v"]] = 0.0
        return step

    def park():
        def step(t, d):
            d.ctrl[aid["wl_v"]] = 0.0
            d.ctrl[aid["wr_v"]] = 0.0
            apply_arm(d)
        return step

    def turn_until(yaw_t, tol=0.04, max_s=8.0):
        """收敛式原地转向：到达容差后自动驻车（阶段剩余时间保持）。"""
        done = {"ok": False}

        def step(t, d):
            if done["ok"] or t > max_s * args.seconds:
                d.ctrl[aid["wl_v"]] = 0.0
                d.ctrl[aid["wr_v"]] = 0.0
                apply_arm(d)
                done["ok"] = True
                return
            err = np.arctan2(np.sin(yaw_t - car_yaw()), np.cos(yaw_t - car_yaw()))
            if abs(err) < tol:
                done["ok"] = True
                d.ctrl[aid["wl_v"]] = 0.0
                d.ctrl[aid["wr_v"]] = 0.0
                apply_arm(d)
                return
            w = np.clip(4.0 * err, -2.5, 2.5)
            v = w * HALF_TRACK / WHEEL_R
            d.ctrl[aid["wl_v"]] = -v
            d.ctrl[aid["wr_v"]] = v
            apply_arm(d)
        return step

    def drive_until(pt, tol=0.03, max_s=18.0):
        """收敛式到点：v 随航向误差 cos² 平滑衰减（防 0/1 切换振荡）。"""
        done = {"ok": False}

        def step(t, d):
            if done["ok"] or t > max_s * args.seconds:
                d.ctrl[aid["wl_v"]] = 0.0
                d.ctrl[aid["wr_v"]] = 0.0
                apply_arm(d)
                done["ok"] = True
                return
            px, py = car_xy()
            dx, dy = pt[0] - px, pt[1] - py
            dist = np.hypot(dx, dy)
            if dist < tol:
                done["ok"] = True
                d.ctrl[aid["wl_v"]] = 0.0
                d.ctrl[aid["wr_v"]] = 0.0
                apply_arm(d)
                return
            heading = np.arctan2(dy, dx)
            err = np.arctan2(np.sin(heading - car_yaw()), np.cos(heading - car_yaw()))
            v = np.clip(3.0 * dist, 0.06, 0.65) * max(0.0, np.cos(err)) ** 2
            w = np.clip(5.0 * err, -2.5, 2.5)
            d.ctrl[aid["wl_v"]] = (v - w * HALF_TRACK) / WHEEL_R
            d.ctrl[aid["wr_v"]] = (v + w * HALF_TRACK) / WHEEL_R
            apply_arm(d)
        return step

    def phase(name, dur, make_fn):
        runner.add_lazy(name, dur, make_fn)

    sc = args.seconds
    # ---- 演示脚本（时长为上限，收敛控制提前完成则驻车等待；
    #      上限按无渲染实测收敛时间 ×1.5 裕量设定） ----
    phase("初始化·稳定", 0.8, park)
    phase("行驶·对准取货区", 4.5, lambda: turn_until(float(np.arctan2(0.35, 0.75))))
    phase("行驶·接近取货点", 11.0, lambda: drive_until(PARK_PICK))
    phase("驻车·转正", 6.5, lambda: turn_until(0.0))
    phase("驻车·稳定", 0.6, park)

    # 驻车后按实际车系坐标计算抓取逆解（惰性：阶段开始才取数据）
    def pick_phase(name, dur, hi, grip=None):
        def make():
            cl = w2l(data.qpos[cube_qadr:cube_qadr + 2])
            q = ik_local(cl[0], cl[1], 0.30 if hi else PALM_GROUND_Z)
            return arm_move(q, grip, dur * sc)
        return make

    phase("臂·伸向物块上方", 1.8, pick_phase("hi", 1.8, True, OPEN_CTRL))
    phase("臂·下降对准", 1.5, pick_phase("lo", 1.5, False))
    phase("臂·夹爪闭合", 1.0, pick_phase("close", 1.0, False, CLOSE_CTRL))
    phase("臂·提升", 1.5, pick_phase("lift", 1.5, True))
    q_cargo_hi = ik_local(*CARGO_LOCAL, CARGO_HI_Z)
    q_cargo_lo = ik_local(*CARGO_LOCAL, PALM_CARGO_Z)
    phase("臂·转向甲板货位", 2.0, lambda: arm_move(q_cargo_hi, None, 2.0 * sc))
    phase("臂·装车下放", 1.5, lambda: arm_move(q_cargo_lo, None, 1.5 * sc))
    phase("臂·张开释放", 1.0, lambda: arm_move(q_cargo_lo, OPEN_CTRL, 1.0 * sc))
    phase("臂·撤离货位", 1.2, lambda: arm_move(q_cargo_hi, None, 1.2 * sc))
    phase("臂·收拢", 1.8, lambda: arm_move(HOME_Q, None, 1.8 * sc))

    phase("运输·对准卸货区", 5.0, lambda: turn_until(float(np.arctan2(-0.85, 1.5))))
    phase("运输·载货行驶", 17.0, lambda: drive_until(PARK_DROP))
    phase("驻车·转正", 7.5, lambda: turn_until(0.0))
    phase("驻车·稳定", 0.6, park)

    # 第二段抓取：货物在运输中可能微滑，按货物实际局部坐标动态逆解
    def cargo_phase(dur, hi, grip=None):
        def make():
            cl = w2l(data.qpos[cube_qadr:cube_qadr + 2])
            q = ik_local(cl[0], cl[1], CARGO_HI_Z if hi else PALM_CARGO_Z)
            return arm_move(q, grip, dur * sc)
        return make

    phase("臂·伸向货位", 1.8, cargo_phase(1.8, True, OPEN_CTRL))
    phase("臂·下降取货", 1.5, cargo_phase(1.5, False))
    phase("臂·夹爪闭合", 1.0, cargo_phase(1.0, False, CLOSE_CTRL))
    phase("臂·提升", 1.5, cargo_phase(1.5, True))

    def drop_phase(name, dur, hi, grip=None):
        def make():
            dl = w2l(DROP)
            q = ik_local(dl[0], dl[1], 0.30 if hi else PALM_GROUND_Z)
            return arm_move(q, grip, dur * sc)
        return make

    phase("臂·转向卸货点", 2.0, drop_phase("hi", 2.0, True))
    phase("臂·卸货下放", 1.5, drop_phase("lo", 1.5, False))
    phase("臂·张开释放", 1.0, drop_phase("open", 1.0, False, OPEN_CTRL))
    phase("臂·撤离", 1.2, drop_phase("retract", 1.2, True))
    phase("臂·收拢归位", 1.8, lambda: arm_move(HOME_Q, None, 1.8 * sc))
    phase("完成·展示", 1.5, park)

    runner.run()
    out = closer()

    # ---- 判定（真实数据） ----
    cube_final = data.qpos[cube_qadr:cube_qadr + 3].copy()
    dist_drop = float(np.hypot(cube_final[0] - DROP[0], cube_final[1] - DROP[1]))
    on_ground = abs(cube_final[2] - 0.02) < 0.01
    ok = dist_drop < 0.08 and on_ground
    print(f"[check] 物块最终位置 {cube_final.round(4)}，距卸货目标 {dist_drop*1000:.1f}mm，"
          f"落地 {'是' if on_ground else '否'} → {'通过' if ok else '未通过'}")
    print(f"[out] {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
