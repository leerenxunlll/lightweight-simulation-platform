# -*- coding: utf-8 -*-
"""L3 资产注册表 + 体检管线（asset_check 迁入在 b8；M1a 仅注册表查询）。

资产单一真源 = 仓库根 assets/（开发布局）或包内 assets/（wheel 构建拷入）。
"""
from __future__ import annotations

import os
from pathlib import Path


def assets_dir() -> Path:
    env = os.environ.get("LULUSIM_ASSETS_DIR")
    if env:
        return Path(env)
    pkg = Path(__file__).parent
    if any(pkg.glob("*_platform.xml")):
        return pkg                       # wheel 布局：构建脚本已拷入包内
    return pkg.parents[1] / "assets"     # 开发布局：仓库根 assets/（单一真源）


def list_assets() -> list[str]:
    return sorted(p.stem.removesuffix("_platform")
                  for p in assets_dir().glob("*_platform.xml"))