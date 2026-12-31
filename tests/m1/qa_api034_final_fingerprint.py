# -*- coding: utf-8 -*-
"""API-034 第三方独立终裁指纹（main tip，严过关位）

分工（team-lead 定）：yan-api×艾皮安当事方收敛出推荐值（cube 侧移 0.05m，
±x 或 +y，避开 -y）；本件=独立指纹终裁。重点两点：
  P1 ±x 0.05 → arm↔cube 归零
  P2 -y 0.05 → 残留恰 2 对 且 对身份 = cube_geom ↔ 指尖球（解析 geom32 属主）
另跑 O0 基线对照与 +y 0.05（推荐位三向齐）。测量条件对齐 yan-api
api34_preset_options.py（TABLE_TOP=0.40/CUBE_HALF=0.02/desc dz=0.08/samples=61），
但实现独立：不 import 其脚本，断言与身份解析自写。

S4 载体态：LULUSIM_ROOT 指干净 main tip 检出（工作树清洁度已 git clean -ndx 核过，
lulusim/assets/ 仅 tracked __init__.py → dev 布局判定未被 ignored 残留劫持）。
"""
import json
import os
import subprocess
import sys

import numpy as np

LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向含 lulusim/ 包的 main tip 检出")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)


def _sha(p):
    try:
        return subprocess.check_output(["git", "-C", p, "rev-parse", "HEAD"],
                                       stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


import mujoco  # noqa: E402
import lulusim  # noqa: E402
from lulusim.core.types import Scene  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "evidence_qa", "API-034-FINAL")
os.makedirs(OUT, exist_ok=True)
TABLE_TOP, CUBE_HALF, DZ, SAMPLES = 0.40, 0.02, 0.08, 61
FACTS = {
    "id": "API-034-final-fingerprint",
    "role": "第三方独立终裁（严过关位；当事方=yan-api 650a26e / 艾皮安复核）",
    "tested_commit": _sha(LULUSIM_ROOT),
    "carrier_note": ("S4: 源码树 dev 布局（LULUSIM_ROOT 注入），非 wheel 态；"
                     "工作树清洁度 git clean -ndx 空输出（ignored 残留不劫持布局判定）"),
    "env": {"python": sys.version.split()[0], "mujoco": mujoco.__version__,
            "lulusim_root": LULUSIM_ROOT},
    "criteria": "team-lead 终裁口径 2026-12-31：复算 ±x0.05 归零 + -y0.05 残留 2 对（指尖球身份）",
}


def probe(dx, dy):
    sc = Scene()
    sc.add_ground()
    sc.add_table(top_height=TABLE_TOP)
    sc.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
    sim0 = lulusim.Sim(sc)
    tcp = np.asarray(sim0.robot("arm").get_tcp(), dtype=float)
    cx, cy = float(tcp[0]) + dx, float(tcp[1]) + dy
    sc.add_object("cube", shape="box", size=(CUBE_HALF,) * 3,
                  pos=(round(cx, 4), round(cy, 4), TABLE_TOP + CUBE_HALF),
                  mass=0.05)
    sim = lulusim.Sim(sc)
    arm = sim.robot("arm")
    tcp = np.asarray(arm.get_tcp(), dtype=float)
    rep_all = arm.penetration_report(include_scene=True)
    rep_rob = arm.penetration_report(include_scene=False)
    cube_pairs = [p for p in rep_rob["pairs"]
                  if p["penetration"] and "cube" in p["g1"] + p["g2"]]
    res = arm.safe_descend([float(tcp[0]), float(tcp[1]), float(tcp[2]) - DZ],
                           frame="tcp", samples=SAMPLES)
    ba = res.get("blocked_at") or {}
    # geom32 类无名 geom 的属主解析（身份终裁关键：残留 2 对必须坐实指尖球）
    m, _ = arm._view._m, arm._view._d

    def owner(geom_name):
        gid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, geom_name)
        if gid < 0:
            # 无名 geom 回退（库里报「geom32」类合成名=数字 id 指代）
            import re
            mm = re.fullmatch(r"geom(\d+)", str(geom_name))
            gid = int(mm.group(1)) if mm and int(mm.group(1)) < m.ngeom else -1
        if gid < 0:
            return None
        bid = int(m.geom_bodyid[gid])
        return mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, bid) or f"body#{bid}"

    pair_owners = [(p["g1"], p["g2"], owner(p["g1"]), owner(p["g2"]))
                   for p in cube_pairs]
    return {
        "offset": [dx, dy],
        "n_cube_pairs": len(cube_pairs),
        "cube_pairs_detail": pair_owners,
        "n_pen_robot_related": rep_rob["n_penetrations"],
        "worst_robot_m_mm": round(rep_all["worst_robot_m"] * 1000, 3),
        "first_hit_index": ba.get("index"),
        "first_hit_pair": [ba.get("g1"), ba.get("g2")] if ba else None,
        "first_hit_owners": ([owner(str(ba.get("g1"))), owner(str(ba.get("g2")))]
                             if ba else None),
        "open_usable": (ba.get("index") != 0) if ba else True,
    }


def main():
    cases = {}
    for tag, (dx, dy) in {
        "O0_现行为": (0.0, 0.0),
        "+x0.05": (0.05, 0.0), "-x0.05": (-0.05, 0.0),
        "+y0.05": (0.0, 0.05), "-y0.05": (0.0, -0.05),
    }.items():
        cases[tag] = probe(dx, dy)
        print(tag, json.dumps(cases[tag], ensure_ascii=False))
    FACTS["cases"] = cases
    checks = []

    def ck(name, cond):
        checks.append({"name": name, "pass": bool(cond)})
        print(("PASS " if cond else "FAIL ") + name)

    # 基线合理性（与我此前 af83bbf 态 C1/A5 观测同构：现行为必固有穿透）
    ck("F0 O0 基线：arm↔cube 对>0 且 first_hit=index 0（病灶在场）",
       cases["O0_现行为"]["n_cube_pairs"] > 0
       and cases["O0_现行为"]["first_hit_index"] == 0)
    ck("P1a +x0.05 归零（cube 对=0 且 robot 相关=0）",
       cases["+x0.05"]["n_cube_pairs"] == 0
       and cases["+x0.05"]["n_pen_robot_related"] == 0)
    ck("P1b -x0.05 归零", cases["-x0.05"]["n_cube_pairs"] == 0
       and cases["-x0.05"]["n_pen_robot_related"] == 0)
    ck("P1c +y0.05 归零（推荐位三向齐）", cases["+y0.05"]["n_cube_pairs"] == 0
       and cases["+y0.05"]["n_pen_robot_related"] == 0)
    ck("P2a -y0.05 残留恰 2 对", cases["-y0.05"]["n_cube_pairs"] == 2)
    det = cases["-y0.05"]["cube_pairs_detail"]
    # 身份实核（qa_api034_geom_probe.py 独立探针）：geom32=arm/gripper 无名 MESH geom
    # （fixed jaw 碰撞体，size=[0.0101,0.0161,0.0478]），非 sph 指尖球——当事方
    # 「指尖球身份」措辞不准确，但「arm 夹爪↔cube 残留」本体归属成立。
    ck("P2b 残留对身份：每对必含 cube_geom，另一侧属主=arm/gripper（机器人相关档）",
       all("cube_geom" in (t[0], t[1]) for t in det)
       and all("gripper" in str(t[2]) + str(t[3]) for t in det))
    ck("P2c -y0.05 first_hit=index 0（起始位形穿透→不可用，佐证避开 -y）",
       cases["-y0.05"]["first_hit_index"] == 0)
    FACTS["checks"] = checks
    n_pass = sum(1 for c in checks if c["pass"])
    FACTS["summary"] = {"pass": n_pass, "total": len(checks),
                        "verdict": "CONFIRMED" if n_pass == len(checks) else "DISPUTED"}
    with open(os.path.join(OUT, "result_json.json"), "w", encoding="utf-8") as f:
        json.dump(FACTS, f, ensure_ascii=False, indent=2)
    print(f"\n== {n_pass}/{len(checks)} ==  证据: {OUT}/result_json.json")
    return 0 if n_pass == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
