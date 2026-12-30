# -*- coding: utf-8 -*-
"""assets 出口验收（M1b 体验缺口①：scene 消息 assets 恒为空 → 视口加载不了 GLB）。

协议依据：`state-snapshot-protocol.md` v1.0-frozen §2.1 —— `assets` 是**已有字段**
（`[{"asset_id", "meshes": [{"name", "url", "triangles"}]}]`），本项只填值，不动协议文本。

判据：
  正向 1. 场景放机器人 → scene.assets 非空；asset_id/license/license_url 就地从 vendor
         LICENSE 判定（so101=Apache-2.0 / xarm7=BSD-3-Clause / ur5e=BSD-3-Clause /
         rebot_devarm=MIT）
  正向 2. 每个 body.geoms[].mesh 引用都能在 assets[].meshes[] 里按 name 命中
         （视口 `_makeGeom` 按名查表 → 命中=能画出零件），且 triangles == 编译后
         model.mesh_facenum（A9 面数同源）
  正向 3. 双机器人同资产 → 各自命名空间前缀的 mesh 名都在（`a/…` 与 `b/…`）
  正向 4. url 约定 `glb/<短名>.glb`，短名 == mesh 名去掉命名空间前缀
         （与 a5 转换器 export_meshes 产物同名），前缀可由 LULUSIM_MESH_URL_PREFIX 覆盖
  负向 1. 无机器人的场景（只有地面/桌/方块）→ assets == []（不产空壳条目）
  负向 2. 未知 asset 查许可 → NameNotFoundError 带可用名列表
  负向 3. 判不出许可的 LICENSE 原文 → ValueError（不猜、不静默留空）
  负向 4. build_scene_msg 出口防线：assets 未覆盖某个 geom.mesh / 重复 mesh name /
         mesh 条目缺 url → ValueError（拒绝产「视口静默缺件」的包）
"""
import os
import sys

import numpy as np
import pytest

import lulusim
from lulusim.assets import asset_info, detect_license, mesh_url
from lulusim.core.snapshot import build_scene_msg


def _robot_sim(asset="so101"):
    s = lulusim.Scene()
    s.add_ground()
    s.place_robot(asset, "arm", pose=(0, 0, 0.0))
    return lulusim.Sim(s)


def test_assets_present_with_license_and_triangles():
    """正向①：assets 表非空，许可就地判定，triangles 与编译后 model 同源。"""
    sim = _robot_sim("so101")
    msg = sim.scene_message()
    assert len(msg["assets"]) == 1, "有机器人就必须有 assets 表（否则视口 asset_missing）"
    a = msg["assets"][0]
    assert a["asset_id"] == "so101"
    assert a["license"] == "Apache-2.0"
    assert a["license_url"].startswith("https://")
    assert len(a["meshes"]) == 17            # so101 可见 mesh：14 视觉 + 3 group4 夹持件
    assert all(set(m) == {"name", "url", "triangles"} for m in a["meshes"])
    assert all(isinstance(m["triangles"], int) and m["triangles"] > 0
               for m in a["meshes"])
    import mujoco
    m = sim._handle.impl.model
    tris = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_MESH, i): int(m.mesh_facenum[i])
            for i in range(m.nmesh)}
    for e in a["meshes"]:
        assert e["triangles"] == tris[e["name"]]


def test_assets_cover_every_geom_mesh_reference():
    """正向②：bodies[].geoms[].mesh 的每个引用都能按 name 命中（视口按名查表）。"""
    sim = _robot_sim("so101")
    msg = sim.scene_message()
    refs = {g["mesh"] for b in msg["bodies"] for g in b["geoms"] if g.get("mesh")}
    names = [e["name"] for a in msg["assets"] for e in a["meshes"]]
    assert refs == set(names), f"缺 {sorted(refs - set(names))} / 多 {sorted(set(names) - refs)}"
    assert len(names) == len(set(names)), "mesh name 不得重复（视口按名查表）"
    # 前缀必须在：视口 scene_bodies 的 geom.mesh 带命名空间
    assert all(n.startswith("arm/") for n in refs), "资产网格名须带机器人命名空间前缀"


def test_assets_url_convention_and_env_override(monkeypatch):
    """正向④：url 约定 glb/<短名>.glb（短名=去掉命名空间前缀），前缀可环境变量覆盖。"""
    sim = _robot_sim("so101")
    a = sim.scene_message()["assets"][0]
    for e in a["meshes"]:
        short = e["name"].rsplit("/", 1)[-1]
        assert e["url"] == f"glb/{short}.glb"
    monkeypatch.setenv("LULUSIM_MESH_URL_PREFIX", "assets/so101/")
    assert mesh_url("so101", "arm/base_so101_v2") == "assets/so101/base_so101_v2.glb"
    assert sim.scene_message()["assets"][0]["meshes"][0]["url"].startswith("assets/so101/")


def test_assets_symbolic_prefix_fallback(monkeypatch):
    """前缀为空（默认 glb/）时短名就是原 mesh 名最后一段。"""
    monkeypatch.delenv("LULUSIM_MESH_URL_PREFIX", raising=False)
    assert mesh_url("xarm7", "arm/link_base") == "glb/link_base.glb"


def test_assets_two_robots_same_asset_keep_namespaces():
    """正向③：同资产两台机器人 → 各自命名空间前缀的 mesh 名都要在。"""
    s = lulusim.Scene()
    s.add_ground()
    s.place_robot("so101", "a", pose=(0, 0, 0))
    s.place_robot("so101", "b", pose=(0.5, 0, 0))
    sim = lulusim.Sim(s)
    msg = sim.scene_message()
    assert len(msg["assets"]) == 1 and msg["assets"][0]["asset_id"] == "so101"
    names = [e["name"] for e in msg["assets"][0]["meshes"]]
    assert sum(n.startswith("a/") for n in names) == 17
    assert sum(n.startswith("b/") for n in names) == 17
    assert len(names) == len(set(names)) == 34


@pytest.mark.parametrize("aid,lic", [
    ("so101", "Apache-2.0"), ("xarm7", "BSD-3-Clause"),
    ("ur5e", "BSD-3-Clause"), ("rebot_devarm", "MIT"),
])
def test_asset_license_detected_from_vendor_license_text(aid, lic):
    """许可来源 = vendor/LICENSE 原文就地判定（与 a5 转换器 KNOWN_LICENSES 同值）。"""
    info = asset_info(aid)
    assert info["license"] == lic
    assert info["license_url"].startswith("https://")
    assert info["license_url"].endswith("/LICENSE")


def test_assets_empty_for_scene_without_robot():
    """负向①：无机器人场景 → assets == []（不产空壳条目）。"""
    s = lulusim.Scene()
    s.add_ground()
    s.add_table(top_height=0.4)
    s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02), pos=(0.2, 0, 0.42))
    sim = lulusim.Sim(s)
    assert sim.scene_message()["assets"] == []


def test_assets_unknown_asset_lists_available():
    """负向②：未知资产查许可 → NameNotFoundError 带可用名列表（不返回空 dict）。"""
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        asset_info("no_such_robot")
    msg = str(ei.value)
    assert "no_such_robot" in msg and "so101" in msg


def test_assets_unrecognized_license_text_rejected():
    """负向③：判不出许可的 LICENSE 原文 → ValueError（不猜、不静默留空）。"""
    with pytest.raises(ValueError):
        detect_license("This is just some text, not a license.")
    with pytest.raises(ValueError):
        detect_license("")


def test_build_scene_msg_rejects_missing_mesh_cover():
    """负向④：assets 未覆盖 geom.mesh → ValueError（视口会静默缺件，出口先拒）。"""
    bodies = [{"id": 0, "name": "world", "parent": None, "geoms": [], "joint": None},
              {"id": 1, "name": "arm", "parent": 0, "joint": None,
               "geoms": [{"kind": "mesh", "mesh": "arm/base_so101_v2", "size": [0, 0, 0],
                          "pos": [0, 0, 0], "quat": [1, 0, 0, 0], "rgba": [1, 1, 1, 1]}]}]
    with pytest.raises(ValueError) as ei:
        build_scene_msg(lulusim.Scene(), engine="mujoco", bodies=bodies,
                        qpos_layout=[], qvel_layout=[], assets=[])
    assert "未覆盖" in str(ei.value)
    # 正向对照：补上条目即通过
    ok = build_scene_msg(lulusim.Scene(), engine="mujoco", bodies=bodies,
                         qpos_layout=[], qvel_layout=[],
                         assets=[{"asset_id": "so101", "meshes": [
                             {"name": "arm/base_so101_v2", "url": "glb/base_so101_v2.glb",
                              "triangles": 9430}]}])
    assert ok["assets"][0]["meshes"][0]["name"] == "arm/base_so101_v2"


def test_build_scene_msg_rejects_duplicate_mesh_name_and_missing_url():
    """负向④：mesh name 重复 / 缺 url → ValueError（按名查表必须唯一）。"""
    bodies = [{"id": 0, "name": "world", "parent": None, "geoms": [], "joint": None},
              {"id": 1, "name": "arm", "parent": 0, "joint": None,
               "geoms": [{"kind": "mesh", "mesh": "arm/x", "size": [0, 0, 0],
                          "pos": [0, 0, 0], "quat": [1, 0, 0, 0], "rgba": [1, 1, 1, 1]}]}]
    with pytest.raises(ValueError):
        build_scene_msg(lulusim.Scene(), engine="mujoco", bodies=bodies,
                        qpos_layout=[], qvel_layout=[],
                        assets=[{"asset_id": "so101", "meshes": [
                            {"name": "arm/x", "url": "glb/x.glb", "triangles": 1},
                            {"name": "arm/x", "url": "glb/x.glb", "triangles": 1}]}])
    with pytest.raises(ValueError):
        build_scene_msg(lulusim.Scene(), engine="mujoco", bodies=bodies,
                        qpos_layout=[], qvel_layout=[],
                        assets=[{"asset_id": "so101", "meshes": [
                            {"name": "arm/x", "triangles": 1}]}])


def test_simrec_first_line_carries_assets(tmp_path):
    """录制链路同一数据面：.simrec 首行 scene 就必须带 assets（演示侧无需桥接脚本）。"""
    s = lulusim.Scene()
    s.add_ground()
    s.add_table(top_height=0.4)
    s.place_robot("so101", "arm", pose=(0, 0, 0.4))
    s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02), pos=(0.2, 0, 0.42))
    sim = lulusim.Sim(s)
    p = sim.start_record(tmp_path / "assets.simrec")
    sim.step(3)
    sim.stop_record()
    import json
    with open(p, encoding="utf-8") as f:
        first = json.loads(f.readline())
    assert first["type"] == "scene"
    assert len(first["assets"]) == 1 and first["assets"][0]["asset_id"] == "so101"
    assert len(first["assets"][0]["meshes"]) == 17
    assert first["assets"][0]["meshes"][0]["url"].startswith("glb/")


def test_scene_message_has_no_non_protocol_keys_with_assets():
    """冻结纪律：assets 出口不得往 scene 消息加非协议键（effective_option 仍只走 meta）。"""
    sim = _robot_sim("so101")
    msg = sim.scene_message()
    assert set(msg) == {"type", "version", "revision", "scene_id", "engine",
                        "qpos_layout", "qvel_layout", "bodies", "assets", "sites"}
    assert sim.scene_meta()["effective_option"]["timestep"] == 0.005
    assert "effective_option" not in msg
