# -*- coding: utf-8 -*-
"""SimpleCoreBackend：L1 适配层（EngineBackend v1.1-draft 实现）。

职责（高见远批复④）：
  - PlatformScene → World/Track/DiffDriveCar/FreeBody 映射；
  - read_state：qpos/qvel/xfrc 拼序，**xfrc 补 world 槽位（id 0，恒等位姿）**
    ——快照协议 §2.2/§3 硬约束，双引擎最易错位点；
  - write_command：kind="wheels"（差速车）；
  - 缺能力（contact_dynamics/raycast/render_rgb/runtime_edit）显式 CapabilityError。

确定性口径与 spike 一致：固定步长、无墙钟参与物理、噪声 rng 由 seed 显式播种。
noise_hook（b9 苏算子注入点，已批预留）：默认 None；None 路径不做任何额外
状态读写（比特级对偶用例由苏算子 a6 验收）。
"""
from __future__ import annotations

import logging
import math
import time

import numpy as np

from ...core import sanity as _sanity
from ...core.types import (
    CapabilityError, Command, NameNotFoundError, Scene, State,
)
from ..base import Handle
from .car import CarParams, DiffDriveCar
from .sensor import GraySensorArray
from .track import Track
from .world import FreeBody, World, WorldConfig

from ...core.types import Capabilities

_CAPS = Capabilities(
    kinematics=True, gravity=True, planar_friction=True,
    contact_dynamics=False, raycast=False, render_rgb=False,
    runtime_edit=False,                # M1a 声明 False（批复③：缺能力显式报错）
)

_LOG = logging.getLogger("lulusim.sanity")
_HWLOG = logging.getLogger("lulusim.hw_errors")   # HW-a（与 mujoco 后端同名 logger，苏 X4 日志面 what= 对齐）


class _Session:
    """后端私有实现对象（Handle.impl；上层不得触碰）。"""

    def __init__(self, scene: Scene):
        self.scene = scene
        tracks = [e for e in scene.entities if e.kind == "track"]
        if len(tracks) > 1:
            raise ValueError("SimpleCore M1a 仅支持单赛道")
        track_e = tracks[0] if tracks else None
        self.track = Track(**(track_e.params if track_e else {}))
        self.track_entity = track_e
        self.world = World(self.track, WorldConfig())
        self.cars: dict[str, DiffDriveCar] = {}
        self.bodies: dict[str, FreeBody] = {}
        self.gray: dict[str, tuple[GraySensorArray, DiffDriveCar, int]] = {}
        # 稳定 id 表（协议 §0.5）：world=0，实体按 scene 声明序
        self.body_order: list[tuple[int, str]] = [(0, "world")]
        for e in scene.entities:
            if e.kind == "track":
                continue               # 赛道是地面图案，不是刚体
            if e.kind == "car":
                p = CarParams(**{k: v for k, v in e.params.items()
                                 if k in CarParams.__dataclass_fields__})
                yaw = math.atan2(2 * (e.pose.quat[0] * e.pose.quat[3]),
                                 1 - 2 * e.pose.quat[3] ** 2)
                car = self.world.add_car(DiffDriveCar(
                    p, x=e.pose.pos[0], y=e.pose.pos[1], theta=yaw))
                self.cars[e.name] = car
                self.body_order.append((e.id, e.name))
            elif e.kind == "object":
                r = e.geom.size[0] if e.geom else 0.02
                b = self.world.add_body(FreeBody(
                    x=e.pose.pos[0], y=e.pose.pos[1], z=e.pose.pos[2], radius=r))
                self.bodies[e.name] = b
                self.body_order.append((e.id, e.name))
            elif e.kind in ("ground", "table", "obstacle"):
                self.body_order.append((e.id, e.name))   # 静态刚体，位姿恒声明值
            elif e.kind == "robot":
                raise CapabilityError(
                    f"SimpleCore 不支持资产机器人 {e.asset_id!r}（无关节动力学）；"
                    "请用 engine='mujoco'（接触/关节任务路由 MuJoCoCore）")
            else:
                raise ValueError(f"未知实体 kind={e.kind!r}")
        # 灰度传感器
        for s in scene.sensors:
            if s.type == "gray":
                if s.owner not in self.cars:
                    raise NameNotFoundError("car（gray 传感器 owner）",
                                            str(s.owner), list(self.cars))
                n = int(s.params.get("n", 5))
                arr = GraySensorArray(self.track, n=n,
                                      noise_std=float(s.params.get("noise_std", 0.0)),
                                      seed=int(s.params.get("seed", 0)))
                self.gray[s.name] = (arr, self.cars[s.owner], n)
            elif s.type in ("camera", "touch", "framepos"):
                raise CapabilityError(
                    f"SimpleCore 不支持传感器 {s.type!r}（需渲染/接触，路由 MuJoCoCore）")
        self.static_poses = {e.name: e.pose for e in scene.entities
                             if e.kind in ("ground", "table", "obstacle")}
        self.seq = 0
        self.events: list[dict] = []
        self.noise_hook = None           # b9 注入点（苏算子会签后启用）
        self.sanity: dict | None = None  # B11/API-021a 生效阈值（可查）
        # A1 reset 基准：搭建初始状态按名快照（车/自由体/时钟）
        self.initial_state = {
            "cars": {n: (c.x, c.y, c.theta, c.wl, c.wr, c._cmd)
                     for n, c in self.cars.items()},
            "bodies": {n: (b.x, b.y, b.z, b.vx, b.vy, b.vz)
                       for n, b in self.bodies.items()},
            "track": self.track,
        }

    # ---- 状态拼序 ----
    def qpos_layout(self) -> list[str]:
        lay: list[str] = []
        for _, name in self.body_order:
            if name in self.cars:
                lay += [f"{name}_x", f"{name}_y", f"{name}_yaw"]
            elif name in self.bodies:
                lay += [f"{name}_x", f"{name}_y", f"{name}_z"]
        return lay

    def qvel_layout(self) -> list[str]:
        lay: list[str] = []
        for _, name in self.body_order:
            if name in self.cars:
                lay += [f"{name}_v", f"{name}_wz", f"{name}_wl", f"{name}_wr"]
            elif name in self.bodies:
                lay += [f"{name}_vx", f"{name}_vy", f"{name}_vz"]
        return lay

    def read_state(self) -> State:
        qpos: list[float] = []
        qvel: list[float] = []
        xfrc = np.zeros((len(self.body_order), 7))
        xfrc[:, 3] = 1.0                 # 全单位四元数；world 行恒 [0,0,0,1,0,0,0]
        for i, (_, name) in enumerate(self.body_order):
            if name in self.cars:
                c = self.cars[name]
                qpos += [c.x, c.y, c.theta]
                qvel += [c.speed, (c.wr - c.wl) * c.p.wheel_radius / c.p.wheel_base,
                         c.wl, c.wr]
                xfrc[i, :3] = (c.x, c.y, 0.0)
                xfrc[i, 3] = math.cos(c.theta / 2)
                xfrc[i, 6] = math.sin(c.theta / 2)
            elif name in self.bodies:
                b = self.bodies[name]
                qpos += [b.x, b.y, b.z]
                qvel += [b.vx, b.vy, b.vz]
                xfrc[i, :3] = (b.x, b.y, b.z)
            elif name in self.static_poses:
                xfrc[i] = self.static_poses[name].as_list()
        sensors: dict = {}
        for sname, (arr, car, n) in self.gray.items():
            sensors[sname] = arr.read(car.sensor_positions(n)).tolist()
        ctrl: list[float] = []
        for _, name in self.body_order:
            if name in self.cars:
                cmd = self.cars[name]._cmd
                ctrl += [cmd[0] if cmd else 0.0, cmd[1] if cmd else 0.0]
        ev, self.events = self.events, []
        return State(sim_time=self.world.time,
                     qpos=np.array(qpos), qvel=np.array(qvel), xfrc=xfrc,
                     ctrl=np.array(ctrl), sensors=sensors, events=ev)


class SimpleCoreBackend:
    """EngineBackend 实现（SimpleCore）。"""

    name = "simplecore"
    capabilities = _CAPS
    engine_version = "simplecore-0.1.0b0"   # 自研内核无上游版本；给内核口径串

    def __init__(self):
        self._sessions = 0

    def load_scene(self, scene: Scene, *,
                   hw_errors: dict | None = None) -> Handle:
        self._sessions += 1
        sess = _Session(scene)
        sess.sanity = _sanity.effective_thresholds(scene, scene.sanity)
        # HW-a track 面（X6 短路：OFF 态**不碰 CarParams.tau**——内建 0.08
        # 原样保留，构建路径与 V1 逐位同，G0 依据）。ON 态 = 设定即覆盖
        # （苏稿 §8④ 非级联非叠加；car.py:66-67 已是精确指数式不碰公式）。
        from ...noise import hwchain as _hwc
        eff = _hwc.validate_hw_errors(hw_errors)
        sess.hw_eff = eff
        if not _hwc.is_off(eff):
            tau = eff["filter_tau_s"]
            if tau == 0.0:                 # R3：track τ=0=理想电机档≠关闭档
                _HWLOG.warning(
                    "[hw-a] track filter_tau_s=0：覆盖内建 tau 为 0 = 理想电机"
                    "（显式改基线），不是「关闭」——关闭请传 hw_errors=None")
            for name, car in sess.cars.items():
                car.p.tau = _hwc.track_effective_tau(
                    hw_on=True, override_tau=tau, built_in_tau=car.p.tau)
            sess.hw_track_tau = tau
            sess.option_log = getattr(sess, "option_log", [])
            sess.option_log.append(
                f"hw_errors(filter) ctor track: CarParams.tau→{tau:g}（覆盖制）")
        return Handle(backend=self.name, session_id=self._sessions,
                      revision=1, impl=sess)

    # ---- HW-a 拟真开关（track 面=CarParams.tau 覆盖制，非级联 §8④） ----
    def hw_errors(self, h: Handle) -> dict:
        """查询回显**覆盖后终值**（§8④：学生查到的必须是生效值）。"""
        h.check_valid()
        sess = h.impl
        eff = getattr(sess, "hw_eff", None) or {}
        tau = eff.get("filter_tau_s")
        # 查询面=实际车对象的 p.tau（覆盖终值，防账实两张皮）
        live = {n: float(c.p.tau) for n, c in sess.cars.items()}
        return {"filter_tau_s": tau,
                "filter_tau_s_by_actuator": {},
                "filter_tau_s_track": (min(live.values()) if live else None),
                "track_tau_by_car": live}

    def set_hw_errors(self, h: Handle, changes: dict) -> dict:
        """运行时改 track τ（SimpleCore 无编译期概念：dyntype 分层在
        MuJoCo 侧；本侧覆盖 `car.p.tau` 即时生效，非级联——下一 tick 的
        指数式 car.py:66-67 直接按新 τ 演化）。None/清除=回内建 0.08
        （C7 对偶：track 的「关」=恢复模型面默认，非置 0——置 0 是理想
        电机档 R3，两者语义分开）。"""
        h.check_valid()
        sess = h.impl
        from ...noise import hwchain as _hwc
        merged = {**(getattr(sess, "hw_eff", None) or {}), **changes}
        merged = {k: v for k, v in merged.items()
                  if v is not None and v != {}}
        eff = _hwc.validate_hw_errors(merged or None)
        if not _hwc.is_off(eff):
            tau = eff["filter_tau_s"]
            if tau == 0.0:
                _HWLOG.warning(
                    "[hw-a] track filter_tau_s=0：覆盖为 0 = 理想电机（显式"
                    "改基线），不是「关闭」——关闭请 set_hw_errors(filter_tau_s=None)")
            for c in sess.cars.values():
                c.p.tau = tau
            sess.hw_eff = eff
        else:
            # 清除：恢复各车内建默认（从类字段取，不存脏值）
            default = CarParams().tau
            for c in sess.cars.values():
                c.p.tau = default
            sess.hw_eff = eff
        return self.hw_errors(h)

    # ---- B11 / API-021a sanity 阈值（与 MuJoCo 后端同接口） ----
    def sanity_thresholds(self, h: Handle) -> dict:
        h.check_valid()
        return dict(h.impl.sanity or {})

    def set_sanity_thresholds(self, h: Handle, thresholds: dict) -> None:
        h.check_valid()
        h.impl.sanity = dict(thresholds)

    # ---- A1 实时服务：场景级 reset（新回合；seq 不归零） ----
    def reset(self, h: Handle) -> None:
        """整场景复位到搭建初始位形 + 时钟归零（车/自由体重置、轮速清零、
        灰度噪声 rng 回到初始种子、events 清空）。**seq 保留并 +1**（协议 §2.4）。

        实现：把 world 里的 car/FreeBody 对象**逐字段回写**（不重建对象——
        gray 传感器持有 car 引用，重建会指向旧对象）。
        """
        h.check_valid()
        sess: _Session = h.impl
        init = sess.initial_state
        for n, tup in init["cars"].items():
            c = sess.cars[n]
            c.x, c.y, c.theta, c.wl, c.wr, c._cmd = tup
        for n, tup in init["bodies"].items():
            b = sess.bodies[n]
            b.x, b.y, b.z, b.vx, b.vy, b.vz = tup
        sess.world.time = 0.0
        sess.world.out_of_bounds = False
        for arr, _car, _n in sess.gray.values():
            arr.reset()
        sess.events = []
        sess.tick_ms = None
        sess.seq += 1

    def step(self, h: Handle, n: int = 1) -> None:
        h.check_valid()
        sess: _Session = h.impl
        th = sess.sanity
        if th is None:
            th = _sanity.effective_thresholds(sess.scene, sess.scene.sanity)
            sess.sanity = th
        # B11 / API-021a：与 MuJoCo 后端同一判定（core.sanity），逐物理步监测
        # 自由体（FreeBody）三类越界；seq 语义对齐 = 已执行物理步数（每步 +1）。
        # 小车（运动学）不参与位移/速度 sanity（车速≈0.3m/s 量级，越界由 track
        # out_of_bounds 判定）；仅当显式 bounds 给定时才检查其位置。
        for _ in range(n):
            prev = {name: (b.x, b.y, b.z) for name, b in sess.bodies.items()}
            t0 = time.perf_counter()
            sess.world.step(1)
            sess.tick_ms = (time.perf_counter() - t0) * 1000.0
            sess.seq += 1
            for name, b in sess.bodies.items():
                payload = _sanity.evaluate(
                    body=name, pos=(b.x, b.y, b.z), prev_pos=prev[name],
                    vel=(b.vx, b.vy, b.vz), thresholds=th)
                if payload is not None:
                    sess.events.append({
                        "seq": sess.seq, "sim_time": float(sess.world.time),
                        "kind": "solver_warning", "payload": payload,
                    })
                    _LOG.warning(_sanity.format_warning(
                        seq=sess.seq, sim_time=float(sess.world.time),
                        payload=payload))

    def read_state(self, h: Handle) -> State:
        h.check_valid()
        st = h.impl.read_state()
        st.engine_tick_ms = getattr(h.impl, "tick_ms", None)
        return st

    def write_command(self, h: Handle, cmd: Command) -> None:
        h.check_valid()
        sess: _Session = h.impl
        if cmd.kind != "wheels":
            raise CapabilityError(
                f"SimpleCore 仅支持 kind='wheels' 指令，收到 {cmd.kind!r}")
        if cmd.target not in sess.cars:
            raise NameNotFoundError("car", cmd.target, list(sess.cars))
        car = sess.cars[cmd.target]
        car.set_wheel_speeds(cmd.values.get("wl"), cmd.values.get("wr"))

    def raycast(self, h: Handle, origin, direction):
        raise CapabilityError("SimpleCore 无 raycast 能力（二期；路由 MuJoCoCore）")

    def render_rgb(self, h: Handle, camera: str):
        raise CapabilityError("SimpleCore 无 render_rgb 能力（路由 MuJoCoCore）")

    def edit_scene(self, h: Handle, ops):
        raise CapabilityError(
            "SimpleCore M1a 未实现 runtime_edit（capabilities.runtime_edit=False）；"
            "运行时场景编辑请用 MuJoCoCore（B14）")

    def scene_bodies(self, h: Handle) -> list[dict]:
        """协议 scene.bodies 表（含 world id 0；声明序与 xfrc 行序一致）。"""
        h.check_valid()
        sess: _Session = h.impl
        out = [{"id": 0, "name": "world", "parent": None, "geoms": [], "joint": None}]
        for eid, name in sess.body_order[1:]:
            ent = sess.scene.get(name)
            geoms = []
            if ent.geom is not None:
                geoms.append({"kind": ent.geom.shape,
                              "size": list(ent.geom.size),
                              "pos": [0, 0, 0], "quat": [1, 0, 0, 0],
                              "rgba": list(ent.geom.rgba), "mesh": None})
            out.append({"id": eid, "name": name, "parent": 0,
                        "geoms": geoms, "joint": None})
        return out

    def layouts(self, h: Handle) -> tuple[list[str], list[str]]:
        h.check_valid()
        return h.impl.qpos_layout(), h.impl.qvel_layout()

    def snapshot(self, h: Handle) -> dict:
        """快照协议 v1.0-frozen state 消息（scene 消息由 record 层拼装）。"""
        h.check_valid()
        sess: _Session = h.impl
        st = sess.read_state()
        return {
            "type": "state",
            "seq": sess.seq,
            "sim_time": st.sim_time,
            "qpos": st.qpos.tolist(),
            "qvel": st.qvel.tolist(),
            "xfrc": st.xfrc.ravel().tolist(),
            "sensors": st.sensors,
            "ctrl": st.ctrl.tolist(),
            "engine_tick_ms": getattr(sess, "tick_ms", None),
            "events": st.events,
        }