# M1 API 契约清单与排期复核（ARCH-M1-001 v1.8）

- 编制：研发与架构部 · 高见远（总架构师）
- 日期：2026-12-29
- 输入：PRD v2.1/v2.1.1（FR-23 场景搭建 API、AC-C6、AC-H1~H4，产品部修订中）、
  API 测试员 T1 循迹实测反馈（5 条易用性问题）、showcase 三 demo 实证、
  架构 v2 工作量表（已批注 Blockly 移除）、
  钱端方 GUI 视口预研 FE-VIEWPORT-001（dev/qian-duanfang b0d0ca2，架构师已评审通过）
- 状态：M1 规格草案，**技术路线与排期最终待老板拍板**；本清单为研发内部 backlog 依据。
- v1.1 变更：据视口预研评审结论更新 1.7 估时与路线假设（帧流不再默认主轨）；
  新增 §5 视口路线架构意见与状态快照契约要求。
- v1.2 变更：**T2 抓放实测反馈入表（B6–B10，含两条 P1）**；1.3/1.5 工时口径据 T2
  实证上调（任务层原语范围扩大）；合计 **8.5–13 人月**（v1.2 摘要笔误 8–13 已更正，
  与 §3 表格 8.5–13 一致）；新增 §6 两条 P1 的架构对策细化。
  输入追加：API 测试员 T2 抓放 PASS（0.98mm）+ 8 轮失败迭代复盘（yan-api 直发 + team-lead 转达）。
- v1.3 变更：**完整报告 api-usability-report.md（dev/yan-api a00b3c0）审查通过**——
  架构师独立复跑三脚本全部核实（T1 PASS 7.03mm/17.81s、T2 PASS 0.98mm、API-017 复现
  cube (4.786,3.961) 距 5.72m，与报告一致）；18 条问题全量映射（§2b）；**B6 回归用例
  口径更正为动态序列脚本 repro_api017_tcp_bias.py**（静态单点求解器可能收敛住，不稳定）；
  **B8 升 P1**（API-013 穿桌锁死实证）；新增 B11 求解器数值爆炸告警、B12 双引擎接口统一。
- v1.4 变更：**艾皮安阶段②审查通过**（dev/ai-pian 1176360，架构师独立复跑：真臂抓放
  2.6mm/FR-23 三传感全核实）；**G1–G6 场景 API 缺口清单并入 §1b**；B7 复测判据补
  负载工况口径（须按 T2 31mm 工况，SO-101 轻载无差异数据不能替代）；新增 B14 运行时
  场景编辑（spec 缓存+状态迁移，GUI 拖拽核心依赖，与快照协议 revision 机制联动）。
- v1.5 变更：**B7 对策实现方式修正（ARCH-GRAV-001，docs/gravcomp-finding.md，1f6c51f）**
  ——四路径对照实测证实「编译后直改 `m.body_gravcomp` 数组静默无效」（读回 1、力恒 0），
  gravcomp 必须走 XML/MjSpec 声明路径；xArm7 沉降 10.1mm→0.00mm，B7 <2mm 判据有充分
  余量；新增 B7 负向回归用例（改数组路径必须被拒绝或自动转 recompile）；G7 候选
  「model 数组可变性分级表」列入契约面。艾皮安 P1（1e89678）过审：195 文件 sha256
  零失配、xArm7/rebot 硬性体检复跑全过（A11 FK 0.0000mm）、许可原文核对（BSD-3/MIT）；
  A9/A10 口径正式裁决见 ASSET-SPEC-001 v1.4（geom 实例主判定）；**v1.4.1 精化**：
  渲染可见 = group∉{3,4}（初稿 !=3 误含 SO-101 group4 碰撞 mesh，艾皮安 2d43946
  对账正确、架构师采纳更正），SO-101 正式数字 401,340 实例/325,020 去重/A10=20。
- v1.6 变更：**FE-CONVERT-001 v1.0（钱端方 #26，0617de3）评审通过**（架构师独立
  复核：编译帧关系式逐顶点 4e-9~2e-8m、三档 group4 像素差从归档 PNG 重算吻合、
  帧率/投影原始 JSON 核验）。§5.2 判据量化升级（位姿 ≤1e-4 + 投影 ≤1px 进 CI）；
  §5.3 面数门禁改 LOD1 触发参考值（ARCH-LOD-001 v1.1：LOD1 M1 不做，省 0.25–0.5
  人月，1.4 工时回落待排期定稿）；group4 白名单批准（ASSET-SPEC-001 v1.5）；
  A13 编译帧取数红线入资产规格。转换器工程化 7.0–10.0 人日与 1.7 估算相容。
- v1.7 变更：**T3 四旋翼实测反馈入表（API-019~022，§2d）**——yan-api T3 PASS
  （悬停 2.10cm/航点 ≤0.92cm/零碰柱）但 5 轮失败迭代暴露 4 条；**API-021 拆分裁决：
  B11 sanity 扩展「状态量超物理合理界」升 P1 入 M1b 硬门禁**（z 飞升 38m 零告警实证，
  静默发散违反总则②）；推力分配原语 allocate_thrust/verify_allocation P2 入 B13 扩展
  （1.6 插件工时）；API-019 角速度坐标系 API+文档、API-020 积分器噪声文档+可选滤波、
  API-022 轨迹原语 M2。**新增判据为草案，按 §2c 纪律须研发/测试员/测试部三方确认后生效**。
  另：EngineBackend Protocol additive 升级 v1.0→v1.1 批准（edit_scene +
  capabilities.runtime_edit，七方法签名不动，艾皮安落草案我确认后落码）；
  G1 option 合并策略定稿（默认冲突报错 + option_policy 显式覆盖，timestep 一律统一）。
- v1.7 增补（2026-12-30，a1/a2/a3 审查）：
  1. **API-021a 判据三方会签齐（yan-api/严过关/艾皮安）→ 生效**；艾皮安 b5 落码时
     events payload 增加 `threshold` 字段（双值均可程序化读）。
  2. **EngineBackend Protocol v1.1 批准生效**（艾皮安 base.py 草案审查通过：
     v1.0 七方法不动 + additive `edit_scene(h, ops) -> Handle` +
     `capabilities.runtime_edit`；Handle.invalidated + check_valid() 显式失效；
     两后端 runtime_edit=False 且 edit_scene 抛 CapabilityError 不静默）。
     附录（生效文本）：
     - `edit_scene(h, ops) -> Handle`：ops 按名增删实体 → recompile → qpos/qvel/ctrl
       **按名迁移** → revision+1；返回新 Handle，旧 Handle.invalidated=True（使用即抛
       LulusimError）；`capabilities.runtime_edit=False` 的后端调用抛 CapabilityError。
     - ops schema 与按名迁移规则随 b6（B14）落码前定型并更新本表。
  3. **快照协议 revision 初值澄清**：初始场景 revision=1（取值 ≥1 整数），
     见 state-snapshot-protocol.md §2.1 澄清条（双引擎首版产 0 与前端校验 ≥1 实测对接失败）。
  4. **L5 门面（ARCH-L5-001 v0.1）批准**：seed=None→0；auto 路由 R1–R3 确定性可查
     （sim.engine_name）；add_object(on=) 贴面且 Entity.pose 可查询；ik 默认 tcp；
     `effective_option` 走 .simrec meta（scene 消息严格 v1.0-frozen 字段，不加非协议键）；
     engine_version 由 backend 暴露（L1 之外零引擎 import）。Entity.params 透传
     （add_car/add_track）写入契约并标注 SimpleCore 专属扩展点；ScriptEngine 评分插件口随 b7。
- v1.8 变更（2026-12-30）：
  1. **§2c B7 行工况文本同步**（QA-M1-LIB-001 v1.6 c83c047 裁决 + yan-api eb4289e 自查）：
     前提硬断言 `d.ncon==0` + 最差位形 q=[-1.23,0.06,0.02,0.21] + 静态保持 1s + **必须带载 60g
     （挂 palm）**；<2mm 不放宽；原「T2 31mm 工况」表述作废（31mm 实为穿桌接触污染：
     fl_tip↔table dist=−0.0289、ncon=8、接触把指尖顶起 +31mm 向上，非重力沉降；测试部独立
     复核 60 随机位形有效 20 个 无 gravcomp median 2.30/max 6.20mm、带载 60g 7.31mm、
     gravcomp 后全 0.00mm——架构师已复跑 yan-api c_group_retest.py B7 得 7.06mm/0.00mm 吻合）。
     31mm 留档为「穿桌污染伪测量」反面案例（与 API-017/B6 同根因）。
  2. **G1「未显式指定」判定口径**（艾皮安 dd3622b）：看 `options.<f> is not None`，**不看值是否
     等于引擎默认**——显式 iterations=100 / impratio=1 / cone=pyramidal / integrator=euler
     不得被当成未指定而静默采纳子资产值（yan-api T4 G1 对照实证：attach 默认 warning 下 6 字段
     静默丢值，cone elliptic→pyramidal、impratio 10→1、integrator implicitfast→Euler 三项物理级
     劣化仅 1 条 warning 文本无程序化事件）；负向判据=冲突未显式覆盖必须 OptionConflictError
     （warning 不算），option_policy=parent|child 生效后逐字段读回双值并排校验。

---

## 1. FR-23 场景搭建 API 面确认（L2 场景模型 → L5 用户 API）

对照 FR-23 三类操作，逐项核对当前 spike 代码的 API 覆盖（如实标注缺口）：

| FR-23 契约操作 | 当前 spike 现状 | 缺口（M1 必补） |
|---|---|---|
| **建场地**（地面/赛道/桌面/障碍） | SimpleCore：`Track`/`rounded_rect_track()` 仅预置圆角矩形赛道；MuJoCo 侧：手写 MJCF 字符串 | ① 无通用场地对象模型（平面/桌面/障碍柱/墙的参数化构造 API）；② 赛道仅一种预置几何，无自定义路径赛道；③ 无「场地=可序列化场景文件」的存取 API |
| **放机器人**（位姿可编程、多机器人同世界） | SimpleCore：`World.add_car/add_body` 仅差速车+自由方块；MuJoCo 侧：showcase 车臂已证同一 MJCF 多机器人可行，但靠手写 body 树 | ① 无 `world.add_robot(asset_id, pose=...)` 统一入口；② 无资产注册表（asset_id→模型）；③ 挂载点（夹爪/相机换装、车+臂装配）仅有 `MountPoint.attach` 空壳，无实现 |
| **挂传感器**（相机/灰度/接触/雷达接口） | SimpleCore：`GraySensorArray.read`；MuJoCo 侧：`mujoco.Renderer` 出图（showcase 已用） | ① 无 `robot.mount_sensor(type, mount, params)` API；② 相机无平台封装（分辨率/位姿/帧率参数化）；③ RangeScan 雷达接口仅架构预留未落码；④ 接触/关节读数无统一传感器抽象 |
| **物件自由摆放**（主理人点名核查项） | MuJoCo 侧 freejoint 物块可行（showcase 物块）；SimpleCore `FreeBody` 仅平面 | **缺口确认**：无 `scene.add_object(shape, size, pose, mass)` 参数化 API——如实报，M1 必补 |

**结论**：FR-23 三类操作在「引擎原生能力」层面全部可行（showcase 即活证据），
但**平台契约层（L2/L5 封装）目前为零**——用户现在必须手写 MJCF/查引擎文档。
M1 的 L2+L5 工作就是把上表缺口补成显式 API。AC-C6「GUI 与 API 等价」的验收
路径：GUI 的每个场景操作调用同一 L5 API（单一实现，无两套逻辑）。

## 1b. FR-23 引擎能力实证升级 + G1–G6 缺口清单（v1.4，艾皮安 scene_builder_demo 实测）

**§1 结论更新**：FR-23 引擎能力层证据从「手写 MJCF 可行」升级为 **「MjSpec 纯 API
零手写 XML 可行」**（AC-C6 路径更硬）：双真实臂（SO-101+UR5e）attach 同世界 nq=12/nu=12、
相机/framepos/touch 三传感实证（touch 0.589N=0.06kg×9.81 理论精确吻合）。架构师已独立复跑核实。

G1–G6 缺口（assets/reports/scene_api_report.md，M1 L2/L5 契约设计直接输入）：

| # | 缺口（实测踩坑） | M1 契约对策 | 关联 |
|---|---|---|---|
| G1 | attach prefix 纯字符串拼接（"so"→"soshoulder_pan"）；**attach 不继承子模型 option**（noslip/impratio/cone 静默丢，抓取行为静默劣化）；执行器名≠关节名（UR5e elbow vs elbow_joint） | `place_robot(asset,name,pose)` 统一命名空间；**「场景求解参数合并策略」显式化**（架构师注：这是静默物理劣化，比命名坑更危险，须定合并/覆盖/冲突报错规则）；`robot.actuators` 语义映射 | B9 同族 |
| G2 | attach frame 位姿父世界系，相对基座目标须自减偏移；qpos/dof 布局不可假设（freejoint 排序决定分段） | `robot.base_pose`/`world↔robot` 变换/`tcp_pose(robot)`；`robot.qpos_slice/dof_slice` 暴露，禁止裸切 | B6 同族 |
| G3 | touch site 挂 weld-to-world 恒 0（接触对被过滤）；离屏尺寸受 visual.global 限制（默认 640×480，960 录制抛异常）；sensordata 手切 | `add_contact_sensor(body)` 自动校验可动；`camera.snapshot(name)` 自管帧缓冲；`sensor.read(name)` 带量纲 | B4 同族 |
| G4 | mjtGeom 枚举/size 语义（plane 半宽/cylinder size[2] 恒 0）用户须懂引擎；物块 +1mm 悬空初始化沉降超阈 | `add_ground()/add_table()/add_obstacle()` 语义化构造器；`add_object(on=surface)` 自动贴面 | §1 建场地缺口 |
| G5 | PhaseRunner/Recorder 为 spike 私有、OUT_DIR 模块全局 hack；viewer/离屏 if-else 自切 | L5 `sim.run(record=…, viewer=…, out_dir=…)` 统一入口 | B5/B12 同族 |
| G6 | **运行时增删物体需 recompile+状态迁移**（model/data 重建状态丢失）；URDF 导入无管线；ctrl 全局扁平数组靠用户自律 | **B14 专项（见 §2）**；URDF→体检→补 tcp/home→入库自动化（1.4 项）；`robot.set_ctrl(q)` 封装寻址+clamp | GUI 拖拽核心依赖 |

## 2. API 测试员实测反馈 → M1 backlog（T1 五条 + T2 五条，含两条 P1）

| # | 问题（T1 实测） | M1 对策 | 归属层 |
|---|---|---|---|
| B1 | simplecore 无安装包，外部用户 sys.path 注入仓库内部路径 | `pyproject.toml` + 可 `pip install` 的包（含版本/依赖锁定）；CI 加「干净环境安装冒烟」 | 打包 |
| B2 | `Track.bounds` 不随几何自动推导，用户手算易出界误判 | bounds 由几何自动计算（property），文档标注语义 | L2/SimpleCore |
| B3 | 无圈数/完赛判定 API，用户自取弧长解缠绕 | 任务层提供 `lap_count()`/`is_finished()`/`lap_times()`（弧长解缠绕内置） | L4 任务层 |
| B4 | 灰度传感器横向坐标排序/正负方向无文档，实验反推 | 显式约定（左→右索引、车体系 +y 为正）写入 docstring+文档+单元测试断言 | L3 传感器 |
| B5 | 无曲线/回放工具，调参靠 CSV 手写分析 | 印证 AC-F4 数据曲线面板优先级；M1 先出 `record()`→快照/时序数据 API（GUI 曲线面板消费同一数据） | L2 快照 + L6 |

### T2 抓放反馈（PASS 0.98mm，但 8 轮失败迭代暴露，v1.2 追加）

| # | 级别 | 问题（T2 实测） | M1 对策 | 归属层 |
|---|---|---|---|---|
| B6 | **P1** | **TCP（工具端）偏置无查询/标定 API**：指尖底=palm 原点 -0.11（finger body -0.06 + tip 半长 0.05，架构师已核对 MJCF 属实），无 API/文档告知；测试员按 -0.06 估算致指尖插桌面 30mm，接触求解爆能把 60g 物块弹飞 10m+，用户无从排查 | ① 资产元数据必带 TCP 位姿（相对末端 body）+ 末端 geom 包络；② L2 提供 `robot.get_tcp()`/`get_ee_pose()`/末端包络查询；③ 资产规格新增 A11 体检项（TCP site 必须显式命名）；④ 文档给「palm≠指尖」图示 | L2 + 资产元数据 |
| B7 | **P1** | **position 执行器重力稳态偏差无文档**：kp=300~1200 带载稳态下沉 ~31mm、xy 偏 15mm；学生按 IK 精确解发 ctrl 必然抓空/撞角 | ① 执行器文档写明稳态误差量级与 kp 关系；② M1 封装默认开 **gravcomp**（v1.5 修正：**仅 XML/MjSpec 声明路径生效**，编译后改数组静默无效——ARCH-GRAV-001 四路径实测，xArm7 沉降 10.1mm→0.00mm）；③ 任务层 `servo_to_pose()` 原语（闭环到位判定+可选重力补偿） | L2 执行器封装 + L4 |
| B8 | **P1**（v1.3 升级，原 P2） | MJCF 无命名 HOME keyframe，用户手凑初始位形**大臂穿桌 8mm 接触锁死肩关节、IK 积分饱和甩飞**（API-013 实证：qpos=[0.281,0.23,-0.929,2.27] 时 upper↔table dist=-0.008），换 3 组角度扫描才找到无穿透位形 | 资产规格 A4 强化：**必须带 `<key name="home">`**（体检断言 `mj_name2id(m, mjOBJ_KEY, "home")>=0`）+ 建议加 retract keyframe；L2 `robot.reset("home")` + `check_self_collision(qpos)` 工具；文档标注安全工作区 | 资产 + L2 |
| B9 | P2 | freejoint 无名时 `mj_name2id` 静默返回 -1 指错地址 | L2 封装显式报错（查不到名字抛异常带可用名列表），不裸透引擎静默行为 | L2 |
| B10 | P2 | 无 IK/FK/到位检测/安全下探原语，学生全自写；高立柱穿桌类问题外部学生无 FK 扫掠工具根本发现不了 | L4 任务层原语集：`ik()/fk()/wait_until_reached()/safe_descend()`（内置扫掠碰撞检查，复用 showcase 61 采样方法）；**直接扩大 1.3/1.5 工时口径（见 §3）** | L4 任务层 |

### v1.3 新增（完整报告审查后）

| # | 级别 | 问题 | M1 对策 | 归属层 |
|---|---|---|---|---|
| B11 | P2 | **求解器数值爆炸静默失败**（API-017 建议③）：接触穿透注入能量物块飞出数米，无任何报错/告警，用户完全无从排查 | L2 步进包装内置 sanity 监测：单步自由体位移/速度超阈值（如 >1m/步、>50m/s）时发 `events kind="solver_warning"`（快照协议 events 通道）+ 日志告警「疑似接触穿透/数值爆炸，检查 TCP 偏置与初始位形」；不中断仿真（用户可自行处理），但绝不静默 | L2 + 快照 events |
| B12 | P3 | 渲染/视频/传感器接口双引擎不统一（API-018）：SimpleCore 走 GraySensorArray+CSV、MuJoCo 走 Renderer+PIL，换后端重写验证代码 | L2 统一 `sim.render()/record()/sensor()` 接口第一批落地（架构 v2 已规划）；record() 与快照协议 §2.3 同源 | L2 |
| B13 | P2（T3 预审建议，测试员提出，架构师采纳） | **四旋翼混控符号约定与姿态映射不可发现**：混控矩阵符号错一处即翻机（showcase 调参记录#11 实证：tau_y 符号反→原地翻机 roll=3.14），外部学生无数值实证工具过不去 | ① L2 提供 `get_mixer()`（混控矩阵+电机布局+符号约定文档）；② `verify_mixer()` 校验工具：逐电机单位激励读 `qfrc_actuator` 数值实证 T/tau 映射（showcase 已验证方法产品化），用户可一键核对自写飞控与平台约定；③ 资产元数据带电机位置/旋向/反扭系数；④ T3 契约面下发时附混控约定文档先行预审 | L2 + 资产元数据 + L4 |
| B14 | P2（v1.4，G6 实测驱动，GUI 拖拽核心依赖） | **运行时场景编辑无 API**：MjSpec 修改后 recompile 重建 model/data，状态丢失；「暂停→摆物块→继续」做不到 | L2 **spec 缓存 + 状态迁移**：常驻 MjSpec 为唯一场景真源；编辑→recompile→qpos/qvel/ctrl **按名字重映射**迁移（body id 稳定性 §0.5 的引擎侧实现）；迁移完成发 scene revision+1（快照协议机制天然衔接，协议零改动）；SimpleCore 侧 World 树本就动态，语义对齐 | L2 + 快照 revision |

### 2b. 完整报告 18 条 → backlog 映射（dev/yan-api a00b3c0，架构师审查通过）

**审查方式**：独立复跑三脚本全部核实——T1 PASS（17.81s/7.03mm/零丢线）、T2 PASS
（0.98mm/零掉落）、API-017 复现成功（cube (4.786,3.961) 距抓取点 5.72m，与报告一致）。
报告方法学合格：外部视角纪律（只读 README+inspect 签名）、AST 提取资产注明出处、
失败迭代如实记录、最小复现可运行。

| 报告编号 | 级别 | 映射 | 说明 |
|---|---|---|---|
| API-001 | P2 | B1 | 安装包 |
| API-002 | P2 | B2 | bounds 自动推导（复现已核实 out_of_bounds=True） |
| API-003 | P2 | B3 | 圈数/完赛 API |
| API-004 | P3 | B4 | 传感器方向文档（报告实测索引0=右，B4 对策文档按实测约定写） |
| API-005 | P3 | B5 | 曲线/回放（AC-F4） |
| API-006 | P3 | B1 附属 | FreeBody 导出面缺失，随包化一并修 `__init__.py` |
| API-007 | P2 | §1 FR-23 | 场景搭建高层 API（缺口表已覆盖） |
| API-008 | P2 | B10 附属 | 关节符号/工具朝向文档+fk_check()，随任务层原语集交付；资产规格文档要求已含 |
| API-009 | P2 | B9 | mj_name2id 静默 -1（复现已核实 adr=12 错指） |
| API-010 | **P1** | B7 | 重力稳态偏差 31mm |
| API-011 | P3 | B10 附属 | 抓取方位对齐：抓放任务模板自动对齐物块朝向 |
| API-012 | P2 | B10 | IK 奇异处理（SVD 截断+限速），showcase 限位感知 IK 产品化 |
| API-013 | **P1** | B8（升级） | 无 HOME keyframe 穿桌锁死 |
| API-014 | P2 | B7 附属 | 执行器带宽/外环增益匹配，并入「控制调参指南」文档 |
| API-015 | P3 | B10 | 安全下探/碰撞感知路径（safe_descend） |
| API-016 | P3 | B10 | 到位检测原语（wait_until_reached，臂/车/无人机共用） |
| API-017 | **P1** | B6 + B11 | TCP 偏置（三层防线）+ 数值爆炸告警 |
| API-018 | P4 | B12 | 双引擎接口统一 |

**B6 回归用例口径更正（重要）**：静态 qpos=ctrl 单点复现**不稳定**（求解器可能收敛住，
测试员 3 种静态变体均未弹飞）；CI 回归用例以 **`user-tests/repro_api017_tcp_bias.py`
动态下探序列**为准（架构师已独立复跑核实，确定性可重复）。修复后断言反转：
物块未飞（距抓取点 <1m）或收到 solver_warning 告警 = PASS。「静态不炸动态炸」
特性本身说明缺陷隐蔽性，B11 告警因此更有必要。

### 2c. 三条 P1 + B11 复测判据（与测试员对齐定稿，dev/yan-api 3e2b6e4 确认）

| 项 | 复测方法 | PASS 判据 |
|---|---|---|
| B6 | `repro_api017_tcp_bias.py` 断言反转 | cube 距抓取点 <1m，或收到 solver_warning 告警 |
| B7 | 静态保持 grasp 指令，量 palm 稳态偏差（开 gravcomp 后）。**工况口径 v1.8（原 v1.4「31mm 工况」文本作废，QA-M1-LIB-001 v1.6 c83c047 / yan-api eb4289e）**：①**前提硬断言 `d.ncon==0`**（干净无穿透位形——yan-api 自查 + 严过关独立复核实证：API-010 原「31mm 重力稳态偏差」实为穿桌接触污染，fl_tip↔table dist=−0.0289、ncon=8、palm 被接触顶起 +31mm 向上，加不加 gravcomp 都是 31mm；31mm 保留为「穿桌污染伪测量」反面案例）；②最差位形 **q=[-1.23, 0.06, 0.02, 0.21]**，静态保持 1s；③**必须带载 60g**（负载 geom 挂 palm；测试部实测 0/0.06/0.15/0.30kg → 无 gravcomp 7.01/7.31/7.85/8.59mm）；④**v1.5：gravcomp 走 XML/MjSpec 声明路径**（ARCH-GRAV-001，编译后直改 `m.body_gravcomp` 数组静默无效）；另跑负向用例：编译后改数组必须被拒绝或自动转 recompile；SO-101 轻载无差异（-0.27mm）数据不能替代 | **<2mm，不放宽**：测试部实测无 gravcomp 空载 median 2.30mm / max 6.20mm（yan-api 2.52/7.06 同量级）、带载 60g 7.31mm（>2mm 有区分度）；MjSpec gravcomp=1 后 **0.00mm**（带载全 0.00）余量充分；复测须带载（空载不得当唯一工况） |
| B8 | 穿桌位形 qpos=[0.281,0.23,-0.929,2.27] → `reset("home")` → `mj_forward` | 零穿透（枚举 d.contact 无 dist<0 的臂↔桌接触对） |
| B11 | 测试员追加负向用例：故意注入穿透位形 | **必须收到 solver_warning 事件**（收不到=FAIL） |
| B13（T3 期） | verify_mixer 双向验证：①正确飞控通过；②**负向用例——故意注入符号错误的飞控** | verify_mixer **必须报出不一致**（只验正向不够，报不出=FAIL；与 B11 同思路，测试员 3b6e301 确认） |

复测执行人：API 测试员（yan-api）；修复通知：研发部直发。判据变更须双方确认并更新本表。
**统一测试原则（测试员确认采纳）**：凡「可校验」类 API（verify_mixer/check_self_collision/
solver_warning 等），验收必须含负向用例——注入错误必须被报出，只验「正确输入能通过」不够。

### 2d. T3 四旋翼实测反馈（v1.7，yan-api user-tests/t3_quadrotor_patrol.py，T3 PASS 2.10cm）

| # | 级别 | 问题（T3 实测） | M1 对策 | 归属层 |
|---|---|---|---|---|
| API-019 | P2 | **freejoint qvel[3:6] 角速度为世界系**，MJCF/文档无提示；姿态微分当机体系用必发散（测试员首版即此坑；零重力+纯角速度实证读数不随姿态旋转） | ① L2 提供 `get_body_angvel(body, frame="body"\|"world")` 显式坐标系参数（默认 body），随 B13 契约面同批交付；② 文档显著标注 qvel 角速度世界系约定（B4 文档族）；③ verify_mixer 校验范围扩到角速度坐标系（负向：把世界系当机体系必须被检出） | L2 + B4 文档 |
| API-020 | P2 | **implicitfast 积分器 qvel 半步交错**：1e-6rad 姿态噪声经 KPA=140 微分 10 步放大到 0.4rad/s 正反馈发散；0.5 系数低通后稳定 | ① 控制调参指南（B7 附属文档）写明「积分器选择×控制增益」交互坑与低通建议（附 T3 实测数据）；② 平台传感器读数提供**可选**滤波参数（默认关闭保确定性；开启走噪声包同种子可复现口径，与 b9 苏算子会签）——不做默认滤波（静默改物理读数违反可校验总则） | L3 + 文档 |
| API-021a | **P1**（v1.7 升级，原 P1 候选拆分） | **状态量超物理合理界零告警**：分配失真正反馈 z 飞升 38m 无任何告警（与 B11 静默爆炸同族，违反总则②） | **B11 sanity 扩展**：除单步位移/速度阈值外，新增「状态量超场景物理合理界」检测（自由体位置超场景 bounds 外扩余量、高度超场景界等，阈值可配置可查询）→ events solver_warning + 日志；**入 M1b 硬门禁**（§2c 新增判据见下表） | L2 + 快照 events |
| API-021b | P2 | **无推力分配原语**：裸伪逆+clip 电机饱和时破坏力矩配比（对角对顶 6N 净推力大但姿态力矩失真）；测试员自写「先牺牲偏航反扭再缩总推力」分配器后稳定 | B13 契约面扩展：① 无人机插件必带 `allocate_thrust()` 分配器（饱和保力矩配比，策略文档化）；② `verify_allocation()` 饱和工况校验（负向：裸伪逆+clip 饱和场景必须报出力矩配比失真）；1.6 插件工时内消化 | L4 无人机插件 |
| API-022 | P3 | 无轨迹生成原语，阶跃 setpoint 过冲 15% | B10 原语集 backlog：trajectory/trapezoid 平滑轨迹生成，**排 M2**（M1b 原语集已满载，过冲有文档调参可绕过，非静默失败族） | L4 |

**§2c 增补判据（v1.7 草案，三方确认后生效）**：

| 项 | 复测方法 | PASS 判据 |
|---|---|---|
| B11 扩展（API-021a，**P1 硬门禁**） | 复跑 `user-tests/t3_quadrotor_patrol.py` 保留的 FAIL 模式代码路径（裸伪逆+clip，v1 参数，dev/yan-api 留档可复跑），**或**等价注入使任一 body 位置越场景界/高度超界（阈值可配置可查询）——两种注入方式任选其一即须触发 | **必须收到 solver_warning 事件**（收不到=FAIL）；warning 可程序化读取（events 通道/d.warning 或平台日志 API），触发时**双值并排打印**（越界物理量实测值+阈值，沿用 B7 双值断言纪律）；对照=**T3 PASS 版全流程**（含航点机动与降落段）solver_warning 计数=0，防机动段正常大速度误判 |
| B13 扩展（API-019/021b，P2） | ① 角速度坐标系：世界系当机体系用的负向飞控必须被 verify_mixer 检出；② verify_allocation 饱和工况：裸伪逆+clip 必须报出力矩配比失真，正确分配器通过 | 负向必报出（报不出=FAIL）；正向通过 |

**会签状态（API-021a 判据）**：**三方已齐，判据生效**——yan-api 已签（三点文本修订全部采纳）；严过关已签（QA-M1-LIB-001 v1.3 ebd9586，C-07 逐字一致）；艾皮安已签（2026-12-30 会签回执逐字接受，b5 落码时 payload 增加 `threshold` 字段使双值可程序化读取，工时 +0.1 人月内 M1b 区间不动）。

**裁决说明**：API-021 候选拆两半——告警缺失是平台责任（用户代码再错平台也必须出声，
与 B11 同族同门禁），升 P1 入 M1b；分配器缺失是原语缺口（用户可自写且测试员已证可解），
P2 随无人机插件交付。C-06 启用时点不变（T3 契约面下发时），新增 B11 扩展判据随 b5 交付即测。

## 3. M1 排期复核（对照产品部 7–11.5 人月重估）

架构 v2 原表 7.5–12.5 人月，Blockly 移除后修订：

| WBS | 内容 | 原估 | 复核 | 说明 |
|---|---|---|---|---|
| 1.1 SimpleCore 内核 | 运动学树/差速/阿克曼/简化四旋翼/碰撞/射线/快照 | 1–2 | **1–1.5** | 循迹 spike 已验证核心；四旋翼动力学可复用 showcase 飞控经验 |
| 1.2 MuJoCoCore 适配 | Backend/MJCF 生成/离屏相机/夹爪验证 | 0.5–1 | **0.5–1** | 抓取+三类 showcase 已趟平主要坑（11 条调参记录直接复用） |
| 1.3 代码 API 层（原低代码层） | L5 用户 API：FR-23 场景契约+控制+传感器+B1–B4+B6–B9（TCP 查询/gravcomp 封装/显式报错） | 2–3（Blockly） | **1.5–2** | v1.2 上调：T2 实证两条 P1+两条 P2 全落 L2/L5；FR-23 契约+10 条 backlog 是实工作，1 人月下限已被 T2 证伪 |
| 1.4 资产库+导入管线 | 真实臂收录体检（SO-101/100、UR5e、xArm7…）/URDF 体检/挂载点 | 1.5–2.5 | **1.25–2.25** | v1.6 下调 0.25：LOD1 派生管线+质量验收 M1 不做（ARCH-LOD-001 v1.1，FE-CONVERT-001 满帧实证）；四资产已入库过审（P1 d1953dc），体检脚本 A1–A12 已成型，长尾风险（URDF）不变 |
| 1.5 任务模板+评分器+任务层原语 | 三模板/场地生成器/评分/回放+B3 判定 API+**B10 原语集（ik/fk/到位检测/safe_descend 扫掠检查/servo_to_pose）** | 1–1.5 | **1.5–2** | v1.2 上调：T2 证明学生自写这些原语要 8 轮失败迭代；showcase 已有参考实现（限位感知 IK/61 采样扫掠/收敛控制）但产品化封装+双引擎适配是实工作 |
| 1.6 三类机器人插件并行 | 臂/车/无人机控制封装与示例（PRD v2.1 新增） | （含于上） | **0.5–1** | showcase 已给出参考实现与判定口径，封装为主 |
| 1.7 GUI 壳+3D 视口（M1 提前集成） | WebView2 壳/中央 3D 视口（状态流+three.js）/运行控制/曲线面板（AC-F4）/代码编辑器 | 1–1.5 | **1.5–2.5** | 预研评审后修订：主轨改「状态流+three.js 直渲」（FE-VIEWPORT-001，核显 60FPS 满帧实证），含 MJCF→three 转换器+状态流协议+交互编辑，前端侧估 2–3 人周（≈0.5–0.75 人月）叠加壳/曲线/编辑器/联调；帧流降为辅助轨（M1 后期按需，不计入下限） |
| 1.8 测试与打包 | CI/安装器/示例+B1 包化 | 0.5–1 | **0.5–1** | |
| **合计** | | 7.5–12.5 | **8.25–12.75** | v1.2：1.3 与 1.5 各 +0.5（T2 实证 backlog 扩大）；v1.6：1.4 −0.25（LOD1 M1 不做）。**T1+T2 两轮外部实测是排期的实证依据**：产品部 7–11.5 的下限口径已被证伪（1.3 按 1 排都不够），建议按 8.25–12.75 向老板呈报（v1.5 前口径 8.5–13） |

**关键假设与风险**：① ~~MJCF→three 几何转换器未验证~~ **v1.6 已消化**（FE-CONVERT-001：
三真实资产 OBJ/STL 全链路+两级数值判据 0 误差，架构师独立复核），M1 第一周改为工程化，
回退帧流的触发概率大幅下降但保留预案；② 资产长尾（URDF 质量）仍是最大不确定项；③ 双人新员工（艾皮安/API 测试员）
产能未计入并行折算，按 2–3 人 3–5 自然月口径不变；④ 本机 780M 为强核显，低配机（UHD 620 级）
帧率承诺须补测后才可对外（NFR-02），WebView2 壳内 WebGL 未验。
**排期与路线均列「待老板拍板」。**

## 4. M1 验收锚点（研发口径）

- AC-C6：纯 API 建场景+放机器人+挂传感器脚本通过（showcase 与艾皮安 scene_api_demo 为基线）；
- AC-H1：四旋翼悬停 ±5cm（showcase 实测 2.5cm，已达标，M1 封装后复测）；
- ROBOT 层 AC-H2~H4 以 PRD v2.1 落盘文本为准；
- **B1–B12 逐条关闭（API 测试员复测确认）**；**三条 P1（B6/B7/B8）为 M1 发布门禁项**——
  B6 回归用例 = `user-tests/repro_api017_tcp_bias.py`（动态序列，修复后断言反转），
  B8 回归用例 = API-013 穿桌位形（qpos=[0.281,0.23,-0.929,2.27]，修复后 reset("home")
  必须无穿透），修复后必须复跑通过。

## 5. 3D 视口路线架构意见（评审 FE-VIEWPORT-001 后，v1.1 新增）

**架构师推荐：A「状态流 + three.js Web 直渲」为主轨，B「MuJoCo 帧流」为辅助轨，C 不做。待老板拍板。**

采纳依据（预研实测 + 架构师复核）：
- 核显 WebGL 实测 31 刚体 PBR+软阴影 720p/1080p 满帧 59.8FPS、1001 刚体仍满帧（余量充足）；
- 帧流管线数据架构师已**独立复跑核实**：720p 合计 12.55ms/帧（render+读回 6.64、JPEG 5.45）、
  1080p 43.9FPS 上限，与报告一致；帧流做主视口的否决点是相机交互每拖动 ≥1 帧周期往返，非带宽；
- **双引擎统一视口**是决定性架构收益：状态快照协议一致则 SimpleCore/MuJoCoCore 共用同一视口
  代码（AC-F1 最省实现）；帧流轨仅 MuJoCoCore 有原生渲染，SimpleCore 需另写渲染器，违背引擎无关纪律；
- FR-23 场景搭建的 GUI 侧「拖拽摆放物体」在 A 路线是本地拾取零往返，B 路线是结构性短板。

**架构约束（M1 规格必含）**：
1. **状态快照协议先行**（比视口本身优先）：L2 每渲染节拍输出引擎无关快照
   （body 位姿+关节角+传感器+仿真时间+序号），视口/曲线（AC-F4/B5）/回放共流；
   录制回放共用同一份数据，视口与曲线天然同步。契约草案由架构师出，钱端方评审前端消费面。
2. **MJCF→three 转换器 spike 前置到 M1 第一周**（A 路线最大未验证项）：
   **v1.6 更新：该未验证项已由 FE-CONVERT-001 v1.0（0617de3）预验证消化**——
   三真实资产（UR5e/SO-101/rebot，OBJ+STL 双格式）全链路走通，M1 第一周改为
   工程化而非可行性验证。**通过判据量化升级（采纳钱端方两级数值判据，进 CI）**：
   ①逐 geom 世界位姿 vs MuJoCo 真值：位置误差 ≤1e-4 m、旋转矩阵元素误差 ≤1e-4；
   ②投影级一致性：同批世界顶点经各自相机投影像素偏差 ≤1px（「目视一致」的
   数学定义，不受光照/材质干扰；三资产×2 视角实测 0.0000px，架构师核验原始 JSON）。
   目视对比截图仍归档作人工抽查。**实现红线（A13）**：视觉网格必须直取编译后
   `mesh_vert/normal/face`（MuJoCo 编译期重定心到惯性主轴帧，直读原始 OBJ/STL
   会全零件错位 0.13–0.42m——架构师逐顶点独立复核证实）。
3. **资产面数预算（v1.6 修订，ARCH-LOD-001 v1.1）**：面数**不作准入硬门禁**——
   三资产+4 台多机 201 万面/114 call 全满帧实证瓶颈在 draw call 非面数。
   硬预算：**单资产渲染子件 ≤64、整场景 draw call ≤2000**（group4 白名单功能件
   计入场景 call）；5 万面为 LOD1 派生触发参考值（LOD1 M1 不做，触发：call>800 /
   场景>150 万面 / 低端 GPU）。pixelRatio ≤2、阴影分级——写入资产规格与前端规范。
4. **诚实边界对外口径**：视口为示意渲染，物理以引擎为准；低配机承诺须补测
   （UHD 620 级帧率、WebView2 壳内 WebGL、mjrf 软渲染兜底）。
5. mjrf（Filament）新事实已核实：官方文档确认 mjr 维护模式、mjrf 为推荐渲染器，
   且本机 mujoco 4.2.0 已带 `mujoco.mjrf` Python 绑定（架构师实测 import OK）——
   若转换器 spike 失败回退帧流轨，优先评估 mjrf 替代经典 mjr（含 opengl_software
   软渲染兜底，补 W6 缺口），核显帧率须补测。
## 6. 两条 P1 的架构对策细化（v1.2 新增，T2 实证驱动）

### B6 TCP 偏置（P1）——「资产元数据 + 查询 API + 体检」三层防线

1. **资产层**：每个臂资产 MJCF 必须显式 `<site name="tcp" pos="..." />`（指尖夹持中心），
   资产清单元数据带 `tcp_offset`（相对末端 body）与末端 geom 包络盒。
   showcase 实证：palm→指尖底 = -0.11（finger body -0.06 + tip 半长 0.05），
   这个数现在只存在于 XML 里，用户按 -0.06 猜就插桌 30mm。
2. **API 层**：`robot.get_tcp()`（世界系位姿，内部 site xpos/xmat 直取）、
   `robot.get_ee_envelope()`（末端包络，安全下探用）；IK 目标语义显式区分
   `ik(target, frame="tcp"|"palm")`，默认 tcp——**把「palm≠指尖」从坑变成显式参数**。
3. **体检层**：资产规格新增 **A11**：tcp site 存在性断言 + FK 验证 site 位置与
   元数据 offset 一致（误差 <1mm）。
4. 回归用例（v1.3 口径更正）：以 **`user-tests/repro_api017_tcp_bias.py` 动态下探序列**
   为准（静态 qpos=ctrl 单点不稳定，求解器可能收敛住——测试员复核+架构师独立复跑均确认；
   动态序列实测 cube (4.786,3.961) 距 5.72m，确定性可重复）。修复后断言反转：
   物块距抓取点 <1m 或收到 solver_warning = PASS。
5. **B11 数值爆炸告警**（API-017 建议③采纳）：L2 步进包装 sanity 监测（单步位移/速度
   超阈值→events solver_warning+日志），杜绝「物块飞出宇宙」式静默失败；
   与 B6 修复互为防线——就算用户仍估错偏置，平台也必须出声。

### B7 重力稳态偏差（P1）——gravcomp 默认开 + 文档 + servo 原语

1. **已核实（v1.5 修正，依据 ARCH-GRAV-001 `docs/gravcomp-finding.md`）**：mujoco 4.2.0
   gravcomp **仅两条路径生效**：① 生成 MJCF 时 `<body gravcomp="1">` XML 声明；
   ② `MjSpec body.gravcomp=1` + `spec.compile()`。**编译后直改 `m.body_gravcomp`
   数组静默无效**（读回 1 但 `qfrc_gravcomp` 恒 0，四路径对照实测）。M1 MuJoCoCore
   生成 MJCF 时**臂链默认 gravcomp=1（走生成路径）**；运行时 `set_gravcomp()` 内部
   走 spec+recompile+按名状态迁移（复用 B14）。实证：xArm7 HOME 带载沉降
   10.1mm→**0.00mm**（XML 与 MjSpec 双路径一致），B7 <2mm 判据有充分余量。
   **负向回归用例（新增）**：调用编译后改数组路径必须被平台拒绝或自动转 recompile
   ——静默无效即 FAIL（与 B9 `mj_name2id` 静默 -1 同族：「读回正常≠生效」）。
   排查纪律：验参数生效必须看物理量（`qfrc_gravcomp`/沉降），不得以读回值为据。
   **G7 候选**：契约面补「model 数组可变性分级表」（哪些数组运行时可改、哪些必须
   recompile），M1 契约设计时定稿。
2. **文档**：执行器封装 docstring 写明「position 执行器带载稳态误差 ∝ 负载/kp，
   未开 gravcomp 时 30mm 量级（T2 实测）」+ kp 选型指引。
3. **任务层**：`servo_to_pose(target, tol=2mm, timeout=3s)` 闭环原语（到位判定+
   超时报告实际偏差），学生不再裸发 ctrl 赌稳态。
4. SimpleCore 侧对应：运动学直摆无此问题，但 API 语义一致（servo 立即到位），
   文档标注双引擎行为差异——这是「简化引擎教学、真实引擎竞赛」定位的正当差异，
   须显式声明而非隐藏。
