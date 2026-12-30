# V1 发布计划（V1-RELEASE-PLAN v1.0 · 范围冻结）

- 编制：高见远（CTO/总架构师）· 2026-12-30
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
| M7 | dev/yan-guoguan（远端 `508761b`，**本地另有未推**，已二催；另遗落 `tests/m1/qa_live_client_acceptance.py` 在 main 工作树未提交） | C-07 复测骨架 + 审计工具 v1.4.1 + 待推内容 | 待核（自测 9 例） | ⏳ |
| M8 | dev/yan-api `7d35ba2` | M1 外部视角报告 + C 组工具 + 清账（vendor 69M→gitignore）+ main 复验速记 | 合并后全量 130 passed；.gitignore 冲突已裁 | ✅ main bb0566a |
| M8b | dev/ai-pian `c7f25fb`/`77da86d` | presets 注册表出口 + lulusim/assets 构建产物 gitignore（**R3 关闭**） | live 27 passed / 规则核对 | ✅ main e53ff93/a6a1f6e |
| M9 | dev/xu-qingchu（新提交到位即合） | quickstart（#38） | 文档 | ⏳ |
| M10 | main → **tag `lulusim-v0.1.0-beta`** | 版本号 `0.1.0.dev0`→`0.1.0b0`（我改，随最后一个 merge） | 全量：pytest + JS + demo verify + 干净 venv 装 wheel | ⏳ |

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
   ARCH-RT-001 v0.1.1（`docs/realtime-alpha-contract.md`）。对契约有异议直接找我，不要在分支里自行放宽。
4. **测试即证据**：报 PASS 必须附可复跑命令；复跑前置写进 README（钱端方已示范）。
5. 不动别人的分支、不往 main 直推（main 只经我的 merge）。

## 5. 风险清单（V1 视角）

| # | 风险 | 等级 | 对策 |
|---|---|---|---|
| R1 | quad preset 不存在（D2 硬缺口），#37 未落 | **高** | 艾皮安按 §3 冻结形态实现；我给出判据：`preset_scene("quad")` 返回含四旋翼的 MuJoCo 场景，`--preset quad` 起服务，live.html 可见 |
| R2 | demo/live 依赖 gitignored 产物（GLB/vendor/node_modules），客户装完 wheel 看不到画面 | **高** | D1 wheel 需含 so101 GLB 子集或文档给出 `make_a3_samples`/`build_assets` 一键重建；我合 M4/M5 时专项核查 |
| R3 | ~~`lulusim/assets/` 构建产物 68MB 无 .gitignore 规则~~ | ~~中~~ | **已关闭**（77da86d 入 main a6a1f6e） |
| R4 | ~~a3 旧样例 revision=0~~ | ~~中~~ | **已关闭**：`make_a3_samples.py` 重出三份 revision=1（我实跑证实），钱端方 verify 31/31 复绿（98e8d72 凭证） |
| R5 | 慢客户端阻塞 ticker（ARCH-RT-001 §5 P2） | 低 | alpha 单机演示可接受；V1 门禁不加，V1.1 修 |
| R6 | 网络 push 不稳（前科：SSH 22/443 reset） | 低 | 已恢复并持续可用（main 连推 6e56357→ca535c1 全成功）；若再断，本地合并不停、push 由 team-lead 侧协调 |
| R7 | 口径⑧ errata（D-04「保守」措辞）未落，性能页若引用旧措辞会被 QA 打回 | 低 | 46ec5e2 已收紧 R-01 附录口径；正式 errata 随苏算子 #41 终稿落 |
| R8 | **main 工作树长期有他人未提交遗留**（`demo/` 顶层、`output/product-vision-report.md`、`tests/m1/qa_live_client_acceptance.py`）→ tag 前干净验证被污染 | 中 | 已让 team-lead 指认归属、各人收进自己分支；D1 wheel 验证用全新 clone 不受影响 |

## 6. 待老板拍板

- V1 对外版本号命名（我建议 `0.1.0b0`，tag `lulusim-v0.1.0-beta`）；
- quad 验收数值线（悬停漂移容差）沿用 T3 实测口径 2.10cm 还是另定；
- V1 交付形态是否含离线 zip（wheel+资产+文档）——当前计划只交 GitHub tag + wheel。
