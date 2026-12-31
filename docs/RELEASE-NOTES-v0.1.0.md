# Release Notes · lulusim v0.1.0

- **发布**：噜噜创新创业有限公司 · 产品与项目部整理（许清楚），依据研发与测试线 main 真实合入记录（提交号随文标注）
- **日期**：2026-12-30（首版草稿——**正式版随 M1 出口发布，本版为文档面初稿**）
- **包名 / 导入名**：`lulusim`（PyPI 上架前通过 wheel 分发，见「分发状态」）
- **诚实纪律**：本 notes 只列**已合入 main 且测试线有执行凭证**的能力；未落地的一律写「未包含/进行中」；性能数字**一律引用研发线原始文件，产品部不加工**。

---

## 0. 分发状态（重要，先读）

| 项 | 状态 |
|---|---|
| PyPI 上架 `pip install lulusim` | **未上架**（V1 正式版交付动作，M1 出口前不对外） |
| wheel 直装 | 可安装：仓库根 `python scripts/build_wheel.py` → `pip install dist/lulusim-0.1.0b0-py3-none-any.whl`（**干净 venv 冒烟 PASS**，scripts/smoke_install.py 全程：装包→site-packages 加载→双内核步进→.simrec 产出，本机 2026-12-30 实测；beta 切号 7a7e89b 后 wheel 名随版本变，冒烟为切号前 dev0 态所跑，构建/安装链路本身不受版本号影响） |
| wheel 体积 | ≈ **20.1 MB（19.19 MiB）**（压缩后，含 4 款真实臂 + 四旋翼平台资产，原始数据 ~71.7MB；依赖 mujoco/numpy 另计。quad 合入后 main 重建实测 20,126,456 字节，含 `lulusim/assets/quad_platform.xml`） |
| 版本号 | **`0.1.0b0`**（`lulusim.__version__`，main 7a7e89b 起；文档初稿所写 `0.1.0.dev0` 为切号前态）；正式版切 `0.1.0` 随 M1 出口发布 |

---

## 1. v0.1.0 能力清单（已合入 main，有执行凭证）

### 1.1 核心工作流（四步：搭场景 → 放机器人 → 写算法 → 跑验证）

| 能力 | API | 凭证 |
|---|---|---|
| 引擎无关场景模型与纯 API 搭建 | `Scene()`：`add_ground/add_table/add_object/add_track/add_car/place_robot/mount_sensor/add_quad/add_obstacle` + `save`/`load_scene`（JSON） | `tests_lulusim/test_b1_scene.py`；FR-23 |
| 四旋翼真动力学（MuJoCo 路线） | `Scene.add_quad(name,pos)` + `lulusim.tasks.QuadController` 悬停/航点闭环 helper + 直控 `set_ctrl`（t1..t4，单位 N，0..6N clamp）+ `--preset quad`（8677）+ `examples/quad_hover.py` | 合入 main `13adaa2`（ada3985）；`test_quad.py` 12 例；悬停 2.42cm/航点 ≤0.50cm/solver_warning 0（产品部 main 复跑逐字一致，外部 yan-api 独立复现） |
| 双内核自动路由（能力缺失显式报错） | `Sim(scene)`，`engine="auto"/"mujoco"/"simplecore"`，查 `sim.engine_name/capabilities` | `test_a2_mujoco.py` / `test_a2_simplecore.py` |
| 统一状态读取/指令下发 | `read_state()/read_sensor()/command()/step()` | 同上；`NameNotFoundError` 带可用名清单（B9） |
| 录制与回放 | `sim.run(t, record="x.simrec")` → `lulusim.parse_simrec()` | `test_a3_record.py`；快照协议 v1.0-frozen |
| 确定性可复现 | 同机同版本同内核同种子 → 状态逐位一致（SHA-256 比对） | `tests/determinism/REPORT.md`（DET-REG-001，**16 黄金场景跨进程全一致，测试线已独立复跑签收**；QA-M1-LIB-001 D-01/D-05 签收） |

### 1.2 任务层原语（B10，学生不用全自写）

- `robot.fk() / ik()`（限位感知 + SVD 截断 + 限速）、`servo_to_pose()`（闭环到位 2mm）、`safe_descend()`（61 采样扫掠碰撞检查，被挡自动回退）、`wait_until_reached()`。
- 凭证：`tests_lulusim/test_b5_primitives.py`（合入 4bd15e9）；产品部 quickstart arm 路径**逐字实测抓起方块**（cube 0.42→0.559m，2026-12-30）。

### 1.3 安全与告警（B11/B11 扩展）

- 求解器数值异常不再静默：穿透注入必发 `solver_warning` 事件（带 threshold 双值）；**状态量超物理合理界告警（API-021a，P1 硬门禁）已合入**（0e6806b，`test_b5_api021a.py`）。
- 阈值可配可查：`sim.sanity_thresholds() / set_sanity_thresholds()`。

### 1.4 资产开箱即用

- 随包 4 款真实臂：**SO-101 / UR5e / xArm7 / rebot DevArm**（vendor 原样 + 各自 LICENSE + manifest 登记；A4 规格：MJCF 必带命名 home keyframe）。
- 重力稳态补偿：`robot.set_gravcomp()`（B7 对策，`test_b3_gravcomp.py`）。

### 1.5 实时可视化（alpha）

- `python -m lulusim.live --preset so101|track|quad --port 8675`：WS 推帧（scene/state）+ 8 条控制上行命令（pause/resume/step/reset/set_rate/set_ctrl/set_wheels/status），每条命令必回 `ack`。
- 安全红线已过测试线复核：**只绑 127.0.0.1（非回环启动即拒）+ WS 握手 Origin 白名单（403 E_ORIGIN）**（93d72ad，QA 实测）；`/health` 可探活；端口占用友好报错（280a696）。
- 浏览器 3D 页面（three.js 直渲）：`node spike/demo/serve.mjs --with-live` **一条命令起页面+自动拉起仿真服务（主体 c9f4ad6；三选缺省 so101=8675/track=8676/quad=8677 已合入 main 6d743e7）**。preset 自动发现（/health 带 presets 注册表，c7f25fb）；已在跑的后端标 external 直接复用；track 场景当前无 3D 几何体（占位提示+灰度面板，设计行为），quad 全 primitive 渲染零 GLB 依赖；页面上**关节/轮速/无人机推力指令按钮 V1 不做**，控制走 Python API；**paused/rate 为服务进程级全局态（契约 ARCH-RT-001 v0.1.3 §5.1 裁决，d44a4a2 已入 main；reset 不清 paused/rate），页面按服务端真值校准**；**起服自动清残留暂停态**（防呆 7bf35c2 已入 main：上次会话遗留的 paused 不带入新连接，且页面暂停中显示醒目浮层，防「以为服务卡死」）。
- 前端实测参考（2026-12-31 更新）：真流页面 60 FPS、下行 ~59–60Hz、RTT 1–2ms（verify_live **45 项全量 45/45 PASS**（口径 45=32 基础+10 G 面+3 真服务，README 同步 bd39a39；凭证 `spike/demo/results/live_report.json` 45 轮版 2026-12-31T04:12Z 已入 main；沿革：两选 31/31→三选 36/36（c56a4d3/42688c7）→防呆 43 项轮 43/43（e0c50e5）→收口 45 项轮 45/45）；外部隔离环境交叉复跑一致：so101 open→scene 3ms/state 15ms、track 7/8ms）。首帧 scene/state（**45 项轮读数**，凭证同上行）：so101 3/21ms、track 2/5ms、quad 10/190ms（该值即冷进程一次性冷编译，热后 14ms；**冷编译四轮观测 158–194ms**——194/158/179/190，单列监控项；此前 13:09Z 终验轮（36 项代）读数 2/16、1/3、3/158ms，两轮区间一致）。口径：**视口为示意渲染，物理以引擎为准**。

### 1.6 性能（引用制，产品部不加工）

- 主口径：**实时交互 1.0× 倍速稳定达成**（60Hz 推帧；终采轮实测 fps 58.4 / 59.7 / 59.5，达成倍速 so101 0.998×、track 1.0×、quad 1.0×——「1.0× 稳定达成」为苏算子 release.json 官方口径，so101 原值如实列注）。
- 原始数字统一引自研发线 `output/v1-perf-numbers.md` + `output/v1-perf-numbers.release.json`（**V1-REL-PERF-001 v0.1 终采轮**，苏算子，采集 2026-12-31T03:41:30Z；凭证 `output/credentials/v1_numbers_20261231T034722Z.json`，commit 锚 `main@16ff528`（20 文件=新增 19（md/json/credentials 全量）+改动 1（v1_release_numbers.py），已随 merge `15fdf84` 入 main，main 检出即可核验）；重算命令见该文件页首）。按 CTO v1-plan §7 新判据，**每个引用值带凭证 run_id + 采集 main SHA**（run `034722Z` / 采集时 main `4ab04bd`）。可复现锚为三层：run_id + 采集 SHA + 测量代码指纹（采集时分支 HEAD `8d9f25a-dirty`，脚本终态以 `16ff528` 检出为准；测量代码 sha256 前 16 位 `e2d6ca966d27c4b0` 经苏算子 12-31 逐字节核验与入库文件一致——复核方按 `16ff528` 检出即可重算，dirty 态不影响可复现性）。下表**逐字照引其「对外引用值」**（吞吐类=口径⑧跨轮取低；冷启动=延迟类取高，双峰区间已披露）：

  | 项 | so101 (mujoco) | track (simplecore) | quad (mujoco) |
  |---|---|---|---|
  | RTF median（离线，对外引用值） | 65.7× | 567.4× | 32.9× |
  | engine_tick_ms p50 / p95 | 0.0572 / 0.1172 ms | 0.0114 / 0.0356 ms | 0.0369 / 0.0801 ms |
  | 冷启动到 /health（对外值=取高档） | 2.59 s（区间 2.08–2.59） | 2.07 s（区间 1.56–2.07） | 2.08 s（区间 2.07–2.08） |
  | wheel 体积 | **19.19 MiB（=20.13 MB）**，含资产；纯代码层约 0.09 MiB 非现成交付档 | 同左（同一 wheel） | 同左 |

  > **前版数字作废说明（诚实条款）**：本文件初稿所引 RTF 59.5×/577.4× 与旧 tick/冷启动行，凭证经苏算子自纠判定**受自并发污染作废**（8d9f25a；CTO v1-plan §7 处置：tag 不动、随重测替换）；本表即重测替换值。作废清单 7 张凭证见其报告 §6.1。（过程注：回填曾先引 133349Z 夜采中间轮，苏算子随后于 16ff528 夜间门控补采出 034722Z 终采轮——对外 RTF 引用值两轮一致（65.7×/567.4×/32.9×），tick/fps 行以本表终采轮为准；凭证 commit 锚 `16ff528` 已随 merge `15fdf84` 入 main，本表引用路径按 **main 锚**可核验。）
- **免责与语义边界（必须随数字带出）**：参考机型为本项目开发机（Ryzen 7 8745HS / 无独显 / Win11 / Py3.13 / mujoco 4.2.0），**低配设备会低于此值，NFR-02 低配补测完成前不对外承诺低配可达**；采集为并发开发机带负载实测（`idle_condition_met=false`）。RTF 对外建议表述为「离线跑 10 秒仿真只需 X 秒墙钟」，大数字留技术附录。`engine_tick_ms` = 单物理步积分耗时，**不含**同批其余步/序列化/WS 发送，不得当作「一帧总耗时」（前端体验看帧到达间隔 p50：so101 15.616ms / track 15.657ms / quad 15.601ms，p95 30.7/27.5/31.2ms）。quad 样本量注已撤：终采轮跨轮核对 quad 有效轮 3/3（此前「有效轮 <3 只作数量级参照」的 ⚠ 消除），引用值维持 32.9×。
- 单位口径（防打架）：MiB=1024²、MB=10⁶——同一个 wheel 既写「19.19 MiB」也写「20.13 MB」均正确；产品部文档固定以 MiB 为主、括号注 MB。
- wheel 体积自证（产品部 main 复跑 2026-12-30，切号前 dev0 态构建）：`python scripts/build_wheel.py` → `lulusim-0.1.0.dev0-py3-none-any.whl`（切号后同名规则产物为 `lulusim-0.1.0b0-…`）20,126,456 字节（含 `lulusim/assets/quad_platform.xml` 与 `lulusim/tasks/quad.py`，即 quad 随包装备分发）。与苏算子凭证 20,126,425 的 31 字节差异属 zip 容器元数据（构建时间戳/条目顺序），不影响体积口径——内容一致性判据以解包逐文件比对为准，跨时刻重建的对外口径统一引用凭证值。

---

## 2. 明确不支持（V1 不做，写死在文档面）

| 项 | V1 口径 |
|---|---|
| **桌面 GUI 软件** | 不做。双击即开的桌面形态 = M2/M3 交付（PRD FR-25）；V1 只有 Python 库 + 浏览器实时页面 |
| **积木/图形化编程** | 已拍板移除（Out of Scope，不复活）。唯一编程入口：Python API |
| **sim2real / 真机部署** | 不做。不承诺与特定真机一致、不提供烧录代码；不仿 MCU/电路/电磁（PRD 诚实边界三条） |
| **SimpleCore 接触动力学** | 不做。抓取/码垛必须 MuJoCoCore，缺能力显式报错，绝不静默假结果 |
| **双引擎结果一致性** | 不承诺。可复现口径 =「同机同版本同内核」，评分只在同内核内比较 |
| **多用户/云服务** | 不做。实时服务仅本机回环，无账号、无联网 |

## 3. 已知限制（诚实列表，汇总各线报告）

1. **无人机 V1 边界（能力已合入 main 13adaa2，以下为限制面）**：① `add_quad(pos=…)` 是**放置点（脚底）非机体中心**（资产内置 +0.06m 抬升，静置实测裸地面 ≈0.05 / 坪顶 ≈0.054）——高度以 `get_pose()["pos"][2]` 现值为准，放置点推算需 +0.06；② quad 后端 `preset_scene` 冷编译一次性开销，冷进程首跑 open→state 两轮分别观测 194ms / 158ms（进程热后 14ms，已单列监控项非缺陷）；③ 页面 V1 无推力指令按钮（同关节/轮速，控制走 Python API）；④ 性能凭证 quad 行**已终采收口**（RTF 32.9×，终采轮 034722Z 跨轮有效 3/3，原「样本量不足 ⚠」注已撤，见 §1.6）；⑤ 简化模型口径：室内低速、无风扰、桨盘示意，不承诺与真机气动一致。实测锚点（main 复跑）：悬停 5s 最大偏差 2.42cm（AC-H1 ±5cm 内）、矩形三航点 0.50/0.42/0.50cm、solver_warning 0、test_quad 12 例全绿。
2. **硬件非理想参数包（FR-27）未交付**：噪声注入点已预留（`noise_hook`，默认 None，与基线比特级一致），参数包本体在 b9/b10（M1b/M1c）。
3. **圈数/完赛判定 API 未落地**（B3）：需按弧长自解缠绕，参考 `spike/simplecore/demo_line_follow.py` 圈数逻辑。
4. **B14 运行时场景编辑不完整**：backend 层 `edit_scene` 已起步，Sim 门面与 set_option 在 b6（进行中）；GUI 拖拽依赖它。
5. **实时服务为 alpha**：单进程多客户端、无鉴权（靠回环+Origin 兜底）；一条命令 `--with-live` 已合入 main（c9f4ad6，隔离复跑凭证齐）；页面 V1 无关节/轮速/无人机推力指令按钮（控制走 Python API）、**paused/rate 进程级全局态（契约 v0.1.3 §5.1，含 reset 不清 paused/rate）**、track 无 3D 几何（占位+灰度面板）；GLB 需先跑一次转换器（serve.mjs 三层提示给补法，V1 不自动转换）；**ctrl 超域静默截断无告警（API-033 终裁①，契约 v0.1.4 §2.2 显式例外）**——`set_ctrl` 请求超出 ctrlrange（如 quad 推力 >6N）时引擎按边界截断且**不产生 event**，校验请读回生效值：`state.ctrl` / `robot.get_ctrl()` 与请求值的差即证据（quad 悬停单电机 ≈2.011N，0..6N 域）。
6. **URDF 导入为 spike 形态**：`spike/asset-convert`（mjcf_convert）已工程化验证，但**产品化导入向导 = FR-24（M2）**；V1 用户拿到的是包内预置资产 + Scene JSON。
7. **曲线/回放工具面窄（B5）**：V1 有 `.simrec` 逐帧读 API，无内置绘图；曲线面板属 M2 GUI。
8. **四旋翼混控符号/坐标系（B13）**：V1 对外查询面 = `QuadController.verify_against()`（actuator_names/4×4 混控矩阵/参数/质量/悬停前馈，l5-api-draft v0.9 口径）；`get_mixer` 不承诺；B13 完整文档化与 T3 复测在测试线进行中（QA-M1-LIB-001 C 组）。
9. **确定性不跨机**：不同 CPU/OS/库版本结果不保证逐位一致（口径见 §1.1，PRD NFR-09 诚实条款）。
10. **低配核显未实测**：渲染实证数据来自 780M 核显开发机（59.8FPS 满帧）；更低配设备待 M1c 性能门禁补测（PRD H2 假设）。
11. **文档面为 V1 初稿**：本 notes、README、quickstart 的每段预期输出须在 M1c 出口由测试线跑「文档示例逐条可运行」判据（QA-M1-LIB-001 F-01）后定稿。

## 4. 变更与升级注意

- v0.1.0 为首版，无历史兼容负担；此后 API 变更守 **SemVer**（NFR-09）：0.x 期内每轮破坏性变更须在版本记录与本文「破坏性变更」节显式列出。
- 快照协议 scene/state 消息冻结在 **v1.0-frozen**；revision 从 **1** 起（契约 v0.1.2 §9 裁决，前端 `>=0` 表述已改回 `>=1`）。

## 5. 致谢与归属

研发与架构部（内核/API/资产管线）、测试与交付部（QA-M1-LIB-001 36 判据 + DET-REG-001 确定性 + 外部视角用户测试）、前端线（视口/实时页面）、性能线（苏算子）——本文引用处均注提交号/文件路径，可回溯。

---

*维护：产品与项目部。更新触发：~~§1.6 凭证合 main 后引用锚升级~~（**已完成**：16ff528 随 15fdf84 入 main，§1.6 引用锚已升 main 锚）、M1 出口发布。（#37 quad 已合入 main 13adaa2、#42 一条命令已定稿 c9f4ad6、三选缺省已定稿 6d743e7——本文件与 README/quickstart 于 2026-12-30 全部按 main 复跑实测收口，文档面封账；2026-12-31 §1.6 按 CTO §7 判据回填终采轮 034722Z（锚 dev/su-suanzi@16ff528）+作废注记，quad 样本量 ⚠ 消除；同日晚锚升级 main@16ff528）*
