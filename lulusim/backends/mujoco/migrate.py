# -*- coding: utf-8 -*-
"""按名状态迁移（B14 / B7 set_gravcomp 共用同一条路径——不写第二条迁移逻辑）。

场景编辑（add_object / set_gravcomp / …）→ MjSpec 改 → compile() 得新
model/data（结构可能变化，index 可能整体平移）→ 把旧 data 的动态状态
**按名字**搬到新 data，绝不按 index 搬。

搬运内容（协议 §2.2 state 消息覆盖的动态量）：
  qpos / qvel  按 joint 名 + 类型维度（free 7/6、ball 4/3、hinge|slide 1/1）
  ctrl         按 actuator 名（ctrlrange 变化时按新 range clamp）
  time         仿真时钟
不搬（新场景声明即真源）：body 位姿声明、geom、keyframe。

名不存在（旧关节/执行器已被删除，或新关节是新增）：
  旧有→新无：丢弃（并在报告里列名，不静默——调用方决定是否告警）；
  新有→旧无：保持新模型默认值（新实体初始位形）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import mujoco
import numpy as np

_FREE = int(mujoco.mjtJoint.mjJNT_FREE)
_BALL = int(mujoco.mjtJoint.mjJNT_BALL)


@dataclass
class MigrationReport:
    """按名迁移结果（B14 判据：零丢失可验证）。"""
    qpos_migrated: list[str] = field(default_factory=list)
    qvel_migrated: list[str] = field(default_factory=list)
    ctrl_migrated: list[str] = field(default_factory=list)
    dropped_joints: list[str] = field(default_factory=list)
    dropped_actuators: list[str] = field(default_factory=list)
    new_joints: list[str] = field(default_factory=list)
    new_actuators: list[str] = field(default_factory=list)
    dim_mismatch: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "qpos_migrated": list(self.qpos_migrated),
            "qvel_migrated": list(self.qvel_migrated),
            "ctrl_migrated": list(self.ctrl_migrated),
            "dropped_joints": list(self.dropped_joints),
            "dropped_actuators": list(self.dropped_actuators),
            "new_joints": list(self.new_joints),
            "new_actuators": list(self.new_actuators),
            "dim_mismatch": list(self.dim_mismatch),
        }


def _jnt_dims(jtype: int) -> tuple[int, int]:
    if jtype == _FREE:
        return 7, 6
    if jtype == _BALL:
        return 4, 3
    return 1, 1


def capture_state(model, data) -> dict:
    """按名抓取动态状态（旧 model/data）。"""
    joints: dict[str, dict] = {}
    for j in range(model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
        if not name:
            continue                      # 无名关节不参与按名迁移（显式跳过）
        t = int(model.jnt_type[j])
        nq_, nv_ = _jnt_dims(t)
        qa, da = int(model.jnt_qposadr[j]), int(model.jnt_dofadr[j])
        joints[name] = {
            "type": t, "nq": nq_, "nv": nv_,
            "qpos": np.array(data.qpos[qa:qa + nq_]),
            "qvel": np.array(data.qvel[da:da + nv_]),
        }
    ctrls: dict[str, float] = {}
    for a in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)
        if name:
            ctrls[name] = float(data.ctrl[a])
    # HW-a V3（CTO 甲案：定长 na 数组按执行器名迁）——OFF 态 na=0 时
    # acts={}，capture/apply 两侧对空表零行为（G0 逐位等值不受影响）。
    # actadr=-1（无动态链）跳过；长度=actnum（FILTEREXACT 恒 1，[实测·
    # 艾备工探针 苏稿 §1.6]）。
    acts: dict[str, np.ndarray] = {}
    for a in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)
        adr = int(model.actuator_actadr[a])
        if name and adr >= 0:
            n = int(model.actuator_actnum[a])
            acts[name] = np.array(data.act[adr:adr + n])
    return {"joints": joints, "ctrls": ctrls, "acts": acts,
            "time": float(data.time)}


def apply_state(model, data, captured: dict) -> MigrationReport:
    """把抓到的状态按名写到新 model/data（新 data 先建好再调本函数）。"""
    rep = MigrationReport()
    old_joints = captured["joints"]
    seen = set()
    for j in range(model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
        if not name:
            continue
        t = int(model.jnt_type[j])
        nq_, nv_ = _jnt_dims(t)
        src = old_joints.get(name)
        if src is None:
            rep.new_joints.append(name)
            continue
        if src["type"] != t or src["nq"] != nq_ or src["nv"] != nv_:
            rep.dim_mismatch.append(name)     # 同名但类型/维度变了：不硬搬
            continue
        qa, da = int(model.jnt_qposadr[j]), int(model.jnt_dofadr[j])
        data.qpos[qa:qa + nq_] = src["qpos"]
        data.qvel[da:da + nv_] = src["qvel"]
        rep.qpos_migrated.append(name)
        rep.qvel_migrated.append(name)
        seen.add(name)
    rep.dropped_joints = sorted(set(old_joints) - seen - set(rep.dim_mismatch))

    old_ctrls = captured["ctrls"]
    seen_a = set()
    for a in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)
        if not name:
            continue
        if name not in old_ctrls:
            rep.new_actuators.append(name)
            continue
        v = float(old_ctrls[name])
        if model.actuator_ctrllimited[a]:
            lo, hi = model.actuator_ctrlrange[a]
            v = float(np.clip(v, lo, hi))     # 新 ctrlrange 收紧时不让旧值越界
        data.ctrl[a] = v
        rep.ctrl_migrated.append(name)
        seen_a.add(name)
    rep.dropped_actuators = sorted(set(old_ctrls) - seen_a)

    # HW-a V3/甲案：act 快照按执行器名迁移（τ 变更**不重置滤波器状态**，
    # CTO §8②「从当前 act 按新 τ 续演化」= 本段兑现；OFF→ON 首设时旧
    # captured["acts"]={} 无项可迁，act:=ctrl 预置由后端 _hw_post_compile
    # 负责——两层职责不混）。
    # 报告面纪律（CTO §8②终审「八字段 as_dict 勿新造」）：成功迁移**不**
    # 新增 act_migrated 字段——act 与 ctrl 同执行器名单，ctrl_migrated 已
    # 隐式覆盖；仅两类异常进现有字段：维度不符 → dim_mismatch 记 "名(act)"
    # 后缀串；adr<0 属清除档（ON→OFF）预期丢弃，不报错（C7 归零对偶语义）。
    old_acts = captured.get("acts") or {}   # 兼容旧快照缺键（V1 序列盘）
    for a in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)
        src = old_acts.get(name)
        if src is None:
            continue
        adr = int(model.actuator_actadr[a])
        if adr < 0:
            continue                       # 清除档：无链=预期丢弃
        n = int(model.actuator_actnum[a])
        if len(src) != n:
            rep.dim_mismatch.append(f"{name}(act)")
            continue
        data.act[adr:adr + n] = src

    data.time = float(captured["time"])
    return rep
