# 真实模型资产收录与场景搭建验证 · 技术规格（ASSET-SPEC-001 v1.5）

- 下发：研发与架构部 · 高见远（总架构师）
- 执行：艾皮安（dev/ai-pian 分支，worktree `C:/Users/XUN/WorkBuddy/lulu-wt-ai`，基于 d3227b5）
- 日期：2026-12-29
- 任务范围：真实机械臂/机器人模型资产收录 + 导入体检 + 替换 showcase 自建简易臂 + FR-23 场景搭建能力验证
- 纪律：外部事实（模型来源/许可/参数）必须附可查 URL；未实测不得声称「已验证」；每个资产提交附真实运行输出。
- **v1.5 定稿（2026-12-30，依据 FE-CONVERT-001 v1.0 @ 0617de3，架构师独立复核）**：
  ① **group4 白名单导出定稿**：默认不计 A9/A10，但允许资产声明 `visual_functional`
  白名单纳入渲染（SO-101 夹持面 3 件 9,338 面**批准导出**——钱端方三档视距实测
  全景仍有 1.13% 像素差/最大通道差 363，架构师从归档 PNG 独立重算吻合；夹持面是
  抓取任务关键视觉反馈区，代价仅 +2.3% 面/+3 call）；功能件另列
  `functional_group4_*` 统计不占 A9/A10 预算，**但计入整场景 draw call 总预算**；
  ② **A9 面数从准入硬门禁改为 LOD1 派生触发参考值**（ARCH-LOD-001 v1.1：三资产+
  4 台多机 201 万面/114 call 全满帧实证，瓶颈在 draw call 非面数；准入硬门禁保留
  A10）；③ 转换器实现规范新增 A13（编译帧取数，见下）。M1 排期影响待老板拍板。
- **v1.4.1 更正（2d43946 复核裁决）**：渲染可见口径精化为 **`geom_group ∉ {3,4}`**——
  v1.4 初稿写 `!=3` 将 SO-101 group4 夹爪碰撞 mesh（3 件 9,338 面，contype=1 参与碰撞、
  不渲染）误计入，与其自身「group4 不渲染」澄清矛盾。艾皮安对账正确，架构师采纳并更正：
  SO-101 正式数字 **实例 401,340 面 / 18 mesh geom，去重 325,020 / 14 mesh，A10 = 20 件**。
  group 语义约定：0=默认类（兼碰撞与显示，xArm7 式，计入）、1/2=视觉（计入）、
  3=纯碰撞（不计）、4=碰撞功能件/调试件（不计，但参与碰撞，前端导出另议）。
  A10 计**全部渲染 geom 含基本体不限 group2**（SO-101 wrist_camera_lens 为 group1
  cylinder，只认 group2 会漏计——艾皮安已修，架构师复跑核实 20 件）。
- **v1.4 变更（P1 审查裁决）**：① A9/A10 统计口径正式化为**渲染可见口径（geom_group != 3）**，
  废除 visual class 判定为主口径（xArm7 无 class 漏计实证：9,704 vs 86,191）；
  ② A9 主判定改为**按 geom 实例计数**（真实 GPU 提交面数），按 mesh 去重数并列报告
  （sts3215 一个 mesh 被 5 个视觉 geom 引用；初稿数字含 group4 有误，
  以 v1.4.1 更正为准：SO-101 去重 325,020 vs 实例 401,340）；
  ③ A12 gravcomp 必须走 **XML/MjSpec 声明路径**——「gravcomp 对静差无效」命题已被
  ARCH-GRAV-001 四路径对照实验证伪（编译后改 model 数组静默无效），kp 扫描补证计划撤回；
  ④ group4 语义澄清：不渲染但**参与碰撞**（contype=1），导出范围待钱端方确认后定稿。
- v1.3 变更：A4 强化命名 keyframe home；新增 A11 tcp site 硬性项；新增 A12 gravcomp 统计项。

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
- **A9 视觉网格面数预算（v1.1 新增；v1.4 裁决，v1.4.1 精化）**：
  - **渲染可见口径：`geom_group ∉ {3,4}`**。group 语义约定：0=默认类（兼碰撞与显示，
    xArm7 式，计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计，
    但 contype=1 参与碰撞）。**visual class（contype=0 且 conaffinity=0，或 group==2）
    仅作分类标注，不作主判定**——实证：xArm7 连杆主体 mesh 无 class，旧口径漏计
    （9,704 vs 真实 86,191）。
  - **双计数并报，按 geom 实例数为主判定**：同一 mesh 可被多个 geom 引用，每个引用
    都是一次真实 GPU 顶点提交。报告须并列两列：
    ①「按 mesh 去重」（资产文件体积/减面工作量口径）；
    ②「按 geom 实例」（渲染负载口径，**A9 预算以此为准**）。
    实证（架构师独立复核，v1.4.1 口径）：SO-101 去重 14 mesh 325,020 面 / 实例
    18 mesh geom 401,340 面（`sts3215_03a_v1` 19,080 面 × 5 视觉 geom，复用差额
    76,320）；UR5e/xArm7/rebot 两口径一致。v1.4 初稿 `!=3` 口径误含 group4
    夹爪碰撞 mesh（3 件 9,338 面），已更正——两组数字均真实，分歧纯在 group4 语义。
  - **面数预算语义（v1.5 修订，ARCH-LOD-001 v1.1）**：5 万面为 **LOD1 派生触发
    参考值，非资产准入硬门禁**——超限如实记录并标注「建议派生 LOD1 供低端设备」，
    不阻断收录。LOD1 M1 不做（780M 实测三资产+4 台多机 201 万面/114 call 全满帧），
    启动条件：draw call > 800 或场景实例面数 > 150 万或低端 GPU。vendor 源资产
    不动、A8 哈希为锚点、双档架构保留（LOD0 全精度 / LOD1 派生 ≤5 万面）。
  - 体检报告附逐 mesh 面数表（含每 mesh 被引用 geom 次数列）。
  - 依据：GUI 主视口拟走 three.js 直渲（待拍板）；钱端方 UR5e LOD0 全工况 59.8FPS
    满帧实测说明面数非唯一瓶颈，但 LOD1 仍按 5 万面保险档执行。
- **A10 draw call 预算（v1.2 新增；v1.4 裁决，v1.4.1 精化）**：统计每个资产的
  **渲染可见 geom 数（≈draw call 数）：`group ∉ {3,4}` 的全部 geom——mesh 与基本体
  （box/cylinder 等）一律计入，不限 group2**。教训：SO-101 `wrist_camera_lens` 是
  group1 cylinder，只认 group2 会漏计（22 vs 真实 20 的旧对账分歧来源之一）。
  **单机器人建议 ≤64 件**；超限在报告标红并给出静态合并（同材质子件 merge）建议，
  不擅自改源资产。注意 **draw call 按 geom 实例计，不去重**——同 mesh 多 geom 若未走
  InstancedMesh 就是多次 call（SO-101 渲染可见 20 件 = 18 mesh + pcb group2 box +
  lens group1 cylinder）。
  依据：本机 780M 实测 20001 刚体全入镜（13,801 call/380 万面）掉到 8.7FPS、关阴影仅
  回升 12.5FPS——**瓶颈在 draw call 提交而非阴影/面数**。整场景 draw call 目标 ≤2000
  （平台侧责任，重复物件走 InstancedMesh）。报告附逐资产子件数统计（与 A9 面数表并列）。
  **group4 白名单（v1.5 定稿）**：group4 默认不渲染、不计 A9/A10，但 contype=1
  **参与碰撞**；资产可声明 `visual_functional` 白名单将指定 group4 件纳入前端渲染
  （SO-101 夹持面 3 件已批准）。纳入件另列 `functional_group4_geoms/_triangles_instanced/
  _names` 统计，不占单资产 A9/A10 预算，**但计入整场景 draw call 总预算（≤2000）**。
  转换器 `--include-group4` 开关 + geom `functional: true` 标记（钱端方已实现）。

- **A11 TCP site 与元数据（v1.3 新增，硬性，T2 反馈 B6/P1）**：每个带夹爪/工具的资产
  MJCF 必须显式 `<site name="tcp" pos="..." quat="..."/>`（夹持中心，指尖之间），
  资产清单元数据记录 `tcp_offset`（相对末端 body）与末端 geom 包络盒尺寸。
  体检断言：①`mj_name2id(m, mjOBJ_SITE, "tcp") >= 0`；②HOME 姿态 `mj_forward` 后
  site 世界位置与「末端 body 位姿 ⊕ tcp_offset」FK 计算一致（误差 <1mm）。
  **实证教训（T2）**：showcase 臂 palm→指尖底实际 -0.11（finger body -0.06+tip 半长 0.05），
  无 API/文档告知，测试员按 -0.06 估算致指尖插桌面 30mm，接触求解爆能把 60g 物块弹飞 10m+。
  URDF 导入资产同样必须补 tcp site（URDF 无此概念，导入管线责任）。
- **A12 gravcomp 标注（v1.3 新增；v1.4 路径修正，依据 ARCH-GRAV-001）**：报告记录臂链
  各 body 是否适合开 `gravcomp="1"`；带载 position 控制稳态偏差实测一组数据供执行器
  文档引用。**gravcomp 只允许两条生效路径**：
  ① MJCF 生成时 `<body gravcomp="1">` XML 声明；
  ② `MjSpec body.gravcomp = 1` + `spec.compile()`（运行时切换须 recompile + 按名状态
  迁移，复用 B14 机制）。
  **禁止编译后直改 `m.body_gravcomp` 数组**——四路径对照实测：改数组读回 1 但
  `qfrc_gravcomp` 恒 0、静差无变化；XML/MjSpec 路径 xArm7 沉降 10.1mm→**0.00mm**。
  「gravcomp 对 P 控静差无效」为误判（原始数据真实、解释错误，已如实更正），
  kp 扫描/前馈对照补证计划撤回。验证生效必须看物理量（`qfrc_gravcomp`/末端沉降），
  不得以「参数读回正常」为据。详见 `docs/gravcomp-finding.md`。
  不强制改 vendor 资产，M1 封装层默认开（走生成路径）。
- **A13 视觉导出编译帧取数（v1.5 新增，硬性·管线实现规范，FE-CONVERT-001 §2）**：
  凡从 MJCF 资产导出视觉网格（GLB/three.js/任何前端格式），**必须直取编译后
  `model.mesh_vert/mesh_normal/mesh_face`，禁止直读原始 OBJ/STL 顶点**。
  根因：MuJoCo 编译期把 mesh 重定心+重定向到惯性主轴帧
  （`v_compiled = R(mesh_quat)ᵀ·(v_raw − mesh_pos)`，UR5e 20 mesh 全部非零；
  架构师逐顶点独立复核误差 4e-9~2e-8 m，漏此层全零件错位 0.13–0.42m）。
  编译后顶点天然处于 geom 局部帧（含 scale），前端只需施加 geom.pos/quat；
  trimesh 导出须 `process=False`（焊接顶点会破坏编译索引对应）。
  验收判据（钱端方两级数值判据，采纳进 CI）：①逐 geom 世界位姿 vs MuJoCo 真值
  位置误差 ≤1e-4 m、旋转矩阵元素 ≤1e-4；②投影级一致性——同批世界顶点经各自相机
  投影像素偏差 ≤1px（三资产×2 视角实测 0.0000px）。

**通过标准**：A1–A8+A11 全过 + A9/A10/A12 统计如实记录（A9 超限标注 LOD1 建议不阻断；A10 单资产 >64 件标红报架构师）+ 报告附真实 stdout。A13 为视觉导出管线实现规范（M1 转换器/导出工具验收项，资产收录阶段不涉导出时不适用）。任何一项不过：如实记录并修复后复测，不得跳过。

**v1.4.1 口径基准表（架构师独立复核 2d43946，2026-12-29，mujoco 4.2.0，group∉{3,4}）**：

| 资产 | A9 去重面数 | A9 实例面数（主判定） | A10 渲染可见件数 | 超标处置 |
|---|---|---|---|---|
| SO-101 | 325,020（14 mesh） | **401,340**（18 mesh geom） | 20（18 mesh + pcb box + lens cylinder） | LOD1 派生（ARCH-LOD-001） |
| UR5e | 121,783（20 mesh） | 121,783 | 20 | LOD1 派生 |
| xArm7 | 86,191（15 mesh） | 86,191 | 15 | LOD1 派生 |
| rebot DevArm | 267,066（23 mesh） | 267,066 | 23 | LOD1 派生 |

四资产均超 5 万面参考值——**v1.5 起不阻断收录**（ARCH-LOD-001 v1.1：LOD1 M1 不做，
触发条件 draw call>800 / 场景>150 万面 / 低端 GPU）；A10 全部在 64 件预算内。
SO-101 group4 夹持面 3 件 9,338 面 **v1.5 批准白名单导出**（另列 functional 统计，
计入整场景 call 预算）。注（3f9db46 确证）：group4 geom 索引差异源于 **MJCF 入口**——
本体 `so101.xml`（ngeom=50）为 30/42/43，外壳 `scene.xml`（ngeom=51，geom0=floor）
为 31/43/44，floor 前置推后 1 位（架构师双入口独立编译核实）。Menagerie 类资产
普遍「本体+scene 外壳」双层结构，**跨文档引用 geom/body/site 索引须注明 MJCF 入口
与索引基准**（与 ARCH-SNAP-001 body id 稳定性纪律同族，M1 适配层 id 映射注意）。
历史口径留痕：v1.1 visual-class 严格口径 SO-101=325,020（与新去重数一致纯属巧合——
旧口径把 group4 mesh 按 contype=1 归入 collision，新口径按 group 排除，路径不同结果同）；
v1.4 初稿 `!=3` 口径 410,678/334,358 含 group4，已废弃，仅作对账记录。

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