# -*- coding: utf-8 -*-
"""quad_hover.py — lulusim 四旋翼：起飞 → 定点悬停 → 矩形航点（V1 D2 demo）。

跑法::

    python examples/quad_hover.py            # 打印轨迹判定数字（~5 秒）
    python examples/quad_hover.py --live     # 同时起实时服务（ws://127.0.0.1:8677/ws）

API 面（与单测 test_quad.py 同源，冻结契约字段）：
  - `Scene.add_quad("drone")`：MuJoCo 真动力学资产（assets/quad_platform.xml）；
  - `lulusim.tasks.QuadController(robot)`：级联 PID 外环（零引擎 import；
    混控矩阵/增益可查询 `verify_against()`，参数与资产一致才有效）；
  - 推力单位 N，每电机 0..6N 超限 clamp（G6）；悬停前馈 mg/4≈2.011N；
  - 姿态可读：`robot.get_pose()`（quat [qw,qx,qy,qz]）/ `get_twist()`。

判定（真实输出，非硬编码）：悬停 5s 最大高度偏差 < 5cm（AC-H1）；
每航点到位误差 < 2cm；全流程 solver_warning == 0（events 循环收，排空式
通道口径见 docs/l5-api-draft.md）。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

import lulusim
from lulusim.live import preset_scene
from lulusim.tasks.quad import QuadController

TAKEOFF_Z = 1.0
HOVER_SECONDS = 5.0
# 矩形航线（绕开场地中心），最后返悬停点——与 preset 航点柱 wp1..wp3 对齐
RECTANGLE = [(1.2, 0.0, TAKEOFF_Z), (1.2, 1.0, TAKEOFF_Z), (0.0, 1.0, TAKEOFF_Z)]
OUTER_HZ_STRIDE = 4          # 外环频率 = 每 4 物理步（dt=0.002 → 125Hz）


def main() -> int:
    live = "--live" in sys.argv
    sim = lulusim.Sim(preset_scene("quad"))
    drone = sim.robot("drone")
    qc = QuadController(drone)
    mix = qc.verify_against()
    print(f"[scene] engine={sim.engine_name} dt={sim.physics_dt}s "
          f"mass={qc.mass:.2f}kg hover={mix['hover_thrust_per_motor']:.3f}N/电机")

    if live:                                   # pragma: no cover
        from lulusim.live import LiveServer
        srv = LiveServer(sim, port=8677).start()
        print(f"[live]  {srv.url}\n[live]  {srv.health_url}")

    events: list[dict] = []
    wall0 = time.perf_counter()

    def fly(target, seconds, *, record=False, label=""):
        n = int(seconds / (sim.physics_dt * OUTER_HZ_STRIDE))
        for i in range(n):
            qc.step(target, record_hover=record)
            sim.step(OUTER_HZ_STRIDE)
            events.extend(sim.read_state().events)
        p = np.array(drone.get_pose()["pos"])
        err = float(np.linalg.norm(p - np.asarray(target)))
        print(f"[fly]   {label:<10s} target={tuple(round(v, 2) for v in target)}"
              f" → pos={np.round(p, 3)} err={err * 100:.2f}cm"
              f" t={sim.read_state().sim_time:.1f}s")
        return err

    fly((0.0, 0.0, TAKEOFF_Z), 4.0, label="起飞爬升")
    fly((0.0, 0.0, TAKEOFF_Z), HOVER_SECONDS, record=True, label="定点悬停")
    errs = [fly(w, 6.0, label=f"航点{i + 1}") for i, w in enumerate(RECTANGLE)]
    wall = time.perf_counter() - wall0

    hov = np.array(qc.hover_z_errors)
    hover_ok = hov.max() < 0.05
    wp_ok = all(e < 0.02 for e in errs)
    warn = [e for e in events if e.get("kind") == "solver_warning"]
    print(f"[check] 悬停 5s 最大高度偏差 {hov.max() * 100:.2f}cm（AC-H1 ±5cm）"
          f" → {'PASS' if hover_ok else 'FAIL'}")
    print(f"[check] 航点到位误差 {[f'{e * 100:.2f}cm' for e in errs]}（<2cm）"
          f" → {'PASS' if wp_ok else 'FAIL'}")
    print(f"[check] solver_warning 条数 {len(warn)}（循环收，排空式通道）"
          f" → {'PASS' if not warn else 'FAIL'}")
    sim_s = sim.read_state().sim_time
    print(f"[perf ]  {sim_s:.1f}s 仿真 / {wall:.2f}s 墙钟（RTF≈{sim_s / max(wall, 1e-9):.0f}x，"
          f"含外环回调；苏算子口径 engine_tick_ms 另测）")

    if live:                                   # pragma: no cover
        print("[live]  Ctrl+C 退出（悬停点保持最后指令态）")
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        srv.stop()
    ok = hover_ok and wp_ok and not warn
    print(f"[out]   {'ALL PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
