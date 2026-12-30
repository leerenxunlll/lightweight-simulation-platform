# C 组 v2 在新 main（98d8e9f）回归速记

- 执行人：yan-api（外部参赛学生视角）｜日期：2026-12-30
- 被测提交：main `98d8e9f`（含 M4′/M5′/M6/M7/M8′/M8c 全部合入；0c35721→98d8e9f 期间 lulusim/ 无核心变更以外新增，live presets 出口 c7f25fb 已并入）
- 环境：Windows-11 / Python 3.13.12 / mujoco 4.2.0 / numpy 2.6.0
- 方式：`git worktree` 隔离检出 98d8e9f，`LULUSIM_ROOT` 指向该检出，重跑
  `python user-tests/m1/c_group_retest_v2.py ALL --evidence temp/evid-main-regress`
  （临时检出与证据目录用后即删，不入库；正式交付证据仍以 `evidence_lulusim/` 为准）

## 结果：四用例全 PASS（与 e780129 交付时逐项一致）

| 用例 | 关键落盘字段 | 本次实测 | 判定 |
|---|---|---|---|
| C-01 | solver_warning 数 / cube 位移 | 0 条 / 0.0 m（穿桌注入负控 −39.8mm 如实落盘） | PASS（判别力弱注记照旧） |
| C-02 | 静态 1s tcp 漂移（空载/60g 带载） | 开 gravcomp 0.00mm / 关 0.00mm，前置 ncon==0 | PASS（<2mm） |
| C-03 | model_array 显式拒绝 / qfrc 物理核查 | CapabilityError 抛出=True，非零 dof=5 | PASS |
| C-04 | reset(home) 臂↔桌穿透 / 非臂段回滚 | min dist 0.000mm / 4.03e-13 | PASS |

## 审计工具自测（严过关 qa_m1_c_retest.py --audit）

32 checks，30 过 2 未过。未过项仅 `C-05:manifest`、`C-07:manifest`（属 b5 交付后补，非本次范围）。
sha 一致性确认：首轮误取主工作区 HEAD（4d37f16），已在 98d8e9f 检出内重跑重刷，
`result_json.commit_sha = 98d8e9f33255a…` 与 `origin/main` 严格一致。
**教训记录**：复跑必须 `cd` 进被测检出内执行，否则 `commit_sha()` 回落取执行目录仓库 HEAD。

## 附：钱端方 0a1e01c 演示页交叉复跑（外部视角，同日）

隔离检出 `dev/qian-duanfang@0a1e01c` 实跑 `verify_live.mjs`（REAL_WS 指自建 8699）：
**34/34 PASS**，透传断言（server_presets=["so101","track"]⊇配置）与首帧时延单列复验成立。
对表读数：so101 open→scene 3ms / →state 15ms；track 7ms / 8ms（钱基线 5/21、2/6，同量级）。
环境适配备案（非产品缺陷）：默认 LULUSIM_DIR=REPO/../lulu-wt-ai 仅相邻 worktree 布局成立，
外部检出需显式 LULUSIM_DIR/LULUSIM_PYTHON/DEMO_GLB_DIR 三变量；已建议报错文案带探测路径回显。
**280a696 顺带验证**：8675 被占时 `python -m lulusim.live` 输出友好中文提示
「端口 8675 已被占用，请换 --port…」并干净退出——PortInUseError 修复实测生效。
quad 落地后同跑书重跑（presets 含 quad + 首帧时延单列）。
**10048 归因结案（钱端方时间线证实）**：8675 由其 8901 serve 子进程树持有，重启窗口内
先占后放，非 spawn 竞态；serve bind 前先探 /health 已跑则标 by=external。外部测试纪律
= 整段自配隔离端口段（LIVE_PRESETS/PORT/REAL_WS 全换），已写进 T3' 跑书（901857f 后继）。
**ab5d9a5 复验**：探测失败横幅与 failed.why 均回显「探测目录=… LULUSIM_DIR=… 覆盖」，
JSON 侧另含 lulusim_dir 结构化字段；文案断言判据取双子串（"探测目录=" ∧ "LULUSIM_DIR"）。

## quad 落地进度核查（任务 #40 第 3 件前置）


- `git grep` on 98d8e9f：`lulusim/` 无 `add_quad`；`live.py:612` `PRESETS = ("so101", "track")`——**quad 未落**。
- 艾皮安 12:14 更正口径：SimpleCore 预告作废，改道 MuJoCo 真动力学（§5-R1）；
  骨架已按新口径重写 v2（901857f）：add_quad 走 place_robot 资产 + set_ctrl t1..t4(N) + N1~N4 负向。
- dev/ai-pian 最新 a28e62f 亦无 quad（轮询两次）；Q1~Q4 书面答复已记录在骨架头，落地实测复核。
- live 断言段（--preset quad + /health presets）并入钱端方 0a1e01c 同跑书（其透传/时延框架 34/34 复验成立）。
- Q4 对照基线：so101 live 启动横幅实测 `physics_dt=0.005s`；艾皮安称 quad 资产 0.002s——落地后核 `sim.physics_dt` 与横幅一致性。
