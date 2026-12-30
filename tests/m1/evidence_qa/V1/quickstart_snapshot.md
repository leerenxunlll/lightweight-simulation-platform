# Quickstart · 三条机器人路径（arm / car / drone）

- **文档**：docs/quickstart.md · 产品与项目部 · 许清楚 · 2026-12-30（V1 首版）
- **前提**：已完成 README「第 1 步」安装（`pip install lulusim`，或预发布 wheel）。
- **诚实纪律**：**arm / car 两段代码在开发机（Win11 / Python 3.13 / mujoco 4.2.0 / 无独显）逐字跑通**，预期输出为真实采集值；**drone 段为 API 占位**（签名按艾皮安 2026-12-30 MuJoCo 真动力学改道后的口径，此前 SimpleCore 预告作废；**代码尚未入库、当前不可运行**，落地后回填实测输出——见 §3 顶部标注）。

---

## 1. arm · 机械臂抓方块（SO-101，MuJoCoCore）

四步工作流完整走一遍：建场景 → 放机器人 → 放物体 → 控制闭环，最后验证方块真的被抓离桌面。

```python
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
```

**预期输出**（本机实测）：

```text
home tcp: [0.207, 0.012, 0.41]
safe_descend: {'safe': True, 'blocked': True, 'target_reached': False}
cube z = 0.559 m（桌面 0.40）
```

要点：
- `blocked=True` 是**正确行为**——下探目标 0.44 被方块挡住，`safe_descend` 自动回退到最深无碰撞位形继续夹取，不是报错。
- 执行器名单可查：`sim.robot("arm").actuator_names` → `shoulder_pan / shoulder_lift / elbow_flex / wrist_flex / wrist_roll / gripper`。写错名字会得到**带可用名清单的报错**（不会静默）。
- 抓取接触动力学必须 MuJoCoCore；`sim.engine_name` 可确认路由结果。

---

## 2. car · 循迹小车（SimpleCore，闭环控制）

```python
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
```

**预期输出**（本机实测）：

```text
engine: simplecore | t = 12 s
car pos=(-0.68, 0.50) 距中心线 0.001 m
```

要点：
- 灰度语义：**黑线 0.0 / 白底 1.0**（理想二值，噪声由 `mount_sensor(..., noise_std=...)` 加）。
- 跑 12s ≈ 0.45m/s × 12s = 5.4m，接近一圈 7.14m——上面坐标即车已进上直线段。
- 录制回放一行加参：`sim.run(12.0, record="run1.simrec")`，之后 `lulusim.parse_simrec("run1.simrec")` 逐帧读回。

---

## 3. drone · 四旋翼悬停/航点（MuJoCoCore 真动力学）【占位——当前不可运行】

> ⚠️ **状态标注（诚实口径）**：`quad` 库内产品化由研发线（任务 #37）实施中，
> 截至本版 **`lulusim` 尚无 `Scene.add_quad`、`--preset quad` 未入库**（main 的 `PRESETS` 仍为 `("so101", "track")`，已核对 1f6310e/0c35721）。
> **路线更正（艾皮安 2026-12-30 通知，替代此前「SimpleCore 运动学」预告）**：quad 走 **MuJoCo 真动力学**
> （thruster 执行器 + 姿态可读，与外部视角 T3 实测 2.10cm 验收线同源）；`command(kind="thrusts")` 新命令**作废**，
> 控制复用契约 ARCH-RT-001 §3 现成的 `set_ctrl`——**live 协议不加新命令**。
> 落地后由产品部重跑并回填真实预期输出。M0 阶段四旋翼已在 `spike/showcase/quadrotor_demo.py` 实证（悬停 ±2.5cm）。

```python
# 【待 #37 落地后可运行——现在跑会 AttributeError】
import lulusim

scene = lulusim.Scene()
scene.add_quad("drone", pos=(0, 0, 0.5), target=(0, 0, 1.2))  # MuJoCo 真动力学资产（asset_id="quad"），auto 路由 MuJoCo
sim = lulusim.Sim(scene)

# 四转子推力，单位牛顿 N（每电机 ctrlrange 0..6N，超限自动 clamp）：
sim.robot("drone").set_ctrl({"t1": 1.5, "t2": 1.5, "t3": 1.5, "t4": 1.5})
# 悬停/航点闭环 helper 用法与预期输出：待合入后按 examples/quad_hover.py 实测回填
# 姿态/位置读取：read_state() 的 qpos 中 drone 段 7 维（命名见 sim.scene_message()["qpos_layout"]，勿裸切）
```

替代路径（现在就能体验无人机渲染）：
1. `python -m lulusim.live --preset so101`（机械臂场景先跑通实时链路）；
2. 四旋翼 M0 演示视频/页面见 `spike/showcase/`（`quadrotor_demo.py`，非 V1 客户路径，仅供内部演示）。

---

## 4. 实时 3D 页面（配合任意路径）

```bash
# 一条命令（前端 #42：探测/自动拉起 lulusim.live，页面自动发现 preset，退出带走子进程）
node spike/demo/serve.mjs --with-live
# 浏览器打开 http://127.0.0.1:8901/live.html —— 无需参数，自动连上在跑的仿真服务
```

> 【#42 合入 main 前的两步法】终端 1：`python -m lulusim.live --preset so101 --port 8675`；终端 2：`node spike/demo/serve.mjs`（不带 flag，live.html 默认连 8675）。
> 端口占用：页面端口用 `PORT=9002 node spike/demo/serve.mjs --with-live`（页面地址跟着 PORT 变）；**仿真后端端口（8675/8676）冲突用 `LIVE_PRESETS` 改**，如 `LIVE_PRESETS=so101=8775,track=8776 node spike/demo/serve.mjs --with-live`——本机其它服务占了 8675 时页面会连不上，就改这里。现状以前端分支 e33b931 为准。

- **可选场景**：preset 选择器提供 **so101 / track** 两个（quad 即将加入，届时产品部回填）。注意 **track 当前无 3D 几何体**——页面显示占位提示，小车位置与 5 通道灰度数值在传感器面板实时可见，这是设计行为不是 bug。
- **V1 页面边界**（如实告知）：可暂停/单步/倍速/重置 + 视角操作；**关节/轮速指令按钮 V1 不在页面上**——控制请走 Python API（本文 §1/§2）；paused 是全局态；每个 preset 一个服务进程。
- 首次启动 serve 会做预检：缺 GLB 机械臂显示不全，按提示补一次转换（三层提示都给同一补法，V1 不自动转换——分钟级任务不该藏在一条命令里）：
  `cd spike/asset-convert && python -m mjcf_convert ../../assets/vendor/robotstudio_so101 ./out_so101 --asset-id so101`（本机实测产出 17 个 GLB）。
- 服务端启动打印 `WS ws://127.0.0.1:8675/ws / HTTP .../health`——`/health` 返回 JSON（引擎/帧率/命令表），可脚本探活（判据：回包同时带 `ok` 与 `engine` 字段才算本平台的服务）。服务只监听 127.0.0.1（安全红线）。
- **多实例共存**：同一台机器多人/多进程各自起服务时，8675/8676 是共享资源——serve 探测到已在跑会标记 external **直接复用，不撞端口**；需要完全隔离就自定端口段：`LIVE_PRESETS=<自己的名单>`。
- 实测参考（前端线 2026-12-30）：真流页面 60 FPS、下行 ~59–60Hz、RTT 1–2ms；**外部隔离环境交叉复跑一致**（so101 open→scene 3ms/state 15ms、track 7/8ms，与前端同量级）。**视口为示意渲染，物理以引擎为准**。

### 4.1 环境适配（非标准布局/隔离检出的客户）

serve 默认探测：本仓库相邻目录的 lulusim 检出（`../lulu-wt-ai` 式布局），或已 pip 安装可用的 lulusim。**判据看横幅就行：serve 启动时两行 preset 都打 ✔ → 本节整段跳过；出现 ✗ 再按下面三个环境变量指路**：

```bash
# bash / Git Bash
LULUSIM_DIR=<lulusim仓库根> DEMO_GLB_DIR=<out_so101/glb目录> \
LIVE_PRESETS=so101=8675,track=8676 PORT=8901 \
node spike/demo/serve.mjs --with-live
```

```powershell
# PowerShell
$env:LULUSIM_DIR="<lulusim仓库根>"; $env:DEMO_GLB_DIR="<out_so101/glb目录>"
$env:LIVE_PRESETS="so101=8675,track=8676"; $env:PORT="8901"
node spike/demo/serve.mjs --with-live
```

- 探测顺序：`LULUSIM_PYTHON` → `python` → `py -3`；也可单独 `LULUSIM_PYTHON=<解释器路径>` 指定。
- 探测失败时（ab5d9a5 起）**不用查文档**：serve 启动横幅 ✗ 行与页面 `/api/presets` 的 `failed.why` 会直接写缺什么、往哪指、手动起法。

---

## 5. 出错了去哪查

| 症状 | 第一动作 |
|---|---|
| `NameNotFoundError ... 可用名：[...]` | 报错里就带可用名清单，照抄改正即可（执行器/传感器/site 名） |
| `CapabilityError` | 该内核不支持此任务（如 SimpleCore 抓取），换场景或按提示用 MuJoCoCore |
| live 页面连不上 | **先看 serve 启动横幅的 ✗ 行**——ab5d9a5 起它会直接写「缺什么、探测目录、往哪指、手动起法」（`/api/presets` 的 `failed.why` 同步给）；也可 `curl http://127.0.0.1:8675/health` 确认后端活着（回包需同时带 `ok`+`engine`）；活着仍连不上→多半 8675 被本机其它服务占，按 §4 用 `LIVE_PRESETS` 换后端端口；Origin 非回环会被拒（403 E_ORIGIN，安全红线；回环任意端口放行，PORT 换不影响） |
| 端口占用 | live 会给出友好报错非裸 traceback（280a696 起）；换 `--port` |
| 求解器告警刷屏 | 看 `solver_warning` 事件的 `threshold` 双值，对照 docs/m1-api-contract-checklist.md §2c |

维护：产品与项目部。代码变更后本文随 #38 复验——**每段预期输出必须是真实运行采集，禁止手改数字**。
