# xarm7 资产补记（人工维护，体检脚本不写本文件）

> 主报告（机器生成）：[xarm7_check.md](xarm7_check.md)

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
