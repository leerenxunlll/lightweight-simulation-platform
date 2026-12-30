# -*- coding: utf-8 -*-
"""四资产回归 CI 断言（a5 验收项：读**归档 JSON 内容**判定，不信退出码）。

判据来源：docs/asset-spec-ai-pian.md §5.2 量化判据（架构师采纳进 CI）
  ① 逐 geom 世界位姿：位置误差 ≤1e-4 m 且 旋转矩阵元素误差 ≤1e-4
  ② 投影级一致性：同批世界顶点投影像素偏差 ≤1 px
  ③ 统计与契约 v1.4.1 基线表一致（A9 实例/去重面数、A10 渲染件数）
  ④ 归档产物齐全且互相自洽（verify_geom 的 geom 数 = three 侧校验行数）

用法：
    python test/assert_ci.py                 # 断言全部归档结果，写 ci_assert.json
    python test/assert_ci.py --self-test     # META 自校准：篡改的样本必须被报出
    退出码：0 全过 / 1 有 FAIL（CI 以 JSON 的 passed 字段为准，退出码只是便利）

纪律：本脚本只读归档 JSON（out_*_v2/stats.json、results_*/verify_geom_result.json、
results_*/projection_compare.json、results_*/results_verify.json），不重跑渲染。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "ci_assert.json")

TOL_POS = 1e-4
TOL_ROT = 1e-4
TOL_PX = 1.0

# 契约 v1.4.1 基线表（docs/asset-spec-ai-pian.md）+ 本次 v2 产物的 g4 口径
# (out_dir, results_dir, asset, A9 实例, A9 去重, A10 件数, A10 单body最大, g4 件数)
CASES = [
    ("out_so101_v2", "results_so101_v2", "so101", 401340, 325020, 21, 4, 0),
    ("out_rebot_v2", "results_rebot_v2", "rebot", 267066, 267066, 24, 4, 0),
    ("out_xarm7_v2", "results_xarm7_v2", "xarm7", 86191, 86191, 17, 2, 0),
    ("out_ur5e_v2", "results_ur5e_v2", "ur5e", 121783, 121783, 21, 4, 0),
    ("out_so101_g4_v2", "results_so101_g4_v2", "so101", 401340, 325020, 21, 4, 3),
]


def _load(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def check_case(case, verify, proj, results, stats, verdict):
    """纯函数判定单资产（便于 --self-test 喂篡改样本）。"""
    out, res, asset, a9i, a9u, a10, a10max, g4 = case
    errs = []

    def need(cond, msg):
        if not cond:
            errs.append(msg)

    need(verify is not None, f"{res}/verify_geom_result.json 缺失")
    need(proj is not None, f"{res}/projection_compare.json 缺失")
    need(results is not None, f"{res}/results_verify.json 缺失")
    need(stats is not None, f"{out}/stats.json 缺失")
    if verify is None or proj is None or results is None or stats is None:
        verdict.append({"asset": asset, "pass": False, "reasons": errs})
        return False

    # ① 逐 geom 位姿（three 侧对 MuJoCo 真值）
    need(verify.get("PASS") is True, f"{asset}: verify_geom_result PASS 非 true")
    need(verify.get("geom_count", 0) > 0, f"{asset}: geom_count 为 0（空校验不可信）")
    need(isinstance(verify.get("max_pos_err_m"), (int, float))
         and verify["max_pos_err_m"] <= TOL_POS,
         f"{asset}: max_pos_err_m={verify.get('max_pos_err_m')} > {TOL_POS}")
    need(isinstance(verify.get("max_rot_err"), (int, float))
         and verify["max_rot_err"] <= TOL_ROT,
         f"{asset}: max_rot_err={verify.get('max_rot_err')} > {TOL_ROT}")

    # ② 投影级（两视角都要有）
    views = proj.get("views") or []
    need(proj.get("all_pass") is True, f"{asset}: projection Compare all_pass 非 true")
    need(len(views) >= 2, f"{asset}: 投影视角数 {len(views)} < 2")
    names = {v.get("view") for v in views}
    need({"home", "front"} <= names, f"{asset}: 投影缺视角 { {'home','front'} - names }")
    for v in views:
        need(v.get("PASS_1px") is True,
             f"{asset}/{v.get('view')}: PASS_1px 非 true")
        need(isinstance(v.get("max_px_err"), (int, float))
             and v["max_px_err"] <= TOL_PX,
             f"{asset}/{v.get('view')}: max_px_err={v.get('max_px_err')} > {TOL_PX}")
        need(v.get("points", 0) > 0, f"{asset}/{v.get('view')}: 采样点数为 0")

    # ③ 统计基线（契约 v1.4.1 精确值，飘移即回归）
    need(stats.get("asset") == asset, f"{asset}: stats.asset={stats.get('asset')}（期望 {asset}）")
    need(stats.get("A9_triangles_instanced") == a9i,
         f"{asset}: A9 实例 {stats.get('A9_triangles_instanced')} ≠ 基线 {a9i}")
    need(stats.get("A9_triangles_unique") == a9u,
         f"{asset}: A9 去重 {stats.get('A9_triangles_unique')} ≠ 基线 {a9u}")
    need(stats.get("A10_render_geoms_total") == a10,
         f"{asset}: A10 总 {stats.get('A10_render_geoms_total')} ≠ 基线 {a10}")
    need(stats.get("A10_render_geoms_max_per_body") == a10max,
         f"{asset}: A10 单body最大 {stats.get('A10_render_geoms_max_per_body')} ≠ {a10max}")
    need(stats.get("functional_group4_geoms") == g4,
         f"{asset}: group4 件数 {stats.get('functional_group4_geoms')} ≠ {g4}")
    # 许可元数据非空（M1 回归修复：曾为空字符串）
    need(stats.get("license"), f"{asset}: stats.license 为空")
    need(stats.get("license_url"), f"{asset}: stats.license_url 为空")

    # ④ 归档自洽：out 的 verify_geom 与 three 侧校验行数一致 + results 三条 check 全过
    vg = _load(os.path.join(out, "verify_geom.json"))
    need(vg is not None, f"{out}/verify_geom.json 缺失")
    if vg is not None:
        need(vg.get("geoms") is not None and len(vg["geoms"]) == verify.get("geom_count"),
             f"{asset}: out/verify_geom geom 数 {len(vg.get('geoms', []))} ≠ three 侧 {verify.get('geom_count')}")

    checks = results.get("checks") or []
    need(len(checks) >= 3, f"{asset}: results_verify checks 项数 {len(checks)} < 3")
    need(all(c.get("pass") is True for c in checks),
         f"{asset}: results_verify 有 FAIL check")
    need(results.get("mode") == "verify",
         f"{asset}: results_verify mode={results.get('mode')}（非 verify）")
    need(results.get("errors") == [], f"{asset}: 运行期 JS 错误 {results.get('errors')}")

    verdict.append({"asset": asset, "out": out, "results": res,
                    "pass": not errs, "reasons": errs})
    return not errs


def run_self_test():
    """META 自校准：故意篡改，断言检查器必须报出，不被吞掉。"""
    case = CASES[0]
    verify = _load(os.path.join(case[1], "verify_geom_result.json"))
    proj = _load(os.path.join(case[1], "projection_compare.json"))
    results = _load(os.path.join(case[1], "results_verify.json"))
    stats = _load(os.path.join(case[0], "stats.json"))
    if not (verify and proj and results and stats):
        print("SELF-TEST SKIPPED：缺少归档结果")
        return 0
    tampered = []
    c = json.loads(json.dumps(verify)); c["max_pos_err_m"] = 5e-4
    tampered.append(("pos 超差", c, proj, results, stats))
    c2 = json.loads(json.dumps(proj)); c2["views"][0]["max_px_err"] = 3.7
    tampered.append(("投影超差", verify, c2, results, stats))
    c3 = json.loads(json.dumps(results)); c3["checks"][0]["pass"] = False
    tampered.append(("check FAIL", verify, proj, c3, stats))
    c4 = json.loads(json.dumps(stats)); c4["A9_triangles_instanced"] = 999
    tampered.append(("A9 基线与契约不一致", verify, proj, results, c4))
    c5 = json.loads(json.dumps(stats)); c5["license_url"] = ""
    tampered.append(("license_url 为空", verify, proj, results, c5))

    ok = True
    for name, v, p, r, s in tampered:
        verdict = []
        passed = check_case(case, v, p, r, s, verdict)
        if passed:
            print(f"SELF-TEST FAIL: 篡改「{name}」未被检查器报出")
            ok = False
        else:
            print(f"SELF-TEST OK: 篡改「{name}」被报出 → {verdict[0]['reasons'][0]}")
    # 反向：未篡改样本必须通过
    verdict = []
    if not check_case(case, verify, proj, results, stats, verdict):
        print(f"SELF-TEST FAIL: 原始样本被判 FAIL → {verdict[0]['reasons']}")
        ok = False
    else:
        print("SELF-TEST OK: 原始样本通过")
    return 0 if ok else 1


def main(argv):
    if "--self-test" in argv:
        rc = run_self_test()
        print("META 自校准" + ("通过" if rc == 0 else "失败"))
        return rc

    all_verdicts = []
    overall = True
    for case in CASES:
        out, res = case[0], case[1]
        verify = _load(os.path.join(res, "verify_geom_result.json"))
        proj = _load(os.path.join(res, "projection_compare.json"))
        results = _load(os.path.join(res, "results_verify.json"))
        stats = _load(os.path.join(out, "stats.json"))
        verdict = []
        passed = check_case(case, verify, proj, results, stats, verdict)
        all_verdicts.extend(verdict)
        overall = overall and passed

    report = {
        "note": "四资产回归 CI 断言（读归档 JSON 内容判定，判据 docs/asset-spec-ai-pian.md §5.2）",
        "tolerance": {"pos_m": TOL_POS, "rot": TOL_ROT, "px": TOL_PX},
        "cases": all_verdicts,
        "passed": overall,
        "fail_count": sum(1 for v in all_verdicts if not v["pass"]),
    }
    with open(OUT_DIR, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    for v in all_verdicts:
        print(f"{'PASS' if v['pass'] else 'FAIL'} | {v['asset']}" +
              ("" if v["pass"] else " | " + "; ".join(v["reasons"])))
    print(f"\n断言汇总：{len(all_verdicts) - report['fail_count']}/{len(all_verdicts)} PASS"
          f" → {'全过' if overall else '有 FAIL'}（写入 {OUT_DIR}）")
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
