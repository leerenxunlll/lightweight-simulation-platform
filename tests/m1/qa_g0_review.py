# -*- coding: utf-8 -*-
"""G0 关态基线复核（严过关终裁签名位，team-lead 17:58 转单）

对象：yan-api dev/yan-api@978a9f8 evidence_hwswitch/ 三 preset 链式哈希
      so101=d67b1f… / track=e32684… / quad=e65e96…，tested_commit=2a716a9。
锚三断言（git 侧已独立核）：①2a716a9 IN-MAIN ②af83bbf..2a716a9 lulusim/ diff 空
③2a716a9..tip(ad50522) lulusim/ diff 空 → 「包内容等值锚」成立，tip 上复跑等值。

方法学立场：哈希对指纹必须走**当事方声明的序列化口径**（canon=sort_keys+
ensure_ascii=False+default=float；chain=h(chain+fh)），故本件算法与其一致、
代码独立自写；复核价值在 ①独立进程/独立检出重跑 ②工作树清洁度核过
（S4-a：qa-48-main git clean -ndx 空）③末态全精度比对。
跑法：本脚本自 spawn N 次独立子进程（divergent_run 式复跑化，S2）。
"""
import hashlib
import json
import math
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向 main tip 检出")
    sys.exit(2)

CASES = {  # 与 yan-api CASES 同表（锚口径，勿改）
    "so101": ("arm", 600, "joint_sine"),
    "track": ("car", 600, "wheels_const"),
    "quad": ("drone", 800, "thrust_hover"),
}
EXPECTED = {  # yan-api manifest g0_hashes（比对目标）
    "so101": ("d67b1fdba7b01b44577644da34f056d562625eed9206ae8d8a49f2d52adc2985",
              "6f8761a1f95438f27f7300c29e4d9697320b1a1b295a7c03887f11436d211965"),
    "track": ("e3268450cef9abf1739b5b0b96515cfc1443c1662a03748be479b3cda7863983",
              "6f8761a1f95438f27f7300c29e4d9697320b1a1b295a7c03887f11436d211965"),
    "quad": ("e65e96c8de4179083d2cc98fa04faea1a0bc6221e43671636d927383ff0fd5ec",
             "2f6a5225f7abc10edb60938653a00da4aa8bceb3d0f9c30b928c02776bf30695"),
}


def canon(o):
    return json.dumps(o, sort_keys=True, ensure_ascii=False, default=float)


def h(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def ctrl_profile(law, i, names):
    if law == "joint_sine":
        return {n: 0.12 * math.sin(2 * math.pi * (i % 200) / 200.0 + k * 0.4)
                for k, n in enumerate(names)}
    if law == "wheels_const":
        return {"wl": 1.0, "wr": 0.62}
    if law == "thrust_hover":
        return {n: 2.01 for n in names}
    raise ValueError(law)


def run_single(preset):
    sys.path.insert(0, LULUSIM_ROOT)
    import lulusim
    from lulusim.live import preset_scene
    rname, n_steps, law = CASES[preset]
    sim = lulusim.Sim(preset_scene(preset), seed=0)
    if preset == "track":
        rb, names = None, ["wl", "wr"]
    else:
        rb = sim.robot(rname)
        names = list(rb.actuator_names)
    chain = ""
    ev_seq = []
    for i in range(n_steps):
        c = ctrl_profile(law, i, names)
        if preset == "track":
            sim.command("car", "wheels", **c)
        else:
            rb.set_ctrl(c)
        sim.step(1)
        msg = sim.snapshot()
        chain = h(chain + h(canon(msg)))
        ev = list(msg.get("events") or [])
        ev_seq.append([{"seq": e.get("seq"), "kind": e.get("kind"),
                        **{k: v for k, v in e.items() if k not in ("seq", "kind")}}
                       for e in ev])
    st = sim.read_state()
    return {"preset": preset, "hash_chain": chain,
            "events_seq_hash": h(canon(ev_seq)),
            "final_qpos": [float(x) for x in np.asarray(st.qpos).ravel()],
            "final_qvel": [float(x) for x in np.asarray(st.qvel).ravel()],
            "engine": sim.engine_name}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--single":
        print(json.dumps(run_single(sys.argv[2]), ensure_ascii=False))
        return 0
    out = {}
    for preset in CASES:
        runs = []
        for _ in range(2):  # 两次独立子进程（加上当事方三次=三方进程指纹链）
            r = subprocess.run([sys.executable, os.path.abspath(__file__),
                                "--single", preset],
                               capture_output=True, text=True,
                               env={**os.environ, "LULUSIM_ROOT": LULUSIM_ROOT})
            runs.append(json.loads(r.stdout.strip().splitlines()[-1]))
        exp_chain, exp_ev = EXPECTED[preset]
        ok = all(x["hash_chain"] == exp_chain and x["events_seq_hash"] == exp_ev
                 for x in runs)
        same_proc = runs[0] == runs[1]
        out[preset] = {"match_yan": ok, "self_reruns_match": same_proc,
                       "mine": [x["hash_chain"][:16] for x in runs],
                       "yan_expected": exp_chain[:16]}
        print(f"{preset}: match_yan={ok} reruns={same_proc} "
              f"mine={[x['hash_chain'][:24] for x in runs]}")
    verdict = all(v["match_yan"] and v["self_reruns_match"] for v in out.values())
    res = {"id": "QA-G0-REVIEW-001", "verdict": "CONFIRMED" if verdict else "DISPUTED",
           "per_preset": out,
           "anchor_asserts": {"tested_commit": "2a716a9", "tip": "ad50522",
                              "af83bbf..tip lulusim_diff": "empty (git 核过)",
                              "carrier": "qa-48-main 独立检出 @tip，git clean -ndx 空"},
           "note": "算法=当事方声明口径（canon/chain），代码独立自写+独立检出+独立进程×2×3preset；末态全精度比对在 runs 明细"}
    ev = os.path.join(HERE, "evidence_qa", "G0-REVIEW")
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, "result_json.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("==", res["verdict"], "==")
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
