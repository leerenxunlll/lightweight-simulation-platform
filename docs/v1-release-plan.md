# V1 发布计划（V1-RELEASE-PLAN v1.1 · tag 后收口回填）

- 编制：高见远（CTO/总架构师）· 2026-12-30（v1.1 修订同日 21:50：M7–M10 状态回填、R1 关闭、§7 收口与遗留、契约版本号更新至 v0.1.4）
- 老板指令要义：「等我回来我会看到我们实际可以交付给客户的第一版产品，定义为公司的第一款产品的第一版。所有的技术问题给首席技术官把控。」
- 状态：**范围冻结**。本文件之外的一切新增需求默认出 V1，进 V1.1 backlog。
  裁剪项恢复、判据放宽、清单增删 → 一律「待老板拍板」，由我列影响评估。

---

## 1. V1 定义

**V1 = lulusim 0.1.0 beta**（tag `lulusim-v0.1.0-beta`，打在 main）。
定位：客户（教学/竞赛场景开发者）拿到后 **pip 装得上、三条 demo 跑得通、一条命令起实时视口、照着 quickstart 能在 30 分钟内写出自己的第一个仿真**。

### 交付物清单（冻结，6 项）

| # | 交付物 | 责任 | 现状（实测基准 2026-12-30） | V1 门禁（可机器验证） |
|---|---|---|---|---|
| D1 | **pip 可安装 wheel** | 艾皮安 | `scripts/build_wheel.py` + `smoke_install.py` 在 main；版本号仍是 `0.1.0.dev0` | 干净 venv：`pip install lulusim-0.1.0b0-*.whl` → `python -m lulusim.live --preset so101` 起服务 → `smoke_install.py` 全绿；wheel 内**不含** gitignored 垃圾（68MB vendor 拷贝规则先补 .gitignore，见 §5-R3） |
| D2 | **三 preset 可跑** | 艾皮安 | `so101`（臂+桌+块）、`track`（循迹）已实现于 `live.py::preset_scene`；**quad 缺**（#37 补） | `Sim(preset_scene(x))` 三 x 各跑 ≥5s 仿真无异常；quad 悬停/航位推算判定由许清楚 PRD 口径（FR 四旋翼）出验收数；`python -m lulusim.live --preset quad` 能起 |
| D3 | **live 实时 WS 服务 + 浏览器演示页** | 艾皮安（服务）+ 钱端方（页面） | 服务 fc83741+93d72ad（P0 已补，待我复核）；演示页 `spike/demo/live.html` 52faf7b，真机 26/26 PASS（钱端方实测）；契约 ARCH-RT-001 v0.1.1 在 main | 一条命令起（`python -m lulusim.live --preset so101 --port 8675`）→ 浏览器打开 demo/live.html 见 3D 实时流；pause/step/reset/set_ctrl 四操作 UI 可用；P0 安全两条用例通过（回环绑定 + Origin 白名单） |
| D4 | **quickstart 三条路径** | 许清楚 | 待写（#38） | 文档中每条命令逐条复制可跑（严过关 #39 以外部用户身份走查，路径①track 循迹 ②so101 抓放 ③quad 悬停；每条 ≤30 分钟走通，卡点记录进验收报告） |
| D5 | **客户视角验收报告** | 严过关 | 测试部在位（yan 分支 508761b） | `docs/v1-acceptance-report.md`：D1–D4 逐项 PASS/FAIL + 复跑命令 + 环境表；FAIL 项必须有缺陷单编号；报告签发人=严过关，我联签 |
| D6 | **性能数字** | 苏算子 | 基线 040751Z/040813Z 已签收（D-04 c0caedd + 我 delta 复核）；空闲门控 collect_idle.py 在位；**V1 对外数字采集脚本 4b6b2d9 已入 main**（RTF / live engine_tick_ms p50p95 / 冷启动 / wheel 体积） | `spike/perf-baseline/v1_release_numbers.py` 出 V1 数字页（对 tag SHA 采）；引用基线注明「两轮 median 较低值」口径；R-01 附录两轮未达标如实标注（46ec5e2） |

### 明确裁剪（出 V1，V1.1 backlog 立案）

- **GUI 桌面壳**（pywebview 打包）——传输抽象已在协议 §4 决策 4 预留，V1 只交 WS 形态；
- **Blockly**——老板 22:31 已拍板取消，永久出主线；
- **sim2real / 硬件在环**——b9 硬件非理想参数包仅停留在方案（苏算子 spec v0.1），技术路线本就待老板拍板；
- **多语言绑定**（C++/JS SDK 等）——Python API 即 V1 全部对外面；
- 录制中 reset 断轨、多用户鉴权、二进制帧变体（ARCH-RT-001 §8 已列）。

## 2. 合并与 tag 时间表（我执行，每步跑测试）

| 步 | 分支 → tip | 内容 | 验证 | 状态 |
|---|---|---|---|---|
| M1 | dev/gao-jianyuan `084ca6f`+契约 | 契约 v1.8 / 协议 v1.0.1 / ARCH-RT-001 | 文档 | ✅ main 882917e/820ef04/1487fce |
| M2 | dev/ai-pian `4bd15e9` | a1–a3/b1–b5 全库 | pytest 103 passed（隔离复跑） | ✅ main 2feef3a |
| M3 | dev/qian-duanfang `1bee31f` | a4/a5/设计稿/演示页 | JS 37+Py 38+e2e 12+demo 30/30 | ✅ main f412ae7 |
| M4 | dev/ai-pian `1f6310e` | live 服务 + **P0 整改**（93d72ad 回环+Origin、280a696 端口占用）+ a3 重出脚本 | 隔离 130 passed；重出三份 revision=1 实跑证实 | ✅ main 6e56357（93d72ad 另经 41c9d74 先合） |
| M5 | dev/qian-duanfang `98e8d72` | revision≥1 改回（6202f94）+ live.html + 凭证（be28ee2/98e8d72） | JS 38/Py 39/e2e 12/verify_a3 31 全绿；**真服务 verify_live 26/26**；P0 手测过 | ✅ main 4bc3fb9 |
| M6 | dev/su-suanzi `46ec5e2` | R-01 整改 + b9 spec + collect_idle + V1 对外数字脚本（4b6b2d9/46ec5e2） | 范围零核心冲突；合并后全量 130 passed | ✅ main ca535c1 |
| M7 | dev/yan-guoguan `43060d6`→`0f3b0bd`→`7f19edf` | C 组终裁 v1.7 + QS3 关闭链 + 终签字 v3 | 我独立复跑 qa_m1_c_final_rerun 21/21、验收 39/39 复核 | ✅ main 0683ea0/4468d6c/7943860 |
| M8 | dev/yan-api `7d35ba2`→`453d7d0`→`2aea80d` | M1 外部视角报告 + C 组工具 + T3' 实测 ALL-PASS + C-02 补证 | 合并后全量 130→152 passed；.gitignore 冲突已裁 | ✅ main bb0566a/0dc5742/033dbc5/cb667e3 |
| M8b | dev/ai-pian `c7f25fb`/`77da86d`→`a28e62f`→`ada3985`→`9c4bf85`/`a9b0ac1` | presets 出口 + R3 关闭 + **API-029** + **#37 quad（R1 通过）** + API-031/032/033 + 契约 v0.1.4 | 悬停 2.42cm 等数字逐项复现、三判据实测、quickstart 逐字回归 | ✅ main e53ff93/a6a1f6e/54318b1/13adaa2/a2fa37b/804e408/af83bbf |
| M8c | dev/qian-duanfang `1619a4e`→`ab5d9a5`→`5309c86` | demo 客户化（--with-live 一条命令）+ G 段锚点 + preset 驱动 + 36/36 终验凭证 | node 11/11、verify_live REAL_WS 31→36/36 | ✅ main c9f4ad6/7c0f312/83fa605 |
| M9 | dev/xu-qingchu `e81eaa6`→`2b24ae8`→`30ab325` | README v2 + quickstart 三路径 + RELEASE-NOTES v0.1.0（DOC-01/QS3 关闭） | arm/quad 段逐字复跑一致 | ✅ main d3f56d6/c2a9c4d/ffc0076 |
| M10 | main → **tag `lulusim-v0.1.0-beta`** ✅ 已打 | 版本号 `0.1.0.dev0`→`0.1.0b0`（7a7e89b） | pytest **152 passed**/JS 38/verify_live 36/36/wheel 20,128,410B 干净 venv smoke PASS（GitHub 直连 clone 两次断连，走本地终态检出+新 venv，真 clone 复跑列明日队列第 0 项） | ✅ **tag f433b9f → commit af83bbf**（ls-remote 复核零偏移） |

规则：只按 commit SHA 合（`git merge --no-ff <sha>`）；每合一条在隔离 worktree 跑该域测试；全绿才继续。合并冲突若出现，我裁决并知会双方。

## 3. 关键依赖链（谁卡谁）

```
艾皮安 #37 quad preset ──┐
                         ├─→ D2/D3 完整 ─→ 严过关 #39 验收 ─→ tag
钱端方 live.html（在位）─┘
许清楚 #38 quickstart ──依赖── D1/D2/D3 冻结形态（quad 起服务命令、端口、preset 名）
苏算子 #41 性能页     ──依赖── tag 前最后一次全量合入（数字要对应同一 SHA）
```

- 我冻结对外形态如下，**许清楚/苏算子可直接按此写**，不等代码合并完成：
  - 起服务：`python -m lulusim.live --preset so101|track|quad --port 8675`
  - 演示页：`node spike/demo/serve.mjs` → `http://127.0.0.1:8901/live.html`
  - 库最小路径：`import lulusim; sim=lulusim.Sim(scene); sim.run(seconds=5, record="x.simrec")`

## 4. 全员技术纪律（老板批评「看起来全卡住」，即刻生效）

1. **小步提交 + push 时限**：每完成一小步立刻 `commit + push` 到自己分支，
   **commit 后 5 分钟内必须 push**（CTO 全员令，本地攒提交=没做——别人看不到、我审不到、
   机器一挂全丢掉）。当日有实质工作却无 push = 违纪。半成品也 push（WIP 前缀提交即可），禁止攒活。
2. **跨人问题直接 SendMessage 对方**（艾皮安↔钱端方↔严过关↔苏算子↔许清楚我），不经 team-lead 中转。
3. **契约以 main 文档为准**：ARCH-SNAP-001 v1.0.1（revision 恒≥1）、ARCH-M1-001 v1.8、
   ARCH-RT-001 **v0.1.4**（`docs/realtime-alpha-contract.md`：v0.1.3 paused/rate 全局态 §5.1、
   v0.1.4 set_ctrl clamp 显式例外 §2.2）。对契约有异议直接找我，不要在分支里自行放宽。
4b. **测试证据纪律四条**已入 `docs/dev-workflow.md` §8（负载假挂质量差断言/防永真自检/
   events 排空式循环收/recompile 重取句柄）——V1.1 起继续生效。
4. **测试即证据**：报 PASS 必须附可复跑命令；复跑前置写进 README（钱端方已示范）。
5. 不动别人的分支、不往 main 直推（main 只经我的 merge）。

## 5. 风险清单（V1 视角）

| # | 风险 | 等级 | 对策 |
|---|---|---|---|
| R1 | ~~quad preset 不存在（D2 硬缺口），#37 未落~~ | ~~**高**~~ | **已关闭**（13adaa2 按 MuJoCo 真动力学落地，我 R1 判据逐项实测过：悬停 2.42cm/起服务出帧/姿态可读；数字线后按 8d9f25a 教训——凭证带 SHA 才对外） |
| R2 | demo/live 依赖 gitignored 产物（GLB/vendor/node_modules），客户装完 wheel 看不到画面 | **高→中（残留前端 vendor）** | 部分缓解：wheel 含 so101 GLB 子集（20.13MB 含资产，钱/许彩排确认 quad 资产随包）；前端 vendor/three 仍走 serve.mjs 自动取（sha256 固定）+ 三层报错提示，离线客户按文档补——V1.1 评估前端资产入包 |
| R3 | ~~`lulusim/assets/` 构建产物 68MB 无 .gitignore 规则~~ | ~~中~~ | **已关闭**（77da86d 入 main a6a1f6e） |
| R4 | ~~a3 旧样例 revision=0~~ | ~~中~~ | **已关闭**：`make_a3_samples.py` 重出三份 revision=1（我实跑证实），钱端方 verify 31/31 复绿（98e8d72 凭证） |
| R5 | 慢客户端阻塞 ticker（ARCH-RT-001 §5 P2） | 低 | alpha 单机演示可接受；V1 门禁不加，V1.1 修 |
| R6 | 网络 push 不稳（前科：SSH 22/443 reset） | 低 | 已恢复并持续可用（main 连推 6e56357→ca535c1 全成功）；若再断，本地合并不停、push 由 team-lead 侧协调 |
| R7 | 口径⑧ errata（D-04「保守」措辞）未落，性能页若引用旧措辞会被 QA 打回 | 低 | 46ec5e2 已收紧 R-01 附录口径；正式 errata 随苏算子 #41 终稿落 |
| R8 | **main 工作树长期有他人未提交遗留**（`demo/` 顶层、`output/product-vision-report.md`、`tests/m1/qa_live_client_acceptance.py`）→ tag 前干净验证被污染 | 中 | 已让 team-lead 指认归属、各人收进自己分支；D1 wheel 验证用全新 clone 不受影响 |

## 6. 待老板拍板

- V1 对外版本号命名（我建议 `0.1.0b0`，tag `lulusim-v0.1.0-beta`）——**已执行**（老板指令链内落地，tag f433b9f）；
- quad 验收数值线（悬停漂移容差）沿用 T3 实测口径 2.10cm 还是另定——实测 2.42cm（quad_hover）/外部 0.00cm（T3' 自写 PD），±5cm 判据下全通，建议就此关闭；
- V1 交付形态是否含离线 zip（wheel+资产+文档）——当前只交 GitHub tag + wheel，**仍待拍板**。

## 7. V1 tag 收口与遗留（2026-12-30 21:45，CTO 落笔）

- **tag**：`lulusim-v0.1.0-beta` → commit `af83bbf`（annotated，ls-remote 复核零偏移）。
- **RTF 对外值撤回处置（8d9f25a，苏算子自纠）**：`RELEASE-NOTES-v0.1.0.md` §1.6 表中
  59.5×/577.4× 两值凭证作废（自并发污染，RTF 分母墙钟失真——测的是并发操作不是机器）。
  **CTO 意见：同意 team-lead 处置（tag 不动，明日苏重测 → 许改 §1.6 → 视情 beta.1）——
  但加一条**：beta.1 若出，**必须只动 §1.6 数字行**，重打 tag 前我复核 diff 面；
  同时 §1.6「逐字照引对外引用值」机制暴露的洞是**引用值未带凭证 SHA 即入对外文档**——
  明日随重测一并修：引用行强制带 `凭证 run_id + 采集 main SHA`，与纪律 §8.1 同族
  （证据存在≠证据有效，严过关 v1.8 将升格为通用纪律）。
- **V1.1 backlog（本轮裁决确立）**：API-030（attach_payload/qfrc_gravcomp 只读通道）、
  SimpleCore snapshot ~92µs 取帧优化（c1/b10）、sanity prev 拷贝、慢客户端有界队列、
  统一限流 ctrl_clamped notice、set_option/run_script、GUI 壳、B 案每连接独立暂停（契约 v0.2 再议）。
- **明日 11:00 队列第 0 项**：GitHub 真 clone + 装 wheel 复跑（今晚直连 clone 两次断连，
  该环证据暂缺，不假装跑过）；随批：build_wheel.py 收尾自清（保 `lulusim/assets/__init__.py`，
  派艾皮安）、`output/product-worklog-v1-docs.md` 许清楚认领、审查 worktree×6 清理、
  严 v1.8 判据文档过目、苏 quad RTF/R-01 夜采。
