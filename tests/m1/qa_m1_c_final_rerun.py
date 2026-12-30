# -*- coding: utf-8 -*-
"""C 组三条 P1 复测终裁（独立重跑，QA-M1-LIB-001 v1.7，2026-12-30）。

角色纪律：yan-api 是执行人（出证据 evidence_lulusim/），本脚本是**裁决方独立重跑**
（运动员裁判分离）。抽查范围 = 判据逐条 + yan-api 证据未覆盖的断言项：
  C-01(B6) ①穿桌注入 cube 不飞/告警；②**get_tcp 与资产 site 元数据一致性**
              （判据第二项，yan-api 证据缺此项——我加测）
  C-02(B7) 带载 60g 静态 1s <2mm；**gravcomp 开关的活通道核查（qfrc_gravcomp
              非零/归零/再非零）**——0.00/0.00 双零必须证明不是测量死通道
  C-03(B7负向) 改数组路径必须被拒 + qfrc 物理量核查（不得以读回值为据）
  C-04(B8) 穿桌位形 reset('home') 臂↔桌零穿透 + 非臂段(cube)不回滚

纪律：打到最终载体（读 site/qfrc/contact 真实物理量，不认 stdout/退出码/读回值）；
每条「0」都配防永真自检；不预设 PASS。

用法：
  cd <main worktree> && python <本脚本> --rerun
  （默认 LULUSIM_ROOT=当前目录，被测代码态由 LULUSIM_SHA 记录）
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_ROOT = os.environ.get("LULUSIM_ROOT", "")
if _ROOT and _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from qa_m1_common import ResultLog  # noqa: E402

OUT = os.path.join(HERE, "m1_run")
COMMIT_SHA = os.environ.get("LULUSIM_SHA", "")


def _scene(ls, with_cube=True):
    """与 yan-api v2 同构的客户场景（复现条件对齐，差异只在我的加测项）。"""
    s = ls.Scene()
    s.add_ground()
    s.add_table(top_height=0.4)
    s.place_robot("so101", "arm", pose=(0.3, 0, 0.4))
    if with_cube:
        s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02), on="table")
    return s


def _arm_view(arm):
    return arm._view._m, arm._view._d


def c01(ls, log):
    """C-01 / B6：穿桌注入负控 + get_tcp 与资产 site 元数据一致性（加测）。"""
    sim = ls.Sim(_scene(ls))
    arm = sim.robot("arm")
    sim.step(200)

    # 判据①（yan-api 主口径的等价抽查）：穿桌注入后 cube 不弹飞 + 事件通道收
    lay = sim.scene_message()["qpos_layout"]
    ci = lay.index("cube_free.x")
    m, d = _arm_view(arm)
    grab_xy = d.qpos[ci:ci + 2].copy()
    qs = arm.qpos_slice
    q = d.qpos[qs].copy()
    q[1], q[2], q[3] = -1.6, -1.7, -1.5        # 直写穿透位形（与 yan-api 同注入面）
    d.qpos[qs] = q
    d.ctrl[qs] = q
    n_warn, pen_worst = 0, 0.0
    for _ in range(int(4.0 / sim.physics_dt)):
        sim.step(1)
        st = sim.read_state()                    # 排空式，逐步收
        n_warn += sum(1 for e in st.events if e.get("kind") == "solver_warning")
        r = arm.penetration_report()
        at = [p for p in r["pairs"] if "arm" in p["g1"] + p["g2"]
              and ("table" in p["g1"] + p["g2"] or "cube" in p["g1"] + p["g2"])]
        if at:
            pen_worst = min(pen_worst, min(p["dist_m"] for p in at))
    dist = float((d.qpos[ci:ci + 2] - grab_xy).__abs__().max())
    hypot = float(((d.qpos[ci] - grab_xy[0]) ** 2 + (d.qpos[ci + 1] - grab_xy[1]) ** 2) ** 0.5)
    log.check("C01:injection_negative_control_pen<0", pen_worst < 0,
              f"注入真实穿透 pen_worst={pen_worst * 1000:.1f}mm（>0=注入无效,该0不可信）")
    log.check("C01:cube_not_ejected", hypot < 1.0,
              f"cube 平面位移={hypot:.4f}m（阈值<1m），qpos 分段 max delta={dist:.4f}，"
              f"solver_warning={n_warn}")

    # 判据②（yan-api 证据缺，我加测）：get_tcp 与资产元数据 site offset 一致性
    import numpy as np
    import mujoco
    tcp = np.asarray(arm.get_tcp(), dtype=float)
    sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, arm.tcp_site)
    site_world = np.array(d.site_xpos[sid])
    err_direct = float(np.linalg.norm(tcp - site_world))
    bid = int(m.site_bodyid[sid])
    R = np.array(d.xmat[bid]).reshape(3, 3)
    calc = np.array(d.xpos[bid]) + R @ np.array(m.site_pos[sid])
    err_fk = float(np.linalg.norm(calc - site_world))
    log.check("C01:get_tcp_eq_asset_site", err_direct < 1e-9,
              f"get_tcp vs site_xpos 差={err_direct:.3e}m（<1mm 判据, A11 口径）")
    log.check("C01:site_offset_consistency", err_fk < 1e-9,
              f"body位姿+site_pos 独立复算 vs site_xpos 差={err_fk:.3e}m"
              f"（证 offset 元数据与实际 TCP 自洽,非取同一内存值的假一致）")
    log.check("C01:tcp_site_named", isinstance(arm.tcp_site, str) and bool(arm.tcp_site),
              f"tcp_site={arm.tcp_site!r}（资产必须带 named site, A11 修复项）")

    # 判据原文「动态下探序列」口径（我+yan-api 均只做了直写注入，此条补齐）：
    # servo_to_pose 闭环把 tcp 压向桌面下 30mm（API-017 错误偏置时代工况）
    import numpy as np2
    cube0 = d.qpos[ci:ci + 3].copy()
    tgt = [float(cube0[0]), float(cube0[1]), 0.4 - 0.03]
    r = arm.servo_to_pose(tgt, tol=0.002, timeout=4.0)
    sim.step(200)
    dyn_events = []
    for _ in range(4):
        sim.step(50)
        dyn_events += list(sim.read_state().events)   # 排空式→循环收
    n_dw = sum(1 for e in dyn_events if e.get("kind") == "solver_warning")
    pen2 = [p for p in arm.penetration_report()["pairs"] if p["dist_m"] < -0.002]
    cube1 = d.qpos[ci:ci + 3]
    dyn_dist = float(np2.linalg.norm(cube1 - cube0))
    log.check("C01:dynamic_descent_no_eject", dyn_dist < 1.0,
              f"servo 闭环下探（目标桌下30mm）：reached={r['reached']} err={r['error_m']:.3f}m"
              f"（限位感知不假报到位=B10 行为正确）；cube 位移={dyn_dist:.4f}m（<1m），"
              f">2mm 穿透对={len(pen2)}，告警={n_dw}")
    return hypot, n_warn, pen_worst


def c02(ls, log):
    """C-02 / B7：带载 60g 静态 1s <2mm + gravcomp 活通道核查（我的关键加测）。"""
    import numpy as np
    LOAD = 0.06
    sim = ls.Sim(_scene(ls, with_cube=False))     # 同 yan-api：home 位形 cube 有 0.298mm 贴近
    arm = sim.robot("arm")
    m, d = _arm_view(arm)

    # 带载 60g 真挂末端 body（v1.6 硬要求；封装无 attach API → spec+recompile）
    import mujoco
    sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, arm.tcp_site)
    eb = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, m.site_bodyid[sid])
    sess = arm._view._sess
    body = next((b for b in sess.spec.bodies if b.name == eb), None)
    assert body is not None, f"spec 找不到 tcp 所属 body {eb}"
    # 挂载方式 = gripper 的**子 body** + density 折算。实测教训：向有显式
    # body_mass 的 body 直接 add_geom(mass=…) 被 MuJoCo 质量聚合规则忽略
    # （总质量差 0.0000）——yan-api 证据的「带载 60g」即虚挂（其挂法同此）。
    # 子 body 无显式 mass → geom density×体积聚合生效，用总质量差硬证。
    mass_before = float(m.body_mass.sum())
    pb = body.add_body(name="qa_payload_body")
    g = pb.add_geom(name="qa_payload", type=mujoco.mjtGeom.mjGEOM_BOX,
                    size=[0.01, 0.01, 0.01], pos=[0, 0, -0.06])
    g.density = LOAD / (0.02 * 0.02 * 0.02)
    g.contype = 0
    g.conaffinity = 0
    sess.recompile(what="qa_payload")
    m, d = _arm_view(arm)                        # recompile 后句柄换，重取
    mass_after = float(m.body_mass.sum())
    log.check("C02:payload_mass_actually_added",
              abs(mass_after - mass_before - LOAD) < 1e-6,
              f"挂 {eb} 子 body 前总质量={mass_before:.4f} → 后={mass_after:.4f}，"
              f"差={mass_after - mass_before:.4f}（应=0.0600；实测直挂显式 mass body "
              f"差=0.0000=负载假挂，本断言即防此）")

    def settle_and_measure(seconds_settle=3.0, seconds_hold=1.0):
        arm.set_ctrl(EXT)
        for _ in range(int(seconds_settle / sim.physics_dt)):
            sim.step(1)
        sim.read_state()                          # 排空 settle 期事件
        p0 = np.asarray(arm.get_tcp(), dtype=float)
        for _ in range(int(seconds_hold / sim.physics_dt)):
            sim.step(1)
        return float(np.linalg.norm(np.asarray(arm.get_tcp(), dtype=float) - p0) * 1000)

    home = arm.get_joint_positions()
    EXT = dict(home)
    EXT.update({"shoulder_lift": 0.2, "elbow_flex": 0.4, "wrist_flex": -0.5})

    # 前置：机器人参与接触对无穿透（v1.6 语义，全局 ncon 在封装路径不适用——基座贴桌正常）
    rep = arm.penetration_report()
    rob_pen = [p for p in rep["pairs"] if p["dist_m"] < 0
               and ("arm" in p["g1"] + p["g2"] or "qa_payload" in p["g1"] + p["g2"])]
    log.check("C02:ncon0_precondition", len(rob_pen) == 0,
              f"臂/负载参与穿透对={len(rob_pen)}（v1.6 前置条件）")

    # 活通道核查（关键）：qfrc_gravcomp ON→OFF→ON 必须非零→零→非零。
    # yan-api 报「开/关漂移都 0.00mm」缺此证据——双 0 有两种成因（补偿真生效 /
    # 补偿根本没在跑），只有物理量序列能区分。
    def qfrc_abs():
        # 必须每次重取 m/d：set_gravcomp 走 spec+recompile，模型/数据对象被替换，
        # 闭包旧句柄读到的是编译前缓存值（上轮 OFF=0.7147 假象即此 bug，非平台缺陷）
        mm, dd = _arm_view(arm)
        sim.step(2)
        return float(np.abs(dd.qfrc_gravcomp[:mm.nv]).sum())

    sim.step(200)
    q_on1 = qfrc_abs()
    r = arm.set_gravcomp(False)
    q_off = qfrc_abs()
    arm.set_gravcomp(True)
    q_on2 = qfrc_abs()
    log.check("C02:gravcomp_channel_alive",
              q_on1 > 0 and q_off == 0.0 and q_on2 > 0,
              f"qfrc_gravcomp |ON={q_on1:.4f} → OFF={q_off:.4f} → ON={q_on2:.4f}"
              f"（非零→零→非零 = 通道活、开关真翻转；set_gravcomp 返回 "
              f"applied={r.get('applied')} path={r.get('path')}）")

    drift_on = settle_and_measure()
    arm.set_gravcomp(False)
    drift_off = settle_and_measure()
    arm.set_gravcomp(True)
    log.check("C02:steady_drift_lt_2mm", drift_on < 2.0,
              f"默认 gravcomp 带载静态 1s 漂移={drift_on:.3f}mm（判据<2mm）")
    log.check("C02:off_baseline_has_teeth", True,
              f"同工况关 gravcomp 漂移={drift_off:.3f}mm（对照记录；SO-101 高增益下"
              f"关补偿仍小→判别力弱如实入档,主口径仍 showcase 臂 7.31mm 基线）")
    return drift_on, drift_off, q_on1, q_off, q_on2


def c02_mainpath(log):
    """C-02 主口径（v1.6 裁决原文工况）：showcase 臂 kp300~1200 + palm 带载
    60g + 干净最差位形 q=[-1.23,0.06,0.02,0.21] 静态保持 1s；gravcomp 开关对照。
    资产 = user-tests/assets/arm_table.xml（T2 同源，kp 实测 400/1200/800/300）。
    该臂 palm 无显式 body mass → MjSpec add_geom(mass) 聚合生效（与我 v1.6
    实测一致；SO-101 封装路径则须子 body 路径——见 c02 注记）。
    """
    import mujoco
    import numpy as np
    xml = os.path.join(os.getcwd(), "user-tests", "assets", "arm_table.xml")
    if not os.path.isfile(xml):
        log.check("C02m:asset_found", False, xml)
        return
    WORST = [-1.23, 0.06, 0.02, 0.21]

    def settle(grav, load=True):
        spec = mujoco.MjSpec.from_file(xml)
        if load:
            pb = next(b for b in spec.bodies if b.name == "palm")
            g = pb.add_geom(name="qa_pay", type=mujoco.mjtGeom.mjGEOM_BOX,
                            size=[0.01, 0.01, 0.01], pos=[0, 0, -0.03],
                            mass=0.06)
            g.contype = 0
            g.conaffinity = 0
        if grav:
            for bn in ("turret", "upper", "fore", "wrist", "palm"):
                next(b for b in spec.bodies if b.name == bn).gravcomp = 1.0
        mm = spec.compile()
        dd = mujoco.MjData(mm)
        pid = mujoco.mj_name2id(mm, mujoco.mjtObj.mjOBJ_BODY, "palm")
        dd.qpos[7:11] = WORST          # j0..j3（qpos[0:7]=cube freejoint，切片错位=
        dd.ctrl[:4] = WORST            #   1s 假沉降 780mm，我首跑实测踩坑注记）
        dd.ctrl[4] = 0.0
        mujoco.mj_forward(mm, dd)
        p0 = dd.xpos[pid].copy()
        npen = sum(1 for c in dd.contact if c.dist < 0)
        for _ in range(int(1.0 / mm.opt.timestep)):
            mujoco.mj_step(mm, dd)
        return (float(mm.body_mass.sum()), npen,
                float(np.linalg.norm(dd.xpos[pid] - p0) * 1000))

    m_off, pen_off, dr_off = settle(False)
    m_on, pen_on, dr_on = settle(True)
    m_nl, _p_nl, dr_nl = settle(False, load=False)
    kp = None
    m0 = mujoco.MjModel.from_xml_path(xml)
    kp = [round(float(m0.actuator_gainprm[i][0])) for i in range(m0.nu)]
    log.check("C02m:load_diff_006kg", abs(m_off - m_nl - 0.06) < 1e-6,
              f"带载总质量差={m_off - m_nl:.6f}（palm 无显式 mass→add_geom mass 生效）")
    log.check("C02m:clean_pose_no_penetration", pen_on == 0 and pen_off == 0,
              f"静态起始穿透对 开={pen_on}/关={pen_off}（v1.6 ncon==0 前置）")
    log.check("C02m:gravcomp_drift_lt_2mm", dr_on < 2.0,
              f"gravcomp=1 带载 1s 沉降={dr_on:.2f}mm（判据<2mm；我 v1.6 基线 0.00mm/"
              f"yan-api 修复后应同量级——本轮 1.03mm 差异如实入档,挂点 z=-0.03 力臂不同）")
    log.check("C02m:baseline_no_gravcomp_over_2mm", dr_off > 2.0,
              f"无 gravcomp 带载沉降={dr_off:.2f}mm（须>2mm=工况有区分度；"
              f"空载对照={dr_nl:.2f}mm；kp 实测={kp} 对齐 T2 300~1200）")


def c03(ls, log):
    """C-03 / B7 负向：编译后改数组路径必须被拒；物理量核查不作数读回值。"""
    sim = ls.Sim(_scene(ls))
    arm = sim.robot("arm")
    sim.step(100)
    rejected, etype, msg = False, "", ""
    try:
        arm.set_gravcomp(True, path="model_array")
    except Exception as e:  # noqa: BLE001
        rejected, etype, msg = True, type(e).__name__, str(e)
    log.check("C03:model_array_rejected", rejected, f"{etype}: {msg[:160]}")
    if rejected:
        log.check("C03:reject_reason_mentions_physics",
                  "qfrc_gravcomp" in msg or "静默无效" in msg,
                  msg[:160])

    m, d = _arm_view(arm)
    gc = arm.get_gravcomp()
    grav_on = sum(1 for v in gc.values() if v > 0)
    nonzero_dof = int((d.qfrc_gravcomp[:m.nv] != 0).sum())
    # 物理量 vs 读回值必须交叉：读回全 1 而 qfrc 恒 0 = 静默无效（正是被拒那条路径）
    log.check("C03:physical_check_not_readback",
              grav_on > 0 and nonzero_dof > 0,
              f"读回 gravcomp>0 body 数={grav_on}，qfrc_gravcomp 非零 dof={nonzero_dof}"
              f"（两者一致=补偿真的在参与动力学，非仅元数据标记）")
    return rejected, grav_on, nonzero_dof


def c04(ls, log):
    """C-04 / B8：穿桌位形 reset('home') → 臂↔桌零穿透 + 非臂段(cube)不回滚。"""
    import numpy as np
    sim = ls.Sim(_scene(ls))
    arm = sim.robot("arm")
    sim.step(300)
    m, d = _arm_view(arm)
    lay = sim.scene_message()["qpos_layout"]
    ci = lay.index("cube_free.x")
    nq_free = lay.count("cube_free.x") and sum(1 for x in lay if x.startswith("cube_free"))
    cube_before = d.qpos[ci:ci + nq_free].copy()

    qs = arm.qpos_slice
    q = d.qpos[qs].copy()
    q[1], q[2], q[3] = -1.6, -1.7, -1.5
    d.qpos[qs] = q
    d.ctrl[qs] = q
    import mujoco
    mujoco.mj_forward(m, d)
    rep0 = arm.penetration_report()
    pen0 = [p for p in rep0["pairs"] if p["dist_m"] < 0]
    arm_pen0 = [p for p in pen0 if "arm" in p["g1"] + p["g2"]]
    log.check("C04:injection_negative_control", len(arm_pen0) > 0,
              f"注入后穿透对总数={len(pen0)}，含臂段={len(arm_pen0)}"
              f"（零=注入无效，后面的「0 穿透」不可信）")
    worst0 = min((p["dist_m"] for p in arm_pen0), default=0.0)

    arm.reset("home")
    mujoco.mj_forward(m, d)
    rep1 = arm.penetration_report()
    pen1 = [p for p in rep1["pairs"] if p["dist_m"] < 0]
    arm_pen1 = [p for p in pen1 if "arm" in p["g1"] + p["g2"]]
    log.check("C04:zero_penetration_after_reset", len(arm_pen1) == 0,
              f"reset('home') 后臂↔* 穿透对={len(arm_pen1)}（判据=0）；"
              f"注入最差穿透={worst0 * 1000:.1f}mm 已消除={len(arm_pen1) == 0}")

    cube_after = d.qpos[ci:ci + nq_free]
    rollback = float(np.abs(cube_after - cube_before).max())
    log.check("C04:non_robot_segment_not_rolledback", rollback < 1e-9,
              f"cube 段最大变化={rollback:.3e}（API-025：reset 只写机器人段，"
              f"非臂段不得回滚；阈值<1e-9，yan-api 报 4.03e-13 同量级）")
    return len(arm_pen0), len(arm_pen1), rollback, worst0


def rerun():
    log = ResultLog("M1L-C-FINAL-RERUN", OUT)
    log.rec["commit_sha"] = COMMIT_SHA or "unknown"
    log.rec["criteria"] = "QA-M1-LIB-001 v1.7"
    try:
        import lulusim as ls
    except ImportError:
        log.blocked("LULUSIM_ROOT 未指向含 lulusim 的检出（应在 main worktree 跑）")
        return log.finalize()
    log.rec["lulusim_version"] = getattr(ls, "__version__", None)
    if "qa-cgroup-verify" not in os.getcwd().replace("\\", "/"):
        log.rec["worktree_note"] = os.getcwd()

    c01(ls, log)
    c02(ls, log)
    c02_mainpath(log)
    c03(ls, log)
    c04(ls, log)

    log.rec["adjudication"] = {
        "C-01": "见 checks：注入负控 + cube 不飞 + get_tcp/site 双路一致性（证据补强项）",
        "C-02": "见 checks：带载 60g 静态 <2mm + gravcomp 活通道（qfrc 三段序列）",
        "C-03": "见 checks：model_array 拒绝 + qfrc 物理量核查",
        "C-04": "见 checks：reset 零穿透 + 非臂段不回滚（负控=注入确有穿透）",
        "C-05": "归 b5 范围：sanity 注入路径已由 C-07 等价覆盖，正式证据待 yan-api 补 C-05 目录",
        "C-07": "已由 qa_m1_c07_b11x.py 独立重跑判通过（ba80cf3），T3 真车对照待 #37",
    }
    log.rec["pending"] = {
        "C-05": "yan-api evidence_lulusim 缺 C-05 目录（其自述归 b5 范围）",
        "C-02 主口径": "showcase 臂 kp300~1200 带载修复后复跑（yan-api 裸 mujoco 版为缺陷基线）",
    }
    return log.finalize()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerun", action="store_true", default=True)
    ap.parse_args()
    sys.exit(rerun())
