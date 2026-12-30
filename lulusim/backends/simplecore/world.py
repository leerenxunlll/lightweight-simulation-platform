# -*- coding: utf-8 -*-
"""World：固定步长仿真调度 + 重力（自由物体垂直落体）+ 平面摩擦 + 场地边界。

M0 边界（诚实声明）：
  - 重力只作用于 FreeBody（垂直 z 落体，落地即停，无反弹）；小车贴地不涉及 z。
  - 平面摩擦：小车无指令轮速指数衰减（car.py）；FreeBody 落地后水平速度衰减。
  - 边界：越界标记 out_of_bounds（不反弹不碰撞），由任务层判罚——符合竞赛出界判定。
  - 无物体间碰撞/接触（能力声明 contact_dynamics=False）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .car import DiffDriveCar
from .track import Track


@dataclass
class WorldConfig:
    dt: float = 0.005          # 固定物理步长 s（200Hz）
    gravity: float = 9.81
    ground_friction_decay: float = 4.0   # FreeBody 落地后水平速度衰减率 1/s


@dataclass
class FreeBody:
    """最小自由物体：重力落体 + 落地摩擦（演示重力/摩擦能力，非接触动力学）。"""
    x: float
    y: float
    z: float
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    radius: float = 0.02       # 触地高度（几何半径，非碰撞体）

    @property
    def on_ground(self) -> bool:
        return self.z <= self.radius + 1e-9


class World:
    def __init__(self, track: Track, config: WorldConfig | None = None):
        self.track = track
        self.cfg = config or WorldConfig()
        self.cars: list[DiffDriveCar] = []
        self.bodies: list[FreeBody] = []
        self.time = 0.0
        self.out_of_bounds = False

    def add_car(self, car: DiffDriveCar) -> DiffDriveCar:
        self.cars.append(car)
        return car

    def add_body(self, body: FreeBody) -> FreeBody:
        self.bodies.append(body)
        return body

    def step(self, n: int = 1) -> None:
        dt, g = self.cfg.dt, self.cfg.gravity
        for _ in range(n):
            for car in self.cars:
                car.step(dt)
                xmin, xmax, ymin, ymax = self.track.bounds
                if not (xmin <= car.x <= xmax and ymin <= car.y <= ymax):
                    self.out_of_bounds = True
            for b in self.bodies:
                if not b.on_ground:
                    b.vz -= g * dt
                    b.x += b.vx * dt
                    b.y += b.vy * dt
                    b.z += b.vz * dt
                    if b.z <= b.radius:
                        b.z, b.vz = b.radius, 0.0   # 落地即停（无反弹，M0 边界）
                else:
                    decay = np.exp(-self.cfg.ground_friction_decay * dt)
                    b.vx *= decay
                    b.vy *= decay
                    b.x += b.vx * dt
                    b.y += b.vy * dt
            self.time += dt