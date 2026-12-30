# ============================================================================
# 快照协议适配层 · Python 侧序列化/反序列化（ARCH-SNAP-001 v1.0-frozen）
# a4 派单：Python 侧与 three 消费端共用同一冻结文本，零偏差。
# 与 JS 侧（src/protocol.mjs）校验口径逐条对齐（容差/错误码一致），
# 双端单测锚点相同（test_snapshot_protocol.py ↔ protocol.test.mjs）。
#
# 职责边界：本模块只做协议消息的构造/校验/JSONL 读写，不 import 任何引擎；
# 引擎侧 snapshot() 实现（艾皮安 a3）调用本模块的 build_* / validate_* 出口。
# ============================================================================
"""ARCH-SNAP-001 v1.0-frozen 协议消息构造与校验（引擎无关）。"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

PROTOCOL_VERSION = 1

# 与 JS 侧一致的容差
WORLD_TOL = 1e-6      # world 恒等槽位
QUAT_NORM_TOL = 1e-3  # 单位四元数


class ProtocolError(ValueError):
    """协议违规。code 与 JS 侧 ProtocolError.code 一致，供测试断言与 UI 分类。"""

    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code


def _require(cond: bool, code: str, msg: str) -> None:
    if not cond:
        raise ProtocolError(code, msg)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _is_num_array(a: Any) -> bool:
    return isinstance(a, list) and all(_is_num(x) for x in a)


def _is_str_array(a: Any) -> bool:
    return isinstance(a, list) and all(isinstance(x, str) for x in a)


# ---------------------------------------------------------------------------
# 四元数（§0.3 [qw,qx,qy,qz]）
# ---------------------------------------------------------------------------
def validate_quat(q: Any, label: str) -> list[float]:
    _require(_is_num_array(q) and len(q) == 4, "E_QUAT_DIM",
             f"{label} 必须为 4 维数值数组 [qw,qx,qy,qz]，实际 {q!r}")
    n = math.sqrt(sum(x * x for x in q))
    _require(n > 1e-8, "E_QUAT_ZERO", f"{label} 为零四元数")
    _require(abs(n - 1) <= QUAT_NORM_TOL, "E_QUAT_NORM",
             f"{label} 范数 {n:.6f} 偏离 1 超过 {QUAT_NORM_TOL}")
    return q


def check_quaternion_order(scene: dict, state: dict) -> None:
    """world 槽位锚点启发式（与 JS checkQuaternionOrder 同口径，边界同声明）。"""
    q0 = state["xfrc"][3:7]
    ok = (abs(q0[0] - 1) < WORLD_TOL and abs(q0[1]) < WORLD_TOL
          and abs(q0[2]) < WORLD_TOL and abs(q0[3]) < WORLD_TOL)
    _require(ok, "E_QUAT_ORDER",
             f"world 槽位四元数 {q0} ≠ [1,0,0,0]（qw 在前）。疑似四元数序错误——拒绝渲染")


# ---------------------------------------------------------------------------
# scene（§2.1 + §0）
# ---------------------------------------------------------------------------
_GEOM_KINDS = {"box", "sphere", "cylinder", "capsule", "mesh", "plane"}


def validate_scene(scene: dict) -> dict:
    _require(isinstance(scene, dict), "E_SCENE_TYPE", "scene 必须是对象")
    _require(scene.get("type") == "scene", "E_SCENE_TYPE",
             f"type 应为 'scene'，实际 {scene.get('type')!r}")
    _require(scene.get("version") == PROTOCOL_VERSION, "E_VERSION",
             f"schema version={scene.get('version')} 不受支持（本适配层实现 v{PROTOCOL_VERSION}）")
    rev = scene.get("revision")
    # revision = 场景内容版本（每次编辑 +1）。协议 v1.0.1（docs/state-snapshot-protocol.md §2.1）
    # 已裁决：**初值 = 1、取值恒 ≥1 整数**（修订记录 882917e）。放宽到 ≥0 会让 revision=0
    # 的旧产物被静默放行，与「revision 恒 ≥1」锚点相反 → 此处按协议收紧，编辑后仍须严格 > 前值。
    _require(isinstance(rev, int) and not isinstance(rev, bool) and rev >= 1,
             "E_REVISION", f"revision 必须为 ≥1 的整数（场景内容版本，初值 1），实际 {rev!r}")
    _require(isinstance(scene.get("scene_id"), str) and scene["scene_id"],
             "E_SCENE_ID", "scene_id 缺失")
    _require(scene.get("engine") in ("simplecore", "mujoco"), "E_ENGINE",
             f"engine 应为 simplecore|mujoco，实际 {scene.get('engine')!r}")
    _require(_is_str_array(scene.get("qpos_layout", [])), "E_LAYOUT",
             "qpos_layout 必须是字符串数组")
    _require(_is_str_array(scene.get("qvel_layout", [])), "E_LAYOUT",
             "qvel_layout 必须是字符串数组")

    bodies = scene.get("bodies")
    _require(isinstance(bodies, list) and len(bodies) > 0, "E_BODIES", "bodies 必须为非空数组")
    _require(bodies[0].get("id") == 0 and bodies[0].get("name") == "world", "E_WORLD_SLOT",
             f"bodies[0] 必须是 world（id 0），实际 id={bodies[0].get('id')} "
             f"name={bodies[0].get('name')!r}（xfrc 含 world 槽位硬约束 §2.2）")
    ids: set[int] = set()
    names: set[str] = set()
    for b in bodies:
        bid = b.get("id")
        _require(isinstance(bid, int) and not isinstance(bid, bool) and bid >= 0,
                 "E_BODY_ID", f"body id 必须为非负整数，实际 {bid!r}")
        _require(bid not in ids, "E_BODY_ID_DUP", f"body id {bid} 重复（§0.5）")
        name = b.get("name")
        _require(isinstance(name, str) and name, "E_BODY_NAME", f"body {bid} 缺 name")
        _require(name not in names, "E_BODY_NAME_DUP", f"body name {name!r} 重复")
        ids.add(bid)
        names.add(name)
        for g in b.get("geoms", []) or []:
            _validate_geom(g, bid)
        if isinstance(b.get("quat"), list):
            validate_quat(b["quat"], f"body {name}.quat")
    _require(bodies[0].get("parent") is None, "E_WORLD_PARENT", "world.parent 必须为 null")
    for b in bodies[1:]:
        _require(b.get("parent") in ids, "E_PARENT",
                 f"body {b.get('id')}({b.get('name')}) 的 parent={b.get('parent')} 不存在")
    for a in scene.get("assets", []) or []:
        _require(isinstance(a.get("asset_id"), str), "E_ASSET", "assets[].asset_id 缺失")
        for m in a.get("meshes", []) or []:
            _require(isinstance(m.get("name"), str) and isinstance(m.get("url"), str),
                     "E_ASSET_MESH", f"asset {a.get('asset_id')} 的 mesh 条目缺 name/url")
    return scene


def _validate_geom(g: dict, body_id: int) -> None:
    _require(g.get("kind") in _GEOM_KINDS, "E_GEOM_KIND",
             f"body {body_id} geom {g.get('name')!r} kind={g.get('kind')!r} 不在协议枚举")
    _require(_is_num_array(g.get("pos")) and len(g["pos"]) == 3, "E_GEOM_POS",
             f"geom {g.get('name')!r}.pos 必须为 3 维数值数组")
    validate_quat(g.get("quat"), f"geom {g.get('name')!r}.quat")
    _require(_is_num_array(g.get("rgba")) and len(g["rgba"]) == 4, "E_GEOM_RGBA",
             f"geom {g.get('name')!r}.rgba 必须为 4 维")
    if g.get("kind") == "mesh":
        _require(isinstance(g.get("mesh"), str) and g["mesh"], "E_GEOM_MESH",
                 f"mesh geom {g.get('name')!r} 必须引用 assets 中的 mesh name")


# ---------------------------------------------------------------------------
# state（§2.2）
# ---------------------------------------------------------------------------
_EVENT_KINDS = {"lap", "grasp", "collision", "task_done", "solver_warning", "custom"}


def validate_state(state: dict, scene: dict) -> dict:
    _require(isinstance(state, dict) and state.get("type") == "state", "E_STATE_TYPE",
             f"type 应为 'state'，实际 {state.get('type') if isinstance(state, dict) else state!r}")
    seq = state.get("seq")
    _require(isinstance(seq, int) and not isinstance(seq, bool) and seq >= 0,
             "E_SEQ", f"seq 必须为非负整数，实际 {seq!r}")
    _require(_is_num(state.get("sim_time")) and state["sim_time"] >= 0, "E_SIM_TIME",
             f"sim_time 非法：{state.get('sim_time')!r}")

    n = len(scene["bodies"])
    xf = state.get("xfrc")
    _require(_is_num_array(xf), "E_XFRC_TYPE", "xfrc 必须为数值扁平数组")
    _require(len(xf) == 7 * n, "E_XFRC_LEN",
             f"xfrc 长度 {len(xf)} ≠ 7×bodies.length={7 * n}（常见根因：漏 world 槽位）")
    expect = [0, 0, 0, 1, 0, 0, 0]
    _require(all(abs(xf[i] - expect[i]) < WORLD_TOL for i in range(7)), "E_WORLD_POSE",
             f"world 槽位位姿 {xf[:7]} ≠ 恒等 [0,0,0,1,0,0,0]（§2.2）")
    for i, b in enumerate(scene["bodies"]):
        validate_quat(xf[i * 7 + 3:i * 7 + 7], f"xfrc[{i}]({b['name']}).quat")
    check_quaternion_order(scene, state)

    qp, qv = state.get("qpos"), state.get("qvel")
    _require(_is_num_array(qp) and len(qp) == len(scene["qpos_layout"]), "E_QPOS_LEN",
             f"qpos 长度 {len(qp) if isinstance(qp, list) else None} ≠ "
             f"qpos_layout 长度 {len(scene['qpos_layout'])}")
    _require(_is_num_array(qv) and len(qv) == len(scene["qvel_layout"]), "E_QVEL_LEN",
             f"qvel 长度 {len(qv) if isinstance(qv, list) else None} ≠ "
             f"qvel_layout 长度 {len(scene['qvel_layout'])}（nv≠nq 各自独立声明）")
    if "ctrl" in state:
        _require(_is_num_array(state["ctrl"]), "E_CTRL", "ctrl 必须为数值数组")
    if "engine_tick_ms" in state:
        _require(_is_num(state["engine_tick_ms"]) and state["engine_tick_ms"] >= 0,
                 "E_TICK", "engine_tick_ms 非法")
    for e in state.get("events", []) or []:
        _validate_event(e)
    return state


def _validate_event(e: Any) -> None:
    _require(isinstance(e, dict), "E_EVENT", "event 必须是对象")
    kind = e.get("kind")
    if kind not in _EVENT_KINDS:
        return  # 未知 kind 向后兼容忽略（冻结纪律）
    _require(_is_num(e.get("sim_time")), "E_EVENT_TIME", f"event {kind} 缺 sim_time")
    if kind == "solver_warning":
        p = e.get("payload") or {}
        _require(p.get("body") is not None and _is_num(p.get("disp_m"))
                 and _is_num(p.get("speed_mps")), "E_SOLVER_PAYLOAD",
                 "solver_warning payload 必须含 {body, disp_m, speed_mps}（B11 不得静默）")


# ---------------------------------------------------------------------------
# body id 稳定性（§0.5）
# ---------------------------------------------------------------------------
def check_id_stability(prev: dict, nxt: dict, line_no: int = 0) -> None:
    prev_by_id = {b["id"]: b for b in prev["bodies"]}
    for b in nxt["bodies"]:
        old = prev_by_id.get(b["id"])
        if old is not None:
            _require(old["name"] == b["name"], "E_ID_STABLE",
                     f"第 {line_no} 行：body id {b['id']} 的 name 由 {old['name']!r} 变为 "
                     f"{b['name']!r}——id 终身稳定（§0.5）")


# ---------------------------------------------------------------------------
# .simrec JSONL 读写（§2.3）
# ---------------------------------------------------------------------------
@dataclass
class Simrec:
    scene: dict
    meta: dict | None
    states: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)


def parse_simrec(text: str) -> Simrec:
    scene: dict | None = None
    meta: dict | None = None
    states: list[dict] = []
    warnings: list[dict] = []
    last_seq, last_time = -1, -1.0
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as e:
            raise ProtocolError("E_JSON", f".simrec 第 {line_no} 行不是合法 JSON：{e}") from e
        mtype = msg.get("type") if isinstance(msg, dict) else None
        if mtype == "scene":
            validate_scene(msg)
            if scene is None:
                _require(not states, "E_SCENE_ORDER",
                         f".simrec 第 {line_no} 行：首个 scene 必须出现在任何 state 之前（§2.3）")
            else:
                _require(msg["revision"] > scene["revision"], "E_REVISION_MONO",
                         f"第 {line_no} 行 scene revision={msg['revision']} 未大于前值 "
                         f"{scene['revision']}（录制文件内必须递增）")
                check_id_stability(scene, msg, line_no)
            scene = msg
            if msg.get("meta"):
                meta = msg["meta"]
        elif mtype == "state":
            _require(scene is not None, "E_STATE_BEFORE_SCENE",
                     f".simrec 第 {line_no} 行：state 出现在 scene 之前")
            validate_state(msg, scene)
            _require(msg["seq"] > last_seq, "E_SEQ_MONO",
                     f"第 {line_no} 行 seq={msg['seq']} ≤ 前值 {last_seq}（严格单调递增）")
            _require(msg["sim_time"] >= last_time, "E_TIME_MONO",
                     f"第 {line_no} 行 sim_time={msg['sim_time']} < 前值 {last_time}")
            if last_seq >= 0 and msg["seq"] > last_seq + 1:
                warnings.append({"line": line_no, "code": "W_SEQ_GAP",
                                 "from": last_seq, "to": msg["seq"]})
            last_seq, last_time = msg["seq"], msg["sim_time"]
            states.append(msg)
        else:
            raise ProtocolError("E_MSG_TYPE", f".simrec 第 {line_no} 行：未知消息 type={mtype!r}")
    _require(scene is not None, "E_NO_SCENE", ".simrec 缺少 scene 首行")
    _require(states, "E_NO_STATE", ".simrec 没有任何 state 行")
    return Simrec(scene=scene, meta=meta, states=states, warnings=warnings)


def write_simrec(path: str, scene: dict, states: list[dict],
                 meta: dict | None = None) -> None:
    """录制落盘出口（b10 record() 底层调用）：首行 scene+meta，后续每行 state。
    写前全量校验——坏数据不落盘（凭证保护：写入即合法）。"""
    validate_scene(scene)
    if meta is not None:
        scene = {**scene, "meta": meta}
    last_seq, last_time = -1, -1.0
    lines = [json.dumps(scene, ensure_ascii=False, separators=(",", ":"))]
    for st in states:
        validate_state(st, scene)
        _require(st["seq"] > last_seq, "E_SEQ_MONO",
                 f"write_simrec: seq={st['seq']} ≤ 前值 {last_seq}")
        _require(st["sim_time"] >= last_time, "E_TIME_MONO",
                 f"write_simrec: sim_time={st['sim_time']} < 前值 {last_time}")
        last_seq, last_time = st["seq"], st["sim_time"]
        lines.append(json.dumps(st, ensure_ascii=False, separators=(",", ":")))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# 构造辅助（引擎侧 snapshot() 用；xfrc 含 world 槽位由本函数强制保证）
# ---------------------------------------------------------------------------
def build_xfrc(body_poses: list[tuple[list[float], list[float]]]) -> list[float]:
    """body_poses: [(pos3, quat_wxyz), ...] 按 scene.bodies 声明序。
    首元素必须是 world（本函数强制校验恒等），漏 world 直接报错——
    把「SimpleCore 忘补 world 槽」拦在序列化出口而不是渲染端。"""
    _require(len(body_poses) > 0, "E_XFRC_TYPE", "body_poses 为空")
    p0, q0 = body_poses[0]
    _require(all(abs(v) < WORLD_TOL for v in p0)
             and abs(q0[0] - 1) < WORLD_TOL
             and all(abs(v) < WORLD_TOL for v in q0[1:]), "E_WORLD_POSE",
             "build_xfrc: 首槽位必须是 world 恒等位姿（pos=0, quat=[1,0,0,0]）")
    out: list[float] = []
    for i, (p, q) in enumerate(body_poses):
        _require(_is_num_array(p) and len(p) == 3, "E_XFRC_TYPE", f"body[{i}].pos 非法")
        validate_quat(q, f"body[{i}].quat")
        out.extend([*p, *q])
    return out