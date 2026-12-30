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
    def contact_pairs(self, *, include_scene: bool = True) -> list[dict]:
        out = []
        for i in range(self._d.ncon):
            c = self._d.contact[i]
            g1 = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_GEOM,
                                   int(c.geom1)) or f"geom{c.geom1}"
            g2 = mujoco.mj_id2name(self._m, mujoco.mjtObj.mjOBJ_GEOM,
                                   int(c.geom2)) or f"geom{c.geom2}"
            if not include_scene and not (g1.startswith(self.prefix)
                                          or g2.startswith(self.prefix)):
                continue
            out.append({"g1": g1, "g2": g2, "dist_m": float(c.dist),
                        "penetration": bool(c.dist < 0)})
        return out

    def penetration_report(self) -> dict:
        pairs = self.contact_pairs()
        peps = [p for p in pairs if p["penetration"]]
        worst = min((p["dist_m"] for p in peps), default=0.0)
        return {"n_contacts": len(pairs), "n_penetrations": len(peps),
                "worst_m": worst, "pairs": peps}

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
