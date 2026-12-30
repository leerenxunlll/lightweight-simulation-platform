#!/usr/bin/env python3
"""lulu-chat：老板 <-> 小王 的本地双向小窗（零第三方依赖，纯标准库）。

- 只监听 127.0.0.1:8686（回环，安全红线）
- 消息落盘 <repo>/output/boss-chat/messages.jsonl（append-only，重启不丢历史）
- 页面：GET /            （内联 HTML，无外部资源）
- 历史：GET /api/history?since=<id>   -> {"messages":[...]}
- 发送：POST /api/send   {"text":"...", "from":"老板"}  -> 落盘 + 广播
- 推送：GET /events      （SSE，服务端 -> 浏览器实时；断线浏览器自动重连）
- 对外给 Agent 用：POST /api/post {"from":"小王","text":"..."}（等价 /api/send）

用法：
    python tools/lulu_chat/server.py [--port 8686]
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DATA_DIR = REPO / "output" / "boss-chat"
STORE = DATA_DIR / "messages.jsonl"

LOOPBACK = {"127.0.0.1", "localhost", "::1"}

_lock = threading.Lock()
_seq = 0
_subscribers: list[queue.Queue] = []


def _now() -> str:
    return time.strftime("%H:%M:%S")


def _ensure_store() -> None:
    global _seq
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if STORE.exists():
        try:
            for line in STORE.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                obj = json.loads(line)
                _seq = max(_seq, int(obj.get("id", 0)))
        except Exception:
            pass


def _append(from_: str, text: str) -> dict:
    """落盘一条消息并广播；返回消息对象。"""
    global _seq
    from_ = (from_ or "老板").strip()[:40] or "老板"
    text = str(text).strip()
    if not text:
        raise ValueError("empty text")
    with _lock:
        _seq += 1
        msg = {"id": _seq, "ts": _now(), "from": from_, "text": text[:8000]}
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with STORE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        dead = []
        for q in _subscribers:
            try:
                q.put_nowait(msg)
            except Exception:
                dead.append(q)
        for q in dead:
            try:
                _subscribers.remove(q)
            except ValueError:
                pass
    return msg


def _history(since: int = 0, limit: int = 300) -> list[dict]:
    if not STORE.exists():
        return []
    out = []
    for line in STORE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            m = json.loads(line)
        except Exception:
            continue
        if int(m.get("id", 0)) > since:
            out.append(m)
    return out[-limit:]


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>噜噜聊天 · 老板 ⇄ 小王</title>
<style>
:root{--bg:#0f1216;--panel:#151a21;--line:#232b36;--fg:#e6edf3;--dim:#8b98a8;
      --boss:#2c5cff;--me:#182028;--ok:#3fb950;--warn:#d29922}
*{box-sizing:border-box}
html,body{height:100%;margin:0;background:var(--bg);color:var(--fg);
  font:14px/1.55 "Segoe UI","Microsoft YaHei",system-ui,-apple-system,sans-serif}
#app{display:flex;flex-direction:column;height:100vh;max-width:900px;margin:0 auto}
header{display:flex;align-items:center;gap:10px;padding:10px 14px;border-bottom:1px solid var(--line);background:var(--panel)}
header .t{font-weight:600}
header .dot{width:8px;height:8px;border-radius:50%;background:var(--warn)}
header .dot.on{background:var(--ok)}
header .sp{flex:1}
header .meta{color:var(--dim);font-size:12px}
#log{flex:1;overflow-y:auto;padding:14px 16px;display:flex;flex-direction:column;gap:10px}
.msg{max-width:76%;padding:8px 11px;border-radius:12px;white-space:pre-wrap;word-break:break-word}
.msg .who{font-size:11px;color:var(--dim);margin-bottom:2px}
.msg.boss{align-self:flex-end;background:var(--boss);color:#fff;border-bottom-right-radius:4px}
.msg.boss .who{color:#cfe0ff}
.msg.lead{align-self:flex-start;background:var(--me);border:1px solid var(--line);border-bottom-left-radius:4px}
.msg .ts{font-size:10px;color:var(--dim);margin-top:3px;text-align:right}
.msg.boss .ts{color:#cfe0ff}
.msg.sys{align-self:center;background:transparent;color:var(--dim);font-size:12px;max-width:100%}
footer{display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--line);background:var(--panel)}
textarea{flex:1;resize:none;height:44px;max-height:140px;padding:10px 12px;border-radius:10px;
  border:1px solid var(--line);background:#0d1117;color:var(--fg);font:inherit;outline:none}
textarea:focus{border-color:var(--boss)}
button{padding:0 18px;border-radius:10px;border:0;background:var(--boss);color:#fff;font:inherit;font-weight:600;cursor:pointer}
button:disabled{opacity:.45;cursor:default}
button.ghost{background:#1c2530;color:var(--dim);font-weight:400;padding:0 10px}
#hint{color:var(--dim);font-size:11px;padding:0 14px 8px}
</style>
</head>
<body>
<div id="app">
  <header>
    <span class="dot" id="dot"></span>
    <span class="t">噜噜聊天</span>
    <span class="meta">老板 ⇄ 小王（本机 · 数据只在你自己电脑上）</span>
    <span class="sp"></span>
    <button class="ghost" id="refresh" title="重新拉取历史">刷新</button>
  </header>
  <div id="log"></div>
  <div id="hint">Enter 发送 · Shift+Enter 换行 · 消息落盘 output/boss-chat/messages.jsonl</div>
  <footer>
    <textarea id="box" placeholder="跟小王说点什么…"></textarea>
    <button id="send">发送</button>
  </footer>
</div>
<script>
const log = document.getElementById('log');
const box = document.getElementById('box');
const sendBtn = document.getElementById('send');
const dot = document.getElementById('dot');
let lastId = 0;
let es = null;

function esc(s){ return s.replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }
function add(m, scroll=true){
  if (!m || !m.id || m.id <= lastId) return;
  lastId = m.id;
  const d = document.createElement('div');
  if (m.from === '__sys__') { d.className = 'msg sys'; d.textContent = m.text; }
  else {
    d.className = 'msg ' + (m.from === '老板' ? 'boss' : 'lead');
    d.innerHTML = '<div class="who">' + esc(m.from) + '</div>' + esc(m.text) +
                  '<div class="ts">' + esc(m.ts) + '</div>';
  }
  log.appendChild(d);
  if (scroll) log.scrollTop = log.scrollHeight;
}
async function load(){
  try {
    const r = await fetch('/api/history?since=' + lastId);
    const j = await r.json();
    (j.messages || []).forEach(m => add(m, false));
    log.scrollTop = log.scrollHeight;
  } catch(e) {}
}
function connect(){
  if (es) es.close();
  es = new EventSource('/events');
  es.onopen = () => { dot.classList.add('on'); };
  es.onerror = () => { dot.classList.remove('on'); };
  es.onmessage = (ev) => {
    try { add(JSON.parse(ev.data)); } catch(e) {}
  };
}
async function send(){
  const t = box.value.trim();
  if (!t) return;
  box.value = '';
  sendBtn.disabled = true;
  try {
    await fetch('/api/send', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({from:'老板', text:t})});
  } catch(e) {}
  sendBtn.disabled = false;
  box.focus();
}
sendBtn.onclick = send;
box.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});
document.getElementById('refresh').onclick = () => location.reload();
load().then(connect);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "lulu-chat/1.0"

    # 静默掉默认访问日志（避免刷屏）
    def log_message(self, fmt, *args):  # noqa: A002
        return

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if u.path == "/api/history":
            q = parse_qs(u.query)
            try:
                since = int(q.get("since", ["0"])[0])
            except ValueError:
                since = 0
            self._json({"messages": _history(since)})
            return
        if u.path == "/api/health":
            self._json({"ok": True, "seq": _seq, "clients": len(_subscribers)})
            return
        if u.path == "/events":
            self._sse()
            return
        self._json({"ok": False, "error": "not found"}, 404)

    def _sse(self):
        q: queue.Queue = queue.Queue()
        with _lock:
            _subscribers.append(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=15)
                    payload = "data: " + json.dumps(msg, ensure_ascii=False) + "\n\n"
                except queue.Empty:
                    payload = ": ping\n\n"
                self.wfile.write(payload.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _lock:
                try:
                    _subscribers.remove(q)
                except ValueError:
                    pass

    def do_POST(self):
        u = urlparse(self.path)
        if u.path not in ("/api/send", "/api/post"):
            self._json({"ok": False, "error": "not found"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n) if n else b"{}"
            data = json.loads(raw.decode("utf-8"))
            frm = data.get("from") or ("老板" if u.path == "/api/send" else "小王")
            msg = _append(frm, data.get("text", ""))
            self._json({"ok": True, "message": msg})
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": str(e)}, 400)


def main(argv=None):
    ap = argparse.ArgumentParser(description="lulu-chat 本地双向小窗（老板<->小王）")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8686)
    args = ap.parse_args(argv)
    if args.host not in LOOPBACK:
        print(f"[lulu-chat] 拒绝启动：host 只允许回环 {sorted(LOOPBACK)}，收到 {args.host!r}")
        return 2
    _ensure_store()
    try:
        srv = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as e:
        print(f"[lulu-chat] 启动失败：{e}（端口 {args.port} 被占用？换 --port）")
        return 3
    print(f"[lulu-chat] 已启动 http://{args.host}:{args.port}/  （数据：{STORE}）")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
