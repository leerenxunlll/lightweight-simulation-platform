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
| `sim.read_state() -> State` | — | 统一状态（qpos/qvel/xfrc/ctrl/sensors/events） |
| `sim.read_sensor(name)` | — | 查无 sensor → `NameNotFoundError` 带可用名 |
| `sim.command(target, kind, **values)` | kind ∈ ctrl\|wheels | `ctrl` 值按语义名寻址 + ctrlrange 自动 clamp |
| `sim.snapshot()` | dict | 协议 §2.2 state 消息（确定性流：剔除 `engine_tick_ms`） |
| `sim.snapshot_with_diagnostics()` | dict | 含 `engine_tick_ms`（GUI 性能面板；不进确定性哈希） |
| `sim.scene_message()` | dict | 协议 §2.1 scene 消息（**字段严格按 v1.0-frozen，不加非协议键**）；`revision` 初值 = 1（协议 v1.0.1 澄清，≥1 整数） |
| `sim.scene_meta()` | dict | `.simrec` meta 扩展位：`effective_option` + `option_log`（G1 可校验落点） |
| `sim.engine_version` | str | 由 backend 暴露（L2–L5 零引擎 import，纪律单测校验） |
| `sim.start_record(path, task_id=None) / stop_record()` | path 必须 `.simrec` | 首行 scene+meta |
| `sim.run(seconds, record=None, hz=60.0)` | — | 物理步长与渲染节拍解耦；返回录制路径 |
| `sim.render_rgb(camera)` | **M1b** | MuJoCo 已实现，L5 暴露待 B4 |
| `sim.robot(name) -> Robot` | **b1/b2/b4 已交付** | 机器人门面：`get_tcp()/get_ee_pose()/get_ee_envelope()/reset("home")/set_ctrl(dict)/get_ctrl()/get_joint_positions()/contact_pairs()/penetration_report()/check_self_collision(qpos)/qpos_slice/dof_slice/ctrl_slice/joint_names/actuator_names/tcp_site`（见 §2.7） |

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
| `reset(key="home")` | **只复位本机器人 qpos/ctrl 关节段**（API-025 裁定，§2.6） |
| `set_ctrl(dict)` / `get_ctrl()` | G6：语义名寻址 + ctrlrange 自动 clamp；未知名 → NameNotFoundError 带可用名 |
| `get_joint_positions()` | `{关节短名: rad}` |
| `contact_pairs(include_scene=True)` | 当前接触对 `[{g1,g2,dist_m,penetration}]` |
| `penetration_report()` | `{n_contacts, n_penetrations, worst_m, pairs}`（B8 判据读数） |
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

### 2.6 任务层原语（L4，M1b b5/b7，**草案不落码**）

`robot.ik(target, frame="tcp"|"palm")`  默认 `"tcp"`（批复①e；`palm` 显式且
文档写清 palm−指尖差值 = B6 教训）
`robot.fk(qpos)/servo_to_pose(target, tol=2mm, timeout=3s)/wait_until_reached()/
safe_descend()`（61 采样扫掠）；`lap_count()/is_finished()/lap_times()`。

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
