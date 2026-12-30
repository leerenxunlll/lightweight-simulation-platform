# -*- coding: utf-8 -*-
"""MJCF → three.js 渲染资产转换核心（a5 工程化）。

与预验证原型 convert_mjcf.py 的关系：核心算法逐行保留（编译帧取数/可见性口径/
stats 双口径/离屏注入），工程化增量为：
  1. convert() 可编程入口（CLI 与库资产管线共用），ConvertError 显式异常
  2. 资产缓存键 cache_key：MJCF 入口 + 全部依赖文件（XML/mesh）内容 sha256 + 口径参数
     ——内容变即键变，管线可据此跳过重复转换（艾皮安 a3/b7 对接点）
  3. 错误处理：缺 XML/编译失败/mesh 导出失败均显式报错带上下文，不静默产出半成品
  4. 工作副本 XML 用 tempfile 管理，异常路径也保证清理（不污染 vendor）
  5. 输出原子性：全部产物先写临时目录，成功后整体替换 out_dir（半途失败不留残骸）

红线（A13，架构师升格条款）：视觉网格必须直取编译后 mesh_vert/mesh_normal/mesh_face，
trimesh process=False。直读原始 OBJ/STL 会全零件错位 0.13–0.42m（FE-CONVERT-001 §2）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field

os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np  # noqa: E402
import mujoco  # noqa: E402
import trimesh  # noqa: E402

SPEC_VERSION = "ASSET-SPEC-001 v1.5"
PROTOCOL_VERSION = 1
PRIM = {0: "plane", 2: "sphere", 3: "capsule", 5: "cylinder", 6: "box"}

# 已知资产许可注册表（M1 回归遗漏修复：license_url 曾因未传参而为空）。
# 每条 URL 均已联网核实可达并核对许可原文（2026-12-30）：
#   so101 — Apache-2.0，TheRobotStudio/SO-ARM100 LICENSE
#   ur5e  — BSD-3-Clause（ROS Industrial Consortium），menagerie 对应目录 LICENSE
#   rebot — MIT（Seeed Studio），menagerie 对应目录 LICENSE
#           （旧记录指向 Seeed-Studio/rebot 仓库实为 404，已更正）
#   xarm7 — BSD-3-Clause（UFACTORY Inc.），menagerie 对应目录 LICENSE
# 键为 model_dir basename 或 asset_id 的子串匹配（小写包含即可）。
KNOWN_LICENSES = {
    "so101": ("Apache-2.0", "https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE"),
    "ur5e": ("BSD-3-Clause", "https://github.com/google-deepmind/mujoco_menagerie/blob/main/universal_robots_ur5e/LICENSE"),
    "rebot": ("MIT", "https://github.com/google-deepmind/mujoco_menagerie/blob/main/seeed_rebot_devarm/LICENSE"),
    "xarm7": ("BSD-3-Clause", "https://github.com/google-deepmind/mujoco_menagerie/blob/main/ufactory_xarm7/LICENSE"),
}


def resolve_license(model_dir: str, asset_id: str, license_id: str | None,
                    license_url: str | None) -> tuple[str, str]:
    """许可元数据缺省推断：显式入参优先，未给则按已知资产表补齐（避免空 license_url 落盘）。"""
    probe = f"{os.path.basename(model_dir.rstrip('/\\\\'))} {asset_id}".lower()
    known = None
    for key, pair in KNOWN_LICENSES.items():
        if key in probe:
            known = pair
            break
    lic = license_id or (known[0] if known else "BSD-3-Clause")
    url = license_url or (known[1] if known else "")
    return lic, url


def _dump_json(obj, path, indent=1):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=indent, ensure_ascii=False)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class ConvertError(RuntimeError):
    """转换失败（带阶段与上下文）。管线侧应捕获并上报，不得静默跳过。"""

    def __init__(self, stage: str, message: str):
        super().__init__(f"[{stage}] {message}")
        self.stage = stage


def quat_list(q):
    """MuJoCo 原生 [w,x,y,z]，协议同序，直接透传。"""
    return [float(x) for x in q]


def find_scene_xml(model_dir: str) -> str:
    if not os.path.isdir(model_dir):
        raise ConvertError("input", f"模型目录不存在：{model_dir}")
    for cand in ("scene.xml", "scene_bench.xml"):
        p = os.path.join(model_dir, cand)
        if os.path.isfile(p):
            return p
    xmls = [f for f in os.listdir(model_dir) if f.endswith(".xml")]
    if not xmls:
        raise ConvertError("input", f"未在 {model_dir} 找到 MJCF XML")
    for f in xmls:
        txt = _read_text(os.path.join(model_dir, f))
        if "<worldbody" in txt and ("floor" in txt or "light" in txt):
            return os.path.join(model_dir, f)
    return os.path.join(model_dir, xmls[0])


# ---------------------------------------------------------------------------
# 资产缓存键（工程化新增）：入口 + 依赖文件内容 + 口径参数
# ---------------------------------------------------------------------------
def _collect_dependencies(model_dir: str, entry_xml: str) -> list[str]:
    """递归收集 XML include 与 mesh file 依赖（相对 model_dir）。
    只收实际引用文件，避免把目录里无关资产混进键。"""
    seen: set[str] = set()
    queue = [entry_xml]
    deps: list[str] = []
    while queue:
        cur = queue.pop()
        if cur in seen or not os.path.isfile(cur):
            continue
        seen.add(cur)
        deps.append(cur)
        # 只有 XML 才继续解析依赖；mesh 文件（STL 二进制/OBJ）只入键不解析
        if not cur.lower().endswith(".xml"):
            continue
        txt = _read_text(cur)
        base = os.path.dirname(cur)
        for m in re.finditer(r'<include\s+file="([^"]+)"', txt):
            queue.append(os.path.normpath(os.path.join(base, m.group(1))))
        # mesh 文件：asset 段 <mesh file="...">（含 meshdir 前缀）
        meshdir = ""
        md = re.search(r'<compiler[^>]*\bmeshdir="([^"]+)"', txt)
        if md:
            meshdir = md.group(1)
        for m in re.finditer(r'<mesh\b[^>]*\bfile="([^"]+)"', txt):
            queue.append(os.path.normpath(os.path.join(base, meshdir, m.group(1))))
    return sorted(deps)


def compute_cache_key(model_dir: str, entry_xml: str, *, include_group4: bool,
                      keyframe: int, offwidth: int = 1920, offheight: int = 1080,
                      asset_id: str = "", license_id: str = "", license_url: str = "") -> str:
    """内容寻址缓存键：依赖文件 sha256 + 口径参数 + 转换器版本。
    任一依赖内容或口径变化 → 键变化 → 管线须重转。
    asset_id/license 也入键：它们落在 scene.json/stats.json 产物里，
    改了就必须重转（否则缓存 SKIP 会输出旧元数据；M1 回归暴露的空 license_url 即此坑）。"""
    from . import __version__
    h = hashlib.sha256()
    h.update(f"mjcf_convert/{__version__}|g4={include_group4}|key={keyframe}|off={offwidth}x{offheight}|"
             f"asset={asset_id}|lic={license_id}|url={license_url}|".encode())
    # 路径规范化：relpath 统一正斜杠 + 排序，保证跨调用/跨平台键稳定
    entries = []
    for dep in _collect_dependencies(model_dir, entry_xml):
        rel = os.path.relpath(dep, model_dir).replace("\\", "/")
        with open(dep, "rb") as f:
            entries.append((rel, hashlib.sha256(f.read()).hexdigest()))
    for rel, digest in sorted(entries):
        h.update(rel.encode())
        h.update(digest.encode())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 离屏缓冲注入（只改工作副本，不动 vendor 原件）
# ---------------------------------------------------------------------------
def _inject_offbuffer(src_xml: str, dst_xml: str, w: int, h: int) -> None:
    txt = _read_text(src_xml)
    if "<global" in txt and "offwidth" not in txt:
        txt = re.sub(r"<global\b[^>]*/>",
                     lambda m: m.group(0)[:-2].rstrip() + f' offwidth="{w}" offheight="{h}"/>',
                     txt, count=1)
    elif "<global" not in txt:
        m = re.search(r"<mujoco[^>]*>", txt)
        txt = txt[:m.end()] + f'\n  <visual><global offwidth="{w}" offheight="{h}"/></visual>' + txt[m.end():]
    with open(dst_xml, "w", encoding="utf-8") as f:
        f.write(txt)


# ---------------------------------------------------------------------------
# mesh 导出（A13 红线：编译后顶点，geom 局部帧）
# ---------------------------------------------------------------------------
def export_meshes(model, out_dir: str, stats_rows: list, used_mesh_ids=None) -> int:
    glb_dir = os.path.join(out_dir, "glb")
    os.makedirs(glb_dir, exist_ok=True)
    total = 0
    for i in range(model.nmesh):
        if used_mesh_ids is not None and i not in used_mesh_ids:
            continue
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, i) or f"mesh{i}"
        va, vn = int(model.mesh_vertadr[i]), int(model.mesh_vertnum[i])
        na = int(model.mesh_normaladr[i])
        fa, fn = int(model.mesh_faceadr[i]), int(model.mesh_facenum[i])
        # A13：编译后 mesh_vert/normal/face（已含 scale 与惯性主轴帧重定心）
        V = np.asarray(model.mesh_vert[va:va + vn], dtype=np.float64)
        N = np.asarray(model.mesh_normal[na:na + vn], dtype=np.float64)
        F = np.asarray(model.mesh_face[fa:fa + fn], dtype=np.int64)
        if V.shape != (vn, 3) or F.size == 0:
            raise ConvertError("mesh", f"mesh {name} 编译数据形状异常：V{V.shape} F{F.shape}")
        tm = trimesh.Trimesh(vertices=V, faces=F, vertex_normals=N, process=False)
        glb_path = os.path.join(glb_dir, name + ".glb")
        try:
            tm.export(glb_path)
        except Exception as e:
            raise ConvertError("mesh", f"mesh {name} GLB 导出失败：{e}") from e
        total += fn
        stats_rows.append({
            "mesh": name, "triangles": int(fn), "vertices": vn,
            "glb_kb": round(os.path.getsize(glb_path) / 1024, 1),
            "mesh_pos": [float(x) for x in model.mesh_pos[i]],
            "mesh_quat": quat_list(model.mesh_quat[i]),
            "scale": [float(x) for x in model.mesh_scale[i]],
        })
    return total


def build_scene(model, data, exclude_groups, asset_id, license_id, license_url):
    bodies, a10 = [], []
    for b in range(model.nbody):
        bname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b) or f"body{b}"
        parent = int(model.body_parentid[b]) if b > 0 else None
        geoms = []
        visual_count = 0
        for g in range(model.ngeom):
            if model.geom_bodyid[g] != b:
                continue
            grp = int(model.geom_group[g])
            if grp in exclude_groups:
                continue
            visual_count += 1
            mesh_id = int(model.geom_dataid[g])
            mesh_name = (mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mesh_id)
                         if mesh_id >= 0 else None)
            mat_id = int(model.geom_matid[g])
            rgba = ([float(x) for x in model.mat_rgba[mat_id]] if mat_id >= 0
                    else [float(x) for x in model.geom_rgba[g]])
            gtype = int(model.geom_type[g])
            geoms.append({
                "geom_id": g,
                "name": mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or f"geom{g}",
                "kind": "mesh" if mesh_name else PRIM.get(gtype, "unknown"),
                "mesh": mesh_name,
                "group": grp,
                "functional": grp == 4,
                "pos": [float(x) for x in model.geom_pos[g]],
                "quat": quat_list(model.geom_quat[g]),
                "size": [float(x) for x in model.geom_size[g]],
                "rgba": rgba,
            })
        joint = None
        if model.body_jntnum[b] > 0:
            j = int(model.body_jntadr[b])
            jtype = int(model.jnt_type[j])
            joint = {
                "name": mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j),
                "type": {0: "free", 1: "ball", 2: "slide", 3: "hinge"}.get(jtype, "unknown"),
                "axis": [float(x) for x in model.jnt_axis[j]],
                "range": [float(x) for x in model.jnt_range[j]],
            }
        bodies.append({"id": b, "name": bname, "parent": parent,
                       "pos": [float(x) for x in model.body_pos[b]],
                       "quat": quat_list(model.body_quat[b]),
                       "geoms": geoms, "joint": joint})
        a10.append({"body": bname, "visual_geoms": visual_count})

    meshes = []
    for i in range(model.nmesh):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, i) or f"mesh{i}"
        meshes.append({"name": name, "url": f"glb/{name}.glb",
                       "triangles": int(model.mesh_facenum[i])})
    scene = {
        "type": "scene", "version": PROTOCOL_VERSION, "revision": 1,
        "scene_id": asset_id + "-preverify", "engine": "mujoco",
        "qpos_layout": [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j) for j in range(model.njnt)],
        "qvel_layout": [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j) + "_v" for j in range(model.njnt)],
        "bodies": bodies,
        "assets": [{"asset_id": asset_id, "license": license_id, "license_url": license_url,
                    "meshes": meshes}],
        "sites": [],
    }
    return scene, a10


def build_state(model, data, seq=0):
    xfrc = []
    for b in range(model.nbody):
        xfrc.extend([float(x) for x in data.xpos[b]])
        xfrc.extend(quat_list(data.xquat[b]))
    return {"type": "state", "seq": seq, "sim_time": float(data.time),
            "qpos": [float(x) for x in data.qpos],
            "qvel": [float(x) for x in data.qvel],
            "xfrc": xfrc, "sensors": {}, "ctrl": [float(x) for x in data.ctrl],
            "engine_tick_ms": 0.0, "events": []}


def geom_world_truth(model, data, scene):
    rows = []
    for b in scene["bodies"]:
        for g in b["geoms"]:
            gid = g["geom_id"]
            rows.append({"geom_id": gid, "geom_name": g["name"], "body": b["name"],
                         "xpos": [float(x) for x in data.geom_xpos[gid]],
                         "xmat": [float(x) for x in np.asarray(data.geom_xmat[gid]).reshape(9)]})
    return rows


def render_native(model, data, out_dir, tag, azimuth, elevation, distance, lookat,
                  width=1280, height=720):
    r = mujoco.Renderer(model, height=height, width=width)
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    cam.azimuth, cam.elevation, cam.distance = azimuth, elevation, distance
    cam.lookat = list(lookat)
    r.update_scene(data, camera=cam)
    img = np.asarray(r.render()).copy()
    from PIL import Image
    png = os.path.join(out_dir, f"native_{tag}.png")
    Image.fromarray(img).save(png)
    glcam = mujoco.mjv_camera2GLCamera(model, data, cam)
    params = {"fovy_deg": float(model.vis.global_.fovy),
              "pos": [float(x) for x in glcam.pos],
              "forward": [float(x) for x in glcam.forward],
              "up": [float(x) for x in glcam.up],
              "azimuth": azimuth, "elevation": elevation, "distance": distance,
              "lookat": [float(x) for x in lookat],
              "width": width, "height": height}
    _dump_json(params, os.path.join(out_dir, f"camera_{tag}.json"))
    r.close()
    return params


def build_stats(model, scene, rows, total_tris, asset_id, license_id, license_url,
                src, include_group4, cache_key):
    """stats 双口径（ASSET-SPEC-001 v1.5）：geom 实例主判定 + mesh 去重并列。"""
    def is_budget(g):
        return not g.get("functional", False)

    def tris_of(g):
        mid = int(model.geom_dataid[g["geom_id"]])
        return int(model.mesh_facenum[mid]) if (g["kind"] == "mesh" and mid >= 0) else 0

    budget_geoms = [g for b in scene["bodies"] for g in b["geoms"] if is_budget(g)]
    func_geoms = [g for b in scene["bodies"] for g in b["geoms"] if not is_budget(g)]
    a10_budget = [{"body": b["name"],
                   "render_geoms": sum(1 for g in b["geoms"] if is_budget(g))}
                  for b in scene["bodies"]]
    vis_total = sum(r["render_geoms"] for r in a10_budget)
    vis_max = max(r["render_geoms"] for r in a10_budget)
    vis_tris = sum(tris_of(g) for g in budget_geoms)
    func_tris = sum(tris_of(g) for g in func_geoms)
    scene_prims = [g for g in scene["bodies"][0]["geoms"]] if scene["bodies"] else []
    asset_geoms = [g for b in scene["bodies"][1:] for g in b["geoms"] if is_budget(g)]
    a10_asset_total = len(asset_geoms)
    a10_asset_max = max((sum(1 for g in b["geoms"] if is_budget(g))
                         for b in scene["bodies"][1:]), default=0)
    from . import __version__
    return {
        "asset": asset_id, "license": license_id, "license_url": license_url,
        "mjcf": os.path.basename(src),
        "spec_version": SPEC_VERSION,
        "converter_version": f"mjcf_convert {__version__}",
        "cache_key": cache_key,
        "nbody": int(model.nbody), "ngeom_total": int(model.ngeom),
        "visibility_rule": "geom_group not in {3,4}" + ("（本次含 group4 白名单）" if include_group4 else ""),
        "A9_triangles_instanced": vis_tris,
        "A9_triangles_unique": sum(int(model.mesh_facenum[int(model.geom_dataid[g["geom_id"]])])
                                   for g in {gg["mesh"]: gg for gg in budget_geoms
                                             if gg["kind"] == "mesh"}.values()),
        "A10_render_geoms_total": vis_total,
        "A10_render_geoms_max_per_body": vis_max,
        "A10_mesh_instances": sum(1 for g in budget_geoms if g["kind"] == "mesh"),
        "A10_primitive_instances": sum(1 for g in budget_geoms if g["kind"] != "mesh"),
        "scene_primitives": [{"geom_id": g["geom_id"], "name": g["name"], "kind": g["kind"]}
                             for g in scene_prims],
        "A10_asset_only_total": a10_asset_total,
        "A10_asset_only_max_per_body": a10_asset_max,
        "functional_group4_geoms": len(func_geoms),
        "functional_group4_triangles_instanced": func_tris,
        "functional_group4_names": [g["name"] for g in func_geoms],
        "mesh_count_exported": len(rows), "total_triangles_exported": total_tris,
        "a9_mesh_table": rows, "a10_body_table": a10_budget,
        # A9 面数不作准入硬门禁（ARCH-LOD-001 v1.1）：5 万为 LOD1 触发参考值
        "budget_check": {"A9_lod1_reference_50000_instanced": vis_tris <= 50000,
                         "A10_limit_64_per_body": vis_max <= 64,
                         "A10_limit_64_total": vis_total <= 64},
    }


@dataclass
class ConvertResult:
    out_dir: str
    scene: dict
    state: dict
    stats: dict
    cache_key: str
    native_views: list = field(default_factory=list)


def convert(model_dir: str, out_dir: str, *, asset_id: str | None = None,
            license_id: str | None = None, license_url: str | None = None,
            include_group4: bool = False, keyframe: int = 0,
            render: bool = True, offwidth: int = 1920, offheight: int = 1080,
            verbose: bool = True) -> ConvertResult:
    """可编程转换入口（CLI 与资产管线共用）。

    失败抛 ConvertError（带阶段）；成功时 out_dir 内产物完整（原子替换）。
    cache_key 供管线做内容寻址缓存：键未变可跳过重转。
    license_id/license_url 未给时按 KNOWN_LICENSES 自动推断（避免空值落盘）。
    """
    model_dir = os.path.abspath(model_dir)
    out_dir = os.path.abspath(out_dir)
    asset_id = asset_id or os.path.basename(model_dir.rstrip("/\\"))
    license_id, license_url = resolve_license(model_dir, asset_id, license_id, license_url)
    src = find_scene_xml(model_dir)
    cache_key = compute_cache_key(model_dir, src, include_group4=include_group4,
                                  keyframe=keyframe, offwidth=offwidth, offheight=offheight,
                                  asset_id=asset_id, license_id=license_id, license_url=license_url)
    if verbose:
        print(f"[1] MJCF: {src}  cache_key={cache_key[:16]}…")

    # 工作副本放 model_dir（include 相对路径依赖），tempfile 命名保证异常也清理
    bench_fd, bench_xml = tempfile.mkstemp(prefix="_bench_qian_", suffix=".xml", dir=model_dir)
    os.close(bench_fd)
    # 原子产出：先写临时目录，成功后替换
    staging = tempfile.mkdtemp(prefix="_convert_", dir=os.path.dirname(out_dir) or ".")
    try:
        _inject_offbuffer(src, bench_xml, offwidth, offheight)
        try:
            model = mujoco.MjModel.from_xml_path(bench_xml)
        except Exception as e:
            raise ConvertError("compile", f"MuJoCo 编译失败（{os.path.basename(src)}）：{e}") from e
        data = mujoco.MjData(model)
        if model.nkey > 0 and keyframe >= 0:
            mujoco.mj_resetDataKeyframe(model, data, min(keyframe, model.nkey - 1))
        mujoco.mj_forward(model, data)
        if verbose:
            print(f"    nbody={model.nbody} ngeom={model.ngeom} nmesh={model.nmesh} nkey={model.nkey}")

        exclude_groups = {3} if include_group4 else {3, 4}
        scene, _ = build_scene(model, data, exclude_groups, asset_id, license_id, license_url)
        used_mesh_ids = {int(model.geom_dataid[g["geom_id"]])
                         for b in scene["bodies"] for g in b["geoms"]
                         if g["kind"] == "mesh" and int(model.geom_dataid[g["geom_id"]]) >= 0}
        rows: list = []
        total_tris = export_meshes(model, staging, rows, used_mesh_ids)
        exported = {r["mesh"] for r in rows}
        scene["assets"][0]["meshes"] = [m for m in scene["assets"][0]["meshes"] if m["name"] in exported]
        state = build_state(model, data)
        stats = build_stats(model, scene, rows, total_tris, asset_id, license_id, license_url,
                            src, include_group4, cache_key)
        _dump_json(scene, os.path.join(staging, "scene.json"))
        _dump_json(state, os.path.join(staging, "state_home.json"), indent=None)
        _dump_json({"note": "MuJoCo d.geom_xpos / d.geom_xmat 世界位姿基准，供 three 侧逐 geom 数值比对",
                    "geoms": geom_world_truth(model, data, scene)},
                   os.path.join(staging, "verify_geom.json"))
        _dump_json(stats, os.path.join(staging, "stats.json"))
        if verbose:
            print(f"    A9 实例面数 {stats['A9_triangles_instanced']} / 去重 {stats['A9_triangles_unique']}")
            print(f"    A10 渲染子件 总{stats['A10_render_geoms_total']} 单body最大{stats['A10_render_geoms_max_per_body']}")

        views = []
        if render:
            pts = np.array([np.asarray(data.geom_xpos[g["geom_id"]])
                            for b in scene["bodies"] for g in b["geoms"]])
            ctr = (pts.min(0) + pts.max(0)) / 2
            span = float(np.linalg.norm(pts.max(0) - pts.min(0)))
            dist = max(0.6, span * 1.35)
            for tag, az, el in (("home", 135, -20), ("front", 90, 0)):
                views.append(render_native(model, data, staging, tag, az, el, dist, ctr))
            _dump_json({"lookat": [float(x) for x in ctr], "span": span, "distance": dist},
                       os.path.join(staging, "framing.json"))

        # 原子替换 out_dir
        if os.path.isdir(out_dir):
            backup = out_dir + "_old"
            if os.path.isdir(backup):
                shutil.rmtree(backup)
            os.replace(out_dir, backup)
            os.replace(staging, out_dir)
            shutil.rmtree(backup)
        else:
            os.makedirs(os.path.dirname(out_dir), exist_ok=True)
            os.replace(staging, out_dir)
        if verbose:
            print(f"[done] 产出目录 {out_dir}")
        return ConvertResult(out_dir=out_dir, scene=scene, state=state, stats=stats,
                             cache_key=cache_key, native_views=views)
    finally:
        try:
            os.remove(bench_xml)
        except OSError:
            pass
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)