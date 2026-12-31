# V2-a 拟真开关验收用例矩阵（v0.1 成稿）

- **文档编号**：QA-V2A-MATRIX-001 · 测试与交付部 · 严过关 · 2026-12-31
- **状态**：设计成稿（落码待触发）。**实跑唯一触发=艾皮安 hw_errors 实现批合入 main**（G0 resign_hook 首触发者）。
- **依据链**：许清楚参数面草案（dev/xu-qingchu 线，v0.3+）；高见远 §7/§8.1/§8.2（dev@792e67a）；CTO ad3876e v0.2 §2.3（X6 字节级）；team-lead 拍板链；X2 终裁 eb8bb26（注入面覆盖语义）。
- **S4 载体态总注（2026-12-31 19:1x 清算完成）**：本矩阵引用锚 **792e67a/161cc5e/2a716a9 已全部 IN-main@b46f768**（merge-base 逐笔实测，fetch@11:10:15Z；reflog push@19:08:58+0800；ad3876e/eb8bb26 原已在 main）——行内各「dev@」标注自本注起一律读作 IN-main，历史标注不回改（留注非删史，与 plan 历史表统摄注记同构）。原「与 X5 补注同批清算」承诺兑现。触发点清单③（合入批引用态升级）已闭合；①hw_errors 合 main、②艾 HW-a② 暴露面定稿仍待。

## 终裁口径（不可谈判项）

1. **X6 关态=拟真关闭态与 beta 版逐字节对账**（CTO ad3876e v0.2 §2.3）。禁「乘 0/加 0」浮点旁路；**「乘 0 等价」一律判不过**。终裁位=严过关（许清楚让渡，字节 diff 不认文档口径）；实现批不自证。
2. **OFF 态协议措辞**：`"act" not in msg` 整段缺席（非常驻 null 键、非零值键）——**禁宽松等价比较**（dev@792e67a §8.2 条 1，U10 在 act 段实现）。
3. **G0 基线=已签名冻结三链**（so101=d67b1f…/track=e32684…/quad=e65e96…，tested_commit=2a716a9，我 f56a4a5 CONFIRMED）。任何改 lulusim/ 合入后 OFF 态哈希须仍等值三链，否则 G0 红=X6 代码短路未兑现（高见远 §7③ 对偶，yan-api resign_hook 同门）。
4. **判据降级非放宽**：取数口退路（recompile 日志行 regex）只证「迁移发生」不证「字段完备」；字段级断言遇暴露面缺席记 **BLOCKED 不记 PASS**（S5）。

## 合法态标注（S5 通则·防测歪三兄弟）

| 现象 | 判定 | 依据 |
|---|---|---|
| C4 zero_offset mount=joint 稳态误差≈0 | **合法不显**（PID 收敛吃掉偏置，勿误判注入失效）| 高见远 v1.7 ⑥素材 |
| track tau=0.08 关态保留 | **合法非零基线**——G0 比对基线=含 0.08 的 V1 轨迹 | dev@5474941 R3（苏）|
| dyntype 开关瞬间快照哈希变化 | **合法非回归**（改的是模型非数值）| dev@792e67a §8.2 条 2 |

## 用例表（Google AAA）

### X 族 · 契约与护栏

| # | 用例 | Arrange | Act | Assert | 级别 | 锚 |
|---|---|---|---|---|---|---|
| V2A-X1 | set_hw_errors 未知键拒绝 | main tip 环境+so101 session | `set_hw_errors(nonexistent_key=…)` | TypeError/明确报错，**模型参数零变化**（前后 snapshot 逐位）| P1 | H1 unknown_key 护栏（yan-api H1_guard_anchor.json before 基线：现仅 TypeError kw 不存在，**before 值可直接引用无需重采**——yan-api 确认）|
| V2A-X2 | 注入面覆盖语义（非级联） | 模型面 tau=0.08；注入面先设 0.3 | 读生效终值 | 生效=0.3（注入>模型仅 ON 态）；**未设定键原样保留模型值**；查询面返回生效终值非设定面 | P1 | X2 终裁 eb8bb26（in main）|
| V2A-X3 | 起仿前引导层拦截 | 保存含非法 hw_errors 参数 | 起仿 | 保存不拦、起仿前拦（提示可懂）；主责面=钱端方 E4/E5，我引用扩单 | P2 | 许清楚 0-C 挂面（dev/xu-qingchu 161cc5e，未合 main）|
| V2A-X4 | OFF→ON new_actuators 断言 | OFF 编译态基线 | 首设 filter_tau_s（触发 recompile）| MigrationReport.`new_actuators=[目标执行器名]`、`dim_mismatch=[]`；act 迁移初值=ctrl 预置（X1 咬合点）| P1 | lulusim/backends/mujoco/migrate.py:30 八字段（in main，实物核过）；暴露面走 L5（艾 HW-a②），缺席退日志行=降级判据 |
| V2A-X5 | ON→OFF 往返迁移可查 | V2A-X4 后 | 清除 filter_tau_s（recompile）| `dropped_actuators=[同批]`、`dim_mismatch=[]`；迁移报告含 what= 区分 | P1 | 同上 + backend.py:144 日志行（in main）|
| V2A-X6 | 纯改值热更分层 | ON 态 tau=0.1 | 改 0.2 | 下一 tick 起效，**不回改已产出状态**（.simrec 确定性面）；无 recompile 事件 | P1 | dev@792e67a §8.2 条 2（未合 main，标注）|

### C 族 · 双态字节级（X6 终裁主案）

| # | 用例 | Arrange | Act | Assert | 级别 | 锚 |
|---|---|---|---|---|---|---|
| V2A-C1 | OFF 态逐字节=beta | 同 seed 同事件序列，beta 基线件 | 跑 N 步采 state 流 | **字节级 diff=0**；语义比较绿但字节红=FAIL | P0 | ad3876e §2.3（CTO 批注原文）|
| V2A-C2 | OFF 态链哈希=G0 三链 | resign 后新 tip | 复跑 hw_g0_baseline 口径（canon 同构，我独立进程×2）| == d67b1f…/e32684…/e65e96…；不等值→**X6 短路未兑现判红** | P0 | G0 冻结签名（f56a4a5）+ yan-api resign_hook |
| V2A-C3 | act 键整段缺席 | OFF 态采 WS state 消息 | 逐消息 | `"act" not in msg`（==null/零值键均 FAIL）| P0 | dev@792e67a §8.2 条 1 |
| V2A-C4 | C7-① 开→关→重跑回基线 | G0 三链基线；ON 消耗 ≥1 步 | 切 OFF 重跑同事件序列 | 逐位回 G0 基线（OFF 编译态语义钉死）| P0 | 高见远 C7 拆条（dev@792e67a）|
| V2A-C5 | ON 态行为面（数值生效非字面）| tau=0.05 注入 ON | step 采样 | 电机响应延迟可测偏移（非逐位=关态）；**C4 zero_offset 合法不显例外** | P1 | 高见远 v1.7 ⑥素材 |
| V2A-C6 | 乘 0 旁路反证 | 构造「关态=乘 0」假实现探针（代码审查+行为面）| — | 判不过（旁路实现形态枚举：乘 0/加 0/null 占位）| P0 | X6 硬口径 |

### G 族 · 灰度与域边界（track 专项）

| # | 用例 | Assert | 级别 | 锚 |
|---|---|---|---|---|
| V2A-G1 | rad 键限 rad 域 | noise_std_rad 注入不污染灰度内建 noise_std（同族自查 R4）；灰度不接 hw_errors | P1 | 草案 R4 定稿（in main, 0c71903 merge）|
| V2A-G2 | track 0.08 关态保留 | OFF 态 track 轨迹基线=含 0.08 的 V1 轨迹（非清零）| P1 | dev@5474941 R3 |

## 执行与证据规范

- 执行载体：`tests/m1/qa_v2a_hwswitch.py`（落码触发后新建）；独立检出+独立进程×2；证据四键+sha256 落 `tests/m1/evidence_qa/V2A/`。
- 门禁：P0 全过且零 P0 缺陷方可拟真面放行；字节 diff 类 FAIL 无豁免通道。
- 触发点清单：①hw_errors 合 main（C 族+X4/X5 实跑+resign 比对）；②艾 HW-a② 暴露面定稿（X4/X5 主退路口径切换）；③792e67a/161cc5e 合入批（S4 引用态升级）。

## 挂账

- V2-a **仅 filter_tau_s**（yan-api 草案 v0.3 升版口径）；D2/C2 降 V2-b。
- filter_tau_s 生效语义=「延迟时间常数」非「低通滤除」——文档措辞挂许清楚 V1.1/V2 文档批（yan-api 勘误线）。
- MigrationReport 若扩 act 专属计数字段（act_initialized 类），措辞过高见远+艾皮安后我更新锚，不预设。
