# -*- coding: utf-8 -*-
"""帧流端到端延迟微基准：MuJoCo 离屏渲染 → JPEG → localhost WebSocket → 浏览器解码显示
测量：Python 侧打时间戳（帧内嵌入）→ 浏览器收到并 drawImage 完成的单向延迟。
注意：localhost WS 是乐观下界；WebView2 同机进程间路径与此同量级。
"""
import os, sys, time, io, re, json, asyncio, struct, threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
os.environ.setdefault("MUJOCO_GL", "wgl")
import numpy as np
import mujoco
from PIL import Image
import websockets.sync.server as wss

src = open(r"C:/Users/XUN/WorkBuddy/lulu-wt-gao/spike/showcase/mobile_arm_demo.py", encoding="utf-8").read()
XML = re.search(r'XML = """(.*?)"""', src, re.S).group(1)
model = mujoco.MjModel.from_xml_string(XML)
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)

W, H, FPS = 1280, 720, 30
renderer = mujoco.Renderer(model, height=H, width=W)
cam = mujoco.MjvCamera(); mujoco.mjv_defaultFreeCamera(model, cam)

clients = []
lock = threading.Lock()

def handler(ws):
    with lock: clients.append(ws)
    try:
        for _ in ws: pass  # 不收消息，只推流
    except Exception: pass
    finally:
        with lock: clients.remove(ws)

def producer():
    interval = 1.0 / FPS
    n = 0
    while True:
        t_start = time.perf_counter()
        for _ in range(17): mujoco.mj_step(model, data)  # ~34ms 物理/帧
        cam.azimuth += 0.3
        renderer.update_scene(data, camera=cam)
        rgb = renderer.render()
        img = Image.fromarray(np.asarray(rgb))
        buf = io.BytesIO(); img.save(buf, format="JPEG", quality=80)
        jpg = buf.getvalue()
        # 帧协议：8字节 double 墙钟时间戳(time.time, 与JS Date.now同源) + 8字节 uint64 序号 + JPEG
        header = struct.pack("<dQ", time.time(), n)
        msg = header + jpg
        with lock: targets = list(clients)
        for ws in targets:
            try: ws.send(msg)
            except Exception: pass
        n += 1
        elapsed = time.perf_counter() - t_start
        time.sleep(max(0, interval - elapsed))

server = wss.serve(handler, "127.0.0.1", 8767)
threading.Thread(target=server.serve_forever, daemon=True).start()
threading.Thread(target=producer, daemon=True).start()
os.chdir(os.path.dirname(os.path.abspath(__file__)))
httpd = HTTPServer(("127.0.0.1", 8768), SimpleHTTPRequestHandler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
print("stream: ws://127.0.0.1:8767 | page: http://127.0.0.1:8768/stream-client.html | 1280x720@30fps JPEG q80")
time.sleep(600)