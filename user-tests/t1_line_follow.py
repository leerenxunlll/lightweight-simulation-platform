# -*- coding: utf-8 -*-
"""T1 用户任务：循迹小车（对标电赛2024H简化版，候选清单 C1）。

外部参赛学生视角独立编写：自建赛道（非默认参数：直线1.6m+弯道R0.4m）、
放差速小车、读5路灰度、自写 PID 循迹跑完一圈。
仅参考 spike/simplecore/README.md 与 inspect 得到的函数签名，未读内核/demo 实现。

判分（自定）：
  - 完赛：沿赛道弧长进度累计 >= 一圈长度（用 Track.nearest_centerline_point 的 s 解缠绕）
  - 全程最大离线偏差 <= 半线宽 12.5mm（传感器排不丢线）
  - 不出界（World.out_of_bounds）
  - 上帝视角(centerline_distance/s)仅用于判分记录，控制律只用灰度读数。

用法：python user-tests/t1_line_follow.py [--noise 0.03 --seed 7]
退出码 0=PASS 1=FAIL
"""
import argparse
import csv
import math
import os
import sys

import numpy as np

# 【卡点 API-001】simplecore 无安装包/无 pyproject，外部用户只能 sys.path 注入仓库内部路径
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "spike", "simplecore"))
import simplecore as sc  # noqa: E402


def build_world(noise: float, seed: int):
    # 自建赛道：直线 1.6m、弯道 R0.4m、线宽 25mm。
    # 【卡点 API-002】bounds 不随赛道几何自动推导，必须手算否则出界误判。
    straight, radius = 1.6, 0.4
    hx, hy = straight / 2 + radius, radius
    track = sc.Track(straight_len=straight, radius=radius, line_width=0.025,
                     bounds=(-hx - 0.3, hx + 0.3, -hy - 0.3, hy + 0.3))
    world = sc.World(track, sc.WorldConfig(dt=0.005))
    # 起点放底部直线中点，航向 +x（README：闭环逆时针，底部直线沿 +x）
    car = sc.DiffDriveCar(sc.CarParams(), x=0.0, y=-radius, theta=0.0)
    world.add_car(car)
    sensors = sc.GraySensorArray(track, n=5, noise_std=noise, seed=seed)
    return world, track, car, sensors


def run(noise: float, seed: int, out_csv: str):
    world, track, car, sensors = build_world(noise, seed)
    lap = track.lap_length
    # 【卡点 API-003】无完赛/圈数判定 API：自己取 s 并解缠绕累计
    _, _, s_prev = track.nearest_centerline_point(car.x, car.y)
    progress = 0.0

    # ---- 自写 PID 循迹（控制 100Hz，物理 200Hz）----
    KP, KI, KD = 200.0, 40.0, 6.0   # 单位: (rad/s)/m 等，自行试凑（第二轮：首组55/1.5/2.5弯道稳态偏差34mm）
    V_CRUISE = 0.32                 # m/s
    base_w = V_CRUISE / car.p.wheel_radius
    integ, e_prev, u_prev = 0.0, 0.0, 0.0
    lateral = (np.arange(5) - 2.0) * car.p.sensor_spacing  # 左正右负(世界+y当theta=0)

    max_dev, lost_frames, t_finish = 0.0, 0, None
    rows = []
    ctrl_every = 2  # 200Hz 物理 / 100Hz 控制
    for k in range(int(60.0 / world.cfg.dt)):
        if k % ctrl_every == 0:
            g = sensors.read(car.sensor_positions(5))
            dark = 1.0 - g
            wsum = float(dark.sum())
            if wsum > 0.3:                       # 至少一路明显压线
                e = float(dark @ lateral) / wsum  # 线相对车体的横向偏差(m)，左正
                integ = np.clip(integ + e * 0.01, -0.05, 0.05)
                deriv = (e - e_prev) / 0.01
                u = KP * e + KI * integ + KD * deriv
                u = float(np.clip(u, -8.0, 8.0))
                e_prev, u_prev = e, u
                wl, wr = base_w - u, base_w + u   # u>0 线在左→左转
            else:
                # 丢线：沿最后偏差方向继续转 + 降速（自写策略，非 demo 的保持直行）
                lost_frames += 1
                u = float(np.clip(u_prev * 1.3, -9.0, 9.0))
                u_prev = u
                wl, wr = 0.5 * base_w - u, 0.5 * base_w + u
            car.set_wheel_speeds(wl, wr)
        world.step()

        # ---- 判分观测（上帝视角，不参与控制）----
        dev = track.centerline_distance(car.x, car.y)
        max_dev = max(max_dev, dev)
        _, _, s = track.nearest_centerline_point(car.x, car.y)
        ds = s - s_prev
        if ds < -lap / 2:
            ds += lap
        elif ds > lap / 2:
            ds -= lap
        progress += ds
        s_prev = s
        rows.append([world.time, car.x, car.y, car.theta, car.wl, car.wr,
                     dev, progress, lost_frames])
        if progress >= lap - 0.01 and t_finish is None:
            t_finish = world.time
            break

    os.makedirs(os.path.dirname(out_csv), exist_ok=True)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["t", "x", "y", "theta", "wl", "wr", "dev_m", "progress_m", "lost_cum"])
        w.writerows(rows)

    finished = t_finish is not None
    ok = finished and max_dev <= 0.0125 and not world.out_of_bounds
    print(f"[T1] noise={noise} seed={seed} 圈长={lap:.4f}m")
    print(f"[T1] 完赛={'YES t=%.2fs' % t_finish if finished else 'NO(60s超时)'} "
          f"进度={progress:.3f}m 最大离线偏差={max_dev*1000:.2f}mm "
          f"丢线帧={lost_frames} 出界={world.out_of_bounds}")
    print(f"[T1] 判定={'PASS' if ok else 'FAIL'}  轨迹已写 {out_csv}")
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--noise", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=os.path.join(HERE, "out", "t1_trajectory.csv"))
    a = ap.parse_args()
    sys.exit(0 if run(a.noise, a.seed, a.out) else 1)
