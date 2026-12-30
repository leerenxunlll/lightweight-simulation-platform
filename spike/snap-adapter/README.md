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
python/test_snapshot_protocol.py  Python 单测 35 例（与 JS 同锚点）
test/protocol.test.mjs        JS 单测 34 例（node --test，无第三方依赖）
test/make_fixtures.py         e2e 夹具生成（真实 UR5e 转换产物 → .simrec 正/负向）
test/e2e.mjs                  浏览器 e2e（playwright-core + Edge 无头，ANGLE→D3D11）
web/index.html                回放演示页（双击需经本地服务，见下）
```

## 运行

```bash
# 单测（双端）
node --test test/protocol.test.mjs          # 34 例
python python/test_snapshot_protocol.py     # 35 例

# e2e（前置：asset-convert 的 out_ur5e 产物 + web/glb GLB 副本 + three vendor 副本）
python test/make_fixtures.py                # 生成 web/fixtures/*.simrec
node test/e2e.mjs                           # 12 项检查，结果落 results_e2e/e2e_check.json
```

## 四条单测锚点（协议 §5）落点

| 锚点 | JS | Python | e2e |
|---|---|---|---|
| 1 xfrc=7×nbody 含 world 恒等槽 | TestAnchor1 ×4 | TestAnchor1WorldSlot ×6（含 build_xfrc 出口防线） | 负向 bad_missing_world |
| 2 同 revision 重复 scene 跳过 | TestRevision ×4 | TestRevision ×4 | 中途编辑 revision=2 重建、相机不重置 |
| 3 body id 终身稳定 | TestIdStability ×3 | TestIdStability ×3 | 中途编辑既有 id→name 不变 |
| 4 双引擎 .simrec 同视口回放 | TestAnchor4（解析层等价） | TestAnchor4DualEngine | 真实 UR5e .simrec 回放+seek+变速（mujoco 引擎；simplecore 录制件待艾皮安 a3 到位后补交叉回放） |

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

## 实现期抓出的自身缺陷（诚实记录，测试代码也要被测试）

| # | 缺陷 | 发现方式 | 修复 |
|---|---|---|---|
| 1 | e2e 期望值四元数乘法 y/z 分量符号写错 | e2e FAIL quatErr=1.414 | 按 Hamilton 积标准式重写，并用 three 自身数学独立复核（qd=4.8e-16） |
| 2 | e2e 把 three `Quaternion.toArray()`（xyzw）当 wxyz 比 | 同上 | 显式换算后再比 |
| 3 | e2e seek(1.55) 落在告警帧（t=1.5）之后，断言目标帧错误 | 诊断脚本逐帧核对 | seek 精确落 1.5 |
| 4 | 视口 scene 重建窗口竞态（旧 scene 校验新 xfrc） | e2e E_XFRC_LEN 误报 | sceneMsg 同步预挂 + _building 窗口补摆 |
| 5 | seek 跨越中途 scene 不补发 | 同上根因之二 | parseSimrec 记 sceneEvents，seek 按序补发 |
| 6 | revision 重建重置相机 | e2e camMoved=true | 仅首次自动取景 |

## 凭证纪律（方案 B 制度化）

- e2e 结果写 `results_e2e/e2e_check.json`（校验产物，mode=verify），不触碰任何 bench 凭证
- CI 断言读归档 JSON 内容（checks[].pass / detail），而非仅退出码
- 夹具与 GLB 不入库（.gitignore），`make_fixtures.py` + asset-convert 管线随时重建

## 诚实边界

- e2e 夹具的摆动是**回放调度测试信号**（正弦），不是物理仿真；物理真值验证走
  asset-convert 的 MuJoCo 对照链路（FE-CONVERT-001 两级判据）
- 锚点 4 的 simplecore 侧目前是同 schema 替身夹具；真实双引擎交叉回放待艾皮安 a3
  录制件到位后补（已向其请求样例）
- WSMessageSource 未做真实 WS 服务端联调（M1 开发期载体，接口与 File 源同一消费面已单测）