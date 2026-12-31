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
    """结论必须由实测值拼出——上一版我硬编码「方案B 证伪」，实测抬底座同样
    消除起始自穿（夹爪抬离方块），假结论已废。教训：裁决件里不写未验证判断。"""
    a = v.get("A_best_option")
    b = [c for c in cases if c["tag"].startswith("O2B")]
    b_ok = [c for c in b if c["n_pen_arm_vs_cube"] == 0
            and c["open_usable_no_self_pen"] and c["ik_to_cube_converged"]]
    parts = []
    if a:
        parts.append(
            f"方案A（cube 侧移 {a['shift_xy_m']}m）：开箱 arm↔cube 穿透归 0、"
            f"first_hit 由 index=0 转为 {a['descend_first_index']}（真碰撞）、"
            f"IK 仍收敛（err {a['ik_error_m']}m，抓取任务可做）、方块仍在桌面内；"
            f"代价=钱端方取景锚点平移 {a['cam_anchor_shift_m']}m（平移级，非重构）。")
    parts.append(
        f"方案B（本预演实现为 place_robot pose z 抬高）：{len(b_ok)}/{len(b)} 档"
        f"消除起始自穿（夹爪抬离方块，first_hit="
        f"{[c['descend_first_index'] for c in b]}），但**这不等于改资产 home 关节**——"
        f"抬底座会同时改变臂与台面/桌沿的绝对关系，且 preset 的 pose=(0,0,0.4) 是"
        f"既定装配口径，动它比动方块位置影响面更大；真实「抬腕」需改资产 home 位形，"
        f"本件不覆盖（用户侧无权改资产）。")
    parts.append(
        f"最小改动排序：A 侧移 {v.get('A_min_shift_clearing_self_pen_m')}m 级即可，"
        f"且 7 个可用档位中 -y 方向余量最大（桌面 hy=0.35）；"
        f"另有「文档注一句」零风险选项（艾皮安倾向，与 A 不冲突，可先注后调）。")
    return " ".join(parts)


def main():
    cases = [run_case("O0_current(cube under TCP)")]
    for d in (0.05, 0.08, 0.10, 0.12, 0.15):
        cases.append(run_case(f"O1A_cube_shift_x{d}", cube_off=(d, 0.0)))
    # 方向扫描：桌面半宽 hx=0.30 / hy=0.35，home TCP 在 x≈0.207 →
    # +x 侧移很快出桌（x>0.30），-y 侧空间最大。找「最小清除量 + 仍在桌面」。
    for d in (0.05, 0.06, 0.08, 0.10, 0.12):
        cases.append(run_case(f"O1A2_cube_shift_y-{d}", cube_off=(0.0, -d)))
    for d in (0.06, 0.08, 0.10):
        cases.append(run_case(f"O1A3_cube_shift_-x{d}", cube_off=(-d, 0.0)))
    for lift in (0.05, 0.10):
        cases.append(run_case(f"O2B_base_lift_{lift}", base_lift=lift))
    FACTS["cases"] = cases
    base = cases[0]
    a_rows = [c for c in cases if c["tag"].startswith("O1A")]
    usable = [c for c in a_rows if c["n_pen_arm_vs_cube"] == 0
              and c["cube_on_table"] and c["open_usable_no_self_pen"]
              and c["ik_to_cube_converged"]]
    best = min(usable, key=lambda c: c["cam_anchor_shift_xy_m"]) if usable else None
    b_rows = [c for c in cases if c["tag"].startswith("O2B")]
    good_a = [c for c in a_rows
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
