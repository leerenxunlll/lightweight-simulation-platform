# GUI 3D 视口预研报告（Windows 无独显嵌入式方案对比）

- 文档编号：FE-VIEWPORT-001 v1.1（v1.0 经架构师评审通过并独立复跑核实；v1.1 按评审意见修正两处口径 + 补 2 万刚体上限压测）
- 撰写：钱端方（研发与架构部 · 前端）
- 日期：2026-12-29
- 任务：#16（只读预研 + 微基准实测；不写业务代码、不动 main）
- 评审人：高见远（首席架构师）；最终选型**待老板拍板**
- 背景：李老板 22:31 拍板取消积木编辑器，产品 GUI 主体为**中央 3D 视口 + 运行控制 + 数据曲线面板 + Python 代码编辑器**（PRD v2.1 §6 口径；v2.1 尚未落盘，架构师已确认按此口径先行，并补充两条已定约束：① Blockly 彻底移除，编辑器为纯 Python 代码编辑器；② 曲线面板对应 AC-F4，数据源必须消费 L2 快照/时序 API（`record()`，见架构师 `docs/m1-api-contract-checklist.md` B5），GUI 不做独立数据采集）。

> 纪律声明：本文所有实测数字均由本机真实运行产生（脚本已归档 `spike/viewport-research/`，可复现）；外部事实附可查来源；预期/推算项明确标注，不与实测混淆。

---

## 0. 结论先行（TL;DR）

1. **两条路线在本机核显上都实测可行**：
   - **路线 A「状态流 + Web 端 three.js 直渲」**：核显 WebGL 满帧 60 FPS（含 1000 刚体压力场景），交互零往返延迟，是 GUI 一体化最顺的路线。**推荐为主轨**。
   - **路线 B「MuJoCo 离屏渲染帧流 + Web 显示」**：720p@30fps 端到端延迟均值 **5.1ms**（P95 5.7ms），1080p 管线上限 43.9 FPS。适合作为**接触任务高保真视图/回放校验视图**辅助轨，不建议做主交互视口。
2. 路线 C「原生窗口嵌入 GUI 壳」（Qt createWindowContainer / Win32 SetParent）存在**焦点/输入路由的已知长期缺陷**（Qt 官方 bugtracker 确认不积极修复），且与 Web 技术栈 GUI 混排成本高，**不推荐**。
3. GUI 壳建议 **pywebview（EdgeChromium/WebView2）**：BSD 许可、pip 即装、JS↔Python 双向桥免 HTTP，Windows 10/11 自带 WebView2 运行时。数据曲线（uPlot/ECharts）与 Python 编辑器（Monaco/CodeMirror）都是成熟 Web 组件，与三栏布局天然一体。
4. 关键架构含义：**视口吃「状态」不吃「像素」**——L2 平台内核每帧广播位姿/关节状态（几十~几百字节），前端自己渲染。这与架构 v2 的引擎无关纪律完全对齐：SimpleCore 与 MuJoCoCore 输出同一份状态快照，**同一个视口代码零改动服务双引擎**（AC-F1「共用同一查看器」的最省实现）。

---

## 1. 实测环境与口径

| 项 | 值 | 来源 |
|---|---|---|
| 机器 | Windows 11，AMD Ryzen 7 8745HS（8核16线程），**核显 Radeon 780M（无独显）** | 本机 `Win32_VideoController` 查询 |
| 显卡驱动 | 32.0.31033.4002；GL_VERSION 4.6 Compatibility | 架构师 env-report §4 复用 |
| Python / mujoco | 3.13.14 / mujoco 4.2.0（+glfw 2.11.1、PyOpenGL 4.0.0 渲染依赖） | 架构师 spike① 锁定组合 |
| 浏览器 | 本机 Edge（playwright-core 1.66.1 无头驱动，GPU 加速开启，ANGLE→D3D11） | 本次实测 |
| 基准场景 | 复用架构师 `spike/showcase/mobile_arm_demo.py` 的 MJCF（车+4关节臂+夹爪+场地，nbody=13 ngeom=22 nu=7），只读提取未改动 | `bench_offscreen.py` |

**口径注意**：780M 是**较强的核显**（RDNA3，12CU）。低端 Intel UHD 620/630 一类旧核显性能约为其 1/4~1/6（社区经验，未在本机验证，见 §5 风险）。本报告数字是「本机基线」，对外最低配置承诺须按 PRD NFR-02 在低配机补测后拍板。

---

## 2. 路线 A：状态流 + Web 端 three.js 直渲（推荐主轨）

### 2.1 原理

Python 内核（SimpleCore 或 MuJoCoCore）按渲染节拍（30/60Hz）把**状态快照**（各刚体位姿、关节角、传感器读数——JSON 或二进制，每帧几十~几百字节）经 WebSocket / pywebview 桥推给前端；前端 three.js 持有场景图（URDF/MJCF 几何一次性加载），每帧只更新变换矩阵并本地渲染。

这就是机器人圈已验证的 **MeshCat / viser / threejs-viewer 范式**：MeshCat（MIT）明确定位「remote-controllable 3D viewer, built on three.js，浏览器经 WebSocket 收几何/变换命令」[V3]；viser（MIT，nerfstudio 项目）同范式且带 Python 可配置 GUI 控件 [V4]。**我们不用引它们的库，但范式成熟度由此佐证**；urdf-loaders（three.js 生态）可直接加载 URDF 关节树并 setJointValue 驱动 [V5]。

### 2.2 本机实测（核显 WebGL 渲染能力）

脚本 `spike/viewport-research/webgl-bench.html`，three.js 0.170.0（unpkg 下载，MIT），Edge 无头 GPU 加速（ANGLE D3D11，`WEBGL_debug_renderer_info` 确认走 Radeon 780M 而非软渲染）：

| 场景 | 分辨率 | 三角面/draw call | 均值帧率 | P95 帧时 |
|---|---|---|---|---|
| 31 刚体（盒/柱/球，PBR 材质+2048 PCF 软阴影） | 1280×720 | 8,292 / 31 | **59.8 FPS**（vsync 封顶） | 16.9 ms |
| 同上 | 1920×1080 | 8,292 / 31 | **59.8 FPS** | 17.0 ms |
| **1001 刚体压力场景** | 1280×720 | 33,552 / 128 | **59.8 FPS** | 17.0 ms |
| **20001 刚体全景俯视（全部入镜）** | 1280×720 | 3,808,812 / 13,801 | **8.7 FPS** | 133.8 ms |
| 同上，**关阴影对照** | 1280×720 | 3,808,812 / 13,801 | 12.5 FPS | 99.4 ms |

> 解读与实现方式说明（评审修正②）：基准**未用 instancing/合并**——每个刚体是独立 `THREE.Mesh`（共享 3 种 geometry，独立材质），draw call 数即入镜刚体量级；1001 刚体场景仅 128 call 是因为多数刚体在相机视锥外被剔除（`renderer.info` 只计入镜数），20001 全景俯视场景 13,801 call 才是全量口径。两组数据合读：**几千 draw call 内满帧无忧；上万 call + 数百万三角面会掉到个位数帧率**，且关阴影仅回升 ~44%（瓶颈在 draw call/CPU 提交而非阴影像素）。我们的竞赛场景（1 车+1 臂+场地+若干物块，几十个刚体、几万三角面）远在舒适区，但**资产面数预算 + 静态网格合并/InstancedMesh** 必须立规矩（见 §6 建议），否则大型场地（如多机器人+大量物块）会踩上限。社区经验佐证：50 万面 20 自由度臂在集显上掉到 20 余帧 [V5]。
>
> 压测过程如实记录：20001 刚体首两轮因相机视锥布置不当仅 588/220 万三角面入镜（视锥剔除），数据无效已弃；最终版为俯视全景确保全部入镜（13,801 call 与刚体数吻合可证）。

### 2.3 交互延迟

相机轨道/缩放/拾取全部在浏览器本地完成，**零进程往返**；状态流单向推送延迟与路线 B 的传输段同量级（localhost WS 实测 <6ms，见 §3.2），但不含渲染读回与编解码。拖动视角跟手度 = 本地渲染帧率（60Hz）。

### 2.4 成本与风险

- 实现成本：three.js 场景管理 + URDF/MJCF→three 几何转换（urdf-loaders 现成；MJCF 需自写转换器，几何类型有限：box/sphere/cylinder/capsule/mesh，工作量可控）+ 状态流协议。**前端侧估 2–3 人周出可用视口**（含轨道相机/拾取/2D 俯视切换）；MJCF 转换器与后端状态总线不在前端估时内。
- 视觉保真：three.js PBR 足够教学/竞赛演示；与 MuJoCo 原生渲染器**像素级不一致**（材质/阴影算法不同）——须按架构诚实边界口径声明「视口为示意渲染，物理以引擎为准」。
- 双引擎统一：状态快照协议一致即可，视口不 import 任何引擎，天然满足 L1 依赖纪律。
- 风险：旧核显 WebGL 驱动质量参差（Chromium+Intel 旧核显有历史 bug [V6]）；WebView2 环境 WebGL 可用性需在打包壳内复测（本实测为 Edge 浏览器，二者同为 Chromium 内核，预期一致但**未验**）。

---

## 3. 路线 B：MuJoCo 离屏渲染帧流 + Web 前端显示（辅助轨）

### 3.1 管线各环节实测（本机核显）

脚本 `spike/viewport-research/bench_offscreen.py`（mujoco.Renderer，MUJOCO_GL=wgl→实际 GLFW 后端，口径同架构师 BUG-003 更正）。每渲染帧推进 **8 物理步**（timestep 2ms×8=16ms，对应 62.5fps 实时渲染节拍；本表测的是**管线极限吞吐**，非定频推流——§3.2 的推流基准用 17 步≈34ms 对应 30fps 定频，两脚本口径不同属有意为之，评审修正①），JPEG q80（Pillow）：

| 分辨率 | 物理8步 | update_scene | render+读回 | JPEG编码 | 合计/帧 | 管线上限 | JPEG均大小 | 30fps带宽 |
|---|---|---|---|---|---|---|---|---|
| 640×480 | 0.41ms | 0.03ms | 3.46ms | 2.30ms | 6.20ms | **161 FPS** | 23.7KB | 0.69MB/s |
| 1280×720 | 0.43ms | 0.04ms | 6.55ms | 5.54ms | 12.55ms | **79.7 FPS** | 51.2KB | 1.50MB/s |
| 1920×1080 | 0.45ms | 0.04ms | 9.99ms | 12.27ms | 22.76ms | **43.9 FPS** | 89.7KB | 2.63MB/s |

> 佐证架构师 spike① 的 320×240@1291FPS：分辨率是主导变量；1080p 下 **JPEG 编码（CPU）反超 GPU 渲染成为最大项**——若走此轨，编码应换 turbojpeg 或降 q 值/分辨率（未实测优化项）。
>
> 架构师独立实测交叉印证（出处：高见远 2026-12-29 消息，showcase 场景）：**960×540 真实机械臂场景 211.2 FPS**（含步进+渲染+读回）/ 纯渲染+读回 199.0 FPS（300 帧均值）；车臂 demo 仿真 81.6s 墙钟 23s（30fps 渲染+MP4 编码全开，约 3–4× 实时）。与本文 720p 79.7 FPS（含 JPEG）口径一致、量级吻合：**30FPS 视口预算下渲染只占 ~15% 单核时间，帧流性能余量充足**。帧读回的单独埋点延迟架构师侧未测，本文 §3.1 的 render+读回合并计时是目前唯一分解数据。

### 3.2 端到端延迟实测（渲染→编码→WS→浏览器解码上屏）

脚本 `bench_stream.py` + `stream-client.html`：Python 侧帧内嵌墙钟时间戳，浏览器 `createImageBitmap` 解码 + `drawImage` 完成后计延迟，150 帧样本，720p@30fps：

| 指标 | 实测 |
|---|---|
| 单向延迟均值 | **5.1 ms** |
| P50 / P95 | 4.0 / 5.7 ms |
| 最大（首帧冷启动） | 79.7 ms |
| 到达间隔均值 / 有效帧率 | 33.7ms / **29.7 FPS** |
| 丢帧 | 0 |

> 口径：localhost WebSocket、同机同时钟，是**乐观下界**；WebView2 同机进程间路径同量级（预期，未单独实测）。相机交互若走「前端发相机指令→Python 改 mjvCamera→下一帧生效」，**每次拖动视角至少多 1 个帧周期（33ms）+ 往返**，跟手度明显劣于路线 A 的本地相机——这是帧流轨不适合做主交互视口的核心原因，而非带宽。

### 3.3 适用场景与成本

- **适合**：接触任务高保真查看（MuJoCo 原生渲染的接触力箭头/约束可视化等 mjv 装饰层，three.js 侧要自绘）、回放逐帧校验、「与引擎所见一致」的调试视图。
- 实现成本：管线本身简单（本次基准脚本即雏形，~150 行）；但相机交互协议、多视口、断流重连、与 GUI 布局的融合都要另做。
- 依赖注意：渲染需 glfw+PyOpenGL（架构师 BUG-003 口径）；纯物理安装不含。
- 新事实（联网核实）：MuJoCo 4.x 新增 **Filament 渲染器（mjrf）**，官方推荐新应用使用（原文「recommended renderer for new applications」，经典 mjr「now in maintenance mode」，架构师已独立复核 [V1]），支持 OpenGL/Vulkan/Metal/WebGL，保留模式异步渲染+读回请求 [V1][V2]。其 `opengl_software`/`vulkan_software` 后端可在**无 GPU 机器软渲染** [V2b]——这补上了修订件 W6「Windows 无软件 GL 兜底」的缺口（经典 mjr 时代结论）。**架构师评审补充实测：本机 mujoco 4.2.0 pip 包已自带 `mujoco.mjrf` Python 绑定（import OK，Context/GraphicsApi/FrameStats 等类齐全），兜底路径零额外安装成本**。核显下 mjrf 帧率未实测，M1 若启用需补测。

---

## 4. 路线 C：原生窗口嵌入 GUI 壳（不推荐）

形态：MuJoCo GLFW 窗口或 Qt OpenGL 视口作为原生子窗口嵌进 GUI（Qt `QWindow::fromWinId` + `createWindowContainer`，或 Win32 `SetParent`）。

- **已知长期缺陷**：外部窗口嵌入的焦点/输入路由问题（滚轮失效、WM_FOCUS 不回传、键盘焦点须手动 SetFocus hack），Qt 官方明确「多个问题且不积极处理」（QTBUG-40320）[V7]。
- 与其余面板（曲线/代码编辑器若走 Web）混排出现 **airspace 问题**（原生子窗口永远盖在 Web 内容上，圆角/阴影/叠层全部失效）。
- 若整壳改用 Qt（全原生）：代码编辑器/曲线也有 Qt 方案（QScintilla/QCustomPlot），但 licences（Qt LGPL 动态链接义务）、开发效率、与团队 Web 技能栈都不占优；且 3D 视口仍要自写 mjv→Qt OpenGL 桥。
- 结论：**除非 M1 规格明确要求全原生 Qt 壳，否则不选**。如实列出供架构师权衡。

---

## 5. 三路线对比总表

| 维度 | A 状态流+three.js | B MuJoCo帧流 | C 原生窗口嵌入 |
|---|---|---|---|
| 本机实测帧率 | 60 FPS 满帧（1001刚体仍满帧） | 720p 管线 79.7 FPS / 1080p 43.9 FPS；30fps 推流实测 29.7 | 未测（GLFW viewer 架构师已验可跑） |
| 视角交互延迟 | **本地 0 往返** | ≥1 帧周期+往返（~35ms+） | 本地 0 往返 |
| 场景交互编辑（拖拽摆放物体） | **本地拾取+变换，顺手** | 每步操作走往返协议，短板 | 可做但同样受焦点缺陷拖累 |
| 数据带宽 | 状态几百字节/帧 | 1.5~2.6 MB/s（720p/1080p JPEG） | 0（进程内） |
| 与曲线/代码面板一体化 | **同一 Web 文档，最顺** | 同 Web，但视口是"视频"难叠加交互元素 | airspace 冲突 |
| 双引擎共用视口 | **天然（状态协议统一）** | 仅 MuJoCoCore 有原生渲染；SimpleCore 需另写渲染器 | 同左 |
| 视觉保真 | 示意级（需声明） | 引擎原生所见即所得 | 引擎原生 |
| 实现成本（前端侧） | 2–3 人周（不含 MJCF 转换器） | 1–2 人周（管线简单但交互协议另计） | 高（焦点 hack+混排） |
| 主要风险 | 旧核显驱动质量；资产面数失控 | CPU 编码瓶颈；交互迟滞；仅服务单引擎 | Qt 官方不修的焦点缺陷 |

**建议组合**：A 为主轨（所有任务默认视口）；B 作为可选「引擎原生视图」辅助（接触调试/回放校验，M1 后期按需）；C 不做。GUI 壳 pywebview(WebView2) [V8]，曲线 uPlot（MIT，高频时序性能好）或 ECharts（Apache-2.0），代码编辑器 Monaco（MIT，VS Code 同款）或 CodeMirror 6（MIT，更轻）——组件最终选型待 M1 规格与架构师评审定。

---

## 6. 给 M1 规格的建议（前端侧，供架构师采纳或驳回）

1. **状态快照协议先行**：L2 每渲染节拍输出一份引擎无关状态（body 位姿+关节角+传感器+仿真时间+序号），视口/曲线/评分面板共用一条流。这是三栏 GUI 的数据地基，比视口本身更优先。与架构师 M1 清单 B5 已对齐：曲线面板消费 `record()`→快照/时序数据 API，**GUI 不做独立数据采集**；本文建议视口消费同一快照流的实时子集，回放时视口与曲线共用同一份录制数据（天然同步）。
2. **资产面数预算**：单机器人视觉网格 ≤5 万三角面、整场景 ≤20 万（本机余量大，但为低端核显留量；超限走减面/LOD）。参考社区实测 50 万面集显掉到 20 帧 [V5]。
3. **pixelRatio 钳制 ≤2**、阴影质量分级（低配关软阴影）——集显 Web 端两条公认保命项 [V5][V6]。
4. **低配机补测清单**（对外配置承诺前必做）：Intel UHD 620 级旧核显上 A 路线帧率；WebView2 打包壳内 WebGL 可用性； mjrf 软渲染兜底可用性。
5. 2D 俯视模式（AC-F2）在 A 路线是正交相机切换，成本极低，建议 M1 直接带上。

## 7. 诚实边界

- 本文实测均为**本机单次/短时长**（4~6s 基准、150 帧延迟样本），长运行稳定性/内存未测。
- 780M 属强核显，**不能外推为所有无独显机器的承诺**；低端核显数据缺失已列补测清单。
- three.js 基准场景是几何等价压力测试，**非真实 URDF 资产**（Menagerie 网格面数未统计）。
- 帧流延迟为 localhost 乐观口径；WebView2 壳内、跨进程桥的真实延迟未测。
- PRD v2.1 §6 原文未落盘（架构师确认许清楚修订中），GUI 规格按主理人+架构师口径先行，落盘后本文需校对修订。
- three.js 路线的「网格导出与同步成本」（MJCF/URDF→three 几何转换器）未实测，2–3 人周为工程估算非实测；这是 A 路线最大的未验证项，建议 M1 第一周先做转换器 spike。
- 未做Filament（mjrf）渲染器实测；未做 Qt 路线实测（依据官方 bugtracker 与文档判断）。

## 8. 来源

- [V1] MuJoCo 官方 Rendering 文档（mjr 维护模式 / mjrf Filament 推荐、读回 API）：https://mujoco.readthedocs.io/en/4.2.0/programming/rendering.html
- [V2] MuJoCo 官方 Python 文档（mujoco-core 最小安装、GLContext、mjrf Python 绑定）：https://www.mujoco.org/book/python.html
- [V2b] MuJoCo Studio Native Viewers（opengl_software/vulkan_software 无 GPU 软渲染后端）：https://www.mujoco.org/book/studio/native_viewers.html
- [V3] MeshCat（MIT，three.js+WebSocket 远程 3D viewer 范式）：https://github.com/meshcat-dev/meshcat
- [V4] viser（MIT，Python+Web 3D 可视化，Pypi）：https://pypi.org/project/viser/
- [V5] three.js URDF 加载与集显性能实践（urdf-loaders 用法、50 万面集显 20 余帧、优化清单）：https://www.csdn.net/detail/webblog_86190208/39250
- [V6] three.js 官方论坛集显性能讨论（Intel UHD620 Chromium 历史 bug、pixelRatio 陷阱）：https://discourse.threejs.org/t/merge-or-use-instance-and-native-render-make-no-difference-with-chrome-plus-integrated-graphics-card/12257 ；https://discourse.threejs.org/t/what-are-the-factors-can-cause-the-performance-difference-in-windows-and-mac/22740
- [V7] Qt 论坛外部窗口嵌入焦点缺陷（官方回复指向 QTBUG-40320「不积极处理」）：https://forum.qt.io/post/283110 ；Qt 官方混合 UI 文档：https://doc.qt.io/qt-6/zh/mixing-qt-with-other-ui-toolkits.html
- [V8] pywebview（BSD，Windows EdgeChromium/WebView2 后端、JS↔Python 桥）：https://pywebview.idepy.com/en ；https://pywebview.idepy.com/guide/web_engine
- 内部复用：架构师 spike① `spike/reports/env-report.md`（环境/GLFW 口径/1291FPS@320×240）；showcase MJCF（车臂场景）。

## 附：基准脚本归档

`spike/viewport-research/`：`bench_offscreen.py`（管线分环节）、`bench_stream.py`+`stream-client.html`（端到端延迟）、`webgl-bench.html`（three.js 核显基准；1080p/压力版为文中 sed 派生，命令见报告正文口径）。运行方式：`python bench_offscreen.py`；`python bench_stream.py` 后浏览器开 `http://127.0.0.1:8768/stream-client.html`；webgl-bench 需本地 HTTP 服务 + 任意 Chromium 浏览器（three.module.min.js 从 unpkg three@0.170.0 下载，未入库，运行前自取）。