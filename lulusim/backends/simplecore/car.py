# -*- coding: utf-8 -*-
"""差速小车：左右轮速 → 位姿积分（运动学），可选一阶惯性 + 平面摩擦减速。

模型口径（诚实边界）：
  - 轮不打滑假设（竞赛循迹精度需求下成立，架构 v2 §3.1）；
  - 电机一阶惯性时间常数 tau 模拟加速迟滞（可选，tau=0 即纯运动学）；
  - 无指令时平面摩擦使轮速指数衰减（简化摩擦模型，非库仑摩擦锥）；
  - 重力：本车贴地行驶 z 恒 0；World 对自由物体提供垂直重力（见 world.py）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class CarParams:
    wheel_radius: float = 0.032     # 轮半径 m
    wheel_base: float = 0.14        # 左右轮距 m
    max_wheel_speed: float = 25.0   # 轮角速度上限 rad/s（≈0.8 m/s 线速度）
    tau: float = 0.08               # 电机一阶惯性时间常数 s（0=纯运动学）
    friction_decay: float = 3.0     # 无指令时轮速衰减率 1/s（平面摩擦简化）
    sensor_offset: float = 0.09     # 灰度传感器排前置距离 m（相对车中心）
    sensor_spacing: float = 0.018   # 相邻灰度传感器间距 m


class DiffDriveCar:
    """状态：x, y, theta（世界系）+ wl, wr（实际左右轮角速度）。

    指令：set_wheel_speeds(wl_cmd, wr_cmd)，rad/s；None 表示松开（摩擦减速）。
    """

    def __init__(self, params: CarParams | None = None,
                 x: float = 0.0, y: float = 0.0, theta: float = 0.0):
        self.p = params or CarParams()
        self.x, self.y, self.theta = x, y, theta
        self.wl = self.wr = 0.0
        self._cmd: tuple[float, float] | None = (0.0, 0.0)

    # ---- 指令接口（未来 L2 指令总线的落点） ----
    def set_wheel_speeds(self, wl: float | None, wr: float | None) -> None:
        if wl is None or wr is None:
            self._cmd = None
        else:
            m = self.p.max_wheel_speed
            self._cmd = (float(np.clip(wl, -m, m)), float(np.clip(wr, -m, m)))

    # ---- 状态读取（未来 L2 统一状态的落点） ----
    @property
    def pose(self) -> tuple[float, float, float]:
        return self.x, self.y, self.theta

    @property
    def speed(self) -> float:
        """车体线速度 m/s。"""
        return (self.wl + self.wr) * 0.5 * self.p.wheel_radius

    def step(self, dt: float) -> None:
        p = self.p
        # 1) 轮速 dynamics：一阶趋近指令 / 无指令摩擦衰减
        if self._cmd is None:
            decay = np.exp(-p.friction_decay * dt)
            self.wl *= decay
            self.wr *= decay
        elif p.tau > 0.0:
            a = 1.0 - np.exp(-dt / p.tau)
            self.wl += a * (self._cmd[0] - self.wl)
            self.wr += a * (self._cmd[1] - self.wr)
        else:
            self.wl, self.wr = self._cmd

        # 2) 差速运动学（精确弧线积分，dt 内轮速视为常量）
        r, b = p.wheel_radius, p.wheel_base
        v = (self.wl + self.wr) * 0.5 * r
        omega = (self.wr - self.wl) * r / b
        if abs(omega) > 1e-12:
            self.x += v / omega * (np.sin(self.theta + omega * dt) - np.sin(self.theta))
            self.y += v / omega * (-np.cos(self.theta + omega * dt) + np.cos(self.theta))
            self.theta += omega * dt
        else:
            self.x += v * np.cos(self.theta) * dt
            self.y += v * np.sin(self.theta) * dt
        self.theta = float(np.arctan2(np.sin(self.theta), np.cos(self.theta)))  # wrap [-π,π)

    # ---- 传感器安装位（M0 硬编码前置排；M1+ 走 MountPoint） ----
    def sensor_positions(self, n: int) -> np.ndarray:
        """n 个灰度传感器的世界坐标 (n,2)，沿车前横排布置。"""
        c, s = np.cos(self.theta), np.sin(self.theta)
        offsets = (np.arange(n) - (n - 1) / 2.0) * self.p.sensor_spacing
        fx, fy = self.x + c * self.p.sensor_offset, self.y + s * self.p.sensor_offset
        return np.stack([fx - s * offsets, fy + c * offsets], axis=1)