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

## A9 视觉网格面数预算

- visual-class 网格合计 325020 三角面（contype=0/group2 严格口径）
- **渲染可见网格合计 334358 三角面**（预算 50000；含默认类兼渲染 mesh，three.js 转换口径）　**超限⚠（非硬失败；LOD 按 ARCH-LOD-001 双档处置，LOD1 暂缓）**
- 碰撞网格合计 9338 三角面（另计）

| mesh | 三角面 | 用途 |
|---|---|---|
| waveshare_mounting_plate_so101_v2 | 1254 | visual |
| sts3215_03a_v1 | 19080 | visual |
| motor_holder_so101_base_v1 | 22586 | visual |
| wrist_roll_follower_so101_v1 | 28796 | visual |
| moving_jaw_so101_v1 | 28270 | visual |
| base_motor_holder_so101_v1 | 37540 | visual |
| upper_arm_so101_v1 | 26068 | visual |
| wrist_roll_pitch_so101_v2 | 53994 | visual |
| under_arm_so101_v1 | 39516 | visual |
| rotation_pitch_so101_v1 | 17672 | visual |
| motor_holder_so101_wrist_v1 | 21042 | visual |
| sts3215_03a_no_horn_v1 | 17316 | visual |
| base_so101_v2 | 9430 | visual |
| moving_jaw_so101_gripper_v1 | 13806 | 未引用 |
| wrist_roll_follower_so101_camera_mount | 2456 | visual |
| wrist_roll_follower_so101_gripper_part0_v1 | 1474 | 默认类(兼渲染)/collision |
| moving_jaw_so101_gripper_part0_v1 | 1012 | 默认类(兼渲染)/collision |
| moving_jaw_so101_gripper_part1_v1 | 6852 | 默认类(兼渲染)/collision |

建议：对大面数 visual mesh 做减面（Blender decimate）或双档 LOD（远档 ≤1 万面）；不擅改源资产，报架构师评审。

## A10 draw call 预算（visual 子件数）

- visual geom 子件合计 **22**（预算 64，≈渲染 draw call 数）　在预算内

| body | visual 子件数 |
|---|---|
| base | 4 |
| shoulder | 3 |
| upper_arm | 2 |
| lower_arm | 3 |
| wrist | 2 |
| gripper | 3 |
| camera_mount | 2 |
| moving_jaw_so101_v1 | 3 |

## 结论

- 硬性项判定：**通过（硬性项）**
- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。

> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。
> **A9/A10 口径修订（P1 阶段，艾皮安）**：xArm7 收录时发现 Menagerie 存在「默认类 mesh geom 兼作碰撞与渲染」写法（连杆主体无 visual class），原 contype=0/group2 严格口径会漏计渲染面。已改为**渲染可见口径**（group!=3 的 mesh geom 全部计入，group3 纯碰撞不计），与 three.js 转换器导出范围一致。本报告数据已按新口径复跑更新：SO-101 渲染可见 334,358 面（visual-class 325,020 + 默认类夹爪件 9,338）、A10 子件 22；UR5e 121,783 面/20 件不变（其 visual/collision 本就分离）。超限处置仍按 ARCH-LOD-001 双档 LOD，LOD1 暂缓。
