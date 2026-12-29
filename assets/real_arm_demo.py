# -*- coding: utf-8 -*-
"""真实机械臂抓放 demo：Menagerie SO-101（Apache-2.0）替换 showcase 自建 4 关节臂。

流程：HOME 收拢 → 关节空间巡检 → 接近物块上方 → 下降对准 → 夹爪闭合抓取
     → 提升 → 搬运 → 下放目标区 → 张开释放 → 撤离归位。

模型与边界（如实）：
- 机器人 = assets/so101_platform.xml（Menagerie robotstudio_so101 源资产 +
  平台增强 tcp site / home keyframe，见 assets/reports/so101_check.md）。
- SO-101 为桌面教育臂（臂长 ~0.28m，STS3215 舵机 2.94N·m），自带单自由度
  夹爪（fixed jaw + moving jaw hinge，非平行对称结构——与 spike③ 平行夹爪不同，
  夹持中心随开度微移，TCP 按 gripper=0.30 夹 40mm 标定）。
- 抓取风格沿用官方 scene_box pickup：接近方向竖直向下、夹爪开合方向水平。
  IK 为阻尼最小二乘数值解（mj_jacSite），限位感知（clip 到 jnt_range）。
- 求解参数：源资产 elliptic 摩擦锥 + 平台场景 noslip_iterations=20（spike③ 教训）。
- 判定：物块落点距目标 ≤15mm 且稳定落台（老板口径，比规格 <80mm 严）。

运行：
    python assets/real_arm_demo.py            # 离屏 → assets/out/real_arm_demo.mp4
    python assets/real_arm_demo.py --viewer   # 交互窗口
"""
from __future__ import annotations

import sys
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "spike" / "showcase"))
from common import PhaseRunner, OffscreenRecorder, ViewerSync, parse_args, smooth, lerp  # noqa: E402

OUT = HERE / "out"

# ---------------- 场景拼装（MjSpec：平台臂 + 桌面 + 物块） ----------------
# SO-101 放桌面上（官方桌面用法）。台面 z=0.30；物块 40mm/60g 放台面。
# IK 可达域实测：tcp 目标 (0.20~0.24, ±0.08, 台面+0.02) 误差 <1mm（见报告）。
TABLE_TOP = 0.30
CUBE_HALF = 0.02
CUBE_POS = np.array([0.24, 0.06])       # 相对臂基座（0.22 时 HOME 张开的动爪尖与物块
                                        # 初始重叠 ~1.4mm 被推走 2cm——实测教训，外移 2cm）
TARGET_POS = np.array([0.21, -0.07])
TCP_GRASP_Z = TABLE_TOP + CUBE_HALF     # 夹持中心 = 物块中心高度
CARRY_LIFT = 0.05                       # 搬运抬升（可达域实测 0.04~0.06 均可，取中）
OPEN_CTRL = 0.60                        # 张开（gap ~63mm > 40mm 物块对角 56.6mm）
CLOSE_CTRL = 0.26                       # 闭合压紧（自由 gap ~36.8mm < 40mm）


def build_model() -> mujoco.MjModel:
    arm = mujoco.MjSpec.from_file(str(HERE / "so101_platform.xml"))
    s = mujoco.MjSpec()
    s.modelname = "real_arm_demo"
    s.compiler.degree = False
    s.option.timestep = 0.002
    s.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    s.option.noslip_iterations = 20      # attach 不继承子模型 option，父场景显式设
    s.option.impratio = 10               # 源资产口径（elliptic 锥配套）
    s.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    # 离屏帧缓冲（父场景默认 640×480 不够 960 宽录制——showcase XML 均有此项）
    s.visual.global_.offwidth = 1920
    s.visual.global_.offheight = 1080

    # 地面 + 高桌（台面 0.30，臂基座与物块同在台面）
    s.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE,
                         size=[2, 2, 0.1], rgba=[0.55, 0.55, 0.6, 1],
                         friction=[0.8, 0.05, 0.01])
    table = s.worldbody.add_body(name="table", pos=[0.10, 0, TABLE_TOP / 2])
    table.add_geom(name="table_box", type=mujoco.mjtGeom.mjGEOM_BOX,
                   size=[0.32, 0.30, TABLE_TOP / 2], rgba=[0.62, 0.52, 0.4, 1],
                   friction=[0.9, 0.05, 0.01])
    # 目标区标记（无碰撞）
    s.worldbody.add_geom(name="target_pad", type=mujoco.mjtGeom.mjGEOM_BOX,
                         pos=[TARGET_POS[0], TARGET_POS[1], TABLE_TOP + 0.0005],
                         size=[0.04, 0.04, 0.0005], rgba=[0.2, 0.8, 0.3, 0.9],
                         contype=0, conaffinity=0)
    # 物块 40mm/60g（spike③ 口径）
    cube = s.worldbody.add_body(name="cube", pos=[CUBE_POS[0], CUBE_POS[1],
                                                  TABLE_TOP + CUBE_HALF])
    cube.add_freejoint()
    cube.add_geom(name="cube_geom", type=mujoco.mjtGeom.mjGEOM_BOX,
                  size=[CUBE_HALF] * 3, mass=0.06,
                  friction=[1.2, 0.05, 0.01], rgba=[0.85, 0.2, 0.2, 1],
                  solref=[0.004, 1], solimp=[0.95, 0.99, 0.001, 0.5, 2], condim=4)
    # 臂放台面原点
    f = s.worldbody.add_frame(pos=[0, 0, TABLE_TOP])
    s.attach(arm, prefix="so/", frame=f)
    return s.compile()


# ---------------- 数值 IK（限位感知，官方 pickup 风格） ----------------
class ArmIK:
    """SO-101 6 轴数值 IK：tcp 位置 + 开合方向（site z 轴）水平。

    姿态约束：site z 轴（两指开合方向）对齐世界水平向量 open_dir；
    接近方向（gripper -z）自然朝下（该臂构型下由位置+开合方向唯一确定肘分支）。
    """

    def __init__(self, model):
        self.m = model
        self.d = mujoco.MjData(model)
        self.sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "so/tcp")
        self.bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "so/gripper")
        # attach 后 qpos 前 6 维为臂 hinge（cube freejoint 在后）；限位按关节名取
        jids = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n) for n in
                ["so/shoulder_pan", "so/shoulder_lift", "so/elbow_flex",
                 "so/wrist_flex", "so/wrist_roll", "so/gripper"]]
        self.lo = model.jnt_range[jids, 0] + 1e-4
        self.hi = model.jnt_range[jids, 1] - 1e-4
        # attach 场景 cube freejoint 占 qpos[0:7]/dof[0:6]，臂 dof 列按 jnt_dofadr 取
        self.dofcols = np.array([int(model.jnt_dofadr[j]) for j in jids])
        self.seed = np.array([0, 0, 0.4735, 1.1772, 1.5844, 0.30])

    def fk(self, q):
        self.d.qpos[7:13] = q   # 前 7 维是 cube freejoint
        mujoco.mj_forward(self.m, self.d)
        return (self.d.site_xpos[self.sid].copy(),
                self.d.site_xmat[self.sid].reshape(3, 3).copy())

    def solve(self, target, open_dir=(0, 1, 0), seed=None, iters=4000):
        q = np.array(seed if seed is not None else self.seed, dtype=float)
        # 目标为世界系；IK 在臂局部系求解（基座世界偏移 [0,0,TABLE_TOP]）
        target = np.asarray(target, dtype=float) - np.array([0, 0, TABLE_TOP])
        od = np.asarray(open_dir, dtype=float)
        err = None
        for _ in range(iters):
            pos, R = self.fk(q)
            pos_local = pos - np.array([0, 0, TABLE_TOP])  # 世界→臂局部
            err = np.concatenate([target - pos_local, np.cross(R[:, 2], od)])
            if np.linalg.norm(err) < 2e-4:
                break
            jp = np.zeros((3, self.m.nv))
            jr = np.zeros((3, self.m.nv))
            mujoco.mj_jacSite(self.m, self.d, jp, jr, self.sid)
            J = np.vstack([jp, jr])[:, self.dofcols]
            dq = np.linalg.lstsq(J, err, rcond=None)[0] * 0.5
            q = np.clip(q + dq, self.lo, self.hi)
        return q, float(np.linalg.norm(err))


def main() -> int:
    args = parse_args("真实臂 SO-101 桌面抓放 demo")
    model = build_model()
    data = mujoco.MjData(model)

    joints = ["so/shoulder_pan", "so/shoulder_lift", "so/elbow_flex", "so/wrist_flex", "so/wrist_roll", "so/gripper"]
    aids = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, n) for n in joints]
    assert all(a >= 0 for a in aids)
    cube_body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_qadr = model.jnt_qposadr[model.body_jntadr[cube_body]]
    tcp_sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "so/tcp")

    # HOME（命名 keyframe，A4）
    kid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, "so/home")
    home_q = model.key_qpos[kid][7:13].copy()
    data.qpos[7:13] = home_q
    mujoco.mj_forward(model, data)

    ik = ArmIK(model)
    # 关键目标（世界系；臂基座 z=TABLE_TOP）
    def T(x, y, z):
        return np.array([x, y, z])

    grasp = T(*CUBE_POS, TCP_GRASP_Z)
    grasp_hi = T(*CUBE_POS, TCP_GRASP_Z + CARRY_LIFT)
    target_hi = T(*TARGET_POS, TCP_GRASP_Z + CARRY_LIFT)
    target_lo = T(*TARGET_POS, TCP_GRASP_Z + 0.004)

    q_grasp, e1 = ik.solve(grasp)
    q_grasp_hi, e2 = ik.solve(grasp_hi, seed=q_grasp)
    q_target_hi, e3 = ik.solve(target_hi, seed=q_grasp_hi)
    q_target_lo, e4 = ik.solve(target_lo, seed=q_target_hi)
    errs = [e1, e2, e3, e4]
    print(f"[IK] 关键点残差 mm: grasp={e1*1000:.2f} grasp_hi={e2*1000:.2f} "
          f"target_hi={e3*1000:.2f} target_lo={e4*1000:.2f}")
    if max(errs) > 0.005:
        print("[IK] 残差超限（>5mm），目标不可达——如实退出")
        return 1
    for name, q in [("grasp", q_grasp), ("grasp_hi", q_grasp_hi),
                    ("target_hi", q_target_hi), ("target_lo", q_target_lo)]:
        print(f"[IK] {name}: q={q.round(4).tolist()}")

    # A7 扫掠检查：HOME→grasp_hi→grasp 与 grasp_hi→target_hi→target_lo
    # 61 采样 FK，tcp 与腕部不得低于台面（允许夹爪指尖低于 tcp 至物块高度）
    sweep_pairs = [(home_q, q_grasp_hi), (q_grasp_hi, q_grasp),
                   (q_grasp_hi, q_target_hi), (q_target_hi, q_target_lo)]
    wrist_bid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "so/wrist")
    min_wrist_z = 1e9
    for qa, qb in sweep_pairs:
        for s in np.linspace(0, 1, 61):
            q = lerp(qa, qb, s)
            ik.fk(q)
            min_wrist_z = min(min_wrist_z, float(ik.d.xpos[wrist_bid][2]))
    sweep_ok = min_wrist_z > TABLE_TOP + 0.01
    print(f"[A7] 扫掠 61×4 采样，腕部最低 z={min_wrist_z:.4f}（台面 {TABLE_TOP}）"
          f" → {'通过' if sweep_ok else '侵入风险'}")

    # 巡检姿态（HOME 邻域小幅摆动）
    q_wave1 = home_q + np.array([0.35, -0.15, 0.1, -0.05, 0.1, 0.0])
    q_wave2 = home_q + np.array([-0.35, -0.15, 0.1, -0.05, -0.1, 0.0])

    OUT.mkdir(parents=True, exist_ok=True)
    camera = dict(lookat=[0.12, 0.0, 0.34], distance=1.05, azimuth=125, elevation=-22)
    if args.viewer:
        sync = ViewerSync(model, data)
        frame_cb, closer = sync, sync.close
    else:
        import common as _C
        _C.OUT_DIR = OUT  # 录制输出（含 GIF 降级）统一落 assets/out/
        rec = OffscreenRecorder(model, data, "real_arm_demo", args.width, args.height)
        rec.mp4_path = OUT / "real_arm_demo.mp4"
        rec.gif_path = OUT / "real_arm_demo.gif"
        for k, v in camera.items():
            setattr(rec.cam, k, v)
        frame_cb, closer = rec, rec.close
    runner = PhaseRunner(model, data, frame_cb, args.seconds)

    state = {"q": home_q[:5].copy(), "grip": OPEN_CTRL}

    def move_to(q_to, grip, dur):
        q_from = state["q"].copy()
        g_from = state["grip"]                      # 夹爪也缓动（阶跃会弹开已夹物块）
        q_tgt = np.asarray(q_to[:5], dtype=float)   # 目标快照：不可引用 state（下一
        state["q"] = q_tgt.copy()                   # 阶段惰性创建时会改写 state，
        state["grip"] = grip                        # 执行中的 step 会读到新目标）

        def step(t, d):
            k = smooth(t, dur)
            q = lerp(q_from, q_tgt, k)
            for i in range(5):
                d.ctrl[aids[i]] = q[i]
            d.ctrl[aids[5]] = lerp(g_from, grip, k)
        return step

    def phase(name, dur, q_to=None, grip=None):
        # 教训：grip=None 的「保持」语义不能在脚本构建期读 state["grip"]——
        # 那时 state 还是初值 OPEN，导致提升阶段夹爪张开、物块留原地（实测）。
        # 保持语义必须推迟到阶段开始（惰性回调内部）再取 state。
        if grip is None:
            runner.add_lazy(name, dur,
                            lambda q=q_to, dd=dur: move_to(q, state["grip"], dd * args.seconds))
        else:
            runner.add_lazy(name, dur,
                            lambda q=q_to, gg=grip, dd=dur: move_to(q, gg, dd * args.seconds))

    # ---- 演示脚本 ----
    phase("初始化·稳定", 0.8, home_q, OPEN_CTRL)
    phase("关节空间运动·左巡检", 1.6, q_wave1)
    phase("关节空间运动·右巡检", 1.8, q_wave2)
    phase("接近物块上方", 2.2, q_grasp_hi, OPEN_CTRL)
    phase("下降对准", 1.6, q_grasp)
    phase("夹爪闭合", 1.2, q_grasp, CLOSE_CTRL)
    phase("提升", 1.6, q_grasp_hi)
    phase("搬运至目标区", 2.4, q_target_hi)
    phase("下放", 1.6, q_target_lo)
    phase("张开释放", 1.2, q_target_lo, OPEN_CTRL)
    phase("撤离", 1.6, q_target_hi)
    # 归位走巡检高位中转：HOME tcp z=0.310 贴台面，直接插值会扫到刚放下的物块
    # （实测直接归位把物块从目标区推走 35mm）——先回右巡检位再收拢。
    phase("归位·中转", 1.8, q_wave2)
    phase("归位·收拢", 2.0, home_q)
    phase("完成·展示", 1.2, home_q)

    runner.run()
    out = closer()

    # ---- 判定（真实数据） ----
    cube_final = data.qpos[cube_qadr:cube_qadr + 3].copy()
    dist = float(np.hypot(cube_final[0] - TARGET_POS[0], cube_final[1] - TARGET_POS[1]))
    on_table = abs(cube_final[2] - (TABLE_TOP + CUBE_HALF)) < 0.01
    ok = dist <= 0.015 and on_table and sweep_ok
    print(f"[check] 物块最终位置 {cube_final.round(4)}，距目标 {dist*1000:.1f}mm（阈 15mm），"
          f"落台 {'是' if on_table else '否'} → {'通过' if ok else '未通过'}")
    print(f"[out] {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
