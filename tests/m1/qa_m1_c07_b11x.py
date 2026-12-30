# -*- coding: utf-8 -*-
"""C-07 复测脚本骨架：B11 扩展（API-021a，契约 v1.7 升 P1 硬门禁，QA-M1-LIB-001 v1.5）。

判据原文（契约 §2c / 判据 C-07，三方会签已齐 8a58653）：
  复跑 user-tests/t3_quadrotor_patrol.py 保留的 FAIL 模式代码路径（裸伪逆+clip，
  v1 参数，dev/yan-api 留档），**或**等价注入使任一 body 位置越场景界/高度超界
  （阈值可配置可查询）——两种注入任选其一即须触发；
  → 必须收到 solver_warning 事件（收不到=FAIL）；
  → warning 可程序化读取（events 通道）；
  → 触发时双值并排打印（越界物理量实测值+阈值，payload 须含 threshold 字段——
    艾皮安会签承诺 b5 落码时加）；
  → 对照=T3 PASS 版全流程（含航点机动与降落段）solver_warning 计数=0。
  **随 b5 交付即测，不等 T3。**

分工：复测执行 = yan-api（出证据到 evidence/C-07/）；本脚本 = 严过关独立重跑裁决
（--rerun）——运动员裁判分离，执行人不可自判。
纪律：验证打到最终载体（读 events 落盘 JSON 的 solver_warning 事件与 payload
双值字段），不认 stdout/退出码。契约未交付 → 如实「待验证」（不空判）。

用法：
  python tests/m1/qa_m1_c07_b11x.py            # 探测 + 落盘结果（未交付=待验证）
  （b5 交付后）在 _run_injection / _run_control 中按最终契约面补断言体
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qa_m1_common import ResultLog, require, probe_semantic  # noqa: E402

OUT = os.path.join(HERE, "m1_run")

# 本用例依赖的契约面（探测语义名 → 候选路径见 qa_m1_common.CANDIDATES）
DEPS = ("package", "events", "sim_run")


def _has_threshold_payload(ev):
    """双值可程序化读取：payload 必须含实测值与阈值两字段（艾皮安会签承诺）。"""
    if not isinstance(ev, dict):
        return False, "事件非 dict"
    payload = ev.get("payload", ev)
    if not isinstance(payload, dict):
        return False, "payload 非 dict"
    has_measured = any(k in payload for k in
                       ("value", "measured", "actual", "state", "qpos_z", "z"))
    has_threshold = "threshold" in payload
    if not (has_measured and has_threshold):
        return False, f"payload 缺双值字段（measured={has_measured}, threshold={has_threshold}）: {list(payload)}"
    return True, f"measured/threshold 双值在 payload：{payload}"


def _count_kind(warnings, kind_sub="solver_warning"):
    return sum(1 for e in warnings
               if kind_sub in str(e.get("kind", e.get("type", ""))).lower())


def rerun():
    """严过关独立重跑裁决。b5 交付前 → 待验证（受阻）。"""
    log = ResultLog("M1L-C-07-RERUN", OUT)
    if not require(log, *DEPS):
        return log.finalize()
    # 契约面探测命中但断言体待 b5 交付后按最终签名落地（防骨架空判）。
    log.blocked("事件通道契约面已探测到，但 C-07 断言体须待 b5 交付（API-021a sanity 扩展）"
                "按最终签名落地；随 b5 交付即测")
    return log.finalize()


# ---- b5 交付后的断言体设计（骨架注记，不执行）----
C07_ASSERTION_DESIGN = """
注入（二选一，均须）:
  P1 复跑 t3 FAIL 模式（v1 参数留档：裸伪逆+clip）→ 期望 z 飞升/越界
  P2 等价注入：直接置某 body 位置超出场景 bounds（阈值可配置可查询）
读出（打到最终载体）:
  ① 事件落盘 JSON 中 kind 含 solver_warning 的事件 >=1（收不到=FAIL）
  ② 该事件 payload 含 measured+threshold 双值（_has_threshold_payload）
  ③ 双值并排打印可从 payload 复原（不靠格式化字符串断言）
对照:
  ④ T3 PASS 版全流程（含航点机动与降落段）solver_warning 计数 == 0（防误判）
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerun", action="store_true", default=True)
    ap.parse_args()
    sys.exit(rerun())
