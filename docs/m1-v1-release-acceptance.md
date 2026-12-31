# V1 发布验收报告（初版）—— 外部客户视角

- 报告编号：QA-V1-ACCEPT-001 **（终态 v3 —— §13 QS3 关闭复验通过，V1 可发布待拍板 tag）**
- 测试人：严过关（测试与交付部）
- 被测载体：初版 main **c9f4ad6**；终版补录段 main **033dbc5**（含 quad 13adaa2←ada3985、文档面 c2a9c4d、钱端方 7c0f312、yan-api 453d7d0；worktree `qa-v1-verify` 纯 commit 态）
- 执行日期：2026-12-30（UTC）
- 依据：QA-M1-LIB-001 v1.7 纪律 + 契约 docs/realtime-alpha-contract.md v0.1.1-alpha + docs/quickstart.md（dev/xu-qingchu 861d983 快照）字面命令
- 口径：外部客户身份，只照 README / quickstart 字面命令走，跑不通即缺陷

## 1. 范围

| 块 | 内容 | 结论 |
|---|---|---|
| ① | live 服务端口占用修复复验 | **通过** |
| ② | so101 抓放 / track 循迹两条 preset 客户工作流 | **通过（附已知限制）** |
| ③ | 发布门禁初版结论 | ~~整改后可发布（当前不放行，两条文档门禁）~~ → **终态：V1 可发布（待老板拍板 tag），见 §13** |
| PENDING | quad 相关（#37 T3 补跑、V1 quad 工作流、C-05 归属） | ~~待 quad 合 main 当天转正式~~ → **已全部转正，见终版补录 §8–§11** |

## 2. 用例统计（全部真实执行，无预设 PASS）

| 集合 | 用例数 | 通过 | 失败 | 说明 |
|---|---|---|---|---|
| QA-M1-LIVE-001（live 客户视角全量） | 39 | **39** | 0 | main@c9f4ad6，8688 真端口真 WS |
| 端口占用复验 | 2 | 2 | 0 | 重复起同端口 EXIT=3 友好提示；host=0.0.0.0 真拒绝 rc=2 |
| quickstart 逐字复现（arm/car/drone 三块） | 3 | 3 | 0 | 按文档字面提取执行（`re.findall(r'```python\n(.*?)```')`） |
| serve --with-live 一键双端 | 4 | 4 | 0 | 横幅 ✔so101→8675 / ✔track→8676；GLB 缺失三层自解释提示；/api/shutdown 后无孤儿进程 |
| track preset 独立复检（8696） | 3 | 3 | 0 | /health engine=simplecore；scene→state 顺序；step{n:60} ack seq=60 sim_time=0.3 |

### 2.1 live 全量 39/39 的两处测试体自纠（非产品缺陷，如实记录）

首跑 37/39，两条 FAIL 均归因**我的脚本**，修正后重跑 39/39（提交 855fb0b）：

1. **2.1 帧流超时**：上一轮 5.x 用例把服务留在 paused 残留态（载体状态泄漏）。整改：脚本开头 0.9 基线复位 resume。实测 resume 后 60 帧仅 0.98s。
2. **8.x ack 判定假 FAIL**：脚本只匹配字面量 `'ack'`，漏判 spike/snap-adapter/src/protocol.mjs 的 `onAck` 回调设计面（类内 `else → this.onAck?.(msg)` 分支实证 + 文档注释 + spike/demo/live/test_live.mjs 集成用例 A2 三重确认）。整改：判定面收 `onAck`。

> 教训入册：**客户视角脚本自身必须幂等（前序用例改全局态须复位）**；静态判定面要读实现分支而非仅 grep 字面量。

### 2.2 7.2 host 红线「正因通过」补记

此前在 lulu-wt-yan 跑 7.2 走的是 ModuleNotFoundError 错因（假 PASS）。本批在 main worktree 重跑，以真拒绝路径通过：
`ValueError: host 只允许回环 ['127.0.0.1','::1','localhost']（安全红线：本机 WS 无鉴权，不得绑到局域网/公网），收到 '0.0.0.0'`。
验证打到最终载体纪律再次生效。

## 3. 客户工作流逐字复现表

### 3.1 so101 抓放预备路径（quickstart 块1）

| 文档预期 | 实测输出 | 一致性 |
|---|---|---|
| `home tcp: [0.207, 0.012, 0.41]` | 同左 | **逐字一致** |
| `safe_descend: {'safe': True, 'blocked': True, 'target_reached': False}` | 同左 | **逐字一致** |
| `cube z = 0.559 m（桌面 0.40）` | 同左 | **逐字一致** |

### 3.2 track 循迹路径（quickstart 块2）

| 文档预期 | 实测输出 | 一致性 |
|---|---|---|
| `engine: simplecore | t = 12 s` | 同左 | **逐字一致** |
| `car pos=(-0.68, 0.50) 距中心线 0.001 m` | 同左 | **逐字一致** |

### 3.3 drone 占位块（quickstart 块3）

- 实测：`AttributeError: 'Scene' object has no attribute 'add_quad'`（main@c9f4ad6）
- 与文档「V1 后落地」占位标注一致，**不计缺陷**；艾皮安 quad 已在 dev/ai-pian 8adc534+ada3985（12 单测 + 全量 tests_lulusim 143 passed），待高总隔离复跑合 main 后我按承诺补跑第 3 块 + quad 工作流，PENDING 转正式。

## 4. 缺陷清单（P0-P4）

| 编号 | 级别 | 描述 | 复现 | 状态 |
|---|---|---|---|---|
| DEF-V1-DOC-01 | **P1** | **quickstart.md 未合 main**。外部客户 clone main 后按常规找不到上手文档；许清楚验收内容仅在 dev/xu-qingchu@861d983。发布物料不完整 | `git show main:docs/quickstart.md` → fatal；文件仅在 dev 分支 | 开（合入即关） |
| DEF-V1-DOC-02 | **P2** | main README 状态行过时：「M0 spike 完成，M1 待启动，尚无生产代码」与 V1 实际交付物（lulusim 包 + live + serve）直接矛盾，误导客户 | main@c9f4ad6 README.md 头部 | 开 |
| DEF-V1-GLB-01 | P3 | 首跑 `node spike/demo/serve.mjs --with-live` GLB 17/17 缺失（未预置转换产物）。缓解充分：三层自解释提示（缺哪些/转换命令/DEMO_GLB_DIR 替代）+ shutdown 干净无孤儿 | serve 起横幅即报 | 开→转已知限制（见 §5） |
| DEF-V1-PAUSED-01 | P4 | 服务 paused=true 全局态对多标签页客户有理解成本（一页 pause 全页停），文档未提示 | live.html 双开标签 | 转已知限制 |

无 P0。安全红线两项（恶意 Origin 403、host 回环强制）本批实证均真因拦截。

## 5. 已知限制清单（喂许清楚 RELEASE-NOTES）

1. **GLB 资产首跑缺失**：需手动跑一次 asset-convert（serve 横幅给出命令与 DEMO_GLB_DIR 逃生门）；建议发布包预置转换产物或首启自动转换。
2. **track 页面无 3D 几何**：preset track 在演示页是占位 + 灰度面板，为 V1 设计行为（simplecore 无网格资产），非缺陷。
3. **paused 是全局态**：多标签共享，任一页 pause 全停。
4. **演示页暂无控制按钮**：协议面 send/ack 已通（8.x 实证），UI 控制面属 V1 后增强。
5. **drone/quad quickstart 块为占位**：`add_quad` 随 quad 合 main 生效，此前按文档标注执行会得 AttributeError。
6. **live p50/p95 原始 ticks 未落盘**：苏算子预警成立，独立重算受限——是否 `--keep-samples` 待我与其对齐后定（本报告数字凭证按现有聚合口径引用并标「不可重算」）。

## 6. 门禁初版结论

**当前状态：不放行。** 阻断项为两条文档门禁（DEF-V1-DOC-01 P1 / DOC-02 P2）——功能与协议面全绿（39/39 + 逐字复现 + 红线真拦截），但「外部客户视角」文档面名不副实，正是本岗位要拦的。

**整改路径明确且小**：
1. quickstart.md 合入 main（许清楚，分钟级）；
2. README 状态行更新为 V1 实况（含 quad 占位说明）；
3. 两条关闭后，除 quad PENDING 三条外即达「V1（so101+track）可发布」标准。

**PENDING 条目（quad 相关，不阻塞 so101/track 范围）**：#37 T3 真车全流程 + C-07 T3 转正式（艾皮安 8adc534 落地当天我补跑，循环收+防永真写法已备好）；V1 报告 quad 工作流条；C-05 归属（待高见远裁决）。

**放行建议列「待老板拍板」**：文档两条整改合入 + 我复验后即可发布，quad 按 PENDING 口径随后续小版本转正。

## 7. 证据索引

本目录 `tests/m1/evidence_qa/V1/`：
- `live_acceptance.json` + `live_acceptance_final2.log`（39/39 终版）、`live_acceptance_rerun.log`（37/39 首跑含两处假 FAIL 原始记录，留档不删）
- `port_test.log`（EXIT=3）、`hostile.log`（Origin 403）、`live8688.log`、`track8696.log`
- `qs_block_0/1/2.py`（逐字提取的文档代码）+ `qs_blocks_rerun.log`（复现输出）
- `quickstart_snapshot.md`（861d983 快照，因未合 main 而留档）
- `serve_run.log`（一键双 preset + GLB 提示 + 无孤儿）

关联：C-02 v3 独立重跑复核 `evidence_qa/C-group-v3-rerun/`（审计 9/9，补证成立，C-02 lulusim 路径转通过；ON/OFF 双 0 判别力弱声明维持，主口径仍 showcase 1.03/7.75mm）。

---

# 终版补录（v2，main@033dbc5）

## 8. DOC-01 / DOC-02 复验（初版两条文档门禁关闭确认）

| 缺陷 | 复验结果 |
|---|---|
| DEF-V1-DOC-01（P1 quickstart 未合 main） | **关闭**。c2a9c4d（dev/xu-qingchu 8f65062 定稿链）已合 main；clone main 照 quickstart 字面走通，块1/块2 输出与文档**逐字一致**（arm: home tcp [0.207, 0.012, 0.41] / safe_descend / cube z=0.559；car: engine simplecore \| t=12s \| 距中心线 0.001 m） |
| DEF-V1-DOC-02（P2 README 状态过时） | **关闭**。main README 头行已改「当前版本：v0.1.0（M1 库形态，alpha）」面向拿到就要用的用户 |

## 9. 新缺陷：DEF-V1-QS3（P2，quickstart 块3 与已落地 API 不符）

quad 合入 main 后按字面跑 quickstart 块3，报错性质从占位期 AttributeError 变为：
`TypeError: Scene.add_quad() got an unexpected keyword argument 'target'`

实证（main@033dbc5）：
- 实际签名 `Scene.add_quad(name='drone', *, pos=(0,0,0), option_policy='parent')` —— **无 target 参数**；航点由 `QuadController.step(target)` 承担（examples/quad_hover.py 同源用法）。
- 修正版调用（去掉 target）平台路径**完全通**：悬停前馈 1s 无异常。
- 块内注释「【待 #37 落地后可运行——现在跑会 AttributeError】」已过期（#37 已落地）；尾行「helper 用法待实测回填」尚未回填。

定性：**文档缺陷非产品缺陷**（产品面 add_quad+QuadController 路径经我 15/15 独立验证全绿）。整改归许清楚：块3 删 target、更新注释与预期输出、回填 QuadController 用法。修复前该条对客户是「照文档跑必报错」，计入门禁观察项（见 §11）。

## 10. quad 三条验收口全过（PENDING 转正式依据）

载体 main@033dbc5（=合并后 ada3985 代码态，验证打到最终载体优先于隔离检出）：

**① demo 路径** `python examples/quad_hover.py`（客户标准「飞起来」入口）ALL PASS：
悬停最大偏差 **2.42cm**（AC-H1 ±5cm）／航点误差 **0.50/0.42/0.50cm**（<2cm）／solver_warning **0**（循环收排空式）／RTF≈22x。
`--live` 等价路径（8697；8677 被遗留进程占用属环境非缺陷）：/health ok、scene→state、seq 0→13507 sim_time 27.0s **真推帧**。日志 `evidence_qa/C-07-T3QUAD/quad_hover_live_8697.log`（全量飞行判定+live 横幅） + `demo_live_ws_check.log`（8698 首轮 WS 连证）。
> 补记（证据质量自纠）：本行最初引用的 8698 日志因 terminate 未 flush 为 0 字节，已用 8697 重跑取回全量原件（判定数字与首轮逐位一致），0 字节文件删除。教训：terminate 杀进程前必须确认 stdout 已落盘，否则「证据存在」是假象。

**② 库路径** `Sim(preset_scene("quad")).run(seconds=5)` 无异常；physics_dt=0.002；sanity_thresholds 七键可程序化读取，bounds 自动推导 [-6,6,-6,6,-1,3.6] explicit=False。

**③ 服务协议** `--preset quad`：/health presets 含 quad；首帧 scene→state；set_ctrl t1..t4 ack+回读；**clamp 99.0→ack 回显 6.0**（G6 可观测下限，按高见远 API-033 裁决①口径验）；恶意 Origin 403。

**C-07 T3 真车全流程**（`tests/m1/qa_m1_c07_t3quad.py` → `evidence_qa/C-07-T3QUAD/`，15/15）：
- Q2 全流程 0 误报对照（真在飞佐证：悬停 2.42cm+航点三值与 demo 逐位吻合）
- Q3 注入 zmax+5m 必触发：violations measured 8.600 / threshold 3.6 / excess 5.000 逐位、position_m[2]==measured
- Q4 防永真自检：disp_m=1e-4 收紧后 400 步报 398 条（活通道）
- Q5 阈值翻转：显式 bounds 放宽→0 告警／恢复 None→再报 4 条
- 结论：**C-07 T3 条 PENDING→通过**；tested_commit=033dbc5 落键。

**yan-api T3' 旁证复核**（49190f3）：四硬缺口整改属实——manifest/result_json 四键齐（commit_sha=tested_commit=ada3985 与 c9f4ad6 严格区分）、solver_warning_events.jsonl 1523 条全量原件（995KB，z_peak=22.637m、excess@peak=18.037m）、divergent_run() 可复跑函数固化、role 自标「旁证」。接受归档，主口径以我 §10 为准。

## 11. 门禁终版结论（覆盖初版 §6）

已关闭：DOC-01、DOC-02（§8）；C-05 按高见远 d44d57b 裁决**并入 C-07 注销**（台账注记，PENDING 撤销）；quad 三验收口 + C-07 T3 正式转通过（§10）。

**新挡一条（不挡功能，挡客户开箱体验）**：DEF-V1-QS3（P2，quickstart 块3 字面跑报错）——与初版 DOC-01 同性质：文档面与客户视角不符。许清楚单文件修复，分钟级。

**V1 可发布终版判定：整改 DEF-V1-QS3 后即放行（三 preset 功能面零缺陷）**。
- so101/track：全部门禁绿，无保留意见；
- quad：功能/协议/防永真/读回全绿，随 V1 发布无技术障碍；
- 已知限制 6 条中第 5（quad 占位）随 QS3 修复自动失效；第 6（ticks 不可重算）**立即解除**——苏算子 keep-samples 已默认开，我在 130613Z 独立重算 so101/track/quad 全部 p50/p95/p99，与凭证偏差均在显示位数舍入半格内（最大 1.0 格，无真差），「可由落盘样本独立重算」实证成立；
- 性能数字引用以 130613Z 为准（130429Z 的 quad error 条系苏算子包内过期 assets 所致，其已自纠并向艾皮安认错，如实记录不据此判上游缺口）；
- D-04 历史基线（040751Z/040813Z 缺 background_load）维持⑫「待验证」，挂夜采重采(a)不挂 #6，与 live 样本可重算性分线；
- track snapshot −91.7% 分列口径已确认（纯 step 126,397 与 live 带帧 10,837 steps/s 各立参照，禁止混用；engine_tick_ms 与 frame_interval_ms 属不同层不做互相校验）。

**放行建议列「待老板拍板」**：DEF-V1-QS3 修复合入 + 我复跑块3 逐字一致 = tag 条件全满足。**功能面签字通过；文档面待 QS3 一笔修复，修复后无需重审其余项。**

## 12. 终版证据索引

`tests/m1/evidence_qa/C-07-T3QUAD/`：result_json.json（15 checks，tested_commit=033dbc5）、manifest.json、solver_warning_events.jsonl（注入段）、quad_hover_live_8697.log（demo live 全量原件）、demo_live_ws_check.log（8698 首轮 WS 连证）。
`qs_main_0/1/2.py` 逐字提取（qa-v1-verify）+ 块3 TypeError 原文留档（修复后复验基线）。
初版 §1–§7 全部维持有效（c9f4ad6→033dbc5 间 live/quickstart 面仅增量 quad，无回归）。

---

# §13 QS3 关闭复验（终态，main@adccda0）

## 13.1 复验执行（2026-12-30，CTO 合入 2b24ae8/f68faa4 后）

载体：qa-v1-verify `git pull` → **adccda0**（含 QS3 修复链 + 我的验收分支已合入；tracked 零脏）。quickstart 代码块以同一正则逐字重提取（块数 3→4，新增惯用式片段），逐块执行：

| 块 | 文档预期输出 | 复跑实测 | 判定 |
|---|---|---|---|
| 块0 arm（抓放预备） | home tcp [0.207, 0.012, 0.41] / safe_descend / cube z=0.559 | **逐字一致** | 关闭防回归 ✓ |
| 块1 car（循迹） | engine: simplecore \| t = 12 s / car pos=(-0.68, 0.50) 距中心线 0.001 m | **逐字一致** | 关闭防回归 ✓ |
| 块2 drone（原 QS3 缺陷块） | engine: mujoco \| t = 18.0 s / pos = [1.2, 1.004, 1.0] / err(cm) = 0.42 | **逐字一致**（EXIT=0，无 TypeError；文档已声明收敛尾 1.003–1.004 区间，实得恰为文档值 1.004） | **DEF-V1-QS3 关闭** ✓ |
| 块3 高度口径惯用式 | 说明性片段（无独立预期输出） | 语法有效 | 不计判定 |

修复质量核查（非只跑通，还核了「诚实纪律」声明属实）：
- `add_quad("drone", pos=(0,0,0))` 不再带 target ✓；航点由 `QuadController.step(target)` 给，注释明确「add_quad 无 target 参数」✓；
- §3 头部标注「已合入 main（13adaa2），test_quad 12 例全绿，main 复跑逐字一致」+ 外部实测锚点（悬停 2.42cm / 航点 0.50/0.42/0.50cm / warn 0 / 2.011N）与我 §10 独立实测**逐位吻合** ✓；
- quad_hover.py 预期输出块与我 8697 实跑原件比对：飞行判定行逐字一致，仅墙钟耗时行不同（1.38s vs 1.29s，RTF 20x/21x——性能波动非判据） ✓；
- 「高度口径（外部实测第一坑）」把 pos=放置点非机体中心写进文档——正是我上轮 TypeError 案例暴露的认知坑，回填到位 ✓；
- §4 三选 serve（so101/track/quad，6d743e7）+ LIVE_PRESETS 端口冲突改法 + 尾注「每段预期输出必须真实运行采集，禁止手改数字」 ✓。

证据：`tests/m1/evidence_qa/V1/qs_close_rerun_adccda0.log`（三块全量输出）。

## 13.2 门禁终态

**V1 可发布（待老板拍板 tag）。**

初版→终版→终态的挡路项全部关闭：DEF-V1-DOC-01 ✓（c2a9c4d）、DOC-02 ✓、DEF-V1-QS3 ✓（2b24ae8/f68faa4，本批复验）、C-05 注销 ✓（d44d57b）、C-07 T3 真车 15/15 转正 ✓、C-02 补证转全通过 ✓、已知限制 #6 解除 ✓（样本重算独立实证）。

开放挂账（不挡 tag，随后续版本收口）：
1. RELEASE-NOTES §3 第 1 条「无人机库内 API 未落地」表述与 quad 已落地不符——属文档回填节奏，我 QS3 整改单已发许清楚，待随 tag note 更新复认；
2. D-04 历史基线（040751Z/040813Z）background_load 缺字段 → 夜采 (a) 重采后逐条翻转（挂苏算子，不挂 V1）；
3. GLB 首跑需手动转换一次、paused 全局态、track 无 3D 几何、页面暂无控制按钮——四条已知限制随 RELEASE-NOTES 对外披露即合规。

**签字行：三 preset（so101/track/quad）功能面零缺陷、客户文档面四条工作流逐字跑通、安全红线真因拦截、数字凭证可独立重算——测试部对 V1 tag 签字放行。—— 严过关 2026-12-30**


---

# §14 F-01 附录：wheel 客户面首跑正式判定（2026-12-31，tag lulusim-v0.1.0-beta）

判据：QA-M1-LIB-001 v1.7.1（de33b6f 五段完备）。载体：tag af83bbf 真 clone（443 ssh 通道）→ 官方 `scripts/build_wheel.py` 出 wheel（20,128,410B / 226 members / SHA256=6cf5cf8b…）→ 中立目录 venv 全依赖安装（客户姿势）→ quickstart 四块逐字跑。**7/7 → 通过。**

- A1 前置断言：`lulusim.__file__` 落 `qa-f01-neutral\v\Lib\site-packages`、`__version__=0.1.0b0`（遮蔽态该轮作废，实测无遮蔽）
- A2 wheel members 226 含 quad_platform.xml/tasks/quad.py（与钱端方 3e8bda4 态核对法同）
- B1/B2/B3 块0/1/2 wheel 面**逐字一致**：arm 三行 / car 两行 / drone `pos=[1.2, 1.004, 1.0] err=0.42cm`（恰为文档值）——**「装出来的包真能跑」成立，V1 报告 wheel 面最后一环闭环**
- B4 块3 说明性惯用式（缩进片段依赖上下文 sim/qc）dedent 后 compile() 有效，不计判定（同 §13 定性）
- C1 跑后双保险：本轮全部 traceback/路径前缀核毕，无源码树遮蔽信号（唯一 traceback 系执行器首轮误用宿主解释器，属我脚本错非载体问题，已修 venv 绝对路径重跑）

**执行中新增两条构建面发现（记 F-03/分发观察项）**：
1. **绕过 `scripts/build_wheel.py` 直接 `pip wheel .` 产出 9,683B 空壳**（无资产，assets 靠构建脚本拷入包内）——wheel 面测试必须走官方构建链；此坑与遮蔽坑同族（都是「测的载体不是客户拿到的载体」），钱端方 verify 姿势天然走官方链，互认成立。
2. tag 态 wheel SHA/字节与 3e8bda4 态（70f27d6…/20,086,571B）**不同属正常**（被测=tag 态），凭证引用一律按 tested_commit=af83bbf 记。

证据：`tests/m1/evidence_qa/F01-wheel/`（result_json.json 7 checks + run.log，断言落头）；执行器 `tests/m1/qa_f01_wheel_runner.py` 收编可复跑。与钱端方 tag 后对表凭证互认归档（两条线各证各的：他 §1/§2/§3 逐字对表+我五段判据全核）。

**门禁联动**：F-01 通过 → V1 已知限制清单无新增；tag 后质量闭环剩 D-04 夜采翻转与 v1.8 落笔两项，均不挡已发布形态。

## §14.1 与钱端方 tag 后复核互认归档（2026-12-31，QA-F01-CROSSCHECK-001）

钱端方按「tag 后互不等待」协议回传其客户视角复核原始数据（其侧 stdout 未入库，按 §0.1 S1 记口头凭证+我方独立重合实证）。我方独立核验三点（`tests/m1/evidence_qa/F01-wheel/CROSSCHECK_QDF.json`）：

1. **包内容核数逐项吻合**：我方 tag clone 构建 wheel 独立复测 20,128,410B / 226 members / **examples 条目 0** / quad_platform.xml+tasks/quad.py 在包内——与其报数全中；重合面另含 §3 块2 逐字（pos 1.004/err 0.42cm）与装包断言（site-packages/0.1.0b0）。其遮蔽活案例自证（clone 内 quad_hover `__file__` 落源码树→作废重跑中立目录版）即 F-01 加严判据的实战首用，判据有效性获第三方印证。
2. **载体态纠偏两条（S4 执行）**：其提及的 161cc5e（examples 加注裁定 a）实测在 **origin/dev/xu-qingchu**、H3 ENOENT 修复+回归断言（180e736）实测仅在 **origin/dev/qian-duanfang**，**均未合 main**——本报告与 runner 暂不引用，待合 main 后由 #48（tag 后客户视角正式复核）直接引用；「REAL_WS 45/45 开发态 vs wheel 客户态」两条线分账声明合规。
3. **互认结论**：F-01 wheel 面**双线互认成立**（两独立检出、两独立 venv、两条执行链，客户工作流与包核数逐位一致）。ENOENT 坑（纯 pip 客户起服姿势）属 V1.1 观察项不追改 V1 tag。
