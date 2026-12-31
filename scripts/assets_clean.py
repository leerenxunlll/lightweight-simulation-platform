# -*- coding: utf-8 -*-
"""lulusim/assets/ 构建产物的「拷入 = 可清」唯一真源（防误删包文件）。

背景（2026-12-30 夜，CTO 复现）：wheel 构建把仓库根 assets/ 拷进包内
`lulusim/assets/`（git 忽略的构建产物），而包初始化模块
`lulusim/assets/__init__.py` 是 **tracked 源文件**。此前清理逻辑散在
scripts/smoke_install.py 里手写 iterdir——一旦有人「rm -rf lulusim/assets」
或在别处补一套 rmtree(目录)，就会连 `__init__.py` 一起带走（dev 环境
`from lulusim.assets import assets_dir` 当场断）。

纪律（本模块固化）：
  1. build_wheel 的**拷贝清单**与清理的**删除白名单**是同一份常量
     `PKG_ARTIFACT_ITEMS`——拷进来什么，才允许清什么；
  2. 删除是**逐项白名单删除**，绝不 rmtree 目录本身；
  3. `__init__.py` 等 tracked 文件双保险：不在白名单，且 git 可查时再核
     一遍 `git ls-files`（白名单外的一律保留，白名单内若被 git tracked
     则跳过并告警——防止有人把产物误提交进白名单模式覆盖的文件）；
  4. 目录不存在 = no-op（幂等），清理失败不抛穿（返回明细供调用方打日志）。

用法：
    from assets_clean import PKG_ARTIFACT_ITEMS, clean_pkg_assets
    report = clean_pkg_assets(ROOT / "lulusim" / "assets")
"""
from __future__ import annotations

import fnmatch
import shutil
import subprocess
import sys
from pathlib import Path

# 构建产物白名单（单一真源）：build_wheel 照此拷，clean 照此删。
# 目录项以 "/" 结尾；glob 项为 fnmatch 模式。任何 *.py 永不入名单。
PKG_ARTIFACT_ITEMS: tuple[str, ...] = ("*_platform.xml", "vendor/",
                                       "manifest.json")

# 绝对保护名单：无论如何不删（tracked 包文件，双保险第二层）
NEVER_DELETE: frozenset[str] = frozenset({"__init__.py"})


def _tracked_names(pkg_dir: Path) -> set[str] | None:
    """git ls-files 查 pkg_dir 下被跟踪的文件名；git 不可用返回 None。"""
    try:
        r = subprocess.run(["git", "ls-files", "."], cwd=pkg_dir,
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return {ln.strip().split("/", 1)[0] for ln in r.stdout.splitlines()
            if ln.strip()}


def match_artifact(child: Path) -> bool:
    """child 是否为构建产物：目录项只认「目录且同名」，glob 项只认「文件」。"""
    for pat in PKG_ARTIFACT_ITEMS:
        if pat.endswith("/"):
            if child.is_dir() and child.name == pat.rstrip("/"):
                return True
        elif child.is_file() and fnmatch.fnmatch(child.name, pat):
            return True
    return False


def clean_pkg_assets(pkg_dir: Path, *, quiet: bool = False) -> dict:
    """逐项删除 pkg_dir 下命中白名单的构建产物，返回 {"removed":[...],
    "kept":[...], "skipped_tracked":[...]}。

    幂等；目录不存在返回空明细。NEVER_DELETE 与 git tracked 双重拦截。
    """
    removed: list[str] = []
    kept: list[str] = []
    skipped_tracked: list[str] = []
    if not pkg_dir.is_dir():
        return {"removed": removed, "kept": kept,
                "skipped_tracked": skipped_tracked}
    tracked = _tracked_names(pkg_dir)
    for child in sorted(pkg_dir.iterdir()):
        name = child.name
        if name in NEVER_DELETE or not match_artifact(child):
            kept.append(name)
            continue
        if tracked is not None and name in tracked:
            # 白名单文件竟然被 git 跟踪——大概率误提交，保留并告警
            skipped_tracked.append(name)
            if not quiet:
                print(f"[assets_clean] 警告：{name} 命中产物白名单但被 git "
                      f"tracked，跳过删除（请人工核对该文件是否该入库）",
                      file=sys.stderr)
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
        removed.append(name)
    return {"removed": removed, "kept": kept,
            "skipped_tracked": skipped_tracked}


if __name__ == "__main__":
    # 手动清一次（同 smoke_install 收尾行为）
    rep = clean_pkg_assets(Path(__file__).resolve().parents[1]
                           / "lulusim" / "assets")
    print(f"[assets_clean] removed={rep['removed']} "
          f"kept={rep['kept']} skipped_tracked={rep['skipped_tracked']}")
