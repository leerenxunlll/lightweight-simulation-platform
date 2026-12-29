# -*- coding: utf-8 -*-
"""SimpleCore：自研轻量运动学内核最小原型（M0 spike②）。

能力边界（诚实声明，与架构 v2 §6 一致）：
  - 有：差速小车运动学积分、重力（垂直自由落体）、平面摩擦减速、简单场地边界、
        地面图案函数采样式灰度传感器、固定步长确定性仿真。
  - 无：接触动力学 / 碰撞响应 / 关节动力学 / 柔体 / 轮胎滑移模型。
        抓取类任务请勿使用本内核（平台将路由到 MuJoCoCore）。

扩展接口形状（本期只定义不实现）：
  - JointNode：关节树节点（未来臂/多连杆资产的骨架）。
  - MountPoint：挂载点（未来夹爪/相机/臂上车换装机制）。
"""
from .world import World, WorldConfig
from .car import DiffDriveCar, CarParams
from .track import Track, rounded_rect_track
from .sensor import GraySensorArray
from .interfaces import JointNode, MountPoint, Capabilities, CAPABILITIES

__all__ = [
    "World", "WorldConfig", "DiffDriveCar", "CarParams",
    "Track", "rounded_rect_track", "GraySensorArray",
    "JointNode", "MountPoint", "Capabilities", "CAPABILITIES",
]
__version__ = "0.0.1-spike"