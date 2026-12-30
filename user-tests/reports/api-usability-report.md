# API 可用性测试报告（外部参赛学生视角）

- 测试人：严过关团队分身 yan-api（测试部 API 测试员）
- 日期：2026-12-29　环境：Windows 11 / Python 3.13.14 / MuJoCo 4.2.0 / numpy 2.6.0（AMD 核显）
- 方法：以外部用户身份走产品四步工作流（搭场景→放机器人→写算法→验证）。
  **只读 README 与 `inspect` 函数签名，不读 demo/内核实现源码**；
  T2 复用 showcase `arm_demo.py` 的 MJCF 资产（AST 仅提取 XML 字符串常量 →
  `user-tests/assets/arm_table.xml`，未读其控制算法），控制算法全部自写。
- 脚本：`user-tests/t1_line_follow.py`、`user-tests/t2_arm_pick_place.py`
- 运行证据：`user-tests/out/`（t1/t2 轨迹 CSV、t1_run.log / t2_run.log、t2_final.png）

## 一、任务结果总览

| 任务 | 对标 | 判定 | 关键数据 | 独立开发迭代次数 |
|---|---|---|---|---|
| T1 循迹小车（自建赛道：直线1.6m + R0.4m 弯道，非 demo 默认参数） | C1 电赛2024H 简化版 | **PASS** | 无噪声 17.81s 完赛，最大离线偏差 7.03mm；σ=0.05 噪声 7.93mm；零丢线零出界（阈值=半线宽12.5mm） | 2 轮（首轮 P 增益不足弯道偏差34mm，离线 CSV 分析后改 PID） |
| T2 机械臂抓放（桌面+40mm物块+4关节臂） | C3 裁剪版雏形 | **PASS** | 落点误差 **0.98mm**（阈值15mm），落台面、搬运零掉落，两次复跑一致 | **8 轮失败迭代**才通过（v1 解析IK → v2 重力补偿 → v3 雅可比IK+SVD+settle+极坐标避碰） |

结论：**平台底层能力足以完成两类真题任务（无 P0 功能缺陷），但任务层 API/文档缺口使外部学生独立开发成本极高**——T2 的 8 轮失败中至少 5 轮源于"平台知道但没告诉用户"的信息（TCP 偏置、执行器稳态误差、穿桌位形、关节符号约定）。

## 二、问题清单（按「任务/步骤/期望/实际/问题编号/严重度/建议」）

严重度口径：P0 阻断核心流程；P1 严重（用户大概率失败且无法自行排查）；P2 明显增加开发成本；P3 易用性；P4 建议。

### API-001【P2】SimpleCore 无安装包，外部用户只能 sys.path 注入仓库内部路径
- 任务/步骤：T1 / ③import API
- 期望：`pip install simplecore`（或至少仓库根 `pip install -e .`）后 `import simplecore`
- 实际：无 pyproject/setup.py，必须 `sys.path.insert(0, ".../spike/simplecore")`，路径依赖仓库目录结构
- 复现：`python -c "import simplecore"` → ModuleNotFoundError
- 建议：M1 打包（pyproject.toml + 版本化），文档给标准安装命令

### API-002【P2】Track.bounds 不随赛道几何自动推导
- 任务/步骤：T1 / ①搭场景
- 期望：`Track(straight_len=1.6, radius=0.4)` 即可，边界自动=几何包络+余量
- 实际：bounds 默认 (-2,2,-1.5,1.5) 按默认赛道写死；改几何后不手动传 bounds 会出界误判（或漏判）
- 复现：`t=sc.Track(straight_len=3.0, radius=0.8); w=sc.World(t); c=sc.DiffDriveCar(x=2.2,y=-0.8); w.add_car(c); w.step(1)` → `w.out_of_bounds=True`（车仍在赛道起点上）
- 建议：bounds 缺省值改为 None→由 straight_len/radius 推导

### API-003【P2】无圈数/完赛判定 API，弧长 s 需要用户自行解缠绕
- 任务/步骤：T1 / ④验证
- 期望：`track.lap_progress(car)` 或 world 层圈数事件（README 说"弧长进度（圈数判定用）"但只给了裸 s）
- 实际：`nearest_centerline_point` 返回的 s 在起终点从 7.14→0 跳变，用户必须自写 ±lap/2 解缠绕累加
- 复现：车沿赛道过起点线，打印连续两帧 s：`... 5.70 → 0.003`
- 建议：提供单调累计进度/圈数计数器（内核已有全部信息）

### API-004【P3】灰度传感器排的坐标序与正负方向未文档化
- 任务/步骤：T1 / ③写算法
- 期望：README 注明 `sensor_positions(n)` 返回序（左→右？）及车体系 y 正方向
- 实际：只能实验反推（theta=0 时 positions[:,1] 从 -0.036 到 +0.036，即索引0=右）
- 建议：docstring 一行说明 + 示意图

### API-005【P3】无轨迹回放/曲线工具，调参只能 CSV+自写分析
- 任务/步骤：T1 / ③调参
- 期望：平台提供偏差-时间曲线、赛道俯视图叠轨迹的回放工具
- 实际：首轮弯道稳态偏差 34mm，只能手写 CSV 分析脚本定位"偏差集中在弯道段→P增益不足"
- 建议：M1 提供最小 plot/replay 工具（matplotlib 即可，核显无压力）

### API-006【P3】FreeBody 未在包导出面，World.add_body 的类型不可达
- 任务/步骤：T1 / ②放物体
- 期望：`from simplecore import FreeBody`（`World.add_body(body: FreeBody)` 是公开方法）
- 实际：`simplecore.FreeBody` 不存在，须 `from simplecore.world import FreeBody` 摸内部模块
- 复现：`import simplecore; simplecore.FreeBody` → AttributeError
- 建议：加入 `__init__.py` 导出面

### API-007【P2】场景搭建没有高层 API，只能手写 MJCF 字符串
- 任务/步骤：T2 / ①搭场景+②放机器人
- 期望：`scene.add_table(...)`、`scene.add_arm(asset="arm4")`、`scene.add_cube(pos=...)` 级别的搭建 API（PRD FR-23 契约）
- 实际：只能整段手写/复制 MJCF XML；改物块位置要同时改 XML pos 与脚本常量，两处极易失配
- 复现：见 `user-tests/assets/arm_table.xml`（96 行 XML，外部学生需理解 compiler/default/contact/equality 全部概念才能改）
- 建议：M1 资产库 + 场景组合 API 落地；短期先给"参数化模板"（物块位置/桌面高度作变量）

### API-008【P2】关节正方向/工具朝向约定无任何提示，只能数值实验标定
- 任务/步骤：T2 / ③写 IK
- 期望：资产文档说明"绕+y 正角向下、腕总俯仰 +π/2 时指尖朝下"或提供 FK 校验工具
- 实际：首版按常规"正角向上"推 IK，腕取 -π/2 → 夹爪朝天，抓空；靠 mj_forward 逐组角度对比解析式才标定出符号
- 复现：qpos=[0,0,0,π/2] 时 `d.body('palm').xmat[:,2]≈[0,0,1]`（palm 局部+z 朝世界上=指尖朝下）
- 建议：资产 README 附关节符号图 + `fk_check()` 工具

### API-009【P2】freejoint 无名时 mj_name2id 静默返回 -1，qpos 地址错指不报错
- 任务/步骤：T2 / ③读物体状态
- 期望：按名字查 cube 关节地址失败时显式报错
- 实际：`mj_name2id(JOINT,"cube")=-1` → `jnt_qposadr[-1]=12`（fl 之后）→ 越界或读到错误数据；正确做法是按 BODY 查再取 `body_jntadr`，MuJoCo 新手不可能知道
- 复现：`m.jnt_qposadr[mujoco.mj_name2id(m,mujoco.mjtObj.mjOBJ_JOINT,"cube")]` → 12（cube 实际 adr=0）
- 建议：任务层封装 `get_body_pose("cube")`，内部处理 freejoint 命名问题；封装层对 id=-1 抛异常

### API-010【P1】position 执行器重力稳态偏差 ~31mm 无文档、无补偿选项
- 任务/步骤：T2 / ③发关节指令
- 期望：ctrl=IK 解 → 末端到达目标（或文档明示稳态误差量级与补偿方法）
- 实际：静态保持 grasp 指令，palm 实际 z 比指令 FK 低 31.2mm、xy 偏 ~15mm；按精确 IK 发指令必然指尖撞物块角/抓空。showcase README 调参记录 11 条均未提及
- 最小复现：加载 arm_table.xml，qpos=ctrl=[0.281,-0.563,1.01,1.124]，grip=0，mj_step 1s → `d.body('palm').xpos[2]≈0.512`（FK 期望 0.481+0.06 链推算值差 31mm）
- 建议：①执行器文档写明 kp-负载-稳态误差关系；②提供 gravcomp 选项或任务层 `servo_to_pose()`（带积分）原语

### API-011【P3】抓取方位对齐无辅助：夹爪连线随 yaw 转而物块面不转
- 任务/步骤：T2 / ③抓取
- 期望：`align_grasp(cube)` 或文档提示"物块初始四元数需对齐 atan2(y,x)"
- 实际：默认物块轴对齐世界系，夹爪在 yaw=0.281rad 方向闭合 → 夹到棱边，物块被挤走 8cm
- 建议：抓放任务模板自动对齐，或文档显著提示

### API-012【P2】3 自由度化简雅可比近奇异发散，无 IK 服务/奇异位形提示
- 任务/步骤：T2 / ③自写速度 IK
- 期望：平台提供 IK 服务（MuJoCo 本身无官方 IK，平台定位"专业仿真"应补）
- 实际：腕伸展位形 det(Je)≈0.001，阻尼最小二乘直接解发散（palm 甩飞 0.7m）；需自写 SVD 奇异值截断+关节限速才稳定
- 建议：M1 任务层 IK（含限位/奇异处理），或至少示例代码给出数值稳健写法

### API-013【P1】资产无命名 HOME 位姿（keyframe），用户手凑初始位形穿桌锁死
（初评"P1 关联"，研发审查采纳实证后正式升 P1，B8 列门禁——见第四节审查回执）
- 任务/步骤：T2 / ②放机器人
- 期望：MJCF 带 `<keyframe><key name="home" qpos=.../></keyframe>`，`mj_resetDataKeyframe` 一键就位
- 实际：无 keyframe。我按"palm 在物块上方"凑的位形大臂穿桌 8mm（upper geom↔table），接触把肩关节顶死、IK 积分饱和后甩飞；换 3 组角度数值扫描才找到无穿透位形。外部学生没有 FK 扫掠工具根本发现不了穿桌
- 复现：qpos=[0.281,0.23,-0.929,2.27] 时 mj_forward → upper↔table 接触 dist=-0.008
- 建议：所有臂资产必须带 home/retract keyframe + 文档标注安全工作区；提供 `check_self_collision(qpos)` 工具

### API-014【P2】外环增益与执行器内环带宽匹配关系无文档
- 任务/步骤：T2 / ③轨迹跟踪
- 期望：文档说明 position 内环带宽，给出外环增益建议范围
- 实际：Kp=12 滞后 30~40mm（撞物块角击飞），Kp=45 又振荡；试凑到 Kp=8+限速 0.8rad/s+settle 才稳定
- 建议：与 API-010 合并出"控制调参指南"

### API-015【P3】无安全下探/碰撞感知路径原语，直线插值扫到物块
- 任务/步骤：T2 / ③搬运路径
- 期望：`move_to(pose, avoid=[...])` 或示例给出两段下探模板
- 实际：任务空间直线插值必伴随大臂扫掠；需手工设计"径向伸出+高位摆渡（z=0.60）+两段下探"极坐标路径，并用 mj_forward 逐点扫穿透
- 建议：M1 提供路径检查工具（沿插值采样查接触）；短期在示例中给模板

### API-016【P3】无"到位检测/等待收敛"原语，固定时长切换阶段不可靠
- 任务/步骤：T2 / ③阶段状态机
- 期望：`wait_until_reached(target, tol)`；showcase 调参记录#7 已承认固定时长开环不可靠但只给了车臂收敛式方案
- 实际：未收敛即切段导致累积偏差撞飞物块；自写 settle（误差<3mm 才进下一段）后一次通过
- 建议：任务层通用 `settle/wait_reached` 原语（臂/车/无人机共用）

### API-017【P1】工具端（TCP）偏置无查询 API，估错即物理爆炸且无从排查
- 任务/步骤：T2 / ③算抓取高度
- 期望：`get_tcp("palm")` 返回指尖末端位姿/包络，或资产元数据标注
- 实际：指尖底=palm 原点 −0.11（finger body −0.06 + tip 半长 0.05），需读 MJCF 逐级累加。我按 −0.06 估算 Z_GRASP=0.481 → 指尖底 0.371 插入台面（0.40）29mm → 接触求解持续注入能量把 60g 物块弹飞（v3 迭代实测飞出 10m+、落地 x=35m）。用户侧现象"物块凭空飞走"，无任何报错/警告
- 最小复现：**`python user-tests/repro_api017_tcp_bias.py`**（独立脚本，已验证：错误偏置下探序列后 cube 落在 (4.79, 3.96)，距抓取点 5.72m，退出码 0=复现成功）。注意：静态 qpos=ctrl 单点复现不稳定（求解器可能收敛住），需带轨迹下探的动态序列才稳定触发——这正说明该缺陷对用户的隐蔽性
- 建议：①资产元数据带 TCP 位姿；②`get_tcp()`/末端包络查询 API；③求解器异常检测（单步位移>阈值时向用户告警"接触穿透/数值爆炸"而非静默继续）

### API-018【P4】渲染/视频/传感器接口两套后端不统一
- 任务/步骤：T1+T2 / ④验证
- 期望：统一的 `sim.render()/sim.record()/sim.sensor()` 接口（SimpleCore 与 MuJoCoCore 同形）
- 实际：SimpleCore 走 `GraySensorArray.read`+CSV；MuJoCo 走 `mujoco.Renderer`+PIL 自存 PNG；用户换后端需重写全部验证代码
- 建议：L2 统一接口层（架构 v2 已规划，建议把 render/record 纳入第一批）

## 三、给研发部的优先级建议

1. **P1 三条先修**（API-010 / API-013 / API-017）：共性是"平台内部知道、用户不可见"的物理信息——TCP 偏置、执行器稳态误差、安全位形。补文档+keyframe+查询 API 成本低、收益最大。
2. **任务层原语包**（API-009/012/015/016）：`get_body_pose / ik / move_to(settle) / check_collision` 四件套可把 T2 类任务的外部开发成本从 8 轮迭代降到 1~2 轮。
3. **SimpleCore 打包与判定 API**（API-001/002/003/006）：小改动，直接决定"外部学生第一印象"。
4. 求解器数值爆炸告警（API-017 建议③）：防止"物块飞出宇宙"式静默失败，测试部后续会把它列入验收判据。

## 四、研发回执（2026-12-29，高见远 gao-jianyuan-3）

两条 P1 已全部采纳并落盘（dev/gao-jianyuan f3a120f + 4a9c256，`docs/m1-api-contract-checklist.md` v1.2 + `docs/asset-spec-ai-pian.md` v1.3）：
- API-017 → B6：资产强制 `<site name="tcp">` + 元数据 tcp_offset/末端包络（A11 硬性体检）；L2 `get_tcp()/get_ee_envelope()`，IK 默认 `frame="tcp"`；最小复现转 CI 回归用例。
- API-010 → B7：MuJoCo 4.2.0 `gravcomp="1"` 已实测可用，M1 臂链默认开；执行器文档写稳态误差量级（引用本报告 31mm/15mm 实测）；任务层 `servo_to_pose()`。
- API-013 → B8：资产必须带 `<key name="home">` + `reset("home")`；API-009 → B9：封装显式报错；API-012/015/016 → B10：ik/fk/wait_until_reached/safe_descend 原语集。
- 排期影响：M1 合计 8.5–13 人月（+1.0）。两条 P1 列为 M1 发布门禁项，**修复后由本测试员复测确认关闭**（复测脚本即 repro_api017_tcp_bias.py，修复后断言反转）。

注意：研发引用的"qpos 单点+grip 2s → x>10"口径经我方复核**不稳定**（静态可收敛住），已更新为动态序列复现脚本（见 API-017），CI 用例请以 `user-tests/repro_api017_tcp_bias.py` 为准。

### 审查回执（2026-12-29 第二轮，契约清单 v1.3，dev/gao-jianyuan a706bf9）

研发以**独立复跑**方式审查通过：三脚本导出临时目录真实运行，T1（17.81s/7.03mm）、T2（0.98mm）、API-017 复现（cube (4.786,3.961)，5.72m）数字与本报告完全一致，确定性确认。处置：
- B6 回归口径采纳我方更正：以动态序列脚本为准，静态口径作废；修复后断言反转（距抓取点 <1m 或收到告警 = PASS）。
- **API-013 → B8 升 P1**，门禁扩为三条（B6/B7/B8）；B8 回归用例=穿桌位形 qpos=[0.281,0.23,-0.929,2.27]，修复后 reset("home") 必须无穿透。
- API-017 建议③ → 新增 **B11**：L2 步进 sanity 监测（单步位移/速度超阈值 → events `solver_warning` + 日志告警），快照协议 events kind 枚举向后兼容新增。
- API-018 → **B12**：双引擎 render/record/sensor 统一接口第一批。
- 18 条全量映射入契约清单 §2b，无遗漏无重复计；API-004 传感器序按我方实测「索引0=右」定稿（推翻研发原草案"左→右"）。
- 合 main：分支内容审查通过，按门禁流程由 team-lead 统筹随 M0 收尾批次合并。三条 P1 修复后由本测试员按 v1.3 §2b 口径复测关闭。

### 复测判据定稿（2026-12-29 第三轮，契约清单 §2c，dev/gao-jianyuan ad20de6）

双方确认的复测判据（变更须双方确认并更新 §2c，修复通知研发直发本测试员）：
- **B6**：`repro_api017_tcp_bias.py` 断言反转——cube 距抓取点 <1m 或收到告警 = PASS。
- **B7**：开 gravcomp 后 palm 稳态偏差 **<2mm**（架构师注：预期目标非承诺值；M1 实测若求解器残差量级不支持，须与测试方协商调阈值并记录依据，**不得静默放宽**）。**负载工况口径（v1.4 §2c，0db25ab，我方已确认）**：必须按 T2 的 31mm 偏差工况复测——showcase 自建臂 kp=300~1200 带载 60g；SO-101 轻载高增益（kp=998，偏差仅 -0.27mm，gravcomp 开关无差异）数据不能替代，该工况下 gravcomp 收益不可测。
- **B8**：穿桌位形 qpos=[0.281,0.23,-0.929,2.27] → reset("home") → mj_forward 枚举 d.contact 无 dist<0 的臂↔桌接触对 = PASS。
- **B11**：负向用例——注入穿透后必须收到 solver_warning 事件，收不到 = FAIL。

### T3 预审建议采纳（2026-12-29 第四轮，B13，dev/gao-jianyuan ef86ba0）

我方对后续 T3（四旋翼）测试的预审建议被采纳入 backlog **B13**：混控符号约定/姿态映射对外部学生不可发现（研发一手实证：tau_y 符号反→原地翻机 roll=3.14；roll_d/pitch_d 映射反→飞偏 39m），与 B6 TCP 偏置同构。对策四件：①`get_mixer()` 混控矩阵/电机布局/符号约定查询；②`verify_mixer()` 一键数值实证校验（逐电机单位激励→读广义力→核对 T/tau 映射，研发调参方法产品化）；③资产元数据带电机位置/旋向/反扭系数；④T3 契约面混控约定文档先行给测试方预审。

由此确立 M1 核心设计原则（与 B6/B7/B8 共同）：**物理约定必须可查询、可校验，不允许用户靠数值实验反推**。

### 契约共建收官（2026-12-29 第五轮，§2c 增补，dev/gao-jianyuan 7739712）

- B13 判据入 §2c：verify_mixer **双向验证**——①正确飞控通过；②注入符号错误飞控必须报出不一致（报不出=FAIL）。
- 我方负向用例建议升格为**统一测试原则**入 M1 测试总则：凡「可校验」类 API（verify_mixer / check_self_collision / solver_warning 等），验收必含负向用例——注入错误必须被报出，只验"正确输入能通过"不够。理由：校验工具静默放过错误比没有工具更危险（用户会误信）。
- 两条总则配对：产品总则「物理约定可查询可校验」×测试总则「可校验的功能本身也要被校验」。
- 契约共建收官状态：B1–B13 backlog + §2c 五条复测判据 + 两条总则。后续动作：P1 修复通知→按 §2c 复测；T3 契约面成形→测试方预审。
- 收官后增补（v1.4）：B7 负载工况口径（见上）；新增 **B14** 运行时场景编辑（spec 缓存+状态迁移，GUI 拖拽依赖）；G1–G6 场景 API 缺口清单入契约 §1b（attach option 静默丢失 / touch 挂 weld 恒 0 / qpos 布局不可裸切等，与 API-009/B9"静默错指"同族）。**T4 候选（M1 场景 API 测试）**契约面成形时发测试方预审。
- 收官后增补（v1.5，acfe240，ARCH-GRAV-001 / gravcomp-finding.md 1f6c51f）：gravcomp 根因定案——**编译后直改 `m.body_gravcomp` 数组静默无效**（读回 1 但 `qfrc_gravcomp` 恒 0）；XML 声明或 MjSpec+recompile 路径完全有效（xArm7 带载沉降 10.1mm→0.00mm）。对复测的影响（已纳入我方复测清单）：
  1. B7 <2mm 判据与 T2 负载工况口径不变（正确路径实测 0.00mm，余量充分）；
  2. **B7 附属负向用例**：M1 若暴露 set_gravcomp() 类 API，"编译后改数组"路径必须被平台拒绝或自动转 recompile——静默无效即 FAIL（B11/B13 负向原则同族）；
  3. **验证纪律**：判定 gravcomp 生效必须看物理量（`d.qfrc_gravcomp` 非零 / 末端沉降），不得以 `m.body_gravcomp` 读回值为据——读回正常≠生效（B9 静默坑同族）。断言实现口径（研发建议，我方采纳）：同时覆盖两面——`m.body_gravcomp` 读回值（记录用）+ `d.qfrc_gravcomp` 对应 dof 非零（判定用），失败消息两者并排打印，便于定位同族静默坑；
  4. G7 候选「model 数组可变性分级表」进 M1 契约面，与 T3/T4 一起发测试方预审。

## 五、诚实声明

- 两任务最终均 PASS，但 T2 是在 8 轮失败迭代（含 3 次物块被击飞/弹飞、2 次关节锁死、1 次 IK 发散、1 次夹空、1 次抓棱边挤走）后达成；全部失败过程与根因已如实记录在上表。
- T2 的 MJCF 场景资产复用自 showcase `arm_demo.py`（已注明出处，AST 仅提取 XML 常量）；控制算法（IK、轨迹、状态机、settle、判分）全部自写，未参考 demo 实现。
- T1 完全独立（含赛道参数、PID、丢线策略、完赛判定），仅参考 README 与 inspect 签名。
- showcase README 的公开调参记录 #1（角度单位）、#2（初始姿态）、#4（contact exclude）在开发中确实起到作用，已计入"文档够用"部分；但其未覆盖的 #TCP/#稳态误差/#穿桌 恰是本次最大卡点。
