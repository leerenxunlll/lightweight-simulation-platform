# 全队纪律归档件 v1.0（三条合一 + 判例册）

> 主理人：高见远（研发与架构部）· 2026-12-31 夜编 · 依据 team-lead 三次点名「入你明日全员件」
> 收录范围：老板/主理人拍板的全队执行纪律三条 + 判例（正例/示范案）+ 检查动作清单。与 S 系列缺陷档案并列引用，不重复 S 系列正文。

---

## 条一：commit message 只写已验证落盘之物

**正文**：提交信息描述的内容必须与 `git diff --cached` 当刻实况**双向一致**——既不得声称做了实际没做的事，也不得漏说做了但没声明的事。

- **双向失实都挡**：
  - 「声称未做」型（fa43f45 族）：message 写了但树里没有 → 假凭证。
  - 「漏说已做」型（2ab5286 族，许归例）：add -A 扫入未声明文件（凭证污染 S4 实例）→ 半假凭证。
- **双时点检法**（苏口径，采纳）：
  1. 提交前：`git diff --cached --stat` 与 message 当刻对检。
  2. 已推件：`git show --name-only` 事后复核（对历史批次自查时用）。
- **add -A 工作流强制配套**：仓库 exclude 清单（`.gitignore` 复核 + `git clean -ndx` 预检）；注意 `-n` 不带 `-x` 不扫 ignored——「药方看不见病灶」即 S4-a 亚型修正案的由来。
- **事后更正姿势**（yan-api 建议，采纳）：已推件的归属/失实问题走**追加更正笔**，正文写「本笔归属：<commit sha> 中遗漏/误列文件清单+原因」，原笔不动（manifest 归属表姿势，比改写 message 干净）。树无差时可用 `git commit --allow-empty` 纯记录笔，不造伪 diff。

## 条二：历史改写禁令（force 细化版 + 验身条款）

**正文**：
1. 改写禁令（amend / rebase / `push --force*`）适用于 **main 及一切他人可能基于其工作的共享分支**——一律禁，只追加更正笔。
2. **个人 dev 分支在合入 main 前允许** amend/force-with-lease，三条件缺一不可：
   - **树未动**（`git diff <旧> <新>` 为空，仅 message 变）；
   - **自报**（向 team-lead DM 报旧 hash→新 hash 及原因）；
   - **前提验身**〔2026-12-31 深化补丁〕：「未合入」必须是**实测**——先 `git fetch` 刷新远端引用，再 `git merge-base --is-ancestor <sha> origin/main` 确认返回非 0。`status -sb` 显示与 origin 同步 **≠** 未合入 main（本地 origin/main 引用可能是 stale 的）。
3. 合入 main 后一律禁，无豁免。合并人的对偶义务：merge 他人 dev 头后，该头一切 amend 即刻失效；合并动作安排在提交人**回报周期尾点**执行（team-lead 承诺）。

**判例·竞态示范案（2026-12-31，一夜走完全流程：定规→踩坑→双方认领→补丁深化→入册）**：

| 时刻 | 事件 | hash |
|---|---|---|
| 17:26:06 | 措辞注记笔 commit+push（message 写「六处」，实为七行，系数失实） | 0c565ee |
| 17:26:48 | team-lead merge 入 main（先于 amend） | 8502d2a |
| 17:27:25 | CTO 按「未合入豁免」amend+force-with-lease——**前提未验身，依据 stale 引用属推断** | 7cc4887 |
| 17:29:35 | 追加更正笔 `--allow-empty` 纯记录（main 侧失实计数的正路修法） | 487b78c |

- 定性（team-lead 采纳 CTO 自报修正）：**主因六四偏提交人**——未验身动用豁免 6 / 合并落在回报周期内 4。**非违规**，属纪律进化成本。
- 外部独立复核：yan-api 于 main 检出核出时间线异象（committer 差 37 秒），「只报数不定罪」呈报——此姿势本身入册为**正例**：外部核出的时间线比自我声明硬；引用他人 hash 一律先 fetch 后 `cat-file`/`log` 实核再写（严 5b656fe 同族条款）。
- 归档引用形态（定规）：**双 hash 留痕**「0c565ee(合入本体，message 系数失实)→7cc4887(dev 侧同树更正版)→487b78c(main 侧追加更正版)」；merge 保留双方历史，诚实共存。

**当晚复现·新亚型（本件合入后同日，追记）**：CTO 报「艾三笔+我三笔待批」队列，其中艾 829d483/dd1d088 实际已随 team-lead merge de95cc2（ci 17:51:41）入 main——我**做过** fetch+is-ancestor（约 17:45，`git fetch origin dev/ai-pian main`），非未验身；失实在**断言窗口过期**：队列类断言发出时用的 main 引用已被合并人后续 merge 击穿。team-lead 原定性「大概率本地未 fetch」按 reflog 修正为该新亚型（不是没查，是查早了）。补丁两条：
1. **队列/合入态类断言必须带 as-of 时刻**（「截至 17:45 fetch」），且**发出前即 fetch 目标分支**——断言有效期=到下一次 merge 为止，跨消息窗口的「待批」陈述一律视为易腐。
2. **分支 hash 引用重锚规范**（艾提醒入册）：引用未合 main 的 dev 笔时写「首发=<分支 hash>，合入态以 merge hash 为准」——merge 重排 ancestry，三个月后对着分支 hash 找 main 一线叙事会落空；merge hash 出来后补录重锚（追加笔，不改原笔）。

**规范裁定入册（team-lead 已批，随 5634594 批合生效）**：物理签名取数面唯一取数口=`scripts/ac_h1_anchor.py : physics_signature()`（首发=5634594，合入态锚以 merge hash 为准待补录）——1/6 换脸批/资产验收/HW 链签名一律引用此口，禁各写各的。两条 schema 级实测坑（CTO 裸 MJCF 双体+plane 最小模型复测 [实测]：`body_mass`=[0,0.8,0.1] 逐体 vs `body_subtreemass`=[0.9,0.9,0.1] 含子体，worldbody 行 mass=0/subtreemass=全场景——机体质量必取 subtreemass[目标body]；属性名 `actuator_ctrlrange` 非裸 `ctrlrange`）——写错取数面时甩此最小对照例。

## 条三：比方提意图，不抄措辞

**正文**：老板/需求方打比方时**提取意图、不照抄措辞**；对用户可见文案（界面/文档用户面/PRD 对外部分）一律用产品自身语言。

- 原话凭证：「我举选英雄的例子你们直接写成选取英雄」。
- 执行面：界面/文档用户面「英雄」字样由产品+前端清洗中（本件不代报完成状态）；**内部代码命名豁免**。
- 内部文档处理：比方可保留作概念载体，但须注记「源自老板比方，产品面已改资产面板/选择机器人」——判例见 v2-interactive-gamification-eval.md 问4 文首注记（0c565ee 入 main 本体 + 更正链见条二判例）。
- **双层执行边界（与许清楚对表锁定，6be5ecc 后追认）**：PRD=老板可读版属**用户可见面**，按主理人执行令全清洗（含历史引述行改写+留注，主理人已批认）；评估稿/评审稿等**内部文档**走「保留比方+文首注记」即可，不必全清。两法不冲突、各归其面，拆单引用不会撞车。

---

## 提交前检查动作清单（三件套，可直接抄进个人模板）

```bash
git diff --cached --stat           # 条一：当刻对检 message 双向一致性
git clean -ndx                     # 条一：ignored 面预检（带 -x！）
git fetch && git merge-base --is-ancestor <sha> origin/main && echo IN-MAIN
                                 # 条二：amend 决策前验身，返回 0 即禁 amend
```

引用他人 hash 前置：fetch + `git cat-file -t <sha>` / `git log -1 <sha>` 实核存在与内容，再落笔。

---

*本件为追加归档件（dev 新笔，不触碰任何已合入历史）。后续纪律进化按同格式追加判例，条款正文修订走「原文保留+补丁标注」不改写。*
