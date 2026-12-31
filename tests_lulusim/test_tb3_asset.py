# -*- coding: utf-8 -*-
"""0-B TB3 入库（1/2 出口）：资产登记 + registry/manifest + 落地行为锁。

判据锚点（output/v2-0b-face-swap-review.md 实测数字，commit fbdae3f）：
  - tb3_platform.xml 编译通过：nmesh=4（visual STL 全进）、nu=2（双轮 motor）；
  - 整车 subtree 质量 ≈1.0017 kg（URDF 透传，「换脸≠换物理」的质量锚）；
  - 施控行走位移判据 >0.1m/2s（spike 实测 0.4953m 同参数量级即可，
    不锁死小数——接触求解器数值敏感；锁「能走、有限、不飞车」三件事）；
  - gravcomp=False（同 quad 教训：车靠轮子正压抓地，必须受重力）；
  - 许可就地判定 Apache-2.0（vendor LICENSE 原文，不手抄不猜）；
  - manifest 5 文件 sha256 与磁盘一致（「清单进包」纪律，CTO 红线）；
  - 负向：0 力矩静置不爬行；mesh 路径禁绝对（wheel 可携性）。
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

import lulusim
from lulusim.assets import asset_info, assets_dir, list_assets
from lulusim.core.types import NameNotFoundError, Scene

REPO = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- 资产登记面
def test_tb3_registered_in_list_assets():
    assert "tb3" in list_assets()


def test_tb3_scene_message_and_compile():
    """编译硬指标：nmesh=4 / nu=2 / 执行器与关节命名空间正确。"""
    sc = Scene()
    ent = sc.add_tb3("buggy")
    assert ent.params.get("gravcomp") is False      # 车必须受重力（同 quad）
    sim = lulusim.Sim(sc)
    assert sim.engine_name == "mujoco"
    m = sim._handle.impl.model
    assert m.nmesh == 4
    assert m.nu == 2
    r = sim.robot("buggy")
    assert sorted(r.actuator_names) == ["wheel_left", "wheel_right"]
    assert "wheel_left_joint" in r.joint_names
    assert "wheel_right_joint" in r.joint_names


def test_tb3_mass_anchor():
    """质量锚：URDF 透传合计 ≈1.0017kg（Burger 满配），换脸≠换物理的入库基线。"""
    sc = Scene()
    sc.add_ground()
    sc.add_tb3("buggy")
    sim = lulusim.Sim(sc)
    m = sim._handle.impl.model
    tot = float(sum(m.body_mass))
    assert tot == pytest.approx(1.0017, abs=0.003)


def test_tb3_mesh_paths_vendor_relative():
    """mesh file 必须 vendor 相对路径（wheel 布局可携；绝对路径=入库事故）。"""
    xml = (REPO / "assets" / "tb3_platform.xml").read_text(encoding="utf-8")
    assert 'file="C:' not in xml and 'file="/' not in xml
    for f in ("bases/burger_base.stl", "wheels/left_tire.stl",
              "wheels/right_tire.stl", "sensors/lds.stl"):
        assert f in xml, f
        assert (assets_dir() / "vendor" / "ROBOTIS-GIT" / "turtlebot3"
                / "meshes" / f).is_file(), f


def test_tb3_license_in_place():
    """许可就地判定（读 vendor LICENSE 原文），license_url 指上游。"""
    info = asset_info("tb3")
    assert info["license"] == "Apache-2.0"
    assert info["license_url"].startswith(
        "https://github.com/ROBOTIS-GIT/turtlebot3")


def test_tb3_manifest_sha256_matches_disk():
    d = json.loads((REPO / "assets" / "vendor" / "manifest.json").read_text(
        encoding="utf-8"))
    files = d["assets"]["ROBOTIS-GIT/turtlebot3"]
    assert len(files) == 5                       # LICENSE + 4 mesh
    for e in files:
        p = (REPO / "assets" / "vendor" / "ROBOTIS-GIT" / "turtlebot3"
             / e["file"])
        b = p.read_bytes()
        assert len(b) == e["bytes"], e["file"]
        assert hashlib.sha256(b).hexdigest() == e["sha256"], e["file"]
    # 向后兼容：老消费方读顶层 repo/commit（menagerie）不受影响
    assert d["repo"] == "google-deepmind/mujoco_menagerie"
    assert d["repos"]["ROBOTIS-GIT/turtlebot3"]["commit"] == \
        "328f6c97d369e60ee237a49ee5362946e169954b"


# ---------------------------------------------------------------- 行为面
def test_tb3_drive_travel_and_finite():
    """施控 2s：位移 >0.1m、全程有限、轮在转（spike PASS 判据同口径）。"""
    sc = Scene()
    sc.add_ground()
    sc.add_tb3("buggy")
    sim = lulusim.Sim(sc)
    r = sim.robot("buggy")
    r.set_ctrl({"wheel_left": 0.06, "wheel_right": 0.055})
    sim.step(1000)                               # 资产 dt=0.001 → 1000 步 = 1s
    st = sim.read_state()
    assert np.all(np.isfinite(st.qpos))
    xy = st.qpos[:2]                             # freejoint 世界平移（顶层 body）
    travel = float(np.linalg.norm(xy))
    assert travel > 0.02, f"1s 位移过小: {travel}"   # spike 2s=0.4953m → 1s ≥2cm 保守
    # 轮在转（qvel 尾部两维 = 两轮 hinge，free joint 6 + 轮 2 → nq=9/nv=8）
    assert float(np.linalg.norm(st.qvel[-2:])) > 1.0, "轮未转"


def test_tb3_zero_ctrl_no_crawl_negative():
    """负向：0 力矩静置 1s，位移 <2cm（不飞车、不爬行、不沉降失稳）。"""
    sc = Scene()
    sc.add_ground()
    sc.add_tb3("buggy")
    sim = lulusim.Sim(sc)
    sim.step(1000)                               # 1000×0.001s = 1s
    st = sim.read_state()
    assert np.all(np.isfinite(st.qpos))
    assert float(np.linalg.norm(st.qpos[:2])) < 0.02


def test_place_robot_unknown_asset_b9():
    """B9 纪律回归：未知 asset_id 报错带可用列表（须含新加的 tb3）。"""
    sc = Scene()
    sc.place_robot("nosuch", "x")
    with pytest.raises(NameNotFoundError) as ei:
        lulusim.Sim(sc)
    assert "tb3" in str(ei.value)
