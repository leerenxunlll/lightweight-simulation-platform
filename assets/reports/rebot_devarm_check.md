# 资产体检报告：rebot_devarm

- 模型：`C:\Users\XUN\WorkBuddy\lulu-wt-ai\assets\rebot_devarm_platform.xml`
- 环境：Python 3.13.14 / mujoco 4.2.0 / numpy 2.6.0
- 脚本：`assets/asset_check.py`（本报告数据全部真实运行产生）

## LOAD

PASS：nq=8, njnt=8, nu=8, nbody=11, nmesh=115

## A1 角度单位

**PASS**：显式 <compiler angle="radian"/>

## A2 关节限位与执行器

| 关节 | 类型 | 限位 | range (rad/m) | 执行器 (ctrlrange) |
|---|---|---|---|---|
| joint1 | hinge | 是 | [-2.8000, 2.8000] | joint1 [-2.8, 2.8] |
| joint2 | hinge | 是 | [-3.1400, 0.0000] | joint2 [-3.14, 0.0] |
| joint3 | hinge | 是 | [-3.1400, 0.0000] | joint3 [-3.14, 0.0] |
| joint4 | hinge | 是 | [-1.7900, 1.6900] | joint4 [-1.79, 1.69] |
| joint5 | hinge | 是 | [-1.5700, 1.5700] | joint5 [-1.57, 1.57] |
| joint6 | hinge | 是 | [-3.1400, 3.1400] | joint6 [-3.14, 3.14] |
| joint_left | slide | 是 | [0.0000, 0.0500] | joint_left [0.0, 0.05] |
| joint_right | slide | 是 | [0.0000, 0.0500] | joint_right [0.0, 0.05] |

## A4 命名 HOME 关键帧（v1.3 强化）

**PASS**：key "home" 存在，qpos=['0.0000', '-0.7000', '-1.1000', '0.0000', '0.0000', '0.0000', '0.0000', '0.0000']

（HOME 起步稳定性/物块位移 <1mm 为场景相关实测，由对应 demo 报告佐证）

## A11 TCP site（v1.3 硬性）

**PASS**：site "tcp" 挂 body gripper_end，局部偏移 [-0.0597, 0.0, 0.0]；HOME 世界位置 [0.23302, 0.0, 0.5424]，FK 校核误差 0.0000mm

## A3 装配自碰撞（dist<0 接触对）

姿态：HOME 位，ncon=0

无 dist<0 接触对。

## A5 质量/惯量

| body | mass (kg) | 主惯量 | 判定 |
|---|---|---|---|
| base_link | 1.177400 | ['2.759e-03', '2.131e-03', '1.330e-03'] | OK |
| link1 | 0.465500 | ['2.728e-04', '2.134e-04', '1.546e-04'] | OK |
| link2 | 1.552000 | ['1.008e-02', '9.885e-03', '5.775e-04'] | OK |
| link3 | 1.252000 | ['7.642e-03', '7.459e-03', '5.512e-04'] | OK |
| link4 | 0.460000 | ['6.197e-04', '4.652e-04', '2.253e-04'] | OK |
| link5 | 0.201205 | ['9.846e-05', '7.392e-05', '7.098e-05'] | OK |
| link6 | 0.100000 | ['2.848e-05', '1.474e-05', '1.457e-05'] | OK |
| gripper_end | 0.650000 | ['4.536e-04', '3.735e-04', '1.583e-04'] | OK |
| gripper_left | 0.075200 | ['1.099e-05', '9.501e-06', '9.308e-06'] | OK |
| gripper_right | 0.075200 | ['1.099e-05', '9.501e-06', '9.308e-06'] | OK |

## A8 确定性冒烟（2s×2 次）

**PASS**：qpos sha256: 682e8b5489bc24c2… vs 682e8b5489bc24c2…

## A9 视觉网格面数（v1.5：双计数，5 万面为 LOD1 触发参考值非硬预算）

- **渲染可见·geom 实例合计 267066 三角面（主判定）**　超 LOD1 触发参考值 50000（5.3×）→ **建议派生 LOD1 供低端设备**（不阻断；LOD1 M1 不做，ARCH-LOD-001 v1.1）
- 渲染可见·mesh 去重合计 267066 三角面（资产体积/减面工作量口径）
- visual-class 严格口径 267066 面（contype=0/group2，历史对照）
- 碰撞网格合计 31573 三角面（另计）
- 口径（v1.4.1 定稿）：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group 语义：0=默认兼用（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。

| mesh | 三角面 | 用途 | 渲染引用次数 |
|---|---|---|---|
| base_link | 28634 | visual | 1 |
| cnc2 | 8034 | visual | 1 |
| cnc3 | 23550 | visual | 1 |
| cnc4 | 10018 | visual | 1 |
| cnc5 | 3000 | visual | 1 |
| cnc7 | 4086 | visual | 1 |
| cnc_left | 2544 | visual | 1 |
| cnc_right | 2544 | visual | 1 |
| link1 | 11074 | visual | 1 |
| link6 | 8574 | visual | 1 |
| motor_2_3 | 31996 | visual | 1 |
| motor_4 | 29440 | visual | 1 |
| motor_5 | 26392 | visual | 1 |
| motor_6 | 25756 | visual | 1 |
| motor_7 | 26480 | visual | 1 |
| pla2_black | 4590 | visual | 1 |
| pla2_green | 2056 | visual | 1 |
| pla3_black | 3778 | visual | 1 |
| pla3_green | 2056 | visual | 1 |
| pla5_green | 1166 | visual | 1 |
| pla7_green | 1010 | visual | 1 |
| pla_left | 5144 | visual | 1 |
| pla_right | 5144 | visual | 1 |
| base_link_col_0 | 318 | collision | 0 |
| base_link_col_1 | 306 | collision | 0 |
| base_link_col_2 | 450 | collision | 0 |
| base_link_col_3 | 234 | collision | 0 |
| base_link_col_4 | 488 | collision | 0 |
| base_link_col_5 | 260 | collision | 0 |
| base_link_col_6 | 336 | collision | 0 |
| base_link_col_7 | 336 | collision | 0 |
| link1_col_0 | 260 | collision | 0 |
| link1_col_1 | 52 | collision | 0 |
| link1_col_2 | 38 | collision | 0 |
| link1_col_3 | 306 | collision | 0 |
| link1_col_4 | 904 | collision | 0 |
| link1_col_5 | 220 | collision | 0 |
| link1_col_6 | 186 | collision | 0 |
| link1_col_7 | 332 | collision | 0 |
| link1_col_8 | 954 | collision | 0 |
| link1_col_9 | 140 | collision | 0 |
| link1_col_10 | 246 | collision | 0 |
| link2_col_0 | 276 | collision | 0 |
| link2_col_1 | 150 | collision | 0 |
| link2_col_2 | 138 | collision | 0 |
| link2_col_3 | 408 | collision | 0 |
| link2_col_4 | 416 | collision | 0 |
| link2_col_5 | 716 | collision | 0 |
| link2_col_6 | 68 | collision | 0 |
| link2_col_7 | 182 | collision | 0 |
| link3_col_0 | 506 | collision | 0 |
| link3_col_1 | 462 | collision | 0 |
| link3_col_2 | 276 | collision | 0 |
| link3_col_3 | 554 | collision | 0 |
| link3_col_4 | 210 | collision | 0 |
| link3_col_5 | 256 | collision | 0 |
| link3_col_6 | 198 | collision | 0 |
| link3_col_7 | 240 | collision | 0 |
| link3_col_8 | 146 | collision | 0 |
| link3_col_9 | 127 | collision | 0 |
| link4_col_0 | 986 | collision | 0 |
| link4_col_1 | 986 | collision | 0 |
| link4_col_2 | 873 | collision | 0 |
| link4_col_3 | 337 | collision | 0 |
| link4_col_4 | 341 | collision | 0 |
| link4_col_5 | 98 | collision | 0 |
| link4_col_6 | 108 | collision | 0 |
| link4_col_7 | 95 | collision | 0 |
| link4_col_8 | 103 | collision | 0 |
| link5_col_0 | 379 | collision | 0 |
| link5_col_1 | 1462 | collision | 0 |
| link5_col_2 | 134 | collision | 0 |
| link5_col_3 | 134 | collision | 0 |
| link5_col_4 | 160 | collision | 0 |
| link5_col_5 | 323 | collision | 0 |
| link5_col_6 | 316 | collision | 0 |
| link5_col_7 | 681 | collision | 0 |
| link5_col_8 | 410 | collision | 0 |
| link5_col_9 | 412 | collision | 0 |
| link6_col_0 | 673 | collision | 0 |
| link6_col_1 | 766 | collision | 0 |
| link6_col_2 | 675 | collision | 0 |
| link6_col_3 | 762 | collision | 0 |
| link6_col_4 | 537 | collision | 0 |
| link6_col_5 | 566 | collision | 0 |
| link6_col_6 | 595 | collision | 0 |
| link6_col_7 | 642 | collision | 0 |
| gripper_end_col_0 | 84 | collision | 0 |
| gripper_end_col_1 | 90 | collision | 0 |
| gripper_end_col_2 | 88 | collision | 0 |
| gripper_end_col_3 | 90 | collision | 0 |
| gripper_end_col_4 | 120 | collision | 0 |
| gripper_end_col_5 | 170 | collision | 0 |
| gripper_end_col_6 | 238 | collision | 0 |
| gripper_end_col_7 | 258 | collision | 0 |
| gripper_end_col_8 | 258 | collision | 0 |
| gripper_end_col_9 | 370 | collision | 0 |
| gripper_end_col_10 | 354 | collision | 0 |
| gripper_end_col_11 | 246 | collision | 0 |
| gripper_left_col_0 | 443 | collision | 0 |
| gripper_left_col_1 | 179 | collision | 0 |
| gripper_left_col_2 | 94 | collision | 0 |
| gripper_left_col_3 | 110 | collision | 0 |
| gripper_left_col_4 | 515 | collision | 0 |
| gripper_left_col_5 | 274 | collision | 0 |
| gripper_left_col_6 | 122 | collision | 0 |
| gripper_left_col_7 | 207 | collision | 0 |
| gripper_right_col_0 | 106 | collision | 0 |
| gripper_right_col_1 | 194 | collision | 0 |
| gripper_right_col_2 | 101 | collision | 0 |
| gripper_right_col_3 | 188 | collision | 0 |
| gripper_right_col_4 | 314 | collision | 0 |
| gripper_right_col_5 | 496 | collision | 0 |
| gripper_right_col_6 | 313 | collision | 0 |
| gripper_right_col_7 | 302 | collision | 0 |

处置（ARCH-LOD-001 v1.1）：vendor 源不动（A8 哈希锚点）；LOD1 M1 不做（三资产+4 台 SO-101 多机 201 万面实测全满帧，瓶颈在 draw call 非面数），低端 GPU 触发时再启动派生（≤5 万面归 three.js）。

## A10 draw call 预算（渲染可见 geom 实例数，v1.4 不去重）

- 渲染可见 geom 实例合计 **23**（预算 64，≈渲染 draw call 数；group∉{3,4} 全部 geom 含基本体）　在预算内

| body | visual 子件数 |
|---|---|
| base_link | 1 |
| link1 | 1 |
| link2 | 4 |
| link3 | 4 |
| link4 | 2 |
| link5 | 3 |
| link6 | 1 |
| gripper_end | 3 |
| gripper_left | 2 |
| gripper_right | 2 |

## 结论

- 硬性项判定：**通过（硬性项）**
- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。

> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。
## 收录说明（P1 · 艾皮安补记）

- **型号系推断**：老板原话「rebot,sos101之类」，Menagerie 中唯一 rebot 系资产为 `seeed_rebot_devarm`（Seeed Studio reBot DevArm，6DOF + 平行夹爪，RobStride RS-06/RS-00 准直驱）。README 明确其上游为 Seeed-Projects/reBot-Isaacsim 公开 URDF，且经 Pinocchio/Isaac Sim/实机三方动力学核对（g(q) 误差 <1e-5 N·m）。**按 P1 收录，老板如有具体所指再替换**（team-lead 已确认此口径）。
- **来源**：google-deepmind/mujoco_menagerie `seeed_rebot_devarm` @ commit `3abca2e302625cec9429c49806121ea2855cef81`，121 文件（5 元文件 + png + 115 mesh：23 visual STL + 92 collision 凸分解）逐文件字节校验全过，sha256 入 manifest。首轮 115 全失败根因是 CRLF 污染 URL（xarm7 报告教训 11），`tr -d '\r'` 修复后 110 成功 + 5 瞬时失败重试补齐。
- **许可**：MIT，`Copyright (c) 2026 Seeed Studio`——LICENSE 原文已读核实，README 声明 mesh 与物理参数同 MIT 上游继承。上游 https://github.com/google-deepmind/mujoco_menagerie/tree/3abca2e302625cec9429c49806121ea2855cef81/seeed_rebot_devarm 。
- **平台增强版** `assets/rebot_devarm_platform.xml`：vendor 源零改动；① meshdir 重定向 ② 补标准 `tcp` site ③ 平台 `home` keyframe 取原厂 `raised` 展开位（原厂 `home` 全零位是收拢贴底座姿态，不宜作业起步；全零位保留改名 `zero_folded`）。

## TCP 实测依据（A11）

源模型**无任何 tcp/attachment site**（须平台补）。实测方法：HOME 位 `mj_forward` 后取两指板 collision mesh（`gripper_left_col_2/3`、`gripper_right_col_0/2`）全部顶点（编译后 mesh_vert，非原始 STL 帧）变换到 `gripper_end` 局部系，并集 AABB x[-0.07241,-0.04693] y[-0.02984,0.02988] z[-0.02007,0.02008] → 中点 **(-0.0597, 0, 0)**；site quat="0 0.7071 0 0.7071"（z 轴=接近方向指向指尖外，y 轴=开合方向）。HOME 世界位置 [0.23302, 0, 0.5424]，FK 校核误差 0.0000mm。开合方向实证：joint_left 世界滑轴 (0,-1,0)、joint_right (0,+1,0)，滑轨 0–0.05m ×2 = 最大开口 100mm，equality joint 1:1 耦合。

## HOME 保持与 A12 对照（真实运行；结论已按 ARCH-GRAV-001 更正）

| 工况 | 2s tcp 沉降 | max\|dq\| (rad) |
|---|---|---|
| 源参数（implicitfast, gravcomp=0） | 5.722mm | 0.01451 |
| 5s 延长 | 5.722mm（稳态） | — |
| ~~编译后改数组 gravcomp=1（±frictionloss=0）~~ | 5.722mm（**静默无效路径，方法错误**） | 0.01451 |
| implicit / euler | 5.722mm（排除积分器假设） | 0.01451 |
| **MjSpec body.gravcomp=1 → compile()（正确路径）** | **0.0000mm** | 0.00000 |

**结论更正（原解释有误，已更正）**：初版「gravcomp 无差异」系编译后改数组静默无效（读回正常但 qfrc_gravcomp 恒 0），详见 ARCH-GRAV-001（docs/gravcomp-finding.md @ dev/gao-jianyuan）。本机 MjSpec 声明路径独立复核：`qfrc_gravcomp[1]=-0.962 N·m`，2s tcp 沉降 **0.0000mm**、max|dq|=0——gravcomp 正确声明后静差全额消除。

根因（原诊断正确）：稳态 `qfrc_actuator ≈ qfrc_bias`（joint4 err=-0.01451 × kp120 = -1.74N·m ≈ 重力矩），纯 P 位控静差（joint4 为 rs00 小电机 kp120 挂 link4 以上自重）。臂总质量 ~5.94kg。工程口径：生成时 XML/MjSpec 声明 gravcomp=1 即可，无需 IK 闭环兜底；运行时开关走 spec+recompile（B14）。

## 面数与 draw call（v1.4 口径 + ARCH-LOD-001）

- 渲染实例 267,066 面 = 去重 267,066（无复用 mesh），超预算（23 visual STL 大写 / 92 collision 凸分解小写分离规范）。LOD1 暂缓。
- A10 实例 23 件，预算内。collision 31,573 面（maxhullvert=64 已控凸包复杂度）。
- 自碰撞设计良好：11 对 contact exclude 有明确几何依据（README 记录 0.15mm/0.77mm 近接触对），HOME ncon=0 实证。
