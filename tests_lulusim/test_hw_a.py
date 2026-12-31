# -*- coding: utf-8 -*-
"""HW-a 拟真开关（filter_tau_s 单通道）验收单测。

判据锚点（苏算子 v0.8 参数面 + 高见远评审三必改 (a)(b)(c)）：
  - G0：OFF 态（不传参/传 None）构建路径与 V1 逐位同（X6 代码短路）；
  - τ=0 ≠ OFF：MuJoCo 侧不建链（(a) 除零防线，对照 car.py:66 `tau>0` 门控），
    查询面回显 0.0（R3 显式理想电机档≠关闭档）；
  - C7：set_hw_errors(filter_tau_s=None) 清除必通，对偶=重开同值收敛
    （hash 三角：连续 ON / OFF→ON→OFF→ON 同 τ 同快照——act 迁移正确性）；
  - §8.2 生效分层：ON→ON 纯改值=热写 dynprm，不 recompile 不重置 act；
  - 校验面 V1/V2/R1/R2 各 raise，负向断言全部配阳性对照（纪律第四条）。
"""
import hashlib
import json

import numpy as np
import pytest

import lulusim
from lulusim.core.types import NameNotFoundError
from lulusim.live import preset_scene
from lulusim.noise import hwchain as hwc
from lulusim.noise.hwchain import HwErrorConfigError


def _sha(sim, n=30, ctrl=None) -> str:
    """跑 n 步后的确定性快照 hash（无墙钟字段口径）。

    ctrl 非空时先写指令再跑——quad 静止 ctrl=0 时一阶滤波 a'=a+0*(u-a)
    恒 0，与直通逐位同是**物理正确**不是注入失效；带载段才见滞后差异。
    """
    if ctrl is not None:
        _sess(sim).data.ctrl[:] = ctrl
    sim.step(n)
    return hashlib.sha256(json.dumps(sim.snapshot(), sort_keys=True)
                          .encode()).hexdigest()[:8]


def _sess(sim):
    return sim._handle.impl


def _digest(sim, n=30, ctrl=None) -> str:
    """带载跑 n 步后对**纯状态字段**（qpos/qvel/ctrl/events）取 hash。

    排除 seq/sim_time（recompile 路径时间轴连续推进，与「构建态 vs
    切换态轨迹恒等」命题无关）。
    """
    if ctrl is not None:
        _sess(sim).data.ctrl[:] = ctrl
    sim.step(n)
    s = sim.snapshot()
    core = {k: s[k] for k in ("qpos", "qvel", "ctrl")}
    return hashlib.sha256(
        json.dumps(core, sort_keys=True).encode()).hexdigest()[:8]


# ---------------------------------------------------------------- G0 OFF 逐位
def test_g0_off_bitwise_identical_mujoco():
    """X6 短路：不传参 vs 显式 None vs 空 dict 三构建态逐步逐位同。"""
    a = lulusim.Sim(preset_scene("quad"))
    b = lulusim.Sim(preset_scene("quad"), hw_errors=None)
    c = lulusim.Sim(preset_scene("quad"), hw_errors={})
    ha, hb, hc = _sha(a), _sha(b), _sha(c)
    assert ha == hb == hc                       # 阳性：三态恒等
    # 负向对照（带载段）：悬停推力起步，ON 态 filter 滞后必与 OFF 不同
    # （防「注入段其实是死代码」假绿）
    d = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})
    assert _sha(d, ctrl=2.011) != _sha(lulusim.Sim(preset_scene("quad")),
                                       ctrl=2.011)
    # OFF 态零动态链、查询回显 None
    assert _sess(a).model.na == 0
    assert a.hw_errors == {"filter_tau_s": None,
                           "filter_tau_s_by_actuator": {},
                           "filter_tau_s_track": None}


def test_g0_off_bitwise_identical_track():
    """track 面：OFF 态不碰 CarParams.tau（内建 0.08 原样），逐位同。"""
    a = lulusim.Sim(preset_scene("track"), engine="simplecore")
    b = lulusim.Sim(preset_scene("track"), engine="simplecore", hw_errors=None)
    assert _sha(a) == _sha(b)
    assert a.hw_errors["filter_tau_s_track"] == pytest.approx(0.08)
    # 负向对照：ON 覆盖后查询终值必须变（τ 上限 0.2，V1）
    c = lulusim.Sim(preset_scene("track"), engine="simplecore",
                    hw_errors={"filter_tau_s": 0.15})
    assert c.hw_errors["filter_tau_s_track"] == pytest.approx(0.15)


def test_track_override_applied():
    """track ON 态覆盖生效实证：起步加速段 τ 大→速度滞后，qpos 轨迹不同。"""
    def run(tau):
        s = lulusim.Sim(preset_scene("track"), engine="simplecore",
                        hw_errors=None if tau is None else {"filter_tau_s": tau})
        s.command("car", "wheels", wl=5.0, wr=5.0)     # 阶跃起步（τ 差异段）
        s.step(20)
        return np.array(s.snapshot()["qpos"]), s
    q_off, s_off = run(None)
    q_on, s_on = run(0.15)
    # 覆盖终值断言（查询面=实际对象 p.tau，防账实两张皮）
    assert all(abs(t - 0.15) < 1e-12
               for t in s_on.hw_errors["track_tau_by_car"].values())
    assert s_off.hw_errors["track_tau_by_car"]         # 阳性：有 car 回显
    # 起步段（目标 0.5 加速中）τ=0.15 应落后内建 0.08 —— 若相等=覆盖没生效
    assert not np.allclose(q_off, q_on), "τ 覆盖未影响轨迹（注入死代码？）"


def test_tau_above_limit_raises():
    """V1 上限实证：τ=0.5 > 0.2s 必 raise（防「慢动作机器人」静默放行）。"""
    with pytest.raises(HwErrorConfigError):
        lulusim.Sim(preset_scene("track"), engine="simplecore",
                    hw_errors={"filter_tau_s": 0.5})


# ---------------------------------------------------------------- τ=0 边界 (a)
def test_tau_zero_no_chain_mujoco():
    """(a) 必改复验：τ=0 不建链（FILTEREXACT dynprm=0 = (u-a)/0 未定义区），
    查询面仍回显 0.0（R3 理想电机档 ≠ 关闭档）。"""
    sim = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.0})
    assert _sess(sim).model.na == 0                    # 不建链
    assert sim.hw_errors["filter_tau_s"] == 0.0        # 回显 0.0
    assert sim.hw_errors["filter_tau_s_by_actuator"]   # 终值表非空（阳性对照）
    # 与 OFF 逐位同（都不建链=直通），带载段与 τ>0 不同
    assert _sha(sim, ctrl=2.011) == _sha(lulusim.Sim(preset_scene("quad")),
                                         ctrl=2.011)
    assert _sha(sim, ctrl=2.011) != _sha(
        lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05}),
        ctrl=2.011)


def test_tau_zero_track_warns_not_off():
    """track τ=0：p.tau=0（理想电机），语义上仍可正常步进；清除回内建 0.08。"""
    sim = lulusim.Sim(preset_scene("track"), engine="simplecore",
                      hw_errors={"filter_tau_s": 0.0})
    assert sim.hw_errors["filter_tau_s_track"] == 0.0
    sim.set_hw_errors(filter_tau_s=None)               # C7 清除
    assert sim.hw_errors["filter_tau_s_track"] == pytest.approx(0.08)


# ---------------------------------------------------------------- 建链与终值
def test_on_builds_filterexact_chain():
    import mujoco
    sim = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})
    m = _sess(sim).model
    assert m.na == 4                                   # FILTEREXACT 每执行器 actnum=1
    names = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_ACTUATOR, u)
             for u in range(m.nu)]
    assert sim.hw_errors["filter_tau_s_by_actuator"] == {
        n: 0.05 for n in names}
    for a in range(m.na):
        assert int(m.actuator_dyntype[a]) == int(mujoco.mjtDyn.mjDYN_FILTEREXACT)
        assert abs(float(m.actuator_dynprm[a][0]) - 0.05) < 1e-12
    # X1 预置：t=0 时 act == ctrl（链从无到有才重置）
    d = _sess(sim).data
    assert np.allclose(d.act, d.ctrl)


def test_by_actuator_and_wildcard_resolution():
    """精确名 > 前缀补齐 > *通配 的终值展开（plan_actuator_taus 纯函数面）。"""
    sim = lulusim.Sim(preset_scene("quad"), hw_errors={
        "filter_tau_s": 0.05,
        "filter_tau_s_by_actuator": {"drone/t1": 0.1, "*": 0.02}})
    resolved = sim.hw_errors["filter_tau_s_by_actuator"]
    assert resolved["drone/t1"] == 0.1                 # 精确名压通配
    assert resolved["drone/t2"] == 0.02                # 通配压全局
    m = _sess(sim).model
    assert abs(float(m.actuator_dynprm[0][0]) - 0.1) < 1e-12
    # 两轮制与插入序无关：把 "*" 放前面同结果
    sim2 = lulusim.Sim(preset_scene("quad"), hw_errors={
        "filter_tau_s": 0.05,
        "filter_tau_s_by_actuator": {"*": 0.02, "drone/t1": 0.1}})
    assert sim2.hw_errors["filter_tau_s_by_actuator"] == resolved


# ---------------------------------------------------------------- C7 + 对偶
def test_c7_clear_and_dual_convergence():
    """C7：None 清除必通（不撞 V1 校验）；hash 三角=对偶重开收敛。

    三角：A 连续 ON(τ) / B OFF→ON(τ)→OFF→ON(τ)——同 step 同纯状态 hash
    （act 迁移按名续演化正确性；给苏跑对偶全量的本地锚）。
    """
    a = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})
    ha = _digest(a)
    b = lulusim.Sim(preset_scene("quad"))
    b.set_hw_errors(filter_tau_s=0.05)                 # OFF→ON 首设（recompile）
    b.set_hw_errors(filter_tau_s=None)                 # ON→OFF 清除（C7）
    assert b.hw_errors["filter_tau_s"] is None         # 阳性：清除生效
    assert _sess(b).model.na == 0                      # 链已撤
    # 清除后必须回到与 OFF 构建态逐位同（注入无残留）——另起对象测，
    # 不用 b（b 要留给三角对偶，双跑会把时间轴错开）
    c0, c1 = lulusim.Sim(preset_scene("quad")), lulusim.Sim(preset_scene("quad"))
    c1.set_hw_errors(filter_tau_s=0.05)
    c1.set_hw_errors(filter_tau_s=None)
    assert _digest(c1) == _digest(c0)
    b.set_hw_errors(filter_tau_s=0.05)                 # 重开（对偶）
    assert _digest(b) == ha                            # 三角收敛


def test_hot_update_no_recompile_no_act_reset():
    """§8.2 ON→ON 纯改值：热写 dynprm，revision 不变（无 recompile），
    act 不重置（从当前状态按新 τ 续演化）。"""
    sim = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})
    sim.step(10)
    act_before = _sess(sim).data.act.copy()
    log_n = len(_sess(sim).option_log)
    out = sim.set_hw_errors(filter_tau_s=0.1)
    assert out["filter_tau_s"] == 0.1
    new_logs = _sess(sim).option_log[log_n:]
    assert not any("recompile(" in s for s in new_logs)  # 无 recompile
    assert any("热更 dynprm" in s for s in new_logs)     # 阳性：确实走了热更
    assert np.allclose(_sess(sim).data.act, act_before)  # act 未重置
    m = _sess(sim).model
    assert all(abs(float(m.actuator_dynprm[a][0]) - 0.1) < 1e-12
               for a in range(m.na))
    # 阳性对照：OFF→ON 首设必须走 recompile（option_log 记 recompile(hw_on)）
    s2 = lulusim.Sim(preset_scene("quad"))
    s2.set_hw_errors(filter_tau_s=0.05)
    assert any("recompile(hw_on)" in s for s in _sess(s2).option_log)


def test_track_set_and_clear():
    sim = lulusim.Sim(preset_scene("track"), engine="simplecore")
    out = sim.set_hw_errors(filter_tau_s=0.15)
    assert out["filter_tau_s_track"] == pytest.approx(0.15)
    out = sim.set_hw_errors(filter_tau_s=None)          # 清除=回内建非置 0
    assert out["filter_tau_s_track"] == pytest.approx(0.08)


# ---------------------------------------------------------------- 校验面 raise
@pytest.mark.parametrize("bad, exc", [
    ({"filter_tau_s": -0.01}, HwErrorConfigError),      # V1 负值
    ({"filter_tau_s": 0.21}, HwErrorConfigError),       # V1 超上限
    ({"filter_tau_s": float("nan")}, HwErrorConfigError),
    ({"filter_tau_s": "0.05"}, HwErrorConfigError),     # 非数值
    ({"filter_tau_s": True}, HwErrorConfigError),       # bool 拒
    ({"filter_tau_s": 0.05, "delay_tau_s": 0.1}, HwErrorConfigError),  # R1 已裁未开通
    ({"typo_key": 1}, HwErrorConfigError),              # R1 未知键
    ({"filter_tau_s_by_actuator": {"t1": 0.1}}, HwErrorConfigError),   # R2 缺全局值
])
def test_validation_raises(bad, exc):
    with pytest.raises(exc):
        lulusim.Sim(preset_scene("quad"), hw_errors=bad)
    # 阳性对照：同场景合法值必须通过（防「Sim 永远 raise」假绿）
    lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})


def test_unmatched_actuator_name_lists_available():
    """V2：未命中键 NameNotFoundError 且消息带可用名。"""
    with pytest.raises(NameNotFoundError) as ei:
        lulusim.Sim(preset_scene("quad"), hw_errors={
            "filter_tau_s": 0.05,
            "filter_tau_s_by_actuator": {"nope": 0.1}})
    assert "drone/t1" in str(ei.value)                 # 列可用名


def test_pending_keys_rejected_on_set():
    """PENDING 七键（已裁未开通）传入即 raise，不静默不假成功。"""
    sim = lulusim.Sim(preset_scene("quad"))
    for k in hwc.PENDING_KEYS:                          # 全表逐键（不挑单键）
        with pytest.raises(HwErrorConfigError):
            sim.set_hw_errors(**{k: 0.1})
    # 阳性对照：合法键同对象上必须通（防「set 永远 raise」假绿）
    sim.set_hw_errors(filter_tau_s=0.05)


# ---------------------------------------------------------------- 纯函数内核
def test_substream_seed_named_and_stable():
    s1 = hwc.derive_substream_seed(1234, "delay")
    s2 = hwc.derive_substream_seed(1234, "delay")
    s3 = hwc.derive_substream_seed(1234, "quantize")
    assert s1 == s2 and s1 != s3                        # 名字派生、可复现
    assert s1 != 1234                                   # 阳性：确实派生非恒等
    rng = hwc.new_channel_rng(1234, "delay")
    assert rng.standard_normal(3).shape == (3,)


def test_is_off_semantics():
    assert hwc.is_off({}) and hwc.is_off({"filter_tau_s": None})
    assert not hwc.is_off({"filter_tau_s": 0.0})        # τ=0 是 ON（理想档）
    assert not hwc.is_off({"filter_tau_s": 0.05})


def test_validate_none_normalized_to_empty():
    eff = hwc.validate_hw_errors(None)
    assert isinstance(eff, dict) and hwc.is_off(eff)


# ---------------------------------------------------------------- migrate act 迁移
def test_migrate_act_survives_recompile():
    """V3 甲案：capture/apply 带 acts（按执行器名）；recompile 后 act 续值。

    姿势：ON 建链跑 10 步使 act≠0 → 改 τ 值（热写不迁）→ 加通配改名单
    （集合变化→recompile）→ act 迁移不丢、report 无新造字段。
    """
    sim = lulusim.Sim(preset_scene("quad"), hw_errors={"filter_tau_s": 0.05})
    _sess(sim).data.ctrl[:] = 3.0
    sim.step(10)
    act_ref = _sess(sim).data.act.copy()
    assert act_ref.max() > 0                            # 阳性：确有状态可迁
    # 名单集合变化：t1 置 0（不建链）→ 注入集合 4→3 → 必须走 recompile
    sim.set_hw_errors(filter_tau_s_by_actuator={"drone/t1": 0.0})
    rep = _sess(sim).migration_report
    assert set(rep.as_dict().keys()) >= {
        "qpos_migrated", "ctrl_migrated", "dropped_joints", "dim_mismatch"}
    # 「八字段勿新造」锚：无 act_migrated/dropped_acts 字段
    assert "act_migrated" not in rep.as_dict()
    assert "dropped_acts" not in rep.as_dict()
    # act 按名续值：t1 置 0 撤链（na 4→3，其 act 按预期丢弃），
    # 其余三执行器 act 按名续值不变（migrate acts 字段在起效）
    m = _sess(sim).model
    assert m.na == 3
    assert np.allclose(_sess(sim).data.act, act_ref[1:])
    # 阳性对照：若 act 未迁移（apply 丢）则新 data.act 全 0 —— 必不等于 ref
    assert not np.allclose(_sess(sim).data.act, np.zeros(3))
