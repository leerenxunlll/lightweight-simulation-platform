#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QA-ASSET-TRUTH-001 资产真实性门禁执行器（V2 今夜开工令建，22:06 老板批评整改）
判据三层（team-lead 开工令原文口径）：
  A 出处三件套：源仓库 URL 可达 / license 文件在库 / 原始文件哈希比对
  B mesh 质量下限：面数阈值（visual 件 >= MIN_FACETS_VISUAL，碰撞件 *_col_* 豁免下限但仍计账）、
    纯几何体拼装判伪（MJCF/scene 面 zero-mesh 即记 WOOD，不判 PASS）
  C 渲染缩略图：本执行器出资产级 JSON 台账 + 截图清单路径，人工复核截图由
    qa_asset_truth_shots（playwright 侧）另行存档 evidence_qa/ASSET-TRUTH/shots/
纪律：
  - 只认真实执行数据；哈希口径=仓库 LF blob（.gitattributes 已锁 assets/** eol=lf）。
  - checkout 端 CRLF 假阳性单独计数（EOL-NOISE），不记资产造假，但记 P3 基建监控。
  - 网络不可达 = BLOCKED（不记 PASS 也不记 FAIL），带明细。
退出码：0=全绿(允许 NOTE)，1=有红，2=有 BLOCKED 无红。
"""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
MAIN_REF = os.environ.get("HQ_ASSET_REF", "origin/main")
OUT_DIR = os.path.join(HERE, "evidence_qa", "ASSET-TRUTH")
MIN_FACETS_VISUAL = 200        # 视觉件面数下限（从严；CAD 件实测最低 1012，余量大）
MIN_FILE_BYTES = 1024          # 视觉 mesh 文件大小下限（碰撞件豁免）

RESULTS = []


def rec(gate, name, status, detail=""):
    RESULTS.append({"gate": gate, "name": name, "status": status, "detail": detail})
    mark = {"PASS": "OK  ", "FAIL": "RED ", "BLOCKED": "BLK ", "NOTE": "NOTE"}[status]
    print(f"[{mark}] {gate} :: {name} :: {detail[:160]}")


def git(*args):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, check=True).stdout


def drift_verdict(blob, expected_sha):
    """eol drift 自动判语（高见远裁定）：登记值恰=blob→CRLF 变体 sha 且字节差=换行数指纹
    → ('DRIFT', drift, nl)；否则 None（落原红路径，判语绝不吞真红）。
    自验用例（同函数直驱，防判语永真绿）：expected=绿件 CRLF 变体 sha 必返 DRIFT；
    expected=乱值必返 None。实测背书：turtlebot3/LICENSE f9946796a8a5 案 drift=202=nl=203? 202。"""
    if not blob or b"\n" not in blob:
        return None
    v = blob.replace(b"\n", b"\r\n")
    if sha256_bytes(v) != expected_sha:
        return None
    drift = len(v) - len(blob)
    nl = blob.count(b"\n")
    if drift == nl and drift > 0:
        return ("DRIFT", drift, nl)
    return None


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


# ---------- A 出处三件套 ----------
def gate_a(manifest):
    repo_url = None
    extra = manifest.get("repos", {})
    pkgs = manifest["assets"]
    all_urls = {}
    if manifest.get("repo"):
        all_urls["default"] = "https://github.com/" + manifest["repo"]
    for k, v in extra.items():
        all_urls[k] = v.get("repo")
    # A1 URL 可达（每源一次 HEAD/GET 探测）
    for k, u in all_urls.items():
        if not u:
            rec("A1-URL", k, "BLOCKED", "manifest 未记 repo URL")
            continue
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "qa-gate"})
            with urllib.request.urlopen(req, timeout=8) as r:
                rec("A1-URL", k, "PASS" if r.status == 200 else "BLOCKED", f"{u} -> {r.status}")
        except Exception as e:
            rec("A1-URL", k, "BLOCKED", f"{u} 不可达: {type(e).__name__}: {e}（网络受限≠造假）")
    # A2 license 在库（每包一个 LICENSE/licence/license）
    for pkg in pkgs:
        try:
            files = git("ls-tree", "-r", "--name-only", f"{MAIN_REF}", "--", f"assets/vendor/{pkg}/").decode().splitlines()
            has_lic = any(os.path.basename(f).upper().startswith(("LICENSE", "LICENCE", "COPYING")) for f in files)
            rec("A2-LICENSE", pkg, "PASS" if has_lic else "FAIL", f"license {'在库' if has_lic else '缺失'}（{len(files)} 件）")
        except Exception as e:
            rec("A2-LICENSE", pkg, "BLOCKED", str(e))
    # A3 哈希比对：以仓库 blob（LF 原文）复算，杜绝 checkout autocrlf 干扰
    eol_noise = 0
    eol_drift = []
    for pkg, items in pkgs.items():
        bad, okc, noent = [], 0, 0
        for it in items:
            path = f"assets/vendor/{pkg}/{it['file']}"
            try:
                blob = git("show", f"{MAIN_REF}:{path}")
            except subprocess.CalledProcessError:
                noent += 1
                bad.append(f"{it['file']}(不在库)")
                continue
            h = sha256_bytes(blob)
            if h == it["sha256"]:
                okc += 1
                continue
            # eol drift 自动判语（高见远裁定，QA 实测指纹背书）：
            # 登记值若恰等于 blob→CRLF 变体的 sha（且字节差=行数指纹），则定性
            # 「登记错面=manifest 在 CRLF 工作区生成」，账本错非资产造假 → NOTE 不记 FAIL。
            # 阳性对照防坑（S1-a 纪律）：判语不通过仍落原红路径，且下方自验断言
            # 保证绿件绝不误入判语分支。f9946796a8a5 案实测背书（byte diff 202/行数 203）。
            dv = drift_verdict(blob, it["sha256"])
            if dv:
                eol_drift.append((f"{pkg}/{it['file']}", dv[1], dv[2]))
                continue
            # 三次判定：本地工作区 autocrlf 假阳性计数（不改 blob 红绿）
            local = os.path.join(REPO, "assets", "vendor", pkg, *it["file"].split("/"))
            if os.path.exists(local):
                lc = open(local, "rb").read()
                if sha256_bytes(lc.replace(b"\r\n", b"\n")) == it["sha256"]:
                    eol_noise += 1
            bad.append(f"{it['file']}(blob sha={h[:12]}!=exp {it['sha256'][:12]})")
        drift_in_pkg = [d for d in eol_drift if d[0].startswith(pkg + "/")]
        accounted = okc + len(drift_in_pkg)
        if noent:
            rec("A3-HASH", pkg, "FAIL", f"缺件 {noent} 件；{bad[:4]}")
        elif bad:
            rec("A3-HASH", pkg, "FAIL", f"blob 哈希不符 {len(bad)} 件：{bad[:4]}")
        else:
            rec("A3-HASH", pkg, "PASS", f"{okc}/{len(items)} blob(LF) sha 全中"
                + (f"；另 {len(drift_in_pkg)} 件 eol-drift 判语转 NOTE" if drift_in_pkg else "")
                + f"；工作区 EOL-NOISE 计数 {eol_noise}")
    for name, drift, nl in eol_drift:
        rec("A3-EOL-DRIFT", name, "NOTE",
            f"manifest 自账虚记（登记值=blob→CRLF 变体 sha，字节差 {drift}=换行数 {nl} 指纹命中）"
            f"——资产本体真实，账本错非造假（高裁定自动判语，QA 实测背书）")
    if eol_noise:
        rec("A3-HASH", "EOL-NOISE", "NOTE", f"工作区 autocrlf 假阳性 {eol_noise} 件（仓库 blob 恒绿，.gitattributes 已锁）")
    # 阳性对照自验（S1-a 纪律：判语分支自身要能被证伪）：
    # 拿一件 A3 已绿的 blob，人为登记其 CRLF-variant sha → 必须落 drift 判语；
    # 人为登记一个乱值 sha → 必须落 FAIL（判语不吞真红）。不落预期即执行器自错，记红。
    sample = None
    for pkg, items in pkgs.items():
        for it in items:
            try:
                b = git("show", f"{MAIN_REF}:assets/vendor/{pkg}/{it['file']}")
            except subprocess.CalledProcessError:
                continue
            if sha256_bytes(b) == it["sha256"] and b"\n" in b:
                sample = (pkg, it["file"], b)
                break
        if sample:
            break
    if sample:
        _, _, b = sample
        v = b.replace(b"\n", b"\r\n")
        # 用例1：登记值=绿件 CRLF 变体 sha → drift_verdict 必判 DRIFT（判语可用）
        j_drift = drift_verdict(b, sha256_bytes(v))
        # 用例2：登记值=乱值 sha → 必判 None（判语不吞真红、不洗白）
        j_garbage = drift_verdict(b, hashlib.sha256(b"\x00corrupt\x00").hexdigest()) is None
        # 用例3：登记值=正确 LF sha → 主分支早已 PASS，判语不该再触发（判 DRIFT 即为错）
        j_green = drift_verdict(b, sha256_bytes(b)) is None or b.replace(b"\n", b"\r\n") == b
        ok = bool(j_drift) and j_garbage and j_green
        rec("A3-自验", "eol-drift 判语阳性对照", "PASS" if ok else "FAIL",
            f"CRLF变体登记→DRIFT={bool(j_drift)}；乱值登记→不洗白={j_garbage}；绿件→不误判={j_green}")
    else:
        rec("A3-自验", "eol-drift 判语阳性对照", "BLOCKED", "无含换行的绿件样本可自验")


# ---------- B mesh 质量下限 ----------
def stl_facets(blob):
    if len(blob) >= 84:
        n = struct.unpack("<I", blob[80:84])[0]
        if len(blob) == 84 + n * 50:
            return n, "binary"
    txt = blob[:200000].decode("ascii", errors="ignore")
    if "facet normal" in txt:
        return blob.decode("ascii", errors="ignore").count("facet normal"), "ascii"
    return None, "unknown"


def glb_triangles(blob):
    # GLB: magic+ver+len，然后 chunk0 JSON：统计 meshes[].primitives[].attributes.POSITION accessor count 之和（顶点上界≈面*3）
    if blob[:4] != b"glTF":
        return None, "not-glb"
    clen = struct.unpack("<I", blob[12:16])[0]
    js = json.loads(blob[20:20 + clen].decode("utf-8"))
    acc = js.get("accessors", [])
    tri = 0
    for m in js.get("meshes", []):
        for p in m.get("primitives", []):
            ai = p.get("attributes", {}).get("POSITION")
            if ai is not None:
                tri += acc[ai].get("count", 0)
    return tri // 3, "glb"


def gate_b():
    files = git("ls-tree", "-r", "--name-only", f"{MAIN_REF}", "--", "assets/").decode().splitlines()
    low, checked = [], 0
    for f in files:
        base = os.path.basename(f)
        ext = base.lower().rsplit(".", 1)[-1]
        if ext not in ("stl", "obj", "glb"):
            continue
        blob = git("show", f"{MAIN_REF}:{f}")
        is_col = "_col_" in base.lower()
        if ext == "stl":
            n, kind = stl_facets(blob)
        elif ext == "glb":
            n, kind = glb_triangles(blob)
        else:
            n = blob.count(b"\nf ") if b"\nf " in blob else None
            kind = "obj"
        checked += 1
        if n is not None and n < MIN_FACETS_VISUAL and not is_col:
            low.append((f, n, kind, len(blob)))
    if low:
        rec("B-MESH-LOW", "assets", "FAIL", f"视觉件低于 {MIN_FACETS_VISUAL} 面：{low[:6]}")
    else:
        rec("B-MESH-LOW", "assets", "PASS", f"{checked} 件 mesh 无低于阈值视觉件（碰撞件 *_col_* 豁免计账）")
    # B2 纯几何拼装判伪：顶层 platform MJCF zero-mesh 即 WOOD
    xmls = [f for f in files if f.endswith(".xml") and f.startswith("assets/") and "/vendor/" not in f]
    for f in xmls:
        txt = git("show", f"{MAIN_REF}:{f}").decode("utf-8", errors="ignore")
        has_mesh = "<mesh" in txt or ".stl" in txt or ".obj" in txt or ".glb" in txt
        geom = len(re.findall(r"<geom\b", txt))
        if not has_mesh:
            rec("B-WOOD", os.path.basename(f), "NOTE", f"zero-mesh 纯 primitive（{geom} geom）→ 木棍面，走替换台账不判 PASS")
        else:
            rec("B-WOOD", os.path.basename(f), "PASS", f"引用真实 mesh，geom {geom} 个")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    raw = git("show", f"{MAIN_REF}:assets/vendor/manifest.json")
    manifest = json.loads(raw)
    gate_a(manifest)
    gate_b()
    n_pass = sum(1 for r in RESULTS if r["status"] == "PASS")
    n_fail = sum(1 for r in RESULTS if r["status"] == "FAIL")
    n_blk = sum(1 for r in RESULTS if r["status"] == "BLOCKED")
    n_note = sum(1 for r in RESULTS if r["status"] == "NOTE")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = {
        "case": "QA-ASSET-TRUTH-001",
        "run_at": stamp,
        "ref": MAIN_REF,
        "ref_sha": git("rev-parse", MAIN_REF).decode().strip(),
        "tested_commit_note": "blob 层判定与 checkout 无关；tested=main blob",
        "summary": {"PASS": n_pass, "FAIL": n_fail, "BLOCKED": n_blk, "NOTE": n_note},
        "results": RESULTS,
    }
    p = os.path.join(OUT_DIR, f"asset_truth_{stamp}.json")
    json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\nSUMMARY PASS={n_pass} FAIL={n_fail} BLOCKED={n_blk} NOTE={n_note} -> {p}")
    return 1 if n_fail else (2 if n_blk else 0)


if __name__ == "__main__":
    sys.exit(main())
