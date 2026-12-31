# 今夜验收执行台账（V2 完成度证据链）

- 台账编号：QA-TONIGHT-LEDGER-001 ｜ 负责人：严过关 ｜ 建账：12-31 本地 22:3x
- 触发：老板 22:06 批评（资产糊弄未检出 + 前端须严厉）+ 22:13 死线令（今晚交付 V2）+ 22:27 判据主权章程
- 模式：30 分钟批合窗口（22:45/23:15/23:45…）每笔合 main 即跑对应门禁；红=当场打回 dev，绿=记入本台账
- 判据源：**已到位**——output/v2-tonight-acceptance.md + v2-cleanroom-requirements.md（b4cbb14@22:30 入库，QA 22:3x fetch 实测；G-1 关闭）。UI-STRICT 禁词表已对齐 C 段零遮掩词面（+演示/装饰/后续接入/待接入/改样），复跑 U3 命中扩大（hero「底坞（演示）」「结构演示」「改样先占位」），FAIL 面维持=新页必过关不回归修旧壳。

## 一、门禁执行记录（随合随跑）

| # | 时点(本地) | 载体 | 门禁件 | 结果 | 证据 | 处置 |
|---|---|---|---|---|---|---|
| 1 | 22:19 | main blob@a0d619b | QA-ASSET-TRUTH-001 首跑 | 17P/1F/0B/1N | evidence_qa/ASSET-TRUTH/asset_truth_20261231-221959.json | 1F=TB3 LICENSE → 定性 manifest 自账虚记（上游双点核 11361B/f9946796a8a5 与 blob 全同）；高裁定采纳 |
| 2 | 22:28 | main blob@9de3ed1 后复跑 | QA-ASSET-TRUTH-001（+eol drift 自动判语） | **17P/0F**/2B/2N | evidence_qa/ASSET-TRUTH/asset_truth_20261231-222804.json | drift 判语实测命中（202=202 指纹）转 NOTE；A1 两源 timeout 记 BLOCKED（瞬断口径，两轮同红才定性）；阳性对照三用例全过 |
| 3 | 22:2x | 8911 served=main blob 双绿(C0：144df436/3a93f8d2) | QA-UI-STRICT-001 首跑 | 13P/2F | evidence_qa/UI-STRICT-1798727024649/（4 截图+JSON） | U1 ellipsis 在位→WARN（信息量损失记一句）；U3 占位文案 FAIL→按裁定存档=新页门禁必过关，不回归修旧壳 |
| 4 | 22:3x | 8911 C0 双绿复跑 | QA-UI-STRICT-001（U6 升级账本实证） | 13P/2F（同②红，账本绿） | evidence_qa/UI-STRICT-1798727439648/ | U6 拖放落位 **PASS**：demoEnts=[so101@origin(点装原位), so101@(-0.5,0.5)(拖落新增)]，多实体共场语义成立；观察项 O-1：registry 显 so101 running=true 但 mode=offline（疑瞬断降级，两轮同红才定性） |
| 5 | 22:4x | 新页首闸 /editor/v2.html@baea797(C0=14d0e65d) | QA-UI-STRICT-001 首闸 | 新页 U4 **FAIL×2 阻断** | UI-STRICT-1798727956681/ | 打回单：/editor/vendor/* 404 三点实测（importmap 相对路径 vs serve 只铺 spike/demo/vendor/），three 断链=世界黑屏，A1 判据不成立；U1/U2/U3/U5/U7 绿（文案面干净记一句） |
| 6 | 22:4x | 修复复验 main=ccb7920 | QA-UI-STRICT-001 复跑 | **新页 9 项全绿**（1WARN=U7 无钩子） | UI-STRICT-1798728158299/ | vendor 两点 200 实测生效；③冲突判定=无实质冲突（editor 面 vendor 691654B/8e71269b CRLF vs demo 面 691648B/08fd7545 LF，第 3 字节起差=纯 EOL，内容等价）；K 段硬核前置=请钱随第二笔带只读 __world 钩子 |
| 7 | 22:5x | v2.html@ccb7920 | QA-UI-K-V2 新页 K 段软观察 | **6/6 全绿（SOFT 口径）** | UI-K-V2-1798728288740/ | A1 在场 wcEnt=1｜K3 cube×2=1→2→3｜K1 再拖 so101 不丢→4｜K2 canvas 同节点弱证｜K9 零 pageerror；卡面六件 so101/track/quad/cube/post/ball；SOFT=无 __world 钩子，钩子在位升硬核 |
| 8 | 待跑 | 窗口合批笔（钱第二笔 live 接线等） | K 段 + UI-STRICT + 资产三件套 | — | — | 每笔合 main 即跑 |

## 二、四款快判（22:2x 交付，老板视角）

| 款 | 判定 | 实测依据 |
|---|---|---|
| so101 | 真件在库 | 19 STL 全 binary CAD（最低 1012 面）；blob sha 19/19 绿；GLB 17 片在盘 |
| track | 无资产面，呈现归前端 | SimpleCore 纯代码车；turtlebot3 上游 STL 真件（96524/21672/14566 面） |
| quad | 替换中（Prometheus，23:40 落 main 后复断） | quad_platform.xml 13 geom 零 mesh（0.008 细棍）；自研属实、质量不达标 |
| 机械臂位 | so101 在库可见；devarm 在库不可见（错位点 A） | devarm 115 STL 真 CAD（低面 32 件全为 *_col_* 碰撞体豁免） |

与艾清单（v2-asset-provenance-audit.md）交叉：方向一致；唯一出入=我侧在 quad「自研属实」上追加质量判伪（木棍）。

## 三、缺陷账（P0-P4）

| 级别 | 项 | 状态 |
|---|---|---|
| P2 | manifest 自账虚记（TB3 LICENSE 声明 11563/ac8793d2 且自标 match:true，实测 11361/f9946796a8a5）——「证据存在≠证据有效」账本层亚种 | 艾重登记落 main 后 QA 复跑销账 |
| P3 | manifest 哈希口径未锁 eol（43/200 autocrlf 假阳性） | .gitattributes 已锁 assets/** eol=lf，随窗合（已 IN main@9de3ed1） |
| P3 | U3 hero 占位文案/内部黑话外泄（title/aria） | FAIL 存档=新页（spike/editor）门禁必过关；新页绿随旧壳作废销账 |

## 四、QA 新发问题（用户视角走查，开发账面未提）

1. 资产卡 intro 被 ellipsis 截尾（「循迹跑圈，5 通道传感器读数」）——新手看不到卖点全句；新页建议 intro 自适应换行或精简文案。
2. 用户可见面泄漏内部黑话（「波 1 依赖」「改样先占位」）——半成品感；净室红线第 9 条同源，新页必洗。
3. 「导入」按钮 disabled 仅 title 解释——用户不知何时可用；建议按钮态附预期文案（如「资产注册面波 1 开放」的用户语言版）。
4. hero 默认实体 track 的视觉=兜底合成体（box+cylinder），与卡片名「循迹小车」预期有落差——机位/观感归前端严厉面，新页需真件或明示「结构演示」文案。

## 五、判据源对齐（b4cbb14 到位后）

| 验收表项 | QA 门禁映射 | 现态 |
|---|---|---|
| A1~A5 v2.html 六步 | v2.html 合 main 即跑 UI-STRICT 全套（页面路径加 /v2.html）+ K 段语义（放了还在/相机连续/多份允许） | 载体待建（main 无 v2.html，许表同口径互证） |
| A6 hw 开关两态 | 既有 V2 拟真双态用例（task #52 设计稿落码待开关 API） | 在建（HW-a 1/9） |
| B 四款名实一致 | QA-ASSET-TRUTH-001 三件套+mesh 下限（本台账 §二四行=QA 侧判定，与许表 B 段一致：TB3 账本错资产真/Prometheus 23:40 复断） | 互证无出入 |
| C 零遮掩 | UI-STRICT U3 禁词已对齐 C 段词面 | hero 命中=新页必过关 |
| C 真链路 | v2.html 上线后逐控件「改参→状态回读」断言（新增 U7 计划） | 待载体 |

## 六、缺口与依赖

- G-1（**已关闭**）：判据源两文件 b4cbb14 在库（fetch 实测），UI-STRICT 判据已回灌。
- G-2：8911 serve 进程身份已核（22:3x 实测）：PID 40416 = `node.exe spike/demo/serve.mjs --with-live`（工作目录为相对路径不可直读，8913 前例防复发以内容面为准）；内容面 C0 双绿= served hero/live LF归一 sha ≡ main blob（144df436/3a93f8d2）——**内容身份>进程身份**。每跑仍必带 C0。
- G-3：O-1 观察项（mode=offline vs presets running=true）下轮复跑若同红升缺陷。
