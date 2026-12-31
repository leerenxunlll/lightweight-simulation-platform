# lulusim · 噜噜轻量化机器人竞赛仿真平台

> 面向电赛 / 机械臂赛 / 智能小车赛师生的**专业轻量化仿真平台**：
> **Python 代码 API + 3D 可视化 + 机械臂/小车/无人机三类机器人**。纯 Windows 可跑、无独显（核显）即可。
> 出品：噜噜创新创业有限公司。

**当前版本：v0.1.0（M1 库形态，alpha）** —— 本 README 面向「拿到手就要用」的用户；
发布说明与已知限制见 [docs/RELEASE-NOTES-v0.1.0.md](docs/RELEASE-NOTES-v0.1.0.md)，完整上手路径见 [docs/quickstart.md](docs/quickstart.md)。

---

## 三步上手

### 第 1 步 · 安装（pip）

需要 **Python 3.11+**（Windows / Linux 均可，推荐 Windows；无需 WSL2 / 虚拟机 / 独显）。

```bash
# V1 正式版发布后（PyPI）：
pip install lulusim

# 当前预发布（v0.1.0b0，尚未上架 PyPI）：在仓库根构建并安装 wheel
python scripts/build_wheel.py
pip install dist/lulusim-0.1.0b0-py3-none-any.whl
```

安装会自动带上 `mujoco==4.2.0` 与 `numpy`（版本锁定口径）。想要实时 3D 页面就装可选依赖：

```bash
pip install "lulusim[realtime]"   # 即 +websockets；预发布阶段 pip install "dist/*.whl[realtime]"
```

### 第 2 步 · 三行代码，跑通内置场景

```python
import lulusim
from lulusim.live import preset_scene     # 内置演示场景：so101（机械臂抓方块）/ track（小车循迹）
sim = lulusim.Sim(preset_scene("so101"))
sim.run(10.0)
print("engine:", sim.engine_name, "| t = %.1f s" % sim.time)
```

预期输出（本机实测，无需任何配置；浮点累加下 t 为 10.00…0x 量级属正常）：

```text
engine: mujoco | t = 10.0 s
```

引擎自动路由：机械臂/无人机（真动力学）走 MuJoCoCore，小车运动学走 SimpleCore（查 `sim.engine_name`）。
四条典型路径——**小车循迹 / 机械臂抓放 / 无人机悬停 / 实时 3D 页面**——见 [docs/quickstart.md](docs/quickstart.md)。

### 第 3 步 · 开实时 3D 页面（浏览器渲染，核显可跑）

```bash
# 一条命令（需本机有 node：探测/自动拉起 lulusim.live，页面自动发现 preset，退出带走子进程）
node spike/demo/serve.mjs --with-live
# 浏览器打开 http://127.0.0.1:8901/live.html —— 无需任何参数，页面自动连上在跑的仿真服务
```

> 已在 main（一条命令主体 c9f4ad6；三选缺省 6d743e7，verify_live 真服务三选全量 **36/36 PASS** + 隔离复跑一致）；本仓库根目录跑即可。
> serve 启动横幅三行 preset（so101/track/quad）全 ✔ = 一切正常；出 ✗ 看 quickstart §4.1 排障。端口占用改 `PORT=9002`。

可选 preset：**so101（机械臂）/ track（小车）/ quad（无人机，13adaa2 已合入 main）**，缺省即三选（8675/8676/8677）；track 场景当前无 3D 几何体（页面有占位提示与灰度传感器面板），quad 全 primitive 渲染零 GLB 依赖。服务只监听 127.0.0.1（安全红线，不对外网）。
页面上可以：旋转/缩放/平移视角、暂停/单步/倍速/重置，与回放页（index.html）顶栏互链——
全部经 WebSocket 回传仿真内核，**视口为示意渲染，物理以引擎为准**（前端实测：真流 60 FPS / 下行 ~59–60Hz / RTT 1–2ms，外部隔离环境交叉复跑一致）。

---

## 这个库能做什么（v0.1.0 实测口径）

| 能力 | 一句话 | 依据 |
|---|---|---|
| 四步工作流 | 建场景 → 放机器人 → 挂传感器 → 跑控制闭环 | `lulusim.Scene` / `Sim` API（FR-23） |
| 双内核 | SimpleCore（运动学，快）+ MuJoCoCore（接触/抓取），缺能力显式报错不静默 | `sim.engine_name` / capabilities |
| 真实臂资产开箱即用 | SO-101 / UR5e / xArm7 / rebot DevArm 随包分发（含各自 LICENSE） | `assets/vendor/manifest.json` |
| 任务原语 | `fk / ik / servo_to_pose / safe_descend / wait_until_reached`（限位感知、内置扫掠碰撞检查） | `tests_lulusim/test_b5_*.py` |
| 四旋翼真动力学 | `Scene.add_quad` + `lulusim.tasks.QuadController`（悬停/航点闭环 helper，推力单位 N）；demo `python examples/quad_hover.py`（源码 clone 内） | `tests_lulusim/test_quad.py` 12 例（main 13adaa2，悬停 2.42cm/航点 ≤0.50cm 实测） |
| 录制回放 | `sim.run(t, record="x.simrec")` → `lulusim.parse_simrec()` 逐帧读回 | 快照协议 v1.0-frozen |
| 确定性 | 同机同版本同内核同种子 → 状态逐位可复现（SHA-256 比对，16 黄金场景） | `tests/determinism/REPORT.md` |
| 实时可视化 | WS 推帧 + 浏览器 3D 页面（alpha） | `python -m lulusim.live` |

## 明确不能做什么（V1 不做，别踩）

- **没有桌面软件**——双击即开的 GUI 是 M2 交付，V1 只有 Python 库 + 浏览器实时页面；
- **没有积木/图形化编程**——已拍板移除，唯一编程入口是 Python API；
- **不做 sim2real**——不把仿真控制器直接烧到真机、不承诺与特定真机一致；不仿 MCU/电路/电磁；
- **SimpleCore 不做接触动力学**——抓取/码垛必须 MuJoCoCore，缺能力会明确报错；
- **不承诺双引擎结果一致**——评分只在同内核内比较。

## 文档索引

| 文档 | 内容 |
|---|---|
| [docs/quickstart.md](docs/quickstart.md) | 三条机器人路径（arm/car/drone）最小可跑代码 + 预期输出 |
| [docs/RELEASE-NOTES-v0.1.0.md](docs/RELEASE-NOTES-v0.1.0.md) | 能力清单 / 不支持清单 / 已知限制（诚实列表） |
| [docs/m1-api-contract-checklist.md](docs/m1-api-contract-checklist.md) | M1 API 契约（B1–B14 / API 编号权威表） |
| [docs/state-snapshot-protocol.md](docs/state-snapshot-protocol.md) | 快照协议（scene/state/events 消息格式） |
| [docs/m1-wbs.md](docs/m1-wbs.md) | M1 排期 WBS |
| [docs/PRD-simulation-platform.md](docs/PRD-simulation-platform.md) | PRD（产品与项目部维护） |

## 开发规范（对本仓库贡献者）

1. 所有代码必须上传本仓库；`main` 保持随时可演示，开发走 `dev/<姓名>` 或 `feat/*` 分支。
2. 提交信息 Conventional Commits（`feat:` / `fix:` / `docs:` / `test:` / `chore:`），中文描述。
3. 入库纪律：源码/方案文档/资产源文件（含独立 LICENSE）入库；运行生成物、`dist/`、`lulusim/assets/`（构建产物）、`.workbuddy/`、凭据不入库（见 `.gitignore`）。
4. 诚实纪律：未实测不得声称「已完成/可上线」；性能结论必须有基准数据；对外文档中的每条命令都要真实可跑。

---

*维护：产品与项目部 · 许清楚（用户文档面）；技术事实以研发与架构部 main 实现为准，口径冲突时以代码 + QA 验收报告为准并回报修订本文。*
