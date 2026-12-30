# -*- coding: utf-8 -*-
"""B11 / API-021a sanity 判定（L2 引擎无关；双后端共用同一判定，不写第二套）。

契约（ARCH-M1-001 §2c B11 扩展 = API-021a，**P1 硬门禁**）：
  步进监测自由体（free 关节体）三类越界 → events `kind="solver_warning"`
  + 日志双值并排打印；**不中断仿真**（契约 B11：绝不静默，用户自行处理）：
    1. `disp_m`   单步位移 > 阈值（默认 1.0m，疑似接触穿透/数值爆炸）
    2. `speed_mps` 速度 > 阈值（默认 50.0m/s，同族）
    3. `bounds`   位置越出场景物理合理界（自由体位置超界/高度超界，API-021a）

阈值「**可配置可查询**」（会签承诺，三方已签）：
  - 配置：`Scene(sanity=SanityThresholds(...))`（场景级，随场景文件存盘）
    或 `sim.set_sanity_thresholds(...)`（运行时可改）；
  - 查询：`sim.sanity_thresholds -> dict`（含解析后的 bounds，程序化可读）；
  - 事件 payload 增加 `threshold` 字段（+ `violations` 逐条 `{measured, threshold}`）
    → 触发时**双值可程序化读取**，并随日志并排打印（沿用 B7 双值断言纪律）。

场景物理合理界 `bounds = (xmin, xmax, ymin, ymax, zmin, zmax)`（世界系，m）：
  - 显式 `SanityThresholds(bounds=...)` → 按字面使用（不叠加 margin）；
  - 未显式 → **按场景声明自动推导**（地面视觉半宽 / 桌 / 障碍 / 物块 / 机器人
    基座 AABB 并集），再外扩 `bounds_margin_m`（默认 1.0m）。纯几何面声明、
    与引擎无关；无任何可推导实体（空场景）→ bounds=None，只做位移/速度两项。
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from .types import NameNotFoundError, SanityThresholds

# 自动推导 bounds 时机器人实体按「基座 + 保守工作包络」计（引擎无关几何面口径）
_ROBOT_HALF_XY = 0.5
_ROBOT_HEIGHT = 0.6

_ALLOWED_KEYS = ("enabled", "disp_m", "speed_mps", "bounds", "bounds_margin_m",
                 "headroom_m")
_AXES = ("x", "y", "z")

_HINT_DISP_SPEED = ("疑似接触穿透/数值爆炸：检查 TCP 偏置与初始位形（B6/B8）"
                    "——阈值可用 sim.sanity_thresholds 查、Scene(sanity=...) 调")
_HINT_BOUNDS = ("状态量越场景物理合理界（API-021a）：检查控制/推力分配是否发散，"
                "或场景 bounds 是否切合（sim.sanity_thresholds 可查询）")


def _entity_aabb(e) -> tuple[float, float, float, float, float, float] | None:
    g = e.geom
    px, py, pz = e.pose.pos
    if e.kind == "ground" and g is not None:
        hx = float(g.size[0])
        hy = float(g.size[1]) if len(g.size) > 1 else hx
        return (-hx, hx, -hy, hy, 0.0, 0.0)
    if e.kind == "robot":
        return (px - _ROBOT_HALF_XY, px + _ROBOT_HALF_XY,
                py - _ROBOT_HALF_XY, py + _ROBOT_HALF_XY, pz, pz + _ROBOT_HEIGHT)
    if g is None or e.kind not in ("table", "obstacle", "object"):
        return None
    if g.shape == "box":
        hx, hy, hz = (float(v) for v in g.size[:3])
    elif g.shape == "sphere":
        hx = hy = hz = float(g.size[0])
    elif g.shape in ("cylinder", "capsule"):
        hx = hy = float(g.size[0])
        hz = float(g.size[1])
    else:
        hx = hy = hz = float(max(g.size))
    return (px - hx, px + hx, py - hy, py + hy, pz - hz, pz + hz)


def scene_bounds(scene) -> tuple[float, float, float, float, float, float] | None:
    """按场景声明推导实体 AABB 并集（无任何可推导实体 → None）。"""
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for e in scene.entities:
        bb = _entity_aabb(e)
        if bb is None:
            continue
        xs += [bb[0], bb[1]]
        ys += [bb[2], bb[3]]
        zs += [bb[4], bb[5]]
    if not xs:
        return None
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def resolve_bounds(scene, th: SanityThresholds):
    """生效 bounds：显式字面使用；否则场景自动推导 + 外扩（x/y/zmin 用 margin，
    zmax 用 headroom——室内净空，防把正常悬停飞行误判为高度超界）。"""
    if th.bounds is not None:
        return th.bounds
    b = scene_bounds(scene)
    if b is None:
        return None
    m = float(th.bounds_margin_m)
    return (b[0] - m, b[1] + m, b[2] - m, b[3] + m, b[4] - m, b[5] + float(th.headroom_m))


def effective_thresholds(scene, th: SanityThresholds) -> dict:
    """可查询口径（sim.sanity_thresholds 返回同构 dict；每次新 dict，防外部改串）。"""
    b = resolve_bounds(scene, th)
    return {
        "enabled": bool(th.enabled),
        "disp_m": float(th.disp_m),
        "speed_mps": float(th.speed_mps),
        "bounds": None if b is None else [float(v) for v in b],
        "bounds_explicit": th.bounds is not None,
        "bounds_margin_m": float(th.bounds_margin_m),
        "headroom_m": float(th.headroom_m),
    }


def apply_changes(th: SanityThresholds, changes: dict) -> SanityThresholds:
    """运行时改阈值（sim.set_sanity_thresholds 落地；未知名带可用键列表报错）。"""
    bad = sorted(set(changes) - set(_ALLOWED_KEYS))
    if bad:
        raise NameNotFoundError("sanity 阈值键", bad[0], _ALLOWED_KEYS)
    return replace(th, **changes)


def evaluate(*, body: str, pos, prev_pos, vel, thresholds: dict) -> dict | None:
    """单步自由体判定（纯函数）。无越界 → None；有 → solver_warning payload。

    `thresholds` = effective_thresholds(...) 的 dict（bounds 已解析）。
    payload 保留 B11 既有键（body/disp_m/speed_mps/hint）并新增：
      - `threshold`: {disp_m, speed_mps, bounds}   ← API-021a 会签承诺字段
      - `violations`: [{kind, (axis), measured, threshold, excess}] ← 逐条双值
      - `position_m`: [x, y, z]
    """
    if not thresholds.get("enabled", True):
        return None
    p = np.asarray(pos, dtype=float)
    d = p - np.asarray(prev_pos, dtype=float)
    v = np.asarray(vel, dtype=float)
    disp = float(np.sqrt(d @ d))
    speed = float(np.sqrt(v @ v))
    th_disp = float(thresholds["disp_m"])
    th_speed = float(thresholds["speed_mps"])
    b = thresholds.get("bounds")
    violations: list[dict] = []
    if disp > th_disp:
        violations.append({"kind": "disp", "measured": disp,
                           "threshold": th_disp, "excess": disp - th_disp})
    if speed > th_speed:
        violations.append({"kind": "speed", "measured": speed,
                           "threshold": th_speed, "excess": speed - th_speed})
    if b is not None:
        for i, axis in enumerate(_AXES):
            lo, hi = float(b[2 * i]), float(b[2 * i + 1])
            val = float(p[i])
            if val < lo:
                violations.append({"kind": "bounds", "axis": axis, "measured": val,
                                   "threshold": lo, "excess": lo - val})
            elif val > hi:
                violations.append({"kind": "bounds", "axis": axis, "measured": val,
                                   "threshold": hi, "excess": val - hi})
    if not violations:
        return None
    kinds = {x["kind"] for x in violations}
    hints = []
    if kinds & {"disp", "speed"}:
        hints.append(_HINT_DISP_SPEED)
    if "bounds" in kinds:
        hints.append(_HINT_BOUNDS)
    return {
        "body": body,
        "disp_m": disp,
        "speed_mps": speed,
        "position_m": [float(v) for v in p],
        "threshold": {
            "disp_m": th_disp,
            "speed_mps": th_speed,
            "bounds": None if b is None else [float(x) for x in b],
        },
        "violations": violations,
        "hint": "；".join(hints),
    }


def format_warning(*, seq: int, sim_time: float, payload: dict) -> str:
    """日志文本（**双值并排**：越界物理量实测值 + 阈值，B7 双值断言纪律）。"""
    th = payload["threshold"]
    pairs = []
    for v in payload.get("violations", []):
        if v["kind"] == "bounds":
            pairs.append(f"越界物理量 bounds.{v['axis']} 实测 {v['measured']:.4g} m "
                         f"vs 阈值 {v['threshold']:.4g} m（超出 {v['excess']:.4g} m）")
        elif v["kind"] == "disp":
            pairs.append(f"单步位移实测 {v['measured']:.4g} m vs 阈值 {v['threshold']:.4g} m")
        else:
            pairs.append(f"速度实测 {v['measured']:.4g} m/s vs 阈值 {v['threshold']:.4g} m/s")
    pairs.append(f"disp 实测 {payload['disp_m']:.4g} m / 阈值 {th['disp_m']:.4g} m")
    pairs.append(f"speed 实测 {payload['speed_mps']:.4g} m/s / 阈值 {th['speed_mps']:.4g} m/s")
    if th.get("bounds") is not None:
        pairs.append("bounds 阈值 " + str([round(x, 3) for x in th["bounds"]]))
    return (f"solver_warning seq={seq} t={sim_time:.3f}s body={payload['body']} | "
            + " | ".join(pairs))
