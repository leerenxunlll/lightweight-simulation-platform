# -*- coding: utf-8 -*-
"""API-017（P1）最小复现：TCP 偏置估错 → 指尖穿桌 → 接触求解爆能弹飞物块。

指尖底 = palm 原点 -0.11（finger body -0.06 + tip 半长 0.05）。
若误按 -0.06 估算，取 palm 目标 z=0.481（以为指尖到物块中心 0.421），
实际指尖底 0.371，插入台面（0.40）29mm → 求解器持续注入能量，
60g 物块被弹飞数米（本复现实测 x≈4.8m, y≈4.0m，落地）。

运行：python user-tests/repro_api017_tcp_bias.py
预期输出：BUG 复现成功（cube 距抓取点 > 1m）。若平台修复（TCP 查询 API/
异常告警）后此脚本应改为断言"有告警或物块未飞"，作 CI 回归用例。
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
    print(f"cube = {np.round(cube, 3)}  距抓取点 {dist:.2f} m")
    if dist > 1.0:
        print("BUG 复现成功：TCP 偏置估错 → 物块被弹飞（无任何报错/告警）")
        return 0
    print("未复现（平台可能已修复或环境差异）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
