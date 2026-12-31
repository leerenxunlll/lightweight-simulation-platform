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

## 复测清单（按高见远 API-031 定案口径改版）—— **已全跑完：main af83bbf，11/11 PASS（2026-12-31）**
脚本 `api31_32_33_retest.py`，证据 `evidence_api31/`（含 manifest + 四键 result_json）。
**口径更正**：scope 实际值域 = `robot` / `robot_scene` / `scene`（l5-api-draft.md L177 一致），
裁决单原稿写的 robot_robot/scene_scene 属措辞差异，不是缺陷。

- [x] `penetration_report`/`check_self_collision` 返回体 pairs 逐条带 `scope`
      （robot/robot_scene/scene 三档归因隔离断言：A1/A3 PASS）+ 顶层
      `worst_robot_m`（机器人相关对最差值）——默认 include_scene=True 保兼容
- [x] 污染场景下 `include_scene=False → scene 档归零`（A2：25→20 对，scene 5 对全剔；
      注：判据须「两侧都有非空样本」——我首版机器人无接触导致空转断言，已补 robot_scene 对）
- [x] `safe_descend` 空旷目标 → safe=True 且 blocked=False（A5 PASS）；
      sweep 只计机器人相关对（A4 PASS，first_hit 无 scene 档）
      **口径修正**：preset so101 面上 blocked=True 是**正确行为**（home 夹爪与
      cube 固有重叠，见 API-034），不能拿它当 FAIL；判据改为「blocked_at 归因
      必须是机器人相关对 + first_hit 位置指纹」。sweep 污染病灶在自建场景取 A5。
- [x] API-032 负向：sphere 三元组 (0.02,0.03,0.04) 必须报错不静默丢维（B1 PASS，
      话术含「须为 1 元」+「后两维引擎静默丢弃——不会变椭球，故显式拒绝」；
      box 标量/sphere 2 元组/cylinder 标量同拒）；标量 r 与 (r,) 等价（B2）；
      落球半径语义 z=top+r 静置复核（B3）
      box 非三元组报错；capsule/cylinder/ellipsoid 按 MuJoCo 维数语义
- [x] API-033 裁①核对项：clamp 场景 events==0 契约显式例外（与 gravcomp
      并列）—— D1 三工况 n_events 全 0 + 双通道读回生效值 + quickstart §3
      对账口径已 IN-MAIN（30ab325）；V1.1 若上限流 ctrl_clamped notice，判据
      预写=原值/终值双数 payload
- [x] 高见远加测口径备案：preset so101 开箱第一屏 n_pen=19（worst −2.11mm）
      —— C1 PASS：我实测 step=0 n_pen=24（robot_scene 20 + scene 4，worst −5.80mm）；
      静置 400 步后 18 对（scene 2 + robot_scene 16，worst −2.098mm / worst_robot −1.529mm）
      → **scene 档比 robot 档更深**，正是修复前污染路径；数字差是时点口径（0 步 vs 静置后），
      已在此备案避免后人对不上数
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


## 附3：API-034 候选（preset so101 夹爪↔方块固有穿透，非归因缺陷）

现象：`preset_scene("so101")` 把 cube 放在 home TCP 正下方（live.py L654，cube z=0.42、
home TCP z≈0.4104，dz=−9.6mm）→ 开箱即 **20 对 arm↔cube 穿透**（最大 5.796mm，
中位 0.826mm），`safe_descend` 对 **12/12 目标恒 blocked 且 first_hit=index=0/t=0.0**。
与 API-031 的区别：031 归因错（已修，本面 C1.5/C1.6 证明 blocked_at 无 scene 档对）；
034 归因**正确**（arm↔cube 真穿透），是资产布局自相矛盾 → demo/教学面不可用。
反证 P5：仅把 cube XY 移开 12cm，第一屏 robot 档归 0，同目标 blocked 转为
index=6/t=0.1（真碰台面，正确物理）。附带 P5b 强正证：so101 有 **30 个无名 geom**
（引擎默认名），body 名是 `arm/*` → 按 geom 名判前缀会全误归 scene，本次归因正确。
证据 `evidence_api31/API-034/API-034.json`（tested_commit=af83bbf 双 SHA）。

## 附4：API-034 裁决支撑件（options 预演）与我自己连犯的四个口径 bug

`api34_preset_options.py`（不改产品码，纯公开 Scene API 参数预演"改完 preset 的效果"）。
**结论数字**：现行为基线 arm↔cube 固有穿透 20 对、first_hit=index 0；**cube 侧移
0.05m（+x 或 -y）即可把 arm↔cube 归 0、first_hit 转 index 6（真碰台面）、IK 仍收敛
（err 0.0019m）且方块不出桌**；+x 方向超过 0.10m 方块出桌（home TCP x≈0.207、
桌面 hx=0.30），-y 侧余量最大（hy=0.35）→ 建议方向优先 -y。底座 pose z 抬高 0.05/0.10
两档也消除起始自穿（first_hit=14/52），但那不是"改资产 home 关节"的等价预演，
影响面（臂与桌沿绝对关系、既定装配口径）比动方块位置大，已如实标注局限。

我自己在这份件里连犯四个口径 bug（**全部自查发现，未流入交付**，逐条留档）：
1. **arm↔cube 误计 scene 档**：首版把 `include_scene=True` 结果里凡带 "cube" 的穿透对
   都当夹爪穿透 → 侧移后仍显示"4 对"假矛盾。正解：arm↔cube 只在
   `include_scene=False` 视图内数；scene 档 table↔cube 静止微穿单列一字段。
   （讽刺：这正是 API-031 刚隔离的坑，我自己第二遍又踩）
2. **同 Scene 对象复用两次 Sim**：探针对照时把已建过 Sim 的 Scene 再丢进第二个 Sim，
   首屏读数来自陈旧对象；改每方案一次性新建 Scene 后读数自洽。
3. **硬编码未验证结论**：recommend 文案写死"方案B 用 pose z 抬底座不解决 XY 重叠
   （本预演证伪）"，实际实测 2/2 档消除自穿——文案必须从实测值拼装（build_reco）。
   裁决支撑件里写未验证判断 = 污染 CTO 决策，比测试 FAIL 更严重。
4. **"最小侧移量"取分量当模长**：-x0.08 的 [0] 分量算出 -0.08m 假最小值；改取位移
   模长，正确最小值 0.05m。

教训入册（对接 v1.8 §0.1 S5 同源）：**给裁决用的数字，脚本自身必须先过"防永真 +
防误归因 + 结论与数据同源"三道**，否则外部复核反而把错的口径固化进 CTO 决策链。
