# -*- coding: utf-8 -*-
"""T3' quad 正式证据包（QA-M1-C-EVIDENCE-001 对齐，严过关 453d7d0 复核整改）。

整改四条逐条落：
  [1] result_json 顶层四键：commit_sha / tested_commit / env / criteria
      ——被测态=quad 分支 ada3985（quad 未合 main，勿与 c9f4ad6 混）
  [2] manifest.json（字段名逐字：result_json / commit_sha / 证据文件键）
  [3] **全量 solver_warning 事件原件 jsonl**：重跑发散工况（我 H1 初版阻尼
      符号写反的实录复现——非平台缺陷，是活通道实证），count+首/末条原文+
      越界 z 峰值/excess 一并入 result_json
  [4] H1/H2 主口径定位为**旁证**归档（严 #37 复跑全流程后转正式）

用法（ada3985 检出内）：
  LULUSIM_ROOT=<ada3985检出> python user-tests/m1/t3p_quad_evidence.py
输出：user-tests/m1/evidence_t3quad/（拷回 dev/yan-api 入库）
"""
import datetime
import json
import os
import subprocess
import sys

import numpy as np

LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向含 quad 的检出（dev/ai-pian ada3985）")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)
import lulusim  # noqa: E402
from lulusim.tasks import QuadController  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CRITERIA = "QA-M1-LIB-001 v1.7"
CASE = "T3-QUAD"
G = 9.81
TOL = 0.05


def tested_commit():
    try:
        return subprocess.check_output(
            ["git", "-C", LULUSIM_ROOT, "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


def env_fp():
    fp = {"os": os.name, "python": sys.version.split()[0],
          "time_utc": datetime.datetime.now(
              datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    for mod in ("numpy", "mujoco"):
        try:
            fp[mod] = __import__(mod).__version__
        except Exception:
            fp[mod] = None
    return fp


def build(pos=(0, 0, 1.0)):
    scene = lulusim.Scene()
    scene.add_ground()
    scene.add_quad(name="drone", pos=pos)
    return lulusim.Sim(scene)


def collect(sim, sw):
    for e in sim.read_state().events:
        if e.get("kind") == "solver_warning":
            sw.append({"t": sim.time, **e})


def divergent_run(n_s=5.0, zi=1.0):
    """H1 初版误植复现：高度阻尼项符号写反（+4.5vz→下坠减推力正反馈）。
    平台 bounds 监测必须全程出声——活通道实录。"""
    sim = build()
    dr = sim.robot("drone")
    v = QuadController(dr).verify_against()
    mass = v["mass_kg"]
    mix = np.array(v["mix"], float)
    mix_inv = np.linalg.pinv(mix)
    dt = sim.physics_dt
    sw, z_prev, vz = [], None, 0.0
    z_peak, z_peak_excess = 0.0, 0.0
    zmax_bound = sim.sanity_thresholds["bounds"][5]
    for i in range(int(n_s / dt)):
        p = dr.get_pose()
        pos = np.array(p["pos"])
        q = np.array(p["quat"]) / np.linalg.norm(p["quat"])
        w, x, y, z = q
        roll = np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
        pitch = np.arcsin(np.clip(2 * (w * y - z * x), -1, 1))
        om = np.array(sim.read_state().qvel)[3:6]
        ez = zi - pos[2]
        if z_prev is not None:
            vz = 0.9 * vz + 0.1 * (pos[2] - z_prev) / dt
        z_prev = pos[2]
        T = mass * (G + 10.0 * ez + 4.5 * vz)          # ← 符号误植（已修正于主脚本）
        tau = np.array([-18.0 * roll - 2.2 * om[0],
                        -18.0 * pitch - 2.2 * om[1], 0.0])
        f = np.clip(mix_inv @ np.array([T, *tau]), 0.0, 6.0)
        dr.set_ctrl({f"t{k+1}": float(fk) for k, fk in enumerate(f)})
        sim.step(1)
        collect(sim, sw)
        if pos[2] > z_peak:
            z_peak = pos[2]
            z_peak_excess = pos[2] - zmax_bound
    return sw, z_peak, z_peak_excess


def main():
    evdir = os.path.join(HERE, "..", "..", "user-tests", "m1",
                         "evidence_t3quad")
    evdir = os.path.abspath(os.environ.get("T3EV_OUT", evdir))
    sub = os.path.join(evdir, CASE)
    os.makedirs(sub, exist_ok=True)
    sha = tested_commit()
    res = {"case": CASE, "commit_sha": sha, "tested_commit": sha,
           "env": env_fp(), "criteria": CRITERIA,
           "role": "旁证（H1/H2 主口径不替代 C-07；严 #37 复跑后转正式）"}
    files = {}

    # ---- 活通道实录：发散工况全量事件 ----
    sw, zpk, exc = divergent_run()
    ef = os.path.join(sub, "solver_warning_events.jsonl")
    with open(ef, "w", encoding="utf-8") as f:
        for e in sw:
            f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
    files["solver_warning_events_file"] = "solver_warning_events.jsonl"
    res["divergent_probe"] = {
        "count": len(sw), "first": sw[0] if sw else None,
        "last": sw[-1] if sw else None,
        "z_peak_m": round(zpk, 4), "bounds_z_max_m": round(
            build().sanity_thresholds["bounds"][5], 2),
        "excess_at_peak_m": round(exc, 4),
        "note": "H1 初版阻尼符号误植复现（用户侧错误实录，非平台缺陷）；"
                "bounds 越界每帧出声=API-021a quad 路径生效"}

    # ---- N1~N4/H1/H2 重跑（主脚本同判据）----
    sys.path.insert(0, HERE)
    import t3p_quad_lulusim as t3
    res["N1"] = t3.n1_freefall()
    res["N2"] = t3.n2_clamp()
    res["N3"] = t3.n3_events_channel()
    res["N4"] = t3.n4_mixer()
    dev, nsw = t3.h1_selfwritten()
    res["H1"] = {"dev_max_m": round(dev, 4), "pass": bool(dev <= TOL),
                 "solver_warnings": nsw}
    errs, nsw2 = t3.h2_platform([[0.3, 0, 1.0], [0.3, 0.3, 1.0], [0, 0.3, 1.0]])
    res["H2"] = {"wp_err_m": errs, "pass": bool(all(e <= TOL for e in errs)),
                 "solver_warnings": nsw2}
    rf = os.path.join(sub, "quad_scoring.jsonl")
    with open(rf, "w", encoding="utf-8") as f:
        for k in ("N1", "N2", "N3", "N4", "H1", "H2"):
            f.write(json.dumps({"item": k, **{
                kk: vv for kk, vv in res[k].items() if kk != "mix"}},
                ensure_ascii=False, default=str) + "\n")
    files["quad_scoring"] = "quad_scoring.jsonl"

    verdict = "PASS" if all([
        res["N1"]["freefall_ok"], res["N1"]["landed_ok"], res["N1"]["no_nan"],
        res["N1"]["z_start_is_1p06"], res["N2"]["clamp_ok"],
        res["N3"]["drain_ok"], res["N3"]["alive_ok"], res["N4"]["n4_ok"],
        res["H1"]["pass"], res["H2"]["pass"], len(sw) > 0]) else "FAIL"
    res["verdict"] = verdict
    json.dump(res, open(os.path.join(sub, "result_json.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=2,
              default=str)
    man = {"result_json": "result_json.json", "commit_sha": sha,
           "tested_commit": sha, "solver_warning_count": len(sw),
           "divergent_z_peak_m": round(zpk, 4),
           "quad_scoring_items": 6}
    man.update(files)
    json.dump(man, open(os.path.join(sub, "manifest.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[T3EV] verdict={verdict} tested={sha[:7]} 事件原件={len(sw)}条 "
          f"z_peak={zpk:.2f}m excess@peak={exc:.2f}m | 输出:", sub)
    return verdict == "PASS"


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
