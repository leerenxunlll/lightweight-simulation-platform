# 快照协议适配层（a4 · ARCH-SNAP-001 v1.0-frozen 消费端）

- 任务：M1 #32 a4（钱端方）；接口真源唯一：`docs/state-snapshot-protocol.md` v1.0-frozen，零偏差
- 纪律：视口/曲线/回放不 import 任何引擎；录制回放与实时**同一解析器**；可校验功能必含负向用例

## 结构

```
src/protocol.mjs      引擎无关解析/校验层（零 three 依赖）：validateScene/validateState/
                      parseSimrec(.simrec JSONL)/Playback(sim_time 调度·变速·seek)/
                      FileMessageSource + WSMessageSource（双载体同一消费面）
src/protocol.d.ts     TS 类型声明（M2 GUI 直接引用；零独立语义，仅类型化冻结文本）
src/viewport.mjs      three.js 消费端：xfrc 直摆唯一路径（零 FK）、revision 跳过/重建、
                      相机本地对象、选中按 name 恢复、mesh 按 asset_id+name 缓存、
                      solver_warning 红色横幅 + onWarning 回调（B11 不静默）
python/snapshot_protocol.py   Python 侧序列化/反序列化（与 JS 校验口径逐条对齐：
                      容差/错误码一致；write_simrec 写前全量校验，坏数据不落盘；
                      build_xfrc 在序列化出口强制 world 槽位）
python/test_snapshot_protocol.py  Python 单测 39 例（与 JS 同锚点）
test/protocol.test.mjs        JS 单测 38 例（node --test，无第三方依赖）
test/make_fixtures.py         e2e 夹具生成（真实 UR5e 转换产物 → .simrec 正/负向）
test/e2e.mjs                  浏览器 e2e（playwright-core + Edge 无头，ANGLE→D3D11）
web/index.html                回放演示页（双击需经本地服务，见下）
```

## 运行

```bash
# 单测（双端，零前置——不需要 node_modules / GLB / vendor，任何人 clone 下来就能跑）
node --test test/protocol.test.mjs          # 38 例
python python/test_snapshot_protocol.py     # 39 例

# ---- 以下两项有前置（生成物不入库，需本地补齐；不补会直接报错/跳过，不会伪装通过）----
# e2e 前置：
#   1) playwright-core：cd spike/asset-convert/test && npm i   （或设 NODE_PATH 指向已有的 playwright-core）
#   2) three 0.170.0 副本：spike/snap-adapter/web/vendor/{three.module.min.js,loaders/GLTFLoader.js,utils/BufferGeometryUtils.js}
#      —— 与 spike/demo/vendor 同三个文件、sha256 同值；最省事：cd spike/demo && node serve.mjs 跑一次，
#         它会把 vendor 自动取到 spike/demo/vendor/，拷到 spike/snap-adapter/web/vendor/ 即可
#   3) 本机 Edge：默认 C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe（e2e.mjs 内写死）
python test/make_fixtures.py                # 生成 web/fixtures/*.simrec（需 asset-convert 的 out_ur5e 产物）
node test/e2e.mjs                           # 12 项检查，结果落 results_e2e/e2e_check.json

# a3（艾皮安）真实 .simrec 样例对接回归（样例不入库，缺样例时 SKIP 退出；
#   **样例须为 revision≥1 的新产物**——协议 v1.0.1 §2.1；旧 rev=0 样例会被明确 FAIL）
A3_SAMPLES_DIR=C:/Users/XUN/WorkBuddy/lulu-wt-ai/out/m1a_simrec_samples \
  node test/verify_a3_samples.mjs           # 结果落 results_a3_samples/a3_samples_check.json
```

## 四条单测锚点（协议 §5）落点

| 锚点 | JS | Python | e2e |
|---|---|---|---|
| 1 xfrc=7×nbody 含 world 恒等槽 | TestAnchor1 ×4 | TestAnchor1WorldSlot ×6（含 build_xfrc 出口防线） | 负向 bad_missing_world |
| 2 同 revision 重复 scene 跳过 | TestRevision ×4 | TestRevision ×4 | 中途编辑 revision=2 重建、相机不重置 |
| 3 body id 终身稳定 | TestIdStability ×3 | TestIdStability ×3 | 中途编辑既有 id→name 不变 |
| 4 双引擎 .simrec 同视口回放 | TestAnchor4（解析层等价）+ a3 真样例 verify_a3_samples（mujoco / simplecore 双引擎各解析通过） | TestAnchor4DualEngine | 真实 UR5e .simrec 回放+seek+变速（mujoco 引擎）；a3 真样例 mujoco_clean / simplecore_track 已由 verify_a3_samples 解析通过，浏览器侧交叉回放待 b10 数据面接入后补 |

负向硬要求（派单）：坏 seq / 缺字段 / 错 quat 长度 / 未知 version 全部显式 ProtocolError，
e2e 四个负向夹具逐一断言错误码；META 自校准 2 例验证测试 harness 自身不吞错。

## 协议解释记录（架构师裁决留痕，冻结文本不动）

1. **录制文件中途 scene 重发**（高见远 2026-12-30 裁决批准）：录制文件内 revision 必须
   严格递增；同 revision 重复 scene 仅实时流语境合法（重连重放跳过）。录制文件出现
   同 revision 重复 = 录制器 bug，显式报 `E_REVISION_MONO`，不静默跳过（与 B9 静默 -1 同族）。
   依据：协议 §2.1 括号「重连重放」限定语境；录制文件是有序权威记录。
2. **quat 单 body 换序边界**（如实声明，架构师批准）：协议无法自证单个 quat 换序
   （范数仍 1）是数学事实；消费端以 world 恒等槽为锚点抓「全体换序/漏槽」，
   单 body 换序靠双引擎交叉回放兜底。可选启发式（自由体静止悬挂 quat 偏离告警）未实现，
   待真实录制件到位后评估。
3. **seek 跨越 scene**：seek 快进跨过的中途 scene 按序全部补发（revision 单调语义不可跳），
   否则视口拿旧 scene 校验新 body 数 xfrc 会误报——e2e 实测抓出并修复。
4. **scene 重建窗口竞态**：GLB 异步加载期间到达的 state 按新 scene 同步预挂校验，
   矩阵待构建完成补摆最新帧——e2e 实测抓出并修复。
5. **相机本地对象**：仅首次构建自动取景；revision 重建不重置用户视角（协议 §2.1 约定，
   e2e 断言 camMoved=false）。
6. **revision 初值口径（已由协议 v1.0.1 §2.1 裁决：初值 = 1、恒 ≥1）**：早先 a4 看到 a3 的
   M1a 真样例是 `revision=0`，按「协议只写单调递增、没说初值」放宽成了 ≥0 整数——这条已作废
   （高见远-3 复核 882917e：放宽会让 revision=0 的旧产物被静默放行，与锚点相反）。
   现行：`validateScene` 要求 `revision ≥ 1`（JS `protocol.mjs` + Python `snapshot_protocol.py` 同口径），
   编辑后重发 scene 仍须严格 > 前值。a3 序列化面已统一产 revision=1（艾皮安 dd3622b 起），
   旧的三份 a3 样例（revision=0）**需用 main 代码重出**——重出前 `test/verify_a3_samples.mjs`
   会明确 FAIL「样例须为 revision≥1 的新产物」，不静默放行。

## 实现期抓出的自身缺陷（诚实记录，测试代码也要被测试）

| # | 缺陷 | 发现方式 | 修复 |
|---|---|---|---|
| 1 | e2e 期望值四元数乘法 y/z 分量符号写错 | e2e FAIL quatErr=1.414 | 按 Hamilton 积标准式重写，并用 three 自身数学独立复核（qd=4.8e-16） |
| 2 | e2e 把 three `Quaternion.toArray()`（xyzw）当 wxyz 比 | 同上 | 显式换算后再比 |
| 3 | e2e seek(1.55) 落在告警帧（t=1.5）之后，断言目标帧错误 | 诊断脚本逐帧核对 | seek 精确落 1.5 |
| 4 | 视口 scene 重建窗口竞态（旧 scene 校验新 xfrc） | e2e E_XFRC_LEN 误报 | sceneMsg 同步预挂 + _building 窗口补摆 |
| 5 | seek 跨越中途 scene 不补发 | 同上根因之二 | parseSimrec 记 sceneEvents，seek 按序补发 |
| 6 | revision 重建重置相机 | e2e camMoved=true | 仅首次自动取景 |
| 7 | **revision 校验一度被放宽到 ≥0**（`71609ca`，误读协议「未规定初值」）→ 会让 revision=0 的坏样本静默放行；协议 v1.0.1（882917e）已裁决初值=1 恒≥1 | 高见远-3 复核（2026-12-30）：与协议文本冲突 | **改回 ≥1**（JS+Python 双端）；`revision=0` 改为负向用例 `E_REVISION`；`verify_a3_samples.mjs` EXPECT 全改 revision=1，旧样例（rev=0）明确 FAIL 不再崩；新增 `test/verify_a3_samples.mjs` 作为回归 |
| 8 | **自动取景被 10m 地面 plane 拉到 11m 外 / 且在首帧 state 摆位前取景**（so101 演示页实测） | 演示页首屏机械臂只占画面 13%×28%：`_frameScene` 把 MuJoCo plane（size=0 → 渲染 10m）× 纳入包围盒；且 `_build()` 里取景时所有 body 节点还在原点，框球心算成 `[0,-0.004,0]` 而非 `[0,0.4246,0]` | ① `_makeGeom('plane')` 打 `userData.isGroundPlane`，`_frameScene` 跳过；② 取景延后到第一帧 `onState` 的 `_applyXfrc` 之后（`_frameOnFirstState` → `_frameAndLock()`），新增 `opts.onFrame({center,radius,distance})` 回调给外层轨道相机接管；③ 距离改「包围盒 8 角点视锥反解 ×1.15」（框球内切会把 0.2m 宽机械臂压扁）；④ 新增可选 `opts.frameBodyFilter(body)` 让调用方指定取景主体（演示页排除 table/ground → 机械臂占屏 ~30%×65%，默认不过滤 = 原行为）。改后 e2e 12 项 / 单测 38+39 全部复跑 PASS；a3 样例（rev≥1 重出后）31 项 PASS |

## 凭证纪律（方案 B 制度化）

- e2e 结果写 `results_e2e/e2e_check.json`（校验产物，mode=verify），不触碰任何 bench 凭证
- CI 断言读归档 JSON 内容（checks[].pass / detail），而非仅退出码
- 夹具与 GLB 不入库（.gitignore），`make_fixtures.py` + asset-convert 管线随时重建

## 诚实边界

- e2e 夹具的摆动是**回放调度测试信号**（正弦），不是物理仿真；物理真值验证走
  asset-convert 的 MuJoCo 对照链路（FE-CONVERT-001 两级判据）
- 锚点 4 的 simplecore 侧 e2e 目前仍是同 schema 替身夹具；**真实 a3 录制件已在解析层通过**：
  `test/verify_a3_samples.mjs` 用 a4 适配层 parse 艾皮安三份真 `.simrec`（mujoco_clean 34 state /
  mujoco_solver_warning 2 state 12 条 solver_warning / simplecore_track 27 state）；
  ⚠ 协议 v1.0.1（882917e）把 revision 初值定为 1 后，旧的 revision=0 三份样例会被 `E_REVISION` 拒收，
  需艾皮安用 main 代码重出后该脚本才回 31 项全 PASS（现在会明确 FAIL，不静默放行）；
  浏览器侧「同视口双引擎交叉回放」待 b10 数据面接入后补
- a3 真样例的 `seq` 是**降采样跳号**（mujoco_clean 步进 3），适配层报 32 条 `W_SEQ_GAP` **警告**
  不报错（丢帧是警告）；`mujoco_solver_warning.simrec` 的 solver_warning 内嵌在 state.events 里，
  payload 键名 `{body, disp_m, speed_mps, hint}` 与 a4 校验口径一致（hint 为未知键，忽略）
- a3 真样例 `scene` 里带了 `effective_option`（艾皮安已说明：M1a 版仍在 scene，后续挪 meta）；
  a4 `validateScene` **逐字段 require 不遍历白名单**，未知键原样保留不拒绝 → 扩展键可放心放 meta
- WSMessageSource 未做真实 WS 服务端联调（M1 开发期载体，接口与 File 源同一消费面已单测）
- 自动取景范围是**整场景非地面网格**（默认）；想只框某个主体用 `opts.frameBodyFilter`。取景完成后 `onFrame`
  回调只发一次（revision 重建不再取景，与「相机本地对象」口径一致）；`frameInfo` 里的 `distance` 是视锥反解
  结果，不等于最终相机距（外层可自行接管，如演示页的 OrbitRig）