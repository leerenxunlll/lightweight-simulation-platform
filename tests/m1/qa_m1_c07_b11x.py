# -*- coding: utf-8 -*-
"""C-07 复测（B11 扩展 = API-021a，P1 硬门禁，QA-M1-LIB-001 v1.6）。

判据原文（契约 §2c / 判据 C-07，三方会签已齐 8a58653）：
  复跑 t3 FAIL 模式代码路径 **或** 等价注入使任一 body 位置越场景界/高度超界
  （阈值可配置可查询）——两种注入任选其一即须触发；
  → 必须收到 solver_warning（收不到=FAIL）；
  → warning 可程序化读取（events 通道）；
  → 触发时双值并排（payload 含 threshold——艾皮安会签承诺 b5 已落）；
  → 对照=正常全流程 solver_warning 计数=0（防机动段误判）。

b5 最终契约面（我从 commit 态 0e6806b 实读，非文档抄写）：
  - `sim.sanity_thresholds -> dict`：{enabled,disp_m,speed_mps,bounds(已解析6元),
    bounds_explicit,bounds_margin_m,headroom_m}
  - `sim.set_sanity_thresholds(**changes) -> dict`：可改键 enabled/disp_m/
    speed_mps/bounds/bounds_margin_m/headroom_m；未知键 NameNotFoundError 带可用键
  - 事件通道 = `sim.read_state().events`（**排空式**，取后清空——已核
    backend.py:452 `ev, sess.events = sess.events, []`；须逐段收集）
  - 事件结构 `{seq, sim_time, kind:"solver_warning", payload}`；payload 键
    body/disp_m/speed_mps/position_m/threshold{disp_m,speed_mps,bounds}/
    violations[{kind,axis,measured,threshold,excess}]/hint
  - bounds 自动推导 = 场景实体 AABB 并集，x/y/zmin 外扩 margin(1.0m)、
    zmax 外扩 headroom(3.0m)；日志 logger="lulusim.sanity"

分工：yan-api 出证据到 evidence/C-07/；本脚本 = 严过关独立重跑裁决（运动员裁判
分离，执行人不可自判）。
纪律：验证打到最终载体（读 events 里的真实 payload 字段），不认 stdout/退出码；
不预设 PASS，全部结论来自本次真实运行。

用法：
  # 在被测 commit 的 worktree 上跑（不碰研发工作区未提交改动）
  LULUSIM_ROOT=C:/Users/XUN/WorkBuddy/qa-c07-verify \
    python tests/m1/qa_m1_c07_b11x.py --rerun
"""
import argparse
import importlib
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# 被测代码根必须先入 sys.path——否则 qa_m1_common 的契约探测找不到 lulusim
_ROOT = os.environ.get("LULUSIM_ROOT", "")
if _ROOT and _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from qa_m1_common import ResultLog, require  # noqa: E402

OUT = os.path.join(HERE, "m1_run")
DEPS = ("package", "events", "sim_run")
LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT", "")
# 被测代码态（由 worktree HEAD 决定，落进结果供审计对 commit）
COMMIT_SHA = os.environ.get("LULUSIM_SHA", "")


def _load_lulusim():
    if LULUSIM_ROOT and LULUSIM_ROOT not in sys.path:
        sys.path.insert(0, LULUSIM_ROOT)
    return importlib.import_module("lulusim")


def _free_dof(sim, joint_name="cube_free"):
    """取自由体 qpos/qvel 地址（注入面，走引擎真实索引，不猜偏移）。"""
    import mujoco
    m = sim._handle.impl.model
    d = sim._handle.impl.data
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, joint_name)
    if j < 0:                       # 命名约定兜底：场景里唯一 freejoint
        cands = [k for k in range(m.njnt)
                 if m.jnt_type[k] == mujoco.mjtJoint.mjJNT_FREE]
        assert len(cands) == 1, f"freejoint 定位失败（候选 {cands}）"
        j = cands[0]
    return int(m.jnt_qposadr[j]), int(m.jnt_dofadr[j])


def _arm_scene(ls, **sanity_kw):
    """客户视角典型竞赛场景（桌面+臂+自由物块）；与判据工况同源。"""
    kw = {}
    if sanity_kw:
        kw["sanity"] = ls.SanityThresholds(**sanity_kw)
    s = ls.Scene(options=ls.SolverOptions(timestep=0.005, integrator="implicitfast",
                                          impratio=10, cone="elliptic"), **kw)
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))
    s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return s


def _warns(events):
    return [e for e in events if e.get("kind") == "solver_warning"]


def _collect(sim, n, seg=1):
    """排空式事件通道须逐段收集（整段 step 只在末尾读会丢中间事件——实测坑）。"""
    ev = []
    for _ in range(max(1, n // seg)):
        sim.step(seg)
        ev += list(sim.read_state().events)
    return ev


def _check_payload_dual(log, p, zmax):
    """双值可程序化读取：payload 三字段逐字核对（不靠日志字符串）。"""
    for k in ("threshold", "violations", "position_m"):
        log.check(f"payload:{k}", k in p, f"payload 键集={sorted(p)}")
    th = p.get("threshold") or {}
    log.check("payload:threshold.bounds",
              isinstance(th.get("bounds"), list) and len(th["bounds"]) == 6,
              th.get("bounds"))
    vb = [v for v in p.get("violations", []) if v.get("kind") == "bounds"]
    log.check("violations:bounds_axis_z", bool(vb) and vb[0].get("axis") == "z",
              vb[:1])
    if vb:
        v0 = vb[0]
        ok = ("measured" in v0 and "threshold" in v0 and "excess" in v0
              and v0["measured"] > v0["threshold"]
              and abs(v0["threshold"] - zmax) < 1e-9
              and abs(v0["excess"] - (v0["measured"] - zmax)) < 1e-9
              and abs(v0["measured"] - p["position_m"][2]) < 1e-6)
        log.check("violations:dual_values", ok, v0)


def rerun():
    """严过关独立重跑裁决（b5 @ 0e6806b 交付后落地，非骨架）。"""
    log = ResultLog("M1L-C-07-RERUN", OUT)
    log.rec["commit_sha"] = COMMIT_SHA or "unknown"   # 被测代码态（EVIDENCE-001 必备）
    log.rec["target_commit"] = COMMIT_SHA or "unknown"
    if LULUSIM_ROOT:
        log.rec["lulusim_root"] = LULUSIM_ROOT
    if not require(log, *DEPS):
        return log.finalize()

    ls = _load_lulusim()
    log.rec["lulusim_version"] = getattr(ls, "__version__", None)

    # ---- 契约面存在性（三方会签承诺项，缺一项即退回）----
    sim0 = ls.Sim(_arm_scene(ls))
    for fn in ("sanity_thresholds", "set_sanity_thresholds"):
        log.check(f"contract_api:{fn}", hasattr(sim0, fn), str(getattr(sim0, fn, None))[:120])
    log.check("contract_api:SanityThresholds_exported",
              hasattr(ls, "SanityThresholds"), "L5 门面导出面（B1/API-006）")

    # ---- 阈值可查询 + bounds 自动推导口径 ----
    th = sim0.sanity_thresholds
    b = th.get("bounds")
    log.check("query:bounds_resolved_6", isinstance(b, list) and len(b) == 6, b)
    log.check("query:bounds_explicit_false", th.get("bounds_explicit") is False, th)
    log.check("query:defaults",
              th.get("disp_m") == 1.0 and th.get("speed_mps") == 50.0
              and th.get("headroom_m") == 3.0 and th.get("bounds_margin_m") == 1.0, th)
    zmax = b[5] if b else None

    # ============ 断言 1：注入越界必触发（等价注入，判据「二选一」的 P2 路）============
    sim = ls.Sim(_arm_scene(ls))
    zmax = sim.sanity_thresholds["bounds"][5]
    qa, _da = _free_dof(sim)
    sim._handle.impl.data.qpos[qa + 2] = zmax + 5.0     # 类 T3 z 飞升（实测 38m）
    sim.step(1)
    w = _warns(sim.read_state().events)
    log.check("A1:injection_triggers_solver_warning", bool(w),
              f"注入 z={zmax + 5.0:.3f}（界外 5.0m）→ 事件数={len(w)}")
    if w:
        _check_payload_dual(log, w[0]["payload"], zmax)
    else:
        log.check("A1:threshold_field_readable", False, "无事件，payload 无从核对")

    # ============ 断言 2：阈值可配置（改阈值后判定真翻转=「可配」不是只「可查」）============
    sim2 = ls.Sim(_arm_scene(ls))
    qa2, _ = _free_dof(sim2)
    zmax2 = sim2.sanity_thresholds["bounds"][5]
    sim2._handle.impl.data.qpos[qa2 + 2] = zmax2 + 5.0
    sim2.step(1)
    before = len(_warns(sim2.read_state().events))
    new = sim2.set_sanity_thresholds(bounds=(-20, 20, -20, 20, -2, 60))
    sim2._handle.impl.data.qpos[qa2 + 2] = zmax2 + 5.0
    sim2.step(1)
    after = len(_warns(sim2.read_state().events))
    log.check("A2:config_flips_verdict", before >= 1 and after == 0,
              f"改前告警={before}，放宽 bounds 后告警={after}（应 0）")
    back = sim2.set_sanity_thresholds(bounds=None)
    sim2._handle.impl.data.qpos[qa2 + 2] = zmax2 + 5.0
    sim2.step(1)
    again = len(_warns(sim2.read_state().events))
    log.check("A2:restore_auto_bounds_rewarns", again >= 1,
              f"恢复自动推导 zmax={back['bounds'][5]} → 告警={again}")
    try:
        sim2.set_sanity_thresholds(no_such_key=1)
        log.check("A2:unknown_key_raises", False, "未知键未报错（静默吞=FAIL）")
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        need = ("enabled", "disp_m", "speed_mps", "bounds", "bounds_margin_m", "headroom_m")
        log.check("A2:unknown_key_lists_allowed",
                  all(k in msg for k in need), f"{type(e).__name__}: {msg[:200]}")

    # ============ 断言 3：双后端共用同一判定（SimpleCore 不写第二套）============
    sc_ok, sc_detail = False, ""
    try:
        s3 = ls.Scene()
        s3.add_ground()
        s3.add_object("blk", pos=(0.0, 0.0, 0.02), mass=0.06, on="ground")
        sim3 = ls.Sim(s3, engine="simplecore")
        th3 = sim3.sanity_thresholds
        names = list(sim3._handle.impl.bodies)
        body = sim3._handle.impl.bodies[names[0]]
        body.z = th3["bounds"][5] + 1.0
        sim3.step(1)
        w3 = _warns(sim3.read_state().events)
        sc_ok = bool(w3) and "threshold" in w3[0]["payload"]
        sc_detail = f"engine={sim3.engine_name} bodies={names} 告警={len(w3)}"
    except Exception as e:  # noqa: BLE001
        sc_detail = f"{type(e).__name__}: {e}"
    log.check("A3:simplecore_same_detection", sc_ok, sc_detail)

    # ============ 断言 4：日志双值并排（客户可读到「实测 vs 阈值」）============
    recs = []
    h = logging.Handler()
    h.emit = lambda r: recs.append(r.getMessage())
    lg = logging.getLogger("lulusim.sanity")
    lg.addHandler(h)
    old_lv, old_prop = lg.level, lg.propagate
    lg.setLevel(logging.WARNING)
    sim4 = ls.Sim(_arm_scene(ls))
    qa4, _ = _free_dof(sim4)
    zmax4 = sim4.sanity_thresholds["bounds"][5]
    sim4._handle.impl.data.qpos[qa4 + 2] = zmax4 + 3.0
    sim4.step(1)
    lg.removeHandler(h)
    lg.setLevel(old_lv)
    lg.propagate = old_prop
    line = next((m for m in recs if "solver_warning" in m), "")
    log.check("A4:log_has_both_values",
              bool(line) and "实测" in line and "阈值" in line
              and f"{zmax4 + 3.0:.4g}" in line and f"{zmax4:.4g}" in line,
              line[:260])

    # ============ 断言 5（对照）：正常工况 0 误报 ============
    # 判据原文对照物 = T3 PASS 全流程；quad preset 未交付（等 #37），此处用
    # ①T3 真机留档轨迹在场景界内推演 ②两类正常工况实跑 作等效对照，并标待补。
    sim5 = ls.Sim(_arm_scene(ls))
    sim5.step(400)
    n5 = len(_warns(sim5.read_state().events))
    log.check("A5:control_normal_400steps_zero", n5 == 0, f"臂场景 400 步告警数={n5}")
    # 防永真自检：同工况把 disp_m 收到 1e-4（每步必然越阈）→ 必须大量报警，
    # 否则「0 告警」可能只是监测通道根本没在跑。
    sim5b = ls.Sim(_arm_scene(ls, disp_m=0.0001))
    ev5b = _collect(sim5b, 400, seg=50)
    n5b = len(_warns(ev5b))
    log.check("A5:zero_control_has_teeth", n5b >= 1,
              f"同场景 disp_m=1e-4 → 400 步告警数={n5b}（>0 证明监测在跑、0 是测出来的）")

    s6 = ls.Scene(options=ls.SolverOptions(timestep=0.005))
    s6.add_ground()
    s6.add_object("cube", pos=(-1.5, 0.0, 0.02), mass=0.06, on="ground")
    sim6 = ls.Sim(s6)
    _qa6, da6 = _free_dof(sim6)
    sim6._handle.impl.data.qvel[da6:da6 + 2] = [2.0, 0.0]
    ev6 = _collect(sim6, 60)
    n6 = len(_warns(ev6))
    log.check("A5:control_freebody_2mps_zero", n6 == 0, f"场内 2m/s 机动 60 步告警数={n6}")

    # T3 真机轨迹对照（离线留档数据，非本次仿真；仅作界内推演证据）
    t3csv = os.environ.get("T3_CSV",
                           "C:/Users/XUN/WorkBuddy/lulu-wt-qaapi/user-tests/out/t3_trajectory.csv")
    t3_note = "t3 轨迹留档未找到"
    if os.path.isfile(t3csv):
        import csv as _csv
        rows = list(_csv.reader(open(t3csv, newline="", encoding="utf-8")))
        zc = [float(r[4]) for r in rows[1:] if len(r) > 4]
        sim7 = ls.Sim(_arm_scene(ls))
        bb = sim7.sanity_thresholds["bounds"]
        t3_note = (f"rows={len(rows) - 1} z∈[{min(zc):.3f},{max(zc):.3f}] "
                   f"场景界 zmax={bb[5]:.3f} → 界内={max(zc) < bb[5]}")
        log.check("A5:t3_trace_within_bounds", max(zc) < bb[5], t3_note)
        # 对照断言的区分度自检（防永真）：同一比较逻辑必须能把越界轨迹判出去
        log.check("A5:control_check_has_teeth",
                  (max(zc) + 5.0) > bb[5],
                  f"人为抬升 zmax 注入 +5.0m → {max(zc) + 5.0:.3f} > {bb[5]:.3f} 被检出=真")

    # ============ 断言 6（客户视角加测）：绝不静默的三条载体是否都真能取到 ============
    # 判据「绝不静默，用户自行处理」→ 客户无论从 内存通道 / 日志 / 录制文件 哪条路
    # 都得能拿到告警。record 路径下 snapshot() 内部会排空事件，须核实事件是否入档。
    try:
        simr = ls.Sim(_arm_scene(ls))
        qar, _ = _free_dof(simr)
        simr._handle.impl.data.qpos[qar + 2] = simr.sanity_thresholds["bounds"][5] + 5.0
        mem_ev = []
        for _ in range(4):
            simr.step(1)
            mem_ev += list(simr.read_state().events)
        log.check("A6:inmemory_channel_repeatable", len(mem_ev) >= 1,
                  f"逐次 step+read 累计告警={len(mem_ev)}（排空式通道须每次都能取到）")
        simr2 = ls.Sim(_arm_scene(ls))
        qa2r, _ = _free_dof(simr2)
        simr2._handle.impl.data.qpos[qa2r + 2] = simr2.sanity_thresholds["bounds"][5] + 5.0
        recp = os.path.join(OUT, "c07_events_probe.simrec")
        simr2.run(0.5, record=recp)
        post = len(_warns(simr2.read_state().events))
        rec_ev = []
        for r in ls.parse_simrec(recp):
            if r.get("type") == "state":
                rec_ev += _warns(r.get("events") or [])
        # 内存通道在 record 路径被 snapshot 排空（事件已入档）→ 只要文件里有，
        # 「绝不静默」成立；此处断言事件确实落进最终载体。
        log.check("A6:events_persisted_in_simrec", len(rec_ev) >= 1,
                  f"run(record=) 后 simrec 内告警={len(rec_ev)} 条，"
                  f"read_state 事后计数={post}（0=已被入档排空，非丢失）")
        if rec_ev:
            p0 = rec_ev[0]["payload"]
            log.check("A6:simrec_payload_has_threshold",
                      "threshold" in p0 and "violations" in p0, sorted(p0))
    except Exception as e:  # noqa: BLE001
        log.check("A6:inmemory_channel_repeatable", False, f"{type(e).__name__}: {e}")
    for f in ("c07_events_probe.simrec",):
        fp = os.path.join(OUT, f)
        if os.path.isfile(fp):
            os.remove(fp)

    # ============ 证据落盘（QA-M1-C-EVIDENCE-001 同格式，测试部自证合规）============
    evsim = ls.Sim(_arm_scene(ls))
    qae, _ = _free_dof(evsim)
    zmaxe = evsim.sanity_thresholds["bounds"][5]
    evsim._handle.impl.data.qpos[qae + 2] = zmaxe + 5.0
    evsim.step(1)
    inj_events = list(evsim.read_state().events)
    evdir = os.environ.get("QA_EVIDENCE_DIR", "")
    if evdir:
        os.makedirs(evdir, exist_ok=True)
        with open(os.path.join(evdir, "solver_warning_events.jsonl"), "w",
                  encoding="utf-8") as f:
            for e in inj_events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")

    log.rec["pending"] = {
        "T3真机全流程0误报对照": "quad preset 未交付（任务 #37 待艾皮安），"
        "交付后当天补跑 t3_quadrotor_patrol.py 计 solver_warning=0",
        "FAIL模式裸伪逆注入(P1路)": "判据「二选一」已由等价注入(P2路)满足，不重复要求",
    }
    with open(os.path.join(OUT, "c07_t3_trace_probe.json"), "w", encoding="utf-8") as f:
        json.dump({"note": t3_note}, f, ensure_ascii=False, indent=2)
    return log.finalize()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerun", action="store_true", default=True)
    ap.parse_args()
    sys.exit(rerun())
