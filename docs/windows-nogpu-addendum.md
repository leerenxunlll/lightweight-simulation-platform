# Windows + 无独显环境约束修订意见（架构论证补充件）

- 撰写人：高见远（研发与架构部）
- 日期：2026-12-29
- 任务：#4 环境约束核实与修订
- 关联文档：output/architecture-opinion.md（任务 #1）、PRD-SIM-001 v0.9
- 环境约束（李老板补充）：**当前开发环境为 Windows，无独立显卡（仅核显/无 GPU）**
- 状态：论证修订稿，未做本机实测；新增决策项均「待老板拍板」。

---

## 0. 一句话结论（先给判断）

**环境约束不动摇 MuJoCo 首选结论，反而强化了它**：物理步进与批量 API 是纯 CPU 路径（官方 Windows 原生支持）；被砍掉的 GPU 路线（Isaac/MJX/Warp GPU）恰好是备选方案的立身之本——无独显环境下 Isaac Sim 直接不可行。**真正受冲击的是 ROS 2 桥交付路径**（mujoco_ros2_control 官方开发环境仅 Linux），需要架构上把「Windows 侧 Python SDK 直连」升为一期主路径、ROS 2 桥改为 WSL2/Linux 侧可选交付。详见 §6 拍板项。

---

## 1. MuJoCo 4.2.x 在 Windows / 无独显下的支持核实

### 1.1 原生 Windows 支持等级：官方一等平台（已核实）

- 官方 Programming 文档原文：MuJoCo 是「a dynamic library compatible with **Windows, Linux and macOS**, which requires a processor with **AVX instructions**」；预编译库明确提供 **Windows (x86_64)** 版本（.zip，含 `simulate.exe`、`mujoco_studio.exe`、DLL、CMake 导出）。[W1]
- Python wheel：4.0 起 `mujoco` 为元包，核心绑定拆为 `mujoco-core`。**PyPI 实查 mujoco-core 4.2.0（2026-12-17 上传）提供 `win_amd64` wheel，覆盖 CPython 3.11–3.15（含 free-threading 变体）**；Linux/macOS 同步提供。即 `pip install mujoco` 在 Windows x64 上是官方预编译路径，无需本地编译。[W2][W3]
- 源码构建（如需改引擎）：Windows 需 VS2019+、Windows SDK ≥10.0.22000；官方注记「Windows 上用 Clang 构建性能优于 MSVC」。[W1]
- 硬件门槛：CPU 需支持 AVX 指令集（2011 年后 x86 CPU 普遍支持；**部署前用一次性检测确认客户/开发机 CPU**，极老 CPU 需源码关 AVX 构建）。[W1]
- 依赖注意：Windows 需 VC++ 运行库（社区高频坑，非官方文档承诺项，列为环境检查清单项）。[W4]

### 1.2 无独显下物理步进与批量 API：纯 CPU，不受影响（已核实）

- MuJoCo 引擎本体是纯 C 的 CPU 计算库，`mj_step`/求解器/传感器计算不依赖任何 GPU；渲染是独立模块（见 §1.3），不装渲染依赖也能跑物理——官方明确 `pip install mujoco-core`「depending only on numpy (**ideal for headless servers and RL training**)」。[W1][W3]
- **批量 API（`mujoco.batch`，3.17+）**：官方 Python 文档列出的限制全部是功能/并发层面的（Batch 对象不可多 Python 线程并发调用；sleep/IPC 模型须 persistent=True；物理回调须 ctypes C 函数；不与 mju_threadpool 组合），**无任何操作系统限制条款**；线程池由引擎 C/C++ 层实现（`mju_threadpool`），Windows 原生库同含该模块。结论：**Windows + 纯 CPU 下批量验证路径完整可用**。⚠️ 诚实标注：bit-exact 官方承诺此前基于 Linux 语境发布，「Windows 上任意线程数 bit-exact」未见官方按平台逐一声明，**须在选定基准机上实测确认后写入验收基线**（见 §5）。[W3][W5]
- 无独显对本方案核心业务（批量算法验证、确定性回归、SDK/API）**预计零影响**——这是本修订最重要的正面结论。

### 1.3 渲染 / viewer 在核显与 headless 下的可行性（已核实到源码级）

从官方源码 `python/mujoco/rendering/classic/gl_context.py` 直接核实后端矩阵 [W6]：

| MUJOCO_GL 取值 | 适用系统 | 说明 |
|---|---|---|
| `glfw`（默认） | 全平台 | 窗口渲染，需 OpenGL 上下文 |
| `wgl` | **仅 Windows** | Windows 原生离屏上下文（PBuffer 类） |
| `glx` / `egl` / `osmesa` | **仅 Linux** | EGL=GPU headless；OSMesa=纯软件 |
| `cgl` | 仅 macOS | — |

由此得出三条工程结论：

1. **核显跑 viewer 可行（预期）**：经典渲染器仅要求 **OpenGL 1.5**（官方 Programming 文档原文），Intel/AMD 核显驱动普遍支持到 OpenGL 4.x，交互查看器（GLFW）在核显上预期流畅（简单机器人场景多边形量小）。4.x 新增的 Filament 渲染器要求更高（现代 GL/Vulkan 级），核显下能否满帧**未实测，标注待验证**；不影响物理与 API。[W1]
2. **Windows 无窗口离屏渲染走 `MUJOCO_GL=wgl`**：这是官方源码明确的 Windows 离屏路径。**`egl`/`osmesa` 在 Windows 原生 Python 上不可用**（源码限定 Linux）——网上教程让你 Windows 设 `MUJOCO_GL=osmesa` 的说法与当前源码不符，不采信。注意 WGL 离屏通常仍需要一个 GL 设备（核显即可，无需独显）；纯无 GPU 服务器场景 Windows 原生无软件 GL 兜底，**该极端场景官方支持未核实**，如需覆盖建议放 WSL2/Linux（OSMesa）。[W6]
3. **相机传感器仿真**：平台一期若做 RGB-D 相机传感（经离屏渲染），核显 + WGL 可承载低分辨率/低频输出；高吞吐视觉批量仿真本来就不是我们一期范围（architecture-opinion §3 已声明），无独显不新增损失。

### 1.4 GPU 演进路线在本环境的处置

- MJX（JAX GPU/TPU）、MuJoCo Warp、Newton 的 CUDA 路径：**本环境不可用**。已核实 Warp 官方支持 CPU 执行（Windows wheel 含 CPU 后端，无 CUDA 也能初始化和跑 CPU 核函数）[W7]，即 Warp/Newton 系有 CPU 降级路径可用作**功能验证**，但无吞吐收益，不值得本期投入。
- **处置建议：L1 引擎适配层保留后端抽象接口（architecture-opinion §4.2 原设计），文档将 GPU 路线降级为「远期可选，需硬件投资」，一期不写任何 GPU 代码、不做 GPU 承诺。** PRD 拍板项 4（GPU 硬件投入）建议改为「本期不投入，触发条件：客户批量验证吞吐需求超出 CPU 基准机能力时再议」。

---

## 2. 关键风险点：ROS 2 桥在 Windows 的支持现状（已核实）

### 2.1 ROS 2 本体的 Windows 支持等级——比预想的好

- **Jazzy（LTS）**：Windows 10 (VS2019) amd64 为 **Tier 1**（官方 Release 页 + REP-2000 口径），提供 Windows 二进制 archive。[W8]
- **Lyrical（最新 LTS）**：Windows 11 (VS2022) amd64 为 **Tier 1 [a]**（archive 安装，无发行版包管理器集成）；注意 Lyrical 的 Tier 1 Ubuntu 是 26.04，Ubuntu 24.04 降为 Tier 3。[W9]
- 即 ROS 2 核心在 Windows 是官方支持平台，**不是**「ROS 2 不支持 Windows」。

### 2.2 但 mujoco_ros2_control 桥本身：官方开发环境仅 Linux（一手证据）

- 仓库 `pixi.toml` 原文：**`platforms = ["linux-aarch64", "linux-64"]`**，无 win-64；依赖 robostack-jazzy conda 通道、mold 链接器、bash 任务脚本。[W10]
- 包索引（index.ros.org）系统依赖含 `libglfw3-dev` 等 Linux 命名依赖；发行二进制走 `apt install ros-<distro>-mujoco-ros2-control`（Debian/Ubuntu 路径）。README 支持矩阵只按 ROS 发行版（Humble/Jazzy/Lyrical/Rolling）声明，**未声明 Windows 支持**；仓库内有无 Windows CI **未核实到**（未见 workflow 证据，按不支持处理）。[W11]
- **工程判定：按「Windows 原生构建不受官方支持」处理**。理论上 ROS 2 Windows Tier 1 + 源码改造可能打通，但那是我们替上游做移植，工作量与维护风险不可控，不建议承诺。

### 2.3 替代方案对比

| 方案 | 形态 | 优点 | 缺点/风险 | 建议 |
|---|---|---|---|---|
| A. 混合架构（推荐） | Windows 原生：平台内核 + Python SDK（主路径）；WSL2 Ubuntu：ROS 2 + mujoco_ros2_control 桥（可选交付），两侧经本机 TCP/gRPC/WebSocket 连接 | 不牺牲主路径性能与确定性；ROS 2 侧用官方支持的 Linux 环境；零硬件采购 | WSL2 网络需治理（见 §2.4）；跨环境实时性有损，ROS 2 实时模式抖动指标须单独标定；两套环境维护成本 | ✅ 一期采用 |
| B. 纯 Linux 开发机 | 购一台 Ubuntu 24.04 机器专跑 ROS 2 桥与 CI | 环境最干净，DDS/实时性无折损；CI 基准机顺带解决 | 需采购预算；当前 Windows 主力开发流程不变仍要维护双端 | 备选，与 A 不互斥（CI 机可与 B 合一） |
| C. ROS 2 桥延后/降级 | 一期只交付 Python SDK 直连，ROS 2 桥列二期 | 一期范围最小、风险最低 | 削弱「客户 Nav2/MoveIt2 无缝切换」卖点；若客户算法栈是 ROS 2 则不可接受 | 仅当老板确认客户不依赖 ROS 2 时可选 |

**推荐 A**：与 architecture-opinion 的分层设计天然兼容——L5 接入层的 ROS 2 桥本来就是独立进程，把它放进 WSL2 只是部署位置变化，L1–L4 内核与 SDK 全在 Windows 原生，不受影响。内核与桥之间**不用 DDS 跨环境通信**，改用我们自定义的锁步 RPC（TCP 本机回环），把 DDS 留在 WSL2 内部（见下）。

### 2.4 WSL2 无独显与网络/实时性注意点（社区证据为主，如实标注）

- **网络**：WSL2 默认 NAT 模式下 DDS 组播发现跨 Windows↔WSL2 基本不可用（多篇社区排障文一致结论）；缓解：①所有 ROS 2 节点收敛在 WSL2 内部 + `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`（或旧版 `ROS_LOCALHOST_ONLY=1`）；②Windows 11 22H2+ 可用 mirrored 网络模式改善（防火墙需放行）。**我们的混合架构刻意让跨环境流量只走自定义 TCP RPC，绕开 DDS 跨环境这一最大坑**。以上为社区实践证据，非微软/ROS 官方承诺，标注「社区经验，须 spike 验证」。[W12]
- **无独显**：WSL2 的 GPU 半虚拟化在无独显时仅核显经 Mesa/D3D12 路径（WSLg），3D 性能打折；ROS 2 桥本体是物理+话题转发，**不需要 GPU**；RViz2 可视化在核显 WSLg 下预期可用但帧率待验证；Gazebo 类重渲染不在我们链路内。物理计算在 WSL2 CPU 上原生速度（WSL2 是轻量 VM，CPU 近原生；具体折损未实测）。[W12]
- **实时性**：WSL2 非实时内核 + VM 调度 + NAT/虚拟网卡，**不适合承诺硬实时控制回路**；ROS 2 实时模式（墙钟同步）在 WSL2 的抖动分布必须实测标定后写入 NFR，不得沿用 Linux 裸机指标。锁步模式（我们主推的算法验证模式）不受墙钟影响，无此问题。[W12]
- **文件 IO**：源码与构建产物放 WSL2 ext4 内，勿放 /mnt/c（跨文件系统慢一个数量级，社区一致结论）。[W12]
- **休眠坑**：WSL2 空闲挂起唤醒后网络可能异常，CI/长驻服务需保活或启动前 `wsl --shutdown` 干净重启（社区经验）。[W12]

---

## 3. 无独显影响面清单（汇总）

| # | 影响面 | 影响判定 | 依据/处置 |
|---|---|---|---|
| 1 | CPU 物理步进、批量 API、确定性回归 | **无影响**（纯 CPU 路径，Windows 官方 wheel） | §1.1–1.2；bit-exact 在 Windows 基准机实测后落基线 |
| 2 | 交互 viewer / 模型调试 | 基本无影响（OpenGL 1.5 门槛低，核显足够）；Filament 新渲染器待验证 | §1.3 |
| 3 | 离屏渲染（相机传感） | 可用但受限：Windows 走 WGL（需核显 GL 上下文）；无软件 GL 兜底 | §1.3；低分辨率一期够用 |
| 4 | GPU 批量加速（MJX/Warp/Newton CUDA） | **本环境不可用**；Warp 有 CPU 降级但无吞吐收益 | §1.4；L1 保留接口预留，一期不投入 |
| 5 | Isaac Sim 备选路线 | **本环境直接不可行**（强依赖 NVIDIA RTX GPU）——备选实质出局，除非采购硬件 | 强化 MuJoCo 首选；architecture-opinion 备选项建议标注「需硬件前提」 |
| 6 | ROS 2 桥 | 受影响最大：桥官方仅 Linux；改混合架构（WSL2）或 Linux 机 | §2；待拍板 |
| 7 | 性能基准（PRD NFR-02 / 拍板项 4） | 须按无 GPU 现实修订：基准指标改为 **CPU env-steps/s（单机线程扩展曲线）**，删除/搁置 GPU 吞吐指标；基准机=指定规格的 Windows CPU 机（核数/内存/AVX 明确），CI 与之对齐 | §4 |
| 8 | 客户部署门槛 | **正面影响**：平台可跑在客户普通 Windows 办公机（无 GPU 要求），交付/私有化门槛显著低于 Isaac 系 | 可写进产品卖点 |

---

## 4. 性能基准机与 NFR-02 修订建议（供产品部并入 PRD v1.0）

1. **基准机定义改为**：Windows 10/11 x64、无独显、指定 CPU 型号/核数/内存（建议以现有开发机实测后锁规格）、Python 版本锁定、mujoco-core 版本锁定。所有吞吐/延迟指标注明该机规格。
2. **指标口径**：
   - 批量验证吞吐：env-steps/s @ nsim×nthread 扫描曲线（替代原 GPU 吞吐指标）；
   - 确定性：同机单线程 vs 多线程 bit-exact 断言（Windows 实测通过后生效）；
   - ROS 2 实时模式：墙钟抖动 P50/P99 在「WSL2 混合架构」下单独标定，与 Windows 原生锁步路径分开承诺；
   - 渲染类指标（若有）：标注「核显 + WGL、分辨率 X、频率 Y」前提。
3. **GPU 相关 NFR 一律移出 v1.0 承诺范围**，挂「远期可选（需硬件投资）」标签。
4. 拍板项 4（GPU 投入）建议改述为：「本期零 GPU 投入；当客户批量验证吞吐需求 > 基准机 CPU 能力时，再评估 GPU 采购或云 GPU 租用」——**待老板拍板**。

---

## 5. 测试与 CI 影响（供产品部转测试部）

1. **headless CI 双轨**：
   - **Windows 原生轨（主轨）**：物理确定性回归、批量 bit-exact、API 契约、解析解精度对标——全部不需要渲染，`mujoco-core` 即可，GitHub Actions `windows-latest` 或自托管 Windows runner 直接跑。涉及离屏渲染的用例设 `MUJOCO_GL=wgl`（自托管带核显机器；云 runner 无 GL 设备的可行性未核实，此类用例建议只在自托管机跑）。
   - **Linux 轨（WSL2 或 Linux CI 机）**：ROS 2 桥 launch_testing、mujoco_ros2_control 集成测试（上游本就 Linux-only）；无渲染用例可用 OSMesa 纯软件兜底（Linux 独有优势）。
2. **固定 runner 纪律强化**：bit-exact 承诺限同硬件/版本/编译选项（architecture-opinion R2），Windows 轨与 Linux/WSL2 轨**各自独立基线，禁止跨轨比对浮点结果**；跨轨只比对「指标级」结果（误差带内）。
3. **WSL2 专项冒烟集**：DDS 发现（LOCALHOST 范围）、跨环境 RPC 连通/断线重连、WSL 挂起唤醒恢复、时钟同步漂移——这些是混合架构新增故障面，须进 CI 或每日冒烟。
4. **新增环境检查脚本**（一次性 spike 交付）：AVX 支持检测、VC++ 运行库检测、GL 上下文创建（WGL）探测、mujoco-core 安装冒烟、批量 API 单/多线程 bit-exact 首测——**这是 PRD v1.0 批准后第一个工程动作，其结果回填 NFR 数字**。
5. 上游版本门禁不变：锁 mujoco 4.2.x 小版本；mujoco_ros2_control 锁 0.1.x + ROS 发行版（建议 Jazzy：Windows Tier 1 且桥官方支持、Ubuntu 24.04 Tier 1 与 WSL2 生态成熟；Lyrical 虽新但 Ubuntu 24.04 已降 Tier 3，WSL2 组合反而别扭——此建议基于 §2.1 支持矩阵）。

---

## 6. 结论与新增待老板拍板项

### 6.1 环境约束是否动摇 MuJoCo 首选？

**不动摇，且强化。** 论据：
- 核心业务（CPU 物理、批量验证、确定性、Python SDK）在 Windows 无独显下全链路官方支持，零妥协；
- 备选 Isaac 路线在无独显下直接不可行，MuJoCo 成为唯一无需硬件投资即可交付的第一梯队引擎；
- 受损项集中在 ROS 2 桥部署形态与 GPU 远期路线，均可用架构手段（混合架构 + L1 接口预留）隔离，不伤内核。

### 6.2 新增待老板拍板项

| # | 决策项 | 选项与推荐 |
|---|---|---|
| P1 | ROS 2 桥交付路径 | **推荐方案 A**（WSL2 混合架构，桥为可选交付组件）；方案 B（购 Linux 机）可与 A 叠加用于 CI；方案 C（桥延后到二期）仅当确认客户不依赖 ROS 2 |
| P2 | 是否购置 Linux 开发/CI 机 | 若预算允许推荐购置一台（同时解决 CI Linux 轨与基准机稳定性）；不购则 CI 用 WSL2 自托管 + 云 Linux runner，需接受维护成本 |
| P3 | NFR-02 与拍板项 4 修订 | 按 §4 改为 CPU 基准口径、GPU 零投入挂远期——需老板确认修订 |
| P4 | ROS 2 发行版选型 | 推荐 Jazzy（Windows/Ubuntu 24.04 双 Tier 1 + 桥官方支持）；若客户指定其他发行版再调整 |
| P5 | 客户最低硬件门槛口径 | 建议对外承诺「Windows 10/11 x64、支持 AVX 的 CPU、无需独立显卡」；精确最低配置待 spike 实测后定 |

### 6.3 诚实声明与未核实项清单

- 本文未在本机运行任何验证；所有「预期可用」项（核显 viewer、WGL 离屏、WSL2 RPC 时延、Windows bit-exact）均须 spike 实测后才可写入对客户的承诺。
- 明确未核实项：①mujoco_ros2_control 是否存在 Windows CI/社区移植（按不支持处理）；②Filament 渲染器在核显下的最低 GL/Vulkan 要求与帧率；③Windows 纯无 GPU（连核显都无）服务器上 WGL 离屏的可行性；④云 CI runner（无显示设备）上 WGL 上下文创建；⑤WSL2 CPU 物理计算相对裸机的具体折损比例。
- 社区来源（CSDN 排障文等）仅用于 WSL2 网络/坑位佐证，均标注「社区经验」，不作为官方承诺引用。

---

## 附：来源清单（2026-12-29 访问）

- [W1] MuJoCo 官方 Programming 文档（Windows/Linux/macOS 兼容、AVX 要求、预编译 Windows 库、OpenGL 1.5、MSVC/Clang 构建注记）：https://mujoco.readthedocs.io/en/latest/programming/index.html
- [W2] PyPI mujoco 4.2.0（元包，2026-12-16）：https://pypi.org/project/mujoco/#files
- [W3] PyPI mujoco-core 4.2.0（win_amd64 wheel，CPython 3.11–3.15 含 free-threading，2026-12-17）：https://pypi.org/project/mujoco-core/#files ；官方 Python 文档（包拆分、headless 推荐 mujoco-core、batch 限制条款）：https://mujoco.readthedocs.io/en/latest/python.html
- [W4] Windows 安装常见坑（VC++ 运行库等，社区经验）：https://d-robotics.csdn.net/6af55452e5f4ca4eff904e0a.html
- [W5] MuJoCo 3.17.0 批量 API 官方 Release：https://github.com/google-deepmind/mujoco/releases/tag/3.17.0
- [W6] MuJoCo 官方源码 gl_context.py（MUJOCO_GL 后端-操作系统矩阵：Windows=wgl，Linux=glx/egl/osmesa，macOS=cgl）：https://github.com/google-deepmind/mujoco/blob/main/python/mujoco/rendering/classic/gl_context.py
- [W7] NVIDIA Warp 平台支持（Windows/Linux wheel 含 CPU 执行；CUDA 需 NVIDIA GPU；纯 CPU 无 CUDA 依赖）：https://blog.gitcode.com/c4bb98cedc752196ba9acfaef4bddfab.html ；官方仓库：https://github.com/NVIDIA/warp
- [W8] ROS 2 Jazzy 官方 Release 页（Windows 10 VS2019 Tier 1）：https://docs.ros.org/en/ros2_documentation/kilted/Releases/Release-Jazzy-Jalisco.html
- [W9] ROS 2 Lyrical 官方支持平台页（Windows 11 VS2022 Tier 1 [a]；Ubuntu 26.04 Tier 1、24.04 Tier 3）：https://docs.ros.org/en/ros2_documentation/lyrical/Releases/lyrical/supported-platforms.html
- [W10] mujoco_ros2_control 官方仓库 pixi.toml（platforms = linux-aarch64 / linux-64，无 win-64）：https://github.com/ros-controls/mujoco_ros2_control/blob/main/pixi.toml
- [W11] mujoco_ros2_control ROS 包索引（Linux 系统依赖、apt 安装路径、发行版支持矩阵）：https://index.ros.org/p/mujoco_ros2_control/
- [W12] WSL2 + ROS 2 网络/DDS/渲染排障（社区经验，多篇交叉一致）：https://www.csdn.net/detail/webblog_15012051/112031 ；https://www.csdn.net/detail/webblog_53775607/87755 ；https://damodev.csdn.net/6ad87e1e49ed150a32d91935.html