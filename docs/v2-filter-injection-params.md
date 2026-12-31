# V2-a 电机动态注入（filter 单档）参数面设计草案

- 编号：V2-FILTER-PARAMS-001 **v0.8** · 编制：苏算子（算法优化）· 2026-12-31
  （v0.8 变更：**§1.6 判例补硬——「复制体吞锚」**，艾皮安指出 car.py 原文锚可被
  复制体击穿，我实证后**升格**：两份 car.py 是 `git diff --no-index` **全文件
  逐字节恒等**（不止窗口相同），而 sensor.py 两份同文不同行号（生产 :31 vs
  spike :26）——两文件失效形态不同 ⇒ 原文锚是否失效取决于复制程度、**不可依赖**，
  普适手段只有全路径先行；新增 spike 套娃区引用标注纪律。裁定语义零改动。
  v0.7：引用规格归一化（全路径:行+原文锚）+自纠 types/sim 两处漂移+§1.6 初立；
  v0.6：§3 来源升级一手（mjtype.h 4.2.0 三方实证）；v0.5：R4 scope 定稿；
  v0.4：X2 契约措辞引注+R4；v0.3：CTO §8 三裁落稿。v0.2~v0.6 已 IN-MAIN
  （is-ancestor 实测）；v0.7/v0.8 在 dev 待合）
- 依据：小王 16:25 开工令（拟真一链，出口 1/9）；CTO 裁定 48be7c4 / 819c619
  （**本批只做 filter 单档**，delay 变长历史缓冲拆 V2-b 单评）与 **§7 三裁
  cbe900f（已合 main 00ba5b0）**、**§8 三裁 ebe3794（评审稿，dev/gao-jianyuan
  已 push）**；艾皮安评估纸 95ddc30（双层注入：编译期 filter + 运行期
  deadband/slew）；严艳萍双态用例 df15655（五通道命名对齐，本稿通道并入其
  C 系列模板）。
- 性质：**设计草案**。开关 API 名**已定 `hw_errors`**（CTO §7①，构造/查询/
  运行改三面）；profile 数值属产品物料（许清楚侧），本稿只给参考档与校验规则。
- 证据纪律：[实测]=本机 main/dev 态执行或读码；[来源]=可查外部附 URL；
  [推断]=方向判断待验。

---

## 0. 一句话结论

filter 单档在 MuJoCo 类（臂/机）走 **MjSpec 编译期 `dyntype=FILTEREXACT`**，
在 SimpleCore 类（车）**复用其既有一阶项**——三类共用一个用户参数
`filter_tau_s`（秒，0=无滞后档，缺省=关）。两个必须写进验收的语义陷阱：
①track 的 V1 基线**本身含 tau=0.08 电机滞后**
[实测 lulusim/backends/simplecore/car.py:22]，
「关=比特级一致」对 track 的含义是**保留 0.08**，τ=0 不是关闭档而是「理想电机」档；
②MuJoCo 选 FILTER 还是 FILTEREXACT 不是风格问题——τ<dt 时前者数值过冲，
且 FILTEREXACT 与 SimpleCore 内建项**同公式**，是跨引擎 profile 可比的前提（§3）。

## 1. 参数字典（内核注入缝的用户面，全默认关闭）

API 面按 CTO §7① 定名（不另造名，对齐 `sanity_thresholds` 可查可调家族先例）：

```python
Sim(scene, seed=..., hw_errors=None)     # 构造：None / 缺省 = 关闭 = V1 比特级一致
sim.hw_errors                            # 查询：读回**展开后的生效终值**（含 track 覆盖终值，§8④）
sim.set_hw_errors(filter_tau_s=0.05)     # 运行改：下一 tick 起效，不回改已产出状态
```

```python
hw_errors = {
    "filter_tau_s": 0.05,                     # 全局值（秒），作用于名单内全部执行器
    "filter_tau_s_by_actuator": {             # 逐执行器覆盖，键=actuator name，支持 "*"
        "gripper": 0.02,
    },
}
```

| 键 | 单位 | 语义 | 合法域 | 缺省 |
|---|---|---|---|---|
| `filter_tau_s` | s | 指令→激励的一阶滞后时间常数 τ（`a' = (u−a)/τ`） | 有限、≥0；≤τ_max（§4） | 键不存在=OFF |
| `filter_tau_s_by_actuator` | — | 逐执行器覆盖表；`"*"`=通配全体 | 值同上 | 空表 |

**通道归属（CTO §7② 口径）**：本键属**执行器侧 filter 通道**，与严艳萍五通道
（noise / 量化 / 偏置 / 齿隙 / 死区）**并列不重叠**——`encoder_mount` 按裁定是
**偏置通道的装位变体维度、不是独立第七键**，本稿不将其列入参数面顶层；
`delay` 独立走 V2-b。本稿 `filter_tau_s` 是新增的第六个执行器侧量，
命名带单位后缀（`_s`）与既有 `_rad` / `_bits` / `_steps` 风格一致，
避免与传感器侧 `delay_steps` 混淆（两者都叫"延迟"但一个连续一个整步）。

### 1.5 三条实现约束（CTO §7 裁定，写进参数面而非留给实现临场决定）

**X6 代码短路纪律（关态必须真短路，非浮点旁路）**
`hw_errors=None` / 键缺省路径**不得进入任何 τ 计算**——禁止乘 0、加 0、
`if tau: …` 之后仍走 exp() 求值再丢弃这类"数值上恒等但位面上可能不等"的旁路。
理由：G0 判据是**末位比特级**相等，`x*0.0` 在 `x=inf/nan` 时变 `nan`、
`x+0.0` 在 `-0.0` 上翻符号，浮点恒等不保证位恒等。范式照 `noise_hook`
既有注释（**[实测 lulusim/backends/simplecore/backend.py:12]「None 路径不做任何
额外」**；注意同名文件陷阱：mujoco 侧另有一份预留面在
lulusim/backends/mujoco/backend.py:18，两处皆合规——引用必带包全路径，§1.6）：
关态在**构建期就不设 dyntype/delay**（na 恒 0）、track 不覆盖 `CarParams.tau`，
注入链整段不存在，而非存在但乘零。严艳萍 G0 是这条的机器检。

**独立 RNG 子流（本键的实际暴露面在 C7）— owner 已裁 §8①**
`filter_tau_s` 本身是确定性算子、不消耗随机数；但它与五通道同挂一张
`hw_errors` 面，而 ON 态的 noise/量化走 rng——**平台公共随机序一旦被注入
通道消耗，严艳萍的 C1（双跑噪声序列逐位同）与 C7（开→关→重跑回基线哈希）
会两头炸**。CTO §8① 裁定 **权威种子在 Sim 门面**，且 [实测] 平台本就
**无共享 Generator 对象**（各消费者私有播种，灰度先例
**lulusim/backends/simplecore/sensor.py:21** `default_rng(seed)` +
reset 重播种 :24-25）——于是我原先担心的「两侧各建各的流、
C1 照样绿但语义分叉」被**结构本身**封死。约束据此收敛为一条派生规则：
1. 注入通道子流一律 `sim.seed ⊕ 通道名` 派生（艾建流、严断言同一派生式即
   不同源不分裂）；**通道顺序变动不得改变各子流取值**（用通道名不用序号），
   否则加一个通道会串改既有通道的噪声序列；
2. 公共随机序（场景/物理侧）由平台独占，注入链**只读不调**——在无共享对象
   的现状结构下此条自动成立（无可调共享对象），写进文档防将来有人引入全局 rng；
3. 子流消耗量与 τ 无关（τ 改值不改变序列长度），保证「同 seed 同通道 ⇒ 同噪声」。
4. **reset 语义随灰度先例**（CTO §8①）：子流回初始播种，与
   `lulusim/backends/simplecore/sensor.py:24-25` 同法。

**set_hw_errors 的时间语义（与 filter 的交互要写明）**
运行改 τ 属**下一 tick 起效、不回改已产出状态**（CTO 原话）。对 filter 的具体含义：
改 τ **不重置** `data.act`——滤波器从当前 act 值按新 τ 继续演化（物理正确：
换的是被控对象特性，不是把电机瞬间拍回零位）。落码时别顺手在 `set_hw_errors`
里做 `act:=ctrl` 预置，那会把一次参数调整伪装成一次状态跳变，破 C7 归零对偶。
**首建**时的 act 初始化是另一件事，**已裁（§8②）**：build 时在 **ON 态注入链内**
`act:=ctrl` 预置——OFF 态执行器无 dyntype 即无 act 状态变量，G0 基线零影响
（边界写死，防误读「预置破关态哈希」）。两条裁定异曲同工：**状态跳变只能
来自显式语义**。见 §7 X1。

**schema 纪律（拒绝静默）**：
- R1 未知键（如 `delay_s`/`deadband`）→ **构建期显式 raise**，不忽略不降语义
  ——V2-b 键位届时由 CTO 定，本批误配必须报错而非假成功；
- R2 `filter_tau_s` 不存在或整个 `hw_errors=None` → 恒等，**不产生 na**（引擎面
  dyntype=NONE、track 保留资产内建 tau），这是 G0 的机器可检形式；
- R3 τ=0 与「键缺省」**不等价**（track 上）：τ=0=理想电机（显式改基线），
  缺省=不注入（继承基线 0.08）。校验对 track τ=0 打印告警，防当成关闭开关误用。
  **补充（CTO §8④ 裁定）**：ON 态 `filter_tau_s` 对 track = **显式覆盖内建值**
  （覆盖 `CarParams.tau`，非级联非叠加），覆盖后**生效终值必须走 `sim.hw_errors`
  回显面**——可查可调纪律：学生查到的必须是终值，不是模板默认。
  `hw_errors` 查询面据此返回**展开后的生效值**（含 track 终值、`by_actuator`
  展开结果），不是原始入参回显。
- R4（X3 同族自查，CTO 点名，照 R3 句式）**传感器侧同形态覆盖关系**：
  [实测] SimpleCore 灰度阵构造参数 `noise_std`（
  **lulusim/backends/simplecore/sensor.py:15/19**，读侧门控
  `if noise_std > 0.0` :31）与既有场景规格 `mount_sensor(..., noise_std=...)`
  （**lulusim/core/types.py:160** params 文档行、定义 :411；
  **lulusim/backends/simplecore/backend.py:95** 透传）是**模型面内建值**；
  <!-- v0.7 自纠：原引 types.py:119 系行号漂移，现文该行为 size 校验 raise 段 -->
  HW-NONIDEAL-SPEC-001 的注入通道 `noise_std_rad`（`q' += N(0,σ)`，rad 域）
  是**注入面叠加值**——与 track `CarParams.tau` vs `filter_tau_s` 是同一个
  覆盖关系形态，据 X2 已裁原则对齐：
  ①**注入面 > 模型面，仅 ON 态生效**；`noise_std_rad` 设定即覆盖对应传感器链
  内建 `noise_std`（**覆盖非叠加**——两 σ 相加=物理语义不可读，同 R3 反级联理由）；
  未设定则模型面值原样保留，OFF 态比特级一致由 X6 短路保障（灰度侧先例已合规：
  `noise_std=0.0` 时 rng 根本不调用，:31 门控在求值之前）。
  ②两 surface 两命名不合并：`noise_std`（模型面，归 .simrec 模型段）与
  `noise_std_rad`（hw_errors 段）各留各家，文档交叉引用防混淆，不改现名。
  ③查询面回显覆盖后终值，同 §8④ 纪律。
  **域适配 scope——已裁（CTO 准倾向）**：灰度阵值域是 **[0,1] 归一化光强**
  （0=黑线 1=白底，读侧 np.clip :32），不是弧度，`noise_std_rad` 对灰度阵
  **没有域承接**。裁语：**`noise_std_rad` 仅适用 rad 域编码器类通道；灰度
  `noise_std` 本批维持纯模型面参数，不接入 hw_errors 面**。三条附由留档：
  ①域诚实——[0,1] 光强上挂 rad 键=单位语义撒谎，违 B11 单位/量级显式化纪律，
  宁可不提供不给错单位；②本批「filter 单档」纪律自洽，不给灰度开注入扩键；
  ③真需求面核实——yan C 组/严阈值链里没有「运行时现场改灰度噪声」场景，
  灰度噪声是出题工具（任务生成时定）非拟真开关演示对象，为不存在的场景扩键
  =过度工程。**留手路径（非承诺）**：V2-b 若真出现「同场景双态跑灰度噪声灵敏度」
  需求（如 quickstart 影响面曲线把 gray 算一条），**优先开 `noise_std_norm` 新键**
  （单位即语义、[0,1] 域自解释），**绝不复用 `noise_std_rad` 扩域**——键名带
  rad 即 rad 域契约，破例一次后面全是例外。届时我补字典行+校验，属 V2 扩档。
  **X6 平台内现成先例（CTO 将补进艾红线③引用面，与 noise_hook 并列）**：
  灰度侧 OFF 态天然合规——
  **lulusim/backends/simplecore/sensor.py:31** `if noise_std > 0.0` 门控在 rng 求值
  **之前**，0 值时子流一次都不消耗，比「乘 0 旁路」干净一档，艾落码可直接引用。

### 1.6 引用即实测（v0.7 初立、v0.8 判例补硬，结对线「名字/最新≠落点」判例落地）

本稿引用面经艾皮安/苏算子双向踩坑后归一为三条硬规则，后续 HW-a 对账引用同口径：
1. **文件引用必带包全路径，且全路径是唯一普适手段**——main 面实测同名文件：
   `backend.py`×2（lulusim/backends/{mujoco,simplecore}/）、`sensor.py`×3（另
   spike/simplecore/simplecore/ 套娃旧版）、`car.py`×2。两对 car.py 经
   [实测·v0.8] `git diff --no-index --stat` 空输出 = **整文件逐字节恒等**；
   sensor.py 两份则同文不同行（`if self.noise_std > 0.0:` 生产件命中 :31、
   spike 命中 :26）。
2. **分支态引用必过 is-ancestor**——本链实例：我曾把 dev 头 d285a9b 当
   main 线写进开工基线（艾拍桩认账），v0.2~v0.6 合入状态也以
   `git merge-base --is-ancestor` 实测为准非账面记忆。
3. **原文锚有已知失效形态——复制体吞锚（v0.8，艾发现+我实证升格）**：
   「被引原文」治行号漂移的前提是**仓库内无逐字复制体**；car.py 整文件恒等 ⇒
   行号+原文**双双命中两份**，锚彻底失效。而 sensor.py 形态（同文不同行）下
   「行号+原文」组合仍可区分——即**原文锚是否被击穿取决于复制程度，属不可
   依赖属性**。结论修正：三手段各管一维、不可互相替代——**空间歧义（多份同名）
   只有全路径能治；时间漂移（文件改版）靠原文锚+grep 重定位；分支态伪装靠
   is-ancestor**。裸引一律违规，无论带不带原文。
**spike 套娃区标注纪律（v0.8 新增，采艾姿势并加严）**：引用 `spike/` 下旧版
副本一律标注 `[spike-旧版副本，非生产面]`，从源头不入候选集；本稿生产面引用
（car.py/sensor.py/backend.py 等）已全量带 lulusim/ 全路径。
**自纠记录（引用者本人也会漂）**：v0.4 写 R4 时 `types.py:119`（params 段）与
v0.3 写 §7 X5 时 `sim.py:34-37` 均为落稿时点行号，现文实测分别漂至 :160 与
:21/:37——**行号是易腐品，原文字符串是不腐锚（限定见第 3 条：锚有失效形态，
全路径先行）**：引用时同时带行号+被引原文，复核人 grep 原文重定位，
行号失效不致语义失效。
**艾备工探针实测对位（随码 [实测]，本稿判据获字段级可观测量）**：
①OFF 态裸 model `na=0`、`actuator_actadr` 全 −1、dyntype 全 0——「注入链整段
不存在」在 model 面直接可检（V5 dump 三段取数口即此）；②ON 态
dyntype=FILTEREXACT+dynprm[0]=τ → `na=2`、`actadr=[0,1]`、`data.act.shape=(2,)`
——每执行器 1 状态量、索引连续，甲案（act 按执行器名对齐 actadr 搬运）可行；
③MjSpec 无 `from_model`（4.2.0 亲测）→ 挂点在 `_build_spec` 构建期直改 spec，
OFF→ON 首设必走 recompile（构建期 OFF 链不存在、无「预编译再关」捷径）——
**这反向证明 X6 短路设计不是可选项而是必然项**：关态链不存在 ⇒ 开态首设
只能是重编事件。分层口径不变。

## 2. 三类适用性与挂点（读码核对，非纸面推演）

| 类 | 引擎/dt [实测] | 执行器面 | filter 挂点 | 开态 na |
|---|---|---|---|---|
| 臂 so101 | mujoco / 0.005 | 6×`position sts3215`（shoulder_pan…gripper，xml:259-264） | `_build_spec` 遍历 actuator：`a.dyntype=FILTEREXACT; a.dynprm[0]=τ`（与 quad t1..t4 同缝，艾 A.2 探针 E2 全链路已通） | 6 |
| 机 quad | mujoco / 0.002 | 4×`motor t1..t4`，ctrlrange 0..6 N（xml:71-74） | 同上。clip 顺序：QuadController 写侧限幅在前、引擎 filter 在后（原生行为，本稿不重定义） | 4 |
| 车 track | simplecore / 0.005 | 差速轮对 `wl/wr`，**内建一阶项 `a=1−exp(−dt/tau)`，tau 默认 0.08**（lulusim/backends/simplecore/car.py:22,66-67；⚠ spike/simplecore/simplecore/car.py 为**整文件逐字节恒等的旧版副本**[spike-旧版副本，非生产面]（v0.8 实测 `git diff --no-index` 空），裸引行号+原文双命中，全路径先行，§1.6） | 注入语义=**override 内建 tau**（hw_errors 值**显式覆盖** `CarParams.tau`，非叠加；None 保留 0.08；生效终值走 `sim.hw_errors` 回显，§8④）。不做二阶级联：级联改变物理阶次、且「卖多大滞后」本就该是一个数 | —（无 na 概念） |

track 取 override 而非级联的补充理由 [推断]：内建 0.08 与注入值级联后系统等效
双极点，「τ 是几」变成不可读，profile 物料没法给单一承诺数；override 保持
一阶语义，三类的 `filter_tau_s` 在用户手册里可以说同一句话。

## 3. FILTER vs FILTEREXACT：选 FILTEREXACT（数值论证）

[来源] **MuJoCo 4.2.0 发行头文件 `mjtype.h:270-271`** mjtDyn 枚举注释（**一手**；
[实测] 本机 `site-packages/mujoco/include/mujoco/mjtype.h` 实读，版本 4.2.0=我方
在用线）：

```c
mjDYN_FILTER,        // linear filter: da/dt = (u-a) / tau
mjDYN_FILTEREXACT,   // linear filter: da/dt = (u-a) / tau, with exact integration
```

**一手源钉住的部分**：两者是同一条连续 ODE `da/dt=(u−a)/τ`，FILTEREXACT 对其做
**精确积分**——分段常值 ctrl 下解析解即 `a' = u + (a−u)·e^{−dt/τ}`（本稿所称
「精确指数式」，与 lulusim/backends/simplecore/car.py:67 同型的判断随之确认）。
**官方头文件未写出离散更新式**，
故以下具体离散式与数值后果属**推导层** [镜像备查 mujoco.readthedocs.io XML
Reference dyntype 节]：
- `FILTER`（近似积分，取前向欧拉）`act += (dt/τ)·(ctrl−act)` → **τ<dt 时系数>1，
  阶跃响应过冲/振荡**；τ≥dt 时收敛到同解；
- `FILTEREXACT`（精确积分）`act += (1−e^{−dt/τ})·(ctrl−act)`，任意 τ>0 单调稳定。
判据依据（非风格偏好）：
1. **误配防护**：profile 作者写 τ=0.001 于 quad（dt=0.002，τ<dt）——FILTER 数值
   发散/振荡，FILTEREXACT 行为正常。校验上限拦不住所有误配（用户可给 track
   τ=0.001，dt=0.005），公式无条件稳定才是根子；**τ<dt 边界失真的方向现获一手源
   语义支撑**（官方注释区分近似/精确积分，边界处二者差异即数值差异）；
2. **跨引擎同型**：SimpleCore lulusim/backends/simplecore/car.py:67 就是精确指数式；PX4 辨识惯例
   `α=e^{−Δt/T_m}` [来源 humpbacklab.com/tutorials/2.3 System Identification]
   同式。**同一个 τ 数在臂/车/机三档物理语义一致**，否则 profile 物料里
   0.05s 对三类是三个不同的东西；
3. 艾 A.1 探针 [实测 95ddc30] 用 τ=0.05、dt=2ms（比值 25，两者皆稳）取的
   0.185/0.64/0.87 曲线——落在比值大的舒适区，**不构成对 FILTER 的选型证据**；
   选型必须按比值→0 的边界情形定，那就是 FILTEREXACT。

## 4. 校验与边界（构建期，全部 raise 不静默）

| 规则 | 内容 | 理由 |
|---|---|---|
| V1 | τ 必须有限、≥0、≤ **0.2 s** | 三类真实硬件带（伺服 20–100ms、无刷 10–40ms、轮驱 ~80ms）上包络的 2 倍；超界多半是单位误写（ms 当 s）——报错比跑出"慢动作机器人"好 |
| V2 | `by_actuator` 键 ∉ 该场景执行器名单 → raise 列可用名 | 静默跳过=「以为开了其实没开」，重演 API-033「读回正常≠生效」教训 |
| V3 | 开态（τ>0 于 MuJoCo 类）na>0 → `capture/restore/simrec` 必须带 act 字段 | 高见远甲案（定长 na 数组）已裁；无 act 的 restore 后滤波器从 0 重爬，破坏 C7 对偶归零的哈希等值。**act 两条来源要分清（§8② 已裁）**：首建=ON 链内 `act:=ctrl` 预置；restore=从快照 act 字段恢复——都**不是**从 0 起爬 |
| V4 | nsample 保持 0（filter 不需要历史缓冲）；若发现 nsample>0 残留 → raise | 那是 delay 档的地盘，V2-a 出现=误配或 V2-b 代码串味 |
| V5 | 开态构建后 dump `dyntype/ dynprm[0] / na` 进构建日志 | 生效证据面（对齐「页面大按钮才算交付」——没有证据的开关是薛定谔开关） |

## 5. 默认值建议（参考档——profile 物料归产品侧，非售卖承诺）

| 类 | 参考 τ | 证据 |
|---|---|---|
| 臂 so101（sts3215） | **0.05 s** | [实测·艾 A.1 台架响应曲线所用值]；真实 ST-S3215 手册数值**未联网核到**，标 [推断待厂商表]——产品侧若要写进 Dynamixel 式 profile 物料，须以厂商 datasheet 回填 |
| 机 quad（小四轴无刷+桨） | **0.03 s**（带 0.02–0.04） | [来源] Quanser QDrone 官方硬件指南 Cobra 2100Kv 电机时间常数 40 ms（meil.pw.edu.pl Propulsion System Quanser.pdf）；[来源] PX4 辨识惯例同式；取带内偏保守中值 |
| 车 track | **0.08 s（=V1 内建，不注入）** | [实测 lulusim/backends/simplecore/car.py:22]。开态示例档可给 0.15（"老化电机"叙事）——数值最终由许清楚的 profile 拍 |

## 6. 验收对偶（并入严艳萍 G0/C 系列，不另起炉灶）

- **G0 / C7 / X6 成对（CTO §7③）**：她用例原样覆盖本通道（关态逐位=V1；
  开→关→重跑回基线哈希）。X6 短路纪律（§1.5）是 G0 的**代码面**保证、G0 是
  X6 的**判据面**检出，成对生效——filter 特有的补充：开态轮要带 act 终态
  比对（V3 配套）；C7 归零轮同时校验注入子流**未消耗公共 rng**（§1.5 第 2 条
  的机器检：ON 轮与 OFF 轮公共流取值序列必须全等）。
- **Cf（新增单通道活性，套她 C1~C6 模板）**：仅 `filter_tau_s=τ₀` 非零——
  - 方向断言（不是"有差异"就完）：阶跃指令下 t=τ₀ 时刻激励达 63.2%±2%、
    t=3τ₀ 达 95%±2%（一阶系统定义即验收式）；
  - 隔离断言：开 Cf 时其余通道读回全默认（防串味，同她纪律 §82）；
  - 双跑同 seed 逐位一致。
- **XE 跨引擎同型回归锚（新增，建议挂我账）**：同 τ₀、同 dt、同一维阶跃，
  so101(FILTEREXACT, C 侧 exp) 与 track(numpy exp) 响应曲线**容差带比对 ≤2%**
  （不是比特级——两侧 exp() 实现不同域，比特级不承诺，[推断]）。
  这是「三档一个 τ」承诺的机器可检形式。
- **性能锚（我的主业，艾落地单后跑）**：开态 vs 关态 engine_tick_ms p50/p95 与
  RTF 对比，复用 `_v1_rtf_worker.py` v2-wall-target 法 + 65s live 窗，出带
  run_id/SHA 锚的 before/after 表。预期 na≤6 的增量在单步 µs 级 [推断]，
  但 position 类 dyntype 引入 `act` 后 mj forward 路径变长，**实测说了算**，
  不设「应该没问题」绿灯。

## 7. 开放点与裁定记录（X1~X5 全关闭；同族自查已办、scope 已裁——本稿零开放点）

- ~~X1 act 初值惯例~~ **已裁（§8②）：(a) build 时 `act:=ctrl` 预置，限定 ON 态注入链内**。
  背景留档：编译后 `data.act=0`，而臂类 position 执行器 ctrl=home 位 ≠0 →
  不做预置则启动/restore 后激励从 0 爬向指令值（τ=0.05、home 1.9rad ≈ 前 0.15s
  末端"滑入"），用户会当 bug。裁定采 (a) 并加边界：**OFF 态执行器无 dyntype
  即无 act 状态变量，G0 基线零影响**（边界写死，防误读「预置破关态哈希」）；
  (a) 与严面 G4 贴面消沉降坑同族——初始态=静止平衡。与 §1.5 的分工不变：
  **首建**预置与**运行改 τ 不重置 act** 是两个决定，均已下，且同循一条原则
  （CTO 语）：**状态跳变只能来自显式语义**。
- ~~X2 track 内建 tau 的 profile 命名空间~~ **已裁（CTO DM，契约面归 CTO）**。
  可贴措辞已直给，艾定稿时原文入 `l5-api-draft.md` 即可：
  > `hw_errors.filter_tau_s`（注入面）：执行器一阶滞后 τ（秒）。**设定即覆盖**
  > 目标执行器链的模型面内建 τ（如 SimpleCore 车体 `CarParams.tau` 默认 0.08s）
  > ——**覆盖非级联非叠加**；**未设定则模型面值原样保留**，OFF 态与 V1 比特级
  > 一致（X6 短路）。`sim.hw_errors` 查询返回**覆盖后生效终值**；`CarParams.tau`
  > 仍独立可查（模型面属性，不并入注入命名空间）。

  附三条措辞原则均已落本稿：**两 surface 两命名不合并**（`CarParams.tau`=资产
  物理属性归模型段、`filter_tau_s`=平台行为叠加归 hw_errors 段，交叉引用防混淆，
  不改任何现名——改名炸旧文件兼容，拍板⑤禁区）→ R3/R4；**优先级写死一句话**
  「注入面 > 模型面，仅 ON 态生效」→ R3/R4 句首；回显终值纪律 → R3。
- ~~X3 开关 API 终名~~ **已裁**：`hw_errors`（cbe900f §7①，采纳 yan 占位、
  [实测] 零命名冲突；不选 hw 缩写=preset 后真机在环语义冲突、不选 preset 承载）。
- ~~X4 delay 键位预留形式~~ **已裁（§8③）：不锁名，维持本稿 R1「误配即报错」**。
  裁语：锁名=粒度未定期的接口提前承诺（`delay_s` 连续 vs 传感器 `delay_steps`
  离散未收敛）；V2-b 定稿时**连粒度带键名一并裁**。本稿 R1 校验不动。
- ~~X5 独立 RNG 子流派生与公共流 owner~~ **已裁（§8①）：权威种子 owner = Sim 门面**。
  [实测] `Sim(seed=…)` 现成（**lulusim/sim.py:21** DEFAULT_SEED=0、**:37**
  seed 落成员）、平台**无共享
  Generator 对象**（各消费者私有播种，灰度先例
  lulusim/backends/simplecore/sensor.py:21/:24-25）——
  「两侧各建各的流」被结构本身封死，"公共流只读不调"自动成立。派生式收敛为
  `sim.seed ⊕ 通道名`（名字非序号，防通道增删串改既有噪声序列），reset 随
  灰度先例回初始播种。§1.5 约束块已按此重写，落码归艾、断言归严（同一派生式）。
- ~~X3 同族自查（CTO DM 附项）~~ **已办已裁 → R4**：`noise_std`（模型面）vs
  `noise_std_rad`（注入面）四原则（覆盖非叠加/注入面优先/OFF 短路/回显终值）
  已照 R3 句式入组；域适配 scope 亦已裁（CTO 准倾向：rad 键仅限 rad 域编码器类，
  灰度不接入，V2-b 需求若现走 `noise_std_norm` 新键不复用）——详见 R4，本稿无余留。

## 8. 与相邻文档关系

- 内核注入缝实现（艾，V2-a ~1 人周含 act 协议字段）> 本稿是它的**用户面契约输入**；
- HW-NONIDEAL-SPEC-001（我）：本稿新增执行器侧第 6 通道 `filter_tau_s`，
  五通道（偏置/死区/齿隙/量化/噪声）+传感器 delay_steps 原样不动；
  传感器链走 noise_hook（已预留），与本稿执行器编译期链正交，分层不重叠（艾 A.2）；
- 页面 toggle（钱端方，交付主体）：按 CTO §7①，**toggle = `hw_errors` 这张
  API 面的视图、不是第二通道**——profile 写路径最终就是 `set_hw_errors`，
  本稿不为 ui 另开通道；§4 V5 dump 证据面即"按钮按下看得见生效"的服务端对偶；
- V2-b 预告：delay（nsample 变长缓冲，协议扩展单评）+ deadband/slew（写侧包装）。

—— 苏算子，数字与判据以实测为准，本稿 [推断]/[来源·二手] 项在落地单前逐条转 [实测]。
