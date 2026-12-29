# rebot_devarm 资产补记（人工维护，体检脚本不写本文件）

> 主报告（机器生成）：[rebot_devarm_check.md](rebot_devarm_check.md)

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
