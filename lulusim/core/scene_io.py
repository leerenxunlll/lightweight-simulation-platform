# -*- coding: utf-8 -*-
"""场景文件存取（FR-23「场景=可序列化文件」，M1b b1；批复①c）。

格式（JSON，UTF-8，`newline="\n"`；文档根带 `schema_version`）：
```
{
  "type": "lulusim.scene",           # 文档类型标识
  "schema_version": 1,               # 本文件 schema 版本（与快照协议 version 同代数）
  "protocol_version": 1,             # 协议 §2.1 数值/坐标规范版本（quat [qw,qx,qy,qz]、
                                     # SI、z-up、禁欧拉角——协议 §0 硬性）
  "name": "scene",
  "options": {"timestep": ..., "integrator": ..., ...},   # None=未指定
  "entities": [
    {"id": 1, "kind": "ground", "name": "ground",
     "pose": {"pos": [x,y,z], "quat": [qw,qx,qy,qz]},
     "geom": {"shape": "plane", "size": [...], "rgba": [...], "friction": [...]},
     "mass": null, "asset_id": null, "params": {}, "on": null},
    ...
  ],
  "sensors": [{"type": "touch", "name": "cube_touch", "owner": "cube", "params": {}}]
}
```
对齐协议 §2.1 的约定：`geoms.kind` 枚举（box/sphere/cylinder/capsule/plane）、
quat 序 `[qw,qx,qy,qz]`、SI 单位、z-up、无欧拉角、实体 id 只增不重排（§0.5）。

已知边界（M1b 不展开）：`Entity.params` 仅支持 JSON 可序列化值（场景声明面）；
`add_car(params=…)`/`add_track(**track_params)` 透传内容按同规则处理。
"""
from __future__ import annotations

import json
from pathlib import Path

from .types import (
    Entity, GeomSpec, Pose, Scene, SensorSpec, SanityThresholds, SolverOptions,
)

SCENE_SCHEMA_VERSION = 1
PROTOCOL_VERSION = 1                 # 快照协议 §2.1 约定代数（当前 v1）

_OPTION_FIELDS = ("timestep", "integrator", "noslip_iterations", "impratio",
                  "cone", "iterations", "ls_iterations")
_SANITY_FIELDS = ("enabled", "disp_m", "speed_mps", "bounds",
                  "bounds_margin_m", "headroom_m")


def _geom_to_dict(g: GeomSpec | None) -> dict | None:
    if g is None:
        return None
    return {"shape": g.shape, "size": list(g.size),
            "rgba": list(g.rgba), "friction": list(g.friction)}


def _geom_from_dict(d: dict | None) -> GeomSpec | None:
    if d is None:
        return None
    return GeomSpec(shape=d["shape"], size=tuple(d["size"]),
                    rgba=tuple(d.get("rgba", (0.7, 0.7, 0.7, 1.0))),
                    friction=tuple(d.get("friction", (0.8, 0.05, 0.01))))


def scene_to_dict(scene: Scene) -> dict:
    """平台场景模型 → 可序列化 dict（确定性：键排序、float 用 repr 级往返）。"""
    opts = {f: getattr(scene.options, f) for f in _OPTION_FIELDS}
    entities = []
    for e in scene.entities:
        entities.append({
            "id": e.id, "kind": e.kind, "name": e.name,
            "pose": {"pos": list(e.pose.pos), "quat": list(e.pose.quat)},
            "geom": _geom_to_dict(e.geom),
            "mass": e.mass, "asset_id": e.asset_id,
            "params": e.params, "on": e.on,
        })
    sensors = [{"type": s.type, "name": s.name, "owner": s.owner,
                "params": s.params} for s in scene.sensors]
    sn = scene.sanity if scene.sanity is not None else SanityThresholds()
    return {
        "type": "lulusim.scene",
        "schema_version": SCENE_SCHEMA_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "name": scene.name,
        "options": opts,
        "sanity": {"enabled": bool(sn.enabled), "disp_m": float(sn.disp_m),
                   "speed_mps": float(sn.speed_mps),
                   "bounds": None if sn.bounds is None else [float(v) for v in sn.bounds],
                   "bounds_margin_m": float(sn.bounds_margin_m),
                   "headroom_m": float(sn.headroom_m)},
        "entities": entities,
        "sensors": sensors,
    }


def scene_from_dict(doc: dict) -> Scene:
    """dict → 平台场景模型。schema_version 不支持 → 显式报错（绝不猜字段）。"""
    if doc.get("type") != "lulusim.scene":
        raise ValueError(f"不是 lulusim 场景文件（type={doc.get('type')!r}）")
    sv = doc.get("schema_version")
    if sv != SCENE_SCHEMA_VERSION:
        raise ValueError(
            f"不支持的场景文件 schema_version={sv!r}（当前支持 {SCENE_SCHEMA_VERSION}）")
    if int(doc.get("protocol_version", PROTOCOL_VERSION)) != PROTOCOL_VERSION:
        raise ValueError(
            f"不支持的协议版本 protocol_version={doc.get('protocol_version')!r}")
    opts_raw = doc.get("options") or {}
    unknown = set(opts_raw) - set(_OPTION_FIELDS)
    if unknown:
        raise ValueError(f"场景文件含未知求解参数键：{sorted(unknown)}")
    sn_raw = doc.get("sanity")
    sanity = None
    if sn_raw is not None:
        bad = set(sn_raw) - set(_SANITY_FIELDS)
        if bad:
            raise ValueError(f"场景文件含未知 sanity 阈值键：{sorted(bad)}")
        sanity = SanityThresholds(**{k: sn_raw.get(k) for k in _SANITY_FIELDS
                                     if k in sn_raw})
    scene = Scene(name=doc.get("name", "scene"),
                  options=SolverOptions(**{k: opts_raw.get(k) for k in _OPTION_FIELDS}),
                  sanity=sanity)
    for ed in doc.get("entities", []):
        pose = ed.get("pose") or {}
        e = Entity(
            kind=ed["kind"], name=ed["name"], id=ed.get("id", -1),
            pose=Pose(pose.get("pos", (0.0, 0.0, 0.0)), pose.get("quat")),
            geom=_geom_from_dict(ed.get("geom")),
            mass=ed.get("mass"), asset_id=ed.get("asset_id"),
            params=dict(ed.get("params") or {}), on=ed.get("on"))
        scene._register(e, id=e.id if e.id and e.id > 0 else None)
    for sd in doc.get("sensors", []):
        scene.mount_sensor(sd["type"], sd["name"], owner=sd.get("owner"),
                           **dict(sd.get("params") or {}))
    return scene


def save_scene(scene: Scene, path: str | Path) -> Path:
    """场景存盘（.json，UTF-8，LF 换行；schema_version 必带）。"""
    p = Path(path)
    if p.suffix not in (".json", ".scene.json"):
        raise ValueError(f"场景文件扩展名须 .json（收到 {p.name!r}）")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(scene_to_dict(scene), f, ensure_ascii=False,
                  sort_keys=True, separators=(",", ":"))
        f.write("\n")
    return p


def load_scene(path: str | Path) -> Scene:
    """场景读盘。缺 schema_version / 版本不支持 → 显式 ValueError。"""
    p = Path(path)
    with open(p, "r", encoding="utf-8") as f:
        doc = json.load(f)
    return scene_from_dict(doc)
