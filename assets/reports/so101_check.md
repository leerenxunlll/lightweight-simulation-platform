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

## A9 视觉网格面数（v1.5：双计数，5 万面为 LOD1 触发参考值非硬预算）

- **渲染可见·geom 实例合计 401340 三角面（主判定）**　超 LOD1 触发参考值 50000（8.0×）→ **建议派生 LOD1 供低端设备**（不阻断；LOD1 M1 不做，ARCH-LOD-001 v1.1）
- 渲染可见·mesh 去重合计 325020 三角面（资产体积/减面工作量口径）
- visual-class 严格口径 325020 面（contype=0/group2，历史对照）
- 碰撞网格合计 9338 三角面（另计）
- 口径（v1.4.1 定稿）：group∉{3,4} 的 mesh geom 计入渲染；同一 mesh 被 N 个 geom 引用记 N 次（GPU 顶点提交）。group 语义：0=默认兼用（计入）、1/2=视觉（计入）、3=纯碰撞（不计）、4=碰撞功能件（不计但参与碰撞）。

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

**functional_group4（v1.5 已裁决白名单导出）**：3 件 / 9338 实例面——不占 A9/A10 预算，另列统计，计入整场景 call 总预算（≤2000）。夹持面是抓取任务关键视觉反馈区（三档视距实测全景仍 1.13% 像素差）。

白名单匹配键 = **body名 + mesh名**（对索引漂移免疫）；geom_id 仅为参考，编译入口 `so101_platform.xml`（ngeom=50）——跨文档引用须核对 geom_index_basis（入口文件名/ngeom/geom0），不同 MJCF 入口索引整体平移，禁止 ±1 换算。

| body | mesh | 三角面 | geom_id（本入口 0-based，仅参考） |
|---|---|---|---|
| gripper | wrist_roll_follower_so101_gripper_part0_v1 | 1474 | 30 |
| moving_jaw_so101_v1 | moving_jaw_so101_gripper_part0_v1 | 1012 | 42 |
| moving_jaw_so101_v1 | moving_jaw_so101_gripper_part1_v1 | 6852 | 43 |

处置（ARCH-LOD-001 v1.1）：vendor 源不动（A8 哈希锚点）；LOD1 M1 不做（三资产+4 台 SO-101 多机 201 万面实测全满帧，瓶颈在 draw call 非面数），低端 GPU 触发时再启动派生（≤5 万面归 three.js）。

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

---

> 收录说明 / 实测补记 / 联测记录 / 教训等人工内容见 [so101_notes.md](so101_notes.md)（独立文件，体检复跑不覆盖）。