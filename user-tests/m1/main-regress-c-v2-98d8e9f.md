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

## quad 落地进度核查（任务 #40 第 3 件前置）

- `git grep` on 98d8e9f：`lulusim/` 无 `add_quad`；`live.py:612` `PRESETS = ("so101", "track")`——**quad 未落**。
- 已按艾皮安预告 API 面预置 `t3p_quad_lulusim.py` 骨架（7bf9056），一到落地即填充实测。
- 待答疑问卷 Q1~Q4 已写入骨架注释（mixer 可查询性 / thrusts 单位语义 / qpos_layout 是否含 drone 段 / dt 差异）。
