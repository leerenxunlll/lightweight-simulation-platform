# -*- coding: utf-8 -*-
"""A1 实时推帧服务 + A2 控制上行 真机测试（b5 体验缺口②，lulusim/live.py）。

口径：**真起端口、真 WS 客户端收发**（websockets 同步客户端，127.0.0.1 随机端口），
不 mock 传输层。断言的是线上真实字节解析回来的 dict。
"""
from __future__ import annotations

import json
import time
import urllib.request

import pytest

import lulusim
from lulusim.live import PRESETS, LiveServer, preset_scene

ws_client = pytest.importorskip("websockets.sync.client")


def _connect(srv):
    return ws_client.connect(srv.url, open_timeout=5, max_size=None,
                             close_timeout=2)


def _recv(ws, timeout=5.0):
    return json.loads(ws.recv(timeout=timeout))


def _until_ack(ws, *, timeout=5.0, limit=600):
    """读到 ack 为止（途中 state 丢弃）。返回最后一个 ack。"""
    for _ in range(limit):
        m = _recv(ws, timeout=timeout)
        if m.get("type") == "ack":
            return m
    raise AssertionError("等不到 ack")


def _send_cmd(ws, **cmd):
    ws.send(json.dumps({"type": "cmd", **cmd}))
    return _until_ack(ws)


@pytest.fixture()
def arm_server():
    """so101 预设 + 暂停态起（可确定步数做断言）。"""
    sim = lulusim.Sim(preset_scene("so101"))
    srv = LiveServer(sim, port=0, hz=50, rate=1.0, paused=True).start()
    try:
        yield srv
    finally:
        srv.stop()


# ---------------------------------------------------------------- 1. 首帧 scene/state
def test_first_two_messages_are_scene_then_state(arm_server):
    with _connect(arm_server) as ws:
        sc = _recv(ws)
        st = _recv(ws)
    assert sc["type"] == "scene"
    assert sc["version"] == 1 and sc["revision"] == 1
    assert sc["engine"] == "mujoco"
    w = sc["bodies"][0]
    assert w["id"] == 0 and w["name"] == "world" and w["parent"] is None
    assert w["joint"] is None
    # world 槽位带地面 plane geom（场景 add_ground 的声明）；geoms 允许非空
    assert any(g["kind"] == "plane" for g in w["geoms"])
    # assets 正式出口（非空：17 mesh / 17 geom 引用全覆盖）
    assert len(sc["assets"]) == 1
    assert sc["assets"][0]["asset_id"] == "so101"
    assert len(sc["assets"][0]["meshes"]) == 17
    # state 紧随其后、schema 合法（钱端方 validateState 口径的关键锚点）
    assert st["type"] == "state"
    assert st["seq"] == 0 and st["sim_time"] == 0.0
    # 首帧未步进：engine_tick_ms 为 None → **省略该可选字段**（前端 validateState
    # 在字段存在时要求非负数值，null 会 E_TICK——真机联调抓到并修）
    assert "engine_tick_ms" not in st
    assert len(st["xfrc"]) == 7 * len(sc["bodies"])
    assert st["xfrc"][:7] == [0, 0, 0, 1, 0, 0, 0]
    assert len(st["qpos"]) == len(sc["qpos_layout"])
    assert len(st["qvel"]) == len(sc["qvel_layout"])

    # 前端 protocol.mjs 的 validateScene/validateState 约束（手写同款断言）：
    assert sc["bodies"][0]["id"] == 0 and sc["bodies"][0]["name"] == "world"
    names = [b["name"] for b in sc["bodies"]]
    assert len(names) == len(set(names))
    for a in sc["assets"]:
        assert isinstance(a["asset_id"], str)
        for m in a["meshes"]:
            assert isinstance(m["name"], str) and isinstance(m["url"], str)


def test_state_includes_engine_tick_ms_after_stepping(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="step", n=5, id="s5")
        assert ack["ok"] is True and ack["steps"] == 5
        st = _recv(ws)                    # step 广播的那一帧
    assert st["type"] == "state"
    assert st["seq"] == 5
    assert isinstance(st["engine_tick_ms"], float) and st["engine_tick_ms"] > 0


# ---------------------------------------------------------------- 2. seq 严格单调（流式）
def test_streaming_seq_and_sim_time_strictly_monotone():
    sim = lulusim.Sim(preset_scene("so101"))
    srv = LiveServer(sim, port=0, hz=60, rate=2.0, paused=False).start()
    seqs, times = [], []
    try:
        with _connect(srv) as ws:
            sc = _recv(ws)
            assert sc["type"] == "scene"
            t0 = time.time()
            while time.time() - t0 < 0.9 and len(seqs) < 25:
                m = _recv(ws)
                if m["type"] == "state":
                    seqs.append(m["seq"]); times.append(m["sim_time"])
    finally:
        srv.stop()
    assert len(seqs) >= 5, "流式帧过少（节拍没跑起来）"
    assert all(seqs[i] < seqs[i + 1] for i in range(len(seqs) - 1)), seqs
    assert all(times[i] <= times[i + 1] for i in range(len(times) - 1)), times
    assert times[-1] > 0.05


# ---------------------------------------------------------------- 3. pause 停帧 / resume 复流
def test_pause_stops_state_frames_and_keeps_connection(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="pause", id="p")
        assert ack["ok"] is True and ack["paused"] is True
        # 暂停期间不应再有任何 state（0.4s 窗口）
        got = []
        t0 = time.time()
        while time.time() - t0 < 0.4:
            try:
                got.append(_recv(ws, timeout=0.15)["type"])
            except TimeoutError:
                pass
        assert got == [], f"暂停期间仍收到帧：{got}"
        # 连接仍活着：status 有 ack
        st = _send_cmd(ws, cmd="status")
        assert st["ok"] is True and st["paused"] is True and st["clients"] == 1
        # resume → 流恢复
        ack = _send_cmd(ws, cmd="resume")
        assert ack["ok"] is True and ack["paused"] is False
        seen = []
        t0 = time.time()
        while time.time() - t0 < 1.0 and len(seen) < 2:
            m = _recv(ws, timeout=2)
            if m["type"] == "state":
                seen.append(m["seq"])
        assert len(seen) >= 2, "resume 后没有恢复推帧"


# ---------------------------------------------------------------- 4. step 精确 n 步
def test_step_runs_exact_n_physics_steps(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        for n in (1, 7):
            ack = _send_cmd(ws, cmd="step", n=n, id=f"st{n}")
            assert ack["ok"] is True and ack["steps"] == n
            fr = _recv(ws)
            assert fr["type"] == "state" and fr["seq"] == ack["seq"]
            # 步数 = seq 增量（seq 语义=已执行物理步数；reset 占位 +1 除外）
        # 累计：1+7=8 步，sim_time = 8 * physics_dt（步长取自 sim，不写死）
        st = _send_cmd(ws, cmd="status")
        assert st["seq"] == 8
        dt = arm_server.sim.physics_dt
        assert abs(st["sim_time"] - 8 * dt) < 1e-9, (st["sim_time"], dt)


def test_step_bad_args_rejected(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        for bad in (0, -1, "3", 1.5, True, 10001):
            ack = _send_cmd(ws, cmd="step", n=bad)
            assert ack["ok"] is False, bad
            assert ack["error"]["code"] == "E_ARGS", (bad, ack)
        # 被拒的 step 不推进仿真
        st = _send_cmd(ws, cmd="status")
        assert st["seq"] == 0 and st["sim_time"] == 0.0


# ---------------------------------------------------------------- 5. reset 新回合
def test_reset_restores_home_and_keeps_seq_monotone(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        # 把肩转 0.6 rad 走 150 步
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm",
                        target={"shoulder_pan": 0.6})
        assert ack["ok"] is True
        _send_cmd(ws, cmd="step", n=150)
        # 清掉 step 的广播帧
        fr = _recv(ws)
        assert fr["type"] == "state"
        # 150 步（0.75s）内肩确实转起来了（位置执行器 kp 有限，不必到 0.6）
        assert fr["qpos"][0] > 0.2, fr["qpos"][0]
        seq_before = fr["seq"]
        assert fr["sim_time"] > 0.25

        ack = _send_cmd(ws, cmd="reset", id="r")
        assert ack["ok"] is True and ack["scope"] == "scene"
        assert ack["sim_time"] == 0.0
        assert ack["seq"] > seq_before, "reset 后 seq 必须仍严格递增（协议 §2.4）"
        fr2 = _recv(ws)                    # reset 广播帧
        assert fr2["type"] == "state"
        assert fr2["seq"] == ack["seq"]
        assert fr2["sim_time"] == 0.0
        # qpos 回 home（shoulder_pan 0；home key 值 0.4735/1.1772/1.5844/0.3）
        assert abs(fr2["qpos"][0]) < 1e-9
        assert abs(fr2["qpos"][2] - 0.4735) < 1e-3
        # ctrl 回 home
        st = _send_cmd(ws, cmd="status")
        assert st["seq"] == fr2["seq"] and st["sim_time"] == 0.0


# ---------------------------------------------------------------- 6. set_rate 真生效
def test_set_rate_changes_sim_speed_and_validates(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="set_rate", rate=4.0)
        assert ack["ok"] is True and ack["rate"] == 4.0
        for bad in (0, -1, 0.01, 65, "4", None):
            ack = _send_cmd(ws, cmd="set_rate", rate=bad)
            assert ack["ok"] is False and ack["error"]["code"] == "E_ARGS"
        st = _send_cmd(ws, cmd="status")
        assert st["rate"] == 4.0                  # 被拒的不改值


def test_set_rate_4x_really_runs_faster():
    sim = lulusim.Sim(preset_scene("so101"))
    srv = LiveServer(sim, port=0, hz=50, rate=4.0, paused=False).start()
    try:
        with _connect(srv) as ws:
            _recv(ws); st0 = _recv(ws)
            t0 = time.time()
            last = st0
            while time.time() - t0 < 1.0:
                m = _recv(ws)
                if m["type"] == "state":
                    last = m
            wall = time.time() - t0
    finally:
        srv.stop()
    speed = (last["sim_time"] - st0["sim_time"]) / wall
    assert 2.5 < speed < 5.5, f"实测倍速 {speed:.2f} 偏离 4x（sim_time 与墙钟比例）"


# ---------------------------------------------------------------- 7. set_ctrl / 错误路径
def test_set_ctrl_applies_and_clamps_and_reports_unknown(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm",
                        target={"shoulder_pan": 0.5, "gripper": 0.0})
        assert ack["ok"] is True
        assert ack["robot"] == "arm" and ack["applied"] == ["gripper", "shoulder_pan"]
        assert abs(ack["ctrl"]["shoulder_pan"] - 0.5) < 1e-9
        assert ack["ctrl"]["gripper"] == 0.0
        # ctrlrange clamp：shoulder_pan 的限位 ±1.91986
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm",
                        target={"shoulder_pan": 99.0})
        assert ack["ok"] is True and abs(ack["ctrl"]["shoulder_pan"] - 1.91986) < 1e-3
        # 未知机器人 → E_NAME + available
        ack = _send_cmd(ws, cmd="set_ctrl", robot="nope", target={"x": 1.0})
        assert ack["ok"] is False
        assert ack["error"]["code"] == "E_NAME"
        assert ack["error"]["available"] == ["arm"]
        # 未知执行器 → E_NAME + 可用执行器名（B9 口径；后端给的是全名 arm/<名>）
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm", target={"bogus": 1.0})
        assert ack["ok"] is False and ack["error"]["code"] == "E_NAME"
        assert any(n.endswith("shoulder_pan") for n in ack["error"]["available"]), ack
        # 参数错 → E_ARGS
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm", target={})
        assert ack["ok"] is False and ack["error"]["code"] == "E_ARGS"
        # 连接没死
        st = _send_cmd(ws, cmd="status")
        assert st["ok"] is True


def test_unknown_cmd_and_bad_json_do_not_kill_connection(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="bogus")
        assert ack["ok"] is False and ack["error"]["code"] == "E_CMD_UNKNOWN"
        assert "pause" in ack["error"]["available"]
        # 坏 JSON
        ws.send("not json {{{")
        ack = _recv(ws)
        assert ack["type"] == "ack" and ack["ok"] is False
        assert ack["error"]["code"] == "E_JSON"
        # 不是 cmd 类型
        ws.send(json.dumps({"type": "hello"}))
        ack = _recv(ws)
        assert ack["ok"] is False and ack["error"]["code"] == "E_ARGS"
        # 连接仍可用
        ack = _send_cmd(ws, cmd="status")
        assert ack["ok"] is True


def test_set_ctrl_requires_robot_args(arm_server):
    with _connect(arm_server) as ws:
        _recv(ws); _recv(ws)
        ack = _send_cmd(ws, cmd="set_ctrl", target={"shoulder_pan": 0.1})
        assert ack["ok"] is False and ack["error"]["code"] == "E_ARGS"
        ack = _send_cmd(ws, cmd="set_ctrl", robot="arm",
                        target={"shoulder_pan": "fast"})
        assert ack["ok"] is False and ack["error"]["code"] == "E_ARGS"


# ---------------------------------------------------------------- 8. 多客户端广播
def test_two_clients_get_identical_frames(arm_server):
    with _connect(arm_server) as ws1, _connect(arm_server) as ws2:
        for ws in (ws1, ws2):
            assert _recv(ws)["type"] == "scene"
            assert _recv(ws)["type"] == "state"
        assert _send_cmd(ws1, cmd="status")["clients"] == 2
        _send_cmd(ws1, cmd="step", n=3)
        f1 = _recv(ws1); f2 = _recv(ws2)
        assert f1["type"] == "state" and f2["type"] == "state"
        assert f1["seq"] == f2["seq"] == 3
        assert f1 == f2                      # 同一帧同一份数据（含 qpos/xfrc）
        # 断开一个，另一个还在
        ws2.close()
        time.sleep(0.15)
        st = _send_cmd(ws1, cmd="status")
        assert st["clients"] == 1


# ---------------------------------------------------------------- 9. 无客户端不推进
def test_no_clients_means_no_stepping():
    sim = lulusim.Sim(preset_scene("so101"))
    srv = LiveServer(sim, port=0, hz=80, rate=4.0, paused=False).start()
    try:
        time.sleep(0.4)                     # 没客户端：ticker 空转，不应推进
        st = srv.health()
        assert st["clients"] == 0 and st["seq"] == 0 and st["sim_time"] == 0.0
        with _connect(srv) as ws:
            _recv(ws); first = _recv(ws)
            assert first["seq"] == 0 and first["sim_time"] == 0.0
    finally:
        srv.stop()


# ---------------------------------------------------------------- 10. /health
def test_health_endpoint_returns_json(arm_server):
    with urllib.request.urlopen(arm_server.health_url, timeout=5) as r:
        assert r.status == 200
        hdr = r.headers.get("Content-Type", "")
        doc = json.loads(r.read().decode("utf-8"))
    assert "application/json" in hdr
    for k in ("ok", "engine", "engine_version", "paused", "rate", "hz", "seq",
              "sim_time", "revision", "clients"):
        assert k in doc, k
    assert doc["ok"] is True and doc["engine"] == "mujoco"
    assert doc["engine_version"]
    assert doc["paused"] is True and doc["revision"] == 1
    # preset 注册表出口（钱端方 V1 选择器读这里，不硬编码）
    assert doc["presets"] == list(PRESETS)
    assert "so101" in doc["presets"] and "track" in doc["presets"]


# ---------------------------------------------------------------- 11. SimpleCore 循迹
def test_simplecore_track_preset_wheels_and_reset():
    sim = lulusim.Sim(preset_scene("track"))
    assert sim.engine_name == "simplecore"
    srv = LiveServer(sim, port=0, hz=40, rate=1.0, paused=True).start()
    try:
        with _connect(srv) as ws:
            sc = _recv(ws); st = _recv(ws)
            assert sc["engine"] == "simplecore"
            assert [b["name"] for b in sc["bodies"]] == ["world", "car"]
            assert "gray" in st["sensors"]
            ack = _send_cmd(ws, cmd="set_wheels", car="car", wl=10, wr=10)
            assert ack["ok"] is True and ack["car"] == "car"
            _send_cmd(ws, cmd="step", n=40)
            fr = _recv(ws)
            assert fr["type"] == "state"
            assert fr["qpos"][0] > 0.02, f"车没动：{fr['qpos']}"
            seq_before = fr["seq"]
            ack = _send_cmd(ws, cmd="reset")
            assert ack["ok"] is True and ack["sim_time"] == 0.0
            assert ack["seq"] > seq_before
            fr2 = _recv(ws)
            assert fr2["type"] == "state" and fr2["sim_time"] == 0.0
            assert all(abs(v) < 1e-12 for v in fr2["qpos"]), fr2["qpos"]
            # 未知车名 → E_NAME
            ack = _send_cmd(ws, cmd="set_wheels", car="nope", wl=1, wr=1)
            assert ack["ok"] is False and ack["error"]["code"] == "E_NAME"
            assert ack["error"]["available"] == ["car"]
    finally:
        srv.stop()


# ---------------------------------------------------------------- 12. 参数校验 + preset
def test_constructor_validation_and_preset_names():
    sim = lulusim.Sim(preset_scene("so101"))
    for kw in ({"hz": 0}, {"hz": 1000}, {"rate": 0}, {"rate": 100}):
        with pytest.raises(ValueError):
            LiveServer(sim, port=0, **kw)
    with pytest.raises(ValueError):
        preset_scene("nope")
    # 两个内置预置场景都能建
    assert lulusim.Sim(preset_scene("so101")).engine_name == "mujoco"
    assert lulusim.Sim(preset_scene("track")).engine_name == "simplecore"


def test_live_module_has_no_engine_import():
    """层纪律：lulusim/live.py 属 L5，不得 import 引擎（全仓库层纪律单测已覆盖，
    这里再对 live 明确一条，防以后从这里抄近路）。"""
    import pathlib
    import re
    p = pathlib.Path(__file__).resolve().parents[1] / "lulusim" / "live.py"
    text = p.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import mujoco|from mujoco)", text, re.M)
    assert "import websockets" not in text  # 惰性 import（start 内）


# ================================================================ 13. P0 安全红线
#  ARCH-RT-001 v0.1.1-alpha §1/§6：只绑回环 + Origin 白名单
# ------------------------------------------------------------------ 13a 只绑回环
def test_non_loopback_host_rejected_at_construction():
    """P0-1：非回环 host 构造即 ValueError（不给 0.0.0.0 / 局域网留后门）。"""
    sim = lulusim.Sim(preset_scene("so101"))
    for bad in ("0.0.0.0", "::", "192.168.1.5", "10.0.0.1", "example.com", "", None):
        with pytest.raises(ValueError):
            LiveServer(sim, host=bad, port=0)


def test_non_loopback_host_rejected_at_start_even_if_mutated():
    """P0-1 负向：构造后硬改属性也不许绑出去（start() 再校验）。"""
    sim = lulusim.Sim(preset_scene("so101"))
    srv = LiveServer(sim, port=0)
    srv.host = "0.0.0.0"
    with pytest.raises(ValueError):
        srv.start()


def test_loopback_hosts_accepted():
    """P0-1 正向：127.0.0.1 / localhost 可绑（::1 视网卡是否支持，不强求）。"""
    sim = lulusim.Sim(preset_scene("track"))
    srv = LiveServer(sim, host="127.0.0.1", port=0, paused=True).start()
    try:
        with _connect(srv) as ws:
            assert _recv(ws)["type"] == "scene"
    finally:
        srv.stop()
    srv2 = LiveServer(sim, host="localhost", port=0, paused=True).start()
    try:
        with _connect(srv2) as ws:
            assert _recv(ws)["type"] == "scene"
    finally:
        srv2.stop()


def test_cli_rejects_non_loopback_host():
    """P0-1 CLI 负向：`--host 0.0.0.0` 立即返回码 2，不 bind。"""
    from lulusim import live
    rc = live.main(["--preset", "track", "--host", "0.0.0.0", "--port", "0"])
    assert rc == 2


# ------------------------------------------------------------------ 13b Origin 白名单
def _connect_origin(srv, origin):
    kw = {"open_timeout": 5, "max_size": None, "close_timeout": 2}
    if origin is not None:
        kw["origin"] = origin
    return ws_client.connect(srv.url, **kw)


def test_bad_origin_rejected_with_403(arm_server):
    """P0-2 负向：外站 Origin → 握手 403 拒；且不进入 handler（clients 仍 0）。"""
    from websockets.exceptions import InvalidStatus
    for evil in ("http://evil.example.com", "https://evil.example.com",
                 "http://127.0.0.1.evil.com", "null"):
        with pytest.raises(InvalidStatus) as ei:
            with _connect_origin(arm_server, evil):
                pass
        assert ei.value.response.status_code == 403, evil
    # 被拒的连接不占 clients
    assert arm_server.health()["clients"] == 0


def test_loopback_origin_accepted(arm_server):
    """P0-2 正向：本机回环源（任意端口）→ 正常连上拿 scene+state。"""
    for good in ("http://127.0.0.1:5173", "http://localhost:8080",
                 "https://127.0.0.1:8443", "http://localhost",
                 f"http://127.0.0.1:{arm_server.port}"):
        with _connect_origin(arm_server, good) as ws:
            assert _recv(ws)["type"] == "scene", good
            assert _recv(ws)["type"] == "state", good
    # 连接关闭后 handler 线程异步摘除（最多等 1s）
    t0 = time.time()
    while time.time() - t0 < 1.0 and arm_server.health()["clients"] != 0:
        time.sleep(0.02)
    assert arm_server.health()["clients"] == 0


def test_no_origin_client_allowed(arm_server):
    """P0-2：无 Origin 头（CLI/脚本客户端）放行；/health 也不受限制。"""
    with ws_client.connect(arm_server.url, open_timeout=5, max_size=None,
                           close_timeout=2) as ws:
        assert _recv(ws)["type"] == "scene"
        assert _recv(ws)["type"] == "state"
        assert _send_cmd(ws, cmd="status")["ok"] is True
    with urllib.request.urlopen(arm_server.health_url, timeout=5) as r:
        assert r.status == 200


def test_allow_origin_extra_is_exact_match(arm_server):
    """P0-2：构造参数 allow_origins 精确追加（其它外站仍 403）。"""
    sim = lulusim.Sim(preset_scene("track"))
    srv = LiveServer(sim, port=0, paused=True,
                     allow_origins=["http://frontend.example.com:5173"]).start()
    try:
        with _connect_origin(srv, "http://frontend.example.com:5173") as ws:
            assert _recv(ws)["type"] == "scene"
        from websockets.exceptions import InvalidStatus
        with pytest.raises(InvalidStatus) as ei:
            with _connect_origin(srv, "http://frontend.example.com:9999"):
                pass
        assert ei.value.response.status_code == 403
    finally:
        srv.stop()


# ================================================================ 14. 端口占用友好提示
def test_port_in_use_raises_readable_error_and_cli_exits_cleanly(capsys):
    """客户视角：端口被占用时不裸 traceback——start() 抛 PortInUseError（可读
    中文提示），CLI 打一行「启动失败：端口 N 已被占用…」并返回非 0 码。"""
    import socket
    from lulusim import live
    from lulusim.live import PortInUseError

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    try:
        sim = lulusim.Sim(preset_scene("track"))
        srv = LiveServer(sim, port=port, paused=True)
        with pytest.raises(PortInUseError) as ei:
            srv.start()
        msg = str(ei.value)
        assert "已被占用" in msg and str(port) in msg, msg
        assert ei.value.port == port
        assert isinstance(ei.value, OSError)

        rc = live.main(["--preset", "track", "--port", str(port)])
        out = capsys.readouterr().out
        assert rc == 3, rc
        assert "启动失败" in out and "已被占用" in out and str(port) in out
        assert "Traceback" not in out
    finally:
        s.close()
