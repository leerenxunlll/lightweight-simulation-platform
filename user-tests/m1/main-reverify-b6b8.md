# B6/B7/B8 修复在 main（0c35721）上的复验速记 · yan-api 2026-12-30

方式：`git worktree add temp/main-verify origin/main`，在 main 的 lulusim 包上直接跑
Scene 四步流（add_ground/add_table/place_robot/add_object(on='table')），验证完删除 worktree。
非正式 §2c 复测（正式复测等艾皮安通知 + 走 c_group_retest.py 出证据）；本节只回答「修复是否落 main、行为是否符合契约」。

| 项 | main 实测 | 结论 |
|---|---|---|
| B6 get_tcp()/get_ee_pose()/get_ee_envelope() | RobotView 已实现；envelope 返回 tcp 系 AABB（lo=[-0.12,-0.015,-0.047]），指尖偏置可直接查询、不用再猜 -0.11 | **已落码** |
| B7 set_gravcomp | spec+recompile 唯一路径；**负向 path='model_array' 被 CapabilityError 显式拒绝**（引用 ARCH-GRAV-001）——正是 §2c 附属负向用例要的「静默无效必须被拒绝」 | **已落码（含负向）** |
| B7 gravcomp 默认 | place_robot 后 get_gravcomp() 读回臂链全 1.0 | **默认开，符合契约** |
| B8 reset('home') | 只写 qpos_slice 臂段（禁用 mj_resetDataKeyframe）；实测 cube 段 0 回滚（API-025 修复采纳）；key 缺失时显式 NameNotFoundError | **已落码** |
| B8 §2c 零穿透判据 | 穿桌注入后 reset('home')，penetration_report 剩 4 对 **table↔cube −0.108mm**（cube 自由落体 settling，非臂↔桌）；臂↔桌 0 穿透 | **臂段判据通过**；正式复测时断言须按 §2c 限定「臂↔桌接触对」过滤（我方脚本口径本就如此） |
| B11/API-021a sanity | core/sanity.py 三阈值（disp_m/speed_mps/bounds）可配置（Scene(sanity=)）可查询（sim.sanity_thresholds 含解析后 bounds）；事件 payload 带 threshold 双值——**三方会签判据全部兑现** | **已落码** |

注意事项（复测执行时）：
1. 我方 c_group_retest.py 当前用裸 mujoco + user-tests/assets/arm_table.xml（showcase 臂），
   正式复测 C-01~C-04 需**改挂 lulusim 封装路径**（kp300~1200 带载 60g 工况按 v1.6）；
   等艾皮安确认 b3 落库完整后一并切换。
2. main 上暂未见 quad 预设（assets 无 drone 条目）→ T3'（四旋翼 wheel 装配合规重测）阻塞，已问艾皮安。
3. worktree 属临时验证载体，不入库。
