# -*- coding: utf-8 -*-
"""L3 资产注册表 + 体检管线（asset_check 迁入在 b8；M1a 仅注册表查询）。

资产单一真源 = 仓库根 assets/（开发布局）或包内 assets/（wheel 构建拷入）。

许可元数据（scene 消息 assets[].license / license_url 的数据来源，M1b assets 出口）：
  - `license` 从 vendor 目录 LICENSE 原文**就地判定**（不手抄、不猜）；
  - `license_url` 指上游仓库 LICENSE 原文地址（与 a5 转换器 KNOWN_LICENSES 同源同值）；
  - 查无资产 / 判不出许可 → 显式报错（不静默留空）。
"""
from __future__ import annotations

import os
from pathlib import Path

# asset_id → vendor 子目录（assets/vendor/<dir>/LICENSE）
_VENDOR_DIR = {
    "so101": "robotstudio_so101",
    "ur5e": "universal_robots_ur5e",
    "xarm7": "ufactory_xarm7",
    "rebot_devarm": "seeed_rebot_devarm",
    # 0-B 换脸小车：非 menagerie 源，上游组织目录另起（manifest 带 repos 表）
    "tb3": "ROBOTIS-GIT/turtlebot3",
}

# license_url：上游仓库 LICENSE 原文（与 a5 转换器 mjcf_convert.KNOWN_LICENSES 同值；
# 三者来源 = assets/vendor/manifest.json 的 repo/commit 对应路径）。
_LICENSE_URL = {
    "so101": "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE",
    "ur5e": ("https://github.com/google-deepmind/mujoco_menagerie/blob/main/"
             "universal_robots_ur5e/LICENSE"),
    "xarm7": ("https://github.com/google-deepmind/mujoco_menagerie/blob/main/"
              "ufactory_xarm7/LICENSE"),
    "rebot_devarm": ("https://github.com/google-deepmind/mujoco_menagerie/blob/main/"
                     "seeed_rebot_devarm/LICENSE"),
    "tb3": "https://github.com/ROBOTIS-GIT/turtlebot3/blob/main/LICENSE",
}

# 视口按 assets.meshes[].url 取 GLB（相对演示页/assetBaseUrl）；约定前缀可环境变量覆盖。
_DEFAULT_MESH_URL_PREFIX = "glb/"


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


def detect_license(license_text: str) -> str:
    """凭 LICENSE 原文判定 SPDX 口径（只认可确证的三类；判不出抛错不猜）。"""
    head = license_text[:4000]
    if "Apache License" in head and "Version 2.0" in head:
        return "Apache-2.0"
    if head.lstrip().startswith("MIT License"):
        return "MIT"
    if "Neither the name of the copyright holder" in head:
        return "BSD-3-Clause"            # BSD 三条款（含 "may not be used to endorse"）
    raise ValueError(
        "无法从 LICENSE 原文判定许可（非 Apache-2.0/MIT/BSD-3-Clause 之一）——"
        "请人工核对后登记，不静默留空")


def asset_info(asset_id: str) -> dict:
    """资产许可元数据（scene.assets[] 用）：{"asset_id", "license", "license_url"}。

    查无资产 → NameNotFoundError 带可用资产名列表（B9 纪律）。
    """
    from ..core.types import NameNotFoundError

    d = _VENDOR_DIR.get(asset_id)
    if d is None:
        raise NameNotFoundError("asset（许可登记）", asset_id, sorted(_VENDOR_DIR))
    lic_file = assets_dir() / "vendor" / d / "LICENSE"
    if not lic_file.is_file():
        raise NameNotFoundError(
            "asset LICENSE 原文", str(lic_file),
            sorted(p.parent.name for p in (assets_dir() / "vendor").glob("*/LICENSE")))
    lic = detect_license(lic_file.read_text(encoding="utf-8"))
    return {"asset_id": asset_id, "license": lic,
            "license_url": _LICENSE_URL.get(asset_id, "")}


def mesh_url(asset_id: str, mesh_name: str) -> str:
    """mesh → GLB url 约定（协议 §2.1 assets.meshes[].url）。

    约定：`<prefix><短名>.glb`；短名 = mesh 名最后一段（`arm/base_so101_v2` →
    `base_so101_v2`，与 a5 转换器 export_meshes 的 `glb/<name>.glb` 产物同名）。
    prefix 默认 `glb/`，可用环境变量 `LULUSIM_MESH_URL_PREFIX` 覆盖（如 `assets/so101/`）。
    """
    prefix = os.environ.get("LULUSIM_MESH_URL_PREFIX", _DEFAULT_MESH_URL_PREFIX)
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    short = mesh_name.rsplit("/", 1)[-1]
    return f"{prefix}{short}.glb"
