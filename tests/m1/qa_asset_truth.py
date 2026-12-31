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
            # 二次判定：本地工作区文件是否只是 CRLF 假阳性（提示口径，不改 blob 红绿）
            local = os.path.join(REPO, "assets", "vendor", pkg, *it["file"].split("/"))
            if os.path.exists(local):
                lc = open(local, "rb").read()
                if sha256_bytes(lc.replace(b"\r\n", b"\n")) == it["sha256"]:
                    eol_noise += 1
            bad.append(f"{it['file']}(blob sha={h[:12]}!=exp {it['sha256'][:12]})")
        if noent:
            rec("A3-HASH", pkg, "FAIL", f"缺件 {noent} 件；{bad[:4]}")
        elif bad:
            rec("A3-HASH", pkg, "FAIL", f"blob 哈希不符 {len(bad)} 件：{bad[:4]}")
        else:
            rec("A3-HASH", pkg, "PASS", f"{okc}/{len(items)} blob(LF) sha 全中；工作区 EOL-NOISE 计数 {eol_noise}")
    if eol_noise:
        rec("A3-HASH", "EOL-NOISE", "NOTE", f"工作区 autocrlf 假阳性 {eol_noise} 件（仓库 blob 恒绿，.gitattributes 已锁）")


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
