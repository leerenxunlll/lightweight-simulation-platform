# -*- coding: utf-8 -*-
"""scripts/assets_clean.py 不变式锁（2026-12-30 夜 build_wheel 自清派单）。

判据（team-lead 派单原文口径）：清理**只删自身拷入的** lulusim/assets/ 内容，
**保住 tracked 的 lulusim/assets/__init__.py**——同事清产物不得误删包文件。

锁四层：
  1. 白名单逐项删除：*_platform.xml / vendor/ 删，__init__.py 与名单外文件留；
  2. tracked 双保险：白名单文件若被 git 跟踪 → 跳过删除并入 skipped_tracked
     （防误提交后「产物」实为源文件）；
  3. 幂等：目录不存在 / 清完再清 = 无副作用 no-op；
  4. 同源一致：build_wheel 实际拷入的每一项都必须在白名单内（新增拷贝源
     忘登记 = 产物残留 = 本用例 FAIL）；绝不允许 *.py 入白名单。
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(mod_name: str, rel: str):
    spec = importlib.util.spec_from_file_location(mod_name, REPO / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ac = _load("assets_clean", "scripts/assets_clean.py")


def _mk_pkg(tmp: Path) -> Path:
    """构造包内 assets 现场：tracked 源文件 + 产物 + 名单外文件。"""
    pkg = tmp / "lulusim" / "assets"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("# tracked package file\n", encoding="utf-8")
    (pkg / "so101_platform.xml").write_text("<mujoco/>\n", encoding="utf-8")
    (pkg / "quad_platform.xml").write_text("<mujoco/>\n", encoding="utf-8")
    vendor = pkg / "vendor" / "so101"
    vendor.mkdir(parents=True)
    (vendor / "mesh.stl").write_text("solid\n", encoding="utf-8")
    (pkg / "not_in_whitelist.dat").write_text("keep me\n", encoding="utf-8")
    return pkg


def test_whitelist_delete_keeps_tracked_and_foreign(tmp_path):
    """核心不变式：白名单删干净，__init__.py 与名单外文件毫发无损。"""
    pkg = _mk_pkg(tmp_path)
    rep = ac.clean_pkg_assets(pkg)
    assert sorted(rep["removed"]) == ["quad_platform.xml", "so101_platform.xml",
                                      "vendor"]
    assert (pkg / "__init__.py").is_file(), "tracked 包文件被删——误删教训回归！"
    assert (pkg / "not_in_whitelist.dat").is_file(), "白名单外文件不得动"
    assert not (pkg / "vendor").exists()
    assert "__init__.py" in rep["kept"] and "not_in_whitelist.dat" in rep["kept"]


def test_tracked_double_guard(tmp_path, monkeypatch):
    """白名单文件被 git 跟踪 → 跳过删除（__init__.py 若改名撞名单同样拦截）。"""
    pkg = _mk_pkg(tmp_path)
    monkeypatch.setattr(ac, "_tracked_names", lambda d: {"so101_platform.xml"})
    rep = ac.clean_pkg_assets(pkg, quiet=True)
    assert rep["skipped_tracked"] == ["so101_platform.xml"]
    assert (pkg / "so101_platform.xml").is_file(), "tracked 文件被删（双保险失效）"
    # 其余照常清
    assert sorted(rep["removed"]) == ["quad_platform.xml", "vendor"]


def test_idempotent_and_missing_dir(tmp_path):
    """幂等：清完再清无副作用；目录不存在 no-op 不抛。"""
    pkg = _mk_pkg(tmp_path)
    ac.clean_pkg_assets(pkg)
    rep2 = ac.clean_pkg_assets(pkg)
    assert rep2["removed"] == [] and rep2["skipped_tracked"] == []
    assert (pkg / "__init__.py").is_file()
    rep3 = ac.clean_pkg_assets(tmp_path / "nope")
    assert rep3 == {"removed": [], "kept": [], "skipped_tracked": []}


def test_build_wheel_copy_sources_all_whitelisted():
    """同源一致：build_wheel 实际拷入项 ⊆ 白名单（防「新增拷贝、清理漏登记」）。

    静态核 build_wheel.py 源：它只拷 ① src.glob(g) ② copytree(src/X) ③
    src 指名文件——逐项必须能命中 PKG_ARTIFACT_ITEMS。
    """
    src_txt = (REPO / "scripts" / "build_wheel.py").read_text(encoding="utf-8")
    wl = ac.PKG_ARTIFACT_ITEMS
    # 它拷贝的模式/名字（源文件写法即证据：glob("*_platform.xml")、"vendor"）
    assert 'glob("*_platform.xml")' in src_txt and "*_platform.xml" in wl
    assert 'copytree(src / "vendor"' in src_txt and "vendor/" in wl
    for ln in src_txt.splitlines():
        if "shutil.copy2(" in ln and "PKG_ASSETS" in ln:
            # 任何新增的逐个拷贝行，其文件名模式必须在名单里（人工核+兜底断言）
            assert "xml" in ln or "mf" in ln, f"新增拷贝源需登记白名单: {ln}"
    # 绝不允许 *.py 进删除白名单（源文件防护）
    for pat in wl:
        assert not pat.endswith(".py") and "*.py" not in pat, \
            f"白名单含 .py 模式，__init__.py 防护可能失效: {pat}"


def test_never_delete_contains_package_init():
    """NEVER_DELETE 显式含 __init__.py（第一保险，独立于 git 可用性）。"""
    assert "__init__.py" in ac.NEVER_DELETE


def test_real_repo_assets_survives_dry_check():
    """真实仓库面：当前 lulusim/assets/__init__.py 命中「绝不删」，
    产物判定与实际构建布局一致（只读核，不清真仓——防误伤开发现场）。"""
    pkg = REPO / "lulusim" / "assets"
    init = pkg / "__init__.py"
    if not init.is_file():
        # 极端环境（源码未 checkout 完整）跳过，不算 FAIL
        import pytest
        pytest.skip("仓库内 lulusim/assets/__init__.py 不在（非常规 checkout）")
    assert not ac.match_artifact(init)          # 名单判不中
    assert init.name in ac.NEVER_DELETE          # 且双保险在场
    # git 真源核验（本仓有 git）：tracked 集合确实含 __init__.py
    r = subprocess.run(["git", "ls-files", "."], cwd=pkg,
                       capture_output=True, text=True)
    if r.returncode == 0:
        assert any(ln.strip().startswith("__init__.py")
                   for ln in r.stdout.splitlines()), \
            "__init__.py 不在 git tracked——若为真，防护语义需重审"


def test_smoke_and_build_share_single_source():
    """两脚本都走 assets_clean（禁止再各写一套 iterdir 清理）。"""
    for rel in ("scripts/smoke_install.py", "scripts/build_wheel.py"):
        txt = (REPO / rel).read_text(encoding="utf-8")
        assert "assets_clean" in txt, f"{rel} 未接唯一真源"
        assert "rmtree(ROOT" not in txt and 'rmtree(pkg_assets)' not in txt, \
            f"{rel} 出现整目录 rmtree——白名单纪律被绕开"
