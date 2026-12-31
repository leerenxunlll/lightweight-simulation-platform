# V2 评估：硬件误差可开关注入 × 开源模型库内置

- 编制：研发与架构部 · 艾皮安（后端） · 2026-12-31
- 应主理人 2026-12-31 通气令（老板 V2 两方向），供小王决策与高见远架构评审
- 证据纪律：本文**全部结论有实测或可查来源**，标注 [实测]/[来源]/[推断]；
  探针脚本 `.tmp/v2_probe_actuator.py`（临时件，正式落地时转单测）

---

## A. 硬件误差仿真可开关（电机一阶滞后 / 死区 / 斜率限幅）

### A.1 引擎事实核对（mujoco 4.2.0，本机开发环境）

| 需求 | MuJoCo 原生支持？ | 载体 | 实测证据 |
|---|---|---|---|
| 一阶滞后 | ✅ `dyntype="filter"` / `"filterexact"`，`dynprm[0]=τ`（秒） | actuator 编译期属性 | [实测] τ=0.05s（25 步@dt2ms）：act@5/25/50 步 = 0.185 / 0.64 / 0.87，教科书一阶收敛曲线 |
| 传输延迟 | ✅ `delay`（秒）+ **`nsample>0` 历史缓冲必填** | actuator 编译期属性 | [实测] 不设 nsample 直接报 `setting delay > 0 without a history buffer`；设 nsample=64 编译 OK，delay=0.01 生效（前 5 步 act=0.0 死区段可见） |
| 斜率限幅 | ⚠️ 部分：`dyntype` 枚举（NONE/INTEGRATOR/FILTER/FILTEREXACT/MUSCLE/DCMOTOR [实测]）无 rate 型；**dcmotor 的 controller 层有 `slewmax`**（setpoint 斜率限幅） | 仅当执行器重写为**电压域 dcmotor 模型**（R/K/电压域增益，dynprm=[R,K,τ_e]） | [来源] mujoco.readthedocs.io 3.7.0 dcmotor.pdf §2.5.3；[实测] `dyntype="dcmotor" actearly="true"` 编译通过（na=2）。**现有 position/motor 资产全部要改写成电压域参数才能吃到 slewmax——对 V2 是建模灾难** [推断] |
| 死区 | ❌ 无原生 deadband 模型；`gaintype="user"` 回调在 Python bindings 不可用（mjcb_act_* 仅 C 路径） | 只能控制侧注入 | [实测] 枚举核对 + bindings 探测；[来源] MuJoCo XML Reference（actuator 属性表无 deadband 项） |

**结论**：三件套里两项半是引擎原生编译期能力（走我们现成的 **MjSpec 管线**），死区+斜率限幅走 **L5/L2 控制侧包装**——恰好这已有成功先例：quad 的 `QuadController`（acc clip / tilt clip / thrust clip）就是控制侧限幅包装，且与 **API-033 裁决口径天然对齐**（写回生效值，`state.ctrl`/`get_ctrl()` 读回即证据，双端一致）。

### A.2 挂点方案（L1/L2 资产面）

```
用户面（默认关闭 = 基线比特级一致）
  Scene/place_robot("so101", "arm", dynamics=None)
  └─ Entity.params["actuator_dynamics"] = {"m0": {"filter": 0.05, "delay": 0.01,
                                     "deadband": 0.02, "slew": 1.0}, "*": {...}}
        │
  L2 后端（两处注入，各走各的通道）：
  ├─ 编译期（filter/delay）：backend._build_spec 遍历 actuator 时
  │    a.dyntype=mjDYN_FILTER; a.dynprm[0]=τ; a.delay=d; a.nsample=ceil(d/dt)+8
  │    [实测] spec 路径 E2 探针全链路 OK——这就是 quad t1..t4 的同一构造缝
  └─ 运行期（deadband/slew）：set_ctrl 写入侧包装（L5 Robot 门面拦截）
       ctrl' = deadband(ctrl) → slew_limit(ctrl' - last_ctrl) → 引擎
       生效值写回 state（读回口径同 API-033，不产生 event、不加协议命令）
  L1 传感器噪声（正交维度）：走已预留的 noise_hook（b9，None=比特级一致），
      与本方案分层不重叠——执行器侧 vs 传感侧两条注入链，合并进
      docs/hardware-nonideal-spec.md 同一 profile 框架
```

**开关语义与可复现锚点**（照 noise_hook 既有纪律）：
- `dynamics=None`（默认）→ spec 不设 dyntype/delay → 模型数组全默认 → **与 V1 基线比特级一致**（回归锚点：现有 159 条全量测试原样绿）；
- 开启后为**训练/探索模式**，见 A.3 硬代价。

### A.3 必须现在拍板的硬代价：状态协议没有 `act` 字段

[实测+核对] `docs/state-snapshot-protocol.md` state 只有 `qpos/qvel/ctrl`（L116），无 activation。`dyntype≠NONE` 引入 `data.act`（na>0）后：
1. `capture_state/restore`（live reset、save/load 往返）不带 act → reset 后滤波器从 0 重新爬升（对一阶滞后≈可接受，但要**写明**）；
2. `.simrec` 回放不含 act → 「开硬件误差跑出的成绩」**回放不比特级复现**——直接触碰评分可复现口径（NFR-09 同族问题）。

**处置选项**（待 CTO/老板拍）：
- **甲（推荐）**：协议 v1.1 加可选 `act` 字段（na=0 时省略=老场景零变化，协议加字段不升 version 的先例是 xfrc_layout——同法）；改动面：capture/restore/simrec 三处 + 单测，1~2 人日；
- 乙：声明「硬件误差档=训练模式，不入评分回放口径」——零协议成本，但埋「同场景两档结果」的解释债 [推断]。

### A.4 工作量与分期

| 期 | 内容 | 估 |
|---|---|---|
| V2-a | L1 编译期注入（filter+delay，spec 路径）+ profile dataclass + 开关回归锚点（None=比特级一致单测）+ 响应曲线判据单测（复用 A.1 数字） | ~0.5 人周 |
| V2-b | L2 运行期包装（deadband+slew，Robot.set_ctrl 写侧）+ 生效值读回 + live 协议零改动验证 | ~1 人周 |
| V2-c | 协议 `act` 字段（若拍甲）+ 文档三处（l5/hardware-nonideal-spec/RELEASE-NOTES 限制） | ~1~2 人日 |

**风险提示**：`mjDYN_DCMOTOR` 存在（[实测] enum=5）但把 SO-101 类 position 资产改电压域建模不是注入开关能覆盖的——V2 别碰 dcmotor，等真有厂商参数包（ Dynamixel 表）再评估 [推断]。

---

## B. 开源机器人模型库内置（Menagerie 等现成 MJCF）

### B.1 事实核对

- **体量**：[来源] GitHub API（2026-12-31 实查）`google-deepmind/mujoco_menagerie` size=565,511 KB ≈ **552MB**（含全部 mesh + MJX 变体）。现 wheel 20.1MB、PyPI 单包上限 100MB——**全量随 wheel 分发否决**（超限 5.5 倍，且老板环境 Win11 无独显+校园网，安装体积就是产品体验）。
- **许可**：[来源] 仓库 README「License and Disclaimer」原文——顶层 Apache-2.0，但**每个模型子目录另有 LICENSE，条款互不相同**（实测清单抽样：unitree go2/a1 BSD-3-Clause、spot BSD-3-Clause、fr3/g1/Barkour Apache-2.0、LEAP Hand MIT、Stretch2 Clear BSD）。→ **逐模型登记许可是硬义务**，我们的 manifest 许可表机制（`lulusim/assets/__init__.py::_VENDOR_DIR`，scene 消息 `assets[].license` 出口）形态现成。
- **结构兼容**：Menagerie 目录模式 = `<name>.xml + scene.xml + assets/*.obj + LICENSE + README`；我们已 vendor 的 so101/ur5e/xarm7 **本来就出自 Menagerie**（robotstudio_so101/universal_robots_ur5e/ufactory_xarm7 同名目录）——place_robot 命名空间前缀、mesh 相对路径、attach 管线**已被这三个资产完整验证**，不是新假设。[实测：本仓 vendor 链路]

### B.2 分发方案（推荐「旗舰随包 + 全库首用拉取」双轨）

**轨道 1：旗舰 preset 随 wheel（开箱零网络）**
- 选 3~5 款教学旗舰（建议：unitree_go2 四足、unitree_g1 人形、franka_fr3 或 ur10e 臂、boston_dynamics_spot——覆盖老板「三类机器人」叙事+吸睛款）；
- mesh 按 **asset-lod-policy.md 既有 LOD 策略**削到 LOD0（decimate + 去 MJX 变体），目标每款 ≤3MB、**总预算 +12~15MB**（wheel → ~33MB，仍在 100MB 内）[推断，需逐款实测压缩比]；
- 管线改动小：build_wheel 拷贝清单 + manifest 登记（assets_clean 白名单同步——昨夜 2fde07e 的「新增拷贝源忘登记=FAIL」单测正好拦住偷懒）。

**轨道 2：全库首用拉取（`menagerie:<name>` 语法糖）**
```
Scene.place_robot("menagerie:hello_robot_stretch", "arm")
 → 查包内 registry/manifest.json（asset_id → repo/path/commit/文件清单/sha256/size/license）
 → 本地缓存 ~/.lulusim/assets/<id>/（或 LULUSIM_ASSET_HOME，校园网可整目录预热拷贝）
 → miss: urllib 逐文件下载（raw.githubusercontent pinned commit，**零新依赖**——
   V1 wheel 无运行时第三方依赖纪律不破）→ sha256 校验 → 写 .partial 原子改名
 → 首次拉取回显一行许可摘要，同意态落缓存内 .consent 文件（Apache/BSD 署名
   义务：LICENSE 文件随下载落缓存，scene_message assets[].license 从 manifest 取）
 → 失败：显式报错带 URL/校验哪步挂 + 重试提示 + 镜像源 env（jsDelivr/ghproxy，
   国内教育网可达性预案）——接口即承诺，不把网络问题糊成 AttributeError
```
- pinned commit = 复现锚点（资产升级走新版本号，不追 master）；
- 离线预热 CLI：`python -m lulusim.assets.fetch --all / --preset quad`（机房批量场景）。

### B.3 工作量与风险

| 项 | 估 |
|---|---|
| registry manifest + fetcher + sha256 + 缓存 + 同意态 | ~1.5 人周 |
| 旗舰 5 款 LOD0 化 + wheel 接线 + 冒烟复测（smoke_install 体积/内容断言） | ~0.5 人周 |
| 许可文案与同意交互（产品面，许清楚） | 另行 |

风险与对策：① GitHub 可达性（教育网）→ 镜像 env + 旗舰随包兜底；② 未认证 API 限流 → 只走 raw 单文件，不碰 api；③ 552MB 里有 MJX 变体/PNG 截图 → manifest 只列仿真必需文件（每款实拉体积远小于目录均值，拉取清单=拷贝清单同一真源纪律复用）；④ 「很丑」的根因是 mesh 质量不是引擎——Menagerie 官方模型质量是社区标杆（4.7k star），但**视觉观感上限在无独显光栅化**，建议钱端方材质/光照面同步评估，别把丑全算资产头上 [推断]。

---

## C. 一页结论（给老板的话）

1. **硬件误差可开关：能做，且不靠自研物理**——一阶滞后/传输延迟走 MuJoCo 原生 actuator 动力学（本机 4.2.0 实测编译+响应曲线双通），死区/斜率限幅走控制侧包装（quad 控制器同款先例）；默认关闭=与现有基线**比特级一致**，开关语义零风险。唯一要拍板的板：**开启后 `.simrec` 回放不比特级复现**（协议缺 act 字段），建议协议 v1.1 加可选字段（1~2 人日）。总量 ~2 人周。
2. **模型库内置：全量随包否决（552MB vs 100MB 上限），双轨**——旗舰 5 款 LOD 减配随 wheel（+~15MB，课堂零网可用）+ 全库「首用拉取 + 缓存 + sha256 + 许可登记」（pinned commit 复现，镜像兜底教育网）。我们的 so101/ur5e/xarm7 本就出自 Menagerie，管线兼容性已被现网资产验证。总量 ~2 人周（+产品侧许可文案）。
3. 两题共同点：**都不动 live 协议、不加协议命令**，与 V1 契约纪律延续。

—— 艾皮安（接口即承诺，契约必兑现）
