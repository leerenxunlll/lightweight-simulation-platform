# 资产体检报告：ur5e

- 模型：`C:\Users\XUN\WorkBuddy\lulu-wt-ai\assets\ur5e_platform.xml`
- 环境：Python 3.13.14 / mujoco 4.2.0 / numpy 2.6.0
- 脚本：`assets/asset_check.py`（本报告数据全部真实运行产生）

## LOAD

PASS：nq=6, njnt=6, nu=6, nbody=8, nmesh=20

## A1 角度单位

**PASS**：显式 <compiler angle="radian"/>

## A2 关节限位与执行器

| 关节 | 类型 | 限位 | range (rad/m) | 执行器 (ctrlrange) |
|---|---|---|---|---|
| shoulder_pan_joint | hinge | 是 | [-6.2832, 6.2832] | shoulder_pan [-6.2831, 6.2831] |
| shoulder_lift_joint | hinge | 是 | [-6.2832, 6.2832] | shoulder_lift [-6.2831, 6.2831] |
| elbow_joint | hinge | 是 | [-3.1415, 3.1415] | elbow [-3.1415, 3.1415] |
| wrist_1_joint | hinge | 是 | [-6.2832, 6.2832] | wrist_1 [-6.2831, 6.2831] |
| wrist_2_joint | hinge | 是 | [-6.2832, 6.2832] | wrist_2 [-6.2831, 6.2831] |
| wrist_3_joint | hinge | 是 | [-6.2832, 6.2832] | wrist_3 [-6.2831, 6.2831] |

## A4 命名 HOME 关键帧（v1.3 强化）

**PASS**：key "home" 存在，qpos=['-1.5708', '-1.5708', '1.5708', '-1.5708', '-1.5708', '0.0000']

（HOME 起步稳定性/物块位移 <1mm 为场景相关实测，由对应 demo 报告佐证）

## A11 TCP site（v1.3 硬性）

**PASS**：site "tcp" 挂 body wrist_3_link，局部偏移 [0.0, 0.1, 0.0]；HOME 世界位置 [-0.134, 0.492, 0.488]，FK 校核误差 0.0000mm

## A3 装配自碰撞（dist<0 接触对）

姿态：HOME 位，ncon=0

无 dist<0 接触对。

## A5 质量/惯量

| body | mass (kg) | 主惯量 | 判定 |
|---|---|---|---|
| base | 4.000000 | ['4.433e-03', '4.433e-03', '7.200e-03'] | OK |
| shoulder_link | 3.700000 | ['1.027e-02', '1.027e-02', '6.660e-03'] | OK |
| upper_arm_link | 8.393000 | ['1.339e-01', '1.339e-01', '1.511e-02'] | OK |
| forearm_link | 2.275000 | ['3.118e-02', '3.118e-02', '4.095e-03'] | OK |
| wrist_1_link | 1.219000 | ['2.560e-03', '2.560e-03', '2.194e-03'] | OK |
| wrist_2_link | 1.219000 | ['2.560e-03', '2.560e-03', '2.194e-03'] | OK |
| wrist_3_link | 0.188900 | ['1.321e-04', '9.909e-05', '9.909e-05'] | OK |

## A8 确定性冒烟（2s×2 次）

**PASS**：qpos sha256: a3691bf57dece69a… vs a3691bf57dece69a…

## A9 视觉网格面数预算

- visual-class 网格合计 121783 三角面（contype=0/group2 严格口径）
- **渲染可见网格合计 121783 三角面**（预算 50000；含默认类兼渲染 mesh，three.js 转换口径）　**超限⚠（非硬失败；LOD 按 ARCH-LOD-001 双档处置，LOD1 暂缓）**
- 碰撞网格合计 0 三角面（另计）

| mesh | 三角面 | 用途 |
|---|---|---|
| base_0 | 2240 | visual |
| base_1 | 2598 | visual |
| shoulder_0 | 11435 | visual |
| shoulder_1 | 2268 | visual |
| shoulder_2 | 9587 | visual |
| upperarm_0 | 620 | visual |
| upperarm_1 | 4255 | visual |
| upperarm_2 | 14489 | visual |
| upperarm_3 | 20756 | visual |
| forearm_0 | 6540 | visual |
| forearm_1 | 321 | visual |
| forearm_2 | 3696 | visual |
| forearm_3 | 4499 | visual |
| wrist1_0 | 1149 | visual |
| wrist1_1 | 9513 | visual |
| wrist1_2 | 6626 | visual |
| wrist2_0 | 3451 | visual |
| wrist2_1 | 8310 | visual |
| wrist2_2 | 8519 | visual |
| wrist3 | 911 | visual |

建议：对大面数 visual mesh 做减面（Blender decimate）或双档 LOD（远档 ≤1 万面）；不擅改源资产，报架构师评审。

## A10 draw call 预算（visual 子件数）

- visual geom 子件合计 **20**（预算 64，≈渲染 draw call 数）　在预算内

| body | visual 子件数 |
|---|---|
| base | 2 |
| shoulder_link | 3 |
| upper_arm_link | 4 |
| forearm_link | 4 |
| wrist_1_link | 3 |
| wrist_2_link | 3 |
| wrist_3_link | 1 |

## 结论

- 硬性项判定：**通过（硬性项）**
- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。

> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。
> **A9/A10 口径修订（P1 阶段，艾皮安）**：xArm7 收录时发现 Menagerie 存在「默认类 mesh geom 兼作碰撞与渲染」写法（连杆主体无 visual class），原 contype=0/group2 严格口径会漏计渲染面。已改为**渲染可见口径**（group!=3 的 mesh geom 全部计入，group3 纯碰撞不计），与 three.js 转换器导出范围一致。本报告数据已按新口径复跑更新：SO-101 渲染可见 334,358 面（visual-class 325,020 + 默认类夹爪件 9,338）、A10 子件 22；UR5e 121,783 面/20 件不变（其 visual/collision 本就分离）。超限处置仍按 ARCH-LOD-001 双档 LOD，LOD1 暂缓。
