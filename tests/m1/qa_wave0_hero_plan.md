# 波次 0 验收测试单（v1.0 · 实跑版）：选英雄首页样稿页

- **文档编号**：QA-W0-HERO-001（v1.0：对准实物 fc635d9 实跑 **22/22 PASS**；待许清楚拆单细节并版）
- **编制**：测试与交付部 · 严过关 · 2026-12-31
- **验收对象**：钱端方今晚 21:00 交付「选英雄首页样稿页」（英雄栏→点选→同一世界）
- **依据**：team-lead 16:5x 拍板链（波次 0 出口判据，main 54cf9f6 拆单）；0-A 页面流五判据（许清楚波次拆单草案）；老板 16:03 八条拍板
- **执行载体**：playwright-core（本机现成，Edge headless，沿用 verify_live 已验证姿势）；脚本 `tests/m1/qa_wave0_hero_page.mjs`，选择器/URL 全走顶部旋钮常量，交付即对准实跑不过夜

## 判据（四条主案 + 三条负向）

| # | 判据 | 可执行断言（草稿，选择器待实物对准） | 级别 |
|---|---|---|---|
| W0-1 | 页面可打开 | `page.goto(HERO_URL)` 返回 200 且 DOM ready；console 0 error、pageerror 0；关键区块（英雄栏容器）可见 | P1 |
| W0-2 | 英雄栏可点 | 英雄卡 ≥2 张（老板拍板含扩充候选）；点选后选中态类名/aria 变化可断言；键盘可达性抽查 1 张（focus+Enter） | P1 |
| W0-3 | 进入的是**同一世界实例**（不重载跳页） | 进入前在页面注入哨兵 `window.__qa48_marker = <随机数>`；进入世界后读回哨兵仍在 → **无页面重载**；URL 未整页导航（performance.getEntriesByType('navigate') 计数不增）；世界 WS 连接为同一条（若暴露 __live 钩子，比对 link 对象 identity / statusLog 无新 idle 段） | P1 |
| W0-4 | 换英雄不丢场地占位逻辑 | 英雄 A→世界→返回→换英雄 B→世界：场地占位元素（桌面/方块/赛道线按样稿实际）两次快照数量与关键参数一致；不残留 A 的英雄实体 | P1 |
| W0-N1 | 负向：未选英雄点「进入」 | **判据源与实物差异注记（v1.0）**：实物为「点卡即进」设计（无独立进入按钮，卡即携带语义），本判据**不适用非 FAIL**；替代面=N2 乱点终态一致性覆盖 | P2 |
| W0-N2 | 负向：连点/快速切换英雄 | 无并发世界实例（无第二条 WS 或状态串台），最终选中态=最后一次点击 | P2 |
| W0-N3 | 负向：进入世界后浏览器「后退」 | 回首页态且世界侧无泄漏（无孤儿连接堆积，connErrors 不增） | P2 |
| W0-N4 | 术语禁字：界面 0「英雄」字样 | **team-lead 裁定入单（老板 12-31 晚反馈）**：DOM 可见/存在文本节点+aria-label/title+document.title 扫描 0 命中；内部代码标识符（hero.html/#heroBar/window.__hero）过渡期豁免。双模式：缺省=基线记录不追认（fc635d9 现状 10 处，含 wcHero 运行时动态文本 1 处——静态 grep 9 处漏的那条，DOM 扫描优于静态扫的实证）；`HQ_REQUIRE_TERM_CLEAN=1`=入门禁（改样批验收必须绿，现状实测 22/23 精确抓红=拦截力校准在案）。D-01 双校准：基线 22/22 不掉绿/门禁抓红，非永真非永假 | P1（改样批门禁项） |

## 已知观察项（不挡波次 0，记 V1.1/波 1 关联）

1. 高见远 C7 事件序列维度（ON 消耗步后切 OFF 重跑回基线）属 X6 拟真面，不进本页判据。
2. 英雄栏若含「换脸≠换物理」注（许清楚 0-B shortlist 拍板⑧），W0-4 加断言：换皮肤英雄后物理参数（质量/尺寸读数）不变——等实物确认是否有该类卡。

## S4 载体态标注

本预案编写时**未见交付物**，全部选择器为占位旋钮；21:00 后以钱端方交付 commit 为准实跑，判定证据落 `tests/m1/evidence_qa/W0-HERO/`（结果 json 四键：tested_commit=钱端方交付 SHA / commit_sha=执行脚本态 / env / criteria 串）。

**v1.0 实跑对账（2026-12-31 19:2x 提前交付即测，不过夜兑现）**：
- 交付物：`fc635d9 (dev/qian-duanfang)` hero.html + check_hero.mjs（34 断言自检）+ 凭证图 7 张。**未合 main**——S4 载体态：本轮结论凭证态=dev@fc635d9，合 main 后引用态升级。
- 执行姿势：serve@qa-w0-hero:8912 --with-live（**独立检出**，页面资产=fc635d9；8911 被钱端方自检 serve 占用，未共树）；live 后端复用外部 8675-8677（老板机器 quad 演示同族，team-lead 已澄清属项目内）——**carrier 链已核**：实际加载源 `_gao_v1_venv site-packages lulusim 0.1.0b0` ≡ `lulu-wt-ai@fbdae3f` ≡ fc635d9 `lulusim/`（diff 空，包等值）。
- 结果 **22/22 PASS**（四主案全过 + N0/N2/N3 负向全过）；W0-3 四断言（哨兵/timeOrigin/对象 identity/overlay 淡出）+ W0-4 锚名 `__world_layer__` 查回同 uuid 直证「换英雄场地不丢」。
- 执行器对准实物修订两处（修的是我的断言不是数据）：①SEL 旋钮全套对准（#heroRow .hero / #dock .mini / #btnSwap，废弃占位 .hero-card/#btnEnterWorld）；②worldLayer 不挂 __hero 钩子（模块内 const），W0-4 改按页内锚名 getObjectByName 查回——查到同 uuid 比读 worldKept 布尔位证明力更强。
- 首跑一崩：同②（读 undefined.worldLayer.children）——崩在断言引用方式，非交付物缺陷，修正后全绿；S2 复跑化在案（两轮输出均留 evidence）。
- 遗留观察（不挡波次 0）：a) 老板进程占 8675-8677 时 clients 基线差值断言仍有效（本轮基线=0）；b) 「换脸≠换物理」注记卡实物未见，观察项 2 挂 V1.1/波 1；c) 多英雄同场边界页内已如实注记（alpha=每 preset 一进程），波 1 后端合成场景依赖在许清楚单。
