# -*- coding: utf-8 -*-
"""SimpleCore 自研运动学内核（M0 spike 迁入，ARCH-WBS-001 a2/高见远批复④）。

能力边界（诚实声明，与架构 v2 §6 一致）：
  - 有：差速小车运动学积分、重力（垂直自由落体）、平面摩擦减速、场地边界、
        地面图案函数采样式灰度传感器、固定步长确定性仿真。
  - 无：接触动力学 / 碰撞响应 / 关节动力学 / 柔体 / 轮胎滑移模型。
        抓取类任务请勿使用本内核（平台路由到 MuJoCoCore）。

迁入变更（仅两处，其余与 spike 逐字一致）：
  - Track.bounds 改为几何自动推导 property（B2，ARCH-M1-001 对策）；
    显式 bounds 兼容：Track(bounds=(...)) 仍可用（__post_init__ 收编）。
  - __init__ 导出 FreeBody（API-006 导出面缺失随包化修复）。
"""
from .world import World, WorldConfig, FreeBody
from .car import DiffDriveCar, CarParams
from .track import Track, rounded_rect_track
from .sensor import GraySensorArray
from .interfaces import JointNode, MountPoint, Capabilities, CAPABILITIES

__all__ = [
    "World", "WorldConfig", "FreeBody", "DiffDriveCar", "CarParams",
    "Track", "rounded_rect_track", "GraySensorArray",
    "JointNode", "MountPoint", "Capabilities", "CAPABILITIES",
]
__version__ = "0.1.0.dev0"