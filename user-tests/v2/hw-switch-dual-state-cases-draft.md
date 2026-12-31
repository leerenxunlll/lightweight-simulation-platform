# V2 拟真开关双态验收用例设计（草案 v0.1）— yan-api 外部用户视角

- 状态：**初步草案**（team-lead 16:26 令②，挂账转正式，今晚出初步）
- 需求源：老板「硬件误差仿真可开关」= PRD FR-27 / WBS b9 / HW-NONIDEAL-SPEC-001 v0.1
- 平台既有面（用例命名**对齐它、不自造**）：
  - `noise_hook`（`backends/{mujoco,simplecore}/backend._Session`，默认 None，
    苏算子 a6 已验「None 路径与无 hook 比特级一致」）
  - 参数通道（spec §1）：执行器 `zero_offset_rad / deadzone_rad / backlash_rad`；
    传感器 `encoder_bits / encoder_mount / noise_std_rad / delay_steps`
  - 既有判据 M1L-G-03（m1-library-acceptance.md L154）：默认关=比特级一致 /
    开=同种子可复现 / 开→关→重跑回基线（对偶负向）
- 本稿定位：**用户侧（L5 外部学生）验收**，不测平台内部实现；平台侧单测归苏算子/艾皮安。
  开关的最终 API 名待高见远把关；本稿用 `hw_errors=<dict|None>` 占位，落定后替换。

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

### G0 关态比特级一致（防回归基线）
- 做法：冻结 V1（tag lulusim-v0.1.0-beta 后 main）跑三 preset（so101/track/quad）
  各 N 步，存 `snapshot()` 序列哈希 + 末态数值；V2 OFF 态重跑。
- 断言：`hash_off == hash_v1`（逐 preset）；末态 qpos/qvel 逐元素 ==（非近似）。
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

### C7 复合态可复现 + 对偶归零（对齐 M1L-G-03）
- ON-full（全通道非零，seed 固定）跑两遍 → `hash_on1 == hash_on2`（同 seed 可复现）。
- **对偶负向**：ON 跑完 → 切 OFF 重跑 → `hash == hash_v1`（开过再关必须回基线，
  证明无残留状态污染；这是 M1L-G-03 明文判据）。

### A1~A3 双态下「同一算法」表现差异（老板真正要的叙事）
> 这是本设计的核心交付：不是测“噪声存不存在”，是测“**同一个学生写的算法**，
> 关态能打 100 分、开态掉到多少”，给出 V2 拟真开关对下游算法的**影响面曲线**。

固定三段自写算法（L5 面，跨 V1/V2 同一份代码）：
- **A1 臂定点（so101 servo_to_pose）**：指标 = 稳态位置误差 / 调整时间。
  断言：OFF 稳态误差 ≤2mm；C4(mount=motor) 开态稳态误差≈b（零点偏置不可消）；
  C1 开态稳态误差 σ 抬升可测。给「误差 vs 通道强度」表。
- **A2 臂抓取（safe_descend + 夹取）**：指标 = 成功率 / 是否 blocked 误判。
  断言：OFF 抓取链成功；开 C2 delay 后可能 servo 未到位即判定 → 成功率随 delay 下降；
  记录失败工况供 quickstart「开噪声后 X 算法需重调参」提示。
- **A3 四旋翼悬停（T3' 同款自写 PD）**：指标 = 高度偏差 max。
  断言：OFF 悬停 ≤5cm（已实测 0.00cm）；C1/C2 开态偏差抬升且随 σ/n 单调；
  给「悬停偏差 vs (σ, delay)」二维表。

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

## 3. 待明确（阻塞项，回 team-lead/苏算子）
1. 开关最终 API：`hw_errors=dict` / `Sim(hw=...)` / preset 参数？（高见远 b9 把关后定，
   本稿 `hw_errors` 是占位）。
2. 「delay 之外的 filter」确切边界：spec 里 filter 类 = noise/量化/偏置/齿隙/死区，
   delay 单列——C1~C6 已按此拆；若老板口径不同请纠正。
3. ON-full 复合态是否有官方参数组合（默认套餐），还是用户自填？影响 A1~A3 表格列。
4. 基线哈希锚：V1 三 preset 的 hash 由谁冻结（我可产出首轮，严国关复核签名）。

## 4. 落地形态（正式化时）
- 脚本：`user-tests/v2/hw_switch_dual_state.py`（本稿先设计，落码待开关 API 定稿）
- 证据：`evidence_hwswitch/`，四键 + 每通道逐条 json + 双态差异表 csv
- 复用：G0 关态基线脚本可并入 `api31_32_33_retest` 同款 Ev 框架（双 SHA 键）
