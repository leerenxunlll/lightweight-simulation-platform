# -*- coding: utf-8 -*-
"""T3' 四旋翼外部用户测试（lulusim 封装版，V1 派单第 3 件）——预研骨架 v2。

API 面以艾皮安 2026-12-30 更正消息为准（SimpleCore 预告作废，改道 MuJoCo 真
动力学，对齐 CTO v1-release-plan §5-R1 冻结判据）：
  scene.add_quad(name="drone", pos=(0,0,z), target=(x,y,z))
      → 内部 place_robot 资产路径（asset_id="quad"，assets/quad_platform.xml，
        X 布局 4 site motor），engine=auto 路由 MuJoCo
  sim.robot("drone").set_ctrl({"t1":N,"t2":N,"t3":N,"t4":N})   # 单位=牛顿 N
      ctrlrange 0..6N/电机，超限自动 clamp（G6 口径）→ 见负向用例 N4
  状态：read_state().qpos 的 drone_free 7 维，段名从 scene_message().qpos_layout
      取（"quad_free.x/y/z/qw/qx/qy/qz"），勿裸切；xfrc 行 [x,y,z,qw,qx,qy,qz]
  mixer：V1 不承诺 get_mixer（b5/B13 未落），外部口径 = actuator_names +
      quad 资产 4 site motor 位置 + 文档混控公式手工复算
  live：python -m lulusim.live --preset quad --port 8677，/health presets 含 quad
  dt：MuJoCo timestep（quad 资产 0.002s），sim.physics_dt 可查

外部学生纪律（T1/T2/T3 同款）：
  - 只用公开 API；悬停/航点控制器**自写 PD**；平台自带 helper（如有）仅跑
    一次作可用性对照，判分不依赖它
  - 判分：起飞收敛 ≤5cm / 悬停最后 1s 稳态 ≤5cm / 航点 ≤5cm / 不碰障碍

预置判分段（落地 commit 后填充实测，编号 API-031+ 已占用至 031，新缺陷从 032 起）：
  N1 thrusts=0 静置释放 → 应自由落体（对照 z(t)≈z0-½gt²，容差 20%），
     全程无 NaN、solver_warning 不要求但状态必须可读
  N2 超限注入 {"t1":100,...} → 艾皮安声明"自动 clamp"。clamp 必须**可观测**
     （events/warning），静默 clamp = 违反总则一（可校验）→ 若静默则立新缺陷
  N3 排空式 events 往返：read_state().events 第一次非空、立即第二次应为空；
     同时做「活通道防永真自检」——注入已知告警必须收得到（严过关口径）
  N4 单电机激励方向：t4 单独加力，实测角加速度符号应与「X 布局 site 位置 +
     文档公式」手工复算一致（mixer 可校验性负向面，Q1 实测点）

Q1~Q4 已获书面答复（本文件头即答复记录），落地后逐条实测复核：
  Q1 mixer 查询 = actuator_names + 文档公式（get_mixer 不承诺）→ 实测点：
     sim.robot("drone").actuator_names 是否返回 ["t1".."t4"]；
     scene_message()["ctrl"] 是否暴露执行器名表
  Q2 单位 = N（非归一化）→ 实测点：悬停总推力 ≈ mass*g（quad 平台质量待读资产）
  Q3 qpos_layout 含 quad_free 段 → 实测点：layout.index 按名寻址可用
  Q4 dt = MuJoCo timestep → 实测点：sim.physics_dt == 0.002；与 T3 裸引擎
     （同样 MuJoCo）增益可移植性对照
"""
import os
import sys

import numpy as np

LULUSIM_ROOT = os.environ.get("LULUSIM_ROOT")
if not LULUSIM_ROOT or not os.path.isdir(os.path.join(LULUSIM_ROOT, "lulusim")):
    print("T3' 预研骨架：需 LULUSIM_ROOT 指向含 quad preset 的检出（艾皮安落地后）")
    sys.exit(2)
sys.path.insert(0, LULUSIM_ROOT)
import lulusim  # noqa: E402

G = 9.81
HOVER_Z, KP_Z, KD_Z = 1.0, 12.0, 8.0    # 姿态环 PD 初值，落地后按实测调
RATE = 50                                # 控制频率 Hz（50Hz @ dt=0.002 → 每 40 步一控）
TOL = 0.05                               # ≤5cm 判分线


def build(pos=(0, 0, 0.05)):
    scene = lulusim.Scene()
    scene.add_ground()
    scene.add_quad(name="drone", pos=pos)
    return lulusim.Sim(scene)


def drone_state(sim, idx):
    """qpos 的 drone_free 7 维 → (pos(3), quat wxyz(4))，按 qpos_layout 命名寻址。"""
    q = sim.read_state().qpos
    p = q[idx:idx + 3]
    quat = q[idx + 3:idx + 7]           # 约定 qw 在前（qpos_layout 命名含 qw）
    return np.asarray(p, float), np.asarray(quat, float)


def euler_from_wxyz(quat):
    w, x, y, z = quat / np.linalg.norm(quat)
    roll = np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = np.arcsin(np.clip(2 * (w * y - z * x), -1, 1))
    yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return roll, pitch, yaw


def hover_ctrl(thrust, roll_e, pitch_e, k_roll=1.2, k_droll=0.25,
               k_pitch=1.2, k_dpitch=0.25):
    """自写姿态-高度解耦 PD（外部学生口径）→ 4 电机牛顿分配（X 布局文档公式）。

    t = [T·(1-r-px), T·(1+r-px), T·(1-r+px), T·(1+r+px)] 对应 t1..t4
    （正负号以 quad_platform.xml site 实测为准 —— N4 单电机激励校准）
    """
    corr_r = k_roll * roll_e + k_droll * 0.0     # 角速度项落地后从 qvel/差分补
    corr_p = k_pitch * pitch_e + k_dpitch * 0.0
    base = thrust
    return np.clip([base * (1 - corr_r - corr_p),
                    base * (1 + corr_r - corr_p),
                    base * (1 - corr_r + corr_p),
                    base * (1 + corr_r + corr_p)], 0.0, 6.0)


def probes(sim):
    """Q1~Q4 实测点 + 环境快照，全量打印供如实入报告。"""
    lay = sim.scene_message()["qpos_layout"]
    print("[Q3] qpos_layout:", lay)
    print("[Q4] physics_dt:", getattr(sim, "physics_dt", "N/A"))
    drone = sim.robot("drone")
    names = getattr(drone, "actuator_names", None)
    print("[Q1] actuator_names:", names)
    sm = sim.scene_message()
    print("[Q1] scene_message keys:", sorted(sm))
    print("[Q1] scene_message['ctrl']:", sm.get("ctrl"))
    print("[Q2] xfrc 首行样例:", np.asarray(sim.read_state().xfrc)[:1].tolist()
          if hasattr(sim.read_state(), "xfrc") else "N/A")
    return lay


def main():
    sim = build()
    lay = probes(sim)
    key = next((k for k in lay if k.endswith(".x") and "free" in k), None)
    if key is None:
        print("[T3'] 未找到 drone/quad free 段 —— 如实记 FAIL 候选")
        return False
    idx = lay.index(key)
    # TODO(落地 commit): 起飞状态机（满推近似悬停→爬升→悬停 1s 判分）
    # TODO: 航点段（target=(x,y,z) 语义实测：add_quad 即传 target？读资产确认）
    # TODO: N1 自由落体 / N2 clamp 可观测性 / N3 events 排空往返 / N4 mixer 方向
    # TODO: 平台悬停 helper 可用性对照（跑一次，不进判分）
    # TODO: live --preset quad + /health presets 含 quad 断言（钱端方演示页前置）
    #   —— 跑书（ab5d9a5 实测确认的口径）：
    #   隔离端口段自配（多 agent 共用回环，勿抢 8675/8676——归钱端方 8901 serve 子树）：
    #     LULUSIM_DIR=<检出根> LIVE_PRESETS=so101=8935,track=8936,quad=8937 PORT=8931 \
    #       node spike/demo/serve.mjs --with-live
    #     REAL_WS=ws://127.0.0.1:8935/ws VERIFY_PRESETS=so101,track,quad node spike/demo/verify_live.mjs
    #   文案断言判据（钱端方建议，别锚整句）：failed.why 含子串 "探测目录=" 与 "LULUSIM_DIR"；
    #   JSON 侧另有 lulusim_dir 结构化字段可直接等值断言（ab5d9a5 实测 /api/presets 已回显）。
    #   10048 纪律备案：绕开 serve 手起 lulusim.live 才可能撞占用；serve bind 前先探
    #   /health、已在跑标 by=external。quad 首帧时延单列对照 so101 临时 Sim 冷编译。
    print("[T3'] 骨架 v2：MuJoCo 真动力学口径就绪，待落地填充")
    return False


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
