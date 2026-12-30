# ============================================================================
# Python 侧协议单测（与 JS protocol.test.mjs 同锚点同口径，双端全过 = a4 验收）
# 运行：python -m unittest test_snapshot_protocol -v（或 python test_snapshot_protocol.py）
# 统一测试总则：必含负向；META 自校准验证 harness 不吞错。
# ============================================================================
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from snapshot_protocol import (  # noqa: E402
    ProtocolError, validate_scene, validate_state, parse_simrec, write_simrec,
    check_id_stability, check_quaternion_order, build_xfrc, PROTOCOL_VERSION,
)


def fixture_scene(revision=1):
    return {
        "type": "scene", "version": 1, "revision": revision,
        "scene_id": "test-scene", "engine": "mujoco",
        "qpos_layout": ["shoulder"], "qvel_layout": ["shoulder_v"],
        "bodies": [
            {"id": 0, "name": "world", "parent": None, "geoms": []},
            {"id": 1, "name": "arm", "parent": 0,
             "geoms": [{"geom_id": 1, "name": "link", "kind": "capsule", "mesh": None,
                        "pos": [0, 0, 0.1], "quat": [1, 0, 0, 0],
                        "size": [0.02, 0.1], "rgba": [0.8, 0.3, 0.2, 1]}],
             "joint": {"name": "shoulder", "type": "hinge", "axis": [0, 1, 0],
                       "range": [-1.6, 2.2]}},
        ],
        "assets": [], "sites": [],
    }


def fixture_state(seq, t, angle=0.0):
    c, s = math.cos(angle / 2), math.sin(angle / 2)
    return {
        "type": "state", "seq": seq, "sim_time": t,
        "qpos": [angle], "qvel": [0.0],
        "xfrc": [0, 0, 0, 1, 0, 0, 0, 0, 0, 0.2, c, 0, s, 0],
        "sensors": {}, "ctrl": [0.0], "events": [],
    }


def simrec_text(states, scene=None):
    scene = scene or fixture_scene()
    return "\n".join([json.dumps(scene)] + [json.dumps(s) for s in states])


class ProtocolTestBase(unittest.TestCase):
    def expect_code(self, fn, code):
        with self.assertRaises(ProtocolError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)


class TestAnchor1WorldSlot(ProtocolTestBase):
    def test_positive(self):
        sc = fixture_scene()
        validate_scene(sc)
        validate_state(fixture_state(0, 0), sc)

    def test_missing_world_slot(self):
        sc = fixture_scene()
        st = fixture_state(0, 0)
        st["xfrc"] = st["xfrc"][7:]
        self.expect_code(lambda: validate_state(st, sc), "E_XFRC_LEN")

    def test_world_not_identity(self):
        sc = fixture_scene()
        st = fixture_state(0, 0)
        st["xfrc"][2] = 0.5
        self.expect_code(lambda: validate_state(st, sc), "E_WORLD_POSE")

    def test_scene_first_not_world(self):
        sc = fixture_scene()
        sc["bodies"] = sc["bodies"][1:]
        self.expect_code(lambda: validate_scene(sc), "E_WORLD_SLOT")

    def test_build_xfrc_rejects_missing_world(self):
        # 序列化出口防线：漏 world 在 build_xfrc 即报错，不到渲染端
        self.expect_code(
            lambda: build_xfrc([([0, 0, 0.2], [1, 0, 0, 0])]), "E_WORLD_POSE")

    def test_build_xfrc_positive(self):
        xf = build_xfrc([([0, 0, 0], [1, 0, 0, 0]), ([0, 0, 0.2], [1, 0, 0, 0])])
        self.assertEqual(len(xf), 14)


class TestQuatOrder(ProtocolTestBase):
    def test_world_quat_swapped_order(self):
        sc = fixture_scene()
        st = fixture_state(0, 0)
        st["xfrc"][3:7] = [0, 0, 0, 1]
        self.expect_code(lambda: validate_state(st, sc), "E_WORLD_POSE")
        self.expect_code(lambda: check_quaternion_order(sc, st), "E_QUAT_ORDER")

    def test_nonunit_norm(self):
        sc = fixture_scene()
        st = fixture_state(0, 0)
        st["xfrc"][10] = 2
        self.expect_code(lambda: validate_state(st, sc), "E_QUAT_NORM")

    def test_zero_quat(self):
        sc = fixture_scene()
        st = fixture_state(0, 0)
        st["xfrc"][10:14] = [0, 0, 0, 0]
        self.expect_code(lambda: validate_state(st, sc), "E_QUAT_ZERO")

    def test_euler_dim(self):
        sc = fixture_scene()
        sc["bodies"][1]["geoms"][0]["quat"] = [0, 0.5, 0]
        self.expect_code(lambda: validate_scene(sc), "E_QUAT_DIM")


class TestSeqTime(ProtocolTestBase):
    def test_seq_regress(self):
        self.expect_code(
            lambda: parse_simrec(simrec_text([fixture_state(5, 0.5), fixture_state(3, 0.6)])),
            "E_SEQ_MONO")

    def test_seq_dup(self):
        self.expect_code(
            lambda: parse_simrec(simrec_text([fixture_state(5, 0.5), fixture_state(5, 0.6)])),
            "E_SEQ_MONO")

    def test_seq_gap_is_warning(self):
        rec = parse_simrec(simrec_text([fixture_state(0, 0), fixture_state(7, 0.7)]))
        self.assertEqual(len(rec.states), 2)
        self.assertEqual(rec.warnings[0]["code"], "W_SEQ_GAP")

    def test_time_regress(self):
        self.expect_code(
            lambda: parse_simrec(simrec_text([fixture_state(0, 1.0), fixture_state(1, 0.5)])),
            "E_TIME_MONO")


class TestRevision(ProtocolTestBase):
    def test_dup_revision_in_file(self):
        text = "\n".join([json.dumps(fixture_scene(1)), json.dumps(fixture_state(0, 0)),
                          json.dumps(fixture_scene(1)), json.dumps(fixture_state(1, 0.1))])
        self.expect_code(lambda: parse_simrec(text), "E_REVISION_MONO")

    def test_revision_increase_with_new_body(self):
        sc2 = fixture_scene(2)
        sc2["bodies"].append({"id": 2, "name": "cube", "parent": 0, "geoms": []})
        st1 = fixture_state(1, 0.1)
        st1["xfrc"] += [0.3, 0, 0.05, 1, 0, 0, 0]
        text = "\n".join([json.dumps(fixture_scene(1)), json.dumps(fixture_state(0, 0)),
                          json.dumps(sc2), json.dumps(st1)])
        rec = parse_simrec(text)
        self.assertEqual(rec.scene["revision"], 2)
        self.assertEqual(len(rec.states), 2)

    def test_unsupported_version(self):
        sc = fixture_scene()
        sc["version"] = 2
        self.expect_code(lambda: validate_scene(sc), "E_VERSION")

    def test_version_vs_revision_semantics(self):
        sc = fixture_scene(5)
        validate_scene(sc)
        self.assertEqual(sc["version"], PROTOCOL_VERSION)

    def test_revision_zero_rejected(self):
        """协议 v1.0.1 §2.1（修订 882917e）裁决：revision 初值=1、恒 ≥1；
        revision=0 是坏样本，必须被拒（早先「0 合法」的放宽已作废）。"""
        self.expect_code(lambda: validate_scene(fixture_scene(0)), "E_REVISION")

    def test_revision_min_valid_is_one(self):
        sc = fixture_scene(1)
        validate_scene(sc)
        self.assertEqual(sc["revision"], 1)

    def test_revision_bad_values(self):
        for bad in (0, -1, 1.5, "1", None, True):
            sc = fixture_scene(1)
            sc["revision"] = bad
            self.expect_code(lambda s=sc: validate_scene(s), "E_REVISION")

    def test_one_to_two_increase_ok_and_one_dup_rejected(self):
        text = "\n".join([json.dumps(fixture_scene(1)), json.dumps(fixture_state(0, 0)),
                          json.dumps(fixture_scene(2)), json.dumps(fixture_state(1, 0.1))])
        rec = parse_simrec(text)
        # Python 侧 Simrec.scene 是最终 scene（与 JS 侧 scene/lastScene 双字段的差异，见 a4 说明）
        self.assertEqual(rec.scene["revision"], 2)
        self.assertEqual(len(rec.states), 2)
        dup = "\n".join([json.dumps(fixture_scene(1)), json.dumps(fixture_state(0, 0)),
                         json.dumps(fixture_scene(1)), json.dumps(fixture_state(1, 0.1))])
        self.expect_code(lambda: parse_simrec(dup), "E_REVISION_MONO")


class TestIdStability(ProtocolTestBase):
    def test_add_new_id_ok(self):
        prev, nxt = fixture_scene(1), fixture_scene(2)
        nxt["bodies"].append({"id": 7, "name": "new_obj", "parent": 0, "geoms": []})
        check_id_stability(prev, nxt)

    def test_rename_existing_id(self):
        prev, nxt = fixture_scene(1), fixture_scene(2)
        nxt["bodies"][1]["name"] = "renamed"
        self.expect_code(lambda: check_id_stability(prev, nxt), "E_ID_STABLE")

    def test_dup_id(self):
        sc = fixture_scene()
        sc["bodies"].append({"id": 1, "name": "dup", "parent": 0, "geoms": []})
        self.expect_code(lambda: validate_scene(sc), "E_BODY_ID_DUP")


class TestSimrecIO(ProtocolTestBase):
    def test_meta_roundtrip(self):
        sc = fixture_scene()
        meta = {"platform_version": "0.1.0", "engine": "mujoco", "engine_version": "4.2.0",
                "seed": 42, "task_id": "t", "created_utc": "2026-12-30T00:00:00Z"}
        states = [fixture_state(0, 0), fixture_state(1, 0.016)]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.simrec")
            write_simrec(path, sc, states, meta)
            with open(path, encoding="utf-8") as f:
                rec = parse_simrec(f.read())
        self.assertEqual(rec.meta["seed"], 42)
        self.assertEqual(len(rec.states), 2)
        # 录制→回放逐帧一致（b10 判据的解析层等价）
        for a, b in zip(states, rec.states):
            self.assertEqual(a["xfrc"], b["xfrc"])
            self.assertEqual(a["seq"], b["seq"])

    def test_write_rejects_bad_seq(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.simrec")
            self.expect_code(
                lambda: write_simrec(path, fixture_scene(),
                                     [fixture_state(5, 0.5), fixture_state(3, 0.6)]),
                "E_SEQ_MONO")
            self.assertFalse(os.path.exists(path))  # 坏数据不落盘

    def test_bad_json_line(self):
        text = json.dumps(fixture_scene()) + "\n{broken"
        with self.assertRaises(ProtocolError) as ctx:
            parse_simrec(text)
        self.assertEqual(ctx.exception.code, "E_JSON")
        self.assertIn("第 2 行", str(ctx.exception))

    def test_state_before_scene(self):
        text = "\n".join([json.dumps(fixture_state(0, 0)), json.dumps(fixture_scene())])
        self.expect_code(lambda: parse_simrec(text), "E_STATE_BEFORE_SCENE")

    def test_no_state(self):
        self.expect_code(lambda: parse_simrec(json.dumps(fixture_scene())), "E_NO_STATE")

    def test_unknown_msg_type(self):
        text = simrec_text([fixture_state(0, 0)]) + '\n{"type":"mystery"}'
        self.expect_code(lambda: parse_simrec(text), "E_MSG_TYPE")


class TestLayoutEvents(ProtocolTestBase):
    def test_qpos_len(self):
        st = fixture_state(0, 0)
        st["qpos"] = [0, 0]
        self.expect_code(lambda: validate_state(st, fixture_scene()), "E_QPOS_LEN")

    def test_qvel_independent(self):
        sc = fixture_scene()
        sc["qvel_layout"] = ["shoulder_v", "extra_v"]
        self.expect_code(lambda: validate_state(fixture_state(0, 0), sc), "E_QVEL_LEN")

    def test_solver_warning_ok(self):
        st = fixture_state(0, 0)
        st["events"] = [{"seq": 0, "sim_time": 0, "kind": "solver_warning",
                         "payload": {"body": "cube", "disp_m": 2.5, "speed_mps": 80}}]
        validate_state(st, fixture_scene())

    def test_solver_warning_missing_payload(self):
        st = fixture_state(0, 0)
        st["events"] = [{"seq": 0, "sim_time": 0, "kind": "solver_warning",
                         "payload": {"body": "cube"}}]
        self.expect_code(lambda: validate_state(st, fixture_scene()), "E_SOLVER_PAYLOAD")

    def test_unknown_event_kind_compat(self):
        st = fixture_state(0, 0)
        st["events"] = [{"seq": 0, "sim_time": 0, "kind": "future_kind", "payload": {}}]
        validate_state(st, fixture_scene())


class TestAnchor4DualEngine(ProtocolTestBase):
    def test_both_engines_same_parser(self):
        sc_m = fixture_scene()
        sc_s = fixture_scene()
        sc_s["engine"] = "simplecore"
        sc_s["scene_id"] = "sc-simple"
        sc_s["bodies"][1] = {"id": 1, "name": "car", "parent": 0, "geoms": []}
        states = [fixture_state(0, 0), fixture_state(1, 0.016), fixture_state(2, 0.032)]
        rec_m = parse_simrec(simrec_text(states, sc_m))
        rec_s = parse_simrec(simrec_text(states, sc_s))
        self.assertEqual(len(rec_m.states), 3)
        self.assertEqual(len(rec_s.states), 3)
        self.assertEqual(rec_m.scene["engine"], "mujoco")
        self.assertEqual(rec_s.scene["engine"], "simplecore")


class TestMetaHarness(ProtocolTestBase):
    """harness 自校准：已知失败必须被报出（测试代码也要被测试）。"""

    def test_assert_failure_detected(self):
        caught = False
        try:
            self.assertEqual(1, 2)
        except AssertionError:
            caught = True
        self.assertTrue(caught, "assertEqual(1,2) 未抛——harness 失效")

    def test_expect_code_rejects_non_throwing(self):
        caught = False
        try:
            self.expect_code(lambda: None, "E_ANY")
        except AssertionError:
            caught = True
        self.assertTrue(caught, "expect_code 放过了不抛错的函数——负向工具失效")


if __name__ == "__main__":
    unittest.main(verbosity=2)