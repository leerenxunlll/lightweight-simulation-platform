# -*- coding: utf-8 -*-
"""QA 独立验证 SPK-GRS 组——不使用研发 run_trial 的判定，QA 自建逐步监测。

诚实性抽查核心（GRS-05）：
  - 不用研发判定函数，QA 逐步记录方块全位姿 + 接触穿透 + 速度，独立判成功；
  - 核验 noslip_iterations 配置真实生效（读 model.opt）；
  - 反证实验：同场景关掉 noslip 重跑 seed=0，验证「默认参数蠕滑」声明是否真实
    （若关掉后漂移仍≈0，说明研发调参记录造假）。

GRS-01 成功率（10 种子独立判定）/ GRS-02 保持5s漂移 / GRS-03 穿透爆炸 / GRS-04 同种子复现。
运行：python qa_grs_verify.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).parent
# 从研发 demo 导入场景 XML 与阶段参数（场景是被测对象，判定逻辑 QA 自建）
sys.path.insert(0, r"C:/Users/XUN/WorkBuddy/lsp-qa-verify/spike/mujoco_grasp")
import grasp_demo as gd  # noqa: E402


def qa_trial(seed: int, xml: str = gd.XML, hold_s: float = 5.0) -> dict:
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    rng = np.random.default_rng(seed)
    cube_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cube")
    qadr = model.jnt_qposadr[model.body_jntadr[cube_body]]
    data.qpos[qadr:qadr + 3] = [rng.uniform(-0.003, 0.003), rng.uniform(-0.003, 0.003),
                              gd.TABLE_TOP + gd.CUBE_HALF + 0.001]
    yaw = rng.uniform(-0.087, 0.087)
    data.qpos[qadr + 3:qadr + 7] = [np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]
    mujoco.mj_forward(model, data)
    lift_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "lift_act")
    grip_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "grip_act")

    stats = {"max_pen": 0.0, "max_speed": 0.0, "nan": False,
             "max_ke_jump": 0.0}
    prev_ke = None
    h = hashlib.sha256()

    def advance(seconds, palm_z, grip, monitor=False):
        nonlocal prev_ke
        n = int(round(seconds / model.opt.timestep))
        for _ in range(n):
            data.ctrl[lift_id] = palm_z - gd.PALM_OPEN_Z
            data.ctrl[grip_id] = grip
            mujoco.mj_step(model, data)
            if monitor:
                if not (np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()):
                    stats["nan"] = True
                for i in range(data.ncon):
                    c = data.contact[i]
                    if c.dist < 0:
                        stats["max_pen"] = max(stats["max_pen"], -float(c.dist))
                sp = float(np.abs(data.qvel).max())
                stats["max_speed"] = max(stats["max_speed"], sp)
                ke = float(data.energy[1]) if model.opt.enableflags & mujoco.mjtEnableBit.mjENBL_ENERGY else None
                if ke is not None and prev_ke is not None and prev_ke > 1e-9:
                    stats["max_ke_jump"] = max(stats["max_ke_jump"], ke / prev_ke)
                prev_ke = ke
                h.update(data.qpos.tobytes())
                h.update(data.qvel.tobytes())

    def cube_pose():
        return data.qpos[qadr:qadr + 7].copy()

    advance(0.5, gd.PALM_OPEN_Z, gd.OPEN_CTRL)
    z_before = float(data.qpos[qadr + 2])
    advance(1.5, gd.GRASP_PALM_Z, gd.OPEN_CTRL)
    advance(1.0, gd.GRASP_PALM_Z, gd.CLOSE_CTRL)
    advance(1.5, gd.LIFT_PALM_Z, gd.CLOSE_CTRL, monitor=True)
    pose_lifted = cube_pose()
    z_lifted = float(pose_lifted[2])
    # 保持 5s：逐步监测（比研发 0.5s 采样更严）
    hold_z = []
    for _ in range(int(hold_s / 0.1)):
        advance(0.1, gd.LIFT_PALM_Z, gd.CLOSE_CTRL, monitor=True)
        hold_z.append(float(data.qpos[qadr + 2]))
    pose_end = cube_pose()

    # ---- QA 独立判定 ----
    lift_gain = z_lifted - z_before                       # 提升净增
    hold_range_mm = (max(hold_z) - min(hold_z)) * 1000     # 逐步极差
    # 相对夹爪漂移（含水平）：palm 世界 z = PALM_OPEN_Z + lift qpos
    lift_jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "lift")
    palm_z = gd.PALM_OPEN_Z + float(data.qpos[model.jnt_qposadr[lift_jid]])
    rel_z = z_lifted - (palm_z - 0.06)
    xy_drift_mm = float(np.linalg.norm(pose_end[:2] - pose_lifted[:2])) * 1000
    success = (lift_gain > 0.1 and abs(rel_z) < 0.06
               and hold_range_mm < 5.0 and min(hold_z) > gd.TABLE_TOP + 0.1)
    return {
        "seed": seed, "qa_success": bool(success),
        "lift_gain_m": lift_gain, "z_lifted": z_lifted,
        "hold_range_mm_stepwise": hold_range_mm,
        "hold_xy_drift_mm": xy_drift_mm,
        "rel_z_to_palm_m": rel_z,
        "max_penetration_mm": stats["max_pen"] * 1000,
        "max_abs_qvel": stats["max_speed"],
        "nan": stats["nan"],
        "traj_sha256": h.hexdigest(),
        "noslip_iterations": int(model.opt.noslip_iterations),
    }


def main():
    results = [qa_trial(s) for s in range(10)]
    n_ok = sum(r["qa_success"] for r in results)
    # GRS-04 同种子复现（seed=3 重跑）
    rerun = qa_trial(3)
    det_ok = rerun["traj_sha256"] == results[3]["traj_sha256"]
    # GRS-05 反证：关掉 noslip（只改这一项）重跑 seed=0，看蠕滑是否复现
    xml_noslip_off = gd.XML.replace('noslip_iterations="20"', 'noslip_iterations="0"')
    counter = qa_trial(0, xml=xml_noslip_off)
    out = {
        "mujoco": mujoco.__version__,
        "qa_success_count": n_ok,
        "trials": results,
        "GRS04_same_seed_bitwise": det_ok,
        "GRS05_counterfactual_noslip_off_seed0": {
            "hold_range_mm": counter["hold_range_mm_stepwise"],
            "qa_success": counter["qa_success"],
            "note": "关掉 noslip 应复现蠕滑（研发声明 5s 漂移 2-3mm 量级）；若仍≈0 则调参记录存疑",
        },
    }
    payload = json.dumps(out, ensure_ascii=False, indent=2, default=lambda o: bool(o))
    (HERE / "qa_grs_results.json").write_text(payload, encoding="utf-8")
    print(f"QA 独立判定成功率: {n_ok}/10")
    for r in results:
        print(f"  seed={r['seed']} ok={r['qa_success']} lift={r['lift_gain_m']:.4f}m "
              f"hold漂移={r['hold_range_mm_stepwise']:.5f}mm xy漂移={r['hold_xy_drift_mm']:.5f}mm "
              f"max穿透={r['max_penetration_mm']:.4f}mm max|qvel|={r['max_abs_qvel']:.3f} noslip={r['noslip_iterations']}")
    print(f"GRS-04 同种子(3)跨运行逐位一致: {det_ok}")
    print(f"GRS-05 反证(noslip=0, seed0): 保持漂移 {counter['hold_range_mm_stepwise']:.4f}mm, "
          f"成功={counter['qa_success']}")


if __name__ == "__main__":
    main()