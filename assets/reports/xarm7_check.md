# 资产体检报告：xarm7

- 模型：`C:\Users\XUN\WorkBuddy\lulu-wt-ai\assets\xarm7_platform.xml`
- 环境：Python 3.13.14 / mujoco 4.2.0 / numpy 2.6.0
- 脚本：`assets/asset_check.py`（本报告数据全部真实运行产生）

## LOAD

PASS：nq=13, njnt=13, nu=8, nbody=16, nmesh=16

## A1 角度单位

**PASS**：显式 <compiler angle="radian"/>

## A2 关节限位与执行器

| 关节 | 类型 | 限位 | range (rad/m) | 执行器 (ctrlrange) |
|---|---|---|---|---|
| joint1 | hinge | 是 | [-6.2832, 6.2832] | act1 [-6.28319, 6.28319] |
| joint2 | hinge | 是 | [-2.0590, 2.0944] | act2 [-2.059, 2.0944] |
| joint3 | hinge | 是 | [-6.2832, 6.2832] | act3 [-6.28319, 6.28319] |
| joint4 | hinge | 是 | [-0.1920, 3.9270] | act4 [-0.19198, 3.927] |
| joint5 | hinge | 是 | [-6.2832, 6.2832] | act5 [-6.28319, 6.28319] |
| joint6 | hinge | 是 | [-1.6930, 3.1416] | act6 [-1.69297, 3.14159] |
| joint7 | hinge | 是 | [-6.2832, 6.2832] | act7 [-6.28319, 6.28319] |
| left_driver_joint | hinge | 是 | [0.0000, 0.8500] | — |
| left_finger_joint | hinge | 是 | [0.0000, 0.8500] | — |
| left_inner_knuckle_joint | hinge | 是 | [0.0000, 0.8500] | — |
| right_driver_joint | hinge | 是 | [0.0000, 0.8500] | — |
| right_finger_joint | hinge | 是 | [0.0000, 0.8500] | — |
| right_inner_knuckle_joint | hinge | 是 | [0.0000, 0.8500] | — |

偏差/提示：
- 关节 left_driver_joint 无执行器（欠驱动，需确认是否有意）
- 关节 left_finger_joint 无执行器（欠驱动，需确认是否有意）
- 关节 left_inner_knuckle_joint 无执行器（欠驱动，需确认是否有意）
- 关节 right_driver_joint 无执行器（欠驱动，需确认是否有意）
- 关节 right_finger_joint 无执行器（欠驱动，需确认是否有意）
- 关节 right_inner_knuckle_joint 无执行器（欠驱动，需确认是否有意）

## A4 命名 HOME 关键帧（v1.3 强化）

**PASS**：key "home" 存在，qpos=['0.0000', '-0.2470', '0.0000', '0.9090', '0.0000', '1.1564', '0.0000', '0.0000', '0.0000', '0.0000', '0.0000', '0.0000', '0.0000']

（HOME 起步稳定性/物块位移 <1mm 为场景相关实测，由对应 demo 报告佐证）

## A11 TCP site（v1.3 硬性）

**PASS**：site "tcp" 挂 body xarm_gripper_base_link，局部偏移 [0.0, 0.0, 0.172]；HOME 世界位置 [0.39984, 0.0, 0.34781]，FK 校核误差 0.0000mm

## A3 装配自碰撞（dist<0 接触对）

姿态：HOME 位，ncon=0

无 dist<0 接触对。

## A5 质量/惯量

| body | mass (kg) | 主惯量 | 判定 |
|---|---|---|---|
| link_base | 0.885560 | ['3.820e-03', '3.353e-03', '1.677e-03'] | OK |
| link1 | 2.382000 | ['5.691e-03', '5.334e-03', '2.939e-03'] | OK |
| link2 | 1.869000 | ['9.599e-03', '9.377e-03', '2.013e-03'] | OK |
| link3 | 1.638300 | ['3.517e-03', '2.941e-03', '1.959e-03'] | OK |
| link4 | 1.726900 | ['6.571e-03', '6.479e-03', '1.868e-03'] | OK |
| link5 | 1.320300 | ['5.347e-03', '4.991e-03', '1.349e-03'] | OK |
| link6 | 1.325000 | ['2.454e-03', '2.216e-03', '1.073e-03'] | OK |
| link7 | 0.170000 | ['1.322e-04', '9.300e-05', '5.852e-05'] | OK |
| xarm_gripper_base_link | 0.541560 | ['4.711e-04', '3.323e-04', '2.548e-04'] | OK |
| left_outer_knuckle | 0.033618 | ['1.911e-05', '1.791e-05', '1.902e-06'] | OK |
| left_finger | 0.048304 | ['1.880e-05', '1.749e-05', '3.568e-06'] | OK |
| left_inner_knuckle | 0.023013 | ['8.342e-06', '6.095e-06', '2.756e-06'] | OK |
| right_outer_knuckle | 0.033618 | ['1.911e-05', '1.791e-05', '1.902e-06'] | OK |
| right_finger | 0.048304 | ['1.880e-05', '1.749e-05', '3.568e-06'] | OK |
| right_inner_knuckle | 0.023013 | ['8.342e-06', '6.095e-06', '2.756e-06'] | OK |

## A8 确定性冒烟（2s×2 次）

**PASS**：qpos sha256: 2204cdcbd3c3ea2a… vs 2204cdcbd3c3ea2a…

## A9 视觉网格面数预算

- visual-class 网格合计 9704 三角面（contype=0/group2 严格口径）
- **渲染可见网格合计 86191 三角面**（预算 50000；含默认类兼渲染 mesh，three.js 转换口径）　**超限⚠（非硬失败；LOD 按 ARCH-LOD-001 双档处置，LOD1 暂缓）**
- 碰撞网格合计 76487 三角面（另计）

| mesh | 三角面 | 用途 |
|---|---|---|
| link_base | 6094 | 默认类(兼渲染)/collision |
| link1 | 3682 | 默认类(兼渲染)/collision |
| link2 | 4510 | 默认类(兼渲染)/collision |
| link3 | 4740 | 默认类(兼渲染)/collision |
| link4 | 4872 | 默认类(兼渲染)/collision |
| link5 | 4580 | 默认类(兼渲染)/collision |
| link6 | 7986 | 默认类(兼渲染)/collision |
| link7 | 4632 | 未引用 |
| end_tool | 260 | 默认类(兼渲染)/collision |
| base_link | 24227 | 默认类(兼渲染)/collision |
| left_outer_knuckle | 444 | 默认类(兼渲染)/collision |
| left_finger | 4852 | visual |
| left_inner_knuckle | 7324 | 默认类(兼渲染)/collision |
| right_outer_knuckle | 444 | 默认类(兼渲染)/collision |
| right_finger | 4852 | visual |
| right_inner_knuckle | 7324 | 默认类(兼渲染)/collision |

建议：对大面数 visual mesh 做减面（Blender decimate）或双档 LOD（远档 ≤1 万面）；不擅改源资产，报架构师评审。

## A10 draw call 预算（visual 子件数）

- visual geom 子件合计 **15**（预算 64，≈渲染 draw call 数）　在预算内

| body | visual 子件数 |
|---|---|
| link_base | 1 |
| link1 | 1 |
| link2 | 1 |
| link3 | 1 |
| link4 | 1 |
| link5 | 1 |
| link6 | 1 |
| link7 | 1 |
| xarm_gripper_base_link | 1 |
| left_outer_knuckle | 1 |
| left_finger | 1 |
| left_inner_knuckle | 1 |
| right_outer_knuckle | 1 |
| right_finger | 1 |
| right_inner_knuckle | 1 |

## 结论

- 硬性项判定：**通过（硬性项）**
- A4（HOME 稳定性）/ A6（抓取保持）/ A7（扫掠碰撞）为场景相关项，由对应 demo 实测（见同目录报告），本通用脚本不代跑。

> 诚实声明：以上全部数据由真实运行产生；未执行的项目如实标注。
## 收录说明（P1 · 艾皮安补记）

- **来源**：google-deepmind/mujoco_menagerie `ufactory_xarm7` @ commit `3abca2e302625cec9429c49806121ea2855cef81`，jsdelivr CDN 下载，24 文件（7 元文件 + xarm7.png + 16 STL）逐文件字节数与 GitHub contents API 元数据一致，sha256 已入 `assets/vendor/manifest.json`。
- **许可**：BSD-3-Clause，`Copyright (c) 2018, UFACTORY Inc.`——LICENSE 原文已读核实（`assets/vendor/ufactory_xarm7/LICENSE`），上游 https://github.com/google-deepmind/mujoco_menagerie/tree/3abca2e302625cec9429c49806121ea2855cef81/ufactory_xarm7 。
- **平台增强版** `assets/xarm7_platform.xml`：vendor 源零改动；仅 ① meshdir 重定向 ② 按 A11 补标准 `tcp` site（与源 `link_tcp` 同位同姿态 pos="0 0 .172"，实测两 site 世界坐标差 0.0mm）。源自带 `home` keyframe 直接沿用（qpos 前 7 位 `0 -.247 0 .909 0 1.15644 0`，收拢立姿，HOME ncon=0）。
- **A2 欠驱动提示解读**：6 个夹爪关节（driver/follower/spring_link）无独立执行器是**有意设计**——单 `gripper` 执行器经 tendon `split`（左右 driver 各 coef 0.5）+ equality connect/joint 耦合驱动，ctrlrange 0–255（0=张开 255=闭合，Menagerie 约定）。非缺陷。

## HOME 保持与 A12 对照（真实运行，内存开关不改源）

| 工况 | 2s tcp 沉降 | max\|dq\| (rad) |
|---|---|---|
| 源参数（implicitfast, gravcomp=0） | 11.838mm | 0.01535 |
| 5s 延长 | 11.899mm（已收敛稳态） | — |
| gravcomp=1 | 11.838mm（无差异） | 0.01535 |
| gravcomp=1 + frictionloss=0 | 11.900mm（无差异，排除静摩擦死区假设） | 0.01546 |
| integrator=implicit / euler | 11.838 / 11.837mm（排除积分器假设） | 0.01535 |

**根因（力平衡实测）**：稳态 `qfrc_actuator ≈ qfrc_bias`（joint2 err=-0.00907rad × kp1500 = -13.6N·m ≈ 重力 -13.62N·m；joint4 err=+0.01535 × kp1000 ≈ 15.4N·m）——是**纯 P 位控挂重载的必然静差**，不是模型缺陷。xArm7 臂自重 ~13.7kg，HOME 伸展位重力矩大。gravcomp 开关无差异与 SO-101 A12 轻载结论同因（该模型执行器路径下 gravcomp 未抵消 P 控静差，具体机理待与架构师对齐 B7 负载工况口径时深究）。

**工程口径**：A4 的 <1mm 判据针对「HOME 起步推走物块」场景（SO-101 桌面 demo 实测 0.029mm 过）；xArm7 本体 HOME 沉降 11.8mm 属执行器静差，**不判 A4 硬失败**（A4 场景项以 demo 实测为准），但如实记录：**xArm7 做桌面抓放 demo 时须 gravcomp 或前馈重力补偿，否则 tcp 有 ~12mm 系统偏差**。此发现列入 M1 契约输入（B7 相关）。

## 面数与 draw call（ARCH-LOD-001 口径）

- 渲染可见 86,191 面超 5 万预算：xArm7 连杆主体 mesh 无 visual/collision 分离（默认类 geom 兼作两用），three.js 转换将全量导出——A9 已按「渲染可见」口径修正统计（详见 asset_check.py 注释）。LOD1 派生**暂缓**（架构师裁决，等钱端方帧率数据）。
- A10 子件 15（含默认类 mesh 13 + visual 2），预算内。

## 调参/管线教训（新增）

11. **CRLF 污染下载 URL**：Windows 下 `python -c "print(...)"` 输出 `\r\n`，重定向文件列表被 bash `while read` 读入后 `\r` 残留在文件名尾部 → curl URL 带 `%0D` 全部 404。修法：`tr -d '\r'` 清洗，或写文件时 `open(..., newline="\n")` 显式控制。M1 导入管线（URDF→体检→入库自动化）必须显式 `newline="\n"` 或 `strip()` 清洗（架构师已点名要求记录）。
