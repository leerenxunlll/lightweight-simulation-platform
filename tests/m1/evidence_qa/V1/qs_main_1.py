import numpy as np
import lulusim

# 1) 建场景：默认圆角矩形赛道（直线 2.0m、半径 0.5m、线宽 2.5cm）
#    起点放下直线左端、车头朝 +x（逆时针跑圈）
scene = lulusim.Scene()
scene.add_track()
scene.add_car("car", x=-1.0, y=-0.5, yaw=0.0)
scene.mount_sensor("gray", "g", owner="car", n=5)   # 5 通道灰度阵
sim = lulusim.Sim(scene)

# 2) 100Hz 闭环：灰度加权质心误差 → 差速 P 控制
weights = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
base, kp = 14.0, 60.0        # 基础轮速 rad/s（≈0.45 m/s）/ 增益
for _ in range(2400):        # 12 秒仿真
    g = np.asarray(sim.read_sensor("g"), dtype=float)
    dark = 1.0 - g           # 黑线→1，白底→0
    e = float(weights @ dark) / float(dark.sum()) if dark.sum() > 1e-6 else 0.0
    sim.command("car", "wheels", wl=base - kp * e, wr=base + kp * e)
    sim.step(1)

# 3) 验证：读车体位置，报离中心线距离
from lulusim.backends.simplecore.track import Track   # 仅演示量测；工程内可自算
x, y = sim.read_state().xfrc[1][:2]                    # bodies 声明序：world, car
print("engine:", sim.engine_name, "| t = %.0f s" % sim.time)
print("car pos=(%.2f, %.2f) 距中心线 %.3f m" % (x, y, Track().centerline_distance(float(x), float(y))))
