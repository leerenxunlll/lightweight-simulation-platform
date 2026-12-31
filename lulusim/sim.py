# -*- coding: utf-8 -*-
"""Sim：L5 用户门面（会话调度；草案 docs/l5-api-draft.md 待架构师逐条批）。

已获批口径（高见远 2026-12-30 批复①）：
  - engine="auto" 路由确定性且可查询（backends.route_backend R1–R3；
    sim.engine_name 运行后可查实际引擎）；
  - seed=None = 固定默认种子 0（开箱即确定性，无「None=随机」歧义）；
  - record/out_dir 统一入口（G5），消费面与钱端方 b10 会签。
"""
from __future__ import annotations

from pathlib import Path

from .backends import get_backend, route_backend
from .core.snapshot import build_scene_msg
from .core.types import CapabilityError, Command, Scene, State
from .record import SimrecWriter, make_meta

__version__ = "0.1.0b0"

DEFAULT_SEED = 0


class Sim:
    """仿真会话：scene + 后端 + （可选）录制。

    sim = Sim(scene)                     # auto 路由
    sim = Sim(scene, engine="mujoco")    # 显式指定
    sim.step(100); st = sim.read_state()
    sim.run(seconds=5, record="run.simrec")
    """

    def __init__(self, scene: Scene, *, engine: str = "auto",
                 seed: int | None = None, task_id: str | None = None,
                 out_dir: str | Path = ".",
                 hw_errors: dict | None = None):
        self.scene = scene
        self.seed = DEFAULT_SEED if seed is None else int(seed)
        self.task_id = task_id
        self.out_dir = Path(out_dir)
        self.engine_name = route_backend(scene, engine)   # 可查询（批复①a）
        self._backend = get_backend(self.engine_name)
        # HW-a 三形之一（构造注入）：hw_errors=None/OFF → 后端 X6 短路，
        # 注入链整段不存在（构建路径与 V1 逐位同，G0）。校验在各后端。
        self._handle = self._backend.load_scene(scene, hw_errors=hw_errors)
        self._scene_id: str | None = None
        self._writer: SimrecWriter | None = None

    # ---- 属性（物理约定可查询） ----
    @property
    def capabilities(self):
        return self._backend.capabilities

    @property
    def revision(self) -> int:
        """当前场景内容版本（协议 §2.1：每次场景变更 +1；live 服务据此重发 scene）。"""
        return int(self._handle.revision)

    @property
    def time(self) -> float:
        return float(self.read_state().sim_time)

    @property
    def effective_option(self) -> dict | None:
        """G1 批复②：合并后的生效求解参数可查询（MuJoCo 侧）。"""
        return getattr(self._handle.impl, "effective_option", None)

    # ---- 步进/状态 ----
    def step(self, n: int = 1) -> None:
        self._backend.step(self._handle, n)
        if self._writer is not None:
            self._writer.write_state(self.snapshot())   # 确定性流（无墙钟字段）

    def read_state(self) -> State:
        return self._backend.read_state(self._handle)

    def read_sensor(self, name: str):
        st = self.read_state()
        if name not in st.sensors:
            from .core.types import NameNotFoundError
            raise NameNotFoundError("sensor", name, list(st.sensors))
        return st.sensors[name]

    def command(self, target: str, kind: str, **values) -> None:
        self._backend.write_command(self._handle, Command(target, kind, values))

    def snapshot(self) -> dict:
        """当前 state 消息（协议 §2.2 dict）。

        确定性口径（苏算子 a6 对接②）：engine_tick_ms 是墙钟诊断字段，
        **默认剔除**（确定性哈希白名单不含墙钟）；需要性能面板数据时
        include_tick_ms=True 显式取。
        """
        msg = self._backend.snapshot(self._handle)
        # 协议 §2.2 engine_tick_ms 为可选字段：确定性流中省略（而非置 null），
        # 消费端按缺省处理；双引擎 schema 一致。
        msg.pop("engine_tick_ms", None)
        return msg

    def snapshot_with_diagnostics(self) -> dict:
        """含 engine_tick_ms 的 state 消息（GUI 性能面板用；不进确定性哈希）。"""
        return self._backend.snapshot(self._handle)

    def scene_message(self) -> dict:
        """scene 消息（协议 §2.1 v1.0-frozen 字段，不加非协议键）。

        生效求解参数（G1）不进 scene 消息（不动冻结协议）——走 .simrec meta
        的 `effective_option` 或 sim.effective_option 属性查询。

        assets（协议 §2.1 已有字段）：`[{"asset_id","license","license_url",
        "meshes":[{"name","url","triangles"}]}]`——由后端 scene_assets() 提供
        （MuJoCo 侧从编译后模型 mesh 表导出，name == geom.mesh 带命名空间前缀）。
        """
        bodies = self._backend.scene_bodies(self._handle)
        ql, vl = self._backend.layouts(self._handle)
        fn = getattr(type(self._backend), "scene_assets", None)
        assets = fn(self._backend, self._handle) if fn is not None else []
        msg = build_scene_msg(
            self.scene, engine=self.engine_name, bodies=bodies,
            qpos_layout=ql, qvel_layout=vl,
            revision=self._handle.revision, scene_id=self._scene_id,
            assets=assets)
        self._scene_id = msg["scene_id"]
        return msg

    @property
    def engine_version(self) -> str:
        """引擎版本（由 backend 暴露——L2–L5 不 import 引擎，纪律单测校验）。"""
        return str(getattr(self._backend, "engine_version", ""))

    def scene_meta(self) -> dict:
        """scene 侧平台元信息（.simrec meta 扩展位；G1 批复②落点）。"""
        m = {"effective_option": self.effective_option,
             "option_log": list(getattr(self._handle.impl, "option_log", []) or [])}
        return m

    # ---- B11 / API-021a sanity 阈值（可配置可查询，三方会签承诺） ----
    @property
    def sanity_thresholds(self) -> dict:
        """当前生效 sanity 阈值（程序化可读）：
        `{"enabled","disp_m","speed_mps","bounds","bounds_explicit",
           "bounds_margin_m","headroom_m"}`；`bounds` 已解析为
        `[xmin,xmax,ymin,ymax,zmin,zmax]`（场景自动推导 + 外扩，或显式给定）。
        """
        fn = getattr(type(self._backend), "sanity_thresholds", None)
        if fn is None:
            return {}
        return fn(self._backend, self._handle)

    def set_sanity_thresholds(self, **changes) -> dict:
        """运行时改 sanity 阈值（未知名 → NameNotFoundError 带可用键列表）。

        可改键：enabled / disp_m / speed_mps / bounds / bounds_margin_m / headroom_m。
        `bounds=None` 恢复「按场景声明自动推导」；返回新生效 dict（可断言）。
        """
        from .core import sanity as _sanity
        impl = self._handle.impl
        cur = getattr(impl, "sanity_thresh_obj", None) or self.scene.sanity
        new_th = _sanity.apply_changes(cur, changes)
        resolved = _sanity.effective_thresholds(self.scene, new_th)
        impl.sanity_thresh_obj = new_th
        fn = getattr(type(self._backend), "set_sanity_thresholds", None)
        if fn is not None:
            fn(self._backend, self._handle, resolved)
        else:
            impl.sanity = resolved
        return resolved

    # ---- HW-a 拟真开关：查询/运行时改（可查可调家族第三形，同 sanity 先例） ----
    @property
    def hw_errors(self) -> dict:
        """当前生效 hw_errors **展开后终值**（苏稿 §8④：含 track 覆盖终值、
        by_actuator 逐执行器展开——「学生查到的必须是终值」）。

        返回 {"filter_tau_s": float|None, "filter_tau_s_by_actuator": {全名:τ},
        "filter_tau_s_track": float|None}；None=键缺省（OFF）。
        """
        fn = getattr(type(self._backend), "hw_errors", None)
        if fn is None:
            return {}
        return fn(self._backend, self._handle)

    def set_hw_errors(self, **changes) -> dict:
        """运行时改 hw_errors（未开通键/未知键 → HwErrorConfigError 列可用键）。

        生效分层（CTO §8.2，本批已裁）：首设/清除（None↔数值）= dyntype
        增减 = 编译期属性变化 → 走 recompile 唯一迁移路（set_gravcomp 同
        路径，migrate 按名迁 act）；纯改 τ 值 = dynprm 热更下 tick 生效，
        不重置既有 act（滤波器从当前状态按新 τ 续演化）。禁止顺手 act:=ctrl。
        """
        fn = getattr(type(self._backend), "set_hw_errors", None)
        if fn is None:
            raise CapabilityError(
                f"后端 {self.engine_name!r} 未实现 hw_errors（V2-a 支持"
                " mujoco/simplecore 双引擎）")
        return fn(self._backend, self._handle, changes)

    # ---- L5 机器人门面（M1b b1：场景放机器人后的控制/查询入口） ----
    def robot(self, name: str):
        """按场景名取机器人门面对象（B6/B8/B9/G2/G6）。

        sim.robot("arm").get_tcp() / .reset("home") / .set_ctrl({...})
        查无名 → NameNotFoundError 带可用机器人名列表。
        """
        from .robot import Robot
        return Robot(self, name)

    # ---- 录制（G5 统一入口；签名待钱端方 b10 会签） ----
    def start_record(self, path: str | Path, *, task_id: str | None = None) -> Path:
        p = Path(path)
        if not p.is_absolute():
            p = self.out_dir / p
        meta = make_meta(platform_version=__version__, engine=self.engine_name,
                         engine_version=self.engine_version, seed=self.seed,
                         task_id=task_id or self.task_id)
        meta.update(self.scene_meta())
        self._writer = SimrecWriter(p, self.scene_message(), meta)
        return p

    def stop_record(self) -> Path | None:
        if self._writer is None:
            return None
        p = self._writer.close()
        self._writer = None
        return p

    def run(self, seconds: float, *, record: str | Path | None = None,
            hz: float = 60.0) -> Path | None:
        """步进 seconds 仿真秒；record 给定则按 hz 渲染节拍落 .simrec。

        物理步长与渲染节拍解耦：每 round(1/hz/dt) 物理步写一帧 state。
        dt 从后端读（MuJoCo=opt.timestep；SimpleCore=WorldConfig.dt）。
        """
        if record is not None:
            self.start_record(record)
        dt = self._backend_dt()
        n_total = int(round(seconds / dt))
        stride = max(1, int(round(1.0 / hz / dt)))
        done = 0
        while done < n_total:
            k = min(stride, n_total - done)
            self.step(k)
            done += k
        return self.stop_record() if record is not None else None

    def _backend_dt(self) -> float:
        impl = self._handle.impl
        if self.engine_name == "mujoco":
            return float(impl.model.opt.timestep)
        return float(impl.world.cfg.dt)

    @property
    def physics_dt(self) -> float:
        """物理步长（s）：MuJoCo=model.opt.timestep；SimpleCore=WorldConfig.dt。

        实时推帧（`lulusim.live`）按它把「墙钟 × rate」换算成整数物理步。
        """
        return float(self._backend_dt())

    # ---- A1 实时服务：场景级 reset（新回合） ----
    def reset(self) -> None:
        """**整场景**复位到搭建初始位形 + 仿真时钟归零（新回合）。

        作用域显式声明（L5 草案 §2.6 口径，与 `robot.reset("home")` 严格区分）：
          - `robot.reset("home")` 只复位该机器人关节段，不动场上物体（API-025）；
          - `sim.reset()` 是**场景级**：所有实体回搭建声明位形（含 freejoint 物体）、
            events 清空、`sim_time` 归 0；**`seq` 不归零**（协议 §2.4 的 seq 是
            会话级单调时钟，reset 后继续递增 → 前端丢帧检测不会误报倒退）。
        """
        fn = getattr(type(self._backend), "reset", None)
        if fn is None:
            raise CapabilityError(
                f"后端 {self.engine_name!r} 未实现 reset（缺能力显式报错）")
        fn(self._backend, self._handle)