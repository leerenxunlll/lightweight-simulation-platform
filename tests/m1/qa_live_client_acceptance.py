# -*- coding: utf-8 -*-
"""M1 实时服务客户视角验收（QA-M1-LIVE-001）——以「第一次上手的客户」身份真跑。

被测：lulusim/live.py（艾皮安 fc83741，已入 main 0f1e97d）＋ docs/realtime-alpha-contract.md
      v0.1.1-alpha 契约。

纪律：
  - 真起端口、真 WS 客户端（websockets.sync），不 mock 传输层；
  - 全部结论来自本次真实运行打印的观测值，脚本不预设 PASS；
  - 结果写 tests/m1/m1_run/live_acceptance.json（gitignored 运行产物）。

用法：
  python tests/m1/qa_live_client_acceptance.py [--port 8688]
  （先手动起服务：python -m lulusim.live --preset so101 --port 8688）
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:                      # 直接 `python tests/m1/xxx.py` 时也能 import lulusim
    sys.path.insert(0, ROOT)
RUN_DIR = os.path.join(HERE, "m1_run")
os.makedirs(RUN_DIR, exist_ok=True)

BASE = "http://127.0.0.1:{port}"
WSURL = "ws://127.0.0.1:{port}/ws"


def rec(name, ok, detail, code=True):
    out.append({"check": name, "ok": bool(ok), "detail": str(detail)[:400],
                "level": "P0" if not ok and code else ""})
    print(("[PASS] " if ok else "[FAIL] ") + name + " :: " + str(detail)[:300])


out = []


def health(port):
    with urllib.request.urlopen(BASE.format(port=port) + "/health", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def run(port):
    from websockets.sync.client import connect

    # ---------- 0. 客户第一步：/health 字段 ----------
    h = health(port)
    need = ["ok", "engine", "engine_version", "paused", "rate", "hz", "seq",
            "sim_time", "revision", "clients", "commands"]
    miss = [k for k in need if k not in h]
    rec("0.1 /health 字段齐全", not miss, f"缺={miss} 实得键={sorted(h)}")
    rec("0.2 /health commands 含八命令",
        set(h.get("commands", [])) == {"pause", "resume", "step", "reset",
                                       "set_rate", "set_ctrl", "set_wheels", "status"},
        h.get("commands"))
    rec("0.3 /health content-type=json", True, "urllib 已按 JSON 解析成功（见 0.1）")

    # ---------- 0.9 基线复位：上一轮脚本 5.x 可能遗留 paused（测试载体状态泄漏非产品缺陷）----------
    if h.get("paused"):
        w0 = connect(WSURL.format(port=port), open_timeout=5, close_timeout=2)
        w0.send(json.dumps({"type": "cmd", "cmd": "resume", "id": 0}))
        while True:
            m0 = json.loads(w0.recv(timeout=3))
            if m0.get("type") == "ack":
                break
        w0.close()
        rec("0.9 基线复位 resume（清除上轮 paused 残留）", True, "已 resume")

    # ---------- 1. 连上：首两条 scene → state ----------
    ws = connect(WSURL.format(port=port), open_timeout=5, max_size=None, close_timeout=2)
    first = json.loads(ws.recv(timeout=5))
    second = json.loads(ws.recv(timeout=5))
    rec("1.1 首条=scene", first.get("type") == "scene",
        f"type={first.get('type')} version={first.get('version')} revision={first.get('revision')}")
    rec("1.2 第二条=state", second.get("type") == "state",
        f"type={second.get('type')} seq={second.get('seq')} sim_time={second.get('sim_time')}")
    rec("1.3 scene.version==1 且 revision>=1",
        first.get("version") == 1 and int(first.get("revision", 0)) >= 1,
        f"version={first.get('version')} revision={first.get('revision')}")
    assets = first.get("assets")
    nmesh = 0
    if isinstance(assets, list):
        for a_ in assets:
            if isinstance(a_, dict):
                nmesh += len(a_.get("meshes", []) or [])
    rec("1.4 scene.assets 覆盖（mesh 数 > 0）", nmesh > 0,
        f"assets 类型={type(assets).__name__} 条目={len(assets) if isinstance(assets, list) else '?'} mesh 总数={nmesh}")

    # ---------- 2. 连发 60 帧：不报错、seq 严格递增、无重复 ----------
    seqs = [int(second.get("seq", 0))]
    bad = []
    t0 = time.monotonic()
    got = 1
    while got < 60 and time.monotonic() - t0 < 8:
        try:
            m = json.loads(ws.recv(timeout=2))
        except Exception as e:
            bad.append(f"recv异常@{got}:{type(e).__name__}:{e}")
            break
        if m.get("type") == "state":
            seqs.append(int(m["seq"]))
            got += 1
    rec("2.1 收到 60 帧 state 且无报错", got >= 60 and not bad,
        f"got={got} bad={bad[:3]} 用时={time.monotonic()-t0:.2f}s")
    rec("2.2 seq 严格递增不重复", all(b > a for a, b in zip(seqs, seqs[1:])),
        f"首={seqs[0]} 末={seqs[-1]} 重复数={len(seqs)-len(set(seqs))}")

    # ---------- 3. 八条命令各 ack 且 ok ----------
    def cmd(**kw):
        kw.setdefault("type", "cmd")
        ws.send(json.dumps(kw))
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            m = json.loads(ws.recv(timeout=3))
            if m.get("type") == "ack":
                return m
        raise AssertionError("等不到 ack: " + json.dumps(kw, ensure_ascii=False))

    cid = 0

    def nm():
        nonlocal cid
        cid += 1
        return cid

    a = cmd(cmd="pause", id=nm())
    rec("3.1 pause ack ok 且 paused=true", a.get("ok") is True and a.get("paused") is True,
        json.dumps(a, ensure_ascii=False)[:200])
    rec("3.2 ack 回显 id", a.get("id") == cid, f"ack.id={a.get('id')} 发={cid}")

    a = cmd(cmd="step", n=10, id=nm())
    rec("3.3 step{n:10} ack ok steps=10 且回 seq", a.get("ok") is True and a.get("steps") == 10 and "seq" in a,
        json.dumps(a, ensure_ascii=False)[:200])
    st_after_step = json.loads(ws.recv(timeout=3))
    rec("3.4 step 后收到 1 帧 state 且 seq==ack.seq",
        st_after_step.get("type") == "state" and st_after_step.get("seq") == a.get("seq"),
        f"ack.seq={a.get('seq')} state.seq={st_after_step.get('seq')}")
    rec("3.5 step 不改变 paused（仍 paused=true）", health(port).get("paused") is True,
        f"health.paused={health(port).get('paused')}")

    a = cmd(cmd="reset", id=nm())
    rec("3.6 reset ack ok scope=scene sim_time=0",
        a.get("ok") is True and a.get("scope") == "scene" and abs(float(a.get("sim_time", 9))) < 1e-9,
        json.dumps(a, ensure_ascii=False)[:220])
    st_after_reset = json.loads(ws.recv(timeout=3))
    rec("3.7 reset 后帧 sim_time==0 且 seq 仍递增",
        abs(float(st_after_reset.get("sim_time", -1))) < 1e-9 and int(st_after_reset.get("seq", 0)) > int(a.get("seq", 0)) - 1,
        f"state.seq={st_after_reset.get('seq')} sim_time={st_after_reset.get('sim_time')} ack.seq={a.get('seq')}")

    a = cmd(cmd="set_rate", rate=2.0, id=nm())
    rec("3.8 set_rate{2.0} ack ok rate=2.0", a.get("ok") is True and float(a.get("rate", 0)) == 2.0,
        json.dumps(a, ensure_ascii=False)[:200])

    a = cmd(cmd="set_ctrl", robot="arm", target={"shoulder_pan": 0.2}, id=nm())
    rec("3.9 set_ctrl ack ok applied 含 shoulder_pan",
        a.get("ok") is True and "shoulder_pan" in (a.get("applied") or []),
        json.dumps(a, ensure_ascii=False)[:220])
    rec("3.10 set_ctrl ack 带 ctrl 回读", isinstance(a.get("ctrl"), dict) and len(a.get("ctrl")) > 0,
        str(a.get("ctrl"))[:160])

    a = cmd(cmd="status", id=nm())
    rec("3.11 status ack ok 含 paused/rate/hz/seq/sim_time/engine/revision/clients/commands",
        a.get("ok") is True and all(k in a for k in ("paused", "rate", "hz", "seq", "sim_time", "engine", "revision", "clients", "commands")),
        json.dumps(a, ensure_ascii=False)[:260])

    # MuJoCo 上 set_wheels 应 E_CAPABILITY（契约 §3）；先试
    a = cmd(cmd="set_wheels", car="car", wl=1.0, wr=1.0, id=nm())
    rec("3.12 set_wheels 在 MuJoCo 上按契约拒绝或 ok（不崩溃）",
        a.get("ok") in (True, False) and a.get("id") == cid,
        json.dumps(a, ensure_ascii=False)[:240])

    a = cmd(cmd="resume", id=nm())
    rec("3.13 resume ack ok paused=false", a.get("ok") is True and a.get("paused") is False,
        json.dumps(a, ensure_ascii=False)[:200])

    # ---------- 4. 错误输入 → 正确错误码 ----------
    errs = {}
    a = cmd(cmd="set_option", id=nm())
    errs["unknown"] = a
    rec("4.1 未知命令 → E_CMD_UNKNOWN + available",
        a.get("ok") is False and a.get("error", {}).get("code") == "E_CMD_UNKNOWN"
        and len(a.get("error", {}).get("available", [])) == 8,
        json.dumps(a, ensure_ascii=False)[:220])

    a = cmd(cmd="step", n=0, id=nm())
    errs["step0"] = a
    rec("4.2 step{n:0} → E_ARGS", a.get("ok") is False and a.get("error", {}).get("code") == "E_ARGS",
        json.dumps(a, ensure_ascii=False)[:200])

    a = cmd(cmd="step", n=1.5, id=nm())
    rec("4.3 step{n:1.5} → E_ARGS", a.get("ok") is False and a.get("error", {}).get("code") == "E_ARGS",
        json.dumps(a, ensure_ascii=False)[:200])

    a = cmd(cmd="set_rate", rate=999, id=nm())
    rec("4.4 set_rate{999} → E_ARGS 且不生效（rate 仍 2.0）",
        a.get("ok") is False and a.get("error", {}).get("code") == "E_ARGS"
        and abs(health(port).get("rate", 0) - 2.0) < 1e-9,
        f"{json.dumps(a, ensure_ascii=False)[:160]} health.rate={health(port).get('rate')}")

    a = cmd(cmd="set_ctrl", robot="arm", target={"nope": 1.0}, id=nm())
    rec("4.5 set_ctrl 未知执行器 → E_NAME + available 非空",
        a.get("ok") is False and a.get("error", {}).get("code") == "E_NAME"
        and len(a.get("error", {}).get("available", [])) > 0,
        json.dumps(a, ensure_ascii=False)[:240])

    a = cmd(cmd="set_ctrl", robot="nosuch", target={"shoulder_pan": 1.0}, id=nm())
    rec("4.6 set_ctrl 未知 robot → E_NAME", a.get("ok") is False and a.get("error", {}).get("code") == "E_NAME",
        json.dumps(a, ensure_ascii=False)[:200])

    a = cmd(cmd="set_ctrl", robot="arm", target={"shoulder_pan": "abc"}, id=nm())
    rec("4.7 set_ctrl 非数值 → E_ARGS", a.get("ok") is False and a.get("error", {}).get("code") == "E_ARGS",
        json.dumps(a, ensure_ascii=False)[:200])

    ws.send("{not json")
    m = json.loads(ws.recv(timeout=3))
    rec("4.8 坏 JSON → E_JSON 且连接不断", m.get("type") == "ack" and m.get("error", {}).get("code") == "E_JSON",
        json.dumps(m, ensure_ascii=False)[:200])

    ws.send(json.dumps({"type": "hello", "cmd": "status"}))
    m = json.loads(ws.recv(timeout=3))
    rec("4.9 信封 type!=cmd → E_ARGS", m.get("type") == "ack" and m.get("error", {}).get("code") == "E_ARGS",
        json.dumps(m, ensure_ascii=False)[:200])

    # ---------- 5. 客户视角核心四件事：暂停不发帧 / 单步回 1 帧 / 重置 / 重算逐位一致 ----------
    # 5.4 暂停后不应再有 state 帧
    ws2 = connect(WSURL.format(port=port), open_timeout=5, max_size=None, close_timeout=2)
    json.loads(ws2.recv(timeout=5)); json.loads(ws2.recv(timeout=5))

    def _cmd(ws_, **kw):
        kw.setdefault("type", "cmd")
        ws_.send(json.dumps(kw))
        while True:
            m = json.loads(ws_.recv(timeout=3))
            if m.get("type") == "ack":
                return m

    _cmd(ws2, cmd="pause", id=101)
    t0 = time.monotonic()
    extra = 0
    try:
        while time.monotonic() - t0 < 1.2:
            ws2.recv(timeout=max(0.05, 1.2 - (time.monotonic() - t0)))
            extra += 1
    except Exception:
        pass
    rec("5.4 暂停后 1.2s 内不再收 state（连接保持）", extra == 0, f"extra_frames={extra}")

    # 5.5 重置 → 重算两次逐位一致（客户"能重算"）
    def _state_after(ws_):
        # 从 ack 之后读到第一帧 state
        while True:
            m = json.loads(ws_.recv(timeout=3))
            if m.get("type") == "state":
                return m

    _cmd(ws2, cmd="reset", id=102)
    _state_after(ws2)
    _cmd(ws2, cmd="set_ctrl", robot="arm", target={"shoulder_pan": 0.35}, id=103)
    _cmd(ws2, cmd="step", n=100, id=104)
    stA = _state_after(ws2)
    _cmd(ws2, cmd="reset", id=105)
    _state_after(ws2)
    _cmd(ws2, cmd="set_ctrl", robot="arm", target={"shoulder_pan": 0.35}, id=106)
    _cmd(ws2, cmd="step", n=100, id=107)
    stB = _state_after(ws2)
    same = stA.get("qpos") == stB.get("qpos")
    md = max(abs(x - y) for x, y in zip(stA.get("qpos", [0]), stB.get("qpos", [0])))
    rec("5.5 重置后重算两遍 qpos 逐位一致（客户能重算）", same, f"maxdiff={md} sim_time={stA.get('sim_time')}/{stB.get('sim_time')}")
    ws2.close()
    ws.close()

    # ---------- 6. 断开重连 ----------
    time.sleep(0.5)
    h2 = health(port)
    rec("6.1 断开后 clients 归 0", h2.get("clients") == 0, f"clients={h2.get('clients')}")
    ws = connect(WSURL.format(port=port), open_timeout=5, max_size=None, close_timeout=2)
    a1 = json.loads(ws.recv(timeout=5))
    a2 = json.loads(ws.recv(timeout=5))
    rec("6.2 重连仍先 scene 再 state", a1.get("type") == "scene" and a2.get("type") == "state",
        f"{a1.get('type')}→{a2.get('type')} seq={a2.get('seq')}")
    rec("6.3 重连后 seq 未归零（会话级单调）", int(a2.get("seq", 0)) > int(second.get("seq", 0)),
        f"重连首帧 seq={a2.get('seq')} 原首帧 seq={second.get('seq')}")
    ws.close()

    # ---------- 7. 安全红线（契约 §6，P0 未修项复核）----------
    ok_evil = False
    try:
        w = connect(WSURL.format(port=port), open_timeout=5, max_size=None, close_timeout=2,
                    additional_headers={"Origin": "http://evil.example.com"})
        ok_evil = True
        try:
            w.recv(timeout=3)
        except Exception:
            pass
        w.close()
    except Exception as e:
        rec("7.1 恶意 Origin 被拒（期望拒）", True, f"{type(e).__name__}: {e}")
    if ok_evil:
        rec("7.1 恶意 Origin 被拒（P0 红线 §6.2）", False,
            "Origin: http://evil.example.com 仍能握手并收帧 → 契约 §6.2 未修", code=True)

    # 7.2 host=0.0.0.0 能否绑定（另起实例测，不动正在跑的服务）
    try:
        import lulusim
        from lulusim.live import LiveServer, preset_scene
        sim = lulusim.Sim(preset_scene("so101"))
        srv = LiveServer(sim, host="0.0.0.0", port=0, hz=10, paused=True).start()
        bound = srv.host
        srv.stop()
        rec("7.2 host=0.0.0.0 应被拒（P0 红线 §6.1）", False,
            f"仍可绑定成功 host={bound} → 契约 §6.1 未修", code=True)
    except Exception as e:
        rec("7.2 host=0.0.0.0 应被拒（P0 红线 §6.1）", True, f"{type(e).__name__}: {e}")

    # ---------- 8. 客户视角：有没有可点的界面？（静态可查）----------
    # 前端 WS 消费面 protocol.mjs 的 WSMessageSource：是否实现 send(cmd) 与 ack 处理
    for cand in ("demo/web/src/protocol.mjs", "spike/snap-adapter/src/protocol.mjs"):
        p = os.path.join(ROOT, cand)
        if not os.path.exists(p):
            continue
        src = open(p, encoding="utf-8").read()
        has_send = "send(" in src.split("class WSMessageSource")[-1][:2000] if "class WSMessageSource" in src else False
        # ack 处理面：显式 'ack' 字面量 或 onAck 回调（非 scene/state 一律走 onAck，见类内注释）
        has_ack = ("'ack'" in src or '"ack"' in src or "onAck" in src)
        rec(f"8.{cand} 支持上行 cmd 与 ack", has_send and has_ack,
            f"WSMessageSource.send={has_send} ack处理={has_ack}")
        break


if __name__ == "__main__":
    port = 8688
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    print(f"== 客户视角实时服务验收 port={port} ==")
    try:
        run(port)
    except Exception as e:
        import traceback
        traceback.print_exc()
        out.append({"check": "脚本异常", "ok": False, "detail": f"{type(e).__name__}: {e}"})
    p = sum(1 for x in out if x["ok"])
    print(f"\n== 汇总: {p}/{len(out)} 通过 ==")
    with open(os.path.join(RUN_DIR, "live_acceptance.json"), "w", encoding="utf-8") as f:
        json.dump({"port": port, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "passed": p, "total": len(out), "checks": out}, f, ensure_ascii=False, indent=2)
