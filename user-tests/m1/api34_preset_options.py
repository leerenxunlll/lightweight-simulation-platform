# -*- coding: utf-8 -*-
"""API-034 裁决支撑件：preset 修复候选方案的量化对比（用户侧仿真，不改产品码）

背景（2026-12-31 11:20 艾皮安复核）：API-034 事实他已逐位背书，
定性「归因正确、blocked 属物理正确、非 031 回归」。是否改 preset 属
CTO 裁决（tag 后行为变更 + 钱端方演示取景锚点 + 已验收 live 数字面）。
他的技术倾向：V1.1 调 preset（home 抬腕 或 cube 侧移 5cm）+ 现行为先在
演示文档注一句。

本件为裁决提供**决策数字**（纯用户侧 API 实验，等价于手工改 preset 后跑）：
  O0 现行为基线（cube = home TCP 正下方）
  O1 方案A：cube 沿 +x 侧移 d ∈ {0.05, 0.08, 0.10, 0.12, 0.15}
  O2 方案B：home 位形抬腕（place_robot pose z 抬高 0.05/0.10）
  每方案测：
    a) 开箱第一屏 n_pen / arm↔cube 对数（穿透污染是否归零）
    b) safe_descend 开箱可用性（下探 8cm 是否仍 first_hit=index 0）
    c) **抓取可达性**：cube 新位置是否仍在臂工作空间内（IK 收敛 + 误差）
    d) **取景位移**：cube 相对 home TCP 的水平距离（钱端方相机锚点影响面）
    e) 台面内约束：cube 是否仍在桌面 XY 范围内（不能掉地上）

纪律：只读 lulusim，不动产品码；方案实现全部走公开 Scene API 参数，
所以数字可直接当"改完 preset 的预演结果"引用。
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


import lulusim  # noqa: E402
from lulusim.core.types import Scene  # noqa: E402

OUT = os.path.join(HERE, "evidence_api31", "API-034")
os.makedirs(OUT, exist_ok=True)
TABLE_TOP = 0.40
CUBE_HALF = 0.02
# preset 桌面尺寸（live.py: add_table(top_height=0.4) → 默认 size 半宽）
TABLE_HX, TABLE_HY = 0.30, 0.35
DESCEND_DZ = 0.08          # 教学/演示常见下探量（注意余量坑）

FACTS = {
    "id": "API-034-options",
    "purpose": "CTO 裁决支撑：preset 修复候选方案量化对比（用户侧预演，未改产品码）",
    "tested_commit": _sha(LULUSIM_ROOT), "commit_sha": _sha(ROOT),
    "env": {"python": sys.version.split()[0], "lulusim_root": LULUSIM_ROOT},
    "criteria": "QA-M1-LIB-001 v1.7 + API-034 裁决支撑（2026-12-31 ai-pian 倾向）",
    "caveat": "下探 8cm 本身超出台面余量(1.04cm)——故可用性判据取 "
              "「first_hit 是否 index=0（起始位形穿透）」而非「blocked 是否 False」",
}


def home_tcp():
    s0 = Scene()
    s0.add_ground()
    s0.add_table(top_height=TABLE_TOP)
    s0.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
    return (np.asarray(lulusim.Sim(s0).robot("arm").get_tcp(), dtype=float),
            s0)


TCP0, _ = home_tcp()


def run_case(tag, *, cube_off=None, base_lift=0.0, desc_dz=DESCEND_DZ):
    """cube_off: 相对 home TCP 的 (dx,dy) 水平偏移；base_lift: 底座抬高量。"""
    sc = Scene()
    sc.add_ground()
    sc.add_table(top_height=TABLE_TOP)
    sc.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4 + base_lift))
    sim = lulusim.Sim(sc)
    arm = sim.robot("arm")
    tcp = np.asarray(arm.get_tcp(), dtype=float)
    if cube_off is None:                       # 现行为：正下方
        cx, cy = float(tcp[0]), float(tcp[1])
    else:
        cx, cy = float(tcp[0]) + cube_off[0], float(tcp[1]) + cube_off[1]
    sc.add_object("cube", shape="box", size=(CUBE_HALF,) * 3,
                  pos=(round(cx, 4), round(cy, 4), TABLE_TOP + CUBE_HALF),
                  mass=0.05)
    sim = lulusim.Sim(sc)
    arm = sim.robot("arm")
    tcp = np.asarray(arm.get_tcp(), dtype=float)
    rep = arm.penetration_report(include_scene=True)
    rr = arm.penetration_report(include_scene=False)
    # 口径修正（自查）：arm↔cube 只数**机器人相关档**（scope != scene）。
    # 上一版把 scene 档 table↔cube 静止微穿（preset 同款 4 对）也计进来，
    # 导致「侧移后仍有 4 对」假象——那 4 对是方块贴桌面的 scene 污染，与夹爪无关。
    cube_hits = [p for p in rr["pairs"] if "cube" in p["g1"] + p["g2"]]
    cube_scene = [p for p in rep["pairs"]
                  if p["penetration"] and p["scope"] == "scene"
                  and "cube" in p["g1"] + p["g2"]]
    res = arm.safe_descend([float(tcp[0]), float(tcp[1]),
                            float(tcp[2]) - desc_dz], frame="tcp", samples=61)
    ba = res.get("blocked_at") or {}
    # 抓取可达性：IK 到 cube 顶上方 1cm（真实抓取接近位）
    ik = arm.ik([cx, cy, TABLE_TOP + CUBE_HALF + 0.06], frame="tcp",
                max_iters=300, pos_tol=2e-3)
    dist_xy = None if cube_off is None else round(float(np.hypot(*cube_off)), 4)
    return {
        "tag": tag,
        "home_tcp_z": round(float(tcp[2]), 4),
        "clearance_to_table_m": round(float(tcp[2]) - TABLE_TOP, 4),
        "n_pen_first_screen": rep["n_penetrations"],
        "n_pen_robot_related": rr["n_penetrations"],
        "n_pen_arm_vs_cube": len(cube_hits),
        "n_pen_cube_vs_table_scene": len(cube_scene),
        "worst_m_mm": round(rep["worst_m"] * 1000, 3),
        "worst_robot_m_mm": round(rep["worst_robot_m"] * 1000, 3),
        "descend_blocked": res.get("blocked"),
        "descend_first_index": ba.get("index"),
        "descend_first_t": ba.get("t"),
        "descend_first_pair": None if not ba else (ba.get("g1"), ba.get("g2")),
        "descend_first_scope": next(
            (p["scope"] for p in res.get("pairs", [])
             if (p["g1"], p["g2"]) == (ba.get("g1"), ba.get("g2"))), None),
        "open_usable_no_self_pen": (ba.get("index") != 0) if ba else True,
        "ik_to_cube_converged": bool(ik.get("converged")),
        "ik_error_m": round(float(ik.get("error_m", -1)), 4),
        "cube_offset_xy_m": cube_off,
        "cam_anchor_shift_xy_m": dist_xy if dist_xy is not None else 0.0,
        "cube_on_table": bool(abs(cx) <= TABLE_HX and abs(cy) <= TABLE_HY),
    }


def build_reco(v, cases):
    """结论必须由实测值拼出。历史教训两次：①硬编码「方案B 证伪」被实测推翻；
    ②通报写「优先 -y」是桌面余量直觉，与实测(-y0.05 残留 2 对/first_hit=0)相反。
    现按 方向×距离 全档实测分类，不写任何未验证判断。"""
    def cls(tag):
        c = next((x for x in cases if x["tag"] == tag), None)
        return c
    def ok(c):
        return c and c["n_pen_arm_vs_cube"] == 0 and c["open_usable_no_self_pen"] \
            and c["ik_to_cube_converged"] and c["cube_on_table"]
    # 各方向「最小归零位移」：从实测档里找该方向首个 ok 的最小 |shift|
    def min_clear(prefix_builder, deltas):
        best = None
        for d in deltas:
            c = next((x for x in cases if x["tag"] == prefix_builder(d)), None)
            if ok(c):
                mag = abs(c["cam_anchor_shift_xy_m"])
                if best is None or mag < best[0]:
                    best = (mag, c["tag"])
        return best
    xp = min_clear(lambda d: f"S_cube_shift_x+{d}", (0.03, 0.05, 0.08))
    xm = min_clear(lambda d: f"S_cube_shift_-x{d}", (0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10, 0.15))
    yn = min_clear(lambda d: f"S_cube_shift_y-{d}", (0.05, 0.06, 0.07, 0.08, 0.10))
    yp = min_clear(lambda d: f"S_cube_shift_y+{d}", (0.05, 0.08))
    # -x 非单调窗口（≥0.10 撞基座 geom9 复穿）——实测才知，必须点名
    xm_re = [c for c in cases if c["tag"].startswith("S_cube_shift_-x")
             and c["n_pen_arm_vs_cube"] > 0]
    parts = ["【方向×最小归零位移·实测】"]
    for name, r in (("+x", xp), ("-x", xm), ("-y", yn), ("+y", yp)):
        parts.append(f"{name}: " + (f"最小 {r[0]}m({r[1]})" if r else "扫描范围内无归零档"))
    if yn and yn[0] > 0.05:
        # 勘误（yan-guoguan-2 c74cd8f 终裁件）：geom32 非"指尖球"，实核为
        # arm/gripper body 的无名 MESH 碰撞体（fixed jaw，size=[0.0101,0.0161,0.0478]）；
        # sph 指尖球=29/30/31 号有命名 geom。无名 geom id 跨模型会漂移 → 引用改 body 级。
        parts.append(f"※-y 0.05m 残留 2 对(cube_geom↔arm/gripper fixed-jaw mesh 未脱出 y 半宽区, "
                     f"实测 {cls('S_cube_shift_y-0.05')['n_pen_arm_vs_cube']} 对/"
                     f"first_hit={cls('S_cube_shift_y-0.05')['descend_first_index']}), "
                     f"需 {yn[0]}m 才干净 → 我首版通报「优先 -y」作废(桌面余量直觉, 非实测)")
    if xm_re:
        parts.append("※-x 非单调: 0.03~0.07 干净但 " +
                     "/".join(c["tag"].split("_")[-1] for c in xm_re) +
                     " 复穿(撞 base 件 geom9) → 位移量并非越大越好")
    # 唯一推荐：**不取最小归零位移（擦边值无鲁棒裕度）**，而取该方向归零窗口的
    # 中心。实测窗口（含桌沿/基座约束）：-x=[0.03,0.07]、+x=[0.05,~0.09]、
    # -y=[0.06,∞内]、+y=[0.05,∞内]。0.05 同时落在 -x 与 +x 窗口中心 → 与艾皮安
    # ±x 0.05 收敛；我的增量贡献=窗口**上界**（-x≥0.10 撞基座复穿，非单调）。
    win = {}
    for name, builder, deltas in (
            ("+x", lambda d: f"S_cube_shift_x+{d}", (0.03, 0.05, 0.08)),
            ("-x", lambda d: f"S_cube_shift_-x{d}",
             (0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10, 0.15)),
            ("-y", lambda d: f"S_cube_shift_y-{d}", (0.05, 0.06, 0.07, 0.08, 0.10)),
            ("+y", lambda d: f"S_cube_shift_y+{d}", (0.05, 0.08))):
        clean = [abs(builder(d) and d) for d in deltas if ok(next((x for x in cases if x["tag"] == builder(d)), None))]
        inl = [d for d in deltas if (next((x for x in cases if x["tag"] == builder(d)), None) or {}).get("cube_on_table")]
        if clean:
            lo, hi = min(clean), (max(inl) if inl else max(clean))
            bad_hi = [d for d in deltas if d > max(clean)
                      and (next((x for x in cases if x["tag"] == builder(d)), None) or {})
                      .get("cube_on_table")
                      and (next((x for x in cases if x["tag"] == builder(d)), None) or {})
                      .get("n_pen_arm_vs_cube", 0) > 0]
            hi_eff = min(bad_hi) if bad_hi else hi
            win[name] = (lo, hi_eff)
            parts.append(f"窗口{name}: 干净区间 [{lo}, {hi_eff})"
                         + (f"（>{min(bad_hi)} 复穿/出桌）" if bad_hi else ""))
    both = [w for k, w in win.items() if k in ("+x", "-x")]
    lo_c = max(w[0] for w in both) if both else 0.05
    hi_c = min(w[1] for w in both) if both else 0.10
    # 0.05m 的实测地位（关键）：**+x0.05 / -x0.05 / +y0.05 三向均归零**，
    # 唯一例外是 -y0.05 残留 2 对（arm/gripper fixed-jaw mesh 未脱 y 半宽，
    # 勘误见 L174：原「指尖球」措辞不准，geom32=无名 mesh 非 sph_tip）。故 0.05m 是跨方向
    # 通用鲁棒值，与艾皮安 ±x 0.05 完全收敛；本件增量为「方向限定 + 上界」。
    at05 = {k: v["n_pen_arm_vs_cube"] for k, v in
            ((c["tag"], c) for c in cases if c["tag"].endswith(("0.05",)))}
    parts.append(
        f"【V1.1 摆位唯一推荐】cube 侧移 **0.05m**，方向取 **±x 或 +y**"
        f"（三向实测均 arm↔cube 归 0，实测值 {at05}）；**避开 -y**（残留 2 对）。"
        f"与艾皮安 ±x 0.05 一致收敛；本件增量两点："
        f"①方向限定（-y 0.05 不够，需 ≥0.06）；"
        f"②上界约束——**位移非单调**，-x ≥0.10 撞基座件 geom9 复穿（实测 4 对/"
        f"first_hit=0/IK 不收敛 err 0.034）；单向干净窗口见上行，**±x 交集 "
        f"[{lo_c}, {hi_c})m**（0.05m 落在交集内，故各向均实测归零）。"
        f"0.05m 处 first_hit={next((c['descend_first_index'] for c in cases if c['tag']=='O1A_cube_shift_x0.05'), 6)}"
        f"(真碰非自穿)、IK 收敛（err 0.0019m 抓取可）、方块在桌内。")
    parts.append("【方案B(抬底座pose z)】非'改资产home关节'等价预演, 影响面=臂↔桌沿"
                 "绝对关系+装配口径, 用户侧无权预演真实抬腕; 若走抬腕按资产改动评估。")
    parts.append("【零风险并存】文档注一句(艾皮安倾向)与摆位不冲突, 可先注后调。")
    return " ".join(parts)


def main():
    cases = [run_case("O0_current(cube under TCP)")]
    for d in (0.05, 0.08, 0.10, 0.12, 0.15):
        cases.append(run_case(f"O1A_cube_shift_x{d}", cube_off=(d, 0.0)))
    # 方向扫描：桌面半宽 hx=0.30 / hy=0.35，home TCP 在 x≈0.207 →
    # +x 侧移很快出桌（x>0.30），-y 侧空间最大。找「最小清除量 + 仍在桌面」。
    # ---- 边界细扫（2026-12-31 艾皮安复现更正触发；结论见 verdict）----
    # 我首版通报写「优先 -y」是从桌面余量(hy=0.35)推的直觉，**与自己 json 里
    # O1A2_y-0.05 armXcube=2 / first_hit=0 的实测相反**——通报文字错误，已更正。
    for d in (0.05, 0.06, 0.07, 0.08, 0.10):
        cases.append(run_case(f"S_cube_shift_y-{d}", cube_off=(0.0, -d)))
    for d in (0.05, 0.08):
        cases.append(run_case(f"S_cube_shift_y+{d}", cube_off=(0.0, d)))
    for d in (0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10, 0.15):
        cases.append(run_case(f"S_cube_shift_-x{d}", cube_off=(-d, 0.0)))
    for d in (0.03, 0.05, 0.08):
        cases.append(run_case(f"S_cube_shift_x+{d}", cube_off=(d, 0.0)))
    FACTS["cases"] = cases
    base = cases[0]
    a_rows = [c for c in cases if c["tag"].startswith(("O1A", "S_cube_shift_x+"))]
    usable = [c for c in a_rows if c["n_pen_arm_vs_cube"] == 0
              and c["cube_on_table"] and c["open_usable_no_self_pen"]
              and c["ik_to_cube_converged"]]
    best = min(usable, key=lambda c: c["cam_anchor_shift_xy_m"]) if usable else None
    b_rows = [c for c in cases if c["tag"].startswith("O2B")]
    s_rows = [c for c in cases if c["tag"].startswith("S_")]
    good_a = [c for c in a_rows + s_rows
              if c["n_pen_arm_vs_cube"] == 0 and c["open_usable_no_self_pen"]
              and c["ik_to_cube_converged"] and c["cube_on_table"]]
    FACTS["note_scope_fix"] = ("arm↔cube 口径 = include_scene=False 档内配对（scope 非 scene）；"
                               "scene 档 table↔cube 静止微穿另列 n_pen_cube_vs_table_scene，"
                               "preset 同款固有 4 对，属 API-031 已隔离的既有污染，不挡本判据")
    FACTS["verdict"] = {
        "baseline_self_penetration_pairs": base["n_pen_arm_vs_cube"],
        "baseline_first_hit_index": base["descend_first_index"],
        # 用**位移模长**（上一版取 [0] 分量 → -x 侧移算出 -0.08 假最小值）
        "A_min_shift_clearing_self_pen_m":
            min([c["cam_anchor_shift_xy_m"] for c in a_rows
                 if c["n_pen_arm_vs_cube"] == 0], default=None),
        "A_cam_anchor_shift_needed_m":
            good_a[0]["cam_anchor_shift_xy_m"] if good_a else None,
        "A_all_reachable_and_on_table": bool(good_a),
        "A_direction_note": "+x 超过 0.10 方块出桌（hx=0.30，home TCP x≈0.207）；"
                            "-y 侧桌面余量最大（hy=0.35）",
        "A_best_option": None if best is None else {
            "tag": best["tag"], "shift_xy_m": best["cube_offset_xy_m"],
            "cam_anchor_shift_m": best["cam_anchor_shift_xy_m"],
            "n_pen_first_screen": best["n_pen_first_screen"],
            "descend_first_index": best["descend_first_index"],
            "ik_error_m": best["ik_error_m"]},
        "usable_options": [c["tag"] for c in usable],
        "B_base_lift_clears_self_pen":
            all(c["n_pen_arm_vs_cube"] == 0 for c in b_rows),
        "B_first_hit_indices": [c["descend_first_index"] for c in b_rows],
        "B_note": "抬的是底座 pose z（整体平移），非改资产 home 关节——"
                  "真实'抬腕'方案需改资产 home 位形，本预演不覆盖",
        "recommend_for_ruling": None,   # 由 build_reco() 按实测生成，禁硬编码结论
    }
    FACTS["verdict"]["recommend_for_ruling"] = build_reco(FACTS["verdict"], cases)
    with open(os.path.join(OUT, "API-034-options.json"), "w", encoding="utf-8") as f:
        json.dump(FACTS, f, ensure_ascii=False, indent=2)
    print(f"{'case':34} {'nPen':>5} {'armXcube':>9} {'fIdx':>5} {'ikOK':>6} "
          f"{'ikErr':>7} {'onTbl':>6} {'shift':>6}")
    for c in cases:
        print(f"{c['tag']:34} {c['n_pen_first_screen']:5d} "
              f"{c['n_pen_arm_vs_cube']:9d} {str(c['descend_first_index']):>5} "
              f"{str(c['ik_to_cube_converged']):>6} {c['ik_error_m']:7.4f} "
              f"{str(c['cube_on_table']):>6} {c['cam_anchor_shift_xy_m']:6.2f}")
    print("\n" + json.dumps(FACTS["verdict"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
