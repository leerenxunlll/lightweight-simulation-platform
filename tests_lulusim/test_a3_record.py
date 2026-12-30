# -*- coding: utf-8 -*-
"""a3 快照/录制验收：.simrec 形状 + 协议 §5 四条单测锚点（库侧三条 +
双引擎同 schema；第四条「同视口回放」由钱端方 a4 端到端验）。"""
import json

import numpy as np
import pytest

import lulusim
from lulusim.record import SimrecWriter, make_meta, parse_simrec


def _sc_sim():
    s = lulusim.Scene()
    s.add_track()
    s.add_car("c")
    s.mount_sensor("gray", "g", owner="c", n=5)
    sim = lulusim.Sim(s)
    sim.command("c", "wheels", wl=10, wr=12)
    return sim


def _mj_sim():
    s = lulusim.Scene(options=lulusim.SolverOptions(timestep=0.005))
    s.add_ground()
    s.place_robot("so101", "arm")
    s.add_object("cube", pos=(0.4, 0.3, 0), mass=0.06, on="ground")
    return lulusim.Sim(s)


def test_simrec_shape_and_meta(tmp_path):
    sim = _mj_sim()
    p = sim.run(0.5, record=tmp_path / "run.simrec")
    msgs = list(parse_simrec(p))
    assert msgs[0]["type"] == "scene"
    meta = msgs[0]["meta"]
    assert {"platform_version", "engine", "engine_version", "seed",
            "task_id", "created_utc"} <= set(meta)
    assert meta["engine"] == "mujoco" and meta["engine_version"] == "4.2.0"
    assert meta["seed"] == 0                     # 批复①b：None→固定默认 0
    # G1 生效 option 进 meta 扩展位（不动冻结协议）
    assert meta["effective_option"]["timestep"] == 0.005
    assert "option_log" in meta
    for m in msgs[1:]:
        assert m["type"] == "state"
    # 首行 scene + meta；CRLF 教训：文件无 \r
    raw = p.read_bytes()
    assert b"\r" not in raw


def test_dual_engine_same_schema(tmp_path):
    """锚点 4（库侧）：双引擎 .simrec 同 schema（字段集合一致）。"""
    p1 = _sc_sim().run(0.3, record=tmp_path / "sc.simrec")
    p2 = _mj_sim().run(0.3, record=tmp_path / "mj.simrec")
    m1, m2 = list(parse_simrec(p1)), list(parse_simrec(p2))
    assert set(m1[0]) == set(m2[0])
    assert set(m1[1]) == set(m2[1])
    for msgs in (m1, m2):
        scene = msgs[0]
        for st in msgs[1:]:
            assert len(st["xfrc"]) == 7 * len(scene["bodies"])
            assert st["xfrc"][:7] == [0, 0, 0, 1, 0, 0, 0]
            assert len(st["qpos"]) == len(scene["qpos_layout"])
            assert len(st["qvel"]) == len(scene["qvel_layout"])


def test_seq_monotonic_writer_guard(tmp_path):
    """写入侧防线：seq 倒退/重复显式报错（与钱端方消费口径一致）。"""
    sim = _sc_sim()
    scene = sim.scene_message()
    w = SimrecWriter(tmp_path / "x.simrec", scene, make_meta(
        platform_version="t", engine="simplecore", engine_version="", seed=0))
    st = sim.snapshot()
    w.write_state(st)
    with pytest.raises(ValueError):
        w.write_state(dict(st))                  # 重复 seq
    bad = dict(st, seq=st["seq"] + 1, sim_time=st["sim_time"] - 1)
    with pytest.raises(ValueError):
        w.write_state(bad)                       # sim_time 倒退
    w.close()


def test_record_extension_enforced(tmp_path):
    sim = _sc_sim()
    with pytest.raises(ValueError):
        sim.start_record(tmp_path / "bad.json")


def test_solver_warning_in_simrec(tmp_path):
    """B11 事件走协议 events 通道进 .simrec（钱端方端到端样例同款）。"""
    sim = _mj_sim()
    m, d = sim._handle.impl.model, sim._handle.impl.data
    import mujoco
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    da = int(m.jnt_dofadr[j])
    p = sim.start_record(tmp_path / "warn.simrec")
    d.qvel[da:da + 3] = [80.0, 0.0, 0.0]
    sim.step(2)
    sim.step(30)
    sim.stop_record()
    msgs = list(parse_simrec(p))
    warns = [e for m_ in msgs[1:] for e in m_["events"]
             if e["kind"] == "solver_warning"]
    assert warns
    assert {"body", "disp_m", "speed_mps"} <= set(warns[0]["payload"])


def test_record_determinism_hash(tmp_path):
    """同种子两次录制 state 流逐比特一致（meta.created_utc 除外）。
    苏算子 a6 确定性基线可直接消费本口径。"""
    def run_once(name):
        sim = _mj_sim()
        p = sim.run(0.3, record=tmp_path / name)
        return [json.dumps(m, sort_keys=True) for m in list(parse_simrec(p))[1:]]
    assert run_once("a.simrec") == run_once("b.simrec")