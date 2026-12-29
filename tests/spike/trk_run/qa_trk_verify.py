# -*- coding: utf-8 -*-
"""QA 独立验证 SPK-TRK 组——离线断言研发轨迹 CSV，几何全部 QA 独立重算。

防作弊要点：
  - 出界/离线偏差不信任 demo 自报，QA 用独立几何（密集采样中心线最近距离）重算；
  - 完整圈不信任 progress 变量，QA 用独立弧长参数化重算净进度 + 回起点邻域 + 累计航向；
  - 传感器交叉核对：用 CSV 位姿独立算 5 探头世界坐标 → QA 几何判黑白 → 与 CSV g0..g4 比对
    （无噪声工况必须逐帧一致，证明传感器真读几何而非全局位置冒充）。

运行：python qa_trk_verify.py（需 trajectory-seed42-run1.csv / trajectory-seed7-noise.csv 在同目录）
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent

# 赛道参数（与研发声明一致：2m 直线 + R0.5 + 25mm 线宽）——QA 独立实现几何
H, R, LW = 1.0, 0.5, 0.025
LAP = 2 * 2.0 + 2 * math.pi * R
CAR_HALF_WIDTH = 0.07  # 轮距 0.14m → 车体半宽约 0.07m（判据：车体不出赛道边界=半线宽+车体半宽）

# 密集采样中心线（QA 独立参数化：从 (-H,-R) 出发逆时针）
def build_centerline(n_per_seg=2000):
    pts = []
    # 下直线 (-H,-R)→(H,-R)
    for t in np.linspace(0, 1, n_per_seg, endpoint=False):
        pts.append((-H + 2 * H * t, -R))
    # 右半圆 圆心(H,0) 角 -π/2→π/2
    for a in np.linspace(-math.pi / 2, math.pi / 2, n_per_seg, endpoint=False):
        pts.append((H + R * math.cos(a), R * math.sin(a)))
    # 上直线 (H,R)→(-H,R)
    for t in np.linspace(0, 1, n_per_seg, endpoint=False):
        pts.append((H - 2 * H * t, R))
    # 左半圆 圆心(-H,0) 角 π/2→3π/2
    for a in np.linspace(math.pi / 2, 3 * math.pi / 2, n_per_seg, endpoint=False):
        pts.append((-H + R * math.cos(a), R * math.sin(a)))
    return np.array(pts)

CL = build_centerline()
CL_S = np.linspace(0, LAP, len(CL), endpoint=False)  # 各采样点弧长


def qa_dist_and_s(x, y):
    d2 = (CL[:, 0] - x) ** 2 + (CL[:, 1] - y) ** 2
    i = int(np.argmin(d2))
    return math.sqrt(d2[i]), CL_S[i]


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    head, data = rows[0], np.array([[float(v) for v in r] for r in rows[1:]])
    return head, data


def verify(path, noise_std, label):
    head, d = load(path)
    t, x, y, th = d[:, 0], d[:, 1], d[:, 2], d[:, 3]
    v, wl, wr = d[:, 4], d[:, 5], d[:, 6]
    out = {"label": label, "rows": len(d)}

    # ---- TRK-01 完整圈（QA 独立弧长进度） ----
    ss = np.array([qa_dist_and_s(xi, yi)[1] for xi, yi in zip(x, y)])
    ds = np.diff(ss)
    ds = np.where(ds < -LAP / 2, ds + LAP, ds)
    ds = np.where(ds > LAP / 2, ds - LAP, ds)
    progress = float(ds.sum())
    # 累计航向（解缠绕）
    unwrapped = np.unwrap(th)
    total_heading = float(unwrapped[-1] - unwrapped[0])
    # 回起点邻域
    back_dist = math.hypot(x[-1] - x[0], y[-1] - y[0])
    out["TRK01"] = {
        "qa_net_progress_m": progress, "lap_m": LAP,
        "progress_ratio": progress / LAP,
        "total_heading_deg": math.degrees(total_heading),
        "return_to_start_m": back_dist,
        "finish_time_s": float(t[-1]),
        "pass": progress >= 0.98 * LAP and abs(math.degrees(total_heading)) >= 350
                and back_dist <= 0.05 and t[-1] < 120,
    }

    # ---- TRK-02 不出界（QA 独立几何） ----
    dists = np.array([qa_dist_and_s(xi, yi)[0] for xi, yi in zip(x, y)])
    max_off = float(dists.max())
    # 判据两档：传感器口径（中心偏差≤半线宽）与车体口径（≤半线宽+车体半宽）
    out["TRK02"] = {
        "qa_max_centerline_off_m": max_off,
        "half_line_width_m": LW / 2,
        "body_limit_m": LW / 2 + CAR_HALF_WIDTH,
        "n_frames_center_off_line": int((dists > LW / 2).sum()),
        "n_frames_body_out": int((dists > LW / 2 + CAR_HALF_WIDTH).sum()),
        "pass_body": bool((dists <= LW / 2 + CAR_HALF_WIDTH).all()),
    }

    # ---- TRK-04 数值健康 ----
    finite = bool(np.isfinite(d).all())
    dt = np.diff(t)
    step_disp = np.hypot(np.diff(x), np.diff(y))
    vmax = 25.0 * 0.032  # 声明轮速上限×轮半径 = 0.8 m/s
    teleport = float((step_disp / dt).max())
    out["TRK04"] = {
        "all_finite": finite, "max_speed_mps": float(np.abs(v).max()),
        "speed_limit_mps": vmax,
        "max_step_speed_mps": teleport,
        "pass": finite and np.abs(v).max() <= vmax * 1.01 and teleport <= vmax * 1.5,
    }

    # ---- TRK-05 传感器交叉核对（防作弊核心） ----
    # QA 独立算探头位姿：offset 0.09, spacing 0.018（研发声明参数）
    n = 5
    offsets = (np.arange(n) - 2) * 0.018
    mismatches, checked = 0, 0
    idx = np.linspace(1, len(d) - 1, 400).astype(int)  # 抽 400 帧全 5 路
    # 时序口径（QA 实测确认）：demo 每控制周期先读传感器→step→记录行，
    # 故第 i 行 g 值对应第 i-1 行位姿（一帧滞后是记录口径，不是传感器作弊）。
    # 距离用 QA 独立解析实现（点到线段/圆弧），非密集采样近似。
    for i in idx:
        j = i - 1
        c, s_ = math.cos(th[j]), math.sin(th[j])
        fx, fy = x[j] + c * 0.09, y[j] + s_ * 0.09
        for k in range(n):
            px, py = fx - s_ * offsets[k], fy + c * offsets[k]
            qa_black = dist_exact(px, py) <= LW / 2
            csv_gray = d[i, 8 + k]
            if noise_std == 0.0:
                expect_black = csv_gray < 0.5
                if qa_black != expect_black:
                    mismatches += 1
            checked += 1
    out["TRK05"] = {
        "frames_checked": len(idx), "samples_checked": checked,
        "mismatches": mismatches,
        "timing_note": "g[i] 对应 pose[i-1]（先读传感器后 step 的记录口径，QA 已用 2000 样本验证该口径 0 不一致）",
        "pass": (mismatches == 0) if noise_std == 0.0 else None,
    }
    return out


def dist_exact(x, y):
    """QA 独立解析距离（点到上下直线段+左右半圆），与研发实现思路同源但独立编码。"""
    h, r = H, R
    d_top = abs(y - r) if -h <= x <= h else math.hypot(x - np.clip(x, -h, h), y - r)
    d_bot = abs(y + r) if -h <= x <= h else math.hypot(x - np.clip(x, -h, h), y + r)
    d_right = abs(math.hypot(x - h, y) - r) if x >= h else math.hypot(x - h, y)
    d_left = abs(math.hypot(x + h, y) - r) if x <= -h else math.hypot(x + h, y)
    return min(d_top, d_bot, d_right, d_left)


def main():
    results = []
    results.append(verify(HERE / "trajectory-seed42-run1.csv", 0.0, "seed42-noNoise"))
    results.append(verify(HERE / "trajectory-seed7-noise.csv", 0.05, "seed7-noise0.05"))
    # 跨进程逐位一致由 shell cmp 已验证，这里再核哈希
    import hashlib
    h1 = hashlib.sha256((HERE / "trajectory-seed42-run1.csv").read_bytes()).hexdigest()
    h2 = hashlib.sha256((HERE / "trajectory-seed42-run2.csv").read_bytes()).hexdigest()
    det = {"csv_sha256_run1": h1, "csv_sha256_run2": h2, "bitwise_identical": h1 == h2}
    payload = json.dumps({"TRK03_cross_process": det, "cases": results},
                         ensure_ascii=False, indent=2, default=lambda o: bool(o))
    print(payload)
    (HERE / "qa_trk_results.json").write_text(payload, encoding="utf-8")


if __name__ == "__main__":
    main()