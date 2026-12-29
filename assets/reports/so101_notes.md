# so101 资产补记（人工维护，体检脚本不写本文件）

> 主报告（机器生成）：[so101_check.md](so101_check.md)

> **A9/A10 口径演进补记（艾皮安，v1.4 定稿）**：
> ① P1 阶段发现 xArm7 式「默认类 mesh geom 兼碰撞渲染」写法致原 contype=0/group2 口径漏计，改渲染可见口径；
> ② 架构师 v1.4 裁决（ASSET-SPEC-001）：**主判定按 geom 实例计数不去重**（同一 mesh 被 N 个 geom 引用 = N 次 GPU 顶点提交），去重数并列报告；group∉{3,4} 全计入（group4 不渲染但参与碰撞，前端导出口径待 v1.5 定稿——遗留项）。
> ③ 本报告正文已由 v1.4 脚本真实复跑生成。SO-101 关键数字：渲染 mesh geom 18 件，实例 401,340 面 / 去重 325,020 面（sts3215_03a_v1 19,080 面被 5 geom 引用是主差异源）；A10 渲染可见 geom 实例 20（18 mesh + wrist_camera_pcb group2 box + wrist_camera_lens group1 cylinder——初版只认 group2 漏计 lens，已修）。
> ④ 与架构师复核数字的对账（**已裁决闭环，ASSET-SPEC-001 v1.4.1 @ dev/gao-jianyuan a0329c2**）：架构师 v1.4 初稿「实例 21 件 410,678 面 / A10 23 件」系把 group4 夹爪碰撞件（3 件 9,338 面）误计入渲染，与其「group4 不渲染」澄清自相矛盾；裁决采纳本报告口径——**正式渲染口径 group∉{3,4}**，group 语义定死：0=默认类兼碰撞显示（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。**group4 前端导出已裁决（v1.5）：SO-101 夹持面 3 件（geom30/42/43，0-based，**基于 so101_platform.xml/so101.xml 本体入口**；scene.xml 外壳入口因 floor 占 geom0 推后 1 位为 31/43/44——是入口不同非 1-based，M1 白名单须按「入口+索引基准」双键匹配，对齐转换器 geom_index_basis 字段）白名单导出，functional_group4_* 另列统计不占 A9/A10，计入整场景 call 总预算 ≤2000。**SO-101 正式数字（架构师本机独立复核一致）：**实例 401,340 面 / 18 mesh geom，去重 325,020 / 14 mesh，A10 = 20 件**。v1.4 初稿数字已在规格中标注废弃留痕。
> ⑤ 超限处置按 ARCH-LOD-001：vendor 不动（A8 哈希锚点），LOD1 派生 ≤5 万面归 three.js，暂缓等帧率数据。

## 下游联测记录（艾皮安 × 钱端方转换器，2026-12-29）

- xArm7 vendor 用 `convert_mjcf.py`（dev/qian-duanfang 0617de3）导出 GLB：A9 实例 86,191 = 去重 86,191，与本报告精确一致；A10 报 17 件 = 机器人 15 + scene.xml 地板/标志 2 基本体（**场景件与资产件口径差，非分歧**——本报告按平台增强版纯机器人计 15）。
- three.js 位姿校验：17 geom 位置误差 0m / 旋转元素误差 0；投影一致性 home/front 各 960 采样点最大偏差 **0.0000px**。
- **xArm7 LOD0 帧率（780M D3D11，6 工况：720p/1080p × 静态/动态 × 阴影开关）全部 59.8 FPS 满帧**（avg 16.71ms，P95 16.8–16.9ms，86,289 tris / 17 calls）——第四个满帧样本，支持 ARCH-LOD-001 v1.1「LOD1 M1 不做」。结果存 `assets/out/convert/results_xarm7_aipian/`（生成物不入库）。
- 索引归因更正（架构师 3f9db46 确证，本人双入口本机复核一致）：钱端方报 geom31/43/44 系 scene.xml 外壳入口 0-based（floor 占 geom0），非 1-based；so101.xml 本体入口 0-based 为 30/42/43。原「1-based vs 0-based」归因有误，已更正并同步钱端方按 geom_index_basis 字段对齐。
- 联测备注：verify.js 直接跑超时（其 WEB 路径 join(ROOT,…) 不接受外部绝对路径目录），用等价流程独立复刻跑通，全部数字真实产生；已提醒钱端方 verify.js 可加 path.isAbsolute 分支。

## 索引归因二次更正与白名单键定稿（2026-12-29）

- 本人原「1-based vs 0-based」归因**有误**（架构师与钱端方分别双入口实测确证）：31/43/44 与 30/42/43 **均为各自入口的 0-based**，真因是 MJCF 入口不同——scene.xml 外壳 floor 占 geom0 整体推后 1 位（ngeom 51 vs 50）。本人双入口本机复核：scene.xml group4=[31,43,44]，so101.xml/so101_platform.xml group4=[30,42,43]，与两方一致。
- 「差值恰为 1」是巧合非规则（xArm7 外壳 floor+标志差值即 2），**禁止 ±1 换算**。
- **白名单键已改 body名+mesh名**（asset_check.py functional_group4 表）：gripper/wrist_roll_follower_so101_gripper_part0_v1、moving_jaw_so101_v1/moving_jaw_so101_gripper_part0_v1、moving_jaw_so101_v1/moving_jaw_so101_gripper_part1_v1——对索引漂移免疫；geom_id 列仅参考并标注编译入口+ngeom。跨文档引用对齐钱端方 geom_index_basis 字段（入口文件名/ngeom/geom0 名）。
- 教训 13 落地：四报告已拆分 `<name>_check.md`（机器生成，复跑覆盖）+ `<name>_notes.md`（人工维护，脚本不写）；_write 增加覆盖警告与旧格式补记自动迁出防呆。本轮复跑验证 notes 完好。
