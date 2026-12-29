# 噜噜轻量化机器人竞赛仿真平台（Lightweight Simulation Platform）

> 面向电赛 / 机械臂赛 / 智能小车赛师生的**专业轻量化仿真平台**：
> **代码 API + 3D 可视化 + 机械臂/小车/无人机三类机器人 + 车臂组合**。
> 出品：噜噜创新创业有限公司 · 研发与架构部执笔（首席架构师 高见远）。
>
> **⚠️ 当前状态：M0 spike 验证完成，M1 待启动。** 已有可运行验证代码（`spike/`），
> 尚无生产代码。技术路线与范围为建议方案，**待老板拍板 Q1–Q6**（见 [架构论证 v2 §5](docs/architecture-v2-lightweight.md)），
> 未拍板前本文一切技术描述不构成对外承诺。
>
> **定位纠偏（李老板 2026-12-29）**：产品主体是专业仿真平台，不是儿童低代码平台；
> **Blockly 积木编辑器已拍板彻底移除（Out of Scope）**，用户编程接口为 Python 代码 API。
> PRD v2.1（专业仿真平台定位）/ v2.2（删 Blockly）由产品部许清楚修订中，本 README 先行同步定位口径。

---

## 1. 项目定位

- **目标用户**：备战全国大学生电子设计竞赛（控制类）、机械臂类赛事、全国大学生智能汽车竞赛、工创赛「智能+」赛道等的师生（以 Python 代码开发为主）。
- **典型场景**：循迹小车、货运搬运小车、机械臂（或车+臂组合）抓取搬运、避障无人机——全部为室内场景。三类机器人 3D 可视化 demo 已实测通过（见 `spike/showcase/`）。
- **运行环境硬约束**：**纯 Windows、无独立显卡**（核显即可）。不需要 Linux，不需要虚拟机 / WSL2（v1 商用方案中的 ROS 2 / WSL2 路线已随定位转向整体移出）。
- **产品关键词**：专业轻量化、**代码 API（Python）+ 3D 可视化**、预置常见机械臂开箱即用（SO-101/SO-100、UR5e/xArm7 等真实模型资产）、URDF 导入、夹爪 / 相机换装、场景搭建 API（FR-23：建场地/放机器人/挂传感器，纯 API 与 GUI 等价）、可扩展（雷达传感器与更强物理引擎已预留接口）。

## 2. 核心方案摘要（评审稿）

依据《[轻量化竞赛平台架构论证 v2](docs/architecture-v2-lightweight.md)》，推荐方案要点：

### 2.1 双内核物理引擎（Q1 待拍板）

| 内核 | 定位 | 能力 |
|---|---|---|
| **SimpleCore（自研）** | 学生默认内核，概念最简单 | 运动学树、差速 / 阿克曼 / 简化四旋翼、重力、摩擦、平面碰撞、射线求交。**明确不做接触动力学** |
| **MuJoCoCore（内嵌 MuJoCo）** | 抓取等接触任务专用 | 完整接触动力学（抓取 / 码垛 / 摩擦锥）。MuJoCo 为 Apache-2.0 开源，pip 即装、纯 CPU、无许可费 |

两个内核经 **L1 引擎适配层（EngineBackend 抽象 + capabilities 能力声明 + 任务路由）** 统一接入：
任务模板声明所需能力，平台自动选内核；SimpleCore 缺能力时明确提示切换，**不静默给假结果**。
上层用户工程与资产使用平台自有场景格式，不直接写引擎格式——这是未来「换更强引擎」时上层零改动的根本保证。

### 2.2 六层架构

```
L6  GUI          Python + WebView2 壳：中央 3D 视口 + 运行控制 + 数据曲线 + Python 代码编辑器
                （核显可跑；3D 视口技术路线预研中）
L5  代码 API 层  用户 Python API（场景搭建 FR-23 / 机器人控制 / 传感器读取）——原「低代码层」，
                Blockly 已拍板移除（Out of Scope），spike/blockly 代码归档于 dev/qian-duanfang 分支不合入 main
L4  任务模板层   循迹竞速 / 抓取搬运 / 避障飞行等模板 + 赛道/场地生成器 + 评分器
L3  资产层       预置真实机械臂库（SO-101/SO-100、Menagerie UR5e/xArm7、myCobot 等，许可逐一核实）
                + URDF/MJCF 导入体检管线 + 挂载点系统（夹爪/相机换装、车+臂组合装配）
                + 传感器插件（2D 雷达接口已预留）
L2  平台内核     引擎无关的统一场景模型 / 任务调度 / 快照回放 / 传感器抽象
L1  引擎适配层   SimpleCore Backend + MuJoCoCore Backend（capabilities 声明 + 路由）
```

### 2.3 可扩展性预留（老板明确要求）

- **雷达**：传感器抽象层预留 `RangeScan` 接口（2D LiDAR = 批量射线求交），两内核均已具备射线能力，接入即为插件。
- **换更强引擎**：新增一个 `EngineBackend` 实现 + 能力声明即可，上层（代码 API / 任务 / 资产 / GUI）零改动。

## 3. 诚实边界（三条，写在最前面）

1. **SimpleCore 不做接触动力学**：抓取、码垛、精细摩擦接触必须走 MuJoCoCore；SimpleCore 下此类任务禁用或显式降级警告，绝不静默输出不可信结果。
2. **不仿真 MCU / 电路**：平台仿真的是机械与控制算法层，不做单片机固件、电路、电磁场的板级仿真；学生代码为 Python，不是可直接烧录的嵌入式 C。
3. **不承诺双引擎结果一致**：SimpleCore 与 MuJoCoCore 物理近似不同，同一机器人两内核下行为有差异；可复现性口径为「同机同版本同内核」，任务评分只在同一内核内比较。

## 4. 目录结构

```
lightweight-simulation-platform/
├── README.md            # 本文件：仓库总说明（首席架构师维护）
├── .gitignore
├── docs/                # 方案文档
│   ├── PRD-simulation-platform.md          # PRD（产品部；v2.1/v2.2 专业仿真平台定位修订中）
│   ├── architecture-v2-lightweight.md      # 轻量化架构论证 v2（研发部，主依据）
│   ├── architecture-opinion.md             # v1 商用引擎选型论证（技术事实仍有效）
│   ├── windows-nogpu-addendum.md           # Windows 无独显环境核实（事实复用）
│   ├── test-strategy.md                    # 测试策略 v0.1（待测试部细化竞赛版）
│   └── archive/
│       └── PRD-v1.0-commercial.md          # 已归档的商用版 PRD（备查）
├── spike/               # M0 验证代码（已实测通过）
│   ├── env_check.py / reports/             #   环境验证与实测报告（帧率/确定性/许可）
│   ├── simplecore/                         #   SimpleCore 差速循迹 demo
│   ├── mujoco_grasp/                       #   MuJoCo 平行夹爪抓取 demo（10/10 成功）
│   └── showcase/                           #   三类机器人 3D demo：机械臂/车臂组合/四旋翼
│                                           #   （MP4+viewer 双模式，AC-C6 纯 API 活证据）
├── src/                 # 【规划】平台源码（待 Q1–Q6 拍板后启动 M1）
│   ├── core/            #   L2 平台内核：场景模型/调度/快照
│   ├── engines/         #   L1 SimpleCore 与 MuJoCoCore Backend
│   ├── assets/          #   L3 资产管线/挂载点/传感器插件
│   ├── tasks/           #   L4 任务模板与评分器
│   ├── api/             #   L5 用户 Python API（场景搭建 FR-23/控制/传感器）
│   └── gui/             #   L6 桌面壳与 3D 视口
├── assets/              # 【规划】预置机器人模型源文件（含各模型独立 LICENSE）
├── tests/               # 【规划】测试（策略见 docs/test-strategy.md）
└── output/              # 工作区原始产出目录（与 docs/ 内容同源，保留引用路径）
```

> `src/`、`assets/`、`tests/` 为目录规划，尚未创建。Q6 四件套 spike 中环境验证、
> SimpleCore 循迹、MuJoCo 抓取三件已完成并实测通过（Blockly 件已随拍板移除作废）；
> 另按老板纠偏追加完成三类机器人 3D showcase（`spike/showcase/`）。

## 5. 开发规范

1. **所有代码必须上传本仓库**（李老板 2026-12-29 指令）。远端：`git@github.com:leerenxunlll/lightweight-simulation-platform.git`。
2. **分支约定（建议）**：`main` 为受保护主干，保持随时可演示；功能开发走 `feat/<模块>-<简述>`，修复走 `fix/<简述>`，文档走 `docs/<简述>`；合入 main 前自测通过。
3. **提交信息约定（建议，Conventional Commits）**：`feat:` 新功能 / `fix:` 修复 / `docs:` 文档 / `test:` 测试 / `refactor:` 重构 / `chore:` 杂务；中文描述，一次提交只做一件事。
4. **入库纪律**：预置资产**源文件**（URDF/MJCF/网格/独立 LICENSE）入库；运行生成物（录制/快照/生成模型/渲染输出）、`.workbuddy/` 内部数据、凭据一律不入库（见 `.gitignore`）。大二进制如需入库另行评估 Git LFS。
5. **诚实纪律**：未实测不得声称「已完成 / 可上线」；外部技术事实附可查来源；性能结论必须有基准数据支撑。
6. **第三方资产许可**：引入任何机器人模型必须随附其原始 LICENSE 并在资产清单登记（Menagerie 各模型许可独立，已核实的清单见架构 v2 §2.2）。

## 6. 文档索引

| 文档 | 说明 | 状态 |
|---|---|---|
| [PRD（v2.0 落盘副本）](docs/PRD-simulation-platform.md) | 产品需求与具体方案（许清楚）；**v2.1 专业仿真平台定位 / v2.2 删 Blockly 修订中，落盘后替换本副本** | 评审中 |
| [轻量化架构论证 v2](docs/architecture-v2-lightweight.md) | **当前主依据**：双内核/六层/工作量/拍板项 Q1–Q6（高见远）；其中低代码层表述已被拍板作废（Blockly 移除） | 评审中 |
| [showcase README](spike/showcase/README.md) | 三类机器人 3D demo：运行命令/实测数据/11 条调参记录（资产体检清单输入） | 实测通过 |
| [v1 引擎选型论证](docs/architecture-opinion.md) | 7 引擎对比、MuJoCo 技术事实与许可核实（高见远） | 技术事实有效，需求前提已被 v2 重置 |
| [Windows 无独显核实](docs/windows-nogpu-addendum.md) | Windows/渲染后端/AVX 等源码级证据（高见远） | 事实复用；WSL2 方案冷藏 |
| [测试策略 v0.1](docs/test-strategy.md) | 六层测试骨架与纪律（严过关） | 待细化竞赛版 |
| [PRD v1.0 商用版（归档）](docs/archive/PRD-v1.0-commercial.md) | 定位转向前的已批准方案 | 已归档备查 |

## 7. 快速了解路线（给新加入的同学）

1. 先读本 README §1–§3（定位、方案、边界）；
2. 再读 [架构论证 v2](docs/architecture-v2-lightweight.md) §1（老板两问的直接回答）与 §2（分层设计）；
3. 需要细节事实（MuJoCo 版本/许可/Windows 支持）时查 v1 论证与环境修订件的来源清单；
4. 开发启动时间、任务范围以老板对 Q1–Q6 的拍板结论为准。

---

*维护人：研发与架构部 · 高见远（首席架构师）。方案变更须同步更新本 README 与 docs/ 索引。*
