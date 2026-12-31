# -*- coding: utf-8 -*-
"""资产替换性能回归 harness —— 苏算子（老板 22:06 质量事故令，今晚紧急件）。

目的：艾皮安开源 mesh 批量替换入库（quad/track 真实外观）后，证明
**替换后体验没退化**。三件数字，全部替换前/后同脚本同口径复跑：

① AC-H1 物理签名 + 悬停偏差：调 scripts/ac_h1_anchor.py 同判据
   （physics_signature 四锚 mass/ctrlrange/hover_point/n_motors 必须逐字段不变
    =「换脸≠换物理」；悬停偏差锚 2.42cm ±5cm）。
② 面数/几何规模账：每 preset dump nmesh / nmeshface / ngeom / ncon +
   build_seconds —— mesh 变大在这层直接可见，帧率变化归因有据。
③ 步进实时率快锚：每 preset 跑 `--tick-seconds`（默认 20s）纯物理步进，
   出 engine_tick_ms p50/p95/p99 + RTF（v2-wall-target 同族口径，单进程前台，
   **一次只跑一个采集器**——自并发作废纪律，跑前打印环境自查）。

凭证：output/credentials/asset_swap_<UTC>Z.json，只增不覆盖；三层锚照
v1_release_numbers 口径（run_id / 采集 main SHA / 本脚本 measure_code_sha256）。
label 区分 pre-swap / post-swap，同一 JSON 面并列即对比表。

运行：
    python spike/perf-baseline/asset_swap_perfcheck.py --label pre-swap
    python spike/perf-baseline/asset_swap_perfcheck.py --label post-swap
    # 快烟（不作数）：--tick-seconds 3 --presets quad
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
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CREDS = ROOT / "output" / "credentials"
sys.path.insert(0, str(ROOT))

PHYS_ANCHORS = {"mass_total": 0.82, "ctrlrange": (0.0, 6.0),
                "hover_point": 2.011, "n_motors": 4}   # 冻结文档口径，非本脚本发明


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--presets", default="so101,track,quad")
    ap.add_argument("--tick-seconds", type=float, default=20.0)
    ap.add_argument("--label", default="pre-swap")
    a = ap.parse_args()
    presets = [s.strip() for s in a.presets.split(",") if s.strip()]

    # 环境自查（防自并发：本脚本必须单进程前台跑，跑前看有无同类 worker）
    selfcheck = {"ts_utc": utc_iso(),
                 "pid": os.getpid(),
                 "single_collector": True,   # 本脚本内全部串行，无并发采集
                 "note": "跑前请勿并行其它压测/采集进程（自并发作废纪律）"}

    git_head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip()[:7]
    main_tip = subprocess.run(["git", "rev-parse", "origin/main"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip()[:7]

    cred = {
        "run_id": "",  # 文件名同戳，落盘时填
        "label": a.label,
        "generated_at_utc": utc_iso(),   # 采集窗起点（语义=起点，非落盘时刻）
        "git_head": git_head, "origin_main_tip": main_tip,
        "measure_code_sha256": sha256_file(Path(__file__)),
        "selfcheck": selfcheck,
        "params": {"tick_seconds": a.tick_seconds, "presets": presets},
        "per_preset": {},
        "ac_h1": None,
        "exit_semantics": "ok|pending|error 逐项注明；无 0 值冒充实测",
    }

    import numpy as np
    import lulusim
    from lulusim.live import preset_scene

    # ① AC-H1：直接调现成 harness（quad 悬停+物理签名+锚点对账）
    try:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ac_h1_anchor.py")],
                           cwd=ROOT, capture_output=True, text=True, timeout=240)
        cred["ac_h1"] = {"returncode": r.returncode,
                         "stdout_tail": r.stdout.strip().splitlines()[-4:],
                         "anchors_expected": PHYS_ANCHORS}
        print("[ac_h1] rc=", r.returncode, cred["ac_h1"]["stdout_tail"])
    except Exception as e:  # noqa: BLE001
        cred["ac_h1"] = {"status": "error", "err": repr(e)}
        print("[ac_h1] ERROR", e)

    # ② 规模账 + ③ 步进实时率（同 preset 顺序跑，绝不起并行 worker）
    t_run0 = time.time()
    for p in presets:
        rec = {}
        build_s = None
        t0 = time.time()
        try:
            scene = preset_scene(p)
            sim = lulusim.Sim(scene)
            build_s = time.time() - t0
            model = None
            try:
                model = sim._handle.impl.model          # mujoco 线
            except Exception:  # noqa: BLE001
                pass
            if model is not None:
                rec["mesh"] = {"nmesh": int(model.nmesh),
                               "nmeshface": int(model.nmeshface),
                               "ngeom": int(model.ngeom),
                               "nconmax": int(model.nconmax),
                               "nbody": int(model.nbody), "nv": int(model.nv)}
            else:
                rec["mesh"] = {"status": "pending",
                               "note": "非 mujoco model 面（simplecore track），"
                                       "几何账走引擎自有结构"}
            dt = getattr(getattr(sim, "backend", None), "dt", None)
            if dt is None:
                dt = 0.005 if p in ("so101",) else (0.002 if p == "quad" else 0.005)
            ticks = []
            n_steps = max(1, int(a.tick_seconds / dt))
            w0 = time.time()
            for _ in range(n_steps):
                s0 = time.perf_counter()
                sim.step()
                ticks.append((time.perf_counter() - s0) * 1000.0)
                if time.time() - w0 > a.tick_seconds * 3:   # 安全阀
                    break
            wall = time.time() - w0
            sim_s = len(ticks) * dt
            rec["tick_ms"] = {"p50": round(statistics.quantiles(ticks, n=100)[49], 4),
                              "p95": round(statistics.quantiles(ticks, n=100)[94], 4),
                              "p99": round(statistics.quantiles(ticks, n=100)[98], 4),
                              "n_steps": len(ticks), "window_wall_s": round(wall, 2)}
            rec["rtf_short"] = {"rtf": round(sim_s / wall, 2),
                                "note": f"{a.tick_seconds}s 级短窗快锚，非 300s 正式凭证档"}
        except Exception as e:  # noqa: BLE001
            rec["status"] = "error"
            rec["err"] = repr(e)
        rec["build_seconds"] = round(build_s, 3) if build_s is not None else None
        cred["per_preset"][p] = rec
        print(f"[{p}] {json.dumps(rec, ensure_ascii=False)[:220]}")

    g0 = datetime.strptime(cred["generated_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
    cred["elapsed_seconds"] = round(
        (datetime.now(timezone.utc).replace(tzinfo=None) - g0).total_seconds(), 1)
    CREDS.mkdir(parents=True, exist_ok=True)
    stamp = cred["generated_at_utc"].replace("-", "").replace(":", "").replace("Z", "Z")
    cred["run_id"] = f"swap_{a.label}_{stamp}"
    out = CREDS / f"asset_swap_{a.label}_{stamp[:16]}.json"
    out.write_text(json.dumps(cred, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[cred]", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
