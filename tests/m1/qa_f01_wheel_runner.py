# -*- coding: utf-8 -*-
"""F-01 wheel 面正式执行器：断言落头+四块逐字跑+traceback 前缀核查+result_json 落盘。"""
import json
import os
import re
import subprocess
import sys
import time

PY = r"C:\Users\XUN\WorkBuddy\qa-f01-neutral\v\Scripts\python.exe"  # venv 解释器（客户 wheel 态），非系统 python
assert os.path.exists(PY), "venv 解释器不存在"
QS = r"C:\Users\XUN\WorkBuddy\qa-f01-neutral\qs"
OUT = r"C:\Users\XUN\WorkBuddy\lulu-wt-yan\tests\m1\evidence_qa\F01-wheel"
os.makedirs(OUT, exist_ok=True)
log_lines = []
checks = []


def emit(s):
    log_lines.append(s)
    print(s)


def sh(args, cwd, timeout=300):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ---- 判据前置断言（中立目录，cwd 无源码树）----
rc, out = sh([PY, "-c", "import lulusim; print(lulusim.__file__); print(lulusim.__version__)"],
             r"C:\Users\XUN\WorkBuddy")
emit("== 前置断言（cwd=WorkBuddy 根，无 lulusim 源码树）==")
emit(out.strip())
f = [l for l in out.strip().splitlines()]
shadow_ok = len(f) >= 2 and "site-packages" in f[0] and "0.1.0b0" in f[1]
checks.append({"check": "A1 __file__ 落 site-packages + 版本=0.1.0b0", "ok": shadow_ok,
               "detail": f[0] if f else out})

# wheel 自证
rc, out = sh([PY, "-c",
              "import zipfile;z=zipfile.ZipFile(r'C:\\Users\\XUN\\WorkBuddy\\qa-f01-wheel\\dist"
              "\\lulusim-0.1.0b0-py3-none-any.whl');n=z.namelist();"
              "print(len(n));print(any('quad_platform.xml' in x for x in n));"
              "print(any('tasks/quad.py' in x for x in n))"], r"C:\Users\XUN\WorkBuddy")
emit("== wheel members 核查 ==")
emit(out.strip())
mem = out.strip().splitlines()
checks.append({"check": "A2 wheel 226 members 含 quad 资产/helper",
               "ok": mem and mem[0] == "226" and "True" in mem[1] and "True" in mem[2],
               "detail": out.strip()[:150]})

# 预期输出对照表（tag 态 docs/quickstart.md 逐字提取的 ```text 段）
qs = open(r"C:\Users\XUN\WorkBuddy\qa-f01-wheel\docs\quickstart.md", encoding="utf-8").read()
expect_blocks = re.findall(r'```text\n(.*?)```', qs, re.S)
expect = {i: [l for l in b.strip().splitlines() if l.strip()] for i, b in enumerate(expect_blocks)}

results = {}
for i in (0, 1, 2):
    rc, out = sh([PY, "-u", os.path.join(QS, f"qs_tag_{i}.py")], QS, timeout=420)
    emit(f"===== qs_tag_{i}（EXIT={rc}）=====")
    emit(out.strip())
    lines = [l.strip() for l in out.strip().splitlines() if l.strip()]
    exp = expect.get(i, [])
    # 逐字比对：文档预期行须全部出现于实测输出
    missing = [e for e in exp if not any(e in l for l in lines)]
    if i == 2:
        # 文档声明收敛尾区间：pos 第三分量 1.003–1.004，做区间容差
        tol = [e for e in missing if "pos = [1.2" in e]
        if tol:
            ok = bool(re.search(r"pos = \[1\.2, 1\.00[34]", out))
            missing = [e for e in missing if e not in tol]
            checks.append({"check": f"B{i+1} 块{i} 收敛尾区间（1.003–1.004）", "ok": ok,
                           "detail": "实测 pos 第三分量在文档声明区间内" if ok else out[:120]})
    checks.append({"check": f"B{i+1} 块{i} wheel 面逐字可运行+输出与文档一致",
                   "ok": rc == 0 and not missing,
                   "detail": f"exit={rc} 缺行={missing if missing else '无'}"})
    results[f"block{i}"] = {"exit": rc, "missing": missing}

# 块3：说明性惯用式（缩进片段非完整块）——dedent 后语法有效性验证
src3 = open(os.path.join(QS, "qs_tag_3.py"), encoding="utf-8").read()
compile_ok = True
try:
    compile(re.sub(r"^  ", "", src3, flags=re.M), "qs3", "exec")
except SyntaxError as e:
    compile_ok = False
    emit(f"== 块3 dedent 语法验证 FAIL: {e}")
checks.append({"check": "B4 块3 说明性惯用式 dedent 后语法有效（完整块语境依赖 sim/qc 不计判定）",
               "ok": compile_ok, "detail": "compile() 通过" if compile_ok else "语法错"})

# ---- 跑后双保险：本轮所有 traceback 路径前缀核 ----
tb_bad = [l for l in log_lines if "qa-f01-wheel\\lulusim" in l or ("qa-f01-wheel/lulusim" in l)]
src_tree_hits = [l for l in log_lines if re.search(r"[A-Za-z]:\\\\?Users\\\\?XUN\\\\?WorkBuddy\\\\?(lulu-wt|qa-v1|qa-f01-wheel)", l)
                 and "site-packages" not in l]
checks.append({"check": "C1 跑后 traceback/路径前缀无源码树遮蔽（遮蔽轮=无效）",
               "ok": not tb_bad, "detail": f"源码树前缀命中={len(tb_bad)} 行" if tb_bad else "全部落 site-packages/测试脚本自身"})

n_pass = sum(1 for c in checks if c["ok"])
verdict = "通过" if n_pass == len(checks) else "不通过"
emit(f"\n== F-01 wheel 面判定: {n_pass}/{len(checks)} -> {verdict} ==")

result = {
    "case": "M1L-F-01", "criteria": "QA-M1-LIB-001 v1.7.1（de33b6f 五段完备判据）",
    "role": "F-01 首跑正式判定（wheel 客户态）",
    "tested_commit": "af83bbf9b37aac2e15a83d7c9d3696aba6d8aeb1",
    "tag": "lulusim-v0.1.0-beta",
    "wheel": {"built_from": "tag clone scripts/build_wheel.py（官方链）",
              "sha256": "6cf5cf8bd19e96c788c3fe7fcba4208a82092af76a22a459c997b8ba03b6d04c",
              "bytes": 20128410, "members": 226},
    "carrier_note": "venv=中立目录 qa-f01-neutral\\v，pip install 全依赖（客户姿势）；"
                    "对照：直接 pip wheel 绕官方 build_wheel.py 得 9,683B 空壳（无资产）——构建必须走官方脚本，"
                    "且与 3e8bda4 态 wheel(70f27d6…) SHA 不同属正常（被测=tag 态）",
    "checks": checks, "summary": f"{n_pass}/{len(checks)}", "conclusion": verdict,
    "env": {"python": sh([PY, "--version"], r"C:\Users\XUN\WorkBuddy")[1].strip() or sys.version.split()[0],
            "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
}
json.dump(result, open(os.path.join(OUT, "result_json.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
open(os.path.join(OUT, "f01_wheel_run.log"), "w", encoding="utf-8").write("\n".join(log_lines))
print("evidence written:", OUT)
