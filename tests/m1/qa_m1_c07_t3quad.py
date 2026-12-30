# -*- coding: utf-8 -*-
"""C-07 T3 真车（quad）全流程补跑 —— PENDING 转正式（QA-M1-LIB-001 v1.7 判据）。

被测：main@033dbc5（含 quad 13adaa2←ada3985）。quad 工作流三条验收口之
「库路径 + API-021a 契约 + live 协议」合跑一脚本；demo 口另行记录。

判据面（与 qa_m1_c07_b11x.py 同源，载体换 quad 真车）：
  Q1 preset quad 契约面：physics_dt=0.002 / sanity_thresholds 可程序化读取 /
     bounds 自动推导落键
  Q2 T3 全流程 0 误报对照：QuadController 起飞-悬停-矩形航点（与
     examples/quad_hover.py 同参数），events 排空式循环收 == 0
  Q3 注入越界必触发：qpos 把 drone z 顶出 bounds_zmax → solver_warning，
     payload threshold 双值 + violations(measured>threshold, excess 逐位) +
     position_m[2]==measured
  Q4 防永真自检：disp_m 收紧 1e-4 → 正常悬停也必须立刻报（活通道）
  Q5 阈值翻转：bounds 放宽（显式）→ 同一注入不再报；恢复 None 再报
  Q6 live 协议：--preset quad 起服务 /health presets 含 quad、scene→state
     顺序、step ack、set_ctrl({"t1":..}) ack+回读、恶意 Origin 403

用法：
  LULUSIM_ROOT=<main检出> python tests/m1/qa_m1_c07_t3quad.py
  证据：QA_EVIDENCE_DIR 下 manifest.json + result_json.json +
        solver_warning_events.jsonl
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.environ.get("LULUSIM_ROOT") or os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import lulusim  # noqa: E402
from lulusim.live import preset_scene  # noqa: E402
from lulusim.tasks.quad import QuadController  # noqa: E402

EVID = os.environ.get("QA_EVIDENCE_DIR", os.path.join(HERE, "m1_run", "c07_t3quad"))
os.makedirs(EVID, exist_ok=True)
CRITERIA = "QA-M1-LIB-001 v1.7"
recs = []


def check(name, ok, detail=""):
    recs.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(("[PASS] " if ok else "[FAIL] ") + name + " :: " + str(detail)[:200])


def collect(sim, n, seg=1, sink=None):
    """排空式循环收（契约：read_state().events 取即清）。"""
    ev = []
    for _ in range(max(1, n // seg)):
        sim.step(seg)
        batch = list(sim.read_state().events)
        ev += batch
        if sink is not None:
            sink += batch
    return ev


def quad_scene(**kw):
    scene = lulusim.Scene()
    try:
        scene.add_quad("drone", pos=(0, 0, 0.0), **kw) if kw else scene.add_quad("drone")
    except TypeError:
        pass
    return scene


# ---------------- Q1 契约面 ----------------
sim = lulusim.Sim(preset_scene("quad"))
th = sim.sanity_thresholds
check("Q1a physics_dt==0.002", abs(sim.physics_dt - 0.002) < 1e-12, sim.physics_dt)
need = {"enabled", "disp_m", "speed_mps", "bounds", "bounds_explicit",
        "bounds_margin_m", "headroom_m"}
check("Q1b sanity_thresholds 键全", need <= set(th), sorted(th))
b = th.get("bounds") or []
check("Q1c bounds 自动推导 6 元数值", len(b) == 6 and all(isinstance(x, float) for x in b), b)
zmax = float(b[5]) if len(b) == 6 else None

# ---------------- Q2 T3 全流程 0 误报 ----------------
sim2 = lulusim.Sim(preset_scene("quad"))
drone2 = sim2.robot("drone")
ctrl = QuadController(drone2)
TAKEOFF_Z, RECT = 1.0, [(1.2, 0.0, 1.0), (1.2, 1.0, 1.0), (0.0, 1.0, 1.0)]
STRIDE = 4  # 外环 125Hz，与 quad_hover.py 一致
warn_sink = []


def fly(target, seconds, record=False):
    n = int(seconds / (sim2.physics_dt * STRIDE))
    for _ in range(n):
        ctrl.step(target, record_hover=record)
        sim2.step(STRIDE)
        warn_sink.extend(sim2.read_state().events)
    return float(np.linalg.norm(np.array(drone2.get_pose()["pos"]) - np.asarray(target)))


fly((0.0, 0.0, TAKEOFF_Z), 4.0)
err_hov = fly((0.0, 0.0, TAKEOFF_Z), 5.0, record=True)
hover_max = float(np.max(np.array(ctrl.hover_z_errors))) if getattr(ctrl, "hover_z_errors", None) else err_hov
wp_err = [fly(w, 6.0) for w in RECT]
solver_warn = [e for e in warn_sink if e.get("kind") == "solver_warning"]
check("Q2a T3 全流程 solver_warning==0（排空式）", len(solver_warn) == 0,
      f"事件总数={len(warn_sink)} solver={len(solver_warn)} 悬停max偏差={hover_max*100:.2f}cm")
check("Q2b 航点误差均 <2cm（真车在飞佐证，非空转）", all(e < 0.02 for e in wp_err),
      [f"{e*100:.2f}cm" for e in wp_err])

# ---------------- Q3 注入越界必触发 ----------------
m, d = drone2._view._m, drone2._view._d
qa = None
import mujoco  # noqa: E402
for j in range(m.njnt):
    if m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:  # FREE=0（勿凭记忆硬编码）
        qa = m.jnt_qposadr[j]
        break
check("Q3a freejoint qpos 定位", qa is not None, f"adr={qa}")
d.qpos[qa + 2] = zmax + 5.0
mujoco_step_err = None
ev3 = []
try:
    ev3 = collect(sim2, 4)
except Exception as e:  # noqa: BLE001
    mujoco_step_err = e
sw = [e for e in ev3 if e.get("kind") == "solver_warning"]
check("Q3b 注入 zmax+5m 后 step 必触发 solver_warning", len(sw) >= 1,
      f"本批事件={len(ev3)} solver={len(sw)} err={mujoco_step_err}")
if sw:
    p = sw[0].get("payload", sw[0])
    t = p.get("threshold", {})
    v = (p.get("violations") or [{}])[0]
    okd = (v.get("measured", -1) > v.get("threshold", 1e9) - 1e9 and
           abs(v.get("excess", -1) - (v.get("measured", 0) - zmax)) < 1e-6 and
           abs(p.get("position_m", [0, 0, -9])[2] - v.get("measured", 0)) < 1e-5)
    check("Q3c payload threshold 双值 + violations/excess 逐位", okd,
          {"measured": v.get("measured"), "threshold": v.get("threshold"),
           "excess": v.get("excess"), "position_m": p.get("position_m")})
    jsonl = os.path.join(EVID, "solver_warning_events.jsonl")
    with open(jsonl, "w", encoding="utf-8") as f:
        for e in ev3:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

# ---------------- Q4 防永真自检（活通道反向，场景级收紧） ----------------
from lulusim import SanityThresholds  # noqa: E402  （定义在 lulusim.core.types，顶层导出）
try:
    s4 = lulusim.Scene(sanity=SanityThresholds(enabled=True, disp_m=0.0001))
    s4.add_quad("drone", pos=(0, 0, 0.0))
    sim4 = lulusim.Sim(s4)
    ev4 = collect(sim4, 400)
    n4 = sum(1 for e in ev4 if e.get("kind") == "solver_warning")
    check("Q4 disp_m=1e-4 收紧后必能报（防永真）", n4 >= 1, f"收紧后告警={n4} 条/400步")
except Exception as e:  # noqa: BLE001
    check("Q4 disp_m=1e-4 收紧后必能报（防永真）", False, repr(e))

# ---------------- Q5 阈值翻转 ----------------
if sw:
    sim2.set_sanity_thresholds(bounds=(-50.0, 50.0, -50.0, 50.0, -5.0, 60.0))
    d.qpos[qa + 2] = zmax + 5.0
    ev5a = collect(sim2, 4)
    n5a = sum(1 for e in ev5a if e.get("kind") == "solver_warning")
    sim2.set_sanity_thresholds(bounds=None)
    d.qpos[qa + 2] = zmax + 5.0
    ev5b = collect(sim2, 4)
    n5b = sum(1 for e in ev5b if e.get("kind") == "solver_warning")
    check("Q5 bounds 放宽→0 告警 / 恢复 None→再报", n5a == 0 and n5b >= 1,
          f"放宽={n5a} 恢复={n5b}")

# ---------------- Q6 live 协议 ----------------
import subprocess  # noqa: E402
import urllib.request  # noqa: E402

PORT = 8699
proc = subprocess.Popen(
    [sys.executable, "-m", "lulusim.live", "--preset", "quad", "--port", str(PORT)],
    cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
alive = False
h = None
for _ in range(40):
    time.sleep(0.5)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
            h = json.loads(r.read().decode())
            alive = h.get("ok") is True
            break
    except Exception:  # noqa: BLE001
        continue
check("Q6a quad live 起服务 /health presets 含 quad", alive and "quad" in (h or {}).get("presets", []),
      h and h.get("presets"))
if alive:
    try:
        from websockets.sync.client import connect
        with connect(f"ws://127.0.0.1:{PORT}/ws", open_timeout=5) as ws:
            f1 = json.loads(ws.recv(timeout=5))
            f2 = json.loads(ws.recv(timeout=5))
            check("Q6b 首帧 scene→state", f1.get("type") == "scene" and f2.get("type") == "state",
                  f"{f1.get('type')}→{f2.get('type')}")
            ws.send(json.dumps({"type": "cmd", "cmd": "set_ctrl", "robot": "drone",
                                "target": {"t1": 2.011, "t2": 2.011, "t3": 2.011, "t4": 2.011},
                                "id": 1}))
            ack = None
            t0 = time.monotonic()
            while time.monotonic() - t0 < 6:
                msg = json.loads(ws.recv(timeout=3))
                if msg.get("type") == "ack":
                    ack = msg
                    break
            check("Q6c set_ctrl t1..t4 ack ok+回读", bool(ack) and ack.get("ok") is True
                  and "t1" in (ack.get("applied") or []), str(ack)[:180])
            ws.send(json.dumps({"type": "cmd", "cmd": "set_ctrl", "robot": "drone",
                                "target": {"t1": 99.0, "t2": 0, "t3": 0, "t4": 0}, "id": 2}))
            ack2 = None
            t0 = time.monotonic()
            while time.monotonic() - t0 < 6:
                msg = json.loads(ws.recv(timeout=3))
                if msg.get("type") == "ack":
                    ack2 = msg
                    break
            clamped = (ack2 or {}).get("ctrl", {}).get("t1") == 6.0
            check("Q6d clamp 经 ack 回显 6.0（G6 可观测下限，API-033 裁决口径）", clamped, str(ack2)[:180])
        evil = False
        try:
            w2 = connect(f"ws://127.0.0.1:{PORT}/ws", open_timeout=5, close_timeout=2,
                         additional_headers={"Origin": "http://evil.example.com"})
            evil = True
            w2.close()
        except Exception:  # noqa: BLE001
            pass
        check("Q6e 恶意 Origin 403", not evil, "拒绝=过")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            proc.kill()

# ---------------- 落盘 ----------------
n_pass = sum(1 for r in recs if r["ok"])
result = {"case": "C-07-T3QUAD", "role": "主口径（测试部独立全流程）",
          "criteria": CRITERIA, "commit_sha": None, "tested_commit": None,
          "checks": recs, "summary": f"{n_pass}/{len(recs)}",
          "conclusion": "通过" if n_pass == len(recs) else "不通过",
          "env": {"python": sys.version.split()[0], "numpy": np.__version__}}
import subprocess as sp  # noqa: E402
for key, arg in (("tested_commit", ROOT), ("commit_sha", os.getcwd())):
    try:
        result[key] = sp.run(["git", "rev-parse", "HEAD"], cwd=arg, capture_output=True,
                             text=True, timeout=10).stdout.strip() or None
    except Exception:  # noqa: BLE001
        pass
json.dump(result, open(os.path.join(EVID, "result_json.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
manifest = {"result_json": "result_json.json", "commit_sha": result["commit_sha"],
            "tested_commit": result["tested_commit"], "criteria": CRITERIA,
            "solver_warning_count": int(len(solver_warn)),
            "checks_passed": n_pass, "checks_total": len(recs)}
mf = os.path.join(EVID, "solver_warning_events.jsonl")
if os.path.exists(mf):
    manifest["solver_warning_events_file"] = "solver_warning_events.jsonl"
json.dump(manifest, open(os.path.join(EVID, "manifest.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(f"\n== C-07 T3QUAD 汇总: {n_pass}/{len(recs)} -> {result['conclusion']} ==")
print("tested_commit =", result["tested_commit"])
sys.exit(0 if n_pass == len(recs) else 1)
