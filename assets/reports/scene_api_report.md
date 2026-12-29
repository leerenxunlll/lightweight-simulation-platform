# FR-23 场景搭建 API 实测报告（AC-C6，纯代码 MjSpec）

- 执行：艾皮安（dev/ai-pian）
- 环境：Windows 11 / Python 3.13 / mujoco 4.2.0 / numpy 2.6.0（核显离屏渲染）
- 脚本：`assets/scene_builder_demo.py`（本报告数据全部真实运行产生）
- 运行：`python assets/scene_builder_demo.py` / `--viewer`
- 产物：
  - `C:/Users/XUN/WorkBuddy/lulu-wt-ai/assets/out/scene_builder_demo.mp4`（960×544 H.264，235 帧）
  - `C:/Users/XUN/WorkBuddy/lulu-wt-ai/assets/out/scene_overview.png`（场景俯视相机出图，640×480）
  - `C:/Users/XUN/WorkBuddy/lulu-wt-ai/assets/out/scene_wrist_cam.png`（SO-101 腕部相机出图，640×480）

## 验证结论：MJCF 程序化拼装可行（MjSpec API，零手写 XML 字符串）

| 规格 §4 要求 | 实测 | 证据 |
|---|---|---|
| 1. 建场地（地面+桌面+障碍） | **通过** | `worldbody.add_geom`（plane）+ `add_body/add_geom`（桌 box、障碍 cylinder），全 API |
| 2. 同一物理世界 ≥2 机器人、位姿可编程 | **通过** | `MjSpec.attach(so101, prefix="so/", frame=add_frame(pos=…))` + UR5e 同法；nq=12 nu=12 nbody=18，双臂各 6 执行器独立驱动，同场步进无冲突 |
| 3. 挂传感器（相机+接触/位置读数） | **通过** | ① 场景相机 `add_camera` + SO-101 自带 wrist_cam 双相机离屏出图（PNG 落盘，色彩分布验证非空白：3535/2312 唯一色）；② framepos 传感器读数与 site_xpos 完全一致 [0.2446, 0.149, 0.4458]；③ touch 传感器读数 **0.589N = 0.06kg×9.81**（物块-地面接触，理论值精确吻合） |
| 4. step 运行 | **通过** | 双臂展开→保持→收回 8.0s 仿真，墙钟 3.0s（~3x 实时，纯 CPU）；viewer 模式冒烟存活 12s 无异常 |

## API 面缺口清单（平台用户视角，M1 L2/L5 契约设计直接输入）

以「平台用户要做什么」对照「现在必须手写什么」，按痛点排序：

### G1 资产挂载语义（高优先）
- **attach prefix 是纯字符串拼接**：`prefix="so"` 得到 `soshoulder_pan`，要目录式
  命名必须自己写 `"so/"`。用户不知道这个约定就会寻址失败。
  → L2 应封装 `place_robot(asset, name, pose)`，内部统一命名空间与分隔符。
- **attach 不继承子模型 option**：timestep/noslip_iterations/integrator/impratio/cone
  全部保留父值，仅打 warning。SO-101 的 elliptic+impratio=10 抓持参数若父场景
  没设，抓取行为静默劣化。→ L2 需要「场景求解参数策略」（合并/覆盖规则显式化）。
- **执行器名与关节名不一致**（UR5e：actuator `elbow` vs joint `elbow_joint`）。
  用户按关节名找执行器直接 -1。→ L2 应提供 `robot.actuators` 语义映射表。

### G2 坐标系与位姿（高优先）
- attach frame 的 pos/quat 是父世界系；子模型内部 tcp/site 读数也是世界系。
  用户做「相对机器人基座的目标点」必须自己减基座偏移（本 demo IK 就踩了这坑）。
  → L2 应提供 `robot.base_pose`、`world↔robot` 坐标变换、`tcp_pose(robot)`。
- **qpos/dof 布局不可假设**：场景 freejoint 排序决定 qpos 分段；IK 雅可比列必须按
  `jnt_dofadr` 取。→ L2 必须暴露 `robot.qpos_slice/dof_slice`，禁止用户裸切 qpos。

### G3 传感器（中优先）
- **touch site 必须挂可动物体**：weld 到 world 的基座与地面接触被 MuJoCo 过滤，
  touch 恒 0（实测踩坑）。→ L2 文档必须写明；封装 `add_contact_sensor(body)` 时
  自动校验 body 可动。
- 相机出图要自建 Renderer + update_scene(camera=name) + render()，且离屏尺寸受
  `visual.global.offwidth/offheight` 限制（默认 640×480，960 宽录制直接抛异常）。
  → L2 应封装 `camera.snapshot(name)` 并自动管理帧缓冲尺寸。
- framepos/touch 传感器读数要手查 `sensor_adr` 切 `sensordata`。
  → L2 应提供 `sensor.read(name)` 带量纲元数据。

### G4 场景元素（中优先）
- 地面/桌/障碍全部要用户知道 `mjtGeom` 枚举与 size 语义（plane size 是半宽、
  cylinder size[2] 恒 0、box size 是半长）。→ L2 应提供
  `add_ground()/add_table(w,d,h)/add_obstacle(shape,…)` 语义化构造器。
- 物块初始化必须底面贴支撑面（+1mm 悬空会产生沉降位移，A4 体检超阈）。
  → L2 `add_object(on=surface)` 应自动计算贴面高度。

### G5 运行与录制（低优先，showcase common.py 已部分覆盖）
- PhaseRunner/OffscreenRecorder 目前是 spike 私有代码且 OUT_DIR 是模块全局，
  重定向输出目录要改模块变量（hack）。→ L5 录制 API 需要显式 out_dir 参数。
- `--viewer` 与离屏互斥切换目前由脚本自己 if/else。→ L5 应统一
  `sim.run(record=…, viewer=…)`。

### G6 现在做不到 / 需 L2 补齐的能力
- **运行时增删物体**：MjSpec 修改后须 recompile（model/data 重建，状态丢失）。
  「仿真暂停时摆一个新物块再继续」当前无现成 API——需要 L2 设计
  spec 缓存 + 状态迁移（qpos 按名字重映射）。这是 GUI 拖拽摆放的核心依赖。
- **URDF 导入**：mujoco 直接读 URDF 但 package:// 网格路径需 ROS 包解析；
  无「URDF→体检→补 tcp/home→入库」管线（A11/A4 增强的自动化）。
- **多机器人控制器隔离**：ctrl 是全局扁平数组，两臂各写各的段靠用户自律。
  → L2 `robot.set_ctrl(q)` 应封装寻址与限位 clamp。

## 模型边界（诚实声明）

- 机器人为真实资产平台增强版（so101_platform.xml / ur5e_platform.xml，许可见
  vendor/LICENSE）；场地几何为演示量级。
- 本 demo 验证「程序化拼装+传感+步进」可行性，不做抓取判定（抓取见
  real_arm_demo_report.md）；双臂运动为关节空间正弦插值，无碰撞回避规划。
- viewer 验证为 12s 进程存活冒烟（自动化），非人工交互全时长。

## 结论

**FR-23 当前阶段（MuJoCo Python API + MjSpec 组装）能力验证通过**：纯代码建场地、
双真实机器人同世界可编程放置、相机/位置/接触三类传感器读数正确、物理步进与
录制全链路可用。上述 G1–G6 缺口即 M1 L2/L5 封装的契约面清单（与 API 测试员
反馈合并，见 docs/m1-api-contract-checklist.md）。
