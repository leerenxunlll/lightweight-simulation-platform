# -*- coding: utf-8 -*-
"""mjcf_convert 工程化单测（a5）：错误处理/缓存键/口径回归/负向用例。

运行：python test/test_mjcf_convert.py
依赖：mujoco/trimesh（与转换器同环境）；UR5e vendor 路径经环境变量
      MJCF_VENDOR 指定（默认艾皮安工作树 assets/vendor）。
统一测试总则：可校验功能必含负向；META 自校准验证 harness 不吞错。
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
VENDOR = os.environ.get("MJCF_VENDOR", "C:/Users/XUN/WorkBuddy/lulu-wt-ai/assets/vendor")
UR5E = os.path.join(VENDOR, "universal_robots_ur5e")

from mjcf_convert import convert, ConvertError, find_scene_xml  # noqa: E402
from mjcf_convert.converter import (compute_cache_key, _collect_dependencies,  # noqa: E402
                                    resolve_license, KNOWN_LICENSES)


@unittest.skipUnless(os.path.isdir(UR5E), f"vendor 不存在：{UR5E}")
class TestConvert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "ur5e")
        cls.result = convert(UR5E, cls.out, asset_id="ur5e", render=False, verbose=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_a13_compiled_mesh_glb(self):
        # A13 红线回归：GLB 顶点 = 编译后 mesh_vert（不是原始 OBJ）
        import numpy as np
        import mujoco
        import trimesh
        model = mujoco.MjModel.from_xml_path(os.path.join(UR5E, "scene.xml"))
        mid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_MESH, "shoulder_0")
        va, vn = int(model.mesh_vertadr[mid]), int(model.mesh_vertnum[mid])
        V = np.asarray(model.mesh_vert[va:va + vn])
        loaded = trimesh.load(os.path.join(self.out, "glb", "shoulder_0.glb"), process=False)
        # GLB 读回是 Scene，合并其全部 mesh 顶点
        if isinstance(loaded, trimesh.Scene):
            gv = np.vstack([np.asarray(g.vertices) for g in loaded.geometry.values()])
        else:
            gv = np.asarray(loaded.vertices)
        self.assertEqual(gv.shape, V.shape)
        self.assertLess(float(np.max(np.abs(gv - V))), 1e-6)

    def test_stats_dual_caliber(self):
        s = self.result.stats
        self.assertEqual(s["A9_triangles_instanced"], 121783)
        self.assertEqual(s["A9_triangles_unique"], 121783)
        self.assertEqual(s["A10_render_geoms_total"], 21)
        self.assertEqual(s["A10_asset_only_total"], 20)  # 21 - floor 场景件
        self.assertEqual(len(s["scene_primitives"]), 1)
        self.assertEqual(s["spec_version"], "ASSET-SPEC-001 v1.5")

    def test_protocol_shape(self):
        sc, st = self.result.scene, self.result.state
        self.assertEqual(sc["version"], 1)
        self.assertEqual(sc["bodies"][0]["id"], 0)
        self.assertEqual(sc["bodies"][0]["name"], "world")
        self.assertEqual(len(st["xfrc"]), 7 * len(sc["bodies"]))
        self.assertEqual(st["xfrc"][:7], [0, 0, 0, 1, 0, 0, 0])

    def test_cache_key_stable_and_content_addressed(self):
        src = find_scene_xml(UR5E)
        lic, url = resolve_license(UR5E, "ur5e", None, None)
        kw = dict(include_group4=False, keyframe=0, asset_id="ur5e",
                  license_id=lic, license_url=url)
        k1 = compute_cache_key(UR5E, src, **kw)
        k2 = compute_cache_key(UR5E, src, **kw)
        k3 = compute_cache_key(UR5E, src, **{**kw, "include_group4": True})
        k4 = compute_cache_key(UR5E, src, **{**kw, "asset_id": "other"})
        k5 = compute_cache_key(UR5E, src, **{**kw, "license_url": "https://example.invalid/L"})
        self.assertEqual(k1, k2)          # 同内容同口径 → 同键
        self.assertNotEqual(k1, k3)       # 口径变 → 键变
        self.assertNotEqual(k1, k4)       # asset_id 入键：元数据变 → 键变
        self.assertNotEqual(k1, k5)       # license_url 入键（M1 回归暴露的空 url 坑）
        self.assertEqual(k1, self.result.cache_key)

    def test_license_auto_resolved_non_empty(self):
        # M1 回归代价：license_url 曾因未传参落盘为 ""；现应自动推断且非空
        s = self.result.stats
        self.assertEqual(s["license"], "BSD-3-Clause")
        self.assertTrue(s["license_url"].startswith("https://github.com/"))
        self.assertEqual(self.result.scene["assets"][0]["license_url"], s["license_url"])
        # 显式入参优先于推断
        with tempfile.TemporaryDirectory() as d:
            r = convert(UR5E, os.path.join(d, "x"), asset_id="ur5e",
                        license_id="MIT", license_url="https://example.org/L",
                        render=False, verbose=False)
        self.assertEqual(r.stats["license"], "MIT")
        self.assertEqual(r.stats["license_url"], "https://example.org/L")

    def test_cache_key_binary_stl_no_crash(self):
        # 负向回归：SO-101 STL 二进制不得被当 XML 读（被拦运行暴露的真实 bug）
        so = os.path.join(VENDOR, "robotstudio_so101")
        if not os.path.isdir(so):
            self.skipTest("SO-101 vendor 不在")
        src = find_scene_xml(so)
        key = compute_cache_key(so, src, include_group4=False, keyframe=0)
        self.assertEqual(len(key), 64)
        deps = _collect_dependencies(so, src)
        self.assertTrue(any(d.lower().endswith(".stl") for d in deps))

    def test_group4_whitelist_separate_budget(self):
        so = os.path.join(VENDOR, "robotstudio_so101")
        if not os.path.isdir(so):
            self.skipTest("SO-101 vendor 不在")
        with tempfile.TemporaryDirectory() as d:
            r = convert(so, os.path.join(d, "g4"), asset_id="so101",
                        include_group4=True, render=False, verbose=False)
        s = r.stats
        self.assertGreater(s["functional_group4_geoms"], 0)
        # group4 不占 A9/A10：与默认版对比
        with tempfile.TemporaryDirectory() as d:
            r0 = convert(so, os.path.join(d, "def"), asset_id="so101",
                         include_group4=False, render=False, verbose=False)
        self.assertEqual(s["A9_triangles_instanced"], r0.stats["A9_triangles_instanced"])
        self.assertEqual(s["A10_render_geoms_total"], r0.stats["A10_render_geoms_total"])


class TestErrorHandling(unittest.TestCase):
    def test_missing_dir(self):
        with self.assertRaises(ConvertError) as ctx:
            convert("Z:/definitely/not/exist", "Z:/out")
        self.assertEqual(ctx.exception.stage, "input")

    def test_no_xml(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ConvertError) as ctx:
                convert(d, os.path.join(d, "out"))
            self.assertEqual(ctx.exception.stage, "input")

    def test_bad_xml_compile_error(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "scene.xml"), "w", encoding="utf-8") as f:
                f.write("<mujoco><broken>")
            with self.assertRaises(ConvertError) as ctx:
                convert(d, os.path.join(d, "out"), render=False, verbose=False)
            self.assertEqual(ctx.exception.stage, "compile")
            # 失败不留残骸 out_dir
            self.assertFalse(os.path.isdir(os.path.join(d, "out")))
            # 工作副本 XML 已清理（不污染输入目录）
            self.assertFalse(any(f.startswith("_bench_qian_") for f in os.listdir(d)))


class TestMetaHarness(unittest.TestCase):
    def test_assert_failure_detected(self):
        caught = False
        try:
            self.assertEqual(1, 2)
        except AssertionError:
            caught = True
        self.assertTrue(caught)


if __name__ == "__main__":
    unittest.main(verbosity=2)