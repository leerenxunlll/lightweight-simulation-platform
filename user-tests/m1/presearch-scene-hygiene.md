# 真题预研：场景接触卫生（check_self_collision / penetration_report 污染面）

- yan-api ｜ 2026-12-30 ｜ 被测：main `98d8e9f`（git worktree 隔离检出实测）
- 背景：艾皮安把「table↔cube −0.108mm 场景接触污染」列入其 P1 队列（`check_self_collision` 默认 `include_scene=True` 语义），我侧按外部用户口径预审实际影响面。

## 复现场景（最小）

`Scene` + ground + table(0.4) + place_robot(so101) + add_object(cube, on="table")，
`sim.step(500)` 静置后：

## 实测四点

| # | 探针 | 结果 |
|---|---|---|
| A | `arm.penetration_report()` | n_pen=**4**，全部是 `table_geom↔cube_geom`（−0.108mm×4 面板角），**臂体自身 0 穿透** |
| B | `arm.check_self_collision({shoulder_lift:1.2, elbow_flex:-1.0})` | n_pen=4、worst=−0.108mm——同上，纯场景对；即使臂伸到极端位形，只要臂↔臂/臂↔桌干净，报告仍"红" |
| C | 签名核查 | `penetration_report() -> dict`、`check_self_collision(qpos=None) -> dict`——**均无 include_scene 参数**，只有 `contact_pairs(include_scene=True)` 可过滤 |
| D | `contact_pairs(include_scene=False)` | 0 对 vs `True` 时 4 对——过滤能力存在但**不通到上面两个"报告"级 API** |

## 结论与影响面（API-031 候选，待高见远入册）

1. **语义反直觉**：`check_self_collision` 名为"自碰撞"，默认却报告与场景静止物（cube 贴桌静摩擦微沉）的穿透；外部用户判"我的机器人位形安全吗"会得假阳性。`penetration_report` 同理由 robot view 暴露却含全场景对。
2. **判读只能绕行**：用户必须自己按 `prefix`（"arm/"）过滤 `contact_pairs()` 再手工聚合成 report 等价物——等于封装只给原料不给成品，且 `penetration_report["worst_m"]` 会被场景对劫持（本例 −0.108mm 全记在"机器人"账上）。
3. **连带 L4 原语**：`tasks.primitives.safe_descend` 内部走 `view.sweep_penetration`→`penetration_report`（源码注释自述"61 点逐点 FK 读穿透"）。若扫描路径上任何采样点带场景穿透对（如本例静止 table↔cube 全程在场），`sw["n_penetrations"]!=0` 恒真 → 触发二分回退分支 → **safe_descend 可能永远报 blocked 或提前退让**。本次因命令被安全策略拦截未跑通端到端（frame 参数只收 'tcp'|'palm'，我已确认），落地后需补一条端到端负向用例。
4. 与艾皮安 P1 条（场景接触污染）同源，建议修复口径：`penetration_report`/`check_self_collision` 透传 `include_scene`（默认值语义由 CTO 裁），且 `safe_descend` 的 sweep 明确只查"机器人相关对"。

## 复测清单（按高见远 API-031 定案口径改版，艾皮安 push 后即跑）

- [ ] `penetration_report`/`check_self_collision` 返回体 pairs 逐条带 `scope`
      （robot_robot/robot_scene/scene_scene 三档归因隔离断言）+ 顶层
      `worst_robot_m`（机器人相关对最差值）——默认 include_scene=True 保兼容
- [ ] 污染场景下 `include_scene=False → n_pen==0`
- [ ] `safe_descend` 空旷目标（高见远实测恒 blocked 场景复现）→
      safe=True 且 blocked=False；sweep 只计机器人相关对
- [ ] API-032 负向：sphere 三元组 (0.02,0.03,0.04) 必须报错不静默丢维；
      box 非三元组报错；capsule/cylinder/ellipsoid 按 MuJoCo 维数语义
- [ ] API-033 裁①核对项：clamp 场景 events==0 契约显式例外（与 gravcomp
      并列）进 quad 单测后我复跑；V1.1 若上限流 ctrl_clamped notice，判据
      预写=原值/终值双数 payload
- [ ] 高见远加测口径备案：preset so101 开箱第一屏 n_pen=19（worst −2.11mm）
      ——修复验收须跑标准 preset 面，不只自定义场景

## 待 b5/补测清单（旧版留档）

- [ ] check_self_collision(include_scene=False) 在污染场景下 n_pen==0
- [ ] safe_descend 端到端：目标无遮挡时应 safe=True 且不被静止 table↔cube 触发 blocked
- [ ] penetration_report 的 worst_m 归因隔离（臂对臂 vs 臂对场景 vs 场景对场景）

## 附：dev/ai-pian a28e62f 顺带复测（同 worktree 隔离实跑）

- **API-029 修复确认**：`add_object(pos=None)` 现抛显式
  `ValueError("pos 不能为 None；省略该参数走默认放置，或传 [x,y,z]")`；
  省略 pos 走默认与显式 [x,y,z] 正路径均回归 OK。可在下轮报告勾销。
- **API-032 新候选（同级 ux/一致性）**：`add_object(shape="sphere", size=0.02)`
  （标量半径——球体的第一直觉写法）**裸 TypeError**：`'float' object is not
  iterable`（types.py `tuple(size)` 直转，与 API-029 同病灶）。绕行形态实测：
  `(0.02,)` 与 `(0.02,0.03,0.04)` 均"能过"——但 MuJoCo sphere 只取 size[0]，
  **三元组静默丢弃后两维**，比报错更危险（用户以为椭球，实际还是球）。
  建议：shape 感知的 size 校验（sphere 收标量或单元素，box 恰三元组，否则 ValueError）。


## 附2：C-02 虚挂教训入册（v1.7 终裁，与 31mm 污染并列两大反面教材）

向**已有显式 mass/inertial 的 body** `add_geom(mass=…)`：MuJoCo 质量聚合直接
忽略 geom mass（SO-101 gripper inertial=0.087 实测），总质量差=0 → 负载不进
动力学，"带载通过"全假。**挂载后必验 `m.body_mass.sum()` 挂前/挂后差 == 标称
负载**，双值落证据（v1.8 审计已自动卡）。正确挂法：无显式 mass 子 body +
`density = m/(8·sx·sy·sz)`（box 体积注意 8 倍半棱长式，v3 实证差=0.060000）。
连带纪律（口径⑦）：recompile 类 API 替换 model/data 对象，读物理量前重取句柄。
