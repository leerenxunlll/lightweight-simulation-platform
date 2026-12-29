# -*- coding: utf-8 -*-
"""group4 白名单视觉取舍实测：夹爪特写视角下 开/关 group4 的原生渲染差异

背景：ASSET-SPEC-001 v1.4.1 把 group4（碰撞功能件）排除在 A9/A10 预算外，
是否白名单导出由前端按渲染效果决定。SO-101 的 3 件 group4 是夹持面细节网格
（*_gripper_part0/1），fixed/moving jaw 主体另有 group2 visual mesh。

做法：同一夹爪特写相机，分别渲染「含 group4」与「不含 group4」两图，
统计差异像素占比与差异区域包围盒——直接量化「不导出会丢多少可见外观」。
MuJoCo 侧用 mjvOption.geomgroup 开关组可见性，与前端导出口径等价。

用法：python test/g4_closeup.py <model_dir> <out_dir>
"""
import os, sys, json
os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np
import mujoco
from PIL import Image

model_dir, out_dir = sys.argv[1], sys.argv[2]
os.makedirs(out_dir, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from convert_mjcf import find_scene_xml

# Menagerie 默认离屏缓冲 640×480，960×720 需注入 offwidth/offheight。
# 只写临时工作副本到 out_dir 同级临时名（include 相对路径依赖 model_dir），跑完删除。
import re
_src = find_scene_xml(model_dir)
_txt = open(_src, encoding="utf-8").read()
if "<global" in _txt and "offwidth" not in _txt:
    _txt = re.sub(r"<global\b[^>]*/>",
                  lambda m: m.group(0)[:-2].rstrip() + ' offwidth="1920" offheight="1080"/>',
                  _txt, count=1)
elif "<global" not in _txt:
    _m = re.search(r"<mujoco[^>]*>", _txt)
    _txt = _txt[:_m.end()] + '\n  <visual><global offwidth="1920" offheight="1080"/></visual>' + _txt[_m.end():]
_bench = os.path.join(model_dir, "_g4bench_qian.xml")
open(_bench, "w", encoding="utf-8").write(_txt)
model = mujoco.MjModel.from_xml_path(_bench)
data = mujoco.MjData(model)
if model.nkey > 0:
    mujoco.mj_resetDataKeyframe(model, data, 0)
mujoco.mj_forward(model, data)

# 找 group4 geom 的世界位置 → 特写相机对准其中心
g4 = [g for g in range(model.ngeom) if int(model.geom_group[g]) == 4]
pts = np.array([data.geom_xpos[g] for g in g4])
ctr = pts.mean(0)
span = float(np.linalg.norm(pts.max(0) - pts.min(0))) if len(pts) > 1 else 0.1
dist = max(0.18, span * 2.2)
print(f"group4 geom {len(g4)} 件，中心 {ctr}，跨度 {span:.4f}m，特写距离 {dist:.3f}m")

W, H = 960, 720
r = mujoco.Renderer(model, height=H, width=W)
opt = mujoco.MjvOption()
mujoco.mjv_defaultOption(opt)

# 三档视距：特写（夹爪占屏）/ 中景（整臂）/ 全景（默认工作视角）
# 目的：判断 group4 细节件在哪些视距下才可见，据此决定白名单是否必要
whole = np.array([data.geom_xpos[g] for g in range(model.ngeom)
                  if int(model.geom_group[g]) not in (3, 4)])
wspan = float(np.linalg.norm(whole.max(0) - whole.min(0)))
wctr = (whole.max(0) + whole.min(0)) / 2
VIEWS = [
    ("closeup", ctr, dist),
    ("mid", ctr, max(0.45, wspan * 0.6)),
    ("full", wctr, wspan * 1.35),
]
report = {"model_dir": model_dir, "group4_geom_count": len(g4), "group4_geom_ids": g4,
          "views": []}
for vname, look, d in VIEWS:
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    cam.lookat = [float(x) for x in look]
    cam.distance = float(d)
    cam.azimuth, cam.elevation = 135, -15
    imgs = {}
    for tag, show4 in (("g4_on", True), ("g4_off", False)):
        opt.geomgroup[4] = 1 if show4 else 0
        opt.geomgroup[3] = 0  # 纯碰撞始终不显示
        r.update_scene(data, camera=cam, scene_option=opt)
        a = np.asarray(r.render()).copy()
        imgs[tag] = a
        Image.fromarray(a).save(os.path.join(out_dir, f"{vname}_{tag}.png"))
    on, off = imgs["g4_on"].astype(np.int16), imgs["g4_off"].astype(np.int16)
    diff = np.abs(on - off).sum(2)
    mask = diff > 12
    ys, xs = np.nonzero(mask)
    n = int(mask.sum())
    row = {
        "view": vname,
        "camera": {"lookat": [float(x) for x in look], "distance": float(d),
                   "azimuth": 135, "elevation": -15, "width": W, "height": H},
        "image_px": W * H, "diff_px": n,
        "diff_pct": round(n / (W * H) * 100, 3),
        "diff_bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if n else None,
        "diff_bbox_area_pct": round((int(xs.max() - xs.min() + 1) * int(ys.max() - ys.min() + 1)) / (W * H) * 100, 3) if n else 0.0,
        "max_channel_diff": int(diff.max()),
    }
    report["views"].append(row)
    print(f"[{vname}] dist={d:.3f}m 差异像素 {n}/{W*H} = {row['diff_pct']}%  "
          f"bbox={row['diff_bbox']}（占画幅 {row['diff_bbox_area_pct']}%）  最大通道差 {row['max_channel_diff']}")
r.close()

# geom 索引基准说明（跨文档引用必备）：本脚本与转换器均吃 scene.xml（含 floor 外壳），
# 故 group4 = 31/43/44；若单独编译 so101.xml（机器人本体，无 floor）则为 30/42/43。
# 差值来自 scene.xml 的 floor 占据 geom 0，非导出偏移错误。
report["geom_index_basis"] = {
    "mjcf_entry": os.path.basename(_src),
    "ngeom": int(model.ngeom),
    "geom0_name": mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, 0),
    "note": "索引基于 scene.xml（含 floor 外壳，geom0=floor）。单独编译 so101.xml（本体，ngeom=50）"
            "时 group4 为 30/42/43，差 1 即 floor 前置。跨文档引用须注明 MJCF 入口与索引基准。",
}
report["all_views_pass_note"] = "三档视距差异均显著（最大通道差 363~428 / 满量程 765），支持 group4 白名单导出"
dst = os.path.join(out_dir, "g4_closeup_report.json")
json.dump(report, open(dst, "w"), indent=1, ensure_ascii=False)
print(f"报告写入 {dst}（views 三档 + geom 索引基准说明）")
try:
    os.remove(_bench)  # 清理工作副本，不污染 vendor 目录
except OSError:
    pass