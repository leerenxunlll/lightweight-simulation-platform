# -*- coding: utf-8 -*-
"""hw_errors 注入框架（L2，引擎无关）—— HW-a 批：框架 + filter 单档落码。

契约依据（全部已裁，本模块只兑现不发明）：
  - 开关 API 三形：`Sim(scene, hw_errors=…)` / `sim.hw_errors`（展开生效终值）/
    `sim.set_hw_errors(**changes)`——CTO §7①（ARCH-ED-001 §7），对齐
    `sanity_thresholds` 可查可调家族先例；
  - 参数面：V2-FILTER-PARAMS-001 v0.6 —— 本批**仅 filter 通道**
    （`filter_tau_s` / `filter_tau_s_by_actuator`）；五通道键
    （noise_std_rad / encoder_bits / zero_offset_rad / backlash_rad /
    deadzone_rad）与 delay（delay_steps）**在名单但在 V2-a 未开通**——
    误配显式 raise 不假成功（R1 拒绝静默；V2-b 键位届时由 CTO 定，X4 不锁名）；
  - X6 代码短路纪律（§1.5/§7③）：`hw_errors=None` / 键缺省路径**不进任何
    τ 计算**——禁止乘 0/加 0 浮点旁路；关态在构建期就不设 dyntype/delay、
    track 不覆盖 `CarParams.tau`，注入链整段不存在。本模块的 OFF 判定
    （`is_off`）只决定**要不要构建注入链**，绝不做「建链再乘零」；
  - RNG 独立子流（CTO §8①）：权威种子 owner = Sim 门面；子流一律
    `sim.seed ⊕ 通道名` 派生（名字非序号——通道增删不得串改既有子流），
    公共随机序注入链只读不调；reset 随灰度先例（sensor.py:24-25）回初始播种；
  - 校验（§4，构建期全部 raise 不静默）：
    V1 τ 有限、≥0、≤ TAU_MAX_S=0.2；V2 `by_actuator` 键 ∉ 场景执行器名单 →
    NameNotFoundError 列可用名；R3 track τ=0 = 理想电机档（显式改基线），
    打印告警防当关闭开关误用；V4 nsample 恒 0（delay 档的地盘，V2-a 出现=误配）。

生效 dict 形状（后端间传递的**内部契约**，查询面按此回显）：
  {"filter_tau_s": float | None,          # 全局档（None=该场景无全局注入）
   "filter_tau_s_by_actuator": {name: τ}, # MuJoCo 类逐执行器终值（全名，含前缀）
   "filter_tau_s_track": float | None}    # SimpleCore track 类生效终值（§8④ 覆盖语义）

命名纪律（R4/§8.1）：`CarParams.tau`（模型面）与 `filter_tau_s`（注入面）
两 surface 两命名不合并；注入面 > 模型面，仅 ON 态生效；查询面回显覆盖后终值。
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field

import numpy as np

_LOG = logging.getLogger("lulusim.hw_errors")

# ---------------------------------------------------------------- 键位表
# filter 单档（本批落地）
FILTER_KEYS = ("filter_tau_s", "filter_tau_s_by_actuator")

# 已裁归属 hw_errors 面、但 V2-a 未开通的通道键（名单→状态说明）。
# 传入即 raise（不静默、不假成功、不降语义）；V2-b 逐批复位由 CTO 定。
PENDING_KEYS: dict[str, str] = {
    "noise_std_rad": "偏置/噪声族·传感器侧（HW-NONIDEAL-SPEC C1，五通道之一）",
    "encoder_bits": "量化·传感器侧（C3）",
    "zero_offset_rad": "偏置·执行器侧（C4，encoder_mount 为其装位维度非独立键）",
    "backlash_rad": "齿隙·执行器侧（C5）",
    "deadzone_rad": "死区·执行器侧（C6）",
    "encoder_mount": "C4 偏置通道的装位变体维度（CTO §7②：不是独立第七键）",
    "delay_steps": "传感器采样延迟（C2，delay 档整体拆 V2-b 单评，X4 不锁名）",
}

TAU_MAX_S = 0.2          # V1 上包络（三类真实硬件带上 2 倍，苏稿 §4）

# RNG 子流通道名（§8① 派生式 `seed ⊕ 通道名` 的「通道名」常量表）。
# 注意：用通道**名**不用序号——通道顺序变动不得改变各子流取值。
CH_FILTER = "filter_tau_s"          # 确定性算子，当前不消耗子流（留位防改名）
CH_NOISE_ENCODER = "noise_std_rad"  # HW-b/c 批次启用
CH_BACKLASH = "backlash_rad"        # 随机回差模型若启用（待 CTO 定算子）


# ---------------------------------------------------------------- 校验
class HwErrorConfigError(ValueError):
    """hw_errors 配置误配（构建期显式报错，R1 拒绝静默）。"""


def _check_tau(value, key: str) -> float:
    """V1：有限、≥0、≤TAU_MAX_S；bool 拒（True 当 1s 用是事故）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HwErrorConfigError(
            f"hw_errors[{key!r}] 必须是数值（秒），收到 {value!r}"
            "（bool/字符串一律拒绝——单位误写比静默降级危险）")
    tau = float(value)
    if not np.isfinite(tau):
        raise HwErrorConfigError(f"hw_errors[{key!r}] 必须有限，收到 {value!r}")
    if tau < 0.0:
        raise HwErrorConfigError(f"hw_errors[{key!r}] 必须 ≥0，收到 {tau}")
    if tau > TAU_MAX_S:
        raise HwErrorConfigError(
            f"hw_errors[{key!r}]={tau} 超过上限 {TAU_MAX_S}s"
            "（三类真实硬件带上包络的 2 倍；多半是 ms 误写成 s——"
            "报错比跑出「慢动作机器人」好，苏稿 §4 V1）")
    return tau


def validate_hw_errors(hw_errors) -> dict:
    """构建期校验 + 归一化。返回生效 dict（键恒在，值可为 None/空表）。

    - `None` / `{}` → OFF（返回 `filter_tau_s=None` 形态；调用方据
      `is_off()` 决定**根本不构建注入链**，X6）；
    - 未知键 → HwErrorConfigError 列可用键（R1）；
    - 已裁未开通键 → HwErrorConfigError 带批次说明（R1 细化）；
    - `filter_tau_s` 全局值必填（by_actuator 只是全局档的逐执行器覆盖表，
      苏稿 §1 示例形态；无全局值=空注入，R2 判误配）。
    """
    eff = {"filter_tau_s": None, "filter_tau_s_by_actuator": {},
           "filter_tau_s_track": None}
    if hw_errors is None:
        return eff
    if not isinstance(hw_errors, dict):
        raise HwErrorConfigError(
            f"hw_errors 必须是 dict 或 None，收到 {type(hw_errors).__name__}")
    if not hw_errors:
        return eff
    unknown = [k for k in hw_errors if k not in FILTER_KEYS
               and k not in PENDING_KEYS]
    if unknown:
        raise HwErrorConfigError(
            f"hw_errors 未知键：{sorted(unknown)}；本批（V2-a）可用键："
            f"{list(FILTER_KEYS)}。已裁归属本面但未开通的键："
            f"{sorted(PENDING_KEYS)}（delay/五通道逐批复位由 CTO 定，"
            "误配必须报错而非假成功——R1）")
    for k, desc in PENDING_KEYS.items():
        if k in hw_errors and hw_errors[k] is not None:
            raise HwErrorConfigError(
                f"hw_errors[{k!r}] 属 {desc}，V2-a 批次未开通（仅 filter 单档）。"
                "键位与数值届时由 CTO 定——现在传=误配，不假成功（R1/X4）")
    if "filter_tau_s" not in hw_errors:
        raise HwErrorConfigError(
            "hw_errors 含 filter 相关键但缺全局 `filter_tau_s`："
            "`filter_tau_s_by_actuator` 是全局档之上的逐执行器覆盖表，"
            "不是独立开关（苏稿 §1 示例形态）")
    eff["filter_tau_s"] = _check_tau(hw_errors["filter_tau_s"], "filter_tau_s")
    by = hw_errors.get("filter_tau_s_by_actuator") or {}
    if not isinstance(by, dict):
        raise HwErrorConfigError(
            f"filter_tau_s_by_actuator 必须是 dict，收到 {type(by).__name__}")
    for name, v in by.items():
        if not isinstance(name, str) or not name:
            raise HwErrorConfigError(
                f"filter_tau_s_by_actuator 键必须是执行器名（或 \"*\"），收到 {name!r}")
        eff["filter_tau_s_by_actuator"][name] = _check_tau(v, f"by_actuator[{name}]")
    return eff


def is_off(eff: dict) -> bool:
    """OFF 判定（X6 短路的唯一分支入口）。τ=0 **不是** OFF——
    它是「理想电机」显式档（R3：与键缺省不等价，track 上会改基线）。"""
    return eff.get("filter_tau_s") is None


def derive_substream_seed(seed: int, channel: str) -> int:
    """§8① 子流派生：`sim.seed ⊕ 通道名`（名字非序号）。

    纯函数：通道顺序变动、通道增删均不影响既有通道取值。
    """
    digest = hashlib.sha256(channel.encode("utf-8")).digest()
    return int(seed) ^ int.from_bytes(digest[:8], "big", signed=False)


def new_channel_rng(seed: int, channel: str) -> np.random.Generator:
    """按派生种子新建子流 Generator（reset=重新 new，随灰度先例
    sensor.py:24-25——回初始播种，不推进共享对象）。"""
    return np.random.default_rng(derive_substream_seed(seed, channel))


# ---------------------------------------------------------------- 执行器终值
@dataclass
class ActuatorTauPlan:
    """MuJoCo 类：逐执行器 τ 终值表（全局档 + by_actuator 覆盖展开）。

    resolved: {执行器全名: τ}（注入终值）；default_tau=全局档。
    by_actuator 键允许短名（robot 前缀自动补齐，与 write_command 同规则）
    与通配 "*"；展开后仍有未命中键 → V2 raise 列可用名。
    """
    default_tau: float
    resolved: dict[str, float] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)

    def tau_for(self, full_name: str) -> float | None:
        """该执行器的注入终值；None=不注入（保持 dyntype=NONE，X6 零短路）。"""
        return self.resolved.get(full_name)


def plan_actuator_taus(eff: dict, actuator_names: list[str],
                       prefixes: list[str] | None = None) -> ActuatorTauPlan:
    """展开生效终值表（查询面回显的就是 resolved——「学生查到的必须是终值」）。

    规则：全局 `filter_tau_s` 先铺满名单；`by_actuator` 精确名 >
    前缀补齐短名 > "*" 通配 依次覆盖。未命中键收集进 unmatched，
    调用方 V2 raise（列可用名，静默跳过=「以为开了其实没开」——API-033 教训）。
    """
    g = eff["filter_tau_s"]
    if g is None:
        return ActuatorTauPlan(default_tau=None)     # 不会发生：is_off 先拦
    names = list(actuator_names)
    resolved = {n: float(g) for n in names}
    by = eff["filter_tau_s_by_actuator"] or {}
    prefixes = prefixes or []
    unmatched: list[str] = []
    # 两轮制（优先级与 dict 插入序无关）：先 "*" 铺底，再精确名/短名覆盖
    for key, tau in by.items():
        if key == "*":
            for n in names:
                resolved[n] = float(tau)
    for key, tau in by.items():
        if key == "*":
            continue
        hit = [key] if key in resolved else []
        if not hit:
            for p in prefixes:                       # 短名补 robot 前缀（同 cmd 规则）
                if p + key in resolved:
                    hit = [p + key]
                    break
        if not hit:
            unmatched.append(key)
            continue
        resolved[hit[0]] = float(tau)
    return ActuatorTauPlan(default_tau=float(g), resolved=resolved,
                           unmatched=unmatched)


# ---------------------------------------------------------------- track 语义
def track_effective_tau(hw_on: bool, override_tau: float | None,
                        built_in_tau: float) -> float:
    """SimpleCore track 生效终值（§8④：设定即覆盖 CarParams.tau，非级联非叠加）。

    hw_on=False（OFF 态）→ 原样返回内建值（X6：注入链不存在，0.08 保留）；
    hw_on=True → override_tau（显式覆盖；τ=0 的「理想电机」告警由调用方发）。
    """
    if not hw_on:
        return float(built_in_tau)
    return float(override_tau)
