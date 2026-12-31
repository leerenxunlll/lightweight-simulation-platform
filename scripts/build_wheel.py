# -*- coding: utf-8 -*-
"""构建 lulusim wheel：把仓库根 assets/（单一真源）拷入包内后打包。

用法：python scripts/build_wheel.py [--out dist/] [--no-clean]
产物：dist/lulusim-*.whl（含 assets；lulusim/assets/ 为构建产物，git 忽略）。
收尾：默认清理包内构建产物（scripts/assets_clean.py 白名单逐项删，
**绝不碰 tracked 的 lulusim/assets/__init__.py**——2026-12-30 误删教训）。
纪律：vendor 上游文件零改动原样拷贝（P1 资产管线口径）。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG_ASSETS = ROOT / "lulusim" / "assets"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from assets_clean import clean_pkg_assets  # noqa: E402  （名单真源在 assets_clean）


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--no-clean", action="store_true",
                    help="打包后保留包内 assets（调试用）")
    args = ap.parse_args()

    src = ROOT / "assets"
    PKG_ASSETS.mkdir(parents=True, exist_ok=True)
    # 平台增强版 XML + vendor 原样 + manifest（reports/out 不随包分发）
    # 覆盖式拷贝（dirs_exist_ok）——不删目录，对误删防护/权限环境更稳
    for xml in src.glob("*_platform.xml"):
        shutil.copy2(xml, PKG_ASSETS / xml.name)
    shutil.copytree(src / "vendor", PKG_ASSETS / "vendor", dirs_exist_ok=True)
    mf = src / "manifest.json"
    if mf.is_file():
        shutil.copy2(mf, PKG_ASSETS / mf.name)
    print(f"[build] assets 拷入 {PKG_ASSETS}（vendor 原样）")

    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps",
                        "-w", args.out, str(ROOT)], cwd=ROOT)

    # 收尾自清（派单纪律：仓库不留构建产物副本；白名单逐项删，tracked 文件
    # 双重拦截——见 scripts/assets_clean.py 模块注释）
    if not args.no_clean:
        rep = clean_pkg_assets(PKG_ASSETS)
        print(f"[build] 自清 removed={rep['removed']} "
              f"skipped_tracked={rep['skipped_tracked']}"
              f"（__init__.py 恒保留在 kept 中）")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())