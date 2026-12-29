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

## A9 视觉网格面数（v1.5：双计数，5 万面为 LOD1 触发参考值非硬预算）

- **渲染可见·geom 实例合计 86191 三角面（主判定）**　超 LOD1 触发参考值 50000（1.7×）→ **建议派生 LOD1 供低端设备**（不阻断；LOD1 M1 不做，ARCH-LOD-001 v1.1）
- 渲染可见·mesh 去重合计 86191 三角面（资产体积/减面工作量口径）
- visual-class 严格口径 9704 面（contype=0/group2，历史对照）
- 碰撞网格合计 76487 三角面（另计）
- 口径（v1.4.1 定稿）：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group 语义：0=默认兼用（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。

| mesh | 三角面 | 用途 | 渲染引用次数 |
|---|---|---|---|
| link_base | 6094 | 默认类(兼渲染)/collision | 1 |
| link1 | 3682 | 默认类(兼渲染)/collision | 1 |
| link2 | 4510 | 默认类(兼渲染)/collision | 1 |
| link3 | 4740 | 默认类(兼渲染)/collision | 1 |
| link4 | 4872 | 默认类(兼渲染)/collision | 1 |
| link5 | 4580 | 默认类(兼渲染)/collision | 1 |
| link6 | 7986 | 默认类(兼渲染)/collision | 1 |
| link7 | 4632 | 未引用 | 0 |
| end_tool | 260 | 默认类(兼渲染)/collision | 1 |
| base_link | 24227 | 默认类(兼渲染)/collision | 1 |
| left_outer_knuckle | 444 | 默认类(兼渲染)/collision | 1 |
| left_finger | 4852 | visual | 1 |
| left_inner_knuckle | 7324 | 默认类(兼渲染)/collision | 1 |
| right_outer_knuckle | 444 | 默认类(兼渲染)/collision | 1 |
| right_finger | 4852 | visual | 1 |
| right_inner_knuckle | 7324 | 默认类(兼渲染)/collision | 1 |

处置（ARCH-LOD-001 v1.1）：vendor 源不动（A8 哈希锚点）；LOD1 M1 不做（三资产+4 台 SO-101 多机 201 万面实测全满帧，瓶颈在 draw call 非面数），低端 GPU 触发时再启动派生（≤5 万面归 three.js）。

## A10 draw call 预算（渲染可见 geom 实例数，v1.4 不去重）

- 渲染可见 geom 实例合计 **15**（预算 64，≈渲染 draw call 数；group∉{3,4} 全部 geom 含基本体）　在预算内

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

## HOME 保持与 A12 对照（真实运行；结论已按 ARCH-GRAV-001 更正）

| 工况 | 2s tcp 沉降 | max\|dq\| (rad) |
|---|---|---|
| 源参数（implicitfast, gravcomp=0） | 11.838mm | 0.01535 |
| 5s 延长 | 11.899mm（已收敛稳态） | — |
| ~~编译后改数组 m.body_gravcomp[:]=1~~ | 11.838mm（**静默无效路径：数据真实，方法错误**） | 0.01535 |
| 编译后改数组 + frictionloss=0 | 11.900mm（同一无效路径下的对照） | 0.01546 |
| integrator=implicit / euler | 11.838 / 11.837mm（排除积分器假设） | 0.01535 |
| **MjSpec body.gravcomp=1 → compile()（正确路径）** | **0.0000mm** | 0.00117 |

**结论更正（原解释有误，已更正）**：本报告初版称「gravcomp 开关无差异、机理未解」——原始数据真实，但实验走了**编译后直改 model 数组**路径：读回 body_gravcomp=1 正常，`qfrc_gravcomp` 却恒 0，力从未生效（MuJoCo 编译期构建被动力计算路径，改数组不重建）。架构师 ARCH-GRAV-001 四路径对照定案（docs/gravcomp-finding.md @ dev/gao-jianyuan）；本人本机 MjSpec 声明路径独立复核：`qfrc_gravcomp[1]=-13.513 N·m`，2s tcp 沉降 **0.0000mm**——**gravcomp 完全有效，正确声明后重载静差全额消除**。

**根因（力平衡实测，此部分原诊断正确）**：稳态 `qfrc_actuator ≈ qfrc_bias`（joint2 err=-0.00907rad × kp1500 ≈ -13.6N·m ≈ 重力矩 -13.62）——纯 P 位控挂重载静差 = 重力矩/kp。xArm7 臂自重 ~13.7kg。

**工程口径（按 ARCH-GRAV-001 修订）**：桌面重载臂 demo **生成 MJCF 时经 XML/MjSpec 声明 gravcomp=1 即可**，无需 IK 闭环兜底（原建议简化）；运行时开关必须 spec+recompile+状态迁移（B14 机制）。A4 场景项仍以 demo 实测为准。**排查范式：参数读回正常≠生效，验生效必须看物理量（qfrc_gravcomp/沉降）。**

## 面数与 draw call（v1.4 口径 + ARCH-LOD-001）

- xArm7 连杆主体 mesh 无 visual/collision 分离（默认类 geom 兼两用），严格 contype=0/group2 口径漏计（9,704 vs 86,191）——本报告已按 v1.4 渲染可见口径（group∉{3,4}）双计数输出：实例 86,191 = 去重 86,191（无复用 mesh）。超 5 万预算，LOD1 派生**暂缓**（等钱端方帧率数据）。
- A10 实例 15 件（默认类 mesh 13 + visual 2），预算内。

## 调参/管线教训（新增）

11. **CRLF 污染下载 URL**：Windows 下 `python -c "print(...)"` 输出 `\r\n`，文件列表被 bash `while read` 读入后 `\r` 残留文件名尾 → curl URL 带 `%0D` 全部 404（rebot 115 mesh 首轮全失败根因）。修法：`tr -d '\r'` 清洗，或写文件时 `open(..., newline="\n")` 显式控制。M1 导入管线统一 newline="\n"（架构师已定）。
12. **编译后改 model 数组静默无效（gravcomp）**：读回正常但力恒 0，验生效必须看物理量——详见上文结论更正与 ARCH-GRAV-001。同族坑：B9 mj_name2id 静默 -1。
13. **体检脚本复跑会覆盖同名报告的手写补记**：本轮 v1.4 复跑覆盖了 P1 初版补记（git 有底可恢复）。M1 管线设计须把「机器生成段」与「人工补记段」分离（补记独立文件或标记区段），已列管线设计输入。
