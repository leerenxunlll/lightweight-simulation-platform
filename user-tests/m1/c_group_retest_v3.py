# -*- coding: utf-8 -*-
"""C 组复测 v3 —— lulusim 封装路径（v1.7 终裁退回补证，判据 QA-M1-LIB-001 v1.7）。

背景（严过关 0f3b0bd v1.7 终裁）：v2 的 C-02「带载 60g」虚挂——SO-101 资产
gripper body 有显式 <inertial mass>（assets/so101_platform.xml L167），MuJoCo
质量聚合对显式 mass body 忽略子 geom mass → add_geom(mass=0.06) 总质量差
=0.0000，负载未进动力学；「开/关双 0.00mm」因此是假 PASS。属 MuJoCo 显式
mass 优先级知识盲区（team-lead 语），记入 presearch 笔记。

v3 三条整改（v1.7 补证要求逐条对齐）：
  [1] 负载挂法改「无显式 mass 子 body + density 折算」：
      gripper.add_body(name='payload_body', pos=[0,0,-0.06]) +
      geom BOX size=[0.02]*3, density=0.06/(8*0.02**3)（box 体积=8·sx·sy·sz）
  [2] 证据带**总质量差分断言**：挂前/挂后 m.body_mass.sum() 双值落
      result_json（payload_mass_before_kg / after / delta），判定
      abs(delta-0.06)<1e-4 —— v1.8 审计「带载类必须质量差」预对接
  [3] qfrc_gravcomp **三段序列**（ON→OFF→ON = 非零→零→非零）= 通道活性
      证据；每次 recompile 后**重取 arm._view._m/_d**（口径⑦：recompile
      替换 model/data 对象，闭包旧句柄读到编译前缓存值）
  C-01 收编严过关代测项：get_tcp() ↔ site xpos 一致性双值落盘（他实测
      0 / 1.7e-18m）。
  criteria 统一 v1.7（v1.6 已升；裸 mujoco 基线 evidence/ 保持 v1.6 历史）。

用法：
  LULUSIM_ROOT=<main检出> python user-tests/m1/c_group_retest_v3.py \
      [C-01|C-02|C-03|C-04|ALL] --evidence user-tests/m1/evidence_lulusim
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向含 lulusim/ 包的检出（main worktree/克隆）")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)

import c_group_retest as base  # noqa: E402
base.CRITERIA = "QA-M1-LIB-001 v1.7"        # Ev.finish 落盘用（全局覆盖）
from c_group_retest import Ev  # noqa: E402
import lulusim  # noqa: E402
import mujoco  # noqa: E402

import c_group_retest_v2 as v2  # noqa: E402  复用 _scene/c03/c04（先设好 LULUSIM_ROOT）

# v1.8 前瞻（严过关 65cf459 语义偏差预告）：被测代码态 SHA 必须落 result_json。
# commit_sha 是脚本工作区提交态，tested_commit = LULUSIM_ROOT 检出 SHA，双字段并存。
import subprocess  # noqa: E402
TESTED_COMMIT = subprocess.check_output(
    ["git", "-C", LULUSIM_ROOT, "rev-parse", "HEAD"],
    stderr=subprocess.DEVNULL).decode().strip() or "unknown"
_BaseEv = Ev


class Ev(_BaseEv):  # noqa: F811
    def __init__(self, cid, evdir):
        super().__init__(cid, evdir)
        self.result["tested_commit"] = TESTED_COMMIT


v2.Ev = Ev        # c01 复用路径同样带上 tested_commit

LOAD_60G = 0.06
QFRC_EPS = 1e-9


def c01(evdir):
    """C-01 / B6：v2 逻辑 + 收编 get_tcp↔site 一致性双值断言（v1.7 代测项）。"""
    passed = v2.c01(evdir)
    ev = Ev("C-01", evdir)   # 重开同名证据补字段（v2.c01 已 finish，此处只追加重写）
    sim = lulusim.Sim(v2._scene())
    arm = sim.robot("arm")
    sim.step(300)
    m_, d_ = arm._view._m, arm._view._d
    sid = mujoco.mj_name2id(m_, mujoco.mjtObj.mjOBJ_SITE, arm.tcp_site)
    gap = float(np.linalg.norm(np.asarray(arm.get_tcp()) - d_.site_xpos[sid]))
    # 双路一致性：get_tcp() 与 site xpos 差应到浮点噪声级
    ok = gap < 1e-9
    p = os.path.join(ev.dir, "result_json.json")
    res = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    res.update({"get_tcp_vs_site_gap_m": gap,
                "tcp_site_consistent": ok})
    json.dump(res, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2,
              default=str)
    mp = os.path.join(ev.dir, "manifest.json")
    man = json.load(open(mp, encoding="utf-8")) if os.path.isfile(mp) else {}
    man["criteria"] = base.CRITERIA
    json.dump(man, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    ev.raw("tcp_site_consistency.jsonl",
           [{"get_tcp": [round(x, 6) for x in map(float, arm.get_tcp())],
             "site_xpos": [round(x, 6) for x in map(float, d_.site_xpos[sid])],
             "gap_m": gap}])
    print(f"[C-01-v3增补] get_tcp↔site gap={gap:.2e}m 一致={ok}")
    return passed


def c02(evdir):
    """C-02 / B7（v1.7 重做）：真带载（子body+density）+ 质量差断言 + qfrc 三段。"""
    ev = Ev("C-02", evdir)
    scene = lulusim.Scene()
    scene.add_ground()
    scene.add_table(top_height=0.4)
    scene.place_robot("so101", "arm", pose=(0.3, 0, 0.4))
    # 不放 cube（v2 口径：home 相机↔cube 0.298mm 真实贴近）；干扰项远置
    scene.add_object("load60g", shape="box", size=(0.01, 0.01, 0.01),
                     pos=(2.0, 2.0, 0.5), mass=LOAD_60G)
    sim = lulusim.Sim(scene)
    arm = sim.robot("arm")
    # ---- [整改1] 挂前质量基准 → 子 body + density 折算真挂 ----
    mass_before = float(arm._view._m.body_mass.sum())
    sess = arm._view._sess
    m_ = arm._view._m
    sid = mujoco.mj_name2id(m_, mujoco.mjtObj.mjOBJ_SITE, arm.tcp_site)
    eb = mujoco.mj_id2name(m_, mujoco.mjtObj.mjOBJ_BODY, m_.site_bodyid[sid])
    gripper = [b for b in sess.spec.bodies if b.name == eb][0]
    pb = gripper.add_body(name="payload_body")
    pb.pos = [0.0, 0.0, -0.06]
    g = pb.add_geom(name="payload_geom", type=mujoco.mjtGeom.mjGEOM_BOX,
                    size=[0.02, 0.02, 0.02])
    g.density = LOAD_60G / (8 * 0.02 ** 3)     # box 体积 = 8·sx·sy·sz
    g.contype = 0
    g.conaffinity = 0
    sess.recompile(what="attach_payload")
    mass_after = float(arm._view._m.body_mass.sum())   # [口径⑦] 重取句柄
    mass_delta = mass_after - mass_before
    mass_ok = abs(mass_delta - LOAD_60G) < 1e-4
    # ---- [整改3] qfrc_gravcomp 三段序列（通道活性证据），每段重取 _d ----
    def qfrc_abs():
        return float(np.abs(arm._view._d.qfrc_gravcomp).sum())
    arm.set_gravcomp(True)
    sim.step(2)
    q_on1 = qfrc_abs()
    arm.set_gravcomp(False)
    sim.step(2)
    q_off = qfrc_abs()
    arm.set_gravcomp(True)
    sim.step(2)
    q_on2 = qfrc_abs()
    seq_ok = q_on1 > QFRC_EPS and q_off < QFRC_EPS and q_on2 > QFRC_EPS
    # ---- 带载静态保持（gravcomp ON，默认高增益 kp300~1200 语义）----
    ext = dict(arm.get_joint_positions())
    ext.update({"shoulder_lift": 0.2, "elbow_flex": 0.4, "wrist_flex": -0.5})
    arm.set_gravcomp(True)
    arm.set_ctrl(ext)
    for i in range(int(3.0 / sim.physics_dt)):     # settle——否则量到指令瞬态
        sim.step(1)
    p0 = arm.get_tcp().copy()
    rep0 = arm.penetration_report()
    rob_pen = [p for p in rep0["pairs"]
               if p["g1"].startswith("arm/") or p["g2"].startswith("arm/")]
    ncon0 = sum(1 for p in rob_pen if p["dist_m"] < 0)
    traj = []
    for i in range(int(1.0 / sim.physics_dt)):
        sim.step(1)
        if i % 100 == 0:
            traj.append({"t": round(i * sim.physics_dt, 4),
                         "tcp": [round(float(x), 6) for x in arm.get_tcp()]})
    drift_on = float(np.linalg.norm(arm.get_tcp() - p0)) * 1000
    # ---- OFF 对照（带载沉降区分度；重取句柄）----
    arm.set_gravcomp(False)
    arm.set_ctrl(ext)
    for i in range(int(3.0 / sim.physics_dt)):
        sim.step(1)
    p0b = arm.get_tcp().copy()
    for i in range(int(1.0 / sim.physics_dt)):
        sim.step(1)
    drift_off = float(np.linalg.norm(arm.get_tcp() - p0b)) * 1000
    passed = mass_ok and ncon0 == 0 and seq_ok and drift_on < 2.0
    print(f"[C-02-v3] 质量差={mass_delta:.6f}kg(应≈0.0600, 虚挂旧法=0.0000) "
          f"| qfrc三段 ON/OFF/ON={q_on1:.4f}/{q_off:.4f}/{q_on2:.4f} "
          f"| 带载漂移 ON={drift_on:.2f}mm OFF={drift_off:.2f}mm "
          f"| 前置穿透={ncon0} | 阈值: 差≈0.06∧三段∧<2mm → "
          f"{'PASS' if passed else 'FAIL'}")
    ev.result.update({
        "payload_mass_before_kg": round(mass_before, 6),
        "payload_mass_after_kg": round(mass_after, 6),
        "payload_mass_delta_kg": round(mass_delta, 6),
        "payload_mass_assert": bool(mass_ok),
        "qfrc_gravcomp_sequence": {"on1": round(q_on1, 4),
                                   "off": round(q_off, 4),
                                   "on2": round(q_on2, 4),
                                   "shape_ok": bool(seq_ok)},
        "palm_steady_error_mm": round(drift_on, 3), "threshold_mm": 2.0,
        "gravcomp_off_drift_mm": round(drift_off, 3),
        "gravcomp_default_bodies": sum(
            1 for v_ in arm.get_gravcomp().values() if v_ > 0),
        "ncon0_precondition_ok": ncon0 == 0,
        "note": "v1.7 重做：v2 的 add_geom(mass=) 挂显式 mass body 差=0.0000 虚挂"
                "（SO-101 gripper L167 显式 inertial），改子body+density 真挂"})
    tf = ev.raw("tcp_trajectory.jsonl", traj or [{"note": "empty"}])
    qf = ev.raw("qfrc_gravcomp_sequence.jsonl",
                [{"phase": "on1", "abs_sum": q_on1},
                 {"phase": "off", "abs_sum": q_off},
                 {"phase": "on2", "abs_sum": q_on2},
                 {"phase": "mass", "before": mass_before,
                  "after": mass_after, "delta": mass_delta}])
    ev.finish("PASS" if passed else "FAIL",
              raw_first={"palm_trajectory": tf,
                         "qfrc_gravcomp_sequence": qf},
              manifest_extra={"palm_steady_error_mm": round(drift_on, 3),
                              "load_case_kp300_1200_60g":
                                  "so101 lulusim default ctrlrange kp300~1200, "
                                  "payload 60g/0.06kg via subbody+density "
                                  f"(mass_delta={mass_delta:.6f}kg)",
                              "payload_mass_delta_kg": round(mass_delta, 6)})
    return passed


def c03(evdir):
    return v2.c03(evdir)      # 逻辑不变，criteria 随 base.CRITERIA 落 v1.7


def c04(evdir):
    return v2.c04(evdir)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    evdir = os.path.join(HERE, "evidence_lulusim")
    if "--evidence" in sys.argv:
        evdir = sys.argv[sys.argv.index("--evidence") + 1]
    which = [a.upper() for a in args] or ["ALL"]
    if "ALL" in which:
        which = ["C-01", "C-02", "C-03", "C-04"]
    fn = {"C-01": c01, "C-02": c02, "C-03": c03, "C-04": c04}
    res = {}
    for c in which:
        if c in fn:
            res[c] = fn[c](evdir)
    print("[C组v3 lulusim v1.7] 汇总:", res, "| 证据:", evdir)
    sys.exit(0 if all(res.values()) else 1)
