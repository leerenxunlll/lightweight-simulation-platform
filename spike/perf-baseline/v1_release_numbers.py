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
import hashlib
import json
import os
import re
import shutil
import statistics
import datetime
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


# ------------------------------------------------- ⓪ 采集前置：资产面一致性
_PRESETS_CACHE: list[str] | None = None


def available_presets() -> list[str]:
    """读 lulusim.live.PRESETS，作为「未交付 / 我这侧故障」的唯一判据。

    必须走**子进程 + cwd=ROOT**：本脚本自己以 `python spike/perf-baseline/
    v1_release_numbers.py` 启动时 sys.path[0] 是脚本目录而不是仓库根，直接
    `from lulusim.live import PRESETS` 会 ModuleNotFoundError（第一版就栽在
    这里：整轮采集刷了四遍「读取 PRESETS 失败」，凭证 presets_declared 落成
    空数组，等于分类器白修）。子进程 cwd=ROOT 与所有被测 worker 同一路径解析
    方式，判定才和被测对象的真实名单一致。结果缓存（名单一轮内不会变）。
    """
    global _PRESETS_CACHE
    if _PRESETS_CACHE is not None:
        return _PRESETS_CACHE
    r = subprocess.run(
        [sys.executable, "-c",
         "import sys;sys.path.insert(0,r'"+str(ROOT)+"');"
         "from lulusim.live import PRESETS;print(list(PRESETS))"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        print(f"[warn] 读取 PRESETS 失败（preset 存在性将无法判定）："
              f"{(r.stderr or '').strip().splitlines()[-1:]}")
        return []
    try:
        _PRESETS_CACHE = list(eval(r.stdout.strip().splitlines()[-1]))
    except Exception:                     # pragma: no cover
        return []
    return _PRESETS_CACHE


def classify_absent(preset: str, known: list[str] | None = None) -> tuple[str, str]:
    """preset 跑不起来时，判 not_available / error —— 唯一依据是 PRESETS 名单。

    教训：关键词猜「未实现」会误指控上游。quad 已交付，只因我包内 assets/
    是过期 build 产物而起不来时，凭证写的是「preset 尚未实现，待上游交付后
    补测」——同一轮 attribution 又跑通了，自相矛盾还冤枉同事。
    """
    kn = available_presets() if known is None else known
    if not kn:
        return ("error", f"读不到 lulusim.live.PRESETS 名单，无法判定 {preset!r} "
                         f"是未交付还是故障，按 error 处理（不得声称未交付）")
    if preset not in kn:
        return ("not_available",
                f"preset {preset!r} 不在 lulusim.live.PRESETS（实测名单 {kn}）"
                f"——确属未交付，不猜数，待上游交付后补测")
    return ("error",
            f"preset {preset!r} **已在 PRESETS 名单里**（上游已交付），本次跑不起来"
            f"是我这侧环境/资产/服务问题，**不得记 not_available**")


def preflight_assets() -> dict:
    """把仓库根 assets/ 同步到包内 lulusim/assets/，并记录同步前状态。

    为什么必须有（我自己踩出来的坑）：`lulusim/assets/` 是 **build 产物**
    （gitignore，由 scripts/build_wheel.py 拷入）。第一次带 quad 采集时，
    rtf/live/coldstart 三项把 quad 判成「preset 未实现」，而同一次运行里
    **排在 wheel 之后**的 attribution 却跑通了——因为 measure_wheel() 触发
    build 顺手把 quad_platform.xml 拷进了包里。也就是说同一张凭证里，前后
    用的是**两份不同的代码/资产状态**，前面的 not_available 是对上游的
    **误指控**。所以测量开始前必须先把资产面拉齐到被测版本，并把"同步前
    缺了什么"如实记进凭证。
    """
    src = ROOT / "assets"
    dst = ROOT / "lulusim" / "assets"
    before, synced = [], []
    if not src.exists():
        return {"status": "warn", "detail": f"源资产目录不存在 {src}"}
    dst.mkdir(parents=True, exist_ok=True)
    for xml in sorted(src.glob("*_platform.xml")):
        target = dst / xml.name
        same = (target.exists()
                and target.read_bytes() == xml.read_bytes())
        if not same:
            before.append(xml.name)
            shutil.copy2(xml, target)
            synced.append(xml.name)
    vend_src, vend_dst = src / "vendor", dst / "vendor"
    if vend_src.exists() and not vend_dst.exists():
        before.append("vendor/")
        shutil.copytree(vend_src, vend_dst, dirs_exist_ok=True)
        synced.append("vendor/")
    return {"status": "ok", "dst": str(dst),
            "missing_before_sync": before, "synced": synced,
            "note": ("lulusim/assets/ 是 build 产物（gitignore）；测量前拉齐到"
                     "被测版本，避免同一次运行前后资产状态不一致")}


# ---------------------------------------------------------------- ① RTF（离线）
RTF_METHOD_VERSION = "v2-wall-target"     # v1 = 固定 10s 仿真窗（快场景墙钟仅
#                                          13–19ms，落在自家 §2.3 判定的噪声区）


def measure_rtf(presets, repeats: int, min_sim_seconds: float,
                wall_target: float) -> dict:
    """同 seed 离线步进：RTF = 仿真秒/墙钟秒，median 为主口径。

    每 preset 独立子进程（内存/引擎状态隔离，与 D-04 基线同法）。
    **每轮墙钟目标 ≥ wall_target 秒**（v2 方法修正，见 _v1_rtf_worker 文档）：
    RTF 是比值与步数无关，拉长窗口只降 OS 调度噪声、不改变定义。
    """
    results = {}
    for p in presets:
        probe = subprocess.run(
            [sys.executable, str(HERE / "_v1_rtf_worker.py"), p,
             str(repeats), str(min_sim_seconds), str(wall_target)],
            cwd=str(ROOT), capture_output=True, text=True)
        if probe.returncode != 0:
            tail = (probe.stderr or probe.stdout or "").strip().splitlines()[-3:]
            detail = " | ".join(tail)
            # 判「未交付」还是「我这侧跑不起来」，**只以 lulusim.live.PRESETS
            # 为准**，绝不靠报错关键词猜。第一版把 worker 的「构建失败」也算进
            # unknown，于是 quad 已交付、只因我包内资产目录是过期 build 产物而
            # 起不来时，凭证写下的是「preset 尚未实现（PRESETS 未收录），待上游
            # 交付后补测」——**对上游的误指控**，而且同一次运行里 attribution
            # 又跑通了，自相矛盾。误指控同事比少测一行严重得多。
            known = available_presets()
            declared = p in known if known else None
            if declared is False:
                results[p] = {"status": "not_available",
                              "returncode": probe.returncode,
                              "preset_declared": False,
                              "detail": f"preset {p!r} 不在 lulusim.live.PRESETS"
                                        f"（实测名单 {known}）——未交付，不猜数，"
                                        f"待上游交付后补测"}
            elif declared is None:
                results[p] = {"status": "error", "returncode": probe.returncode,
                              "preset_declared": None,
                              "detail": "读不到 PRESETS 名单，无法判定未交付/故障，"
                                        f"按 error 处理：{detail}"}
            else:
                results[p] = {"status": "error", "returncode": probe.returncode,
                              "preset_declared": True,
                              "detail": (f"preset {p!r} **已在 PRESETS 里**（已交付），"
                                         f"本次跑不起来是我这侧环境/资产问题，"
                                         f"不得记 not_available：{detail}")}
            print(f"[rtf] {p}: {results[p]['status']}（不填数）— "
                  f"{results[p]['detail'][:90]}")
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
        spread_pct = round((max(meds) - min(meds)) / med * 100, 1)
        results[p] = {
            "status": "ok",
            "engine": r["engine"], "engine_version": r["engine_version"],
            "physics_dt": r["physics_dt"], "seed": r["seed"],
            "method_version": RTF_METHOD_VERSION,
            "steps_per_trial": r["steps"],
            "sim_seconds_per_trial": r["sim_seconds_per_trial"],
            "wall_target_seconds": r["wall_target_seconds"],
            "min_sim_seconds": r["min_sim_seconds"],
            "probe_rate": r["probe_rate"],
            "calib_rate": r.get("calib_rate"),
            "wall_target_met": r.get("wall_target_met"),
            "wall_target_miss_by": r.get("wall_target_miss_by"),
            "repeats": repeats,
            "wall_seconds_trials": [float(w) for w in walls],
            "wall_seconds_trials_min": round(min(walls), 4),
            "steps_per_s_median": round(med, 1),
            "steps_per_s_best": round(best, 1),
            "rtf_median": round(med * r["physics_dt"], 2),
            "rtf_best": round(best * r["physics_dt"], 2),
            "rtf_spread_pct": spread_pct,
            "rtf_trials": [round(m * r["physics_dt"], 2) for m in meds],
            "us_per_step_median": round(1e6 / med, 2),
            "peak_working_set_mb": r.get("peak_working_set_mb"),
            "rss_after_mb": r.get("rss_after_mb"),
            "hash_sha256_1trial": r.get("hash_sha256"),
            "note": ("RTF=仿真秒/墙钟秒；median 为主口径，best 仅作参考。"
                     f"每轮墙钟 {min(walls):.2f}–{max(walls):.2f}s"
                     + (f"（未达 {wall_target:g}s 目标，差 "
                        f"{r.get('wall_target_miss_by')}s，噪声偏大）"
                        if not r.get("wall_target_met") else
                        f"（≥{wall_target:g}s 目标达标）")
                     + f" 轮间波动 {spread_pct}%。"
                     "代表长时间连续步进的稳态吞吐，非「跑 10 秒任务」的单次耗时"),
        }
        print(f"[rtf] {p}: RTF median {results[p]['rtf_median']}× "
              f"(best {results[p]['rtf_best']}×)  {results[p]['steps_per_s_median']:,.0f} steps/s "
              f"engine={r['engine']}  轮墙钟 {min(walls):.2f}-{max(walls):.2f}s")
    return {"unit": "rtf=x_sim/t_wall, steps/s",
            "method_version": RTF_METHOD_VERSION, "presets": results}


# ---------------------------------------------------------------- ② live 推帧
def _free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def measure_live(presets, seconds: float, hz: float, rate: float,
                 collect_cmd_latency: bool, keep_samples: bool = False) -> dict:
    """真起 `python -m lulusim.live` + 真 WS 客户端，采样 ≥seconds 秒。"""
    try:
        from websockets.sync.client import connect
    except ImportError:
        return {"status": "error",
                "detail": "需要 websockets：python -m pip install websockets"}
    out = {}
    known = available_presets()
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
            st, why = classify_absent(p, known)
            out[p] = {"status": st, "preset_declared": p in known if known else None,
                      "detail": (f"{why}；服务日志（rc={rc}）：{log.strip()[-300:]}"
                                 if st == "error" else why)}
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
            # 严过关口径④「凭证可独立重算」：分位数本身不可重算，
            # 故 --keep-samples 时把原始数组全精度落盘（约 +180KB/场景）。
            "samples_kept": bool(keep_samples),
            **({"engine_tick_ms_samples": [float(x) for x in ticks],
                "frame_interval_ms_samples": [float(x) for x in frame_gaps],
                "cmd_ack_latency_ms_samples": [float(x) for x in cmd_lat]}
               if keep_samples else {}),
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
    known = available_presets()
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
            st, why = classify_absent(p, known)
            out[p] = {"status": st, "runs": runs,
                      "detail": f"{why}；{runs} 次均未应答：{statuses}"}
            print(f"[cold] {p}: {st}（不填数）")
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


# ---------------------------------------------------------------- ⑤ 分层归因
def measure_attribution(presets, steps: int, small: int, repeats: int) -> dict:
    """跑 attribute_rtf.py，把 A/B/C/D/E 五层耗时原文入凭证（可复核，不摘录改写）。

    为什么要这层：对外只报 RTF 会被追问「so101 为什么比 track 慢 10 倍」，
    分层数据才能说明那是**接触求解的物理成本**（A 段就已 44µs/步），
    而不是平台拖慢；同时 B vs E 给出 live 取帧的真实余量。
    """
    out = {}
    known = available_presets()
    for p in presets:
        r = subprocess.run(
            [sys.executable, str(HERE / "attribute_rtf.py"), p,
             "--steps", str(steps), "--small", str(small),
             "--repeats", str(repeats)],
            cwd=str(ROOT), capture_output=True, text=True)
        txt = (r.stdout or "").strip()
        if r.returncode != 0 or not txt:
            st, why = classify_absent(p, known)
            out[p] = {"status": st,
                      "detail": f"{why}：" + ((r.stderr or txt or "")[-300:].strip()
                                              or "无输出")}
            print(f"[attr] {p}: {out[p]['status']}")
            continue
        out[p] = {"status": "ok", "raw_output": txt,
                  "stderr_tail": (r.stderr or "")[-200:].strip()}
        print(f"[attr] {p}: 五层归因已入凭证（{len(txt.splitlines())} 行）")
    return {"presets": out,
            "note": "原始 stdout 全文入档，报告引用不作二次加工"}


# ---------------------------------------------------------------- ⑥ 跨轮核对
def _collect_window(d: dict, cred_name: str = ""):
    """采集窗 = [generated_at, generated_at + elapsed]（终点再与文件名戳取较大者）。

    **这里我一度把自己改错过一次，记录以免重犯**：我怀疑 generated_at 是
    落盘时刻（终点）而非起点，动手把锚点改成 [gen − elapsed, gen]，跑出来
    作废名单从 7 张变 10 张、还"发现"对外 p99 出处 114323Z 是脏样本。拿凭证
    实证后确认那个改动是错的：`generated_at_utc` 写在 payload 构造处
    （main 里 `t0 = perf_counter()` 之后、各项测量**之前**），文件名戳才是
    落盘时刻——15 张凭证逐张 `文件名 − generated_at ≈ elapsed`
    （如 114323Z：gen 11:39:46、名 11:43:23、Δ217s、elapsed 216.2s），
    所以起点就是 generated_at。按错误锚点算出的 3 张"新增重叠"全是
    把窗口往过去平移 elapsed 秒造成的**假阳性**，反而会把没问题的轮次误杀。
    结论：正确判据是 [gen, gen + elapsed]；文件名戳作为落盘终点参与取大，
    让 elapsed 未覆盖的聚合/写盘时间也算进窗口（宁可保守误废，不可漏废）。
    """
    g, el = d.get("generated_at_utc"), d.get("elapsed_seconds")
    if not g:
        return None
    try:
        a = datetime.datetime.strptime(g, "%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None
    b = a + datetime.timedelta(seconds=float(el or 0))
    m = re.search(r"T(\d{8})Z", cred_name or "")
    if m:                               # 文件名戳 = 落盘时刻（与 gen 同日才有意义）
        try:
            nm = datetime.datetime.strptime(
                a.strftime("%Y%m%d") + m.group(1), "%Y%m%d%H%M%S")
            if nm > b:
                b = nm
        except Exception:
            pass
    return (a, b)


def overlapping_credentials() -> dict:
    """扫全部凭证，返回采集窗**与别的运行重叠**的凭证名 -> 与之重叠的对象。

    为什么必须是全局判据（不是每个 preset 各算一遍）：重叠的成因是"我同时
    跑了两个收集器"，它污染的是**整台机器的墙钟**，因此该凭证里 RTF、live
    分位、冷启动**全部**不可信，必须整张作废，不能只废 RTF 那一行。
    成因记录：前台运行被 hook 取消时脚本其实仍在后台跑完，我误判失败又起
    一次，导致两轮采集时间窗重叠——RTF 分母是墙钟秒，两个收集器互相抢 CPU
    时，数字测量的不再是机器而是我自己。
    """
    if not CREDS.exists():
        return {}
    items = []
    for f in sorted(CREDS.glob("v1_numbers_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        w = _collect_window(d, f.name)
        if w:
            items.append((f.name, w))
    out = {}
    for i, (n1, w1) in enumerate(items):
        for n2, w2 in items[i + 1:]:
            if not (w1[1] < w2[0] or w1[0] > w2[1]):
                out.setdefault(n1, set()).add(n2)
                out.setdefault(n2, set()).add(n1)
    return {k: sorted(v) for k, v in out.items()}


def coldstart_history(overlaps: dict) -> dict:
    """跨凭证汇总冷启动 median，用于披露**双峰**而非只报单次中位数。

    实测事实：so101 在 10 张凭证上是 2.078–2.092s，另两张是 2.581/2.589s，
    且单张内部 trial 极紧（±0.01s）——不是噪声，是**离散跳档**（trial 值
    落在 ≈1.55 / ≈2.07 / ≈2.58 三档，间距 ~0.515s）。同一份代码在隔离复测
    里又能跑出 2.18–2.25s，说明跳档由机器状态（import/资产读取的缓存冷热、
    并发代理、杀软扫描）决定，不是场景编译成本回归。
    因此冷启动对外**必须给区间 + 档位说明**，只报单次 median 会被复跑打脸。
    """
    per = {}
    for f in sorted(CREDS.glob("v1_numbers_*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        cs = ((d.get("measures") or {}).get("coldstart") or {}).get("presets") or {}
        for p, r in cs.items():
            if r.get("status") != "ok":
                continue
            per.setdefault(p, []).append({
                "credential": f.name,
                "median_seconds": r.get("coldstart_seconds_median"),
                "best_seconds": r.get("coldstart_seconds_best"),
                "trials": r.get("coldstart_seconds_trials"),
                "collected_at_utc": d.get("generated_at_utc"),
                "self_concurrent": f.name in overlaps,
                "overlap_with": overlaps.get(f.name, []),
            })
    out = {}
    for p, rows in per.items():
        valid = [r for r in rows if not r["self_concurrent"]]
        meds = [r["median_seconds"] for r in valid if r["median_seconds"]]
        all_trials = sorted(t for r in valid for t in (r["trials"] or []))
        out[p] = {
            "runs": len(rows), "valid_runs": len(valid),
            "medians": meds,
            "typical_seconds": round(min(meds), 3) if meds else None,
            "worst_seconds": round(max(meds), 3) if meds else None,
            "trial_levels_s": [round(x, 3) for x in all_trials],
            "detail": rows,
        }
    return {"presets": out,
            "note": ("冷启动对外值给区间不给单点：`typical`=各有效轮 median 的"
                     "最低值（≈热缓存常态），`worst`=最高值（≈冷缓存/并发档）；"
                     "trial 呈 ~0.515s 离散档位，同码复测落在不同档，属机器状态"
                     "差异而非代码回归。自并发轮次整张作废（见 rule）。")}


def cross_run_summary(current: dict) -> dict:
    """扫本目录全部 v1 凭证，对每个 preset 汇总多次独立采集的 RTF median。

    为什么必须有：同机同场景**跨轮**采集本身有波动（实测 track 两轮 722× / 598×，
    差 17%）。对外引用单一数字会被复跑打脸。按 QA-M1-LIB-001 v1.4 口径⑧
    （v1.7 errata：取较低值的作用是**防基线跨轮波动造成假告警**，不是「更严格」
    一侧，故不再称保守值），D-04 参照值 = 各轮 median 的**较低值**，并把区间摊开。

    这是**纯聚合**（数据源=磁盘凭证），不是新测量；故 --only crossrun 时
    不产新凭证，只重建快照与人读表。
    """
    if not CREDS.exists():
        return {"presets": {}, "note": "无历史凭证可汇总"}
    acc = {}
    skipped_other = {}          # 方法版本不同的样本：只记录，绝不混池
    overlaps = overlapping_credentials()
    for f in sorted(CREDS.glob("v1_numbers_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        rtf = ((d.get("measures") or {}).get("rtf") or {}).get("presets") or {}
        for p, r in rtf.items():
            if r.get("status") != "ok":
                continue
            mv = r.get("method_version")
            if mv != RTF_METHOD_VERSION:
                # v1（固定仿真窗）与 v2（墙钟目标）不是同分布：前者 track 单轮
                # 墙钟仅 13–19ms，被 OS 调度噪声主导。跨轮聚合必须按方法版本
                # 切分，否则"外部引用值 = 各轮较低值"会被废弃方法拖偏。
                skipped_other.setdefault(p, []).append({
                    "credential": f.name, "rtf_median": r.get("rtf_median"),
                    "method_version": mv or "v1-fixed-window(未标注)",
                    "reason": "方法版本与当前不一致，仅作方法演进证据，不参与聚合"})
                continue
            acc.setdefault(p, []).append({
                "credential": f.name,
                "rtf_median": r.get("rtf_median"),
                "method_version": mv,
                "wall_target_met": r.get("wall_target_met"),
                "steps_per_s_median": r.get("steps_per_s_median"),
                # 采集窗口——用于判「自并发」作废（见下方 overlap 规则）
                "collected_at_utc": d.get("generated_at_utc"),
                "elapsed_seconds": d.get("elapsed_seconds"),
                "cpu_before": ((d.get("background_load") or {}).get("before") or {})
                              .get("cpu_percent"),
                "cpu_after": ((d.get("background_load") or {}).get("after") or {})
                             .get("cpu_percent"),
                "idle": (d.get("background_load") or {}).get("idle_condition_met"),
            })
    out = {}
    for p, rows in acc.items():
        vals = [r["rtf_median"] for r in rows if r.get("rtf_median")]
        if not vals:
            continue
        # 口径⑫（严过关 v1.7 选 A）：background_load 差 <15pp 才视为可比。
        # idle_condition_met 只作**正式基线重采**要求，不是本聚合门槛（已确认
        # 接受），所以非空闲样本允许进池，但彼此负载量级必须可比。
        #
        # 判定不按"全池极差"一刀切：本机是多人并发开发机，长跑轮次里负载会漂
        # （实测第 4 轮跑到 40→71%，与前三轮均值差 21pp）。若整池判待验证，
        # 等于把三轮互相可比的可用数据一起作废。故按负载均值**贪心聚簇**，
        # 取最大可比簇作为引用池，簇外样本记入 excluded_by_load 并写明理由——
        # 既不假装可比，也不因个别轮次漂移把整批作废。
        # **自并发作废规则（客观、与数值无关，先判后聚）**：RTF 的分母是墙钟
        # 秒；若两次采集的时间窗重叠（同一台机器上两个收集器抢 CPU），这段墙钟
        # 里混进了**我自己的另一个采集进程**的负载，这个数字不再测量机器能力，
        # 属无效样本，不是「波动大」。判据只用 generated_at + elapsed 的区间
        # 重叠，不看 RTF 值本身——避免我按数值挑样本。
        # 实测教训：hook 取消的前台运行**仍在后台跑完**，我误以为失败又起一次，
        # 结果 8 个 v2 样本里 5 个彼此重叠；被对外引用的 59.5×/577.4× 正来自
        # 一对重叠窗口（且同张凭证内 quad 一项 rtf=not_available、live=ok 自相
        # 矛盾）。作废后 so101 回到 ~66×。
        overlapped = set(overlaps.keys())
        rows_valid = [r for r in rows if r["credential"] not in overlapped]
        dropped_overlap = [r for r in rows if r["credential"] in overlapped]
        if overlapped:
            print(f"[crossrun] 自并发作废 {len(overlapped)} 个样本"
                  f"（采集窗重叠）：{sorted(x[-16:-5] for x in overlapped)}")
        loads = [(r.get("cpu_before"), r.get("cpu_after")) for r in rows_valid]
        missing = [r["credential"] for r, ld in zip(rows_valid, loads)
                   if ld[0] is None or ld[1] is None]
        if missing:
            comparability = {"status": "待验证", "pool": [],
                             "reason": f"样本缺 background_load 字段：{missing}",
                             "clause": "⑫：双方缺字段→该批待验证"}
            kept, dropped = [], list(rows_valid)
        else:
            tagged = sorted(
                [(r, ((r["cpu_before"] + r["cpu_after"]) / 2)) for r in rows_valid],
                key=lambda t: t[1])
            best = []
            for i in range(len(tagged)):
                cluster = [tagged[i]]
                for r_, lm in tagged[i + 1:]:
                    if lm - tagged[i][1] < 15.0:      # 与簇内最轻者比
                        cluster.append((r_, lm))
                if len(cluster) > len(best):
                    best = cluster
            kept = [c[0] for c in best]
            dropped = [r for r in rows_valid if r not in kept]
            kl = sorted((r["cpu_before"] + r["cpu_after"]) / 2 for r in kept)
            load_pp = round(kl[-1] - kl[0], 1) if len(kl) > 1 else 0.0
            comparability = {
                "status": "comparable", "pool": [r["credential"] for r in kept],
                "pool_load_mean_pp_spread": load_pp,
                "excluded_by_load": [{"credential": r["credential"],
                                      "cpu_before": r["cpu_before"],
                                      "cpu_after": r["cpu_after"],
                                      "rtf_median": r["rtf_median"],
                                      "reason": "负载均值与最大可比簇相差 ≥15pp"}
                                     for r in dropped],
                "reason": (f"可比簇 {len(kept)}/{len(rows_valid)} 轮，簇内负载均值极差 "
                           f"{load_pp}pp < 15pp"
                           + (f"；{len(dropped)} 轮因负载漂移剔除" if dropped else "")),
                "clause": "⑫：差 <15pp 视为可比（按负载聚簇取最大可比簇，非整池作废）"}
        all_vals = [r["rtf_median"] for r in rows_valid if r.get("rtf_median")]
        cluster_vals = [r["rtf_median"] for r in kept if r.get("rtf_median")]
        # **禁止择优（我自己给自己加的一条，写死在这里）**：
        # 对外值一律取「全部同方法轮次的最低值」，绝不取可比簇内的最低值。
        # 原因：实测若按可比簇取数，so101 对外值会从 68.2× 抬到 76.6×——
        # 一个"只会把数字变好看"的统计方法就是择优，不可证伪，复核方
        # （严过关 ⑫/⑧ 纪律）必然退回。聚簇结果只作为**可比性信息**披露，
        # 不参与选数。
        vals = all_vals
        claim = round(min(all_vals), 1)
        # 与反择优同源、方向相反的自查：作废重叠样本会不会"顺手把数字变好看"？
        # 必须把含无效样本的值一并披露，让复核方能看见我这条规则的净影响。
        _raw_vals = [r["rtf_median"] for r in rows if r.get("rtf_median")]
        comparability["overlap_effect_audit"] = {
            "claim_with_invalid_samples": (round(min(_raw_vals), 1)
                                           if _raw_vals else None),
            "claim_used_valid_only": claim,
            "delta_pct": (None if not _raw_vals
                          else round((claim / min(_raw_vals) - 1) * 100, 1)),
            "note": ("判据是采集窗是否重叠（客观、与数值无关），不是数值高低；"
                     "若 delta>0 说明作废动作确实抬高了对外值，此处如实披露。")}
        cluster_claim = round(min(cluster_vals), 1) if cluster_vals else None
        comparability["non_cherry_pick"] = {
            "rule": "对外值取全部同方法轮次最低值，不按负载簇挑选",
            "external_claim_used": claim,
            "claim_if_cluster_filtered": cluster_claim,
            "delta_pp": (None if cluster_claim is None
                         else round((cluster_claim / claim - 1) * 100, 1)),
            "note": ("若 delta_pp>0 说明按簇取数会把数字变好看，故不采用；"
                     "聚簇仅作可比性披露")}
        out[p] = {
            "runs": len(rows),
            "runs_valid": len(rows_valid),
            "invalid_overlap_samples": [
                {"credential": r["credential"], "rtf_median": r["rtf_median"],
                 "collected_at_utc": r.get("collected_at_utc"),
                 "elapsed_seconds": r.get("elapsed_seconds"),
                 "reason": "采集窗与另一次采集重叠=自并发，墙钟分母被自己污染，"
                           "属无效样本（非波动）"}
                for r in dropped_overlap],
            "comparable_runs": len(cluster_vals),
            "method_version": RTF_METHOD_VERSION,
            "rtf_median_values": vals,
            "rtf_external_claim": claim,                    # 口径⑧：全轮最低值
            "rtf_spread_pct": round((max(vals) / min(vals) - 1) * 100, 1),
            "all_runs_non_idle": all(r.get("idle") is False for r in rows),
            "load_comparability": comparability,
            "excluded_samples": skipped_other.get(p, []),
            "detail": rows,
        }
    return {"presets": out,
            "coldstart": coldstart_history(overlaps),
            "self_concurrent_credentials": {
                k: v for k, v in overlaps.items()},
            "rule": (f"仅聚合 method_version=={RTF_METHOD_VERSION} 的样本；"
                     "对外引用值 = 各轮 median 的较低值（口径⑧，v1.7 errata：取"
                     "较低值防跨轮波动假告警，非「保守/严格」侧）；"
                     "可比性按⑫判定（按负载聚簇取最大可比簇，簇内极差 <15pp；"
                     "缺 background_load 字段即待验证）；"
                     "spread 为跨轮波动，非回归"),
            "excluded_methods": {p: v for p, v in skipped_other.items()
                                 if p not in out},
            "current_credential": current.get("source_credential")}


# ---------------------------------------------------------------- ⑦ 孤儿清扫
def sweep_orphans(min_age_seconds: float = 30.0) -> dict:
    """清掉历史被强杀的采集遗留的 `python -m lulusim.live` 孤儿进程。

    为什么必须有：Windows 上父进程被 SIGKILL 时子进程**不会**跟着退出。
    孤儿 live 服务会继续吃 CPU + 占端口，把后续所有测量数字污染成
    「带一个隐形负载」——这是最难查、最容易产出假数据的一类坑。
    只动存活超过 min_age_seconds 的（避免误杀同事刚手起的服务）。
    """
    try:
        import psutil
    except ImportError:
        return {"status": "error", "detail": "需要 psutil"}
    me = psutil.Process().pid
    killed, skipped, scanned = [], [], []
    for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
        try:
            cl = " ".join(p.info["cmdline"] or [])
            if "lulusim.live" not in cl or p.info["pid"] == me:
                continue
            age = time.time() - p.info["create_time"]
            import re as _re
            mt = _re.search(r"--port\s+(\d+)", cl)
            rec = {"pid": p.info["pid"], "age": round(age, 1),
                   "port": mt.group(1) if mt else "?", "cmd": cl[:80]}
            scanned.append(rec)
            if age < min_age_seconds:
                skipped.append(rec)
                continue
            p.terminate()
            killed.append(rec)
        except Exception:
            continue
    if killed:
        time.sleep(1.0)
    return {"status": "ok", "scanned": scanned, "terminated": killed,
            "kept_young": skipped}


def free_port_check() -> dict:
    """确认默认端口 8675/8676 未被占用（占用说明有孤儿服务在跑）。"""
    import socket
    busy = {}
    for port in (8675, 8676):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            busy[port] = False
        except OSError:
            busy[port] = True
        finally:
            s.close()
    return {"busy_ports": busy,
            "hint": "任一为 true 且非本人手起服务 → 先跑 --sweep 再采集"}


# ---------------------------------------------------------------- 主流程
def render_consumer(payload: dict) -> dict:
    """产品部消费面（许清楚 #41 要求）：**扁平键名 + 每项 {value, preset, note}**。

    与 `measures`（我的可重算全精度结构）分文件放：那份是审计面，层级深、
    字段随实现变动，不能当对外契约；这份只保证许清楚要的 5 个键稳定可读。
    取数一律走 `crossrun`（口径⑧较低值），无 crossrun 才回落本次。
    """
    m = payload.get("measures") or {}
    rtf = (m.get("rtf") or {}).get("presets") or {}
    live = (m.get("live") or {}).get("presets") or {}
    cold = (m.get("coldstart") or {}).get("presets") or {}
    cross = (m.get("crossrun") or {}).get("presets") or {}
    wheel = m.get("wheel") or {}

    def num(v):
        return v if isinstance(v, (int, float)) else None

    out = {}
    for p in payload["params"]["presets"]:
        r, l, c, x = rtf.get(p, {}), live.get(p, {}), cold.get(p, {}), cross.get(p, {})
        na = (r.get("status") != "ok")
        out[f"rtf_median[{p}]"] = {
            "value": num(x.get("rtf_external_claim") or r.get("rtf_median")),
            "preset": p,
            "note": ("跨轮较低值（口径⑧：取较低值防跨轮波动假告警，非严格侧）" if x else
                     ("待补测：preset 未实现，不猜数" if na else "本次采集 median（无历史可比）"))}
        out[f"engine_tick_p50_ms[{p}]"] = {
            "value": num(l.get("engine_tick_ms_p50")), "preset": p,
            "note": "单物理步 mj_step/world.step 耗时中位数，不含序列化与 WS 发送"
                    if l.get("status") == "ok" else "待补测"}
        out[f"engine_tick_p95_ms[{p}]"] = {
            "value": num(l.get("engine_tick_ms_p95")), "preset": p,
            "note": "同上 p95；live 采样窗 "
                    f"{l.get('sampling_seconds','?')}s，实测 "
                    f"{l.get('state_frames_received','?')} 帧 / 达成 "
                    f"{l.get('live_rtf_achieved','?')}× 倍速"
                    if l.get("status") == "ok" else "待补测"}
        ch = (((m.get("crossrun") or {}).get("coldstart") or {})
              .get("presets") or {}).get(p) or {}
        _cmeds = ch.get("medians") or []
        # **方向性修正（口径⑧不能无脑照抄）**：⑧「取较低值」是为**吞吐类**
        # 指标定的（越大越好 → 取低值才是保守侧）。冷启动是**延迟类**（越小越
        # 好），取低值反而成了对外承诺最好看的那个数——正是我自己写死的反择优
        # 规则禁止的事。所以延迟类一律取**较高值**对外，并在 note 里给出观测
        # 区间，让对方复跑只会更快、不会打脸。
        _cval = (round(max(_cmeds), 3) if _cmeds
                 else num(c.get("coldstart_seconds_median")))
        out[f"cold_start_median_s[{p}]"] = {
            "value": _cval, "preset": p,
            "note": (f"python -m lulusim.live 起服务到 /health 首次 200；"
                     f"对外取{len(_cmeds) or c.get('ok_runs','?')}轮中的**较高值**"
                     f"（延迟类取高=保守侧，与吞吐类口径⑧取低相反），"
                     f"观测区间 {min(_cmeds):.2f}–{max(_cmeds):.2f}s（{len(_cmeds)} 轮）"
                     if _cmeds and c.get("status") == "ok" else
                     (f"python -m lulusim.live 起服务到 /health 首次 200，"
                      f"{c.get('ok_runs','?')}/{c.get('runs','?')} 次有效"
                      if c.get("status") == "ok" else "待补测"))}
        out[f"live_achieved_rate[{p}]"] = {
            "value": num(l.get("live_rtf_achieved")), "preset": p,
            "note": "对外主口径：1.0× 实时稳定达成（Δsim_time/Δ墙钟，服务端自报）；"
                    f"帧到达 p50/p95 = {l.get('frame_interval_ms_p50')}/"
                    f"{l.get('frame_interval_ms_p95')} ms"
                    if l.get("status") == "ok" else "待补测"}

    wb = num(wheel.get("wheel_mb"))
    ac = num(wheel.get("assets_compressed_bytes"))
    cc = num(wheel.get("python_code_compressed_bytes"))
    code_only_mb = round((cc or 0) / 1024 / 1024 + (num(wheel.get("other_compressed_bytes")) or 0) / 1024 / 1024, 2)
    out["wheel_size_mb"] = {
        "value": wb, "preset": "-",
        "note": ("**含资产**（vendor 随包分发的真实交付物体积）。"
                 f"构成：资产层 {round((ac or 0)/1024/1024,2)} MB + 代码/元数据 "
                 f"{code_only_mb} MB（均为 zip 压缩后）；解压后资产约 "
                 f"{round((num(wheel.get('assets_uncompressed_bytes')) or 0)/1024/1024,1)} MB。"
                 "mujoco/numpy 依赖不在此包，pip 安装时另行下载。")}
    out["wheel_size_code_only_mb"] = {
        "value": code_only_mb, "preset": "-",
        "note": "**不含资产**的纯代码层体积（给「装完库不带资产能多小」这个问题用）。"
                "注意：当前 build_wheel.py 必拷资产，无资产 wheel 需另行构建。"}
    out["disclaimer"] = {
        "value": None, "preset": "-",
        "note": ("以下数字为参考机型（开发机）实测，低配设备会低于此值；"
                 "低配数字在 NFR-02 补测前不对外承诺。执行条件见 evidence 字段。")}
    out["evidence"] = {
        "value": None, "preset": "-",
        "note": f"凭证 output/credentials/{payload.get('source_credential','?')}；"
                f"可重算审计面 output/v1-perf-numbers.json；"
                f"HEAD {payload.get('head_commit','?')} / main "
                f"{(payload.get('main_at_collection') or {}).get('remote_origin_main','?')}；"
                f"测量代码 sha256 "
                f"{(payload.get('measure_code_sha256') or {}).get('v1_release_numbers.py','?')}"
                f"/worker "
                f"{(payload.get('measure_code_sha256') or {}).get('_v1_rtf_worker.py','?')}；"
                f"background_load CPU before/after "
                f"{((payload.get('background_load') or {}).get('before') or {}).get('cpu_percent')}/"
                f"{((payload.get('background_load') or {}).get('after') or {}).get('cpu_percent')}"
                f"（idle_condition_met="
                f"{(payload.get('background_load') or {}).get('idle_condition_met')}）"}
    return out


def rebuild_snapshot_only() -> int:
    """不新测量，仅用磁盘已有凭证重算聚合、重建快照/人读表/消费面。

    为什么需要：对外数字若要改**聚合口径**（例如新增⑫可比性、剔除旧方法样本），
    正确做法是拿同一批原始凭证重算，而不是重跑一遍机器——重跑会把「规则变更」
    和「环境波动」混在一起，复核方分不清数字为什么变。此路径**不产新凭证**，
    只重写可重建产物（output/ 三件），凭证保持只增不覆盖。
    """
    snap_path = OUT / "v1-perf-numbers.json"
    if not snap_path.exists():
        print("[crossrun] 无快照可重建（先跑一次完整采集）")
        return 2
    payload = json.loads(snap_path.read_text(encoding="utf-8"))
    old_cross = (payload.get("measures") or {}).get("crossrun") or {}
    cross = cross_run_summary(payload)
    n_cred = len(list(CREDS.glob("v1_numbers_*.json")))
    payload["measures"]["crossrun"] = cross
    payload.setdefault("measure_sources", {})["crossrun"] = \
        f"aggregated from {n_cred} credentials on disk"
    payload["crossrun_rebuilt_at_utc"] = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cred_name = payload.get("source_credential", "?")
    # 逐项 preset 对比，把"聚合口径变了"和"数字变了"分开披露
    diff = []
    for pr, v in (cross.get("presets") or {}).items():
        o = (old_cross.get("presets") or {}).get(pr) or {}
        if o.get("rtf_external_claim") != v.get("rtf_external_claim"):
            diff.append(f"{pr}: {o.get('rtf_external_claim')} → "
                        f"{v.get('rtf_external_claim')}")
    snap_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    (OUT / "v1-perf-numbers.md").write_text(render_md(payload, cred_name),
                                            encoding="utf-8")
    (OUT / "v1-perf-numbers.release.json").write_text(
        json.dumps(render_consumer(payload), ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"[crossrun] 用 {n_cred} 张既有凭证重算完成，未产新凭证")
    print("[crossrun] 对外引用值变化：" + ("; ".join(diff) if diff else "无（纯口径披露变更）"))
    return 0


def measure_code_sha256() -> dict:
    """把**测量代码本身**的内容哈希写进凭证。

    为什么必须有：`head_commit` 只能说明仓库版本，说不清"这份数字是哪个版本的
    脚本算出来的"。我这次改 v2 计时方法时脚本还未提交，凭证记的是
    `88659ed-dirty`——复核方按该 SHA 检出会拿到**旧的 v1 worker**，复跑必然对
    不上数字。光标 dirty 等于没标。所以直接对测量三件套取 sha256：只要内容
    一致，无论 dirty 与否都可复现；提交后再以 commit SHA 为准双重锚定。
    """
    out = {}
    for f in ("v1_release_numbers.py", "_v1_rtf_worker.py", "attribute_rtf.py"):
        p = HERE / f
        try:
            # 按**文本**读入再用 LF 重编码取哈希：git autocrlf 会在检出时把
            # LF 换成 CRLF（本机 commit 时就有该 warning），直接 sha256(
            # read_bytes()) 的话复核方 checkout 出来的文件哈希与我的对不上，
            # 锚定就失效了。行尾不该影响"是不是同一份逻辑"。
            txt = p.read_text(encoding="utf-8")
            out[f] = hashlib.sha256(txt.replace("\r\n", "\n")
                                    .encode("utf-8")).hexdigest()[:16]
        except Exception as e:            # pragma: no cover
            out[f] = f"unreadable: {e}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="V1 对外发布性能数字采集")
    ap.add_argument("--presets", default=",".join(DEFAULT_PRESETS),
                    help=f"逗号分隔（默认 {','.join(DEFAULT_PRESETS)}；未实现的只占位不填数）")
    ap.add_argument("--only", default="all",
                    choices=["all", "rtf", "live", "coldstart", "wheel",
                             "attribution", "crossrun"],
                    help="crossrun = 不新测量，仅用磁盘已有凭证重算聚合并重建产物")
    ap.add_argument("--repeats", type=int, default=5, help="RTF 轮数（D-04 口径 ≥5）")
    ap.add_argument("--sim-seconds", dest="min_sim_seconds", type=float, default=10.0,
                    help="RTF 单轮仿真窗下限（秒，与 D-04 基线 10s 窗可比）")
    ap.add_argument("--wall-target", type=float, default=2.0,
                    help="RTF 每轮**墙钟**目标秒（v2 方法核心，默认 2.0）。"
                         "第一版误把 --warmup 传成该参数导致窗口退化成毫秒级，"
                         "已修正；<0.5 会退化进 §2.3 判定的 OS 调度噪声区，勿调小")
    ap.add_argument("--steps", type=int, default=10000, help="归因 A/B 段每轮物理步数")
    ap.add_argument("--small", type=int, default=3000, help="归因 C/D/E 段每轮物理步数")
    ap.add_argument("--live-seconds", type=float, default=60.0,
                    help="live 采样窗（主理人要求 ≥60s）")
    ap.add_argument("--hz", type=float, default=60.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--cold-runs", type=int, default=5)
    ap.add_argument("--no-cmd-latency", action="store_true",
                    help="不测上行命令 ack 往返（默认测 3 次取样）")
    ap.add_argument("--keep-samples", dest="keep_samples", action="store_true",
                    default=True,
                    help="live 原始 tick/帧间隔/ack 数组全精度落盘（默认开：分位数必须可"
                         "独立重算，+~150KB/场景；这是 D-04/v1.3 立下的凭证纪律）")
    ap.add_argument("--no-keep-samples", dest="keep_samples", action="store_false",
                    help="关闭原始样本落盘（仅调试用，产出凭证不可重算分位）")
    ap.add_argument("--sweep", action="store_true",
                    help="显式清扫孤儿 lulusim.live 进程（默认只检测记录，不杀）")
    ap.add_argument("--sweep-min-age", type=float, default=120.0,
                    help="--sweep 时只杀存活超过该秒数的进程（防误杀同事刚手起的服务）")
    ap.add_argument("--criteria", default="V1-REL-PERF-001 v0.1 / QA-M1-LIB-001 v1.4 D-04")
    args = ap.parse_args()

    if args.only == "crossrun":
        return rebuild_snapshot_only()
    presets = [p.strip() for p in args.presets.split(",") if p.strip()]
    # 采集前置：**默认只检测不杀**（同事可能正手跑 live 调试，误杀是真实伤害）。
    # 我这次测量 live 一律用随机空闲端口，孤儿不会导致连错服务；但孤儿占的负载
    # 必须如实记进凭证，而不是靠"悄悄清掉别人进程"把数字做漂亮。
    orphan_scan = sweep_orphans(min_age_seconds=1e18)   # 巨大阈值 = 只扫不杀
    ports = free_port_check()
    if orphan_scan.get("scanned"):
        print(f"[scan] 检测到 lulusim.live 进程 {len(orphan_scan['scanned'])} 个"
              f"（不自动清理，避免误杀同事调试进程；确认是我方孤儿再跑 --sweep）："
              + ", ".join(f"pid{x['pid']}({x['age']}s,{x['port']})"
                          for x in orphan_scan["scanned"]))
    if args.sweep:
        sw = sweep_orphans(args.sweep_min_age)
        print(f"[sweep] terminated={len(sw.get('terminated', []))} "
              f"kept_young={len(sw.get('kept_young', []))}")
    pre = preflight_assets()
    if pre.get("synced"):
        print(f"[preflight] 包内资产拉齐：补入 {pre['synced']}"
              f"（lulusim/assets/ 是 build 产物，不同步会让同一轮采集前后状态不一致）")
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
                   "min_sim_seconds": args.min_sim_seconds,
                   "wall_target_seconds": args.wall_target,
                   "rtf_method_version": RTF_METHOD_VERSION,
                   "live_seconds": args.live_seconds, "hz": args.hz,
                   "rate": args.rate, "cold_runs": args.cold_runs,
                   "attr_steps": args.steps, "attr_small": args.small,
                   "percentile_method": "linear interpolation (numpy-equivalent)"},
        "serialization": "full_float64_str",
        "presets_declared": available_presets(),
        "preflight_assets": pre,
        "env": env,
        "measures": {},
    }
    if args.only in ("all", "rtf"):
        payload["measures"]["rtf"] = measure_rtf(
            presets, args.repeats, args.min_sim_seconds, args.wall_target)
    if args.only in ("all", "live"):
        payload["measures"]["live"] = measure_live(
            presets, args.live_seconds, args.hz, args.rate,
            not args.no_cmd_latency, args.keep_samples)
    if args.only in ("all", "coldstart"):
        payload["measures"]["coldstart"] = measure_coldstart(presets, args.cold_runs)
    if args.only in ("all", "wheel"):
        payload["measures"]["wheel"] = measure_wheel()
    if args.only in ("all", "attribution"):
        payload["measures"]["attribution"] = measure_attribution(
            presets, args.steps, args.small, args.repeats)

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
    # 采集**结束时**取 main SHA 快照（高见远要求）：数字对应的是哪一版 main，
    # M10 打 tag 后据此复核「== tag SHA」。放写盘前而非启动时，避免长采集中
    # main 有合并导致标注与实际被测内容错位。
    payload["main_at_collection"] = _main_sha()
    payload["head_commit"] = _git_rev()
    payload["measure_code_sha256"] = measure_code_sha256()

    CREDS.mkdir(parents=True, exist_ok=True)
    cred = CREDS / f"v1_numbers_{utc_stamp()}.json"
    # 凭证保持「只含本次运行测到的项」——不掺历史数据，重算核对才成立。
    # 注意顺序：source_credential / measure_sources 必须在 write_text **之前**
    # 赋好，否则凭证里没有自指字段（第一版就踩了：只有快照有，凭证没有，
    # 复核方无法从凭证本身确认"这张凭证含哪几项"）。
    this_run = dict(payload["measures"])
    payload["source_credential"] = cred.name
    payload["measure_sources"] = {k: cred.name for k in this_run}

    # ① 先写本张凭证（只含本次测到的项，可独立重算）
    cred_payload = dict(payload)
    cred_payload["measures"] = this_run
    cred.write_text(json.dumps(cred_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")

    # ② 跨轮聚合（纯聚合、不产新测量；此时磁盘已含本张）
    try:
        n_cred = len(list(CREDS.glob("v1_numbers_*.json")))
        cross = cross_run_summary(payload)
        cross_src = f"aggregated from {n_cred} credentials on disk"
    except Exception as e:               # pragma: no cover
        cross, cross_src = {"status": "error", "detail": str(e)}, "error"
    cred_payload["measures"] = {**this_run, "crossrun": cross}
    cred_payload["measure_sources"] = {**payload["measure_sources"],
                                       "crossrun": cross_src}
    cred.write_text(json.dumps(cred_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")

    # ③ 快照/人读表是**可重建产物**（可覆盖）；单项运行（--only）不得抹掉
    #    已有其它项 → 读旧快照合并（历史项保留其原来源标注）
    snap = OUT / "v1-perf-numbers.json"
    # 守卫（**必须在合并之前**，否则 merged_measures 已经把本次数据抄进去了，
    # 事后清空 this_run 等于没拦）：本次凭证若与其它采集窗重叠（自并发），
    # 不得作为快照来源——否则一次手滑的并发运行会把自己晋升成对外数字，
    # 而 crossrun 的作废规则只管聚合，管不到"本次测到的项"。
    # 注意凭证本身（上面 ②）仍然落盘：无效采集也是可审计的环境证据。
    try:
        _ov = set((cross.get("self_concurrent_credentials") or {}).keys())
    except Exception:                    # pragma: no cover
        _ov = set()
    if cred.name in _ov:
        print(f"[warn] 本次凭证 {cred.name} 与别的采集窗重叠（自并发），"
              f"其测量项**不写入快照**，快照保留上一次有效来源")
        this_run = {}
    merged_measures = dict(this_run)
    merged_sources = {k: cred.name for k in this_run}
    merged_sources["crossrun"] = cross_src
    if snap.exists():
        try:
            old = json.loads(snap.read_text(encoding="utf-8"))
            osrc = dict(old.get("measure_sources") or {})
            if not osrc:                 # 老快照无来源表 → 用它自己的凭证名兜底
                osrc = {k: old.get("source_credential", "unknown(pre-merge)")
                        for k in (old.get("measures") or {})}
            for k, v in (old.get("measures") or {}).items():
                if k == "crossrun":
                    continue             # 纯聚合，每次重建
                if k not in this_run:
                    merged_measures[k] = v
                    merged_sources.setdefault(
                        k, osrc.get(k, "unknown(pre-merge)"))
                    continue
                # **preset 级合并**：本次只测了部分 preset（例如 quad 补测只跑
                # --presets quad）时，整项替换会把 so101/track 的旧结果抹掉，
                # 而快照是产品部直接引用的对外产物——抹掉等于悄悄删数字。
                # 合并粒度必须和数据的自然粒度（preset）一致。
                new_sub = (this_run[k] or {}).get("presets")
                old_sub = (v or {}).get("presets")
                if not isinstance(new_sub, dict) or not isinstance(old_sub, dict):
                    continue             # 非 preset 结构（如 wheel），本次为准
                for pk, pv in old_sub.items():
                    if pk in new_sub:
                        continue         # 本次重测到的 preset 以本次为准
                    merged_measures[k] = {**this_run[k],
                                          "presets": {**old_sub, **new_sub}}
                    merged_sources[k] = (
                        f"merged: {cred.name}(本次) + "
                        f"{osrc.get(k, '旧凭证')}({','.join(
                            x for x in old_sub if x not in new_sub)} 保留)")
        except Exception:                # pragma: no cover
            pass                         # 旧快照损坏则以本次为准，不阻断
    merged_measures["crossrun"] = cross
    payload["measures"] = merged_measures
    payload["measure_sources"] = merged_sources
    snap.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "v1-perf-numbers.md").write_text(render_md(payload, cred.name), encoding="utf-8")
    # 产品部消费面（许清楚键名，扁平 {value,preset,note}）
    try:
        (OUT / "v1-perf-numbers.release.json").write_text(
            json.dumps(render_consumer(payload), ensure_ascii=False, indent=2),
            encoding="utf-8")
    except Exception as e:               # pragma: no cover
        print(f"[warn] 消费面生成失败（不影响审计面）：{e}")
    print(f"\n[done] 凭证 {cred.relative_to(ROOT)}（只增不覆盖）")
    print(f"[done] 快照 {snap.relative_to(ROOT)} / 人读表 output/v1-perf-numbers.md")
    return 0


def _git_rev() -> str:
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=10).stdout.strip()
        # 本脚本自己会写 output/v1-perf-numbers.{json,md} 与凭证——若把这些算进
        # dirty，凭证里的 head_commit 永远带 -dirty（自我污染），复核方按 SHA
        # 找被测代码时反而对不上。只统计**非本脚本产物**的工作区改动。
        d = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=10).stdout
        others = [ln for ln in d.splitlines()
                  if "output/v1-perf-numbers" not in ln
                  and "output/credentials" not in ln]
        return h + ("-dirty" if others else "")
    except Exception:
        return "unknown"


def _main_sha() -> dict:
    """采集时 main 的 commit SHA（高见远 M10 复核锚点：数字对应的 SHA == tag SHA）。

    先读本地已有的 origin/main 引用；本地落后时用一次限定 ls-remote 取真值
    （网络不通则如实标 fetched=false，让复核方知道这是本地视角的 SHA）。
    """
    out = {"local_origin_main": None, "remote_origin_main": None,
           "fetched": False, "merge_base_with_HEAD": None}
    try:
        out["local_origin_main"] = subprocess.run(
            ["git", "rev-parse", "origin/main"], cwd=str(ROOT),
            capture_output=True, text=True, timeout=15).stdout.strip() or None
    except Exception:
        pass
    try:
        env = dict(os.environ)
        # 本机 22 端口常被网络侧掐（dev-workflow §7 应急预案），走 443 取真值
        env.setdefault("GIT_SSH_COMMAND",
                       "ssh -o ConnectTimeout=20 -o HostName=ssh.github.com "
                       "-o HostKeyAlias=github.com -p 443")
        r = subprocess.run(["git", "ls-remote", "origin", "refs/heads/main"],
                           cwd=str(ROOT), capture_output=True, text=True,
                           timeout=45, env=env)
        if r.returncode == 0 and r.stdout.strip():
            out["remote_origin_main"] = r.stdout.split()[0]
            out["fetched"] = True
    except Exception:
        pass
    ref = out["remote_origin_main"] or out["local_origin_main"]
    if ref:
        try:
            out["merge_base_with_HEAD"] = subprocess.run(
                ["git", "merge-base", "HEAD", ref], cwd=str(ROOT),
                capture_output=True, text=True, timeout=15).stdout.strip() or None
        except Exception:
            pass
    out["note"] = ("remote_origin_main 为采集当下 main 真值（fetched=true 时）；"
                   "merge_base_with_HEAD==remote_origin_main 表示本分支已含该 main，"
                   "即被测代码 = main 内容 + 本分支在途提交")
    return out


def render_md(payload: dict, cred_name: str) -> str:
    cs = payload.get('measure_code_sha256') or {}
    m = payload["measures"]
    bl = payload["background_load"]
    L = ["# V1（0.1.0）对外性能数字 —— 实测快照",
         "",
         f"- 报告号：`{payload['report_id']} {payload['version']}`；判据：{payload['criteria']}",
         f"- 采集时间：{payload['generated_at_utc']}；凭证：`output/credentials/{cred_name}`",
         "- **重算命令**（数字均可由本仓库脚本 + 已入库凭证独立复现，勿手改本文件）：",
         "   ```",
         "   # ① 仅重算聚合与本页（不产新凭证、不重跑机器，秒级）",
         "   python spike/perf-baseline/v1_release_numbers.py --only crossrun",
         "   # ② 完整重采（产新凭证，需 ≥65s live 窗 + 空闲条件）",
         "   python spike/perf-baseline/v1_release_numbers.py \\",
         "       --presets so101,track,quad --repeats 5 --wall-target 2 \\",
         "       --live-seconds 65 --cold-runs 5",
         "   # ③ 校验分位数可由落盘原始样本重算（凭证 measures.live.presets.<p>."
         "engine_tick_ms_samples）",
         "   python -c \"import json,statistics;d=json.load(open("
         "'output/credentials/%s',encoding='utf-8'));"
         "print({p:statistics.median(r['engine_tick_ms_samples']) for p,r in "
         "d['measures']['live']['presets'].items() if r.get('status')=='ok'})\"" % cred_name,
         "   ```",
         f"- 机器：{payload['machine'].get('hostname','')} / {payload['env'].get('os','')} / "
         f"CPU {payload['env'].get('cpu','')}",
         f"- Python {payload['env'].get('python','')} / mujoco {payload['env'].get('mujoco','')} "
         f"/ numpy {payload['env'].get('numpy','')}",
         f"- 执行条件：采集前 CPU {bl['before'].get('cpu_percent')}%，后 "
         f"{bl['after'].get('cpu_percent')}%，`idle_condition_met="
         f"{str(bl['idle_condition_met']).lower()}`（空闲凭证属条件项，见 §4）",
         f"- 被测代码：分支 HEAD `{payload.get('head_commit','?')}`；采集时 main "
         f"`{(payload.get('main_at_collection') or {}).get('remote_origin_main','?')}`"
         f"（与 HEAD 的 merge-base "
         f"`{(payload.get('main_at_collection') or {}).get('merge_base_with_HEAD','?')[:7]}`）",
         "- 测量代码 sha256（前16位；HEAD 带 `-dirty` 时以此锚定可复现版本）："
         f"`{cs.get('v1_release_numbers.py','?')}`（主脚本）/ "
         f"`{cs.get('_v1_rtf_worker.py','?')}`（RTF worker）/ "
         f"`{cs.get('attribute_rtf.py','?')}`（归因脚本）",
         ""]
    if "rtf" in m:
        L += ["## ① RTF / 吞吐（离线，同 seed，median 口径）", "",
              "| preset | 引擎 | RTF median | RTF best | 轮间波动 | steps/s median | 单步 µs median | 每轮墙钟 s | 单轮仿真 s | 峰值工作集 MB |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for p, r in m["rtf"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | — | 待补测 | — | — | — | — | — | — | {r.get('status')}: "
                         f"{r.get('detail','preset 未实现')[:60]} |")
                continue
            w = r.get("wall_seconds_trials") or [0]
            L.append(f"| {p} | {r['engine']} | **{r['rtf_median']:,.1f}×** | "
                     f"{r['rtf_best']:,.1f}× | {r.get('rtf_spread_pct')}% | "
                     f"{r['steps_per_s_median']:,.0f} | {r['us_per_step_median']} | "
                     f"{min(w):.2f}–{max(w):.2f} | "
                     f"{r.get('sim_seconds_per_trial', 0):,.0f} | "
                     f"{r.get('peak_working_set_mb')} |")
        okp = [r for r in m["rtf"]["presets"].values() if r.get("status") == "ok"]
        nmet = sum(1 for r in okp if r.get("wall_target_met"))
        L += ["", f"> **方法版本 `{m['rtf'].get('method_version', '?')}`**："
              f"RTF=仿真秒/墙钟秒，median 为主、best 仅参考；每轮**墙钟目标 ≥"
              f"{payload['params'].get('wall_target_seconds', 2):g}s**"
              f"（达标 {nmet}/{len(okp)}），仿真窗下限 "
              f"{payload['params'].get('min_sim_seconds', 10):g}s，每轮重建全新场景，"
              f"每 preset 独立子进程 × {payload['params']['repeats']} 轮。",
              "",
              "> 为什么改方法：第一版按固定 10s 仿真窗取步数，track 单轮墙钟仅 "
              "13–19ms，正好落在 `spike/perf-baseline/REPORT.md` §2.3 已判定不可靠的 "
              "OS 调度噪声区，导致 track 跨轮 722/598/578×（±25%）无法对外。"
              "RTF 是比值、与步数无关，拉长墙钟只降噪不改定义。"
              "**旧 v1 方法凭证的 RTF 行不作对外数字**，仅留作方法演进证据。",
              "",
              "> 诚实声明：拉长墙钟后单轮仿真时间达百秒~千秒级，本表代表**该场景"
              "长时间连续步进的稳态吞吐**，不是「跑 10 秒任务」的单次耗时；"
              "后者用 `单轮仿真 s ÷ RTF` 换算。", ""]
    if "live" in m:
        L += ["## ② live 推帧（`python -m lulusim.live` + 真 WS 客户端）", "",
              "| preset | 采样窗 s | 帧数(实测fps) | 物理步数 | 达成倍速 | tick p50/p95/p99 (ms) | 帧到达 p50/p95 (ms) | ack p50/p95 (ms) | seq 单调 | events |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for p, r in m["live"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | — | — | — | 待补测 | — | — | — | — | {r.get('status')} |")
                continue
            L.append(
                f"| {p} | {r['sampling_seconds']:g} | "
                f"{r['state_frames_received']} ({r['frames_per_s_observed']:.1f}) | "
                f"{r['physics_steps_in_window']:,} | {r['live_rtf_achieved']}× | "
                f"{r['engine_tick_ms_p50']} / {r['engine_tick_ms_p95']} / {r['engine_tick_ms_p99']} | "
                f"{r['frame_interval_ms_p50']} / {r['frame_interval_ms_p95']} | "
                f"{r['cmd_ack_latency_ms_p50']} / {r['cmd_ack_latency_ms_p95']} | "
                f"{r['seq_strictly_monotonic']} | {r['events_seen']} |")
        anyok = next((r for r in m["live"]["presets"].values() if r.get("status") == "ok"), None)
        if anyok:
            L += ["", f"> 语义边界：{anyok['note']}", ""]
    if "coldstart" in m:
        _ch = ((m.get("crossrun") or {}).get("coldstart") or {}).get("presets") or {}
        L += ["## ③ 冷启动到 /health 可应答", "",
              "| preset | 本次 median s | best s | worst s | 有效次数 | "
              "**跨凭证对外值(取高)** | 观测区间 s |",
              "|---|---|---|---|---|---|---|"]
        for p, r in m["coldstart"]["presets"].items():
            _cv = _ch.get(p) or {}
            _cm = _cv.get("medians") or []
            if r.get("status") != "ok":
                L.append(f"| {p} | 待补测 | — | — | {r.get('status')} |")
                continue
            _ext = (f"**{max(_cm):.2f}**" if _cm else "—")
            _rng = (f"{min(_cm):.2f}–{max(_cm):.2f}（{len(_cm)} 轮）"
                    if _cm else "—")
            L.append(f"| {p} | {r['coldstart_seconds_median']} | "
                     f"{r['coldstart_seconds_best']} | {r['coldstart_seconds_worst']} | "
                     f"{r['ok_runs']}/{r['runs']} | {_ext} | {_rng} |")
        L += ["", "> 含解释器启动 + 包 import + 场景构建/编译 + 端口就绪。", "",
              "> **为什么冷启动给区间、且取「较高值」对外**：口径⑧「取较低值」是为"
              "**吞吐类**指标定的（越大越好 → 取低才是保守侧）。冷启动是**延迟类**"
              "（越小越好），照抄取低就变成对外承诺最好看的那个数——正是本文件写死"
              "的反择优规则禁止的事。故延迟类取**较高值**，让对方复跑只会更快。",
              "", "> **实测双峰（非噪声）**：so101 在 10 张凭证上是 2.083–2.092s，"
              "另有 2 张是 2.581/2.589s，且**单张内部 trial 极紧（±0.01s）**——不是"
              "抖动，是离散跳档（trial 落在 ≈1.55 / ≈2.07 / ≈2.58 三档，间距 ~0.515s）。"
              "三个 preset 共享同一组档位，隔离复测同一份代码又能跑出 2.18–2.25s，"
              "说明跳档由**机器状态**（import/资产读取的缓存冷热、并发代理、杀软扫描）"
              "决定，**不是场景编译成本回归**——对外只报单次 median 会被复跑打脸。", ""]
    if "wheel" in m:
        w = m["wheel"]
        L += ["## ④ 安装包体积", ""]
        if w.get("status") == "ok":
            b = w["wheel_bytes"]
            L += [f"- 产物：`{w['file']}` → **{w['wheel_mb']} MiB = "
                  f"{round(b/1e6,2)} MB**（{b:,} 字节，{w['members']} 个成员）",
                  f"- **含资产**（当前 build_wheel.py 必拷 vendor，这是真实交付体积）："
                  f"{w['wheel_mb']} MiB；其中资产层压缩后 "
                  f"{w['assets_compressed_bytes']/1024/1024:.2f} MiB（解压 "
                  f"{w['assets_uncompressed_bytes']/1024/1024:.2f} MiB = "
                  f"{round(w['assets_uncompressed_bytes']/1e6,1)} MB）",
                  f"- **不含资产**（纯代码+元数据层）：约 "
                  f"{(w['python_code_compressed_bytes']+w['other_compressed_bytes'])/1024/1024:.2f} MiB"
                  f"（.py 压缩后 {w['python_code_compressed_bytes']/1024/1024:.2f} MiB / 解压 "
                  f"{w['python_code_uncompressed_bytes']/1024/1024:.2f} MiB）"
                  "——**注意**：这不是一个现成可交付的 wheel，需改构建才能产出无资产包",
                  f"- 构建耗时 {w.get('build_seconds')}s；"
                  f"{w['note']}",
                  "",
                  "> **单位口径提醒（对外必须统一，否则和别人的数字打架）**：本表 "
                  "`MiB` = 1024×1024 字节，`MB` = 10⁶ 字节。同一个 wheel 会是"
                  "「19.19 MiB」也是「20.12 MB」——两个都对。产品部引用时请固定用一种，"
                  "并在括号里给另一种。",
                  "> **构建口径不一致已上报**：`pyproject.toml` 注释写「68MB vendor 不在包内"
                  "做副本」，但 `scripts/build_wheel.py` 实际 `copytree(vendor)` 并随包打包"
                  "（实测资产层解压 68.2 MiB）。二者取一需产品/架构定：要么改注释（默认交付"
                  "含资产，20MB 是正常预期），要么加 `--no-assets` 构建开关另出一档。", ""]
        else:
            L += [f"- 状态：{w.get('status')} — {w.get('detail','')}", ""]
    if "attribution" in m:
        L += ["## ⑤ RTF 损失分层归因（`attribute_rtf.py`，回答「so101 为什么比 track 慢」）",
              "",
              "| preset | A 引擎裸步进 | B Sim.step 批量 | D step(1) 逐步 | C step(1)+snapshot | E live 形态 |",
              "|---|---|---|---|---|---|"]
        import re as _re
        for p, r in m["attribution"]["presets"].items():
            if r.get("status") != "ok":
                L.append(f"| {p} | 待补测 | — | — | — | — |")
                continue
            cells = []
            for tag in ("A ", "B ", "D ", "C ", "E "):
                mm = _re.search(rf"^{tag}.*?:\s+([\d,]+) steps/s",
                                r["raw_output"], _re.M)
                cells.append(f"{mm.group(1)}" if mm else "—")
            L.append(f"| {p} | " + " | ".join(cells) + " |")
        L += ["", "> 单位 steps/s；每轮**重建全新场景**（防物体沉降改变接触数污染段间对比）。"
              "**结论**：MuJoCo 侧 so101 的 44.8µs/步在 A 段（裸 `mj_step`，无任何平台代码）"
              "就已确立——它是 11 body / 53 geom / 24 个接触约束的物理求解成本，**不是平台开销**；"
              "平台层 B 段 +43%、live 取帧形态 E 段再降至约 B 的 61%。SimpleCore 侧 track "
              "引擎与平台几乎持平（+15.6%），但**每帧 snapshot 成本极高**（C 段 −91.7%），"
              "说明取帧路径（而非物理）是 SimpleCore live 的主要瓶颈——已作为优化候选上报。",
              ""]
    if "crossrun" in m and m["crossrun"].get("presets"):
        L += ["## ⑥ 跨轮核对（同机多轮独立采集，对外引用取各轮较低值）", "",
              "| preset | 采集轮数/有效 | 有效轮各轮 RTF median | **对外引用值** | 跨轮波动 | 全为非空闲采 | 负载可比性(⑫) | 剔除旧方法样本 |",
              "|---|---|---|---|---|---|---|---|"]
        for p, r in m["crossrun"]["presets"].items():
            lc = r.get("load_comparability") or {}
            ex = r.get("excluded_samples") or []
            L.append(f"| {p} | {r['runs']}/{r.get('runs_valid','?')} | " +
                     " / ".join(f"{v:g}×" for v in r["rtf_median_values"]) +
                     f" | **{r['rtf_external_claim']}×**"
                     + ("⚠" if r.get("runs_valid", 0) < 3 else "") + " | "
                     f"±{r['rtf_spread_pct']}% | "
                     f"{r['all_runs_non_idle']} | {lc.get('status')} "
                     f"({lc.get('reason','')}) | {len(ex)} 条 |")
        L += ["", f"> 引用规则：{m['crossrun']['rule']}", ""]
        if any(r.get("runs_valid", 0) < 3 for r in m["crossrun"]["presets"].values()):
            L += ["", "> ⚠ 标注：有效轮数 <3 的对外值**样本量不足**，只可作数量级"
                  "参照、不宜写成精确承诺（quad 因刚交付、且早期凭证多被自并发作废，"
                  "有效轮最少）。夜间空闲窗口重采后会补齐。", ""]
        _scc = m["crossrun"].get("self_concurrent_credentials") or {}
        if _scc:
            L += ["", f"### ⑥.1 自并发作废的凭证（{len(_scc)} 张，整张不计入任何数字）", "",
                  "> RTF 分母是墙钟秒。若两次采集时间窗重叠，说明机器上同时跑着"
                  "**两个我自己的收集器**在抢 CPU——此时数字测量的不再是机器能力，"
                  "而是我自己。这类样本是**无效**，不是「波动大」，且污染的是整张凭证"
                  "（RTF / live 分位 / 冷启动同时失真），故整张作废而非只废一行。",
                  "> 成因（如实记录，是我的操作失误）：前台运行被 hook 取消时脚本其实"
                  "仍在后台跑完，我误判失败又起一次，导致两轮采集窗重叠。", "",
                  "| 凭证 | 与之重叠的采集 | 该凭证 RTF median（已作废） |", "|---|---|---|"]
            _rtfmap = {}
            for f in sorted(CREDS.glob("v1_numbers_*.json")):
                try:
                    dd = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                _rtfmap[f.name] = {
                    pp: rr.get("rtf_median") for pp, rr in
                    (((dd.get("measures") or {}).get("rtf") or {}).get("presets")
                     or {}).items() if rr.get("status") == "ok"}
            for k, v in sorted(_scc.items()):
                _rm = ", ".join(f"{pp} {vv}×" for pp, vv in (_rtfmap.get(k) or {}).items())
                L.append(f"| `{k}` | {', '.join(x[-16:-5] for x in v)} | {_rm or '—'} |")
            L += [""]
        _ex_all = [(p, e) for p, r in m["crossrun"]["presets"].items()
                   for e in (r.get("excluded_samples") or [])]
        if _ex_all:
            L += ["", "> **已剔除、不参与对外数字的历史样本**（方法不同分布，仅作方法演进证据）：",
                  ">", ""]
            L += [f"> - `{e['credential']}` {p}：RTF {e['rtf_median']}× "
                  f"（`{e['method_version']}`）" for p, e in _ex_all]
            L += ["", "> 剔除理由：这些凭证按固定 10s 仿真窗取样，track 单轮墙钟仅 "
                  "13–19ms（噪声区），与当前 ≥2s 墙钟法不同分布，混池会把对外值拖偏。", ""]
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
          "5. **quad preset**：艾皮安已交付（main 13adaa2，`add_quad` + MuJoCo 真"
          "动力学 dt=0.002s），本报告 quad 行为实测值；其 ctrl=0 静置不飞属物理"
          "正确态，悬停工况数字需带 `QuadController` 另测（未计入本表）。",
          "6. **自并发作废**：磁盘 15 张凭证里 7 张因**采集窗与另一次采集重叠**整张"
          "作废（RTF 分母是墙钟秒，重叠=我自己的两个收集器在抢 CPU，测的不是"
          "机器）；作废后每 preset 剩余有效轮数见 §6 表 `采集轮数/有效` 列，逐张可查。"
          "此前对外引用的 59.5×/577.4× 出自重叠窗口，"
          "已撤回并以无重叠轮次重出（65.7×/567.4×/32.9×）。",
          "7. **冷启动双峰**：trial 呈 ~0.515s 离散档位（非抖动），同码复测可落在"
          "不同档，属机器状态（缓存冷热/杀软/并发）而非代码回归；故对外给区间且"
          "**延迟类取较高值**（与吞吐类口径⑧取较低值方向相反，防承诺最好看数字）。",
          "8. 所有数字可从凭证 JSON 逐位重算（trials/samples 全精度落盘，"
          "`serialization=full_float64_str`，与 D-04 基线同纪律）；页首"
          "`--only crossrun` 可零成本重算聚合，不重跑机器。", ""]
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
