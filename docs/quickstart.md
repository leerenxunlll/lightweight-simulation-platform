# Quickstart · 三条机器人路径（arm / car / drone）

- **文档**：docs/quickstart.md · 产品与项目部 · 许清楚 · 2026-12-30（V1 首版）
- **前提**：已完成 README「第 1 步」安装（`pip install lulusim`，或预发布 wheel）。**§1/§2/§3 三段文档代码装包即可运行**；标出仓库路径的入口（本文 §4 的 `node spike/demo/serve.mjs`、§3 的 `python examples/quad_hover.py`）**需源码 clone**——这些目录不随 wheel 分发。
- **诚实纪律**：**arm / car / drone 三段代码均逐字跑通**，预期输出为真实采集值（开发机 Win11 / Python 3.13 / mujoco 4.2.0 / 无独显；drone 段在 quad 合入 main（13adaa2）后已于 main 复跑，与隔离检出实测逐字一致）。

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

## 3. drone · 四旋翼悬停/航点（MuJoCoCore 真动力学）

> **状态**：已合入 main（`13adaa2`；`tests_lulusim/test_quad.py` 12 例全绿，main 复跑本节代码逐字一致）。路线为 MuJoCo 真动力学（thruster + 姿态可读；此前 SimpleCore 运动学预告作废）。**外部实测锚点**：悬停 5s 最大偏差 2.42cm、矩形三航点误差 0.50/0.42/0.50cm、正常工况 solver_warning=0、单电机悬停推力 ≈2.011N（机体 0.82kg，ctrlrange 0..6N 硬 clamp）。

```python
import lulusim
from lulusim.tasks import QuadController   # 悬停/航点闭环 helper——学生不手写 PID

scene = lulusim.Scene()
scene.add_quad("drone", pos=(0, 0, 0))     # MuJoCo 真动力学资产（asset_id="quad"，dt=0.002s）
sim = lulusim.Sim(scene)                   # auto 路由 → mujoco（查 sim.engine_name）
qc = QuadController(sim.robot("drone"))

# 飞一个 1.2m×1.0m 矩形 + 定点悬停（目标由 controller.step 给，add_quad 无 target 参数；
# 每段 750 次 × 4 步 × dt0.002s ≈ 6s 驻留，让闭环收敛后再切下一航点）
for target in [(0, 0, 1.0)] * 750 + [(1.2, 0, 1.0)] * 750 + [(1.2, 1.0, 1.0)] * 750:
    qc.step(target)
    sim.step(4)                            # 125Hz 外环 / 500Hz 物理

print("engine:", sim.engine_name, "| t = %.1f s" % sim.time)
print("pos =", [round(float(v), 3) for v in sim.robot("drone").get_pose()["pos"]])
# 到位误差自算（quad_hover.py 同款）：
import numpy as np
print("err(cm) =", round(float(np.linalg.norm(
    np.array(sim.robot("drone").get_pose()["pos"]) - np.array((1.2, 1.0, 1.0)))) * 100, 2))
```

**预期输出**（main 环境逐字实测 2026-12-30；浮点环境下 pos 第三分量 1.003–1.004 属正常收敛尾）：

```text
engine: mujoco | t = 18.0 s
pos = [1.2, 1.004, 1.0]
err(cm) = 0.42
```

**平台自带 demo 一条命令**（含起飞/悬停/三航点全序列 + 自动判据打印；**源码 clone 内可用**，examples/ 不随 wheel 分发——装包用户用上方代码块即可）：

```bash
python examples/quad_hover.py
```

**预期输出**（main 环境实测，与隔离检出逐字一致 2026-12-30）：

```text
[scene] engine=mujoco dt=0.002s mass=0.82kg hover=2.011N/电机
[fly]   起飞爬升       target=(0.0, 0.0, 1.0) → pos=[0.    0.    1.024] err=2.42cm t=4.0s
[fly]   定点悬停       target=(0.0, 0.0, 1.0) → pos=[0.    0.    1.001] err=0.08cm t=9.0s
[fly]   航点1        target=(1.2, 0.0, 1.0) → pos=[ 1.205 -0.     1.   ] err=0.50cm t=15.0s
[fly]   航点2        target=(1.2, 1.0, 1.0) → pos=[1.2   1.004 1.   ] err=0.42cm t=21.0s
[fly]   航点3        target=(0.0, 1.0, 1.0) → pos=[-0.005  1.     1.   ] err=0.50cm t=27.0s
[check] 悬停 5s 最大高度偏差 2.42cm（AC-H1 ±5cm） → PASS
[check] 航点到位误差 ['0.50cm', '0.42cm', '0.50cm']（<2cm） → PASS
[check] solver_warning 条数 0（循环收，排空式通道） → PASS
[perf ]  27.0s 仿真 / 1.38s 墙钟（RTF≈20x，含外环回调；苏算子口径 engine_tick_ms 另测）
[out]   ALL PASS
```

要点：
- **高度口径（外部实测第一坑，必记）**：`add_quad(pos=…)` 的 `pos` 是**放置点（脚底）**，不是机体中心——资产内置 +0.06m 抬升，放 (0,0,0) 后机体中心 z=0.06（静置沉降实测：裸地面 ≈0.05、起降坪顶 ≈0.054）。悬停/航点高度**以 `get_pose()["pos"][2]` 现值为准**；若要用放置点推算，**加 0.06**。惯用式（main 实测爬升到位误差 0.0cm）：

  ```python
  pos = sim.robot("drone").get_pose()["pos"]        # 取现值最保险
  qc.step((0.0, 0.0, pos[2] + 0.5))                 # 相对现值爬升 0.5m
  ```

- **推力单位牛顿 N**：不想用 helper 也可直接 `sim.robot("drone").set_ctrl({"t1":2.0,"t2":2.0,"t3":2.0,"t4":2.0})`（每电机 0..6N，超限静默 clamp 不发事件——终裁口径见契约 ARCH-RT-001 v0.1.4 §2.2，读 `state.ctrl`/`get_ctrl()` 回显生效值对账；悬停≈2.01N/电机，820g 机体）。
- **姿态/位置可读**：`read_state()` 的 qpos 中 drone 段 7 维——命名从 `sim.scene_message()["qpos_layout"]` 读（`<joint>.x/y/z/qw/qx/qy/qz`），勿裸切下标。
- **混控可查询**：`qc.verify_against()` 返回执行器名单 / 4×4 混控矩阵 / 参数 / 质量 / 悬停前馈——符号约定不用猜（V1 查询面即此，`get_mixer` 不承诺）。
- **实时看飞行**：`python -m lulusim.live --preset quad`（8677），或直接用下面的 §4 一条命令——serve 缺省已含三选（so101/track/quad，main 6d743e7），页面选择器出 quad 选项。
- 简化模型口径：室内低速、无风扰、桨盘示意——不承诺与真机气动一致（见 RELEASE-NOTES 边界）。

---

## 4. 实时 3D 页面（配合任意路径）

```bash
# 一条命令（探测/自动拉起 lulusim.live，页面自动发现 preset，退出带走子进程）——已在 main
node spike/demo/serve.mjs --with-live
# 浏览器打开 http://127.0.0.1:8901/live.html —— 无需参数，自动连上在跑的仿真服务
```

> 启动横幅判据：**三行 preset（so101/track/quad）全 ✔** = 一切正常（含「外部进程已在跑→标 external 直接复用」）；出现 **✗** → 看 §4.1。
> 页面端口占用：`PORT=9002 node spike/demo/serve.mjs --with-live`（页面地址跟着 PORT 变）；**仿真后端端口（8675/8676/8677）冲突用 `LIVE_PRESETS` 改**，如 `LIVE_PRESETS=so101=8775,track=8776,quad=8777 node spike/demo/serve.mjs --with-live`。

- **可选场景**：preset 选择器提供 **so101（机械臂）/ track（小车）/ quad（无人机）** 三个（serve 缺省 `so101=8675,track=8676,quad=8677`，main 6d743e7 起三选）。首帧实测参考（main 入库凭证 `spike/demo/results/live_report.json`，verify_live 三选全量 **36/36 PASS**，13:09Z 终验轮）：so101 scene/state 2/16ms、track 1/3ms、quad 3/158ms（**quad 该值即冷进程一次性开销，热后 14ms**——194/158→14ms 属冷编译监控项，非缺陷）。注意 **track 当前无 3D 几何体**——页面显示占位提示，小车位置与 5 通道灰度数值在传感器面板实时可见，这是设计行为不是 bug；quad 为全 primitive 渲染（零 GLB 依赖）。
- **V1 页面边界**（如实告知）：可暂停/单步/倍速/重置 + 视角操作；**关节/轮速/无人机推力指令按钮 V1 不在页面上**——控制请走 Python API（本文 §1/§2/§3）；**paused/rate 为服务进程级全局态**（跨连接保留，契约 ARCH-RT-001 v0.1.3 §5.1 裁决；`reset` 不清 paused/rate，只复位物理态；页面按服务端真值校准显示）；每个 preset 一个服务进程；暂停期间服务端不推帧（靠 status 心跳同步）。
- 首次启动 serve 会做预检：缺 GLB 机械臂显示不全，按提示补一次转换（三层提示都给同一补法，V1 不自动转换——分钟级任务不该藏在一条命令里）：
  `cd spike/asset-convert && python -m mjcf_convert ../../assets/vendor/robotstudio_so101 ./out_so101 --asset-id so101`（本机实测产出 17 个 GLB）。
- 服务端启动打印 `WS ws://127.0.0.1:8675/ws / HTTP .../health`——`/health` 返回 JSON（引擎/帧率/命令表），可脚本探活（判据：回包同时带 `ok` 与 `engine` 字段才算本平台的服务）。服务只监听 127.0.0.1（安全红线）。
- **多实例共存**：同一台机器多人/多进程各自起服务时，8675/8676/8677 是共享资源——serve 探测到已在跑会标记 external **直接复用，不撞端口**；需要完全隔离就自定端口段：`LIVE_PRESETS=<自己的名单>`。
- 实测参考（前端线 2026-12-30）：真流页面 60 FPS、下行 ~59–60Hz、RTT 1–2ms；**外部隔离环境交叉复跑一致**（so101 open→scene 3ms/state 15ms、track 7/8ms，与前端同量级）。**视口为示意渲染，物理以引擎为准**。

### 4.1 环境适配（非标准布局/隔离检出的客户）

serve 默认探测：本仓库相邻目录的 lulusim 检出（`../lulu-wt-ai` 式布局），或已 pip 安装可用的 lulusim。**判据看横幅就行：serve 启动时三行 preset（so101/track/quad）都打 ✔ → 本节整段跳过；出现 ✗ 再按下面三个环境变量指路**：

```bash
# bash / Git Bash
LULUSIM_DIR=<lulusim仓库根> DEMO_GLB_DIR=<out_so101/glb目录> \
LIVE_PRESETS=so101=8675,track=8676,quad=8677 PORT=8901 \
node spike/demo/serve.mjs --with-live
```

```powershell
# PowerShell
$env:LULUSIM_DIR="<lulusim仓库根>"; $env:DEMO_GLB_DIR="<out_so101/glb目录>"
$env:LIVE_PRESETS="so101=8675,track=8676,quad=8677"; $env:PORT="8901"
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
| `lulusim.__version__` 与预期不符 | 多半是在 lulusim **源码目录里跑**——当前目录的源码会遮蔽已安装的 wheel；切到自己的项目目录再跑（自查：`python -c "import lulusim; print(lulusim.__file__)"` 应落在 site-packages） |
| 求解器告警刷屏 | 看 `solver_warning` 事件的 `threshold` 双值，对照 docs/m1-api-contract-checklist.md §2c |

维护：产品与项目部。代码变更后本文随 #38 复验——**每段预期输出必须是真实运行采集，禁止手改数字**。
