# MJCF → three.js 转换器预验证报告（真实机械臂资产）

- 文档编号：**FE-CONVERT-001 v1.3**（v1.0 经架构师评审**通过**并独立复核；v1.1 补 geom 索引基准澄清 + g4 JSON 三档同构 + 裁决落盘索引；v1.2 修复 UR5e bench 凭证覆盖回归 + verify.js 权限分离防呆，见 §6 第 10 项；v1.3 增 **§11 M1 a5 转换器工程化** + 四资产回归 CI 断言 + license_url 自动推断修复，见 §6 第 11 项）
- 撰写：钱端方（研发与架构部 · 前端）
- 日期：2026-12-30
- 任务：**#26** UR5e MJCF→three.js 转换器只读预验证（架构师批准先行，不等资产内部管线）
- 评审人：高见远（首席架构师）；协同：艾皮安（资产管线）
- 口径依据：本报告实测按 **ASSET-SPEC-001 v1.4.1**（a0329c2）；评审后规格已升 **v1.5**（34d0d80）
- 协议依据：**ARCH-SNAP-001 v1.0-frozen**（ea0d653）
- **评审状态：通过**（高见远，`dev/gao-jianyuan` 34d0d80：ARCH-LOD-001 v1.1 + ASSET-SPEC-001 v1.5 + ARCH-M1-001 v1.6）。四项待拍板事项**全部批准**，详见 §9.3。
- 代码与产物：`spike/asset-convert/`（分支 `dev/qian-duanfang`）

> **纪律声明**：本文所有数字均由本机真实运行产生，脚本与原始结果 JSON 已归档可复现。
> 排查过程中被弃用的错误方法与无效数据一并记录（§6），不以「试出来的正确结果」掩盖过程。
> 生产环境改动与最终选型列「待老板拍板」。

---

## 0. 结论先行（TL;DR）

1. **转换器路线可行，且是 A 路线最大未验证项的正式消化**。三份真实资产（UR5e / SO-101 / rebot）全部走通 `MJCF → GLB + scene/state` 链路，覆盖 **OBJ 与 STL 两种源格式**。

2. **目视一致性判据达成，且用比目视更硬的数值判据证明**：
   - 逐 geom 世界位姿：位置误差 **0 m**、旋转矩阵元素误差 **0**（判据 ≤1e-4）
   - **投影级**（本报告新增判据）：同批 mesh 顶点经各自相机投影，**最大像素偏差 0.0000px**
   - 三资产 × 2 视角全部 PASS，详见 §3。

3. **LOD0 全精度直渲在 780M 核显上全工况满帧——LOD1 建议降级为「低端保险档」，非 M1 必做**：
   | 资产 | 实例面数 | draw call | 720p（静/动/无阴影） | 1080p（静/动/无阴影） |
   |---|---|---|---|---|
   | UR5e | 121,783 | 21 | 59.8 / 59.8 / 59.8 | 59.8 / 59.8 / 59.8 |
   | SO-101 | 401,340 | 21 | 59.8 / 59.8 / 59.8 | 59.8 / 59.8 / 59.8 |
   | rebot | 267,066 | 24 | 59.8 / 59.8 / 59.8 | 59.8 / 59.8 / 59.8 |

   **额外压测：4 台 SO-101 同场景 = 201 万三角面 / 114 draw call，仍全工况 59.8 FPS。**
   按架构师裁决口径，这可省艾皮安 **0.25–0.5 人月**减面工作量。

4. **发现并修正一个会导致全零件错位的转换器缺陷**（§2）：MuJoCo 编译期把 mesh 重定心到惯性主轴帧，直接用原始 OBJ/STL 顶点会漏掉这层变换。此坑对资产管线同样适用，已同步艾皮安。

5. **group4 碰撞功能件建议白名单导出**（§5）：SO-101 夹持面细节 3 件 / 9,338 面，实测三档视距均有可见差异（全景视距仍有 1.13% 像素差、最大通道差 363），代价仅 +2.3% 面数。

6. **A9 面数预算 5 万对真实工业/教育臂普遍不成立**（三资产分别超 2.4× / 8.0× / 5.3×），但 **A10 全部 PASS**。结合第 3 点，建议 A9 从「硬门禁」调整为「LOD1 触发阈值」——**待架构师与老板拍板**。

---

## 1. 实测环境与口径

| 项 | 值 | 来源 |
|---|---|---|
| 机器 | Windows 11，AMD Ryzen 7 8745HS（8核16线程），**核显 Radeon 780M（无独显）** | 本机查询，沿用 FE-VIEWPORT-001 §1 |
| WebGL 后端 | `ANGLE (AMD, AMD Radeon 780M Graphics (0x00001900) Direct3D11 vs_5_0 ps_5_0, D3D11)` | 每次基准由 `WEBGL_debug_renderer_info` 实测记录，见 `results_*/results.json` 的 `gpu` 字段 |
| 浏览器 | 本机 Edge 无头（`playwright-core` + `channel:'msedge'`），**不加 `--disable-gpu`** | 走 ANGLE→D3D11 硬件加速，与真实 GUI（WebView2）路径一致 |
| Python | 3.13.14；mujoco 4.2.0；trimesh 5.2.6；numpy 2.6.0 | 沿用 M0 环境 |
| three.js | 0.170.0（MIT），本地 `three.module.min.js` + GLTFLoader | 沿用 FE-VIEWPORT-001 |
| MuJoCo 离屏 | `MUJOCO_GL=wgl`（实际分发 GLFW 后端，BUG-003 口径） | 架构师已核实 |

### 1.1 资产来源与许可（逐目录读 LICENSE 原文）

| 资产 | 目录 | 许可 | 版权 | LICENSE 来源 |
|---|---|---|---|---|
| UR5e | `universal_robots_ur5e`（Menagerie） | **BSD-3-Clause** | ROS Industrial Consortium / Universal Robots | [LICENSE](https://github.com/google-deepmind/mujoco_menagerie/blob/main/universal_robots_ur5e/LICENSE) |
| SO-101 | `robotstudio_so101`（TheRobotStudio） | **Apache-2.0** | The Robot Studio | [LICENSE](https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE) |
| rebot | `seeed_rebot_devarm`（Seeed Studio） | **MIT** | Seeed Studio | [LICENSE](https://github.com/google-deepmind/mujoco_menagerie/blob/main/seeed_rebot_devarm/LICENSE) |

> 许可口径更正记录：我在任务初期把 Menagerie UR5e 误写为 Apache-2.0，经架构师纠正为 **BSD-3-Clause**，已 curl 核实原文。本报告按纠正后口径书写。
> 资产文件取自艾皮安 worktree `lulu-wt-ai/assets/vendor/`（其 manifest.json 有逐文件 sha256）。我另做过 UR5e 20/20 OBJ 完整性校验 PASS——起因是我自行并行 curl 下载时 13/20 文件被截断（如 `shoulder_0.obj` 966KB vs 远端 2.9MB），改用本地 vendor 后解决。

### 1.2 可见性口径（ASSET-SPEC-001 v1.4.1）

**渲染可见 = `geom_group ∉ {3,4}`**：group 0 默认类 / 1 / 2 计入；group 3 纯碰撞、group 4 碰撞功能件不计。

- **不能按 `group==2` 过滤**：xArm7 连杆主体走默认类（无 visual class，contype=1）兼作显示；SO-101 `wrist_camera_lens` 是 group1 cylinder。只认 group2 会漏件漏面。
- **A10 计全部渲染 geom（含基本体）**，不只 mesh。
- 我的转换器首版用 `group==2`，收到艾皮安与架构师口径后改为 `∉{3,4}`，并加 `--include-group4` 白名单开关（§5）。

### 1.3 面数双口径（避免歧义，务必区分）

| 口径 | 定义 | 用途 |
|---|---|---|
| **实例面数** instanced | 每个渲染 geom 各自计其 mesh 面数，同一 mesh 被多 geom 复用时**重复计** | **GPU 负载口径**，A9 预算与帧率评估用此 |
| **去重面数** unique | 唯一 mesh 面数之和 | 资产包体积口径 |

SO-101 两者差异显著：**401,340 实例 / 325,020 去重**（夹爪与电机壳多处复用同一 mesh）。此前流转的 410,678 / 334,358 含 group4，已按 v1.4.1 废弃。

---

## 2. 转换器核心缺陷与修正（最重要的技术发现）

### 2.1 现象

首版转换器用 `trimesh.load(obj)` 直读原始顶点导出 GLB，渲染结果与 MuJoCo 原生 viewer **对不上**：正前方标准视角下 urblue 肩盖顶 three `y=241` vs native `y=303`，**差 62px ≈ 0.21m 世界高度**；x 方向却几乎一致（three 569–663 vs native 580–654）。

先后排除：GLB 额外变换、相机距离/朝向（`centerNDC≈(-0.028, 0.0007)` 机器人中心在画面正中）、fovy 语义（lookat 扫描实测位移 131px ≈ 理论 130px，证实 MuJoCo fovy45 = three fov45）、材质颜色、DOM 调试框污染、光照欠曝。均非根因。

### 2.2 根因：MuJoCo 编译期的 mesh 帧重定心

停止像素反推，改用**编译期顶点逐点比对**，得到确定关系式：

```
v_compiled = R(mesh_quat)ᵀ · (v_raw − mesh_pos)
```

实测三个零件逐顶点最大误差：

| mesh | 上式（正确） | 反向式 `mesh_pos + R(mesh_quat)·v_raw`（错误） |
|---|---|---|
| base_0 | **4.1e-9 m** | 0.163 m |
| shoulder_0 | **6.0e-9 m** | 0.130 m |
| upperarm_0 | **2.0e-8 m** | 0.424 m |

**UR5e 全部 20 个 mesh 的 `mesh_pos` / `mesh_quat` 都非零**，例如：

```
base_0      mesh_pos=[0, 0, 0.09357]          mesh_quat=[0.42479, 0.56528, -0.42480, 0.56529]
shoulder_0  mesh_pos=[0.00016, -0.00842, 0.04826]  mesh_quat=[0.45741, 0.53989, -0.60699, 0.36175]
```

MuJoCo 编译时把网格**重定心 + 重定向到惯性主轴帧**（便于惯量计算），`geom.pos/quat` 是相对这个**编译帧**而非原始文件帧。漏掉这层，每个零件在 body 内既平移又旋转错位——0.21m 量级偏差由此而来。

### 2.3 修正方案（链路反而更短）

**直接取编译后数据导出 GLB**，不读原始 OBJ/STL：

```python
va, vn = model.mesh_vertadr[i], model.mesh_vertnum[i]
na     = model.mesh_normaladr[i]
fa, fn = model.mesh_faceadr[i], model.mesh_facenum[i]
V = model.mesh_vert[va:va+vn]      # 注意：本版本是 (N,3) 二维数组，不是扁平数组
N = model.mesh_normal[na:na+vn]
F = model.mesh_face[fa:fa+fn]
trimesh.Trimesh(vertices=V, faces=F, vertex_normals=N, process=False).export(glb)
```

收益：
1. 顶点已含重定心 / 重定向 / **scale**，**GLB 天然处于 geom 局部帧** → three 侧只需施加 `geom.pos/quat`，协议不必传 `mesh_pos/mesh_quat`，少一层出错机会。
2. 法线用 MuJoCo 算好的，避免 trimesh 无 scipy 时的顶点法线降级警告。
3. **OBJ / STL 通吃**，不用分格式写两条路径（SO-101 的 STL 与 UR5e 的 OBJ 走同一函数）。
4. `process=False` 必须加，否则 trimesh 焊接/去重顶点会破坏与编译索引的对应。

> 已同步艾皮安（其 rebot tcp site 定位用的正是编译后 `mesh_vert`，与本结论交叉验证一致）。

### 2.4 three 侧实现要点（M1 正式实现可直接复用）

| 要点 | 说明 |
|---|---|
| z-up 承接 | 世界 SI + z-up，three 根节点 `zupRoot.rotation.x = -PI/2`（协议 §0） |
| 四元数序 | 协议 `[qw,qx,qy,qz]` → three `quaternion.set(q[1],q[2],q[3],q[0])` |
| **xfrc 直摆** | body 节点**平铺**挂 `flatRoot`（不嵌套），直接赋世界 pos/quat，**前端零 FK**（协议唯一渲染路径） |
| geom 局部变换 | `inst.position.set(...g.pos)`；`inst.quaternion.set(g.quat[1..3], g.quat[0])` |
| 基本体主轴 | MuJoCo capsule/cylinder 主轴为局部 **z**，three CylinderGeometry 为 y → 需 `rotation.x = PI/2` |
| 光照 | DirectionalLight 3.0 + Ambient 1.2 + `ACESFilmicToneMapping`（首版欠曝，最亮仅 84/通道） |

---

## 3. 目视一致性验证（契约清单 §5.2 判据）

架构师要求「与 MuJoCo 原生 viewer 目视一致」。本预验证环境无法直接目视图片，故设计**两级数值判据**，比主观目视更硬且可自动化回归。

### 3.1 判据一：逐 geom 世界位姿

MuJoCo 侧导出 `d.geom_xpos` / `d.geom_xmat` 作真值（`verify_geom.json`），three 侧取 `getWorldPosition` / `getWorldQuaternion`，统一坐标系后比对。

**判据**：位置误差 ≤ 1e-4 m（0.1mm）、旋转矩阵元素误差 ≤ 1e-4。

| 资产 | geom 数 | 最大位置误差 | 最大旋转误差 | 结果 |
|---|---|---|---|---|
| UR5e | 21 | **0 m** | **0** | PASS |
| SO-101 | 21 | **0 m** | **0** | PASS |
| rebot | 24 | **0 m** | **0** | PASS |

### 3.2 判据二：投影级一致性（本报告新增，建议纳入 §5.2）

**思路**：两侧渲染的几何一致性，等价于「同一批世界空间顶点经各自相机投影后落在同一像素」。这是「目视一致」的数学定义，且不受光照/材质/色调映射差异干扰。

- MuJoCo 侧：编译后 mesh 顶点经 `geom_xmat/geom_xpos` 到世界，再用 `camera.json` 的 GL 相机（pos/forward/up/fovy）做针孔投影。
- three 侧：同批顶点（同采样式 `round(i*(n-1)/max(k-1,1))`，每 geom 至多 64 点）经 `node.matrixWorld` → `camera.project()`。

**判据**：最大像素偏差 ≤ 1px。

| 资产 | 视角 | 采样点数 / geom 数 | 最大像素偏差 | 均值 | 结果 |
|---|---|---|---|---|---|
| UR5e | home | 1280 / 20 | **0.0000px** | 0.0000px | PASS |
| UR5e | front | 1280 / 20 | **0.0000px** | 0.0000px | PASS |
| SO-101 | home | 1152 / 18 | **0.0000px** | 0.0000px | PASS |
| SO-101 | front | 1152 / 18 | **0.0000px** | 0.0000px | PASS |
| rebot | home | 1472 / 23 | **0.0000px** | 0.0000px | PASS |
| rebot | front | 1472 / 23 | **0.0000px** | 0.0000px | PASS |

对比图已归档：`out_*/native_{home,front}.png`（MuJoCo 原生）与 `results_*/three_{home,front}.png`（three，同视角同分辨率，截图前隐藏 DOM 调试框）。

### 3.3 独立交叉复核

为确认「转换器数据正确」而非「校验代码与转换器一起错」，我另用 Python 独立把 `scene.json` 的 body/geom 局部变换与 `state_home.json` 的 xfrc 复合，与 MuJoCo `geom_xpos/geom_xmat` 真值比对：**全部一致（最大误差 3.2e-15）**。两侧独立实现同结论，排除共谋错误。

---

## 4. LOD0 帧率实测（架构师追加的决定性实验）

### 4.1 工况矩阵与结果

每资产 6 工况：{720p, 1080p} × {静态, 动态摆动, 动态+关阴影}，每档采样 6 秒（丢弃前 10 帧冷启动）。

| 资产 | 分辨率 | 动画 | 阴影 | avgFps | avgMs | P95 ms | 渲染三角面 | draw call |
|---|---|---|---|---|---|---|---|---|
| UR5e | 720p | 静 | 开 | 59.8 | 16.71 | 16.8 | 121,785 | 21 |
| UR5e | 720p | 动 | 开 | 59.8 | 16.71 | 16.9 | 121,785 | 21 |
| UR5e | 720p | 动 | 关 | 59.8 | 16.71 | 16.8 | 121,785 | 21 |
| UR5e | 1080p | 静 | 开 | 59.8 | 16.71 | 16.8 | 121,785 | 21 |
| UR5e | 1080p | 动 | 开 | 59.8 | 16.71 | 16.8 | 121,785 | 21 |
| UR5e | 1080p | 动 | 关 | 59.8 | 16.71 | 16.8 | 121,785 | 21 |
| SO-101 | 720p | 静 | 开 | 59.8 | 16.71 | 16.9 | 401,450 | 21 |
| SO-101 | 720p | 动 | 开 | 59.8 | 16.71 | 16.8 | 401,450 | 21 |
| SO-101 | 720p | 动 | 关 | 59.8 | 16.71 | 16.8 | 401,450 | 21 |
| SO-101 | 1080p | 静 | 开 | 59.8 | 16.71 | 16.9 | 401,450 | 21 |
| SO-101 | 1080p | 动 | 开 | 59.8 | 16.71 | 16.8 | 401,450 | 21 |
| SO-101 | 1080p | 动 | 关 | 59.8 | 16.71 | 16.9 | 401,450 | 21 |
| rebot | 720p | 静/动/动无阴影 | — | 59.8 | 16.71 | 16.9 | 267,068 | 24 |
| rebot | 1080p | 静/动/动无阴影 | — | 59.8 | 16.71 | 16.9 | 267,068 | 24 |

**口径说明**：渲染三角面比 A9 实例面数多 2~110 面、draw call 多 1，是因为我的 three 场景另加了一块地板 `PlaneGeometry`（2 三角面）与背景，MuJoCo 原生场景的 floor 也是独立 geom。SO-101 的 401,450 = 401,340（资产）+ 110（地板等场景件）。**资产本体口径以 A9 表为准**。

**UR5e 凭证溯源（v1.2）**：上表 UR5e 六行数据曾被我的一次无 `--bench` 回归运行整文件覆盖清空（详见 §6 第 10 项）。现行 `results_ur5e/results.json` 为 **2026-12-30 真实重跑 `--bench` 的新数据**（六工况全 59.8 FPS，结论与首跑一致；P95 16.8–16.9ms 的抖动分布与首跑略有差异，表已按新凭证更新），文件带 `mode:"bench"` 与 `generated_at` 溯源字段，sha256 `9634ec54d8d3de599bea8a94ad71f1ba6c527f273144aa580630857ae1e445a7`。首跑凭证仍可在 git `0617de3` 中追溯（sha256 `be23ef1996a78519333bb7f38f534712a17d0a8c99093a0faa21f1bf9758c743`）。

### 4.2 多机器人场景压测（LOD1 决策的真正边界）

单臂满帧不代表场景满帧。构造 **4 台 SO-101 同场景**（平移摆放，45 body）：

| 场景 | 渲染三角面 | draw call | 6 工况最低 FPS |
|---|---|---|---|
| 4× SO-101 | **2,015,772**（静态全景） | 114 | **59.8** |
| 4× SO-101（动态，部分出镜） | 1,643,146 | 93 | 59.8 |

**201 万三角面 / 114 call 仍全工况满帧。** 对照 FE-VIEWPORT-001 的 2 万刚体压测（13,801 call / 380 万面 → 8.7 FPS），可见**瓶颈是 draw call 而非三角面数**：114 call 距触顶区（数千 call）尚远。

> 8 台场景已构造（`web_multi8/`，81 body）但**未跑**，不列为实测结论。

### 4.3 结论与建议

1. **LOD0 全精度直渲在本机核显上是舒适区，不是极限区**。三资产 + 4 台多机场景，共 30 组工况全部 59.8 FPS（avgMs 16.71 ≈ 60Hz vsync 上限，P95 16.8–16.9ms 抖动极小）。
2. **建议 LOD1 降级为「低端核显保险档」，M1 不做**。可省艾皮安 0.25–0.5 人月。协议无需改动（`meshes.url` 按档切换即可，双档策略 `docs/asset-lod-policy.md` fc2f9c9 保留）。
3. **LOD1 触发条件建议**（待架构师定稿）：draw call > 800 或实例面数 > 150 万，或检测到低端 GPU（如 Intel UHD 620 以下）。**三角面数不应作为主触发条件**。
4. **诚实边界**：本机是 Radeon 780M（较强核显）。更低端核显（Intel UHD 620 / Vega 8）与 4K 屏未测；`pixelRatio` 未钳制场景未测；未测 8 台以上多机与接触密集场景。这些属 FE-VIEWPORT-001 §6 低配补测清单，M1 实现期补。

---

## 5. group4 碰撞功能件的导出决策（架构师授权前端定）

### 5.1 背景

ASSET-SPEC-001 v1.4.1 把 group4 排除在 A9/A10 预算外。SO-101 有 **3 件 group4 mesh（geom31/43/44，共 9,338 面）**，是 `*_gripper_part0/1` 夹持面细节网格。架构师核查确认 fixed/moving jaw **主体另有 group2 visual mesh**，故不导出不会整体缺夹爪，但可能丢局部细节——授权我按渲染效果决定。

### 5.2 实测：三档视距的开关像素差异

方法：同一相机，用 `mjvOption.geomgroup[4]` 开关渲染两图做像素差（阈值：通道差之和 > 12）。脚本 `test/g4_closeup.py`，图与报告在 `results_g4/`。

| 视距 | 相机距离 | 差异像素 | 占画幅 | 差异区域 bbox 占画幅 | 最大通道差（满量程 765） |
|---|---|---|---|---|---|
| **特写**（夹爪占屏） | 0.180 m | 35,792 | **5.178%** | 40.61% | **428** |
| **中景**（整臂） | 0.450 m | 6,040 | **0.874%** | 6.97% | **401** |
| **全景**（默认工作视角） | 0.612 m | 7,828 | **1.133%** | 11.56% | **363** |

### 5.3 结论：**建议白名单导出 group4**

理由：
1. **即使全景视距也有 1.13% 像素差异、最大通道差 363**（接近满量程一半），属肉眼明确可见，不是「只有特写才看得出」的细节。
2. **代价极小**：9,338 面 = SO-101 实例面数的 **+2.3%**；draw call +3。相对 401,340 面 / 21 call 的满帧余量（§4）可忽略。
3. **夹持面是抓取任务的关键视觉反馈区**。竞赛平台的核心场景是抓放，学生需要通过夹爪与物块的接触外观判断抓取是否成功。丢夹持面细节会削弱这个判断依据。
4. 物理侧不受影响：group4 `contype=1` 参与碰撞由物理引擎负责，前端导出与否与物理无关（架构师已确认）。

**实现方式**（已完成）：转换器 `--include-group4` 开关；导出 geom 带 `functional: true` 标记；统计另列 `functional_group4_geoms` / `functional_group4_triangles_instanced` / `functional_group4_names`，**不占 A9/A10 预算**。前端可按视距或性能档位单独开关这批件。

**建议规格 v1.5 写法**（供架构师定稿）：group4 默认不计入 A9/A10 预算，但**允许资产声明 `visual_functional` 白名单**将其纳入渲染；纳入后另列功能件统计，并计入 draw call 总预算（A10 场景 ≤2000）。

---

## 6. 排查过程中被弃用的方法与无效数据（诚实记录）

保留此节是为了让 M1 实现者不重走弯路，也避免「只报正确结果」掩盖过程。

| # | 尝试 | 为何弃用 |
|---|---|---|
| 1 | 像素颜色掩码 + 轮廓 IoU 判目视一致 | **假阳性**：UR5e 的 MuJoCo haze 与 three 背景都是蓝灰，色相接近 urblue，掩码把整幅背景判成前景 → IoU 0.97 但 bbox 占满全屏（1280×720）。加背景剔除阈值后掩码又变空。**颜色启发式对光照/背景不鲁棒，已删除该脚本**，改用 §3.2 投影级判据。 |
| 2 | 校验代码用 `Matrix4.transpose()` 做基变换 | three 的 `Matrix4.transpose()` 会连齐次平移行列一起转置，破坏 `[3][3]=1`，产生恒定 1.4 的假误差。改用 `Matrix3` / `extractRotation`。 |
| 3 | 基变换写成共轭 `Rzup · Mz · Rzup⁻¹` | **概念错误**：共轭适用于「同一坐标系内换基」，而 z-up 与 y-up 是两个不同世界系。`geom_xmat` 是 z-up 世界系下的绝对朝向，正确式为 **`Rzup · Mz`**（左乘一次）。改正后误差归零。 |
| 4 | 把 `geom_xmat` 当列主序读 | MuJoCo `xmat` 是**行主序**，three `Matrix.set()` 收行主序参数但内部列主序存储。混用会得到转置矩阵。 |
| 5 | `model.mesh_vert[a*3:(a+n)*3]` 扁平切片 | 本 mujoco 版本 `mesh_vert` 是 `(N,3)` 二维数组，应 `[a:a+n]`。首版报 reshape 错。 |
| 6 | 自行并行 curl 下载 Menagerie OBJ | 13/20 文件被截断（`shoulder_0.obj` 966KB vs 远端 2.9MB），trimesh 把 OBJ 读成 PointCloud / 报 broadcast shapes (4,4)(2,2)。改用艾皮安本地 vendor + 完整性校验。 |
| 7 | `MuJoCo Renderer` 直接渲 960×720 / 1920×1080 | Menagerie 默认离屏缓冲 640×480，报 "Image width > framebuffer width"。需注入 `<global offwidth offheight>`；**只改工作副本，跑完删除，不动 vendor 原件**。 |
| 8 | 8 台 SO-101 场景 | 已构造未跑，**不计入实测结论**。 |
| 9 | `g4_closeup.py` 改三档循环时的落盘 | 我把 `json.dump` 那行连带替换掉了，脚本只 print 不写文件 → 归档 JSON 停留旧单档结构，与报告三档表格不同构。**评审时被架构师发现**（他从 PNG 独立重算才确认数据真实）。v1.1 已补回写文件并验证 views 三档。教训：改循环体时确认落盘语句未被吞掉，产出后须回读校验结构而非只看 stdout。 |
| 10 | verify.js 无 `--bench` 回归**整文件覆盖** `results_ur5e/results.json` | 修绝对路径 bug（c2ac65a）后我跑了一次无 `--bench` 的回归验证修复生效，但结尾 `fs.writeFileSync(results.json)` 是无条件整文件覆盖，`results.bench` 为空数组照样落盘 → **6 工况原始凭证 + 满帧 check 条目被清空**（§4.1 UR5e 六行唯一凭证）。**架构师复核 c2ac65a 时拦下**（so101/rebot/multi4 完好，唯 ur5e 丢）。修复（v1.2）：①真实重跑 `--bench` 出新数据（2026-12-30，六工况全 59.8 FPS 全 PASS，溯源见 §4.1）②verify.js 采**权限分离**（与艾皮安对齐的方案 B）：无 `--bench` 只写 `results_verify.json`，`results.json` 仅由真实 bench 运行产生；另加双保险——bench 运行若 0 工况产出则拒写并落 `results_bench_failed.json`。两条路径均实测回归：无 bench 运行前后凭证 sha256 不变，bench 运行正常写入带 `mode`/`generated_at`。**空 bench 拒写分支由架构师单元级实证通过**（8a2c263 复核：三分支测试——空 bench→results_bench_failed.json 且凭证不变、校验→results_verify.json 且凭证不变、正常 6 工况→results.json 合法更新，全部通过；其首版测试脚本自身因比较时机错误误报 FAIL，修正后全过——「测试代码也要被测试」，与本清单教训同族）。教训：**自动化写入必须保护增量数据——「校验工具重跑」与「凭证产出」是两种权限，不可共用一个写入路径**。此为团队第三次同族坑（gravcomp「读回≠生效」、g4 JSON「产出≠落盘」、本次「重跑覆盖凭证」），架构师已列为 M1 管线通用约束，本修复为样板之一。 |

| 11 | a5 工程化回归的 `license_url` 传参缺失 + 缓存键不含元数据 | 四资产回归（主理人代跑）抽查发现五组 `out_*_v2` 的 `stats.json` / `scene.assets[0]` 里 `license_url` 全为空串——原因是我被安全策略拦下那次没有跑完整的 `--license-url` 传参，工程化 CLI 默认 `""`，把「未传参」静默写成「无许可链接」。**根因与 §6 第 9/10 项同族：默认值 ≠ 真实值，缺省不得静默落盘为有效数据**。附带暴露第二个缺陷：`compute_cache_key` 原只哈希依赖文件与口径参数，**asset_id / license / license_url 不在键里**——即使补了参数，缓存命中仍会 `SKIP` 输出旧的空 url 产物（静默错误）。修复（v1.3）：①`KNOWN_LICENSES` 注册表 + `resolve_license()`：显式入参优先，省略时按资产自动推断（so101/ur5e/rebot/xarm7 四条 URL 已联网核实可达）②缓存键纳入 asset_id/license/license_url（改元数据必重转）③补单测 `test_license_auto_resolved_non_empty` + CI 断言「license_url 非空」+ 自校准篡改用例④五组产物全部重转并核验 `scene.assets[0].license_url == stats.license_url` 非空。同时联网核实发现**原报告 §1.1 的 rebot 许可链接 `Seeed-Studio/rebot` 为 404**，已更正为 Menagerie 对应目录（诚实更正：错误出处是我的记录，不是本次引入） |

另有两次命令被本机安全策略拦截（转换器首次重跑、g4_closeup 首跑），按纪律**未重试也未走等价替代**，报主理人在正常环境代跑；代跑产物我已核对并纳入本报告。

---

## 7. A9 / A10 审计表（ASSET-SPEC-001 v1.4.1 口径）

### 7.1 汇总

| 资产 | 许可 | nbody | ngeom | **A9 实例面** | A9 去重面 | **A10 渲染子件** | mesh / 基本体 | 单 body 最大 | A9≤5万 | A10≤64 | GLB 总体积 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| UR5e | BSD-3-Clause | 8 | 30 | **121,783** | 121,783 | **21** | 20 / 1 | 4 | **FAIL**（2.4×） | PASS | 9.6 MB |
| SO-101 | Apache-2.0 | 9 | 51 | **401,340** | 325,020 | **21** | 18 / 3 | 4 | **FAIL**（8.0×） | PASS | 7.7 MB |
| rebot | MIT | 11 | 116 | **267,066** | 267,066 | **24** | 23 / 1 | 4 | **FAIL**（5.3×） | PASS | 6.1 MB |

group4 功能件（另计，不占预算）：SO-101 **3 件 / 9,338 面**；UR5e / rebot 0 件。

#### 7.1.1 geom 索引基准澄清（评审问询答复，跨文档引用必读）

架构师评审时指出：我报 group4 = **geom31/43/44**，而他核 vendor 版为 **30/42/43**，疑似我的导出有 +1 偏移。

**实测查证结论：不是导出偏移，是 MJCF 入口不同。** 我直接编译两个入口对比：

| MJCF 入口 | ngeom | geom0 | group4 索引 |
|---|---|---|---|
| `so101.xml`（机器人本体） | 50 | 无（首个机器人 geom） | **30 / 42 / 43** |
| `scene.xml`（含 floor 外壳） | 51 | **floor** | **31 / 43 / 44** |

`scene.xml` 的 `floor` 占据 geom 0，把后续所有 geom 索引推后 1 位。我的转换器与 `g4_closeup.py` **均以 `scene.xml` 为入口**（与原生渲染基准图同源，必须如此才能对齐相机与场景），故导出 31/43/44 **正确无偏移**。件数与面数（3 件 / 9,338 面）两口径完全一致。

**规范建议（已写入规格备注）**：跨文档引用 geom id 必须注明 **① MJCF 入口文件名 ② ngeom ③ geom0 名称**。我已在 `g4_closeup_report.json` 增加 `geom_index_basis` 字段固化这三项，供 CI 与他人引用时自校验。

> 一般化提醒：Menagerie 类资产普遍是「本体 XML + scene XML 外壳」双层结构，外壳会插入 floor / light / 天空盒等 geom。**凡涉及 geom / body / site 索引的跨文档比对，先对齐入口**。这与 ARCH-SNAP-001 的「body id 终身稳定 + world 槽位」纪律是同一类问题的两面。

### 7.2 UR5e 逐 mesh 面数（A9 明细，供艾皮安引用）

| mesh | 三角面 | 顶点 | GLB KB |
|---|---|---|---|
| base_0 | 2,240 | 6,532 | 180.3 |
| base_1 | 2,598 | 7,523 | 207.8 |
| shoulder_0 | 11,435 | 34,136 | 935.1 |
| shoulder_1 | 2,268 | 6,703 | 184.7 |
| shoulder_2 | 9,587 | 28,142 | 772.9 |
| upperarm_0 | 620 | 1,860 | 51.9 |
| upperarm_1 | 4,255 | 12,727 | 349.2 |
| upperarm_2 | 14,489 | 42,255 | 1,161.2 |
| upperarm_3 | **20,756** | 61,912 | 1,695.3 |
| forearm_0 | 6,540 | 19,489 | 534.4 |
| forearm_1 | 321 | 918 | 26.3 |
| forearm_2 | 3,696 | 10,952 | 301.0 |
| forearm_3 | 4,499 | 12,730 | 352.1 |
| wrist1_0 | 1,149 | 3,305 | 91.9 |
| wrist1_1 | 9,513 | 28,349 | 776.9 |
| wrist1_2 | 6,626 | 19,166 | 527.9 |
| wrist2_0 | 3,451 | 9,961 | 274.9 |
| wrist2_1 | 8,310 | 24,787 | 679.3 |
| wrist2_2 | 8,519 | 24,681 | 679.3 |
| wrist3 | 911 | 2,490 | 70.1 |
| **合计** | **121,783** | 358,618 | 9,852.5 |

完整三资产明细见 `out_*/stats.json` 的 `a9_mesh_table` / `a10_body_table`。

### 7.3 对 A9 预算的建议（待架构师与老板拍板）

**5 万面硬门禁对真实臂普遍不成立**：三资产分别超 2.4× / 8.0× / 5.3×，而**全部满帧**。结合 §4.2「瓶颈是 draw call 而非面数」，建议：

- A9 从「资产准入硬门禁」改为「**LOD1 派生触发阈值**」：超阈值不阻断收录，只标记「建议派生 LOD1 供低端设备」。
- 硬门禁改为 **draw call 预算**（A10 场景 ≤2000 已有）+ 单资产渲染子件 ≤64（已有，三资产均 PASS）。
- 若保留面数门禁，建议阈值上调至 **50 万实例面**（覆盖本次三资产，留 25% 余量）。

> 我未评估 gltfpack/meshoptimizer 减面质量与 Hausdorff 偏差（架构师列为可选项）。既然 LOD0 满帧、LOD1 建议降为保险档，减面工具链评估的优先级应下调；若架构师仍要，我可在 M1 期补，验收线 ≤2mm。

---

## 8. 交付物与复现方式

### 8.1 代码

| 文件 | 说明 |
|---|---|
| `spike/asset-convert/convert_mjcf.py` | 通用 MJCF→three 转换器原型。命令行传模型目录，OBJ/STL 通吃；产出 scene/state/stats/verify_geom/camera/native PNG/GLB；遵循 ARCH-SNAP-001 v1.0-frozen；`--include-group4` 白名单开关；离屏缓冲注入只改工作副本并自动清理 |
| `spike/asset-convert/web/index.html` | three 视口 + 帧率基准 + 逐 geom 数值校验（`?verify=1`）+ 投影采样导出（`window.__proj()`）。URL 参数 `?res=720\|1080&anim=0\|1&shadow=0\|1&cam=home\|front&clean=1&secs=N` |
| `spike/asset-convert/test/verify.js` | 自动化验证：数值校验 + 6 工况帧率矩阵 + 对比截图 + 投影采样导出。自带极简静态服务（不依赖 python http.server） |
| `spike/asset-convert/test/compare_projection.py` | 投影级一致性比对（§3.2 判据） |
| `spike/asset-convert/test/g4_closeup.py` | group4 三档视距开关差异实测（§5.2） |
| `spike/asset-convert/mjcf_convert/` | **a5 工程化转换器包**（`python -m mjcf_convert` 与 `convert()` 库入口同一实现）。详见 §11 |
| `spike/asset-convert/test/test_mjcf_convert.py` | a5 单测 11 例（A13 / 双口径 / 缓存键 / 错误处理 / 许可推断 / META 自校准） |
| `spike/asset-convert/test/assert_ci.py` | **四资产回归 CI 断言**（读归档 JSON 内容判定；`--self-test` 自校准） |

### 8.2 复现命令

```bash
cd spike/asset-convert

# 1. 转换（三资产，模型目录指向艾皮安 vendor）
python convert_mjcf.py <vendor>/universal_robots_ur5e ./out_ur5e \
  --asset-id ur5e --license BSD-3-Clause \
  --license-url "https://github.com/google-deepmind/mujoco_menagerie/blob/main/universal_robots_ur5e/LICENSE"
python convert_mjcf.py <vendor>/robotstudio_so101 ./out_so101 --asset-id so101 --license Apache-2.0
python convert_mjcf.py <vendor>/seeed_rebot_devarm ./out_rebot --asset-id rebot --license MIT
# group4 白名单对比版
python convert_mjcf.py <vendor>/robotstudio_so101 ./out_so101_g4 --asset-id so101 --include-group4

# 2. 装配 web 目录（产物 + three 库）
cp out_ur5e/{scene.json,state_home.json,verify_geom.json,camera_home.json,camera_front.json} web/
cp -r out_ur5e/glb web/

# 3. 数值校验 + 帧率矩阵 + 截图 + 投影采样
node test/verify.js web ur5e --bench   # 产出 results.json（bench 凭证）
node test/verify.js web ur5e           # 仅校验：产出 results_verify.json，不改 results.json

# 4. 投影级一致性
MJCF_DIR=<vendor>/universal_robots_ur5e python test/compare_projection.py out_ur5e results_ur5e ur5e

# 5. group4 视觉取舍
python test/g4_closeup.py <vendor>/robotstudio_so101 ./results_g4

# 6. a5 工程化入口（v1.3，与上面等价，许可元数据可省略自动推断）
python -m mjcf_convert <vendor>/robotstudio_so101 ./out_so101_v2 --asset-id so101
python -m mjcf_convert <vendor>/seeed_rebot_devarm ./out_rebot_v2 --asset-id rebot
python -m mjcf_convert <vendor>/ufactory_xarm7 ./out_xarm7_v2 --asset-id xarm7
python -m mjcf_convert <vendor>/universal_robots_ur5e ./out_ur5e_v2 --asset-id ur5e
python -m mjcf_convert <vendor>/robotstudio_so101 ./out_so101_g4_v2 --asset-id so101 --include-group4
# 相同参数再跑一次 → 打印 SKIP（需 --cache-file 缓存清单）
python -m mjcf_convert <vendor>/universal_robots_ur5e ./out_ur5e_v2 --asset-id ur5e --cache-file convert_cache.json

# 7. 单元测试 + CI 断言（含 META 自校准）
python -W error::ResourceWarning test/test_mjcf_convert.py
python test/assert_ci.py
python test/assert_ci.py --self-test
```

### 8.3 结果产物

- `out_{ur5e,so101,rebot}/`：scene.json、state_home.json、stats.json、verify_geom.json、camera_{home,front}.json、native_{home,front}.png、glb/*.glb
- `out_so101_g4/`：group4 白名单版
- `results_{ur5e,so101,rebot}/`：results.json（**bench 原始凭证**，仅 `--bench` 运行产生，含 GPU 字符串与逐工况数据）、results_verify.json（无 `--bench` 校验运行的独立产物，不触碰凭证）、verify_geom_result.json、projection_compare.json、three_{home,front}.png、three_proj_{home,front}.json
- `results_multi4/`：4 台 SO-101 压测
- `results_g4/`：三档视距开关对比图 + g4_closeup_report.json
- `out_*_v2/`（五组：so101 / rebot / xarm7 / ur5e / so101_g4）：a5 工程化转换产物，JSON/PNG 入库、GLB 不入库
- `results_*_v2/`（五组）：three 侧校验归档（verify_geom_result / projection_compare / results_verify / three_*.png / three_proj_*.json）；**均为 mode=verify 的校验产物，不触碰 bench 凭证**

> GLB 与 PNG 属大文件（三资产 GLB 合计约 23MB）。入库策略见 §9。

---

## 9. 工时估算与待拍板事项

### 9.1 M1 正式转换器工时（前端侧）

预验证已消化最大不确定性（编译帧变换、协议映射、可见性口径、数值验证方法），正式实现主要是工程化：

| 工作项 | 估算 |
|---|---|
| 转换器工程化（错误处理、增量 revision、资产缓存键、CLI/服务化） | 1.0–1.5 人日 |
| three 视口组件化（相机控制器、pick/hover、gizmo、状态机） | 3.0–4.0 人日 |
| 快照消费适配层 + 四条单测锚点（协议冻结要求） | 1.5–2.0 人日 |
| `solver_warning` 等事件显著提示 UI（B11 对策，不得静默吞掉） | 0.5–1.0 人日 |
| 自动化回归（数值校验 + 投影校验 + 帧率基线接入 CI） | 1.0–1.5 人日 |
| **合计** | **7.0–10.0 人日** |

与 FE-VIEWPORT-001 §1.7 的 A 路线 1.5–2.5 人月估算一致（本表仅转换器与视口，不含曲线面板/编辑器/GUI 壳）。

### 9.2 原始拍板建议（v1.0 提出，裁决见 §9.3）

1. **LOD1 是否降为保险档**（我建议是；省 0.25–0.5 人月）——架构师裁决，老板拍板排期。
2. **A9 面数门禁是否改为 LOD1 触发阈值**（§7.3）——影响资产准入规格。
3. **group4 白名单导出**（我建议导出，§5.3）——架构师规格 v1.5 定稿。
4. **GLB/PNG 入库策略**：建议 GLB **不入库**（可由 MJCF + 转换器随时重建，23MB 二进制会撑大仓库），只入库 stats.json / 结果 JSON / 对比 PNG（约 2MB）与代码。若需 GLB 供他人直接取用，走资产发布渠道而非 git。
5. 生产环境改动：本报告全部为只读预研，**未动 main、未改业务代码**。

### 9.3 架构师裁决（评审通过，`dev/gao-jianyuan` 34d0d80）

| # | 事项 | 裁决 | 落盘文档 |
|---|---|---|---|
| 1 | LOD1 降为低端保险档，M1 不做 | **批准**。触发条件采纳「draw call > 800 **或** 场景实例面数 > 150 万 **或** 低端 GPU」；面数不作单资产主触发。双档架构与 Hausdorff ≤2mm 验收线保留（LOD1 启动时复用）；gltfpack 评估优先级下调，**M1 不用补**。省下 0.25–0.5 人月已反映到契约 v1.6（1.4 下调 0.25，合计 **8.25–12.75**，待老板拍板） | ARCH-LOD-001 v1.1 |
| 2 | A9 门禁改 LOD1 触发参考值 | **批准**。准入硬门禁保留 A10（单资产 ≤64、整场景 ≤2000 call）。**不采纳「上调到 50 万」备选**——实证瓶颈在 call，面数本就不该是准入项，改语义比调数字干净 | ASSET-SPEC-001 v1.5 |
| 3 | group4 白名单导出 | **批准定稿**。写法按建议：默认不计 A9/A10、资产声明 `visual_functional` 白名单、`functional_group4_*` 另列统计、**计入整场景 draw call 总预算**。我的 `--include-group4` 实现即规范实现 | ASSET-SPEC-001 v1.5 |
| 4 | §5.2 量化判据 | **采纳进 CI**。位姿 ≤1e-4 m / 旋转元素 ≤1e-4 + 投影 ≤1px 两级判据为正式验收口径；目视截图降为人工抽查归档 | ARCH-M1-001 v1.6 |

**另**：编译帧变换发现（§2）已升格为资产规格 **A13 硬性红线条款**——禁止直读原始 OBJ/STL，必须取编译后 `mesh_vert` / `mesh_normal` / `mesh_face`，且 `process=False`。

**架构师独立复核证据**（非采信我方自述）：
- 用 trimesh 直读 UR5e 原始 OBJ 逐顶点比对，base_0 / shoulder_0 / upperarm_0 误差 **4.12e-9 / 6.04e-9 / 1.96e-8 m**，反向式 0.163 / 0.130 / 0.424 m —— 与我数字精确吻合。
- 从归档 PNG **独立重算** group4 三档差异：5.178%/428、0.874%/401、1.133%/363 —— 与报告表格完全一致。
- 核验三资产 `projection_compare` 全 0.0000px、逐工况 GPU 字符串在案、multi4 114 call / 2,015,772 面 minFps 59.8。

**收尾两项（v1.1 已完成）**：
1. `g4_closeup_report.json` 重跑为 **views 三档结构**（与报告表格同构，便于 CI 引用）。根因：我上次改三档循环时误将 `json.dump` 一并替换掉，脚本只打印不落盘，故归档 JSON 停留在旧单档版——已补回并验证。
2. geom 索引偏移澄清（§7.1.1），并在 JSON 固化 `geom_index_basis`。

**留在 M1 实现期清单，本轮不追**：低配补测（UHD 620 / 4K / pixelRatio 未钳制 / 8 台以上多机）。

---

## 10. 参考与来源

1. MuJoCo Menagerie UR5e LICENSE（BSD-3-Clause）：https://github.com/google-deepmind/mujoco_menagerie/blob/main/universal_robots_ur5e/LICENSE
2. SO-ARM100 LICENSE（Apache-2.0）：https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE
3. Seeed rebot LICENSE（MIT，Menagerie 对应目录）：https://github.com/google-deepmind/mujoco_menagerie/blob/main/seeed_rebot_devarm/LICENSE（原写 `Seeed-Studio/rebot` 仓库经联网核实 **404**，v1.3 已更正）
4. MuJoCo 文档 · XML Reference（mesh 编译与 inertia 帧、geom group 语义）：https://mujoco.readthedocs.io/en/stable/XMLreference.html
5. MuJoCo 文档 · Programming（`mjModel.mesh_vert` / `mesh_pos` / `mesh_quat`、`mjData.geom_xmat`）：https://mujoco.readthedocs.io/en/stable/programming/
6. three.js 0.170.0（MIT）：https://github.com/mrdoob/three.js
7. 内部：ASSET-SPEC-001 v1.4.1（`dev/gao-jianyuan` a0329c2）、ARCH-SNAP-001 v1.0-frozen（ea0d653）、`docs/asset-lod-policy.md`（fc2f9c9）、`docs/m1-api-contract-checklist.md` §5.2、FE-VIEWPORT-001 v1.1（2b384e3）
8. 内部协同：艾皮安 asset_check.py 口径修订（1e89678）、资产收录（2af3b82）
9. 联网核实（2026-12-30，逐条 WebFetch 读 LICENSE 原文）：三资产上游 LICENSE 页面均可达并核对许可类型；原记录的 rebot 链接 `Seeed-Studio/rebot` 为 **Page not found（404）**，已改为 Menagerie 对应目录（§1.1 / §10 第 3 条）

---

## 11. M1 a5 转换器工程化 + 四资产回归 CI 断言（v1.3 新增）

### 11.1 交付物

| 路径 | 说明 |
|---|---|
| `spike/asset-convert/mjcf_convert/` | a5 工程化包（`__init__` / `__main__` / `cli` / `converter`），`__version__ = 0.1.1` |
| `spike/asset-convert/test/test_mjcf_convert.py` | 单测 11 例（A13 GLB 顶点 = 编译 `mesh_vert` 逐点 <1e-6、双口径数值、协议形状、缓存键稳定与敏感、STL 二进制负向回归、g4 不占预算、三类错误处理、license 自动推断、META 自校准） |
| `spike/asset-convert/test/assert_ci.py` | **CI 断言脚本**：读归档 JSON 内容判定（不信退出码），含 `--self-test` META 自校准 |
| `spike/asset-convert/out_*_v2/` | 四资产 + g4 版工程化重转产物（scene / state_home / stats / verify_geom / camera_{home,front} / framing / native_*.png；GLB 不入库） |
| `spike/asset-convert/results_*_v2/` | 五组 three 侧校验归档（verify_geom_result / projection_compare / results_verify / three_*.png / three_proj_*.json） |

入口：`python -m mjcf_convert <model_dir> <out_dir> [--asset-id X] [--include-group4] [--cache-file cache.json]`（与原型 `convert_mjcf.py` 参数兼容；原型文件保留作历史凭证）。

### 11.2 工程化增量（与原型逐项对比）

1. **可编程入口** `convert(...)`：CLI 与库共用同一实现，失败抛 `ConvertError(stage, message)`（stage ∈ input / compile / mesh），不静默产出半成品。
2. **内容寻址缓存键** `compute_cache_key`：入口 XML + 递归依赖（`<include file>` / `<mesh file>`，含 meshdir）内容 sha256 + 口径参数（g4 / keyframe / 离屏缓冲）+ 转换器版本 + **asset_id / license / license_url**；relpath 正斜杠 + 排序保证跨调用稳定；二进制 STL 只入键不解析。`--cache-file` 键未变打印 `SKIP（缓存命中 …）` 返回 0。
3. **原子产出**：全部产物先写 staging 临时目录，成功后 `os.replace` 整体替换 out_dir；半途失败不留残骸。工作副本 XML 用 tempfile 且 finally 清理（不污染 vendor）。
4. **资源管理**：全部文件读写上下文管理，单测以 `-W error::ResourceWarning` 运行通过。
5. **许可元数据自动推断** `resolve_license`：显式入参优先；省略时按 `KNOWN_LICENSES` 注册表（so101 / ur5e / rebot / xarm7，URL 均已联网核实）补齐，避免 `license_url` 空串落盘。
6. **stats 双口径 v1.5**：geom 实例主判定 + mesh 去重并列 + `scene_primitives`（world 直属）单列 + `A10_asset_only_*` + `functional_group4_*` 另列不占预算；A9 改 LOD1 触发参考值（ARCH-LOD-001 v1.1）。

### 11.3 四资产工程化回归（本机真实运行，2026-12-30）

重转命令（在 `spike/asset-convert` 下，`<vendor>` = `assets/vendor`）：

```
python -m mjcf_convert <vendor>/robotstudio_so101   ./out_so101_v2     --asset-id so101
python -m mjcf_convert <vendor>/seeed_rebot_devarm ./out_rebot_v2     --asset-id rebot
python -m mjcf_convert <vendor>/ufactory_xarm7     ./out_xarm7_v2     --asset-id xarm7
python -m mjcf_convert <vendor>/robotstudio_so101   ./out_so101_g4_v2  --asset-id so101 --include-group4
python -m mjcf_convert <vendor>/universal_robots_ur5e ./out_ur5e_v2   --asset-id ur5e
```

| 资产 | nbody / ngeom | A9 实例面 | A9 去重面 | A10 子件 | mesh/基本体 | 单 body 最大 | g4 | license / license_url | GLB |
|---|---|---|---|---|---|---|---|---|---|
| so101 | 9 / 51 | **401,340** | 325,020 | 21 | 18 / 3 | 4 | 0 | Apache-2.0 / ✔ 非空 | 7.4 MB |
| rebot | 11 / 116 | **267,066** | 267,066 | 24 | 23 / 1 | 4 | 0 | MIT / ✔ 非空 | 6.1 MB |
| xarm7 | 16 / 21 | **86,191** | 86,191 | 17 | 15 / 2 | 2 | 0 | BSD-3-Clause / ✔ 非空 | 2.0 MB |
| ur5e | 8 / 30 | **121,783** | 121,783 | 21 | 20 / 1 | 4 | 0 | BSD-3-Clause / ✔ 非空 | 9.6 MB |
| so101_g4 | 9 / 51 | 401,340 | 325,020 | 21 | 18 / 3 | 4 | **3（9,338 面）** | Apache-2.0 / ✔ 非空 | 7.7 MB |

数值与契约 v1.4.1 基线表**逐项一致**（§7.1 表）。xArm7 为本次新增第四资产（预验证期未做 three 侧校验）。

### 11.4 three 侧回归结果（五组全 PASS）

| 组 | 校验 geom 数 | max_pos_err_m | max_rot_err | 投影点数（home / front） | 最大像素偏差 | 结论 |
|---|---|---|---|---|---|---|
| so101_v2 | 21 | 0 | 0 | 1152 / 1152 | 0.0000px | PASS |
| rebot_v2 | 24 | 0 | 0 | 1472 / 1472 | 0.0000px | PASS |
| xarm7_v2 | 17 | 0 | 0 | 960 / 960 | 0.0000px | PASS |
| ur5e_v2 | 21 | 0 | 0 | 1280 / 1280 | 0.0000px | PASS |
| so101_g4_v2 | 24 | 0 | 0 | 1344 / 1344 | 0.0000px | PASS |

每组三条 check 全过（逐 geom 位姿 / draw call 与三角面统计 / 运行期无 JS 错误），`results_verify.json` 带 `mode:"verify"` 溯源字段。**bench 凭证（`results.json`）本次未触碰**——五组均以无 `--bench` 校验模式运行，写入独立 `results_*_v2/results_verify.json`（权限分离纪律）。

### 11.5 CI 断言（读归档 JSON 内容，不信退出码）

`test/assert_ci.py` 判据（`docs/asset-spec-ai-pian.md` §5.2）：

| 判据 | 阈值 | 五组实测 |
|---|---|---|
| 逐 geom 世界位姿（位置） | ≤ 1e-4 m | 0 |
| 逐 geom 世界位姿（旋转矩阵元素） | ≤ 1e-4 | 0 |
| 投影级一致性（两视角各采样点） | ≤ 1 px | 0.0000 px |
| A9 / A10 统计与契约 v1.4.1 基线 | 精确值 | 全一致 |
| 归档自洽 | out/verify_geom geom 数 = three 侧校验行数；results_verify 三条 check 全 pass；mode=verify；errors=[] | 全过 |
| 许可元数据 | license / license_url 非空 | 全过 |

**运行结果**：`python test/assert_ci.py` → 5/5 PASS（退出 0）；`python test/assert_ci.py --self-test` → 5 个篡改样本全部被报出（pos 超差 5e-4 / 投影超差 3.7px / check FAIL / A9 基线漂移 999 / license_url 空串），原始样本通过 → **META 自校准通过**。

**CI 配置文件不在本次范围**：仓库 main 上无 `.github/workflows` 等 CI 配置（`git ls-tree origin/main` 确认），本次交付的是**可挂 CI 的断言脚本 + 归档 JSON**；把脚本接进 CI 流水线留给 M1 测试/打包项（契约 1.8）。断言源是归档 JSON，CI 无需重跑渲染即可判定（渲染侧由 `verify.js` + `compare_projection.py` 产出归档）。

### 11.6 本次修复的自身缺陷（见 §6 第 11 项）

1. `license_url` 传参缺失 → 五组 `out_*_v2` 曾落盘为空串（主理人代跑抽查发现）；已加 `KNOWN_LICENSES` 自动推断 + 键含许可字段，重转后全非空，并补单测 `test_license_auto_resolved_non_empty` + CI 断言。
2. 缓存键原不含 asset_id/license → 改了元数据仍会缓存命中 SKIP 输出旧值；已把三者纳入键并加断言 `k4/k5` 验证敏感。
3. 报告中 rebot 许可链接原指向 `Seeed-Studio/rebot`（404）→ 联网核实后更正为 Menagerie 对应目录。
4. 单测 `test_bad_xml_compile_error` 用裸 `open().write()` 触发 ResourceWarning → 改为上下文管理。

---

**变更记录**

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-30 | 首版。三资产转换预验证 + 编译帧变换根因与修正 + 两级数值一致性判据（含新增投影级）+ LOD0 帧率 30 组工况 + 4 台多机压测 + group4 三档视距取舍 + A9/A10 v1.4.1 审计表 + 弃用方法诚实记录 |
| v1.1 | 2026-12-30 | 评审通过后收尾。①新增 §7.1.1 geom 索引基准澄清（scene.xml 含 floor 致 +1，非导出偏移，实测两入口对比确证）②`g4_closeup_report.json` 重跑为 views 三档结构 + 固化 `geom_index_basis`（修脚本落盘被吞缺陷，记入 §6 第 9 项）③新增 §9.3 架构师四项裁决与独立复核证据、A13 红线条款、契约工时下调 8.25–12.75 |
| v1.2 | 2026-12-30 | 证据回归修复（架构师复核 c2ac65a 拦下）。①UR5e bench 凭证真实重跑恢复（六工况全 59.8 FPS，§4.1 表按新凭证更新 P95 并附 sha256 溯源，git 0617de3 底版 sha256 存档）②verify.js 凭证保护：无 `--bench` 写独立 `results_verify.json`（权限分离，方案 B 与艾皮安对齐）+ 空 bench 拒写双保险，`mode`/`generated_at` 溯源字段；双路径实测回归③§6 失误清单第 10 项如实记录（团队第三次同族坑，M1「自动化写入必须保护增量数据」约束样板）。**复核放行补记**：架构师对 8a2c263 独立实测通过（真实重跑无 bench 验证凭证 sha256 逐字节不变 + 空 bench 拒写分支单元级三分支实证），放行合 main，方案 B 定为 M1 凭证写入规范样板 |
| v1.3 | 2026-12-30 | M1 a5 转换器工程化。①新增 §11：工程化包交付、增量说明、四资产（+g4）真实重转回归、three 侧五组全 PASS（位姿 0 / 投影 0.0000px）、CI 断言脚本（读归档 JSON，含 META 自校准 5 篡改样本全被报出）②§6 第 11 项：`license_url` 空串 + 缓存键不含元数据的双缺陷修复（`KNOWN_LICENSES` 自动推断 + 键纳入 asset_id/license/url）③修正 §1.1 / §10 的 rebot 许可链接（原 404，联网核实后更正）；补「已联网核实」来源条④文档编号升 v1.3 |