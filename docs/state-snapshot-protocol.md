# 状态快照协议（ARCH-SNAP-001 v1.0-frozen）

- 编制：研发与架构部 · 高见远（总架构师）
- 日期：2026-12-29
- 状态：**v1.0 冻结文本**——钱端方 v0.2 逐行复读确认「同意冻结」（2026-12-29），
  两条非阻塞澄清（xfrc 数组序、version/revision 语义区分）已带入本稿；
  **生效待老板拍板视口路线**；冻结后 schema 变更须走版本升级+前端消费面复核，不得静默改
- 版本史：v0.1 草案（692a704）→ v0.2 吸收前端评审全部意见（39c6481）→ v1.0 冻结文本（本稿）
- v0.2 变更：①统一 xfrc 直摆唯一渲染路径（删"二选一"）；②qvel 进 state schema；
  ③scene 加 `revision` 单调号 + **body id 稳定性硬约束**；⑤四元数序/禁欧拉角成规范文字（新增 §0）；
  补充 A/B/C 全部纳入（engine_tick_ms 可选字段、events 最小 schema、.simrec meta）；
  §4 决策点改为已裁决记录
- v1.0 变更（钱端方冻结澄清）：§2.2 xfrc 数组序明文「= scene.bodies 声明序（含 world body id 0）」；
  §2.1 version（schema 版本）与 revision（场景内容版本）语义注释
- **v1.0.1 澄清（2026-12-30，架构师裁决；schema 结构未变，version 保持 1）**：§2.1 补
  「revision 初值=1、取值 ≥1 整数」——双引擎首版实现产 revision=0 与前端消费端
  校验（≥1）对接实测失败（E_REVISION）。属初值歧义澄清，非 schema 变更；
  消费端不需改动（其校验即 ≥1）；实现侧（艾皮安）改初值为 1。已双向同步。
- **指针注（2026-12-30，schema 未变，version 保持 1，非版本变更）**：§2 头加注——实时交互通道的
  上行命令与 `ack` 回执另立 `docs/realtime-alpha-contract.md`（ARCH-RT-001 v0.1-alpha）；
  本文件 scene/state 消息**一字不改**；`ack` 等新增 type 只在实时通道出现、**永不进 `.simrec`**。
- 依据：FE-VIEWPORT-001 §6.1（快照协议先行）、ARCH-M1-001 §5（视口/曲线/回放共流）、
  B5（record() 数据 API）、AC-F1（双引擎共用视口）、AC-F4（曲线面板）、AC-C6（GUI=API 等价）
- 纪律：本协议属 L2 平台内核契约，**引擎无关**——SimpleCore 与 MuJoCoCore 各自实现
  `snapshot()`，输出同一 schema；视口/曲线/评分/回放不 import 任何引擎。

---

## 0. 数值与坐标规范（硬性，v0.2 新增）

1. **单位全 SI**：米/千克/秒/弧度。
2. **坐标系右手系 z-up**（MuJoCo 原生）；three.js y-up 由前端根节点
   `rotation.x = -PI/2` 一次转换（urdf-loaders 生态惯例），协议层不做坐标系妥协。
3. **四元数序一律 `[qw, qx, qy, qz]`**（标量在前，MuJoCo 原生序），协议内所有
   quat 字段（xfrc、geoms.quat、sites）无例外。
4. **欧拉角一律不出现在协议里**——角度序歧义是跨引擎经典坑；前端需要欧拉显示时自行转换。
5. **body id 稳定性（硬约束）**：`bodies[].id` 一经 scene 声明即终身稳定；场景编辑
   （add_object/add_robot/remove）**只增补新 id，不得重排/复用已有 id**（删除后 id 退役）。
   前端选中态、曲线系列绑定、mesh 缓存均以 id/name 为键，重排即错位。
   引擎实现责任：L2 场景模型维护 id 分配表，MuJoCoCore 内部 body 索引变化由适配层映射。

## 1. 设计原则

1. **一条流三种消费**：实时视口（渲染节拍的实时子集）、曲线面板（时序字段）、
   回放（同一份录制数据重放）。录制文件 = 快照序列，回放与实时走同一解析代码。
2. **场景描述与状态分离**：几何/资产/关节树只在会话开始发一次（`scene` 消息），
   每帧只发变换与标量（`state` 消息）。对应 three.js「场景图一次加载、每帧更新矩阵」。
3. **序号+仿真时间双时钟**：`seq` 单调递增用于丢帧检测与回放定位；`sim_time` 是物理
   时钟（评分/曲线 x 轴），墙钟仅传输层诊断用，不进业务数据。
4. **先 JSON 后可选二进制**：M1 首版 JSON（调试友好、几十刚体量级带宽无压力，
   实测口径：31 刚体 ≈ 3KB/帧 × 60Hz ≈ 180KB/s）；schema 预留 `bin` 变体（Float32Array），
   接口不变，仅换编码。不预先过度工程。

## 2. 消息类型（WebSocket / pywebview 桥共用）

> **实时交互通道的上行命令与 `ack` 回执不在本文件范围**——见 `docs/realtime-alpha-contract.md`
> （ARCH-RT-001 v0.1-alpha，2026-12-30）。本文件 §2.1/§2.2 的 scene/state schema **一字不改**；
> 新增的 `ack` 等消息类型只在实时通道出现，**永不进 `.simrec`**（`.simrec` 解析器对未知 type 抛
> `E_MSG_TYPE`，写入侧只允许 scene/state）。

### 2.1 `scene`（会话开始/场景变更时，全量）

```json
{
  "type": "scene",
  "version": 1,
  "revision": 3,
  "scene_id": "uuid",
  "engine": "simplecore | mujoco",
  "qpos_layout": ["car_x", "car_y", "car_yaw", "shoulder", "elbow", "..."],
  "qvel_layout": ["car_vx", "car_vy", "car_wz", "shoulder_v", "elbow_v", "..."],
  "bodies": [
    {"id": 0, "name": "world", "parent": null},
    {"id": 3, "name": "arm_upper", "parent": 2,
     "geoms": [{"kind": "capsule", "size": [0.03, 0.12], "pos": [0,0,0.12],
                "quat": [1,0,0,0], "rgba": [0.8,0.3,0.2,1], "mesh": null}],
     "joint": {"name": "shoulder", "type": "hinge", "axis": [0,1,0],
               "range": [-1.6, 2.2]}}
  ],
  "assets": [{"asset_id": "ur5e", "meshes": [{"name": "base", "url": "/assets/ur5e/base.glb",
              "triangles": 12400}]}],
  "sites": [{"name": "target", "body": 0, "pos": [1.2, 0, 0.05]}]
}
```

- `geoms.kind`：box/sphere/cylinder/capsule/mesh/plane（MJCF→three 转换器同枚举）。
- mesh 经转换器输出 **glTF/GLB**（three.js 原生加载，含材质），`triangles` 供面数预算审计（A9）。
- **`version` 与 `revision` 语义严格区分**：`version` = **schema 版本**（本协议文本版本，
  当前 1，仅随协议升级变）；`revision` = **场景内容版本**（每次场景编辑 +1）。
  前端跳过/重建判断只看 revision，**不得拿 version 当内容版本用**。
- **`revision` 初值与取值域（架构师裁决澄清，2026-12-30）**：**初始场景 revision=1**
  （首次场景即 1，每次场景变更 +1），取值恒为 **≥1 整数**；消费端校验 revision≥1。
  依据：双引擎首版实现产 revision=0 与前端消费端校验（≥1）对接实测失败（钱端方
  protocol.mjs `E_REVISION`）——属初值歧义澄清，schema 结构未变，version 保持 1。
  双引擎与前端消费端统一按本口径执行。
- **`revision` 单调递增**：每次场景变更 +1；前端据 revision 判断是否重建场景图，
  同 revision 的重复 scene（重连重放）直接跳过。相机为前端本地对象不随 scene 重建；
  选中态按 body name 恢复；mesh 按 asset_id+name 缓存复用（GLB 不重新加载）——前端实现约定（钱端方评审确认）。
- `qpos_layout`/`qvel_layout`：扁平数组的逐元素命名（与数组同序），曲线面板/调试面板
  按名取列，不猜顺序；qvel 与 qpos 各自独立声明（MuJoCo 中 nv≠nq，free joint 7/6 维差异）。
- 场景变更（FR-23 add_object/add_robot）→ 重发 `scene`（revision+1，id 稳定性见 §0.5；
  M1 全量重发简单可靠；增量 patch 留 v2）。

### 2.2 `state`（每渲染节拍，30/60Hz）

```json
{
  "type": "state",
  "seq": 1234,
  "sim_time": 12.340,
  "qpos": [/* 全关节+自由体位姿，扁平数组，顺序=scene.qpos_layout */],
  "qvel": [/* 广义速度，顺序=scene.qvel_layout（后端直发，与评分同源） */],
  "xfrc": [/* 每 body 世界位姿 [x,y,z,qw,qx,qy,qz]×nbody，扁平；
             顺序 = scene.bodies 声明序（含 world body id 0，其位姿恒 [0,0,0,1,0,0,0]） */],
  "sensors": {"gray": [0.12, 0.87, 0.91, 0.85, 0.10], "contact_n": 4},
  "ctrl": [/* 执行器输入，回放调参用 */],
  "engine_tick_ms": 0.42,
  "events": []
}
```

- **xfrc 数组序（硬约束）**：顺序 = `scene.bodies` 声明序，**含 world body（id 0）**，
  world 位姿恒 `[0,0,0,1,0,0,0]`。双引擎都必须含 world 槽位——MuJoCo body 0 即 world，
  SimpleCore 若原生不含 world 必须在适配层补齐，否则整体错位 7 个 float（钱端方冻结澄清，
  这是双引擎实现最易错位点，单元测试须断言 xfrc 长度 = 7×bodies.length）。
- **视口唯一渲染路径 = `xfrc` 刚体直摆**（position+quaternion 直接更新，前端零 FK、
  不按资产类型分叉——少一条代码路径就少一类双引擎不一致 bug，钱端方评审裁决）；
  `qpos` 仅供曲线/调试面板显示关节角；
- **曲线用 `sensors`+`ctrl`+`qvel`**：速度由后端直发（前端差分在丢帧/变节拍/回放变速时
  会算出假速度，且与评分不同源违反 B5 精神）；
- `engine_tick_ms`（可选）：本帧物理步进耗时，GUI 性能面板与「仿真慢于实时」提示用；
- `events` 最小 schema（v0.2 冻结形状）：

```json
{"seq": 1234, "sim_time": 12.34,
 "kind": "lap | grasp | collision | task_done | solver_warning | custom",
 "payload": {"lap": 2, "lap_time": 17.8}}
```

  评分面板按 `sim_time` 对齐曲线打标记；任务事件与 B3 判定 API 同源。
  `solver_warning`（v1.0 冻结后追加枚举值，2026-12-29，ARCH-M1-001 B11）：L2 步进
  sanity 监测到单步位移/速度超阈值（疑似接触穿透/数值爆炸）时发出，
  payload 含 `{body, disp_m, speed_mps, hint}`；GUI 须显著提示，不得静默。
  **变更记录**：仅新增枚举值，向后兼容（旧消费者忽略未知 kind），schema 结构未动，
  version 保持 1；已知会钱端方（冻结纪律：枚举扩展须前端知会）。
  `solver_warning` payload 追加字段（2026-12-30，ARCH-M1-001 §2d API-021a，**P1 硬门禁**，
  三方会签）：作废的「状态量超物理合理界」检测现已并入同一告警——payload 增
  `threshold: {disp_m, speed_mps, bounds}`、`violations: [{kind:"disp"|"speed"|"bounds",
  (axis), measured, threshold, excess}]`、`position_m: [x,y,z]`（**纯追加**，既有四键
  不变，前端 `validateEvent` 的 `{body, disp_m, speed_mps}` 必填断言仍成立）；
  `bounds` 未给时缺省值为按场景声明推导的 `[xmin,xmax,ymin,ymax,zmin,zmax]`；
  阈值可配置可查询（`Scene(sanity=SanityThresholds(...))` / `sim.sanity_thresholds`），
  L5 草案 §2.11。

### 2.3 `record` 元消息与录制文件

- `record()`（L5 用户 API，B5）落盘 **JSONL**：首行 `scene` + **`meta` 字段**，后续每行 `state`。
- `meta`（v0.2 新增，对齐架构 v2 确定性清单）：

```json
{"meta": {"platform_version": "0.1.0", "engine": "mujoco", "engine_version": "4.2.0",
          "seed": 42, "task_id": "line_follow_v1", "created_utc": "2026-12-29T15:00:00Z"}}
```

  回放界面显示「录制于何版本」；同机复现争议时有据可查。
- 回放 = 读文件按 `sim_time` 重播同一消息流；视口/曲线/事件天然同步（预研 §6.1 结论）。
- 文件扩展名 `.simrec`；M1 不做压缩（4s 循迹 ≈ 数千行 × 3KB，量级 MB，可接受）。

## 3. 双引擎实现责任

| 字段 | SimpleCore | MuJoCoCore |
|---|---|---|
| scene.bodies/geoms | World 树直接映射 | mjModel 遍历（body/geom/joint），mesh 走转换器 |
| xfrc | 刚体位姿直取，**适配层补 world 槽位（id 0）** | `d.xpos`/`d.xquat`（body 0 即 world，天然含） |
| qpos/qvel | 关节状态+自由体位姿拼序（layout 同步声明） | `d.qpos`/`d.qvel` 原样（顺序即 MJCF 声明序） |
| body id 稳定性 | World 树 id 分配表（只增不重排） | 适配层维护「稳定 id↔mjModel body 索引」映射（编辑后索引会变，id 不变） |
| engine_tick_ms | 步进计时 | 步进计时（perf_counter 环绕 mj_step） |
| sensors | GraySensorArray 等 | 平台传感器封装（M1 契约面，见 ARCH-M1-001 §1 缺口） |
| events | 任务层判定 | 同左（任务层引擎无关） |

**验收锚点**：同一任务脚本在双引擎跑出的 `.simrec` 都能被同一视口回放（AC-F1 的机器可验形式）。

## 4. 决策点裁决记录（钱端方评审 2026-12-29，全部达成一致）

1. **xfrc 全量：同意**。前端零 FK，统一「刚体直摆」唯一渲染路径（qpos 仅供曲线/调试显示）；
   1000+ 刚体切 bin 变体预留成立（约 100KB/帧×60Hz=6MB/s）。
2. **qvel 后端直发：同意**（前端差分在丢帧/变节拍/回放变速会算假速度且违反 B5 同源精神）；
   qvel_layout 与 qpos_layout 各自进 scene 声明（MuJoCo nv≠nq，free joint 7/6 维差异）。
3. **scene 全量重发不打断交互：成立，条件已入规范**——scene 加 `revision` 单调号 +
   body id 稳定性硬约束（§0.5）；相机本地对象/选中按 name 恢复/mesh 按 asset_id+name 缓存
   为前端实现约定。
4. **传输抽象层双载体：同意**。前端 MessageSource 接口（onScene/onState/onEvent+connect/close），
   WS adapter 开发期、pywebview 桥 adapter 打包期。**已知坑（钱端方实测经验）**：pywebview
   JS→Python 返回值走 JSON 序列化，高频 state 流勿用轮询 api 调用（每帧 promise 往返吃帧预算），
   Python→JS 用 evaluate_js 推 JSON 字符串或内置 HTTP/WS 回环——M1 壳 spike 实测定，协议层不受影响。
5. **SI+z-up：无异议**。四元数序 [qw,qx,qy,qz] 与禁欧拉角已成规范文字（§0）。

补充建议 A/B/C（engine_tick_ms/events schema/.simrec meta）**全部纳入 v0.2**，不留 v1.1。

## 4b. 渲染预算联动（FE-VIEWPORT-001 v1.1 新实测，2b384e3）

钱端方 2 万刚体全景压测：20001 刚体全入镜（13,801 draw call/380 万三角面）8.7FPS、
关阴影 12.5FPS——**瓶颈在 draw call 提交而非阴影**；几千 call 内满帧无忧，上万 call 触顶。
（1001 刚体组仅 128 call 系视锥剔除，未用 instancing。）
架构含义：A9 面数预算需配 **draw call 预算**（资产规格 v1.2 新增 A10）：
单机器人 geom/mesh 子件数建议 ≤64，整场景 draw call 目标 ≤2000；
超限走静态合并（同材质几何 merge）/InstancedMesh（重复物件如物块/障碍）。

## 5. 里程碑挂钩

- **v1.0 冻结已获前端评审确认**（钱端方 2026-12-29「同意冻结」）；冻结生效待老板拍板视口路线；
- 本协议落地 + MJCF→three 转换器 spike = **M1 W1 出口条件**（同周）；
- 转换器 spike 的验证输入：艾皮安 SO-101/UR5e 真实 mesh（A9 面数表 + A10 子件数表）；
- B5 `record()` API 签名以本协议 §2.3 为准，API 测试员 T2/T3 复测时验收；
- 冻结后变更纪律：schema 任何改动须升 version 并经前端消费面复核（钱端方），不得静默改；
- 单元测试锚点（实现期必写）：xfrc 长度=7×bodies.length 且首槽位为 world 恒等位姿；
  同 revision 重复 scene 前端跳过；场景编辑后既有 body id 不变；双引擎 .simrec 同视口可回放（AC-F1）。