# -*- coding: utf-8 -*-
"""L4 任务层：原语集（b5 已交付）+ 模板与评分器（b7 落地）。

已交付（b5，B10）：ik（限位感知 + SVD 截断 + 限速）/ fk / servo_to_pose /
wait_until_reached / safe_descend（61 采样扫掠，复用 showcase A7 方法）。
零引擎 import（只依赖 numpy + L5 Robot 门面 / L1 RobotView 查询面）。
"""
from .primitives import (
    fk, ik, safe_descend, servo_to_pose, wait_until_reached,
)
from .quad import QuadController, QuadParams

__all__ = ["fk", "ik", "servo_to_pose", "wait_until_reached", "safe_descend",
           "QuadController", "QuadParams"]
