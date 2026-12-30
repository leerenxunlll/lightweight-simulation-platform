# -*- coding: utf-8 -*-
"""快照序列化 / .simrec JSONL 录制（ARCH-SNAP-001 v1.0-frozen §2.3）。

引擎无关：只消费 dict 消息（scene/state），不 import 任何引擎。
文件形状：首行 scene（含 meta），后续每行 state；扩展名 .simrec；
写盘统一 newline="\n"（CRLF 教训 11，M1 管线强制）。

scene 消息由 L2 从平台场景模型 + 后端 body 表拼装（见 core/snapshot.py），
本模块只负责：meta 注入、JSONL 落盘、回放解析（与实时同一形状）。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def make_meta(*, platform_version: str, engine: str, engine_version: str,
              seed: int, task_id: str | None = None) -> dict:
    """录制 meta（协议 §2.3；钱端方消费面关注字段齐全）。"""
    return {
        "platform_version": platform_version,
        "engine": engine,
        "engine_version": engine_version,
        "seed": seed,
        "task_id": task_id,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


class SimrecWriter:
    """.simrec JSONL 写入器：首行 scene+meta，后续 state 逐行。

    seq 单调由后端保证；本层做最后防线校验（倒退/重复显式报错，
    与钱端方消费端校验口径一致——写入侧就不产坏文件）。
    """

    def __init__(self, path: str | Path, scene_msg: dict, meta: dict):
        p = Path(path)
        if p.suffix != ".simrec":
            raise ValueError(f"录制文件扩展名必须 .simrec，收到 {p.name!r}")
        p.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(p, "w", encoding="utf-8", newline="\n")
        self.path = p
        self._last_seq = -1
        self._last_time = -1.0
        first = dict(scene_msg)
        first["meta"] = meta
        self._f.write(json.dumps(first, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.n_states = 0

    def write_state(self, state_msg: dict) -> None:
        seq = state_msg["seq"]
        t = state_msg["sim_time"]
        if seq <= self._last_seq:
            raise ValueError(f"seq 非严格递增：{seq} <= {self._last_seq}（协议 §1.3）")
        if t < self._last_time:
            raise ValueError(f"sim_time 倒退：{t} < {self._last_time}（协议 §1.3）")
        self._last_seq, self._last_time = seq, t
        self._f.write(json.dumps(state_msg, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.n_states += 1

    def close(self) -> Path:
        self._f.close()
        return self.path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def parse_simrec(path: str | Path) -> Iterator[dict]:
    """回放解析：逐行 yield 消息（首行 scene+meta，后续 state）。
    与实时同一消息形状（协议 §1.1：录制回放同一解析代码路径）。"""
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)