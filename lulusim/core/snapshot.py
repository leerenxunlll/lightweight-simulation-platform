# -*- coding: utf-8 -*-
"""scene 消息拼装（ARCH-SNAP-001 v1.0-frozen §2.1）——引擎无关。

输入：平台 Scene + 后端提供的 body 表/layout（平台自有类型），
输出：协议 scene 消息 dict。不 import 引擎。

body 表条目（后端责任，见各 backend.scene_bodies()）：
  {"id": int, "name": str, "parent": int|None,
   "geoms": [...], "joint": {...}|None}
id 稳定性（§0.5）：id 一经声明终身稳定；world=0 必须存在。
"""
from __future__ import annotations

import uuid

from .types import Scene

SCHEMA_VERSION = 1                       # 协议 version（schema 版本，非内容版本）


def build_scene_msg(scene: Scene, *, engine: str, bodies: list[dict],
                    qpos_layout: list[str], qvel_layout: list[str],
                    revision: int = 0, scene_id: str | None = None,
                    assets: list[dict] | None = None,
                    sites: list[dict] | None = None,
                    effective_option: dict | None = None) -> dict:
    if not bodies or bodies[0]["id"] != 0 or bodies[0]["name"] != "world":
        raise ValueError("bodies[0] 必须为 world（id 0）——协议 §2.2 xfrc 槽位硬约束")
    ids = [b["id"] for b in bodies]
    if len(set(ids)) != len(ids):
        raise ValueError("body id 重复（协议 §0.5 稳定性）")
    msg = {
        "type": "scene",
        "version": SCHEMA_VERSION,
        "revision": revision,
        "scene_id": scene_id or str(uuid.uuid4()),
        "engine": engine,
        "qpos_layout": qpos_layout,
        "qvel_layout": qvel_layout,
        "bodies": bodies,
        "assets": assets or [],
        "sites": sites or [],
    }
    # G1 批复②：生效 option 必须可查询且写入 scene meta（物理约定可校验）。
    # 双引擎同 schema：SimpleCore 无 solver option 时置 null（字段恒在）。
    msg["effective_option"] = effective_option
    return msg