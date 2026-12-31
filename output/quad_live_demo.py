# -*- coding: utf-8 -*-
"""一次性老板演示脚本（不入仓、不提交）：
把 QuadController 飞控挂到 LiveServer 的节拍步进上，1:1 实时循环飞矩形航线。
跑法: python output/quad_live_demo.py   端口 8677，配合 live.html?preset=quad
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lulusim
from lulusim.live import LiveServer, preset_scene
from lulusim.tasks.quad import QuadController

# 循环航段：(target xyz, 持续秒)
SEGMENTS = [
    ((0.0, 0.0, 1.0), 4.0),   # 起飞爬升
    ((0.0, 0.0, 1.0), 4.0),   # 定点悬停
    ((1.2, 0.0, 1.0), 6.0),   # 航点1
    ((1.2, 1.0, 1.0), 6.0),   # 航点2
    ((0.0, 1.0, 1.0), 6.0),   # 航点3
    ((0.0, 0.0, 1.0), 6.0),   # 返悬停点（下一轮再爬一圈）
]
CYCLE = sum(d for _, d in SEGMENTS)


class FlyingSim:
    """代理：LiveServer 节拍每调 step(n)，先推进飞控目标再步进物理。"""

    def __init__(self, sim, qc):
        self._sim = sim
        self._qc = qc
        self._t0 = None

    def __getattr__(self, name):
        return getattr(self._sim, name)

    def step(self, n: int):
        st = self._sim.read_state().sim_time
        if self._t0 is None:
            self._t0 = st
        phase = (st - self._t0) % CYCLE
        acc = 0.0
        target = SEGMENTS[-1][0]
        for tgt, dur in SEGMENTS:
            acc += dur
            if phase < acc:
                target = tgt
                break
        for _ in range(int(n)):
            self._qc.step(target)
            self._sim.step(1)


def main() -> int:
    sim = lulusim.Sim(preset_scene("quad"))
    drone = sim.robot("drone")
    qc = QuadController(drone)
    flying = FlyingSim(sim, qc)
    srv = LiveServer(flying, port=8677).start()
    print(f"[demo] live at {srv.url} / {srv.health_url}")
    print(f"[demo] 循环航线周期 {CYCLE:.0f}s：起飞→悬停→矩形三航点→返场")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        srv.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
