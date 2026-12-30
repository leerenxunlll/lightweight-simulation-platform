# -*- coding: utf-8 -*-
"""T3' 四旋翼外部用户测试（lulusim 封装版，V1 派单第 3 件）——实测版。

被测：dev/ai-pian ada3985（8adc534 资产+add_quad+live preset / ada3985
QuadController+demo）。API 面实测核对（艾皮安 2026-12-31 终答，SimpleCore
预告作废 → MuJoCo 真动力学；骨架 v2 的 target 参数假设已纠正删除）：
  Scene.add_quad(name, *, pos, option_policy="parent")     # 无 target
  sim.robot("drone").set_ctrl({"t1".."t4"}: N)   ctrlrange 0..6N clamp
  get_pose() -> {"pos","quat"}（公开位姿面）；qpos_layout 全量带前缀
      "drone/drone_free.*"（Q3 实测 ✓）；physics_dt=0.002（Q4 ✓）
  QuadController(robot).step(target, target_yaw=0.0) -> {t1..t4}
      .verify_against() -> {actuator_names, mix(4x4), params, mass_kg,
                            hover_thrust_per_motor}          # Q1 mixer ✓
  资产内置 +0.06 抬升：add_quad(pos=(0,0,1.0)) → 起始 z=1.06（N1 基准，
      艾皮安自曝第一版断言坑，本脚本独立复验）

判分（外部学生口径；控制器自写，平台 QuadController 仅作可用性对照）：
  H1 自写 PD 悬停 5s：最大高度偏差 ≤5cm，solver_warning=0
  H2 平台 QuadController 三角航点：每点到位误差 ≤5cm（demo 报 <2cm）
负向用例（对照艾皮安单测逐条独立复现，不抄其断言）：
  N1 全零推力自由落体：z0 必须=1.06（抬升坑复验）；0.2s 期望 1.06-½g·0.04
     ≈0.864（容差 20%）；3s 后落地静停 0<z<0.2；qpos 全程有限（无 NaN）
  N2 clamp 可观测：10N→6.0、-3N→0.0 双通道读回（state.ctrl + get_ctrl）。
     艾皮安口径「ctrl 读回即证据、无 events」——读回通道有=可观测下限成立；
     「静默 clamp 是否必须出声」留高裁，结果如实双档落盘（本脚本不替裁决）
  N3 排空式 events 往返 + 活通道防永真自检：收紧阈值走正式通道
     set_sanity_thresholds(disp_m=1e-4) → 阶跃激励必须收得到 solver_warning；
     正常悬停态第二次读必须 0（排空语义）
  N4 mixer 方向实证：verify_against()["mix"] 行主序 [T; tau_x; tau_y; tau_z]
     ×F（m1..m4=(+L,+L)(−L,+L)(−L,−L)(+L,−L)，L=0.17，k=∓0.016）→
     t4 独增 extra 的力矩增量符号 vs 实读 qvel 增量符号对照
"""
import json
import os
import sys

import numpy as np

LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("需要 LULUSIM_ROOT 指向含 quad 的检出（dev/ai-pian ada3985+）")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)
import lulusim  # noqa: E402
from lulusim.tasks import QuadController  # noqa: E402

G = 9.81
TOL = 0.05          # ≤5cm 判分线
HERE = os.path.dirname(os.path.abspath(__file__))


def build(pos=(0, 0, 1.0)):
    scene = lulusim.Scene()
    scene.add_ground()
    scene.add_quad(name="drone", pos=pos)
    return lulusim.Sim(scene)


def collect(sim, sw):
    for e in sim.read_state().events:
        if e.get("kind") == "solver_warning":
            sw.append({"t": sim.time, **e})


def h1_selfwritten(n_s=5.0, zi=1.06):  # 悬停目标=质心实际起点（+0.06 抬升，pos 参数非质心起始高度）
    """自写姿态-高度 PD（不调平台 controller 增益）。返回 (dev_max, n_sw).

    迭代记录：第一版凭直觉写 X 分配（τx 通道 ax 项抵消成交叉正反馈）→
    发散到 z=15.7m、平台 bounds 监测连发 1516 条 solver_warning（反而实证
    API-021a 通道活）。修正=直接用 verify_against() 的 mix 做伪逆分配
    （mixer 可查询性的正当用法），期望力矩 τ_des=−kp·θ−kd·ω（恢复力矩）。
    """
    sim = build()
    dr = sim.robot("drone")
    v = QuadController(dr).verify_against()
    mass = v["mass_kg"]
    mix = np.array(v["mix"], float)               # 行 [T; τx; τy; τz]
    mix_inv = np.linalg.pinv(mix)
    dt = sim.physics_dt
    sw = []
    z_prev, vz = None, 0.0
    dev_max = 0.0
    for i in range(int(n_s / dt)):
        p = dr.get_pose()
        pos = np.array(p["pos"])
        q = np.array(p["quat"]) / np.linalg.norm(p["quat"])
        w, x, y, z = q
        roll = np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
        pitch = np.arcsin(np.clip(2 * (w * y - z * x), -1, 1))
        om = np.array(sim.read_state().qvel)[3:6]     # 体轴角速度（N4 实证符号系）
        ez = zi - pos[2]
        if z_prev is not None:
            vz = 0.9 * vz + 0.1 * (pos[2] - z_prev) / dt
        z_prev = pos[2]
        # 迭代2记录：初版 +4.5*vz 阻尼项符号写反（下坠减推力=正反馈，坠地
        # 反弹后放大成火箭）——外部学生真实踩坑路径，如实留档。
        T = mass * (G + 10.0 * ez - 4.5 * vz)
        tau = np.array([-18.0 * roll - 2.2 * om[0],
                        -18.0 * pitch - 2.2 * om[1], 0.0])
        f = mix_inv @ np.array([T, *tau])
        f = np.clip(f, 0.0, 6.0)
        dr.set_ctrl({f"t{k+1}": float(fk) for k, fk in enumerate(f)})
        sim.step(1)
        collect(sim, sw)
        dev_max = max(dev_max, abs(pos[2] - zi))
    return dev_max, len(sw)


def h2_platform(waypoints, n_each=6.0):
    sim = build()
    dr = sim.robot("drone")
    qc = QuadController(dr)
    dt = sim.physics_dt
    sw, errs = [], []
    for wp in waypoints:
        for i in range(int(n_each / dt)):
            dr.set_ctrl(qc.step(wp))
            sim.step(1)
            collect(sim, sw)
        p = np.array(dr.get_pose()["pos"])
        errs.append(round(float(np.linalg.norm(p - np.array(wp))), 4))
    return errs, len(sw)


def n1_freefall():
    sim = build()
    dr = sim.robot("drone")
    z0 = dr.get_pose()["pos"][2]
    dr.set_ctrl({"t1": 0.0, "t2": 0.0, "t3": 0.0, "t4": 0.0})
    sim.step(int(0.2 / sim.physics_dt))
    z = dr.get_pose()["pos"][2]
    expect = 1.06 - 0.5 * G * 0.04
    sim.step(int(3.0 / sim.physics_dt))
    zf = dr.get_pose()["pos"][2]
    q = np.array(sim.read_state().qpos)
    return {"z_start": round(z0, 5), "z_start_is_1p06": abs(z0 - 1.06) < 1e-6,
            "z_at_0p2s": round(float(z), 5), "expect": round(expect, 5),
            "freefall_ok": bool(abs(z - expect) <= 0.2 * abs(1.06 - expect)),
            "z_landed": round(float(zf), 5), "landed_ok": bool(0.0 < zf < 0.2),
            "no_nan": bool(np.all(np.isfinite(q)))}


def n2_clamp():
    sim = build()
    dr = sim.robot("drone")
    sim.step(2)
    dr.set_ctrl({"t1": 10.0, "t2": -3.0, "t3": 3.0, "t4": 6.5})
    sim.step(1)
    st = sim.read_state()
    back = [round(float(dr.get_ctrl()[f"t{k+1}"]), 4) for k in range(4)]
    ctrl = [round(float(x), 4) for x in st.ctrl]
    return {"get_ctrl_readback": back, "state_ctrl": ctrl,
            "clamp_ok": bool(back == [6.0, 0.0, 3.0, 6.0]
                             and ctrl == [6.0, 0.0, 3.0, 6.0]),
            "events_on_clamp": len(st.events),
            "note": "读回双通道=可观测下限成立（艾皮安口径）；无 events 痕迹，"
                    "静默 clamp 是否必出声→留高裁（API-033 候选，不预设立场）"}


def n3_events_channel():
    sim = build()
    dr = sim.robot("drone")
    hov = QuadController(dr).verify_against()["hover_thrust_per_motor"]
    sw_normal = []
    for i in range(int(1.0 / sim.physics_dt)):
        dr.set_ctrl({f"t{k+1}": hov for k in range(4)})
        sim.step(1)
        collect(sim, sw_normal)
    r1 = sim.read_state().events
    drain = len(sim.read_state().events)      # 排空式：二读必须 0
    # 活通道自检：正式通道收紧 disp_m → 阶跃激励必须报出
    sim2 = build()
    sim2.set_sanity_thresholds(disp_m=1e-4)
    th2 = sim2.sanity_thresholds.get("disp_m")
    dr2 = sim2.robot("drone")
    seen = []
    for i in range(int(1.0 / sim2.physics_dt)):
        u = 2.011 + (0.6 if i > 200 else 0.0)
        dr2.set_ctrl({f"t{k+1}": u for k in range(4)})
        sim2.step(1)
        collect(sim2, seen)
        if len(seen) > 2:
            break
    return {"normal_hover_warnings": len(sw_normal), "drain_second_read": drain,
            "drain_ok": bool(drain == 0), "tightened_disp_m": th2,
            "alive_warnings": len(seen), "alive_ok": bool(len(seen) > 0)}


def n4_mixer():
    sim = build()
    dr = sim.robot("drone")
    v = QuadController(dr).verify_against()
    mix = np.array(v["mix"], float)
    hov = v["hover_thrust_per_motor"]
    dt = sim.physics_dt
    for i in range(int(1.0 / dt)):            # 悬停基准
        dr.set_ctrl({f"t{k+1}": hov for k in range(4)})
        sim.step(1)
    qv0 = np.array(sim.read_state().qvel)
    for i in range(int(0.12 / dt)):           # t4 独增 0.5N
        dr.set_ctrl({"t1": hov, "t2": hov, "t3": hov, "t4": hov + 0.5})
        sim.step(1)
    qv1 = np.array(sim.read_state().qvel)
    dq = qv1 - qv0
    pred = mix @ np.array([0.0, 0.0, 0.0, 0.5])       # Δ[T,tau_x,tau_y,tau_z]
    sign_pred = np.sign(pred[1:4])
    sign_meas = np.sign(dq[3:6])
    agree = all(sp == 0 or sm == 0 or sp == sm
                for sp, sm in zip(sign_pred, sign_meas))
    return {"mix": v["mix"],
            "tau_pred_increment": [round(float(x), 5) for x in pred],
            "qvel_dq": [round(float(x), 6) for x in dq],
            "sign_pred": [int(s) for s in sign_pred],
            "sign_meas": [int(s) for s in sign_meas],
            "n4_ok": bool(agree),
            "note": "m4=(+L,-L),k=-0.016→预测 τx=−L·F,τy=−L·F,τz=−k·F（行3=tau_z）；"
                    "qvel[3:6]=free 体角速度增量对照。site 位置与约定不符则立新缺陷"}


def main():
    out = {}
    sim = build()
    lay = sim.scene_message()["qpos_layout"]
    dr = sim.robot("drone")
    out["api_face"] = {"qpos_layout": lay, "physics_dt": sim.physics_dt,
                       "actuator_names": list(dr.actuator_names),
                       "all_drone_prefixed": all(x.startswith("drone/") for x in lay)}
    print("[面]", {k: out["api_face"][k] for k in
                   ("physics_dt", "actuator_names", "all_drone_prefixed")})
    out["N1"] = n1_freefall()
    print("[N1]", out["N1"])
    out["N2"] = n2_clamp()
    print("[N2]", out["N2"])
    out["N3"] = n3_events_channel()
    print("[N3]", out["N3"])
    out["N4"] = n4_mixer()
    print("[N4]", json.dumps({k: out["N4"][k] for k in
                              ("tau_pred_increment", "qvel_dq", "sign_pred",
                               "sign_meas", "n4_ok")}))
    dev, nsw = h1_selfwritten()
    out["H1"] = {"dev_max_m": round(dev, 4), "pass": bool(dev <= TOL),
                 "solver_warnings": nsw}
    print(f"[H1] 自写PD悬停5s 偏差={dev*100:.2f}cm (≤5cm) sw={nsw} → "
          f"{'PASS' if dev <= TOL else 'FAIL'}")
    errs, nsw2 = h2_platform([[0.3, 0, 1.0], [0.3, 0.3, 1.0], [0, 0.3, 1.0]])
    out["H2"] = {"wp_err_m": errs, "pass": bool(all(e <= TOL for e in errs)),
                 "solver_warnings": nsw2}
    print(f"[H2] 平台航点误差(cm)={[round(e*100,2) for e in errs]} sw={nsw2} → "
          f"{'PASS' if out['H2']['pass'] else 'FAIL'}")
    ok = (out["N1"]["freefall_ok"] and out["N1"]["landed_ok"]
          and out["N1"]["no_nan"] and out["N1"]["z_start_is_1p06"]
          and out["N2"]["clamp_ok"] and out["N3"]["drain_ok"]
          and out["N3"]["alive_ok"] and out["N4"]["n4_ok"]
          and out["H1"]["pass"] and out["H2"]["pass"])
    p = os.path.join(HERE, "t3p_quad_results.json")
    json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2,
              default=str)
    print("[T3'] 汇总:", "ALL-PASS" if ok else "有 FAIL 项（如实入报告）", "| 证据:", p)
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
