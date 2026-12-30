# CPU 物理侧性能基线报告（PERF-BASE-001 v1.2）

- 执行：研发与架构部 · 苏算子（算法优化）
- 日期：2026-12-30（UTC 凭证时间戳 20261230T0346xx–0352xx）
- 任务：M1 #31 交付① / WBS c1 前置 —— 「性能不劣化」门禁（QA-M1-LIB-001 **v1.1** D-04）基线
- 状态：数据已实测入档（repeats=5 定稿口径）；作为 D-04 门禁基线**待严过关复核签收**
- v1.1 变更：按严过关签收整改项以 **repeats=5** 重采正式基线；新增 median 双口径
  （best+median，D-04 v1.1 定稿）；凭证 params 带判据版本号 `QA-M1-LIB-001 v1.1`。
  repeats=3 旧凭证保留作方法学论证证据（口径演进见 §2.3），不作签收基线。
- v1.2 变更：新增 §3.3 负载敏感性（主理人独立复跑对照凭证入档）+ D-04 执行
  条件（同等空闲条件/超阈先复跑）+ best vs median 口径裁决数据。
- 凭证：`results/perf_baseline_*.json`（7 份，UTC 时间戳命名，**只增不覆盖**——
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

### 3.1 正式基线（repeats=5 × 10s 窗，两次独立完整运行）

run A = `perf_baseline_20261230T035150Z.json`，run B = `perf_baseline_20261230T035208Z.json`。

| 场景 | steps/s median（A / B） | steps/s best（A / B） | RTF median（A / B） | 峰值工作集 MB | 稳态 RSS MB |
|---|---|---|---|---|---|
| mujoco_arm | 46,932 / 45,563 | 53,414 / 53,178 | 93.9× / 91.1× | 72.6 / 72.3 | 65.2–66.0 |
| mujoco_dual_arm | 40,628 / 43,044 | 41,422 / 43,910 | 81.3× / 86.1× | 456.6 / 457.3 | 165.2–165.4 |
| mujoco_mobile_arm | 29,659 / 29,656 | 31,830 / 31,275 | 59.3× / 59.3× | 73.2 / 73.0 | 65.9–66.4 |
| mujoco_quadrotor | 11,714 / 12,634 | 13,110 / 12,879 | 23.4× / 25.3× | 72.4 / 72.6 | 65.3–65.8 |
| simplecore_idle | 8,116,883 / 8,254,230 | 8,190,008 / 8,326,394 | 40,584× / 41,271× | 41.5 / 41.5 | 41.5 |
| simplecore_line | 16,121 / 18,305 | 17,966 / 19,369 | 80.6× / 91.5× | 44.0 / 43.9 | 43.9–44.0 |

repeats=3 探索凭证（`…034724Z`/`…034741Z`）与 2s 窗凭证（`…034634Z`/`…034653Z`）
一并入档作方法学证据，**不作签收基线**。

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

## 4. 可复跑命令

```bash
# 依赖（一次性）
python -m pip install psutil

# 完整基线（默认 repeats=5 × 10 仿真秒 × 6 场景，约 1 分钟）
python spike/perf-baseline/bench_physics.py

# 指定场景/参数
python spike/perf-baseline/bench_physics.py --scenarios mujoco_arm,simplecore_line --repeats 5
```

产物：`spike/perf-baseline/results/perf_baseline_<UTC时间戳>.json`
（机器可读凭证，含环境指纹/参数/判据版本/逐轮墙钟/best+median/µs/RTF/内存）。
**重跑只新增文件，不覆盖历史凭证。**

## 5. D-04 门禁口径（QA-M1-LIB-001 v1.1 已定稿，严过关采纳）

- 基线 = 本场景集纯物理循环口径（M0 的 63×/84× 是含录制 IO 的旧口径，
  仅历史参考，两口径禁止直接 diff）；
- 劣化判定：本批 median 相对基线 median ≤10%；**超阈自动重跑一次再裁决**
  （重跑仍超阈才判劣化 → 研发解释+评审）；
- 环境指纹：CPU 型号 + python/mujoco/numpy 精确版本（JSON env 已带）；
- 上游模型变更自动触发 D-03 基线评审，禁止静默变绿。
- 注：WBS c1 的「CI 劣化 >20% 红」为 CI 告警线，D-04 的 10% 为验收评审线，
  两线并存不冲突（10% 触发评审、20% 直接红）。

## 6. 诚实边界

- 本报告不含渲染帧率（引用钱端方结论，未重测）；不含 GUI/视口开销；
- 快照序列化开销与传感器读延迟基线依赖艾皮安 a3 快照落地（WBS c1 口径），
  交付后补测——当前如实标**未测**；
- 四旋翼/单臂 ctrl 口径见 §2.1 表——不同负载口径的数字不可横向比较；
- 跨机不承诺一致（NFR-03）；低配机未测不外推；本机数据仅在 §1 环境指纹下有效。