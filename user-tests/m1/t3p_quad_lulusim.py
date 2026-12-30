# -*- coding: utf-8 -*-
"""T3' 四旋翼外部用户测试（lulusim 封装版，V1 派单第 3 件）——预研骨架。

依据艾皮安预告 API 面（2026-12-30 消息，落地 commit 为准）：
  scene = lulusim.Scene(); scene.add_ground()
  scene.add_quad(name="drone", pos=(0,0,z), mass=?, arm_length=?, max_thrust=?)
  sim = lulusim.Sim(scene)          # auto 路由 → SimpleCore
  sim.command("drone", "thrusts", t=[t1,t2,t3,t4])
  live: python -m lulusim.live --preset quad --port 8677
  demo 参考: examples/quad_hover.py（起飞→悬停→矩形航点）

外部学生口径（T1/T2/T3 同款纪律）：
  - 只用公开 API；自写悬停 PD（姿态+高度）；不调 demo 内部函数
  - 判分：起飞收敛 ≤5cm / 悬停最后 1s 稳态 ≤5cm / 航点 ≤5cm / 不碰障碍
  - 负向用例（统一测试总则）：
    ① 单电机激励读状态通道（若 SimpleCore 无 qfrc 通道 → 记录 API 缺口）
    ② 悬停失控注入（thrusts=0 → 应坠落而非 NaN/异常）
    ③ API-021a sanity：若 SimpleCore 路径未接 bounds 监测 → 负向必被检出
  - SimpleCore 与 MuJoCo 语义差异全部如实记录（T3 裸引擎版对照）

【预研已明确的问题（等落地实测）】
  Q1 add_quad 参数单位/mixer 约定是否可查询（B13 get_mixer 在 SimpleCore 侧？）
  Q2 sim.command("drone","thrusts") 的 t= 是 4 推力还是标量？饱和 clamp？
  Q3 state 通道：机体位姿从 read_state().qpos 读还是 scene_message？SimpleCore
     的 qpos_layout 是否含 drone 段？
  Q4 SimpleCore dt 与 MuJoCo 不同——控制增益可移植性（T3 裸引擎经验参照）

落地后：填充 CONTROL/测量段，跑通判分，缺陷报告延续 API-031+ 编号。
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

HOVER_Z, KP_Z, KD_Z = 1.0, 6.0, 4.0     # 初值，落地后按实测调
RATE = 50                                 # 控制频率 Hz（T3 裸引擎口径）


def build():
    scene = lulusim.Scene()
    scene.add_ground()
    scene.add_quad(name="drone", pos=(0, 0, 0.05))
    return lulusim.Sim(scene)


def main():
    sim = build()
    lay = sim.scene_message()["qpos_layout"]
    print("[T3'] qpos_layout:", lay)          # Q3 实测点
    print("[T3'] dt:", sim.physics_dt)         # Q4 实测点
    # TODO(落地后): 起飞→悬停→航点状态机 + 判分 + 负向用例
    return False


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
