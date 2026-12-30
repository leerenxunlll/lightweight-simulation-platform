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


def _validate_assets(bodies: list[dict], assets: list[dict]) -> None:
    """assets 表出口防线（B9 纪律：不许静默产坏包）。

    视口 `_makeGeom('mesh')` 用 `assets[].meshes[].name` 按名查表（必须 == geom.mesh）；
    查不到就走 asset_missing 跳过该 geom → 机械臂在画面里缺零件，而协议校验不报错。
    所以出口先自证：每个被引用的 mesh 名都必须能命中唯一一个 (asset, url)。
    """
    mesh_refs = {g["mesh"] for b in bodies for g in (b.get("geoms") or [])
                 if g.get("mesh")}
    if not mesh_refs:
        return
    seen: dict[str, str] = {}
    for a in assets or []:
        aid = a.get("asset_id")
        if not isinstance(aid, str) or not aid:
            raise ValueError("assets[] 缺 asset_id（协议 §2.1）")
        for m in a.get("meshes") or []:
            if not isinstance(m.get("name"), str) or not isinstance(m.get("url"), str):
                raise ValueError(
                    f"assets[{aid}].meshes 条目缺 name/url（协议 §2.1）")
            if m["name"] in seen:
                raise ValueError(
                    f"mesh name {m['name']!r} 在 assets 重复（{seen[m['name']]} / {aid}）"
                    "——视口按名查表会取到不确定的那个")
            seen[m["name"]] = aid
    missing = sorted(mesh_refs - set(seen))
    if missing:
        raise ValueError(
            f"scene 消息 assets 未覆盖 {len(missing)} 个 mesh geom 引用：{missing[:4]}"
            "…（视口会 asset_missing 静默跳件——出口拒绝产这种包；"
            "检查后端 scene_assets() 是否漏了带命名空间前缀的 mesh 名）")


def build_scene_msg(scene: Scene, *, engine: str, bodies: list[dict],
                    qpos_layout: list[str], qvel_layout: list[str],
                    revision: int = 1, scene_id: str | None = None,
                    assets: list[dict] | None = None,
                    sites: list[dict] | None = None) -> dict:
    """协议 §2.1 scene 消息——**字段严格按 v1.0-frozen，不加非协议键**
    （G1 的生效求解参数走 .simrec meta 的 effective_option，见 record.make_meta）。

    assets（协议 §2.1 已有字段，非新增）：
      `[{"asset_id", "license", "license_url", "meshes": [{"name", "url", "triangles"}]}]`
      mesh 的 `name` == geom.mesh（带机器人命名空间前缀，视口按名查表），
      `url` 走 L3 约定（`glb/<短名>.glb`，前缀可由 LULUSIM_MESH_URL_PREFIX 覆盖）。
    """
    if not bodies or bodies[0]["id"] != 0 or bodies[0]["name"] != "world":
        raise ValueError("bodies[0] 必须为 world（id 0）——协议 §2.2 xfrc 槽位硬约束")
    ids = [b["id"] for b in bodies]
    if len(set(ids)) != len(ids):
        raise ValueError("body id 重复（协议 §0.5 稳定性）")
    _validate_assets(bodies, assets or [])
    return {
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