# M0 Spike 测试报告

> **v2.2 范围批注（2026-12-29 晚追加，不改写任何历史数据）**：PRD v2.2（老板 22:31 拍板）Blockly 整体 REMOVED。本报告 §2.4 SPK-BLK 7/7 通过为 **M0 期间按当时有效判据的真实执行结果**，历史事实保留；BLK 组判据自 v2.2 起废止（spike-criteria v1.1），**不构成后续里程碑验收依据**。§5 遗留边界中「Blockly demo 切生成 Python」一项随移除**关闭（不再整改）**；「spike④ 远端 SHA 核对」降级为可选历史归档项。现行有效判据 ENV/TRK/GRS 三组 20 条。

- **文档编号**：QA-SPIKE-RPT-001
- **版本**：v1.0（M0 spike 全量验证完成版；2026-12-29 晚追加 v2.2 范围批注，正文数据未改动）
- **编制**：测试与交付部 · 严过关
- **日期**：2026-12-29
- **判据依据**：tests/docs/spike-criteria.md（QA-SPIKE-001 v1.0，27 条用例，阈值为建议值可调）
- **纪律声明**：本报告全部数据来自 QA 真实执行（独立重跑研发代码 + QA 自建交叉验证脚本），无任何估算/编造数据。发版放行建议**待老板拍板**。

---

## 1. 范围与被测版本

| spike | 被测提交 | 分支/来源 | 验证方式 |
|---|---|---|---|
| ① 环境验证 | bc749d2（首版）→ **efa2df4**（修复版） | origin/dev/gao-jianyuan | QA 重跑 env_check.py 两轮 + QA 独立交叉验证脚本（VC++/AVX/GL/物理/跨进程确定性） |
| ② SimpleCore 循迹 | 00a73cc+ce8fb30（含于 efa2df4） | origin/dev/gao-jianyuan | QA 独立重跑（seed42 无噪声 ×2 跨进程 + seed7 噪声 σ=0.05）+ QA 独立几何断言脚本 |
| ③ MuJoCo 抓方块 | cb4a5c0（含于 efa2df4） | origin/dev/gao-jianyuan | QA 独立重跑研发 demo + QA 自建逐步监测判定（10 种子）+ 同种子复现 + noslip 反证实验 |
| ④ Blockly 嵌入 | **d3a6b2a（本地提交）** | dev/qian-duanfang 本地（远端推送受阻，主理人已知悉） | playwright-core 1.66.1 + 本机 Edge 无头 --disable-gpu 真实驱动，QA 独立断言脚本 |

**验证环境**（实测采集）：Windows 11 x64 build 26300 / AMD Ryzen 7 8745HS（16 逻辑核，核显 Radeon 780M，AVX/AVX2 True）/ Python 3.13.14 / mujoco 4.2.0 / numpy 2.6.0 / glfw 2.11.1 / PyOpenGL 4.0.0 / Node v22.23.4。研发分支代码只读检出验证，未改动任何研发分支。

**验证来源注明**：spike④ 基于钱端方本地提交 d3a6b2a（内容完整），其远端推送受阻不影响本地验证有效性；待推送恢复后建议核对远端 SHA 与 d3a6b2a 一致。

## 2. 用例统计与真实执行结果

**总计 27 条：执行 27，通过 27，失败 0，待验证 0。通过率 100%（27/27）。**
（首轮 ENV 组曾 3 条不通过，登记 4 缺陷，研发 efa2df4 修复后 QA 复验全部闭环——过程见 §3。）

### 2.1 SPK-ENV 环境验证（8/8 通过）

| 用例 | 结果 | 真实执行数据 |
|---|---|---|
| ENV-01 脚本可运行 | 通过 | 修复版重跑退出码 0，6 项全 OK 无未捕获异常 |
| ENV-02 AVX 检测 | 通过 | PF39/40=True；常量 39/40 对照微软官方文档核实（learn.microsoft.com/processthreadsapi/nf-processthreadsapi-isprocessorfeaturepresent）；CPU Zen4 + mujoco 运行时证据三重成立 |
| ENV-03 VC++ 检测 | 通过（修复后） | check_vcpp 注册表+DLL 双路径，v14.50.35719.00 与 QA 首轮独立取证一致 |
| ENV-04 GL 探测 | 通过（修复后） | GL 4.6.0 Compatibility Profile / AMD Radeon 780M / ATI；后端口径更正为 GLFW（底层 WGL），附 MRO 证据 |
| ENV-05 mujoco 冒烟 | 通过 | 1000 步无 NaN；QA 加测自由落体解析解对标：t=0.3s 位置误差 1.47mm（≤5mm）、速度误差 3.1e-15 |
| ENV-06 核显帧率 | 通过（修复后） | QA 重跑实测 320×240、10.0s、12734 帧、**均值 1273.4 FPS**（研发提交版 1291.1，负载波动属正常）；只记基线不设阈值 |
| ENV-07 结果落盘 | 通过 | 两轮重跑报告与研发提交版逐项一致，含机器指纹/时间戳 |
| ENV-08 确定性首测 | 通过 | 同进程 5000 步哈希一致复核成立；QA 加测跨进程 2 次亦逐位一致 |

### 2.2 SPK-TRK 循迹（6/6 通过）

| 用例 | 结果 | 真实执行数据（QA 独立断言，不信任 demo 自报） |
|---|---|---|
| TRK-01 完整圈 | 通过 | QA 独立弧长参数化重算：净进度 7.1416m=整圈（ratio 1.000）、累计航向 354.6°≥350°、回起点 3.4mm≤5cm；seed42 完赛 16.49s；seed7+噪声 σ=0.05 亦完赛 17.45s |
| TRK-02 不出界 | 通过 | QA 独立几何重算最大中心偏差 6.77mm < 半线宽 12.5mm（车体出界帧=0）；噪声工况 9.92mm 亦全程在线内 |
| TRK-03 同种子一致 | 通过 | 跨进程 2 次轨迹 CSV **逐字节一致**（cmp + SHA-256 双验证，73d617c9…）；噪声工况同种子亦逐位一致 |
| TRK-04 数值健康 | 通过 | 全列 finite；最大速度 0.448 m/s < 0.8 上限；无瞬移 |
| TRK-05 传感器防作弊 | 通过 | QA 独立算 5 探头世界坐标 + 独立解析距离交叉核对 **2000 样本 0 不一致**；确认传感器真读赛道几何。时序口径（g[i] 对应 pose[i-1]，先读后 step）经 2000 样本实测确认，属记录口径非作弊 |
| TRK-06 入口与文档 | 通过 | README 命令逐条可执行；trajectory.csv + demo_run.log 齐全；requirements 锁版本 |

### 2.3 SPK-GRS 抓取（6/6 通过）

| 用例 | 结果 | 真实执行数据（QA 自建逐步监测判定，不用研发判定函数） |
|---|---|---|
| GRS-01 成功率 | 通过 | 10 种子（0–9，±3mm/±5° 扰动）QA 独立判定 **10/10 成功**（门槛 ≥9/10）；提升净增 0.236m > 0.1m |
| GRS-02 保持 5s | 通过 | QA 每 0.1s 采样（比研发 0.5s 严）：高度极差 ≤0.0001mm、XY 漂移 ≤0.0053mm，远小于 5mm/5° 阈；全程不落 |
| GRS-03 无穿透爆炸 | 通过 | 逐步监测：最大穿透 0.715mm ≤2mm；无 NaN/Inf；max\|qvel\|=3.38 < 10 阈 |
| GRS-04 同种子复现 | 通过 | seed=3 独立重跑全轨迹（qpos+qvel 逐步）SHA-256 逐位一致 |
| GRS-05 判定诚实性 | 通过 | ① 判定代码审查无放宽凑数；② noslip_iterations=20 从 model.opt 读出证实生效；③ **反证实验**：仅关掉 noslip 重跑 seed0，蠕滑 2.65mm 复现，与研发调参记录 2.43mm 同量级——「首版 0/10、默认参数蠕滑」记录真实可信 |
| GRS-06 入口与文档 | 通过 | MJCF 内联、版本/dt/求解参数齐全；调参记录含失败过程（诚实） |

### 2.4 SPK-BLK Blockly（7/7 通过）

| 用例 | 结果 | 真实执行数据 |
|---|---|---|
| BLK-01 页面可打开 | 通过 | HTTP 200 + 工作区可见 + 0 JS 错误；file:// 直开亦 0 错误（双路径） |
| BLK-02 ≥4 自定义块 | 通过 | 4 块注册；参数钳制实测 ±200 / 0..60000 全生效 |
| BLK-03 生成代码正确 | 通过 | QA 独立构造 3 组程序（顺序/负值参数/repeat 循环）生成代码逐一断言；改字段代码视图实时刷新 |
| BLK-04 小车按指令运动 | 通过 | 直行 150mm/s×0.8s 实测位移 120.0mm（期望 120）；原地转实测 179.91°（期望 180°，误差 0.09°≤5°） |
| BLK-05 生成代码即事实 | 通过 | QA 独立解析生成 Python 推演终态 (240,60,0) vs 实际执行 (240.0,60,0) 一致。**边界记录**：demo 用 JS 解释同源指令流（README 已声明，非隐瞒）；正式产品须按架构 §2.1 切 Python 执行 |
| BLK-06 异常边界 | 通过 | 空程序提示/运行防重入/停止/停止后重跑终态一致；孤立块只执行最上链为声明约定 |
| BLK-07 文档依赖 | 通过 | Blockly 13.5.1 页面实测与声明一致；vendor 4 文件离线零外网依赖；Apache-2.0 声明齐全 |

## 3. 缺陷清单（P0–P4，全部闭环）

| 缺陷 | 级别 | 标题 | 发现→修复→复验 |
|---|---|---|---|
| BUG-001 | P2 | env_check.py 缺 VC++ 运行库检测项 | bc749d2 发现 → efa2df4 修复 → 2026-12-29 复验 **Verified** |
| BUG-002 | P3 | GL 报告缺版本/渲染器字符串 | 同上 → **Verified**（三字段与 QA 取证一致） |
| BUG-003 | P2 | 「WGL 可用」表述与实际 GLFW 后端不符 + 渲染依赖清单缺口 | 同上 → **Verified**（口径更正 + requirements 补 glfw/PyOpenGL + 轻量口径分档） |
| BUG-004 | P2 | 缺核显渲染帧率实测 | 同上 → **Verified**（QA 重跑 1273.4 FPS，条件齐全） |

**P0=0，P1=0，P2=3（已闭环），P3=1（已闭环），P4=0。当前未闭环缺陷 0。**
详单（复现步骤/环境/期望 vs 实际）：tests/tracking/BUG-TRACKING.csv。

**QA 过程如实记录**（不构成产品缺陷）：① BLK 首轮 2 项误报 FAIL 系 QA 脚本未等代码视图异步刷新，修正时序后复测全过；② TRK-05 首轮 11 处不一致系 QA 未考虑「先读传感器后 step」的记录时序，用 2000 样本验证口径后 0 不一致；③ 一次共享工作区分支竞态导致提交误落研发本地分支，已 cherry-pick 归位、远端零影响（详见首轮回报）。

## 4. 关键工程发现（供 M0 拍板与 M1 排期参考）

1. **MuJoCo 抓取默认参数不保证静态保持**（研发发现 + QA 反证证实）：默认软约束下 5s 蠕滑 ≈2.6mm；须显式配置 noslip_iterations/摩擦锥/伺服增益。此经验须固化进 M1 MuJoCoCore 默认场景配置与资产体检项。
2. **Windows 渲染路径实际走 GLFW**：mujoco 4.2.0 无独立 wgl 模块，渲染依赖 glfw+PyOpenGL 两个额外包；轻量安装口径分档：纯物理=mujoco-core+numpy，渲染另加两包（已写入 requirements 注释）。
3. **确定性口径实测成立**：MuJoCo 与 SimpleCore 同机同种子（含跨进程、含噪声种子）均逐位一致，支撑「同机可复现」承诺；跨机一致性未测不承诺（诚实边界）。
4. **性能余量充足**：SimpleCore 循迹实时倍率 ≈63×（纯 Python）；MuJoCo 抓取 ≈84×；核显离屏渲染 320×240 ≈1273 FPS。NFR「无独显可跑」在本机成立。
5. **SimpleCore 能力声明显式**（contact_dynamics=False 等），抓取任务路由 MuJoCoCore 的架构前提有代码落点。

## 5. 门禁结论

| 门禁项（spike 阶段口径） | 要求 | 实测 | 判定 |
|---|---|---|---|
| 计划用例执行率 | 100% | 27/27 | ✅ |
| 总通过率 | ≥80%（部门基线）| **100%** | ✅ |
| P0 缺陷 | 0 | 0 | ✅ |
| P1 缺陷 | 0（spike 收紧口径） | 0 | ✅ |
| 未闭环缺陷 | 0 | 0（4 项全 Verified） | ✅ |
| 四 demo「跑通或如实报障碍」 | PRD M0 出口 | 四件全部跑通，障碍如实记录并闭环 | ✅ |

**测试部结论：M0 spike 四件套全部通过验收判据，测试侧建议放行 M0 进入拍板环节。发版/里程碑放行最终待老板拍板。**

**遗留边界（不阻塞 M0，须在 M1 验收前闭环；v2.2 批注更新处置）**：
- ~~Blockly demo JS 解释执行 → 正式产品切「生成 Python 交平台 API 执行」~~ **【v2.2 关闭：Blockly 整体 REMOVED，本项不再整改】**；
- 抓取成功率仅覆盖 ±3mm/±5° 扰动域与静态保持；动态搬运/码垛/形状质量扫描属 M1 扩展；
- 循迹丢线策略为保持直行（M0 简单策略），大偏差工况未验；
- 跨机一致性、WebView2 桌面壳内嵌未验（demo 用浏览器等价验证）；
- spike④ 远端推送恢复后核对 SHA 一致性（v2.2 批注：降级为可选历史归档项，不再阻塞任何验收）。

## 6. 证据索引（均在 dev/yan-guoguan 分支）

| 证据 | 路径 |
|---|---|
| 验收判据 | tests/docs/spike-criteria.md |
| 执行追踪（27 条逐条状态） | tests/tracking/SPIKE-EXECUTION-TRACKING.csv |
| 缺陷追踪（4 项闭环） | tests/tracking/BUG-TRACKING.csv |
| ENV 重跑报告×2 + QA 交叉验证 | tests/spike/env_run/（rerun-report-1.md / rerun-report-2-fixed.md / independent-check.json / env_independent_check.py 在 tests/spike/） |
| TRK 轨迹×3 + 跨进程日志 + QA 断言 | tests/spike/trk_run/（qa_trk_verify.py / qa_trk_results.json / trajectory-*.csv / rerun-*.log） |
| GRS QA 独立判定 + 反证实验 | tests/spike/grs_run/（qa_grs_verify.py / qa_grs_results.json / rerun-grasp-report.md） |
| BLK 自动化断言 + 截图 | tests/spike/blk_run/（qa_blk_verify.js / qa_blk_results.json / qa_final_state.png） |

—— 严过关（测试与交付部）