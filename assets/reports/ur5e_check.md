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

## A9 视觉网格面数（v1.5：双计数，5 万面为 LOD1 触发参考值非硬预算）

- **渲染可见·geom 实例合计 121783 三角面（主判定）**　超 LOD1 触发参考值 50000（2.4×）→ **建议派生 LOD1 供低端设备**（不阻断；LOD1 M1 不做，ARCH-LOD-001 v1.1）
- 渲染可见·mesh 去重合计 121783 三角面（资产体积/减面工作量口径）
- visual-class 严格口径 121783 面（contype=0/group2，历史对照）
- 碰撞网格合计 0 三角面（另计）
- 口径（v1.4.1 定稿）：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group 语义：0=默认兼用（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。

| mesh | 三角面 | 用途 | 渲染引用次数 |
|---|---|---|---|
| base_0 | 2240 | visual | 1 |
| base_1 | 2598 | visual | 1 |
| shoulder_0 | 11435 | visual | 1 |
| shoulder_1 | 2268 | visual | 1 |
| shoulder_2 | 9587 | visual | 1 |
| upperarm_0 | 620 | visual | 1 |
| upperarm_1 | 4255 | visual | 1 |
| upperarm_2 | 14489 | visual | 1 |
| upperarm_3 | 20756 | visual | 1 |
| forearm_0 | 6540 | visual | 1 |
| forearm_1 | 321 | visual | 1 |
| forearm_2 | 3696 | visual | 1 |
| forearm_3 | 4499 | visual | 1 |
| wrist1_0 | 1149 | visual | 1 |
| wrist1_1 | 9513 | visual | 1 |
| wrist1_2 | 6626 | visual | 1 |
| wrist2_0 | 3451 | visual | 1 |
| wrist2_1 | 8310 | visual | 1 |
| wrist2_2 | 8519 | visual | 1 |
| wrist3 | 911 | visual | 1 |

处置（ARCH-LOD-001 v1.1）：vendor 源不动（A8 哈希锚点）；LOD1 M1 不做（三资产+4 台 SO-101 多机 201 万面实测全满帧，瓶颈在 draw call 非面数），低端 GPU 触发时再启动派生（≤5 万面归 three.js）。

## A10 draw call 预算（渲染可见 geom 实例数，v1.4 不去重）

- 渲染可见 geom 实例合计 **20**（预算 64，≈渲染 draw call 数；group∉{3,4} 全部 geom 含基本体）　在预算内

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
> **A9/A10 口径演进补记（艾皮安，v1.4 定稿）**：主判定改 geom 实例计数（v1.4），UR5e visual/collision 分离规范且无 mesh 复用，实例=去重=121,783 面 / 20 件，各口径数字一致不受影响。超预算 2.4×，按 ARCH-LOD-001 双档 LOD 处置，LOD1 暂缓（钱端方实测 LOD0 全工况 59.8FPS 满帧，支持降保险档，裁决在架构师）。许可口径确认 BSD-3-Clause（非 Apache）。
