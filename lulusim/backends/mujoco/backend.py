# -*- coding: utf-8 -*-
"""MuJoCoBackend：L1 适配（MjSpec 常驻真源；EngineBackend v1.1-draft）。

M1a 范围（WBS a2/a3）：
  - PlatformScene → MjSpec 纯 API 编译（零手写 XML 字符串，FR-23 引擎面）；
  - place_robot：MjSpec.from_file(资产) + attach(prefix=name+"/")，
    G1 option 合并策略显式化（默认冲突报错，option_policy 可显式覆盖）；
  - 臂链默认 gravcomp=1（B7：**MjSpec 声明路径**，ARCH-GRAV-001——
    编译后直改 m.body_gravcomp 数组静默无效，本后端不提供该路径）；
  - read_state/snapshot：xfrc=d.xpos/xquat（body 0 即 world，天然含槽位）；
  - B11 sanity：单步自由体位移 >1m 或速度 >50m/s → events solver_warning
    （不中断仿真，绝不静默；API-021 推力发散同族由同一监测覆盖）。

B14 edit_scene / set_gravcomp recompile：Protocol v1.1 草案待架构师确认后落码
（当前 runtime_edit=False，调用显式 CapabilityError，不静默 no-op）。

确定性：固定 timestep、无墙钟参与物理；engine_tick_ms 仅诊断字段。
noise_hook（b9 注入点）：默认 None，None 路径零额外状态。
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import mujoco
import numpy as np

from ...core import sanity as _sanity
from ...core.types import (
    CapabilityError, Capabilities, Command, Entity, NameNotFoundError,
    OptionConflictError, Scene, SolverOptions, State,
)
from ..base import Handle

from ...assets import asset_info, assets_dir as _assets_dir, mesh_url
from ...noise import hwchain as _hwc


def _assets() -> Path:
    """每次解析（支持运行时改 LULUSIM_ASSETS_DIR；wheel/开发布局自适应）。"""
    return _assets_dir()

_CAPS = Capabilities(
    kinematics=True, gravity=True, planar_friction=True,
    contact_dynamics=True, raycast=True, render_rgb=True,
    runtime_edit=False,                # B14 待 Protocol v1.1 批准落码
)

_GEOM = {
    "box": mujoco.mjtGeom.mjGEOM_BOX,
    "sphere": mujoco.mjtGeom.mjGEOM_SPHERE,
    "cylinder": mujoco.mjtGeom.mjGEOM_CYLINDER,
    "capsule": mujoco.mjtGeom.mjGEOM_CAPSULE,
    "plane": mujoco.mjtGeom.mjGEOM_PLANE,
}
_INTEGRATOR = {
    "euler": mujoco.mjtIntegrator.mjINT_EULER,
    "implicitfast": mujoco.mjtIntegrator.mjINT_IMPLICITFAST,
    "rk4": mujoco.mjtIntegrator.mjINT_RK4,
}
_CONE = {
    "pyramidal": mujoco.mjtCone.mjCONE_PYRAMIDAL,
    "elliptic": mujoco.mjtCone.mjCONE_ELLIPTIC,
}

# G1 合并关注的求解字段（attach 不继承子模型 option——静默丢失=物理劣化）。
# iterations/ls_iterations：mujoco 4.2.0 attach 自带 warning 实测（so101 子模型
# 10/20 vs 父默认 100/50）——纳入显式合并，消灭静默/仅警告路径。
_MERGE_FIELDS = ("noslip_iterations", "impratio", "cone", "integrator",
                 "iterations", "ls_iterations")

# B11 sanity 阈值定义/判定在 L2 `core/sanity.py`（双后端共用同一判定，不写第二套）；
# 阈值可配置可查询：Scene(sanity=SanityThresholds(...)) / sim.set_sanity_thresholds。
_LOG = logging.getLogger("lulusim.sanity")


def _geom_size(shape: str, size) -> list[float]:
    """平台 size 语义 → MuJoCo size[3]（G4：cylinder size[2] 恒 0 等坑封装掉）。"""
    if shape == "plane":
        return [size[0], size[1], 0.1]
    if shape == "sphere":
        return [size[0], 0, 0]
    if shape in ("cylinder", "capsule"):
        return [size[0], size[1], 0]
    return [size[0], size[1], size[2]]


def _opt_view(opt) -> dict:
    """option 可比字段快照（cone/integrator 转 int 便于比对）。"""
    return {
        "timestep": float(opt.timestep),
        "noslip_iterations": int(opt.noslip_iterations),
        "impratio": float(opt.impratio),
        "cone": int(opt.cone),
        "integrator": int(opt.integrator),
        "iterations": int(opt.iterations),
        "ls_iterations": int(opt.ls_iterations),
    }


class _Session:
    def __init__(self, scene: Scene, spec, model, data):
        self.scene = scene
        self.spec = spec                 # 常驻真源（B14 前置）
        self.model = model
        self.data = data
        self.seq = 0
        self.tick_ms: float | None = None
        self.events: list[dict] = []
        self.noise_hook = None           # b9 注入点（苏算子会签后启用）
        self.effective_option: dict = _opt_view(model.opt)
        self.option_log: list[str] = []
        self.robot_prefix: dict[str, str] = {}
        self._prev_free: dict[int, np.ndarray] = {}
        self.renderer = None
        self.migration_report = None      # 最近一次 recompile 的按名迁移报告（B14）
        self.sanity: dict | None = None   # B11/API-021a 生效阈值（可查；load_scene 填）
        self.initial_state: dict | None = None   # A1 reset 基准（load_scene 末尾按名抓取）
        # HW-a（X6：OFF 态三件=空壳，注入链不存在；load_scene 填）
        self.hw_eff: dict | None = None
        self.hw_plan = None
        self.hw_injected: dict[str, float] = {}

    def robot_view(self, name: str):
        """L5 Robot 门面的实现对象（`RobotView`，引擎细节全在 L1）。"""
        from .robot import RobotView
        return RobotView(self, name)

    # ---- recompile + 按名状态迁移（B14 / B7 set_gravcomp 唯一共用路径） ----
    def recompile(self, *, what: str = "edit"):
        """spec → compile → 新 data → 按名迁移 qpos/qvel/ctrl/time。

        返回 MigrationReport。B14 场景编辑与 B7 set_gravcomp 都调本方法
        （架构师批复：「不要写第二条迁移逻辑」）。
        """
        from . import migrate
        old_model, old_data = self.model, self.data
        captured = migrate.capture_state(old_model, old_data)
        new_model = self.spec.compile()
        new_data = mujoco.MjData(new_model)
        rep = migrate.apply_state(new_model, new_data, captured)
        mujoco.mj_forward(new_model, new_data)
        self.model, self.data = new_model, new_data
        self.effective_option = _opt_view(new_model.opt)
        self.renderer = None              # 渲染器绑定旧 model → 重建
        self.migration_report = rep
        self.option_log.append(
            f"recompile({what}): 按名迁移 qpos={len(rep.qpos_migrated)} "
            f"ctrl={len(rep.ctrl_migrated)} dropped={rep.dropped_joints}")
        return rep

    # ---- 命名寻址（B9：显式报错带可用名列表） ----
    def obj_id(self, objtype, name: str) -> int:
        i = mujoco.mj_name2id(self.model, objtype, name)
        if i < 0:
            names = []
            n = {mujoco.mjtObj.mjOBJ_BODY: self.model.nbody,
                 mujoco.mjtObj.mjOBJ_JOINT: self.model.njnt,
                 mujoco.mjtObj.mjOBJ_ACTUATOR: self.model.nu,
                 mujoco.mjtObj.mjOBJ_SITE: self.model.nsite,
                 mujoco.mjtObj.mjOBJ_SENSOR: self.model.nsensor,
                 mujoco.mjtObj.mjOBJ_GEOM: self.model.ngeom,
                 mujoco.mjtObj.mjOBJ_KEY: self.model.nkey,
                 mujoco.mjtObj.mjOBJ_CAMERA: self.model.ncam}.get(objtype, 0)
            for k in range(n):
                nm = mujoco.mj_id2name(self.model, objtype, k)
                if nm:
                    names.append(nm)
            raise NameNotFoundError(str(objtype), name, names)
        return i


def _apply_scene_options(spec, options: SolverOptions, log: list[str]) -> None:
    """场景显式求解参数 → spec.option（未指定字段留引擎默认，后续采纳子资产）。"""
    o = spec.option
    if options.timestep is not None:
        o.timestep = options.timestep
    if options.integrator is not None:
        o.integrator = _INTEGRATOR[options.integrator]
    if options.noslip_iterations is not None:
        o.noslip_iterations = options.noslip_iterations
    if options.impratio is not None:
        o.impratio = options.impratio
    if options.cone is not None:
        o.cone = _CONE[options.cone]
    if options.iterations is not None:
        o.iterations = options.iterations
    if options.ls_iterations is not None:
        o.ls_iterations = options.ls_iterations


def _merge_child_option(parent_spec, child_spec, robot_name: str,
                        policy: str, log: list[str],
                        explicit: set) -> None:
    """G1 合并策略（高见远批复②；v1.7 口径）：
    场景**未显式指定** → 采纳子值+log；场景显式指定且与子值不等 → policy=error
    报错列字段 / parent 保留父值+log / child 采纳子值+log；timestep 冲突一律报错。

    `explicit`：场景显式写下的字段集合（`options.<f> is not None`）。
    关键坑（yan-api T4 / API-025 同族）：**显式写入的值恰好等于引擎默认值**
    （iterations=100、impratio=1、cone="pyramidal"、integrator="euler"）
    不得被当成「未指定」而静默采纳子资产值——否则用户改参数毫无效果。
    采纳子值后该字段并入 explicit（第二个机器人再冲突时走报错/policy）。
    """
    defaults = _opt_view(mujoco.MjSpec().option)
    pv, cv = _opt_view(parent_spec.option), _opt_view(child_spec.option)
    conflicts = []
    for f in ("timestep",) + _MERGE_FIELDS:
        if cv[f] == defaults[f]:
            continue                # 子资产未声明该字段（引擎默认）→ 父值生效
        if cv[f] == pv[f]:
            explicit.add(f)
            continue
        if f not in explicit:
            setattr(parent_spec.option, f, cv[f])
            explicit.add(f)
            log.append(f"{robot_name}: 采纳资产 {f}={cv[f]}（场景未显式指定）")
        elif f == "timestep":
            conflicts.append(
                f"timestep: 场景={pv[f]} 资产={cv[f]}"
                "（全场景必须统一，无 policy 空间——请在 Scene(options=...) 对齐资产值）")
        elif policy == "error":
            conflicts.append(f"{f}: 场景={pv[f]} 资产={cv[f]}")
        elif policy == "parent":
            log.append(f"{robot_name}: {f} 场景优先={pv[f]}"
                       f"（资产值 {cv[f]} 被覆盖，显式 policy=parent）")
        elif policy == "child":
            setattr(parent_spec.option, f, cv[f])
            log.append(f"{robot_name}: {f} 资产优先={cv[f]}"
                       f"（场景值 {pv[f]} 被覆盖，显式 policy=child）")
        else:
            raise ValueError(f"option_policy 非法：{policy!r}（error|parent|child）")
    if conflicts:
        raise OptionConflictError(
            f"place_robot({robot_name!r}): 求解参数冲突（attach 不继承子模型 option，"
            "静默合并=物理劣化）：\n  " + "\n  ".join(conflicts) +
            "\n请显式 option_policy='parent'|'child'，或在 Scene(options=...) 统一。")


def _hw_plan_for_spec(eff, spec, prefixes):
    """ON 态：按 spec 现行执行器名单展开终值表（V2 未命中键在此 raise）。

    名单来源=spec（非 model）——_build_spec 编译前与 recompile 前两个调用
    点都以「即将编译的那份 spec」为准，名单与注入面天然一致。
    """
    from ...noise import hwchain as _hwc
    plan = _hwc.plan_actuator_taus(eff, [a.name for a in spec.actuators],
                                   prefixes=list(prefixes.values()))
    if plan.unmatched:                     # V2：by_actuator 键未命中 → 拒绝
        from ...core.types import NameNotFoundError
        raise NameNotFoundError(
            "actuator（filter_tau_s_by_actuator 键）", plan.unmatched[0],
            [a.name for a in spec.actuators])
    return plan


def _hw_patch_spec(spec, plan, log: list[str], *, what: str) -> dict:
    """filter 单档 spec 注入段（X6：只在 ON 态被调用；τ=0 不建链）。

    挂点（苏稿 §2 表）：`spec.actuator(全名).dyntype = FILTEREXACT`、
    `dynprm[0] = τ`。选 FILTEREXACT 非 FILTER 的判据见苏稿 §3（τ<dt 边界
    数值失真 + 与 SimpleCore lulusim/backends/simplecore/car.py:67 同式
    跨引擎可比；spike 套娃旧副本同文行 [spike-旧版副本，非生产面]，
    苏稿 §1.6 [实测]），一手源 mjtype.h:270-271（MuJoCo 4.2.0 发行包，
    [实测] 三方复读一致：苏/高/艾）。本段只改 spec；调用方保证随后
    compile（构建期）或 recompile（运行期首设/清除，唯一迁移路 B14/B7
    同径）——spec 常驻 sess，重编译不丢注入真值。
    """
    injected: dict[str, float] = {}
    for a in spec.actuators:
        tau = plan.tau_for(a.name)
        if tau is None:
            continue                       # 名单外执行器保持 dyntype=NONE（零注入）
        if tau == 0.0:
            # CTO(a) 裁定（X6 同精神，对照 lulusim/backends/simplecore/
            # car.py:66 `elif p.tau > 0.0:` 门控先例）：MuJoCo 侧 τ=0
            # **跳过注入**——FILTEREXACT dynprm[0]=0 落在 (u-a)/0 未定义区，
            # 「理想电机」=不建链。查询面仍回显 0.0（显式档，区别于键
            # 缺省 None；R3——τ=0 ≠ 关闭档）。
            continue
        if int(a.dyntype) != int(mujoco.mjtDyn.mjDYN_NONE):
            raise CapabilityError(
                f"执行器 {a.name!r} 资产自带 dyntype={a.dyntype!r}，"
                "hw_errors filter 注入暂不支持非 NONE 原生动态链（防双链叠加"
                "语义不可读）——需叠加语义请走评审开档")
        if int(a.nsample) != 0:            # V4：nsample 是 delay 档地盘，V2-a 出现=误配
            raise CapabilityError(
                f"执行器 {a.name!r} 资产 nsample={a.nsample}>0：delay 历史缓冲"
                "属 V2-b 地盘，V2-a（filter 单档）拒绝带残留的资产（V4）")
        a.dyntype = mujoco.mjtDyn.mjDYN_FILTEREXACT
        a.dynprm[0] = tau
        injected[a.name] = tau
    log.append(f"hw_errors(filter) {what}: dyntype=FILTEREXACT 注入 "
               + ", ".join(f"{n}(τ={t:g})" for n, t in sorted(injected.items())))
    _HWLOG.info("[hw-a] MuJoCo filter spec 注入(%s): %s", what, sorted(injected))
    return injected


def _hw_post_compile(sess, injected: dict[str, float], log: list[str],
                     *, what: str, newly: dict[str, float] | set[str]
                     | None = None) -> None:
    """compile/recompile 之后：X1 首建预置 + V5 dump（进构建日志）。

    X1（CTO §8②）：act:=ctrl——初始态=静止平衡，用户不见「首 tick 滑入」。
    限定 ON 链（OFF 无 act 状态量，G0 零影响）；`newly` 给定 = 只对该集合
    （链从无到有的执行器）预置，既有链不重置（§8.2「从当前 act 续演化」）；
    `newly=None` = 全量预置（构造期 build 链首建）。
    """
    model, data = sess.model, sess.data
    preset_names = set(newly) if newly is not None else set(injected)
    if model.na > 0:
        for u in range(model.nu):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, u)
            if name in preset_names:
                adr = int(model.actuator_actadr[u])
                if adr >= 0:
                    data.act[adr] = float(data.ctrl[u])
    log.append(f"hw_errors(filter) {what} 生效: na={model.na} "
               + ", ".join(f"{n} dyntype=FILTEREXACT τ={t:g}"
                           for n, t in sorted(injected.items())))


_HWLOG = logging.getLogger("lulusim.hw_errors")


def _build_spec(scene: Scene, hw_eff: dict | None = None) -> tuple:
    """PlatformScene → MjSpec（纯 API，FR-23 引擎面）。

    HW-a：`hw_eff` 为 validate 后的生效 dict（OFF=None/is_off 调用方拦截，
    **不进本函数注入段**——X6 短路，构建路径与 V1 逐位同）。注入必须在
    `s.compile()` 前完成（编译分配 na），injected 随 6 元组返回。
    """
    s = mujoco.MjSpec()
    s.modelname = scene.name
    s.compiler.degree = False            # radian（A1 教训）
    log: list[str] = []
    # explicit：场景显式写下的字段集合（is not None）——G1 判定「未指定」必须
    # 看这个，不能拿「值等于引擎默认」当未指定（yan-api T4：改 100/1/euler 无感）
    explicit: set[str] = {f for f in ("timestep", "integrator", "noslip_iterations",
                                      "impratio", "cone", "iterations", "ls_iterations")
                          if getattr(scene.options, f) is not None}
    _apply_scene_options(s, scene.options, log)
    # 离屏帧缓冲（G3：默认 640×480 不够录制）
    s.visual.global_.offwidth = 1920
    s.visual.global_.offheight = 1080

    robot_prefix: dict[str, str] = {}
    for e in scene.entities:
        if e.kind == "ground":
            g = e.geom
            s.worldbody.add_geom(name=e.name, type=_GEOM["plane"],
                                 size=_geom_size("plane", g.size),
                                 friction=list(g.friction), rgba=list(g.rgba))
        elif e.kind in ("table", "obstacle"):
            b = s.worldbody.add_body(name=e.name, pos=list(e.pose.pos),
                                     quat=list(e.pose.quat))
            g = e.geom
            b.add_geom(name=e.name + "_geom", type=_GEOM[g.shape],
                       size=_geom_size(g.shape, g.size),
                       friction=list(g.friction), rgba=list(g.rgba))
        elif e.kind == "object":
            # 注意：body 名与 freejoint 名不得相同——MuJoCo 跨命名空间同名时
            # mj_id2name(BODY) 反查会命中 joint 名返回 None（B9 同族实测坑）
            b = s.worldbody.add_body(name=e.name, pos=list(e.pose.pos),
                                     quat=list(e.pose.quat))
            b.add_freejoint(name=e.name + "_free")
            g = e.geom
            b.add_geom(name=e.name + "_geom", type=_GEOM[g.shape],
                       size=_geom_size(g.shape, g.size), mass=e.mass,
                       friction=list(g.friction), rgba=list(g.rgba))
        elif e.kind == "robot":
            path = _assets() / f"{e.asset_id}_platform.xml"
            if not path.exists():
                avail = sorted(p.stem.removesuffix("_platform")
                               for p in _assets().glob("*_platform.xml"))
                raise NameNotFoundError("asset", e.asset_id, avail)
            child = mujoco.MjSpec.from_file(str(path))
            _merge_child_option(s, child, e.name,
                                e.params.get("option_policy", "error"), log,
                                explicit)
            # B7：臂链默认 gravcomp=1（MjSpec 声明路径，ARCH-GRAV-001）。
            # 例外：params.gravcomp=False（quad——无人机必须受重力，推力承担
            # mg；套臂链补偿=悬停物理失真，Scene.add_quad 已显式关闭）
            if e.params.get("gravcomp", True):
                for body in child.bodies:
                    body.gravcomp = 1.0
            prefix = e.name + "/"
            frame = s.worldbody.add_frame(pos=list(e.pose.pos),
                                          quat=list(e.pose.quat))
            s.attach(child, prefix=prefix, frame=frame)
            robot_prefix[e.name] = prefix
        elif e.kind in ("car", "track"):
            raise CapabilityError(
                f"MuJoCo 后端 M1a 不支持 {e.kind!r}（SimpleCore 运动学实体；"
                "小车 MJCF 资产 M1b）——请用 engine='simplecore'")
        else:
            raise ValueError(f"未知实体 kind={e.kind!r}")

    # 传感器
    for sp in scene.sensors:
        if sp.type == "camera":
            pos = sp.params.get("pos", [0.0, -1.5, 1.5])
            quat = sp.params.get("quat", [0.924, 0.383, 0, 0])
            parent = s.worldbody
            if sp.owner is not None:
                # 挂 robot 末端（eye-in-hand）：owner 的 tcp site 所在 body
                prefix = robot_prefix.get(sp.owner, "")
                parent = s.body(prefix + sp.params.get("body", "gripper"))
            s_cam = parent.add_camera(
                name=sp.name, pos=list(pos), quat=list(quat),
                fovy=float(sp.params.get("fovy", 50)),
                mode=mujoco.mjtCamLight.mjCAMLIGHT_FIXED)
        elif sp.type == "touch":
            # G3：touch site 必须挂可动 body（weld-to-world 恒 0 的坑显式校验）
            owner = sp.owner
            if owner is None:
                raise ValueError(f"touch 传感器 {sp.name!r} 必须指定 owner（可动 body）")
            ent = scene.get(owner)
            if ent.kind != "object":
                raise CapabilityError(
                    f"touch owner {owner!r} 不是可动物体（weld/静态 body 接触被过滤，"
                    "读数恒 0——G3 教训）；M1a 仅支持 object")
            body = s.body(owner)
            g = ent.geom
            pad = float(sp.params.get("pad", 0.001))
            body.add_site(name=sp.name + "_site", pos=[0, 0, 0],
                          size=[v + pad for v in _geom_size(g.shape, g.size)],
                          type=_GEOM[g.shape], rgba=[0.9, 0.5, 0.2, 0.15], group=4)
            s.add_sensor(name=sp.name, type=mujoco.mjtSensor.mjSENS_TOUCH,
                         objtype=mujoco.mjtObj.mjOBJ_SITE, objname=sp.name + "_site")
        elif sp.type == "framepos":
            site = sp.params.get("site")
            if site is None:
                raise ValueError(f"framepos 传感器 {sp.name!r} 需 params.site")
            if sp.owner is not None:
                site = robot_prefix.get(sp.owner, "") + site
            s.add_sensor(name=sp.name, type=mujoco.mjtSensor.mjSENS_FRAMEPOS,
                         objtype=mujoco.mjtObj.mjOBJ_SITE, objname=site)
        elif sp.type == "gray":
            raise CapabilityError("gray 传感器为 SimpleCore 能力（地面图案函数）")
        else:
            raise ValueError(f"未知传感器 type={sp.type!r}")

    # HW-a 注入段（X6：hw_eff=None/OFF 由调用方拦截，根本不传进来——
    # 下面三行连同 plan/patch 都不执行，构建路径与 V1 逐位同，G0 依据）。
    injected: dict[str, float] = {}
    if hw_eff is not None and not _hwc.is_off(hw_eff):
        plan = _hw_plan_for_spec(hw_eff, s, robot_prefix)
        injected = _hw_patch_spec(s, plan, log, what="ctor")

    import warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = s.compile()
    for w in caught:
        msg = str(w.message)
        if msg.startswith("Attach conflict"):
            # 已显式合并的字段（_merge_child_option 处理后面板一致）不再出现；
            # 仍出现的 attach 冲突 = 合并面未覆盖的字段 → 记入 option_log
            # 升级为平台可见警告（不静默；G1 纪律，M1b 扩面）。
            log.append("attach 内建冲突警告（合并面外字段，父值生效）：" + msg)
            warnings.warn("lulusim G1: " + msg, stacklevel=2)
        else:
            warnings.warn(msg, stacklevel=2)
    data = mujoco.MjData(model)
    # 初始位形：有 home keyframe 的机器人置 home（B8 前置；M1a 全模型 key 布局
    # 由 attach 合并——用 key 0 若存在），其余物体已由 body pos 声明。
    if model.nkey > 0:
        mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)
    return s, model, data, robot_prefix, log, injected


class MuJoCoBackend:
    name = "mujoco"
    capabilities = _CAPS
    engine_version = mujoco.__version__     # L1 内取版本，上层零引擎 import

    def __init__(self):
        self._sessions = 0

    def load_scene(self, scene: Scene, *, hw_errors: dict | None = None) -> Handle:
        self._sessions += 1
        # X6 短路实调用位（CTO (b)：不再只有注释自证）——OFF（None/键缺省，
        # `is_off` 判）时 **hw_eff=None 传进 _build_spec，注入段三行整体跳过**：
        # 一行 dyntype/dynprm 都不碰，构建路径与 V1 逐位同（G0 代码面保证）。
        # τ=0 是 ON 态显式档（R3≠关闭档），不进 is_off——MuJoCo 侧逐执行器
        # 跳过建链（CTO (a)），查询面回显 0.0。
        eff = _hwc.validate_hw_errors(hw_errors)      # V1/V2 键面/R3 全在此
        on = not _hwc.is_off(eff)
        spec, model, data, prefixes, log, injected = _build_spec(
            scene, hw_eff=(eff if on else None))
        sess = _Session(scene, spec, model, data)
        sess.robot_prefix = prefixes
        sess.option_log = log
        sess.hw_eff = eff
        sess.hw_injected = injected
        if on:
            sess.hw_plan = _hw_plan_for_spec(eff, spec, prefixes)
            _hw_post_compile(sess, injected, log, what="ctor")
        sess.sanity = _sanity.effective_thresholds(scene, scene.sanity)
        from . import migrate as _migrate
        sess.initial_state = _migrate.capture_state(model, data)   # A1 reset 基准
        return Handle(backend=self.name, session_id=self._sessions,
                      revision=1, impl=sess)

    # ---- HW-a 拟真开关（可查可调家族第三形；分层=CTO §8.2 裁） ----
    def hw_errors(self, h: Handle) -> dict:
        """展开后生效终值：全局档 + by_actuator 逐执行器展开（查询面=
        「学生查到的必须是终值」，苏稿 §8④）。OFF 回键缺省形态。"""
        h.check_valid()
        sess: _Session = h.impl
        out = {"filter_tau_s": sess.hw_eff.get("filter_tau_s")
               if sess.hw_eff else None,
               "filter_tau_s_by_actuator": (
                   dict(sess.hw_plan.resolved) if sess.hw_plan else {}),
               "filter_tau_s_track": None}   # MuJoCo 类无 track 通道
        return out

    def set_hw_errors(self, h: Handle, changes: dict) -> dict:
        """运行时切 hw_errors（本批键面=filter 通道；其余键 PENDING raise）。

        分层（§8.2）：
          OFF→ON 首设 / ON→OFF 清除（C7）：dyntype 增减=编译期属性 →
            spec 变更 + sess.recompile(what=hw_on|hw_off) 唯一迁移路
            （set_gravcomp/B14 同径；migrate 按名迁 qpos/qvel/ctrl/act）；
          ON→ON 纯改值：dynprm[0] 热写（下 tick 生效，model 可热写 [实测]
            探针；spec 同步写保持重编译真值一致），**不重置 act**；
            名单集合变化（by_actuator 键增删）退回 recompile 路径。
        """
        h.check_valid()
        sess: _Session = h.impl
        # 合并语义：changes 值 None = 清除该键（C7 第一种形式必通——
        # `set_hw_errors(filter_tau_s=None)`；键缺省=保持现值）。
        merged = {**(sess.hw_eff or {}), **changes}
        merged = {k: v for k, v in merged.items()
                  if v is not None and v != {}}
        # C7 全清语义：全局档被清 → 覆盖表随灭（by_actuator 只是全局档
        # 之上的逐执行器覆盖，无全局值不成注入——R2 判据反用，防误报缺键）。
        if merged.get("filter_tau_s") is None:
            merged.pop("filter_tau_s_by_actuator", None)
        eff = _hwc.validate_hw_errors(merged or None)   # 全清→OFF 形态
        old_on = not _hwc.is_off(sess.hw_eff or {})
        new_on = not _hwc.is_off(eff)
        log = sess.option_log

        if old_on and new_on:
            # 同 ON：名单集合一致才允许热更（否则 dyntype 面变了必须 recompile）
            plan = _hw_plan_for_spec(eff, sess.spec, sess.robot_prefix)
            old_set = set(sess.hw_injected)
            new_set = {n for n, t in plan.resolved.items() if t != 0.0}
            if old_set == new_set:
                for u in range(sess.model.nu):
                    name = mujoco.mj_id2name(
                        sess.model, mujoco.mjtObj.mjOBJ_ACTUATOR, u)
                    tau = plan.tau_for(name)
                    if tau is not None and tau != 0.0:
                        sess.model.actuator_dynprm[u][0] = tau   # 热写 [实测]
                        sess.spec.actuator(name).dynprm[0] = tau  # 真值同步
                sess.hw_eff, sess.hw_plan = eff, plan
                sess.hw_injected = {n: plan.resolved[n] for n in old_set}
                log.append("hw_errors ON→ON 热更 dynprm（不重置 act）: "
                           + ", ".join(f"{n}(τ={t:g})"
                                       for n, t in sorted(sess.hw_injected.items())))
                return self.hw_errors(h)
        if new_on:
            # OFF→ON 首设（或 ON 名单重构）：spec 注入 + 唯一迁移路。
            # 名单重构时必须先撤本层旧注入（selftest 抓出的 bug：spec 常驻
            # 上次注入的 dyntype，不撤则 _hw_patch_spec 撞「非 NONE 原生
            # 动态链」CapabilityError）。撤的只是本层注入名单内的执行器。
            if old_on and sess.hw_injected:
                for a in sess.spec.actuators:
                    if a.name in sess.hw_injected:
                        a.dyntype = mujoco.mjtDyn.mjDYN_NONE
                        a.dynprm[0] = 0.0
            # X1 预置限定「链从无到有」：仅本次新建的执行器 act:=ctrl，
            # 既有链按 §8② 从当前 act 续演化（migrate 已按名随迁）。
            plan = _hw_plan_for_spec(eff, sess.spec, sess.robot_prefix)
            injected = _hw_patch_spec(sess.spec, plan, log, what="set_on")
            prev = set(sess.hw_injected or {})
            sess.recompile(what="hw_on")     # 唯一迁移路（act 随迁 §8②）
            _hw_post_compile(sess, injected, log, what="set_on",
                             newly=set(injected) - prev)
            sess.hw_eff, sess.hw_plan, sess.hw_injected = eff, plan, injected
            return self.hw_errors(h)
        # ON→OFF 清除（C7）：spec 撤注入 + recompile；act 无家可归=预期丢弃
        for a in sess.spec.actuators:
            if a.name in (sess.hw_injected or {}):
                a.dyntype = mujoco.mjtDyn.mjDYN_NONE
                a.dynprm[0] = 0.0
        sess.recompile(what="hw_off")
        sess.hw_eff = eff
        sess.hw_plan, sess.hw_injected = None, {}
        log.append("hw_errors 清除（C7）: dyntype 撤链 → recompile，"
                   f"na={sess.model.na}（回 OFF 构建态）")
        return self.hw_errors(h)

    # ---- B11 / API-021a sanity 阈值（可配置可查询） ----
    def sanity_thresholds(self, h: Handle) -> dict:
        h.check_valid()
        return dict(h.impl.sanity or {})

    def set_sanity_thresholds(self, h: Handle, thresholds: dict) -> None:
        h.check_valid()
        h.impl.sanity = dict(thresholds)

    # ---- A1 实时服务：场景级 reset（新回合；seq 不归零） ----
    def reset(self, h: Handle) -> None:
        """整场景复位到 load_scene 时的初始位形 + 时钟归零（**不重编译**）。

        初始状态在 load_scene 末尾按名抓取（`migrate.capture_state`）→ recompile
        之后仍按名可用（与 B14 同一条按名路径）。新建 `MjData` 后按名回写，
        再 `mj_forward`（位置导出/传感器刷新）。`seq` 保留并 +1（协议 §2.4：
        state 的 seq 必须严格递增——reset 后发的那一帧不能与上一帧同 seq）。
        """
        h.check_valid()
        sess: _Session = h.impl
        from . import migrate
        init = sess.initial_state
        if init is None:
            raise CapabilityError("该会话无初始状态快照（load_scene 未记录）")
        d = mujoco.MjData(sess.model)
        cap = {"joints": init["joints"], "ctrls": init["ctrls"], "time": 0.0}
        migrate.apply_state(sess.model, d, cap)
        mujoco.mj_forward(sess.model, d)
        sess.data = d
        sess.events = []
        sess.tick_ms = None
        sess.seq += 1                    # reset 占位帧：seq 严格递增（非物理步）

    # ---- 步进（B11 sanity 包装） ----
    def step(self, h: Handle, n: int = 1) -> None:
        h.check_valid()
        sess: _Session = h.impl
        m, d = sess.model, sess.data
        th = sess.sanity
        if th is None:
            th = _sanity.effective_thresholds(sess.scene,
                                              getattr(sess.scene, "sanity", None)
                                              or _sanity.SanityThresholds())
            sess.sanity = th
        # freejoint 表：(qpos_adr, dof_adr, body_id)
        # 注意方向：jnt_bodyid[joint]→body；body_jntadr 是反向映射（误用会
        # 把 joint 索引当 body 索引，B9 同族静默错指——实测踩过）
        frees = [(int(m.jnt_qposadr[j]), int(m.jnt_dofadr[j]), int(m.jnt_bodyid[j]))
                 for j in range(m.njnt)
                 if m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE]
        for _ in range(n):
            prev = {qa: d.qpos[qa:qa + 3].copy() for qa, _, _ in frees}
            t0 = time.perf_counter()
            mujoco.mj_step(m, d)
            sess.tick_ms = (time.perf_counter() - t0) * 1000.0
            sess.seq += 1
            # B11 / API-021a：自由体三类越界（单步位移 / 速度 / 越场景物理合理界）
            # 判定在 L2 core.sanity（双后端同一判定）；不中断仿真，绝不静默。
            for qa, da, bid in frees:
                bname = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, bid) or f"body{bid}"
                payload = _sanity.evaluate(
                    body=bname, pos=d.qpos[qa:qa + 3], prev_pos=prev[qa],
                    vel=d.qvel[da:da + 3], thresholds=th)
                if payload is not None:
                    sess.events.append({
                        "seq": sess.seq, "sim_time": float(d.time),
                        "kind": "solver_warning", "payload": payload,
                    })
                    _LOG.warning(_sanity.format_warning(
                        seq=sess.seq, sim_time=float(d.time), payload=payload))
        # 位置导出刷新（实测坑）：mj_step = step1（在 t 求值）+ step2（积分到 t+dt）
        # → 步后 d.xpos/site_xpos/geom_xpos 仍是 **上一步** 的值，与 d.qpos 错 1 帧
        # （so101 肩 0.5rad 下 get_tcp 滞后 1.4mm；2mm 级判据与协议 state 的
        # t 时刻位姿都要它准）。补一次正运动学刷新：只重算位置相关量，不改
        # qpos/qvel/time/qacc_warmstart——实测 120 步后 qpos 逐比特相等（确定性不破）。
        mujoco.mj_fwdPosition(m, d)

    def read_state(self, h: Handle) -> State:
        h.check_valid()
        sess: _Session = h.impl
        m, d = sess.model, sess.data
        xfrc = np.zeros((m.nbody, 7))
        xfrc[:, :3] = d.xpos
        xfrc[:, 3:] = d.xquat            # MuJoCo 原生 [qw,qx,qy,qz]；body0=world
        sensors: dict = {}
        for i in range(m.nsensor):
            nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_SENSOR, i) or f"sensor{i}"
            adr, dim = int(m.sensor_adr[i]), int(m.sensor_dim[i])
            val = d.sensordata[adr:adr + dim]
            sensors[nm] = float(val[0]) if dim == 1 else val.tolist()
        ev, sess.events = sess.events, []
        return State(sim_time=float(d.time), qpos=d.qpos.copy(),
                     qvel=d.qvel.copy(), xfrc=xfrc, ctrl=d.ctrl.copy(),
                     sensors=sensors, events=ev, engine_tick_ms=sess.tick_ms)

    def write_command(self, h: Handle, cmd: Command) -> None:
        h.check_valid()
        sess: _Session = h.impl
        if cmd.kind != "ctrl":
            raise CapabilityError(f"MuJoCo 后端仅支持 kind='ctrl'，收到 {cmd.kind!r}")
        prefix = sess.robot_prefix.get(cmd.target, "")
        for act_name, v in cmd.values.items():
            full = prefix + act_name if prefix and "/" not in act_name else act_name
            aid = sess.obj_id(mujoco.mjtObj.mjOBJ_ACTUATOR, full)
            if v is None:
                continue
            lo, hi = sess.model.actuator_ctrlrange[aid]
            if sess.model.actuator_ctrllimited[aid]:
                v = float(np.clip(v, lo, hi))
            sess.data.ctrl[aid] = v

    def raycast(self, h: Handle, origin, direction):
        h.check_valid()
        sess: _Session = h.impl
        gid = np.zeros(1, dtype=np.int32)
        dist = mujoco.mj_ray(sess.model, sess.data, np.asarray(origin, dtype=float),
                             np.asarray(direction, dtype=float), None, 1, -1, gid)
        return {"dist": float(dist), "geom": int(gid[0])}

    def render_rgb(self, h: Handle, camera: str) -> np.ndarray:
        h.check_valid()
        sess: _Session = h.impl
        cid = sess.obj_id(mujoco.mjtObj.mjOBJ_CAMERA, camera)
        if sess.renderer is None:
            sess.renderer = mujoco.Renderer(sess.model, height=480, width=640)
        sess.renderer.update_scene(sess.data, camera=cid)
        return sess.renderer.render()

    def edit_scene(self, h: Handle, ops):
        raise CapabilityError(
            "runtime_edit（B14）待 EngineBackend Protocol v1.1 架构师确认后落码；"
            "当前 capabilities.runtime_edit=False，不静默 no-op")

    def scene_bodies(self, h: Handle) -> list[dict]:
        """协议 scene.bodies（mjModel 遍历；id=mjModel body 索引，M1a 无运行时
        编辑故天然稳定；B14 落码时由适配层维护稳定 id↔索引映射）。"""
        h.check_valid()
        m = h.impl.model
        kinds = {int(mujoco.mjtGeom.mjGEOM_PLANE): "plane",
                 int(mujoco.mjtGeom.mjGEOM_BOX): "box",
                 int(mujoco.mjtGeom.mjGEOM_SPHERE): "sphere",
                 int(mujoco.mjtGeom.mjGEOM_CYLINDER): "cylinder",
                 int(mujoco.mjtGeom.mjGEOM_CAPSULE): "capsule",
                 int(mujoco.mjtGeom.mjGEOM_MESH): "mesh"}
        out = []
        for b in range(m.nbody):
            name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) or f"body{b}"
            geoms = []
            for g in range(m.ngeom):
                if m.geom_bodyid[g] != b:
                    continue
                mesh = None
                if int(m.geom_type[g]) == int(mujoco.mjtGeom.mjGEOM_MESH):
                    mid = int(m.geom_dataid[g])
                    mesh = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_MESH, mid) or f"mesh{mid}"
                geoms.append({
                    "kind": kinds.get(int(m.geom_type[g]), "unknown"),
                    "size": m.geom_size[g].tolist(),
                    "pos": m.geom_pos[g].tolist(),
                    "quat": m.geom_quat[g].tolist(),
                    "rgba": m.geom_rgba[g].tolist(),
                    "mesh": mesh,
                })
            joint = None
            ja = int(m.body_jntadr[b])
            if ja >= 0:
                jname = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, ja) or f"joint{ja}"
                jtype = {int(mujoco.mjtJoint.mjJNT_FREE): "free",
                         int(mujoco.mjtJoint.mjJNT_HINGE): "hinge",
                         int(mujoco.mjtJoint.mjJNT_SLIDE): "slide"}.get(int(m.jnt_type[ja]), "ball")
                joint = {"name": jname, "type": jtype,
                         "axis": m.jnt_axis[ja].tolist(),
                         "range": m.jnt_range[ja].tolist()}
            parent = int(m.body_parentid[b]) if b > 0 else None
            out.append({"id": b, "name": name if b > 0 else "world",
                        "parent": parent, "geoms": geoms, "joint": joint})
        return out

    def scene_assets(self, h: Handle) -> list[dict]:
        """协议 §2.1 scene.assets 表（M1b assets 出口）：ghost-free 的 GLB 取件表。

        结构（协议已有字段，**不改冻结文本**）：
          [{"asset_id", "license", "license_url",
            "meshes": [{"name", "url", "triangles"}]}]
        - `name` == geom.mesh（**带机器人命名空间前缀**，如 `arm/base_so101_v2`）——
          视口 `_makeGeom` 用 `assets[].meshes[].name` 按名查表，前缀丢了整只手臂缺件；
        - `url` 走 L3 约定 `glb/<短名>.glb`（短名 = 去掉命名空间前缀，与 a5 转换器
          `export_meshes` 的产物文件名一致）；
        - `triangles` = 编译后 model.mesh_facenum（资产面数审计口径，A9 同源）。
        只导出**被 body.geoms 引用的可见 mesh**（纯碰撞/未被引用的 mesh 不进包）。
        """
        h.check_valid()
        sess: _Session = h.impl
        m = sess.model
        if not sess.robot_prefix:
            return []                        # 场景无资产机器人（只有地面/桌/方块）
        # 机器人场景名 → asset_id（mesh 前缀 == 机器人场景名）
        name_to_asset = {e.name: e.asset_id for e in sess.scene.entities
                         if e.kind == "robot"}
        prefix_to_asset = {p.rstrip("/"): name_to_asset.get(nm)
                           for nm, p in sess.robot_prefix.items()}
        if any(v is None for v in prefix_to_asset.values()):
            raise ValueError(f"robot_prefix 与场景实体不对应：{prefix_to_asset}")
        per_asset: dict[str, list[dict]] = {}
        seen: set[tuple[str, str]] = set()
        for b in range(m.nbody):
            for g in range(m.ngeom):
                if m.geom_bodyid[g] != b:
                    continue
                if int(m.geom_type[g]) != int(mujoco.mjtGeom.mjGEOM_MESH):
                    continue
                mid = int(m.geom_dataid[g])
                mname = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_MESH, mid)
                if not mname:
                    mname = f"mesh{mid}"
                ns = mname.split("/", 1)[0] if "/" in mname else ""
                aid = prefix_to_asset.get(ns)
                if aid is None:
                    raise ValueError(
                        f"mesh geom 名 {mname!r} 无命名空间前缀对应机器人实体"
                        f"（可用：{sorted(prefix_to_asset)}）——assets 表无法归属")
                if (aid, mname) in seen:
                    continue
                seen.add((aid, mname))
                info = asset_info(aid)     # 查无资产/判不出许可 → 显式报错
                per_asset.setdefault(aid, []).append({
                    "name": mname,
                    "url": mesh_url(aid, mname),
                    "triangles": int(m.mesh_facenum[mid]),
                })
        out = []
        for aid in sorted(per_asset):        # 顺序确定性（可复现）
            info = asset_info(aid)
            out.append({
                "asset_id": aid,
                "license": info["license"],
                "license_url": info["license_url"],
                "meshes": per_asset[aid],
            })
        return out

    def layouts(self, h: Handle) -> tuple[list[str], list[str]]:
        """qpos/qvel 逐元素命名（协议 §2.1：不猜顺序；free 7/6 维）。"""
        h.check_valid()
        m = h.impl.model
        qpos_l, qvel_l = [], []
        for j in range(m.njnt):
            jn = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j) or f"joint{j}"
            t = int(m.jnt_type[j])
            if t == int(mujoco.mjtJoint.mjJNT_FREE):
                qpos_l += [f"{jn}.{s}" for s in ("x", "y", "z", "qw", "qx", "qy", "qz")]
                qvel_l += [f"{jn}.{s}" for s in ("vx", "vy", "vz", "wx", "wy", "wz")]
            elif t in (int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE)):
                qpos_l.append(jn)
                qvel_l.append(jn + "_v")
            elif t == int(mujoco.mjtJoint.mjJNT_BALL):
                qpos_l += [f"{jn}.{s}" for s in ("qw", "qx", "qy", "qz")]
                qvel_l += [f"{jn}.{s}" for s in ("wx", "wy", "wz")]
        return qpos_l, qvel_l

    def snapshot(self, h: Handle) -> dict:
        h.check_valid()
        sess: _Session = h.impl
        st = self.read_state(h)
        return {
            "type": "state", "seq": sess.seq, "sim_time": st.sim_time,
            "qpos": st.qpos.tolist(), "qvel": st.qvel.tolist(),
            "xfrc": st.xfrc.ravel().tolist(), "sensors": st.sensors,
            "ctrl": st.ctrl.tolist(), "engine_tick_ms": st.engine_tick_ms,
            "events": st.events,
        }