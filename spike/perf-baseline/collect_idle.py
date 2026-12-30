# -*- coding: utf-8 -*-
"""空闲条件门控采集（R-01 配套）：等到机器空闲再跑基线，产出
`idle_condition_met=true` 的凭证。

背景：R-01 整改后凭证自带 `env.background_load`。机器被同事任务占用时
采集的凭证 idle_condition_met=false，只能作执行证据不作正式基线。
本脚本轮询 CPU 直到连续 N 次采样 < threshold 才触发 bench_physics.py；
超时则退出码 3（**不产出假凭证**——宁可不采，不许标绿）。

运行：
    python spike/perf-baseline/collect_idle.py
    python spike/perf-baseline/collect_idle.py --threshold 10 --consecutive 3 --timeout 1800
    # V1 对外数字（任务 #41 夜间窗口补采 idle=true 凭证）：
    python spike/perf-baseline/collect_idle.py --target v1 --timeout 28800
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent


def utc_stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def main() -> int:
    ap = argparse.ArgumentParser(description="等空闲再采基线（R-01）")
    ap.add_argument("--threshold", type=float, default=10.0, help="CPU%% 空闲判据")
    ap.add_argument("--consecutive", type=int, default=3, help="连续达标次数")
    ap.add_argument("--timeout", type=int, default=1800, help="最长等待秒")
    ap.add_argument("--target", choices=["bench", "v1"], default="bench",
                    help="bench=旧 M1 基线（默认，保持原行为）；"
                         "v1=V1 对外数字（任务 #41 夜间窗口补采用）")
    ap.add_argument("--v1-args", default="--presets so101,track,quad --repeats 5 "
                    "--wall-target 2 --live-seconds 65 --cold-runs 5",
                    help="--target v1 时追加给 v1_release_numbers.py 的参数")
    args = ap.parse_args()
    try:
        import psutil
    except ImportError:
        print("需要 psutil：python -m pip install psutil", file=sys.stderr)
        return 2
    t0 = time.time()
    hits = 0
    last = None
    samples = []
    while time.time() - t0 < args.timeout:
        last = psutil.cpu_percent(interval=1.0)
        samples.append({"t_offset_s": round(time.time() - t0, 1), "cpu_percent": last})
        hits = hits + 1 if last < args.threshold else 0
        print(f"[wait] cpu={last:5.1f}% hits={hits}/{args.consecutive} "
              f"elapsed={time.time()-t0:5.0f}s", flush=True)
        if hits >= args.consecutive:
            print("[idle] 达标，启动采集 →")
            if args.target == "v1":
                cmd = [sys.executable, str(HERE / "v1_release_numbers.py")]
                cmd += args.v1_args.split()
            else:
                cmd = [sys.executable, str(HERE / "bench_physics.py")]
            rc = subprocess.run(cmd).returncode
            # 门控只保证"起跑瞬间空闲"；被测脚本自己会在凭证里再记一次
            # before/after background_load（严过关条件①），长跑中途被占用
            # 会照实记 idle_condition_met=false，不靠外层门控背书。
            return rc
    # **超时不产假绿，但也不能只留一行 stderr**：严过关条件①明确「夜间门控
    # 仍失败时，把退出码 3 的日志作为凭证归档」——门控失败本身是环境证据，
    # 是他上报调整阈值/换机的依据。落一份 append-only 的尝试记录。
    gate_dir = Path(__file__).resolve().parents[2] / "output" / "credentials"
    gate_dir.mkdir(parents=True, exist_ok=True)
    HERE_GATE = gate_dir
    rec = HERE_GATE / f"idle_gate_attempt_{utc_stamp()}.json"
    rec.write_text(json.dumps({
        "gate": "collect_idle", "exit_code": 3, "outcome": "timeout_not_collected",
        "attempted_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "params": {"threshold_percent": args.threshold,
                   "consecutive": args.consecutive, "timeout_seconds": args.timeout,
                   "target": args.target},
        "waited_seconds": round(time.time() - t0, 1),
        "samples": samples,
        "sample_stats": {
            "n": len(samples),
            "cpu_min": min((s["cpu_percent"] for s in samples), default=None),
            "cpu_median": (sorted(s["cpu_percent"] for s in samples)
                           [len(samples) // 2] if samples else None),
            "cpu_max": max((s["cpu_percent"] for s in samples), default=None),
            "below_threshold_count": sum(1 for s in samples
                                         if s["cpu_percent"] < args.threshold),
        },
        "note": ("超时未采集任何凭证（不产假绿）。本机为多人并发开发机，"
                 "空闲门控属环境条件而非脚本缺陷；按 QA 裁决（严过关 ⑫/条件①），"
                 "连续门控失败应作为证据上报以调整阈值或换机跑正式基线。"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[timeout] {args.timeout}s 内未满足空闲条件（最后 cpu={last}%）——"
          f"未采集任何凭证（不产假绿）；门控失败记录已落 {rec.name}",
          file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main())