# -*- coding: utf-8 -*-
"""T2 用户任务：机械臂抓放（对标候选清单 C3 裁剪版雏形）。

外部参赛学生视角：复用 showcase arm_demo 的 MJCF 场景资产
（user-tests/assets/arm_table.xml，用 AST 仅提取 XML 常量，未读其控制算法），
控制算法全部自写。

开发迭代记录（诚实，详见报告 API-008/010/011）：
  v1 解析 2R IK：关节符号约定只能数值实验标定（MJCF 无文档提示），
     首版腕俯仰取 -pi/2 夹爪朝天抓空；
  v2 修正符号后发现 position 执行器无重力补偿，稳态偏差 ~30mm 且 xy
     偏移 15mm → 指尖撞物块角、把 fl 滑轨顶出限位（实测 qpos=0.044 > range 0.035）；
  v3（本版）改用 MuJoCo 官方 mj_jac 数值雅可比 + 分辨率速度 IK + 积分反馈，
     任务空间直线轨迹，稳态误差由积分项消除。抓取闭合量按指尖几何自算。

判分（自定）：物块最终落点 (0.45,-0.20)，xy 误差 <= 15mm 且落在台面
（z ≈ 0.421±5mm）判 PASS；搬运阶段物块不落地。

用法：python user-tests/t2_arm_pick_place.py
退出码 0=PASS 1=FAIL
"""
import csv
import os
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(HERE, "assets", "arm_table.xml")
GRIP_OPEN, GRIP_CLOSE = 0.0, 0.026  # 指尖内面 0.05-q-0.006=0.018 → 每侧2mm预压


def ease(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class ArmController:
    """自写：雅可比分辨率速度 IK（a3 = pi/2 - a1 - a2 联动保持夹爪竖直，3自由度化简）。
    Kp 反馈 + Ki 积分消除 position 执行器重力稳态偏差（平台无重力补偿 API）。"""

    def __init__(self, m, d, arm_adr, arm_dof):
        self.m, self.d = m, d
        self.adr, self.dof = arm_adr, arm_dof
        self.palm_id = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "palm")
        self.q_cmd = d.qpos[arm_adr].copy()
        self.integ = np.zeros(3)
        self.jacp = np.zeros((3, m.nv))
        # 【卡点 API-014】Kp=12 时 palm 实际滞后期望轨迹 30~40mm（position 执行器
        # 内环带宽有限+重力），下探指尖撞物块角击飞（实测飞出 35m）。用户侧只能
        # 提高外环增益+降轨迹速度硬凑，平台无执行器带宽/前馈说明文档。
        self.Kp, self.Ki, self.lam = 8.0, 4.0, 1e-4

    def step(self, p_target):
        d, m = self.d, self.m
        p_act = d.body("palm").xpos
        err = p_target - p_act
        self.integ = np.clip(self.integ + err * m.opt.timestep, -0.05, 0.05)
        v = self.Kp * err + self.Ki * self.integ
        mujoco.mj_jac(m, d, self.jacp, None, d.body("palm").xpos, self.palm_id)
        J = self.jacp[:, self.dof]
        # a3 与 a1/a2 联动约束 → 有效雅可比 3x3（列组合）。
        # 【卡点 API-012】3自由度方阵在腕伸展位形近奇异（实测 det~0.001），
        # 阻尼最小二乘直接解发散（palm 甩飞）；必须 SVD 奇异值截断。
        Je = np.column_stack([J[:, 0], J[:, 1] - J[:, 3], J[:, 2] - J[:, 3]])
        U, S, Vt = np.linalg.svd(Je)
        S_inv = np.array([sv / (sv * sv + 0.02 ** 2) if sv > 1e-4 else 0.0 for sv in S])
        dq3 = Vt.T @ (S_inv * (U.T @ v))
        dq = np.array([dq3[0], dq3[1], dq3[2], -dq3[1] - dq3[2]])
        dq = np.clip(dq, -0.8, 0.8)          # 关节速度限幅
        self.q_cmd += dq * m.opt.timestep
        self.q_cmd[0] = np.clip(self.q_cmd[0], -3.14, 3.14)
        self.q_cmd[1] = np.clip(self.q_cmd[1], -1.6, 2.2)
        self.q_cmd[2] = np.clip(self.q_cmd[2], -2.6, 2.6)
        self.q_cmd[3] = np.clip(np.pi / 2 - self.q_cmd[1] - self.q_cmd[2], -2.8, 2.8)
        d.ctrl[:4] = self.q_cmd


def main():
    m = mujoco.MjModel.from_xml_path(XML)
    d = mujoco.MjData(m)
    # 【卡点 API-009】freejoint 无名时 mj_name2id(JOINT,"cube")=-1 → adr=0 静默指错，须按 BODY 查
    cube_body = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_adr = int(m.jnt_qposadr[m.body_jntadr[cube_body]])
    names = ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")
    jids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n) for n in names]
    arm_adr = [int(m.jnt_qposadr[j]) for j in jids]
    arm_dof = [int(m.jnt_dofadr[j]) for j in jids]

    pick_xy, place_xy = (0.52, 0.15), (0.45, -0.20)
    # 【卡点 API-018】指尖末端偏置无查询 API，只能从 MJCF 逐级累加：
    # finger body -0.06 + tip 半长 0.05 → 指尖底 = palm_z - 0.11。
    # 首版误按 -0.06 计算，Z_GRASP=0.481 指尖插入桌面 30mm，接触爆能把物块弹飞 10m+。
    Z_GRASP, Z_LIFT, Z_PLACE = 0.525, 0.58, 0.512

    # 【卡点 API-011】夹爪连线随 yaw 旋转而物块面不转 → 角落接触；
    # 用户侧只能改物块初始四元数对齐抓取方位（平台无“对齐抓取”辅助）。
    yaw_pick = float(np.arctan2(pick_xy[1], pick_xy[0]))
    d.qpos[cube_adr + 3:cube_adr + 7] = [np.cos(yaw_pick / 2), 0, 0, np.sin(yaw_pick / 2)]

    # 【卡点 API-013】资产 MJCF 无命名 HOME 位姿（keyframe），用户只能手凑角度；
    # 凑出的"上方"位姿实测大臂穿桌（upper geom↔table 穿透 8mm），接触把肩关节
    # 顶死、IK 积分饱和后甩飞。这里改为回缩姿态（palm r~0.38 远离桌沿 x>=0.30）。
    q_home = np.array([yaw_pick, -1.0, 1.6, np.pi / 2 + 1.0 - 1.6])  # 数值扫描选出的无穿透位姿
    for a, v in zip(arm_adr, q_home):
        d.qpos[a] = v
    d.ctrl[:4] = q_home
    d.ctrl[4] = GRIP_OPEN
    mujoco.mj_forward(m, d)
    ctl = ArmController(m, d, arm_adr, arm_dof)
    ctl.q_cmd = q_home.copy()

    P = lambda xy, z: np.array([xy[0], xy[1], z])
    R = lambda r, th, z: np.array([r * np.cos(th), r * np.sin(th), z])
    yaw_place = float(np.arctan2(place_xy[1], place_xy[0]))
    # 阶段: (名称, 终点palm目标, 夹爪, 移动s, 保持s)
    phases = [
        # 【卡点 API-016】臂为平面2R+腕结构，任务空间直线必伴随大臂扫掠，
        # 无碰撞感知规划器时用户只能手工设计"径向伸出"极坐标路径避碰。
        ("raise",      R(0.30, yaw_pick, 0.60),  GRIP_OPEN, 3.0, 1.5),
        ("reach",      R(0.54, yaw_pick, 0.60),  GRIP_OPEN, 4.0, 2.0),
        ("hover",      P(pick_xy, Z_LIFT),   GRIP_OPEN,  2.0, 2.0),
        # 【卡点 API-015】平台无"安全下探"规划：直线插值会扫到物块顶角。
        # 用户侧手工加中间预位（指尖底 0.444 > 物块顶 0.441）两段下探。
        ("pregrasp",   P(pick_xy, 0.56),     GRIP_OPEN,  2.5, 2.0),
        ("descend",    P(pick_xy, Z_GRASP),  GRIP_OPEN,  2.5, 2.0),
        ("close",      P(pick_xy, Z_GRASP),  GRIP_CLOSE, 0.3, 1.5),
        ("lift",       P(pick_xy, Z_LIFT),   GRIP_CLOSE, 3.0, 1.5),
        ("retract",    R(0.42, yaw_pick, 0.60),  GRIP_CLOSE, 3.0, 1.0),
        ("swing",      R(0.42, yaw_place, 0.60), GRIP_CLOSE, 3.5, 1.0),
        ("carry",      P(place_xy, Z_LIFT),  GRIP_CLOSE, 3.0, 2.0),
        ("preplace",   P(place_xy, 0.545),   GRIP_CLOSE, 2.5, 2.0),
        ("place_down", P(place_xy, Z_PLACE), GRIP_CLOSE, 2.5, 2.0),
        ("open",       P(place_xy, Z_PLACE), GRIP_OPEN,  0.3, 1.0),
        ("retreat",    P(place_xy, Z_LIFT),  GRIP_OPEN,  2.0, 1.0),
    ]

    dt = m.opt.timestep
    dropped_early, min_carry_z, log = False, 1e9, []
    for name, p_end, grip, t_move, t_hold in phases:
        p_start = d.body("palm").xpos.copy()
        n_move, n_hold = int(t_move / dt), int(t_hold / dt)
        for k in range(n_move + n_hold):
            s = ease(k / max(n_move, 1))
            ctl.step(p_start + (p_end - p_start) * s)
            d.ctrl[4] = grip
            mujoco.mj_step(m, d)
            # 【卡点 API-017】无"到位检测/等待收敛"原语，固定时长切换阶段会
            # 在未收敛时进入下一段导致累积偏差撞飞物块。用户侧自写 settle。
            cz = d.qpos[cube_adr + 2]
            if name in ("lift", "carry", "place_down"):
                min_carry_z = min(min_carry_z, cz)
            if name in ("close", "lift", "carry") and cz < 0.38:
                dropped_early = True
            log.append((d.time, name, *d.qpos[cube_adr:cube_adr + 3]))
        # settle: 保持目标直到 palm 误差 < 3mm（上限 4s）
        for _ in range(int(4.0 / dt)):
            ctl.step(p_end)
            d.ctrl[4] = grip
            mujoco.mj_step(m, d)
            log.append((d.time, name + "_settle", *d.qpos[cube_adr:cube_adr + 3]))
            if np.linalg.norm(p_end - d.body("palm").xpos) < 0.003:
                break
        print(f"[T2] phase {name}: palm={np.round(d.body('palm').xpos, 4)} "
              f"err={np.linalg.norm(p_end - d.body('palm').xpos)*1000:.1f}mm "
              f"cube={np.round(d.qpos[cube_adr:cube_adr + 3], 4)}")

    cube = d.qpos[cube_adr:cube_adr + 3].copy()
    err = float(np.hypot(cube[0] - place_xy[0], cube[1] - place_xy[1]))
    on_table = abs(cube[2] - 0.421) < 0.005
    ok = err <= 0.015 and on_table and not dropped_early
    print(f"[T2] 物块最终位置 {np.round(cube, 4)}  落点误差 {err * 1000:.2f}mm")
    print(f"[T2] 台面判定={on_table} 搬运最低z={min_carry_z:.3f} 中途掉落={dropped_early}")
    print(f"[T2] 判定={'PASS' if ok else 'FAIL'}")

    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    try:
        r = mujoco.Renderer(m, 480, 640)
        r.update_scene(d)
        from PIL import Image
        Image.fromarray(r.render()).save(os.path.join(out, "t2_final.png"))
        r.close()
        print(f"[T2] 最终帧已存 {out}\\t2_final.png")
    except Exception as e:
        print(f"[T2] 渲染失败(不影响判定): {e}")
    with open(os.path.join(out, "t2_cube_trace.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "phase", "cube_x", "cube_y", "cube_z"])
        w.writerows(log)
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
