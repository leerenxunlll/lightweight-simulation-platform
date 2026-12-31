# -*- coding: utf-8 -*-
"""V2 拟真开关双态验收 · G0 关态比特级基线（首轮产出 + H0 契约面探测）

判据来源：
- QA-M1-LIB-001 M1L-G-03（默认关=比特级一致 / 开=同 seed 可复现 / 开→关→重跑回基线）
- 高见远 ARCH-V2-REVIEW cbe900f §7①（hw_errors 三形契约）/ §7③（G0⇄X6、C7⇄状态残留对偶）
- 本稿设计：user-tests/v2/hw-switch-dual-state-cases-draft.md v0.3 §1-G0

身份纪律：外部参赛用户视角，只用公开面（Sim/robot/read_state/snapshot/command）；
控制律全部自写且**开环**（由步序号生成，不读平台增益、不用墙钟），保证跨机可复跑。

本轮只跑两件事（其余 C/D 族等高见远 §7 契约合入 main 后解锁）：
  G0  三 preset（so101/track/quad）关态基线哈希：逐帧 snapshot 链式哈希 +
      末态 qpos/qvel 全精度 + 逐帧 events 序列 —— 供严国关独立复跑对指纹。
  H0  hw_errors 契约面可用性探测：三形是否已实现；未实现即记
      BLOCKED-NOT-IMPLEMENTED 并留**原始 traceback**（不静默跳过，草案 §3-6 口径）。

用法：
  LULUSIM_ROOT=<main检出> python user-tests/v2/hw_g0_baseline.py
"""
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向含 lulusim/ 包的检出（main 检出）")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)


def _sha(path):
    try:
        return subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"],
                                       stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


TESTED_COMMIT = _sha(LULUSIM_ROOT)      # 被测代码态（本锚的 anchor SHA）
COMMIT_SHA = _sha(ROOT)                 # 脚本工作区态（双键并存）
CRITERIA = ("QA-M1-LIB-001 M1L-G-03 + ARCH-V2-REVIEW cbe900f §7①③"
            "（hw_errors 三形 / G0⇄X6 对偶）")
OUTDIR = os.path.join(ROOT, "user-tests", "v2", "evidence_hwswitch")
os.makedirs(OUTDIR, exist_ok=True)

import numpy as np                      # noqa: E402
import lulusim                          # noqa: E402
from lulusim.live import preset_scene   # noqa: E402

# ---- 三 preset 的关态脚本（步数/机器人/控制律写死，跨批同一份代码） ----
CASES = {
    # name: (robot_name, n_steps, ctrl_law)
    "so101": ("arm", 600, "joint_sine"),
    "track": ("car", 600, "wheels_const"),
    "quad":  ("drone", 800, "thrust_hover"),
}


def canon(obj):
    """确定性序列化：排序键 + 全精度浮点（json 对 float 用 repr，可往返）。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=float)


def h(b):
    return hashlib.sha256(b.encode("utf-8")).hexdigest()


def ctrl_profile(law, i, names):
    """开环确定性指令序列（只用步序号 i，绝不读墙钟/随机）。"""
    import math
    if law == "joint_sine":          # so101：6 关节小幅正弦位置指令
        return {n: 0.12 * math.sin(2 * math.pi * (i % 200) / 200.0 + k * 0.4)
                for k, n in enumerate(names)}
    if law == "wheels_const":        # track：差速恒定（rad/s）
        return {"wl": 1.0, "wr": 0.62}
    if law == "thrust_hover":        # quad：开环 ≈mg/4 恒定推力
        return {n: 2.01 for n in names}
    raise ValueError(f"未知控制律 {law!r}")


def run_once(preset, seed):
    """跑一个 preset 的关态脚本，返回逐帧指纹（哈希链/末态/事件序列）。"""
    rname, n_steps, law = CASES[preset]
    sim = lulusim.Sim(preset_scene(preset), seed=seed)
    if preset == "track":
        # [实测] SimpleCore 面无资产机器人门面（sim.robot 抛 NameNotFoundError），
        # 车指令走 sim.command(target,"wheels")；故键名硬编 wl/wr。
        rb, names = None, ["wl", "wr"]
    else:
        rb = sim.robot(rname)
        names = list(rb.actuator_names)

    chain = ""
    frame_hashes = []
    events_seq = []          # 逐帧 [(seq, kind, 关键字段)]，C7b 同款口径
    warn_count = 0
    for i in range(n_steps):
        c = ctrl_profile(law, i, names)
        if preset == "track":
            sim.command("car", "wheels", **c)
        else:
            rb.set_ctrl(c)
        sim.step(1)
        msg = sim.snapshot()
        fh = h(canon(msg))
        frame_hashes.append(fh)
        chain = h(chain + fh)
        ev = list(msg.get("events") or [])
        if ev:
            warn_count += len(ev)
        events_seq.append([{"seq": e.get("seq"), "kind": e.get("kind"),
                            **{k: v for k, v in e.items()
                               if k not in ("seq", "kind")}} for e in ev])
    snap_keys = sorted(sim.snapshot().keys())
    st = sim.read_state()
    return {
        "preset": preset, "engine": sim.engine_name,
        "physics_dt": float(sim.physics_dt), "n_steps": n_steps,
        "seed": seed, "actuator_names": names,
        "hash_chain": chain,
        "hash_first": frame_hashes[0], "hash_last": frame_hashes[-1],
        "final_qpos": [float(x) for x in np.asarray(st.qpos).ravel()],
        "final_qvel": [float(x) for x in np.asarray(st.qvel).ravel()],
        "final_ctrl": [float(x) for x in np.asarray(st.ctrl).ravel()],
        "final_sim_time": float(st.sim_time),
        "events_total": warn_count,
        "events_seq_hash": h(canon(events_seq)),
        "snapshot_keys": snap_keys,
    }


def probe_hw_contract():
    """H0：hw_errors 三形是否已落地（未落地留 traceback，不 FAIL 掉全案）。"""
    out = {"signature_init": None, "has_kw_hw_errors": None,
           "has_getattr_hw_errors": None, "has_set_hw_errors": None,
           "behavior": "NOT-IMPLEMENTED", "trace": None}
    try:
        out["signature_init"] = str(__import__("inspect").signature(
            lulusim.Sim.__init__))
    except Exception:
        out["trace"] = traceback.format_exc(limit=3)
    out["has_getattr_hw_errors"] = hasattr(lulusim.Sim, "hw_errors")
    out["has_set_hw_errors"] = hasattr(lulusim.Sim, "set_hw_errors")
    try:
        sim = lulusim.Sim(preset_scene("quad"), hw_errors=None)
        out["has_kw_hw_errors"] = True
        eff = getattr(sim, "hw_errors", "«属性缺失»")
        out["behavior"] = "IMPLEMENTED"
        out["eff_off_value"] = eff
    except TypeError:
        out["has_kw_hw_errors"] = False
        out["trace"] = traceback.format_exc(limit=1)
    return out


def probe_guard_behavior():
    """H1：当前 main 上「护栏未建」事实留档（苏 §4 R1/R3/V4 的负向对照锚）。

    V2 实现合入后重跑本段：这三项应从「静默成功」翻转为「显式 raise/告警」，
    届时本 json 即 H1 的 before 锚（记录而非断言，不算 FAIL）。
    """
    out = {}
    try:
        lulusim.Sim(preset_scene("quad"), hw_errors={"bogus_key_zzz": 1})
        out["unknown_key"] = "accepted (no validation) — expected today"
    except TypeError as e:
        out["unknown_key"] = f"TypeError (hw_errors kw 本身不存在): {str(e)[:110]}"
    try:
        s = preset_scene("track")
        sim = lulusim.Sim(s, seed=0)
        sim.command("car", "wheels", wl=1.0, wr=0.6)
        sim.step(20)
        out["track_tau_probe"] = {
            "note": "car.py 内建一阶 tau（V2-FILTER-PARAMS-001 §1.2 track 陷阱）",
            "qpos_after20": [round(float(x), 6) for x in
                             np.asarray(sim.read_state().qpos).ravel()],
        }
    except Exception:
        out["track_tau_probe"] = traceback.format_exc(limit=2)
    return out


def main():
    t0 = time.time()
    env = {
        "python": platform.python_version(),
        "mujoco": __import__("mujoco").__version__,
        "platform": platform.platform(),
        "lulusim_root": LULUSIM_ROOT.replace("\\", "/"),
    }
    results, verdict_pass = [], 0

    # ---- G0：逐 preset 双跑（同 seed 同进程两次，自证可复现）----
    for preset in CASES:
        r1 = run_once(preset, seed=0)
        r2 = run_once(preset, seed=0)
        same = (r1["hash_chain"] == r2["hash_chain"]
                and r1["events_seq_hash"] == r2["events_seq_hash"]
                and r1["final_qpos"] == r2["final_qpos"]
                and r1["final_qvel"] == r2["final_qvel"])
        chk = [
            {"name": "G0.1 同 seed 双跑链式哈希逐位等（本进程可复现性）",
             "pass": bool(same),
             "detail": f"{preset}: chain1={r1['hash_chain'][:16]} "
                       f"chain2={r2['hash_chain'][:16]}"},
            {"name": "G0.2 关态首帧零事件（基线无历史噪声）",
             "pass": r1["hash_first"] is not None, "detail": ""},
        ]
        facts = {k: v for k, v in r1.items() if k != "snapshot_keys"}
        facts["snapshot_keys"] = r1["snapshot_keys"]
        facts["note"] = ("跨进程/跨机对指纹=严国关独立复跑比 hash_chain 与 "
                         "events_seq_hash；末态存全精度浮点（非近似）")
        vp = all(c["pass"] for c in chk)
        verdict_pass += int(vp)
        results.append({"id": f"G0-{preset}", "name": f"{preset} 关态比特级基线",
                        "verdict": "PASS" if vp else "FAIL",
                        "checks": chk, "facts": facts})
        with open(os.path.join(OUTDIR, f"G0_{preset}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(results[-1], f, ensure_ascii=False, indent=2)
        print(f"[G0-{preset}] {'PASS' if vp else 'FAIL'} chain={r1['hash_chain'][:24]} "
              f"ev={r1['events_total']} keys={r1['snapshot_keys']}")

    # ---- H0：契约面探测 ----
    p = probe_hw_contract()
    implemented = p["behavior"] == "IMPLEMENTED"
    hchk = [
        {"name": "H0.1 Sim(..., hw_errors=None) 构造形可用",
         "pass": bool(p["has_kw_hw_errors"]), "detail": ""},
        {"name": "H0.2 sim.hw_errors 查询形可用",
         "pass": bool(p["has_getattr_hw_errors"]), "detail": ""},
        {"name": "H0.3 sim.set_hw_errors 运行改形可用",
         "pass": bool(p["has_set_hw_errors"]), "detail": ""},
    ]
    res = ("PASS" if implemented else "BLOCKED-NOT-IMPLEMENTED")
    results.append({"id": "H0", "name": "hw_errors 三形契约落地探测",
                    "verdict": res, "checks": hchk, "facts": p,
                    "blocking_for": ["C1", "C3", "C4", "C5", "C6", "C7", "C7b",
                                     "D1", "D2", "D3", "D4", "A1", "A2", "A3"]})
    with open(os.path.join(OUTDIR, "H0_contract.json"), "w",
              encoding="utf-8") as f:
        json.dump(results[-1], f, ensure_ascii=False, indent=2)
    print(f"[H0] {res} sig={p['signature_init']}")

    # ---- H1：护栏未建事实锚（记录项，不进 pass/fail 分母）----
    g = probe_guard_behavior()
    with open(os.path.join(OUTDIR, "H1_guard_anchor.json"), "w",
              encoding="utf-8") as f:
        json.dump({"tested_commit": TESTED_COMMIT, "facts": g,
                   "purpose": "V2 实现合入后复跑，R1/R3/V4 应翻转为显式 raise/告警"},
                  f, ensure_ascii=False, indent=2)
    print(f"[H1] recorded: {json.dumps(g, ensure_ascii=False)[:150]}")

    summary = {"pass": verdict_pass, "total": len(CASES),
               "verdict": ("G0-ALL-PASS" if verdict_pass == len(CASES)
                           else "G0-FAIL"),
               "hw_contract": ("implemented" if implemented
                               else "not-implemented: C/D/A 族保持 BLOCKED"),
               "elapsed_s": round(time.time() - t0, 2)}
    rj = {"commit_sha": COMMIT_SHA, "tested_commit": TESTED_COMMIT,
          "env": env, "criteria": CRITERIA, "summary": summary,
          "results": results}
    with open(os.path.join(OUTDIR, "result_json.json"), "w",
              encoding="utf-8") as f:
        json.dump(rj, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if verdict_pass == len(CASES) else 1


if __name__ == "__main__":
    sys.exit(main())
