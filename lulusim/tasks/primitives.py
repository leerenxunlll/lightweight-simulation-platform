# -*- coding: utf-8 -*-
"""L4 任务层原语集（B10 交付，b5）：ik / fk / servo_to_pose /
wait_until_reached / safe_descend。

层纪律：本模块属 L4，**零引擎 import**（只依赖 numpy + L5 Robot 门面 /
L1 RobotView 已暴露的 duck-typing 查询面；单测 `test_layer_discipline_...` 校验）。

契约锚点（ARCH-M1-001 §2b API-008/012/015/016 + 高见远批复①e）：
  - `ik(target, frame="tcp")` **默认 frame="tcp"**（指尖夹持中心，B6 三层防线
    之任务层）；`frame="palm"` 显式且文档写清 palm − 指尖差值（so101 实测
    ‖Δtcp‖ = 101.9mm，palm 原点在末端 body 原点）；
  - **限位感知**：IK 解先按关节限位 box 约束（投影 + 限速步长），`at_limit`
    列出顶到限位的关节（showcase 记录 9 教训：解在限位外=夹空）；
  - **奇异处理**（API-012）：雅可比 SVD 截断（小奇异值阻尼零化）+ 单步｜Δq｜
    限速，奇异位形下不炸、不跳变；
  - `wait_until_reached`（API-016）**臂/车/无人机共用**：对任意 measure 回调
    轮询到位（默认 measure = TCP 位置）；
  - `safe_descend`（API-015）**内置扫掠碰撞检查**：复用 showcase 61 采样方法
    （关节空间线性插值 → 逐点 FK 穿透检查），撞则回退到最深的无碰撞位形。
"""
from __future__ import annotations

import numpy as np

_DEFAULT_MAX_ITERS = 100
_DEFAULT_POS_TOL = 1e-4
_DEFAULT_ROT_TOL = 1e-3
_DEFAULT_DAMPING = 0.05
_DEFAULT_MAX_STEP = 0.25          # rad / 迭代（限速，API-012）
_SWEEP_SAMPLES = 61               # A7 / showcase 61 采样


# ---------------------------------------------------------------- FK
def fk(robot, qpos: dict | None = None, *, frame: str = "tcp") -> dict:
    """正运动学：给定位形（关节短名→rad；None=当前）→ 末端世界位姿。

    `frame="tcp"`（默认，指尖夹持中心）| `"palm"`（末端 body 原点）。
    读无副作用（恢复原 qpos）。`palm` 与 `tcp` 差值是 B6 教训：so101 上
    ‖tcp − palm‖ = 101.9mm（指尖底=palm −0.11 量级），按 palm 当指尖用会
    插桌 30mm —— 所以默认 tcp。
    """
    return robot._view.fk(qpos, frame=frame)


# ---------------------------------------------------------------- IK
def _quat_err_rotvec(q_target, R_cur) -> np.ndarray:
    """目标四元数 [qw,qx,qy,qz] 相对当前姿态 R_cur 的旋转误差向量（世界系）。"""
    w, x, y, z = q_target
    n = np.sqrt(w * w + x * x + y * y + z * z)
    if n < 1e-12:
        raise ValueError("quat 模长为零")
    w, x, y, z = w / n, x / n, y / n, z / n
    # 目标旋转矩阵（[qw,qx,qy,qz] 约定，与平台一致）
    Rt = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    Re = Rt @ R_cur.T
    tr = np.clip((np.trace(Re) - 1.0) / 2.0, -1.0, 1.0)
    ang = float(np.arccos(tr))
    if ang < 1e-9:
        return np.zeros(3)
    v = np.array([Re[2, 1] - Re[1, 2], Re[0, 2] - Re[2, 0], Re[1, 0] - Re[0, 1]])
    s = np.sin(ang)
    if abs(s) < 1e-9:
        v = np.array([1.0, 0.0, 0.0])
        return ang * v
    return ang * v / (2.0 * s)


def ik(robot, target, *, frame: str = "tcp", quat: list | None = None,
       q0: dict | None = None, max_iters: int = _DEFAULT_MAX_ITERS,
       pos_tol: float = _DEFAULT_POS_TOL, rot_tol: float = _DEFAULT_ROT_TOL,
       damping: float = _DEFAULT_DAMPING,
       max_step: float = _DEFAULT_MAX_STEP) -> dict:
    """数值逆运动学（限位感知 + SVD 截断阻尼 + 单步限速，API-012）。

    target: 世界系 3 元位置 m（`frame="tcp"` 默认=指尖夹持中心）。
    quat:   可选目标姿态 [qw,qx,qy,qz]（不给=只解位置，姿态任其自由）。
    q0:     可选初值（关节短名→rad；默认用当前关节位形）。

    返回（**不抛异常做控制流**——收敛与否是可断言的结果）：
    `{"q", "pos", "quat", "error_m", "rot_error_rad", "iterations",
      "converged", "at_limit", "frame", "joints"}`。
    限位感知：解被 box 投影在 `[lo, hi]` 内；`at_limit` 列出被顶到限位的关节
    （解在限位外 = 不可达的机械原因，showcase 记录 9）。
    """
    v = robot._view
    target = np.asarray(target, dtype=float).reshape(3)
    names = list(v.chain_joint_names)
    if not names:
        raise ValueError("机器人 tcp 链上无可动关节（chain_joint_names 为空）")
    lim = v.joint_limits(names)
    lo = np.array([lim[n]["lo"] for n in names])
    hi = np.array([lim[n]["hi"] for n in names])
    cur_pos = robot.get_joint_positions()
    q = np.array([float((q0 or {}).get(n, cur_pos[n])) for n in names])
    q = np.clip(q, lo, hi)
    q = {n: float(q[i]) for i, n in enumerate(names)}

    err = float("inf")
    rot_err = 0.0
    at_limit: list[str] = []
    iters = 0
    ok = False
    for it in range(max_iters):
        iters = it + 1
        j = v.tcp_jacobian(q, frame=frame)
        p = np.asarray(j["pos"], dtype=float)
        e = target - p
        err = float(np.sqrt(e @ e))
        Jp = np.asarray(j["jac"], dtype=float)
        cols = list(j["joints"])
        er = np.zeros(3)
        if quat is not None:
            R = np.asarray(j["mat"], dtype=float)
            er = _quat_err_rotvec(quat, R)
            rot_err = float(np.sqrt(er @ er))
        if err <= pos_tol and (quat is None or rot_err <= rot_tol):
            ok = True
            break
        if not cols:
            break
        if quat is None:
            J = Jp
            e6 = e
        else:
            J = np.vstack([Jp, np.asarray(j["jac_rot"], dtype=float)]) \
                if "jac_rot" in j else Jp
            e6 = np.concatenate([e, er]) if J.shape[0] == 6 else e
        # SVD 截断阻尼伪逆（API-012 奇异处理：小奇异值不放大）
        U, S, Vt = np.linalg.svd(J, full_matrices=False)
        sinv = np.where(S > 1e-3, S / (S ** 2 + damping ** 2), 0.0)
        dq_chain = Vt.T @ (sinv * (U.T @ e6))
        dq = np.zeros(len(names))
        for k, cn in enumerate(cols):
            if cn in names:
                dq[names.index(cn)] = dq_chain[k]
        m = float(np.max(np.abs(dq))) if dq.size else 0.0
        if m > max_step:
            dq *= max_step / m
        qv = np.clip(np.array([q[n] for n in names]) + dq, lo, hi)
        q = {n: float(qv[i]) for i, n in enumerate(names)}

    j = v.tcp_jacobian(q, frame=frame)
    p = np.asarray(j["pos"], dtype=float)
    err = float(np.linalg.norm(target - p))
    for i, n in enumerate(names):
        if lim[n]["limited"] and (abs(q[n] - lo[i]) < 1e-6
                                  or abs(q[n] - hi[i]) < 1e-6):
            at_limit.append(n)
    R = np.asarray(j["mat"], dtype=float)
    if quat is not None:                  # 以最终 q 的姿态重报旋转误差（含 max_iters=0）
        rot_err = float(np.linalg.norm(_quat_err_rotvec(quat, R)))
        ok = bool(err <= pos_tol and rot_err <= rot_tol)
    q_cur = np.zeros(4)
    w = np.sqrt(max(0.0, 1.0 + R[0, 0] + R[1, 1] + R[2, 2])) / 2.0
    if w > 1e-8:
        q_cur[0] = w
        q_cur[1] = (R[2, 1] - R[1, 2]) / (4 * w)
        q_cur[2] = (R[0, 2] - R[2, 0]) / (4 * w)
        q_cur[3] = (R[1, 0] - R[0, 1]) / (4 * w)
    return {
        "q": q, "pos": [float(x) for x in p],
        "quat": [float(x) for x in q_cur],
        "error_m": err, "rot_error_rad": float(rot_err),
        "iterations": int(iters), "converged": bool(ok),
        "at_limit": at_limit, "frame": frame, "joints": names,
    }


# ---------------------------------------------------------------- 到位检测（API-016）
def wait_until_reached(sim, target=None, *, robot=None, frame: str = "tcp",
                       tol: float = 0.01, timeout: float = 3.0,
                       measure=None, poll: int = 1) -> dict:
    """到位判定原语（API-016，**臂/车/无人机共用**）。

    两种用法（`measure` 优先）：
      - `wait_until_reached(sim, [x,y,z], robot=robot, tol=0.002, timeout=3.0)`
        → 默认 measure = `robot.get_tcp()`（frame="palm" 用末端 body 原点）；
      - `wait_until_reached(sim, measure=lambda: np.array([x, y]), tol=0.01,
        timeout=5.0)` → 任意可量测状态（小车 x/y、无人机高度、传感器读数…）。

    只轮询（`sim.step(poll)`）× 不写控制——控制由调用方/`servo_to_pose` 做。
    返回 `{"reached", "error_m", "sim_time", "steps"}`。
    """
    if measure is None:
        if robot is None or target is None:
            raise ValueError("wait_until_reached 需 measure 或 (robot, target)")
        tgt = np.asarray(target, dtype=float).reshape(-1)

        def measure():                       # noqa: F811
            if frame == "tcp":
                return np.asarray(robot.get_tcp(), dtype=float)
            return np.asarray(fk(robot, frame="palm")["pos"], dtype=float)
    else:
        tgt = None if target is None else np.asarray(target, dtype=float).reshape(-1)
    t0 = float(sim.time)
    steps = 0
    err = float("inf")
    reached = False
    while True:
        val = np.asarray(measure(), dtype=float).reshape(-1)
        err = float(np.linalg.norm(val - tgt)) if tgt is not None else float(val)
        if err <= tol:
            reached = True
            break
        if float(sim.time) - t0 >= timeout:
            break
        sim.step(poll)
        steps += poll
    return {"reached": bool(reached), "error_m": float(err),
            "sim_time": float(sim.time), "steps": int(steps)}


# ---------------------------------------------------------------- 闭环到位（servo_to_pose）
def servo_to_pose(sim, robot, target, *, frame: str = "tcp", tol: float = 0.002,
                  timeout: float = 3.0, quat: list | None = None,
                  max_iters: int | None = None,
                  damping: float = _DEFAULT_DAMPING,
                  max_step: float = _DEFAULT_MAX_STEP,
                  step_every: int = 1) -> dict:
    """闭环到位原语 `servo_to_pose(target, tol=2mm, timeout=3s)`（B7/B10）。

    位置执行器稳态误差（kp 有限）下，单发 IK+ctrl 必然差几 mm～几十 mm（B7
    工况 31mm）→ **闭环**：读实际 TCP → IK（限位感知）→ set_ctrl → step →
    再读到误差 ≤ tol 或超时。`quat` 给定时按位置+姿态联合收敛。

    返回 `{"reached", "error_m", "sim_time", "iters", "q", "tol", "timeout"}`。
    """
    tgt = np.asarray(target, dtype=float).reshape(3)
    t0 = float(sim.time)
    iters = 0
    res: dict = {}
    while True:
        iters += 1
        cur = robot.get_joint_positions()
        res = ik(robot, tgt, frame=frame, quat=quat, q0=cur,
                 max_iters=60, damping=damping, max_step=max_step)
        # 只下发链上关节（夹爪保持当前值，不参与 IK —— 抓取状态不被破坏）
        ctrl_vals = {n: res["q"][n] for n in res["joints"]}
        robot.set_ctrl(ctrl_vals)
        sim.step(step_every)
        p = np.asarray(robot.get_tcp(), dtype=float) \
            if frame == "tcp" else np.asarray(fk(robot, frame="palm")["pos"],
                                              dtype=float)
        err = float(np.linalg.norm(tgt - p))
        if err <= tol:
            break
        if float(sim.time) - t0 >= timeout:
            break
        if max_iters is not None and iters >= max_iters:
            break
    return {"reached": bool(err <= tol), "error_m": float(err),
            "sim_time": float(sim.time), "iters": int(iters),
            "q": res.get("q", {}), "tol": float(tol), "timeout": float(timeout)}


# ---------------------------------------------------------------- 安全下探（API-015）
def safe_descend(robot, target, *, frame: str = "tcp",
                 samples: int = _SWEEP_SAMPLES, max_iters: int = 40,
                 pos_tol: float = 2e-3) -> dict:
    """安全下探/碰撞感知路径（API-015，**内置扫掠碰撞检查**）。

    做法（复用 showcase A7 61 采样扫掠方法）：
      1. 对目标位姿解 IK（限位感知）→ 得到目标关节角 `q_goal`；
      2. `view.sweep_penetration(q_from=当前, q_to=q_goal, samples=61)`：
         关节空间线性插值 61 点逐点 FK 读穿透（`penetration_report`）；
      3. 有穿透 → 在「当前→目标」之间二分回退（取无碰撞的最深点），重复到
         无碰撞或到达回退下限 → 返回**最深的无碰撞位形** `q` 与其 `pos`；
      4. 全程读无副作用（恢复原 qpos）。

    返回 `{"safe", "blocked", "target_reached", "q", "pos", "blocked_at",
            "samples", "n_penetrations", "worst_m", "pairs"}`：
    `safe=True` 表示返回位形路径无碰撞（可直接 set_ctrl 过去）；
    `blocked=True` 表示目标被挡（`blocked_at` 给出第一碰撞点与对）。
    """
    v = robot._view
    tgt = np.asarray(target, dtype=float).reshape(3)
    cur = robot.get_joint_positions()
    cur_pos = np.asarray(robot.get_tcp(), dtype=float) \
        if frame == "tcp" else np.asarray(fk(robot, frame="palm")["pos"],
                                          dtype=float)
    goal = ik(robot, tgt, frame=frame, q0=cur, max_iters=200,
              pos_tol=pos_tol)
    q_goal = goal["q"]
    q_goal_chain = {k: q_goal[k] for k in goal["joints"]}
    sw = v.sweep_penetration(cur, q_goal_chain, samples=samples)
    if sw["n_penetrations"] == 0:
        return {
            "safe": True, "blocked": False,
            "target_reached": bool(goal["converged"]),
            "q": dict(q_goal_chain), "pos": list(goal["pos"]),
            "blocked_at": None, "samples": int(samples),
            "n_penetrations": 0, "worst_m": float(sw["worst_m"]),
            "pairs": [], "error_m": float(goal["error_m"]),
            "frame": frame,
        }
    # 二分回退：取「当前 → q_goal」的 t ∈ [0,1] 上最深无碰撞点
    lo_t, hi_t = 0.0, 1.0
    best = None
    for _ in range(18):
        mid = 0.5 * (lo_t + hi_t)
        q_mid = {k: cur[k] + mid * (q_goal_chain[k] - cur[k])
                 for k in q_goal_chain}
        sw_mid = v.sweep_penetration(cur, q_mid, samples=samples)
        if sw_mid["n_penetrations"] == 0:
            lo_t = mid
            best = (q_mid, sw_mid)
        else:
            hi_t = mid
        if hi_t - lo_t < 1e-3:
            break
    if best is None:
        q_safe, sw_safe, pos_safe = cur, sw, cur_pos
    else:
        q_safe, sw_safe = best
        fk_safe = fk(robot, q_safe, frame=frame)
        pos_safe = np.asarray(fk_safe["pos"], dtype=float)
    return {
        "safe": True, "blocked": True,
        "target_reached": False,
        "q": dict(q_safe), "pos": [float(x) for x in pos_safe],
        "blocked_at": {k: sw["first_hit"][k] for k in
                       ("index", "t", "g1", "g2", "dist_m")},
        "samples": int(samples), "n_penetrations": int(sw["n_penetrations"]),
        "worst_m": float(sw["worst_m"]), "pairs": sw["pairs"],
        "error_m": float(np.linalg.norm(tgt - np.asarray(pos_safe))),
        "frame": frame,
    }
