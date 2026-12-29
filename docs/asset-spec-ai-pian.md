# 真实模型资产收录与场景搭建验证 · 技术规格（ASSET-SPEC-001 v1.3）

- 下发：研发与架构部 · 高见远（总架构师）
- 执行：艾皮安（dev/ai-pian 分支，worktree `C:/Users/XUN/WorkBuddy/lulu-wt-ai`，基于 d3227b5）
- 日期：2026-12-29
- 任务范围：真实机械臂/机器人模型资产收录 + 导入体检 + 替换 showcase 自建简易臂 + FR-23 场景搭建能力验证
- 纪律：外部事实（模型来源/许可/参数）必须附可查 URL；未实测不得声称「已验证」；每个资产提交附真实运行输出。

---

## 1. 资产收录优先级（老板点名）

| 优先级 | 资产 | 来源线索（须自行核实最新仓库结构，不得凭记忆写路径） | 许可核实要求 |
|---|---|---|---|
| P0 | **SO-101 / SO-100**（TheRobotStudio） | GitHub TheRobotStudio 组织（SO-ARM100/101 仓库，含 URDF/STEP）；MuJoCo Menagerie 是否已收录须查证 | 逐仓库读 LICENSE 原文，记录类型与 URL |
| P0 | **UR5e**（MuJoCo Menagerie universal_robots_ur5e） | github.com/google-deepmind/mujoco_menagerie | Menagerie 各模型许可独立，读该模型目录内 LICENSE |
| P1 | **xArm7**（Menagerie ufactory_xarm7） | 同上 | 同上 |
| P1 | rebot 类（老板口径，具体型号待与主理人确认；先调研候选并如实报） | 须联网核实，查不到就报「未核实」 | 同上 |
| P2 | myCobot 280/320（大象机器人官方 URDF） | 架构 v2 §2.2 已核实 BSD-3 线索，复核 | 同上 |

**入库物**：模型源文件（MJCF/URDF+网格）+ 原始 LICENSE + 资产清单条目（名称/来源 URL/许可/自由度/关节限位表/质量/体检报告路径）。大网格（>5MB）先报架构师评估，不擅自入库。

## 2. 导入体检清单（每个资产必过，报告落盘 `spike/assets/reports/<asset>.md`）

以下 A1–A8 为硬性项，直接来自 showcase 11 条调参记录的实证教训（`spike/showcase/README.md`）：

- **A1 角度单位**：MJCF 必须显式 `<compiler angle="radian"/>`（或确认 URDF 弧度语义）。教训：默认「度」把弧度限位当度数，关节锁死（showcase 记录 1）。
- **A2 关节限位与执行器范围一致性**：逐关节列出 range，与 actuator ctrlrange 对齐；用 IK/FK 目标点校验限位可行性——**限位感知**：对典型工作点（桌面抓取、近基座高位）计算 IK，确认至少一个肘分支全关节在限位内（showcase 记录 9：branch+ 肩角 -2.09 超限 -1.6 导致夹空）。
- **A3 装配紧邻刚体 contact exclude**：基座↔转台、立柱↔大臂根部、前臂↔夹爪等恒重叠对必须豁免。体检方法：置 HOME 姿态 `mj_forward` 后枚举 `d.contact`，凡 dist<0 的装配内接触对逐一豁免或改几何。**实证教训：漏豁免 arm_base↔upper 时接触法向力 ~40kN 摩擦锁死 yaw（efc force≈42000），臂完全不动**（showcase 记录 8）。
- **A4 初始姿态 = HOME（v1.3 强化，T2 反馈 B8）**：MJCF **必须带 `<key name="home" qpos="..."/>`
  命名关键帧**（体检断言 `mj_name2id(m, mjOBJ_KEY, "home") >= 0`）；qpos 初值与 HOME 一致（收拢位），
  否则暂态过冲甩击（记录 2）。体检：从 HOME 起步 1s 仿真，物块位移 <1mm。
  依据：T2 测试员无命名 HOME 只能自拼初始 qpos，属外部用户实际踩坑。
- **A5 惯量 sanity**：逐 body 检查 mass>0、惯量对角占优（MuJoCo 编译警告即不通过）；URDF 常见惯量缺失/为零，须体检报告标红并修复。
- **A6 夹爪抓取验证**：复用 spike③ 已验证平行夹爪参数（kp=2000/±40N、指尖摩擦 2.0、`noslip_iterations=20`、equality 镜像）；对 40mm/60g 标准物块跑「接近→闭合→提升 0.15m→保持 3s」，物块不掉落为通过。抓取过猛击飞（kp 6000/±100N 教训）不得复现。
- **A7 扫掠碰撞检查**：对「HOME→工作点→抓取点」关节插值路径做 FK 扫掠（61 采样），指尖/前臂角点不得侵入安装面（桌面/甲板）盒体（showcase 记录 5/8：低肩位下探必穿甲板）。
- **A8 确定性冒烟**：同种子两次运行 qpos 哈希一致（复用 env_check 口径）。
- **A9 视觉网格面数预算（v1.1 新增，源自视口预研 FE-VIEWPORT-001）**：统计每个资产的
  视觉网格三角面总数（collision 网格另计），**单机器人视觉网格 ≤5 万三角面**；超限须在
  报告标红并给出减面/LOD 建议（不擅自改源资产，报架构师定）。体检报告附逐 mesh 面数表。
  依据：GUI 主视口拟走 three.js 直渲（待拍板），社区实测 50 万面集显掉到 20 余帧；
  同时这些真实资产将作为 M1 第一周「MJCF→three 几何转换器 spike」的验证输入。
- **A10 draw call 预算（v1.2 新增，源自 FE-VIEWPORT-001 v1.1 两万刚体压测）**：统计每个
  资产的 visual geom/mesh 子件数（≈渲染 draw call 数），**单机器人建议 ≤64 件**；超限在
  报告标红并给出静态合并（同材质子件 merge）建议，不擅自改源资产。依据：本机 780M 实测
  20001 刚体全入镜（13,801 call/380 万面）掉到 8.7FPS、关阴影仅回升 12.5FPS——**瓶颈在
  draw call 提交而非阴影/面数**；几千 call 内满帧无忧。整场景 draw call 目标 ≤2000
  （平台侧责任，重复物件走 InstancedMesh）。报告附逐资产子件数统计（与 A9 面数表并列）。

- **A11 TCP site 与元数据（v1.3 新增，硬性，T2 反馈 B6/P1）**：每个带夹爪/工具的资产
  MJCF 必须显式 `<site name="tcp" pos="..." quat="..."/>`（夹持中心，指尖之间），
  资产清单元数据记录 `tcp_offset`（相对末端 body）与末端 geom 包络盒尺寸。
  体检断言：①`mj_name2id(m, mjOBJ_SITE, "tcp") >= 0`；②HOME 姿态 `mj_forward` 后
  site 世界位置与「末端 body 位姿 ⊕ tcp_offset」FK 计算一致（误差 <1mm）。
  **实证教训（T2）**：showcase 臂 palm→指尖底实际 -0.11（finger body -0.06+tip 半长 0.05），
  无 API/文档告知，测试员按 -0.06 估算致指尖插桌面 30mm，接触求解爆能把 60g 物块弹飞 10m+。
  URDF 导入资产同样必须补 tcp site（URDF 无此概念，导入管线责任）。
- **A12 gravcomp 标注（v1.3 新增，统计项，T2 反馈 B7/P1）**：报告记录臂链各 body 是否
  适合开 `gravcomp="1"`（mujoco 4.2.0 已支持，架构师实测编译通过）；带载 position 控制
  稳态偏差实测一组数据（kp 固定、抓取 60g 物块、读末端 z 偏差）供执行器文档引用。
  不强制改资产，M1 封装层默认开。

**通过标准**：A1–A8+A11 全过 + A9/A10/A12 统计如实记录（超限标红报架构师，不算硬失败）+ 报告附真实 stdout。任何一项不过：如实记录并修复后复测，不得跳过。

## 3. showcase 替换验证

- 用收录的真实臂替换 `spike/showcase/arm_demo.py` 自建 4 关节臂（保持公共框架 `common.py` 与判定口径不变）；
- 判定沿用：物块放置误差 <80mm 且落台；目标优于或接近自建臂的 9.5mm 基准（如实报差距，不得虚报）；
- 车臂组合的甲板臂替换为第二优先（涉及安装几何/限位/质量分布变化，须重跑 A2/A3/A7）；
- 输出 MP4 到 `spike/showcase/out/`（命名 `<asset>_arm_demo.mp4`），双模式（--viewer）保留。

## 4. FR-23 场景搭建能力验证（纯 API，AC-C6）

用收录资产以**纯代码 API**（当前阶段=MuJoCo Python API + MJCF 组装）完成并录屏/出视频：
1. **建场地**：地面 + 桌面/赛道 + 障碍；
2. **放机器人**：同一物理世界放置 ≥2 个机器人（如臂+车），位姿可编程指定；
3. **挂传感器**：至少一个相机（离屏渲染出图）+ 一个接触/位置读数示例。

产出 `spike/assets/scene_api_demo.py` + 报告。**同时记录 API 缺口**：以「平台用户」视角列出哪些操作现在必须手写 MJCF 字符串/查 MuJoCo 文档才能完成（这些就是 L2/L5 封装要补的契约面），逐条写入报告「API 缺口清单」节——这是 FR-23 契约设计的直接输入。

## 5. 交付与协同

- 提交到 dev/ai-pian，每完成一个资产即 SendMessage 报 team-lead（附报告与视频绝对路径），同时可直接发高见远（gao-jianyuan-3）对齐技术问题；
- 审查人：高见远。合并 main 前须架构师审查通过；
- 环境锁定：mujoco==4.2.0 / numpy==2.6.0 / Python 3.13（spike① 口径）；视频依赖 imageio+imageio-ffmpeg+pillow（`python -m pip` 安装，勿用系统 pip——它指向 miniconda）。