# 确定性回归自动化报告（DET-REG-001 v1.0）

- 执行：研发与架构部 · 苏算子
- 日期：2026-12-30
- 任务：M1 #31 交付② / WBS a6 / QA-M1-LIB-001 v1.1 D-01/D-02（阶段一）/D-05
- 设计批复：高见远（a6 草案批准：ctrl 入哈希、白名单制、N1–N3 自校准达标、
  events 入白名单——契约 v1.7 B11 升 P1 后告警事件属确定性输出）
- 状态：全套 PASS；**待严过关复核签收**（D 组门禁生效以签收为准）
- 凭证：`results/determinism_*.json`（UTC 时间戳，只增不覆盖）；
  `out/latest_hashes.json` 为机器可重建产物（重跑可覆盖），两类分离。

## 1. 一条命令

```bash
python tests/determinism/determinism_check.py          # 自校准+黄金集+续跑（约 1 分钟）
python tests/determinism/determinism_check.py --long   # 附加 D-05 长稳 100 万步（+15s）
```

执行顺序（硬门禁）：**先自校准后回归**——自校准任一负向漏检=框架不合格，
退出码 2，正向结果全部作废（「测试代码也要被测试」教训入规）。

## 2. 哈希规范化（canonicalization，架构师已批）

- 哈希对象=白名单：每步 `(qpos, qvel, ctrl)`（MuJoCo）/
  `(x,y,theta,wl,wr,g0..g4,ctrl_wl,ctrl_wr)`（SimpleCore 循迹），
  float64 小端 `tobytes()` 连续 SHA-256，**不做 round/format**；
- 头部先哈希 `(engine, engine_version, scenario_id, seed, n_steps, layout)`
  ——防跨场景碰撞与空序列；
- 墙钟（created_utc/wall_seconds/engine_tick_ms）、路径、主机名一律不进哈希
  （白名单制天然免疫，黑名单漏一个就假绿）；
- events 序列接口已预留（seq/sim_time/kind/payload 白名单，墙钟剔除），
  a3 平台事件通道落地后接入，只改采集端不改哈希器；
- 防假 PASS 三断言（比对前强制）：轨迹非空、两次 n_steps 相等且等于命令序列
  预期步数、layout 一致——任一不满足=FAIL 而非跳过（M0 空哈希教训）。

## 3. 自校准负向用例（已知答案，5/5 检出）

| 用例 | 注入 | 期望 | 实测 |
|---|---|---|---|
| N1_perturb_simplecore | 第 100 控制步 ctrl_wl +0.01 | 判不一致 | 检出（哈希不一致）|
| N1_perturb_mujoco | 第 1000 物理步 ctrl[0] +0.01 | 判不一致 | 检出 |
| N2_nondeterministic_seed | seed=time.time_ns() 噪声双跑 | 判不一致 | 检出 |
| N3_empty_trace | SimpleCore record=False 空对空 | FAIL | 检出（空轨迹拒绝比对）|
| N3_empty_trace_mujoco | MuJoCo record=False 空对空 | FAIL | 检出 |

### 3.1 N2 归因核查（防「非头哈希假 FAIL」）

N2 用 `seed=time.time_ns()` 注入非确定源。若哈希头部已包含 scenario_id（含 seed
字样），检出可能只是**头部字符串不同**而非轨迹内容真的分叉——那样框架等于没测到
东西。故 N2 用例内嵌 `_content_hash(seed)`：把 scenario_id **固定为同一值**、只换
seed 重算内容哈希，断言二者仍不同。

**落盘位置（重要，别按顶层键查）**：凭证 JSON 的
`self_check[2].attribution`（N2 是自校准列表的第 3 项，index=2），**不是顶层字段**。

`determinism_20261230T062709Z.json` 实测值（严过关 8636f43 已逐字核对）：

```json
{"content_hash_s1": "9b5f16b094f0850a",
 "content_hash_s2": "232884bad2aac764",
 "content_differs": true,
 "note": "固定头部后内容哈希仍不同 → 检出来自轨迹内容，非头哈希假 FAIL"}
```

`content_differs=false` 时框架判不合格（退出码 2），正向结果同时作废。

## 4. 黄金集正向回归（16/16 PASS，同进程双跑+跨进程重跑双口径）

| 场景 | 步数 | 哈希（前 16 位）|
|---|---|---|
| simplecore_line_seed42 | 3000 控制步（6000 物理步）| 301d3fc883890288 |
| simplecore_line_seed7_noise0.05 | 3000 | 0344b26818797fcf |
| grasp_seed0..9（M0 抓方块 10 种子）| 各 4750 | 见凭证 JSON（10 条全哈希）|
| showcase_arm | 3000 | 1ba372ca5de33b8e |
| showcase_dual_arm（SO-101+UR5e）| 3000 | 3d3db42675edb663 |
| showcase_mobile_arm | 3000 | b641001e31171639 |
| showcase_quadrotor（飞控在线）| 3000 | 04e027361bb3ba99 |

- 循迹固定 30 仿真秒（不提前完赛退出，保证步数确定）；抓方块初始扰动与
  grasp_demo.run_trial 完全同口径（同一 rng 调用序）；showcase 四路径固定
  6 仿真秒，ctrl 口径与 perf-baseline 一致。
- 跨进程：每场景另起独立子进程重算哈希，与主进程逐位一致（16/16）。
- 完整哈希见 `results/determinism_*.json` 与 `out/latest_hashes.json`。

## 5. D-02 状态保存/续跑（阶段一）——重要引擎发现

**mjSTATE_FULLPHYSICS 不够，必须 mjSTATE_INTEGRATION**（实测踩坑，
平台快照 API 设计直接输入，已抄送架构师/艾皮安）：

| 规格 | 内容 | 续跑 500 步后 vs 不间断 |
|---|---|---|
| mjSTATE_FULLPHYSICS | time+qpos+qvel+act | **逐位分叉**：qpos maxdiff 6.9e-11（不含求解器 warmstart，续跑首步约束求解初始化不同）|
| mjSTATE_INTEGRATION | +qacc_warmstart/efc 等积分器全量 | **逐位一致**（qpos/qvel/time 全等）|

6.9e-11 数值上微小，但「逐位一致」判据下哈希必炸——**容差比对会静默放过，
这正是逐位判据的价值**。负向两条均检出：①未恢复状态续跑不一致；
②FULLPHYSICS 规格续跑不一致（证明判据有区分力）。

阶段二（平台快照 API save→load→续跑，revision 语义）待艾皮安 a3 交付后补，
当前如实标**待验证**。

## 6. D-05 长稳（--long）

100 万物理步（MuJoCo 抓方块场景）：15.24s 墙钟，NaN/Inf 0，
RSS 173.0→173.0 MB（零增长）。30min 档按需另跑。

## 7. 测试环境

Windows-11-10.0.26300 / Ryzen 7 8745HS / Python 3.13.14 / mujoco 4.2.0 /
numpy 2.6.0（凭证 JSON env 字段同步记录）。同机同版本口径，跨机不承诺
（NFR-03）。

## 8. 诚实边界与后续

- 被测对象当前为 spike 双引擎（架构师批准先行，不等 a1）；a3 .simrec 落地后
  哈希对象切换到平台快照流，需与艾皮安会签「JSON float repr 级往返无损」
  对接断言（load(dump(x))==x 逐位，含 -0.0/次正规数边界；NaN 按协议禁止出现
  则断言不出现）——架构师批复要求，待 a3 交付执行；
- solver_warning 等 events 当前 spike 无通道，白名单接口已预留未接入（如实声明）；
- 跨引擎不比对（SimpleCore/MuJoCo 各自验，物理语义不同）。