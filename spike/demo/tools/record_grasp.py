# -*- coding: utf-8 -*-
"""演示录制：so101 抓方块 → 抬起 → 搬运转向 → 下放 → 松爪 → 抬离。

用真实 lulusim 物理仿真（MuJoCo 后端）跑出完整动作，逐物理步落 .simrec，
再由 a4 适配层（spike/snap-adapter）的视口逐帧回放 —— 3D 里每个零件的姿态
直接来自 .simrec 的 xfrc（刚体世界位姿），没有任何手工关键帧动画。

产物：
  fixtures/grasp.simrec        录制文件（JSONL：首行 scene，后续 1080 行 state）
  fixtures/grasp.phases.json   动作阶段表（录制脚本的控制序列，供时间轴分段）

运行：
  python tools/record_grasp.py
  （lulusim 路径默认取 C:/Users/XUN/WorkBuddy/lulu-wt-ai，可用环境变量 LULUSIM_PATH 覆盖）

注意：lulusim 当前的录制出口 scene.assets 为空（艾皮安 assets 出口待落），
录制后需再跑 tools/bridge_assets.py 补 assets 表（演示侧桥接，非协议口径）。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
OUT_DIR = os.path.join(DEMO, "fixtures")

LULUSIM_PATH = os.environ.get("LULUSIM_PATH", "C:/Users/XUN/WorkBuddy/lulu-wt-ai")
if LULUSIM_PATH not in sys.path:
    sys.path.insert(0, LULUSIM_PATH)

import lulusim  # noqa: E402
import numpy as np  # noqa: E402

os.makedirs(OUT_DIR, exist_ok=True)
OUT = os.path.join(OUT_DIR, "grasp.simrec")


def main():
    # 先建场景拿 TCP（方块放在 TCP 正下方）
    s0 = lulusim.Scene()
    s0.add_ground()
    s0.add_table(top_height=0.4)
    s0.place_robot("so101", "arm", pose=(0, 0, 0.4))
    sim0 = lulusim.Sim(s0)
    tcp = sim0.robot("arm").get_tcp()
    print("tcp home:", np.round(tcp, 4))

    s = lulusim.Scene()
    s.add_ground()
    s.add_table(top_height=0.4)
    s.place_robot("so101", "arm", pose=(0, 0, 0.4))
    s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                 pos=(float(tcp[0]), float(tcp[1]), 0.42))

    sim = lulusim.Sim(s)
    arm = sim.robot("arm")
    dt = sim._backend_dt()

    phases = []
    seq = [0]

    def run(name, n, ctrl=None):
        """逐物理步录制（seq 连续无跳号，回放按 sim_time 调度）。"""
        if ctrl:
            arm.set_ctrl(ctrl)
        for _ in range(n):
            sim.step(1)
        seq[0] += n
        st = sim.snapshot()
        tcp_now, cube_now = np.round(arm.get_tcp(), 3), np.round(st["xfrc"][-7:-4], 3)
        phases.append({
            "name": name, "steps": n,
            "seq_from": seq[0] - n + 1, "seq_to": seq[0],
            "t_from": round((seq[0] - n) * dt, 6), "t_to": round(seq[0] * dt, 6),
        })
        print(f"{name:<8} tcp {tcp_now} cube {cube_now}")

    sim.start_record(OUT)
    run("静置", 30)
    run("张开夹爪", 90, {"gripper": 1.0})
    run("闭合抓取", 150, {"gripper": 0.0})
    run("抬起", 180, {"shoulder_lift": -0.85})
    run("搬运转向", 180, {"shoulder_pan": 0.5})
    run("下放", 180, {"shoulder_lift": 0.0, "shoulder_pan": 0.5})
    run("松开", 120, {"gripper": 1.0})
    run("抬起离开", 150, {"shoulder_lift": -0.85})
    path = sim.stop_record()
    print("recorded:", path, "bytes:", os.path.getsize(path), "phases:", len(phases))

    meta = {
        "source": "grasp.simrec",
        "engine": sim.engine_name,
        "engine_version": sim.engine_version,
        "dt_s": dt,
        "steps_total": seq[0],
        "note": "阶段切分来自录制脚本的控制序列（不是从帧数据反推）；点阶段仅跳时刻",
        "phases": phases,
    }
    with open(os.path.join(OUT_DIR, "grasp.phases.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("phases ->", os.path.join(OUT_DIR, "grasp.phases.json"))


if __name__ == "__main__":
    main()
