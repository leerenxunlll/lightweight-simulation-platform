# -*- coding: utf-8 -*-
"""b3（B7 重力稳态偏差 P1）库侧判据：ARCH-GRAV-001 + 契约 §2c。

  - 正路：臂链默认 gravcomp=1（MjSpec 声明路径）→ 静置 2s 漂移 < 2mm（双值并排）
  - 重载对照（xArm7 13.7kg，ARCH-GRAV-001 的 10.1mm→0.00mm 工况）：
    on 0.00mm vs off 11.84mm —— 证明 <2mm 不是「臂本来就不动」的假阳性
  - set_gravcomp(False/True)：走 spec+recompile+按名状态迁移，物理量
    qfrc_gravcomp 随之归零/恢复
  - 负向（ARCH-GRAV-001，契约 §2c）：编译后直改 m.body_gravcomp 数组路径
    → 平台拒绝（CapabilityError）；对照实测：该路径读回=1 但 qfrc_gravcomp=0
  - 迁移不丢状态：recompile 前后 qpos/ctrl/time 一致（与 b6/B14 共用同一路径）
  - 位置刷新（实测坑）：step 后 get_tcp 与重算 FK 一致（不滞后 1 帧）
"""
import numpy as np
import pytest

import lulusim


def _scene(asset="so101", with_cube=False, ts=None, integrator=None,
           impratio=None, cone=None):
    defaults = {
        "so101": (0.005, "implicitfast", 10, "elliptic"),
        "xarm7": (0.002, "implicitfast", 1, "pyramidal"),
    }[asset]
    ts = ts if ts is not None else defaults[0]
    integrator = integrator if integrator is not None else defaults[1]
    impratio = impratio if impratio is not None else defaults[2]
    cone = cone if cone is not None else defaults[3]
    s = lulusim.Scene(options=lulusim.SolverOptions(
        timestep=ts, integrator=integrator, impratio=impratio, cone=cone))
    s.add_ground()
    s.add_table("desk", top_height=0.2)
    s.place_robot(asset, "arm", pose=(-0.15, 0.15, 0.2))
    if with_cube:
        s.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")
    return s


def _qfrc_max(sim):
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    mujoco.mj_fwdPosition(m, d)
    return float(np.max(np.abs(d.qfrc_gravcomp)))


def _drift_mm(sim, robot, seconds=2.0):
    """reset("home") + 保持 key_ctrl 静置 seconds 秒 → 末端 tcp 位移（mm）。"""
    import mujoco
    r = sim.robot(robot)
    r.reset("home")
    m, d = sim._handle.impl.model, sim._handle.impl.data
    mujoco.mj_forward(m, d)
    p0 = r.get_tcp().copy()
    for _ in range(int(seconds / m.opt.timestep)):
        sim.step(1)
    return float(np.linalg.norm(r.get_tcp() - p0)) * 1000


def test_b7_gravcomp_default_on_drift_under_2mm():
    """B7 判据（§2c）：无穿透位形静态保持 2s，末端位移 < 2mm（双值并排）。"""
    sim = lulusim.Sim(_scene("so101"))
    r = sim.robot("arm")
    r.reset("home")
    m, d = sim._handle.impl.model, sim._handle.impl.data
    arm_pairs = [p for p in r.contact_pairs() if p["penetration"]]
    assert not arm_pairs, f"工况前提：home 位形不得有穿透（实测 {arm_pairs[:2]}）"
    drift = _drift_mm(sim, "arm")
    print(f"[B7] so101 gravcomp=1 静置 2s 末端漂移 = {drift:.3f}mm | 阈值 <2mm")
    assert drift < 2.0, f"B7 FAIL：漂移 {drift:.2f}mm ≥ 2mm"


def test_b7_heavy_load_xarm7_loss_without_gravcomp():
    """B7 重载工况对照（ARCH-GRAV-001：xArm7 10.1mm → 0.00mm）：双值并排。

    关 gravcomp 时漂移必须 >2mm（否则判据无意义，属假阳性）；开时必须 <2mm。
    """
    sim_on = lulusim.Sim(_scene("xarm7"))
    drift_on = _drift_mm(sim_on, "arm")
    qfrc_on = _qfrc_max(sim_on)

    sim_off = lulusim.Sim(_scene("xarm7"))
    sim_off.robot("arm").reset("home")
    sim_off.robot("arm").set_gravcomp(False)
    drift_off = _drift_mm(sim_off, "arm")
    qfrc_off = _qfrc_max(sim_off)

    print(f"[B7] xarm7 gravcomp=1: 漂移 {drift_on:.2f}mm qfrc={qfrc_on:.3f}")
    print(f"[B7] xarm7 gravcomp=0: 漂移 {drift_off:.2f}mm qfrc={qfrc_off:.3f}")
    assert drift_on < 2.0, f"B7 FAIL：xarm7 开 gravcomp 后漂移 {drift_on:.2f}mm"
    assert drift_off > 2.0, (
        f"对照失效：xarm7 关 gravcomp 漂移仅 {drift_off:.2f}mm（应 >2mm，工况前提需复核）")
    assert qfrc_on > 0.01 and qfrc_off == 0.0


def test_b7_set_gravcomp_recompile_effective_physics():
    """B7：set_gravcomp 走 spec+recompile → 物理量 qfrc_gravcomp 随之变化。"""
    sim = lulusim.Sim(_scene("so101"))
    r = sim.robot("arm")
    assert _qfrc_max(sim) > 0.01                    # 默认开（臂链 gravcomp=1）
    out = r.set_gravcomp(False)
    assert out["applied"] is True and out["path"] == "spec_recompile"
    assert all(v == 0.0 for v in r.get_gravcomp().values())
    assert _qfrc_max(sim) == 0.0
    out2 = r.set_gravcomp(True)
    assert out2["applied"] is True
    assert all(v == 1.0 for v in r.get_gravcomp().values())
    assert _qfrc_max(sim) > 0.01


def test_b7_negative_model_array_path_rejected():
    """B7 负向（§2c / ARCH-GRAV-001）：编译后直改 m.body_gravcomp 数组路径被拒。"""
    sim = lulusim.Sim(_scene("so101"))
    r = sim.robot("arm")
    with pytest.raises(lulusim.CapabilityError) as ei:
        r.set_gravcomp(False, path="model_array")
    msg = str(ei.value)
    assert "ARCH-GRAV-001" in msg or "qfrc_gravcomp" in msg
    # 拒绝后模型未被改（不静默半生效）
    assert _qfrc_max(sim) > 0.01


def test_b7_negative_direct_array_write_is_silently_ineffective():
    """B7 负向对照（证明原坑真实存在）：编译期 gravcomp=0 → 之后直改
    model.body_gravcomp 数组=1 → **读回 1 但 qfrc_gravcomp 恒 0**（ARCH-GRAV-001
    路径②）。这就是必须封装走 spec+recompile 的原因。

    注（本轮实测补充，G7 候选）：该坑是单向的——编译期已非零（=1）时后续改数组
    为 0/0.5 会按比例生效（qfrc 随之为 0/0.5×）。因而不对称，平台口径仍统一
    走 spec，不得依赖数组可改性。
    """
    import mujoco
    from lulusim.assets import assets_dir

    path = str(assets_dir() / "so101_platform.xml")
    spec = mujoco.MjSpec.from_file(path)          # 资产 XML 无 gravcomp 声明
    m = spec.compile()
    assert float(np.max(m.body_gravcomp)) == 0.0
    m.body_gravcomp[:] = 1.0                      # 用户绕过平台直改数组
    assert float(np.max(m.body_gravcomp)) == 1.0   # 读回「成功」
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    qfrc = float(np.max(np.abs(d.qfrc_gravcomp)))
    print(f"[B7] 直改数组：body_gravcomp 读回={float(np.max(m.body_gravcomp))} | "
          f"qfrc_gravcomp={qfrc}")
    assert qfrc == 0.0, "对照失效：编译期=0 后改数组若已生效，说明引擎行为变了需复核"


def test_b7_set_gravcomp_migrates_state_by_name():
    """B7/B14 共用迁移路径：recompile 前后 qpos/ctrl/time 按名一致（零丢失）。"""
    sim = lulusim.Sim(_scene("so101", with_cube=True))
    r = sim.robot("arm")
    r.set_ctrl({"shoulder_pan": 0.5})
    sim.step(60)
    d = sim._handle.impl.data
    qpos_before, ctrl_before, t_before = d.qpos.copy(), d.ctrl.copy(), sim.time
    rep = r.set_gravcomp(False)["migration"]
    d2 = sim._handle.impl.data
    assert np.allclose(d2.qpos, qpos_before, atol=0)
    assert np.allclose(d2.ctrl, ctrl_before, atol=0)
    assert d2.time == t_before
    assert rep["dropped_joints"] == [] and rep["dim_mismatch"] == []
    assert len(rep["qpos_migrated"]) >= 7        # so101 6 关节 + cube free
    assert len(rep["ctrl_migrated"]) >= 6
    # 继续步进正常（迁移后仿真可续跑）
    sim.step(20)
    assert sim.time > t_before


def test_b7_set_gravcomp_unknown_body_lists_available():
    sim = lulusim.Sim(_scene("so101"))
    r = sim.robot("arm")
    with pytest.raises(lulusim.NameNotFoundError) as ei:
        r.set_gravcomp(True, bodies=["ghost"])
    assert "upper_arm" in str(ei.value)


def test_position_export_fresh_after_step():
    """实测坑（b3 修）：mj_step = 在 t 求值 + 积分到 t+dt → 步后 d.xpos/site_xpos
    仍反映 t 时刻（滞后 1 帧，实测 so101 肩 0.5rad 下 get_tcp 偏 1.4mm）。
    平台 step 末尾补 mj_fwdPosition 刷新位置导出：get_tcp() 必须与「对当前
    qpos 重算正运动学」一致；且确定性不破（两次录制 state 流逐比特相等）。
    """
    import json

    import mujoco
    from lulusim.record import parse_simrec

    sim = lulusim.Sim(_scene("so101"))
    r = sim.robot("arm")
    r.set_ctrl({"shoulder_pan": 0.5})
    sim.step(50)
    tcp_now = r.get_tcp().copy()
    m, d = sim._handle.impl.model, sim._handle.impl.data
    mujoco.mj_fwdPosition(m, d)
    tcp_ref = r.get_tcp().copy()
    delta_mm = float(np.linalg.norm(tcp_now - tcp_ref)) * 1000
    print(f"[位置刷新] step 后 get_tcp 与重算 FK 差 = {delta_mm:.4f}mm")
    assert delta_mm < 1e-3, "step 后位置导出滞后（mj_step 双半台阶：须补 fwdPosition）"

    def run(tag):
        sim2 = lulusim.Sim(_scene("so101"))
        sim2.command("arm", "ctrl", shoulder_pan=0.4)
        p = sim2.run(0.4, record=f".tmp/_det_{tag}.simrec")
        return [json.dumps(msg, sort_keys=True) for msg in list(parse_simrec(p))[1:]]
    assert run("a") == run("b")
