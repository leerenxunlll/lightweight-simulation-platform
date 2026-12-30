# -*- coding: utf-8 -*-
"""赛道：地面图案函数（黑线白底），传感器直接采样函数值，不依赖渲染。

M0 赛道 = 圆角矩形闭环（两段直线 + 两个 180° 弯道），满足「直线+弯道黑线」要求。
黑线以「到中心线最近距离 < 半线宽」定义，中心线距离函数解析可算（点到线段/圆弧）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Track:
    """圆角矩形赛道。

    几何：中心线由 4 段组成——上下两条直线段 + 左右两个半圆弧。
    参数：straight_len 直线段长（m），radius 弯道半径（m），line_width 黑线宽（m）。
    坐标：赛道中心在原点，直线沿 x 方向，闭环逆时针。

    bounds（B2 修复，ARCH-M1-001）：默认 None → 由几何自动推导
    （中心线外包盒 + margin）；显式传入则尊重用户值（竞赛自定义出界区）。
    """
    straight_len: float = 2.0
    radius: float = 0.5
    line_width: float = 0.025
    margin: float = 0.5                    # 自动 bounds 在中心线外包盒外的余量 m
    bounds: tuple | None = None            # None=由几何自动推导（B2）；显式值尊重用户

    def __post_init__(self):
        if self.bounds is not None:
            self.bounds = tuple(self.bounds)

    def __getattribute__(self, name):
        # B2：bounds 未显式指定（None）时由几何自动推导；显式值原样返回。
        # 用 __getattribute__ 而非 property：dataclass 生成的 __init__ 直赋
        # 实例字典会遮蔽类 property（同名 field+property 的经典坑）。
        if name == "bounds":
            b = object.__getattribute__(self, "__dict__").get("bounds")
            if b is None:
                h = self.half_straight
                r, m = self.radius, self.margin
                return (-(h + r + m), h + r + m, -(r + m), r + m)
            return b
        return object.__getattribute__(self, name)

    @property
    def half_straight(self) -> float:
        return self.straight_len / 2.0

    @property
    def lap_length(self) -> float:
        """中心线周长（解析）。"""
        return 2.0 * self.straight_len + 2.0 * np.pi * self.radius

    def centerline_distance(self, x: float, y: float) -> float:
        """点 (x,y) 到赛道中心线的最短距离（解析，向量化友好）。"""
        h, r = self.half_straight, self.radius
        # 上直线 y=+r, x∈[-h,h]；下直线 y=-r
        d_top = abs(y - r) if -h <= x <= h else np.hypot(x - np.clip(x, -h, h), y - r)
        d_bot = abs(y + r) if -h <= x <= h else np.hypot(x - np.clip(x, -h, h), y + r)
        # 右半圆 圆心(h,0)，取 x>=h 侧；左半圆 圆心(-h,0)，取 x<=-h 侧
        d_right = abs(np.hypot(x - h, y) - r) if x >= h else np.hypot(x - h, max(y, 0.0) if y >= 0 else min(y, 0.0)) + 0.0
        d_left = abs(np.hypot(x + h, y) - r) if x <= -h else np.hypot(x + h, max(y, 0.0) if y >= 0 else min(y, 0.0)) + 0.0
        # 半圆只覆盖外侧半平面；内侧点由直线段距离兜底（clip 已处理）
        return float(min(d_top, d_bot, d_right, d_left))

    def gray_at(self, x: float, y: float) -> float:
        """灰度采样：黑线上 0.0，白底 1.0（理想二值，噪声由传感器层加）。"""
        return 0.0 if self.centerline_distance(x, y) <= self.line_width / 2.0 else 1.0

    def nearest_centerline_point(self, x: float, y: float) -> tuple[float, float, float]:
        """最近中心线点 (cx, cy, s)：s 为沿逆时针方向从 (h,-r)（下直线右端起点为0）
        计的弧长进度，用于圈数判定。返回 (cx, cy, s∈[0, lap_length))。"""
        h, r = self.half_straight, self.radius
        L = self.lap_length
        # 参数化（逆时针）：下直线从 (-h,-r)→(h,-r) s∈[0, straight]
        # 右半圆 (h,-r)→(h,r) s∈[straight, straight+πr]，角度从 -π/2 → +π/2
        # 上直线 (h,r)→(-h,r) s∈[straight+πr, 2*straight+πr]
        # 左半圆 (-h,r)→(-h,-r) s∈[2*straight+πr, L]，角度 π/2 → 3π/2
        candidates = []
        # 下直线
        cx = np.clip(x, -h, h)
        candidates.append((np.hypot(x - cx, y + r), cx, -r, (cx + h)))
        # 上直线
        candidates.append((np.hypot(x - cx, y - r), cx, r, self.straight_len + np.pi * r + (h - cx)))
        # 右半圆
        ang = np.clip(np.arctan2(y, x - h), -np.pi / 2, np.pi / 2)
        px, py = h + r * np.cos(ang), r * np.sin(ang)
        candidates.append((np.hypot(x - px, y - py), px, py, self.straight_len + (ang + np.pi / 2) * r))
        # 左半圆
        ang2 = np.arctan2(y, x + h)
        ang2 = np.clip(ang2 if ang2 >= -np.pi / 2 else ang2 + 2 * np.pi, np.pi / 2, 3 * np.pi / 2)
        px2, py2 = -h + r * np.cos(ang2), r * np.sin(ang2)
        candidates.append((np.hypot(x - px2, y - py2), px2, py2, 2 * self.straight_len + np.pi * r + (ang2 - np.pi / 2) * r))
        d, cx, cy, s = min(candidates, key=lambda c: c[0])
        return float(cx), float(cy), float(s % L)


def rounded_rect_track() -> Track:
    """M0 默认赛道：2m 直线 + 0.5m 半径弯道，25mm 黑线（近似智能车赛 PVC 赛道线宽）。"""
    return Track()