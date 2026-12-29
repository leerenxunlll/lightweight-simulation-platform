# gravcomp「无效」根因定案（ARCH-GRAV-001 v1.0）

- 调查：研发与架构部 · 高见远（总架构师），2026-12-29
- 触发：艾皮安 P1 报告「gravcomp=1 对 xArm7/rebot 纯 P 位控静差无差异，机理未解如实报」
- 结论：**不是 MuJoCo gravcomp 失效，是运行时改 `m.body_gravcomp` 数组静默无效**。
  gravcomp 经 XML/MjSpec 正确声明后**完全消除重载静差**（xArm7 10.1mm → 0.00mm）。
- 环境：mujoco 4.2.0 / Python 3.13 / xarm7_platform.xml（Menagerie 动力学未改）

## 1. 对照实验（全部真实运行，可复现）

| 路径 | body_gravcomp 读回 | qfrc_gravcomp[1] | HOME 2s tcp 沉降 |
|---|---|---|---|
| ① 默认（gravcomp=0） | 0 | 0 | **10.1mm**（0.3478→0.3377） |
| ② **编译后改数组** `m.body_gravcomp[:]=1` | 1（读回正常！） | **0（力未生效）** | **10.1mm（无差异）** |
| ③ XML 内声明 `<body gravcomp="1">` | 1 | **-13.513 N·m** | **0.00mm** |
| ④ **MjSpec** `body.gravcomp=1` → `spec.compile()` | 1 | -13.513 | **0.00mm** |

力平衡佐证：路径①②稳态 `qfrc_actuator[1]=-13.60 ≈ qfrc_bias[1]=-13.62`（纯 P 位控
kp×err 扛重力矩，静差=重力矩/kp）；路径③④ `qfrc_actuator≈0`（重力被 gravcomp 全额抵消，
执行器零负担）——艾皮安的「纯 P 位控静差」力平衡诊断正确，只是 gravcomp 开关方法踩坑。

## 2. 机理

MuJoCo 编译期按 gravcomp 非零与否构建被动力计算路径（编译产物含预计算结构）；
**编译后直改 model 数组只改数值不重建该路径**，读回值正常但力恒 0——典型「静默无效」，
与 B9（mj_name2id 静默 -1）同族。运行时开关 gravcomp 的**唯一正确路径是
MjSpec 修改 + recompile**（④已验证），或生成 MJCF 时 XML 声明（③）。

## 3. 对 B7 契约的修订（推翻原对策②的实现方式，目标不变）

1. ~~「M1 封装默认开 gravcomp（body gravcomp=1）」~~ 修正为：
   **MuJoCoCore 生成 MJCF 时在 XML/MjSpec 声明 gravcomp=1**（臂链 body），
   禁止运行时改数组路径；L2 若提供 `set_gravcomp(on)` 开关，内部走 spec+recompile+
   状态迁移（B14 同一机制，顺路复用）。
2. **B7 复测判据升级**：xArm7 重载工况（HOME 2s，纯 P 位控）gravcomp 正确开启后
   沉降 **0.00mm**（本轮实测）——<2mm 目标在正确实现下有充分余量；
   T2 工况（showcase 臂 kp=300~1200）判据不变。
3. **新增回归用例（负向，按统一测试原则）**：断言「编译后改数组路径必须被 L2 拒绝或
   自动转 recompile」——静默无效路径不允许存在。
4. **A12 体检口径修正**：gravcomp 对照实验必须走 XML/MjSpec 声明路径；
   艾皮安 P1 报告中「gravcomp 无差异」结论以本调查为准更正（其原始数据真实，
   解释错误，如实更正不追责——「未解如实报」正是让根因被挖出来的正确做法）。

## 4. 工程含义（M1 规格输入）

- **「MuJoCo model 数组哪些可运行时改、哪些必须 recompile」需要一张权威表**——
  这是 L2 封装的核心知识，外部用户不可能自己知道。列入 M1 契约清单 G 系列
  （G7 候选：model 可变性分级表，L2 文档+封装强制）。
- 桌面重载臂（xArm7 13.7kg/rebot 5.9kg）demo：**gravcomp 正确开启即可**，
  无需 IK 闭环兜底（艾皮安原建议「须 IK 闭环或前馈」可简化）；
  SO-101 轻载数值 IK 天然吸收的结论不变。
- 本轮调查方法（读回值 vs 实际力分离验证 + 三路径对照）作为团队排查范式记录：
  **「参数读回正常≠生效」，验生效必须看物理量（力/位移）**。