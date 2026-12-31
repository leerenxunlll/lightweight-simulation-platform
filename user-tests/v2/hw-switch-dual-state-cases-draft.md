# V2 拟真开关双态验收用例设计（草案 v0.3）— yan-api 外部用户视角

- 状态：**定稿草案 v0.3**（v0.2 按 16:25 开工令补 D 族重划批次；**v0.3 吸收高见远
  §7 三裁 cbe900f**：①`hw_errors` 占位名即终名、契约三形落定 ②filter 五通道口径
  确认、`encoder_mount` 钉死为 C4 装位变体非第七通道 ③G0⇄X6 / C7 成对文，C7
  追加「事件序列逐位回基线」断言维度——阻塞项 1/2 关闭，落码解锁）
- 需求源：老板「硬件误差仿真可开关」= PRD FR-27 / WBS b9 / HW-NONIDEAL-SPEC-001 v0.1
- 平台既有面（用例命名**对齐它、不自造**）：
  - `noise_hook`（`backends/{mujoco,simplecore}/backend._Session`，默认 None，
    苏算子 a6 已验「None 路径与无 hook 比特级一致」）
  - 参数通道（spec §1）：执行器 `zero_offset_rad / deadzone_rad / backlash_rad`；
    传感器 `encoder_bits / encoder_mount / noise_std_rad / delay_steps`
  - 既有判据 M1L-G-03（m1-library-acceptance.md L154）：默认关=比特级一致 /
    开=同种子可复现 / 开→关→重跑回基线（对偶负向）
- 本稿定位：**用户侧（L5 外部学生）验收**，不测平台内部实现；平台侧单测归苏算子/艾皮安。
- **开关 API 契约（高见远 cbe900f §7① 定名，非占位）**——落码按这三形写：
  | 面 | 签名 | 用例用法 |
  |---|---|---|
  | 构造 | `Sim(scene, engine=…, hw_errors=None \| dict)` | OFF 态 = `hw_errors=None` |
  | 查询 | `sim.hw_errors` → dict（生效值含默认展开） | G0/C1~C6 隔离性断言读它；G0 可直断 `hw_errors is None` 或生效值全默认 |
  | 运行改 | `sim.set_hw_errors(**changes) → dict`；`set_hw_errors()` 全量复位 | C7 开→关往返用它表达；生效时机=下一 tick，**不回改已产出状态** |
  未实现前未知键必 `NameNotFoundError` 带 available —— 与本稿红线 5「不引入 spec 外通道」天然咬合，落码时顺带断言一次（H 族：未知键报错话术含可用键列表）。

## 0. 开关语义与三态（先把「关」钉死再谈「开」）

| 态 | 表达 | 期望 |
|---|---|---|
| OFF（关） | `hw_errors=None` 或全默认 | 与 V1 基线**逐位一致**（哈希/末态 qpos/qvel/事件序列全等） |
| ON-single | 单通道非零、其余默认 | 仅该通道可测出差异（隔离性） |
| ON-full | 全通道非零 | 复合效应，且同 seed 双跑可复现 |

**先决门禁（G0，不过则其余免谈）**：OFF 态必须 == V1 冻结基线。这是防回归锚，
老板说的「关=与 V1 比特级一致」直接落在这里。

## 1. 用例矩阵（每条给判据+断言+观测值）

约定：同 seed、同一段 L5 控制脚本（自写 PD，不调平台增益）、步进数一致；
所有观测走公开面（read_state/get_ctrl/snapshot/事件）。哈希用 snapshot 确定性口径
（剔墙钟 engine_tick_ms）。

**哈希键口径（落码前实测钉死，防「哈希含时间字段」假绿）**：`sim.snapshot()` 已
`pop("engine_tick_ms")`，且 `sim.snapshot_with_diagnostics()` 才含墙钟——即确定性
白名单**由平台自己维护**，我不再自选字段。本稿哈希 = `sha256(json.dumps(snapshot(),
sort_keys=True, repr=False))`，逐帧链式（每步一个 hash，序列再 hash）而非只留末帧，
这样 C7「事件序列逐位回基线」才有落点。[实测 main@7b6f3bb] snapshot 键集 =
`type/seq/sim_time/qpos/qvel/xfrc/sensors/ctrl/events`；三 preset 事实：
`so101`(mujoco, dt=0.005, nq=13, nv=12, ctrl=6, 首帧 ev=0)、
`track`(simplecore, dt=0.005, nq=3, nv=4, ctrl=2, sensors=['gray'])、
`quad`(mujoco, dt=0.002, nq=7, nv=6, ctrl=4)。

### G0 关态比特级一致（防回归基线）
- 做法：冻结 V1（tag lulusim-v0.1.0-beta 后 main）跑三 preset（so101/track/quad）
  各 N 步，存 `snapshot()` 序列哈希 + 末态数值；V2 OFF 态重跑。
- 断言：`hash_off == hash_v1`（逐 preset）；末态 qpos/qvel 逐元素 ==（非近似）。
- **G0 追加键缺席断言（§8.2①）**：OFF 态 act 键在快照里**整段缺席**是协议措辞
  （非 null、非常驻零值）——落码批重验时断言写 `"act" not in msg`（逐帧 snapshot 键集
  核对，禁 `== None/0` 宽松等价；U10 逐字节一致在 act 段的实现形态，验收面我封）。
- **G0 基线不变确认（§8.2 明文）**：recompile 补裁不触及 V1 冻结三链（OFF 态无 dyntype
  即无 act 状态量）——已冻结基线继续有效，resign_hook 触发条件不变。
- 观测值：三 preset 的 hash_v1 / hash_off / diff_count。
- **意义**：这是「关」的唯一定义。近似相等=FAIL（苏算子 a6 已有比特级先例可引）。

### C1~C6 单通道活性（开态「注入生效可测」逐条闭环）
> team-lead 令点：「开=**delay 之外**的 filter 注入生效可测」。逐通道单独开，
> 证明每条参数不是空转（对齐 v1.8 §0.1 S5：活性对照防永真）。

每条同一模板：OFF 跑一遍、仅该通道非零跑一遍，断言「两态有差异」且「差异方向/
量级符合该通道语义」，并同 seed 双跑一致。

| 用例 | 通道 | 开态设置 | 「生效可测」断言（不止“有差异”，要方向对） |
|---|---|---|---|
| C1 | noise_std_rad | σ=2e-3，seed 固定 | 读数与真值残差 σ′≈2e-3（±30%）；双跑噪声序列逐位同（可复现）；**ctrl 不变、state.sensor 变** |
| C2 | delay_steps | n=5 | 读数相对真值滞后≈5 步：`sensor_on[t] ≈ off[t-5]`；一阶差分互相关峰在 lag=5 |
| C3 | encoder_bits | bits=8（LSB=2π/256≈0.0245） | 读数直方图呈阶梯、相邻不同值间隔≈LSB；bits=8 与 bits=16 残差 std 比≈2^8 |
| C4 | zero_offset_rad | b=0.02 | **encoder_mount=joint**：稳态误差≈0（伺服收敛）；**mount=motor**：稳态残差≈b（PID 消不掉，spec E5/E7 实证点） |
| C5 | backlash_rad | play=0.03 | 指令换向（往+再往−）时读数出现回差平台：换向点读数不动直到走完 play；单向单调、换向滞后 |
| C6 | deadzone_rad | d=0.01 | 小幅指令 `|Δu|<d` 时读数无响应；跨过 d 才动；阶跃响应起点滞后 |

每条**必带关态对照**（同脚本 OFF 跑），差异用数值量化落盘，不接受“看起来不同”。

### D 族 · 动态 filter（**V2-a 第一批 = 任务板 #51 filter 单档注入**）
> 批次口径以苏算子 **V2-FILTER-PARAMS-001 v0.2@5474941** + 高见远 **§8 三裁@ebe3794**
> 为准，**不再按我 v0.2 的推测名写**：本批实际只有一个新键 `filter_tau_s`
> （一阶时间常数，`a'=(u−a)/τ`，`filter_tau_s_by_actuator` 逐执行器覆盖 + `*` 通配）；
> **限幅/死区（slew / deadband）与 delay（nsample 变长缓冲）一并拆 V2-b**（苏 §8 预告
> 原文「V2-b 预告：delay + deadband/slew（写侧包装）」）——故 D2 由本批验收档
> **降级为 V2-b 预留档**（与 C2 同列），本批硬门只剩 D1/D3/D4。

| 用例 | 通道（**真实键名，苏草案 §1.3**） | 开态设置 | 「生效可测」方向性断言 |
|---|---|---|---|
| D1 | `filter_tau_s` | τ=0.05 / 0.10 两档 | 指令阶跃后激励呈一阶上升 `1−e^{−t/τ}`，63.2% 到达时刻 ≈τ（±20%）；**τ 翻倍→到达时刻翻倍（单调）**；两档曲线与 `1−exp` 解析式**容差带 ≤2%**（苏 §6「三档一个 τ」的机器可检形式，即他提的 Cf 档，我并入 D1 不另立号） |
| D2 | ~~`rate_limit`~~ → **V2-b 预留**（slew 不在 V2-a） | — | 留位不跑：斜率钉在 r、r 减半上升时间加倍、超调=0（待 V2-b 定稿键名） |
| D3 | 叠加 + 隔离 | `filter_tau_s` 与 C4 偏置同开 | 一阶滞后与偏置**互不污染**：τ 生效量与 b 生效量各自可分离读出；且 `hw_errors` 回显其余键**全默认**（防串味，对齐红线 2 + 苏 §4 R1 未知键 raise） |
| D4 | 三类适用性（#51 明文要求） | 各按其执行器语义 | so101：6×position 关节域 τ 生效（位置滞后）；quad：4×`motor t1..t4` τ 生效 → **悬停稳态跟随误差、τ 不对称产生姿态偏置**（开环推力型最敏感，单列阈值；clip 顺序=QuadController 写侧限幅在前、引擎 filter 在后，系原生行为我不重定义）；**track：语义陷阱档——V1 基线本身内建 tau=0.08**（[实测 car.py:22]）→ ① 关态 G0 对 track 的含义是**保留 0.08**、不是 τ=0；② τ=0 是「理想电机」档而非关闭档，平台应告警（苏 R3），我断言「τ=0 跑出的 track 哈希 ≠ G0 基线」；③ ON 态 = **显式覆盖内建值**（非级联），覆盖后生效值必须走 `sim.hw_errors` 回显终值（高见远 §8 补条，「学生查到的必须是终值非模板默认」） |

D 族同样每条带 OFF 对照 + 同 seed 双跑一致；τ 取两档验证**单调性**（对齐红线 4）。
**RNG 子流维度（高见远 §8 X5 裁定落地）**：公共随机的 owner = **Sim 门面**（`sim.seed`
权威，无共享 Generator 对象），注入链按 `seed ⊕ 通道名` 派生私有子流——这使我的
断言变成可测形式：**同 seed 下改 τ 值，C1 的噪声序列必须逐位不变**（「子流消耗量与
τ 无关」，苏 §1.5 第 3 条）；若改 τ 连带噪声序列变化 = 通道顺序污染公共流，FAIL。

### C7 复合态可复现 + 对偶归零（对齐 M1L-G-03；与高见远 X6 成对文）
- ON-full（全通道非零，seed 固定）跑两遍 → `hash_on1 == hash_on2`（同 seed 可复现）。
- **对偶负向**：ON 跑完 → `sim.set_hw_errors()` 全量复位 → 重跑 → `hash == hash_v1`
  （开过再关必须回基线，证明无残留状态污染；这是 M1L-G-03 明文判据）。
- **C7 断言拆两条（高见远 §8.2@792e67a 补裁，dyntype 开关=recompile 非热更）**：
  - **C7a OFF 编译态基线往返**：开→`set_hw_errors()` 关→重跑 → 链哈希 == G0 三链。
    注意分层语义：`filter_tau_s` 的**首设/清除**是 dyntype 增减 = **recompile 事件**
    （set_gravcomp 同路先例 backend.py:126），只有**纯改值**（0.1→0.2）才是
    「下一 tick 起效」热更——§7 原「运行改=下一 tick」措辞对 recompile 类不准确，
    以 §8.2 为准。**开关瞬间快照哈希变化属预期**（改的是模型非数值），不得据此判缺陷；
    我的逐帧链式哈希在 recompile 帧出现跳变是合法形态，断言锚在「回到 OFF 编译态后
    整段序列 == 基线」而非「逐帧处处连续」。
  - **C7b recompile 往返迁移报告可查**：往返后 `migration_report`（act 计数/applied
    path）经 **L5 只读暴露面**可取——取数口①=必做项（高按我钉的「证明力上限」升级：
    日志 regex 只证迁移发生、不证字段完备，**缺席记 BLOCKED 不记 PASS**）。
- **C7c 事件序列维度（高见远 §7③ 追加，我采纳）**：ON 消耗若干步后切 OFF 重跑，
  断言不止末态哈希——**逐帧 `events` 序列（kind/字段/条数/次序）也要逐位回基线**。
  理由照他原话收下：事件序列对 **RNG 子流污染**比末态更敏感（ON 若占了平台公共
  随机序，末态可能巧合相同而警告/接触事件流已错位），正好卡住「噪声/delay 采样须走
  独立 RNG 子流」那条实现细节（细节归苏，验收面归我）。
- **G0 ⇄ X6 / C7 ⇄ 状态残留的对偶关系**（可直引 §7③）：G0 封「浮点旁路末位泄漏」
  （X6 承诺关闭态走代码短路、禁乘 0 加 0），C7 补封「RNG 子流未复位 / profile 引用
  未清」——两条合起来才把老板「关=与今天发布版完全一致」钉死。

### A1~A3 双态下「同一算法」表现差异（老板真正要的叙事）
> 这是本设计的核心交付：不是测“噪声存不存在”，是测“**同一个学生写的算法**，
> 关态能打 100 分、开态掉到多少”，给出 V2 拟真开关对下游算法的**影响面曲线**。

固定三段自写算法（L5 面，跨 V1/V2 同一份代码）：
- **A1 臂定点（so101 servo_to_pose）**：指标 = 稳态位置误差 / 调整时间。
  断言：OFF 稳态误差 ≤2mm；C4(mount=motor) 开态稳态误差≈b（零点偏置不可消）；
  C1 开态稳态误差 σ 抬升可测；**D1 τ 开态调整时间上升**（本批硬门）。
  ~~D2 rate_limit 到位时间≥指令量/r~~ → 随 slew 拆 V2-b，届时补。给「误差 vs 通道强度」表。
- **A2 臂抓取（safe_descend + 夹取）**：指标 = 成功率 / 是否 blocked 误判。
  断言：OFF 抓取链成功；开 D1 τ（本批）后 servo 到位滞后 → 判定时机错位、
  成功率随 τ 下降；记录失败工况供 quickstart「开拟真后 X 算法需重调参」提示。
  （原写 C2 delay 属 V2-b，移入 V2-b 追加项。）
- **A3 四旋翼悬停（T3' 同款自写 PD）**：指标 = 高度偏差 max。
  断言：OFF 悬停 ≤5cm（已实测 0.00cm）；**D1 τ 开态偏差抬升且随 τ 单调**
  （开环推力型最敏感，本批重点）；C1/C2 属后续批。
  给「悬停偏差 vs τ」表。

产出：**双态差异表**（每算法 × 每通道 = 指标 OFF 值 / ON 值 / 劣化%），
喂许清楚写 quickstart「开关对算法的实际影响」章节、喂严国关定 V2 验收阈值。

## 2. 判据红线（写死，防误判）
1. **G0 逐位一致是硬门**：OFF≠V1 基线（哪怕末态差 1e-9）= FAIL，不开绿灯。
2. **单通道隔离**：C1~C6 每条开态差异必须**只**由该通道引起——测「只开 C1 时
   delay 通道读回仍为默认」，防参数串味。
3. **可复现 ≠ 无差异**：同 seed 两跑一致（可复现）与 OFF/ON 有差异（注入生效）
   是两个正交断言，都要过。
4. **方向性**：C3 bits 越低误差越大、C2 delay 越大滞后越大、C4 motor 装偏差=b——
   只测“有差异”不测方向 = 空转断言（对齐 v1.8 S5）。
5. 单位/量级以 HW-NONIDEAL-SPEC §1 为准，用例不引入 spec 外通道。

## 3. 待明确（阻塞项状态）
1. ~~开关最终 API~~ **已关闭**：高见远 cbe900f §7① 定名 `hw_errors`（构造/查询/
   `set_hw_errors` 三形，见 §0 上表），我的占位名即终名，**落码零改名**。
2. ~~「delay 之外的 filter」确切边界~~ **已关闭**：§7② 确认 noise/量化/偏置/齿隙/
   死区五通道 + delay 独立 = spec §1 全表；`encoder_mount` **不是第七通道**，是 C4
   偏置的**装位变体维度**（我 C4 行原写法已被裁定为对，零处需改）。
3. ~~D 族通道名~~ **已关闭**：真实键名 = 苏 V2-FILTER-PARAMS-001 v0.2@5474941 的
   `filter_tau_s`（+`_by_actuator` 覆盖表）；限幅 slew / 死区 deadband / delay 全部
   **拆 V2-b**（苏 §8 预告），我的 D2 相应降为预留档——「占位名对不上」风险消除，
   且 §7② 六通道与本键关系明确（本键=执行器侧第六个量，与五 filter 通道同挂
   `hw_errors` 一张面）。
4. ⏳ ON-full 复合态是否有官方参数组合（默认套餐），还是用户自填？影响 A1~A3 表格列。
5. ✅ 基线哈希锚：**首轮已出并冻结**——严国关独立复核 CONFIRMED（qa-48-main
   @ad50522 每 preset 2 子进程逐位全等，复核件 f56a4a5 / evidence_qa/G0-REVIEW/），
   V1 冻结基线三链正式生效；重签钩子 `resign_hook` 已留 manifest（任何改 lulusim/
   的合入触发，首触发预计 hw_errors 批——届时 OFF 态哈希须仍等值三链，否则 G0 红
   = X6 未兑现）。
6. ⏳ **本批（第一批）实际可测面**：三形定名 ≠ 已实现。[实测 main@7b6f3bb]
   `Sim.__init__` 签名仍无 `hw_errors`、`Sim` 无 `set_hw_errors`/`hw_errors` 属性，
   全库 grep 只在 `docs/v2-editor-arch-review.md` 命中 → **契约先行、实现未落地**。
   故 G0 可以现在就跑（关态=当前行为，V1 基线自证），C/D 族必须等实现合入 main 才能跑，
   落码脚本按「G0 段先出数、C/D 段遇 `TypeError: unexpected keyword 'hw_errors'`
   即记 BLOCKED-NOT-IMPLEMENTED 并留原始 traceback」写，不许静默跳过。

## 4. 落地形态（进度同步）
- ~~本稿先设计，落码待开关 API 定稿~~ → 定稿已落（§7①），**落码进行中**：
- ✅ `user-tests/v2/hw_g0_baseline.py`（G0 三 preset 关态基线首轮 + H0 契约探测 +
  H1 护栏未建锚）——证据 `user-tests/v2/evidence_hwswitch/`（四键 result_json +
  manifest + 逐 preset json）；**G0 三链哈希已产出且三次独立进程重跑 ALL-MATCH**，
  `tested_commit=main tip 2a716a9`，包内容等值锚 `af83bbf..tip` lulusim/ 零差异
  → **本组哈希即 V1 冻结基线候选，待严国关复核签名冻结**。
- ⏳ `user-tests/v2/hw_switch_dual_state.py`（C/D/A 族）——代码面 `hw_errors` 三形
  尚未实现（H0 实测 TypeError），阻塞在实现合入；脚本骨架已按「G0 段先出数、
  C/D 段未实现记 BLOCKED-NOT-IMPLEMENTED 留 traceback」设计，合入即跑。
  **拆单位置已定（高 §8.2 拆单表）**：HW-a 艾内核 → HW-b 苏 ∥ **HW-c 我（用例落码）**
  → HW-d 严复核，全链≈4~5 人日日历；HW-a 启单待老板拍板。我的落码窗口=HW-a/b 合入后，
  届时断言面按本稿 C7a/C7b/C7c 三条拆分写（recompile 帧哈希跳变不误报）。
  （附注：G0 首轮 snapshot 键集实测已无 `act` 键——`"act" not in msg` 断言可直接
  复用已落盘 G0_*.json 的 snapshot_keys 字段做 before 基线，无需重采。）
- 证据口径：四键 + 每通道逐条 json + 双态差异表 csv；复用 `api31_32_33_retest`
  同款 Chk/Ev 框架（双 SHA 键）。
