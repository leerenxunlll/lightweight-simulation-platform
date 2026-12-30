# -*- coding: utf-8 -*-
"""C 组骨架：三条 P1 复测裁决辅助（M1L-C-01~05/07，QA-M1-LIB-001 v1.3）。

分工（判据 C 组组织流程）：**复测执行人 = yan-api**（按契约 §2c 独立复测出证据）；
本脚本是**严过关裁决辅助**——对 yan-api 提交的证据做可复核性检查 + 抽查独立重跑。
不是替 yan-api 复测（防既当运动员又当裁判）。

用法：
  python tests/m1/qa_m1_c_retest.py --audit <证据目录>   # 证据审计模式
  python tests/m1/qa_m1_c_retest.py --rerun C-01         # 抽查独立重跑（修复交付后）

证据审计断言（--audit，读最终载体不看 stdout）：
  每条 C-0x 须有：①机器可读结果 JSON（含被测提交 SHA/环境指纹/判据版本）；
  ②原始数据（轨迹/接触枚举/事件流落盘文件）；③负向用例记录（注入必被报出）。
  缺任一 → 该条裁决「证据不完整，退回补证」，不得凭报告文字判过。

抽查重跑口径（--rerun，修复交付后启用）：
  C-01: 复跑 user-tests/repro_api017_tcp_bias.py **断言反转版**（修复后 yan-api
        改造版为准）——注意原留档版退出码语义是「复现成功=0」，修复后反转，
        本脚本只认落盘 JSON 的 cube 距离/告警字段，不认退出码（最终载体纪律）。
  C-02: T2 工况（kp300~1200 带载 60g）palm 稳态 <2mm——SO-101 轻载数据拒收。
  C-03: 编译后改 m.body_gravcomp 数组 → 断言被拒绝或自动 recompile，
        且验 qfrc_gravcomp 物理量非零（读回值不作数）。
  C-04: qpos=[0.281,0.23,-0.929,2.27] → reset("home") → mj_forward →
        枚举 d.contact 断言无 dist<0 臂↔桌对（落盘接触表）。
  C-05: 注入穿透位形 → events 落盘含 solver_warning；对照组 0 告警。
  C-07: t3 FAIL 路径（v1 参数留档）或等价注入 → solver_warning 落盘 +
        双值字段（实测值+阈值）+ T3 PASS 全流程计数 0。

当前状态：修复未交付（依赖 b2–b7/b5），--rerun 一律如实「待验证」。
注：sys.path.insert(HERE) 为测试工程内部引用，不违反 M1L-A-02（断言对象是交付示例）。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qa_m1_common import ResultLog, env_fingerprint, CRITERIA_VERSION, BLOCKED  # noqa: E402

OUT = os.path.join(HERE, "m1_run")

REQUIRED_EVIDENCE = {
    "C-01": ["result_json", "cube_distance_or_warning", "commit_sha"],
    "C-02": ["result_json", "palm_steady_error_mm", "load_case_kp300_1200_60g", "commit_sha"],
    "C-03": ["result_json", "negative_rejected_or_recompiled", "qfrc_gravcomp_physical_check", "commit_sha"],
    "C-04": ["result_json", "contact_enumeration_file", "commit_sha"],
    "C-05": ["result_json", "solver_warning_events_file", "clean_control_zero_warnings", "commit_sha"],
    "C-07": ["result_json", "solver_warning_events_file", "dual_value_fields", "t3_pass_full_zero_warnings", "commit_sha"],
}


def audit(evidence_dir):
    """对 yan-api 证据目录做完整性审计（目录约定：每条一子目录 C-0x/）。"""
    log = ResultLog("M1L-C-AUDIT", OUT)
    if not os.path.isdir(evidence_dir):
        log.blocked(f"证据目录不存在: {evidence_dir}（yan-api 复测未交付）")
        return log.finalize()
    for cid, reqs in REQUIRED_EVIDENCE.items():
        sub = os.path.join(evidence_dir, cid)
        manifest = os.path.join(sub, "manifest.json")
        if not os.path.isfile(manifest):
            log.check(f"{cid}:manifest", False, "缺 manifest.json（证据不完整，退回补证）")
            continue
        with open(manifest, encoding="utf-8") as f:
            man = json.load(f)
        for r in reqs:
            ok = r in man and man[r] not in (None, "", False)
            log.check(f"{cid}:{r}", ok, str(man.get(r, "缺失")))
    return log.finalize()


def rerun(cid):
    log = ResultLog(f"M1L-{cid}-RERUN", OUT)
    # 修复交付前：不臆造被测对象，如实受阻。交付后在此落独立重跑断言体（见 docstring）。
    log.blocked("修复未交付（依赖艾皮安 b2–b7/b5）；交付后按 §2c 断言体独立重跑，只认落盘载体")
    return log.finalize()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", metavar="EVIDENCE_DIR", default=None)
    ap.add_argument("--rerun", choices=list(REQUIRED_EVIDENCE), default=None)
    args = ap.parse_args()
    if args.audit:
        sys.exit(audit(args.audit))
    if args.rerun:
        sys.exit(rerun(args.rerun))
    # 默认：全部 rerun 骨架状态落盘（当前=待验证）
    codes = [rerun(c) for c in REQUIRED_EVIDENCE]
    sys.exit(1 if 1 in codes else (2 if 2 in codes else 0))