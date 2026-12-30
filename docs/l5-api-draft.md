# L5 用户 API 草案（ARCH-L5-001 v0.1-draft）

- 撰写：研发与架构部 · 艾皮安
- 日期：2026-12-30
- 依据：ARCH-WBS-001 v1.0 §1（lulusim 单包 L1–L5 分层，命名 `lulusim`）；
  ARCH-M1-001 v1.6/v1.7（B1–B14 / G1–G6 / §2c 判据）；ARCH-SNAP-001 v1.0-frozen；
  高见远 2026-12-30 四点批复（①a–f）。
- 状态：**草案，待架构师逐条批**；本稿全部签名与 a1/a2/a3 已交付实现一致
  （commit d0ec7f0，35 单测 + 干净 venv 冒烟 PASS）。

---

## 0. 门面导出面（`import lulusim`）

```python
import lulusim
lulusim.__version__             # "0.1.0.dev0"
lulusim.Sim / Scene / Pose / SolverOptions / State / Command / Capabilities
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
| `save(path) / Scene.load(path)` | **M1b b1 交付** | — | 文件必须带 `schema_version`；schema 对齐协议 §2.1 scene 消息（批复①c） |
| `get(name)` | — | Entity | 查无名抛 `NameNotFoundError` |

`Entity.pose` / `Entity.geom` 均为平台自有类型（`Pose`、`GeomSpec`），可查询。

### 2.2 `SolverOptions`（G1 合并面）

`timestep` / `integrator` / `noslip_iterations` / `impratio` / `cone` /
`iterations` / `ls_iterations`——全部 `None` = 未指定。

**合并规则（批复②，已实现）**：父未指定 → 采纳子资产值（记 log）；
父子均非默认且不等 → `option_policy="error"`（默认）**抛 OptionConflictError
列出冲突字段**；`"parent"` 场景优先 / `"child"` 资产优先。`timestep` 冲突一律报错。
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
| `sim.scene_message()` | dict | 协议 §2.1 scene 消息（**字段严格按 v1.0-frozen，不加非协议键**） |
| `sim.scene_meta()` | dict | `.simrec` meta 扩展位：`effective_option` + `option_log`（G1 可校验落点） |
| `sim.engine_version` | str | 由 backend 暴露（L2–L5 零引擎 import，纪律单测校验） |
| `sim.start_record(path, task_id=None) / stop_record()` | path 必须 `.simrec` | 首行 scene+meta |
| `sim.run(seconds, record=None, hz=60.0)` | — | 物理步长与渲染节拍解耦；返回录制路径 |
| `sim.render_rgb(camera)` | **M1b** | MuJoCo 已实现，L5 暴露待 B4 |
| `sim.robot(name)` / 机械臂控制对象 | **M1b b1** | `get_tcp()/get_ee_pose()/get_ee_envelope()/set_ctrl(dict)/reset("home")/qpos_slice/dof_slice` |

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

## 4. 待架构师确认的开放项

1. ~~`sim.py` 惰性 import 引擎~~ **已按建议改**：`engine_version` 由 backend 属性暴露，
   `test_layer_discipline_no_engine_import_outside_backends` 全仓库零例外通过。
2. `Entity.params` 透传（`add_car(params=…)` / `add_track(**track_params)`）是否写进契约。
3. `ScriptEngine` 混合脚本（`grading` 插件口）不在本稿，随 b7。
4. `snapshot()` 剔除 `engine_tick_ms` 的确定性口径与钱端方消费面会签（已发）。
5. `effective_option` 落 `.simrec` meta（不动 scene 消息）——已按「默认不动冻结协议」实现，
   待架构师追认；如裁可进 scene 亦为 additive 可选字段，改动一处即可。
