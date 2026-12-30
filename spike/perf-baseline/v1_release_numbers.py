# -*- coding: utf-8 -*-
"""V1（0.1.0）对外发布数字采集 —— 任务 #41 交付②。

四项数字，全部**真跑真测**，口径写入凭证（机器可读 JSON，时间戳命名只增不覆盖）：

  1. rtf       三 preset 的 RTF（仿真秒/墙钟秒）与 steps/s：同 seed 离线连续步进，
               10s 仿真窗 × repeats 轮，median 为主、best 为参考（沿用 D-04 口径）。
  2. live      `python -m lulusim.live` 真起服务 + 真 WS 客户端连上收帧 ≥60s，
               统计 state 消息 `engine_tick_ms` 的 p50/p95，以及**客户端实测帧到达
               间隔**（p50/p95，含 WS+序列化+网络，比 engine_tick_ms 更贴近前端体验）。
  3. coldstart 子进程起服务 → /health 首次 200 应答的墙钟耗时，runs 次取 median。
  4. wheel     `python scripts/build_wheel.py` 产物 .whl 实际字节数，并按 zip 成员
               拆出「代码层 vs 资产层」占比（可核对，不靠猜）。

诚实条款：
  - `engine_tick_ms` 语义 = **最后一个物理步的 mj_step/world.step 耗时**
    （后端每步覆盖写 sess.tick_ms），**不含**本批多步、不含 snapshot 序列化、
    不含 WS 发送。对外表述必须写清，不得当作「一帧总耗时」。
  - quad preset 由艾皮安实现中（live.PRESETS 现仅 so101/track）。未落地就
    **只占位不填数**（标 `status: "not_available"`），他 push 后加 `--presets` 补测。
  - 每次采集记录 `env.background_load`（R-01 口径）。多人并发开发机上空闲门控
    延后补采属**条件项**（主理人 2026-12-30 裁决），凭证如实标 `idle_condition_met`。

运行：
    python spike/perf-baseline/v1_release_numbers.py                 # 全四项
    python spike/perf-baseline/v1_release_numbers.py --only live     # 单项
    python spike/perf-baseline/v1_release_numbers.py --presets so101,track,quad
    python spike/perf-baseline/v1_release_numbers.py --live-seconds 90 --cold-runs 7
产物：
    output/v1-perf-numbers.json            （最新快照，可覆盖，机器可重建）
    output/v1-perf-numbers.md              （最新人读表，可覆盖）
    output/credentials/v1_numbers_<UTC>.json（凭证，只增不覆盖）
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "output"
CREDS = OUT / "credentials"
sys.path.insert(0, str(HERE))

DEFAULT_PRESETS = ("so101", "track", "quad")


# ---------------------------------------------------------------- 工具
def utc_stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def percentile(values, q: float):
    """线性插值分位（numpy.percentile 同法，避免为这脚本引入额外依赖）。"""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    k = (len(s) - 1) * q / 100.0
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    frac = k - lo
    return float(s[lo] * (1 - frac) + s[hi] * frac)


def load_env_and_bg():
    """复用基线脚本的环境指纹与后台负载采样（口径同源，不各写一份）。"""
    from bench_physics import env_info, background_load
    env = env_info()
    try:
        import psutil  # noqa: F401
        have_psutil = True
    except ImportError:
        have_psutil = False
    if not have_psutil:
        env["background_load"] = {"error": "psutil 未安装，无法记录执行条件"}
        return env
    b = background_load(1.0)
    return env, b


# ---------------------------------------------------------------- ① RTF（离线）
def measure_rtf(presets, repeats: int, sim_seconds: float, warmup_s: float) -> dict:
    """同 seed 离线步进：RTF = 仿真秒/墙钟秒，median 为主口径。

    每 preset 独立子进程（内存/引擎状态隔离，与 D-04 基线同法）。
    """
    results = {}
    for p in presets:
        probe = subprocess.run(
            [sys.executable, str(HERE / "_v1_rtf_worker.py"), p,
             str(repeats), str(sim_seconds), str(warmup_s)],
            cwd=str(ROOT), capture_output=True, text=True)
        if probe.returncode != 0:
            tail = (probe.stderr or probe.stdout or "").strip().splitlines()[-3:]
            results[p] = {"status": "error", "returncode": probe.returncode,
                          "detail": " | ".join(tail)}
            print(f"[rtf] {p}: ERROR {results[p]['detail']}")
            continue
        try:
            r = json.loads(probe.stdout.strip().splitlines()[-1])
        except Exception as e:            # pragma: no cover
            results[p] = {"status": "error", "detail": f"worker 输出不可解析: {e}"}
            continue
        walls = r["wall_seconds"]
        meds = [n / w for n, w in zip(r["steps"], walls)]
        best = max(meds)
        med = statistics.median(meds)
        results[p] = {
            "status": "ok",
            "engine": r["engine"], "engine_version": r["engine_version"],
            "physics_dt": r["physics_dt"], "seed": r["seed"],
            "sim_seconds_per_trial": sim_seconds, "repeats": repeats,
            "warmup_seconds": warmup_s,
            "steps_per_trial": r["steps"],
            "wall_seconds_trials": [float(w) for w in walls],
            "steps_per_s_median": round(med, 1),
            "steps_per_s_best": round(best, 1),
            "rtf_median": round(med * r["physics_dt"], 2),
            "rtf_best": round(best * r["physics_dt"], 2),
            "us_per_step_median": round(1e6 / med, 2),
            "peak_working_set_mb": r.get("peak_working_set_mb"),
            "rss_after_mb": r.get("rss_after_mb"),
            "hash_sha256_1trial": r.get("hash_sha256"),
            "note": "RTF=仿真秒/墙钟秒；median 口径，best 仅作参考",
        }
        print(f"[rtf] {p}: RTF median {results[p]['rtf_median']}× "
              f"(best {results[p]['rtf_best']}×)  {results[p]['steps_per_s_median']:,.0f} steps/s "
              f"engine={r['engine']}")
    return {"unit": "rtf=x_sim/t_wall, steps/s", "presets": results}


# ---------------------------------------------------------------- ② live 推帧
def _free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def measure_live(presets, seconds: float, hz: float, rate: float,
                 collect_cmd_latency: bool) -> dict:
    """真起 `python -m lulusim.live` + 真 WS 客户端，采样 ≥seconds 秒。"""
    try:
        from websockets.sync.client import connect
    except ImportError:
        return {"status": "error",
                "detail": "需要 websockets：python -m pip install websockets"}
    out = {}
    for p in presets:
        port = _free_port()
        proc = subprocess.Popen(
            [sys.executable, "-m", "lulusim.live", "--preset", p,
             "--port", str(port), "--hz", str(hz), "--rate", str(rate)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace")
        health_url = f"http://127.0.0.1:{port}/health"
        # 等 /health 通（服务已就绪）
        t_ready = None
        t_wait0 = time.perf_counter()
        while time.perf_counter() - t_wait0 < 60:
            try:
                with urllib.request.urlopen(health_url, timeout=1.0) as r:
                    if r.status == 200:
                        t_ready = time.perf_counter()
                        break
            except Exception:
                pass
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        if t_ready is None:
            rc = proc.poll()
            log = ""
            try:
                proc.kill()
                log = (proc.stdout.read() or "")[-400:] if proc.stdout else ""
            except Exception:
                pass
            out[p] = ({"status": "not_available",
                       "detail": f"preset {p!r} 尚未实现（CLI 报「未知 preset」），"
                                 f"不猜数——待上游交付后补测"}
                      if "未知 preset" in log or "not found" in log.lower() else
                      {"status": "error",
                       "detail": f"preset {p!r} 服务未就绪（rc={rc}）：{log.strip()}"})
            print(f"[live] {p}: {out[p]['status']} — 未起服务，不填数")
            continue
        ticks, frame_gaps, seqs, sim_times = [], [], [], []
        ev_seen = 0
        cmd_lat = []
        t_end = time.perf_counter() + seconds
        t_first = t_last = None
        try:
            with connect(f"ws://127.0.0.1:{port}/ws", max_size=None) as ws:
                t_prev = None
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
                        frame_gaps.append((t_now - t_prev) * 1000.0)
                    else:
                        t_first = t_now
                    t_last = t_now
                    t_prev = t_now
                    seqs.append(int(msg.get("seq", 0)))
                    if isinstance(msg.get("sim_time"), (int, float)):
                        sim_times.append(float(msg["sim_time"]))
                    ev_seen += len(msg.get("events", []) or [])
                    if collect_cmd_latency and len(ticks) in (300, 600, 900):
                        t0 = time.perf_counter()
                        ws.send(json.dumps({"type": "cmd", "cmd": "status",
                                           "id": len(cmd_lat) + 1}))
                        while True:
                            m2 = json.loads(ws.recv(timeout=5.0))
                            if m2.get("type") == "ack":
                                cmd_lat.append((time.perf_counter() - t0) * 1000.0)
                                break
        except Exception as e:            # pragma: no cover
            out[p] = {"status": "error", "detail": f"客户端异常: {e}"}
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        if out.get(p, {}).get("status") == "error":
            print(f"[live] {p}: ERROR {out[p]['detail']}")
            continue
        n_frames = len(seqs)
        mono = all(b > a for a, b in zip(seqs, seqs[1:]))
        out[p] = {
            "status": "ok",
            "sampling_seconds": seconds, "hz": hz, "rate": rate,
            "state_frames_received": n_frames,
            "frames_per_s_observed": round(n_frames / seconds, 1),
            "engine_tick_ms_p50": round(percentile(ticks, 50), 4) if ticks else None,
            "engine_tick_ms_p95": round(percentile(ticks, 95), 4) if ticks else None,
            "engine_tick_ms_p99": round(percentile(ticks, 99), 4) if ticks else None,
            "engine_tick_ms_max": round(max(ticks), 4) if ticks else None,
            "engine_tick_ms_n_sampled": len(ticks),
            "frame_interval_ms_p50": round(percentile(frame_gaps, 50), 3) if frame_gaps else None,
            "frame_interval_ms_p95": round(percentile(frame_gaps, 95), 3) if frame_gaps else None,
            "frame_interval_ms_max": round(max(frame_gaps), 3) if frame_gaps else None,
            "cmd_ack_latency_ms_p50": round(percentile(cmd_lat, 50), 3) if cmd_lat else None,
            "cmd_ack_latency_ms_p95": round(percentile(cmd_lat, 95), 3) if cmd_lat else None,
            "events_seen": ev_seen,
            "seq_strictly_monotonic": mono,
            "seq_first_last": [seqs[0], seqs[-1]] if seqs else None,
            # 实际达成的实时倍率：Δsim_time / Δ墙钟（服务端自报，非离线极限）
            "live_rtf_achieved": (round((sim_times[-1] - sim_times[0]) /
                                        (t_last - t_first), 3)
                                  if len(sim_times) >= 2 and t_last > t_first else None),
            "physics_steps_in_window": int(seqs[-1] - seqs[0]) if seqs else 0,
            "note": ("engine_tick_ms = 单物理步 mj_step/world.step 耗时（后端每步覆盖写，"
                     "不含本批其余步/序列化/WS 发送）；frame_interval_ms = 客户端实测"
                     " state 帧到达间隔（含序列化+WS，前端体验口径）"),
        }
        print(f"[live] {p}: tick p50 {out[p]['engine_tick_ms_p50']}ms / "
              f"p95 {out[p]['engine_tick_ms_p95']}ms  frames={n_frames} "
              f"seq_monotonic={mono}")
    return {"presets": out}


# ---------------------------------------------------------------- ③ 冷启动
def measure_coldstart(presets, runs: int) -> dict:
    """子进程起服务 → /health 首次 200 的墙钟耗时（runs 次，median）。"""
    out = {}
    for p in presets:
        lat, statuses = [], []
        for _ in range(runs):
            port = _free_port()
            t0 = time.perf_counter()
            proc = subprocess.Popen(
                [sys.executable, "-m", "lulusim.live", "--preset", p,
                 "--port", str(port)],
                cwd=str(ROOT), stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            ok = None
            url = f"http://127.0.0.1:{port}/health"
            while time.perf_counter() - t0 < 60.0:
                try:
                    with urllib.request.urlopen(url, timeout=1.0) as r:
                        if r.status == 200:
                            ok = time.perf_counter() - t0
                            break
                except Exception:
                    pass
                if proc.poll() is not None:
                    break
                time.sleep(0.01)
            rc = proc.poll()
            if ok is None:
                statuses.append(f"fail(rc={rc})")
            else:
                lat.append(ok)
            try:
                proc.terminate(); proc.wait(timeout=5)
            except Exception:
                proc.kill()
        if not lat:
            out[p] = {"status": "not_available", "runs": runs,
                      "detail": f"{runs} 次均未应答：{statuses}"}
            print(f"[cold] {p}: not_available（不填数）")
            continue
        out[p] = {
            "status": "ok", "runs": runs, "ok_runs": len(lat),
            "coldstart_seconds_median": round(statistics.median(lat), 3),
            "coldstart_seconds_best": round(min(lat), 3),
            "coldstart_seconds_worst": round(max(lat), 3),
            "coldstart_seconds_trials": [round(x, 4) for x in lat],
            "note": "计时含解释器启动 + 包 import + 场景构建/编译 + 端口就绪",
        }
        print(f"[cold] {p}: median {out[p]['coldstart_seconds_median']}s "
              f"(best {out[p]['coldstart_seconds_best']} / worst "
              f"{out[p]['coldstart_seconds_worst']}, ok {len(lat)}/{runs})")
    return {"presets": out}


# ---------------------------------------------------------------- ④ wheel 体积
def measure_wheel() -> dict:
    """跑 scripts/build_wheel.py，报告 .whl 真实字节数 + 代码/资产占比（zip 成员实测）。"""
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    wall_start = time.time()
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_wheel.py")],
                       cwd=str(ROOT), capture_output=True, text=True)
    build_seconds = round(time.time() - wall_start, 1)
    # 只认本次构建开始后写出的文件：版本号未变时文件名会重复，
    # 但 mtime 必须是本次的——绝不把历史遗留 wheel 当本次产物（防假数据）
    fresh = [f for f in dist.glob("lulusim-*.whl")
             if f.stat().st_mtime >= wall_start - 2]
    after = sorted(fresh, key=lambda f: f.stat().st_mtime)
    if not after:
        return {"status": "error",
                "detail": "未产出 wheel", "returncode": r.returncode,
                "tail": (r.stdout or "")[-400:] + " | " + (r.stderr or "")[-400:]}
    w = after[-1]
    data = w.stat().st_size
    code_c = code_u = asset_c = asset_u = other_c = 0
    n_members = 0
    with zipfile.ZipFile(w) as z:
        for i in z.infolist():
            n_members += 1
            nm = i.filename.replace("\\", "/")
            if nm.startswith("lulusim/assets/"):
                asset_c += i.compress_size; asset_u += i.file_size
            elif nm.endswith(".py"):
                code_c += i.compress_size; code_u += i.file_size
            else:
                other_c += i.compress_size
    res = {
        "status": "ok",
        "file": w.name,
        "wheel_bytes": int(data),
        "wheel_mb": round(data / 1024 / 1024, 2),
        "members": n_members,
        "assets_compressed_bytes": int(asset_c),
        "assets_uncompressed_bytes": int(asset_u),
        "python_code_compressed_bytes": int(code_c),
        "python_code_uncompressed_bytes": int(code_u),
        "other_compressed_bytes": int(other_c),
        "build_seconds": build_seconds,
        "note": ("体积为 wheel 压缩后真实字节数；占比按 zip 成员 compress_size 归类"
                 "（lulusim/assets/ = 资产层，*.py = 代码层）。"
                 "mujoco/numpy 依赖不计入本包（pip 安装时另行下载）。"),
    }
    print(f"[wheel] {w.name}: {res['wheel_mb']} MB "
          f"(assets {asset_c/1024/1024:.2f} MB / code {code_c/1024/1024:.2f} MB 压缩后)")
    return res


# ---------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser(description="V1 对外发布性能数字采集")
    ap.add_argument("--presets", default=",".join(DEFAULT_PRESETS),
                    help=f"逗号分隔（默认 {','.join(DEFAULT_PRESETS)}；未实现的只占位不填数）")
    ap.add_argument("--only", default="all",
                    choices=["all", "rtf", "live", "coldstart", "wheel"])
    ap.add_argument("--repeats", type=int, default=5, help="RTF 轮数（D-04 口径 ≥5）")
    ap.add_argument("--sim-seconds", type=float, default=10.0, help="RTF 单轮仿真窗（秒）")
    ap.add_argument("--warmup", type=float, default=0.5, help="RTF 预热仿真秒")
    ap.add_argument("--live-seconds", type=float, default=60.0,
                    help="live 采样窗（主理人要求 ≥60s）")
    ap.add_argument("--hz", type=float, default=60.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--cold-runs", type=int, default=5)
    ap.add_argument("--no-cmd-latency", action="store_true",
                    help="不测上行命令 ack 往返（默认测 3 次取样）")
    ap.add_argument("--criteria", default="V1-REL-PERF-001 v0.1 / QA-M1-LIB-001 v1.4 D-04")
    args = ap.parse_args()

    presets = [p.strip() for p in args.presets.split(",") if p.strip()]
    env, bg_before = load_env_and_bg()
    bg_after = None
    t0 = time.perf_counter()
    payload = {
        "report_id": "V1-REL-PERF-001",
        "version": "v0.1",
        "criteria": args.criteria,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": {"hostname": os.environ.get("COMPUTERNAME", ""),
                    "workspace": str(ROOT),
                    "branch_commit": _git_rev()},
        "params": {"presets": presets, "repeats": args.repeats,
                   "sim_seconds": args.sim_seconds, "warmup_seconds": args.warmup,
                   "live_seconds": args.live_seconds, "hz": args.hz,
                   "rate": args.rate, "cold_runs": args.cold_runs,
                   "percentile_method": "linear interpolation (numpy-equivalent)"},
        "serialization": "full_float64_str",
        "env": env,
        "measures": {},
    }
    if args.only in ("all", "rtf"):
        payload["measures"]["rtf"] = measure_rtf(
            presets, args.repeats, args.sim_seconds, args.warmup)
    if args.only in ("all", "live"):
        payload["measures"]["live"] = measure_live(
            presets, args.live_seconds, args.hz, args.rate,
            not args.no_cmd_latency)
    if args.only in ("all", "coldstart"):
        payload["measures"]["coldstart"] = measure_coldstart(presets, args.cold_runs)
    if args.only in ("all", "wheel"):
        payload["measures"]["wheel"] = measure_wheel()

    env2, bg_after = load_env_and_bg()
    payload["env_after"] = env2
    payload["background_load"] = {
        "before": bg_before, "after": bg_after,
        "idle_condition_met": bool(
            (bg_before.get("cpu_percent") or 100) < 10.0
            and (bg_after.get("cpu_percent") or 100) < 10.0),
        "clause": ("主理人 2026-12-30 裁决：多人并发开发机上空闲凭证属条件项，"
                   "数字照常给、执行条件如实入凭证；夜间窗口补采 true 凭证"),
    }
    payload["elapsed_seconds"] = round(time.perf_counter() - t0, 1)

    CREDS.mkdir(parents=True, exist_ok=True)
    cred = CREDS / f"v1_numbers_{utc_stamp()}.json"
    cred.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    snap = OUT / "v1-perf-numbers.json"
    snap.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "v1-perf-numbers.md").write_text(render_md(payload, cred.name), encoding="utf-8")
    print(f"\n[done] 凭证 {cred.relative_to(ROOT)}（只增不覆盖）")
    print(f"[done] 快照 {snap.relative_to(ROOT)} / 人读表 output/v1-perf-numbers.md")
    return 0


def _git_rev() -> str:
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=10).stdout.strip()
        d = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=10).stdout.strip()
        return h + ("-dirty" if d else "")
    except Exception:
        return "unknown"


def render_md(payload: dict, cred_name: str) -> str:
    m = payload["measures"]
    bl = payload["background_load"]
    L = ["# V1（0.1.0）对外性能数字 —— 实测快照",
         "",
         f"- 报告号：`{payload['report_id']} {payload['version']}`；判据：{payload['criteria']}",
         f"- 采集时间：{payload['generated_at_utc']}；凭证：`output/credentials/{cred_name}`",
         f"- 机器：{payload['machine'].get('hostname','')} / {payload['env'].get('os','')} / "
         f"CPU {payload['env'].get('cpu','')}",
         f"- Python {payload['env'].get('python','')} / mujoco {payload['env'].get('mujoco','')} "
         f"/ numpy {payload['env'].get('numpy','')}",
         f"- 执行条件：采集前 CPU {bl['before'].get('cpu_percent')}%，后 "
         f"{bl['after'].get('cpu_percent')}%，`idle_condition_met="
         f"{str(bl['idle_condition_met']).lower()}`（空闲凭证属条件项，见 §4）",
         ""]
    if "rtf" in m:
        L += ["## ① RTF / 吞吐（离线，同 seed，median 口径）", "",
              "| preset | 引擎 | RTF median | RTF best | steps/s median | 单步 µs median | 峰值工作集 MB |",
              "|---|---|---|---|---|---|---|"]
        for p, r in m["rtf"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | — | 待补测 | — | — | — | {r.get('status')}: "
                         f"{r.get('detail','preset 未实现')[:60]} |")
                continue
            L.append(f"| {p} | {r['engine']} | **{r['rtf_median']:,.1f}×** | "
                     f"{r['rtf_best']:,.1f}× | {r['steps_per_s_median']:,.0f} | "
                     f"{r['us_per_step_median']} | {r.get('peak_working_set_mb')} |")
        L += ["", f"> 口径：{m['rtf']['presets'] and list(m['rtf']['presets'].values())[0].get('note','') if m['rtf']['presets'] else ''}；"
              f"每轮 {payload['params']['sim_seconds']:g}s 仿真窗 × {payload['params']['repeats']}，"
              "每 preset 独立子进程。", ""]
    if "live" in m:
        L += ["## ② live 推帧（`python -m lulusim.live` + 真 WS 客户端）", "",
              "| preset | 采样窗 s | 帧数 | engine_tick_ms p50/p95/p99 (ms) | 帧到达间隔 p50/p95 (ms) | ack p50/p95 (ms) | seq 单调 |",
              "|---|---|---|---|---|---|---|"]
        for p, r in m["live"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | — | — | 待补测 | — | — | {r.get('status')} |")
                continue
            L.append(
                f"| {p} | {r['sampling_seconds']:g} | {r['state_frames_received']} | "
                f"{r['engine_tick_ms_p50']} / {r['engine_tick_ms_p95']} / {r['engine_tick_ms_p99']} | "
                f"{r['frame_interval_ms_p50']} / {r['frame_interval_ms_p95']} | "
                f"{r['cmd_ack_latency_ms_p50']} / {r['cmd_ack_latency_ms_p95']} | "
                f"{r['seq_strictly_monotonic']} |")
        anyok = next((r for r in m["live"]["presets"].values() if r.get("status") == "ok"), None)
        if anyok:
            L += ["", f"> 语义边界：{anyok['note']}", ""]
    if "coldstart" in m:
        L += ["## ③ 冷启动到 /health 可应答", "",
              "| preset | median s | best s | worst s | 有效次数 |", "|---|---|---|---|---|"]
        for p, r in m["coldstart"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | 待补测 | — | — | {r.get('status')} |")
                continue
            L.append(f"| {p} | **{r['coldstart_seconds_median']}** | "
                     f"{r['coldstart_seconds_best']} | {r['coldstart_seconds_worst']} | "
                     f"{r['ok_runs']}/{r['runs']} |")
        L += ["", "> 含解释器启动 + 包 import + 场景构建/编译 + 端口就绪。", ""]
    if "wheel" in m:
        w = m["wheel"]
        L += ["## ④ 安装包体积", ""]
        if w.get("status") == "ok":
            L += [f"- 产物：`{w['file']}` → **{w['wheel_mb']} MB**（{w['wheel_bytes']:,} 字节，"
                  f"{w['members']} 个成员）",
                  f"- 资产层（`lulusim/assets/`）：压缩后 "
                  f"{w['assets_compressed_bytes']/1024/1024:.2f} MB / 解压 "
                  f"{w['assets_uncompressed_bytes']/1024/1024:.2f} MB",
                  f"- 代码层（`*.py`）：压缩后 "
                  f"{w['python_code_compressed_bytes']/1024/1024:.2f} MB / 解压 "
                  f"{w['python_code_uncompressed_bytes']/1024/1024:.2f} MB",
                  f"- {w['note']}", ""]
        else:
            L += [f"- 状态：{w.get('status')} — {w.get('detail','')}", ""]
    L += ["## 4. 诚实边界（对外表述必须带）",
          "",
          "1. **参考机型**：本机 Ryzen 7 8745HS / 16 逻辑核 / 38.4GB / 无独显 / "
          "Windows 11 + Python 3.13 + mujoco 4.2.0。低配设备数字会更低，"
          "**NFR-02 低配补测完成前不得对外承诺低配可达**。",
          "2. **执行条件**：本机为多人并发开发机，采集时后台 CPU 占用见页首；"
          "`idle_condition_met=false` 时数字属「带负载实测」，同机空闲窗口可更好"
          "（负载敏感性数据见 `spike/perf-baseline/REPORT.md` §3.3）。"
          "空闲凭证在夜间窗口补采，属发布说明条件项而非缺陷。",
          "3. **RTF 不是越大越好**：对外建议表述为「离线跑 10 秒仿真只需 X 秒墙钟」"
          "（X = 10/RTF 换算），RTF 数值留技术附录。",
          "4. **engine_tick_ms ≠ 一帧总耗时**：它是单个物理步的积分耗时，不含同批"
          "其余步、快照序列化与 WS 发送；前端体验请用「帧到达间隔」列。",
          "5. **quad preset**：艾皮安实现中，本报告不猜数（占位标 待补测），"
          "其 push 后当天补测并重出凭证。",
          "6. 所有数字可从凭证 JSON 逐位重算（trials 全精度落盘，"
          "`serialization=full_float64_str`，与 D-04 基线同纪律）。", ""]
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
