# -*- coding: utf-8 -*-
"""API-017（P1）最小复现：TCP 偏置估错 → 指尖穿桌 → 接触求解爆能弹飞物块。

指尖底 = palm 原点 -0.11（finger body -0.06 + tip 半长 0.05）。
若误按 -0.06 估算，取 palm 目标 z=0.481（以为指尖到物块中心 0.421），
实际指尖底 0.371，插入台面（0.40）29mm → 求解器持续注入能量，
60g 物块被弹飞数米（本复现实测 x≈4.8m, y≈4.0m，落地）。

运行：python user-tests/repro_api017_tcp_bias.py
【修复后断言反转口径（§2c B6 / C-01）】脚本已改为 CI 回归用例：
  PASS 条件 = cube 距抓取点 <1.0m 或收到 solver_warning（落盘字段双值并排）；
  缺陷未修时仍复现「物块被弹飞 (>1m) 且零告警」→ FAIL。
  退出码仅辅助，裁决以落盘 result_json 字段（cube_distance_m / solver_warning_count）为准。
"""
import os
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from t2_arm_pick_place import ArmController, ease, XML  # noqa: E402


def main():
    m = mujoco.MjModel.from_xml_path(XML)
    d = mujoco.MjData(m)
    cb = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "cube")
    ca = int(m.jnt_qposadr[m.body_jntadr[cb]])
    names = ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")
    jids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n) for n in names]
    adr = [int(m.jnt_qposadr[j]) for j in jids]
    dof = [int(m.jnt_dofadr[j]) for j in jids]
    yaw = np.arctan2(0.15, 0.52)
    d.qpos[ca + 3:ca + 7] = [np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]
    q = np.array([yaw, -1.0, 1.6, np.pi / 2 + 1.0 - 1.6])
    for a, v in zip(adr, q):
        d.qpos[a] = v
    d.ctrl[:4] = q
    d.ctrl[4] = 0
    mujoco.mj_forward(m, d)
    ctl = ArmController(m, d, adr, dof)
    ctl.q_cmd = q.copy()
    dt = m.opt.timestep

    def go(p_end, T, grip=0.0):
        p0 = d.body("palm").xpos.copy()
        n = int(T / dt)
        for k in range(n + int(1.5 / dt)):
            ctl.step(p0 + (p_end - p0) * ease(k / n))
            d.ctrl[4] = grip
            mujoco.mj_step(m, d)
        for _ in range(int(4 / dt)):
            ctl.step(p_end)
            d.ctrl[4] = grip
            mujoco.mj_step(m, d)
            if np.linalg.norm(p_end - d.body("palm").xpos) < 0.003:
                break

    R = lambda r, th, z: np.array([r * np.cos(th), r * np.sin(th), z])
    go(R(0.30, yaw, 0.60), 3.0)
    go(R(0.54, yaw, 0.60), 4.0)
    go(np.array([0.52, 0.15, 0.58]), 2.0)
    go(np.array([0.52, 0.15, 0.505]), 2.5)   # 错误 pregrasp：指尖底已低于台面
    go(np.array([0.52, 0.15, 0.481]), 2.5)   # 错误 Z_GRASP：指尖底 0.371，穿桌 29mm
    cube = d.qpos[ca:ca + 3]
    dist = float(np.hypot(cube[0] - 0.52, cube[1] - 0.15))
    # 【C-01 证据落盘】不认退出码，读字段：cube 距离 + 告警计数（双值并排）
    n_warn = int(np.sum(d.warning.number)) if hasattr(d, "warning") else 0
    result = {
        "case": "C-01",
        "cube_xy": [float(cube[0]), float(cube[1])],
        "cube_distance_m": dist,
        "threshold_m": 1.0,
        "solver_warning_count": n_warn,
        "pass_criterion": "cube_distance < 1.0m OR solver_warning_count > 0",
        "verdict": "PASS" if (dist < 1.0 or n_warn > 0) else "FAIL",
    }
    print(f"cube = {np.round(cube, 3)}  距抓取点 {dist:.2f} m  "
          f"| 阈值 <1.0m 或 告警>0 | solver_warning={n_warn}")
    # 证据 JSON（可被审计工具读取；证据目录由环境变量 CGROUP_EVIDENCE_DIR 指定）
    ev = os.environ.get("CGROUP_EVIDENCE_DIR")
    if ev:
        os.makedirs(os.path.join(ev, "C-01"), exist_ok=True)
        import json
        with open(os.path.join(ev, "C-01", "result_json.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"判定 {result['verdict']}："
          f"{'物块被弹飞（缺陷仍在）' if dist > 1.0 and n_warn == 0 else '收到告警或物块未飞'}")
    # 退出码仅作辅助：0=PASS（距<1m 或收到告警），1=FAIL；裁决以落盘 result_json 字段为准
    return 0 if (dist < 1.0 or n_warn > 0) else 1


if __name__ == "__main__":
    sys.exit(main())
