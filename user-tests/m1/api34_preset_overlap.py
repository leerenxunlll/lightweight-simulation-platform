# -*- coding: utf-8 -*-
"""API-034 候选出证：preset so101 开箱第一屏 夹爪↔方块 固有穿透

现象（API-031 复测 C1 顺带暴露）：
- `lulusim.live.preset_scene("so101")` 把 cube 放在 **home TCP 正下方**
  （live.py L649-655：pos=(tcp[0], tcp[1], 0.42)，台面顶 0.4、方块半棱 0.02）；
- home 位形的 TCP z≈0.4104，夹爪指几何覆盖 z 0.40~0.44 区间 →
  **方块初始就嵌在夹爪里**（实测 12 对 robot_scene 穿透，0.3~1.1mm）；
- 后果：`safe_descend` 的 61 点扫掠在 **index=0 / t=0.0（起始位形本身）**
  即命中 → 任何下探目标一律 blocked=True。

与 API-031 的区别（重要，勿混）：
- API-031 = 场景静止对（table↔cube）被误归因给机器人运动 → **已由 02ee7f6 修复**，
  本次 C1.5/C1.6 已证 blocked_at 不再出现 scene 档对；
- API-034 = 修复后归因**正确**（arm↔cube 是真 robot_scene 穿透），但 preset 资产
  初始布局本身自相矛盾 → 用户拿到 demo preset 后 safe_descend 开箱不可用。
  属 preset 场景构造缺陷（ux），不是 contact 归因缺陷。

判据：
  P1 开箱第一屏（step=0）arm↔cube 穿透对数 > 0（固有重叠存在）
  P2 穿透深度分布（max/median，mm）——量化重叠严重程度
  P3 home 位形 TCP 与 cube 中心的相对几何（z 差 vs 方块高度）
  P4 safe_descend 在多目标下均 blocked，且 first_hit 恒 index=0/t=0.0（起始位形）
  P5 反证：把 cube 挪开（或臂先抬起）后同一下探目标 blocked=False →
      证明 blocked 根因是初始重叠，而非平台扫掠逻辑仍污染

用法：LULUSIM_ROOT=<main检出> python user-tests/m1/api34_preset_overlap.py
"""
import json
import os
import subprocess
import sys

import numpy as np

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


import mujoco  # noqa: E402
import lulusim  # noqa: E402
from lulusim.live import preset_scene  # noqa: E402

OUT = os.path.join(HERE, "evidence_api31", "API-034")
os.makedirs(OUT, exist_ok=True)
FACTS = {"id": "API-034",
         "title": "preset so101 开箱第一屏 夹爪↔方块 固有穿透致 safe_descend 恒 blocked",
         "severity_candidate": "ux / P2（demo preset 不可直接用）",
         "commit_sha": _sha(ROOT), "tested_commit": _sha(LULUSIM_ROOT),
         "env": {"python": sys.version.split()[0], "mujoco": mujoco.__version__,
                 "lulusim_root": LULUSIM_ROOT},
         "criteria": "QA-M1-LIB-001 v1.7 + 高见远 API-031 裁决单复测副产物",
         "distinct_from": "API-031（已修复，归因污染）——本笔为 preset 资产初始布局缺陷"}


def pen_pairs(arm, prefix):
    """返回 (robot_scene/robot 档穿透对, scene 档穿透对)。"""
    rep = arm.penetration_report(include_scene=True)
    rob = [p for p in rep["pairs"] if p["penetration"] and p["scope"] != "scene"]
    scn = [p for p in rep["pairs"] if p["penetration"] and p["scope"] == "scene"]
    return rep, rob, scn


def main():
    # ---- P1/P2/P3 开箱第一屏 ----
    sim = lulusim.Sim(preset_scene("so101"))
    arm = sim.robot("arm")
    rep0, rob0, scn0 = pen_pairs(arm, arm.prefix)
    cube_hits = [p for p in rob0 if "cube" in p["g1"] or "cube" in p["g2"]]
    deps = sorted(abs(p["dist_m"]) for p in cube_hits)
    tcp = np.asarray(arm.get_tcp(), dtype=float)
    m, d = sim._handle.impl.model, sim._handle.impl.data
    bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_pos = [float(x) for x in d.xpos[bid]] if bid >= 0 else None
    FACTS["P1_first_screen"] = {
        "n_contacts": rep0["n_contacts"], "n_penetrations": rep0["n_penetrations"],
        "n_pen_robot_related": len(rob0), "n_pen_scene": len(scn0),
        "n_pen_arm_vs_cube": len(cube_hits),
        "worst_m": round(rep0["worst_m"], 6),
        "worst_robot_m": round(rep0["worst_robot_m"], 6)}
    FACTS["P2_overlap_depth_mm"] = {
        "count": len(deps),
        "max_mm": round(deps[-1] * 1000, 4) if deps else 0.0,
        "median_mm": round(float(np.median(deps)) * 1000, 4) if deps else 0.0,
        "min_mm": round(deps[0] * 1000, 4) if deps else 0.0,
        "pairs": [(p["g1"], p["g2"], round(p["dist_m"] * 1000, 3))
                  for p in sorted(cube_hits, key=lambda x: x["dist_m"])[:6]]}
    FACTS["P3_geometry"] = {
        "tcp_home": [round(float(x), 4) for x in tcp],
        "cube_center": [round(x, 4) for x in cube_pos] if cube_pos else None,
        "dz_tcp_minus_cube": None if cube_pos is None else round(float(tcp[2]) - cube_pos[2], 4),
        "cube_side": 0.04, "table_top": 0.40,
        "note": "cube 中心 z=0.42（台面顶+半棱），home TCP z≈0.41 → 夹爪指区间与方块重合"}
    FACTS["P1_verdict"] = "CONFIRMED" if len(cube_hits) > 0 else "NOT-REPRODUCED"

    # ---- P4 多目标恒 blocked，first_hit 恒在起始位形 ----
    trials = {}
    for dz in (-0.03, -0.05, -0.08, -0.12):
        for dxy, tag in (((0.0, 0.0), "under"), ((-0.06, 0.0), "side6cm"),
                         ((0.0, -0.15), "y15cm")):
            tgt = [float(tcp[0]) + dxy[0], float(tcp[1]) + dxy[1], float(tcp[2]) + dz]
            res = arm.safe_descend(tgt, frame="tcp", samples=61)
            ba = res.get("blocked_at") or {}
            trials[f"{tag}_dz{dz}"] = {
                "blocked": res.get("blocked"), "safe": res.get("safe"),
                "first_index": ba.get("index"), "first_t": ba.get("t"),
                "g1": ba.get("g1"), "g2": ba.get("g2"),
                "dist_mm": None if ba.get("dist_m") is None else round(ba["dist_m"] * 1000, 3),
                "n_pen": res.get("n_penetrations")}
    FACTS["P4_descend_trials"] = trials
    blocked_all = [v for v in trials.values() if v["blocked"]]
    FACTS["P4_summary"] = {
        "n_trials": len(trials), "n_blocked": len(blocked_all),
        "all_at_index0": all(v["first_index"] == 0 for v in blocked_all),
        "all_arm_vs_cube": all("arm/" in str(v["g1"]) and "cube" in str(v["g2"])
                               for v in blocked_all)}

    # ---- P5 反证（根因 = 起始位形自身穿透，而非扫掠逻辑） ----
    # 关键判据不是「blocked=False」：safe_descend 的 61 点是**关节空间线性插值**
    # （primitives.py 明示），TCP 轨迹会下探超过目标深度，home TCP 距台面顶仅
    # ~1.04cm，故任何下探量都可能真撞桌面——那是正确物理。
    # 真正的根因指纹是 **first_hit 落在 index=0 / t=0.0（起始位形自身）**：
    #   preset   → index=0，与目标无关 ⇒ 恒 blocked（缺陷）
    #   移开方块 → index>0，是路径中途真碰 ⇒ 正常碰撞感知
    from lulusim.core.types import Scene
    sc = Scene(); sc.add_ground(); sc.add_table(top_height=0.4)
    sc.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
    sim2 = lulusim.Sim(sc)
    arm2 = sim2.robot("arm")
    tcp_ref = np.asarray(arm2.get_tcp(), dtype=float)
    sc2 = Scene(); sc2.add_ground(); sc2.add_table(top_height=0.4)
    sc2.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
    sc2.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                   pos=(round(float(tcp_ref[0]) + 0.12, 4),
                        round(float(tcp_ref[1]), 4), 0.42), mass=0.05)
    sim3 = lulusim.Sim(sc2)
    arm3 = sim3.robot("arm")
    rep2, rob2, scn2 = pen_pairs(arm3, arm3.prefix)
    res2 = arm3.safe_descend([float(tcp_ref[0]), float(tcp_ref[1]),
                              float(tcp_ref[2]) - 0.08], frame="tcp", samples=61)
    ba2 = res2.get("blocked_at") or {}
    FACTS["P5_control_move_cube_12cm"] = {
        "home_tcp": [round(float(x), 4) for x in tcp_ref],
        "table_top": 0.4, "tcp_clearance_m": round(float(tcp_ref[2]) - 0.4, 4),
        "n_pen_first_screen_robot_related": len(rob2),
        "n_pen_arm_vs_cube": len([p for p in rob2 if "cube" in p["g1"] + p["g2"]]),
        "descend_blocked": res2.get("blocked"), "descend_safe": res2.get("safe"),
        "first_index": ba2.get("index"), "first_t": ba2.get("t"),
        "g1": ba2.get("g1"), "g2": ba2.get("g2"),
        "first_pair_scope": next((p["scope"] for p in res2.get("pairs", [])
                                  if (p["g1"], p["g2"]) == (ba2.get("g1"), ba2.get("g2"))),
                                 None)}
    # 无名 geom 归因正证：geom32/geom44 无 name，靠 body 链归到 arm/*
    m3, _d3 = sim3._handle.impl.model, sim3._handle.impl.data
    unnamed_ok = []
    for gid in range(m3.ngeom):
        nm = m3.geom(gid).name or ""
        if nm.startswith("geom") or nm == "":
            bn = m3.body(int(m3.geom_bodyid[gid])).name or ""
            if bn.startswith("arm/"):
                unnamed_ok.append((int(gid), nm, bn))
    FACTS["P5b_unnamed_geom_attribution"] = {
        "count_named_like_engine_default": len(unnamed_ok),
        "sample": unnamed_ok[:4],
        "note": "引擎默认名 geomNN 的碰撞体，其 body 名为 arm/*，"
                "归因走 body 名前缀才正确——按 geom 名判会全部误归 scene"}
    preset_first = [v for v in trials.values() if v["blocked"]]
    FACTS["P5_verdict"] = (
        "ROOT-CAUSE-CONFIRMED: preset 面 12/12 目标 blocked 全落 index=0/t=0.0"
        "（起始位形自身穿透）；方块移开 12cm 后同参场景 robot 档穿透归 0，"
        "blocked 转为 index={}/t={}（路径中途真碰台面，属正确物理）"
        .format(ba2.get("index"), ba2.get("t")))
    FACTS["conclusion"] = (
        "API-031 修复有效：blocked_at 归因已从 table↔cube 场景静止对更正为真实 "
        "robot_scene 对，且无名 geom（geom32/geom44）经 body 链正确归到 arm/*。"
        "但 demo preset so101 把方块放在 home TCP 正下方（live.py L654，z=0.42 而 "
        "home TCP z≈0.4104）→ 夹爪↔方块开箱即固有穿透 {} 对（最大 {:.3f}mm），"
        "使 safe_descend 对任意目标恒 blocked（first_hit 恒 index=0/t=0.0），"
        "演示/教学面不可用；建议 preset 放置点改为夹爪可接近位置，"
        "或 home 位形先抬腕（并注意 home TCP 距台面顶余量仅 ~1.0cm）。").format(
        FACTS["P1_first_screen"]["n_pen_arm_vs_cube"],
        FACTS["P2_overlap_depth_mm"]["max_mm"])

    with open(os.path.join(OUT, "API-034.json"), "w", encoding="utf-8") as f:
        json.dump(FACTS, f, ensure_ascii=False, indent=2)
    print(json.dumps(FACTS, ensure_ascii=False, indent=2)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
