# -*- coding: utf-8 -*-
"""lulusim.live — A1 实时推帧服务 + A2 控制上行（WebSocket，仅 127.0.0.1）。

一句命令起服务（so101 抓取演示场景）：
    python -m lulusim.live --preset so101 --port 8675
    # WS   ws://127.0.0.1:8675/ws
    # HTTP http://127.0.0.1:8675/health

层纪律：本模块属 L5，**零引擎 import**——只消费 Sim 的公共面
（scene_message / snapshot_with_diagnostics / step / command / robot /
physics_dt / reset / revision）。websockets 为可选依赖（pip install
'lulusim[realtime]'），缺失时起服务显式报 ImportError（不静默降级）。

协议（docs/l5-api-draft.md §2.12）：
  下行（服务→前端）**直接复用快照协议消息原样 dict**——
    1) 连上先发 `scene`（= sim.scene_message()；含 assets 正式出口）；
    2) 随后按节拍发 `state`（= sim.snapshot_with_diagnostics()，带
       engine_tick_ms 供前端延迟提示；录制口径的 seq/sim_time 语义不变）；
    3)  `revision` 变化（B14 运行时编辑后）→ 见 `_refresh_scene_if_needed`，
       重发 scene 再续发 state（前端按 revision 判断重建场景图）。
  上行（前端→服务）：`{"type":"cmd","cmd":"<名>","id":<可选>}` → 一条 ack
    `{"type":"ack","cmd":..,"id":..,"ok":true,...}`
    `{"type":"ack","cmd":..,"id":..,"ok":false,"error":{"code","message","available"?}}`
  命令集（本次交付）：
    pause / resume / step{n} / reset / set_rate{rate} /
    set_ctrl{robot,target{}} / set_wheels{car,wl,wr} / status
  未实现的（schema 留位）：set_option（随 b6 B14）、run_script（M2）。

节奏口径（诚实声明）：
  - `hz` = 每秒发多少帧 state（墙钟）；`rate` = 仿真秒/墙钟秒 的倍速。
  - 墙钟增量 × rate 累积成「仿真时间债」，按 `sim.physics_dt` 取整数物理步
    （不切半步）；单帧步数有上限（名义值 4 倍），卡顿后不追帧雪暴（丢债）。
  - **暂停时不发 state**（连接保持）；`step` 在跑/停都执行并推 1 帧。
  - **无客户端连接时不推进仿真**（首个客户端连上看到的是近 t=0 的状态，
    而不是「打开页面时已经跑完了」）；连上即使暂停也先收到 scene + 当前帧。
  - 多客户端：同一帧（同一 seq）广播给所有连接，不各自步进。
  - `reset` 后 `seq` 继续严格递增（协议 §2.4 会话级单调时钟），`sim_time`
    回到 0 重新递增（新回合）——前端曲线按 seq 对齐/在 reset 时清曲线。

安全红线（ARCH-RT-001 v0.1.1-alpha §1/§6，P0）：
  - **只绑回环**：`host` 仅 `127.0.0.1` / `::1` / `localhost`，其它值构造即
    `ValueError`（CLI 打 `拒绝启动` 后返回码 2，不 bind）。
  - **Origin 白名单**：WS 握手时 `Origin` 头存在必须命中白名单（默认本机回环源
    `http://127.0.0.1:<任意端口>` / `http://localhost:<任意端口>`；`--allow-origin`
    追加精确来源），不命中 → HTTP 403 拒握手；不带 Origin 头（CLI/脚本）放行；
    `/health` 不受限。
"""
from __future__ import annotations

import errno
import json
import threading
import time
from typing import Iterable
from urllib.parse import urlsplit

__all__ = ["LiveServer", "preset_scene", "PRESETS", "COMMANDS",
           "PortInUseError", "LOOPBACK_HOSTS"]

# ---- 安全红线（ARCH-RT-001 v0.1.1-alpha §1 / §6；P0） ----
# 只绑回环：host 只允许这三个值（不给 0.0.0.0 / 局域网地址留后门）。
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")
# 浏览器 Origin 默认白名单：**本机回环源的任意端口**（http/https）。
# 前端静态页常起在另一个端口（如 http://127.0.0.1:5173 / http://localhost:8080），
# 所以按「主机是回环」放行而不是只放行本 WS 端口（协议 §1 的口径「只放行本机」）。
# 非回环源（http://evil.example.com 等）一律拒；`Origin: null` 也拒。
# 需要放行其它来源 → 构造参数 allow_origins / CLI `--allow-origin` 显式追加（精确匹配）。
_LOOPBACK_ORIGIN_HOSTS = ("127.0.0.1", "localhost", "::1")

# ---- 命令面（顺序即 ack error.available 的展示序） ----
COMMANDS = (
    "pause", "resume", "step", "reset", "set_rate",
    "set_ctrl", "set_wheels", "status",
)
_RATE_MIN, _RATE_MAX = 0.05, 64.0
_STEP_MAX = 10000
_HZ_MIN, _HZ_MAX = 1.0, 240.0

_ERR_CODES = {
    "E_CMD_UNKNOWN": "未知命令（available 列可用命令名）",
    "E_ARGS": "参数非法（缺字段 / 类型不对 / 越界）",
    "E_NAME": "查无此名（available 列可用名）",
    "E_CAPABILITY": "当前引擎无此能力（CapabilityError）",
    "E_CMD_FAILED": "命令执行期异常",
    "E_JSON": "消息不是合法 JSON 对象",
}


class _BadArgs(Exception):
    """内部：参数非法（映射 ack E_ARGS）。"""


class PortInUseError(OSError):
    """启动时端口已被占用（POSIX EADDRINUSE 98 / Windows WSAEADDRINUSE 10048）。"""

    def __init__(self, port: int, cause: OSError | None = None):
        self.port = int(port)
        self.cause = cause
        super().__init__(
            getattr(cause, "errno", None) or errno.EADDRINUSE,
            f"端口 {self.port} 已被占用，请换 --port 其它端口，或先关闭占用该端口的进程")


# 端口被占用的跨平台 errno 集合（POSIX 98 / Windows 10048）
_EADDRINUSE_SET = {errno.EADDRINUSE, 10048}


def _is_port_in_use(e: OSError) -> bool:
    code = getattr(e, "errno", None)
    if code is None:
        code = getattr(e, "winerror", None)
    return code in _EADDRINUSE_SET


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and v == v and v not in (float("inf"), float("-inf"))


def _payload_str(msg: dict) -> str:
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":"))


def _is_loopback_host(host) -> bool:
    """host 是否只可能是本机回环（P0：不接受 0.0.0.0 / 局域网 / 空串）。"""
    if not isinstance(host, str):
        return False
    h = host.strip()
    if h.startswith("[") and h.endswith("]"):      # "[::1]" 写法
        h = h[1:-1]
    return h.lower() in LOOPBACK_HOSTS


def _origin_allowed(origin, extra: Iterable[str] = ()) -> bool:
    """浏览器 `Origin` 白名单判定（P0）。

    - 无/空 Origin（CLI/脚本客户端不带该头）→ 放行（由调用方处理 None）；
    - 结构化 Origin：`scheme://host[:port]`，host 是回环（127.0.0.1 / localhost /
      ::1）且 scheme 是 http/https → 放行（端口不限，前端静态页常另起端口）；
    - `extra` 里的字符串（`--allow-origin` 追加）做**精确匹配**放行；
    - 其余（外站 Origin、`null`、畸形串）→ 拒。
    """
    if not isinstance(origin, str):
        return True                                 # 无 Origin 头：放行
    o = origin.strip()
    if o == "":
        return True
    ex = {str(x) for x in extra}
    if o in ex:
        return True
    try:
        u = urlsplit(o)
    except Exception:
        return False
    if u.scheme not in ("http", "https"):
        return False
    host = (u.hostname or "").lower()
    if host not in _LOOPBACK_ORIGIN_HOSTS:
        return False
    # 带 userinfo / 路径 / 查询的 Origin 不是浏览器会发的形态 → 拒
    if u.username is not None or u.password is not None \
            or u.path not in ("", "/") or u.query or u.fragment:
        return False
    return True


class LiveServer:
    """实时推帧服务（线程模型：1 个 ticker 线程 + 每连接 1 个 handler 线程）。

    所有 Sim 访问都在 `self._lock` 内串行（websockets 同步连接不是线程安全的
    并发写；`self._send_lock` 专管发送，锁序恒为 `_lock` → `_send_lock`）。

    安全红线（ARCH-RT-001 v0.1.1-alpha §1/§6，P0）：
      1) **只绑回环**：host 只接受 `127.0.0.1` / `::1` / `localhost`，其它值
         （含 `0.0.0.0`）**构造即抛 ValueError**——本机 WS 无鉴权，绑到局域网
         等于把 `set_ctrl` 的控制权交出去。
      2) **Origin 白名单**：浏览器握手带 `Origin` 头时必须命中白名单（默认本机
         回环源 `http://127.0.0.1:<任意端口>` / `http://localhost:<任意端口>`，
         `allow_origins=` 可追加精确来源），不命中 → **HTTP 403 拒握手**
         （客户端看到 InvalidStatus 403；契约口径 403 / close 1008 二选一，
         本实现走握手期 403，连不上更彻底）。**不带 Origin 头（CLI/脚本客户端）
         放行**，`/health` 也不受 Origin 限制。
    """

    def __init__(self, sim, *, host: str = "127.0.0.1", port: int = 8675,
                 hz: float = 60.0, rate: float = 1.0, paused: bool = False,
                 allow_origins: Iterable[str] = ()):
        if not _is_loopback_host(host):
            raise ValueError(
                f"host 只允许回环 {list(LOOPBACK_HOSTS)}（安全红线：本机 WS 无鉴权，"
                f"不得绑到局域网/公网），收到 {host!r}")
        if not _is_num(hz) or not (_HZ_MIN <= float(hz) <= _HZ_MAX):
            raise ValueError(f"hz 须在 [{_HZ_MIN}, {_HZ_MAX}]，收到 {hz!r}")
        if not _is_num(rate) or not (_RATE_MIN <= float(rate) <= _RATE_MAX):
            raise ValueError(f"rate 须在 [{_RATE_MIN}, {_RATE_MAX}]，收到 {rate!r}")
        self.sim = sim
        self.host = host
        self.allow_origins = tuple(str(o) for o in (allow_origins or ()))
        self.port = int(port)
        self.hz = float(hz)
        self.rate = float(rate)
        self.paused = bool(paused)
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._clients: set = set()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._server = None
        self._debt = 0.0
        self._last_tick = time.monotonic()
        # 当前 scene / state 帧（同一份 dict 复用：state 由 snapshot 一次性读，
        # 不重复 drain events；广播/重连重放都用同一串文本）
        self._scene_rev: int | None = None
        self._scene_msg: dict | None = None
        self._scene_text: str | None = None
        self._frame: dict | None = None
        self._frame_text: str | None = None
        with self._lock:
            self._refresh_scene_if_needed()
            self._make_frame()

    # ------------------------------------------------------------------ 生命周期
    def start(self) -> "LiveServer":
        """非阻塞：绑定端口 + 起 ticker / serve 线程，返回自身。"""
        # 再校验一次 host：构造后被改属性（srv.host = "0.0.0.0"）也不许绑出去
        if not _is_loopback_host(self.host):
            raise ValueError(
                f"host 只允许回环 {list(LOOPBACK_HOSTS)}（安全红线），"
                f"收到 {self.host!r}")
        try:
            from websockets.sync.server import serve as _ws_serve
        except ImportError as e:                      # pragma: no cover
            raise ImportError(
                "lulusim.live 需要 websockets（pip install 'lulusim[realtime]'；"
                "或 pip install websockets>=13）") from e
        self._ws_serve = _ws_serve
        try:
            self._server = _ws_serve(
                self._handler, self.host, self.port,
                process_request=self._process_request,
                ping_interval=20.0, ping_timeout=20.0)
        except OSError as e:                          # 端口被占用 → 可读异常
            if _is_port_in_use(e):
                raise PortInUseError(self.port, e) from e
            raise
        self.port = int(self._server.socket.getsockname()[1])
        t_srv = threading.Thread(target=self._server.serve_forever,
                                 name="lulusim-live-ws", daemon=True)
        t_tick = threading.Thread(target=self._ticker,
                                  name="lulusim-live-tick", daemon=True)
        t_srv.start()
        t_tick.start()
        self._threads = [t_srv, t_tick]
        return self

    def stop(self) -> None:
        """关服务（先停 ticker，再关 WS，再 join 线程；幂等）。"""
        self._stop.set()
        srv, self._server = self._server, None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:                         # pragma: no cover
                pass
        for t in self._threads:
            if t.is_alive() and t is not threading.current_thread():
                t.join(timeout=3.0)
        self._threads = []

    @property
    def url(self) -> str:
        h = f"[{self.host}]" if ":" in self.host else self.host
        return f"ws://{h}:{self.port}/ws"

    @property
    def health_url(self) -> str:
        h = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{h}:{self.port}/health"

    def serve_forever(self) -> None:                  # pragma: no cover (CLI)
        """阻塞运行（Ctrl+C 退出）。"""
        self.start()
        try:
            while not self._stop.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    # ------------------------------------------------------------------ 帧/推送
    def _refresh_scene_if_needed(self) -> None:
        """revision 变化 → 重建 scene 消息（调用方持 `_lock`）。"""
        rev = int(self.sim.revision)
        if self._scene_rev == rev and self._scene_text is not None:
            return
        msg = self.sim.scene_message()
        self._scene_msg = msg
        self._scene_text = _payload_str(msg)
        self._scene_rev = rev

    def _make_frame(self) -> dict:
        """读一帧 state（带 engine_tick_ms）+ 缓存文本（调用方持 `_lock`）。

        第一帧（尚未步进）`engine_tick_ms` 为 None → **省略该可选字段**
        （协议 §2.2 engine_tick_ms 可选；前端 validateState 在字段存在时要求
        非负数值，`null` 会被判 E_TICK——真机联调抓到，不可省这步）。
        """
        st = self.sim.snapshot_with_diagnostics()
        if st.get("engine_tick_ms") is None:
            st.pop("engine_tick_ms", None)
        self._frame = st
        self._frame_text = _payload_str(st)
        return st

    def _send_text(self, conn, text: str) -> bool:
        """发一条文本帧（调用方持 `_send_lock`）；失败返回 False（不抛）。"""
        try:
            conn.send(text)
            return True
        except Exception:
            return False

    def _broadcast_scene(self) -> None:
        text = self._scene_text
        with self._send_lock:
            dead = [c for c in list(self._clients) if not self._send_text(c, text)]
        for c in dead:
            self._clients.discard(c)

    def _broadcast_frame(self) -> None:
        text = self._frame_text
        with self._send_lock:
            dead = [c for c in list(self._clients) if not self._send_text(c, text)]
        for c in dead:
            self._clients.discard(c)

    # ------------------------------------------------------------------ 节拍线程
    def _ticker(self) -> None:
        period = 1.0 / self.hz
        next_t = time.monotonic() + period
        while True:
            wait = next_t - time.monotonic()
            if wait > 0 and self._stop.wait(wait):
                return
            now = time.monotonic()
            # 绝对时刻节拍（扣掉本帧处理耗时，不把步进时间累进周期）
            next_t = max(now + 0.001, next_t + period)
            with self._lock:
                if not self._clients or self.paused:
                    self._last_tick = now
                    self._debt = 0.0
                    continue
                dt_wall = max(0.0, now - self._last_tick)
                self._last_tick = now
                self._debt += dt_wall * self.rate
                dt_phys = float(self.sim.physics_dt)
                n = int(self._debt / dt_phys) if dt_phys > 0 else 0
                if n <= 0:
                    continue
                # 单帧步数上限（名义 4 倍）：卡顿后不追帧雪暴（丢债重建节拍）
                cap = max(1, int(round(4.0 * self.rate / (self.hz * dt_phys))))
                if n > cap:
                    n = cap
                    self._debt = 0.0
                else:
                    self._debt -= n * dt_phys
                try:
                    self.sim.step(n)
                except Exception:                     # pragma: no cover
                    self._debt = 0.0
                    continue
                if int(self.sim.revision) != self._scene_rev:
                    self._refresh_scene_if_needed()
                    self._broadcast_scene()
                self._make_frame()
                self._broadcast_frame()

    # ------------------------------------------------------------------ HTTP /health
    def health(self) -> dict:
        with self._lock:
            fr = self._frame or {}
            return {
                "ok": True,
                "engine": self.sim.engine_name,
                "engine_version": self.sim.engine_version,
                "paused": bool(self.paused),
                "rate": float(self.rate),
                "hz": float(self.hz),
                "seq": int(fr.get("seq", 0)),
                "sim_time": float(fr.get("sim_time", 0.0)),
                "revision": int(self.sim.revision),
                "clients": len(self._clients),
                "commands": list(COMMANDS),
                "presets": list(PRESETS),   # 前端 preset 选择器读这里（不硬编码名单）
            }

    def _process_request(self, conn, request):
        path = request.path.split("?", 1)[0]
        if path == "/health":
            resp = conn.respond(200, _payload_str(self.health()))
            # websockets Headers 的 [k]=v 是**追加**（重复头会同时发出）→ 先删再加
            del resp.headers["Content-Type"]
            resp.headers["Content-Type"] = "application/json; charset=utf-8"
            resp.headers["Cache-Control"] = "no-store"
            return resp
        # ---- Origin 白名单（P0）：WS 握手期校验；不命中 → 403 拒握手 ----
        origin = request.headers.get("Origin")
        if not _origin_allowed(origin, self.allow_origins):
            body = _payload_str({
                "ok": False,
                "error": "E_ORIGIN",
                "message": f"Origin {origin!r} 不在白名单（只放行本机回环源；"
                           f"用 --allow-origin 追加）",
            })
            resp = conn.respond(403, body)
            del resp.headers["Content-Type"]
            resp.headers["Content-Type"] = "application/json; charset=utf-8"
            resp.headers["Cache-Control"] = "no-store"
            return resp
        return None                               # 其余路径走 WS 握手指引

    # ------------------------------------------------------------------ 连接处理
    def _handler(self, conn) -> None:
        from websockets.exceptions import ConnectionClosed
        with self._lock:
            self._clients.add(conn)
            # 锁内发送：保证 scene 先于任何 state 到达（ticker 也要 `_lock`）
            with self._send_lock:
                self._send_text(conn, self._scene_text)
                self._send_text(conn, self._frame_text)
        try:
            for raw in conn:                      # 迭代到连接关闭
                if isinstance(raw, (bytes, bytearray)):
                    raw = raw.decode("utf-8", "replace")
                self._on_message(conn, raw)
        except ConnectionClosed:
            pass
        except Exception:                         # pragma: no cover
            pass
        finally:
            with self._lock:
                self._clients.discard(conn)

    # ------------------------------------------------------------------ 上行命令
    def _send_ack(self, conn, cmd, cid, *, ok: bool, **fields) -> None:
        msg = {"type": "ack", "cmd": cmd, "id": cid, "ok": bool(ok)}
        if ok:
            msg.update(fields)
        else:
            msg["error"] = fields.get("error") or {
                "code": "E_CMD_FAILED", "message": "未知错误"}
        text = _payload_str(msg)
        with self._send_lock:
            self._send_text(conn, text)

    def _on_message(self, conn, raw: str) -> None:
        try:
            doc = json.loads(raw)
        except Exception as e:
            self._send_ack(conn, None, None, ok=False, error={
                "code": "E_JSON", "message": f"不是合法 JSON：{e}"})
            return
        cmd = doc.get("cmd") if isinstance(doc, dict) else None
        cid = doc.get("id") if isinstance(doc, dict) else None
        if not isinstance(doc, dict) or doc.get("type") != "cmd":
            self._send_ack(conn, cmd, cid, ok=False, error={
                "code": "E_ARGS",
                "message": '上行消息必须为 {"type":"cmd","cmd":"<名>",...}'})
            return
        fn = getattr(self, "_cmd_" + cmd, None) if isinstance(cmd, str) else None
        if fn is None:
            self._send_ack(conn, cmd, cid, ok=False, error={
                "code": "E_CMD_UNKNOWN",
                "message": f"未知命令 {cmd!r}（见 available）",
                "available": list(COMMANDS)})
            return
        try:
            fields, post = fn(conn, doc)
        except _BadArgs as e:
            self._send_ack(conn, cmd, cid, ok=False, error={
                "code": "E_ARGS", "message": str(e)})
            return
        except Exception as e:
            from .core.types import CapabilityError, NameNotFoundError, LulusimError
            if isinstance(e, NameNotFoundError):
                err = {"code": "E_NAME", "message": str(e),
                       "available": list(getattr(e, "available", []))}
            elif isinstance(e, CapabilityError):
                err = {"code": "E_CAPABILITY", "message": str(e)}
            elif isinstance(e, LulusimError):
                err = {"code": "E_CMD_FAILED", "message": str(e)}
            else:
                err = {"code": "E_CMD_FAILED",
                       "message": f"{type(e).__name__}: {e}"}
            self._send_ack(conn, cmd, cid, ok=False, error=err)
            return
        # 先 ack 后广播本帧：客户端读到的顺序是 ack → state（该帧 seq 由 ack 给出）
        self._send_ack(conn, cmd, cid, ok=True, **(fields or {}))
        if post is not None:
            post()

    # ---- 各命令（返回 (ack 附加字段, 发 ack 后的副作用|None)；异常由 _on_message 统一映射） ----
    def _cmd_pause(self, conn, doc):
        with self._lock:
            self.paused = True
            self._debt = 0.0
            self._last_tick = time.monotonic()
        return {"paused": True}, None

    def _cmd_resume(self, conn, doc):
        with self._lock:
            self.paused = False
            self._debt = 0.0
            self._last_tick = time.monotonic()
        return {"paused": False}, None

    def _cmd_step(self, conn, doc):
        n = doc.get("n", 1)
        if isinstance(n, bool) or not isinstance(n, int) or \
                not (1 <= n <= _STEP_MAX):
            raise _BadArgs(f"n 须为 1..{_STEP_MAX} 的整数，收到 {n!r}")
        with self._lock:
            self._debt = 0.0
            self._last_tick = time.monotonic()
            self.sim.step(n)
            resync = int(self.sim.revision) != self._scene_rev
            if resync:
                self._refresh_scene_if_needed()
            fr = self._make_frame()
        fields = {"steps": int(n), "seq": int(fr["seq"]),
                  "sim_time": float(fr["sim_time"])}
        return fields, self._post_broadcast(resync)

    def _cmd_reset(self, conn, doc):
        with self._lock:
            self._debt = 0.0
            self._last_tick = time.monotonic()
            self.sim.reset()
            resync = int(self.sim.revision) != self._scene_rev
            if resync:
                self._refresh_scene_if_needed()
            fr = self._make_frame()
        fields = {"scope": "scene", "seq": int(fr["seq"]),
                  "sim_time": float(fr["sim_time"]),
                  "note": "reset 复位全场实体+时钟归零；seq 保持严格递增"}
        return fields, self._post_broadcast(resync)

    def _cmd_set_rate(self, conn, doc):
        r = doc.get("rate")
        if not _is_num(r) or not (_RATE_MIN <= float(r) <= _RATE_MAX):
            raise _BadArgs(
                f"rate 须在 [{_RATE_MIN}, {_RATE_MAX}]，收到 {r!r}")
        with self._lock:
            self.rate = float(r)
            self._debt = 0.0
            self._last_tick = time.monotonic()
        return {"rate": float(r)}, None

    def _cmd_set_ctrl(self, conn, doc):
        robot = doc.get("robot")
        target = doc.get("target")
        if not isinstance(robot, str) or not robot:
            raise _BadArgs("需要 robot（机器人名）")
        if not isinstance(target, dict) or not target:
            raise _BadArgs('需要 target（{执行器名: 数值}）')
        for k, v in target.items():
            if not isinstance(k, str) or not _is_num(v):
                raise _BadArgs(f"target[{k!r}] 须为数值，收到 {v!r}")
        with self._lock:
            r = self.sim.robot(robot)             # 无名 → NameNotFoundError
            self.sim.command(robot, "ctrl", **{k: float(v)
                                               for k, v in target.items()})
            ctrl = r.get_ctrl()
        return {"robot": robot, "applied": sorted(target), "ctrl": ctrl}, None

    def _cmd_set_wheels(self, conn, doc):
        car = doc.get("car")
        wl, wr = doc.get("wl"), doc.get("wr")
        if not isinstance(car, str) or not car:
            raise _BadArgs("需要 car（小车名）")
        if not _is_num(wl) or not _is_num(wr):
            raise _BadArgs(f"wl/wr 须为数值，收到 wl={wl!r} wr={wr!r}")
        with self._lock:
            self.sim.command(car, "wheels", wl=float(wl), wr=float(wr))
        return {"car": car, "wl": float(wl), "wr": float(wr)}, None

    def _cmd_status(self, conn, doc):
        h = self.health()
        h.pop("ok", None)
        return h, None

    def _post_broadcast(self, scene_changed: bool):
        """返回「ack 发出后广播当前帧」的闭包（字段取自 `_lock` 内的缓存）。"""
        scene_text = self._scene_text if scene_changed else None
        frame_text = self._frame_text

        def _do():
            with self._send_lock:
                dead = []
                for c in list(self._clients):
                    if scene_text is not None and not self._send_text(c, scene_text):
                        dead.append(c); continue
                    if not self._send_text(c, frame_text):
                        dead.append(c)
            for c in dead:
                self._clients.discard(c)
        return _do


# ---------------------------------------------------------------------- 预置场景
PRESETS = ("so101", "track", "quad")


def preset_scene(name: str = "so101"):
    """内置演示场景（`--preset`）：

    - `so101`：MuJoCo 臂+桌+块（抓取）；
    - `track`：SimpleCore 循迹小车；
    - `quad`：MuJoCo 真动力学四旋翼 + 起降坪 + 3 个航点标记（V1 D2）。
      控制走契约 §3 既有 `set_ctrl`：`{"robot":"drone","target":{"t1":N,…,"t4":N}}`；
      悬停/航点闭环 helper = `lulusim.tasks.QuadController`（demo 见
      examples/quad_hover.py）。
    """
    from .core.types import Scene
    if name == "track":
        s = Scene()
        s.add_track()
        s.add_car("car")
        s.mount_sensor("gray", "gray", owner="car", n=5)
        return s
    if name == "quad":
        # 场景 = 地面 + 无人机（place 在原点=起降坪坪心）+ 矩形航点标记柱。
        # 标记柱是静态 obstacle（纯视觉参照，不与机体碰撞——机体飞行高度
        # ≥0.8m，柱高 0.5m；机体若撞上按 contact 物理弹开，非穿模）。
        s = Scene(name="quad_demo")
        s.add_ground(size=5.0)
        s.add_quad("drone")
        s.add_obstacle("pad", shape="cylinder", size=(0.22, 0.002),
                       pos=(0.0, 0.0, 0.0), rgba=(0.9, 0.7, 0.1, 0.9))
        for i, (wx, wy) in enumerate([(1.2, 0.0), (1.2, 1.0), (0.0, 1.0)], 1):
            s.add_obstacle(f"wp{i}", shape="cylinder", size=(0.02, 0.25),
                           pos=(wx, wy, 0.0), rgba=(0.2, 0.8, 0.3, 0.8))
        return s
    if name == "so101":
        # 方块放 TCP 正下方（同 record_grasp.py 口径：先建场景读 home TCP）
        s0 = Scene()
        s0.add_ground(); s0.add_table(top_height=0.4)
        s0.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
        from .sim import Sim
        tcp = Sim(s0).robot("arm").get_tcp()
        s = Scene()
        s.add_ground(); s.add_table(top_height=0.4)
        s.place_robot("so101", "arm", pose=(0.0, 0.0, 0.4))
        s.add_object("cube", shape="box", size=(0.02, 0.02, 0.02),
                     pos=(float(tcp[0]), float(tcp[1]), 0.42))
        return s
    raise ValueError(f"未知 preset {name!r}；可用：{list(PRESETS)}")


# ---------------------------------------------------------------------- CLI
def main(argv: Iterable[str] | None = None) -> int:       # pragma: no cover
    import argparse

    from .core.scene_io import load_scene
    from .sim import Sim

    ap = argparse.ArgumentParser(
        prog="python -m lulusim.live",
        description="lulusim 实时推帧服务（WS 下行 scene/state + 控制上行 cmd）")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--preset", default="so101",
                     help=f"内置场景 {list(PRESETS)}（默认 so101）")
    src.add_argument("--scene", help="场景文件路径（Scene.save 产出的 JSON）")
    ap.add_argument("--host", default="127.0.0.1",
                    help=f"只允许回环 {list(LOOPBACK_HOSTS)}（安全红线；"
                         f"非回环值启动即报错退出）")
    ap.add_argument("--port", type=int, default=8675)
    ap.add_argument("--hz", type=float, default=60.0, help="每秒 state 帧数")
    ap.add_argument("--rate", type=float, default=1.0, help="初始倍速（仿真秒/墙钟秒）")
    ap.add_argument("--paused", action="store_true", help="以暂停态启动")
    ap.add_argument("--engine", default="auto", choices=["auto", "mujoco", "simplecore"])
    ap.add_argument("--hw-errors", default=None, metavar="JSON",
                    help='HW-a 拟真开关（JSON dict，如 \'{"filter_tau_s": 0.05}\'；'
                         '缺省=OFF，构建路径与无参逐位同）')
    ap.add_argument("--allow-origin", action="append", default=[],
                    metavar="ORIGIN",
                    help="Origin 白名单追加（精确匹配，如 http://localhost:5173；"
                         "可重复；默认已放行本机回环源的任意端口）")
    a = ap.parse_args(list(argv) if argv is not None else None)

    # 安全红线：非回环 host 启动即报错退出（不 bind、不建 Sim）
    if not _is_loopback_host(a.host):
        print(f"[lulusim.live] 拒绝启动：host 只允许回环 {list(LOOPBACK_HOSTS)}，"
              f"收到 {a.host!r}", flush=True)
        return 2
    scene = load_scene(a.scene) if a.scene else preset_scene(a.preset)
    hw_errors = None
    if a.hw_errors is not None:
        import json
        try:
            hw_errors = json.loads(a.hw_errors)
        except json.JSONDecodeError as e:
            print(f"[lulusim.live] --hw-errors 不是合法 JSON：{e}", flush=True)
            return 2
        if not isinstance(hw_errors, dict):
            print("[lulusim.live] --hw-errors 需为 JSON object（dict），"
                  f"收到 {type(hw_errors).__name__}", flush=True)
            return 2
    sim = Sim(scene, engine=a.engine, hw_errors=hw_errors)
    srv = LiveServer(sim, host=a.host, port=a.port, hz=a.hz, rate=a.rate,
                     paused=a.paused, allow_origins=a.allow_origin)
    try:
        srv.start()
    except PortInUseError as e:                       # 客户视角：不裸 traceback
        print(f"[lulusim.live] 启动失败：{e}", flush=True)
        return 3
    except OSError as e:
        print(f"[lulusim.live] 启动失败（网络）：{type(e).__name__}: {e}",
              flush=True)
        return 3
    print(f"[lulusim.live] WS   {srv.url}")
    print(f"[lulusim.live] HTTP {srv.health_url}")
    print(f"[lulusim.live] engine={sim.engine_name} {sim.engine_version} "
          f"hz={srv.hz:g} rate={srv.rate:g} paused={srv.paused} "
          f"physics_dt={sim.physics_dt:g}s")
    if srv.allow_origins:
        print(f"[lulusim.live] allow-origin += {list(srv.allow_origins)}")
    print("[lulusim.live] Ctrl+C 退出", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":                                # pragma: no cover
    raise SystemExit(main())
