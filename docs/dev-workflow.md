# 研发工作流规范（M0 生效）

- 撰写人：高见远（研发与架构部）
- 日期：2026-12-29
- 任务：#9 M0 研发统筹
- 适用范围：lightweight-simulation-platform 仓库全体成员
- 依据：架构 v2（docs/architecture-v2-lightweight.md，双内核路线 Q1 已批准）、M0 spike 四件套（Q6 已批准）

---

## 1. 分支规范

| 规则 | 内容 |
|---|---|
| 独立分支 | 每人一条长期开发分支 `dev/<name>`，所有个人代码只提交到自己的分支 |
| main 保护 | main **只由架构师（高见远）审查后合并**，任何人不得直接向 main 提交/推送 |
| 合并时机 | M0 各 spike 验收通过后，由架构师逐个审查分支 diff → 合并 main → 打里程碑标记（如 `m0-spike`） |
| 同步节奏 | 每日开工先 `git fetch` + 在自己分支上 `git merge origin/main`（main 有新合并时）；禁止 rebase 已推送的公共历史 |
| 冲突处理 | 跨分支文件冲突由架构师协调；spike 阶段各人目录隔离（见 §4），原则上无冲突 |

### 分支清单（M0）

| 分支 | 负责人 | 内容 |
|---|---|---|
| `dev/gao-jianyuan` | 高见远 | spike/env_check.py、spike/simplecore/、spike/mujoco_grasp/、spike/reports/、docs/dev-workflow.md |
| `dev/qian-duanfang` | 钱端方 | Blockly 嵌入 demo（spike/blockly_demo/） |
| `dev/yan-guoguan` | 严过关 | 验收判据 + 独立验证脚本（test/ 或 spike/acceptance/） |
| `dev/ai-pian` | 艾皮安 | M1 启用（API/集成方向，M0 不动） |
| `dev/su-suanzi` | 苏算子 | M1 启用（算法方向，M0 不动） |

## 2. 提交规范（Conventional Commits）

格式：`<type>(<scope>): <subject>`，中文 subject 可。

- type：`feat` 新功能 / `fix` 修正 / `docs` 文档 / `test` 测试 / `chore` 杂务 / `perf` 性能 / `refactor` 重构
- scope：模块名，如 `simplecore`、`mujoco-grasp`、`env-check`、`blockly`、`workflow`
- 例：`feat(simplecore): 差速小车运动学 + P 控制循迹 demo`、`docs(workflow): M0 研发任务分配表`
- **每个 spike 完成即 commit + push 到本人分支**，不攒大包；报告（实测数据）与代码同一提交或紧随其后提交。
- 禁止提交：虚拟环境目录、`__pycache__`、大体积二进制资产（>10MB 须先报备）、任何密钥。

## 3. 测试问题 → 研发修正流程

```
严过关（独立验证发现问题）
   │  产出问题单：现象 / 复现步骤 / 期望 vs 实际 / 环境与版本 / 严重级
   ▼
主理人（team-lead 中转，唯一跨部门通道）
   │  派给研发负责人（高见远）
   ▼
高见远分配修正（自己或指定研发成员）
   │  修正在对应 dev/<name> 分支，commit 引用问题单编号（fix(scope): ... [#问题号]）
   ▼
主理人通知严过关复验（同一判据、同一环境）
   │  复验通过 → 问题关闭；不通过 → 回到修正环节
   ▼
架构师审查后合并 main
```

- 问题严重级：**S1 阻塞**（spike 跑不通/结果造假风险）立即上报主理人，当日响应；**S2 功能缺陷** 24h 内分配；**S3 改进建议** 进 backlog。
- 纪律：**修正必须附真实复验证据**（运行输出/数据），禁止「应该好了」式关闭。
- 研发成员遇到停滞/无法决策的问题，**立即 SendMessage 报主理人**，不许闷头卡住。

## 4. 代码审查节奏

| 节奏 | 内容 |
|---|---|
| 每 spike 完成 | 负责人 push 后通知主理人 → 架构师审查该 spike diff（正确性/边界声明/数据真实性三查） |
| 每日 | 架构师扫各分支当日提交，发现方向性问题当天经主理人反馈 |
| M0 收口 | 四件套全部验收通过后，架构师逐分支审查 → 合并 main → 出 M0 技术总结，供 M1 排期 |

审查三查（M0 特化）：
1. **正确性**：代码可运行，运行命令写进 README，结论与代码一致；
2. **边界声明**：SimpleCore 无接触动力学等能力边界必须显式写出，不许静默给假结果；
3. **数据真实性**：报告中的每个数字必须能由仓库内脚本复现（同机同种子），禁止手填/估算冒充实测。

## 5. M0 研发任务分配表

| 任务 | 负责人 | 交付物 | 验收方 | 状态 |
|---|---|---|---|---|
| #9 研发统筹（本文档） | 高见远 | docs/dev-workflow.md | 主理人 | 进行中 |
| #10-① 环境验证 | 高见远 | spike/env_check.py + spike/reports/env-report.md | 严过关 | 进行中 |
| #10-② SimpleCore 循迹 demo | 高见远 | spike/simplecore/（内核+demo+README）+ 轨迹数据 | 严过关 | 进行中 |
| #10-③ MuJoCo 抓方块 demo | 高见远 | spike/mujoco_grasp/ + spike/reports/grasp-report.md（10 次成功率） | 严过关 | 进行中 |
| #11 Blockly 嵌入 demo | 钱端方 | 积木控制小车 demo（可对接 SimpleCore 循迹 API） | 严过关 | 进行中 |
| #12 验收判据 + 独立验证 | 严过关 | 判据文档 + 独立验证脚本/记录 + 问题单 | 主理人 | 进行中 |
| 艾皮安 / 苏算子 | — | M1 启用（API 集成 / 算法优化），M0 期间待命 | — | 未启动 |

接口协调：钱端方 Blockly demo 若需驱动小车，优先对接高见远 `spike/simplecore/` 的 Python API（接口以 simplecore README 为准）；对接需求经主理人中转。

## 6. 环境与版本纪律（M0）

- Python：以环境验证实测版本为准（env-report.md 回填后锁定小版本）。
- mujoco：锁 4.2.x（pip 安装，镜像可用清华源）；版本写入 env-report.md。
- 确定性口径：同机同种子可复现；跨机/跨引擎不承诺一致（架构 v2 §2.6）。
- 所有实测报告注明：机器/CPU/OS/Python/依赖版本/日期。
## 7. 网络应急预案：push 走 ssh.github.com:443（CTO 令，2026-12-30）

症状识别：`git push` 反复报 `send-pack: unexpected disconnect while reading sideband packet`
或 `Connection timed out port 22`，但 `git ls-remote` 偶尔能通——是 **22 端口被网络侧掐断**，
不是权限/仓库问题（苏算子两次实测验证，方案如下）。

一条命令诊断：
```bash
bash -c 'echo > /dev/tcp/github.com/22' && echo OK || echo BLOCKED
```

22 不通、443 通时，用一次性应急推送（不污染他人环境，**仅在确认 22 不通时用**）：
```bash
GIT_SSH_COMMAND="ssh -o ConnectTimeout=25 -o HostName=ssh.github.com \
  -o HostKeyAlias=github.com -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -p 443" \
  git push origin <分支名>
```
- `HostKeyAlias=github.com`：known_hosts 仍按原主机名校验，避免 StrictHostKeyChecking 拦截；
- GitHub 官方支持 `ssh.github.com:443`；
- 长期被掐的机器才考虑写 `~/.ssh/config`（`Host github.com → HostName ssh.github.com / Port 443`），
  日常开发机不改全局配置。

纪律不变：commit 后 5 分钟内 push（V1-RELEASE-PLAN §4）；push 失败先跑上面的诊断，别干等。

### 7.1 客户 clone 补证的网络事实：验证以 SSH 为准（CTO 令，beta.1 补证，2026-12-31）

V1 交付要求覆盖「客户 `git clone` 环」（非仅本地检出）。本机（XUNLEE 开发机）实测网络事实：

- **HTTPS 直连 GitHub 不稳定**：`git ls-remote https://github.com/...` 报
  `schannel: failed to receive handshake, SSL/TLS connection failed`（约 1′38″ 超时），
  与 2026-12-30 tag 夜同型复现——是本机到 github.com:443(HTTPS) 的 TLS 链路问题，非仓库/权限问题。
- **SSH 通道可达**：`origin` 已配为 `git@github.com:...`，push / ls-remote / clone 全通
  （`git ls-remote --heads origin` 25s 内返回 main tip）。

**纪律**：

1. **补证客户 clone 路径以 SSH 为准**：`git clone git@github.com:leerenxunlll/lightweight-simulation-platform.git <全新目录>`，
   再从全新目录跑官方 `build_wheel.py` → 全新干净 venv 安装 → **中立目录**（clone 树外，防源码树遮蔽）跑 `smoke_install.py`。
   2026-12-31 beta.1 补证即走此路，全链绿（详见 `lulusim-v0.1.0-beta1` tag message）。
2. **HTTPS 不通 ≠ 产品缺陷**：不得据此改 `origin` 或写全局 `~/.ssh/config` 污染他人环境。
   验证前先 `git ls-remote --heads origin`（SSH）确认通道，别干等 HTTPS。
3. **443 预案保留为应急**：§7 的 `ssh.github.com:443` 仅在「SSH 22 也被墙」时用；本机 22 通，本轮未触发。

## 8. 测试证据纪律（CTO 令，源自 QA-M1-LIB-001 v1.7 终裁实证，2026-12-30）

以下四条由严过关 C 组终裁实测确立，**全员（研发自测 / 测试出证 / 外部视角）一体适用**：

1. **带载类证据必须带「总质量差分断言」**（负载假挂坑）：向**已有显式 mass/inertial 的 body**
   用 MjSpec `add_geom(mass=…)` 挂负载，MuJoCo 质量聚合会**忽略 geom mass**——负载不入动力学，
   「带载通过」为假（实证：SO-101 gripper inertial mass=0.087，挂 60g 总质量差 =0.0000）。
   正确挂法：**无显式 mass 的子 body + density 折算**或资产侧无 mass body；出证前必须断言
   `model.body_mass.sum()` 差 == 预期负载质量（实证差 =0.060000kg）。
2. **「0 告警 / 0 穿透」类断言一律配防永真自检**：收紧阈值或直写穿透必须能报出，证明通道活；
   否则该 0 不可信（C-07 与 C 组终裁均按此执行）。
3. **`read_state().events` 是排空式（取即清）**：「全流程 0 告警」类对照必须**循环收集** events
   而非只在结尾读一次（结尾单次读只能看到最后一帧之后的事件，恒 0 是假绿）。口径正文由
   艾皮安写死进 l5-api-draft。
4. **验证 recompile 类 API（`set_gravcomp` 等 spec+recompile 路径）生效性，读物理量前必须重取
   句柄**：recompile 会**替换 model/data 对象**，闭包旧 `arm._view._m/_d` 读到的是编译前缓存值
   （实证假象：OFF=0.7147 旧值残留，非平台缺陷）。

关联裁决：**C-05（B11 独立证据）并入 C-07 注销**（CTO 2026-12-30）——注入→`solver_warning`
面已由 C-07 29 项等价覆盖（含阈值翻转/双后端/双值 payload/防永真自检），C-05 独立重采无新增
判别力；台账保留条目并注「由 C-07 承接」，M1b 放行评审引用 C-07 证据目录即可。
