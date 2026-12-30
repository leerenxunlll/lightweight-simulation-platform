# -*- coding: utf-8 -*-
"""凭证独立重算核对（「测试代码也要被测试」——基准脚本自身的断言工具）。

对每份凭证 JSON：从 wall_seconds_trials 独立重算 mean/best/median 三口径，
与落盘字段逐一核对（容差=落盘 round 位数，mean/best/median round 到 0.1）。
另含负向自校准：故意把一轮 trial 扰动 +1%，重算必须与落盘字段不一致
（证明核对有区分力，不是恒真断言）。

运行：python spike/perf-baseline/verify_credentials.py [凭证路径...]
      不带参数=核对 results/ 全部凭证。
历史凭证（v1.3 前 trials round 6 位）预期空转场景超差——如实报 WARN
（方法学证据保留，不作正式基线），新凭证必须全 PASS。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent


def recompute(r: dict) -> dict:
    walls = np.asarray(r["wall_seconds_trials"], dtype=float)
    n = r["steps_per_repeat"]
    dt = r["timestep_s"]
    total = float(walls.sum())
    return {
        "steps_per_s": round(n * len(walls) / total, 1),
        "steps_per_s_best": round(n / float(walls.min()), 1),
        "steps_per_s_median": round(n / float(np.median(walls)), 1),
        "us_per_step": round(total / (n * len(walls)) * 1e6, 3),
        "us_per_step_median": round(float(np.median(walls)) / n * 1e6, 3),
        "realtime_factor": round(n * dt * len(walls) / total, 1),
        "realtime_factor_median": round(n * dt / float(np.median(walls)), 1),
    }


def check(path: Path) -> tuple[bool, list[str]]:
    d = json.loads(path.read_text(encoding="utf-8"))
    issues = []
    for r in d["results"]:
        if "steps_per_s_median" not in r:
            issues.append(f"{r['scenario']}: 旧版凭证无 median 字段（跳过重算）")
            continue
        rc = recompute(r)
        for k, v in rc.items():
            got = r.get(k)
            if got is None:
                issues.append(f"{r['scenario']}.{k}: 字段缺失")
            elif abs(got - v) > max(0.11, abs(v) * 1e-6):
                issues.append(f"{r['scenario']}.{k}: 落盘 {got} vs 重算 {v}")
    # 负向自校准：扰动一轮 trial，重算 median/mean 必须偏离落盘值
    r0 = next((r for r in d["results"] if "steps_per_s_median" in r), None)
    neg_ok = None
    if r0 is not None:
        tampered = dict(r0)
        tampered["wall_seconds_trials"] = list(r0["wall_seconds_trials"])
        tampered["wall_seconds_trials"][0] *= 1.01
        rc = recompute(tampered)
        neg_ok = (abs(rc["steps_per_s"] - r0["steps_per_s"]) > 0.1
                  or abs(rc["steps_per_s_best"] - r0["steps_per_s_best"]) > 0.1
                  or abs(rc["steps_per_s_median"] - r0["steps_per_s_median"]) > 0.1)
        if not neg_ok:
            issues.append("负向自校准 FAIL：扰动 trial 后重算仍与落盘一致（核对无区分力）")
    return (len(issues) == 0), issues


def is_legacy(d: dict) -> bool:
    """v1.3 前凭证判定：显式标记优先（serialization=="full_float64_str"
    → 非 legacy）；无标记的历史凭证按 idle 场景 trials 是否全部呈 6 位
    round 特征兜底（严过关小建议已采纳：显式标记优于启发式，避免全精度
    trial 偶然等于 round(w,6) 被误判）。"""
    if d.get("serialization") == "full_float64_str":
        return False
    for r in d["results"]:
        if r["scenario"] == "simplecore_idle":
            ws = r["wall_seconds_trials"]
            if all(abs(w - round(w, 6)) < 1e-18 for w in ws):
                return True
    return False


def main() -> int:
    paths = [Path(p) for p in sys.argv[1:]] or sorted(
        (HERE / "results").glob("perf_baseline_*.json"))
    all_new_pass = True
    for p in paths:
        ok, issues = check(p)
        tag = "PASS" if ok else ("WARN(legacy)" if is_legacy(
            json.loads(p.read_text(encoding="utf-8"))) else "FAIL")
        print(f"[{tag}] {p.name}")
        for i in issues:
            print(f"    {i}")
        if not ok and not is_legacy(json.loads(p.read_text(encoding="utf-8"))):
            all_new_pass = False
    print(f"\n结论: {'PASS（历史凭证超差为 v1.3 前已知精度问题，如实保留）' if all_new_pass else 'FAIL——新凭证存在不可重算字段'}")
    return 0 if all_new_pass else 1


if __name__ == "__main__":
    sys.exit(main())