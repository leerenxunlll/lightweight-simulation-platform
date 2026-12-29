# -*- coding: utf-8 -*-
"""showcase 公共运行框架：
- 默认离屏渲染输出 MP4（imageio + imageio-ffmpeg），失败自动降级 GIF；
- `--viewer` 交互窗口模式（mujoco.viewer.launch_passive，可拖动视角）；
- `--seconds X` 仿真时长倍率（默认 1，>1 慢动作）。

依赖：mujoco>=3, numpy, imageio, imageio-ffmpeg（视频）, pillow（字幕）。
运行示例：
    python spike/showcase/arm_demo.py            # 输出 MP4
    python spike/showcase/arm_demo.py --viewer   # 交互窗口
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import mujoco
import numpy as np

OUT_DIR = Path(__file__).parent / "out"
_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def parse_args(desc: str) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--viewer", action="store_true", help="交互窗口模式（可拖动视角）")
    p.add_argument("--seconds", type=float, default=1.0, help="仿真时长倍率（>1 为慢动作）")
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--height", type=int, default=540)
    return p.parse_args()


class _LazyFn:
    """延迟到首次调用时才实例化真正的阶段回调。"""

    def __init__(self, make_fn):
        self._make_fn = make_fn
        self._fn = None

    def __call__(self, t, data):
        if self._fn is None:
            self._fn = self._make_fn()
        return self._fn(t, data)


class PhaseRunner:
    """按阶段脚本推进仿真；每帧回调渲染/同步 viewer。"""

    def __init__(self, model, data, frame_cb, duration_scale: float = 1.0):
        self.model, self.data = model, data
        self.frame_cb = frame_cb
        self.dt = model.opt.timestep
        self.scale = duration_scale
        self.phases: list[tuple[str, float, object]] = []
        self.log: list[dict] = []

    def add(self, name: str, seconds: float, on_step=None):
        """on_step(t_rel, data)：每步回调设置 ctrl；None 表示保持当前 ctrl。"""
        self.phases.append((name, seconds * self.scale, on_step))
        return self

    def add_lazy(self, name: str, seconds: float, make_fn):
        """make_fn() 在阶段开始时才调用生成回调——避免脚本构建期
        提前捕获状态（如插值起点）导致的执行期目标跳变。"""
        self.phases.append((name, seconds * self.scale, _LazyFn(make_fn)))
        return self

    def run(self) -> list[dict]:
        t0_wall = time.perf_counter()
        sim_t = 0.0
        for name, dur, fn in self.phases:
            n = max(1, int(round(dur / self.dt)))
            print(f"[phase] {name}  ({dur:.1f}s)")
            t_start = sim_t
            for i in range(n):
                if fn is not None:
                    fn(i * self.dt, self.data)
                mujoco.mj_step(self.model, self.data)
                sim_t += self.dt
                self.frame_cb(sim_t, name)
            self.log.append({"phase": name, "t_start": t_start, "t_end": sim_t})
        wall = time.perf_counter() - t0_wall
        print(f"[done] 仿真 {sim_t:.1f}s，墙钟 {wall:.2f}s，实时倍率 {sim_t / wall:.0f}x")
        return self.log


class OffscreenRecorder:
    """离屏渲染 + MP4 写盘（每 render_every 个物理步渲染一帧，30fps 播放）。"""

    def __init__(self, model, data, name: str, width=960, height=540, fps=30):
        self.model, self.data = model, data
        self.fps = fps
        self.render_every = max(1, int(round(1.0 / (fps * model.opt.timestep))))
        self.step_count = 0
        self.renderer = mujoco.Renderer(model, height=height, width=width)
        self.cam = mujoco.MjvCamera()
        mujoco.mjv_defaultFreeCamera(model, self.cam)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        self.mp4_path = OUT_DIR / f"{name}.mp4"
        self.gif_path = OUT_DIR / f"{name}.gif"
        self.frames: list[np.ndarray] = []  # GIF 降级备份（隔帧存）
        self._writer = None
        self._gif_fallback = False
        import imageio
        try:
            self._writer = imageio.get_writer(
                self.mp4_path, fps=fps, codec="libx264", quality=8,
                macro_block_size=8, pixelformat="yuv420p")
        except Exception as e:  # 编码受阻 → GIF 降级（如实记录）
            print(f"[warn] MP4 编码器不可用（{e}），降级 GIF", file=sys.stderr)
            self._gif_fallback = True
        self._font = self._load_font()
        self.frames_written = 0

    @staticmethod
    def _load_font():
        try:
            from PIL import ImageFont
            for f in _FONT_CANDIDATES:
                if Path(f).exists():
                    return ImageFont.truetype(f, 22)
        except Exception:
            pass
        return None

    def _overlay(self, img: np.ndarray, sim_t: float, phase: str) -> np.ndarray:
        if self._font is None:
            return img
        from PIL import Image, ImageDraw
        im = Image.fromarray(img)
        d = ImageDraw.Draw(im)
        text = f"t = {sim_t:5.1f}s   {phase}"
        d.rectangle([0, 0, im.width, 34], fill=(20, 20, 20))
        d.text((10, 5), text, font=self._font, fill=(255, 255, 255))
        return np.asarray(im)

    def __call__(self, sim_t: float, phase: str):
        self.step_count += 1
        if self.step_count % self.render_every != 0:
            return
        self.renderer.update_scene(self.data, self.cam)
        img = self.renderer.render()
        img = self._overlay(img, sim_t, phase)
        if self._writer is not None:
            self._writer.append_data(img)
        if self._gif_fallback or self.frames_written % 3 == 0:
            self.frames.append(img[::2, ::2].copy())  # GIF 用半分辨率
        self.frames_written += 1

    def close(self) -> Path:
        if self._writer is not None:
            self._writer.close()
            if self.mp4_path.exists() and self.mp4_path.stat().st_size > 0:
                print(f"[video] {self.mp4_path}  ({self.mp4_path.stat().st_size/1e6:.1f} MB, {self.frames_written} 帧)")
                self.renderer.close()
                return self.mp4_path
        import imageio
        imageio.mimsave(self.gif_path, self.frames, fps=self.fps // 3, loop=0)
        print(f"[video] GIF 降级输出 {self.gif_path}")
        self.renderer.close()
        return self.gif_path


class ViewerSync:
    """launch_passive 实时同步（按墙钟节流到仿真时间）。"""

    def __init__(self, model, data):
        self.model, self.data = model, data
        self._wall0 = time.perf_counter()
        import mujoco.viewer
        self.viewer = mujoco.viewer.launch_passive(model, data)

    def __call__(self, sim_t: float, phase: str):
        # 实时节流：仿真时间超前墙钟则等待
        lag = sim_t - (time.perf_counter() - self._wall0)
        if lag > 0:
            time.sleep(lag)
        if self.viewer.is_running():
            self.viewer.sync()

    def close(self):
        self.viewer.close()


def make_runner(xml: str, name: str, args, camera=None):
    """返回 (model, data, frame_cb, closer, runner)。"""
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    if args.viewer:
        sync = ViewerSync(model, data)
        return model, data, sync, sync.close, PhaseRunner(model, data, sync, args.seconds)
    rec = OffscreenRecorder(model, data, name, args.width, args.height)
    if camera is not None:
        for k, v in camera.items():
            setattr(rec.cam, k, v)
    return model, data, rec, rec.close, PhaseRunner(model, data, rec, args.seconds)


def smooth(t: float, dur: float) -> float:
    """余弦缓动 0→1。"""
    x = min(max(t / max(dur, 1e-9), 0.0), 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * x)


def lerp(a, b, s):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return a + (b - a) * s
