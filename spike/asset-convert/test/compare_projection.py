# -*- coding: utf-8 -*-
"""目视一致性的**投影级**量化判据（不依赖颜色/光照启发式）

思路：两侧渲染的几何一致性，等价于「同一批世界空间顶点，经各自相机投影后落在同一像素」。
  - MuJoCo 侧：用 model.mesh_vert（编译后顶点）经 d.geom_xmat/d.geom_xpos 变换到世界，
    再用 camera.json 的 GL 相机（pos/forward/up/fovy）做针孔投影。
  - three 侧：由 web 页 ?proj=1 导出同一批顶点经 three 相机 project() 的 NDC。
两者本应逐点一致。本脚本比对 MuJoCo 投影 与 three 投影 的像素偏差。

这比 IoU/颜色掩码硬得多：颜色掩码会被背景色相干扰（UR5e 蓝灰背景 ≈ urblue），
而投影比对只考察几何与相机，正是「目视一致」的数学定义。

用法：python test/compare_projection.py <out_dir> <results_dir> <label>
前置：node test/verify.js 已在 ?proj=1 下导出 three_proj_<view>.json
"""
import sys, os, json
os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np
import mujoco


def project(points_w, cam, width, height):
    """MuJoCo GL 相机针孔投影：返回像素坐标 (N,2) 与深度 (N,)。"""
    pos = np.asarray(cam["pos"], float)
    fwd = np.asarray(cam["forward"], float); fwd /= np.linalg.norm(fwd)
    up = np.asarray(cam["up"], float)
    right = np.cross(fwd, up); right /= np.linalg.norm(right)
    up2 = np.cross(right, fwd)
    rel = points_w - pos
    z = rel @ fwd            # 沿视向深度
    x = rel @ right
    y = rel @ up2
    fovy = np.deg2rad(cam["fovy_deg"])
    # MuJoCo fovy 为全竖直视场角（已由 lookat 扫描实验证实 = three fov）
    f = 1.0 / np.tan(fovy / 2.0)
    aspect = width / height
    ndc_x = (x / np.maximum(z, 1e-9)) * f / aspect
    ndc_y = (y / np.maximum(z, 1e-9)) * f
    px = (ndc_x * 0.5 + 0.5) * width
    py = (0.5 - ndc_y * 0.5) * height
    return np.stack([px, py], 1), z, np.stack([ndc_x, ndc_y], 1)


def main():
    out_dir, res_dir, label = sys.argv[1], sys.argv[2], sys.argv[3]
    scene = json.load(open(os.path.join(out_dir, "scene.json")))
    src_xml = None
    # 重新编译模型以取 mesh_vert / geom 位姿（与转换器同源）
    import glob
    stats = json.load(open(os.path.join(out_dir, "stats.json")))
    cand = os.environ.get("MJCF_DIR")
    if not cand:
        print("需设置环境变量 MJCF_DIR 指向模型目录")
        return
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from convert_mjcf import find_scene_xml
    model = mujoco.MjModel.from_xml_path(find_scene_xml(cand))
    data = mujoco.MjData(model)
    if model.nkey > 0:
        mujoco.mj_resetDataKeyframe(model, data, 0)
    mujoco.mj_forward(model, data)

    report = {"label": label, "views": []}
    for view in ("home", "front"):
        tp = os.path.join(res_dir, f"three_proj_{view}.json")
        cp = os.path.join(out_dir, f"camera_{view}.json")
        if not (os.path.isfile(tp) and os.path.isfile(cp)):
            print(f"跳过 {view}：缺 three_proj 或 camera")
            continue
        three = json.load(open(tp))
        cam = json.load(open(cp))
        W, H = cam["width"], cam["height"]
        # 按 geom_id 对齐采样点
        tmap = {r["geom_id"]: np.asarray(r["ndc"], float) for r in three["geoms"]}
        errs, ns = [], 0
        per_geom = []
        for b in scene["bodies"]:
            for g in b["geoms"]:
                if g["kind"] != "mesh":
                    continue
                gid = g["geom_id"]
                if gid not in tmap:
                    continue
                mid = int(model.geom_dataid[gid])
                va, vn = int(model.mesh_vertadr[mid]), int(model.mesh_vertnum[mid])
                V = np.asarray(model.mesh_vert[va:va + vn], float)
                R = np.asarray(data.geom_xmat[gid], float).reshape(3, 3)
                p = np.asarray(data.geom_xpos[gid], float)
                Vw = V @ R.T + p
                # 与 three 侧同一采样策略：均匀取至多 64 点
                k = min(64, vn)
                # 与 JS 侧完全同式：round(i*(n-1)/max(k-1,1))，避免 linspace 舍入差异
                idx = np.array([int(np.round(i * (vn - 1) / max(k - 1, 1))) for i in range(k)])
                _, _, ndc = project(Vw[idx], cam, W, H)
                tn = tmap[gid]
                if tn.shape != ndc.shape:
                    per_geom.append({"geom_id": gid, "shape_mismatch": [tn.shape, ndc.shape]})
                    continue
                d = np.abs(tn - ndc)
                e_px = float(np.max(d * np.array([W / 2, H / 2])))
                errs.append(e_px); ns += len(idx)
                per_geom.append({"geom_id": gid, "name": g["name"], "max_px_err": round(e_px, 4)})
        if not errs:
            print(f"[{view}] 无可比对点")
            continue
        mx = max(errs)
        row = {"view": view, "points": ns, "geoms": len(errs),
               "max_px_err": round(mx, 4),
               "mean_px_err": round(float(np.mean(errs)), 4),
               "PASS_1px": mx <= 1.0,
               "worst": sorted(per_geom, key=lambda r: -r.get("max_px_err", 0))[:5]}
        report["views"].append(row)
        print(f"[{view}] 采样 {ns} 点 / {len(errs)} geom  最大像素偏差 {mx:.4f}px  "
              f"均值 {row['mean_px_err']:.4f}px  → {'PASS' if row['PASS_1px'] else 'FAIL'}")
    report["all_pass"] = bool(report["views"]) and all(v["PASS_1px"] for v in report["views"])
    dst = os.path.join(res_dir, "projection_compare.json")
    json.dump(report, open(dst, "w"), indent=1)
    print(f"\n写入 {dst}  总体 {'PASS' if report['all_pass'] else 'FAIL'}")


if __name__ == "__main__":
    main()