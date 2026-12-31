# so101 抓取回放 · 老板可体验的 3D 演示页

**一句话**：这不是动画——页面里每一个零件的姿态，都来自一次 **MuJoCo 真实物理仿真录制**（`fixtures/grasp.simrec`，1080 帧 / 5.4 s / 200 Hz）的 `xfrc` 刚体世界位姿，逐帧原样回放，不插值、不补帧、不做关键帧。

- 位置：`spike/demo/`（独立成体系，不依赖、不引用主工作区 `demo/` 那份 scratch）
- 消费面：复用 `spike/snap-adapter/src/viewport.mjs` + `protocol.mjs`（a4 唯一视口与解析器，不复制第二份）
- 状态：**30 项真机校验全 PASS**（`results/verify_report.json`）+ **6 项缺 GLB 负向校验全 PASS**（`results/degraded_report.json`）
- 另有一个**实时交互 alpha** 页 `live.html`（真 WS 流 + 连接态 UI + 运行控制面板）：**45 项真机校验全 PASS**（`results/live_report.json`，含 serve 自拉真服务的三 preset（so101/track/quad）联调、起服清暂停/暂停浮层/客户坑回归断言 + 对艾皮安 `lulusim.live` 复测）+ **11 项连接状态机单测**（`spike/demo/live/test_live.mjs`）。详见下面「实时交互 alpha」段。

---

## 给客户的打开方式（V1：一条命令）

```bash
node spike/demo/serve.mjs --with-live
# 浏览器开 http://127.0.0.1:8901/live.html  ← 一个命令 + 一个地址，直接看到实时 3D
```

`--with-live` 让 serve 自己把实时后端 `lulusim.live` 拉起来（探测 8675/8676/8677 的 `/health`，没起才 spawn），客户**不用另开终端、不用自己装/起 python**：

- 页面顶栏 preset 下拉直接切 `so101`（机械臂，MuJoCo）/ `track`（循迹小车，SimpleCore）/ `quad`（四旋翼，MuJoCo 真动力学，13 个 primitive 几何体可见）——名单从 `/api/presets` 读，不硬编码；`server_presets` 字段透传后端 `/health.presets`，后端加 preset 前端零改动可见。
- `index.html`（回放）与 `live.html`（实时）顶部**互链导航条**成对高亮，客户一眼分清「哪个是录制回放、哪个是实时推流」。
- 服务已在跑（外部起的 8675）时不重复起，显示「端口已在运行」；解释器探测失败（没装 lulusim）→ 明确报「未检测到 lulusim」+ 给手动起法，不崩、不空转。
- `--no-spawn`：只探测不拉起（你自己起后端时用）。`LULUSIM_DIR` / `LULUSIM_PYTHON` 指路。
- **serve 退出会带走它 spawn 的后端子进程**（不留孤儿占端口）；脚本化收尾用 `/api/shutdown`。

只想看回放（不碰实时后端）时，`node spike/demo/serve.mjs`（不带 flag）即可。

## 只跑回放的打开方式

```bash
node spike/demo/serve.mjs
# 浏览器开 http://127.0.0.1:8901/
```

- 换端口：`PORT=9000 node spike/demo/serve.mjs`
- GLB 在别的目录：`DEMO_GLB_DIR=C:/.../out_so101/glb node spike/demo/serve.mjs`
- 必须走这个本地服务：ES module + fetch 在 `file://` 下会被浏览器同源策略拦（不是 bug）

打开后**自动开播**（5.4 s 一遍），播完自动停并显示「▶ 重播」。

### 页面上能做什么

| 位置 | 交互 |
|---|---|
| 3D 视口 | 左键拖拽旋转 · 滚轮缩放 · 右键 / Shift+拖 平移 · 双击复位 · **单击零件选中**（右上角显示 body name） |
| 视口右上 | 视角预设：默认 / 正面 / 侧面 / 俯视 / 复位 |
| 时间轴 | 拖动任意跳转（拖动时自动暂停，松手续播）；下方 **8 段动作阶段条**（静置→张开夹爪→闭合抓取→抬起→搬运转向→下放→松开→抬起离开），点一段跳到该段首帧 |
| 控制行 | ⏮ 回开头 · ◀ 退一帧 · ▶/⏸ 播放暂停（结束态变「▶ 重播」）· 帧 ▶ · 倍速 0.25/0.5/1/2/4 · 当前阶段名 |
| 键盘 | `Space` 播放/暂停 · `←/→` 单步一帧 · `R` 回开头并暂停 |
| 右下小面板 | 方块 z / 夹爪 z 两条曲线（直接取 xfrc 槽位，未做任何平滑）+ 当前游标 |
| 顶部徽标 | `MuJoCoCore 4.2.0 · 真实物理仿真录制`（引擎版本取自录制 meta） |
| 顶部「数据来源 ▾」 | 默认折叠成一行 8 条事实；点开是 10 格校验明细（引擎 / 帧数 / 刚体槽位 / 网格 / seq / world 槽 / 告警 / 求解参数 / 动作阶段 / 时间单调） |
| 底部状态条 | `seq` · `sim_time` · `body 数` · `seq gaps` · `warnings` · `revision` · `FPS` · 视角距 · 方块原始 xfrc（3 位姿 + 4 四元数） |

---

## 实时交互 alpha：`live.html`（WS 实时流，不是回放）

`index.html` 读的是录制件（`fixtures/grasp.simrec`，1080 帧放完就停）；`live.html` 连的是**活的服务端**（艾皮安 `lulusim.live`），
帧由服务端按墙钟推、控制命令发回去真的改仿真状态。协议字段逐字对齐 `docs/realtime-alpha-contract.md`（ARCH-RT-001 v0.1.1-alpha，1487fce）。

### 打开方式（三种，从最省心到最灵活）

```bash
# ① 客户/V1（最省心）：一条命令，serve 自己拉起后端
node spike/demo/serve.mjs --with-live
#   浏览器开 http://127.0.0.1:8901/live.html  ← 顶栏下拉切 preset，无需另起终端

# ② 手动起后端（自己控制服务参数时用）
python -m lulusim.live --preset so101 --port 8675     # 终端 1（在 lulusim 仓库根，如 lulu-wt-ai）
python -m lulusim.live --preset track --port 8676     # 终端 2（每 preset 一进程一端口）
python -m lulusim.live --preset quad  --port 8677     # 终端 3（quad 需检出 ≥ main 13adaa2，quad 已合入）
node spike/demo/serve.mjs --with-live --no-spawn      # 终端 4：只探测不重复起

# ③ 没有 lulusim 后端（假 WS 服务，消息口径同契约，读录制件当快照源）
node spike/demo/live/mock_ws_server.mjs               # 终端（默认 MOCK_PORT=8911）
#   浏览器开 http://127.0.0.1:8901/live.html?ws=ws://127.0.0.1:8911/ws
```

- 换后端地址：`?ws=ws://host:port/ws`（精确覆盖，优先级高于 `?preset=`；页面右上角显示当前 URL，别猜）
- 切 preset：`?preset=track` 或顶栏下拉（读 `/api/presets`，preset→端口 由 `LIVE_PRESETS` env 决定，缺省 `so101=8675,track=8676,quad=8677`；只想跑两选时 `LIVE_PRESETS=so101=8675,track=8676` 覆盖即可）
- mock 可调：`MOCK_PORT=9001 MOCK_HZ=60 MOCK_SLOW=1 MOCK_LAG_MS=25 node spike/demo/live/mock_ws_server.mjs`（`MOCK_SLOW=1` 让 `engine_tick_ms=7.5`，验「慢于实时」黄条）
- `live.html` ↔ `index.html` 顶部互链导航条（「回放（录制件）」/「实时（WS 流）」，当前页高亮）
- 打开后先出连接遮罩「连接中…」，连上（收到 scene + 首帧 state）遮罩才消失、控制按钮才解禁

### 页面上能做什么（实时版）

| 位置 | 交互 / 读数 |
|---|---|
| 顶部徽标 | 连接态：`连接中…` / `已连接（实时）` / `已断开·重连中（第 N 次，Xs 后重试）` / `已关闭`（`role=status`） |
| 顶部 | 当前 WS 地址（含 preset 名）· preset 下拉（读 `/api/presets`，切换=带 `?preset=` 重载）· 「重连」按钮（不等退避立刻重连）· 互链导航条「回放（录制件）/ 实时（WS 流）」 |
| 3D 视口 | 与 `index.html` 同一个 `SnapshotViewport` + `OrbitRig`（拖拽/缩放/平移/双击复位/单点选中/5 个视角预设） |
| 视口左上日志面板 | 每条命令一行回执：`ack · pause#1 · 已暂停`、`ack · step#2 · +1 步 · seq=…`、`ack · reset#5 · seq=… · scope=scene`；失败红字 `✗ … E_ARGS` |
| 控制行 | ⏸ 暂停 / ▶ 继续（同一按钮，按 ack 回填文案）· 单步 ▶（`step n=1`）· ⏮ 重置（`reset`）· 倍速 0.25/0.5/1/2/4×（`set_rate`）· `sim_time` 时钟 + 跳动的实时点 |
| 暂停防呆 | 服务端处于暂停态时视口中央弹「▶ 已暂停，点击继续」浮层（点击=发 `resume`）；`serve --with-live` 起服还会自动清残留暂停（开箱即动） |
| 键盘 | `Space` 暂停/继续 · `→` 单步 · `R` 重置（与按钮同一条 `link.cmd` 路径） |
| 黄条（慢于实时） | `engine_tick_ms` > 名义步长 5 ms 连续 ≥5 帧才亮，写「连续 N 帧 tick=X ms > 5 ms」；回落即灭 |
| 红条（断开重连） | 断开时出现「已断开，正在重连…第 N 次 / Xs 后重试」+「立即重连」按钮；重连成功自动消失 |
| 底部状态条 | `conn`（idle/connecting/open/reconnecting/closed）· `RTT` ms · `下行` Hz · `tick` ms · `seq` · `seq 步长` · `慢于实时 是/否` · `body` · `revision` · `重连 N 次` · `FPS` |
| preset=track 时 | 车 `car` 是运动学实体、场景暂无可见几何（b7）→ 视口显示「暂无可见几何（b7）」占位而不是空屏；右下角自动出**灰度传感器面板**（`state.sensors.gray` 5 元素，原始值未平滑），控制面板照常可用 |
| preset=quad 时 | MuJoCo 真动力学四旋翼（`8adc534`）：6 body / 18 geom 全 primitive（机体 13 个：box 机身 + 4 机臂 capsule + 4 桨盘 + 4 起落脚；另坪柱 + 3 航点柱），**无 mesh/GLB 加载**；机体位姿走 xfrc 7 维 `[x,y,z,qw,qx,qy,qz]`（body 名 `drone/drone`，按 scene 动态取，不写死）；控制面板照常可用（V1 无推力滑杆，`set_ctrl` 记边界） |

**断开时的降级**（负向也验了）：徽标切 `reconnecting` + 红条 + 4 个控制元素 `disabled`；`link.cmd()` 返回 `false`（**不静默排队**）。

### 上下行 schema（摘要；全文见 `docs/realtime-alpha-contract.md`）

下行（server → client，JSON 文本帧）：

```jsonc
{"type":"scene", ...}                                  // 连上立刻发 / reset 后重发；schema 同录制件首行（含 scene.assets）
{"type":"state", ...}                                  // 每帧；含 engine_tick_ms（null 时按契约省略该键 → UI 显示「–」）
{"type":"ack","cmd":"pause","id":7,"ok":true,"paused":true}          // 成功（按 cmd 带字段：step→steps/seq/sim_time、reset→scope/sim_time/seq/note、set_rate→rate、status→一整套 health 字段）
{"type":"ack","cmd":"x","id":7,"ok":false,"error":{"code":"E_ARGS|E_CMD_UNKNOWN|E_NAME|E_CAPABILITY|E_CMD_FAILED|E_JSON","message":"…","available":[…]}}
```

上行（client → server）：

```jsonc
{"type":"cmd","cmd":"pause"}  {"type":"cmd","cmd":"resume"}
{"type":"cmd","cmd":"step","n":1}  {"type":"cmd","cmd":"reset"}
{"type":"cmd","cmd":"set_rate","rate":2}
{"type":"cmd","cmd":"set_ctrl","robot":"…","target":{…}}  {"type":"cmd","cmd":"set_wheels","car":"…","wl":0,"wr":0}
{"type":"cmd","cmd":"status"}
// id 每条客户端都必须带（服务端原样回显）；set_option / run_script 契约里是留位，前端不发
```

- **按 `error.code` 分支**，不解析 `message` 文案（`E_CMD_UNKNOWN` 的 `available` 直接列可发命令）
- **心跳**：`{"type":"cmd","cmd":"status","id":"hb<N>"}`，约 1 次/秒；RTT 用 ack 的 `id` 回显算。**不是** `{"type":"ping"}`——`lulusim.live` 只吃 `type:"cmd"`，`ping` 会被回 `E_ARGS`（真机联调实测）。心跳 ack 内部消化，不进命令日志
- `reset` 后：页面自己断轴（`sim_time` 回 0、时钟重开），`seq` 仍严格递增**不归零**（服务端已保证）
- `set_ctrl` / `set_wheels` 的 `target` / `car` 用执行器/车体短名，名字不对服务端回 `E_NAME` + `available`；**alpha 页面上没放这两个的按钮**（等真机需要再开）

### 校验（可复跑）

```bash
# 连接状态机单测（11 项，零外部依赖；自带随机端口 mock，不需要先起服务）
node --test spike/demo/live/test_live.mjs

# 真机校验 23 项（自带 serve + 3 个 mock；不需要先起任何服务）→ results/live_report.json + results/shots/live-*.png
node spike/demo/verify_live.mjs

# 全量 45 项（需这台机器能 import lulusim：+10 项 serve --with-live 自拉真后端联调（G 段按 VERIFY_PRESETS 名单伸缩，缺省三选 so101/track/quad）+ 3 项对 8675 真服务复测；起服清暂停/浮层/客户坑回归 9 项属基础段，纯 mock 不依赖后端）
# 若本机 lulusim 检出早于 quad 合入（main 13adaa2 / 8adc534），LULUSIM_DIR 指到含它的检出，或 VERIFY_PRESETS=so101,track 回退两选（34 项）
REAL_WS=ws://127.0.0.1:8675/ws node spike/demo/verify_live.mjs
```

前置只有一条：`playwright-core` 已装（`cd spike/asset-convert/test && npm i`）+ 本机 Edge（`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`，路径写死在脚本里）+ `vendor/three` 三文件（`serve.mjs` 首跑会自动取，或从 `spike/demo/vendor/` 拷）。

### 实时版校验覆盖什么（32 项基础 / 45 项全量三选，全 PASS，详见 `results/live_report.json`）

- **连接态**：连上前按钮全禁用 → 徽标 `st-connecting`/`st-open`、遮罩消失 → 状态迁移序 `idle → connecting → open` → 状态条 `conn=open`
- **数据**：scene 11 body / revision≥1 / 0 协议错；states 持续增长；`engine_tick_ms` 有读数；RTT 有读数；下行 ≈60 帧/墙秒
- **控制链路逐条真点**：⏸ → ack `paused:true` + 按钮文案变「▶ 继续」+ 500 ms 内 states 不增 → 单步 → ack `steps:1` 且恰好 +1 帧 → ▶ → ack `paused:false` + 复流 → 倍速 2× → ack `rate:2` 且 Hz 从 60 升到 >80 → ⏮ → ack `scope:"scene"` + `sim_time` 回 0 + `seq` 更大（不归零）+ 无 `E_SEQ_MONO` + 日志有 `ack · reset#N` + `seq 步长 ≥1`
- **断线重连（负向）**：`test_drop`（mock 主动 1011 掐线）→ `reconnecting` + 红条 + 按钮全禁用 → 1 次退避后自动回 `open`、遮罩不在、states 继续增、`重连=1`、无错；`pageerror = 0`
- **慢于实时（负向）**：`MOCK_SLOW=1`（tick 7.5 ms）→ 黄条 + 状态条「慢于实时 是」；正常服务不亮
- **连不上（负向）**：连一个没人听的端口 → 徽标是重连中（不是「已连接」）+ 按钮禁用 + 红条 + `link.cmd('pause') === false`（不静默排队）
- **真服务 3 项**（`REAL_WS=…` 才跑）：open + scene 11 body + 0 错；RTT/Hz/tick 有读数；⏸ 停推 + 单步 +1 + ▶ 复流
- **V1 一条命令 10 项**（`REAL_WS=…` 才跑，随机端口不碰 8675/8676/8677）：`serve --with-live` 自拉 so101+track+quad 三后端（`/api/presets` 全 running、by=serve、0 failed，`server_presets` 透传后端注册表）→ 页面逐 preset：`so101` 有可见几何 0 错、`track` 无几何占位 + 灰度面板读数、`quad` 有可见几何 0 错；每 preset 首帧时延单列（scene/state，两次复跑：so101 2/15 · 3/19ms，track 2/4 · 2/20ms，quad 4/194 · 4/14ms——quad 首跑 state 194ms 是后端 `preset_scene` 临时 Sim 冷编译的一次性开销，进程热了以后 14ms，属监控项非缺陷）、选择器选项来自注册表（非硬编码）、`/api/shutdown` 退干净**无孤儿进程占端口**

### 实时版已知边界（诚实清单）

- **mock 的物理是回放录制件**：`mock_ws_server.mjs` 读 `fixtures/grasp.simrec` 当快照源，`set_ctrl` / `set_wheels` 只回 ack 不驱动物理；`engine_tick_ms` 是常量（7.5 / 0.4 ms）用来验提示；`reset` 是游标归零（不是真的重置引擎）。**真物理只在艾皮安的 `lulusim.live` 里**。
- `seq` 两套口径：录制件/回放 = 每帧 +1（`index.html` 状态条看 `seq gaps`）；`lulusim.live` = **已执行物理步数**（每帧可能 +n）。所以 `live.html` 状态条不显示 `gaps`（会误报），改显示 **`seq 步长`**（相邻两帧 seq 增量），title 里写明不是丢帧。
- 重连后视口接受 seq 倒退**只认显式声明**：`LiveLink` 给每条连接的首帧带 `{newSession:true}` → `viewport.onState` 计 `stats.streamResets++`、`seqGaps=0`，不把「会话切换」记成丢帧；`lulusim.live` seq 全局递增时这条分支不会进（未声明的倒退仍按协议抛 `E_SEQ_MONO`）。
- 连接被拒时 node/浏览器事件不一致（node 22 undici 只发 `error` 不发 `close`）→ `LiveLink` 用幂等 `handleDown()` 同时接 `onError(E_WS)` 与 `onClose`，重连不会卡在 `connecting`。
- `?ws=` 只影响前端连哪台，服务端的 `--preset` / `--scene` / `--paused` 由启动命令决定。
- `live.html` 只做「连接 + 控制 + 看」，没做曲线面板（alpha 范围外）；`index.html` 的曲线/阶段条不在实时版里。
- **`set_ctrl` / `set_wheels` 按钮 V1 不做**（契约里有、schema 已对齐，页面没放控制器 UI）——按 team-lead #42 派单口径记为已知边界，不算缺口。
- **服务端 `paused`/`rate` 是进程级全局态、跨连接跨会话保留**：这是契约 **ARCH-RT-001 v0.1.3 §5.1**（main `d44a4a2`）的明文语义——断开不隐式 resume、新建不重置，且 **reset 也不清** `paused`/`rate`；客户端 **MUST** 以 `status` ack / `/health` 回显校准 UI，不得假定「已连接=运行中」（暂停期服务端不推 state 帧，**禁止渲染成断线**）。本页面按此实现，两层防呆（老板演示踩坑实证）：①**起服清暂停**——`serve.mjs --with-live` 起服后对每个在跑端口（含外部复用的）以 WS 客户端显式发一条 `resume`（等价人手点「▶ 继续」，不是服务端隐式行为，条款禁的是那个），开箱即动，`/api/presets.resumed` 可查结果；②**页面浮层**——若观众仍撞上残留暂停，视口中央弹大号「▶ 已暂停，点击继续」浮层（按心跳 `status` ack 的服务端真值弹出，不本地推断；点它 = 发 `resume`），按钮文案同样以 `serverPaused`/`serverRate` 校准。verify 对此有 7 项断言（浮层出现/收起、起服清 external 复用端口、真值驱动复流）。
- **preset = 每 preset 一进程一端口**（艾皮安 alpha 官方姿势，一个 `Sim` 只承载一个场景）：切 preset 是整页重载重连，不是服务端热切场景；长期若后端出 `/ws?preset=` 路由再改单实例。
- **track 的 3D 暂时无物可画**（b7 缺口，非前端 bug）：SimpleCore 小车 `geoms=[]`/`assets=[]`，页面显示占位说明 + 灰度面板；后端补纯视觉基本体（`CarParams` 派生 box+4 圆柱）后前端零改动直接出画面。quad 已验证不踩此坑（`assets=[]` 但 13 个 geom 全 primitive，画面可见）。
- **quad 的控制面 V1 只读**：页面展示机体位姿（`xfrc` 行 7 维 `x/y/z/qw/qx/qy/qz`）与 `state.ctrl`（t1..t4 牛顿），不放推力滑杆——`set_ctrl{robot:"drone",target:{t1..t4}}` 契约里现成（0..6N clamp），与 `set_wheels` 同批记为 V1 范围外。`qpos_layout` 名字带 `drone/drone_free.` 命名空间前缀，前端按 scene 动态取、不写死裸名。
- `--with-live` 里 serve 会 spawn/kill `python -m lulusim.live` 子进程（team-lead 批准的 V1 例外，为了让客户一条命令看画面）；严格「前端不管后端进程」时用 `--no-spawn`。

---

## 这份数据是什么（`fixtures/grasp.simrec`）

| 项 | 值 |
|---|---|
| 来源 | `tools/record_grasp.py` 用真实 **lulusim + MuJoCo 后端**逐步跑出来的录制（**不是**手写关键帧） |
| 引擎 | mujoco 4.2.0（platform 0.1.0.dev0 —— **录制时**版本，非当前发布号；main 现为 0.1.0b0，本录制件未重出） |
| 帧数 / 时长 / 频率 | 1080 帧 · 5.400 s · 200 Hz（dt 0.005 s） |
| 刚体 | 11（0 world / 1 table / 2–9 arm/* / 10 cube） |
| 网格 | 17 个 GLB（so101 零件；Apache-2.0） |
| xfrc | 77 浮点 = 7 × 11（含 world 槽） |
| seq | 1 → 1080 连续，**0 跳号** |
| 告警 / 事件 | 0 条告警 · 0 条事件（未触发 solver_warning） |
| 动作 | 静置 → 张开夹爪 → 闭合抓取 → 抬起 → 搬运转向 → 下放 → 松开 → 抬起离开（`fixtures/grasp.phases.json`，阶段切分来自录制脚本的控制序列，不是从帧数据反推） |

数据可信度**页面自己又验了一遍**（`fillInfo` 独立复算，不只看协议层放行）：seq 连续、sim_time 单调不倒退、xfrc 长度 = 7×bodies、world 槽 `[0,0,0,1,0,0,0]` 恒等 —— 10 格明细里任何一格不绿就是红。

### assets 从哪来（lulusim 正式出口，不是桥接）

`fixtures/grasp.simrec` 首行的 `scene.assets` 由 **lulusim 正式出口**写入（ai-pian `1245de2`，2026-12-30 落地），
本演示页**只消费、零补丁**（早期演示侧临时桥接脚本已删）。实测口径（`verify.mjs` 有一条断言逐项核）：

```json
"assets": [{
  "asset_id": "so101",
  "license": "Apache-2.0",
  "license_url": "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE",
  "meshes": [
    { "name": "arm/base_motor_holder_so101_v1", "url": "glb/base_motor_holder_so101_v1.glb", "triangles": 37540 },
    { "name": "arm/base_so101_v2",              "url": "glb/base_so101_v2.glb",              "triangles": 9430 }
    // …共 17 条，合计 334,358 面
  ]
}]
```

- `mesh.name` 逐字 == `bodies[].geoms[].mesh`（带 `arm/` 前缀）——视口 `meshCache` 按 `asset_id/name` 索引，差一个字就加载不到
- `url` = `glb/<短名>.glb`（短名 = `name` 最后一段）；映射目录由 `serve.mjs` 的 `/glb/*` 提供
- `triangles` = MuJoCo `model.mesh_facenum` 真值（合计 334,358）；a4 `validateScene` 不 require 它
- `license` / `license_url` 从 vendor LICENSE 原文就地判定（so101 = Apache-2.0）
- 只列被 geom 引用的 mesh（`arm/moving_jaw_so101_gripper_v1` 无 geom 引用 → 不导出）
- 结构约定已与艾皮安对齐、字段同名同义，无额外必填字段

> 录制脚本 `tools/record_grasp.py` 末尾有出口自检：首行 `scene.assets` 为空会直接报错返回 1
> （说明所用 lulusim 早于 `1245de2`），不会悄悄录出「17 个 GLB 全加载不了」的半残数据。
> 重录结果确定性：两次独立重录 1081 行 state 逐行一致（0 差异），只是 `scene_id`/`meta.created_utc` 变。

---

## 结构

```
index.html              演示页（顶部信息条 / 3D 视口 + 视角预设 + 曲线小面板 / 时间轴 + 8 段阶段条 /
                        控制行 / 底部状态条 / 错误通道）
src/orbit.js            轨道相机 OrbitRig（独立模块：左键 orbit、右键/Shift pan、滚轮 zoom、双击复位、视角预设；
                        接管后是唯一写 camera.position 的地方）
serve.mjs               本地静态服务（127.0.0.1）：正确 MIME、/glb/* 映射到资产输出目录、/snap/* 别名到 a4 模块、
                        /api/preflight、缺失 GLB 给 404 JSON + 补法提示；
                        `--with-live`：探测/自拉 lulusim.live（每 preset 一进程一端口）+ /api/presets 注册表 +
                        退出/`/api/shutdown` 带走自拉子进程（LIVE_PRESETS/LULUSIM_DIR/LULUSIM_PYTHON/--no-spawn 可控）
verify.mjs              真机校验 30 项（playwright-core + 本机 Edge 无头）→ results/verify_report.json + 截图
verify_degraded.mjs     负向校验 6 项（自己起一个缺 GLB 的 serve，断言不白屏、提示清晰）→ results/degraded_report.json
tools/record_grasp.py   用 lulusim（MuJoCo）重录 grasp.simrec + grasp.phases.json（末尾自检 assets 非空）
fixtures/grasp.simrec   录制数据（2.0 MB，JSONL：首行 scene + 1080 行 state）
fixtures/grasp.phases.json  动作阶段表
live.html               实时交互 alpha 页（真 WS 流：连接态 UI + 控制面板 + 回执日志 + 黄/红条）
src/live-link.js        LiveLink 连接状态机（连接中/已连接/断开+指数退避重连/RTT/Hz/慢于实时；不碰渲染与协议校验）
live/mock_ws_server.mjs 假 lulusim（零依赖 RFC6455 子集；消息口径同契约；读录制件当快照源；MOCK_PORT/MOCK_HZ/MOCK_SLOW/MOCK_LAG_MS/MOCK_RATE）
live/test_live.mjs      连接状态机单测 11 项（node --test；自带随机端口 mock）
live/alias-hooks.mjs    测试用 node 模块别名（把 ../snap/src/* 解析到 snap-adapter/src/*）
verify_live.mjs         实时版真机校验 32 项（REAL_WS 时 +10 serve --with-live 三选 +3 真服务 = 45）→ results/live_report.json + results/shots/live-*.png
results/verify_report.json  results/degraded_report.json  results/live_report.json  results/shots/*.png（评审凭证）
vendor/                 three 0.170.0（**不入库**，serve 首次运行自动从 unpkg 取并校验 sha256）
```

## 校验

```bash
# 主校验（前置：serve.mjs 已在 8901 跑着）
node spike/demo/serve.mjs            # 终端 1
node spike/demo/verify.mjs           # 终端 2 → 30 项，results/verify_report.json + results/shots/

# 缺 GLB 负向校验（自带 serve，不需要先起服务）
node spike/demo/verify_degraded.mjs  # → 6 项，results/degraded_report.json

# 实时交互 alpha（自带随机端口 serve + mock；详见上面「实时交互 alpha」段）
node --test spike/demo/live/test_live.mjs             # 11 项连接状态机单测
node spike/demo/verify_live.mjs                       # 23 项（mock）→ results/live_report.json
REAL_WS=ws://127.0.0.1:8675/ws node spike/demo/verify_live.mjs   # 45 项（+10 serve 自拉三 preset 真后端 +3 真服务复测）
```

### 主校验 30 项覆盖什么（全 PASS，详见 `results/verify_report.json`）

- **加载**：协议层 0 错误 · 11 body / 17 GLB / meshCache 17 全加载 · **assets 来自 lulusim 正式出口**（17 条 · name 逐字==geoms[].mesh · url=glb/<短名>.glb · triangles 真值 >10万）· 1080 帧 5.4 s（seq 连续 0 跳号、world 槽恒等、xfrc=77）· 0 告警 0 事件
- **取景**：以机械臂为主体（框半径 0.222 m、相机距 0.621 m；改前被 10m 地面 plane 拉到 11 m）· 机械臂占屏 ≥ 20%×45% 且抽 10 个时刻全程不出框 · 相机距 = 视锥反解值（与轨道相机一致，无二次抢写）
- **真的在动**：4 个时刻截图两两不同 · 方块 z 抬升 > 0.1 m 且水平搬运 > 0.05 m（读数直接取 xfrc）· `seq = sim_time / 0.005` 对得上
- **控制**：播放/暂停 · 4× 倍速 · 拖到 60% 落到 ≈3.24 s · 点「抬起」跳到 ≈1.35 s 且阶段名同步 · 单步 +0.005 s · 俯视预设改极角 · 拖拽改方位角 · 滚轮改距离 · 双击复位 · 点击选中零件
- **信息条 / 状态条 / 文案**：数据来源默认折叠（一行 ≈ 40 px，视口占屏 ≥ 60%）· 展开 10 格无红格 · 折叠事实与展开明细含关键读数 · 状态条六项读数 · 8 段阶段条 · 引擎徽标「MuJoCoCore 4.2.0 · 真实物理仿真录制」· 无错误横幅
- **收尾**：播到 5.4 s 自动停（末帧 seq 1080）并显示可重播 · 浏览器控制台 0 error（含 pageerror）

### 取景这条为什么这么定（改在 `viewport.mjs` 源头，不给调用方留补丁）

1. **排除地面 plane**：MuJoCo plane `size=0` 表示无限大，视口按 10 m 示意渲染；纳入包围盒就拉到 11 m 外，机械臂缩成一点 → `_makeGeom` 给 plane 打 `userData.isGroundPlane`，`_frameScene` 跳过。
2. **延后到首帧 state 摆位之后**：`_build()` 时所有 body 节点还在原点，取景框会落在「原点附近空中」→ `_build` 只置 `_frameOnFirstState`，等第一帧 `onState` 里 `_applyXfrc` 之后 `_frameAndLock()`，并通过 `opts.onFrame(info)` 把 `{center, radius, distance}` 交给外层轨道相机。
3. **8 角点视锥反解距离**（不是框球内切）：框球半径取最长轴，会把 0.2 m 宽的机械臂压扁。
4. **取景主体可选过滤** `opts.frameBodyFilter(body)`（默认不过滤 = a4 原行为不变）：演示页用它排除 `table`（0.7 m 宽）/ `ground`，取景收敛到「机械臂 + 方块」——机械臂占屏从 13%×28% 提到 ~30%×65%；台面仍在场景里渲染，只是不参与首帧包围盒。

改后复跑 a4 回归不回归：JS 单测 37 / Python 38 / a3 真样例 31 / **e2e 12 项**（含「中途编辑相机不被重置」）全部 PASS。

---

## 已知边界 / 没做的

- **GLB 不入库**，由 `serve.mjs` 把 `/glb/*` 映射到 `spike/asset-convert/out_so101/glb/`（`DEMO_GLB_DIR` 可覆盖）。缺 GLB 时：服务端 `/api/preflight` 报 `glb.ok=false` + 缺失清单，`/glb/<x>.glb` 返回 404 JSON（`error: GLB_MISSING` + `hint` 补法），页面黄条写明缺多少 + 文件名 + 生成命令，**不会白屏**（`verify_degraded.mjs` 6 项断言）。
- **vendor 不入库**：`three.module.min.js` / `loaders/GLTFLoader.js` / `utils/BufferGeometryUtils.js`（three 0.170.0 MIT）。`serve.mjs` 首次运行自动从 unpkg 取并校验 sha256（与仓库 `snap-adapter/web/` 已有副本同值）；完全离线且本机无 vendor 时会报错并提示。
- 重录动作：`cd spike/demo && python tools/record_grasp.py`（约 2 s，写回 2,005,502 字节 / 1080 帧；末尾自检 assets 非空）。
- 生成 GLB（**全量 17 片须带 `--include-group4`**，含夹爪分件 3 片；不带只出 14 片）：
  `cd spike/asset-convert && python -m mjcf_convert <assets/vendor/robotstudio_so101> ./out_so101 --asset-id so101 --include-group4`
- **跑 check_hero / verify_live 前先核 GLB 齐**：新 clone 或新 worktree 里 glb 是 git-ignore 的本地产物，缺片会让真流断言（如 J1 错误面）吃到 404。姿势：先看 `serve.mjs --with-live` 自报的缺 GLB 行（或 `curl /api/preflight` 看 `glb.ok`），缺就先按上一条命令补齐再跑断言。
- 画面里只有 xfrc 能驱动的东西：没有接触力/应力渲染、没有自定义 shader；方块/夹爪曲线是原始槽位直出（未平滑）。
- 录制的 8 段阶段来自录制脚本控制序列，不是视觉/物理推断（`grasp.phases.json` 里 `note` 写明了）。
- 截图 `results/shots/*.png` 是校验时真机截的（1440×900，Edge 无头），不是手工图的替代品。

## 与其他模块的边界

- `spike/snap-adapter/` 是 a4 唯一消费面；本演示页只 import 它的 `src/viewport.mjs` 与 `src/protocol.mjs`（经 `serve.mjs` 的 `/snap/*` 别名），**不改它的行为**（`frameBodyFilter` 是新增可选参数，默认不过滤）。
- 后端/数据面（lulusim 录制、assets 出口、协议变更）归艾皮安；本目录不改 `lulu-wt-ai` 下任何文件（只在 `record_grasp.py` 里 import lulusim）。
- 主工作区 `demo/web/` 是早期 scratch，**本目录不依赖、不引用**。
- 实时链路（WS 服务、物理步进、`/health`、`seq` 全局递增、`engine_tick_ms` 口径）归艾皮安 `lulusim.live`；本目录只做**前端连接态 + 控制面板 + 消费**，不改他的服务，mock 仅用于他服务未起时的前端侧开发与负向校验（消息口径与 `docs/realtime-alpha-contract.md` 对齐）。
