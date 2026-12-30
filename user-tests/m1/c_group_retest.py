# -*- coding: utf-8 -*-
"""C 组复测执行脚本（B6 / B7 / B8 三条 P1，按契约 §2c 判据）。

用法：python user-tests/m1/c_group_retest.py [B6|B7|B8|ALL]
每条用例输出：PASS/FAIL + 双值并排（实测值 | 阈值），失败退出码 1。
现状（dev/ai-pian e5ede9e，修复未落库）：三条均为 FAIL_WITH_KNOWN_DEFECT
（即"问题仍存在"，脚本为修复后验收用框架，现在跑应复现缺陷）。

【B7 口径更正 · yan-api 2026-12-30】原 API-010 最小复现 31mm 实测为
**穿桌接触污染**（初始 d.contact 中 fl_tip↔table dist=-0.0289，接触把
指尖顶起 31mm，方向向上而非重力下沉）。干净无穿透位形 60 点扫描
（25 个有效）：无 gravcomp 中位 2.52mm / max 7.06mm / p90 5.41mm；
MjSpec gravcomp=1 后全部 0.000mm / qfrc_gravcomp 非零 5 dof。
→ B7 复测工况应以「无穿透位形静态保持」为准，<2mm 判据不变且余量更足。
"""
import os
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, TESTS)
from t2_arm_pick_place import XML, ArmController  # noqa: E402

ARM_BODIES = ("turret", "upper", "fore", "wrist", "palm", "finger_left", "finger_right")


def _grav_spec():
    s = mujoco.MjSpec.from_file(XML)
    for b in s.bodies:
        if b.name in ARM_BODIES:
            b.gravcomp = 1.0
    return s.compile()


def b7():
    """B7：无穿透位形静态保持 1s，palm 位移 <2mm（双值并排）。"""
    m = mujoco.MjModel.from_xml_path(XML)
    adr = [int(m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n)])
           for n in ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")]
    q = [-1.23, 0.06, 0.02, 0.21]   # 扫描最差无穿透位形
    d = mujoco.MjData(m)
    for a, v in zip(adr, q):
        d.qpos[a] = v
    d.ctrl[:4] = q
    mujoco.mj_forward(m, d)
    assert d.ncon == 0, "该位形应无接触（工况前提）"
    p0 = d.body("palm").xpos.copy()
    for _ in range(int(1.0 / m.opt.timestep)):
        mujoco.mj_step(m, d)
    drift = float(np.linalg.norm(d.body("palm").xpos - p0)) * 1000
    print(f"[B7] 无gravcomp 干净位形漂移 = {drift:.2f}mm  | 阈值 <2mm")
    # gravcomp 路径（当前资产无 gravcomp 声明 → 平台封装落地后应自动生效）
    mg = _grav_spec()
    dg = mujoco.MjData(mg)
    adr_g = [int(mg.jnt_qposadr[mujoco.mj_name2id(mg, mujoco.mjtObj.mjOBJ_JOINT, n)])
             for n in ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")]
    for a, v in zip(adr_g, q):
        dg.qpos[a] = v
    dg.ctrl[:4] = q
    mujoco.mj_forward(mg, dg)
    p0 = dg.body("palm").xpos.copy()
    for _ in range(int(1.0 / mg.opt.timestep)):
        mujoco.mj_step(mg, dg)
    drift_g = float(np.linalg.norm(dg.body("palm").xpos - p0)) * 1000
    nz = int(np.sum(np.abs(dg.qfrc_gravcomp) > 1e-9))
    print(f"[B7] MjSpec gravcomp=1 漂移 = {drift_g:.2f}mm  | qfrc_gravcomp 非零 dof={nz} "
          f"| body_gravcomp 读回={np.round(mg.body_gravcomp, 1)}")
    print(f"[B7] 当前资产无 gravcomp 声明（文档/封装未落地）→ 现判 {'FAIL' if drift >= 2 else 'PASS'}")
    return drift < 2.0


def b6():
    """B6：repro_api017 断言反转——修复后 cube 距抓取点 <1m 或收到告警 = PASS。"""
    sys.path.insert(0, TESTS)
    import repro_api017_tcp_bias as r
    rc = r.main()
    # 原脚本 rc=0 表示 BUG 复现（弹飞），反转后 rc=0 为 PASS
    good = rc != 0
    print(f"[B6] repro_api017 退出码={rc}（0=缺陷复现/弹飞）→ B6 现判 {'PASS' if good else 'FAIL'}")
    return good


def b8():
    """B8：穿桌位形 qpos → reset('home') → mj_forward 零穿透。"""
    m = mujoco.MjModel.from_xml_path(XML)
    d = mujoco.MjData(m)
    kid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")
    print(f"[B8] mj_name2id(KEY,'home') = {kid}  | 期望 >=0")
    if kid < 0:
        print("[B8] 资产无命名 home keyframe → 现判 FAIL")
        return False
    adr = [int(m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n)])
           for n in ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")]
    for a, v in zip(adr, [0.281, 0.23, -0.929, 2.27]):
        d.qpos[a] = v
    mujoco.mj_forward(m, d)
    mujoco.mj_resetDataKeyframe(m, d, kid)
    mujoco.mj_forward(m, d)
    worst = 0.0
    for i in range(d.ncon):
        c = d.contact[i]
        worst = min(worst, c.dist)
    print(f"[B8] reset('home') 后最小接触 dist = {worst*1000:.2f}mm  | 阈值 >=0 零穿透")
    return worst >= 0.0


if __name__ == "__main__":
    which = sys.argv[1].upper() if len(sys.argv) > 1 else "ALL"
    res = {}
    if which in ("B6", "ALL"):
        res["B6"] = b6()
    if which in ("B7", "ALL"):
        res["B7"] = b7()
    if which in ("B8", "ALL"):
        res["B8"] = b8()
    print("[C组] 汇总:", res)
    sys.exit(0 if all(res.values()) else 1)
