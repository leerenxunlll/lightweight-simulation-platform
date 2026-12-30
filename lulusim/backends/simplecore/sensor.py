# -*- coding: utf-8 -*-
"""灰度循迹传感器排：对赛道地面图案函数采样（引擎无关，不依赖渲染）。

噪声模型：可选高斯噪声（固定 rng 种子保证同机同种子可复现）。
读无副作用（沿用 v1 API 契约设计）。
"""
from __future__ import annotations

import numpy as np

from .track import Track


class GraySensorArray:
    def __init__(self, track: Track, n: int = 5, noise_std: float = 0.0,
                 seed: int = 42):
        self.track = track
        self.n = n
        self.noise_std = noise_std
        self._seed = int(seed)
        self._rng = np.random.default_rng(self._seed)

    def reset(self) -> None:
        """复位噪声 rng 到初始种子（A1 reset 用；同种子可复现）。"""
        self._rng = np.random.default_rng(self._seed)

    def read(self, positions: np.ndarray) -> np.ndarray:
        """positions (n,2) 世界坐标 → 灰度值 (n,)，0=黑线 1=白底。"""
        vals = np.array([self.track.gray_at(float(px), float(py))
                         for px, py in positions])
        if self.noise_std > 0.0:
            vals = np.clip(vals + self._rng.normal(0.0, self.noise_std, self.n), 0.0, 1.0)
        return vals