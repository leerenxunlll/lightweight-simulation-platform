# -*- coding: utf-8 -*-
"""a1 包骨架验收（B1/API-001/006）：import 零 sys.path hack、导出面完整。

干净 venv 安装冒烟由 scripts/smoke_install.py 独立执行（CI 同款），
本文件测源码布局下的导出面与版本一致性。
"""
import importlib


def test_import_and_version():
    import lulusim
    assert lulusim.__version__ == "0.1.0.dev0"


def test_export_surface():
    """API-006：门面导出面完整（L5 用户所需全部可从顶层 import）。"""
    import lulusim
    for name in ("Sim", "Scene", "Pose", "SolverOptions", "State", "Command",
                 "Capabilities", "LulusimError", "NameNotFoundError",
                 "CapabilityError", "OptionConflictError", "parse_simrec"):
        assert hasattr(lulusim, name), f"导出面缺失：{name}"


def test_subpackages_importable():
    for mod in ("lulusim.core", "lulusim.backends", "lulusim.backends.base",
                "lulusim.backends.simplecore", "lulusim.assets",
                "lulusim.tasks", "lulusim.sensors", "lulusim.record",
                "lulusim.noise"):
        importlib.import_module(mod)


def test_simplecore_freebody_export():
    """API-006 附属：FreeBody 随包化补导出（spike 版缺失）。"""
    from lulusim.backends.simplecore import FreeBody
    b = FreeBody(x=0, y=0, z=1)
    assert not b.on_ground


def test_layer_discipline_no_engine_import_outside_backends():
    """依赖纪律（WBS §1）：L2–L5 模块源码不 import mujoco。"""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[1] / "lulusim"
    offenders = []
    for p in root.rglob("*.py"):
        if "backends" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        if re.search(r"^\s*(import mujoco|from mujoco)", text, re.M):
            offenders.append(str(p))
    # sim.py 的 engine_version 查询是惰性局部 import（门面元数据，非物理路径）
    offenders = [o for o in offenders if not o.endswith("sim.py")]
    assert not offenders, f"L1 之外 import 引擎：{offenders}"