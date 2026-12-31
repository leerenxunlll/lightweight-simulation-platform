# CPU 物理侧性能基线报告（PERF-BASE-001 v1.4）

- 执行：研发与架构部 · 苏算子（算法优化）
- 日期：2026-12-30（UTC 凭证时间戳 20261230T0346xx–0611xx）
- 任务：M1 #31 交付① / WBS c1 前置 —— 「性能不劣化」门禁（QA-M1-LIB-001 **v1.4** D-04）基线
- 状态：基线数据已由严过关按三条件核对（重算/repeats=5/空闲记录）签收口径确认；
  R-01 整改（后台负载字段入凭证）已落码，正式签收以严过关复核为准
- v1.1 变更：按严过关签收整改项以 **repeats=5** 重采正式基线；新增 median 双口径
  （best+median，D-04 v1.1 定稿）；凭证 params 带判据版本号 `QA-M1-LIB-001 v1.1`。
  repeats=3 旧凭证保留作方法学论证证据（口径演进见 §2.3），不作签收基线。
- v1.2 变更：新增 §3.3 负载敏感性（主理人独立复跑对照凭证入档）+ D-04 执行
  条件（同等空闲条件/超阈先复跑）+ best vs median 口径裁决数据。
- v1.3 变更：**修正 trials 序列化精度（round 6 位→全精度）**——主理人定位
  空转场景凭证 median 与 trials 重算差 ~0.16% 的根因是落盘 round 到 6 位小数
  （wall≈0.00024s 只剩 3 位有效数字，量化误差 ~0.2%），违反「凭证可独立重算
  核对」纪律。修后重采两份全精度凭证并新增独立重算断言脚本
  `verify_credentials.py`（mean/best/median 三字段从 trials 逐位重算核对 +
  扰动 trial 负向自校准），新凭证全 PASS，空转场景重算差异归零。
  **正式基线以新凭证为准：`perf_baseline_20261230T040751Z.json` /
  `perf_baseline_20261230T040813Z.json`**（§3.1 已更新）；旧凭证保留作
  方法学证据（其空转场景重算超差为已知精度问题，verify 脚本如实报 WARN）。
- v1.4 变更（**R-01 整改，严过关 v1.4 签收要求**）：`bench_physics.py` 新增
  `background_load()` 采集（psutil `cpu_percent(interval=1)` + loadavg + 采样
  UTC 时间戳），**执行前后各采一次写入凭证 `env.background_load`
  {before, after, idle_condition_met}**；凭证新增显式标记
  `serialization: "full_float64_str"`（替代 verify 的启发式 legacy 判定，
  严过关小建议采纳）。R-01 整改版首采凭证 `…061047Z`：**执行时机器被其他
  同事任务占用（cpu_percent before 47.8% / after 45.9%），
  idle_condition_met=false**——该凭证如实标记为非空闲条件，**不作正式基线**
  （见 §3.4 说明与数字对照）；正式基线待机器空闲时重采后另附。
  另采纳严过关口径⑧（D-04 参照=b 两轮 median 较低值）与口径⑨
  （simplecore_idle 只监控量级 >100 万 steps/s，不设百分比阈值）。
- 凭证：`results/perf_baseline_*.json`（10 份，UTC 时间戳命名，**只增不覆盖**——
  重跑基准脚本只新增凭证，不清空历史；本报告数字全部可在凭证 JSON 中逐一对账）

## 1. 测试环境（凭证 JSON `env` 字段同步记录）

| 项 | 值 |
|---|---|
| OS | Windows-11-10.0.26300-SP0 |
| CPU | AMD Ryzen 7 8745HS w/ Radeon 780M（16 逻辑核，无独显） |
| RAM | 38.4 GB |
| Python | 3.13.14 |
| mujoco | 4.2.0 |
| numpy | 2.6.0 |
| psutil | 7.2.2（内存测量用，`python -m pip install psutil`） |

低配硬件（UHD 620 级）**未测**，本报告数字不外推（NFR-02 口径）。

## 2. 范围与方法

**只测 CPU 物理侧**。渲染侧不重复造基准，引用钱端方已有实测结论
（spike/asset-convert，FE-VIEWPORT-001）：四臂 21–24 draw call 满帧 59.8FPS；
2 万刚体 13,801 draw call 跌至 8.7FPS——**瓶颈是 draw call 提交而非面数**。

### 2.1 场景集（XML 单一真源，直接 import 上游脚本，不复制模型）

| 场景 | 模型来源 | 负载口径 |
|---|---|---|
| mujoco_arm | showcase/arm_demo.py XML（自建 4 关节臂+夹爪+桌面物块，nq=13） | ctrl 恒定保持 HOME |
| mujoco_dual_arm | assets/scene_builder_demo.py `build_scene()`（SO-101+UR5e 双真实臂 MjSpec attach，nq=19/ngeom=83） | ctrl 恒定保持 HOME |
| mujoco_mobile_arm | showcase/mobile_arm_demo.py XML（差速车+甲板臂同一 MJCF，nq=22） | ctrl 恒定（驻车+臂收拢） |
| mujoco_quadrotor | showcase/quadrotor_demo.py XML（nq=7） | **级联 PID 飞控每物理步在线**（用户真实负载） |
| simplecore_idle | SimpleCore 空世界 | 纯 `world.step()` 内核开销下界 |
| simplecore_line | SimpleCore 1 车+5 路灰度+P 控制（与 demo_line_follow 同参数） | 物理 200Hz / 控制 100Hz |

上游模型变更 → 基线负载自动跟随 → 触发 D-03 基线评审（禁止静默变绿）。

### 2.2 计时与内存方法

- 每场景**独立子进程**（内存口径互不污染），预热 0.5 仿真秒不计时；
- `time.perf_counter` 只包物理循环（ctrl 回调计入，录制/渲染不计入）；
- **repeats=5 轮 × 每轮 10 仿真秒**（D-04 v1.1 定稿）；记录 best+median 双口径；
- 内存双口径：psutil 当前 RSS + Windows `K32GetProcessMemoryInfo.PeakWorkingSetSize`
  （进程生命周期峰值，含模型编译瞬时峰值，口径更硬）。

### 2.3 计时窗与轮数选择（实测依据，非拍脑袋）

- 2s 窗试跑：轮间波动最高约 2 倍（simplecore_line trials 0.0154/0.0253/0.0364s），
  OS 调度噪声淹没信号 → 弃用；
- 10s 窗 repeats=3：轮间收敛到 ±10% 量级，但**跨进程仍有 ±10~20% 波动**
  （dual_arm 33283 vs 29971 steps/s，差 11%）；
- 10s 窗 repeats=5（定稿）：median 抗单轮离群值（如 dual_arm run A 第 4 轮
  0.1737s 明显离群，median 口径不受其污染）。
- 以上口径演进驱动了 D-04 v1.1 判据修订（median 相对 median ≤10%，超阈自动
  重跑一次再裁决）——严过关已核对原始 JSON 采纳（QA-M1-LIB-001 v1.1 版本记录）。

## 3. 实测结果

### 3.1 正式基线（v1.3 全精度 trials，repeats=5 × 10s 窗，两次独立完整运行）

run A = `perf_baseline_20261230T040751Z.json`，run B = `perf_baseline_20261230T040813Z.json`。
两份均通过 `verify_credentials.py` 独立重算核对（mean/best/median 从 trials
逐位重算一致 + 扰动负向自校准检出）。

| 场景 | steps/s median（A / B） | steps/s best（A / B） | RTF median（A / B） | 峰值工作集 MB | 稳态 RSS MB |
|---|---|---|---|---|---|
| mujoco_arm | 52,133 / 47,707 | 54,766 / 51,860 | 104.3× / 95.4× | 72.7 / 72.7 | 65.5–65.9 |
| mujoco_dual_arm | 35,773 / 38,600 | 42,985 / 43,704 | 71.5× / 77.2× | 456.1 / 458.6 | 162.3–166.7 |
| mujoco_mobile_arm | 30,579 / 28,707 | 31,950 / 30,369 | 61.2× / 57.4× | 73.0 / 72.9 | 65.3–65.7 |
| mujoco_quadrotor | 11,519 / 12,806 | 12,404 / 13,174 | 23.0× / 25.6× | 72.0 / 72.2 | 65.0–65.1 |
| simplecore_idle | 6,865,775 / 5,310,675 | 8,133,387 / 6,889,425 | 34,329× / 26,553× | 41.7 / 41.8 | 41.7–41.8 |
| simplecore_line | 17,564 / 16,258 | 18,757 / 17,276 | 87.8× / 81.3× | 44.1 / 44.1 | 44.1 |

注：simplecore_idle 计时窗仅 ~0.3ms，OS 调度粒度主导，跨运行波动大
（median 530万–690万），其意义是「内核开销可忽略」的量级证据，不适合作
10% 阈值的回归监控对象——建议 D-04 对 idle 场景只监控量级（>100万 steps/s）
不设百分比阈值（待严过关裁决）。

历史凭证（不作签收基线，保留作方法学证据）：repeats=5 旧精度
（`…035150Z`/`…035208Z`，v1.2 §3.3 负载对照即基于此）、repeats=3 探索
（`…034724Z`/`…034741Z`）、2s 窗（`…034634Z`/`…034653Z`）、主理人负载对照
（`…035636Z`）。旧凭证空转场景 trials 重算超差为 v1.3 前已知序列化精度问题。

### 3.2 结论与归因

1. **全部典型场景 CPU 物理侧余量充足**：最重的车臂组合 59×实时（median）、
   四旋翼（含 Python 飞控每步在线）23–25×实时——60Hz 渲染节拍下物理预算
   占用 <3%（车臂）~ <9%（四旋翼，按 2ms 步长每渲染帧 16.7 物理步折算）。
   「仿真慢于实时」提示（快照协议 engine_tick_ms）在本机不会因物理侧触发。
2. **四旋翼 µs/step ≈ 79–85（median），比单臂（21–22）高约 4 倍**，但 nq=7
   远小于臂的 13——瓶颈不在物理求解而在 **Python 飞控回调**（每步四元数→
   旋转矩阵 + 4×4 线性求解）。这是 M1 封装层的已知优化点（飞控降频到
   100–200Hz 或向量化），本基线如实记录当前口径，不预支优化。
3. **dual_arm 峰值工作集 ~457MB vs 稳态 RSS ~165MB**：峰值发生在 MjSpec
   attach+compile 期（SO-101/UR5e 真实 mesh 编译），运行期稳态 ~165MB。
   资产越多编译峰值越高——多机场景内存门禁应按「编译峰值」口径设防。
4. **SimpleCore 空转 0.12–0.13µs/step**：内核调度开销可忽略；循迹负载
   ~55–62µs/step（median）主要在灰度采样（track.gray_at 逐探头 Python
   调用）——与四旋翼同理，Python 侧传感器路径是 SimpleCore 的热点，
   M1 可向量化。
5. **波动口径**：同机同版本跨进程 median 波动实测 ±3~13%（simplecore_line
   16121 vs 18305 差 13% 为最大者），性能回归判定不可用单次单轮数字——
   D-04 v1.1 的「超阈自动重跑再裁决」条款由此数据支撑。

### 3.3 负载敏感性（主理人独立复跑对照，v1.2 新增）

主理人在**机器有其他同事任务并行**条件下复跑（凭证
`perf_baseline_20261230T035636Z.json`，同参数 repeats=5×10s），与本基线
（采集时机器空闲，无并行重负载任务）对照：

| 场景 | 基线 median（A/B） | 负载下 median | 负载下 best | median 劣化幅度* |
|---|---|---|---|---|
| mujoco_arm | 46,932 / 45,563 | 41,763 | 43,465 | −8.3% ~ −11.0% |
| mujoco_dual_arm | 40,628 / 43,044 | 31,027 | 41,851 | −23.6% ~ −27.9% |
| mujoco_mobile_arm | 29,659 / 29,656 | 23,233 | 24,707 | −21.7% |
| mujoco_quadrotor | 11,714 / 12,634 | 9,107 | 9,693 | −22.3% ~ −27.9% |
| simplecore_idle | 8,116,883 / 8,254,230 | 5,314,908 | 5,948,840 | −34.5% ~ −35.6% |
| simplecore_line | 16,121 / 18,305 | 14,283 | 15,129 | −11.4% ~ −22.0% |

*相对两次基线运行 median 的区间。主理人通报的 8–21% 为 mean 口径；
median 口径劣化更大（median 对「多数轮被抢占」敏感），两者一并如实入档。

**best 与 median 差距（口径裁决数据，供严过关 D-04 定夺）**：

| 场景 | 空闲 best/median 比（run A / run B） | 负载 best/median 比 |
|---|---|---|
| mujoco_arm | 1.138 / 1.167 | 1.041 |
| mujoco_dual_arm | 1.020 / 1.020 | 1.349 |
| mujoco_mobile_arm | 1.073 / 1.055 | 1.063 |
| mujoco_quadrotor | 1.119 / 1.019 | 1.064 |
| simplecore_line | 1.114 / 1.058 | 1.059 |

观察：①负载下 best 也降（后台负载持续存在时连最快轮都被抢占），但降幅
小于 median——dual_arm 负载下 best 41,851 仍落在空闲基线 median 区间内，
而 median 31,027 已跌出 27%；②best 口径对瞬时抢占鲁棒但对持续性负载
不免疫。**建议 median 为主、best 为参考**（与主理人建议一致，待严过关联同
空闲条件条款一并裁决）。

**结论（D-04 执行条件，硬性）**：
1. 基线采集条件=机器空闲（无并行重负载任务）；**D-04 门禁执行必须在与
   基线同等空闲条件下跑**，执行前检查并在凭证记录后台负载状态；
2. 无法满足空闲条件时，超阈结果**先复跑再裁决**（QA-M1-LIB-001 v1.1
   超阈重跑条款正好衔接）；复跑仍超阈才进入研发解释+评审流程；
3. 本对照数据本身证明：不做负载控制，±20~35% 的「假劣化」会淹没 10%
   阈值——门禁执行条件比基线数字本身更重要。

### 3.4 R-01 整改版凭证（`…061047Z`，非空闲条件采集，不作正式基线）

R-01 整改落码后首次采集（`perf_baseline_20261230T061047Z.json`）时机器被
其他同事任务占用，凭证内 `env.background_load` 如实记录：

```
before: cpu_percent 47.8 (sampled 2026-12-30T06:10:47Z)
after : cpu_percent 45.9 (sampled 2026-12-30T06:11:07Z)
idle_condition_met: false
```

该凭证数字（median）：mujoco_arm 48,282 / dual_arm 39,521 / mobile_arm 26,366 /
quadrotor 9,287 / idle 5,100,739 / line 15,924 —— 与空闲基线同向、多数偏低
（quadrotor −19%），**符合 §3.3 负载敏感性预期**，作「负载条件下采集会被
`idle_condition_met=false` 显式标出」的执行证据保留，**不作 D-04 正式基线**。
正式基线仍为 `…040751Z` / `…040813Z` 两份全精度空闲采集凭证；待机器回落
空闲后另采一份带 `idle_condition_met=true` 的凭证补充入档（只增不覆盖）。

R-01 整改要点（代码层）：
- `background_load()`：psutil `cpu_percent(interval=1)` + `getloadavg()` +
  UTC 时间戳 + `<10%` 空闲判据提示；
- 凭证 `env.background_load.{before,after,idle_condition_met}`；
- `serialization: "full_float64_str"` 显式标记（verify 脚本 legacy 判定
  改用显式标记，替代原启发式）；
- `collect_idle.py`（331b9cd）：空闲**门控**采集——连续 3 次采样 CPU<10% 才
  触发 `bench_physics.py`，超时以退出码 3 结束且**不产出任何凭证**。

### 3.5 R-01 附录：空闲门控两轮未达标实录（主理人 2026-12-30 裁决为「条件项」）

门控脚本已按 `--threshold 10 --consecutive 3` 跑了两轮，均未等到空闲窗口：

| 轮次 | 等待窗口 | 结束状态 | 采样到的 CPU 区间 |
|---|---|---|---|
| 1 | 600s | 退出码 3（超时未采集） | 24.6%–44.2%，末次 36.7%，`hits` 从未达到 1/3（本脚本 stdout 存档） |
| 2 | 3600s | 任务已结束，未采集 | 结束态输出未入档；`results/` 无新增 `idle_condition_met=true` 文件即证据——**具体 CPU 区间无法回溯，不编** |

> 两轮均未在 `--timeout` 内等到达标窗口，门控因此**没有产出任何新凭证**
> （这正是设计意图：宁超时退出码 3，不产假绿）。第 2 轮细节缺失如实写明。

占用来源（第 2 轮门控等待期间 06:45Z 前后我自己跑的 `psutil` 进程级采样，
终端输出，未单独存盘）：`WorkBuddy-app.exe` 多实例（119% / 58% / 25% / 18%
逻辑核）+ `MsMpEng.exe`（Windows Defender 实时扫描 97%）+ 并发同事任务的
`python.exe`（105% / 34%）；整机总占用两次采样 37.0% / 50.7%（16 逻辑核）。
**结论：在当前多人并发窗口下，`<10%` 空闲判据白天基本无法达到**
（该结论基于两次采样 + 两轮门控超时，样本少，不外推为「任何时候都不行」）。

处置（非造假，主理人已批）：
- 正式基线数字仍为 `…040751Z` / `…040813Z`（v1.3 全精度）+ `…061047Z`
  （R-01 整改首采，`idle_condition_met=false` 作执行证据）；
- `idle_condition_met=true` 凭证挂**夜间无人并发窗口**补采（门控
  `--timeout 28800` 挂后台，达标即自动采集并追一张新凭证，只增不覆盖）；
- 对外话术（V1 发布说明口径）：「基准采集含空闲门控，多人并发开发机上
  空闲凭证延后补采」——这是可信声明，不是减分项；
- D-04 首次判劣化仍以 §5 同等空闲条件条款为准：比较双方都必须带
  `idle_condition_met=true`，或双方都在同一量级负载下采（见 §3.3）。

> 宁可不采，不许标绿：本附录存在的意义就是让「没采到」这件事本身可审计。
> 若某天凭证目录出现 `idle_condition_met=true` 的新文件，本节追加其文件名。

## 4. 可复跑命令

```bash
# 依赖（一次性）
python -m pip install psutil

# 完整基线（默认 repeats=5 × 10 仿真秒 × 6 场景，约 1 分钟）
python spike/perf-baseline/bench_physics.py

# 指定场景/参数
python spike/perf-baseline/bench_physics.py --scenarios mujoco_arm,simplecore_line --repeats 5

# 凭证独立重算核对（mean/best/median 从 trials 逐位重算 + 扰动负向自校准）
python spike/perf-baseline/verify_credentials.py
```

产物：`spike/perf-baseline/results/perf_baseline_<UTC时间戳>.json`
（机器可读凭证，含环境指纹/参数/判据版本/逐轮墙钟/best+median/µs/RTF/内存）。
**重跑只新增文件，不覆盖历史凭证。**

## 5. D-04 门禁口径（QA-M1-LIB-001 **v1.4** 定稿，严过关采纳）

- 基线 = 本场景集纯物理循环口径（M0 的 63×/84× 是含录制 IO 的旧口径，
  仅历史参考，两口径禁止直接 diff）；
- 劣化判定：本批 median 相对基线 median ≤10%；**超阈自动重跑一次再裁决**
  （重跑仍超阈才判劣化 → 研发解释+评审）；
- **口径⑧（v1.4）**：基线参照值取两轮正式基线 median 的**较低值**（保守），
  评审记录须并列两轮原始数字；两轮互差实测 —— mujoco_arm 8.49%、
  dual_arm 7.33%、mobile_arm 6.12%、quadrotor 10.06%、simplecore_line 7.44%、
  simplecore_idle 22.65%（基线自身两轮即近阈值，故取低值 + 超阈重跑）；
- **口径⑨（v1.4）**：simplecore_idle 计时窗 ~0.3ms 由 OS 调度粒度主导，
  **不设百分比阈值**，只监控量级（median > 100 万 steps/s）；
- **路径分列（QA 已确认分列，v1.8 正式落笔）**：D-04 参照值必须按调用路径
  分列——**纯 step 路径**与**带每帧 snapshot 的 live 路径**各立阈值，禁止
  混用同一参照判劣化。依据（同场景实测，见 `attribute_rtf.py` C 段）：
  track 纯步进 126,397 steps/s vs 每帧 snapshot 10,837 steps/s，**差 12 倍
  （−91.7%）**。混用的后果是双向失效：snapshot 路径的正常波动会被误判成
  「物理性能劣化 90%」，而物理侧真实劣化 5% 会被 snapshot 噪声完全吃掉。
  另注 `engine_tick_ms` 是**单个物理步**的积分成本（后端每 mj_step /
  world.step 写一次 `sess.tick_ms`），与 `frame_interval_ms`（客户端实测帧
  到达间隔）不同层，两者**不做互相校验**。
- 环境指纹：CPU 型号 + python/mujoco/numpy 精确版本 + **后台负载状态**
  （`env.background_load`，R-01 整改）——门禁执行须在同等空闲条件
  （cpu_percent <10%）下跑；缺负载记录则该批 D-04 记「待验证（执行条件
  证据缺失）」不判通过；
- 上游模型变更自动触发 D-03 基线评审，禁止静默变绿；
- 注：WBS c1 的「CI 劣化 >20% 红」为 CI 告警线，D-04 的 10% 为验收评审线，
  两线并存不冲突（10% 触发评审、20% 直接红）。

## 6. 诚实边界

- 本报告不含渲染帧率（引用钱端方结论，未重测）；不含 GUI/视口开销；
- 快照序列化开销与传感器读延迟基线依赖艾皮安 a3 快照落地（WBS c1 口径），
  交付后补测——当前如实标**未测**；
- 四旋翼/单臂 ctrl 口径见 §2.1 表——不同负载口径的数字不可横向比较；
- 跨机不承诺一致（NFR-03）；低配机未测不外推；本机数据仅在 §1 环境指纹下有效。