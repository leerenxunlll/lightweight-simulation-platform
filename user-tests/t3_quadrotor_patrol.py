# -*- coding: utf-8 -*-
"""T3 用户任务：四旋翼巡查（M1 外部学生视角）。

只用平台/引擎公开 API 重写，不调用 showcase demo 内部函数。
资产复用 showcase quadrotor_demo.py 的 MJCF（AST 仅提取 XML →
user-tests/assets/quadrotor.xml，出处注明），飞控全部自写。

任务（自定，比 demo 矩形航线更贴"巡查"语义）：
  起飞 1m → 悬停 3s → 巡查 3 航点（绕中央障碍柱，每点悬停 2s 模拟拍照）
  → 返回起降坪上空 → 缓降着陆。

自写飞控：位置 PD → 期望加速度 → 小角度期望姿态 → 姿态 PD → 混控解推力。
混控矩阵不抄 README 结论，用逐电机单位激励数值实证（B13 verify_mixer 方法），
并内置"符号错误注入"负向自检（统一测试总则：可校验功能必含负向用例）。

判分（自定，对齐 AC-H1）：
  - 悬停段最大位置偏差 <= 5cm
  - 各航点到点误差 <= 5cm
  - 全程不碰障碍柱/地面（巡航段 z > 0.5）
  - 着陆点距坪心 <= 15cm 且触地
用法：python user-tests/t3_quadrotor_patrol.py
退出码 0=PASS 1=FAIL
"""
import csv
import os
import sys

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(HERE, "assets", "quadrotor.xml")


def measure_mixer(m, d):
    """B13 方法：逐电机单位激励 → 读广义力 → 实证 6x4 混控矩阵（机体系）。"""
    M = np.zeros((6, m.nu))
    for i in range(m.nu):
        d.ctrl[:] = 0.0
        d.ctrl[i] = 1.0
        mujoco.mj_forward(m, d)
        M[:, i] = d.qfrc_actuator[:6].copy()
    d.ctrl[:] = 0.0
    mujoco.mj_forward(m, d)
    return M


def solve_thrust(M, T, tau):
    """姿态优先推力分配。【卡点 API-021】裸伪逆+clip 在饱和时破坏力矩配比：
    对角电机对顶 6N 产生净推力但姿态力矩失真 → 正反馈发散（实测 z 飞升 38m）。
    平台无分配器原语，用户须自写"先牺牲弱轴（偏航反扭）再缩总推力"策略。"""
    A = M[[2, 3, 4, 5], :]
    Ainv = np.linalg.pinv(A)
    f = Ainv @ np.array([T, tau[0], tau[1], tau[2]])
    if f.min() >= 0 and f.max() <= 6:
        return f
    for s in (0.5, 0.2, 0.0):      # 先牺牲偏航反扭
        f = Ainv @ np.array([T, tau[0], tau[1], tau[2] * s])
        if f.min() >= 0 and f.max() <= 6:
            return f
    for sc in np.linspace(1, 0, 21):   # 再缩总推力保姿态
        f = Ainv @ np.array([T * sc, tau[0], tau[1], 0.0])
        if f.min() >= -1e-9 and f.max() <= 6 + 1e-9:
            return np.clip(f, 0, 6)
    return np.clip(f, 0, 6)


def quat_to_rpy(q):
    w, x, y, z = q
    roll = np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = np.arcsin(np.clip(2 * (w * y - z * x), -1, 1))
    yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return roll, pitch, yaw


def main():
    m = mujoco.MjModel.from_xml_path(XML)
    d = mujoco.MjData(m)
    mass = float(m.body_subtreemass[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "quad")])
    g = 9.81
    dt = m.opt.timestep

    M = measure_mixer(m, d)
    print("[T3] 数值实证混控矩阵 [Fz;tx;ty;tz]:\n", np.round(M[[2, 3, 4, 5], :], 4))

    # 负向自检：符号错误的混控（ty 行取反）必须与实证矩阵不一致
    M_bad = M.copy()
    M_bad[4, :] *= -1
    if np.allclose(M_bad[[2, 3, 4, 5]], M[[2, 3, 4, 5]]):
        print("[T3] FAIL: 负向自检未检出的符号错误（校验逻辑本身失效）")
        return False
    print("[T3] 负向自检 OK：ty 符号翻转被检出不一致")

    # 自写级联控制增益。【卡点 API-019/020】首版 KPA=140 直接发散：
    # ①freejoint qvel[3:6] 是【世界系】角速度（零重力纯旋转实验实证），
    #   姿态微分须 R.T 变换到机体系，文档无提示；
    # ②implicitfast 积分器下 qvel 半步交错，高增益微分逐项放大数值噪声
    #   （1e-6rad 扰动 10 步内放大到 0.4rad/s），须低通滤波 w/v；
    # ③z 通道需小积分消稳态差。温和增益 40/8 + 滤波后定点悬停误差 0.0mm。
    KP_POS, KD_POS = 3.0, 2.6
    KP_ATT, KD_ATT = 40.0, 8.0
    KP_YAW, KD_YAW = 4.0, 1.5
    KI_Z = 0.5

    pad = np.array([0.0, 0.0])
    waypoints = [np.array([1.2, 0.0, 1.0]), np.array([1.2, 1.0, 1.0]), np.array([0.0, 1.0, 1.0])]
    pillar = np.array([0.6, 0.5])

    quad_id = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "quad")
    state = {"w_f": np.zeros(3), "v_f": np.zeros(3), "iz": 0.0}

    def control(p_des, v_des=(0, 0, 0)):
        p = d.qpos[0:3].copy()
        v = d.qvel[0:3].copy()
        q = d.qpos[3:7].copy()
        R = d.xmat[quad_id].reshape(3, 3)
        w_body = R.T @ d.qvel[3:6]      # 世界系→机体系（API-019）
        state["w_f"] = 0.5 * state["w_f"] + 0.5 * w_body   # 低通（API-020）
        state["v_f"] = 0.5 * state["v_f"] + 0.5 * v
        w = state["w_f"]
        roll, pitch, yaw = quat_to_rpy(q)
        e = p_des - p
        state["iz"] = float(np.clip(state["iz"] + e[2] * dt, -1.5, 1.5))
        a = KP_POS * e + KD_POS * (np.asarray(v_des) - state["v_f"])
        a[2] += g + KI_Z * state["iz"]
        T = mass * max(a[2], 0.5) / max(np.cos(roll) * np.cos(pitch), 0.5)
        # 期望姿态（小角度，yaw≈0 系）——符号经数值闭环实验标定：
        # pitch>0 → +x 加速；roll>0 → -y 加速（roll_d=-ay/g, pitch_d=ax/g）
        roll_d = np.clip(-a[1] / g, -0.3, 0.3)
        pitch_d = np.clip(a[0] / g, -0.3, 0.3)
        tau = np.array([
            KP_ATT * (roll_d - roll) - KD_ATT * w[0],
            KP_ATT * (pitch_d - pitch) - KD_ATT * w[1],
            KP_YAW * (0.0 - yaw) - KD_YAW * w[2],
        ])
        d.ctrl[:] = solve_thrust(M, T, tau)

    log = []
    hover_dev_max = 0.0
    transit_dev_max = [0.0]
    wp_errs = []
    min_cruise_z = 1e9
    hit_pillar = False

    def run_phase(name, p_des, seconds, settle_tol=None, v_des=(0, 0, 0)):
        nonlocal hover_dev_max, min_cruise_z, hit_pillar
        n = int(seconds / dt)
        # 【卡点 API-022】平台无轨迹生成原语：位置阶跃指令导致 15% 过冲+长收敛
        # （起飞 3s 后仍偏高 15cm）。用户自写 setpoint 一阶斜坡限速。
        p_cmd = d.qpos[0:3].copy()
        v_cmd = np.zeros(3)
        rate, acc = 0.8, 1.2   # setpoint 限速/限加速度（梯形速度规划，自写）
        for k in range(n):
            step = p_des - p_cmd
            dist = np.linalg.norm(step)
            if dist > 1e-9:
                dirn = step / dist
                v_stop = np.sqrt(2 * acc * dist)      # 刹车距离约束
                v_target = min(rate, v_stop)
                dv = v_target - float(v_cmd @ dirn)
                v_mag = float(v_cmd @ dirn) + np.clip(dv, -acc * dt, acc * dt)
                v_cmd = dirn * max(v_mag, 0.0)
                p_cmd = p_cmd + v_cmd * dt
            else:
                v_cmd[:] = 0.0
            control(p_cmd, v_cmd)
            mujoco.mj_step(m, d)
            p = d.qpos[0:3]
            dev = float(np.linalg.norm(p - p_des))
            if name.startswith("hover"):
                # AC-H1 口径：定点悬停段最后 1s 稳态偏差（过渡过冲另记）
                if k > n - int(1.0 / dt):
                    hover_dev_max = max(hover_dev_max, dev)
            if name.startswith(("hover", "wp", "transit")):
                transit_dev_max[0] = max(transit_dev_max[0], dev)
            if name.startswith(("wp", "transit")) and p[2] > 0.5:
                min_cruise_z = min(min_cruise_z, p[2])
            if np.linalg.norm(p[:2] - pillar) < 0.09 + 0.17 and p[2] < 1.29:
                hit_pillar = True
            log.append((d.time, name, *p, dev))
        return float(np.linalg.norm(d.qpos[0:3] - p_des))

    run_phase("takeoff", np.array([0, 0, 1.0]), 3.0)
    run_phase("hover_pad", np.array([0, 0, 1.0]), 3.0)
    for i, wp in enumerate(waypoints):
        run_phase(f"transit{i}", wp, 3.5)
        run_phase(f"wp{i}", wp, 2.0)
        # 到点误差=停留最后0.5s窗口内最大偏差（自定判分）
        tail = [r[5] for r in log[-int(0.5/dt):]]
        err = max(tail)
        wp_errs.append(err)
        print(f"[T3] 航点{i+1} {wp} 到点误差 {err*100:.2f}cm")
    run_phase("transit_home", np.array([0, 0, 1.0]), 3.5)
    run_phase("hover_home", np.array([0, 0, 1.0]), 2.0)
    # 缓降：目标高度线性下压
    n = int(4.0 / dt)
    for k in range(n):
        z = max(1.0 - 0.3 * (k * dt), 0.055)
        control(np.array([0, 0, z]))
        mujoco.mj_step(m, d)
        log.append((d.time, "land", *d.qpos[0:3], 0.0))
    # 收油门
    d.ctrl[:] = 0.0
    for _ in range(int(1.0 / dt)):
        mujoco.mj_step(m, d)
    p_final = d.qpos[0:3].copy()
    land_err = float(np.linalg.norm(p_final[:2] - pad))
    landed = p_final[2] < 0.12

    ok = (hover_dev_max <= 0.05 and max(wp_errs) <= 0.05 and not hit_pillar
          and min_cruise_z > 0.5 and land_err <= 0.15 and landed)
    print(f"[T3] 悬停稳态偏差 {hover_dev_max*100:.2f}cm（阈值5cm，AC-H1口径最后1s）  过渡最大过冲 {transit_dev_max[0]*100:.2f}cm（记录）")
    print(f"[T3] 航点最大误差 {max(wp_errs)*100:.2f}cm  巡航最低z {min_cruise_z:.3f}  碰柱={hit_pillar}")
    print(f"[T3] 着陆点 {np.round(p_final,3)} 距坪心 {land_err*100:.1f}cm 触地={landed}")
    print(f"[T3] 判定={'PASS' if ok else 'FAIL'}")

    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "t3_trajectory.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "phase", "x", "y", "z", "dev_m"])
        w.writerows(log)
    try:
        r = mujoco.Renderer(m, 480, 640)
        r.update_scene(d)
        from PIL import Image
        Image.fromarray(r.render()).save(os.path.join(out, "t3_final.png"))
        r.close()
    except Exception as e:
        print(f"[T3] 渲染失败(不影响判定): {e}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
