# -*- coding: utf-8 -*-
"""L2 平台自有类型（引擎无关）。L3–L5 只依赖本模块，不 import 任何引擎。

坐标/数值规范 = ARCH-SNAP-001 v1.0-frozen §0：
  SI 单位、右手系 z-up、四元数 [qw,qx,qy,qz]、禁欧拉角进协议。
用户 API 的 Pose 允许 yaw 便捷构造（仅平面场景），内部立即转 quat。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence

import numpy as np


# ---------------------------------------------------------------- 位姿
@dataclass(frozen=True)
class Pose:
    """刚体位姿：pos (x,y,z) 米 + quat (qw,qx,qy,qz)。

    Pose(x, y, z, yaw=...) 仅用于平面朝向便捷构造；协议层无欧拉角。
    """
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    quat: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0)

    def __init__(self, pos: Sequence[float] = (0.0, 0.0, 0.0),
                 quat: Sequence[float] | None = None, *, yaw: float | None = None):
        if len(pos) != 3:
            raise ValueError(f"pos 须为 3 元 (x,y,z)，收到 {pos!r}")
        if quat is not None and yaw is not None:
            raise ValueError("quat 与 yaw 不可同时指定")
        if quat is None:
            if yaw is None:
                q = (1.0, 0.0, 0.0, 0.0)
            else:
                q = (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
        else:
            if len(quat) != 4:
                raise ValueError(f"quat 须为 4 元 [qw,qx,qy,qz]，收到 {quat!r}")
            q = tuple(float(v) for v in quat)
            n = math.sqrt(sum(v * v for v in q))
            if n < 1e-12:
                raise ValueError("quat 模长为零")
            q = tuple(v / n for v in q)
        object.__setattr__(self, "pos", tuple(float(v) for v in pos))
        object.__setattr__(self, "quat", q)

    def as_list(self) -> list[float]:
        """[x,y,z,qw,qx,qy,qz]（xfrc 槽位格式）。"""
        return [*self.pos, *self.quat]


# ---------------------------------------------------------------- 能力声明
@dataclass(frozen=True)
class Capabilities:
    """内核能力声明：任务路由据此选后端；缺能力显式提示，不静默假结果。"""
    kinematics: bool = True
    gravity: bool = True
    planar_friction: bool = True
    contact_dynamics: bool = False
    raycast: bool = False
    render_rgb: bool = False
    runtime_edit: bool = False       # B14：运行时场景编辑（spec 缓存+状态迁移）


# ---------------------------------------------------------------- 场景模型
# 形状感知的 size 元素数（API-032 校验表；语义 = GeomSpec docstring，
# 与 MuJoCo 引擎 size[3] 的映射由后端 _geom_size 封装）
_SHAPE_SIZE_N = {"box": 3, "sphere": 1, "cylinder": 2, "capsule": 2, "plane": 2}
_SHAPE_SIZE_HINT = {"box": "(hx,hy,hz) 半宽", "sphere": "(r,) 半径（也收标量 r）",
                    "cylinder": "(r, half_height)", "capsule": "(r, half_length)",
                    "plane": "(hx,hy) 视觉半宽"}


@dataclass
class GeomSpec:
    """参数化几何（G4：语义化构造器落到统一几何描述，用户不碰引擎枚举）。

    shape 与 size 语义（SI）：
      box:      size=(hx,hy,hz) 半宽
      sphere:   size=(r,)
      cylinder: size=(r, half_height)
      capsule:  size=(r, half_length)
      plane:    size=(hx,hy) 视觉半宽（碰撞无限平面；仅地面用）
    **构造即校验**（API-032）：shape 未知名 / size 元素数不符 / 非正值 →
    ValueError（sphere 三元组=后两维会被引擎静默丢弃，比报错更危险，显式拒绝；
    sphere 额外收标量 r——球体第一直觉写法）。
    """
    shape: Literal["box", "sphere", "cylinder", "capsule", "plane"]
    size: tuple[float, ...]
    rgba: tuple[float, float, float, float] = (0.7, 0.7, 0.7, 1.0)
    friction: tuple[float, float, float] = (0.8, 0.05, 0.01)

    def __post_init__(self):
        if self.shape not in _SHAPE_SIZE_N:
            raise ValueError(f"未知 shape {self.shape!r}；可用："
                             f"{sorted(_SHAPE_SIZE_N)}")
        n = _SHAPE_SIZE_N[self.shape]
        sz = self.size
        if isinstance(sz, (int, float)) and not isinstance(sz, bool):
            sz = (float(sz),) if n == 1 else None
            if sz is None:
                raise ValueError(f"{self.shape} size 须为 {n} 元 "
                                 f"{_SHAPE_SIZE_HINT[self.shape]}，"
                                 f"收到标量 {self.size!r}")
        else:
            try:
                sz = tuple(float(v) for v in sz)
            except (TypeError, ValueError):
                raise ValueError(f"{self.shape} size 须为 {n} 元 "
                                 f"{_SHAPE_SIZE_HINT[self.shape]}，"
                                 f"收到 {self.size!r}") from None
        if len(sz) != n:
            extra = ("（sphere 只取 size[0]，后两维引擎静默丢弃——不会变椭球，"
                     "故显式拒绝）" if self.shape == "sphere" and len(sz) > n
                     else "")
            raise ValueError(f"{self.shape} size 须为 {n} 元 "
                             f"{_SHAPE_SIZE_HINT[self.shape]}，"
                             f"收到 {self.size!r}{extra}")
        if any(v <= 0 for v in sz):
            raise ValueError(f"{self.shape} size 元素须 >0，收到 {self.size!r}")
        self.size = sz


@dataclass
class Entity:
    """场景实体（平台自有模型；后端负责翻译成引擎格式）。

    kind:
      ground   静态地面（plane）
      table    静态桌（box 台面 + 可选四腿；M1a 先台面单体）
      obstacle 静态障碍（cylinder/box）
      object   自由物体（freejoint，mass 必填）
      robot    资产机器人（asset_id + 命名空间 name）
      car      SimpleCore 差速小车（运动学）
      track    SimpleCore 赛道（地面图案函数）
    id 由 Scene 分配，只增不重排（快照协议 §0.5 body id 稳定性）。
    """
    kind: str
    name: str
    id: int = -1
    pose: Pose = field(default_factory=Pose)
    geom: GeomSpec | None = None
    mass: float | None = None
    asset_id: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    sensors: list["SensorSpec"] = field(default_factory=list)
    on: str | None = None            # add_object(on=...) 自动贴面目标（G4）


@dataclass
class SensorSpec:
    """传感器声明（挂场景或 robot；type 决定实现，读统一带量纲）。

    type:
      camera   离屏 RGB（params: width/height/fovy/pos/quat 或 mount）
      touch    接触合力 N（挂可动 body；weld-to-world 恒 0 的坑由后端校验）
      framepos site 世界位置 m（params: site）
      gray     SimpleCore 灰度排（params: n/spacing/offset/noise_std/seed）
      joints   关节状态直读（robot 内置，无需显式挂）
    """
    type: str
    name: str
    owner: str | None = None         # robot/object 名；None=场景级
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class SolverOptions:
    """场景求解参数（G1：attach 不继承子模型 option——合并策略显式化）。

    None = 未指定（用引擎默认或采纳子资产值）。
    """
    timestep: float | None = None
    integrator: str | None = None            # "euler"|"implicitfast"|"rk4"
    noslip_iterations: int | None = None
    impratio: float | None = None
    cone: str | None = None                  # "pyramidal"|"elliptic"
    iterations: int | None = None
    ls_iterations: int | None = None


@dataclass
class SanityThresholds:
    """B11 / API-021a sanity 阈值（**可配置可查询**；`Scene(sanity=...)` 设定，
    `sim.sanity_thresholds` 查询，`sim.set_sanity_thresholds(...)` 运行时可改）。

    自由体（freejoint body）逐物理步监测三类越界：
      - `disp_m`：单步位移 > 阈值（默认 1.0m，疑似接触穿透/数值爆炸）
      - `speed_mps`：速度 > 阈值（默认 50.0m/s，同族）
      - `bounds`：位置越出场景物理合理界（自由体位置超界/高度超界，API-021a）
    触发 → events `kind="solver_warning"`（payload 带 `threshold` 双值可程序化读）
    + 日志双值并排打印；不中断仿真（契约 B11：绝不静默，用户自行处理）。

    场景界 `bounds = (xmin,xmax,ymin,ymax,zmin,zmax)`（世界系，m）：
      None = **按场景声明自动推导**（地面视觉半宽/桌/障碍/物块/机器人基座 AABB
      并集 → x/y/zmin 外扩 `bounds_margin_m`，zmax 外扩 `headroom_m`（室内层高/
      飞行高度上限，默认 3.0m——防把正常 1m 悬停飞行误判为「高度超界」）；
      见 `core/sanity.py::resolve_bounds`）。
    """
    enabled: bool = True
    disp_m: float = 1.0
    speed_mps: float = 50.0
    bounds: tuple[float, float, float, float, float, float] | None = None
    bounds_margin_m: float = 1.0
    headroom_m: float = 3.0          # 自动推导 zmax 的外扩（室内净空 / 飞行高度上限）

    def __post_init__(self):
        if self.bounds is not None:
            b = tuple(float(v) for v in self.bounds)
            if len(b) != 6:
                raise ValueError(
                    "SanityThresholds.bounds 须为 (xmin,xmax,ymin,ymax,zmin,zmax) 6 元，"
                    f"收到 {self.bounds!r}")
            if not (b[0] < b[1] and b[2] < b[3] and b[4] < b[5]):
                raise ValueError(f"SanityThresholds.bounds 上下界倒置/相等：{b}")
            self.bounds = b
        if not (self.disp_m > 0 and self.speed_mps > 0):
            raise ValueError("SanityThresholds.disp_m / speed_mps 须为正")
        if self.bounds_margin_m < 0:
            raise ValueError("SanityThresholds.bounds_margin_m 须 ≥0")
        if self.headroom_m < 0:
            raise ValueError("SanityThresholds.headroom_m 须 ≥0")

    def as_dict(self) -> dict:
        return {"enabled": bool(self.enabled), "disp_m": float(self.disp_m),
                "speed_mps": float(self.speed_mps),
                "bounds": None if self.bounds is None else [float(v) for v in self.bounds],
                "bounds_margin_m": float(self.bounds_margin_m),
                "headroom_m": float(self.headroom_m)}


class Scene:
    """平台统一场景模型（FR-23 建场地/放机器人/挂传感器/物件摆放）。

    引擎无关：本类只累积声明，编译/求解由后端完成。
    序列化 save/load 在 M1a 后续提交落地（场景=可序列化文件，契约 §1 缺口③）。
    """

    def __init__(self, name: str = "scene", options: SolverOptions | None = None,
                 sanity: SanityThresholds | None = None):
        self.name = name
        self.options = options or SolverOptions()
        self.sanity = sanity or SanityThresholds()   # B11/API-021a 阈值（可查可调）
        self.entities: list[Entity] = []
        self.sensors: list[SensorSpec] = []
        self._next_id = 1                # id 0 保留给 world（协议 §0.5）
        self._names: set[str] = set()

    # ---- 内部 ----
    def _register(self, e: Entity, *, id: int | None = None) -> Entity:
        """登记实体。id 显式给定时保留原 id（场景文件读盘还原，协议 §0.5
        id 只增不重排——读盘不重新编号）。"""
        if e.name in self._names:
            raise ValueError(f"实体名重复：{e.name!r}（场景内名字必须唯一）")
        self._names.add(e.name)
        if id is not None:
            if id < 1:
                raise ValueError(f"实体 id 须为 ≥1 整数（0=world），收到 {id}")
            e.id = int(id)
            self._next_id = max(self._next_id, e.id + 1)
        else:
            e.id = self._next_id
            self._next_id += 1
        self.entities.append(e)
        return e

    def get(self, name: str) -> Entity:
        for e in self.entities:
            if e.name == name:
                return e
        raise KeyError(f"查无实体 {name!r}；可用名：{sorted(self._names)}")

    # ---- G4 语义化构造器（用户不碰 mjtGeom/size 语义坑） ----
    def add_ground(self, name: str = "ground", size: float = 5.0,
                   rgba=(0.55, 0.55, 0.6, 1.0)) -> Entity:
        return self._register(Entity(
            kind="ground", name=name,
            geom=GeomSpec("plane", (size, size), rgba=rgba)))

    def add_table(self, name: str = "table", *, pos=(0.0, 0.0, 0.0),
                  size=(0.30, 0.35, 0.10), top_height: float | None = None,
                  rgba=(0.62, 0.52, 0.4, 1.0)) -> Entity:
        """桌面单体 box。pos 为台面几何中心；top_height 给定时自动求中心 z
        （台面顶 = top_height，body z = top_height - hz）。"""
        hx, hy, hz = size
        p = list(pos)
        if top_height is not None:
            p[2] = top_height - hz
        return self._register(Entity(
            kind="table", name=name, pose=Pose(p),
            geom=GeomSpec("box", (hx, hy, hz), rgba=rgba),
            params={"top_height": (p[2] + hz)}))

    def add_obstacle(self, name: str = "obstacle", *, shape="cylinder",
                     size=(0.06, 0.25), pos=(0.5, 0.5, 0.0),
                     rgba=(0.8, 0.4, 0.2, 1.0)) -> Entity:
        """静态障碍。cylinder: size=(r, half_height)，pos 指底面中心（自动抬升 hz）。"""
        p = list(pos)
        if shape == "cylinder":
            p[2] += size[1]
        elif shape == "box":
            p[2] += size[2]
        return self._register(Entity(
            kind="obstacle", name=name, pose=Pose(p),
            geom=GeomSpec(shape, tuple(size), rgba=rgba)))

    def add_object(self, name: str | None = None, *, shape="box", size=(0.02, 0.02, 0.02),
                   pos=(0.0, 0.0, 0.0), mass: float = 0.06, on: str | None = None,
                   rgba=(0.85, 0.2, 0.2, 1.0), friction=(1.2, 0.05, 0.01)) -> Entity:
        """自由物体（freejoint）。on=table/ground 名 → 自动贴面（G4：
        +1mm 悬空沉降超阈的坑由构造器消除，落位=面顶+半高）。

        name 省略时自动编号 object_1/2/…（MuJoCo 无名 body 编译为 body-1 的
        B9 同族坑：平台侧保证一切实体有名可寻址）。"""
        if name is None:
            k = 1
            while f"object_{k}" in self._names:
                k += 1
            name = f"object_{k}"
        if pos is None:                       # API-029：裸 TypeError → 显式 ValueError
            raise ValueError("pos 不能为 None；省略该参数走默认放置，或传 [x,y,z]")
        # API-032：sphere size 允许标量 r（第一直觉写法），归一为 (r,) 再入
        # GeomSpec——其余形状的标量误用在 GeomSpec.__post_init__ 显式报错
        if isinstance(size, (int, float)) and not isinstance(size, bool):
            size = (float(size),)
        p = list(pos)
        if on is not None:
            target = self.get(on)
            if target.kind == "ground":
                top = 0.0
            elif target.kind in ("table", "obstacle") and target.geom is not None:
                top = target.pose.pos[2] + target.geom.size[-1]
            else:
                raise ValueError(f"on={on!r} 不是可贴面实体（ground/table/obstacle）")
            half = size[0] if shape in ("sphere",) else size[-1]
            p[2] = top + half
        return self._register(Entity(
            kind="object", name=name, pose=Pose(p), mass=mass, on=on,
            geom=GeomSpec(shape, tuple(size), rgba=rgba, friction=friction)))

    def place_robot(self, asset_id: str, name: str, *, pose: Pose | Sequence[float] = (0, 0, 0),
                    option_policy: str = "error") -> Entity:
        """放资产机器人。name 即命名空间（引擎内 prefix = name + "/"，G1）。

        option_policy: 子资产求解参数与场景冲突时 "error"（默认，显式报错）
        | "parent"（场景优先）| "child"（资产优先）。timestep 冲突一律报错。
        """
        if not name or "/" in name:
            raise ValueError(f"robot 名 {name!r} 非法（非空且不含 '/'）")
        if isinstance(pose, Pose):
            pp = pose
        else:
            pp = Pose(pose)
        return self._register(Entity(
            kind="robot", name=name, pose=pp, asset_id=asset_id,
            params={"option_policy": option_policy}))

    def add_car(self, name: str = "car", *, x=0.0, y=0.0, yaw=0.0,
                params: dict | None = None) -> Entity:
        """SimpleCore 差速小车（运动学内核；MuJoCo 侧小车资产 M1b）。"""
        return self._register(Entity(
            kind="car", name=name, pose=Pose((x, y, 0.0), yaw=yaw),
            params=dict(params or {})))

    def add_quad(self, name: str = "drone", *, pos=(0.0, 0.0, 0.0),
                 option_policy: str = "parent") -> Entity:
        """MuJoCo 真动力学四旋翼（V1 D2 quad preset；资产 `quad`，自研 XML 无 mesh）。

        走 place_robot 资产路径（kind="robot"，asset_id="quad"）——执行器/状态
        全在冻结契约面上：
          - 推力：`sim.robot(name).set_ctrl({"t1":N,"t2":N,"t3":N,"t4":N})`
            （site motor，ctrlrange 0..6 N/电机，超限 clamp=G6；悬停 ≈ mg/4 ≈ 2.01 N）；
          - 姿态/位置：freejoint 段 7 维（qpos_layout 命名 `<joint>.x/y/z/qw/qx/qy/qz`）
            + xfrc 行四元数（协议既有字段）；
          - **gravcomp=False**：无人机必须受重力（推力承担 mg），不适用臂链
            B7 重力补偿口径——后端按本 params 跳过 gravcomp=1.0。
        pos 为机体放置点（资产内置 +0.06 抬升，pos=(0,0,0)=起降坪坪心）。
        """
        return self._register(Entity(
            kind="robot", name=name, pose=Pose(pos), asset_id="quad",
            params={"option_policy": option_policy, "gravcomp": False}))

    def add_track(self, name: str = "track", **track_params) -> Entity:
        """SimpleCore 赛道（地面图案函数）。params 透传 Track 字段。"""
        return self._register(Entity(kind="track", name=name, params=track_params))

    def add_tb3(self, name: str = "tb3", *, pos=(0.0, 0.0, 0.0),
                option_policy: str = "parent") -> Entity:
        """MuJoCo 真动力学差速小车 TurtleBot3 Burger（0-B 换脸 · 1/2 出口）。

        走 place_robot 资产路径（kind="robot"，asset_id="tb3"，源
        ROBOTIS-GIT/turtlebot3 @328f6c97，Apache-2.0）：
          - 驱动：`set_ctrl({"wheel_left":N·m,"wheel_right":N·m})`
            （ctrlrange ±0.2 N·m 标定基线；同值前进、差值转向）；
          - **gravcomp=False**：小车靠轮子正压抓地，必须受重力——同 quad 教训，
            臂链 B7 补偿口径套车上=悬空自由落体（负向单测拦截）；
          - freejoint 顶层（base_footprint），qpos 前 7 维 = 位姿四元数，
            后 2 维 = 左右轮角位置（qpos_layout 命名 joint 段）；
          - 执行器为标定基线非终态：travel 位移判据已过（0.4953m/2s），
            动力学精标（轮速过冲、沉降偏深）随 1/6 批 AC 复跑收口
            （output/v2-0b-face-swap-review.md §六）。
        pos 为底盘放置点（home 帧已抬 z=0.010，轮底恰贴地）。
        """
        return self._register(Entity(
            kind="robot", name=name, pose=Pose(pos), asset_id="tb3",
            params={"option_policy": option_policy, "gravcomp": False}))

    # ---- 传感器 ----
    def mount_sensor(self, type: str, name: str, *, owner: str | None = None,
                     **params) -> SensorSpec:
        if owner is not None:
            self.get(owner)              # 显式校验存在（B9 纪律）
        spec = SensorSpec(type=type, name=name, owner=owner, params=params)
        self.sensors.append(spec)
        if owner is not None:
            self.get(owner).sensors.append(spec)
        return spec

    # ---- 场景文件存取（FR-23「场景=可序列化文件」，b1；批复①c） ----
    def save(self, path) -> "Path":
        """场景存盘（JSON，带 schema_version + protocol_version；见 core.scene_io）。"""
        from .scene_io import save_scene
        return save_scene(self, path)

    @classmethod
    def load(cls, path) -> "Scene":
        """场景读盘（schema_version 不支持显式报错，不猜字段）。"""
        from .scene_io import load_scene
        return load_scene(path)


# ---------------------------------------------------------------- 状态/指令
@dataclass
class State:
    """统一状态（read_state 返回；快照协议 state 消息的平台侧类型）。"""
    sim_time: float
    qpos: np.ndarray
    qvel: np.ndarray
    xfrc: np.ndarray                     # (nbody, 7)，行序=scene bodies 声明序，首行 world
    ctrl: np.ndarray
    sensors: dict[str, Any] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    engine_tick_ms: float | None = None


@dataclass
class Command:
    """统一指令（write_command 入参）。

    kind="ctrl"    values: {执行器语义名: 值}（robot 命名空间内名字）
    kind="wheels"  values: {"wl": .., "wr": ..}（SimpleCore 差速车，rad/s；None=松开）
    """
    target: str                          # robot/car 名
    kind: str
    values: dict[str, float | None]


class LulusimError(Exception):
    """平台基异常。"""


class NameNotFoundError(LulusimError, KeyError):
    """B9：查无名字显式报错，带可用名列表——不裸透引擎静默 -1。"""

    def __init__(self, kind: str, name: str, available: Sequence[str]):
        self.kind, self.name, self.available = kind, name, list(available)
        super().__init__(f"查无{kind} {name!r}；可用名：{sorted(self.available)}")

    def __str__(self) -> str:            # KeyError.__str__ 会加 repr 引号，覆盖之
        return self.args[0]


class CapabilityError(LulusimError):
    """缺能力显式提示（B12：不崩溃不静默，指明应切换的后端）。"""


class OptionConflictError(LulusimError):
    """G1：场景求解参数冲突（attach 不继承子模型 option，静默丢失=物理劣化）。"""