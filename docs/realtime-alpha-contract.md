# 实时交互通道契约（ARCH-RT-001 v0.1.4-alpha）

- 编制：研发与架构部 · 高见远（总架构师）
- 日期：2026-12-30（v0.1.3 修订同日；v0.1.4 修订 2026-12-31）
- 状态：**alpha（契约先于实现）**——艾皮安（`lulusim/live.py`）与钱端方（前端 WS 消费面）
  按本同一份文件实现；**技术路线（是否入 M1 出口）待老板拍板**
- 依据：ARCH-SNAP-001 v1.0-frozen（scene/state 消息）、ARCH-M1-001 §5/§4 决策 4
  （WS 开发期 / pywebview 桥打包期，传输抽象层）、艾皮安交付 `fc83741`（A1 推帧 + A2 控制上行）
  / `93d72ad`（两条 P0 安全红线）、钱端方 `52faf7b`（前端 WS 消费面 alpha）
- **v0.1.3 变更（paused/rate 作用域裁决 + 客户端状态校准义务，钱端方 `1619a4e` 联调发现提案）**：
  ①新增 **§5.1**：`paused` / `rate` 定死为**服务进程级全局态**（跨连接、跨会话保留；连接断开/新建
  不改变；无客户端时保留且 `/health` 如实回显）——采纳钱端方 A 案（实现零改动，物理只有一个 Sim）；
  B 案（每连接独立暂停）判为语义含混且成本高，**留 v0.2 再议，alpha 不做**；
  ②新增客户端 MUST：新连接**不得假定「已连接=运行中」**，必须以 `status` ack 或 `/health` 回显的
  `paused`/`rate` 校准 UI（钱端方 `1619a4e` 已就位：`LiveLink.serverPaused/serverRate` + UI 校准）；
  ③C 款**并入②**：paused 期间服务端**不推 state 帧**维持原状（§5「paused 态不发 state」不变），
  客户端靠心跳 `status` ack 显示即可，**禁止把「无 state 流」渲染成断线/故障**；不引入服务端
  「暂停期 1Hz 帧」（多客户端下是观感噪声，且与「不发 state」既有锚点冲突）；
  ④§7 补 G 组锚点（serve `--with-live` 一条命令 + preset 注册表 + 暂停残留校准，钱端方 31 项实测）。
- **v0.1.4 变更（API-033 终裁① 落契约，艾皮安执行文档义务）**：
  §2.2 `set_ctrl` ack 行新增 **ctrl clamp 显式例外**——超域截断不产生 event（与
  gravcomp 例外并列的第二条契约级静默口径），可观测证据 = ack 生效值 vs 请求值差值
  + `state.ctrl`/`get_ctrl()` 双端读回；服务端禁止加逐帧 clamp 告警（事件洪水风险），
  统一 `ctrl_clamped` warning 记 V1.1。实现侧锚点：`test_quad_thrust_clamp_observable`
  （ai-pian 7b98dd5，超程步进 events 恒 0 + 活通道反证）。
- **v0.1.2 变更（P0 关闭 + 上行 schema 定稿 + revision 口径裁决）**：
  ①两条 P0 安全红线由 `93d72ad` 实现并实测通过，§1/§6/§7 状态由「须改」改为「已过」；
  ②新增 **§3.1 上行 schema 定稿**——`cmd`→`ack` 的线上形态（wire-level）正式入契约并冻结，
  供 M2 前端对齐（此前 §2.2/§3 只给了字段表，机器校验口径未写死）；
  ③`revision` 口径裁决**以协议 v1.0.1 为准（初值 1、恒 ≥1）**，消费端 `>=0` 放宽须改回，
  §9 该遗留项就此关闭（前端改动由钱端方下一条提交执行，见 §9）；
  ④§7 补前端侧锚点（`52faf7b` 实测 26 项真机 + 11 项 node 单测）。
- **v0.1.1 变更（对齐艾皮安 fc83741 已交付实现，避免返工）**：
  ①上行信封定稿为 `{"type":"cmd","cmd":…,"id":…}`（与场景/状态消息的 `type` 判别一致）；
  ②错误码定稿按实现：`E_ARGS / E_CMD_UNKNOWN / E_NAME / E_CAPABILITY / E_CMD_FAILED / E_JSON`；
  ③`set_rate` 语义定稿为**仿真倍速 rate**（0.05–64），帧率 `hz` 归构造参数/CLI（1–240），
  不在 alpha 命令集；④`step` 不改变 paused 状态（paused 时照常单步并回 1 帧）；
  ⑤`reset` 的回合断点以 `ack`（`cmd:"reset"`, `sim_time:0`）为权威信号，**不强制**在 events 里插
  `custom` 事件（实施成本与前端收益不划算；若前端要断轴，读 ack 即可）——契约 §4.4 由「必须」
  降为「可选」；⑥`step.n` 上限 1–10000（实现值）、多客户端允许（同帧广播，不各自步进）。
- 纪律：**scene/state 两个消息的 schema 一个字不改**（v1.0-frozen，`version` 保持 1）；
  本契约只定义**新增的消息类型 + 控制通道**，且这些消息**永不进 `.simrec`**。

---

## 0. 与快照协议（v1.0-frozen）的关系（裁决）

1. **下行 scene/state 原样复用**：`scene = sim.scene_message()`、
   `state = sim.snapshot_with_diagnostics()`（含 `engine_tick_ms`，协议可选字段）。
   即「实时流 = 录制流的同一份消息」，不另造字段。
2. **上行命令 + `ack` 是新增消息类型**，属 **additive 扩展**（新 `type` 值）：
   - 已核实现状：钱端方 `spike/snap-adapter/src/protocol.mjs` 的 `WSMessageSource` 分发是
     `if (type==='scene') … else if (type==='state') …`、**无 else 抛错** → `ack` 会被静默忽略、不会崩；
     而 `.simrec` 解析器对未知 type 抛 `E_MSG_TYPE`（protocol.mjs:226）
     → **`ack`、上行命令、任何控制回执绝不得写入 `.simrec`**（录制器只写 scene/state）。
   - 因不改 scene/state 结构，**协议 `version` 不升**（仍 1）；实时通道自带标识：
     `/health` 的返回里含 `"commands"` 列表（等价于「本通道能力清单」，前端可据此探测）。
3. 协议文档 §2 头已加指针指到本文件（main `820ef04`）。

## 1. 传输与端点

| 项 | 值 |
|---|---|
| WebSocket | `ws://127.0.0.1:8675/ws` |
| 健康检查 | `HTTP GET /health` → JSON `{ok, engine, engine_version, paused, rate, hz, seq, sim_time, revision, clients, commands}` |
| 资产托管 | 由前端侧的静态服务器/桥提供：`scene.assets[].meshes[].url` = `glb/<短名>.glb`（a5 转换器产物目录） |

- **只绑 127.0.0.1（安全红线，P0）**：`--host` 只允许回环（`127.0.0.1` / `::1` / `localhost`），
  非回环值必须**启动即报错退出**（不接受 `0.0.0.0`）。理由：本机 WS 无鉴权时可被同局域网任意主机
  发 `set_ctrl` 控制仿真。**状态：已过 —— `93d72ad` 实现（`LOOPBACK_HOSTS` 构造即 `ValueError`、
  `start()` 二次校验防属性被改、CLI `--host 0.0.0.0` 打「拒绝启动」返回码 2 且不 bind 不建 Sim；
  单测 `test_non_loopback_host_rejected_at_construction` / `..._at_start_even_if_mutated` /
  `test_loopback_hosts_accepted` / `test_cli_rejects_non_loopback_host`）。**
- **Origin 白名单（安全红线，P0）**：无 `Origin` 头（CLI/脚本客户端）放行；浏览器 `Origin` 必须命中白名单，
  默认 `http://127.0.0.1:*`（本机任意端口）+ `null`? 否——**只放行 `http://127.0.0.1:<port>` /
  `http://localhost:<port>`**，可用 `--allow-origin` 追加；否则 HTTP 403 / WS 拒握手，close code 1008。
  理由同上：无白名单时任意网页可连 `127.0.0.1:8675` 控制本机仿真。
  **状态：已过 —— `93d72ad` 在 WS 握手期（`_process_request`）校验：无 Origin / 空串放行；
  `http(s)://<回环主机>[:任意端口]` 放行（`127.0.0.1` / `localhost` / `::1`）；带 userinfo/路径/
  查询/fragment 的畸形 Origin 拒；外站与 `Origin: null` 拒；不命中 → **HTTP 403**（body
  `{"ok":false,"error":"E_ORIGIN",...}`，不进 handler、`clients` 仍 0）；`allow_origins=` /
  `--allow-origin` 精确匹配追加；`/health` 不受 Origin 限制。** 实现选 403（握手期拒），契约原
  口径「403 或 1008 二选一」就此定稿为**403**。
- `--token`（可选，默认关，alpha 留位）：启用时首条上行须 `{"type":"cmd","cmd":"hello","id":…,"token":"…"}`。
- **多客户端**：允许；同一帧（同一 seq）广播给所有连接，**不各自步进**（fc83741 已实现）。
- 连接建立后**首两条下行消息**：`scene`（原样，含 assets 全量覆盖）→ 1 帧**当前 state 缓存**
  （即使 paused 也给 1 帧，让视口先有画面）。

## 2. 下行消息（仅这三类）

### 2.1 `scene` / `state`
- 与 ARCH-SNAP-001 v1.0-frozen 完全一致（§2.1 / §2.2）。`revision` ≥1 整数（协议 v1.0.1 澄清）。
- 硬要求：
  - `state.seq` **严格递增、不回退不重复**——跨 `reset`、跨客户端重连都不重置（见 §4）。
  - `state.events` 必须随帧带出（`read_state()` 读取即清空，是唯一 events 出口）。
  - `/health`、`status` 命令等**任何诊断路径都不得调用 `sim.snapshot()/snapshot_with_diagnostics()`**
    ——实测两者都经 `read_state()` 把 `sess.events` 取走清空，会让告警凭空消失。
    （fc83741 的 `health()` 读的是缓存 `_frame`，不动 events——实测 20 次 status 后 events 仍 234 条
    全送达，合规。）
  - 首帧 `engine_tick_ms` 可能为 None → **省略该可选字段**（前端 `validateState` 对 null 判 `E_TICK`；
    fc83741 已处理）。

### 2.2 `ack`（每条命令恰好一条回执）

```json
{"type": "ack", "id": 17, "cmd": "set_ctrl", "ok": true,
 "robot": "arm", "applied": ["shoulder_pan"], "ctrl": {"shoulder_pan": 0.3, "...": 0.0}}
```

```json
{"type": "ack", "id": 18, "cmd": "set_ctrl", "ok": false,
 "error": {"code": "E_NAME", "message": "查无mjtObj.mjOBJ_ACTUATOR 'arm/nope'",
           "available": ["arm/elbow_flex", "arm/gripper", "arm/shoulder_lift",
                         "arm/shoulder_pan", "arm/wrist_flex", "arm/wrist_roll"]}}
```

- `id`：客户端在 `cmd` 消息里带（整数，**客户端必须带**），服务端原样回显；缺 `id` 时回 `id: null`（不报错）。
- **成功字段平铺在 ack 顶层**（不包 `data` 子对象）——按实现口径：
  - `pause` → `{"paused": true}`；`resume` → `{"paused": false}`
  - `step` → `{"steps": n, "seq": …, "sim_time": …}`
  - `reset` → `{"scope": "scene", "seq": …, "sim_time": 0.0, "note": …}` ← **前端据此清曲线/断轴**
  - `set_rate` → `{"rate": r}`
  - `set_ctrl` → `{"robot", "applied": [名字...], "ctrl": {执行器: 生效值}}`
    - **ctrl clamp 显式例外（API-033 终裁①）**：`ctrlrange` 超域请求被引擎静默截断，
      **不产生 event、不升协议 version**——与 gravcomp 例外（ARCH-GRAV-001）并列的
      第二条契约级静默口径。可观测证据 = ack `ctrl` 回显**生效值**与请求值的差值
      （客户端对账用 `state.ctrl` / `get_ctrl()` 读回，双端一致为硬要求）；
      服务端不得为 clamp 加逐帧告警（外环 125Hz × 饱和执行器 = 事件洪水，
      bounds 1500+ 条实证同型；quad 单测 `test_quad_thrust_clamp_observable`
      已锁死「超程步进 events 恒 0」+ 活通道反证）。统一 `ctrl_clamped` warning
      评估记 V1.1。
  - `set_wheels` → `{"car", "wl", "wr"}`
  - `status` → 同 `/health`（去掉 `ok`）
- `error.code` 稳定枚举（**客户端按 code 分支，不解析 message**）：

| code | 含义 | 触发例 |
|---|---|---|
| `E_ARGS` | 参数非法（缺字段/类型错/越界/上行信封不合格式） | `step{n:0}`、`n=1.5`、`type!="cmd"`、`rate=999` |
| `E_CMD_UNKNOWN` | cmd 不在命令表；**错误对象带 `available`** | `cmd:"set_option"`（留位未实现）→ 明确拒绝 |
| `E_NAME` | 按名寻址不到；**错误对象带 `available`** | 未知 robot / actuator / car |
| `E_CAPABILITY` | 该引擎不支持此命令（`CapabilityError`） | MuJoCo 上 `set_wheels` |
| `E_CMD_FAILED` | 命令执行期其它平台异常（`LulusimError` 等） | 会话内部错误 |
| `E_JSON` | 上行不是合法 JSON 对象 | 坏 JSON（连接不杀） |

- **禁止静默 no-op**：不支持/未实现/参数不合法 → `ok:false` + 对应 code。
- 注：`set_ctrl` 在 SimpleCore 上目前先撞 `sim.robot(name)` → 回报 `E_NAME`（`available: []`）
  而非 `E_CAPABILITY`——两码语义都可接受（前端只展示 message + available），不强制改。

## 3. 上行命令（alpha 集，8 条）

信封：`{"type": "cmd", "cmd": "<name>", "id": <int>, …args}`。

| cmd | args | 语义 | 硬性约定 |
|---|---|---|---|
| `pause` | — | 暂停推进；**不发 state 但连接保持** | ack 后不再有新 state 帧 |
| `resume` | — | 恢复推进 | 下一 ticker 节拍起恢复发帧 |
| `step` | `{"n": int}` 1..10000 | 推进 n 个**物理步**后推 **1 帧 state** | **不改变 paused 状态**（paused 时照常单步回帧）；`n` 非整数或越界 → `E_ARGS` |
| `reset` | — | 见 §4 | 幂等；ack 带 `scope:"scene"`, `sim_time:0.0`, `seq`（严格 > 前值） |
| `set_rate` | `{"rate": number}` 0.05..64 | **仿真倍速**（仿真秒/墙钟秒）；默认 1.0 | 不改变物理步长 dt；越界 → `E_ARGS` 且**被拒不生效** |
| `set_ctrl` | `{"robot": str, "target": {actuator短名: 数值}}` | **仅 MuJoCo**（SimpleCore → `E_NAME`/`E_CAPABILITY`） | 未知执行器 → `E_NAME`+`available`；非数值（NaN/Inf/None/str）→ `E_ARGS` 且 ctrl 不被污染；超 ctrlrange → **clamp**（与 `robot.set_ctrl` 同行为，ack 的 `ctrl` 回读生效值）|
| `set_wheels` | `{"car": str, "wl": float, "wr": float}` | **仅 SimpleCore**（MuJoCo → `E_CAPABILITY`） | 超限 → clamp（`max_wheel_speed`）|
| `status` | — | 查会话态（只读，**绝不消费 events**） | 返回 `paused/rate/hz/seq/sim_time/engine/revision/clients/commands` |

- **留位不实现**（收到必须回 `E_CMD_UNKNOWN`，不得忽略）：`set_option`（b6/B14）、`run_script`（M2）、
  `set_hz`（改帧率，M2）、`save_state`/`load_state`（D-02）。
- 帧率 `hz`（1..240）是**服务构造参数/CLI 选项**（`--hz`），非命令；倍速是 `set_rate`。
- 未知字段不做宽容校验（不静默丢弃语义）。

### 3.1 上行 schema 定稿（wire-level，v0.1.2 裁决：**入契约并冻结**）

> 裁决（2026-12-30）：**上行 `cmd` → `ack` 的线上形态写进本契约并冻结**，供 M2 前端与后续
> 客户端（含 pywebview 桥）对齐。理由：§2.2/§3 只给了**字段清单**，未写死信封/必填/缺省/
> 错误对象形态；`52faf7b` 前端联调已暴露出「心跳 ping 被当 `E_ARGS`」这类**信封级**歧义
> （约定：**不得发明未注册的 cmd 名**，心跳用 `status` + `id` 回显算 RTT）。冻结 6 条线
> 格式规则，避免两个客户端各自解释。

**请求（客户端 → 服务）**

```json
{"type": "cmd", "cmd": "<命令名>", "id": 17, "arg1": ...}
```

| 规则 | 值 |
|---|---|
| 信封判别 | 顶层 `type` **必须** `"cmd"`；否则 `E_ARGS`（含 `type` 缺失） |
| `cmd` | 必须为**字符串**且在下表命令集内；不认识的 cmd 名 → `E_CMD_UNKNOWN`（带 `available` 全 8 条） |
| `id` | 整数（客户端 SHOULD 带）；缺省/非整数 → 原样回显 `null`（不报错）；**服务端不校验唯一性** |
| 未知字段 | **不宽容丢弃**：参数级未知键在 `set_ctrl.target` 里按 `E_NAME`（按名寻址不到）报；其它命令的未知参数当前忽略（alpha 口径，P2 收紧） |
| 大小写 | `cmd` **区分大小写**（`"Pause"` → `E_CMD_UNKNOWN`） |
| 非 JSON / 非对象 | `E_JSON`（`cmd:"null"`, `id:null`），连接不断 |

**响应（服务 → 客户端）：每条 `cmd` 恰好一条 `ack`**

```json
{"type": "ack", "cmd": "<回显，非法时为原值或 null>", "id": <回显或 null>, "ok": true, ...成功字段平铺}
{"type": "ack", "cmd": "...", "id": ..., "ok": false,
 "error": {"code": "E_ARGS|E_CMD_UNKNOWN|E_NAME|E_CAPABILITY|E_CMD_FAILED|E_JSON|E_ORIGIN",
           "message": "<可读文本，仅展示用>", "available": [...]}}
```

| 规则 | 值 |
|---|---|
| 判别 | `type` 恒 `"ack"`（**新 `type` 值**，属 additive；`.simrec` 永不写） |
| 成功字段 | **平铺在 ack 顶层**，不包 `data` 子对象（§2.2 逐条列出） |
| `error.code` | **6 个 alpha 码 + `E_ORIGIN` 握手期码** = 7 个冻结枚举；**客户端按 `code` 分支，不解析 `message`**；未知 code 必须按失败处理（前向兼容） |
| `available` | 仅 `E_CMD_UNKNOWN` / `E_NAME` 必带（字符串数组，可为空 `[]`）；其它码省略 |
| 顺序 | 该命令若触发帧广播 → **`ack` 先发、`state` 后到**（客户端读序 ack → state，用 ack 的 `seq` 对帧） |
| 多客户端 | `ack` **只回给发命令的那个连接**；帧广播给全部连接（§5） |
| 慢客户端 | `ack` 与 `scene` **永不丢**；丢的只可能是 `state` 帧（P2 队列化，§5） |

**`E_ORIGIN` 归属说明**：该码只出现在 **WS 握手期 HTTP 403 响应体**（`{"ok":false,"error":"E_ORIGIN",...}`），
**不是** `ack` 信封里的 `error.code`；客户端拿到 403 时连接压根没建起来（`onClose` 不触发、`onError` 走连接错误）。
前端据此提示「被拒来源」而不是「命令失败」。

**命令集冻结边界**：alpha 8 条（`pause/resume/step/reset/set_rate/set_ctrl/set_wheels/status`）；
§3 末尾列的留位命令（`set_option/run_script/set_hz/save_state/load_state`）**收到必须回 `E_CMD_UNKNOWN`**。
新增命令属**契约升版**（v0.2+），须先改本文件再落码。

## 4. `reset` 语义（裁决）

**唯一定义**：`reset` = 回到 `Sim(scene)` **构造完成那一刻的状态**：
所有实体位姿/关节 qpos·qvel·ctrl 回初始值 + 仿真时钟归零 + 未读 events 丢弃；
**`seq` 不归零、保持严格单调**（reset 在实现上占 1 个 seq 号——`seq` 是丢帧检测与回放定位的时钟，
不能被打乱）。

逐条硬性：

1. **MuJoCo 复位基准必须是「含 warmstart 的完整积分态」**（`mjSTATE_INTEGRATION` 口径）：
   艾皮安实现用 `migrate.capture_state`（按名 qpos/qvel/ctrl/time）+ 新建 `MjData` + 按名回写 + `mj_forward`。
   **我 2026-12-30 实测（main 合并态，fc83741 隔离 worktree）**：`Sim(preset_scene("so101"))` 跑 200 步 →
   `sim.reset()` → 重放同 ctrl 200 步，**qpos 与「新建 Sim 跑同 200 步」逐位相等（maxdiff 0.0）**，
   `sim_time` 也归 0、`seq` 为 201（200 步 + reset 占 1）。**该口径成立，验收通过。**
   禁止 `mjSTATE_FULLPHYSICS` 单独当基准（无 warmstart 会续跑分叉，D-02 阶段一实测 ~6.9e-11）。
2. **SimpleCore**：逐字段回写 car/FreeBody 位姿与速度（**不重建对象**，否则灰度传感器持旧引用）、
   `_cmd` 清空、`world.time=0`、灰度噪声 rng 重置到初始种子、events 清空——fc83741 已按此实现。
3. **不得用 `robot.reset("home")` 冒充整场景 reset**：那是 API-025 命名 keyframe 复位（只写本机 prefix 段），
   另一语义。`reset` 命令 = 整场景（all entities）。
4. **时间轴断点信号 = `reset` 的 ack**（`cmd:"reset"`, `scope:"scene"`, `sim_time:0.0`）。
   前端收到该 ack 时必须自行清曲线/断轴（实时通道不校验 `sim_time` 单调，见 §4.5）；
   **不强制**在 events 插 `custom` 断点事件（可选增强，非契约要求）。
5. 事实核对：前端 `validateState` 对 `sim_time` 只要求「数是 ≥0」（protocol.mjs:133），
   **实时通道不校验时间单调**（`E_TIME_MONO` 只在 `.simrec` 解析器里）→ `sim_time` 归零在实时通道合法、
   不会让前端报错。但**同一录制文件内若出现 reset**，写入侧 `SimrecWriter` 会 `ValueError: sim_time 倒退`
   （实测）→ **录制中 reset 必须断轨换文件**（alpha 不带录制；后续加录制按「reset = 新文件」实现）。
6. **原子性**：reset 在服务端 `_lock` 内单条处理：完成才回 ack、才广播新帧。

## 5. 时序、背压与空转

- 每秒发 `hz` 帧 `state`（墙钟节拍）；物理步数 = 墙钟增量 × `rate` 累积成「仿真时间债」按 `physics_dt`
  取整数步（不切半步）；单帧步数有上限（名义 4 倍），卡顿后丢债不追帧雪暴（fc83741 实现口径）。
- **无客户端连接 → 仿真不推进**（认可；fc83741 已实现）；连上即使 paused 也先收 scene + 1 帧。
- **`ack` 先于该命令触发的帧广播**（客户端读到的顺序是 ack → state，用 ack 的 `seq` 对帧）——
  fc83741 已实现（`_post_broadcast` 在发 ack 之后才广播）。
- **paused 态**：不发 state；靠 WS 协议层 ping 保活（实现在 `ping_interval=20s`）。
- **慢客户端（P2 风险，alpha 不阻塞）**：fc83741 的广播是在 `_lock` 内持 `_send_lock` 同步 `conn.send`；
  若某连接 socket 缓冲区打满会阻塞 ticker 与其他客户端。alpha 单机演示可接受，**记入 M2 待办**：
  改有界发送队列 + 满则丢最旧 state 帧（`scene` 与 `ack` 永不丢）、被丢帧的 events 合并进下一帧。
- 丢帧造成的 `seq` 跳号是**合法 gap**（协议 §1.3：允许跳号不允许回退）。

### 5.1 `paused` / `rate` 作用域（v0.1.3 裁决）

1. **全局态（MUST）**：`paused` 与 `rate` 是**服务进程级全局状态**，跨连接、跨会话保留：
   任意连接的 `pause`/`resume`/`set_rate` 影响**所有**连接（含后来者）；连接断开**不隐式
   resume**、新连接**不重置** rate；无客户端时状态保留且 `/health` / `status` ack 如实回显
   （实测：`{"paused":true,…,"clients":0}`）。依据：服务端物理只有一个 `Sim`，「无客户端不推进」
   「多客户端同帧广播」本就是全局态设计的一部分；每连接独立暂停在单实例下只有「每连接不推帧」
   一种实现，是观感隔离不是控制隔离，语义含混——**拒绝（B 案留 v0.2 再议）**。
2. **客户端校准义务（MUST）**：客户端**不得假定「新连接 = 运行中」**。连接建立后必须以
   `status` ack（或 `/health`）回显的 `paused`/`rate` 为准校准 UI 文案与按钮态；UI 呈现
   「已连接」+ 画面静止 + 服务端 `paused=true` 时**不得**渲染为断线/故障。心跳周期发
   `status`（契约 §3 现成命令）即持续获得真值。
3. **paused 期间推流口径（不变 + 补句）**：服务端 paused 时**不发 `state` 帧**（§5 原条款维持）；
   不引入「暂停期低频心跳帧」（多客户端下为观感噪声，与 §7 锚点 2「paused 时靠 step 单步出帧」
   的组合语义冲突）。客户端展示暂停态靠第 2 条的 `status` ack 即可。
4. `step{n}` 在 paused 下照常单步出帧（v0.1.1 ④不变）；`reset` 不清 `paused`、不清 `rate`
   （只复位物理态——如实现与此不符按缺陷报，当前 fc83741 口径一致）。

## 6. 安全红线

1. **只绑回环**（P0）——**已过（`93d72ad`）**：host 仅 `127.0.0.1` / `::1` / `localhost`，
   构造 `ValueError`、`start()` 复校、CLI 返回码 2。
2. **Origin 白名单**（P0）——**已过（`93d72ad`）**：WS 握手期校验，外站/`null`/畸形 → HTTP 403 `E_ORIGIN`；
   无 Origin 头（脚本客户端）放行；回环源任意端口放行；`--allow-origin` 精确追加。
3. `set_ctrl`/`set_wheels` 数值入口校验 NaN/Inf/None（实现用 `_is_num` → `E_ARGS`，已做；
   实测 `robot.set_ctrl({"shoulder_pan": None})` 原生会抛 `TypeError`，接口层已拦）。
4. 异常隔离：单条命令异常 → 错误 ack，**连接不断、服务不崩**（`_on_message` 已兜）。
5. 每帧 JSON 体积：state 单帧 > 1MB 时 `/health` 给 `warn`（协议 §4 决策 1 预留 bin 变体，alpha 不做）。
6. **未做（诚实声明）**：无鉴权 token（`--token` 留位未实现，仅靠回环 + Origin 白名单）；无 TLS；
   Origin 白名单只防浏览器跨站，不防本机其它进程（同一台机器上的恶意程序本就可直接操作）。

## 7. 验收锚点（可机器验证）

**已在 fc83741 实测通过的部分**（我 2026-12-30 独立复跑）：

| # | 锚点 | 结果 |
|---|---|---|
| 1 | 首两条 = scene→state；`version==1`、`revision>=1`、`xfrc` 长=`7*bodies` | ✅ 实测 rev=1, xfrc 长度对 |
| 2 | `step{n:10}`（paused）→ ack `seq=10`，随后 1 帧 state `seq=10`；`step{n:0}` → `E_ARGS` | ✅（n=0 由测试覆盖） |
| 3 | `reset` → ack `ok, scope=scene, sim_time=0.0, seq=11 > 10`；随后帧 `sim_time=0.0` | ✅ 实测 |
| 4 | reset 后重放 200 步 == 新建 Sim 跑 200 步（逐位相等，maxdiff 0.0） | ✅ 实测 |
| 5 | 未知命令 `set_option` → `E_CMD_UNKNOWN` + `available` 8 条 | ✅ 实测 |
| 6 | `set_ctrl` 未知执行器 → `E_NAME` + `available`（6 个 `arm/*` 名） | ✅ 实测 |
| 7 | `status` / `/health` 不消耗 events：20 次 status 后事件仍全送达（234 条） | ✅ 实测 |
| 8 | MuJoCo 上 `set_wheels` → `E_CAPABILITY` | ✅ 实测 |
| 9 | 全量单测：`python -m pytest tests_lulusim` → **129 passed, 2 warnings**（`93d72ad` 合并态我重跑实测 20.07s） | ✅ 实测 |

**P0 两条 —— 已补并通过（`93d72ad`，2026-12-30）**：

| # | 锚点 | 结果 |
|---|---|---|
| A | `Origin: http://evil.example.com` 必须被拒（403/1008） | ✅ 已过：`test_bad_origin_rejected_with_403`（4 个坏 Origin → InvalidStatus 403、`clients` 仍 0）；`test_loopback_origin_accepted` / `test_no_origin_client_allowed` / `test_allow_origin_extra_is_exact_match` |
| B | `host="0.0.0.0"` 必须启动报错 | ✅ 已过：`test_non_loopback_host_rejected_at_construction` / `test_non_loopback_host_rejected_at_start_even_if_mutated` / `test_loopback_hosts_accepted` / `test_cli_rejects_non_loopback_host`（返回码 2） |
| C | 单测总量 | ✅ `tests_lulusim/test_live_server.py` 18 → **26** 例；全量 **129 passed** |

**G 组锚点（v0.1.3，§5.1 全局态 + 一条命令体验，钱端方 `1619a4e`）**：

| # | 锚点 | 结果 |
|---|---|---|
| G1 | `node serve.mjs --with-live` 一条命令：`/api/presets` 返回注册表（running、by=serve，不硬编码名单） | ✅ 钱端方实测（REAL_WS 31 项）；高见远复核见下 |
| G2 | `preset=so101` 页面连上、有可见几何、0 协议错 | ✅ 同上 |
| G3 | `preset=track` 无可见几何 → 占位 + 传感器灰度面板，不复流不误报断线 | ✅ 同上 |
| G4 | 全局暂停残留：页 A pause 后关闭，页 B 新连接 UI 按 status ack 校准显示「继续」而非假「运行中」 | ✅ 钱端方实测；实现见 `live-link.js serverPaused/serverRate` |
| G5 | serve 退出（SIGINT/SIGTERM/`/api/shutdown`）带走自拉子进程，无孤儿占端口 | ✅ 同上 |

**前端侧锚点（钱端方 `52faf7b`，已合 main `df46145`）**：

| # | 锚点 | 结果 |
|---|---|---|
| F1 | `spike/demo/verify_live.mjs` 真机 26 项（对真 `lulusim.live` 服务 + 无服务降级 mock） | ✅ 交付口径 26 PASS（钱端方实测，我复核单测与合并态回归） |
| F2 | `spike/demo/live/test_live.mjs` node 单测 11 项 | ✅ 我合并态实跑 **11 passed**（0 fail，8.8s） |
| F3 | `spike/snap-adapter/test/protocol.test.mjs` 既有 37 项回归 | ✅ 我合并态实跑 **37 passed**（0 fail） |

**P1 建议（不阻塞 alpha）**：慢客户端有界队列（§5）；`/health` 加 `"realtime":"realtime-alpha-1"` 标识；
`E_CAPABILITY` 在 SimpleCore `set_ctrl` 路径上先于 `E_NAME`（当前先撞 robot 名）。

## 8. 不在 alpha（留位，不得假装实现）

`set_option`（b6/B14 运行时改求解参数）· `run_script`（M2 任务脚本）· `set_hz` · 会话快照 `save_state/load_state`
（D-02；当前 lulusim 无对外保存/恢复状态 API）· 录制中 reset 断轨 · 完整鉴权 · 二进制 `bin` 帧变体。

## 9. 待老板拍板 / 依赖事项

- 实时交互是否进 **M1 alpha 出口**（本契约按「先做」准备；路线最终待老板拍板）。
- **`revision` 口径 — 已裁决关闭（v0.1.2，2026-12-30）**：**以协议 v1.0.1 为准：初值 1、取值恒 ≥1**
  （协议文本已随 main `882917e`；两引擎现行实现 `Handle.revision` 缺省 1、两个后端构造均传 `revision=1`，
  当前 main 唯一入库 `.simrec` 样本 `spike/demo/fixtures/grasp.simrec` 实测 `revision=1`，与口径一致）。
  处置：**消费端 `>=0` 放宽判为不合规，须改回 `>=1`**（钱端方 `71609ca` 引入、`verify_a3_samples.mjs`
  期望值与 `protocol.test.mjs` 的「revision=0 合法」一条同步改；由钱端方下一条提交执行，本节不代改代码）。
  同期旧产物 `out/m1a_simrec_samples/*.simrec`（revision=0）**作废为历史样本**，需用主线代码重出——
  重出后应自然得到 1，无需格式兼容。**结论：协议不改、实现不改、只改前端放宽的校验与期望值。**
- 前端待办（钱端方）——**已于 `52faf7b`（合 main `df46145`）交付**：`WSMessageSource` 增
  `onOpen/onClose/onAck/send/connected`，`ack` 不被当协议错（走 `onAck`）；`LiveLink` 把
  `ack.ok/error.code` 映射提示；`reset` ack 用于清曲线/断轴；心跳用 `status` + `id` 回显算 RTT
  （**不得发明未注册 cmd**，见 §3.1）。剩余：`revision` 校验改回 `>=1`（上一条）。
- 前端已知偏差（记录，不阻塞）：`52faf7b` 的 `viewport.mjs` 增 `info.newSession` 分支
  ——重连后新会话 `seq` 归零时接受重启。**与当前服务实现不冲突**（`lulusim.live` 的 `seq` 跨重连
  不归零，该分支不触发），但该分支**不得**用于绕过 `E_SEQ_MONO` 的正常校验：仅 LiveLink 在
  onOpen 后对首帧置位，未声明一律拒。后续若要真支持「按连接计数 seq」的服务，须在本契约升版写明
  （alpha 服务口径为**会话级单调**，不按连接归零）。
