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
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent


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
    while time.time() - t0 < args.timeout:
        last = psutil.cpu_percent(interval=1.0)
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
            # 门控只保证"起跑瞬间空闲"；v1 脚本自己会在凭证里再记一次
            # before/after background_load（严过关条件①），长跑中途被占用
            # 会照实记 idle_condition_met=false，不靠外层门控背书。
            return rc
    print(f"[timeout] {args.timeout}s 内未满足空闲条件（最后 cpu={last}%）——"
          f"未采集任何凭证（不产假绿）", file=sys.stderr)
    return 3


if __name__ == "__main__":
    sys.exit(main())