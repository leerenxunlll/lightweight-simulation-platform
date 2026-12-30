# -*- coding: utf-8 -*-
"""M1 库验收公共骨架（QA-M1-LIB-001 v1.7）。

契约未冻结（依赖 D4），本模块提供：
  - 结果记录（JSON，机器可读，含环境指纹与判据版本号）
  - 契约探针：按「候选签名列表」探测 L5 API 是否交付；未交付 → 结论
    「待验证/受阻」，绝不臆造接口调用、绝不空判通过。
  - 结论三分类常量与退出码约定（0=PASS 1=FAIL 2=BLOCKED）。

契约冻结后：把 CANDIDATES 各表收敛为唯一签名并删探测逻辑（微调，不重写）。
纪律：本骨架不含任何实测数据；所有 PASS 必须来自真实断言。
"""
import importlib
import inspect
import json
import os
import platform
import sys
import time

CRITERIA_VERSION = "QA-M1-LIB-001 v1.7"
PASS, FAIL, BLOCKED = "通过", "不通过", "待验证"

# ---- 契约候选面（来源：ARCH-M1-001 v1.6 §1/§1b/§2 对策文字，非冻结签名）----
# 每项 = (语义名, [候选调用路径], 说明)。冻结后收敛。
CANDIDATES = {
    "package": (["lulusim"], "包名 WBS §1 定稿 lulusim（v1.2）；待研发交付（依赖 D1）"),
    "build_ground": (["world.add_ground", "scene.add_ground"], "G4 语义化构造器"),
    "build_table": (["world.add_table", "scene.add_table"], "G4"),
    "build_track": (["world.add_track", "scene.add_track", "Track"], "自定义路径赛道（C1 依赖 8 字元素）"),
    "place_robot": (["world.place_robot", "world.add_robot"], "G1 统一入口"),
    "mount_sensor": (["robot.mount_sensor"], "§1 挂传感器"),
    "sensor_read": (["robot.sensor.read", "sensor.read", "robot.read_sensor"], "G3 带量纲"),
    "get_tcp": (["robot.get_tcp"], "B6 三层防线"),
    "reset_home": (["robot.reset"], "B8 reset('home')"),
    "servo_to_pose": (["robot.servo_to_pose", "arm.servo_to_pose"], "B7 任务层原语"),
    "lap_api": (["task.lap_count", "task.is_finished", "world.lap_count"], "B3"),
    "sim_run": (["lulusim.sim.Sim.run", "sim.run", "world.run"], "G5 统一入口 record=/viewer="),
    "save_load": (["sim.save", "sim.load", "world.save", "world.load"], "快照协议（D-02 阶段二）"),
    "events": (["lulusim.sim.Sim.read_state", "sim.events", "data.events"],
               "B11 solver_warning 通道（b5 实测交付面=read_state().events，排空式）"),
    # ---- v1.2 G 组承接（WBS b6/b9/快照协议）----
    "runtime_edit": (["scene.add_object", "world.add_object"], "B14 运行时编辑+状态迁移"),
    "noise_pkg": (["lulusim.noise"], "FR-27 硬件非理想参数包（默认关闭）"),
    "simrec": (["lulusim.record"], ".simrec 录制回放（协议 §2.3）"),
}


def env_fingerprint():
    fp = {"os": platform.platform(), "python": platform.python_version(),
          "cpu": platform.processor(), "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    for mod in ("numpy", "mujoco"):
        try:
            fp[mod] = importlib.import_module(mod).__version__
        except Exception:
            fp[mod] = None
    return fp


def probe(path):
    """按 'a.b.c' 探测对象是否存在；返回 (obj, found)。不执行任何被测逻辑。"""
    parts = path.split(".")
    try:
        obj = importlib.import_module(parts[0])
    except Exception:
        return None, False
    for p in parts[1:]:
        obj = getattr(obj, p, None)
        if obj is None:
            return None, False
    return obj, True


def probe_semantic(name):
    """返回 (语义名, 命中路径或None, 候选说明)。全部未命中=契约未交付。"""
    paths, note = CANDIDATES[name]
    for p in paths:
        obj, ok = probe(p)
        if ok:
            return name, p, note
    return name, None, note


class ResultLog:
    def __init__(self, case_id, out_dir):
        self.rec = {"case": case_id, "criteria": CRITERIA_VERSION,
                    "env": env_fingerprint(), "checks": [], "conclusion": BLOCKED}
        self.out = os.path.join(out_dir, f"{case_id}.json")
        os.makedirs(out_dir, exist_ok=True)

    def check(self, name, ok, detail=""):
        self.rec["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})

    def blocked(self, reason):
        self.rec["blocked_reason"] = reason
        self.rec["conclusion"] = BLOCKED

    def finalize(self):
        if "blocked_reason" not in self.rec:
            checks = self.rec["checks"]
            self.rec["conclusion"] = PASS if checks and all(c["ok"] for c in checks) else FAIL
        with open(self.out, "w", encoding="utf-8") as f:
            json.dump(self.rec, f, ensure_ascii=False, indent=2, default=lambda o: bool(o))
        code = {PASS: 0, FAIL: 1, BLOCKED: 2}[self.rec["conclusion"]]
        print(f"[{self.rec['case']}] {self.rec['conclusion']} -> {self.out}")
        return code


def require(log, *semantics):
    """声明本用例依赖的契约面；任一未交付 → 记受阻并返回 False（不空判）。"""
    missing = []
    for s in semantics:
        _, hit, note = probe_semantic(s)
        log.check(f"contract:{s}", hit is not None, hit or f"未交付（候选:{CANDIDATES[s][0]}；{CANDIDATES[s][1]}）")
        if hit is None:
            missing.append(s)
    if missing:
        log.blocked("契约未交付/未冻结: " + ",".join(missing) + "（依赖 D1/D4，冻结后微调本脚本）")
        return False
    return True