# -*- coding: utf-8 -*-
"""AC-H1 复跑锚点 harness（0-B 验收铁律「换脸≠换物理」的取数件）。

背景：许清楚验收铁律——无人机换脸（x500 mesh 替换 quad 外观）后必须复跑
AC-H1 悬停判据，锚点 = 现网 quad 实测 **2.42cm**（±5cm，docs/l5-api-draft.md
§314 / RELEASE-NOTES / quickstart 三处同源）。

本脚本做两件事：
  1. BASELINE：对**未换脸**的 quad preset 跑 quickstart §1 同款悬停 5s，
     打印最大高度偏差——复跑值应≈2.42cm（同种子同参数逐位一致是理想态，
     求解器/平台差异允许小数级漂移，判据仍是 ±5cm）；
  2. SWAP-CHECK 预留：--swap <mjcf> 参数换装外观资产后重跑同判据
     （1/6 x500 批接入；换脸只允许动 visual geom / mesh / rgba，
      质量 0.82kg、惯量、ctrlrange 0..6N、悬停工作点 2.011N 必须逐字段不变——
      脚本对这些「物理锚」做显式断言，动了直接 FAIL，这就是「换脸≠换物理」
      的机器可执行形态）。

用法：
  python scripts/ac_h1_anchor.py                 # 基线复跑
  python scripts/ac_h1_anchor.py --swap x.xml    # 换脸复跑（1/6 批）
物理参数与判定阈值全部来自冻结文档，不在本脚本发明。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lulusim                                   # noqa: E402
from lulusim.live import preset_scene            # noqa: E402
from lulusim.tasks.quad import QuadController    # noqa: E402

TAKEOFF_Z = 1.0
HOVER_SECONDS = 5.0
STRIDE = 4                       # 外环 125Hz（dt=0.002×4），与 examples 同源
AC_H1_TOL = 0.05                 # ±5cm（PRD 冻结，非本脚本发明）
ANCHOR_CM = 2.42                 # 现网基线锚（docs 三处同源实测）

# 「物理锚」清单：换脸前后必须逐字段一致（面 = quad_platform.xml 冻结参数表）
PHYSICS_ANCHORS = {
    "mass_total": 0.82,          # kg
    "ctrlrange": (0.0, 6.0),     # N/电机
    "hover_point": 2.011,        # N/电机（mg/4 工作点）
    "n_motors": 4,
}


def physics_signature(sim) -> dict:
    """从模型抽物理签名（与外观无关的量）——换脸断言的对照面。

    实测坑（本 harness 首跑发现）：`sum(m.body_mass)` 是**全场景**求和
    （含坪/桌等 worldbody 子树，quad preset 实测 3.31kg），不是机体质量——
    物理锚必须取 drone body 的 **subtree mass**（body_subtreemass，
    机体 0.50+4×arm+4×disc+4×leg=0.82kg 口径）。
    """
    m = sim._handle.impl.model
    import mujoco
    bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "drone/drone")
    qc = QuadController(sim.robot("drone"))
    # np.float64 转原生 float：--swap 批要做 sig1==sig0 逐字段断言，字典须可比对
    ctrls = [(float(a), float(b)) for a, b in m.actuator_ctrlrange[:m.nu]]
    return {
        "mass_total": round(float(m.body_subtreemass[bid]), 4),
        "ctrlrange": ctrls[0] if ctrls else None,
        "hover_point": round(qc.mass * 9.81 / max(len(ctrls), 1), 3),
        "n_motors": len(ctrls),
    }


def run_hover(scene) -> tuple[float, bool]:
    sim = lulusim.Sim(scene)
    drone = sim.robot("drone")
    qc = QuadController(drone)
    # 起飞 + 悬停（与 examples/quad_hover.py 控制流同源，只取悬停段）
    for target, seconds, rec in [((0, 0, TAKEOFF_Z), 4.0, False),
                                 ((0, 0, TAKEOFF_Z), HOVER_SECONDS, True)]:
        n = int(seconds / (sim.physics_dt * STRIDE))
        for _ in range(n):
            qc.step(target, record_hover=rec)
            sim.step(STRIDE)
    hov = np.array(qc.hover_z_errors)
    max_dev = float(hov.max())
    return max_dev, max_dev < AC_H1_TOL


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--swap", default=None,
                    help="换脸版 MJCF 路径（1/6 x500 批用；缺省=基线复跑）")
    args = ap.parse_args()

    # 基线
    scene = preset_scene("quad")
    sig0 = physics_signature(lulusim.Sim(scene))
    dev0, ok0 = run_hover(preset_scene("quad"))
    print(f"[baseline] 悬停5s 最大高度偏差 {dev0 * 100:.2f}cm"
          f"（锚 {ANCHOR_CM}cm / 阈值 {AC_H1_TOL * 100:.0f}cm）→ {'PASS' if ok0 else 'FAIL'}")
    print(f"[baseline] 物理签名 {sig0}")
    # 基线自证：签名须与冻结锚点逐字段一致（漂移=文档面参数已动，须先查因再谈换脸）
    drift = {k: (v, PHYSICS_ANCHORS[k]) for k, v in sig0.items() if v != PHYSICS_ANCHORS[k]}
    print(f"[baseline] 锚点对账 {'一致' if not drift else '漂移 ' + str(drift)}")

    if args.swap:
        raise SystemExit("换脸通道 1/6 批接入（x500 SDF→MJCF 完成后启用本参数）；"
                         "届时断言 sig1==sig0（物理锚逐字段）+ 偏差重报，"
                         "两步缺一不判 PASS。")
    return 0 if ok0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
