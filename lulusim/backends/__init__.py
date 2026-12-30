# -*- coding: utf-8 -*-
"""L1 引擎适配层：唯一允许 import 引擎的层。

后端注册表：get_backend(name)。惰性导入——mujoco 后端仅在被选中时 import。
"""
from __future__ import annotations

from .base import EngineBackend, Handle, PROTOCOL_VERSION

_REGISTRY = {"simplecore", "mujoco"}


def get_backend(name: str) -> EngineBackend:
    if name == "simplecore":
        from .simplecore.backend import SimpleCoreBackend
        return SimpleCoreBackend()
    if name == "mujoco":
        from .mujoco.backend import MuJoCoBackend
        return MuJoCoBackend()
    from ..core.types import NameNotFoundError
    raise NameNotFoundError("backend", name, sorted(_REGISTRY))


def route_backend(scene, requested: str = "auto") -> str:
    """engine="auto" 路由规则（确定性、可查询——高见远批复①a）。

    规则（写进契约 docs/l5-api-draft.md）：按场景实体/传感器声明的能力需求匹配：
      R1 场景含 robot（资产关节体）/object（自由接触体）/camera/touch/framepos
         传感器 → 需要 contact_dynamics 或 render_rgb → mujoco；
      R2 场景仅 car/track/ground/gray → simplecore；
      R3 空场景 → simplecore（最小内核）。
    显式 engine=... 时不路由，但能力缺口在 load_scene/调用点显式报错。
    """
    if requested != "auto":
        if requested not in _REGISTRY:
            from ..core.types import NameNotFoundError
            raise NameNotFoundError("backend", requested, sorted(_REGISTRY))
        return requested
    needs_mujoco = any(
        e.kind in ("robot", "object") for e in scene.entities
    ) or any(
        s.type in ("camera", "touch", "framepos") for s in scene.sensors
    )
    return "mujoco" if needs_mujoco else "simplecore"


__all__ = ["EngineBackend", "Handle", "PROTOCOL_VERSION", "get_backend", "route_backend"]