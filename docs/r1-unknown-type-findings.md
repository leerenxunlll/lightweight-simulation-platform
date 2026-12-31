# R1 实测报告：老前端对未知 `type` 消息的实际行为（评审点 R1 确认件）

> 对应 `docs/realtime-contract-v0.2-proposal.md`（@c9be52c，已在 main）评审点 **R1**：
> 「老前端 parser 对未知 `type` 的行为（忽略 or 断线）决定 `ui`/`ui_sync` 能否无条件下发」。
> 提案稿预设回退案（`?caps=ui1` query 协商）**是否启用，以本报告实测为准**。
>
> 实测人：钱端方（前端）· 2026-12-31 · 载体 `spike/demo/r1_probe_*.mjs`（探针三件套随本报告入库，任何人可复跑）

---

## 1. 结论（一句话）

**老前端对未知 `type` = 忽略不报错、不断线、后续帧继续处理——`ui`/`ui_sync` 可无条件下发，R1 回退案（`?caps=ui1` 协商）不需要启用。**

## 2. 实测面（覆盖什么、怎么覆盖）

| 层 | 载体 | 意义 |
|---|---|---|
| 层1 适配层直测 | `r1_probe_client.mjs`（node 原生 WebSocket + `WSMessageSource`） | live.html/hero.html **底下同一份消费代码**（snap-adapter/protocol.mjs），排除 UI 因素 |
| 层2 实页浏览器 | `r1_probe_page.mjs`（playwright 无头 Edge，`live.html?ws=` 指探针 + hero.html 对照） | 老板实际用的页面级行为（含连接态 UI、错误面板） |

**消费面分发规则（源码事实，`protocol.mjs` WSMessageSource.onmessage）**：
`type === 'scene'` / `type === 'state'` 走校验渲染路径；**其余一切进 `onAck` 透传通道**（回执/心跳/提示家族共用）；JSON 解析失败走 `onError`——**三条路都不关 socket**。

**注入样本**（`r1_probe_server.mjs`，合法 scene/state 流中间混发，模拟 v0.2 服务端）：

| 帧序 | 样本 | 模拟 |
|---|---|---|
| t=3 | `{"type":"telemetry",…}` | v0.2 新 type（对象） |
| t=6 | `{"type":"info", level, reason}` | 回执家族新 kind |
| t=9 | `{"type":"scene_delta", revision, ops}` | **危险样本**：名字像场景族但不是 scene schema |
| t=10 | 真 `scene`(rev=2，加 body) | 未知 type 之后 scene 能否续达 |
| t=12 | 非 JSON 文本行 | 坏帧（传输噪声类比） |
| t=14/16 | JSON `null` / JSON 字符串行 | 合法 JSON 但非对象（老 parser 解构 `.type` 的边界） |
| t=18 | `state` 帧**原地附加** v2 未知字段（`contacts`/`sensor_v2`） | 向前兼容另一半：已知 type 内加字段 |
| t=21 | `scene`(rev=3) 顶层 `editor_meta` + body 内 `tags` 未知字段 | 编辑器元数据类比 |

## 3. 实测结果（全部为实跑原始输出，2026-12-31）

### 层1（WSMessageSource 直连）
```
{"scenes":3,"states":28,"acks":4}          ← 三个 scene 全收；state 28 帧连续（seq 5→28 无洞）
onError 记数: 2                             ← 只有坏 JSON 行与 null 行
  SyntaxError: Unexpected token 'h', "this-is-not-json{{" …
  TypeError: Cannot read properties of null (reading 'type')
时序：OPEN → scene rev=1 → [telemetry→ack通道] → scene_delta → scene rev=2 →
      坏帧×3 → scene rev=3 → state 持续 …（连接至测毕未断）
```

### 层2（live.html 实页）
```
conn=open（statusLog 只有 idle→connecting→open，无 reconnecting）
rebuilds=3    ← rev1/2/3 全部落地渲染（含 rev=3 的未知字段版）
states=28 / frames 持续推进 / streamResets=0
errors=[2 条] ← 与层1同因（坏 JSON 行、null 行），进错误面板但不影响流
pageerror=0   ← 无未捕获异常，页面不白屏
```
hero.html（新页对照）同构结论：未知 type 零错误、未知字段零错误。

### 分类结论表

| 输入 | 老前端行为 | 断链？ | 需要回退案？ |
|---|---|---|---|
| 未知 type（对象，任意 kind） | **静默忽略**（进 onAck，live.html 有 ack 日志，无害） | 否 | 否 |
| 已知 type 内未知字段（scene/state） | **静默忽略**（validateScene/validateState 白名单式校验，不拒多余字段） | 否 | 否 |
| 坏 JSON 行 | onError 记一笔，**继续处理后续帧** | 否 | 否 |
| JSON 非对象（null/字符串/数字） | 同上（onError TypeError 文案不友好但不致命） | 否 | 否 |

## 4. 给协议定稿的三条附注（超出 R1 一问、但实测顺带拿到的事实）

1. **危险样本澄清**：`scene_delta` 这类「名字像场景族」的未知 type 也被纯忽略——**协议层没有也不该有「按 type 前缀猜测」行为**。若 v0.2 未来要下发**语义增量帧**（真 delta 应用），不能指望老客户端忽略后仍渲染正确——忽略=不应用，画面会静默滞后可比。**增量帧必须配显式能力协商**（老客户端「忽略但活着」≠「能消费」）。R1 说的「ui/ui_sync 可无条件下发」成立的前提是：这些帧对老客户端**本来就允许不消费**。
2. **`?caps=` 协商不废弃**：本实测只豁免「允许老端忽略」的消息族；提案 §2.1 若还有「老端必须消费否则语义破裂」的下发（如权限/租约强制态），仍按 caps 或 version 会话隔离，别拿本报告背书那一类。
3. **上行兼容面未在本实测范围**：老前端**发出** v0.2 新 cmd、服务端怎么拒（`E_ARGS`+`available` 的美学是否延续）是艾皮安侧消费面，需他补一条对称实测（本报告只签前端下行面）。

## 5. 诚实边界（实测纪律）

- 探针服务器是零依赖 RFC6455 最小子集（与 mock_ws_server 同款姿势），未测二进制帧/分片帧上的未知 type——真实 lulusim 只发 JSON 文本帧，覆盖实际载体。
- 实测对象 = 当前 main 前端（snap-adapter 单一消费面纪律下 live.html/hero.html/index.html 共享同一 parser，测一个=测全部）。若未来出现第二个独立 parser 实现，本结论不自动覆盖它。
- 探针自身修过一次状态泄漏（seq/nBodies 曾是模块级，第二个连接继承上一会话值）——教训记法：**「异页/异连接复测探针必须每连接复位会话态」**，与 S4 快照纪律同族。

## 6. 复跑姿势（凭证）

```bash
# 终端 1：探针推流服务
PORT=8700 node spike/demo/r1_probe_server.mjs
# 终端 2：层1（适配层直测）
R1_WS=ws://127.0.0.1:8700/ws node spike/demo/r1_probe_client.mjs
# 终端 3：层2（实页；HERO_BASE 指向 spike/demo/serve.mjs 端口）
HERO_BASE=http://127.0.0.1:8901 node spike/demo/r1_probe_page.mjs
```
截图凭证：`spike/demo/results/r1-live-unknown-type.png`、`r1-hero-unknown-type.png`。

---
*钱端方 · 评审点 R1 结论=「忽略型兼容成立，回退案不启用」· 待高见远定稿吸收、严过关按 U 锚点排回归。*
