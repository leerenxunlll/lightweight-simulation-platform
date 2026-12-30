# -*- coding: utf-8 -*-
"""RobotView：L1 MuJoCo 侧机器人视图实现（L5 Robot 门面的引擎落地）。

层纪律：唯一允许 import 引擎的层是 backends/。L5 `lulusim.robot.Robot` 只做
门面转发（duck-typing 到 `_Session.robot_view(name)`），自身零引擎 import。

覆盖契约项：
  - B6：tcp site 元数据 + get_tcp()/get_ee_pose()/get_ee_envelope()
  - B8：reset("home") **只复位本机器人关节段**（API-025：attach 后 key_qpos
    是全模型帧，freejoint 段=搭建位形，mj_resetDataKeyframe 会静默回滚场上
    自由体——禁用）+ contact_pairs/penetration_report/check_self_collision
  - G2：qpos_slice / dof_slice / ctrl_slice 暴露（禁止用户裸切）
  - B9：一切未知名显式 NameNotFoundError 带可用名列表
  - G6：set_ctrl 语义名寻址 + ctrlrange 自动 clamp
"""
from __future__ import annotations

import mujoco
import numpy as np

from ...core.types import CapabilityError, NameNotFoundError


class RobotView:
    """由 `_Session.robot_view(name)` 构造；生命周期随会话（不缓存跨会话引用）。"""

    def __init__(self, sess, name: str):
        self._sess = sess
        self.name = name
        self.prefix = sess.robot_prefix.get(name)
        if self.prefix is None:
            raise NameNotFoundError("robot", name, sorted(sess.robot_prefix))
        self.asset_id = next((e.asset_id for e in sess.scene.entities
                              if e.kind == "robot" and e.name == name), None)

    # ---- 模型/数据引用（动态取：recompile 后 session 换新 model/data） ----
    @property
    def _m(self):
        return self._sess.model

    @property
    def _d(self):
        return self._sess.data

    # ---- 名字表（按 prefix 归属本机器人） ----
    def _prefixed(self, objtype, n: int) -> list[str]:
        out = []
        for i in range(n):
            nm = mujoco.mj_id2name(self._m, objtype, i)
            if nm and nm.startswith(self.prefix):
                out.append(nm[len(self.prefix):])
        return out

    @property
    def joint_names(self) -> list[str]:
        return self._prefixed(mujoco.mjtObj.mjOBJ_JOINT, self._m.njnt)

    @property
    def actuator_names(self) -> list[str]:
        return self._prefixed(mujoco.mjtObj.mjOBJ_ACTUATOR, self._m.nu)

    @property
    def tcp_site(self) -> str:
        """B6：资产元数据必带 tcp site（A11 体检过）；运行时仍显式校验。"""
        sid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_SITE,
                                self.prefix + "tcp")
        if sid < 0:
            raise NameNotFoundError(
                "site(tcp)", self.prefix + "tcp",
                self._prefixed(mujoco.mjtObj.mjOBJ_SITE, self._m.nsite))
        return self.prefix + "tcp"

    # ---- G2 切片 ----
    def _joint_adr_slice(self, table: str) -> slice:
        adrs = [int(getattr(self._m, table)[mujoco.mj_name2id(
            self._m, mujoco.mjtObj.mjOBJ_JOINT, self.prefix + jn)])
            for jn in self.joint_names]
        if not adrs:
            return slice(0, 0)
        return slice(min(adrs), max(adrs) + 1)

    @property
    def qpos_slice(self) -> slice:
        return self._joint_adr_slice("jnt_qposadr")

    @property
    def dof_slice(self) -> slice:
        return self._joint_adr_slice("jnt_dofadr")

    @property
    def ctrl_slice(self) -> slice:
        ids = [mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_ACTUATOR,
                                 self.prefix + an) for an in self.actuator_names]
        if not ids:
            return slice(0, 0)
        return slice(min(ids), max(ids) + 1)

    # ---- B6 TCP / 末端位姿 / 包络 ----
    def _tcp_sid(self) -> int:
        return mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_SITE,
                                 self.tcp_site)

    def get_tcp(self) -> np.ndarray:
        """TCP（指尖夹持中心）世界位置 m = tcp site xpos 直取。"""
        return self._d.site_xpos[self._tcp_sid()].copy()

    def get_ee_pose(self) -> np.ndarray:
        """末端位姿 4×4 齐次矩阵（tcp site 世界系 xpos+xmat）。"""
        sid = self._tcp_sid()
        T = np.eye(4)
        T[:3, :3] = self._d.site_xmat[sid].reshape(3, 3)
        T[:3, 3] = self._d.site_xpos[sid]
        return T

    def get_ee_envelope(self) -> dict:
        """B6：末端 geom 包络（安全下探用）——tcp 局部系 AABB。

        取 tcp site 所属 body + 其直接子 body（手指类）的可碰撞 geom
        （contype/conaffinity 均 0 的纯视觉 geom 不计），顶点世界位姿
        变换到 tcp 系取包围盒。返回 {"lo","hi","in_tcp_frame"}。
        """
        sid = self._tcp_sid()
        tcp_pos = self._d.site_xpos[sid]
        R = self._d.site_xmat[sid].reshape(3, 3)
        owner = int(self._m.site_bodyid[sid])
        bodies = {owner}
        for b in range(1, self._m.nbody):
            if int(self._m.body_parentid[b]) == owner:
                bodies.add(b)
        pts = []
        for g in range(self._m.ngeom):
            if int(self._m.geom_bodyid[g]) not in bodies:
                continue
            if self._m.geom_contype[g] == 0 and self._m.geom_conaffinity[g] == 0:
                continue
            c = self._d.geom_xpos[g]
            Rg = self._d.geom_xmat[g].reshape(3, 3)
            sz = self._m.geom_size[g]
            t = int(self._m.geom_type[g])
            if t == int(mujoco.mjtGeom.mjGEOM_BOX):
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        for sz2 in (-1, 1):
                            pts.append(Rg @ np.array([sx * sz[0], sy * sz[1],
                                                      sz2 * sz[2]]) + c)
            elif t == int(mujoco.mjtGeom.mjGEOM_SPHERE):
                pts.append(c + Rg @ np.array([sz[0], 0, 0]))
                pts.append(c - Rg @ np.array([sz[0], 0, 0]))
            else:
                # 简化：圆柱/胶囊/网格用轴对齐局部半高+半径（保守外扩）
                h = sz[1] + sz[0]
                pts.append(c + Rg @ np.array([0, 0, h]))
                pts.append(c - Rg @ np.array([0, 0, h]))
        if not pts:
            return {"lo": np.zeros(3), "hi": np.zeros(3), "in_tcp_frame": True,
                    "note": "末端无可碰撞 geom"}
        pts = np.array(pts)
        local = (pts - tcp_pos) @ R          # 世界 → tcp 局部（R^T (p-c)）
        return {"lo": local.min(axis=0), "hi": local.max(axis=0),
                "in_tcp_frame": True}

    # ---- B8 reset（API-025 裁定：只复位本机器人关节段） ----
    def reset(self, key: str = "home") -> None:
        """复位到命名 keyframe —— **只写本机器人 qpos/ctrl 段**（B8/API-025）。

        attach 后 key_qpos 是全模型帧（freejoint 段=搭建位形），
        mj_resetDataKeyframe 会静默回滚场上自由体 → 禁用。
        """
        kid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_KEY,
                                self.prefix + key)
        if kid < 0:
            raise NameNotFoundError(
                "keyframe", self.prefix + key,
                self._prefixed(mujoco.mjtObj.mjOBJ_KEY, self._m.nkey))
        qs = self.qpos_slice
        kq = np.array(self._m.key_qpos[kid])[qs]
        self._d.qpos[qs] = kq
        if self._m.key_ctrl.shape[0] > kid and self._m.nu:
            cs = self.ctrl_slice
            self._d.ctrl[cs] = np.array(self._m.key_ctrl[kid])[cs]
        mujoco.mj_forward(self._m, self._d)

    # ---- 姿态/速度/质量 可读查询（R1 判据「姿态可读」公开面；quad 主用） ----
    def get_pose(self) -> dict:
        """本体（free/base 关节）世界位姿：{"pos":[x,y,z], "quat":[qw,qx,qy,qz]}。

        freejoint 段 qpos 前 7 维直读（quat 序 = 协议 [qw,qx,qy,qz]，MuJoCo 原生
        同序）；无 freejoint 的臂类机器人返回 base body 位姿（xpos/xquat）。
        """
        m, d = self._m, self._d
        for jn in self.joint_names:
            jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, self.prefix + jn)
            if jid >= 0 and int(m.jnt_type[jid]) == int(mujoco.mjtJoint.mjJNT_FREE):
                qa = int(m.jnt_qposadr[jid])
                return {"pos": [float(v) for v in d.qpos[qa:qa + 3]],
                        "quat": [float(v) for v in d.qpos[qa + 3:qa + 7]]}
        bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY,
                                self.prefix + self.name)
        if bid < 0:
            bid = int(m.site_bodyid[mujoco.mj_name2id(
                m, mujoco.mjtObj.mjOBJ_SITE, self.tcp_site)])
        return {"pos": [float(v) for v in d.xpos[bid]],
                "quat": [float(v) for v in d.xquat[bid]]}

    def get_twist(self) -> dict:
        """本体速度（freejoint 段 qvel 前 6 维）：{"lin":[vx,vy,vz], "ang":[wx,wy,wz]}。

        非 freejoint 机器人（臂）：lin/ang 取 base body 段（一般恒 0），显式可查
        不假装没有。"""
        m, d = self._m, self._d
        for jn in self.joint_names:
            jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, self.prefix + jn)
            if jid >= 0 and int(m.jnt_type[jid]) == int(mujoco.mjtJoint.mjJNT_FREE):
                da = int(m.jnt_dofadr[jid])
                return {"lin": [float(v) for v in d.qvel[da:da + 3]],
                        "ang": [float(v) for v in d.qvel[da + 3:da + 6]]}
        return {"lin": [0.0, 0.0, 0.0], "ang": [0.0, 0.0, 0.0]}

    @property
    def mass(self) -> float:
        """本体（含全部子 body/geom）总质量 kg——悬停推力前馈 mg/4 的数据源。"""
        bid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_BODY,
                                self.prefix + self.name)
        if bid < 0:
            for bn in self.body_names:
                b = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_BODY,
                                      self.prefix + bn)
                if b >= 0:
                    bid = b
                    break
        if bid < 0:
            raise NameNotFoundError("body", self.prefix + self.name,
                                    [self.prefix + bn for bn in self.body_names])
        return float(self._m.body_mass[bid])

    # ---- G6 控制（语义名寻址 + clamp） ----
    def set_ctrl(self, values: dict) -> None:
        for an, v in values.items():
            aid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_ACTUATOR,
                                    self.prefix + an)
            if aid < 0:
                raise NameNotFoundError("actuator", an, self.actuator_names)
            v = float(v)
            if self._m.actuator_ctrllimited[aid]:
                lo, hi = self._m.actuator_ctrlrange[aid]
                v = float(np.clip(v, lo, hi))
            self._d.ctrl[aid] = v

    def get_ctrl(self) -> dict:
        out = {}
        for an in self.actuator_names:
            aid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_ACTUATOR,
                                    self.prefix + an)
            out[an] = float(self._d.ctrl[aid])
        return out

    def get_joint_positions(self) -> dict:
        out = {}
        for jn in self.joint_names:
            jid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_JOINT,
                                    self.prefix + jn)
            out[jn] = float(self._d.qpos[int(self._m.jnt_qposadr[jid])])
        return out

    # ---- B7：set_gravcomp（走 spec+recompile+按名状态迁移，ARCH-GRAV-001） ----
    @property
    def body_names(self) -> list[str]:
        """本机器人全部 body 短名（前缀过滤；gravcomp 可选项全集）。"""
        return self._prefixed(mujoco.mjtObj.mjOBJ_BODY, self._m.nbody)

    def get_gravcomp(self) -> dict:
        """当前 body 级 gravcomp 读回值（**必要非充分**——生效必须看物理量
        qfrc_gravcomp / 沉降，ARCH-GRAV-001）。"""
        out = {}
        for bn in self.body_names:
            bid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_BODY,
                                    self.prefix + bn)
            out[bn] = float(self._m.body_gravcomp[bid])
        return out

    def set_gravcomp(self, enabled: bool = True, *, bodies: list[str] | None = None,
                     path: str = "spec") -> dict:
        """B7：运行时开关重力补偿 —— **必须走 spec 声明 + recompile**（ARCH-GRAV-001）。

        编译后直改 `m.body_gravcomp` 数组静默无效（读回正常但 qfrc_gravcomp 恒 0）
        → 本方法拒绝该路径：改 MjSpec body.gravcomp 值 → spec.compile() →
        按名状态迁移（与 B14 同一套 `_Session.recompile`）。

        bodies: 短名列表（默认=本机器人全部 body）。
        path: 仅 "spec"（默认，唯一生效路径）。传 "model_array"（编译后直改
        m.body_gravcomp 数组）→ **显式 CapabilityError 拒绝**（ARCH-GRAV-001：
        该路径读回正常但 qfrc_gravcomp 恒 0，静默无效即 FAIL）。

        返回 {"applied": bool, "path": "spec_recompile", "bodies": [...],
              "migration": MigrationReport.as_dict()}
        """
        if path != "spec":
            raise CapabilityError(
                f"set_gravcomp(path={path!r}) 被拒绝：编译后直改 m.body_gravcomp 数组"
                "静默无效（ARCH-GRAV-001 四路径实测：读回=1 但 qfrc_gravcomp 恒 0）；"
                "唯一生效路径是 spec 声明 + compile —— 请用默认 path='spec'")
        names = list(bodies) if bodies is not None else self.body_names
        missing = [n for n in names if n not in set(self.body_names)]
        if missing:
            raise NameNotFoundError("body", missing[0], self.body_names)
        spec = self._sess.spec
        for bn in names:
            b = spec.body(self.prefix + bn)     # 按名寻址（recompile 前 spec 仍有效）
            b.gravcomp = 1.0 if enabled else 0.0
        rep = self._sess.recompile(what="set_gravcomp")
        return {"applied": True, "path": "spec_recompile",
                "gravcomp": 1.0 if enabled else 0.0, "bodies": names,
                "migration": rep.as_dict()}

    # ---- B8 自碰撞 / 穿透检查 ----
    def _geom_mine(self, gid: int) -> bool:
        """geom 是否属于本机器人——归因走 **body 名前缀**，不走 geom 名。

        教训（API-031 落码实测）：MJCF 资产里大量碰撞 geom 无名，引擎自动命名
        "geom32"——按 geom 名判前缀会把 arm/gripper 下的无名 geom 误归 scene。
        body 才是命名空间单元（G1：prefix = robot 名 + "/"，子 body 逐级继承）。
        """
        bn = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_BODY,
                               int(self._m.geom_bodyid[gid]))
        if bn and bn.startswith(self.prefix):
            return True
        # 无名 body（引擎 "body-1" 类）兜底：父链上溯一级再判
        bid = int(self._m.geom_bodyid[gid])
        while bid > 0:
            bn = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_BODY, bid)
            if bn:
                return bn.startswith(self.prefix)
            bid = int(self._m.body_parentid[bid])
        return False

    def contact_pairs(self, *, include_scene: bool = True) -> list[dict]:
        """接触对（dist<0 = 穿透）。每条带 `scope` 归因（API-031 裁定）：
        "robot"=本体↔本体 / "robot_scene"=本体↔场景 / "scene"=场景↔场景
        （与本机器人无关——穿桌注入/reset 后残留的 table↔cube 类静止对）。
        归因按 geom 所属 body 名前缀（无名 geom 的坑见 _geom_mine）。
        include_scene=False 只返回机器人相关对（本体↔本体 + 本体↔场景）。"""
        out = []
        for i in range(self._d.ncon):
            c = self._d.contact[i]
            g1 = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_GEOM,
                                   int(c.geom1)) or f"geom{c.geom1}"
            g2 = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_GEOM,
                                   int(c.geom2)) or f"geom{c.geom2}"
            mine1 = self._geom_mine(int(c.geom1))
            mine2 = self._geom_mine(int(c.geom2))
            if not include_scene and not (mine1 or mine2):
                continue
            scope = ("robot" if (mine1 and mine2)
                     else "robot_scene" if (mine1 or mine2) else "scene")
            out.append({"g1": g1, "g2": g2, "dist_m": float(c.dist),
                        "penetration": bool(c.dist < 0), "scope": scope})
        return out

    def penetration_report(self, *, include_scene: bool = True) -> dict:
        """穿透报告（API-031）：默认口径不动（include_scene=True 全量对），但每
        对带 scope 归因；顶层新增 `worst_robot_m`（只取机器人相关对的最深穿透，
        无则 0.0）——外部判「机器人是否穿透」不再被场景静止对污染。"""
        pairs = self.contact_pairs(include_scene=include_scene)
        peps = [p for p in pairs if p["penetration"]]
        worst = min((p["dist_m"] for p in peps), default=0.0)
        worst_robot = min((p["dist_m"] for p in peps
                           if p["scope"] != "scene"), default=0.0)
        return {"n_contacts": len(pairs), "n_penetrations": len(peps),
                "worst_m": worst, "worst_robot_m": worst_robot, "pairs": peps}

    def check_self_collision(self, qpos: dict | None = None) -> dict:
        """B8：给定位形（默认当前）→ 设 qpos → mj_forward → 穿透报告。

        读完恢复原 qpos（读无副作用，B4 契约精神）。
        """
        if qpos is None:
            return self.penetration_report()
        m, d = self._m, self._d
        saved = d.qpos.copy()
        try:
            for jn, v in qpos.items():
                jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT,
                                        self.prefix + jn)
                if jid < 0:
                    raise NameNotFoundError("joint", jn, self.joint_names)
                d.qpos[int(m.jnt_qposadr[jid])] = float(v)
            mujoco.mj_forward(m, d)
            rep = self.penetration_report()
        finally:
            d.qpos[:] = saved
            mujoco.mj_forward(m, d)
        return rep

    # ---- B10 原语支撑（L1 引擎面，读无副作用；算法在 L4 tasks/primitives.py） ----
    @property
    def chain_joint_names(self) -> list[str]:
        """tcp 所属 body 祖先链上的关节短名（IK 可动关节=链上关节，排除夹爪指）。"""
        m = self._m
        b = int(m.site_bodyid[self._tcp_sid()])
        bodies = set()
        while b != 0:
            bodies.add(b)
            b = int(m.body_parentid[b])
        out = []
        for j in range(m.njnt):
            if int(m.jnt_bodyid[j]) in bodies:
                nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, j)
                if nm and nm.startswith(self.prefix):
                    out.append(nm[len(self.prefix):])
        return out

    def joint_limits(self, names: list[str] | None = None) -> dict:
        """关节限位（rad；无限位关节 limited=False 记 ±inf 之外显式标记）。"""
        names = list(names) if names is not None else self.joint_names
        out = {}
        for jn in names:
            jid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_JOINT,
                                    self.prefix + jn)
            if jid < 0:
                raise NameNotFoundError("joint", jn, self.joint_names)
            lim = bool(self._m.jnt_limited[jid])
            lo, hi = (float(self._m.jnt_range[jid][0]),
                      float(self._m.jnt_range[jid][1])) if lim else (-float("inf"),
                                                                      float("inf"))
            out[jn] = {"lo": lo, "hi": hi, "limited": lim}
        return out

    def _apply_joints(self, qpos: dict) -> bool:
        """临时写 qpos（调用方负责保存/恢复 + mj_forward）。未知名 → NameNotFoundError。"""
        for jn, v in qpos.items():
            jid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_JOINT,
                                    self.prefix + jn)
            if jid < 0:
                raise NameNotFoundError("joint", jn, self.joint_names)
            self._d.qpos[int(self._m.jnt_qposadr[jid])] = float(v)
        return True

    def fk(self, qpos: dict | None = None, *, frame: str = "tcp") -> dict:
        """B10 FK：给定位形（关节短名→rad；None=当前）→ 末端世界位姿。

        frame="tcp"（默认，指尖夹持中心，B6）/ "palm"（末端 body 原点，显式且
        文档写清 palm−tcp 差值——B6 教训）。读无副作用（恢复原 qpos）。
        返回 {"pos":[x,y,z], "quat":[qw,qx,qy,qz], "mat":4x4 嵌套 list,
             "frame": "tcp"|"palm", "joints": {短名: rad}}。
        """
        if frame not in ("tcp", "palm"):
            raise ValueError(f"frame 须 'tcp'|'palm'，收到 {frame!r}（B6：默认 tcp）")
        m, d = self._m, self._d
        saved = d.qpos.copy()
        try:
            if qpos:
                self._apply_joints(qpos)
            mujoco.mj_forward(m, d)
            sid = self._tcp_sid()
            if frame == "tcp":
                pos = d.site_xpos[sid].copy()
                R = d.site_xmat[sid].reshape(3, 3).copy()
            else:
                bid = int(m.site_bodyid[sid])
                pos = d.xpos[bid].copy()
                R = d.xmat[bid].reshape(3, 3).copy()
            q = np.zeros(4)
            mujoco.mju_mat2Quat(q, R.ravel())
            T = np.eye(4)
            T[:3, :3] = R
            T[:3, 3] = pos
            joints = {jn: float(v) for jn, v in
                      self._joints_at(d).items()}
            return {"pos": [float(x) for x in pos],
                    "quat": [float(x) for x in q],
                    "mat": T.tolist(), "frame": frame, "joints": joints}
        finally:
            d.qpos[:] = saved
            mujoco.mj_forward(m, d)

    def _joints_at(self, d) -> dict:
        out = {}
        for jn in self.joint_names:
            jid = mujoco.mj_name2id(self._m, mujoco.mjtObj.mjOBJ_JOINT,
                                    self.prefix + jn)
            out[jn] = float(d.qpos[int(self._m.jnt_qposadr[jid])])
        return out

    def tcp_jacobian(self, qpos: dict | None = None, *,
                     frame: str = "tcp") -> dict:
        """B10 IK 支撑：末端位置雅可比（世界系 3×k，列序 = chain_joint_names）。

        返回 {"pos":[3], "jac": [[…]×3], "joints": [短名…], "frame": …}；
        读无副作用。
        """
        if frame not in ("tcp", "palm"):
            raise ValueError(f"frame 须 'tcp'|'palm'，收到 {frame!r}")
        m, d = self._m, self._d
        saved = d.qpos.copy()
        try:
            if qpos:
                self._apply_joints(qpos)
            mujoco.mj_forward(m, d)
            sid = self._tcp_sid()
            jp = np.zeros((3, m.nv))
            jr = np.zeros((3, m.nv))
            if frame == "tcp":
                mujoco.mj_jacSite(m, d, jp, jr, sid)
                pos = d.site_xpos[sid].copy()
            else:
                bid = int(m.site_bodyid[sid])
                mujoco.mj_jac(m, d, jp, jr, d.xpos[bid], bid)
                pos = d.xpos[bid].copy()
            names, cols = [], []
            for jn in self.chain_joint_names:
                jid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT,
                                        self.prefix + jn)
                if int(m.jnt_type[jid]) not in (
                        int(mujoco.mjtJoint.mjJNT_HINGE),
                        int(mujoco.mjtJoint.mjJNT_SLIDE)):
                    continue
                names.append(jn)
                cols.append(int(m.jnt_dofadr[jid]))
            J = jp[:, cols] if cols else np.zeros((3, 0))
            Jr = jr[:, cols] if cols else np.zeros((3, 0))
            if frame == "tcp":
                R = d.site_xmat[sid].reshape(3, 3).copy()
            else:
                R = d.xmat[int(m.site_bodyid[sid])].reshape(3, 3).copy()
            q = np.zeros(4)
            mujoco.mju_mat2Quat(q, R.ravel())
            return {"pos": [float(x) for x in pos], "jac": J.tolist(),
                    "jac_rot": Jr.tolist(), "mat": R.tolist(),
                    "quat": [float(x) for x in q],
                    "joints": names, "frame": frame}
        finally:
            d.qpos[:] = saved
            mujoco.mj_forward(m, d)

    def sweep_penetration(self, q_from: dict, q_to: dict, *,
                          samples: int = 61) -> dict:
        """B10 safe_descend / A7 扫掠：关节空间线性插值 samples 点，逐点 FK +
        穿透检查（复用 showcase 61 采样方法）。读无副作用。

        API-031 正解：只查**机器人相关**接触对（include_scene=False）——场景
        静止对（table↔cube 微穿等）与本体的运动无关，混进来会让空旷目标也
        blocked（架构师 main 实测：blocked_at=table↔cube）。

        返回 {"samples", "n_penetrations", "worst_m", "first_hit", "pairs"}；
        first_hit = {"index": i, "t": 0..1, "g1","g2","dist_m","scope"} | None。
        """
        if samples < 2:
            raise ValueError("samples 须 ≥2（扫掠至少两点）")
        cur = self.get_joint_positions()
        a = {**cur, **{k: float(v) for k, v in q_from.items()}}
        b = {**cur, **{k: float(v) for k, v in q_to.items()}}
        keys = sorted(set(a) | set(b))
        m, d = self._m, self._d
        saved = d.qpos.copy()
        worst = 0.0
        first = None
        hit_pairs: list[dict] = []
        seen = set()
        try:
            for i in range(samples):
                t = i / (samples - 1)
                self._apply_joints({k: a[k] + t * (b[k] - a[k]) for k in keys})
                mujoco.mj_forward(m, d)
                # API-031：扫掠只看机器人相关接触（场景静止对不归因给运动）
                rep = self.penetration_report(include_scene=False)
                for pr in rep["pairs"]:
                    key = (pr["g1"], pr["g2"])
                    if key not in seen:
                        seen.add(key)
                        hit_pairs.append(pr)
                    worst = min(worst, pr["dist_m"])
                    if first is None:
                        first = {"index": i, "t": t, **pr}
        finally:
            d.qpos[:] = saved
            mujoco.mj_forward(m, d)
        return {"samples": int(samples), "n_penetrations": len(hit_pairs),
                "worst_m": float(worst), "first_hit": first,
                "pairs": hit_pairs}
