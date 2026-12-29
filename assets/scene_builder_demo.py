# -*- coding: utf-8 -*-
"""FR-23 场景搭建 API 实测（AC-C6）：纯代码 MjSpec API，零手写 XML 字符串。

流程（规格 §4）：
1. 建场地：地面 + 桌面 + 障碍柱（全部 MjSpec.add_geom）；
2. 放机器人：同一物理世界 attach 两台真实资产——SO-101（桌面）+ UR5e（地面基座），
   位姿由 add_frame(pos/quat) 编程指定，prefix 防重名；
3. 挂传感器：腕部相机（SO-101 自带 wrist_cam）+ 场景俯视相机（add_camera）离屏出图，
   接触读数（data.ncon/接触力）+ TCP site 位置读数（framepos sensor）；
4. step 运行：两臂各做一段关节空间运动，物理步进 + 录制 MP4。

运行：
    python assets/scene_builder_demo.py            # 离屏 → assets/out/scene_builder_demo.mp4
    python assets/scene_builder_demo.py --viewer   # 交互窗口
产出：
    assets/out/scene_overview.png / scene_wrist_cam.png（传感器出图证据）
    stdout 打印传感器读数与 API 缺口记录（报告见 assets/reports/scene_api_report.md）

模型边界（如实）：机器人为 Menagerie 真实资产（SO-101 Apache-2.0 / UR5e BSD-3），
场景几何为演示量级；本 demo 验证「程序化拼装可行性」，不做抓取判定。
"""
from __future__ import annotations

import sys
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "spike" / "showcase"))
from common import PhaseRunner, OffscreenRecorder, ViewerSync, parse_args, smooth, lerp  # noqa: E402

ASSETS = HERE  # 平台增强版（含 tcp site/home keyframe）；vendor/ 为上游原样
OUT = HERE / "out"


def build_scene() -> mujoco.MjModel:
    """纯 MjSpec API 拼装：场地 → attach 两台机器人 → 相机/传感器。"""
    s = mujoco.MjSpec()
    s.modelname = "scene_builder_demo"
    s.compiler.degree = False          # radian（A1 教训）
    s.option.timestep = 0.002
    s.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    s.option.noslip_iterations = 20    # attach 冲突教训：父场景必须显式设置，子模型 option 不继承
    s.option.impratio = 10             # SO-101 源资产口径
    s.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    s.visual.global_.offwidth = 1920   # 离屏帧缓冲（默认 640×480 不够）
    s.visual.global_.offheight = 1080

    # ---- 1. 场地 ----
    floor = s.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE,
                                 size=[3, 3, 0.1], friction=[0.8, 0.05, 0.01],
                                 rgba=[0.55, 0.55, 0.6, 1])
    table = s.worldbody.add_body(name="table_so101", pos=[0, 0, 0.10])
    table.add_geom(name="table_top", type=mujoco.mjtGeom.mjGEOM_BOX,
                   size=[0.30, 0.35, 0.10], rgba=[0.62, 0.52, 0.4, 1])
    obstacle = s.worldbody.add_body(name="obstacle", pos=[0.9, 0.6, 0.25])
    obstacle.add_geom(name="pillar", type=mujoco.mjtGeom.mjGEOM_CYLINDER,
                      size=[0.06, 0.25, 0], rgba=[0.8, 0.4, 0.2, 1])

    # ---- 2. attach 机器人（位姿可编程） ----
    # SO-101：放桌面（台面 z=0.20），朝向 +x
    so101 = mujoco.MjSpec.from_file(str(ASSETS / "so101_platform.xml"))
    f1 = s.worldbody.add_frame(pos=[-0.15, 0.15, 0.20])
    s.attach(so101, prefix="so/", frame=f1)

    # UR5e：地面基座，距桌 0.9m
    ur5e = mujoco.MjSpec.from_file(str(ASSETS / "ur5e_platform.xml"))
    # attach 前在子模型加 touch site（attach 自动带 prefix）
    ur_base = ur5e.worldbody.find_child("base")
    ur_base.add_site(name="base_touch_site", pos=[0, 0, 0.0],
                     size=[0.08, 0.08, 0.02], type=mujoco.mjtGeom.mjGEOM_BOX,
                     rgba=[0.9, 0.5, 0.2, 0.2], group=4)
    f2 = s.worldbody.add_frame(pos=[0.9, -0.4, 0.0])
    s.attach(ur5e, prefix="ur/", frame=f2)

    # ---- 3. 传感器 ----
    # 俯视相机（场景级）
    s.worldbody.add_camera(name="overview_cam", mode=mujoco.mjtCamLight.mjCAMLIGHT_FIXED,
                           pos=[0.4, -1.6, 1.6], quat=[0.924, 0.383, 0, 0], fovy=50)
    # TCP 位置传感器（SO-101 tcp site，资产已按 A11 补）
    tcp = s.add_sensor(name="so_tcp_pos", type=mujoco.mjtSensor.mjSENS_FRAMEPOS,
                       objtype=mujoco.mjtObj.mjOBJ_SITE, objname="so/tcp")
    # 接触传感器：物块 touch site（包络物块几何；物块-桌面接触恒存在，读数≈重力）。
    # 教训：world 固定 body（UR5e 基座 weld 到世界）与地面的接触被 MuJoCo 过滤，
    # touch 恒 0——touch site 必须挂在可动物体上。
    cube = s.worldbody.add_body(name="probe_cube", pos=[0.45, 0.35, 0.021])
    cube.add_freejoint()
    cube.add_geom(name="probe_geom", type=mujoco.mjtGeom.mjGEOM_BOX,
                  size=[0.02, 0.02, 0.02], mass=0.06,
                  friction=[1.2, 0.05, 0.01], rgba=[0.85, 0.2, 0.2, 1])
    cube.add_site(name="cube_touch_site", pos=[0, 0, 0],
                  size=[0.021, 0.021, 0.021], type=mujoco.mjtGeom.mjGEOM_BOX,
                  rgba=[0.9, 0.5, 0.2, 0.15], group=4)
    s.add_sensor(name="cube_touch", type=mujoco.mjtSensor.mjSENS_TOUCH,
                 objtype=mujoco.mjtObj.mjOBJ_SITE, objname="cube_touch_site")

    model = s.compile()
    return model


def main() -> int:
    args = parse_args("FR-23 场景搭建 API 实测（MjSpec attach 双真实臂）")
    model = build_scene()
    data = mujoco.MjData(model)
    print(f"[scene] nq={model.nq} nu={model.nu} nbody={model.nbody} ncam={model.ncam} nsensor={model.nsensor}")

    # 命名关节按 prefix 寻址（attach 契约验证点）
    so_joints = ["so/shoulder_pan", "so/shoulder_lift", "so/elbow_flex",
                 "so/wrist_flex", "so/wrist_roll", "so/gripper"]
    # 注意：UR5e 执行器名与关节名不同（elbow vs elbow_joint）——按执行器名寻址
    ur_act_names = ["ur/shoulder_pan", "ur/shoulder_lift", "ur/elbow",
                    "ur/wrist_1", "ur/wrist_2", "ur/wrist_3"]
    ur_joints = ["ur/shoulder_pan_joint", "ur/shoulder_lift_joint", "ur/elbow_joint",
                 "ur/wrist_1_joint", "ur/wrist_2_joint", "ur/wrist_3_joint"]
    so_acts = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, n) for n in so_joints]
    ur_acts = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, n) for n in ur_act_names]
    assert all(a >= 0 for a in so_acts + ur_acts), "prefix 寻址失败"
    print("[scene] prefix 寻址全部命中：so/* 6 执行器 + ur/* 6 执行器")

    # UR5e 用其自带 home keyframe（attach 后带 prefix）
    ur_home = np.array([-1.5708, -1.5708, 1.5708, -1.5708, -1.5708, 0.0])
    so_home = np.zeros(6)
    # 初始 qpos 置 HOME（A4 教训）。qpos 布局：两臂各 6 hinge，无 freejoint。
    so_adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)] for n in so_joints]
    ur_adr = [model.jnt_qposadr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, n)] for n in ur_joints]
    for a, v in zip(so_adr, so_home):
        data.qpos[a] = v
    for a, v in zip(ur_adr, ur_home):
        data.qpos[a] = v
    mujoco.mj_forward(model, data)

    tcp_sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "so/tcp")
    assert tcp_sid >= 0, "so/tcp site 缺失（A11）"

    OUT.mkdir(parents=True, exist_ok=True)
    camera = dict(lookat=[0.4, 0.0, 0.35], distance=2.6, azimuth=120, elevation=-22)
    if args.viewer:
        sync = ViewerSync(model, data)
        frame_cb, closer = sync, sync.close
    else:
        import common as _C
        _C.OUT_DIR = OUT  # 录制输出（含 GIF 降级）统一落 assets/out/
        rec = OffscreenRecorder(model, data, "scene_builder_demo", args.width, args.height)
        rec.mp4_path = OUT / "scene_builder_demo.mp4"   # 输出改到 assets/out/
        for k, v in camera.items():
            setattr(rec.cam, k, v)
        frame_cb, closer = rec, rec.close
    runner = PhaseRunner(model, data, frame_cb, args.seconds)

    so_wave = so_home + np.array([0.5, -0.6, 0.9, -0.4, 0.3, 0.6])
    ur_wave = ur_home + np.array([0.4, 0.3, -0.4, 0.2, 0.3, 0.0])

    def move(so_to, ur_to, dur):
        so_from = data.qpos[so_adr].copy()
        ur_from = data.qpos[ur_adr].copy()

        def step(t, d):
            k = smooth(t, dur)
            for a, v in zip(so_acts, lerp(so_from, so_to, k)):
                d.ctrl[a] = v
            for a, v in zip(ur_acts, lerp(ur_from, ur_to, k)):
                d.ctrl[a] = v
        return step

    runner.add_lazy("双臂展开", 2.5, lambda: move(so_wave, ur_wave, 2.5 * args.seconds))
    runner.add_lazy("保持·传感器采样", 2.0, lambda: move(so_wave, ur_wave, 1.0))
    runner.add_lazy("双臂收回", 2.5, lambda: move(so_home, ur_home, 2.5 * args.seconds))
    runner.add_lazy("完成", 1.0, lambda: move(so_home, ur_home, 1.0))
    runner.run()

    # ---- 传感器读数（真实数据） ----
    tcp_pos = data.site_xpos[tcp_sid].copy()
    sens_adr = model.sensor_adr[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "so_tcp_pos")]
    sens_val = data.sensordata[sens_adr:sens_adr + 3].copy()
    print(f"[sensor] so/tcp site 世界位置 {tcp_pos.round(4)}；framepos 传感器读数 {sens_val.round(4)}")
    assert np.allclose(tcp_pos, sens_val, atol=1e-6), "framepos 传感器与 site 不一致"
    touch_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SENSOR, "cube_touch")
    touch_val = float(data.sensordata[model.sensor_adr[touch_id]])
    print(f"[sensor] 物块 touch 读数 {touch_val:.3f} N（理论 0.06kg×9.81={0.06*9.81:.3f}N）")
    assert abs(touch_val - 0.06 * 9.81) < 0.05, "touch 读数偏离物块重力"
    print(f"[sensor] 当前接触对 ncon={data.ncon}")
    for i in range(min(data.ncon, 5)):
        c = data.contact[i]
        g1 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, c.geom1) or f"geom{c.geom1}"
        g2 = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, c.geom2) or f"geom{c.geom2}"
        print(f"  contact[{i}] {g1} ↔ {g2} dist={c.dist*1000:.2f}mm")

    # ---- 相机出图（离屏证据） ----
    if not args.viewer:
        r = mujoco.Renderer(model, height=480, width=640)
        import imageio.v3 as iio
        for cam_name, fname in [("overview_cam", "scene_overview.png"),
                                ("so/wrist_cam", "scene_wrist_cam.png")]:
            r.update_scene(data, camera=cam_name)
            img = r.render()
            iio.imwrite(OUT / fname, img)
            print(f"[camera] {cam_name} → {OUT / fname}")
        r.close()
    out = closer()
    print(f"[out] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
