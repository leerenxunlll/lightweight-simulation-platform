# -*- coding: utf-8 -*-
"""四旋翼飞行控制器（L4 任务层 helper；V1 quad preset 悬停/航点闭环）。

层纪律：本模块属 L4，**零引擎 import**——只依赖 numpy + L5 `Robot` 门面
（get_pose / get_twist / mass / set_ctrl，均为契约冻结面）。物理在 MuJoCo
刚体动力学，本类只是**每步一次的外环回调**（µs 级；苏算子实测口径：
engine_tick_ms = 单物理步积分耗时，不含外环；回调频率 = 调用方 step 粒度）。

模型边界（诚实声明，同 showcase③）：
  - 混控矩阵按资产 `quad_platform.xml` 的 X 布局推导：
      T = ΣF,  tau_x = +Σ y_i·F_i,  tau_y = -Σ x_i·F_i,  tau_z = Σ k_i·F_i
    （符号经 MuJoCo qfrc_actuator 数值实证，showcase README；错一处即翻机）。
    参数 (arm_length, k_yaw, max_thrust) 必须与资产几何/gear 一致，默认值
    即资产值——换资产不改参数=物理错配，所以**不提供隐式默认场景之外的魔改**，
    校验入口 `verify_against(robot)` 读 actuator_names 兜底。
  - 经典级联 PID（位置 PD → 期望加速度 → 期望姿态(小角度) → 姿态 PD → 混控），
    非 PX4/真实飞控固件；无桨叶气动/桨速动态/地面效应/风扰。
  - 姿态约定：quat [qw,qx,qy,qz]（协议 §0，与 MuJoCo 原生同序）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class QuadParams:
    """与 assets/quad_platform.xml 一致的混控参数（改动需同步资产）。"""
    arm_length: float = 0.17      # 电机到中心水平距离 m（对角 X 布局）
    k_yaw: float = 0.016          # 反扭矩系数 |tz|/N（对角符号交替）
    max_thrust: float = 6.0       # 每电机推力上限 N（== 资产 ctrlrange 上界）
    gravity: float = 9.81
    # 级联 PID 增益（showcase③ 实证整定；单测/验收按此可复跑）
    kp_pos: float = 2.0           # 位置 P（→期望加速度 m/s²）
    kd_pos: float = 1.5           # 位置 D（速度阻尼）
    acc_limit: float = 4.0        # 期望加速度限幅 m/s²
    kp_att: float = 0.10          # 姿态 P（→力矩 N·m）
    kd_att: float = 0.02          # 姿态 D
    kp_yaw: float = 0.02
    kd_yaw: float = 0.01
    tilt_limit: float = 0.4       # 期望倾角限幅 rad（≈23°，大机动保稳）


class QuadController:
    """位置/航点跟踪外环：`step(target, yaw=0)` → 写 4 电机推力（N）。

    用法（live/demo/单测同一 API）::

        ctrl = QuadController(sim.robot("drone"))
        for _ in range(n):
            ctrl.step([0, 0, 1.0])      # 悬停 1m
            sim.step(4)                 # 外环频率 = 每 4 物理步（200Hz @dt 2ms）
    """

    def __init__(self, robot, params: QuadParams | None = None):
        self.r = robot
        self.p = params or QuadParams()
        self.mass = float(robot.mass)
        names = sorted(robot.actuator_names)
        if names != ["t1", "t2", "t3", "t4"]:
            raise ValueError(
                f"QuadController 需要执行器 t1..t4（X 混控按此序），实际 {names}")
        L, k = self.p.arm_length, self.p.k_yaw
        # MIX: [T, tau_x, tau_y, tau_z] = MIX · [F1..F4]
        # 电机序 m1(+x,+y) m2(-x,+y) m3(-x,-y) m4(+x,-y)，yaw 符号 -,+,-,+
        self._mix = np.array([
            [1.0, 1.0, 1.0, 1.0],
            [L, L, -L, -L],       # tau_x = +Σ y_i·F_i（y=(+L,+L,-L,-L)）
            [-L, L, L, -L],       # tau_y = -Σ x_i·F_i（x=(+L,-L,-L,+L)）
            [-k, k, -k, k],
        ])
        self._mix_inv = np.linalg.inv(self._mix)
        self.hover_z_errors: list[float] = []   # record_hover=True 时收集

    def verify_against(self) -> dict:
        """混控一致性查询（yan-api 总则一「可查询」口径的最小面）：
        返回混控矩阵/参数/执行器名/机体质量——外部可对照资产文档复算（N4）。"""
        return {"actuator_names": sorted(self.r.actuator_names),
                "mix": self._mix.tolist(),
                "params": {"arm_length": self.p.arm_length,
                           "k_yaw": self.p.k_yaw,
                           "max_thrust": self.p.max_thrust,
                           "gravity": self.p.gravity},
                "mass_kg": self.mass,
                "hover_thrust_per_motor": self.mass * self.p.gravity / 4.0}

    def _rot(self) -> np.ndarray:
        q = self.r.get_pose()["quat"]
        w, x, y, z = q
        return np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])

    def step(self, target, target_yaw: float = 0.0, *,
             record_hover: bool = False) -> dict[str, float]:
        """一次外环：读位姿/速度 → PID → 混控 → set_ctrl（N，clamp 到上限）。"""
        p = self.p
        pose = self.r.get_pose()
        pos = np.asarray(pose["pos"], dtype=float)
        v = np.asarray(self.r.get_twist()["lin"], dtype=float)
        R = self._rot()
        roll = np.arctan2(R[2, 1], R[2, 2])
        pitch = np.arcsin(np.clip(-R[2, 0], -1.0, 1.0))
        yaw = np.arctan2(R[1, 0], R[0, 0])
        pqr = np.asarray(self.r.get_twist()["ang"], dtype=float)
        tp = np.asarray(target, dtype=float)
        # 位置 PD → 期望加速度（含重力前馈）
        acc = np.clip(p.kp_pos * (tp - pos) + p.kd_pos * (0.0 - v),
                      -p.acc_limit, p.acc_limit)
        acc[2] += p.gravity
        T = self.mass * acc[2] / max(R[2, 2], 0.5)
        # 期望姿态（yaw 系小角度：ax' = T·pitch/m，ay' = -T·roll/m）
        ax = acc[0] * np.cos(target_yaw) + acc[1] * np.sin(target_yaw)
        ay = -acc[0] * np.sin(target_yaw) + acc[1] * np.cos(target_yaw)
        pitch_d = float(np.clip(ax * self.mass / T, -p.tilt_limit, p.tilt_limit))
        roll_d = float(np.clip(-ay * self.mass / T, -p.tilt_limit, p.tilt_limit))
        ye = float(np.arctan2(np.sin(target_yaw - yaw), np.cos(target_yaw - yaw)))
        tau = np.array([p.kp_att * (roll_d - roll) - p.kd_att * pqr[0],
                        p.kp_att * (pitch_d - pitch) - p.kd_att * pqr[1],
                        p.kp_yaw * ye - p.kd_yaw * pqr[2]])
        F = self._mix_inv @ np.concatenate([[T], tau])
        F = np.clip(F, 0.0, p.max_thrust)
        cmd = {f"t{i + 1}": float(F[i]) for i in range(4)}
        self.r.set_ctrl(cmd)
        if record_hover:
            self.hover_z_errors.append(abs(float(pos[2]) - float(tp[2])))
        return cmd


__all__ = ["QuadController", "QuadParams"]
