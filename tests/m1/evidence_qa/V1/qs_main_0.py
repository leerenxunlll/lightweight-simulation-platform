import lulusim

# 1) 建场景：地面 + 0.4m 桌面 + SO-101（放桌面上，pose 是底座位置）
scene = lulusim.Scene()
scene.add_ground()
scene.add_table("desk", top_height=0.4)
scene.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
sim = lulusim.Sim(scene)

# 2) 查 home 位 TCP，把 4cm 方块放到它正下方的桌面上
arm = sim.robot("arm")
x, y = float(arm.get_tcp()[0]), float(arm.get_tcp()[1])
scene.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                 pos=(x, y, 0.42), mass=0.04)
sim = lulusim.Sim(scene)
arm = sim.robot("arm")

# 3) 抓：张开夹爪 → 安全下探（内置扫掠碰撞检查）→ 闭合 → 抬起
sim.command("arm", "ctrl", gripper=0.6)      # 正数张开 / 负数闭合（SO-101 口径）
sim.step(150)
r = arm.safe_descend((x, y, 0.44))           # 被方块挡住会回退到最深无碰撞位形
sim.command("arm", "ctrl", gripper=-0.1)
sim.step(250)
arm.servo_to_pose((x, y, 0.55), tol=0.01, timeout=5.0)
sim.step(150)

# 4) 验证：方块世界坐标 z 应大于桌面 0.40（离桌 = 抓到了）
names = [b["name"] for b in sim.scene_message()["bodies"]]
ci = next(i for i, n in enumerate(names) if "cube" in n)
print("home tcp:", [round(float(v), 3) for v in [x, y, 0.41]])
print("safe_descend:", {k: r[k] for k in ("safe", "blocked", "target_reached")})
print("cube z = %.3f m（桌面 0.40）" % float(sim.read_state().xfrc[ci][2]))
