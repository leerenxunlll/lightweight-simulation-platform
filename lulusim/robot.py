# -*- coding: utf-8 -*-
"""Robot：L5 机器人门面（B6 TCP / B8 reset / B9 显式寻址 / G2 切片 / G6 控制）。

层纪律：本模块属 L5，**零引擎 import**——引擎实现下沉在
`lulusim/backends/mujoco/robot.py::RobotView`（唯一允许 import 引擎的层）。
本类只做 duck-typing 转发 + 平台语义文档。

设计红线（契约 ARCH-M1-001）：
  - B6 三层防线：tcp site 元数据（资产层 A11）+ get_tcp()/get_ee_envelope()
    （查询层）+ ik(target, frame=...) 默认 "tcp"（任务层，M1b b5）；
  - B8：reset("home") **只复位本机器人关节段**（按名切片），绝不整帧
    mj_resetDataKeyframe——attach 后 key_qpos 扩全模型帧，freejoint 段是搭建
    位形快照，整帧 reset 会静默把场上物体回滚（API-025 实证，L5 草案 §2.6）；
  - G2：qpos_slice / dof_slice 暴露，禁止用户裸切；
  - B9：一切未知名显式 NameNotFoundError 带可用名列表。
"""
from __future__ import annotations

import numpy as np

from .core.types import NameNotFoundError


class Robot:
    """平台机器人视图（由 `Sim.robot(name)` 返回）。

    属性：name / asset_id / prefix / joint_names / actuator_names /
          tcp_site / qpos_slice / dof_slice / ctrl_slice
    方法：get_tcp() / get_ee_pose() / get_ee_envelope() /
          reset(key="home") / set_ctrl(dict) / get_ctrl() /
          get_joint_positions() / contact_pairs() / penetration_report() /
          check_self_collision(qpos=None)
    """

    def __init__(self, sim, name: str):
        if sim.engine_name != "mujoco":
            raise NameNotFoundError(
                "robot（SimpleCore 无资产机器人；机器人需 engine='mujoco'）",
                name, [])
        impl = sim._handle.impl
        view = getattr(impl, "robot_view", None)
        if view is None:
            raise NameNotFoundError("robot", name, [])
        self._view = view(name)            # L1 侧查无名抛 NameNotFoundError
        self._sim = sim
        self.name = self._view.name
        self.asset_id = self._view.asset_id
        self.prefix = self._view.prefix

    # ---- 属性转发 ----
    @property
    def joint_names(self) -> list[str]:
        return self._view.joint_names

    @property
    def actuator_names(self) -> list[str]:
        return self._view.actuator_names

    @property
    def tcp_site(self) -> str:
        """资产 tcp site 全名（prefix+tcp）；名非标准或缺失 → NameNotFoundError。"""
        return self._view.tcp_site

    @property
    def qpos_slice(self) -> slice:
        """G2：qpos 中本机器人的列段（禁止用户裸切全局数组）。"""
        return self._view.qpos_slice

    @property
    def dof_slice(self) -> slice:
        return self._view.dof_slice

    @property
    def ctrl_slice(self) -> slice:
        return self._view.ctrl_slice

    # ---- B6 TCP / 末端位姿 / 包络 ----
    def get_tcp(self) -> np.ndarray:
        """TCP（指尖夹持中心）世界位置，m。"""
        return self._view.get_tcp()

    def get_ee_pose(self) -> np.ndarray:
        """末端 4×4 齐次位姿（tcp site 世界系）。"""
        return self._view.get_ee_pose()

    def get_ee_envelope(self) -> dict:
        """末端 geom 包络（tcp 局部系 AABB）——安全下探/避碰用。"""
        return self._view.get_ee_envelope()

    # ---- B8 reset / 碰撞检查 ----
    def reset(self, key: str = "home") -> None:
        """复位到命名 keyframe（只复位本机器人关节段；API-025）。"""
        self._view.reset(key)

    def contact_pairs(self, *, include_scene: bool = True) -> list[dict]:
        return self._view.contact_pairs(include_scene=include_scene)

    def penetration_report(self, *, include_scene: bool = True) -> dict:
        """穿透报告（API-031）：pairs 每条带 scope 归因（robot/robot_scene/scene）；
        顶层 `worst_robot_m` = 机器人相关对最深穿透（不被场景静止对污染）。"""
        return self._view.penetration_report(include_scene=include_scene)

    def check_self_collision(self, qpos: dict[str, float] | None = None) -> dict:
        """B8：给定位形 → 穿透报告（读无副作用，恢复原状态）。"""
        return self._view.check_self_collision(qpos)

    # ---- B7 重力补偿（ARCH-GRAV-001：必须走 spec+recompile，拒绝改数组路径） ----
    @property
    def body_names(self) -> list[str]:
        """本机器人全部 body 短名（prefix 过滤；gravcomp 可选项全集）。"""
        return self._view.body_names

    def get_gravcomp(self) -> dict[str, float]:
        """body 级 gravcomp 读回值（必要非充分：生效须看 qfrc_gravcomp/沉降）。"""
        return self._view.get_gravcomp()

    def set_gravcomp(self, enabled: bool = True, *,
                     bodies: list[str] | None = None, path: str = "spec") -> dict:
        """运行时开关重力补偿 —— spec 声明 + recompile + 按名状态迁移
        （B14 同一路径；编译后改 m.body_gravcomp 数组静默无效，禁止）。

        返回 {"applied", "path": "spec_recompile", "gravcomp", "bodies",
              "migration": {...}}。
        """
        return self._view.set_gravcomp(enabled, bodies=bodies, path=path)

    # ---- 姿态/速度/质量 可读（R1 判据「姿态可读」公开面；quad 主用） ----
    def get_pose(self) -> dict:
        """本体世界位姿 {"pos":[x,y,z], "quat":[qw,qx,qy,qz]}（协议 quat 序）。"""
        return self._view.get_pose()

    def get_twist(self) -> dict:
        """本体速度 {"lin":[vx,vy,vz], "ang":[wx,wy,wz]}（freejoint 段直读）。"""
        return self._view.get_twist()

    @property
    def mass(self) -> float:
        """本体总质量 kg（悬停前馈 mg/4 数据源；quad≈0.82）。"""
        return self._view.mass

    # ---- G6 控制 ----
    def set_ctrl(self, values: dict[str, float]) -> None:
        """按语义名寻址 + ctrlrange 自动 clamp（不裸切 ctrl 数组）。"""
        self._view.set_ctrl(values)

    def get_ctrl(self) -> dict[str, float]:
        return self._view.get_ctrl()

    def get_joint_positions(self) -> dict[str, float]:
        return self._view.get_joint_positions()

    # ---- B10 任务层原语（L4 tasks/primitives.py；本类只做门面转发） ----
    def fk(self, qpos: dict | None = None, *, frame: str = "tcp") -> dict:
        """B10 正运动学（默认 frame="tcp" 指尖夹持中心；"palm" 显式）。"""
        from .tasks.primitives import fk
        return fk(self, qpos, frame=frame)

    def ik(self, target, *, frame: str = "tcp", quat: list | None = None,
           q0: dict | None = None, max_iters: int = 100,
           pos_tol: float = 1e-4, rot_tol: float = 1e-3,
           damping: float = 0.05, max_step: float = 0.25) -> dict:
        """B10 数值 IK（限位感知 + SVD 截断 + 限速；默认 frame="tcp"）。"""
        from .tasks.primitives import ik
        return ik(self, target, frame=frame, quat=quat, q0=q0,
                  max_iters=max_iters, pos_tol=pos_tol, rot_tol=rot_tol,
                  damping=damping, max_step=max_step)

    def servo_to_pose(self, target, *, frame: str = "tcp", tol: float = 0.002,
                      timeout: float = 3.0, quat: list | None = None,
                      max_iters: int | None = None, damping: float = 0.05,
                      max_step: float = 0.25, step_every: int = 1) -> dict:
        """B10 闭环到位（tol=2mm / timeout=3s 默认）。"""
        from .tasks.primitives import servo_to_pose
        return servo_to_pose(self._sim, self, target, frame=frame, tol=tol,
                             timeout=timeout, quat=quat, max_iters=max_iters,
                             damping=damping, max_step=max_step,
                             step_every=step_every)

    def safe_descend(self, target, *, frame: str = "tcp", samples: int = 61,
                     max_iters: int = 40, pos_tol: float = 2e-3) -> dict:
        """B10 安全下探（内置 61 采样扫掠碰撞检查；被挡时回退到最深无碰撞位形）。"""
        from .tasks.primitives import safe_descend
        return safe_descend(self, target, frame=frame, samples=samples,
                            max_iters=max_iters, pos_tol=pos_tol)

    def wait_until_reached(self, target=None, *, frame: str = "tcp",
                           tol: float = 0.01, timeout: float = 3.0,
                           measure=None, poll: int = 1) -> dict:
        """B10 到位判定（API-016）：轮询到 TCP 距 target ≤ tol 或超时。

        measure 给定则对任意量测（臂/车/无人机共用）。
        """
        from .tasks.primitives import wait_until_reached
        return wait_until_reached(self._sim, target, robot=self, frame=frame,
                                  tol=tol, timeout=timeout, measure=measure,
                                  poll=poll)
