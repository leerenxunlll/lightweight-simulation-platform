# -*- coding: utf-8 -*-
"""EngineBackend Protocol（L1 引擎适配层契约）。

版本：v1.1-draft（additive：v1.0 七方法签名不动，新增 edit_scene +
capabilities.runtime_edit；待架构师确认后生效——契约先于实现）。
依据：架构 v2 §2.6 / ARCH-M1-001 B14 / 高见远 2026-12-30 批复③。

纪律：
  - 仅 lulusim/backends/ 允许 import 引擎；
  - 缺能力调用必须抛 CapabilityError（显式），禁止静默 no-op；
  - edit_scene 后旧 Handle 必须失效（使用即报错，B14 负向用例）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence, runtime_checkable

import numpy as np

from ..core.types import Capabilities, Command, Scene, State

PROTOCOL_VERSION = "1.1-draft"


@dataclass
class Handle:
    """后端会话句柄。edit_scene 后旧句柄置 invalidated=True（使用即报错）。"""
    backend: str
    session_id: int
    revision: int = 1
    invalidated: bool = False
    impl: Any = None                   # 后端私有实现对象（上层不得触碰）

    def check_valid(self) -> None:
        if self.invalidated:
            from ..core.types import LulusimError
            raise LulusimError(
                f"Handle 已失效（session={self.session_id} rev={self.revision}）："
                "场景编辑后请使用 edit_scene 返回的新 Handle（B14：旧引用不静默悬挂）")


@runtime_checkable
class EngineBackend(Protocol):
    """引擎适配接口。v1.0 七方法 + v1.1 additive edit_scene。"""

    name: str
    capabilities: Capabilities

    def load_scene(self, scene: Scene, *,
                   hw_errors: dict | None = None) -> Handle: ...
    def step(self, h: Handle, n: int = 1) -> None: ...
    def read_state(self, h: Handle) -> State: ...
    def write_command(self, h: Handle, cmd: Command) -> None: ...
    def raycast(self, h: Handle, origin: Sequence[float],
                direction: Sequence[float]) -> Any: ...
    def snapshot(self, h: Handle) -> dict: ...
    def render_rgb(self, h: Handle, camera: str) -> np.ndarray: ...

    # ---- v1.1 additive（B14）----
    def edit_scene(self, h: Handle, ops: Sequence[dict]) -> Handle:
        """运行时场景编辑：ops 按名增删实体 → recompile → qpos/qvel/ctrl
        按名迁移 → revision+1；旧 h 置 invalidated。ops schema 见契约（待批）。"""
        ...