# M1 API 可用性报告（T3 四旋翼巡查 + T4 场景搭建/车臂组合）

- 测试员：yan-api（噜噜创新创业有限公司测试部，外部参赛学生身份）
- 日期：2026-12-30 · 分支 dev/yan-api · 环境：MuJoCo 4.2.0 / numpy 2.6.0 / Python 3.13 / Win11 AMD 核显
- 编号延续 M0 报告（API-001~018，见 api-usability-report.md），本报告 API-019 起。
- 纪律照旧：不修产品代码；控制算法全部自写；MJCF 资产复用注明出处（quadrotor.xml 来自 showcase quadrotor_demo.py AST 提取；so101_platform.xml 来自 dev/ai-pian e5ede9e git archive 只读导出）。
- T4 按 team-lead 指示以现有 API 面（MjSpec + 平台增强资产）测试，产品化 pip 包落库后复测。

## 一、任务结果总览

| 任务 | 脚本 | 结果 | 关键指标 | 失败迭代 |
|---|---|---|---|---|
| T3 四旋翼巡查 | user-tests/t3_quadrotor_patrol.py | **PASS** | 悬停稳态 2.10cm（AC-H1 最后1s口径）；航点≤0.92cm；零碰柱；落坪 0.0cm | 5 轮 |
| T4 场景搭建+车臂组合 | user-tests/t4_scene_mobile_arm.py | **PASS** | 驻车误差 3.0mm；tcp↔物块接触=True；臂↔桌最大穿透 −0.18mm（阈值>−2mm） | 6 轮 |

两条测试总则贯彻：混控校验带符号翻转负向自检（T3 内置并通过）；API-024 摩擦语义做双向实证（见下）。

## 二、问题清单（API-019 ~ API-028）

### API-019 · P2 · freejoint 角速度坐标系不可发现（世界系）
- 步骤：T3 姿态环直接取 `d.qvel[3:6]` 当机体系角速度。
- 期望：文档/查询 API 明示坐标系；或 `get_body_angvel(body, frame=...)`。
- 实际：qvel[3:6] 是**世界系**，姿态环反馈错系→振荡发散。零重力+纯角速度注入实验实证。
- 建议：`get_body_angvel(frame="body"|"world")` 默认 body + 文档显著标注；verify_mixer 扩到角速度坐标系校验（负向：世界系当机体系用必须被检出）。
- 研发裁决（高见远 v1.7 §2d）：采纳，零重力实证方法保留为回归用例。

### API-020 · P2 · implicitfast × 高增益微分交互坑无文档
- 步骤：T3 姿态 KPA=140 直接发散。
- 实际：implicitfast 半步交错使 qvel 带 1e-6 rad 量级噪声，高增益微分 10 步放大到 0.4 rad/s。
- 建议：调参指南收录交互坑（附实测数据）；平台滤波**可选参数默认关闭**（默认滤波=静默改读数，违反可校验总则），开启走同种子可复现口径。
- 研发裁决：采纳（v1.7），与苏算子 b9 会签。

### API-021 · P1（拆分 021a）· 饱和/越界零告警 + 分配器缺失
- 步骤：T3 v1 裸伪逆+clip 饱和。
- 实际：力矩配比被破坏，z 飞升 **38m 全程零告警**（数据保留于脚本注释与 out/）。
- 拆分裁决（v1.7）：**021a 升 P1 入 M1b 硬门禁**——B11 sanity 扩展「状态量超物理合理界」→ solver_warning+日志；§2c 判据三点修订我方已签（具体脚本路径或等价注入任选其一即须触发／T3 PASS 版全流程对照计数=0／warning 可程序化读取+双值并排）。**021b P2**：allocate_thrust+verify_allocation 入 B13 扩展。
- 参考实现（供艾皮安产品化复用，021b）：姿态优先推力分配——先牺牲偏航反扭分量、再等比缩总推力，保持 roll/pitch 力矩配比优先；实现见 t3_quadrotor_patrol.py `solve_thrust`。

### API-022 · P2 · 无轨迹生成原语
- 步骤：T3 航点位置阶跃指令。
- 实际：15% 过冲+长收敛；须自写梯形速度规划+速度前馈。
- 建议：`move_to(waypoint, vmax, amax)` 任务层原语（与 B10 同族）。

### API-023 · P2 · MjSpec.add_actuator 参数名与 XML 不一致
- 步骤：T4 按 XML `<motor site="...">` 直觉写 `add_actuator(site=...)`。
- 实际：TypeError——Spec API 须 `target=` + `trntype=mjTRN_SITE`；同类 `add_geom` 无 `priority=` 关键字（须属性后赋）。
- 建议：XML↔Spec 参数对照表入文档；或 add_actuator 支持 site= 别名。

### API-024 · P2 · 接触摩擦 max 语义静默吃掉推力（双向实证）
- 步骤：T4 滑撬 friction=0.05 置于 friction=0.9 地面，20N 推力行驶。
- 期望：学生直觉取平均或取小者；至少可查询生效摩擦。
- 实际：MuJoCo 按两 geom **取 max**→生效 0.9，静摩擦吃掉推力，12s 仅挪 7.8mm。曾误诊为「site motor 对 freejoint 推力未映射」（qfrc_actuator 读数正常，实为 qfrc_constraint 抵消）。
- 负向自检（双向）：skid(0.05)×floor(0.9) 生效 0.9=max ✓；skid.priority=1 后生效 0.05 ✓。证明是平台语义而非偶然。
- 建议：`get_contact_friction(pair)` 查询 + 文档显著标注 max 语义与 priority 用法；底盘原语内置合理摩擦配置。

### API-025 · P1 建议 · attach 后 keyframe 语义错架（静默）
- 步骤：T4 `s.attach(so, prefix="so/", frame=f)` 后 `mj_resetDataKeyframe(m,d,"so/home")`。
- 期望：只复位臂到安全位形（B8 语义）；或平台拒绝/变换 freejoint 段。
- 实际：key_qpos 扩为全模型帧，freejoint 段=**搭建时父场景位形快照**——整帧 reset 把 cube/cart 一起瞬移回搭建位形，无任何告警。若场景已运行再 reset，物块/底盘位置全部回滚，学生极难定位。
- 绕行：手取臂关节段写 qpos/ctrl（见脚本）。
- 建议：与 B8 合并验收——attach 场景下 `reset("home")` 必须只复位子模型关节或显式报「帧含外部位形」警告；负向用例：attach+运行后 reset，cube/cart 位形不得被静默回滚。

### API-026 · P2 · 无工作空间/可达性查询
- 步骤：T4 初版按 T2 习惯设桌高 0.30。
- 实际：SO-101 装车后 tcp 最高 ~0.28，物块不可达且无任何提示；自建数值扫描才发现，任务被迫改矮桌 0.10（学生期望 vs 现状：任务设计被 API 缺口反向绑架）。
- 建议：`workspace(robot)` / 可达性预检 API（B10 ik 族配套）。

### API-027 · P3 · 静态 geom 幻影质量
- 步骤：T4 桌面 body 无 freejoint、geom 未设 mass。
- 实际：按 density=1000 自动算出 30kg 静物质量，body_mass/subtree 读数被污染，物理量校验（B7 纪律）会被误导。
- 建议：add_table 类原语 static=True 默认无惯性；文档标注 density 默认行为。

### API-028 · P2 · site 不参与碰撞，tcp 判 touch 必失败
- 步骤：T4 以 tcp site 读数收敛到物块中心（重合 0.1mm）。
- 期望：学生直觉「tcp 到了就是碰到了」。
- 实际：site 无碰撞体，d.contact 恒无 tcp↔cube 对；须压到物块下方 12mm 让指节实体 geom 接触。
- 建议：`check_touch(a,b)` 任务层 API 显式用实体 geom；文档标注 site≠碰撞体（与 B6 tcp_offset 元数据配套）。

### G1 复证（供 option 合并策略负向用例，高见远已定稿「默认冲突报错+option_policy 显式覆盖」）
实测对照（探针输出，attach 默认 warning 策略）：

| 字段 | 子模型声明 | attach 后实际 | 静默劣化 |
|---|---|---|---|
| timestep | 0.005 | 0.002（父） | 步长减半，性能损耗 |
| iterations | 10 | 100（父默认） | 求解开销 10 倍 |
| ls_iterations | 20 | 50（父默认） | 同上 |
| cone | elliptic | pyramidal（父默认） | **接触物理语义改变** |
| impratio | 10 | 1（父默认） | **摩擦锥阻抗比劣化 10 倍** |
| integrator | implicitfast | Euler（父默认） | **积分器降级，稳定性语义改变** |

仅 1 条 warning 文本，无程序化事件；cone/impratio/integrator 三项是物理级劣化而非性能项——支撑「默认冲突报错」策略。负向用例建议：attach 冲突未显式覆盖时必须报错（warning 不算），显式 option_policy 覆盖后逐字段读回校验双值并排。

## 二·补 · B7 复测口径更正（2026-12-30，自查发现，须契约方知悉）

准备 C 组复测脚本时复核 API-010 原「31mm 重力稳态偏差」最小复现（qpos=ctrl=[0.281,-0.563,1.01,1.124]，1s），发现：

- **实测 31.0mm 的真实来源是穿桌接触**：`mj_forward` 后 d.contact 已含 fl_tip↔table dist=**−0.0289**（指尖穿桌 29mm，与 API-017 同根因），接触把指尖顶起 **+31mm（向上，非重力下沉）**；加不加 gravcomp 都是 31mm（31.0 vs 31.2），证明与重力补偿无关。
- **干净无穿透位形扫描**（60 随机位形中 25 个无接触，静态保持 1s，palm 位移）：无 gravcomp **中位 2.52mm / max 7.06mm / p90 5.41mm**；MjSpec gravcomp=1 后 **全部 0.000mm**（qfrc_gravcomp 非零 5 dof；body_gravcomp 读回 7 个臂 body=1）。
- **结论**：①API-010/B7 问题本身仍成立——position 执行器确实存在重力稳态偏差且无文档、无 gravcomp 封装；但**量级是 2.5~7mm（max 7.06mm @ q=[-1.23,0.06,0.02,0.21]）而非 31mm**，31mm 是穿桌接触污染的误读，我方原报告口径应予更正；②**<2mm 判据在干净工况下更稳**：无 gravcomp max 7.06mm > 2mm（有区分度、非伪判据），gravcomp 后 0.00mm（余量充分）；③复测工况建议明确为「**无穿透位形静态保持 1s**」，取扫描最差位形 q=[-1.23,0.06,0.02,0.21]；④此发现反过来是 API-017/B6「穿桌→接触爆能」的又一实证：穿桌不仅弹飞物块，还会让 31mm 稳态偏差测量完全失真。
- 执行脚本：`user-tests/m1/c_group_retest.py`（B6/B7/B8 三条，双值并排，当前基线三维 FAIL=缺陷仍存在）。

## 三、卡点计时（喂 UX 规范）

| 卡点 | 定位耗时（约） | 根因类型 |
|---|---|---|
| API-019 世界系角速度 | ~40min（含零重力实验） | 坐标系约定不可发现 |
| API-020 微分噪声放大 | ~30min | 积分器×增益交互无文档 |
| API-021 饱和飞升 | ~50min（含伪逆重推） | 分配器缺失+零告警 |
| API-024 摩擦 max | ~35min（先误诊推力映射，efc_force 明细才定位） | 语义反直觉+生效值不可查询 |
| API-025 keyframe 错架 | ~25min | attach 语义静默 |
| API-026 可达性 | ~30min（数值扫描） | 查询 API 缺失 |
| T3 合计 5 轮失败 / T4 合计 6 轮失败 | | 与 M0 T2 8 轮同构：坑集中在「平台内部知道、学生不可见」 |

## 四、诚实声明

- T3/T4 最终 PASS，但分别经 5/6 轮失败迭代，全部失败与根因如实记录（脚本注释【卡点】标记+本报告）。
- T4「差速底盘」为 freejoint+site 推力+低摩擦滑撬简化模型，**非真实轮系**；T4 桌高 0.10 是因 API-026 可达性缺口反向修改任务设计，非原始意图（0.30 桌）。
- T4 曾误诊「site motor 推力未映射 freejoint」，经 efc_force 明细更正为摩擦 max 语义（API-024），误诊过程保留供 UX 参考。
- 控制算法（级联飞控、混控实证、推力分配、梯形规划、PD+积分驻车、SVD IK、接触判分）全部自写；资产出处见文首。
- P1 三条复测（B6/B7/B8）判据就绪，dev/ai-pian 最新 e5ede9e 仍为资产管线，等修复通知即测。

---

## 二·补2 · C-02 lulusim 证据虚挂更正（v1.7 终裁退回，2026-12-30）

严过关 0f3b0bd 终裁：v2 的 C-02「带载 60g」**虚挂**——SO-101 资产 gripper body
有显式 `<inertial mass="0.087">`（assets/so101_platform.xml L167），MuJoCo 质量
聚合对显式 mass body **忽略子 geom mass**：`add_geom(mass=0.06)` 后总质量差
实测 =0.0000，负载没进动力学，「开/关双 0.00mm」是假 PASS。我的标签串描述的
工况实际不存在。此为 MuJoCo 显式 mass 优先级知识盲区，如实记录为第二个反面教材
（第一个=31mm 穿桌污染）。

**重做（c_group_retest_v3.py，判据 v1.7）**，整改对齐终裁四条：
1. 挂法改「无显式 mass 子 body + density 折算」：`gripper.add_body(name=
   'payload_body', pos=[0,0,-0.06])` + BOX geom `density=0.06/(8*0.02³)`
   → 质量差实测 **0.060000kg**（before 84.70545 / after 84.76545）落盘。
2. 证据含**总质量差分断言**（payload_mass_before/after/delta_kg + assert）——
   v1.8 审计「带载类必须质量差」预对接。
3. **qfrc_gravcomp 三段序列** ON→OFF→ON = **0.7147/0.0000/0.7145**（与严过关
   示范值逐位吻合）——通道活性证据，补上「双 0.00 缺活性」的洞；每段读量前
   重取 `arm._view._m/_d`（口径⑦：recompile 替换对象，旧句柄读缓存值）。
4. C-01 收编 get_tcp↔site 一致性断言（实测 gap=0.0m，双值落盘）——严过关
   代测项（0/1.7e-18m）转正进我的 v3。

结果：C-01/02/03/04 全 PASS，criteria 统一 **QA-M1-LIB-001 v1.7**，证据目录
evidence_lulusim/ 重刷（commit_sha=c9f4ad6），v1.7 审计工具自测 30/32（仅
C-05/07 归 b5）。**诚实声明**：带载工况下封装路径漂移仍 0.00mm——v1.6 已裁
SO-101 轻载高增益判别力弱、不可替代 showcase 主口径，v3 的价值在「负载真实
进入动力学 + 通道活性可证」，而非用 SO-101 证伪 gravcomp；ON/OFF 双 0 的
区分度证据以严过关 showcase 主口径（1.03/7.75mm）为准。

同类假设自查：T4 的 cube/cart geom mass 挂在**新建无显式 mass body**（合法，
且 T4 判分不依赖负载精度）；裸基线 c_group_retest 挂 showcase palm 已由严过关
硬证 0.060000 生效——除 v2 C-02 外无第二处虚挂。

---

## 三、T3' 四旋翼 lulusim 实测（V1 派单第 3 件，2026-12-31，被测 dev/ai-pian ada3985）

**API 面核对（Q1~Q4 终答 vs 实测）**：add_quad(name,*,pos,option_policy)（无 target，
骨架 v2 假设已纠正）；physics_dt=0.002 ✓；qpos_layout 全量 `drone/drone_free.*` 前缀 ✓；
actuator_names=[t1..t4]、QuadController.verify_against() 给 mix(4×4)/params/mass/hover ✓
（Q1 mixer 可查询坐实）；get_pose() 公开位姿面可用 ✓。**live 面**：`--preset quad` 起服务
横幅 dt=0.002s，/health presets=['so101','track','quad'] ✓（钱端方选择器零改动可见）。

**判分（外部学生口径，控制器自写）**：
- H1 自写 PD 悬停 5s：最大偏差 **0.00cm**、sw=0 → **PASS**
- H2 平台 QuadController 三角航点（对照）：误差 **0.15/0.13/0.13cm**、sw=0 → PASS
- examples/quad_hover.py 独立复跑：悬停 2.42cm/航点 0.50/0.42/0.50cm/sw=0，**与艾皮安
  实测输出逐项吻合**（RTF≈24x 也实录）

**负向四条（对照艾皮安单测独立复现）**：
- N1 全零推力：**z_start=1.06 复验 ✓**（+0.06 抬升坑——pos 是放置点非质心起始，
  docstring 已写明但外部直觉必踩，我第一版 H1 断言 zi=1.0 也因此白丢 6cm）；
  0.2s 实测 0.86184 vs 理论 0.8638（偏差 0.2%）；落地静停 z=0.04996；无 NaN → PASS
- N2 clamp：10N→6.0、−3N→0.0 **双通道读回一致**（state.ctrl + get_ctrl）→ 可观测下限
  成立；**events_on_clamp=0**（无告警痕迹）。艾皮安口径「读回即证据」vs 总则一「静默
  改读数必出声」的冲突**留高裁（API-033 候选，不预设立场）**
- N3 events：正常悬停 0 告警 + 排空二读=0 ✓；`set_sanity_thresholds(disp_m=1e-4)`
  正式通道收紧后阶跃激励收到 3 条 → 通道活防永真 ✓
- N4 mixer：t4 独增 0.5N，mix 预测 (τx,τy,τz)=(−0.085,−0.085,+0.008)，实测 qvel[3:6]
  增量符号 (−,−,+) **三轴全对齐** → 混控约定与实现一致 ✓

**意外正面证据**：我调 H1 时阻尼项符号写反（下坠减推力=正反馈）致无人机冲到 z=15.7m，
**平台 bounds 监测连发 1500+ 条 solver_warning**（越界 z>4.6 每帧报）——API-021a 状态量
越界告警在 quad/SimpleCore-free 路径实弹生效，等价 C-07 判据的独立旁证。误诊过程留档
（脚本注释「迭代2记录」），符合「失败如实记录」纪律。

**结论**：T3' 判分 PASS（H1 自写控制器与 H2 平台对照双过），quad 外部可用性达标；
API-033（clamp 静默性）待高见远裁。证据：user-tests/m1/t3p_quad_results.json。

**API-033 处置（高见远 033dbc5 批裁①现状合规关单）**：滤波改读数、clamp 改写值
且读回通道如实反映终值——劣化可自证，总则一不适用。我 N2 双通道读回断言即正确
出证姿势；「clamp 场景 events==0」由艾皮安写进 quad 单测锁死 + events 契约显式
例外（与 gravcomp 并列）→ 复测清单加一条核对；V1.1 统一限流版 ctrl_clamped
notice 进 backlog。T3' 证据已按 QA-M1-C-EVIDENCE 整改为正式包（严过关四条：
四键/manifest/全量 jsonl 1523 条+首末原文+z_peak 22.64m excess 18.04m/旁证定位），
目录 evidence_t3quad/T3-QUAD/，被测态 sha=ada3985（勿与 c9f4ad6 混）。

## 四、API-031/032/033 修复验收复测（2026-12-31，被测 main af83bbf，11/11 PASS）

复跑基线：`temp/api31` 隔离检出 @ **af83bbf**（tag 后 main，含 02ee7f6/7b98dd5/2399746
三笔，804e408 起全部 IN-MAIN，逐笔 `git merge-base --is-ancestor` 校验通过）。
脚本 `user-tests/m1/api31_32_33_retest.py`；证据 `user-tests/m1/evidence_api31/`
（四键 result_json + manifest + 每条判据单独 json + 全量运行 log）。

### 三条判据逐条结论

| 判据 | 结论 | 关键观测值 |
|---|---|---|
| A1 scope 三档归因 + worst_robot_m | **PASS** | 全量 worst_m −46.0mm（scene 档沉球）／worst_robot_m −8.9mm，二者分离；`worst_robot_m` 与「include_scene=False 的 worst_m」逐位自洽（差 <1e-12） |
| A2 include_scene=False 归零 | **PASS** | 25 对 → 20 对，scene 档 5 对全剔除且数量守恒（非清空）；机器人相关对保留 |
| A3 门面透传/默认兼容 | **PASS** | 默认参数 == include_scene=True（n_contacts 24/24、worst_m 逐位等）；check_self_collision 亦带 worst_robot_m，qpos 漂移 **0.0**（B4 读无副作用契约） |
| A4 sweep 只计机器人对 | **PASS** | 61 点扫掠 first_hit=`arm/fixed_jaw_sph_tip1↔gripper_knife_geom`（robot_scene），pair_scopes 无 scene；对照全量报告 scene_pen=5 → 真过滤非无数据；samples<2 显式 ValueError |
| A5 恒 blocked 解除 | **PASS** | 自建场景（臂/物无固有重叠）空旷目标：**safe=True / blocked=False / blocked_at=null**；污染对照 all=4 vs robot=0 成立 |
| B1 API-032 负向 | **PASS** | sphere 三元组 `ValueError: sphere size 须为 1 元 (r,) 半径（也收标量 r），收到 (0.02, 0.03, 0.04)（sphere 只取 size[0]，后两维引擎静默丢弃——不会变椭球，故显式拒绝）`；box 标量、sphere 2 元组同拒 |
| B2 sphere 标量/1 元组等价 | **PASS** | 两种写法引擎 geom_size 均 `[0.02, 0.0, 0.0]`；cylinder 标量仍拒（归一只对 sphere 开洞，与 types.py 注释一致） |
| B3 落球半径语义 | **PASS** | on=table 放置 z=0.23=台面顶 0.20+r 0.03；静置 0.4s z=0.22948（±5mm 内）；引擎侧 size[0]=0.03 无缩放 |
| C1 preset 开箱第一屏 | **PASS** | n_pen=24（robot_scene 20 + scene 4），静置 400 步后 scene 档 −2.098mm **深于** robot 档 −1.529mm —— 修复前正是这条污染 worst_m 并误归因；现 pairs 逐条带 scope，blocked_at 无 scene 档对 |
| D1 API-033 裁① | **PASS** | 三工况双通道读回：99N→6.0／−5N→0.0／混合 3.0→3.0、99→6.0、−5→0.0；三组 **n_events 全 0**（与 gravcomp 并列的契约例外，ARCH-RT-001 v0.1.4 §2.2）；quickstart §3 读回对账口径已 IN-MAIN（30ab325） |
| A0 口径一致性 | **PASS** | 代码值域 == l5-api-draft.md L177 值域（robot/robot_scene/scene）；文档已载明「归因按 geom 所属 body 名前缀」 |

**措辞差异结案（非缺陷）**：裁决单原稿写 `robot_robot`/`scene_scene`，落码与 l5 文档
统一为 `robot`/`scene`。以 l5-api-draft.md 为准，我此前 cb667e3 清单按原稿写的
robot_robot/scene_scene 同步更正；断言早已按代码实际值写，未因此漏判。

### 复测中我自己踩的三个坑（如实留档，教训入册）

1. **A2.3 首跑 FAIL = 场景设计缺陷**：臂静置在桌上无任何接触对，"机器人相关对保留"
   成了空转断言（robot 档恒 0 也能 PASS 前两条）。补一条刻意嵌进夹爪的静态障碍后
   A1.4 才有双向分离力（scene 更深 + robot 非空）。教训：**归因隔离判据必须两侧都
   有非空样本**，否则"过滤生效"与"根本没数据"不可分。
2. **B2/B3 首跑 FAIL = 我的探测错**：①`add_object("ball")` 生成的 geom 名是 `ball_geom`，
   我按 `ball` 查 mj_name2id 得 -1 → 误读为"引擎没尺寸"；②球 XY 落在桌面外（默认
   放 0,0）→ 掉地面，误判半径语义。两处都是用户侧脚本 bug，不是产品缺陷。
3. **C1.4 判据口径纠正（重要）**：我原以为"preset 静置后往空旷目标下探应 blocked=False"。
   实测该面上 `blocked=True` 才是**正确结果**——preset so101 的 home 夹爪与 cube 本就
   重叠。判据改为"blocked_at 必须归因机器人相关对 + first_hit 位置指纹"，否则会把
   产品正确行为报成缺陷。

### API-034（新候选，待高见远裁决，ux／P2 建议）

`lulusim.live.preset_scene("so101")` 把方块放在 **home TCP 正下方**（live.py L654，
cube z=0.42 / home TCP z≈0.4104，dz=−9.6mm），夹爪指几何与方块重合 → **开箱第一屏即
20 对 arm↔cube 固有穿透（最大 5.796mm，中位 0.826mm）**，导致 `safe_descend` 对
**12/12 个不同目标（含 −3/−5/−8/−12cm × 正下/侧移6cm/侧移15cm）全部 blocked=True，
且 first_hit 恒为 index=0 / t=0.0（起始位形自身）**。

与 API-031 严格区分：031 是**归因污染**（table↔cube 被算给机器人运动），已由 02ee7f6
修复且本次 C1.5/C1.6 证明 blocked_at 不再出现 scene 档对；034 是**资产初始布局自相
矛盾**，归因结果是对的（arm↔cube 真穿透），但 demo preset 拿来就下探不了。

反证指纹（P5）：同参场景仅把 cube XY 移开 12cm → 第一屏 robot 档穿透归 0，同一下探
目标的 blocked 转为 `index=6 / t=0.1`（路径中途真碰台面，正确物理）。
附带强正证（P5b）：so101 资产里 **30 个无名 geom**（引擎默认名 geom32/geom44…）的
body 名是 `arm/*`——按 geom 名判前缀会全部误归 scene，本次归因正确，直接印证
艾皮安"body 才是命名空间单元"的口径更正。

建议（不替平台改）：preset 方块放置点改为夹爪可接近位置，或 home 先抬腕；
另提示 home TCP 距台面顶余量仅 1.04cm，教学脚本里 8cm 下探必然撞桌。
证据：`user-tests/m1/evidence_api31/API-034/API-034.json`
（脚本 `user-tests/m1/api34_preset_overlap.py`，双 SHA 键齐）。

### API-034 三方终裁收账 + geom32 身份勘误（yan-api 引用于 V1.1 文档时使用）

- **终裁**：yan-guoguan-2 在 main tip（@54d173b）独立跑指纹，**7/7 CONFIRMED**
  （证据 `dev/yan-guoguan@c74cd8f`，`tests/m1/qa_api034_final_fingerprint.py`）；
  我 650a26e 的 ±x/+y 0.05m 归零、-y 0.05m 残留恰 2 对 / first_hit=index 0 全部
  逐位复现 → 三方收敛成立，V1.1 摆位批按 **cube 侧移 0.05m（±x 或 +y，避开 -y）** 定值。
- **措辞勘误（我原通报「-y 残留 2 对 = cube_geom↔geom32 指尖球」两处不准，
  按 yan-guoguan-2 实核 + 我 main tip 复核一致后更正）**：
  ① geom32 **不是指尖球**——`[实测 main@65aad79]` geom32 = `arm/gripper` body 的
  **无名 MESH 碰撞体**（fixed jaw，type=7 mesh，size=[0.0101,0.0161,0.0478]）；
  sph 指尖球是有命名的 29/30/31 号（`arm/fixed_jaw_sph_tipN`，r=0.0008）。
  残留对「夹爪↔方块」的**本体归属不变**（都算在 arm/gripper 上），数字全中。
  ② geom32 这类**无名 id 索引名跨模型会漂移**（新增 geom 即错位）——
  V1.1 文档凡引用改 body 级措辞：「arm/gripper（fixed jaw mesh）」，不用裸 geom id。
  通用纪律已由严同步高见远：**凭证出现无名 geom id 一律换 body 级表述**（与我
  api34_preset_overlap.py 里「无名 geom body 链兜底」注释同源，这次是把身份坐实）。
- 冻结证据件（`evidence_api31/API-034/*.json`）**不回改**——已获终裁指纹背书，
  勘误只入本报告与本节引文口径。

### API-034 收敛线结案（正式销账）

team-lead 已批正式销账（严转告）：摆位 V1.1 定值 **cube 侧移 0.05m（±x 或 +y，避开 -y）**，
三方收敛（我 650a26e 25 档实测 / 艾皮安复现 / 严终裁 7/7 CONFIRMED @c74cd8f）。
本线关闭，后续仅剩「挪完 preset 的开箱第一屏干净数字」复跑项，随 V1.1 摆位批合入触发。
