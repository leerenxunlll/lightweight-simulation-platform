# -*- coding: utf-8 -*-
"""quickstart 实测凭证脚本：在干净 wheel venv 内跑 §1 arm + §3 quad 原样代码。

用法（由 smoke_install 之后手动跑）：
  .venv_smoke/Scripts/python scripts/qs_verify.py
输出原样贴给 team-lead / 许清楚（V1 交付物 D4 quickstart 的真实回填值）。
"""
import time

import lulusim

print("lulusim", lulusim.__version__, "from", lulusim.__file__)

# ---------------- §1 arm（quickstart 原文，逐字） ----------------
scene = lulusim.Scene()
scene.add_ground()
scene.add_table("desk", top_height=0.4)
scene.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
sim = lulusim.Sim(scene)

arm = sim.robot("arm")
x, y = float(arm.get_tcp()[0]), float(arm.get_tcp()[1])
scene.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                 pos=(x, y, 0.42), mass=0.04)
sim = lulusim.Sim(scene)
arm = sim.robot("arm")

sim.command("arm", "ctrl", gripper=0.6)
sim.step(150)
r = arm.safe_descend((x, y, 0.44))
sim.command("arm", "ctrl", gripper=-0.1)
sim.step(250)
arm.servo_to_pose((x, y, 0.55), tol=0.01, timeout=5.0)
sim.step(150)

names = [b["name"] for b in sim.scene_message()["bodies"]]
ci = next(i for i, n in enumerate(names) if "cube" in n)
print("[arm] home tcp:", [round(float(v), 3) for v in [x, y, 0.41]])
print("[arm] safe_descend:", {k: r[k] for k in ("safe", "blocked", "target_reached")})
print("[arm] cube z = %.3f m（桌面 0.40）" % float(sim.read_state().xfrc[ci][2]))

# ---------------- §3 quad（修正版可跑代码，惯用式口径） ----------------
from lulusim.tasks import QuadController

t0 = time.perf_counter()
scene = lulusim.Scene()
scene.add_ground()
scene.add_quad("drone", pos=(0, 0, 0))
sim = lulusim.Sim(scene)
drone = sim.robot("drone")
qc = QuadController(drone)
z0 = drone.get_pose()["pos"][2]
for _ in range(1500):
    qc.step(target=(0.0, 0.0, z0 + 0.5))
    sim.step(4)
wall = time.perf_counter() - t0
pos = drone.get_pose()["pos"]
quat = drone.get_pose()["quat"]
print("[quad] engine:", sim.engine_name, "sim_time=%.2fs" % sim.time)
print("[quad] hover pos:", [round(v, 3) for v in pos],
      "quat:", [round(v, 4) for v in quat])
print("[quad] err vs target(0,0,%.2f): %.4f m" % (z0 + 0.5, abs(pos[2] - (z0 + 0.5))))
print("[quad] wall %.2fs -> RTF~%.0fx (dev machine single read, 对外数字以苏算子凭证为准)"
      % (wall, sim.time / wall))
