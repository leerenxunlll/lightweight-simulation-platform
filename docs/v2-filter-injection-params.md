# V2-a 电机动态注入（filter 单档）参数面设计草案

- 编号：V2-FILTER-PARAMS-001 **v0.2** · 编制：苏算子（算法优化）· 2026-12-31
  （v0.2 变更：吸收 CTO §7 三裁 cbe900f/00ba5b0——`hw_errors` 定名、X6 代码
  短路纪律、独立 RNG 子流约束；encoder_mount 钉为 C4 装位变体；新增 X5 开放点）
- 依据：小王 16:25 开工令（拟真一链，出口 1/9）；CTO 裁定 48be7c4 / 819c619
  （**本批只做 filter 单档**，delay 变长历史缓冲拆 V2-b 单评）与 **§7 三裁
  cbe900f（已合 main 00ba5b0）**；艾皮安评估纸 95ddc30（双层注入：编译期
  filter + 运行期 deadband/slew）；严艳萍双态用例 df15655（五通道命名对齐，
  本稿通道并入其 C 系列模板）。
- 性质：**设计草案**。开关 API 名**已定 `hw_errors`**（CTO §7①，构造/查询/
  运行改三面）；profile 数值属产品物料（许清楚侧），本稿只给参考档与校验规则。
- 证据纪律：[实测]=本机 main/dev 态执行或读码；[来源]=可查外部附 URL；
  [推断]=方向判断待验。

---

## 0. 一句话结论

filter 单档在 MuJoCo 类（臂/机）走 **MjSpec 编译期 `dyntype=FILTEREXACT`**，
在 SimpleCore 类（车）**复用其既有一阶项**——三类共用一个用户参数
`filter_tau_s`（秒，0=无滞后档，缺省=关）。两个必须写进验收的语义陷阱：
①track 的 V1 基线**本身含 tau=0.08 电机滞后** [实测 car.py:22]，
「关=比特级一致」对 track 的含义是**保留 0.08**，τ=0 不是关闭档而是「理想电机」档；
②MuJoCo 选 FILTER 还是 FILTEREXACT 不是风格问题——τ<dt 时前者数值过冲，
且 FILTEREXACT 与 SimpleCore 内建项**同公式**，是跨引擎 profile 可比的前提（§3）。

## 1. 参数字典（内核注入缝的用户面，全默认关闭）

API 面按 CTO §7① 定名（不另造名，对齐 `sanity_thresholds` 可查可调家族先例）：

```python
Sim(scene, seed=..., hw_errors=None)     # 构造：None / 缺省 = 关闭 = V1 比特级一致
sim.hw_errors                            # 查询：读回当前生效值（含默认展开）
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
既有注释（backend.py:12「None 路径不做任何额外」）：
关态在**构建期就不设 dyntype/delay**（na 恒 0）、track 不覆盖 `CarParams.tau`，
注入链整段不存在，而非存在但乘零。严艳萍 G0 是这条的机器检。

**独立 RNG 子流（本键的实际暴露面在 C7）**
`filter_tau_s` 本身是确定性算子、不消耗随机数；但它与五通道同挂一张
`hw_errors` 面，而 ON 态的 noise/量化走 rng——**平台公共随机序一旦被注入
通道消耗，严艳萍的 C1（双跑噪声序列逐位同）与 C7（开→关→重跑回基线哈希）
会两头炸**：C7 的关态轮若因前面 ON 轮改变了公共流，重跑就不再是 V1 轨迹。
故约束写死在参数面层：
1. 注入通道所需随机数一律取**独立子流**（如 `rng = default_rng(seed).spawn(n)`
   或 `SeedSequence.spawn_key`，按通道名派生稳定 key，**通道顺序变动不得
   改变各子流实际取值**——否则加一个通道会串改既有通道的噪声序列）；
2. 公共随机序（场景/物理侧）由平台独占，注入链**只读不调**；
3. 子流消耗量与 τ 无关（τ 改值不改变序列长度），保证「同 seed 同通道 ⇒ 同噪声」。
这条属实现约束但影响 API 语义承诺（改 τ 不该换噪声），所以放进参数面文档。

**set_hw_errors 的时间语义（与 filter 的交互要写明）**
运行改 τ 属**下一 tick 起效、不回改已产出状态**（CTO 原话）。对 filter 的具体含义：
改 τ **不重置** `data.act`——滤波器从当前 act 值按新 τ 继续演化（物理正确：
换的是被控对象特性，不是把电机瞬间拍回零位）。落码时别顺手在 `set_hw_errors`
里做 `act:=ctrl` 预置，那会把一次参数调整伪装成一次状态跳变，破 C7 归零对偶。
**首建**时的 act 初始化是另一件事，见 §7 X1。

**schema 纪律（拒绝静默）**：
- R1 未知键（如 `delay_s`/`deadband`）→ **构建期显式 raise**，不忽略不降语义
  ——V2-b 键位届时由 CTO 定，本批误配必须报错而非假成功；
- R2 `filter_tau_s` 不存在或整个 `hw_errors=None` → 恒等，**不产生 na**（引擎面
  dyntype=NONE、track 保留资产内建 tau），这是 G0 的机器可检形式；
- R3 τ=0 与「键缺省」**不等价**（track 上）：τ=0=理想电机（显式改基线），
  缺省=不注入（继承基线）。校验对 track τ=0 打印告警，防当成关闭开关误用。

## 2. 三类适用性与挂点（读码核对，非纸面推演）

| 类 | 引擎/dt [实测] | 执行器面 | filter 挂点 | 开态 na |
|---|---|---|---|---|
| 臂 so101 | mujoco / 0.005 | 6×`position sts3215`（shoulder_pan…gripper，xml:259-264） | `_build_spec` 遍历 actuator：`a.dyntype=FILTEREXACT; a.dynprm[0]=τ`（与 quad t1..t4 同缝，艾 A.2 探针 E2 全链路已通） | 6 |
| 机 quad | mujoco / 0.002 | 4×`motor t1..t4`，ctrlrange 0..6 N（xml:71-74） | 同上。clip 顺序：QuadController 写侧限幅在前、引擎 filter 在后（原生行为，本稿不重定义） | 4 |
| 车 track | simplecore / 0.005 | 差速轮对 `wl/wr`，**内建一阶项 `a=1−exp(−dt/tau)`，tau 默认 0.08**（car.py:22,67-69） | 注入语义=**override 内建 tau**（hw_errors 值覆盖 `CarParams.tau`；None 保留 0.08）。不做二阶级联：级联改变物理阶次、且「卖多大滞后」本就该是一个数 | —（无 na 概念） |

track 取 override 而非级联的补充理由 [推断]：内建 0.08 与注入值级联后系统等效
双极点，「τ 是几」变成不可读，profile 物料没法给单一承诺数；override 保持
一阶语义，三类的 `filter_tau_s` 在用户手册里可以说同一句话。

## 3. FILTER vs FILTEREXACT：选 FILTEREXACT（数值论证）

[来源·二手镜像，待 CTO 按 mujoco.readthedocs.io XML Reference 原文复核]
- `FILTER`：欧拉离散 `act += (dt/τ)·(ctrl−act)` → **dt>τ 时系数>1，阶跃响应过冲
  等幅振荡**；
- `FILTEREXACT`：精确指数积分 `act += (1−e^{−dt/τ})·(ctrl−act)`，任意 τ>0 单调稳定。
判据依据（非风格偏好）：
1. **误配防护**：profile 作者写 τ=0.001 于 quad（dt=0.002，τ<dt）——FILTER 数值
   发散/振荡，FILTEREXACT 行为正常。校验上限拦不住所有误配（用户可给 track
   τ=0.001，dt=0.005），公式无条件稳定才是根子；
2. **跨引擎同型**：SimpleCore car.py:67 就是精确指数式；PX4 辨识惯例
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
| V3 | 开态（τ>0 于 MuJoCo 类）na>0 → `capture/restore/simrec` 必须带 act 字段 | 高见远甲案（定长 na 数组）已裁；无 act 的 restore 后滤波器从 0 重爬，破坏 C7 对偶归零的哈希等值 |
| V4 | nsample 保持 0（filter 不需要历史缓冲）；若发现 nsample>0 残留 → raise | 那是 delay 档的地盘，V2-a 出现=误配或 V2-b 代码串味 |
| V5 | 开态构建后 dump `dyntype/ dynprm[0] / na` 进构建日志 | 生效证据面（对齐「页面大按钮才算交付」——没有证据的开关是薛定谔开关） |

## 5. 默认值建议（参考档——profile 物料归产品侧，非售卖承诺）

| 类 | 参考 τ | 证据 |
|---|---|---|
| 臂 so101（sts3215） | **0.05 s** | [实测·艾 A.1 台架响应曲线所用值]；真实 ST-S3215 手册数值**未联网核到**，标 [推断待厂商表]——产品侧若要写进 Dynamixel 式 profile 物料，须以厂商 datasheet 回填 |
| 机 quad（小四轴无刷+桨） | **0.03 s**（带 0.02–0.04） | [来源] Quanser QDrone 官方硬件指南 Cobra 2100Kv 电机时间常数 40 ms（meil.pw.edu.pl Propulsion System Quanser.pdf）；[来源] PX4 辨识惯例同式；取带内偏保守中值 |
| 车 track | **0.08 s（=V1 内建，不注入）** | [实测 car.py:22]。开态示例档可给 0.15（"老化电机"叙事）——数值最终由许清楚的 profile 拍 |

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

## 7. 待拍板开放点（不自定案；X3 已由 §7① 定名解决）

- **X1 act 初值惯例**：编译后 `data.act=0`，而臂类 position 执行器 ctrl=home 位
  ≠0 → 启动/restore 后激励从 0 爬到指令值（τ=0.05、home 1.9rad ≈ 前 0.15s
  末端"滑入"）——用户会当 bug。候选：(a) build 时 `act:=ctrl` 预置（我荐，
  一行、进快照哈希、三引擎语义一致）；(b) 文档声明"开机整定段"。归 CTO 裁。
  注意与 §1.5 的关系：**首建**预置是一件事，**运行改 τ** 不重置 act 是另一件事，
  两个决定要分开下。
- **X2 track 内建 tau 的 profile 命名空间**：override 语义定了，但 `CarParams.tau`
  与 `hw_errors.filter_tau_s` 谁覆盖谁的表述要在 l5-api 契约定稿（本稿按
  "hw_errors 覆盖内建"写）。归 CTO/艾。
- ~~X3 开关 API 终名~~ **已裁**：`hw_errors`（cbe900f §7①，采纳 yan 占位、
  [实测] 零命名冲突；不选 hw 缩写=preset 后真机在环语义冲突、不选 preset 承载）。
- **X4 delay 键位预留形式**：本稿选了 R1「误配即报错」，不选"保留键名"——
  V2-b 落地时键名再议。若 CTO 想现在就锁名，请批注。
- **X5（新增，§1.5 RNG 约束的落地位）**：独立子流的派生方式（`spawn_key` 按
  通道名 vs 按注册顺序）影响「加新通道会不会改既有通道噪声序列」——本稿要求
  按通道名派生，落码归艾，但**平台公共 rng 的 owner 在谁手里**（Sim 门面 vs
  backend）要 CTO 一句话，否则两侧各建一个流，C1 断言照样能过但语义分叉。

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
