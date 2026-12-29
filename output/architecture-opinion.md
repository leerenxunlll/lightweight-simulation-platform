# 噜噜机械仿真平台 — 架构与物理引擎选型论证意见（评审稿）

- 撰写人：高见远（研发与架构部）
- 日期：2026-12-29
- 任务：#1 架构与物理引擎对比意见（含「模块化 vs 集成」结论）
- 状态：**方案论证稿。本阶段未写生产代码、未做基准实测；最终技术选型与商用许可事项均「待老板拍板」。**

---

## 0. 需求理解与硬约束对齐

老板原始需求：一个机械仿真平台，覆盖**机械臂、轮式小车、无人机**，用途为①客户算法验证、②真机部署前仿真测试。硬性约束：

1. **同一个平台、同一种物理引擎**——三类机器人不得各用一套引擎；
2. **必须提供可用的代码 API**（客户要写代码接入，不是只有 GUI）；
3. **测试要求高**——平台自身质量与仿真结果可信度都要可验证。

由此推出三条设计底线（贯穿全文）：

- 引擎必须同时具备：高精度关节/接触动力学（机械臂）、可扩展的轮胎-地面力模型（小车）、可施加旋翼推力与气动力的外力接口（无人机）；
- 确定性可复现是「算法验证」业务的命门，必须作为一等公民设计；
- 三类机器人共享一个物理内核，差异（轮胎、旋翼、传感器）以**插件模块**表达，而不是三套独立仿真器。

---

## 1. 候选引擎现状核实（2026-12-29 联网核实）

> 核实纪律：以下版本号与特性均来自当日可访问的公开来源，来源链接附后；未核实到的点明确标注「未核实」。第三方汇编站（growbotics 等）的信息尽量与官方源交叉验证，仍存疑的已标注。

### 1.1 MuJoCo（Google DeepMind）

- **版本**：4.2.0（2026-12-16 发布），4.1.0（2026-12-01）、4.0.1（2026-11-11）、4.0.0（2026-11-06）。已从官方 changelog 直接核实。[S1]
- **许可证**：Apache-2.0（代码），商用允许；文档 CC-BY-4.0。官方仓库明示。[S2]
- **接触/关节**：广义坐标多体动力学 + 软约束接触求解器，机器人接触任务事实标准之一；4.0 引入 speculative contacts（防高速薄物体穿透）、4.2 引入 capstan 摩擦、IPC 柔性接触转正。[S1]
- **批量并行**：3.17.0（2026-10-22）新增官方批量 API（C 层 `mjbatch` / Python `mujoco.batch`），线程池并行步进同一模型多实例，**官方声明任意线程数下与串行循环逐位一致（bit-exact）**——对本平台「批量算法验证 + 确定性回归」是直接命中。[S3][S4]
- **GPU 路线**：MJX（JAX，GPU/TPU）与 MuJoCo Warp（NVIDIA GPU）两条官方后端，与主版本同步演进（4.2.0 同步）。[S1][S5]
- **无人机气动**：内置两种无状态流体力模型（等效惯性盒模型、椭球模型含阻力/升力/Magnus/附加质量），官方文档明确「不做 CFD」；**旋翼推力需自建执行器/外力模型**（社区有 Crazyflie/Skydio X2 模型与模板实践）。地效、桨叶入流、下洗流不内置。[S6]
- **轮胎模型**：无专用车辆 SDK；轮式车可用「轮子刚体 + 接触摩擦」直接建模，或自建轮胎力插件（滑移率-侧偏力模型经 `qfrc_applied`/外力接口注入）。属于「可做到，但需要我们自己写」的部分。
- **API**：官方 C API + Python 绑定成熟；MJCF/URDF 导入；Menagerie 官方机器人模型库约 70 个模型（含机械臂、四旋翼）。[S1][S2]
- **ROS 2**：`mujoco_ros2_control`（ros-controls 官方组织维护，源于 NASA JSC，2026-02 发布，当前 0.1.4，2026-10-29），提供完整 ros2_control SystemInterface、IMU/FTS/RGB-D/激光雷达插件、headless CI 支持，支持 Humble/Jazzy/Lyrical。Apache-2.0。[S7]
- **风险**：4.x 系列有破坏性变更（Python 包拆分 mujoco-core/mujoco-studio、composite/cable 移除、部分求解器行为变更），锁版本+回归基线必须做；视觉渲染/相机传感器仿真弱于 Isaac（RTX）。[S1]

### 1.2 NVIDIA PhysX 5 / Isaac Sim / Isaac Lab

- **PhysX SDK**：已开源，源码 Apache-2.0（仓库 NVIDIA-Omniverse/PhysX，`physx/LICENSE.md`），但**二进制/SDK 发行版适用 NVIDIA Omniverse 二进制条款**，与源码许可不同。当前 ovphysx 0.8 对应 PhysX SDK 5.13.0。[S8]
- **Isaac Sim**：6.0 已 GA（2026），本体 Apache-2.0 开源；**但分发含 Omniverse Kit 的产品需要 NVIDIA 单独许可（Omniverse Enterprise 订阅）**——官方 FAQ 原文如此。⚠️ 商用分发条款**待老板拍板**。[S9][S10]
- **Isaac Lab**：BSD-3 开源；3.0 beta 转向模块化多后端（ovphysx / Newton-MuJoCo Warp 可切换），GA 计划 2026 年内。[S10][S11]
- **接触/关节**：reduced-coordinate articulation（关节零误差树形多体），TGS 求解器；工业机械臂生态强（ABB RobotStudio 集成等）。[S8][S10]
- **车辆**：PhysX Vehicle SDK 是候选中**唯一自带完整车辆动力学组件库**的（悬挂簧载质量模型、轮胎滑移/侧偏、可换 Pacejka 高保真轮胎组件、sticky tire 低速处理）。注意其轮胎是 raycast 悬挂式模型，非轮胎-地面体接触式。[S12]
- **无人机**：Isaac Sim 资产库含 aerial robots；旋翼气动力同样需要自建力模型（Pegasus 等社区方案未在本次核实范围内，标注未核实）。
- **确定性**：官方在 Isaac Lab 3.0/ovphysx 博客中把「显式执行控制、确定性模拟」列为新架构目标；GPU 浮点并行下的跨硬件逐位可复现**未核实到官方承诺**，需实测。[S10]
- **GPU 并行**：GPU-resident 大规模并行 RL 是 Isaac Lab 强项；RTX 传感器（相机/LiDAR）仿真业界最强。[S9][S10]
- **ROS 2**：官方 ROS 2 bridge（自定义消息已开源）、TurtleBot 教程链路完整。[S9]
- **风险**：安装重、依赖 NVIDIA GPU（RTX 级）；Kit 分发许可、二进制条款是商用红线；ovphysx 独立库目前抢先体验、API 稳定性承诺在后续正式版。[S10]

### 1.3 Bullet / PyBullet

- **版本**：Bullet 3.25（2023-04-24）后未核实到新的正式版本发布；仓库近期仍有代码推送（2026-10），Issue 跟踪一度关闭，维护节奏明显放缓。zlib 许可（宽松，商用友好）。[S13][S14]
- **能力**：URDF 加载 + Python API 极轻量，教学/原型好；精细接触与大规模并行不如 MuJoCo/Isaac；GPU 路线（OpenCL）实验性质、事实上停滞。
- **判断**：2026 年新建生产平台不建议选它做主引擎——不是不能用，而是接触精度、维护活跃度、并行能力三项都落后于第一梯队。[S13][S14]

### 1.4 Drake（MIT / Toyota Research Institute）

- **现状**：活跃维护，本次核实到 1.57.0 版本的源码级教学材料；BSD-3-Clause，商用友好。[S15][S16]
- **强项**：hydroelastic 接触（接触面压力场分布）是候选中接触物理最严谨的；系统框架 + 数学优化 + 自动微分，适合控制算法「正确性」研究；TRI/Amazon 等工业采用。[S15][S16]
- **弱项（对本需求）**：无 GPU 批量并行路线（用户态自建）；轮胎/旋翼均需自建；学习曲线陡、生态偏控制研究而非「客户开箱即用平台」；C++/Bazel 构建重。
- **判断**：适合作为**接触精度对标的参考引擎**（测试部基准场景交叉验证），不适合做面向客户的主平台内核。

### 1.5 Genesis（现名 Genesis World，Genesis AI）

- **版本**：v1.7.0（2026-12-19），迭代极快（11–12 月连发多版且含破坏性变更）。Apache-2.0。官方站点已核实（pip install genesis-world）。[S17][S18]
- **能力**：统一多物理求解器（刚体/MPM/SPH/FEM/PBD），GPU 优先，宣称吞吐极高（4300 万 FPS 为官方宣传口径，**未独立复测，不作为选型依据**）；内置无人机实体、批量 IK、可微仿真；v1.4.7 起 `use_deterministic_algorithms=True` 可全求解器确定性运行（约 15% 性能代价）。[S17]
- **风险**：项目年轻（2024-12 起步），API 频繁破坏性变更（1.5.0/1.7.0 均改变既有行为）；接触行为与 MuJoCo/Bullet 有差异、第三方精度对标积累少；ROS 2 官方桥接**未核实到成熟方案**。对「测试要求高、结果要对客户负责」的业务，当前成熟度风险偏高。
- **判断**：值得跟踪的观察项，不建议本期做主引擎。

### 1.6 DART

- **版本**：6.20.6（2026-12-20），6.x 维护线活跃，7.0 开发线已启动（2026-10）。BSD-2-Clause。官方 GitHub/releases 已核实。[S19][S20]
- **能力**：广义坐标 Featherstone 算法，关节动力学准确稳定；dartpy Python 绑定；是 Gazebo 默认物理后端。
- **弱项**：无 GPU 并行路线；接触精度（LCP/Dantzig）口碑弱于 MuJoCo/Drake；平台级传感器/渲染/资产生态需靠 Gazebo。
- **判断**：作为引擎库单用不占优；其价值主要体现在 Gazebo 生态内。

### 1.7 Gazebo（gz-sim）

- **现状**：Ionic 于 2026-12 EOL；**Jetty（LTS）为当前推荐版本，配对 ROS 2 Lyrical**（官方安装矩阵核实）。Apache-2.0。[S21][S22]
- **物理引擎**：默认 **DART**（gz-physics-dartsim-plugin），另有 Bullet / Bullet-Featherstone 插件（初步支持），引擎可运行时切换——注意：这本身与「同一种物理引擎」硬约束存在张力（可锁定 DART，但精度上限受 DART 限制）。[S23]
- **强项**：ROS 2 集成业界最顺（ros_gz）、SDF 世界描述、传感器插件生态全、无人机社区积累深（RotorS/CrazyS/PX4 SITL 均基于 Gazebo，但注意 RotorS/CrazyS 主要面向 ROS 1 + Gazebo Classic，向 gz-sim 的迁移状态未核实）。[S21][S24]
- **弱项**：RL/批量并行吞吐显著低于 GPU 仿真器；物理步进确定性受插件时序影响需专门治理；渲染非照片级。
- **判断**：如果客户算法全部走 ROS 2 且以「系统集成测试」为主、不做大规模批量验证，Gazebo+DART 是合理路线；但对本平台「批量算法验证 + 高测试要求 + 统一高精度引擎」的组合诉求，物理内核上限不如 MuJoCo。

### 1.8 补充核实：Newton（NVIDIA + Google DeepMind + Disney Research）

派单清单外、但 2026 年绕不开的新变量：**Newton 1.0 GA 已在 GTC 2026 宣布**，Linux Foundation 托管、Apache-2.0，基于 NVIDIA Warp + OpenUSD，主刚体后端为 **MuJoCo Warp**（即 MuJoCo 物理的 GPU 化）+ Disney Kamino（闭链机构）求解器；已集成 Isaac Sim 6.0 / Isaac Lab 3.0。[S5][S25][S26]
意义：**「MuJoCo 物理精度 + GPU 批量吞吐」正在被官方合流**。选 MuJoCo 不是与 GPU 生态对立，而是踩在同一条演进路线上（CPU 批量 API → MuJoCo Warp/Newton GPU）。这是推荐 MuJoCo 的重要前瞻性理由。

---

## 2. 对比总表

评分口径：◎强 / ○可用 / △需自建或弱 / ✗缺失或未核实。除标注外均为本次联网核实结论。

| 维度 | MuJoCo 4.2 | PhysX5/Isaac Sim 6 | Bullet/PyBullet | Drake | Genesis 1.7 | DART 6.20 | Gazebo Jetty(DART) |
|---|---|---|---|---|---|---|---|
| 机械臂关节/接触精度 | ◎（软约束+speculative contact，社区信任度高） | ◎（reduced-coord articulation，工业验证多） | ○ | ◎（hydroelastic 最严谨） | ○（新引擎，对标积累少） | ○ | ○（受 DART 上限） |
| 轮式车轮胎-地面模型 | △（刚体轮+摩擦可用；滑移轮胎模型需自建插件） | ◎（唯一自带 Vehicle SDK，含 Pacejka 可换组件） | △ | △ | △（地形碰撞已重做，轮胎模型未核实） | △ | ○（社区车辆插件多，精度一般） |
| 无人机旋翼/气动 | ○（内置流体力模型+外力接口；旋翼推力自建；Menagerie 有四旋翼模型） | ○（外力接口+资产；气动自建） | △（gym-pybullet-drones 社区方案） | △ | ○（内置 drone 实体） | △ | ◎生态（RotorS/CrazyS/PX4，但多在 Classic/ROS1，迁移未核实） |
| 确定性可复现 | ◎（3.17 批量 API 官方声明线程数无关 bit-exact；固定版本可回归） | ○（新架构以确定性为目标；GPU 跨硬件 bit-exact 未核实） | ○（单线程可复现） | ◎（严谨数值管线） | ○（1.4.7 起可开确定性模式，-15% 性能） | ○ | △（插件时序需治理） |
| Python/C++ API 成熟度 | ◎（官方 C+Python，文档全） | ◎（Python 为主，ovphysx C API 抢先体验） | ○（Python 简单，维护放缓） | ○（强但陡，Bazel 重） | ○（纯 Python，API 频繁破坏变更） | ○ | ○（C++ 为主，Python 弱） |
| 批量/GPU 并行（算法验证吞吐） | ◎CPU 批量线程池（bit-exact）+ ◎GPU（MJX/Warp/Newton 路线） | ◎（GPU-resident RL 最强） | ✗（GPU 实验性停滞） | △ | ◎（GPU 优先，宣称吞吐高，未独立复测） | ✗ | △ |
| 许可证/商用 | Apache-2.0，无分发障碍 | 源码 Apache-2.0；**Kit 分发需 Omniverse Enterprise 单独许可；二进制另有 NVIDIA 条款 → 待老板拍板** | zlib，宽松 | BSD-3，宽松 | Apache-2.0 | BSD-2 | Apache-2.0 |
| sim2real / ROS 2 生态 | ◎（mujoco_ros2_control 官方 ros-controls 维护 + Menagerie + sysid 工具箱） | ◎（官方 ROS2 bridge、SIL/HIL 工作流） | ○ | ○（LCM 为主，ROS 社区小） | △（ROS2 桥未核实） | ○ | ◎（ros_gz 最顺） |
| 视觉/相机传感器仿真 | ○（4.x 新渲染器改善中，非 RTX 级） | ◎（RTX 最强） | △ | △ | ○（Nyx 渲染器，照片级宣称） | △ | ○ |
| 维护活跃度/成熟度 | ◎（DeepMind 全职团队，月更） | ◎（NVIDIA 主推） | △（明显放缓） | ◎ | ○（快但不稳） | ◎ | ◎（OSRF） |

---

## 3. 推荐意见（最终选型待老板拍板）

### 首选：MuJoCo（锁定 4.2.x 起步）

理由（按权重排序）：

1. **同时满足三类机器人的物理内核需求且无短板致命项**：机械臂接触精度第一梯队；小车用刚体轮+自建轮胎力插件可达工程精度；无人机用内置流体力+自建旋翼执行器（社区已有 Crazyflie/Skydio 级实践）。三类共用同一引擎，硬约束天然满足。
2. **确定性可复现是官方一等特性**：3.17 批量 API 声明任意线程数 bit-exact，直接支撑「客户算法批量验证 + 测试部确定性回归」两大核心业务；这是 Isaac（GPU 跨硬件复现未承诺）与 Genesis（成熟度）当前给不了的确定性承诺。
3. **商用零许可障碍**：Apache-2.0，平台卖给客户、私有化部署、二次开发均无 NVIDIA 式分发审批风险。对噜噜「软件开发服务商」的商业模式这点权重很高。
4. **API 与集成成本低**：官方 Python/C API + mujoco_ros2_control（ros-controls 官方维护、headless CI 友好）+ Menagerie 模型库 + mujoco.sysid 系统辨识工具箱，客户接入与 sim2real 校准链路现成。
5. **演进路线不通向死胡同**：需要 GPU 吞吐时，MJX / MuJoCo Warp / Newton（MuJoCo Warp 为其主后端）是官方合流路线，物理语义保持 MuJoCo 系。

代价（如实列出）：

- **轮胎-地面滑移模型、旋翼推力/气动模型需要我们自研插件**（估计各为 1–2 人月级的模型+标定工作，需真机/文献数据标定；这是本方案最大的自研工作量，也是测试部对标重点）。
- 相机/照片级视觉仿真弱于 Isaac：若客户算法重度依赖视觉（VLA/合成数据），需外接渲染器或后期评估 Isaac 补充——该场景不在老板原始需求内，先不为此买单。
- 4.x 破坏性变更节奏快：必须锁小版本 + 建立物理回归基线后才升级。

### 备选：Isaac Sim 6.0 + PhysX 5（BSD-3 的 Isaac Lab 作为批量验证层）

适用前提：老板接受 NVIDIA 生态绑定与许可成本，且客户群以「视觉重度 + 大规模 GPU RL 训练」为主。

- 优势：唯一自带车辆 SDK（轮胎模型省自研）、RTX 传感器最强、GPU 并行 RL 最成熟、ROS 2 官方桥。
- 代价：⚠️ **商用分发含 Omniverse Kit 需 Omniverse Enterprise 单独许可（官方 FAQ 明示）；ovphysx 二进制适用 NVIDIA 二进制条款——此项必须「待老板拍板」，涉及成本与客户合同条款**；强绑 NVIDIA RTX GPU（客户硬件门槛高）；栈重、CI/headless 成本高于 MuJoCo；GPU 确定性需自行实测背书。

### 不推荐做主引擎（但各有用途）

- **Gazebo+DART**：ROS 2 集成最顺但物理精度与批量吞吐上限低；可作为客户 ROS 2 侧联调环境，不做内核。
- **Drake**：留作测试部「接触精度交叉对标参考引擎」（BSD-3 无商用障碍）。
- **Genesis**：观察项，6–12 个月后复评 API 稳定性与精度对标积累。
- **Bullet/PyBullet、DART 单用**：维护/能力不占优，不入选。

---

## 4. 架构论证：三个独立模块 vs 集成一体

### 4.1 两种形态利弊

| | A. 三个独立仿真模块（各自场景/步进/接口） | B. 集成一体（单一场景图，机器人只是实体） |
|---|---|---|
| 满足「同平台同引擎」硬约束 | 勉强（引擎相同但三个运行时，版本/参数漂移风险） | 天然满足 |
| 多机器人混合场景（车+臂复合机器人、无人机-车协同） | ✗ 跨模块物理交互需自造同步层，接触/碰撞无法统一求解 | ◎ 同一物理世界内自然交互 |
| 确定性/录制回放 | 三套时钟对齐困难 | 单时钟单步进，天然可复现 |
| API 面 | 三套接口，客户学习成本×3 | 一套接口 |
| 开发并行度/隔离性 | 团队可并行、故障隔离好 | 需要靠模块边界纪律获得同等隔离 |
| 测试成本 | 组合爆炸（3 模块×交互矩阵） | 内核测一次+插件各测各的 |
| 风险 | 与硬约束精神冲突，后期合并重构代价大 | 内核抽象若做坏，插件互相污染 |

**结论：选 B 的受控形态——「统一物理内核 + 按机器人类型分插件模块 + 统一 API 层」。** 既不是三个独立仿真器，也不是无边界大泥球。机械臂/小车/无人机的差异本质是**执行器模型、外力模型、传感器配置、资产包**的差异，不是物理世界的差异——这正是插件边界该切的地方。

### 4.2 分层架构

```
┌─────────────────────────────────────────────────────────┐
│ L5 接入层                                                │
│   Python SDK（首选）/ C++ SDK / REST+gRPC 服务(可选)      │
│   ROS 2 桥（mujoco_ros2_control + ros2_control 控制器）    │
├─────────────────────────────────────────────────────────┤
│ L4 统一仿真 API 层（平台自有，稳定契约，版本化）            │
│   Scene / Stepper / SensorBus / CommandBus / Recorder     │
├─────────────────────────────────────────────────────────┤
│ L3 机器人插件模块（按类型分包，可独立开发/测试/发布）        │
│   arm_pack: 关节执行器/夹爪/FTS/典型臂资产                 │
│   car_pack: 差速/阿克曼运动学、轮胎力插件、里程计/激光雷达   │
│   drone_pack: 旋翼推力+桨叶阻力模型、气动参数、IMU/气压计    │
│   common: 相机/深度、接触传感、域随机化                     │
├─────────────────────────────────────────────────────────┤
│ L2 平台内核服务（与机器人类型无关）                         │
│   场景/资产加载(MJCF/URDF转换) · 步进调度(单步/实时/批量)    │
│   确定性管理(种子/版本/哈希) · 录制回放 · 状态快照           │
├─────────────────────────────────────────────────────────┤
│ L1 物理引擎适配层（薄封装，唯一允许 import mujoco 的层）     │
│   MuJoCo 4.2.x 锁定 · 批量API · (预留 MJX/Warp 后端接口)    │
└─────────────────────────────────────────────────────────┘
```

模块边界纪律：

- **L1 是唯一接触引擎的层**：上层只见平台自有类型；将来换/加后端（Warp GPU）只动 L1，保护客户 API 稳定。
- **L3 插件只通过 L4 注册执行器/传感器/资产**，禁止插件间直接 import；车+臂复合机器人 = 同一场景挂两个 pack，物理交互由内核统一求解——这是集成形态的核心收益，必须支持。
- **混合场景一等支持**：单一 `mjModel`/场景内多机器人（车驮臂、机-车协同）从第一版就纳入测试矩阵，不留「以后再说」。

### 4.3 统一 API 设计要点（契约草案，非最终实现）

| 能力 | 接口要点 |
|---|---|
| 场景/资产加载 | `Scene.load(mjcf/urdf, assets)`；URDF→MJCF 转换内置（复用 mujoco_ros2_control 转换器起步）；资产带内容哈希，进确定性清单 |
| 步进控制 | 三种模式：`step(n)` 客户显式锁步（算法验证默认，天然确定）；`run_realtime(rate)` 墙钟同步（ROS/HIL）；`rollout(batch)` 批量并行（3.17 批量 API，bit-exact）。仿真时钟与墙钟严格分离 |
| 传感器读取 | `sensors.read(name) -> 带时间戳 ndarray`；统一采样率/噪声模型配置；读取不隐式步进（无副作用契约） |
| 控制指令下发 | `actuators.write(name, u)`；指令带生效步号；支持位置/速度/力矩/自定义执行器（旋翼转速、轮端扭矩）；越限行为显式声明（clamp vs error） |
| 状态导出 | `state.save()/load()` 完整快照（qpos/qvel/act/时间/种子）；`export(format=parquet/hdf5)` 轨迹导出 |
| 录制回放 | 记录 = 初始快照 + 逐步指令流 + 配置清单（引擎版本/模型哈希/种子/求解器参数）；回放 = 重演指令流并校验状态哈希一致（**回放是重新仿真而非录像播放**，保证可审计） |
| 错误契约 | 全部异常类型化；NaN/穿透/求解失败有显式诊断码，不静默 |

### 4.4 与客户算法 / ROS 2 的对接方式

1. **Python 直连（主推）**：客户算法进程内调用 SDK，锁步模式「读传感→算控制→写指令→step」，零 ROS 依赖，最易批量并行与复现。
2. **ROS 2 桥**：基于 mujoco_ros2_control 把平台暴露为 ros2_control 硬件接口，客户 Nav2/MoveIt2/自研栈按真机话题接口无缝切换（sim2real 的关键卖点）；实时模式 + use_sim_time；桥接层属 L5，可独立进程崩溃不影响内核。
3. **批量验证服务**：`rollout` 批量 API 之上包参数扫描/域随机化/指标聚合，输出对比报告——「给客户做算法验证」的产品化形态。
4. 无人机侧可选 PX4/自研飞控 SITL 经 ROS 2 或 UDP 接入（本期仅预留接口，不承诺 PX4 全链路）。

---

## 5. 给测试部的可行性意见（供 yan-guoguan 参考，经主理人中转）

可高度自动化、建议纳入 CI 的：

1. **物理确定性回归（可行性最高，MuJoCo 直接背书）**
   - 同版本同配置：单线程 vs N 线程批量 rollout 逐位比对（官方声明 bit-exact，我们落成 CI 断言）；
   - 录制→回放状态哈希一致性测试；
   - 跨版本升级门禁：固定基准场景集，升级引擎版本必须出偏差报告并人工签核。
   - 注意边界：bit-exact 承诺限同硬件/同版本/同编译选项；跨 CPU 指令集不承诺——CI 固定 runner 规格。
2. **API 契约测试**：L4 全部接口的输入校验/异常类型/时间戳单调/读无副作用/指令生效步号等，纯软件断言，pytest 即可；SDK 语义化版本 + 契约快照测试防破坏性变更。
3. **基准场景精度对标（半自动化：脚本自动跑，阈值需人工定标）**
   - 解析解场景：单摆周期、抛体轨迹、斜面滑动摩擦、能量守恒漂移上界——有闭式解，可全自动断言；
   - 机械臂：静力学力矩平衡、关节限位/自碰撞、抓取保持力；可选 Drake hydroelastic 做交叉参考（BSD-3 可商用引入 CI）；
   - 小车：直线滑移率-驱动力曲线、定半径转向侧偏特性对标轮胎模型文献/真机数据；
   - 无人机：悬停推力配平、阶跃响应、已知气动系数下的终端速度——旋翼模型是我们自研的，**这组测试是平台可信度的生命线，必须有真机或文献数据背书**；
   - ROS 2 桥：话题频率/延迟/TF 树完整性自动化检查（launch_testing）。
4. **性能基准**：批量 rollout 吞吐（env-steps/s）随线程数扩展曲线、实时模式抖动分布——固定 runner 出数，防性能回归。
5. 测试难点提前说明：轮胎/旋翼模型的「绝对精度」没有解析真值，只能「对标数据 + 不确定度声明」；建议验收标准写成「对标误差带」而非「与真机一致」。

---

## 6. 关键假设与风险

| # | 假设/风险 | 影响 | 缓解 |
|---|---|---|---|
| A1 | 假设客户算法验证以动力学/控制为主，视觉重度需求非本期范围 | 若视觉重度，MuJoCo 渲染短板暴露 | PRD 阶段向老板确认客户画像；必要时二期评估 Isaac 补充 |
| A2 | 假设可接受自研轮胎/旋翼插件（各 1–2 人月+标定） | 工期与精度风险集中于此 | 先做模型可行性 spike + 文献/真机数据对标，再承诺指标 |
| R1 | MuJoCo 4.x 破坏性变更节奏快 | 升级引发物理行为漂移 | 锁小版本；确定性回归基线做升级门禁 |
| R2 | bit-exact 仅限同硬件/版本/编译选项 | 跨机器复现纠纷 | 复现清单（版本/哈希/种子/硬件规格）随报告交付；合同措辞用「同环境可复现」 |
| R3 | 无人机地效/下洗/湍流不内置 | 高机动/近地场景 sim2real 差距 | 文档明确模型有效域；域随机化+sysid 校准；超域场景不承诺 |
| R4 | GPU 批量（MJX/Warp）特性覆盖与 CPU 有差异（如 primalnoslip 不在 MJX） | 未来 GPU 化时行为差异 | L1 适配层隔离；GPU 后端引入时重跑全部精度对标 |
| R5 | Isaac 备选线的 Omniverse Kit 分发许可/二进制条款 | 商用成本与合同风险 | **待老板拍板**；若走备选，先取得 NVIDIA 书面许可条款再报价 |
| R6 | RotorS/CrazyS 向 gz-sim/ROS2 迁移状态、Genesis ROS2 桥、Pegasus 现状未核实 | 相关生态引用不能作承诺 | 已在正文标注「未核实」；如需依赖须先专项核实 |

## 7. 待老板拍板清单

1. **主引擎选型**：推荐 MuJoCo 4.2.x（备选 Isaac Sim 6.0 + PhysX 5）——本文只给推荐，不定案。
2. **商用许可**：若考虑 Isaac 路线，Omniverse Enterprise 订阅/Kit 分发许可与二进制条款的成本及客户合同影响，须老板决策（MuJoCo 路线无此问题）。
3. **自研轮胎/旋翼模型的精度承诺口径**：接受「对标误差带 + 有效域声明」还是要求真机一致性验证（后者需要真机采购与标定预算）。
4. **GPU 硬件投入**：本期 CPU 批量可满足验证吞吐；是否预留 NVIDIA GPU 预算走 Warp/Newton 路线，属投资决策。

---

## 附：来源清单（2026-12-29 访问）

- [S1] MuJoCo 官方 changelog（4.2.0/4.1.0/4.0.x 版本与特性）：https://mujoco.readthedocs.io/en/latest/changelog.html
- [S2] MuJoCo 官方仓库（Apache-2.0）：https://github.com/google-deepmind/mujoco
- [S3] MuJoCo 3.17.0 官方 Release（批量 API）：https://github.com/google-deepmind/mujoco/releases/tag/3.17.0
- [S4] 3.17 批量 API 确定性第三方实测分析（参考，非官方承诺）：http://new.guyuehome.com/detail?id=2118600135073099777
- [S5] Newton 1.0 GA 官方博客（MuJoCo Warp 主后端、Isaac 集成）：https://developer.nvidia.com/blog/newton-adds-contact-rich-manipulation-and-locomotion-capabilities-for-industrial-robotics/
- [S6] MuJoCo 官方流体力文档：https://mujoco.readthedocs.io/en/stable/computation/fluid.html
- [S7] mujoco_ros2_control（ros-controls 官方组织，0.1.4）：https://github.com/ros-controls/mujoco_ros2_control ；发布通告：https://discourse.ros.org/t/introducing-mujoco-ros2-control-high-fidelity-simulation-for-ros-2/52683 ；包索引：https://index.ros.org/r/mujoco_ros2_control
- [S8] PhysX 官方仓库（源码 Apache-2.0 / 二进制 NVIDIA 条款、ovphysx 0.8=PhysX 5.13.0）：https://github.com/NVIDIA-Omniverse/PhysX
- [S9] Isaac Sim 官网与 FAQ（Apache-2.0 + Kit 分发需单独许可）：https://developer.nvidia.com/zh-cn/isaac-sim ；文档：https://docs.isaacsim.omniverse.nvidia.com/
- [S10] NVIDIA GTC 2026 博客（ovphysx/Isaac Lab 3.0 模块化、确定性目标、抢先体验状态）：https://developer.nvidia.cn/blog/integrate-physical-ai-capabilities-into-existing-apps-with-nvidia-omniverse-libraries
- [S11] Isaac Lab 官网（BSD-3、多后端）：https://developer.nvidia.cn/isaac/lab
- [S12] PhysX Vehicle SDK 官方文档（簧载质量/轮胎组件/Pacejka 可替换）：https://nvidia-omniverse.github.io/PhysX/physx/5.3.0/docs/Vehicles.html
- [S13] Bullet 版本史（3.25，2023-04）：https://baike.baidu.com/item/Bullet ；官方仓库：https://github.com/bulletphysics/bullet3
- [S14] bullet3 仓库近况快照（维护放缓、issue 关闭，第三方镜像）：https://github.day/zh/resources/bullet3
- [S15] Drake 1.57.0 源码级接触模型材料（第三方教学，固定 commit 引用官方源码）：https://github.com/huangkiki/drake-learning/blob/main/docs/contact-models.md
- [S16] Drake 官方站点/仓库（BSD-3）：https://drake.mit.edu/ ；https://github.com/RobotLocomotion/drake
- [S17] Genesis World 官方站（v1.7.0、确定性模式、Apache-2.0、架构）：https://genesis-embodied-ai.github.io/
- [S18] Genesis 版本时间线（第三方汇编，与官方站交叉）：https://robotics.growbotics.ai/zh/projects/simulators/genesis
- [S19] DART 官方仓库（6.20.x 维护线、7.0 启动、BSD-2）：https://github.com/dartsim/dart
- [S20] DART releases（6.20.6，2026-12-20）：https://github.com/dartsim/dart/releases
- [S21] Gazebo Ionic EOL 官方通告（2026-12，推荐 Jetty LTS）：https://discourse.openrobotics.org/t/gazebo-ionic-officially-end-of-life-swag-sale/60556
- [S22] Gazebo×ROS 2 官方安装矩阵（Jetty↔Lyrical）：https://gazebosim.org/docs/latest/ros_installation/
- [S23] gz-sim 物理引擎官方文档（默认 DART，Bullet/Featherstone 插件）：https://gazebosim.org/api/sim/9/physics.html
- [S24] CrazyS/RotorS 社区资料（ROS1+Classic 为主，迁移状态未核实）：https://github.com/gsilano/CrazyS ；https://github.com/ethz-asl/rotors_simulator
- [S25] Newton 官方仓库（Apache-2.0，Linux Foundation）：https://github.com/newton-physics/newton
- [S26] Isaac Sim 6.0 Newton 后端官方文档：https://docs.isaacsim.omniverse.nvidia.com/6.0.0/physics/newton_physics.html

> 诚实声明：本文所有「◎/○」评级为基于上述来源的工程判断，非实测数据；本文未运行任何引擎基准测试。性能类宣传数字（如 Genesis 4300 万 FPS、MuJoCo Warp 252×/475× 加速）均为厂商口径，未经我方复测，不得写入对客户的承诺。