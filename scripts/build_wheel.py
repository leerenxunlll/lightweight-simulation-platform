# -*- coding: utf-8 -*-
"""构建 lulusim wheel：把仓库根 assets/（单一真源）拷入包内后打包。

用法：python scripts/build_wheel.py [--out dist/]
产物：dist/lulusim-*.whl（含 assets；lulusim/assets/ 为构建产物，git 忽略）。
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    args = ap.parse_args()

    src = ROOT / "assets"
    PKG_ASSETS.mkdir(parents=True, exist_ok=True)
    # 平台增强版 XML + vendor 原样 + manifest（reports/out 不随包分发）
    # 覆盖式拷贝（dirs_exist_ok）——不删目录，对误删防护/权限环境更稳
    for xml in src.glob("*_platform.xml"):
        shutil.copy2(xml, PKG_ASSETS / xml.name)
    shutil.copytree(src / "vendor", PKG_ASSETS / "vendor", dirs_exist_ok=True)
    print(f"[build] assets 拷入 {PKG_ASSETS}（vendor 原样）")

    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps",
                        "-w", args.out, str(ROOT)], cwd=ROOT)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())