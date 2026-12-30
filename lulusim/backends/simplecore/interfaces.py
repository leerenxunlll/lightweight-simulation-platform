# -*- coding: utf-8 -*-
"""扩展点接口形状（M0 只定义形状，不实现——见 README 边界声明）。

这些 dataclass/Protocol 是未来自研内核长大的骨架：
  - 关节树：臂类资产 = JointNode 树（revolute/prismatic/fixed），本期小车不用。
  - 挂载点：车甲板挂臂、臂末端挂夹爪/相机，本期只留形状。
  - 能力声明：L2 任务路由依据（架构 v2 §2.6），SimpleCore 显式声明无接触动力学。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class Capabilities:
    """内核能力声明：任务路由据此选择后端，缺能力必须显式提示而非静默假结果。"""
    kinematics: bool = True
    gravity: bool = True
    planar_friction: bool = True
    contact_dynamics: bool = False   # SimpleCore 永远 False；抓取路由 MuJoCoCore
    raycast: bool = False            # 二期：超声/TOF/LiDAR 射线求交
    render_rgb: bool = False         # 二期：2D 投影简化渲染


CAPABILITIES = Capabilities()


@dataclass
class JointNode:
    """关节树节点（接口形状，未实现动力学）。

    未来：name + parent 构成树；joint_type 决定自由度；
    axis/limits 描述转轴与限位；child_link_geometry 描述连杆。
    """
    name: str
    joint_type: Literal["fixed", "revolute", "prismatic", "free"] = "fixed"
    axis: tuple = (0.0, 0.0, 1.0)
    limits: tuple | None = None          # (lower, upper)，rad 或 m
    origin_xyz: tuple = (0.0, 0.0, 0.0)
    origin_rpy: tuple = (0.0, 0.0, 0.0)
    children: list = field(default_factory=list)

    def add_child(self, node: "JointNode") -> "JointNode":
        raise NotImplementedError("关节树装配在 M1+ 实现（M0 仅接口形状）")


@dataclass
class MountPoint:
    """挂载点（接口形状，未实现装配）。

    未来：每个资产声明挂载点（车 deck_mount / 臂 tool_mount），
    Attachment（夹爪/相机/臂）声明 interface + capabilities，
    换装 = attach/detach，任务工程引用能力接口而非具体型号。
    """
    name: str
    parent_link: str
    pose_xyz: tuple = (0.0, 0.0, 0.0)
    pose_rpy: tuple = (0.0, 0.0, 0.0)
    interface: str = "generic"

    def attach(self, asset_id: str) -> None:
        raise NotImplementedError("挂载装配在 M1+ 实现（M0 仅接口形状）")