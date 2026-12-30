# -*- coding: utf-8 -*-
"""归因辅助：把 preset 的每步耗时拆到「引擎裸步进 / 平台层 / 取帧」三层。

**关键纪律：每一轮测量都用全新场景实例**（`new_sim()` 重建）。
原因：so101 场景里方块/机械臂会随步进沉降，接触约束数 ncon 一变，
单步成本就变——若在同一 sim 上连测 A→E，段间差异里混着状态漂移，
归因结论不可信（这是本脚本最容易做错、也最容易「测出假优化」的地方）。

段定义（B 与 D 的区别是本脚本的核心）：
  A 引擎裸步进      mujoco.mj_step / world.step 紧循环        → 物理上限
  B Sim.step(n) 批量 一次调用跑 n 步（离线跑局、批量步进形态）  → 平台层净开销
  D Sim.step(1) 逐步  每步一次 Python 调用                     → 纯每步调用开销
  C step(1)+snapshot  逐步 + 每步取帧                          → snapshot 净成本
  E live 形态 step(k)+snapshot  k=rate/(hz*dt)，服务真实节拍    → 对外 live 吞吐

用法：
    python spike/perf-baseline/attribute_rtf.py so101 --steps 10000
    python spike/perf-baseline/attribute_rtf.py track --hz 60 --rate 1
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def bench(repeats: int, n: int, setup):
    """setup() → 返回 (callable, teardown_label)。每轮全新场景，取 median。

    setup() 必须返回一个闭包，该闭包执行 n 个物理步（或 n 帧）。
    返回值是被测段实际推进的物理步数（用于换算 steps/s）。
    """
    vals = []
    for _ in range(repeats):
        run = setup()
        t0 = time.perf_counter()
        steps_done = run(n)
        dtw = time.perf_counter() - t0
        vals.append(steps_done / dtw)
    return statistics.median(vals), min(vals), max(vals)


def main() -> int:
    ap = argparse.ArgumentParser(description="RTF 损失分层归因")
    ap.add_argument("preset", nargs="?", default="so101")
    ap.add_argument("--steps", type=int, default=10000, help="A/B 段每轮物理步数")
    ap.add_argument("--small", type=int, default=3000, help="C/D/E 段每轮物理步数")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--hz", type=float, default=60.0)
    ap.add_argument("--rate", type=float, default=1.0)
    args = ap.parse_args()

    from lulusim.live import preset_scene
    from lulusim.sim import Sim

    def new_sim():
        s = Sim(preset_scene(args.preset), seed=0)
        return s

    probe = new_sim()
    eng = probe.engine_name
    dt = probe.physics_dt
    impl = probe._handle.impl
    if eng == "mujoco":
        print(f"preset={args.preset} engine={eng} dt={dt}s "
              f"nbody={impl.model.nbody} ngeom={impl.model.ngeom} "
              f"nu={impl.model.nu} nq={impl.model.nq} nmesh={impl.model.nmesh} "
              f"ncon@t0={int(impl.data.ncon)}")
    else:
        print(f"preset={args.preset} engine={eng} dt={dt}s simplecore")

    rows = {}

    # ---- A 引擎裸步进 ----
    if eng == "mujoco":
        import mujoco

        def setup_a():
            s = new_sim()
            m, d = s._handle.impl.model, s._handle.impl.data

            def run(n):
                for _ in range(n):
                    mujoco.mj_step(m, d)
                return n
            return run
        label_a = "A 引擎裸 mj_step"
    else:
        def setup_a():
            s = new_sim()
            w = s._handle.impl.world

            def run(n):
                for _ in range(n):
                    w.step(1)
                return n
            return run
        label_a = "A 引擎裸 world.step"

    a, a_lo, a_hi = bench(args.repeats, args.steps, setup_a)
    rows["A_raw"] = a
    print(f"{label_a:<24}: {a:>11,.0f} steps/s ({1e6/a:7.2f} µs/步)  "
          f"[轮间 {a_lo:,.0f}–{a_hi:,.0f}]")

    # ---- B Sim.step(n) 批量 ----
    def setup_b():
        s = new_sim()

        def run(n):
            s.step(n)
            return n
        return run

    b, b_lo, b_hi = bench(args.repeats, args.steps, setup_b)
    rows["B_batch"] = b
    print(f"{'B Sim.step(n) 批量':<24}: {b:>11,.0f} steps/s ({1e6/b:7.2f} µs/步)  "
          f"平台层开销 {a/b-1:+.1%}  [轮间 {b_lo:,.0f}–{b_hi:,.0f}]")

    # ---- D 逐步调用（先测 D 才能把 C 的劣化归给 snapshot） ----
    def setup_d():
        s = new_sim()

        def run(n):
            for _ in range(n):
                s.step(1)
            return n
        return run

    d, d_lo, d_hi = bench(args.repeats, args.small, setup_d)
    rows["D_one_by_one"] = d
    print(f"{'D Sim.step(1) 逐步':<24}: {d:>11,.0f} steps/s ({1e6/d:7.2f} µs/步)  "
          f"相对 B {d/b-1:+.1%} ← 每步 Python 调用开销")

    # ---- C 逐步 + 每步取帧 ----
    def setup_c():
        s = new_sim()

        def run(n):
            for _ in range(n):
                s.step(1)
                s.snapshot_with_diagnostics()
            return n
        return run

    c, c_lo, c_hi = bench(args.repeats, args.small, setup_c)
    rows["C_step_snapshot"] = c
    print(f"{'C step(1)+snapshot':<24}: {c:>11,.0f} steps/s ({1e6/c:7.2f} µs/步)  "
          f"相对 D {c/d-1:+.1%} ← snapshot 净成本")

    # ---- E live 服务真实形态：批量 step(k) + 每帧一次 snapshot ----
    k = max(1, int(round(args.rate / (args.hz * dt))))

    def setup_e():
        s = new_sim()

        def run(frames):
            for _ in range(frames):
                s.step(k)
                s.snapshot_with_diagnostics()
            return frames * k
        return run

    e, e_lo, e_hi = bench(args.repeats, max(200, args.small // k), setup_e)
    rows["E_live_form"] = e
    rows["E_steps_per_frame"] = k
    print(f"{'E live step(%d)+snap' % k:<24}: {e:>11,.0f} steps/s ({1e6/e:7.2f} µs/步)  "
          f"相对 B {e/b-1:+.1%} ← 对外 live 吞吐看这列")

    # ---- 纯 snapshot 成本与 payload（离线单列，便于分账） ----
    if eng == "mujoco":
        snap_us, payload = [], None
        for _ in range(args.repeats):
            s = new_sim()
            s.step(200)
            t0 = time.perf_counter()
            kk = 2000
            for _ in range(kk):
                msg = s.snapshot_with_diagnostics()
            snap_us.append((time.perf_counter() - t0) / kk * 1e6)
            payload = len(__import__("json").dumps(msg, ensure_ascii=False))
        rows["snapshot_us"] = round(statistics.median(snap_us), 2)
        rows["snapshot_payload_bytes"] = payload
        print(f"{'  └ 纯 snapshot/帧':<24}: {statistics.median(snap_us):11,.1f} µs"
              f"   payload {payload:,} 字节")
        print(f"  ncon 稳定后 = {int(new_sim()._handle.impl.data.ncon)}"
              f"（接触约束数＝求解器负载主要来源）")

    print()
    print(f"RTF 换算（1 物理步 = {dt*1000:.1f}ms 仿真时间）：")
    for key in ("A_raw", "B_batch", "D_one_by_one", "C_step_snapshot", "E_live_form"):
        v = rows[key]
        print(f"  {key:<14} {v*dt:8.1f}×")
    print("\n口径提醒：以上均在同一台机器同一时刻连测，后台负载会同时影响各段，"
          "段间**比值**比绝对值更可信；绝对值对外仍须引用带 background_load 的凭证。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
