# -*- coding: utf-8 -*-
"""重出 a3 真样例 `out/m1a_simrec_samples/*.simrec`（协议 v1.0.1：revision 初值=1）。

背景：旧三份是 revision=0 的旧产物（协议 v1.0.1 §2.1 裁决 revision 初值=1、恒 ≥1
后，钱端方 `verify_a3_samples.mjs` 按 `>=1` 校验 → 旧件被 E_REVISION 拒收 4 项 FAIL）。
本脚本用当前代码重出同形样例（状态数/seq 跳号口径保持与消费端 EXPECT 一致）：

  - `mujoco_clean.simrec`          34 帧（seq 3,6,…,99 + 末帧 100；步进 3 降采样）
  - `mujoco_solver_warning.simrec`  2 帧（seq 2 / 12；12 条 solver_warning 内嵌）
  - `simplecore_track.simrec`      27 帧（seq 1..27，逐物理步；seqGaps=0）

运行：python scripts/make_a3_samples.py [--out DIR]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:          # 从仓库根直接跑（不要求已 pip install）
    sys.path.insert(0, str(_ROOT))

import lulusim


def make_mujoco_clean(out_dir: Path) -> Path:
    """so101 臂 + 地面 + 方块；肩设 0.3；0.5s 采 34 帧（每 3 物理步 1 帧）。"""
    s = lulusim.Scene("m1a_clean")
    s.add_ground()
    s.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))
    s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                 pos=(0.45, 0.35, 0.02))
    s.mount_sensor("framepos", "tcp", owner="arm", site="tcp")
    s.mount_sensor("touch", "cube_touch", owner="cube")
    sim = lulusim.Sim(s)
    sim.robot("arm").set_ctrl({"shoulder_pan": 0.3})
    # hz=66.67 → stride=round(1/hz/dt)=3 → 帧 seq=3,6,…,99 再补末帧 100（共 34）
    return sim.run(seconds=0.5, record=out_dir / "mujoco_clean.simrec",
                   hz=1.0 / (3 * sim.physics_dt))


def make_mujoco_solver_warning(out_dir: Path) -> Path:
    """地面 + 悬空方块；注入 x 初速度 120m/s → 每步必报 solver_warning（12 步）。"""
    s = lulusim.Scene("m1a_solver_warning")
    s.add_ground()
    s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02), pos=(0.0, 0.0, 0.5))
    sim = lulusim.Sim(s)
    path = out_dir / "mujoco_solver_warning.simrec"
    sim.start_record(path)
    # 注入初速度（sanity 速度/位移路径的等价注入，同 tests_lulusim/test_b5_api021a.py）
    import mujoco
    m, d = sim._handle.impl.model, sim._handle.impl.data
    j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "cube_free")
    da = int(m.jnt_dofadr[j])
    d.qvel[da:da + 3] = [120.0, 0.0, 0.0]
    sim.step(2)                      # → seq 2（events 2 条）
    sim.step(10)                     # → seq 12（再 10 条，共 12）
    return sim.stop_record()


def make_simplecore_track(out_dir: Path) -> Path:
    """SimpleCore 赛道 + 小车 + 灰度 5 路；轮速 10/12；逐物理步采 27 帧。"""
    s = lulusim.Scene("m1a_track")
    s.add_track()
    s.add_car("c")
    s.mount_sensor("gray", "g", owner="c", n=5)
    sim = lulusim.Sim(s)
    sim.command("c", "wheels", wl=10.0, wr=12.0)
    path = out_dir / "simplecore_track.simrec"
    sim.start_record(path)
    for _ in range(27):
        sim.step(1)                  # seq 1..27（逐物理步，seqGaps=0）
    return sim.stop_record()


def main(argv=None) -> int:
    here = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description="重出 a3 真样例（revision=1）")
    ap.add_argument("--out", default=str(here / "out" / "m1a_simrec_samples"))
    a = ap.parse_args(argv)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for fn in (make_mujoco_clean, make_mujoco_solver_warning,
               make_simplecore_track):
        p = fn(out_dir)
        print(f"[make_a3_samples] {p.name}: {p.stat().st_size} bytes")
    print(f"[make_a3_samples] 完成 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
