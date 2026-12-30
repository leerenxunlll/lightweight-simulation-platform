# -*- coding: utf-8 -*-
"""审计工具自校准集（qa_m1_c_retest.py --audit 的已知用例校准，QA-M1-LIB-001 v1.5 / 工具 v1.4）。

背景：架构师终审对抗性实测抓到真缺口——v1.3 audit 只核 manifest 字段非空，
不核文件真实存在，六条假 manifest 可整体假 PASS。本校准集固化（全部落盘可复跑）：

  T1 正向：C-01 完整真实证据（文件在 + result_json 含三字段 + sha 一致）→ 该条全过
  T2 对抗（架构师原例）：字段齐全但指向不存在文件 → 必 FAIL（「manifest 写了≠证据在」）
  T3 对抗：文件在但 result_json 缺 commit_sha/env/criteria 三字段 → 必 FAIL（内容级抽查）
  T4 对抗：占位 sha "deadbeef" 与 result_json 不一致 → sha_consistency 必 FAIL
  T5 对抗：数值字段给字符串「很小」→ 类型断言必 FAIL（独立 C-02 目录）
  T6 空证据目录 → audit 整体「待验证」（受阻）不假 PASS
  T7 对抗场景整体结论 ≠ 通过（不得 PASS）
  T8 数值 0 告警字段给 1 → count0 断言必 FAIL（独立 C-05 目录）

运行：python tests/m1/qa_m1_c_retest_selftest.py  → exit 0=全部校准预期成立
输出：tests/m1/m1_run/selftest_report.json（落盘，读最终载体）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "qa_m1_c_retest.py")
RUN = os.path.join(HERE, "m1_run")

_GOOD_SHA = "abc1234def5678901"


def _w(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def _good_result(sha=_GOOD_SHA):
    return {"commit_sha": sha, "env": {"python": "3.13.14"}, "criteria": "QA-M1-LIB-001 v1.5"}


def _run_audit(evdir):
    subprocess.run([sys.executable, TOOL, "--audit", evdir], capture_output=True)
    with open(os.path.join(RUN, "M1L-C-AUDIT.json"), encoding="utf-8") as f:
        return json.load(f)


def _checks(res, prefix):
    return {c["name"]: c["ok"] for c in res["checks"] if c["name"].startswith(prefix)}


def build(base):
    # T1 正向 C-01
    d = os.path.join(base, "C-01")
    _w(os.path.join(d, "r.json"), {**_good_result(), "cube_dist_m": 0.42})
    _w(os.path.join(d, "data.json"), {"cube_dist_m": 0.42})
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "r.json", "cube_distance_or_warning": "data.json", "commit_sha": _GOOD_SHA})
    # T2 对抗（架构师原例）：字段齐全但文件不存在
    d = os.path.join(base, "C-02")
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "nonexistent_result.json", "palm_steady_error_mm": 1.2,
        "load_case_kp300_1200_60g": "kp300-1200 60g", "commit_sha": "deadbeef"})
    # T3 对抗：文件在但 result_json 缺三字段
    d = os.path.join(base, "C-04")
    _w(os.path.join(d, "r.json"), {"some": "data"})
    _w(os.path.join(d, "contacts.json"), [])
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "r.json", "contact_enumeration_file": "contacts.json", "commit_sha": "deadbeef"})
    # T4 对抗：占位 sha 与 result_json 不一致
    d = os.path.join(base, "C-05")
    _w(os.path.join(d, "r.json"), _good_result())
    _w(os.path.join(d, "ev.json"), [{"kind": "solver_warning"}])
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "r.json", "solver_warning_events_file": "ev.json",
        "clean_control_zero_warnings": 0, "commit_sha": "deadbeef"})


def build_t5():
    """T5：C-02 全部文件在、三字段齐、tag 合法、sha 一致——唯独 number 字段给字符串。"""
    b = tempfile.mkdtemp(prefix="qa_c_selftest_t5_")
    d = os.path.join(b, "C-02")
    _w(os.path.join(d, "r.json"), _good_result())
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "r.json", "palm_steady_error_mm": "很小",
        "load_case_kp300_1200_60g": "kp300-1200 载 60g", "commit_sha": _GOOD_SHA})
    return b


def build_t8():
    """T8：C-05 全部文件在、字段齐——唯独零告警计数给 1（对照组有告警即不合格）。"""
    b = tempfile.mkdtemp(prefix="qa_c_selftest_t8_")
    d = os.path.join(b, "C-05")
    _w(os.path.join(d, "r.json"), _good_result())
    _w(os.path.join(d, "ev.json"), [{"kind": "solver_warning"}])
    _w(os.path.join(d, "manifest.json"),
       {"result_json": "r.json", "solver_warning_events_file": "ev.json",
        "clean_control_zero_warnings": 1, "commit_sha": _GOOD_SHA})
    return b


def main():
    base = tempfile.mkdtemp(prefix="qa_c_audit_selftest_")
    report = {"cases": [], "all_expected": True}

    def expect(tag, cond, detail=""):
        report["cases"].append({"case": tag, "expected_ok": bool(cond), "detail": detail})
        if not cond:
            report["all_expected"] = False

    try:
        build(base)
        res = _run_audit(base)

        c1 = _checks(res, "C-01:")
        expect("T1 正向 C-01 全过", all(c1.values()) and len(c1) >= 7, json.dumps(c1, ensure_ascii=False))

        c2 = _checks(res, "C-02:")
        expect("T2 对抗(架构师原例) 文件不存在必 FAIL",
               c2.get("C-02:result_json") is False, json.dumps(c2, ensure_ascii=False))

        c4 = _checks(res, "C-04:")
        expect("T3 对抗 result_json 缺三字段必 FAIL",
               c4.get("C-04:result_json.commit_sha") is False and
               c4.get("C-04:result_json.env") is False and
               c4.get("C-04:result_json.criteria") is False, json.dumps(c4, ensure_ascii=False))

        c5 = _checks(res, "C-05:")
        expect("T4 对抗 占位 sha 不一致必 FAIL",
               c5.get("C-05:sha_consistency") is False, json.dumps(c5, ensure_ascii=False))

        expect("T7 对抗场景整体结论≠通过", res["conclusion"] == "不通过", res["conclusion"])

        b5 = build_t5()
        try:
            r5 = _run_audit(b5)
            s5 = _checks(r5, "C-02:")
            expect("T5 对抗 数值字段字符串必 FAIL（其余字段全过也不得整体过）",
                   s5.get("C-02:palm_steady_error_mm") is False and r5["conclusion"] == "不通过",
                   json.dumps(s5, ensure_ascii=False))
        finally:
            shutil.rmtree(b5, ignore_errors=True)

        b8 = build_t8()
        try:
            r8 = _run_audit(b8)
            s8 = _checks(r8, "C-05:")
            expect("T8 对抗 对照组告警计数=1 必 FAIL",
                   s8.get("C-05:clean_control_zero_warnings") is False and r8["conclusion"] == "不通过",
                   json.dumps(s8, ensure_ascii=False))
        finally:
            shutil.rmtree(b8, ignore_errors=True)

        empty = tempfile.mkdtemp(prefix="qa_c_audit_empty_")
        try:
            r6 = _run_audit(empty)
            expect("T6 空证据目录(存在但无证据)=不通过，不假 PASS", r6["conclusion"] == "不通过", r6["conclusion"])
        finally:
            shutil.rmtree(empty, ignore_errors=True)

        # T6b：目录本身不存在=复测未交付 → 待验证（受阻），不判不通过也不判通过
        missing = os.path.join(tempfile.gettempdir(), "qa_c_audit_no_such_dir_xyz")
        r6b = _run_audit(missing)
        expect("T6b 证据目录不存在=待验证(受阻)", r6b["conclusion"] == "待验证", r6b["conclusion"])
    finally:
        shutil.rmtree(base, ignore_errors=True)

    os.makedirs(RUN, exist_ok=True)
    with open(os.path.join(RUN, "selftest_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    for c in report["cases"]:
        print(("OK " if c["expected_ok"] else "FAIL ") + c["case"])
    print("selftest all expected:", report["all_expected"])
    return 0 if report["all_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())