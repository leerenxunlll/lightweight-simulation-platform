# V1 发布验收报告（初版）—— 外部客户视角

- 报告编号：QA-V1-ACCEPT-001
- 测试人：严过关（测试与交付部）
- 被测载体：main **c9f4ad6**（worktree `qa-v1-verify`，纯 commit 态检出；team-lead 派单时说 4d37f16，远端 main 已推进至 c9f4ad6，含钱端方 e33b931 merge，按最新 main 执行）
- 执行日期：2026-12-30（UTC）
- 依据：QA-M1-LIB-001 v1.7 纪律 + 契约 docs/realtime-alpha-contract.md v0.1.1-alpha + docs/quickstart.md（dev/xu-qingchu 861d983 快照）字面命令
- 口径：外部客户身份，只照 README / quickstart 字面命令走，跑不通即缺陷

## 1. 范围

| 块 | 内容 | 结论 |
|---|---|---|
| ① | live 服务端口占用修复复验 | **通过** |
| ② | so101 抓放 / track 循迹两条 preset 客户工作流 | **通过（附已知限制）** |
| ③ | 发布门禁初版结论 | **整改后可发布（当前不放行，两条文档门禁）** |
| PENDING | quad 相关（#37 T3 补跑、V1 quad 工作流、C-05 归属） | 待 quad 合 main 当天转正式 |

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
