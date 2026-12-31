# ARCH-RT-001 v0.2-alpha 增量提案：上行交互通道（ui / ui_set / watch_cam / 活性判定 / 控制租约）

- **状态：提案稿 · 待全员评审**——本文件不替代 `realtime-alpha-contract.md`（v0.1.4 正文冻结），
  评审通过后再由 CTO 合并入主契约升 v0.2。**本文件内所有锚点均未实测**（S4 载体态纪律），
  「待实现回填」不是「已通过」。
- 编制：高见远（总架构师）· 2026-12-31 · 依据：V2 评估单 819c619（问1/问4/问8）、老板 16:03 拍板①④⑥⑦⑨、
  许清楚上行判据草案 30b6d51（七问答复）、team-lead 16:08 派单四件套
- 对齐承诺：**§2 scene/state、§2.2 ack、§3 既有 8 命令、§5.1 全局态语义、§7 A/B/G 锚点——本提案一字不改**。
  上行通道为纯增量（新消息类型 + 新命令 + 新章节），beta 行为回归面 = verify_live 32 项基础全绿（准入硬条件，Q6 红线确认的兑现形式）。

---

## 1. 范围与不变式

**本提案定义**：`ui` 声明消息（下行第 4 类）、`ui_set` / `watch_cam` / `unwatch_cam`（上行第 9–11 条）、
`cam` 二进制帧（首个 bin 变体具体化）、应用层活性判定（§5.2）、控制租约 drag lock（§5.3）。

**不变式（MUST，评审时逐条核对）**：
1. 既有 8 命令的信封、ack、错误码、全局态语义不变；未知命令仍 `E_CMD_UNKNOWN`（新命令进入其 `available` 列表）。
2. **每条命令恰好一条 ack**（§2.2）——高频输入在**应用层**合并（§3.2），**回执层不合并**。
3. 「无布局」原则（老板拍板①）：`ui` 声明**只描述控件语义，不含任何坐标/尺寸/锚点/分屏字段**；
   渲染布局、面板位置、是否分屏，全部归前端。`label`/文案允许（语义非布局）。
4. 上行白名单是**架构保证不是约定**（问8 Q7）：服务端只接受「本会话已声明的 widget id + 该 widget 声明 kind 对应的类型化值」；
   任意代码/脚本/未声明 id 一律显式报错。用户代码执行走 serve HTTP `/run`（评估单问7），**永不进 WS 命令面**。
5. 只绑回环 + Origin 白名单两条 P0 红线覆盖本提案全部新消息；**非回环部署不承诺图传**（§4.4）。

## 2. `ui` 声明消息（下行）

### 2.1 时机与顺序

- 新连接建立后的下行顺序变为：**`scene` → `ui`（可选，仅当服务端注册了组件）→ `state`**。
  老客户端（不认识 `ui`）按 §2.1 既有纪律忽略未知 type 不断线——**须核实现前端 parser 行为，若为「未知 type 即断线」则本条回退为仅新 `version` 会话下发**【评审点 R1，见 §7】。
- `ui` 可**多次下发**：服务端场景脚本运行中注册/撤销组件时重发全量树（不做增量 diff——alpha 简单性），每次带新 `ui_revision`。
- **`ui_revision` 独立计数（初值 1、恒 ≥1）**，与 scene `revision`（v1.0.1 口径）互不牵连。客户端按 `ui_revision` 变化重建面板，同 revision 重复消息应幂等消化。

### 2.2 字段表（wire 形态）

```json
{"type": "ui", "ui_revision": 3,
 "widgets": [
   {"id": "throttle", "kind": "slider", "label": "油门",
    "value": 2.0, "bounds": {"min": 0, "max": 6, "step": 0.05},
    "bind": {"robot": "drone", "ctrl": "t1", "scale": 1.0, "offset": 0.0},
    "on_disconnect": "zero"},
   {"id": "yaw_stick", "kind": "joystick", "label": "方向",
    "value": {"x": 0.0, "y": 0.0}, "bounds": {"radius": 1.0},
    "bind": {"robot": "drone", "x_ctrl": "yaw_t", "y_ctrl": "pitch_t"},
    "on_disconnect": "zero"},
   {"id": "arm_home", "kind": "button", "label": "回 home",
    "value": false, "bind": {"action": "preset", "args": {"robot": "arm", "key": "home"}},
    "on_disconnect": "ignore"},
   {"id": "view_key_w", "kind": "key", "label": "前进(W)",
    "value": false, "bind": {"robot": "arm", "ctrl": "wrist_lift"}, "on_disconnect": "zero"}
 ]}
```

| 字段 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `id` | str | **会话内唯一**；`^[a-z0-9_]{1,32}$`；**服务端生成**，客户端不可造 | 组件名，`ui_set` 的寻址键 |
| `kind` | str | `slider \| joystick \| button \| toggle \| key`（闭集，扩集升 version） | 值类型判别 |
| `label` | str | ≤64 字符 | 展示文案（**非布局字段**，前端可不用） |
| `value` | 按 kind | 见 §2.3 | **服务端真值**（声明即回显当前态） |
| `bounds` | obj | 按 kind 必填（slider: min/max/step?；joystick: radius；button/toggle/key: 省略） | 服务端钳制域 |
| `bind` | obj | 三形互斥：`ctrl`（单目标执行器，slider/toggle/button/key）\| `x_ctrl`+`y_ctrl`（**双目标，仅 joystick**，R5 裁决见 §2.5）\| `action`（预定义动作）。缺 `y_ctrl` 的 joystick 声明 → `E_ARGS` 拒注册 | 事件→仿真的映射白名单 |
| `on_disconnect` | str | `zero \| hold \| ignore`；**默认按 kind 分化**：slider/joystick/key → `zero`，**toggle → `hold`**（开关是用户状态位非操控量，失联静默翻回=世界变了，P2 裁决采纳许），`bind.action` 类**必须** `ignore` | 归属连接失联时的处置（§5.2） |

### 2.3 kind 值类型（白名单核心，schema 按 kind 校验）

| kind | value 类型 | 校验 | 越域 |
|---|---|---|---|
| `slider` / `toggle`* | number / boolean | `_is_num`（NaN/Inf/None → `E_ARGS`，同 set_ctrl 纪律） | number 超 bounds → **钳制回显**（§3.3） |
| `joystick` | `{"x": number, "y": number}` | 两分量 `_is_num` | 向量长 > `radius` → 等比钳到半径（方向保留），回显生效值 |
| `button` / `key` | boolean | 严格 bool | `true`=按下，`false`=释放（§3.2 释放语义） |

*toggle=布尔开关（如「拟真误差 开/关」——老板 V2 拟真开关在 ui 层的现成挂载点，**注册制**：默认值由服务端 profile 决定并回显，页面只是视图）。**拟真 toggle 语义边界批注（许 P2 延伸，X6 裁）**：「页面 toggle 关 → 行为字节级回到 beta 态」是 toggle→profile 写路径的自然推论，零新机制；实现纪律——profile 关闭态 MUST 走「不调 delay 采样、不注噪声」的**代码短路**，不许「乘 0/加 0」浮点旁路（末位污染，字节级承诺担不起）——进波次 1 契约批。
`bind.ctrl` 走 `<robot>/<执行器短名>` 与既有 `set_ctrl` 同一寻址表（同一 `available` 兜底）。

### 2.5 joystick 双目标绑定（R5 裁决：采纳许 P1-a 方向）

`{"x_ctrl": "<执行器>", "y_ctrl": "<执行器>"}`：一次 `ui_set {"x","y"}` → x 写 x_ctrl、y 写 y_ctrl，**各自独立过 set_ctrl 同一钳制域**（API-033 同族），ack `applied` 平铺两目标。语义要点：
- **摇杆灵魂=一杆同控两轴成立**（油门+偏航/差速左右轮），不降级双滑杆；「半小时拼遥控器」演示口径保住（许 P1 产品判据吸收）。
- 单轴摇杆（只控偏航）：**仍必须双字段**，另一轴绑 `null` 不允许——要单轴就声明 slider。白名单架构不为之开第三形态（防 kind 与 bind 形态组合爆炸）。
- 原 §2.2 样例「`ctrl:null` + note 引用未定义 group」为**本稿内部自相矛盾**（许抓到，认账），已改为 x_ctrl/y_ctrl 实例；`bind.group`（一杆写 N≥2 ctrl 的混控，如四电机升降）**仍不做**——x/y 双目标覆盖 V2-a 全部已论证需求，N 路混控留 V2 后批（改裁非维持原案，评审点 R5 关闭）。
- 失联归零（`zero`）对 joystick = **两轴同时**写确定态 0；hold = 两轴同保留。不存在半轴态。
`bind.action` 枚举 alpha 冻结为：`preset`（Robot.reset(key)）、`pause`/`resume`/`reset`（等价既有全局态命令，走 §5.1 语义）；**任意 JS/表达式不是 action**，扩集需评审升 version。

### 2.4 作用域裁决：组件真值 = 服务进程级全局态（§5.1 同族）

`ui` 树与每个 widget 的当前 value 是**服务端全局状态**：多客户端看到同一棵树、同一真值；
A 拉滑杆 → B 的滑杆按 ack 广播口径跟随（§3.4 回流广播）。依据与 paused/rate 完全同构：
物理只有一个 Sim，binding 写的是全局 ctrl——若组件值每连接私有，「同帧不同控」必然撕裂真值面。
**拒绝 per-connection ui 案**（与 v0.1.3 B 案同族同判）。

## 3. `ui_set` 命令（上行第 9 条）

### 3.1 信封与 ack（沿用 §3.1 冻结 wire schema）

```json
{"type": "cmd", "cmd": "ui_set", "id": 42, "widget": "throttle", "value": 3.14}
```
```json
{"type": "ack", "id": 42, "cmd": "ui_set", "ok": true,
 "widget": "throttle", "value": 3.14, "ui_revision": 3, "applied": {"drone": ["t1"]}}
```

- `widget` 未声明 → `E_NAME` + `available`（列本会话全部 widget id）——与 actuator 未知同一错误美学。
- `value` 类型不符 kind / 含 NaN/Inf / joystick 非 `{x,y}` 数值 → `E_ARGS` **且被拒不生效**（真值不被坏输入污染，set_ctrl 同款）。
- **ack 回显的是生效值**：钳制后与请求值不同是正常态（`value: 7.5 → ack value: 6.0`），客户端据此校准 UI 把手位置（§3.5）。
- `bind.action` 类 widget 的 `ui_set`（button value=true）→ 执行该 action，ack 额外平铺对应命令的原 ack 字段
  （如 `action:"pause"` 的 ack 带 `paused:true`），错误码透传（action 失败则 ui_set ack `ok:false` + 原 code）。

### 3.2 应用层合并与释放语义（Q2 答复协议化）

- **合并（ticker 应用侧）**：一个推帧节拍内同 widget 多次 `ui_set`，引擎只应用**最后一个**值（摇杆 50Hz 拖动 → 每物理批 1 次写 ctrl，中间值丢弃无害）。
- **回执不合并**：N 条 `ui_set` → N 条 ack（不变式 2）。ack 的 `value` 均为「ack 生成时刻的服务端真值」，同批多条可回显相同最终值——合法。
- **释放（`false`）不合并吞没**：`button`/`key` 的 false、`joystick` 的 `{"x":0,"y":0}` **显式归零帧**都是最后写者语义的自然成员（摇杆连发拖动尾随归零 → 归零是终值；服务端**无自动归零**，最后非零值持续为真值直到显式归零或失联处置）——`release` 排最后就是最终态；
  服务端**不得**为「去抖」丢弃 value=false（松手=关键态不是流）。单测锁：连发 200×true 尾随 1×false → 引擎终值必为 false（锚点 U3）。
- `ui_set` 在 paused 下**照常接受**并写 ctrl（resume 后生效），不报错——与 step「paused 照常」对偶。

### 3.3 超域语义裁决（钳制 + 回显 + 可视校准）

与 API-033 ctrl clamp（v0.1.4 §2.2）**同族**：超 bounds **静默钳制、不产生 event、服务端禁逐帧告警**；
可观测证据 = ack `value`（生效值）vs 请求值。**分化一条**：ui 层用户是人——
客户端 MUST 把把手/滑杆渲染在**生效值**位置（不许停在请求位置，「所见即所是」）。
三件套：钳制（服务端）→ 回显（ack）→ 可视校准（前端义务）。`ui_clamped` 统一 warning 同 `ctrl_clamped` 记 V1.1 一起评。

### 3.4 多客户端真值回流

服务端应用 `ui_set` 后，向**所有**连接广播轻量真值消息（新下行，第 5 类）：

```json
{"type": "ui_sync", "ui_revision": 3, "values": {"throttle": 3.14}}
```

- 触发源：任一连接的 `ui_set`、§5.2 失联归零、服务端脚本自改。合并：一个 ticker 节拍一次（同 widget 取最后值）。
- 老客户端忽略规则同 §2.1【评审点 R1】。发起者自身也会收到自己的 ui_sync——客户端** MUST **按 ack+ui_sync 双通道对账（幂等）。
- 回流后重连/迟到连接：**不需要专门协议**——重发连接序（scene→ui 全树带真值）天然完成校准（Q3 的「不一致窗口 ≤1 帧」由 ui 全量声明 + ui_sync 节拍广播闭合，见 §5.2）。

### 3.5 错误码增量

`E_LOCKED`（新，§5.3 控制租约冲突专用）；其余复用 `E_ARGS / E_NAME / E_CAPABILITY / E_CMD_FAILED / E_JSON`。
`status` ack 与 `/health` 增加只读字段：`ui_revision`、`widgets_active`（被持有值的组件数）、`locks`（§5.3 租约表摘要）——**不消费 events**（§3 status 纪律延伸）。

## 4. `watch_cam` / `unwatch_cam`（上行第 10/11 条）+ `cam` 帧（bin 变体首例）

> §8「二进制 bin 帧变体」的**首个具体化**：仅限 cam 流。state/scene 仍 JSON 不动。
> **分批注记（对齐许清楚 0-C 正式稿 6c589aa 产品拍板）**：首发走「零成本视角档」（前端切相机视角渲染，
> 本确不依赖本节），watch_cam 列第二批——**协议一次定稿、交付分两批**：本节字段表随 v0.2 一并冻结，
> 避免第二批再开一轮协议评审；排期上服务端实现可与 §2/§3 拆离。

### 4.1 命令与 ack

```json
{"type": "cmd", "cmd": "watch_cam", "id": 43,
 "camera": "arm/wrist_cam", "fps": 15, "width": 320, "height": 240, "format": "rgb888"}
```
```json
{"type": "ack", "id": 43, "cmd": "watch_cam", "ok": true,
 "stream": 1, "camera": "arm/wrist_cam", "fps": 15, "width": 320, "height": 240,
 "format": "rgb888", "note": "frames via WS binary; stop with unwatch_cam"}
```

- `camera` 不在 `scene.sensors`/`scene.assets[].cameras` 声明面 → `E_NAME` + `available`（复用既有相机枚举，如 so101 `arm/wrist_cam`）。
- `fps` ∈ 1..30、`width×height` ∈ [16..640]×[16..480]、`format` ∈ {`rgb888`}（`l8`/`jpeg` 留位，收到 → `E_ARGS`）；**越界 → `E_ARGS` 拒绝，不 clamp**——带宽是安全参数，静默降级违「被拒不生效」纪律（set_rate 同族）。
- `stream`：整数流 id（服务端分配，单调）；`unwatch_cam {stream}` 或连接关闭即停。**未知 stream → `E_NAME`+available**。
- 简单性裁决：**每连接每相机一路**（重复 watch 同相机 → 返回同一 `stream` 不建第二路）；全局 `max_streams`（服务构造参数，默认 4）超限 → `E_ARGS` 明确拒绝。多路同屏成本见 §4.4。

### 4.2 `cam` 帧线格式（WS binary message）

```
[magic 4B "LCAM"][ver u8=1][stream u16 BE][frame_seq u32 BE][w u16][h u16][fmt u8][pixels w*h*3]
```
- 16 字节定长头 + 裸 RGB（行主序、无对齐填充）；JS 侧 `DataView`、Python 侧 `struct`，**零新依赖**。
- `frame_seq`：**每流独立单调**（0 起），与 `state.seq` 无关——cam 是旁路媒体流，不参与物理对账；**允许跳号不允许回退**（§5 丢帧纪律同型，丢帧=合法 gap，永不重排/重发）。
- 渲染节拍：服务端在 ticker 内按 `fps` 抽帧渲染（1.9ms/帧实测余量充足）；**渲染失败/相机被遮挡不报错**，下一节拍重试；连续 3 节拍失败 → 该流自动 unwatch + 一次性 `events` `kind:"custom"` `payload:{reason:"cam_stream_failed", stream}`（**不逐帧**，洪水禁令同 clamp 纪律）。

### 4.3 背压与降级（诚实条款）

- cam 帧进 §5 慢客户端面：socket 打满时 cam 帧**优先丢**（最新帧优先原则），`scene/state/ack/ui` 永不丢；alpha 沿用现同步发送，**记 M2 有界队列扩单**（与既有 state 队列待办合并）。
- 带宽表（回环参考，非承诺）：320×240@15fps ≈ 3.3 MB/s；640×480@30 ≈ 26 MB/s。老板环境回环演示 15fps/320×240 档足够，**页面默认参数按此定**。

### 4.4 部署边界（进 §6 红线的联动条款）

图传（含任意 WS 流）仅承诺回环拓扑。serve 反代/公网部署的鉴权/带宽/TLS 均**不在本契约范围**（§6.6 诚实声明延伸）；PRD 对外口径：「本地起服，同机演示」。

## 5. 时序增补（新章节，编号并入主契约 §5）

### 5.2 应用层活性判定（断流两档，Q2/问8 协议化）

**动机（实测）**：WS 协议层 `ping_interval=20s/timeout=20s`（live.py 现配）→ 异常断连（拔网线/半开）服务端发现窗 ≈40s；摇杆推着时失联，电机最多再走 ~40s。**协议层 ping 管 TCP 死活，应用层判定管控制安全**，两档职责分开：

1. **持有集 hold-set**：连接 c 对 widget w 的最后有效 `ui_set` 若 value ≠ 确定态（number 0 / false / 零向量）且 `on_disconnect ≠ ignore`，记 (c,w) 为持有。**action 类不持有**。
2. **活性证据**：服务端记每连接 `last_uplink_ts`——收到**任何**合法上行帧（cmd/心跳 status）即刷新。前端契约心跳 `heartbeatMs=1000`（live-link 现配）为发送侧依据。
3. **失联判定**：`now − last_uplink_ts > ui_liveness_timeout`（服务构造参数，**默认 3.0s**，1..30 可调）且存在该连接持有集 → 执行：逐持有 widget 按 `on_disconnect` 处置（`zero`→写确定态并广播 ui_sync；`hold`→保留真值），并一次性 events `kind:"custom"` `payload:{reason:"ui_owner_lost", widget}`（**每 widget 每次失联最多一条**）。
4. **正常关闭（WS close/`unwatch`）**：close 帧即时到达，同 3 处置**不等超时**（≤1 帧窗）。
5. 对外判据两档（许正稿引用口径）：**正常关闭 ≤1 推帧节拍；异常断连 ≤ ui_liveness_timeout + 1 节拍（默认口径 ≤4s）**。「≤1s」只对档①成立，档②以本参数为承诺面（S4：测哪档写哪档，不许混用）。

### 5.3 控制租约（drag lock 定稿细则）

**抽象**：`lease_key` = 独占资源名。v0.2 定义两类：`drag:<body名>`（运行中搬物，波次 0-C 后续命令 `drag_start/drag_end` 落地时启用——**本提案只定锁语义，drag 命令面随实现补 §3 表**，评审点 R3）；预留 `ctrl:<robot名>`（若未来 ctrl 直写需要独占，默认**不启用**——ui 全局真值 + 最后写者赢，V2-a 不加锁）。

裁决细则：
1. **取得**：首个对 `drag:<body>` 发 `drag_start` 的连接得租约（服务端无主即授，**无排队队列**——V2-a 不做仲裁排队）。
2. **冲突**：他人对同 key `drag_start` → `ok:false` + **`E_LOCKED`**（新码）+ `error.body`=body 名；**不透露持有者身份**（无鉴权环境无「是谁」的可信概念，只回「被占用」）。
3. **释放**：显式 `drag_end`；连接 close（正常）即时释放；异常失联走 §5.2 判定窗（同一超时参数）；释放时 **weld 解除、物体停留最后位置，不回滚不传送**（物理一致性：无 teleport）。
4. **reset**：清空全部租约与持有集（与 §4 reset 语义并列入 §4 增补句；`paused/rate` 不清的既有裁决不变）。
5. 单连接场景：**全部条款不可观测**（无竞争者），beta 行为零影响——红线 1 的自然推论。
6. 同连接重复 `drag_start` 同 key：幂等成功（重取即刷新）；同连接对不同 body 并发持有：**允许**（多指拖拽不封死，成本=等比 weld 数）。

## 6. 验收锚点（提案态全部 ⏳，实现后按主契约风格回填证据）

| # | 锚点 | 状态 |
|---|---|---|
| U1 | 连接序 scene→ui→state；`ui_revision` 初值 1；无注册时不发 `ui` 老会话零感知 | ⏳ 待实现 |
| U2 | 未声明 widget → `E_NAME`+available；NaN/类型不符 → `E_ARGS` 且真值不变（对账 `status.widgets_active`） | ⏳ |
| U3 | **释放不吞**：连发 200×true 尾随 1×false → N 条 ack、引擎终值 false、events 零新增（洪水禁令回归） | ⏳ |
| U4 | 超域：请求 7.5/bounds 6 → ack value=6.0、**无 event**、后续 ctrl 读回 6.0（API-033 双端一致口径延伸） | ⏳ |
| U5 | 合并：单节拍内同 widget 3 连发 → 引擎只经历终值（探针计数 bind 写次数），ack 恰 3 条 | ⏳ |
| U6 | 断连两档：正常 close → ≤1 节拍 ui_sync 归零；**半开 socket（停发上行不断 TCP）→ ≤3+1 节拍归零 + ui_owner_lost 恰 1 条** | ⏳（本条是 3s 判定唯一有效测法：必须测半开，不能只测 close） |
| U7 | cam：watch→ack stream 号→二进制帧头 16B 解析 magic/ver/seq 正确；unwatch 后帧立停；重复 watch 同相机返回同 stream | ⏳ |
| U8 | cam 参数越界（fps 31 / 641×481 / l8）→ `E_ARGS` 被拒不生效 | ⏳ |
| U9 | 租约：A drag_start → B 同 key → `E_LOCKED`；A close → B 再 start 成功；reset 清锁 | ⏳ |
| U10 | **回归红线**：本特性合入后 verify_live 既有 32 项基础不改写全绿 + `test_live_server` 全量绿；新客户端不订阅 ui/cam 时流量与 beta 逐字节一致（`ui`/`ui_sync`/`cam` 仅在声明存在/请求后出现） | ⏳ 准入条件 |
| U11 | joystick 双目标（§2.5）：x/y **各自独立过钳制域**（一轴超域另一轴正常，钳各自）；ack `applied` 平铺两目标；失联 `zero` 两轴**同时**归零无半轴态；缺 `y_ctrl` 声明 → `E_ARGS` 拒注册（错误面带 available） | ⏳ |
| U12 | **上行兼容对称面**（随 R1 关闭新增，归艾服务端消费实测）：老前端发未知 `cmd` 名 / 已知 cmd 带未知字段 → 服务端回 `E_CMD_UNKNOWN`/`E_ARGS` **且不断线不误伤会话**（与钱 95cdfdb 下行「忽略不吞连接」对偶：下行宽容在前端、上行宽容在服务端）| ⏳ 艾 |

## 7. 开放评审点（不装完满，逐点求意见）

| # | 问题 | CTO 倾向 | 评审人 |
|---|---|---|---|
| R1 | ~~未知 type 行为待实测~~ **已实测关闭（钱端方 95cdfdb）**：老前端对未知 type=纯忽略/不断线/后续帧继续处理（两层实测：WSMessageSource 直连+playwright 实页，六类危险样本全过）→ `ui`/`ui_sync` **无条件下发成立，`?caps=ui1` 回退案不启用**。三条边界随批注记：①「忽略≠能消费」——未来「老端不消费即语义破裂」的增量帧必须显式协商，本结论只豁免「允许忽略」族；②?caps= 机制对必须消费类不废弃；③上行兼容面（老前端发新 cmd 的服务端拒法）列 U 组对称实测（艾消费面） | 关闭 |
| R2 | `bind.action` 枚举是否够 V2-a（现：preset/pause/resume/reset） | 先冻 4 个，缺了评审扩集 | 许清楚（产品形态） |
| R3 | drag_start/drag_end 命令面（目标选取=body 名 vs 位姿射线拾取）随实现批定还是本稿一并定 | **随实现批**（本稿只冻锁语义，避免拿未验语义冻结协议） | 艾皮安（mocap 参数校准同步） |
| R4 | `ui_liveness_timeout` 是否进 `/health` 回显（客户端展示「失联宽限」配置） | 进（§5.1 回显纪律同族） | 艾皮安 |
| R5 | ~~V2-a 不做组合绑定~~ **已裁关闭（许 P1 评审吸收，§2.5）**：定 `x_ctrl`/`y_ctrl` 双目标（仅 joystick），一杆同控两轴成立；N 路混控仍不做留后批 | 定稿 §2.5 | 钱端方/许 |
| R6 | 键盘 `key` kind 是否需要「焦点归属」（页面多面板时按键发给谁） | 前端职责（协议无感——`key` 上行就是 boolean `ui_set`，服务端不感知焦点，许 P3 判断**确认成立**）。PRD 用户口径采纳「按键仅在遥控器面板聚焦时生效，打字时键盘属于编辑器」；协议面唯一挂钩：**widget 是否注册由服务端定，聚焦路由纯前端**——QA 判据「编辑器打字期间零位移」不触协议，可挂钱的前端验收组 | 许 |
| R2b | 无人机「急停」语义（许追问）：`preset(key="estop")` **承载不了**——preset=`Robot.reset(key)` 命名 keyframe **位姿恢复**，急停是「作用力归零」（真机=断电摔）。裁：V2-a **不扩枚举**（四冻维持），产品文案避用「急停」改「暂停」（许已给此退路，取退路）；真急停（ctrl 归零 action）列 V2-b 扩集候选首位——若演示日学生真需要「松手即坠」拟真，届时一条 action 增量半天级 | 不扩，文案绕行 | 许/队 lead 知悉 |

## 8. 与既有文档的引用关系

- 主契约：本稿 §2–§4 → 并入后成主契约 §2.3/§2.4（新下行）、§3 表第 9–11 行、§5.2/§5.3；§8 留位清单同步勾销「bin 帧变体」中 cam 部分（state bin 仍留位）。
- 评估单 819c619：问1 骨架字段表 → 本稿定稿；问8 Q1–Q7 口径 → §3.2/§3.3/§3.4/§5.2/§6 U6/U10。
- 许草案 30b6d51：§3 判据表引用本稿锚点编号 U1–U10 作技术可测口径（其「≤1s」占位按 §5.2 第 5 条两档化）。
- 波次 0-C 拆单时：本稿 = 协议附件；实现拆单 = 艾皮安（服务端）+ 钱端方（前端）各自对照 U 组锚点交证据。

—— 高见远（提案稿，评审通过前不得当已生效契约引用；接口即承诺，所以没跑过的全标 ⏳）
