# 资产体检报告：so101

- 模型：`C:\Users\XUN\WorkBuddy\lulu-wt-ai\assets\so101_platform.xml`
- 环境：Python 3.13.14 / mujoco 4.2.0 / numpy 2.6.0
- 脚本：`assets/asset_check.py`（本报告数据全部真实运行产生）

## LOAD

PASS：nq=6, njnt=6, nu=6, nbody=9, nmesh=18

## A1 角度单位

**PASS**：显式 <compiler angle="radian"/>

## A2 关节限位与执行器

| 关节 | 类型 | 限位 | range (rad/m) | 执行器 (ctrlrange) |
|---|---|---|---|---|
| shoulder_pan | hinge | 是 | [-1.9199, 1.9199] | shoulder_pan [-1.91986, 1.91986] |
| shoulder_lift | hinge | 是 | [-1.7453, 1.7453] | shoulder_lift [-1.74533, 1.74533] |
| elbow_flex | hinge | 是 | [-1.6900, 1.6900] | elbow_flex [-1.69, 1.69] |
| wrist_flex | hinge | 是 | [-1.6581, 1.6581] | wrist_flex [-1.65806, 1.65806] |
| wrist_roll | hinge | 是 | [-2.7438, 2.8412] | wrist_roll [-2.74385, 2.84121] |
| gripper | hinge | 是 | [-0.1745, 1.7453] | gripper [-0.17453, 1.74533] |

## A4 命名 HOME 关键帧（v1.3 强化）

**PASS**：key "home" 存在，qpos=['0.0000', '0.0000', '0.4735', '1.1772', '1.5844', '0.3000']

（HOME 起步稳定性/物块位移 <1mm 为场景相关实测，由对应 demo 报告佐证）

## A11 TCP site（v1.3 硬性）

**PASS**：site "tcp" 挂 body gripper，局部偏移 [0.01184, -0.0002, -0.10123]；HOME 世界位置 [0.20732, 0.01165, 0.01042]，FK 校核误差 0.0000mm

## A3 装配自碰撞（dist<0 接触对）

姿态：HOME 位，ncon=0

无 dist<0 接触对。

## A5 质量/惯量

| body | mass (kg) | 主惯量 | 判定 |
|---|---|---|---|
| base | 0.147000 | ['1.361e-04', '1.318e-04', '1.132e-04'] | OK |
| shoulder | 0.100006 | ['8.378e-05', '8.104e-05', '2.396e-05'] | OK |
| upper_arm | 0.103000 | ['1.509e-04', '1.425e-04', '3.725e-05'] | OK |
| lower_arm | 0.104000 | ['1.603e-04', '1.453e-04', '2.831e-05'] | OK |
| wrist | 0.079000 | ['3.683e-05', '2.745e-05', '1.894e-05'] | OK |
| gripper | 0.087000 | ['4.337e-05', '3.772e-05', '2.428e-05'] | OK |
| camera_mount | 0.013444 | ['5.429e-06', '4.244e-06', '1.373e-06'] | OK |
| moving_jaw_so101_v1 | 0.012000 | ['6.636e-06', '5.291e-06', '1.865e-06'] | OK |

## A8 确定性冒烟（2s×2 次）

**PASS**：qpos sha256: ea4b1d1ec29ac367… vs ea4b1d1ec29ac367…

## A9 视觉网格面数预算（v1.4 双计数）

- **渲染可见·geom 实例合计 401340 三角面（主判定，预算 50000）**　**超限⚠（非硬失败；LOD 按 ARCH-LOD-001 双档处置，LOD1 暂缓）**
- 渲染可见·mesh 去重合计 325020 三角面（资产体积/减面工作量口径）
- visual-class 严格口径 325020 面（contype=0/group2，历史对照）
- 碰撞网格合计 9338 三角面（另计）
- 口径：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group4 不渲染但参与碰撞（前端导出口径待 v1.5 定稿）。

| mesh | 三角面 | 用途 | 渲染引用次数 |
|---|---|---|---|
| waveshare_mounting_plate_so101_v2 | 1254 | visual | 1 |
| sts3215_03a_v1 | 19080 | visual | 5 |
| motor_holder_so101_base_v1 | 22586 | visual | 1 |
| wrist_roll_follower_so101_v1 | 28796 | visual | 1 |
| moving_jaw_so101_v1 | 28270 | visual | 1 |
| base_motor_holder_so101_v1 | 37540 | visual | 1 |
| upper_arm_so101_v1 | 26068 | visual | 1 |
| wrist_roll_pitch_so101_v2 | 53994 | visual | 1 |
| under_arm_so101_v1 | 39516 | visual | 1 |
| rotation_pitch_so101_v1 | 17672 | visual | 1 |
| motor_holder_so101_wrist_v1 | 21042 | visual | 1 |
| sts3215_03a_no_horn_v1 | 17316 | visual | 1 |
| base_so101_v2 | 9430 | visual | 1 |
| moving_jaw_so101_gripper_v1 | 13806 | 未引用 | 0 |
| wrist_roll_follower_so101_camera_mount | 2456 | visual | 1 |
| wrist_roll_follower_so101_gripper_part0_v1 | 1474 | collision | 0 |
| moving_jaw_so101_gripper_part0_v1 | 1012 | collision | 0 |
| moving_jaw_so101_gripper_part1_v1 | 6852 | collision | 0 |

处置（ARCH-LOD-001）：vendor 源不动（A8 哈希锚点），LOD1 派生 ≤5 万面归 three.js 转换器；LOD1 暂缓等帧率数据与工具链对齐。

## A10 draw call 预算（渲染可见 geom 实例数，v1.4 不去重）

- 渲染可见 geom 实例合计 **20**（预算 64，≈渲染 draw call 数；group∉{3,4} 全部 geom 含基本体）　在预算内

| body | visual 子件数 |
|---|---|
| base | 4 |
| shoulder | 3 |
| upper_arm | 2 |
| lower_arm | 3 |
| wrist | 2 |
| gripper | 2 |
| camera_mount | 3 |
| moving_jaw_so101_v1 | 1 |

## 结论

- 硬性项判定：**通过（硬性项）**
- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。

> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。
> **A9/A10 口径演进补记（艾皮安，v1.4 定稿）**：
> ① P1 阶段发现 xArm7 式「默认类 mesh geom 兼碰撞渲染」写法致原 contype=0/group2 口径漏计，改渲染可见口径；
> ② 架构师 v1.4 裁决（ASSET-SPEC-001）：**主判定按 geom 实例计数不去重**（同一 mesh 被 N 个 geom 引用 = N 次 GPU 顶点提交），去重数并列报告；group∉{3,4} 全计入（group4 不渲染但参与碰撞，前端导出口径待 v1.5 定稿——遗留项）。
> ③ 本报告正文已由 v1.4 脚本真实复跑生成。SO-101 关键数字：渲染 mesh geom 18 件，实例 401,340 面 / 去重 325,020 面（sts3215_03a_v1 19,080 面被 5 geom 引用是主差异源）；A10 渲染可见 geom 实例 20（18 mesh + wrist_camera_pcb group2 box + wrist_camera_lens group1 cylinder——初版只认 group2 漏计 lens，已修）。
> ④ 与架构师复核数字的对账（**已裁决闭环，ASSET-SPEC-001 v1.4.1 @ dev/gao-jianyuan a0329c2**）：架构师 v1.4 初稿「实例 21 件 410,678 面 / A10 23 件」系把 group4 夹爪碰撞件（3 件 9,338 面）误计入渲染，与其「group4 不渲染」澄清自相矛盾；裁决采纳本报告口径——**正式渲染口径 group∉{3,4}**，group 语义定死：0=默认类兼碰撞显示（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。SO-101 正式数字（架构师本机独立复核一致）：**实例 401,340 面 / 18 mesh geom，去重 325,020 / 14 mesh，A10 = 20 件**。v1.4 初稿数字已在规格中标注废弃留痕。
> ⑤ 超限处置按 ARCH-LOD-001：vendor 不动（A8 哈希锚点），LOD1 派生 ≤5 万面归 three.js，暂缓等帧率数据。
