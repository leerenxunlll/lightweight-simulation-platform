# -*- coding: utf-8 -*-
"""C 组复测执行脚本（B6/B7/B8 三条 P1，按契约 §2c + 严过关 v1.6 判据）。

用法：python user-tests/m1/c_group_retest.py [C-01|C-02|C-03|C-04|ALL] [--evidence DIR]
默认证据目录：user-tests/m1/evidence/（每条一子目录，manifest.json + result_json.json + 原始数据）

判据（对齐 QA-M1-LIB-001 v1.5 / B7 口径 v1.6 dev/yan-guoguan c83c047）：
  C-01 (B6)  cube 距抓取点 <1.0m 或收到 solver_warning（读落盘字段，不认退出码）
  C-02 (B7)  干净无穿透位形（d.ncon==0 硬前置）+ 最差位形 q=[-1.23,0.06,0.02,0.21]
             静态保持 1s；**必须带载 60g 挂 palm**；palm 稳态偏差 <2mm（不放宽）
  C-03 (B7 负向) 编译后改 m.body_gravcomp 数组 → 必须被拒绝或自动 recompile
             （静默无效即 FAIL）；验 qfrc_gravcomp 物理量非零（读回值不作数）
  C-04 (B8) 穿桌位形 qpos=[0.281,0.23,-0.929,2.27] → reset("home") → mj_forward
             → 枚举 d.contact 无 dist<0 臂↔桌对（落盘接触表）

证据约定（对齐 tests/m1/qa_m1_c_retest.py --audit）：
  evidence/C-0x/manifest.json  —— 字段=审计工具 REQUIRED_EVIDENCE 键
  evidence/C-0x/result_json.json —— 含 commit_sha / env / criteria 三字段
  evidence/C-0x/*.jsonl|*.csv  —— 原始数据（轨迹/接触枚举/事件流）
现状（dev/ai-pian e5ede9e，修复未落库）：四条现判 FAIL（缺陷仍在）。
"""
import datetime
import json
import os
import platform
import subprocess
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, TESTS)

ASSET_XML = os.path.join(TESTS, "assets", "arm_table.xml")
ARM_NAMES = ("j0_yaw", "j1_shoulder", "j2_elbow", "j3_wrist")
ARM_BODIES = ("turret", "upper", "fore", "wrist", "palm", "finger_left", "finger_right")
CRITERIA = "QA-M1-LIB-001 v1.6"   # 严过关意见：单版本号（v1.6 已含 B7 口径 c83c047）
WORST_Q = [-1.23, 0.06, 0.02, 0.21]     # v1.6 最差无穿透位形（扫描 max 7.06mm）
LOAD_60G = 0.06


def commit_sha():
    """被测提交 SHA：优先环境变量 CGROUP_TESTED_SHA，否则取仓库 HEAD。"""
    sha = os.environ.get("CGROUP_TESTED_SHA")
    if sha:
        return sha
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=TESTS,
                                       stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


def env_fp():
    fp = {"os": platform.platform(), "python": platform.python_version(),
          "cpu": platform.processor(),
          "time_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    for mod in ("numpy", "mujoco"):
        try:
            fp[mod] = __import__(mod).__version__
        except Exception:
            fp[mod] = None
    return fp


class Ev:
    """一条证据：写 result_json.json + manifest.json + 原始数据文件。"""

    def __init__(self, cid, evdir):
        self.cid, self.dir = cid, os.path.join(evdir, cid)
        os.makedirs(self.dir, exist_ok=True)
        self.raw_files = {}
        self.result = {"case": cid, "commit_sha": commit_sha(), "env": env_fp(),
                       "criteria": CRITERIA}

    def raw(self, name, rows):
        if rows and isinstance(rows[0], dict):
            p = os.path.join(self.dir, name)
            with open(p, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
        else:
            p = os.path.join(self.dir, name)
            with open(p, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(",".join(str(x) for x in r) + "\n")
        self.raw_files[name] = os.path.basename(p)
        return os.path.basename(p)

    def finish(self, verdict, manifest_extra=None, raw_first=None):
        self.result["verdict"] = verdict
        with open(os.path.join(self.dir, "result_json.json"), "w", encoding="utf-8") as f:
            json.dump(self.result, f, ensure_ascii=False, indent=2, default=str)
        man = {"result_json": "result_json.json", "commit_sha": self.result["commit_sha"]}
        if raw_first:
            man.update(raw_first)
        if manifest_extra:
            man.update(manifest_extra)
        with open(os.path.join(self.dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(man, f, ensure_ascii=False, indent=2)
        return verdict


def _arm_adr(m):
    return [int(m.jnt_qposadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n)])
            for n in ARM_NAMES]


def _grav_spec(load_kg=0.0, grav=True):
    """MjSpec 声明路径：臂链 gravcomp=1（grav=False 时只挂负载）；
    可挂 60g 负载 geom 到 palm（带载工况）。"""
    s = mujoco.MjSpec.from_file(ASSET_XML)
    for b in s.bodies:
        if b.name in ARM_BODIES:
            if grav:
                b.gravcomp = 1.0
            if b.name == "palm" and load_kg > 0:
                g = b.add_geom(name="payload_load", type=mujoco.mjtGeom.mjGEOM_BOX,
                               size=[0.01, 0.01, 0.01], pos=[0, 0, -0.05], mass=load_kg)
                g.contype = 0
                g.conaffinity = 0
    return s.compile()


def hold_drift(m, q, seconds=1.0):
    """静态保持（ctrl=q）量 palm 位移；返回 (drift_mm, 前提接触数, 轨迹)。"""
    d = mujoco.MjData(m)
    adr = _arm_adr(m)
    for a, v in zip(adr, q):
        d.qpos[a] = v
    d.ctrl[:4] = q
    d.ctrl[4] = 0
    mujoco.mj_forward(m, d)
    ncon0 = int(d.ncon)
    p0 = d.body("palm").xpos.copy()
    traj = []
    for k in range(int(seconds / m.opt.timestep)):
        mujoco.mj_step(m, d)
        if k % 10 == 0:
            traj.append((round(d.time, 4), *[round(float(x), 5) for x in d.body("palm").xpos]))
    drift = float(np.linalg.norm(d.body("palm").xpos - p0)) * 1000
    return drift, ncon0, traj, d


def c01(evdir):
    """C-01 / B6：读落盘字段（cube 距离/告警），不认退出码。"""
    import repro_api017_tcp_bias as r
    evdir = os.path.abspath(evdir)
    ev = Ev("C-01", evdir)
    os.environ["CGROUP_EVIDENCE_DIR"] = evdir
    rc = r.main()            # 副作用：落盘 C-01/result_json.json（含 cube_distance_m / solver_warning_count）
    with open(os.path.join(evdir, "C-01", "result_json.json"), encoding="utf-8") as f:
        rf = json.load(f)
    dist = float(rf.get("cube_distance_m", 99.0))
    nw = int(rf.get("solver_warning_count", 0))
    passed = (dist < 1.0) or (nw > 0)
    ev.result.update({"cube_distance_m": dist, "threshold_m": 1.0,
                      "solver_warning_count": nw, "repro_exit_code": rc})
    # cube_distance_or_warning 文件：落盘距离+告警双值（原始数据载体）
    dw = ev.raw("cube_distance_or_warning.jsonl",
                [{"cube_distance_m": dist, "threshold_m": 1.0, "solver_warning_count": nw,
                  "source": "repro_api017_tcp_bias.main()"}])
    ev.finish("PASS" if passed else "FAIL", raw_first={"cube_distance_or_warning": dw})
    print(f"[C-01] cube距离={dist:.2f}m | 阈值<1.0 或 告警>0 | solver_warning={nw} → "
          f"{'PASS' if passed else 'FAIL'}（退出码 {rc} 仅辅助）")
    return passed


def c02(evdir):
    """C-02 / B7：干净位形 + 最差位形静态 1s，空载/带载 60g 双工况，<2mm。"""
    ev = Ev("C-02", evdir)
    m_empty = mujoco.MjModel.from_xml_path(ASSET_XML)
    cases = {}
    traj_all = []
    for tag, mm in (("empty", m_empty), ("load60g", _grav_spec(LOAD_60G, grav=False))):
        drift, ncon0, traj, _ = hold_drift(mm, WORST_Q, 1.0)
        cases[tag] = {"drift_mm": round(drift, 3), "ncon_at_start": ncon0}
        traj_all += [{"case": tag, "t": t, "x": x, "y": y, "z": z} for (t, x, y, z) in traj]
        print(f"[C-02] 无gravcomp {tag}: 漂移={drift:.2f}mm 前提接触数={ncon0}")
    # gravcomp 声明路径对照（带载 60g）
    mg = _grav_spec(LOAD_60G)
    dg = mujoco.MjData(mg)
    adr = _arm_adr(mg)
    for a, v in zip(adr, WORST_Q):
        dg.qpos[a] = v
    dg.ctrl[:4] = WORST_Q
    dg.ctrl[4] = 0
    mujoco.mj_forward(mg, dg)
    p0 = dg.body("palm").xpos.copy()
    for k in range(int(1.0 / mg.opt.timestep)):
        mujoco.mj_step(mg, dg)
    drift_g = float(np.linalg.norm(dg.body("palm").xpos - p0)) * 1000
    nz = int(np.sum(np.abs(dg.qfrc_gravcomp) > 1e-9))
    print(f"[C-02] MjSpec gravcomp=1 带载60g: 漂移={drift_g:.2f}mm qfrc_gravcomp非零dof={nz} "
          f"body_gravcomp读回={np.round(mg.body_gravcomp, 1)}")
    # 前提：空载起始必须无接触（硬前置 d.ncon==0）
    ncon_ok = all(v["ncon_at_start"] == 0 for v in cases.values())
    err = max(v["drift_mm"] for v in cases.values())
    passed = ncon_ok and err < 2.0
    ev.result.update({"palm_steady_error_mm": round(err, 3), "threshold_mm": 2.0,
                      "cases": cases, "gravcomp_path_drift_mm": round(drift_g, 3),
                      "gravcomp_qfrc_nonzero_dof": nz, "ncon0_precondition_ok": ncon_ok})
    tf = ev.raw("palm_trajectory.jsonl", traj_all)
    ev.finish("PASS" if passed else "FAIL",
              raw_first={"palm_trajectory": tf},
              manifest_extra={"palm_steady_error_mm": round(err, 3),
                              "load_case_kp300_1200_60g": "kp300-1200 arm, load 60g on palm"})
    print(f"[C-02] palm稳态偏差(带载60g最差)={err:.2f}mm | 阈值<2mm → {'PASS' if passed else 'FAIL'}")
    return passed


def c03(evdir):
    """C-03 / B7 负向：编译后改 m.body_gravcomp 数组必须被拒绝或自动 recompile。"""
    ev = Ev("C-03", evdir)
    m = mujoco.MjModel.from_xml_path(ASSET_XML)
    d = mujoco.MjData(m)
    bid = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, b) for b in ARM_BODIES]
    # 走「编译后改数组」路径
    for i in bid:
        m.body_gravcomp[i] = 1.0
    readback = [float(m.body_gravcomp[i]) for i in bid]
    adr = _arm_adr(m)
    for a, v in zip(adr, WORST_Q):
        d.qpos[a] = v
    d.ctrl[:4] = WORST_Q
    mujoco.mj_forward(m, d)
    p0 = d.body("palm").xpos.copy()
    for k in range(int(1.0 / m.opt.timestep)):
        mujoco.mj_step(m, d)
    drift = float(np.linalg.norm(d.body("palm").xpos - p0)) * 1000
    nz = int(np.sum(np.abs(d.qfrc_gravcomp) > 1e-9))
    rejected = False  # 现状：静默接受（无异常无告警）→ False
    recompiled = nz > 0
    phys_ok = recompiled  # 物理量 qfrc_gravcomp 非零才算生效
    passed = rejected or recompiled
    print(f"[C-03] 编译后改数组: 读回={readback} qfrc_gravcomp非零dof={nz} 漂移={drift:.2f}mm "
          f"→ 拒绝={rejected} 自动recompile={recompiled} → {'PASS' if passed else 'FAIL'}（静默无效=FAIL）")
    ev.result.update({"readback": readback, "qfrc_nonzero_dof": nz, "drift_mm": round(drift, 3),
                      "rejected": rejected, "auto_recompiled": recompiled,
                      "physical_check_note": "qfrc_gravcomp 非零才算生效；读回值不作数"})
    ev.finish("PASS" if passed else "FAIL",
              manifest_extra={"negative_rejected_or_recompiled": bool(passed),
                              "qfrc_gravcomp_physical_check": bool(phys_ok)})
    return passed


def c04(evdir):
    """C-04 / B8：穿桌位形 → reset('home') → mj_forward 零穿透（落盘接触表）。"""
    ev = Ev("C-04", evdir)
    m = mujoco.MjModel.from_xml_path(ASSET_XML)
    d = mujoco.MjData(m)
    kid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")
    print(f"[C-04] mj_name2id(KEY,'home') = {kid} | 期望 >=0")
    if kid < 0:
        ev.result.update({"home_key_exists": False, "contact_min_dist_mm": None,
                          "arm_table_pairs": []})
        ev.raw("contact_enumeration.jsonl", [{"note": "no home keyframe; cannot run reset('home')"}])
        ev.finish("FAIL", raw_first={"contact_enumeration_file": "contact_enumeration.jsonl"})
        return False
    adr = _arm_adr(m)
    for a, v in zip(adr, [0.281, 0.23, -0.929, 2.27]):
        d.qpos[a] = v
    mujoco.mj_forward(m, d)
    mujoco.mj_resetDataKeyframe(m, d, kid)
    mujoco.mj_forward(m, d)
    table_g = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "table")
    arm_bodies = {mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, b) for b in ARM_BODIES}
    rows, worst = [], 0.0
    for i in range(d.ncon):
        c = d.contact[i]
        g1 = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, c.geom1)
        g2 = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, c.geom2)
        b1, b2 = m.geom_bodyid[c.geom1], m.geom_bodyid[c.geom2]
        is_arm_table = (c.geom1 == table_g and b2 in arm_bodies) or (c.geom2 == table_g and b1 in arm_bodies)
        rows.append({"geom1": g1, "geom2": g2, "dist_mm": round(float(c.dist) * 1000, 3),
                     "arm_table": bool(is_arm_table)})
        worst = min(worst, c.dist)
    passed = worst >= 0.0
    print(f"[C-04] reset('home') 后最小接触 dist={worst*1000:.2f}mm | 阈值>=0 → {'PASS' if passed else 'FAIL'}")
    ev.result.update({"home_key_exists": True, "contact_min_dist_mm": round(worst * 1000, 3),
                      "ncon_after_reset": int(d.ncon), "contacts": rows})
    cf = ev.raw("contact_enumeration.jsonl", rows or [{"note": "zero contacts"}])
    ev.finish("PASS" if passed else "FAIL", raw_first={"contact_enumeration_file": cf})
    return passed


if __name__ == "__main__":
    which = [a.upper() for a in sys.argv[1:] if not a.startswith("--")]
    evdir = os.path.join(HERE, "evidence")
    if "--evidence" in sys.argv:
        evdir = sys.argv[sys.argv.index("--evidence") + 1]
    which = which or ["ALL"]
    if "ALL" in which:
        which = ["C-01", "C-02", "C-03", "C-04"]
    fn = {"C-01": c01, "C-02": c02, "C-03": c03, "C-04": c04}
    res = {}
    for c in which:
        if c in fn:
            res[c] = fn[c](evdir)
    print("[C组] 汇总:", res, "| 证据目录:", evdir)
    sys.exit(0 if all(res.values()) else 1)
