# -*- coding: utf-8 -*-
"""lulusim — 噜噜轻量化竞赛仿真平台（M1 库形态，pip install lulusim）。

四步工作流（FR-23，纯 API 零内部路径）：
    import lulusim
    scene = lulusim.Scene()
    scene.add_ground(); scene.add_table(top_height=0.4)
    scene.place_robot("so101", "arm", pose=(0, 0, 0.4))
    scene.mount_sensor("framepos", "tcp_pos", owner="arm", site="tcp")
    sim = lulusim.Sim(scene)                    # auto 路由（可查 sim.engine_name）
    sim.command("arm", "ctrl", shoulder_pan=0.3)
    sim.step(500)
    print(sim.read_sensor("tcp_pos"))

分层（ARCH-WBS-001 §1）：core=L2 / backends=L1（唯一 import 引擎）/
assets=L3 / tasks=L4 / sensors=L3 / record=快照 / noise=非理想参数（M1b）。
本 __init__ 为 L5 门面 re-export（B1/API-006 导出面完整）。
"""
from .core.types import (
    Scene, Pose, SolverOptions, SanityThresholds, State, Command, Capabilities,
    LulusimError, NameNotFoundError, CapabilityError, OptionConflictError,
)
from .sim import Sim, __version__
from .robot import Robot
from .record import parse_simrec

__all__ = [
    "Sim", "Scene", "Pose", "SolverOptions", "SanityThresholds", "State",
    "Command", "Capabilities", "Robot", "LulusimError", "NameNotFoundError",
    "CapabilityError", "OptionConflictError", "parse_simrec", "__version__",
]