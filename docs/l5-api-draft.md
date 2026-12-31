# L5 用户 API 草案（ARCH-L5-001 v0.1-draft）

- 撰写：研发与架构部 · 艾皮安
- 日期：2026-12-30
- 依据：ARCH-WBS-001 v1.0 §1（lulusim 单包 L1–L5 分层，命名 `lulusim`）；
  ARCH-M1-001 v1.6/v1.7（B1–B14 / G1–G6 / §2c 判据）；ARCH-SNAP-001 v1.0-frozen；
  高见远 2026-12-30 四点批复（①a–f）。
- 状态：**v0.1 已获架构师批准**（契约 v1.7，gao-jianyuan 8a58653：
  「L5 门面（ARCH-L5-001 v0.1）批准：seed=None→0；auto 路由 R1–R3 确定性可查；
  add_object(on=) 贴面且 Entity.pose 可查询；ik 默认 tcp；effective_option 走
  .simrec meta；engine_version 由 backend 暴露；Entity.params 透传写入契约」）。
  Protocol v1.1 同日批准生效；快照协议 revision 初值澄清 = 1（v1.0.1）。
  本稿签名与已交付实现逐条一致（a1/a2/a3 + b1/b2/b4）。

---

## 0. 门面导出面（`import lulusim`）

```python
import lulusim
lulusim.__version__             # "0.1.0.dev0"
lulusim.Sim / Scene / Pose / SolverOptions / State / Command / Capabilities
lulusim.Robot                   # 机器人门面（Sim.robot(name) 返回）
lulusim.LulusimError / NameNotFoundError / CapabilityError / OptionConflictError
lulusim.parse_simrec            # .simrec 回放解析
```

L3–L5 不 import 引擎（单测 `test_layer_discipline_no_engine_import_outside_backends`
机器校验；唯一例外 `sim.py` 的惰性 `import mujoco` 仅取 `mujoco.__version__`
元数据 → 已列待架构师确认是否允许，或改由 backend 暴露 engine_version 属性）。

---

## 1. 四步工作流（FR-23 / AC-C6，纯 API 零内部路径）

```python
import lulusim

# 1) 建场景
scene = lulusim.Scene(options=lulusim.SolverOptions(
    timestep=0.005, integrator="implicitfast", impratio=10, cone="elliptic"))
scene.add_ground()
scene.add_table("desk", top_height=0.2)          # 台面顶 0.2m（语义化，不碰 mjtGeom）
scene.add_object("cube", pos=(0.45, 0.35, 0), mass=0.06, on="ground")   # 自动贴面

# 2) 放机器人（name 即命名空间；prefix = name + "/"）
scene.place_robot("so101", "arm", pose=(-0.15, 0.15, 0.2))

# 3) 挂传感器
scene.mount_sensor("camera", "wrist", owner="arm", body="gripper", pos=(0, -0.05, 0))
scene.mount_sensor("touch", "cube_touch", owner="cube")
scene.mount_sensor("framepos", "tcp_pos", owner="arm", site="tcp")

# 4) 发控制 / 读数
sim = lulusim.Sim(scene)                          # engine="auto" 路由（可查）
sim.command("arm", "ctrl", shoulder_pan=0.3)      # 语义名寻址（不裸切 ctrl 数组）
sim.step(400)
print(sim.read_sensor("tcp_pos"), sim.read_sensor("cube_touch"))
print(sim.time, sim.engine_name, sim.effective_option)
sim.run(1.0, record="demo.simrec")                # 录制 + 统一入口（G5）
```

---

## 2. 类与签名（逐条）

### 2.1 `Scene`（L2 场景模型，引擎无关）

| 方法 | 入参 | 出参 | 说明 |
|---|---|---|---|
| `Scene(name="scene", options: SolverOptions\|None=None)` | — | Scene | 实体 id 从 1 起（0=world，协议 §0.5） |
| `add_ground(name="ground", size=5.0, rgba=…)` | — | Entity | plane；碰撞无限 |
| `add_table(name="table", pos=(0,0,0), size=(hx,hy,hz), top_height=None, rgba=…)` | `top_height` 给定时自动求中心 z | Entity | 桌=box 台面（M1a 无四腿） |
| `add_obstacle(name, shape="cylinder", size=(r,half_h), pos=(x,y,0), rgba=…)` | `pos` 为底面中心 | Entity | 自动抬升 half_h |
| `add_object(name=None, shape="box", size=(hx,hy,hz), pos=…, mass=0.06, on=None, rgba=…, friction=…)` | `on`=ground/table/obstacle 名 → 自动贴面 | Entity（`entity.pose` 可查询实际位姿，批复①d） | name 省略自动 `object_N`；**auto 路由见到 object → mujoco**（R1） |
| `place_robot(asset_id, name, pose=(0,0,0) \| Pose, option_policy="error")` | `option_policy` ∈ error\|parent\|child | Entity | name 即 prefix 命名空间（= name+"/"），不得含 "/" |
| `add_car(name="car", x, y, yaw, params=None)` | — | Entity | SimpleCore 差速车（MuJoCo 侧小车 M1b） |
| `add_quad(name="drone", pos=(0,0,0), option_policy="parent")` | MuJoCo 真动力学四旋翼（V1 D2） | Entity（kind=robot、asset_id=quad、params.gravcomp=False） | 推力 `sim.robot(name).set_ctrl({"t1".."t4": N})`（ctrlrange 0..6 clamp=G6，悬停≈mg/4≈2.01N）；姿态可读 `get_pose()/get_twist()`（quat [qw,qx,qy,qz]）+ `mass` 属性；**必须受重力**（gravcomp 例外，勿直接 `place_robot("quad")`——默认 gravcomp=1 物理失真）；闭环 helper=`lulusim.tasks.QuadController`（混控可查询 `verify_against()`）；纯 primitive geom（scene.assets=[]）；**高度惯用式**：`pos` 是放置点（脚底），机体中心内置 +0.06 抬升（裸地面静置 z≈0.05、pad 顶≈0.054）——悬停/航点目标取 `get_pose()["pos"]` 现值，或 `zi = pos_z + 0.06`（外部实测踩坑：yan-api T3' H1） |
| `add_track(name="track", **track_params)` | 透传 `Track` 字段 | Entity | SimpleCore 地面图案 |
| `mount_sensor(type, name, *, owner=None, **params)` | type ∈ camera\|touch\|framepos\|gray | SensorSpec | owner 显式校验存在（B9） |
| `save(path) / Scene.load(path)` | **b1 已交付**（`core/scene_io.py`） | Path / Scene | JSON 文档带 `schema_version=1` + `protocol_version=1`；quat `[qw,qx,qy,qz]`、SI、无欧拉角（协议 §0）；实体 id 读盘还原不重排（§0.5）；save→load→save byte 级一致；schema_version 不支持显式 ValueError |
| `get(name)` | — | Entity | 查无名抛 `NameNotFoundError` |

`Entity.pose` / `Entity.geom` 均为平台自有类型（`Pose`、`GeomSpec`），可查询。

### 2.2 `SolverOptions`（G1 合并面）

`timestep` / `integrator` / `noslip_iterations` / `impratio` / `cone` /
`iterations` / `ls_iterations`——全部 `None` = 未指定。

**合并规则（批复②，b1 已实现；v1.7 口径）**：场景**未显式指定**（`options.<f> is
None`）→ 采纳子资产值（记 log）；场景显式指定且与子值不等 → `option_policy="error"`
（默认）**抛 OptionConflictError 列出冲突字段**；`"parent"` 场景优先 / `"child"`
资产优先。`timestep` 冲突一律报错（无 policy 空间）。

**显式值不得被默认吞噬（b1 修，yan-api T4 实测坑）**：「未指定」判定看字段是否
`is not None`，**不看值是否等于引擎默认**——否则用户显式写 `iterations=100` /
`impratio=1` / `cone="pyramidal"` / `integrator="euler"`（恰为 MuJoCo 默认）会被
当成未指定、静默采纳资产值，用户改参毫无效果。负向基准（§2c 同款五值组）：
timestep 0.005→0.002、iterations 10→100、cone elliptic→pyramidal、impratio 10→1、
integrator implicitfast→euler → 默认必抛错且列全字段（`test_b1_scene.py`）。
生效值可查：`sim.effective_option`（dict）+ 进 `.simrec` meta 的 `effective_option`（
**不放 scene 消息**——冻结协议 §2.1 字段集不动，高见远批复②的「可校验」经 meta 扩展位兑现）。

### 2.3 `Sim`（L5 会话门面）

| 成员 | 签名 | 说明 |
|---|---|---|
| `Sim(scene, engine="auto", seed=None, task_id=None, out_dir=".")` | `seed=None` → **固定 0**（批复①b）；`engine` 可查 | 构造即 `load_scene` |
| `sim.engine_name` | str | 实际选中引擎（批复①a） |
| `sim.capabilities` | Capabilities | 能力声明（含 `runtime_edit`） |
| `sim.seed / sim.time / sim.effective_option` | — | 可查属性 |
| `sim.step(n=1)` | — | 物理步进；录制中自动写帧 |
| `sim.read_state() -> State` | — | 统一状态（qpos/qvel/xfrc/ctrl/sensors/events）。**events 为排空式通道**：后端 `read_state` 取一次即清空（`snapshot/run(record)/live 广播帧` 内部同样消费）——要收全流程告警必须**循环读**（每步/每帧 step 后即读并累积），只在末尾读一次判「0 告警」是假 0（QA 口径写死，严过关 C-07 会签） |
| `sim.read_sensor(name)` | — | 查无 sensor → `NameNotFoundError` 带可用名 |
| `sim.command(target, kind, **values)` | kind ∈ ctrl\|wheels | `ctrl` 值按语义名寻址 + ctrlrange 自动 clamp |
| `sim.snapshot()` | dict | 协议 §2.2 state 消息（确定性流：剔除 `engine_tick_ms`） |
| `sim.snapshot_with_diagnostics()` | dict | 含 `engine_tick_ms`（GUI 性能面板；不进确定性哈希） |
| `sim.scene_message()` | dict | 协议 §2.1 scene 消息（**字段严格按 v1.0-frozen，不加非协议键**）；`revision` 初值 = 1（协议 v1.0.1 澄清，≥1 整数） |
| `sim.scene_meta()` | dict | `.simrec` meta 扩展位：`effective_option` + `option_log`（G1 可校验落点） |
| `sim.sanity_thresholds` | dict（**API-021a 已交付**） | 可查询：`{enabled, disp_m, speed_mps, bounds[6], bounds_explicit, bounds_margin_m, headroom_m}`（见 §2.11） |
| `sim.set_sanity_thresholds(**changes)` | dict（API-021a） | 可配置运行时改阈值（未知键 → `NameNotFoundError` 带可用键）；`bounds=None` 恢复自动推导 |
| `sim.engine_version` | str | 由 backend 暴露（L2–L5 零引擎 import，纪律单测校验） |
| `sim.start_record(path, task_id=None) / stop_record()` | path 必须 `.simrec` | 首行 scene+meta |
| `sim.run(seconds, record=None, hz=60.0)` | — | 物理步长与渲染节拍解耦；返回录制路径 |
| `sim.render_rgb(camera)` | **M1b** | MuJoCo 已实现，L5 暴露待 B4 |
| `sim.robot(name) -> Robot` | **b1/b2/b4 已交付** | 机器人门面：`get_tcp()/get_ee_pose()/get_ee_envelope()/get_pose()/get_twist()/mass/reset("home")/set_ctrl(dict)/get_ctrl()/get_joint_positions()/contact_pairs()/penetration_report()/check_self_collision(qpos)/qpos_slice/dof_slice/ctrl_slice/joint_names/actuator_names/tcp_site`（见 §2.7；`get_pose/get_twist/mass` = V1 quad「姿态可读」公开面） |

### 2.4 异常层次

```
LulusimError
├── NameNotFoundError(kind, name, available[])   # B9：显式报错带可用名列表
├── CapabilityError                              # B12：缺能力显式提示，禁止静默 no-op
└── OptionConflictError                          # G1：求解参数冲突列字段
```

### 2.5 能力路由（`engine="auto"`，批复①a，确定性）

| 规则 | 条件 | 选中 |
|---|---|---|
| R1 | 场景含 `robot` 或 `object`，或含 camera/touch/framepos 传感器 | `mujoco` |
| R2 | 仅 `car`/`track`/`ground`/`gray` | `simplecore` |
| R3 | 空场景 | `simplecore` |

显式 `engine=` 绕过路由，但能力缺口在 load/调用点抛 `CapabilityError`。

### 2.6 reset 语义（API-025 对齐，b4 落码前置裁定）

实测（本机 2026-12-30，so101+cube 场景）：attach 后 keyframe 被重命名为 `arm/home`，
且 `key_qpos` 扩为**全模型帧**——freejoint 段被写成搭建时 cube 位形
（`[0.45,0.35,0.02,1,0,0,0]`），`mj_resetDataKeyframe(m,d,0)` 会**静默把 cube 回滚
到搭建位形**（API-025 实证）。因此：

- `robot.reset("home")` **只复位该 robot 的 qpos/ctrl 关节段**（按名切片：
  `model.jnt_qposadr[arm/*]` + 对应 `actuator_ctrlrange`），**绝不整帧 reset**；
- 场景级 `sim.reset("home")`（若提供）须显式声明作用域并在文档标注
  「会复位场上所有自由体到当前场景声明位形」；
- 负向用例（b4）：先移动 cube → `robot.reset("home")` → 断言 cube 位姿未变。

### 2.7 `Robot`（机器人门面，b1/b2/b4 已交付；L5 零引擎 import，实现下沉 L1 `RobotView`）

| 成员 | 说明 |
|---|---|
| `name / asset_id / prefix / tcp_site` | `tcp_site` 全名 `name/tcp`（A11 体检：资产必带显式 tcp site） |
| `joint_names / actuator_names` | 按 prefix 归属本机器人（多机器人命名空间隔离） |
| `qpos_slice / dof_slice / ctrl_slice` | G2：切片暴露，**禁止用户裸切全局数组** |
| `get_tcp() -> ndarray(3)` | TCP（指尖夹持中心）世界位置；与 framepos site 传感器同源（差 <1e-9） |
| `get_ee_pose() -> ndarray(4,4)` | tcp site 世界系 SE3（xpos+xmat） |
| `get_ee_envelope() -> {"lo","hi","in_tcp_frame":True}` | 末端可碰撞 geom（owner body + 直接子 body）顶点→tcp 局部系 AABB；安全下探用 |
| `get_pose() -> {"pos","quat"[qw,qx,qy,qz]}` | **V1 quad**：本体（freejoint 段）世界位姿——「姿态可读」公开面（臂类返回 base 位姿） |
| `get_twist() -> {"lin","ang"}` | **V1 quad**：本体速度（freejoint 段 qvel 前 6 维；臂类恒 0 显式可查） |
| `robot.mass -> float` | **V1 quad**：本体总质量 kg（悬停前馈 mg/4 数据源；quad=0.82） |
| `reset(key="home")` | **只复位本机器人 qpos/ctrl 关节段**（API-025 裁定，§2.6） |
| `set_ctrl(dict)` / `get_ctrl()` | G6：语义名寻址 + ctrlrange 自动 clamp；未知名 → NameNotFoundError 带可用名；**API-033 终裁①（显式例外）**：clamp 截断**不产生 event**（静默截断是契约口径，与 gravcomp 例外并列），可观测证据 = ack 回显请求值 vs `state.ctrl` 实际值差值，用 `get_ctrl()`/`state.ctrl` 读回校验；quad 单测已锁死「超程步进 events 恒 0」防逐帧告警洪水回归 |
| `get_joint_positions()` | `{关节短名: rad}` |
| `contact_pairs(include_scene=True)` | 当前接触对 `[{g1,g2,dist_m,penetration,scope}]`；**scope 三分类归因**（API-031）：`"robot"`=本体↔本体 / `"robot_scene"`=本体↔场景 / `"scene"`=与本机器人无关的场景静止对；归因按 geom **所属 body 名**前缀（无名 geom 的坑：引擎自动名 "geom32" 不代表场景件）。`include_scene=False` 只返回机器人相关对。**统计机器人与某场景实体（如 cube）的接触必须按 `scope`/对端过滤，不要按 geom 名匹配实体名**——同名实体的静止对会同时出现在 scene 档（table↔cube）与 robot 档（jaw↔cube），按名匹配会二次混淆（外部现场样本：yan-api API-034 预演） |
| `penetration_report(include_scene=True)` | `{n_contacts, n_penetrations, worst_m, worst_robot_m, pairs}`（B8 判据读数）。⚠️ **判「机器人是否穿透」唯一入口是 `worst_robot_m`，不要拿 `worst_m` 读**——后者含场景静止对（table↔cube 微穿等），外部用户最常踩的语义坑（API-031 由来）。`worst_m` 保持全量口径兼容不动 |
| `check_self_collision(qpos=None)` | 设 qpos→mj_forward→报告→**恢复原 qpos**（读无副作用） |
| `body_names` / `get_gravcomp()` | body 短名全集 / 当前 body 级 gravcomp 读回值（**必要非充分**：生效看 `qfrc_gravcomp`） |
| `set_gravcomp(enabled=True, bodies=None)` | B7：**spec 声明 + recompile + 按名状态迁移**（与 B14 同一路径 `_Session.recompile`）；返回 `{"applied","path":"spec_recompile","gravcomp","bodies","migration":{…}}`；`path="model_array"` 显式 `CapabilityError`（ARCH-GRAV-001：编译后改数组静默无效） |

`Robot` 在 L5（`lulusim/robot.py`）只做转发，引擎实现为 L1
`lulusim/backends/mujoco/robot.py::RobotView`（层纪律单测校验：backends 之外零引擎 import）。

### 2.8 运行时 recompile 与按名状态迁移（b3/b6 共用唯一路径，`backends/mujoco/migrate.py`）

架构师批复「set_gravcomp 的 recompile 复用 B14 同一套按名状态迁移路径，不要写第二条迁移逻辑」
→ 落地为 `_Session.recompile(what=...)`：`capture_state`（按 joint/actuator 名抓 qpos/qvel/ctrl/time）
→ `spec.compile()` → 新 `MjData` → `apply_state`（按名回写；新 ctrlrange 收紧时 clamp）
→ 返回 `MigrationReport`（`qpos_migrated/ctrl_migrated/dropped_*/new_*/dim_mismatch`）。
丢名不静默（`dropped_joints` 列名）；同名但维度/类型变化的进 `dim_mismatch` 不硬搬。

### 2.9 两条实测事实（b3 落码期发现，报架构师；G7 候选）

1. **`mj_step` 后位置导出滞后 1 帧**：`mj_step` = step1（在 t 求值）+ step2（积分到 t+dt），
   步后 `d.xpos/site_xpos/geom_xpos` 仍反映 **t 时刻**（实测 so101 肩 0.5rad 下
   `get_tcp()` 偏 1.4mm，2mm 级判据与协议 state 位姿都受影响）。平台 `step` 末尾补一次
   `mj_fwdPosition` 刷新位置导出；实测只重算位置量、不改 qpos/qvel/time/qacc_warmstart
   → 120 步后 qpos **逐比特相等**、两次录制 state 流一致（确定性不破）。
2. **gravcomp 数组可改性是单向的**：编译期 gravcomp=0 → 之后写数组=1 **静默无效**
   （读回 1 / `qfrc_gravcomp` 0，即 ARCH-GRAV-001 路径②）；但编译期 gravcomp=1 →
   之后写数组 0 / 0.5 **会生效**（qfrc 随之为 0 / 0.5×）。不对称 → 平台口径统一走
   spec（`set_gravcomp` 不提供数组路径，`path="model_array"` 显式拒绝），
   不得依赖数组可改性（G7「model 数组可变性分级表」的实测输入）。

### 2.10 scene 消息 `assets` 出口（M1b 体验缺口①，已交付；**协议 §2.1 已有字段，不改冻结文本**）

`sim.scene_message()["assets"]` 不再恒为空：

```json
[{"asset_id": "so101", "license": "Apache-2.0",
  "license_url": "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE",
  "meshes": [{"name": "arm/base_motor_holder_so101_v1",
              "url": "glb/base_motor_holder_so101_v1.glb", "triangles": 37540}, ...]}]
```

| 字段 | 取值来源 | 要点 |
|---|---|---|
| `meshes[].name` | 编译后 `mjModel` mesh 名（**带机器人命名空间前缀**） | 必须 == `bodies[].geoms[].mesh`——视口 `_makeGeom` 按名精确查表；丢前缀=整只手臂缺件 |
| `meshes[].url` | L3 约定 `glb/<短名>.glb`（短名=去掉 `名/` 前缀，与 a5 转换器 `export_meshes` 产物同名）；前缀可用 `LULUSIM_MESH_URL_PREFIX` 覆盖 | 视口 `assetBaseUrl` 可再定基址；资产规格 asset-lod-policy「url 指向 GLB 天然支持按档切换，协议无需改动」 |
| `meshes[].triangles` | `model.mesh_facenum[mid]`（A9 同源） | 面数预算审计 |
| `license / license_url` | L3 从 `assets/vendor/<dir>/LICENSE` 原文**就地判定**（Apache-2.0 / MIT / BSD-3-Clause），url 与 a5 `KNOWN_LICENSES` 同值 | 判不出 → `ValueError`；查无资产 → `NameNotFoundError` 带可用名；**不猜不静默留空** |
| 覆盖范围 | 仅被 `bodies[].geoms` 引用的 mesh（纯碰撞 mesh 不进包） | 出口防线：引用未被覆盖 / mesh 名重复 / 条目缺 url → `build_scene_msg` 抛 `ValueError`（拒产「视口静默缺件」的包） |
| 无机器人场景 | `assets == []` | 不产空壳条目 |

实测（so101 + cube）：17 mesh / 334,358 面；xarm7 15 / ur5e 20 / rebot_devarm 115；
同资产两台机器人各自前缀 `a/` `b/` 共 34 条。`.simrec` 首行 scene 同源携带（录制即带，
演示侧不再需要任何 bridge/patch 脚本）。测试：`tests_lulusim/test_assets_export.py`（16 例，含 4 条负向）。

**取景（ground plane 拉远）判断**：协议 §2.1 **冻结，不加 camera/取景字段**（冻结纪律：
未经架构师批准不得往 scene 消息加协议外键，`effective_option` 同理走 meta）。取景是
**前端本地相机**（协议明文「相机为前端本地对象不随 scene 重建」）——所以修在消费端首帧
自动取景：`_frameScene` 剔除地面 plane（`userData.isGroundPlane`）再算包围盒，
并按视锥反解距离；不改协议、不改 scene 消息。

### 2.11 B11 / API-021a sanity 阈值与 `solver_warning` payload（**P1 硬门禁，已交付 b5**）

契约 §2c 增补判据（三方会签生效）：**等价注入使任一 body 位置越场景界/高度超界
（阈值可配置可查询）→ 必须收到 `solver_warning`**；对照 = 正常全流程 0 告警。
会签承诺落地：**payload 增加 `threshold` 字段使双值可程序化读** + 触发时双值并排打印。

**L2 新类型 `SanityThresholds`（`lulusim.SanityThresholds`，`Scene(sanity=...)`）**：

| 字段 | 默认 | 含义 |
|---|---|---|
| `enabled` | `True` | 显式 `False` 才静默（默认开；静默失败违反总则②） |
| `disp_m` | `1.0` | 单步自由体位移阈值 m（B11 原口径） |
| `speed_mps` | `50.0` | 自由体速度阈值 m/s（B11 原口径） |
| `bounds` | `None` | 场景物理合理界 `(xmin,xmax,ymin,ymax,zmin,zmax)` 世界系 m；**None=按场景声明自动推导**（仅声明几何面：地面视觉半宽/桌/障碍/物块 AABB ∪ 机器人基座 ±0.5m/高 0.6m） |
| `bounds_margin_m` | `1.0` | 自动推导时 x/y/zmin 外扩 m |
| `headroom_m` | `3.0` | 自动推导时 **zmax 外扩 m**（室内净空/飞行高度上限——防止正常 1m 悬停飞行被误判「高度超界」） |

- **配置**：`Scene(sanity=SanityThresholds(...))`（场景级，随场景文件存盘 schema
  `"sanity"` 字段，round-trip byte 一致）或 `sim.set_sanity_thresholds(**changes)` 运行时改；
- **查询**：`sim.sanity_thresholds`（每次新 dict；`bounds` 为**解析后** 6 元，
  `bounds_explicit` 标是否显式给定）；`bounds=None` 复原自动推导；
  未知名 → `NameNotFoundError` 带 6 个可用键（B9 纪律）；非法值（bounds 形状/倒置、
  disp/speed ≤0、margin/headroom <0）→ `ValueError`；
- **判定**（`core/sanity.py::evaluate`，**双后端共用同一纯函数**，不写第二套）：
  每物理步对每个 free 关节体算 `disp/speed` 与三轴位置越界，任一越界 → events
  `kind="solver_warning"` + `logging`（`lulusim.sanity`，WARNING 级，行内**双值并排**：
  `越界物理量 bounds.z 实测 8.000 m vs 阈值 3.000 m（超出 5.000 m）`）；
- **payload 形状**（既有键全部保留 = 超集，旧消费者/旧断言不破）：

```json
{"body": "cube", "disp_m": 0.0, "speed_mps": 0.0, "position_m": [0.45, 0.35, 8.0],
 "threshold": {"disp_m": 1.0, "speed_mps": 50.0, "bounds": [-6,6,-6,6,-1,22]},
 "violations": [{"kind": "bounds", "axis": "z", "measured": 8.0, "threshold": 3.0, "excess": 5.0}],
 "hint": "…API-021a…"}
```

  `violations[].kind ∈ {"disp","speed","bounds"}`（bounds 带 `axis`），逐条含
  `measured` 与 `threshold` 两值 + `excess`；`threshold` 三键为当前生效阈值快照。
- **seq 语义澄清（SimpleCore 对齐）**：SimpleCore `step(n)` 改逐物理步计 seq
  （原一次 `step(n)` 只 +1）——与 MuJoCo「每物理步 +1」一致，事件 seq 语义跨引擎统一；
  SimpleCore 仅对自由体（FreeBody）做位移/速度/bounds 判定（小车越界仍走 track
  `out_of_bounds`，不重复定义）。
- **实测**（`tests_lulusim/test_b5_api021a.py`，15 例）：越高度界注入 z=zmax+5 → 必报
  且 `violations[0]={kind:"bounds",axis:"z",measured,threshold,excess}` 逐值对得上；
  越 x 界必报；速度 >50m/s 旧路径仍带 threshold；正常臂 400 步 / 2m/s 场内滑行 60 步
  0 告警；改阈值同注入判定翻转（报→不报→恢复自动推导再报）；日志双值并排
  （caplog 断言实测值+阈值数字）；SimpleCore 同判定（含 enabled=False 关闭）；
  场景文件 round-trip 带 sanity。

### 2.12 任务层原语（L4 `lulusim/tasks/primitives.py`，B10 已交付；车/无人机相关见 §2.14「b7」）

层纪律：L4 **零引擎 import**（只 numpy + Robot 门面 / L1 RobotView duck-typing
查询面）；引擎面支撑方法在 L1 `backends/mujoco/robot.py::RobotView`（全部读无副作用：
`qpos.copy()` → try … finally 恢复 + `mj_forward`）。

**L5 门面（`lulusim/robot.py`，透传 L4）**

| 方法 | 说明 |
|---|---|
| `robot.fk(qpos=None, *, frame="tcp")` | 正运动学：位形（关节短名→rad；None=当前）→ `{"pos","quat"[qw,qx,qy,qz],"mat"(4×4),"frame","joints"}`；非法 frame → `ValueError` |
| `robot.ik(target, *, frame="tcp", quat=None, q0=None, max_iters=100, pos_tol=1e-4, rot_tol=1e-3, damping=0.05, max_step=0.25)` | 数值 IK（**限位感知**：box 投影 `np.clip(q, lo, hi)`；**奇异处理**：SVD 截断阻尼伪逆 `sinv=S/(S²+damping²)` 仅 `S>1e-3`；**限速**：单步 ‖Δq‖∞ ≤ `max_step`）；返回 `{"q","pos","quat","error_m","rot_error_rad","iterations","converged","at_limit","frame","joints"}`；**不抛异常做控制流**（收敛与否是可断言结果）；`at_limit` 列出顶到限位的关节短名 |
| `robot.servo_to_pose(target, *, frame="tcp", tol=0.002, timeout=3.0, quat=None, max_iters=None, damping=0.05, max_step=0.25, step_every=1)` | 闭环到位：读关节 → IK → 只对链上关节 `set_ctrl`（夹爪保持当前值不被破坏）→ `sim.step(step_every)` → 量实际 TCP 误差；到 tol / 仿真时间超 timeout / `max_iters`（默认 None=由 timeout 控）停。返回 `{"reached","error_m","sim_time","iters","q","tol","timeout"}` |
| `robot.wait_until_reached(target=None, *, frame="tcp", tol=0.01, timeout=3.0, measure=None, poll=1)` | 到位判定（API-016，**臂/车/无人机共用**）：`measure` 回调优先（任意可量测；无 target 时 err=‖val‖）；默认 measure=`robot.get_tcp()`（frame≠tcp 用 `fk(palm)["pos"]`）；**只 `sim.step(poll)` 不写控制**；返回 `{"reached","error_m","sim_time","steps"}`；`measure` 与 `robot+target` 都缺 → `ValueError` |
| `robot.safe_descend(target, *, frame="tcp", samples=61, max_iters=40, pos_tol=2e-3)` | 安全下探（API-015，**内置 61 采样扫掠碰撞检查**）：IK 解 `q_goal` → `view.sweep_penetration(当前, q_goal, samples=61)`；无碰撞 → `blocked=False` 返回 goal；有碰撞 → 在当前→目标间 18 次二分取**最深无碰撞位形**并返回之；返回 `{"safe","blocked","target_reached","q","pos","blocked_at","samples","n_penetrations","worst_m","pairs","error_m","frame"}`；`blocked_at` = 首次碰撞 `{index,t,g1,g2,dist_m}`（`safe=True` 恒为「返回位形的路径无碰撞、可直接 set_ctrl 过去」，`blocked=True` 表示目标被挡） |

**L4 模块函数同名导出**（`lulusim/tasks/__init__.py`）：`fk, ik, servo_to_pose,
wait_until_reached, safe_descend`（`robot.fk/ik/...` 是门面转发，签名一致；
`servo_to_pose` 两处默认 `max_iters=None`）。

**V1 quad 闭环 helper（`lulusim/tasks/quad.py`，零引擎 import）**：
`QuadController(robot, params=None)`——级联 PID（位置 PD → 期望加速度 → 期望姿态
小角度 → 姿态 PD → X 混控解 4 电机推力，符号沿用 showcase③ MuJoCo
qfrc_actuator 实证口径）；`step(target, yaw=0, *, record_hover=False)` 每外环
一次（demo 步幅=每 4 物理步=125Hz）；`verify_against()` 返回混控矩阵/参数/
执行器名/质量/悬停前馈（yan-api 总则一「可查询」最小面——外部可按文档公式复算）。
`QuadParams` 默认值 = `assets/quad_platform.xml` 资产值（arm 0.17 / k_yaw 0.016 /
max_thrust 6N），增益整定（kp_pos 2.0 / kd_pos 1.5 / kp_att 0.10 / kd_att 0.02…）
**写死在单测与 demo 同一来源**：悬停 5s 最大偏差实测 **2.42cm**（AC-H1 ±5cm），
矩形 3 航点误差 ≤0.50cm，全流程 solver_warning=0（`examples/quad_hover.py` 2026-12-31
实测输出；`test_quad.py` 12 例含负向）。

**帧约定（批复①e）**：`frame="tcp"` 默认（指尖夹持中心 = 资产显式 tcp site）；
`"palm"` 显式（末端 body 原点）。B6 教训落字：so101 上 ‖tcp − palm‖ = **101.9mm**
（`test_fk_matches_live_tcp_and_palm_offset_documented` 断言 95–110mm 区间），
按 palm 当指尖用会插桌 30mm —— 所以 IK/servo/safe_descend 默认一律 tcp。

**L1 支撑方法（`RobotView`，读无副作用）**：
`chain_joint_names`（tcp site 所属 body 祖先链上的关节短名，排除夹爪指；
so101 = `shoulder_pan/shoulder_lift/elbow_flex/wrist_flex/wrist_roll`）；
`joint_limits(names=None) -> {jn: {"lo","hi","limited"}}`（无限位 → ±inf，
`limited=False`；未知名 `NameNotFoundError`）；
`tcp_jacobian(qpos=None, *, frame="tcp") -> {"pos","jac"(3×k),"jac_rot"(3×k),
"mat"(3×3),"quat","joints","frame"}`（`mj_jacSite` / `mj_jac` 于 body 原点）；
`sweep_penetration(q_from, q_to, *, samples=61) -> {"samples","n_penetrations",
"worst_m","first_hit":{index,t,g1,g2,dist_m,scope}|None,"pairs"}`（关节空间线性插值
逐点 `mj_forward` + `penetration_report(include_scene=False)`——**API-031 正解：只查
机器人相关对**，场景静止对（table↔cube）不再让空旷目标恒 `blocked`；`samples<2` → `ValueError`）；
`fk(...)` / `_apply_joints(qpos)` / `_joints_at(d)`。

**实测**（`tests_lulusim/test_b5_primitives.py`，11 例；so101 home 起）：
`fk("tcp") == get_tcp()`（逐位相等）、`palm` 距 101.9mm；
`ik([0.30,0.10,0.30])` → `converged=True, error_m=9.18e-5, iterations=11`；
不可达 `[-0.30,-0.30,0.30]` → `converged=False, at_limit=['shoulder_pan'],
error_m=0.227`；`max_step=0.05` 单步 ‖Δq‖∞ ≤ 0.05、奇异处无 NaN；
`servo_to_pose([0.30,0.10,0.30])` → `reached=True, error_m=0.00117 (1.2mm),
sim_time=0.275, iters=55`（墙上 0.12s）；不可达 `[0.9,0.9,0.9]`（timeout=0.15）
→ `reached=False`；带桌场景 `safe_descend([0.05,0.15,0.10])` → `blocked=True`
（首撞 `index=16, t=0.267, g1='desk_geom', g2='geom32', dist_m=-0.0042`，
`worst_m=-0.1102`）且 `target_reached=False`；`safe_descend([0.30,0.10,0.30])`
→ `blocked=False, target_reached=True`。

`lap_count()/is_finished()/lap_times()` 属 b7 循迹模板（§2.14 待写）。

### 2.13 A1 实时推帧服务 + A2 控制上行（`lulusim/live.py`，M1b 体验缺口②，已交付）

- 落点：**L5 新模块 `lulusim/live.py`**（零引擎 import；只消费 `Sim` 公共面）。
  CLI：`python -m lulusim.live --preset so101 --port 8675`
  （`--preset so101|track|quad`、`--scene xxx.json`、`--hz`、`--rate`、`--paused`、`--engine`、
  `--allow-origin ORIGIN`（可重复，追加 Origin 白名单））。
- 依赖：`websockets>=13`（**可选** `pip install 'lulusim[realtime]'`；`start()` 才惰性
  import，缺失时显式 `ImportError` 指明安装方式，不静默降级）。
- 绑定：**仅回环**（安全红线 P0，见下「安全红线」）。WS `ws://127.0.0.1:<port>/ws`（默认 8675，`--port 0` 随机）；
  HTTP `GET /health` → 200 JSON `{ok, engine, engine_version, paused, rate, hz, seq,
  sim_time, revision, clients, commands}`（`Content-Type: application/json`）。

**安全红线（ARCH-RT-001 v0.1.1-alpha §1/§6，P0，已补）**

1. **只绑回环**：`host` 只接受 `127.0.0.1` / `::1` / `localhost`（`LOOPBACK_HOSTS`）。
   其它值（`0.0.0.0`、局域网地址、空串）→ `LiveServer(...)` **构造即 `ValueError`**；
   `start()` 再校验一次（防构造后改属性）；CLI `--host 0.0.0.0` → 打印
   `[lulusim.live] 拒绝启动：…` 并返回码 **2**，**不 bind、不建 Sim**（无后门）。
   理由：本机 WS 无鉴权，绑到局域网 = 同网任意主机可发 `set_ctrl` 控制仿真。
2. **Origin 白名单**：WS 握手期在 `_process_request` 校验 `Origin` 头：
   - **无 `Origin` 头 / 空串（CLI、脚本客户端）→ 放行**；
   - `Origin` 是 `http(s)://<回环主机>[:port]`（主机 ∈ `127.0.0.1` / `localhost` / `::1`，
     端口不限）→ 放行（前端静态页常起在另一个端口，如 `http://127.0.0.1:5173`）；
   - `allow_origins=[...]` / `--allow-origin` 显式追加的来源 → **精确匹配**放行；
   - 其余（`http://evil.example.com`、`Origin: null`、畸形串、带路径/userinfo 的串）
     → **HTTP 403 拒握手**（客户端 `websockets` 侧看到 `InvalidStatus` 403，
     body 为 `{"ok":false,"error":"E_ORIGIN","message":…}`）；不会进入 handler。
      - `/health` 仍 200（GET，不受 Origin 限制；`/health` 里 `clients` 只统计已握手连接）。
3. **端口占用友好提示**（客户视角）：端口已被占用时 `start()` 抛 `PortInUseError`
   （`OSError` 子类，跨平台 errno 98 / 10048），CLI 打一行
   `[lulusim.live] 启动失败：[Errno 10048] 端口 <N> 已被占用，请换 --port 其它端口，或先关闭占用该端口的进程`
   并返回码 **3**（不裸 traceback、不吐栈）；其它 bind 失败同样友好提示返回 3。

**下行（服务→前端）——直接复用快照协议消息原样 dict（前端消费面零改动）**

| 时机 | 消息 | 字段 |
|---|---|---|
| 连上立刻（每次连接都发，同 revision 重连重放） | `scene` | `= sim.scene_message()` 原样（`type/version/revision/scene_id/engine/qpos_layout/qvel_layout/bodies/assets/sites`；assets=正式出口 17 mesh） |
| 随后按节拍 / step / reset 后 | `state` | `= sim.snapshot_with_diagnostics()` 原样（`type/seq/sim_time/qpos/qvel/xfrc/sensors/ctrl/engine_tick_ms/events`）；**带 `engine_tick_ms`**（墙钟诊断，前端延迟提示用；`.simrec` 录制口径仍不带） |
| `sim.revision` 变化（B14 运行时编辑后） | 先 `scene` 再 `state` | 同 seq 语义不变；前端按 `revision` 判断重建场景图 |
| 每条上行命令 | `ack` | 成功 `{"type":"ack","cmd":..,"id":<回显或 null>,"ok":true,...}`；失败 `{"type":"ack",...,"ok":false,"error":{"code","message","available"?}}` |

**上行（前端→服务）：`{"type":"cmd","cmd":"<名>","id":<可选>}`**

| cmd | 参数 | ack 附加字段 | 失败码 |
|---|---|---|---|
| `pause` | — | `paused:true` | — |
| `resume` | — | `paused:false` | — |
| `step` | `n` int 1..10000（默认 1） | `steps, seq, sim_time`（跑/停都执行并推 1 帧） | `E_ARGS` |
| `reset` | — | `scope:"scene", seq, sim_time:0.0, note` | — |
| `set_rate` | `rate` 0.05..64 | `rate` | `E_ARGS` |
| `set_ctrl` | `robot` str, `target` `{执行器名:数值}` | `robot, applied:[名], ctrl:{名→值}`（ctrlrange 自动 clamp） | `E_ARGS` / `E_NAME` |
| `set_wheels` | `car` str, `wl`, `wr` 数值 | `car, wl, wr`（SimpleCore） | `E_ARGS` / `E_NAME` / `E_CAPABILITY` |
| `status` | — | `= /health` 去掉 ok | — |
| `set_option` / `run_script` | **未实现（schema 留位）**：`set_option` 随 b6 B14；`run_script` M2 | — | `E_CMD_UNKNOWN` |

失败码：`E_CMD_UNKNOWN`（附 `available` 全命令名）/ `E_ARGS` / `E_NAME`（附 `available`）/
`E_CAPABILITY` / `E_CMD_FAILED` / `E_JSON`（上行不是合法 JSON）。**坏消息不杀连接**。

**语义与口径（实话）**

1. `reset`（`Sim.reset()`，新 API）是**场景级**：整场景回搭建初始位形（qpos/qvel/ctrl/time）
   + `events` 清空 + `sim_time` 归 0（新回合）+ `robot.reset("home")` 不用于此；
   **`seq` 不归零，且 reset 自身 +1**（协议 §2.4 state 的 seq 必须严格递增；reset 后
   广播的那一帧 seq 比上一帧大 1，前端丢帧检测不会误报倒退）。`robot.reset("home")` 仍是
   「只复位本机器人关节段」（§2.6，API-025），两者名字相近、作用域严格不同。
2. `seq` = 「已执行物理步数」+ reset 占位（reset 后 seq 增量 ≠ 物理步数，只在 reset 处差 1）。
3. 节拍：`hz` 帧/墙秒（1..240，默认 60）；`rate` 仿真秒/墙钟秒（默认 1）。墙钟增量
   × rate 累积为「仿真时间债」→ 按 `sim.physics_dt`（`Sim.physics_dt`，MuJoCo=0.005 /
   SimpleCore=0.005）取**整数物理步**（不切半步）；单帧步数上限 = `4*rate/(hz*dt)`
   （卡顿后**丢债重建节拍**，不追帧雪暴）。绝对时刻节拍（扣掉步进耗时）。
4. **暂停时不发 state**（连接保持；`step` 仍可单步）；`clients==0` 时**不推进仿真**
   （首个客户端连上看到的是近 t=0 的状态）；连上即使暂停也先得 1 scene + 1 当前帧。
5. 多客户端：**同一帧（同一 seq，同一份 JSON 文本）广播**给所有连接，不各自步进。
6. `ack` **先于**该命令触发的帧广播到达客户端（客户端读顺序：ack → state）。
7. `--preset so101` = 地面+桌(top 0.4)+so101(home)+块(0.42，TCP 正下方)；`--preset track` =
   SimpleCore 赛道+小车+灰度 5 路；`--preset quad` = 地面+四旋翼(drone)+起降坪+3 航点柱
   （MuJoCo，dt=0.002；/health `presets` 注册表出口含 quad，前端选择器不硬编码名单）。
8. 未做（诚实声明）：鉴权（仅绑 loopback，无 token）；TLS；二进制帧；`run_script`；
   `set_option`（属 b6 B14 同路径，届时随 runtime edit 一起）。

**实测**（`tests_lulusim/test_live_server.py` 27 例，真起端口真 WS 客户端）：
首帧 scene 后 state（assets 1 资产 17 mesh；`xfrc` 长 = 7×bodies、world 槽恒等）；
流式 2s rate=1→ sim/wall=1.000（frames 61）、rate=2→ 2.039；
step n=1+7 → seq=8、sim_time=8*dt；暂停 0.4s 窗口 0 帧、resume 复流；
reset 后 qpos 回 home（shoulder_pan=0、elbow 0.4735）、sim_time=0、seq 仍递增；
set_rate 4x 实测速度 2.5–5.5 区间；set_ctrl clamp 到 1.91986、未知机器人 → `E_NAME`
+available `['arm']`；坏 JSON/未知命令后连接仍可用；两客户端同帧逐字段相等；
无客户端 0.4s 后 seq=0/sim_time=0；`/health` 200 `application/json`；
SimpleCore 循迹 preset：set_wheels 后车前进、reset 回 (0,0,0)。
**安全红线（P0，8 例 + 端口占用 1 例）**：`host=0.0.0.0` / `::` / 局域网 IP / 域名 /
空串 / None → `ValueError`；构造后硬改 `srv.host="0.0.0.0"` 再 `start()` 仍被拒；
`127.0.0.1` / `localhost` 可绑；CLI `--host 0.0.0.0` → 返回码 2 且端口未起；
`Origin: http://evil.example.com` / `https://evil.example.com` / `http://127.0.0.1.evil.com` /
`null` → 握手 `InvalidStatus` 403 且 `/health` 的 `clients` 仍为 0；
`Origin: http://127.0.0.1:<任意端口>` / `http://localhost:<任意端口>` / `https://127.0.0.1:8443` /
`http://localhost` → 正常连上拿 scene+state；无 Origin 头 → 放行（`status` 可用、`/health` 200）；
`allow_origins=["http://frontend.example.com:5173"]` 精确追加 → 该来源放行、同主机其它端口仍 403。
**端口占用**：`start()` 抛 `PortInUseError`（`"已被占用"` + 端口号），CLI 返回码 3、
输出 `启动失败：[Errno 10048] 端口 N 已被占用…`、无 `Traceback`（子进程实测 rc=3）。
CLI 实测（port 8675）：`/health` 200；WS 首帧 scene(17 mesh) → state(seq 0)。

---

## 3. EngineBackend Protocol v1.1（additive，待批）

见 `lulusim/backends/base.py`（`PROTOCOL_VERSION = "1.1-draft"`）：
v1.0 七方法签名不动；新增 `edit_scene(h, ops) -> Handle` + `capabilities.runtime_edit`。
当前两后端均 `runtime_edit=False` 且 `edit_scene` 抛 `CapabilityError`（不静默 no-op）。
Handle 失效机制：`Handle.invalidated` + `check_valid()`（B14 负向用例前置）。

---

## 4. 架构师确认结论（v1.7，8a58653，2026-12-30）

1. `engine_version` 由 backend 暴露（L1 之外零引擎 import）——**已批准**，纪律单测全仓库零例外。
2. `Entity.params` 透传（`add_car(params=…)` / `add_track(**track_params)`）——**已批准写入契约**，
   标注 SimpleCore 专属扩展点。
3. `ScriptEngine` 混合脚本（`grading` 插件口）——**随 b7**，本稿不收。
4. `snapshot()` 剔除 `engine_tick_ms` 的确定性口径——与钱端方消费面会签中（已发样例）。
5. `effective_option` 走 `.simrec` meta（scene 消息严格 v1.0-frozen 不加非协议键）——**已批准**。
6. 场景文件 schema（`lulusim.scene` + `schema_version` + `protocol_version`）——b1 自定，
   对齐协议 §0 数值规范与 §0.5 id 稳定性；如架构师要求改文档结构，改动集中在 `core/scene_io.py`。

## 5. 变更记录

- v0.1（a711a94 / 3715936 / 4fb382a）：初稿 + G1 meta 落点 + §2.6 reset 语义（API-025 实证）。
- v0.2（b1/b2/b4 交付时）：批准状态回填（v1.7）；新增 §2.7 `Robot` 门面（b1/b2/b4）；
  `Scene.save/load` 交付细节；G1「显式值不得被默认吞噬」口径；revision 初值=1。
- v0.3（b3 交付时）：`set_gravcomp` 走 spec+recompile；新增 §2.8 按名迁移路径（b3/b6 共用）、
  §2.9 两条实测事实（step 后位置刷新、gravcomp 数组单向可改性，G7 输入）。
- v0.4（M1b 体验缺口交付）：新增 §2.10 scene.assets 出口（协议已有字段填值：
  name==geom.mesh 带前缀 / url=glb/短名.glb / triangles=mesh_facenum / license 就地判定 /
  出口覆盖防线）；取景判断落字（协议冻结不加字段，修消费端首帧取景剔除 plane）。
- v0.5（b5 API-021a 交付）：新增 §2.11 `SanityThresholds`（可配置可查询）+ `solver_warning`
  payload 增 `threshold`/`violations`/`position_m`（会签承诺）；SimpleCore seq 改逐物理步；
  双后端共用 `core/sanity.py` 判定；场景文件 schema 增 `sanity` 字段。
- v0.6（b5 B10 原语集交付）：§2.12 由「草案不落码」改为已交付表（`robot.fk/ik/
  servo_to_pose/wait_until_reached/safe_descend` 签名、返回键、默认 `frame="tcp"`、
  `safe_descend` 被挡回退语义、L1 `RobotView` 支撑方法、实测数字 11 例）。
- v0.7（M1b 体验缺口② 实时化 A1+A2 交付）：新增 §2.13 `lulusim/live.py` 实时推帧
  WS 服务（下行复用 scene/state 原样 dict，带 engine_tick_ms）+ 控制上行 ack 协议
  （pause/resume/step/reset/set_rate/set_ctrl/set_wheels/status）；`Sim.reset()`
  场景级新回合（seq 不归零）+ `Sim.revision` + `Sim.physics_dt`；两后端 L1 `reset(h)`；
  SimpleCore 灰度 rng `reset()`；pyproject `[realtime]` 可选依赖；实测 18 例。
- v0.8（ARCH-RT-001 v0.1.1-alpha 两条 P0 安全红线补齐）：`host` 仅回环
  （`LOOPBACK_HOSTS`，非回环 `ValueError` / CLI 返回码 2）+ WS 握手 Origin 白名单
  （回环源任意端口放行 / 无 Origin 放行 / 其它 403 + `E_ORIGIN` / `allow_origins`
  与 `--allow-origin` 精确追加）+ 端口占用友好提示（`PortInUseError`，CLI 返回码 3，
  不裸 traceback）；实测 27 例（+8 安全红线 +1 端口占用）。
- v0.9（V1 D2 quad preset 交付，§5-R1 CTO 判据）：`Scene.add_quad`（MuJoCo 真动力学
  资产 `quad_platform.xml`，gravcomp 显式关闭例外）+ `PRESETS+=quad` + live 零新命令
  （set_ctrl t1..t4 单位 N）+ `Robot.get_pose()/get_twist()/mass` 姿态可读公开面 +
  `lulusim.tasks.QuadController` 闭环 helper（混控 `verify_against()` 可查询）+
  `examples/quad_hover.py`；events **排空式**读取口径写死（§2 表）；API-029
  `add_object(pos=None)` 显式 ValueError 同批已交（a28e62f）；实测 quad 12 例
  （悬停 2.42cm / 航点 ≤0.50cm / 自由落体负向 / clamp 可观测 / 存读往返 / live 集成）。
- v0.10（API-031/032/033 随批收账）：**API-031** penetration 归因分组——
  `contact_pairs` 每对加 `scope` 三分类（归因按 geom 所属 **body** 名前缀，无名
  geom 引擎自动名不算场景件）、`penetration_report` 顶层加 `worst_robot_m`
  （默认 `include_scene=True` 行为不动）、`sweep_penetration` 只查机器人相关对
  （修 safe_descend 空旷目标恒 blocked，根因=table↔cube 静止对混入）；
  **API-032** `GeomSpec` 构造即形状感知校验（元素数/正值/未知名；sphere 收标量
  与 (r,)、三元组显式拒绝并注明「引擎静默丢弃」；`add_object` 同步归一标量 size）；
  **API-033 终裁①**：ctrl clamp 不产生 event 定为**显式例外**（§2.7 set_ctrl 行），
  quad 单测锁死「超程步进 events 恒 0」+ 活通道反证防永真；ARCH-RT-001 §2.2
  同句例外随 main 合并落稿。新增 `tests_lulusim/test_api031_032.py` 9 例
  （全量 152 passed）。
