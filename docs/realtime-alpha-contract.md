# 实时交互通道契约（ARCH-RT-001 v0.1-alpha）

- 编制：研发与架构部 · 高见远（总架构师）
- 日期：2026-12-30
- 状态：**alpha 草案（契约先于实现）**——艾皮安（`lulusim/live.py` 后端）与钱端方（前端 WS 消费面）
  按本同一份实现；**技术路线（是否入 M1 出口）待老板拍板**
- 依据：ARCH-SNAP-001 v1.0-frozen（scene/state 消息）、ARCH-M1-001 §5/§4 决策 4
  （WS 开发期 / pywebview 桥打包期，传输抽象层）、艾皮安 A1/A2 设计稿（team-lead 转达 2026-12-30）
- 纪律：**scene/state 两个消息的 schema 一个字不改**（v1.0-frozen，`version` 保持 1）；
  本契约只定义**新增的消息类型 + 控制通道**，且这些消息**永不进 `.simrec`**。

---

## 0. 与快照协议（v1.0-frozen）的关系（裁决）

1. **下行 scene/state 原样复用**：`scene = sim.scene_message()`、`state = sim.snapshot_with_diagnostics()`
   （含 `engine_tick_ms`，属协议可选字段）。即「实时流 = 录制流的同一份消息」，不另造字段。
2. **上行命令 + `ack` 是新增消息类型**，按协议 §5「冻结后变更纪律」须显式声明并知会前端：
   - 属 **additive 扩展**（新 type 值，旧消费者必须忽略未知 type）——已核实现状：
     钱端方 `spike/snap-adapter/src/protocol.mjs` 的 `WSMessageSource` 分发是
     `if (type==='scene') … else if (type==='state') …`，**无 else 抛错** → `ack` 会被静默忽略，
     不会崩（实测 grep 行 358–362）。反之 `.simrec` 解析器对未知 type 抛 `E_MSG_TYPE`（行 226）
     → **`ack`、任何上行命令、任何控制回执绝不得写入 `.simrec`**（录制器只写 scene/state）。
   - 因不改 scene/state 结构，**协议 `version` 不升**（仍是 1）；实时通道自身有独立标识：
     `/health` 与 `status` 的 `realtime` 字段返回 `"realtime-alpha-1"`。
3. 协议文档 §2 头的「消息类型（WebSocket / pywebview 桥共用）」一行加指针指到本文件。

## 1. 传输与端点

| 项 | 值 |
|---|---|
| WebSocket | `ws://127.0.0.1:8675/ws` |
| 健康检查 | `HTTP GET /health` → JSON `{ok, realtime:"realtime-alpha-1", engine, paused, hz, seq, sim_time}` |
| 资产托管 | `HTTP GET /glb/<file>.glb` → 由 `scene.assets[].meshes[].url`（`glb/<短名>.glb`）映射到转换器产出目录 |

- **仅绑定 127.0.0.1**（硬性）；不接受 `0.0.0.0`（`--host` 若提供必须白名单拒非回环）。
- **Origin 校验（硬性，安全）**：无 `Origin` 头（CLI/脚本客户端）放行；浏览器 `Origin` 必须在白名单
  （默认 `http://127.0.0.1:8901`，CLI `--allow-origin` 可加），否则 HTTP 403 / WS 拒握手。
  理由：本机 WS 无鉴权时，任意网页都能连 `127.0.0.1:8675` 发 `set_ctrl` 控制本机仿真。
- `--token`（可选，默认关，alpha 留位）：启用时首条消息须为 `{"cmd":"hello","id":…,"token":"…"}`，
  未过校验前只允许 `status`。
- **单客户端（alpha）**：第二个连接以 close code `1013`（Try Again Later）拒绝；多客户端并发留 M2。
- 连接建立后**首两条下行消息**：`scene`（原样，含 assets 全量覆盖）→ 1 帧**当前 state 缓存**
  （即使处于 paused 也给 1 帧，让视口先有画面）。

## 2. 下行消息（仅这三类）

### 2.1 `scene` / `state`
- 与 ARCH-SNAP-001 v1.0-frozen 完全一致（§2.1 / §2.2）。`revision` ≥1 整数（协议 v1.0.1 澄清）。
- 硬要求：
  - `state.seq` **严格递增、不回退不重复**——跨 `reset`、跨客户端重连都不重置（见 §4）。
  - `state.events` 必须随帧带出（`read_state()` 读取即清空，是唯一的 events 出口）。
  - `/health`、`status` 命令、心跳等**任何诊断路径都不得调用 `sim.snapshot()/snapshot_with_diagnostics()`**
    ——实测两者都经 `read_state()` 把 `sess.events` 取走清空，会让告警凭空消失。诊断只读
    `sim.time` / 会话内部计数器，不得碰 snapshot。

### 2.2 `ack`（每条控制命令恰好一条回执）

```json
{"type": "ack", "id": 17, "cmd": "set_ctrl", "ok": true,
 "data": {"applied": {"shoulder_pan": 0.3}, "clamped": []}}
```

```json
{"type": "ack", "id": 18, "cmd": "set_ctrl", "ok": false,
 "error": {"code": "E_NAME_NOT_FOUND", "message": "未知执行器 'elbow'",
           "available": ["shoulder_pan", "shoulder_lift", "elbow_flex", "..."]}}
```

- `id`：**由客户端在上行命令里带（整数，必填）**，服务端原样回显——WS 无内建请求-响应配对，
  没有 `id` 客户端无法把 ack 与命令对上（尤其 `set_ctrl` 高频连发时）。命令缺 `id` → 回 `ack id=null, ok=false, E_BAD_ARGS`。
- `error.code` 稳定枚举（**客户端按 code 分支，不解析 message**）：

| code | 含义 | 触发例 |
|---|---|---|
| `E_BAD_ARGS` | 参数缺失/类型错/越界（可读范围写明） | `step{n:0}`、`hz=9999`、`id` 缺失 |
| `E_UNKNOWN_CMD` | cmd 不在本契约命令表 | `cmd:"set_option"`（留位未实现）→ 明确拒绝，不静默 |
| `E_NAME_NOT_FOUND` | 按名寻址不到；**必须附 `available`** | 未知 robot / actuator / car |
| `E_CAPABILITY` | 该引擎不支持此命令（与平台 `CapabilityError` 同源） | SimpleCore 上 `set_ctrl`；MuJoCo 上 `set_wheels` |
| `E_OUT_OF_RANGE` | 数值非法（NaN/Inf/负数等拒绝类，非 clamp 类） | `set_ctrl{…: NaN}` |
| `E_RECORDING_ACTIVE` | 录制进行中该命令被拒（alpha 预留） | 录制中 `reset` |
| `E_BUSY` | 状态不允许 | 未连接→无；`step` 参数超界已归 E_BAD_ARGS |
| `E_INTERNAL` | 未预期异常（服务不崩、连接保持） | 后端抛非预期异常 |

- **禁止静默 no-op**（引擎适配层纪律）：不支持/未实现/参数不合法 → `ok:false` + 对应 code。

## 3. 上行命令（alpha 集，8 条）

每条：`{"cmd": "<name>", "id": <int>, …args}`。ack 的 `data` 至少含 `{"seq", "sim_time", "paused"}`（命令执行后的会话态）。

| cmd | args | 语义 | 硬性约定 |
|---|---|---|---|
| `pause` | — | 暂停推进；**不发 state 但连接保持** | ack 后不再有 state 帧（除已入队的最后一次）|
| `resume` | — | 恢复推进；**立即补发 1 帧当前 state** | 暂停期间积压的 events 须随这帧带出（不得丢）|
| `step` | `{"n": int}` 1..1000 | 推进 n 个**物理步**后立即发 **1 帧 state** | **隐含暂停**（执行后处于 paused 态）；`n≤0`/非整数 → E_BAD_ARGS；paused 不发 state 的规则不适用于 step 回帧 |
| `reset` | — | 见 §4 | 幂等；ack `data` 含 `{"reset_index": k, "time_reset": true}` |
| `set_rate` | `{"hz": number}` 1..240 | 改推帧节拍（默认 60） | 不影响物理步长 dt（物理步长由引擎决定，stride=round(1/hz/dt)）|
| `set_ctrl` | `{"robot": str, "target": {actuator短名: float}}` | **仅 MuJoCo**（SimpleCore → E_CAPABILITY） | 未知执行器 → E_NAME_NOT_FOUND+available；NaN/±Inf/None → E_OUT_OF_RANGE **且 ctrl 不被污染**；超出 ctrlrange → clamp 并在 `ack.data.clamped` 列出（与 `robot.set_ctrl` 同行为）|
| `set_wheels` | `{"car": str, "wl": float, "wr": float}` | **仅 SimpleCore**（MuJoCo → E_CAPABILITY） | 同 clamp 口径（`max_wheel_speed`）|
| `status` | — | 查会话态（只读，**绝不消费 events**） | `data` 含 `{paused, hz, seq, sim_time, engine, realtime}` |

- **留位不实现**（收到必须回 `E_UNKNOWN_CMD` 而非忽略）：`set_option`（b6/B14）、`run_script`（M2）、
  `save_state`/`load_state`（D-02 快照 API，见 §8）。
- 未知命令/未知字段一律 `ok:false`；**不做「宽容忽略」**（宽容=静默失败）。

## 4. `reset` 语义（裁决）

**唯一定义**：`reset` = 回到 `Sim(scene)` **构造完成那一刻的状态**：
所有实体位姿/关节 qpos·qvel·ctrl 回初始值 + 仿真时钟归零 + 未读 events 丢弃；
**`seq` 不归零、保持严格单调**（seq = 已执行物理步计数，是丢帧检测与回放定位的时钟，不能被 reset 打乱）。

逐条硬性：

1. **MuJoCo 实现必须用 `mjSTATE_INTEGRATION` 快照**（`mj_getState` / `mj_setState`，mask=32767，含
   time/ctrl/warmstart）：构造后立即抓一份 → `reset` 时 `mj_setState(…, INTEGRATION)` + `mj_forward` + `d.time = 0`。
   **严禁 `mjSTATE_FULLPHYSICS`**（不含 warmstart → 续跑分叉 ~6.9e-11，D-02 阶段一实测结论）。
   实测（我 2026-12-30 在 main 合并态验证，so101+table+cube 场景）：`INTEGRATION` 恢复后同 ctrl 序列
   重跑 200 步 **qpos 逐位相等（maxdiff 0.0）**；`INTEGRATION` stateSize=122（nq13/nv12）。
2. **SimpleCore**：把 cars/bodies 位姿与速度复位到构造值、`_cmd` 清空、`world.time=0`、`events=[]`；
   不得重建会话对象（那样 `seq` 会归零）。
3. **不得用 `robot.reset("home")` 冒充整场景 reset**：那是 API-025 的命名 keyframe 复位
   （只写本机 prefix 的 qpos/ctrl 段），是另一个语义。`reset` 命令 = 整场景（all entities）。
4. **时间轴断点必须显式标记**：reset 后第一条 `state` 的 `events` 里**必须**带一条
   `{"kind": "custom", "sim_time": 0.0, "seq": <当前seq>, "payload": {"event": "reset", "reset_index": k}}`
   （协议既有枚举 `custom`，零新增；曲线面板据此断轴、录制分析据此切段）。同时 ack.data 回 `time_reset: true`。
   说明：前端 `validateState` 对 `sim_time` 只要求「数是 ≥0」（实测 `protocol.mjs:133`），**实时通道不校验
   时间单调**（单调校验 `E_TIME_MONO` 只在 `.simrec` 解析器里）→ `sim_time` 归零在实时通道合法、不会让前端报错；
   但**若同一录制文件里出现 reset**，写入侧 `SimrecWriter` 会直接抛 `ValueError: sim_time 倒退`
   （`lulusim/record/__init__.py:59`，实测）→ **录制中 reset 必须断轨换文件**（alpha 不带录制，故先以
   `E_RECORDING_ACTIVE` 拒；后续加录制时按「reset = 新文件」实现）。
5. **原子性**：`reset` 在服务端事件循环里单条处理：执行完才回 ack、才推新 state；不存在「reset 到一半客户端读到中间态」。

## 5. 时序、背压与空转

- 每渲染节拍（`hz`）发 1 帧 `state`；物理步长 dt 与 hz 解耦（`stride = max(1, round(1/hz/dt))`，同 `Sim.run()` 口径）。
- **无客户端连接 → 仿真不推进**（认可；空闲期不得忙等烧 CPU，事件循环 sleep 等待）。
- **慢客户端背压**：发送队列**有界**；满时**丢最旧的 state 帧、保最新**（`scene` 与 `ack` **永不丢**）。
  - 丢帧造成的 `seq` 跳号是**合法 gap**（协议 §1.3：seq 允许跳号不允许回退）。
  - **被丢 state 帧里的 `events` 不得丢**：必须合并进下一帧的 `events`（events 是 append-only 语义，
    一次交付即可，重复交付同一事件用 `seq` 去重）。
- **paused 态**：不发 state；靠 WS 协议层 ping 保活（`websockets` 默认 20s）；不靠应用层刷帧保活。
- **`step` 回帧**：`step{n}` 执行完必发 1 帧 state（否则「单步」看不到任何变化，等于废功能）。
- `set_rate` 立即生效（下一帧起按新 hz 排节拍），不回溯改已发帧。

## 6. 安全红线

1. 只绑 `127.0.0.1`。
2. Origin 白名单（§1）——无白名单 = 任意网页可控制本机仿真。
3. `set_ctrl` / `set_wheels` 数值入口校验 NaN/Inf/None（实测 `robot.set_ctrl({"shoulder_pan": None})`
   会抛 `TypeError`，不能让 JSON 里的 null 把服务打崩或把 NaN 写进 ctrl 数组）。
4. 异常隔离：单条命令处理异常 → `E_INTERNAL` ack，**连接不断、服务不崩**（记录日志）。
5. 每帧 JSON 体积上限诊断：state 单帧 > 1MB 时 `/health` 给 `warn`（协议 §4 决策 1 预留 bin 变体，alpha 不做）。

## 7. 验收锚点（可机器验证）

1. 连接后首两条 = `scene` → `state`；`scene.version==1`、`revision>=1`、`xfrc` 长度 `==7*bodies.length` 且首槽 world 恒等（协议 §2.2 锚点）。
2. `pause` → ack ok，随后 500ms 内**无**新 state；`resume` → 1000/60 ms 内恢复、且那帧带出暂停期间积压的 events。
3. `step{n:10}`（paused 态）→ 恰好 +1 帧 state，`seq_after - seq_before == 10`；`step{n:0}` → `E_BAD_ARGS`。
4. `reset`：ack `time_reset=true` + 下帧 `sim_time==0`、`seq` 严格大于前值、`events` 含 `custom/reset` 标记；
   随后 200 步轨迹与「新建 `Sim(scene)` 跑同 200 步」**逐位相等**（MuJoCo；我给的实测脚本形态见 §4.1）。
5. 负向：未知 cmd → `E_UNKNOWN_CMD`；`set_ctrl` 未知执行器 → `E_NAME_NOT_FOUND` 且 `available` 非空；
   SimpleCore 上 `set_ctrl` → `E_CAPABILITY`；MuJoCo 上 `set_wheels` → `E_CAPABILITY`；
   `set_ctrl{…: NaN}` → `E_OUT_OF_RANGE` 且 `get_ctrl()` 前值不变。
6. events 不丢：造一次 sanity 越界 → 对应帧 `state.events` 有 `solver_warning`；对服务 `GET /health` 与
   `status` 各打 10 次后该事件仍在（证明诊断路径没偷 events）。
7. Origin 不在白名单的 WS 握手被拒；`--host 0.0.0.0` 不可生效。
8. 慢客户端：停止读 socket 2s 后恢复 → 收到的最新帧 seq 有 gap、`scene` 仍在、所有 events 齐全（顺序按 seq）。

## 8. 不在 alpha（留位，不得假装实现）

`set_option`（b6/B14 运行时改求解参数）· `run_script`（M2 任务脚本热加载）· 会话快照 `save_state/load_state`
（D-02 阶段二；**当前 lulusim 无保存/恢复状态 API**，实际实现方式已由 §4 的 `mjSTATE_INTEGRATION` 定调）·
多客户端并发/控制权租约 · 完整鉴权 · 二进制 `bin` 帧变体 · 边推边录。

## 9. 待老板拍板 / 依赖事项

- 实时交互是否进 **M1 alpha 出口**（本契约按「先做」准备；路线最终待老板拍板）。
- **`revision` 口径冲突（独立于本契约，但会撞车）**：协议 v1.0.1 裁决 **revision 初值=1、恒≥1**
  （我已合入 main `882917e`）；钱端方 `71609ca` 把消费端放宽为 `>=0` 并写了断言 `revision=0 合法`
  → 与其分支内 `protocol.mjs` 现行为一致但与协议文本**冲突**，须改回 `>=1`（艾皮安双引擎已产 1）。
  艾皮安 `out/m1a_simrec_samples/*.simrec` 三份仍是旧产物 `revision=0`（需用主线代码重出，否则钱端方
  `verify_a3_samples.mjs` 的期望值（`revision: 0`）也要跟着改）。
- 前端待办（钱端方）：`WSMessageSource` 增加 `ack` 处理与 `send(cmd)` 上行 API（当前只读下行、无 send）；
  实时通道无 `E_TIME_MONO`，曲线面板按 `events.custom/sim_time 断点` 断轴。
