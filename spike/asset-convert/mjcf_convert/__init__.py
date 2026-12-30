# -*- coding: utf-8 -*-
"""mjcf_convert —— MJCF → three.js 渲染资产出口（a5 工程化包）

由 convert_mjcf.py 预验证原型（FE-CONVERT-001 v1.2，架构师评审通过）整理为可复用模块。
对外入口：
    from mjcf_convert import convert
    result = convert(model_dir, out_dir, asset_id="ur5e", license_id="BSD-3-Clause")

红线与口径（不可静默变更）：
  - A13：视觉网格必须直取编译后 mesh_vert/mesh_normal/mesh_face（trimesh process=False）
  - 可见性：geom_group ∉ {3,4}（ASSET-SPEC-001 v1.5）；--include-group4 白名单另列 functional_*
  - stats 双口径：geom 实例主判定 + mesh 去重并列；场景件（world 直属）单列
  - 输出 scene/state 遵循 ARCH-SNAP-001 v1.0-frozen（xfrc 含 world 槽、quat [w,x,y,z]、SI+z-up）
"""
from .converter import (convert, ConvertError, find_scene_xml,  # noqa: F401
                        compute_cache_key, resolve_license, KNOWN_LICENSES)

__version__ = "0.1.1"