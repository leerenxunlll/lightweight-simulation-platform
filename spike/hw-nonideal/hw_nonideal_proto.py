# -*- coding: utf-8 -*-
"""硬件非理想参数包——最小原型（HW-NONIDEAL-001，M1 交付③ / WBS b9 先行验证）。

边界（诚实声明）：**行为级模拟**——在「指令/读数」域注入误差模型，
不仿 MCU/电路/ADC 电气、不做硬件在环（HIL）。参数全部 SI 量纲。

原型内容：MuJoCo 单关节（重力负载 + position 伺服）+ 硬件非理想链，
验证「注入后 PID 稳态误差可观测、可复现」：
  E1 理想基准（全关闭）→ 稳态误差来自重力下垂（已知 B7 现象量级）
  E2 零位固定偏差 b=+0.02 rad（编码器装关节侧）→ 稳态误差整体平移 b
  E3 外环 PID（含积分）在 E2 上 → PID 可补偿（编码器看得到偏差）
  E4 **编码器装电机侧**（看不到零位偏差）→ PID 收敛到「自认为到位」，
     真实误差恒 = b（**PID 调参无法消除，必须标定/机械校准**）——关键发现
  E5 编码器 12bit 量化（LSB=2π/4096≈1.53mrad）→ PID 稳态限幅在 ±1LSB 内
  E6 死区 + 齿隙 → 稳态滞环带可测

运行：python spike/hw-nonideal/hw_nonideal_proto.py
输出：results/hw_nonideal_<UTC>.json（凭证，只增不覆盖）+ stdout 对账表。
确定性：固定 seed；同 seed 双跑轨迹哈希逐位一致（自带自检）。
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).parent
RESULTS = HERE / "results"

XML = """
<mujoco model="hw_nonideal_1dof">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="0.002" gravity="0 0 -9.81" integrator="implicitfast"/>
  <worldbody>
    <geom name="floor" type="plane" size="3 3 0.1"/>
    <body name="link" pos="0 0 0.3">
      <joint name="j" type="hinge" axis="0 1 0" damping="0.5" range="-3.14 3.14" limited="true"/>
      <geom name="arm" type="capsule" fromto="0 0 0 0.25 0 0" size="0.02" mass="0.5"
            rgba="0.85 0.55 0.15 1"/>
    </body>
  </worldbody>
  <actuator>
    <position name="j_servo" joint="j" kp="300" ctrlrange="-3.14 3.14" forcerange="-30 30"/>
  </actuator>
</mujoco>
"""


# ================= 硬件非理想参数（SI 量纲，全部默认 0=关闭） =================

@dataclass
class HwNonIdeal:
    # ---- 执行器侧（位置指令域，per-joint） ----
    zero_offset_rad: float = 0.0     # 电机零位固定偏差角（指令→实际目标 加性偏置）
    deadzone_rad: float = 0.0        # 死区：指令增量小于该值不响应（爬行阈值）
    backlash_rad: float = 0.0        # 齿隙：传动回差总宽度（play 算子）
    # ---- 传感器侧（编码器） ----
    encoder_bits: int = 0            # 0=无限分辨率；>0 → 量化位数（满量程 2π）
    encoder_mount: str = "joint"     # joint=关节侧（读到真实关节角）；motor=电机侧（看不到零位偏差）
    noise_std_rad: float = 0.0       # 高斯噪声 σ（rad）
    delay_steps: int = 0             # 采样延迟（物理步数）
    seed: int = 42

    def active(self) -> bool:
        return (self.zero_offset_rad != 0 or self.deadzone_rad != 0
                or self.backlash_rad != 0 or self.encoder_bits > 0
                or self.noise_std_rad > 0 or self.delay_steps > 0
                or self.encoder_mount != "joint")


class HwChain:
    """行为级硬件链：指令前向（偏置→齿隙→死区）+ 读数反向（安装位→量化→噪声→延迟）。"""

    def __init__(self, hw: HwNonIdeal):
        self.hw = hw
        self.rng = np.random.default_rng(hw.seed)
        self._play_out = 0.0        # 齿隙 play 输出
        self._play_center = 0.0     # play 中心（上次换向点）
        self._applied_prev = 0.0
        self._delay_buf: list[float] = [0.0] * max(1, hw.delay_steps + 1)

    # ---------------- 执行器前向链 ----------------
    def command(self, u: float) -> float:
        """用户位置指令 u → 实际施加给伺服的指令。"""
        hw = self.hw
        u1 = u + hw.zero_offset_rad                        # 1) 零位固定偏差
        if hw.backlash_rad > 0:                            # 2) 齿隙（play 算子）
            half = hw.backlash_rad * 0.5
            if u1 > self._play_center + half:
                self._play_center = u1 - half
            elif u1 < self._play_center - half:
                self._play_center = u1 + half
            u1 = self._play_center
        if hw.deadzone_rad > 0:                            # 3) 死区（增量阈值）
            if abs(u1 - self._applied_prev) < hw.deadzone_rad:
                u1 = self._applied_prev
        self._applied_prev = u1
        return u1

    # ---------------- 传感器反向链 ----------------
    def read(self, q_true: float) -> float:
        hw = self.hw
        q = q_true
        if hw.encoder_mount == "motor":
            # 电机侧编码器：只能看到「电机轴角」= 关节角 - 零位偏差（看不到偏置）
            q = q_true - hw.zero_offset_rad
        if hw.encoder_bits > 0:                            # 量化（满量程 2π）
            lsb = 2.0 * np.pi / (2 ** hw.encoder_bits)
            q = np.round(q / lsb) * lsb
        if hw.noise_std_rad > 0:
            q = q + float(self.rng.normal(0.0, hw.noise_std_rad))
        if hw.delay_steps > 0:                             # 采样延迟（先进先出）
            self._delay_buf.append(float(q))
            q = self._delay_buf.pop(0)
        return float(q)


# ================= 外环 PID（用户侧，读编码器 → 写位置指令） =================

class OuterPID:
    def __init__(self, kp=0.6, ki=3.0, kd=0.0, dt=0.002, i_limit=1.0):
        self.kp, self.ki, self.kd, self.dt, self.i_limit = kp, ki, kd, dt, i_limit
        self._i = 0.0
        self._prev_e = None

    def step(self, target: float, meas: float) -> float:
        e = target - meas
        self._i = float(np.clip(self._i + e * self.dt, -self.i_limit, self.i_limit))
        d = 0.0 if self._prev_e is None else (e - self._prev_e) / self.dt
        self._prev_e = e
        return target + self.kp * e + self.ki * self._i + self.kd * d


# ================= 单次实验运行 =================

def run_case(name: str, hw: HwNonIdeal, use_pid: bool, target: float = 0.6,
             sim_seconds: float = 8.0, p_only: bool = False) -> dict:
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    dt = float(model.opt.timestep)
    n = int(round(sim_seconds / dt))
    chain = HwChain(HwNonIdeal(**asdict(hw)))          # 独立实例（rng 同 seed）
    # p_only=True：外环纯比例（无积分）——真实学生 P 控制口径，死区/齿隙缺陷可见
    pid = OuterPID(dt=dt, ki=0.0 if p_only else 3.0)
    jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "j_servo")

    traj = []
    # 初始读数（链启动）
    q_meas = chain.read(float(data.qpos[0]))
    for _ in range(n):
        cmd = pid.step(target, q_meas) if use_pid else target
        data.ctrl[jid] = float(np.clip(chain.command(cmd), -3.14, 3.14))
        mujoco.mj_step(model, data)
        q_meas = chain.read(float(data.qpos[0]))
        traj.append([data.time, float(data.qpos[0]), q_meas, float(data.ctrl[jid])])

    arr = np.asarray(traj)
    tail = arr[-int(round(2.0 / dt)):]                 # 最后 2s 稳态窗
    q_ss = tail[:, 1]
    e_ss_true = float(np.mean(q_ss) - target)
    e_ss_meas = float(np.mean(tail[:, 2]) - target)
    ripple = float(np.max(q_ss) - np.min(q_ss))
    h = hashlib.sha256(arr.astype("<f8").tobytes()).hexdigest()
    return {"case": name, "hw": asdict(hw), "use_pid": use_pid,
            "p_only": p_only, "target_rad": target,
            "e_ss_true_rad": round(e_ss_true, 6),
            "e_ss_true_mm_tip": round(abs(e_ss_true) * 250, 3),  # 0.25m 臂端弧长
            "e_ss_meas_rad": round(e_ss_meas, 6),
            "ripple_rad": round(ripple, 6),
            "ripple_mm_tip": round(ripple * 250, 3),
            "sha256": h}


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    off = HwNonIdeal()
    b = 0.02
    cases = [
        ("E1_ideal_no_pid", off, False),
        ("E2_zero_offset_no_pid", HwNonIdeal(zero_offset_rad=b), False),
        ("E3_pid_ideal", off, True),
        ("E4_pid_zero_offset_joint_enc", HwNonIdeal(zero_offset_rad=b), True),
        ("E5_pid_zero_offset_motor_enc", HwNonIdeal(zero_offset_rad=b, encoder_mount="motor"), True),
        ("E6_pid_encoder_12bit", HwNonIdeal(encoder_bits=12), True),
        ("E7_pid_zero_offset_motor_enc_12bit",
         HwNonIdeal(zero_offset_rad=b, encoder_mount="motor", encoder_bits=12), True),
        ("E8_pid_deadzone_10mrad_backlash_20mrad",
         HwNonIdeal(deadzone_rad=0.01, backlash_rad=0.02), True),
        # P-only（无积分）口径：死区/齿隙在「学生常见 P 控制」下的真实可观测性
        ("E9_p_only_deadzone_backlash",
         HwNonIdeal(deadzone_rad=0.01, backlash_rad=0.02), True),
    ]
    rows = []
    for name, hw, use_pid in cases:
        p_only = name.startswith("E9")
        r = run_case(name, hw, use_pid, p_only=p_only)
        rows.append(r)
        # 确定性自检：同 seed 双跑哈希一致
        r2 = run_case(name, hw, use_pid, p_only=p_only)
        r["deterministic_repeat"] = (r["sha256"] == r2["sha256"])
        print(f"[{name}] e_ss_true={r['e_ss_true_rad']:+.6f} rad "
              f"({r['e_ss_true_mm_tip']:.2f} mm 臂端), "
              f"e_ss_meas={r['e_ss_meas_rad']:+.6f}, ripple={r['ripple_rad']:.6f} rad, "
              f"复跑一致={r['deterministic_repeat']}")

    # 负向对偶（高见远 b9 硬门禁）：关闭全部非理想时，必须与纯 MuJoCo 基线逐位一致
    model = mujoco.MjModel.from_xml_string(XML)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    dt = float(model.opt.timestep)
    jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, "j_servo")
    traj_plain = []
    for _ in range(int(round(8.0 / dt))):
        data.ctrl[jid] = 0.6
        mujoco.mj_step(model, data)
        traj_plain.append([data.time, float(data.qpos[0]), float(data.ctrl[jid])])
    # 关闭态走链（chain off）与纯 MuJoCo 的 qpos 序列必须逐位一致
    model2 = mujoco.MjModel.from_xml_string(XML)
    data2 = mujoco.MjData(model2)
    mujoco.mj_forward(model2, data2)
    chain_off = HwChain(HwNonIdeal())
    jid2 = mujoco.mj_name2id(model2, mujoco.mjtObj.mjOBJ_ACTUATOR, "j_servo")
    plain_vs_chain = True
    for k in range(int(round(8.0 / dt))):
        data2.ctrl[jid2] = chain_off.command(0.6)
        mujoco.mj_step(model2, data2)
        if not np.array_equal(np.asarray(traj_plain[k][:2]),
                              np.asarray([data2.time, float(data2.qpos[0])])):
            plain_vs_chain = False
            break
    print(f"\n[负向对偶] 关闭态走链 vs 纯 MuJoCo 逐位一致: {plain_vs_chain}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "prototype": "HW-NONIDEAL-001", "criteria": "PRD FR-27（技术路线待老板批）",
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "env": {"python": sys.version.split()[0], "mujoco": mujoco.__version__,
                "numpy": np.__version__},
        "model": {"joint": "hinge + position servo kp=300", "arm_len_m": 0.25,
                  "sim_seconds": 8.0, "target_rad": 0.6},
        "cases": rows, "negative_all_off_bitwise_equal": bool(plain_vs_chain),
    }
    out = RESULTS / f"hw_nonideal_{stamp}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[凭证] {out}")
    ok = all(r["deterministic_repeat"] for r in rows) and plain_vs_chain
    print("结论:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())