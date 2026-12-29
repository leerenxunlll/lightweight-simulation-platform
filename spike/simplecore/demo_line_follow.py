# -*- coding: utf-8 -*-
"""M0 spike② demo：5 路灰度 P 控制循迹，跑完整一圈，输出轨迹与完成时间。

运行：python spike/simplecore/demo_line_follow.py [--seed 42] [--noise 0.0]
输出：spike/simplecore/out/trajectory.csv（t,x,y,theta,v,wl,wr,s,gray[0..4]）
      stdout 打印完成时间/圈长/均速/最大离线偏差/确定性哈希。

控制：传感器加权质心误差 e = Σ(w_i·(1-gray_i))/Σ(1-gray_i)，
      差速修正 wl = base - Kp·e，wr = base + Kp·e（e>0 线在左→左转）。
圈数判定：中心线弧长进度 s 从起点累积，正向净增 ≥ 一圈周长即完赛。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from simplecore import (DiffDriveCar, CarParams, World, WorldConfig,
                        GraySensorArray, rounded_rect_track, CAPABILITIES)

OUT_DIR = Path(__file__).parent / "out"


def run(seed: int = 42, noise: float = 0.0, record: bool = True) -> dict:
    track = rounded_rect_track()
    world = World(track, WorldConfig(dt=0.005))
    # 起点：下直线左端 (-h, -r)，朝 +x（逆时针）
    car = world.add_car(DiffDriveCar(CarParams(), x=-track.half_straight,
                                     y=-track.radius, theta=0.0))
    sensors = GraySensorArray(track, n=5, noise_std=noise, seed=seed)

    # P 控制参数（轮角速度域）
    kp = 60.0          # rad/s per 单位归一化误差
    base = 14.0        # 基础轮速 rad/s ≈ 0.45 m/s
    weights = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])  # 左负右正

    dt_ctrl = 0.01     # 控制周期 10ms（100Hz），物理 200Hz
    steps_per_ctrl = int(round(dt_ctrl / world.cfg.dt))
    max_time = 120.0

    # 圈数判定状态
    _, _, s_prev = track.nearest_centerline_point(car.x, car.y)
    progress = 0.0
    lap = track.lap_length
    rows = []
    max_off = 0.0
    lost_frames = 0
    finished = False
    t_finish = None

    wall0 = time.perf_counter()
    while world.time < max_time:
        vals = sensors.read(car.sensor_positions(5))
        darkness = 1.0 - vals
        total = float(darkness.sum())
        if total > 1e-6:
            e = float(weights @ darkness) / total   # >0 线偏右
            lost_frames = 0
        else:
            lost_frames += 1
            e = 0.0   # 丢线保持直行（M0 简单策略；搜索策略 M1+）
        car.set_wheel_speeds(base - kp * e, base + kp * e)
        world.step(steps_per_ctrl)

        off = track.centerline_distance(car.x, car.y)
        max_off = max(max_off, off)
        _, _, s = track.nearest_centerline_point(car.x, car.y)
        ds = s - s_prev
        if ds < -lap / 2:
            ds += lap
        elif ds > lap / 2:
            ds -= lap
        progress += ds
        s_prev = s

        if record:
            rows.append([world.time, car.x, car.y, car.theta, car.speed,
                         car.wl, car.wr, s, *vals])
        if progress >= lap and world.time > 5.0:
            finished = True
            t_finish = world.time
            break
    wall = time.perf_counter() - wall0

    # 轨迹哈希（确定性证据）：只哈希物理状态（t,x,y,theta,v,wl,wr,s），
    # 不含 record 标志本身；两次运行必须同为 record=True 才可比。
    h = hashlib.sha256()
    for row in rows:
        h.update(np.asarray(row[:8], dtype=np.float64).tobytes())

    result = {
        "finished": finished, "finish_time_s": t_finish,
        "lap_length_m": lap,
        "avg_speed_mps": lap / t_finish if t_finish else None,
        "max_offline_m": max_off, "lost_frames": lost_frames,
        "out_of_bounds": world.out_of_bounds,
        "sim_steps": int(round(world.time / world.cfg.dt)),
        "wall_seconds": wall, "trajectory_sha256": h.hexdigest(),
        "seed": seed, "noise_std": noise,
    }
    if record:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        csv_path = OUT_DIR / "trajectory.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["t", "x", "y", "theta", "v", "wl", "wr", "s",
                        "g0", "g1", "g2", "g3", "g4"])
            w.writerows(rows)
        result["csv"] = str(csv_path)
        result["csv_rows"] = len(rows)
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--noise", type=float, default=0.0)
    args = ap.parse_args()

    print(f"SimpleCore 能力声明: {CAPABILITIES}")
    r1 = run(seed=args.seed, noise=args.noise, record=True)
    print("\n=== 第一次运行 ===")
    for k, v in r1.items():
        print(f"  {k}: {v}")

    # 同种子第二次运行：确定性验证（同口径 record=True）
    r2 = run(seed=args.seed, noise=args.noise, record=True)
    same = r1["trajectory_sha256"] == r2["trajectory_sha256"]
    print(f"\n=== 确定性复跑 ===\n  两次轨迹 SHA-256 逐位一致: {same}")

    ok = r1["finished"] and not r1["out_of_bounds"] and same
    print(f"\n结论: {'PASS - 完整一圈跑通，轨迹可复现' if ok else 'FAIL - 见上方数据'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())