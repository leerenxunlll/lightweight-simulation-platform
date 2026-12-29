# -*- coding: utf-8 -*-
"""MJCF → three.js 场景图转换器可行性预验证（只读预研原型，非业务代码）

用法：
    python convert_mjcf.py <model_dir> <out_dir> [--keyframe 0] [--no-render]

关键实现要点（预验证中踩到的坑，务必保留）：
  1. **必须使用 MuJoCo 编译后的 mesh 顶点/法线/面索引**（model.mesh_vert / mesh_normal /
     mesh_face），而不是直接用 trimesh 读原始 OBJ/STL 顶点。MuJoCo 编译期会把网格
     重定心+重定向到惯性主轴帧：
         v_compiled = R(mesh_quat)^T · (v_raw - mesh_pos)
     漏掉这一层会让整个零件在 body 内平移+旋转错位（UR5e 实测肩盖顶偏差 62px≈0.21m）。
     编译后的顶点已处于 **geom 局部帧**，因此 three 侧只需施加 geom.pos/geom.quat。
  2. mesh scale 已烘进编译顶点，three 侧不要再乘 scale。
  3. 只转 visual 组（Menagerie: group=2），collision 组（group=3）不进视口。
  4. 输出 scene/state 遵循 ARCH-SNAP-001 v1.0-frozen：xfrc 序＝bodies 声明序，含 world
     id 0 恒等位姿；四元数序 [qw,qx,qy,qz]；SI + z-up。
  5. 离屏渲染需注入 <global offwidth offheight>（Menagerie 默认 640×480 不够 1080p），
     只改工作副本，不动 vendor 原件。

产出：
  scene.json / state_home.json / stats.json / verify_geom.json（逐 geom 世界位姿基准）
  camera*.json + native_*.png（目视一致性基准）
  glb/*.glb
"""
import os, sys, json, argparse

os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np
import mujoco
import trimesh


def quat_list(q):
    """MuJoCo 原生 [w,x,y,z]，协议同序，直接透传。"""
    return [float(x) for x in q]


def find_scene_xml(model_dir):
    for cand in ("scene.xml", "scene_bench.xml"):
        p = os.path.join(model_dir, cand)
        if os.path.isfile(p):
            return p
    xmls = [f for f in os.listdir(model_dir) if f.endswith(".xml")]
    if not xmls:
        raise SystemExit(f"未在 {model_dir} 找到 MJCF XML")
    # 优先带 worldbody 且 include 其他文件的顶层场景
    for f in xmls:
        txt = open(os.path.join(model_dir, f), encoding="utf-8").read()
        if "<worldbody" in txt and ("floor" in txt or "light" in txt):
            return os.path.join(model_dir, f)
    return os.path.join(model_dir, xmls[0])


def inject_offbuffer(src_xml, out_dir, w=1920, h=1080):
    """复制 XML 到工作目录并注入离屏缓冲尺寸（不改 vendor 原件）。"""
    txt = open(src_xml, encoding="utf-8").read()
    import re
    if "<global" in txt:
        def repl(m):
            tag = m.group(0)
            if "offwidth" in tag:
                return tag
            return tag[:-2].rstrip() + f' offwidth="{w}" offheight="{h}"/>'
        txt = re.sub(r"<global\b[^>]*/>", repl, txt, count=1)
    else:
        txt = txt.replace("<mujoco", "<mujoco", 1)
        # 在根标签后插入 visual/global
        m = re.search(r"<mujoco[^>]*>", txt)
        txt = txt[:m.end()] + f'\n  <visual><global offwidth="{w}" offheight="{h}"/></visual>' + txt[m.end():]
    dst = os.path.join(out_dir, "_scene_bench.xml")
    open(dst, "w", encoding="utf-8").write(txt)
    return dst


def export_meshes(model, out_dir, stats_rows):
    """用编译后顶点/法线/面导出 GLB（geom 局部帧）。"""
    glb_dir = os.path.join(out_dir, "glb")
    os.makedirs(glb_dir, exist_ok=True)
    total = 0
    for i in range(model.nmesh):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, i) or f"mesh{i}"
        va, vn = int(model.mesh_vertadr[i]), int(model.mesh_vertnum[i])
        na = int(model.mesh_normaladr[i])
        fa, fn = int(model.mesh_faceadr[i]), int(model.mesh_facenum[i])
        V = np.asarray(model.mesh_vert[va:va + vn], dtype=np.float64)
        N = np.asarray(model.mesh_normal[na:na + vn], dtype=np.float64)
        F = np.asarray(model.mesh_face[fa:fa + fn], dtype=np.int64)
        tm = trimesh.Trimesh(vertices=V, faces=F, vertex_normals=N, process=False)
        glb_path = os.path.join(glb_dir, name + ".glb")
        tm.export(glb_path)
        total += fn
        stats_rows.append({
            "mesh": name, "triangles": int(fn), "vertices": vn,
            "glb_kb": round(os.path.getsize(glb_path) / 1024, 1),
            "mesh_pos": [float(x) for x in model.mesh_pos[i]],
            "mesh_quat": quat_list(model.mesh_quat[i]),
            "scale": [float(x) for x in model.mesh_scale[i]],
        })
        print(f"  mesh {name:44s} tris={fn:7d} verts={vn:7d} glb={os.path.getsize(glb_path)/1024:8.1f}KB")
    return total


PRIM = {0: "plane", 2: "sphere", 3: "capsule", 5: "cylinder", 6: "box"}


def build_scene(model, data, visual_group, asset_id, license_id, license_url):
    bodies, a10 = [], []
    for b in range(model.nbody):
        bname = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_BODY, b) or f"body{b}"
        parent = int(model.body_parentid[b]) if b > 0 else None
        geoms, visual_count = [], 0
        for g in range(model.ngeom):
            if model.geom_bodyid[g] != b:
                continue
            if int(model.geom_group[g]) != visual_group:
                continue
            visual_count += 1
            mesh_id = int(model.geom_dataid[g])
            mesh_name = (mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_MESH, mesh_id)
                         if mesh_id >= 0 else None)
            mat_id = int(model.geom_matid[g])
            rgba = ([float(x) for x in model.mat_rgba[mat_id]] if mat_id >= 0
                    else [float(x) for x in model.geom_rgba[g]])
            gtype = int(model.geom_type[g])
            item = {
                "geom_id": g,
                "name": mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or f"geom{g}",
                "kind": "mesh" if mesh_name else PRIM.get(gtype, "unknown"),
                "mesh": mesh_name,
                "pos": [float(x) for x in model.geom_pos[g]],
                "quat": quat_list(model.geom_quat[g]),
                "size": [float(x) for x in model.geom_size[g]],
                "rgba": rgba,
            }
            geoms.append(item)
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
        "type": "scene", "version": 1, "revision": 1,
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
    """逐 visual geom 的 MuJoCo 世界位姿基准（three 侧数值比对用）。"""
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
    json.dump(params, open(os.path.join(out_dir, f"camera_{tag}.json"), "w"), indent=1)
    r.close()
    print(f"  native_{tag}.png + camera_{tag}.json 已导出 ({width}x{height})")
    return params


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--keyframe", type=int, default=0)
    ap.add_argument("--visual-group", type=int, default=2)
    ap.add_argument("--asset-id", default=None)
    ap.add_argument("--license", default="BSD-3-Clause")
    ap.add_argument("--license-url", default="")
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()

    model_dir = os.path.abspath(args.model_dir)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    asset_id = args.asset_id or os.path.basename(model_dir.rstrip("/\\"))

    src = find_scene_xml(model_dir)
    print(f"[1] MJCF: {src}")
    # 工作副本放 model_dir 同级（include 相对路径依赖），命名 _bench 前缀避免污染
    bench_dir = model_dir
    bench_xml = os.path.join(bench_dir, "_scene_bench_qian.xml")
    txt = open(src, encoding="utf-8").read()
    import re
    if "<global" in txt and "offwidth" not in txt:
        txt = re.sub(r"<global\b[^>]*/>",
                     lambda m: m.group(0)[:-2].rstrip() + ' offwidth="1920" offheight="1080"/>',
                     txt, count=1)
    elif "<global" not in txt:
        m = re.search(r"<mujoco[^>]*>", txt)
        txt = txt[:m.end()] + '\n  <visual><global offwidth="1920" offheight="1080"/></visual>' + txt[m.end():]
    open(bench_xml, "w", encoding="utf-8").write(txt)

    model = mujoco.MjModel.from_xml_path(bench_xml)
    data = mujoco.MjData(model)
    if model.nkey > 0 and args.keyframe >= 0:
        mujoco.mj_resetDataKeyframe(model, data, min(args.keyframe, model.nkey - 1))
    mujoco.mj_forward(model, data)
    print(f"    nbody={model.nbody} ngeom={model.ngeom} nmesh={model.nmesh} nkey={model.nkey}")

    print("[2] mesh → GLB（编译后顶点，geom 局部帧）")
    rows = []
    total_tris = export_meshes(model, out_dir, rows)

    print("[3] scene / state（ARCH-SNAP-001 v1.0）")
    scene, a10 = build_scene(model, data, args.visual_group, asset_id, args.license, args.license_url)
    state = build_state(model, data)
    json.dump(scene, open(os.path.join(out_dir, "scene.json"), "w"), indent=1)
    json.dump(state, open(os.path.join(out_dir, "state_home.json"), "w"))
    json.dump({"note": "MuJoCo d.geom_xpos / d.geom_xmat 世界位姿基准，供 three 侧逐 geom 数值比对",
               "geoms": geom_world_truth(model, data, scene)},
              open(os.path.join(out_dir, "verify_geom.json"), "w"), indent=1)

    vis_total = sum(r["visual_geoms"] for r in a10)
    vis_max = max(r["visual_geoms"] for r in a10)
    vis_tris = sum(int(model.mesh_facenum[int(model.geom_dataid[g["geom_id"]])])
                   for b in scene["bodies"] for g in b["geoms"]
                   if g["kind"] == "mesh" and int(model.geom_dataid[g["geom_id"]]) >= 0)
    stats = {
        "asset": asset_id, "license": args.license, "license_url": args.license_url,
        "mjcf": os.path.basename(src),
        "nbody": int(model.nbody), "ngeom_total": int(model.ngeom),
        "visual_group": args.visual_group,
        "visual_geoms_total": vis_total, "visual_geoms_max_per_body": vis_max,
        "mesh_count": len(rows), "total_triangles": total_tris,
        "visual_triangles": vis_tris,
        "a9_mesh_table": rows, "a10_body_table": a10,
        "budget_check": {"A9_limit_50000": vis_tris <= 50000,
                         "A10_limit_64_per_body": vis_max <= 64,
                         "A10_limit_64_total": vis_total <= 64},
    }
    json.dump(stats, open(os.path.join(out_dir, "stats.json"), "w"), indent=1)
    print(f"    A9 visual 面数 {vis_tris} / mesh 总面数 {total_tris} "
          f"(≤5万: {'PASS' if vis_tris <= 50000 else 'FAIL'})")
    print(f"    A10 visual 子件 总{vis_total} 单body最大{vis_max} "
          f"(≤64: {'PASS' if vis_max <= 64 else 'FAIL'})")

    if not args.no_render:
        print("[4] 原生渲染基准图")
        # 自适应取景：按 visual geom 世界包围盒定 lookat / distance
        pts = []
        for b in scene["bodies"]:
            for g in b["geoms"]:
                pts.append(np.asarray(data.geom_xpos[g["geom_id"]]))
        pts = np.array(pts)
        ctr = (pts.min(0) + pts.max(0)) / 2
        span = float(np.linalg.norm(pts.max(0) - pts.min(0)))
        dist = max(0.6, span * 1.35)
        render_native(model, data, out_dir, "home", 135, -20, dist, ctr)
        render_native(model, data, out_dir, "front", 90, 0, dist, ctr)
        json.dump({"lookat": [float(x) for x in ctr], "span": span, "distance": dist},
                  open(os.path.join(out_dir, "framing.json"), "w"), indent=1)

    # 清理工作副本 XML（避免污染 vendor 目录）
    try:
        os.remove(bench_xml)
    except OSError:
        pass
    print(f"[done] 产出目录 {out_dir}")


if __name__ == "__main__":
    main()