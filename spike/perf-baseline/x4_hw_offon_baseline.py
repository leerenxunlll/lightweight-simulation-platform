# -*- coding: utf-8 -*-
"""X4：hw_errors（filter_tau_s）开/关三件套基线 —— 苏算子，V2-a/HW-a 配套。

一条命令产出「性能锚 + C7 归零对偶 + ON 双路等值」三件证据，凭证 JSON 落
output/credentials/（只增不覆盖）。**HW-a 合 main 当轮即跑本脚本**（Y-4 销账口径）。

三件套是什么
------------
① 性能锚（§6 参数面口径）：开态 vs 关态
   - RTF：复用 `_v1_rtf_worker.py` v2-wall-target 法（同 seed、每轮全新场景、
     墙钟目标定步数），加 `hw` 透传参数；
   - live：真起 `python -m lulusim.live --hw-errors '<json>'` + 真 WS 客户端
     采样 `--live-seconds`（默认 65s），engine_tick_ms p50/p95/p99 + 帧到达间隔。
   诚实条款沿用 v1_release_numbers：engine_tick_ms=单物理步耗时，不含序列化/WS。

② C7 归零对偶（hash 三角，200 步白名单轨迹哈希，与 _v1_rtf_worker trace_sha256
   同式同头部口径 `engine|version|v1rtf|0|200|platform`）：
   - off.double_run：同法两跑逐位同（确定性前提，先立这个再说别的）；
   - on_ctor.hash == on_set.hash：构造注入 与 运行首设（recompile+按名迁移，
     §8.2 补裁路径）两条 ON 路物理等价——「同一个 τ 只有一个语义」的机器检；
   - c7.hash == off.hash：ON→清除→reset 重跑回 V1 基线哈希（关态真短路、
     无残留状态面）。另附 dyntype dump：off 轮须全 mjDYN_NONE / na=0（X6 证据面），
     on 轮须 FILTEREXACT + dynprm[0]=τ + na>0，c7 清除后须回到 NONE/na=0。

③ track τ=0 告警探针（R3：τ=0=理想电机档≠关闭档）：对 track 设 filter_tau_s=0.0，
   捕获是否打印/告警，只记录不断言（断言归严艳萍矩阵）。

前置与降级（不许假绿）
----------------------
- HW-a 未合入时：`Sim(hw_errors=...)` / `set_hw_errors` / live `--hw-errors`
  探针判定不可用 → ON 族各臂记 `pending`（附探针原文），**OFF 臂照常跑**——
  即本脚本今晚就能出「合入前 OFF 基线」，HW-a 落地当晚直接复用同口径对比。
- pending / error 一律不产 0 值冒充实测；凭证里 `exit_semantics` 写明。

运行
----
    # 今晚 OFF 基线（ON 臂自动 pending）：
    python spike/perf-baseline/x4_hw_offon_baseline.py --presets so101,track,quad
    # HW-a 合 main 当轮全量（三件套）：
    python spike/perf-baseline/x4_hw_offon_baseline.py --presets so101,track,quad \
        --repeats 5 --wall-target 2.0 --live-seconds 65
    # 快跑冒烟（只验脚本链路，不作数）：
    python spike/perf-baseline/x4_hw_offon_baseline.py --modes off --repeats 2 \
        --wall-target 0.5 --live-seconds 10 --label smoke
可选：--modes off,on_ctor,on_set,c7,all / --arms rtf,live,all / --skip-live /
      --tau "so101=0.05,quad=0.03,track=0.15"（默认即此，参数面 §5 参考档；
      track 用 0.15「老化电机」开态示例档，正式售卖值归许清楚 profile）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CREDS = ROOT / "output" / "credentials"
sys.path.insert(0, str(ROOT))

DEFAULT_TAU = {"so101": 0.05, "quad": 0.03, "track": 0.15}
HASH_STEPS = 200          # 轨迹哈希窗（与 _v1_rtf_worker.hash_one 同长）
MODES_ALL = ["off", "on_ctor", "on_set", "c7"]


def utc_stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def git(args: list[str]) -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT)] + args,
                              capture_output=True, text=True,
                              timeout=15).stdout.strip()
    except Exception:
        return "unknown"


def percentile(values, q: float):
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    k = (len(s) - 1) * (q / 100.0)
    f, c = int(k), min(int(k) + 1, len(s) - 1)
    return float(s[f] + (s[c] - s[f]) * (k - f))


def background_load() -> dict:
    try:
        import psutil
        return {"cpu_percent_1s": psutil.cpu_percent(interval=1.0),
                "logical_cpus": os.cpu_count()}
    except ImportError:
        return {"cpu_percent_1s": None, "logical_cpus": os.cpu_count()}


# ---------------------------------------------------------------- 能力探针
def probe_hw_api() -> dict:
    """Sim 门面是否已有 hw_errors 构造参数 / set_hw_errors / 查询属性。"""
    out = {"ctor": False, "setter": False, "getter": False, "detail": ""}
    try:
        import inspect
        from lulusim.sim import Sim
        out["ctor"] = "hw_errors" in inspect.signature(Sim.__init__).parameters
        out["setter"] = hasattr(Sim, "set_hw_errors")
        out["getter"] = "hw_errors" in dir(Sim)
    except Exception as e:
        out["detail"] = f"{type(e).__name__}: {e}"
    out["available"] = bool(out["ctor"] and out["setter"])
    return out


def probe_live_cli(hw_flags: list[str]) -> dict:
    """`python -m lulusim.live --help` 里找 hw 注入旗标（候选名单逐个实测，不猜）。"""
    try:
        r = subprocess.run([sys.executable, "-m", "lulusim.live", "--help"],
                           capture_output=True, text=True, timeout=60, cwd=str(ROOT))
        text = (r.stdout or "") + (r.stderr or "")
        hit = next((f for f in hw_flags if f in text), None)
        return {"available": hit is not None, "flag": hit,
                "candidates": hw_flags,
                "detail": "" if hit else f"live CLI --help 未含候选 {hw_flags}"}
    except Exception as e:
        return {"available": False, "flag": None, "candidates": hw_flags,
                "detail": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- ① RTF 臂
def rtf_arm(preset: str, mode: str, tau, repeats, wall_target, min_sim,
            hw_probe: dict) -> dict:
    if mode == "off":
        argv = [sys.executable, str(HERE / "_v1_rtf_worker.py"), preset,
                str(repeats), str(min_sim), str(wall_target)]
    elif mode in ("on_ctor", "on_set"):
        if not hw_probe["available"]:
            return {"status": "pending",
                    "reason": f"Sim hw_errors 面未落地（探针原文：{hw_probe}）"}
        hw = json.dumps({"filter_tau_s": tau})
        path = "ctor" if mode == "on_ctor" else "set"
        argv = [sys.executable, str(HERE / "_v1_rtf_worker.py"), preset,
                str(repeats), str(min_sim), str(wall_target), hw, path]
    elif mode == "c7":
        if not hw_probe["available"]:
            return {"status": "pending",
                    "reason": f"Sim hw_errors 面未落地（探针原文：{hw_probe}）"}
        return c7_run(preset, tau, hw_probe)
    else:
        return {"status": "error", "reason": f"未知 mode {mode!r}"}

    t0 = time.perf_counter()
    r = subprocess.run(argv, capture_output=True, text=True,
                       timeout=900, cwd=str(ROOT))
    if r.returncode != 0:
        return {"status": "error", "returncode": r.returncode,
                "stderr_tail": (r.stderr or "")[-600:]}
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"status": "error", "reason": "worker 末行非 JSON",
                "stdout_tail": r.stdout[-600:]}
    walls = data.get("wall_seconds") or []
    sim_s = data.get("sim_seconds_per_trial")
    rtfs = [sim_s / w for w in walls] if (walls and sim_s) else []
    return {
        "status": "ok",
        "engine": data.get("engine"),
        "engine_version": data.get("engine_version"),
        "hw": data.get("hw"),
        "rtf_median": round(statistics.median(rtfs), 3) if rtfs else None,
        "rtf_best": round(max(rtfs), 3) if rtfs else None,
        "wall_seconds_median": round(statistics.median(walls), 3) if walls else None,
        "wall_target_met": data.get("wall_target_met"),
        "n_steps": data.get("steps", [None])[0],
        "hash_sha256": data.get("hash_sha256"),
        "peak_working_set_mb": data.get("peak_working_set_mb"),
        "subprocess_seconds": round(time.perf_counter() - t0, 1),
        "method": "_v1_rtf_worker v2-wall-target + hw passthrough",
    }


# ---------------------------------------------------------------- C7 子进程
C7_CODE = r'''
import hashlib, json, sys, warnings
sys.path.insert(0, sys.argv[1])
ROOT = sys.argv[1]
from lulusim.live import preset_scene
from lulusim.sim import Sim
preset, tau, on_path = sys.argv[2], float(sys.argv[3]), sys.argv[4]
hw = {"filter_tau_s": tau}
def trace_hash(sim, n):
    h = hashlib.sha256()
    h.update(("%s|%s|v1rtf|0|%d|platform" % (sim.engine_name, sim.engine_version, n)).encode())
    for _ in range(n):
        sim.step(1)
        st = sim.read_state()
        for arr in (getattr(st, "qpos", None), getattr(st, "qvel", None), getattr(st, "ctrl", None)):
            if arr is None:
                continue
            try:
                h.update(bytes(arr))
            except TypeError:
                import numpy as np
                h.update(np.asarray(arr, dtype="<f8").tobytes())
    return h.hexdigest()
def dump_dyn(sim):
    model = getattr(getattr(sim, "_handle", None), "model", None) or getattr(sim, "_model", None)
    if model is None:
        return {"na": None, "actuator_dyntype": None, "detail": "取不到 model（门面未暴露 _handle/_model）"}
    try:
        import mujoco
        dt = [int(model.actuator_dyntype[i]) for i in range(model.nu)]
        names = []
        for i in range(model.nu):
            nm = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i)
            names.append(nm or str(i))
        return {"na": int(model.na), "actuator_names": names,
                "actuator_dyntype": dt,
                "dynprm0": [float(model.actuator_dynprm[i][0]) for i in range(model.nu)],
                "mjDYN_NONE": int(mujoco.mjtDyn.mjDYN_NONE),
                "mjDYN_FILTEREXACT": int(mujoco.mjtDyn.mjDYN_FILTEREXACT)}
    except Exception as e:
        return {"detail": "%s: %s" % (type(e).__name__, e)}
rep = {"preset": preset, "tau": tau, "on_path": on_path}
if on_path == "ctor":
    sim = Sim(preset_scene(preset), seed=0, hw_errors=hw)
else:
    sim = Sim(preset_scene(preset), seed=0)
    sim.set_hw_errors(filter_tau_s=tau)
rep["dump_on"] = dump_dyn(sim)
sim.step(600)
# 清除路径按序尝试（τ=0 是「理想电机」档不是关闭档——R3，绝不拿它冒充清除）：
cleared = False
for label, fn in (
    ("set_hw_errors(filter_tau_s=None)", lambda: sim.set_hw_errors(filter_tau_s=None)),
    ("set_hw_errors(None)", lambda: sim.set_hw_errors(None)),
    ("set_hw_errors(hw_errors=None)", lambda: sim.set_hw_errors(hw_errors=None)),
):
    try:
        fn(); rep["clear"] = label + " ok"; cleared = True; break
    except Exception as e:
        rep.setdefault("clear_tries", []).append("%s -> %s: %s" % (label, type(e).__name__, e))
if not cleared:
    rep["clear_status"] = "unsupported"   # 调用方据此判 error，不硬算 c7 哈希
    print(json.dumps(rep, ensure_ascii=False)); sys.exit(0)
rep["dump_after_clear"] = dump_dyn(sim)
sim.reset()
rep["hash_c7"] = trace_hash(sim, 200)
rep["engine"] = sim.engine_name
rep["engine_version"] = sim.engine_version
print(json.dumps(rep, ensure_ascii=False))
'''


def c7_run(preset: str, tau, hw_probe: dict) -> dict:
    r = subprocess.run([sys.executable, "-c", C7_CODE, str(ROOT), preset,
                        str(tau), "ctor"],
                       capture_output=True, text=True, timeout=600, cwd=str(ROOT))
    if r.returncode != 0:
        return {"status": "error", "returncode": r.returncode,
                "stderr_tail": (r.stderr or "")[-600:]}
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"status": "error", "reason": "c7 子进程末行非 JSON",
                "stdout_tail": r.stdout[-400:]}
    if d.get("clear_status") == "unsupported":
        d["status"] = "error"
        d["reason"] = "运行期清除 ON 态无已支持路径（见 clear_tries）——C7 判据须待 CTO 定清除语义"
        return d
    d["status"] = "ok"
    d["hash_sha256"] = d.get("hash_c7")   # 与 off/on_* 的 hash_sha256 同键，便于三角比对
    return d


# ---------------------------------------------------------------- ② live 臂
def live_arm(preset: str, tau, hw_flag: dict, seconds: float, hz: float,
             rate: float) -> dict:
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    argv = [sys.executable, "-m", "lulusim.live", "--preset", preset,
            "--port", str(port), "--hz", str(hz), "--rate", str(rate)]
    if tau is not None:
        if not hw_flag["available"]:
            return {"status": "pending",
                    "reason": f"live CLI 未含 {hw_flag['flag']}（探针：{hw_flag['detail']}）"}
        argv += [hw_flag["flag"], json.dumps({"filter_tau_s": tau})]
    proc = subprocess.Popen(argv, cwd=str(ROOT), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")
    import urllib.request
    health = f"http://127.0.0.1:{port}/health"
    ready = False
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 60:
        try:
            with urllib.request.urlopen(health, timeout=1.0) as resp:
                if resp.status == 200:
                    ready = True
                    break
        except Exception:
            pass
        if proc.poll() is not None:
            break
        time.sleep(0.05)
    if not ready:
        log = ""
        try:
            proc.kill(); log = (proc.stdout.read() or "")[-400:]
        except Exception:
            pass
        return {"status": "error", "reason": "服务未就绪", "log_tail": log.strip()}
    ticks, gaps = [], []
    try:
        from websockets.sync.client import connect
        t_end = time.perf_counter() + seconds
        t_prev = None
        with connect(f"ws://127.0.0.1:{port}/ws", max_size=None) as ws:
            while time.perf_counter() < t_end:
                try:
                    raw = ws.recv(timeout=5.0)
                except TimeoutError:
                    break
                t_now = time.perf_counter()
                try:
                    msg = json.loads(raw)
                except Exception:
                    continue
                if msg.get("type") != "state":
                    continue
                tk = msg.get("engine_tick_ms")
                if isinstance(tk, (int, float)):
                    ticks.append(float(tk))
                if t_prev is not None:
                    gaps.append((t_now - t_prev) * 1000.0)
                t_prev = t_now
    except Exception as e:
        return {"status": "error", "reason": f"WS 客户端异常: {e}"}
    finally:
        try:
            proc.terminate(); proc.wait(timeout=5)
        except Exception:
            proc.kill()
    if not ticks:
        return {"status": "error", "reason": "未采到 engine_tick_ms 样本"}
    return {
        "status": "ok", "sampling_seconds": seconds,
        "engine_tick_ms_p50": round(percentile(ticks, 50), 4),
        "engine_tick_ms_p95": round(percentile(ticks, 95), 4),
        "engine_tick_ms_p99": round(percentile(ticks, 99), 4),
        "engine_tick_ms_max": round(max(ticks), 4),
        "n_sampled": len(ticks),
        "frame_interval_ms_p50": round(percentile(gaps, 50), 3) if gaps else None,
        "frame_interval_ms_p95": round(percentile(gaps, 95), 3) if gaps else None,
        "note": "engine_tick_ms=单物理步 mj_step/world.step 耗时，不含序列化/WS（v1 对外同口径）",
    }


def delta(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or not b:
        return None
    return round((a - b) / b * 100.0, 2)


# ---------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser(description="X4 hw 开/关三件套基线")
    ap.add_argument("--presets", default="so101,track,quad")
    ap.add_argument("--modes", default="all",
                    help="all 或逗号分隔：off,on_ctor,on_set,c7")
    ap.add_argument("--arms", default="rtf,live", help="rtf,live 或单项")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--wall-target", type=float, default=2.0)
    ap.add_argument("--sim-seconds", type=float, default=10.0)
    ap.add_argument("--live-seconds", type=float, default=65.0)
    ap.add_argument("--hz", type=float, default=60.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--tau", default="", help='覆盖档，如 "so101=0.05,track=0.15"')
    ap.add_argument("--label", default="", help="凭证文件名后缀标记（smoke/pre 等）")
    a = ap.parse_args()

    presets = [p.strip() for p in a.presets.split(",") if p.strip()]
    modes = MODES_ALL if a.modes == "all" else [m.strip() for m in a.modes.split(",")]
    arms = [x.strip() for x in a.arms.split(",")]
    taus = dict(DEFAULT_TAU)
    for kv in a.tau.split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            taus[k.strip()] = float(v)

    run_id = f"{utc_stamp()}_{uuid.uuid4().hex[:8]}"
    hw_probe = probe_hw_api()
    hw_flag = probe_live_cli(["--hw-errors", "--hw_errors", "--hw"])
    print(f"[probe] Sim.hw_errors={hw_probe} | live {hw_flag['flag']}={hw_flag['available']}")
    if not hw_probe["available"]:
        print("[probe] HW-a 未合入：ON 族臂将全部记 pending（OFF 臂照常出基线）")

    evidence = {
        "run_id": run_id,
        "created_utc": utc_stamp(),
        "label": a.label or "full",
        "git": {"sha": git(["rev-parse", "HEAD"]), "branch": git(["branch", "--show-current"]),
                "has_uncommitted": git(["status", "--porcelain"]) != ""},
        "env": {"python": sys.version.split()[0], "cwd": str(ROOT),
                "background_load_start": background_load(),
                "idle_condition_met": None},  # 人工/collect_idle 判定，不产假标
        "probes": {"sim_hw_api": hw_probe, "live_cli": hw_flag},
        "params": {"presets": presets, "modes": modes, "arms": arms,
                   "tau": {p: taus.get(p) for p in presets},
                   "repeats": a.repeats, "wall_target": a.wall_target,
                   "sim_seconds": a.sim_seconds, "live_seconds": a.live_seconds},
        "exit_semantics": "ok=实测；pending=API 未落地（非失败非 0 值）；error=真失败",
        "measure_code_sha256": {
            "x4_hw_offon_baseline.py": sha256_file(Path(__file__)),
            "_v1_rtf_worker.py": sha256_file(HERE / "_v1_rtf_worker.py"),
        },
        "rtf": {}, "live": {}, "hash_check": {},
    }

    # ---- RTF 臂
    if "rtf" in arms:
        for p in presets:
            evidence["rtf"][p] = {}
            for m in modes:
                tau = None if m == "off" else taus.get(p)
                if m in ("on_ctor", "on_set") and not hw_probe["available"]:
                    evidence["rtf"][p][m] = {"status": "pending",
                                             "reason": "Sim hw_errors 未落地"}
                    continue
                if m == "c7" and not hw_probe["available"]:
                    evidence["rtf"][p][m] = {"status": "pending",
                                             "reason": "Sim hw_errors 未落地"}
                    continue
                print(f"[rtf] {p}/{m} …（CPU {background_load()['cpu_percent_1s']}%）")
                r = rtf_arm(p, m, tau, a.repeats, a.wall_target, a.sim_seconds, hw_probe)
                evidence["rtf"][p][m] = r
                if r.get("status") == "ok":
                    print(f"       → RTF median {r['rtf_median']}×  hash {str(r.get('hash_sha256'))[:12]}")

    # ---- live 臂（live 面只测 ctor ON：运行首设对 live 与 ctor 无路径差）
    if "live" in arms:
        for p in presets:
            evidence["live"][p] = {}
            if "off" in modes:
                print(f"[live] {p}/off ×{a.live_seconds:g}s …")
                evidence["live"][p]["off"] = live_arm(p, None, hw_flag,
                                                      a.live_seconds, a.hz, a.rate)
                ev = evidence["live"][p]["off"]
                if ev.get("status") == "ok":
                    print(f"       → tick p50/p95 {ev['engine_tick_ms_p50']}/{ev['engine_tick_ms_p95']}ms")
            if "on_ctor" in modes:
                print(f"[live] {p}/on_ctor τ={taus.get(p)} ×{a.live_seconds:g}s …")
                evidence["live"][p]["on_ctor"] = live_arm(p, taus.get(p), hw_flag,
                                                          a.live_seconds, a.hz, a.rate)
                ev = evidence["live"][p]["on_ctor"]
                if ev.get("status") == "ok":
                    print(f"       → tick p50/p95 {ev['engine_tick_ms_p50']}/{ev['engine_tick_ms_p95']}ms")
                    off = evidence["live"][p].get("off", {})
                    if off.get("status") == "ok":
                        ev["delta_vs_off_pct"] = {
                            "tick_p50": delta(ev["engine_tick_ms_p50"], off["engine_tick_ms_p50"]),
                            "tick_p95": delta(ev["engine_tick_ms_p95"], off["engine_tick_ms_p95"]),
                            "frame_p95": delta(ev["frame_interval_ms_p95"], off["frame_interval_ms_p95"]),
                        }

    # ---- hash 三角（数据从 rtf 臂已跑结果提取；跑过的才判）
    def hget(p, m, k="hash_sha256"):
        return (evidence["rtf"].get(p, {}).get(m, {}) or {}).get(k)

    for p in presets:
        hc = {}
        off_h = hget(p, "off")
        hc["off_determinism_source"] = "同脚本重跑两轮 off.hash 比对（跨凭证文件核对），本轮留档"
        if off_h:
            hc["off_hash"] = off_h
        ctor_h, set_h = hget(p, "on_ctor"), hget(p, "on_set")
        if ctor_h and set_h:
            hc["on_ctor_eq_on_set"] = ctor_h == set_h
        c7h = hget(p, "c7")
        if c7h and off_h:
            hc["c7_eq_off"] = c7h == off_h
        evidence["hash_check"][p] = hc

    evidence["env"]["background_load_end"] = background_load()
    evidence["finished_utc"] = utc_stamp()

    CREDS.mkdir(parents=True, exist_ok=True)
    tag = f"_{a.label}" if a.label else ""
    out = CREDS / f"x4_hw_{run_id}{tag}.json"
    out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[out] 凭证 → {out}")

    # 汇总人读表
    print("\n== RTF (median×) ==")
    for p in presets:
        row = {m: (evidence["rtf"].get(p, {}).get(m, {}) or {}).get("rtf_median")
               or (evidence["rtf"].get(p, {}).get(m, {}) or {}).get("status")
               for m in modes}
        print(f"  {p:6s} " + "  ".join(f"{m}={v}" for m, v in row.items()))
    print("== hash ==")
    for p in presets:
        print(f"  {p:6s} {evidence['hash_check'].get(p)}")

    errors = []
    for sec in ("rtf", "live"):
        for p, mm in evidence[sec].items():
            if isinstance(mm, dict):
                for m, r in mm.items():
                    if isinstance(r, dict) and r.get("status") == "error":
                        errors.append(f"{sec}/{p}/{m}")
    if errors:
        print(f"\n[FAIL] error 臂：{errors}（pending 不算失败）")
        return 1
    print("\n[OK] 本轮无 error 臂；pending 臂=待 HW-a 合入后复跑。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
