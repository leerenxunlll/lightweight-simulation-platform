# ============================================================================
# e2e 测试夹具生成：用真实 UR5e 转换产物构造 .simrec（正向/负向/编辑/告警）
# 运行：python test/make_fixtures.py
# 产物：web/fixtures/*.simrec（gitignore，由本脚本随时重建——GLB 同策略）
# 夹具中的动画是「回放调度测试信号」（正弦摆动），不是物理仿真——如实标注，
# 物理真值验证走 asset-convert 的 MuJoCo 对照链路（FE-CONVERT-001）。
# ============================================================================
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONV = os.path.join(os.path.dirname(ROOT), "asset-convert")
OUT = os.path.join(ROOT, "web", "fixtures")
sys.path.insert(0, os.path.join(ROOT, "python"))
from snapshot_protocol import write_simrec, build_xfrc  # noqa: E402


def load_ur5e():
    with open(os.path.join(CONV, "out_ur5e", "scene.json"), encoding="utf-8") as f:
        scene = json.load(f)
    with open(os.path.join(CONV, "out_ur5e", "state_home.json"), encoding="utf-8") as f:
        home = json.load(f)
    return scene, home


def swing_states(scene, home, n=180, dt=1 / 60):
    """绕 base 槽位（bodies[1]）局部 z 正弦摆动 ±0.3rad——纯回放测试信号。"""
    base = home["xfrc"][:]
    states = []
    for k in range(n):
        t = k * dt
        ang = math.sin(t * 1.5) * 0.3
        xf = base[:]
        o = 1 * 7  # bodies[1] = base（声明序槽位，不是 body id 语义）
        qw, qx, qy, qz = xf[o + 3:o + 7]
        c, s = math.cos(ang / 2), math.sin(ang / 2)
        xf[o + 3] = qw * c - qz * s
        xf[o + 6] = qw * s + qz * c
        xf[o + 4] = qx * c + qy * s
        xf[o + 5] = qy * c - qx * s
        qp = home["qpos"][:]
        qp[0] = qp[0] + ang
        states.append({
            "type": "state", "seq": k, "sim_time": round(t, 6),
            "qpos": qp, "qvel": [0.0] * len(qp), "xfrc": xf,
            "sensors": {}, "ctrl": qp[:], "events": [],
        })
    return states


def main():
    os.makedirs(OUT, exist_ok=True)
    scene, home = load_ur5e()
    meta = {"platform_version": "0.1.0-spike", "engine": "mujoco", "engine_version": "4.2.0",
            "seed": 42, "task_id": "snap-adapter-e2e", "created_utc": "2026-12-30T00:00:00Z"}

    # 1. 正向：3 秒摆动
    states = swing_states(scene, home)
    write_simrec(os.path.join(OUT, "ur5e_swing.simrec"), scene, states, meta)

    # 2. solver_warning：第 90 帧注入告警事件（B11 UI 通道验证）
    st_w = [dict(s) for s in states]
    st_w[90] = dict(st_w[90])
    st_w[90]["events"] = [{"seq": 90, "sim_time": st_w[90]["sim_time"], "kind": "solver_warning",
                           "payload": {"body": "wrist_3_link", "disp_m": 1.8, "speed_mps": 62.0,
                                       "hint": "e2e 注入告警：验证 GUI 显著提示通道"}}]
    write_simrec(os.path.join(OUT, "ur5e_warning.simrec"), scene, st_w, meta)

    # 3. 中途场景编辑：第 120 帧 revision+1 增补 cube（B14 → 锚点 2/3 联动）
    sc2 = json.loads(json.dumps(scene))
    sc2["revision"] = 2
    sc2["bodies"].append({
        "id": 100, "name": "e2e_cube", "parent": 0,
        "geoms": [{"geom_id": 900, "name": "cube_geom", "kind": "box", "mesh": None,
                   "pos": [0, 0, 0], "quat": [1, 0, 0, 0],
                   "size": [0.03, 0.03, 0.03], "rgba": [0.9, 0.5, 0.1, 1]}],
        "joint": None,
    })
    lines = [json.dumps({**scene, "meta": meta}, ensure_ascii=False)]
    for s in states[:120]:
        lines.append(json.dumps(s, ensure_ascii=False))
    lines.append(json.dumps(sc2, ensure_ascii=False))
    for s in states[120:]:
        s2 = dict(s)
        s2["xfrc"] = s["xfrc"] + [0.4, 0.2, 0.03, 1, 0, 0, 0]
        lines.append(json.dumps(s2, ensure_ascii=False))
    with open(os.path.join(OUT, "ur5e_edit.simrec"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    # 4. 负向夹具（手工构造，绕过 write_simrec 的写前校验——就是要坏文件）
    def dump_bad(name, msgs):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(json.dumps(m, ensure_ascii=False) for m in msgs) + "\n")

    # 4a. 漏 world 槽位（xfrc 整体左移 7）
    bad = dict(states[0]); bad["xfrc"] = states[0]["xfrc"][7:]
    dump_bad("bad_missing_world.simrec", [scene, bad])
    # 4b. quat 换序（world 槽 [1,0,0,0]→[0,0,0,1]）
    bad = json.loads(json.dumps(states[0])); bad["xfrc"][3:7] = [0, 0, 0, 1]
    dump_bad("bad_quat_order.simrec", [scene, bad])
    # 4c. seq 倒退
    dump_bad("bad_seq.simrec", [scene, states[1], states[0]])
    # 4d. 未知 version
    sc_bad = json.loads(json.dumps(scene)); sc_bad["version"] = 99
    dump_bad("bad_version.simrec", [sc_bad, states[0]])

    print("fixtures written to", OUT)
    for fn in sorted(os.listdir(OUT)):
        print(" ", fn, os.path.getsize(os.path.join(OUT, fn)), "bytes")


if __name__ == "__main__":
    main()