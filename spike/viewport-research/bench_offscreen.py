# -*- coding: utf-8 -*-
"""GUI 视口预研微基准：MuJoCo 离屏渲染帧流管线各环节耗时（真实运行）
场景复用架构师 showcase/mobile_arm_demo.py 的 XML（车+臂+夹爪+场地，代表性复杂度）。
测：物理步进 / update_scene+render / read_pixels / JPEG 编码，多分辨率。
"""
import os, sys, time, io, re, statistics
os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np
import mujoco
from PIL import Image

# 从架构师 demo 提取 XML（只读复用，不改动其文件）
src = open(r"C:/Users/XUN/WorkBuddy/lulu-wt-gao/spike/showcase/mobile_arm_demo.py", encoding="utf-8").read()
m = re.search(r'XML = """(.*?)"""', src, re.S)
XML = m.group(1)
model = mujoco.MjModel.from_xml_string(XML)
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
print("场景: nbody=%d ngeom=%d nmesh=%d nu=%d" % (model.nbody, model.ngeom, model.nmesh, model.nu))

def bench(res_w, res_h, seconds=4.0, jpeg_quality=80):
    r = mujoco.Renderer(model, height=res_h, width=res_w)
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultFreeCamera(model, cam)
    t_phys = t_scene = t_render = t_read = t_jpeg = 0.0
    frames = 0
    jpeg_bytes = 0
    t_end = time.perf_counter() + seconds
    while time.perf_counter() < t_end:
        t0 = time.perf_counter()
        for _ in range(8):  # 每渲染帧推进 8 个物理步（timestep 2ms → 62.5fps 渲染对应实时）
            mujoco.mj_step(model, data)
        t1 = time.perf_counter()
        r.update_scene(data, camera=cam)
        t2 = time.perf_counter()
        # update_scene 与 render 在 Renderer.render() 内一起发生，这里拆开测
        rgb = r.render()
        t3 = time.perf_counter()
        arr = np.asarray(rgb)  # read_pixels 已含在 render() 内
        img = Image.fromarray(arr)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=jpeg_quality)
        t4 = time.perf_counter()
        t_phys += t1-t0; t_scene += t2-t1; t_render += t3-t2; t_jpeg += t4-t3
        jpeg_bytes += buf.tell()
        frames += 1
    r.close()
    n = frames
    print(f"\n== {res_w}x{res_h} JPEG q{jpeg_quality} | {frames} 帧 / {seconds}s ==")
    print(f"  物理8步:   {t_phys/n*1000:7.2f} ms/帧")
    print(f"  update_scene: {t_scene/n*1000:7.2f} ms/帧")
    print(f"  render+read:  {t_render/n*1000:7.2f} ms/帧")
    print(f"  JPEG编码:  {t_jpeg/n*1000:7.2f} ms/帧")
    total = (t_phys+t_scene+t_render+t_jpeg)/n
    print(f"  合计:      {total*1000:7.2f} ms/帧 → 管线上限 {1/total:6.1f} FPS")
    print(f"  JPEG均大小: {jpeg_bytes/n/1024:6.1f} KB → 30fps 带宽 {jpeg_bytes/n*30/1024/1024:5.2f} MB/s")

if __name__ == "__main__":
    print("mujoco", mujoco.__version__, "| GL:", os.environ.get("MUJOCO_GL"))
    for (w, h) in [(640, 480), (1280, 720), (1920, 1080)]:
        bench(w, h)