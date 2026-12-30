# -*- coding: utf-8 -*-
"""T4 用户任务：场景搭建 API + 车臂组合（FR-23，M1 外部学生视角）。

现状：产品化 pip 包未落库，按 team-lead 指示以现有 API 面（MjSpec + 平台增强
资产 so101_platform.xml，dev/ai-pian e5ede9e 导出）测试，记录「学生期望 vs 现状」。

任务（自定）：纯 API 搭「地面+桌面+物块+移动基座 SO-101」场景 →
  基座行驶到桌前 → 臂从 home 伸出 → 触碰桌面物块（touch 判据）→ 收回。
自写：差速基座收敛控制（到容差驻车）、臂关节空间缓动、接触判分。
资产复用注明：so101_platform.xml（艾皮安平台增强版，含 tcp site/home keyframe）。

判分（自定）：
  - 驻车位置误差 <= 3cm
  - tcp 与物块接触（d.contact 中出现 tcp 所在 body↔cube 对）
  - 全程臂不穿桌（无臂 geom↔桌 geom 的 dist < -2mm 接触）
用法：python user-tests/t4_scene_mobile_arm.py
退出码 0=PASS 1=FAIL
"""
import csv
import os
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "m1", "vendor")   # dev/ai-pian 资产只读导出


def build_scene():
    """学生期望：scene.add_ground()/add_table()/place_robot()/add_object()。
    现状：全部 MjSpec 手工拼装（G4 缺口实证）。"""
    s = mujoco.MjSpec()
    s.modelname = "t4_mobile_arm"
    s.compiler.degree = False
    s.option.timestep = 0.002
    s.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    # 【卡点 G1 复证】attach 不继承子模型 option：SO-101 的 elliptic/impratio
    # 必须父场景显式重设，否则静默用父值（仅 warning）
    s.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    s.option.impratio = 10
    s.option.noslip_iterations = 20
    s.visual.global_.offwidth = 1280
    s.visual.global_.offheight = 720

    # 地面
    s.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE,
                         size=[4, 4, 0.1], friction=[0.9, 0.05, 0.01],
                         rgba=[0.6, 0.6, 0.62, 1])
    # 桌面 z=0.10（学生期望 add_table(w,d,h)，现状须知道 box size 是半长）。
    # 【卡点 API-026】无工作空间/可达性查询 API：初版按 T2 习惯设桌高 0.30，
    # 装车后臂 tcp 最高仅 ~0.28，物块不可达且无任何提示；只能自建数值扫描
    # 发现后把任务改成矮桌 0.10。学生期望 workspace(robot) 或可达性预检。
    # 【卡点 API-027】静态 body 无质量属性时 geom 按 density=1000 自动算质量：
    # 桌面 box 0.5×0.6×0.1 → 30kg 静物（本例无 freejoint 不影响动力学，
    # 但 body_mass/ subtree 读数含 30kg 幻影质量，物理量校验会被误导）。
    # 学生期望 add_table(static=True) 默认无惯性；现状须手工 density=0。
    table = s.worldbody.add_body(name="table", pos=[1.0, 0, 0.05])
    tg = table.add_geom(name="table_top", type=mujoco.mjtGeom.mjGEOM_BOX,
                        size=[0.25, 0.30, 0.05], rgba=[0.62, 0.52, 0.4, 1])
    tg.density = 0
    # 物块 30mm（学生期望 add_object(on="table")自动贴面；现状手算 z）
    cube = s.worldbody.add_body(name="cube", pos=[0.80, 0.0, 0.116])
    cube.add_freejoint(name="cube_free")
    cube.add_geom(name="cube_geom", type=mujoco.mjtGeom.mjGEOM_BOX,
                  size=[0.015, 0.015, 0.015], mass=0.04,
                  friction=[1.2, 0.05, 0.01], rgba=[0.85, 0.2, 0.2, 1])

    # 移动基座：学生期望 place_robot(asset, pose) + 底盘插件；
    # 现状：手工造差速车体（box+两轮+万向球）再 attach 臂
    base = s.worldbody.add_body(name="cart", pos=[0, 0, 0.065])
    base.add_freejoint(name="cart_free")   # 【卡点】无底盘原语，用 freejoint+推力模拟差速
    base.add_geom(name="chassis", type=mujoco.mjtGeom.mjGEOM_BOX,
                  size=[0.14, 0.10, 0.02], mass=2.0, rgba=[0.2, 0.3, 0.6, 1])
    # 低摩擦三点滑撬（简化移动模型：平面推力驱动——诚实声明非真实轮系）。
    # 【卡点 API-024】接触摩擦按两 geom 取 max 而非平均：skid friction=0.05 遇
    # floor 0.9 实际生效 0.9，20N 推力被静摩擦吃掉（曾误诊为"推力未映射"）。
    # 须给 skid 设 priority=1 让自身摩擦胜出——学生按直觉设小摩擦必踩坑。
    for i, (sx, sy) in enumerate([(0.10, 0.07), (0.10, -0.07), (-0.10, 0.0)]):
        skid = base.add_geom(name=f"skid{i}", type=mujoco.mjtGeom.mjGEOM_SPHERE,
                             size=[0.02], pos=[sx, sy, -0.045], mass=0.05,
                             friction=[0.05, 0.005, 0.001],
                             rgba=[0.1, 0.1, 0.1, 1])
        skid.priority = 1   # add_geom 无 priority= 关键字，须属性后赋（API-023 同类）
    # 基座推力执行器（学生期望 robot.drive(v,w)；现状 site motor 手工）。
    # 【卡点 API-023】MjSpec.add_actuator 无 site= 参数（XML <motor site=…> 有），
    # 须用 target= + trntype=SITE——XML 与 Spec API 参数名不一致，文档无对照表。
    base.add_site(name="drive_site", pos=[0, 0, 0])
    s.add_actuator(name="drive_x", trntype=mujoco.mjtTrn.mjTRN_SITE,
                   target="drive_site", gear=[1, 0, 0, 0, 0, 0],
                   ctrlrange=[-20, 20])
    s.add_actuator(name="drive_y2", trntype=mujoco.mjtTrn.mjTRN_SITE,
                   target="drive_site", gear=[0, 1, 0, 0, 0, 0],
                   ctrlrange=[-20, 20])

    # attach SO-101 到底盘（学生期望 mount(robot, on=cart, pose)；现状 add_frame+attach）
    so = mujoco.MjSpec.from_file(os.path.join(ASSETS, "so101_platform.xml"))
    # 【卡点 API-025】home keyframe 是子模型局部量：attach 带 frame 偏移后
    # key_qpos 的 freejoint 段不做坐标变换，直接 reset 会把底盘瞬移回原点、
    # 臂姿态相对错架——无任何告警。学生期望 mount 自动重定位 keyframe 或拒绝。
    # 绕行：attach 后只取臂关节段手动复位（见 main）。
    f = base.add_frame(pos=[-0.05, 0, 0.02])
    s.attach(so, prefix="so/", frame=f)
    return s.compile()


def main():
    m = build_scene()
    d = mujoco.MjData(m)

    # 【G1 复证】prefix 纯字符串拼接：执行器名 = "so/shoulder_pan"
    act = {n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, "so/" + n)
           for n in ("shoulder_pan", "shoulder_lift", "elbow_flex",
                     "wrist_flex", "wrist_roll", "gripper")}
    assert all(v >= 0 for v in act.values()), "prefix 寻址失败"
    dx = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, "drive_x")
    dy = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_ACTUATOR, "drive_y2")
    cube_bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "cube")
    cube_adr = int(m.jnt_qposadr[m.body_jntadr[cube_bid]])
    cart_bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "cart")
    cart_adr = int(m.jnt_qposadr[m.body_jntadr[cart_bid]])
    tcp_sid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, "so/tcp")
    assert tcp_sid >= 0, "attach 后 tcp site 应带 prefix 可寻址"

    # 【B8 关联/API-025 实证】home keyframe 名字可寻址但语义错架：
    # attach 后 key_qpos 已扩到全模型（freejoint 段=搭建时父场景位形），
    # 子模型 home 的臂段保留、但整帧 reset 会把 cube/cart 一起重置——
    # 对"只复位臂"的学生意图是静默错误。绕行：只取臂关节段写 qpos/ctrl。
    kid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "so/home")
    print(f"[T4] attach 后 home keyframe 寻址 'so/home': {'OK(但整帧含 cube/cart 位形)' if kid >= 0 else 'FAIL(-1)'}")
    arm_names = ("shoulder_pan", "shoulder_lift", "elbow_flex",
                 "wrist_flex", "wrist_roll", "gripper")
    if kid >= 0:
        kq = m.key_qpos[kid]
        kc = m.key_ctrl[kid] if m.nkey else None
        for n in arm_names:
            j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "so/" + n)
            d.qpos[m.jnt_qposadr[j]] = kq[m.jnt_qposadr[j]]
            if kc is not None:
                d.ctrl[act[n]] = kc[act[n]]
    else:
        so_alone = mujoco.MjModel.from_xml_path(os.path.join(ASSETS, "so101_platform.xml"))
        home_q = so_alone.key_qpos[0][-6:]
        for n, q in zip(arm_names, home_q):
            j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "so/" + n)
            d.qpos[m.jnt_qposadr[j]] = q
            d.ctrl[act[n]] = q
    mujoco.mj_forward(m, d)

    dt = m.opt.timestep
    log = []
    table_geom = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "table_top")
    arm_bodies = set()
    for i in range(m.ngeom):
        bn = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, m.geom_bodyid[i]) or ""
        if bn.startswith("so/"):
            arm_bodies.add(m.geom_bodyid[i])
    pen_max = 0.0
    touched = False

    def step_watch():
        nonlocal pen_max, touched
        mujoco.mj_step(m, d)
        for i in range(d.ncon):
            c = d.contact[i]
            b1, b2 = m.geom_bodyid[c.geom1], m.geom_bodyid[c.geom2]
            if (c.geom1 == table_geom and b2 in arm_bodies) or \
               (c.geom2 == table_geom and b1 in arm_bodies):
                pen_max = min(pen_max, c.dist)
            if (b1 == cube_bid and b2 in arm_bodies) or (b2 == cube_bid and b1 in arm_bodies):
                touched = True
        log.append((d.time, *d.qpos[cart_adr:cart_adr + 3], *d.site_xpos[tcp_sid]))

    # ---- 阶段1：基座行驶到桌前（自写 PD+积分；0.52 由可达性扫描定）----
    # 纯 PD 有 45.7mm 稳态偏差（滑撬摩擦+执行器限幅），加积分项消差。
    target_x = 0.52
    ix = 0.0
    for k in range(int(12.0 / dt)):
        x = d.qpos[cart_adr]
        vx = d.qvel[m.jnt_dofadr[m.body_jntadr[cart_bid]]]
        err = target_x - x
        ix = float(np.clip(ix + err * dt, -0.5, 0.5))
        fx = float(np.clip(30.0 * err + 12.0 * ix - 18.0 * vx, -20, 20))
        d.ctrl[dx] = fx
        d.ctrl[dy] = 0.0
        step_watch()
        if abs(err) < 0.003 and abs(vx) < 0.005:
            break
    park_err = abs(target_x - d.qpos[cart_adr])
    print(f"[T4] 驻车位置 x={d.qpos[cart_adr]:.4f} 误差 {park_err*1000:.1f}mm")

    # ---- 阶段2：臂伸向物块（关节空间目标试凑+tcp 读数闭环微调）----
    # 学生期望 ik(target_world)；现状：手调关节角 + site 读数迭代
    cube_pos = d.qpos[cube_adr:cube_adr + 3].copy()
    print(f"[T4] 物块位置 {np.round(cube_pos,4)}  tcp 初始 {np.round(d.site_xpos[tcp_sid],4)}")
    # 简单数值 IK：有限差分雅可比（自写，仅 4 关节参与定位）
    jnames = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")
    jids = [mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "so/" + n) for n in jnames]
    qadr = [int(m.jnt_qposadr[j]) for j in jids]
    dadr = [int(m.jnt_dofadr[j]) for j in jids]
    lo = m.jnt_range[jids, 0].copy()
    hi = m.jnt_range[jids, 1].copy()
    q_cmd = d.qpos[qadr].copy()
    integ = np.zeros(3)
    # 【卡点 API-028】site↔geom 无接触：tcp 是 site，mjcf site 不参与碰撞，
    # tcp 读数与物块中心重合 0.1mm 仍无 contact——"用 tcp 判 touch"的学生
    # 直觉必失败。绕行：目标压到物块中心下方 12mm，让指节实体 geom 接触。
    press_depth = 0.012
    for k in range(int(15.0 / dt)):
        tcp = d.site_xpos[tcp_sid].copy()
        err = cube_pos + np.array([0, 0, 0.01]) - tcp   # 物块上方1cm再压
        if k > int(6.0 / dt):
            err = cube_pos - np.array([0, 0, press_depth]) - tcp  # 压向物块下部
        integ = np.clip(integ + err * dt, -0.03, 0.03)
        v = 6.0 * err + 2.0 * integ
        J = np.zeros((3, 4))
        mujoco.mj_forward(m, d)
        for j, da in enumerate(dadr):
            jacp = np.zeros((3, m.nv))
            mujoco.mj_jacSite(m, d, jacp, None, tcp_sid)
            J[:, j] = jacp[:, da]
        U, S, Vt = np.linalg.svd(J, full_matrices=False)
        Sinv = np.array([sv / (sv * sv + 0.01 ** 2) if sv > 1e-4 else 0 for sv in S])
        dq = Vt.T @ (Sinv * (U.T @ v))
        q_cmd = np.clip(q_cmd + np.clip(dq, -0.6, 0.6) * dt, lo, hi)
        for n, q in zip(jnames, q_cmd):
            d.ctrl[act[n]] = q
        d.ctrl[dx] = float(np.clip(30.0 * (target_x - d.qpos[cart_adr]), -10, 10))
        step_watch()
        if touched and k > int(8.0 / dt):
            break

    tcp_final = d.site_xpos[tcp_sid].copy()
    tcp_err = float(np.linalg.norm(tcp_final - cube_pos))
    ok = park_err <= 0.03 and touched and pen_max > -0.002
    print(f"[T4] tcp 最终 {np.round(tcp_final,4)} 距物块 {tcp_err*1000:.1f}mm 接触={touched}")
    print(f"[T4] 臂↔桌最大穿透 {pen_max*1000:.2f}mm（阈值>-2mm）")
    print(f"[T4] 判定={'PASS' if ok else 'FAIL'}")

    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "t4_trace.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "cart_x", "cart_y", "cart_z", "tcp_x", "tcp_y", "tcp_z"])
        w.writerows(log)
    try:
        r = mujoco.Renderer(m, 480, 640)
        r.update_scene(d)
        from PIL import Image
        Image.fromarray(r.render()).save(os.path.join(out, "t4_final.png"))
        r.close()
    except Exception as e:
        print(f"[T4] 渲染失败(不影响判定): {e}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
