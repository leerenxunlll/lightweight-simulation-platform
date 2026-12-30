#!/usr/bin/env python3
"""lulu-chat 启动器：确保本机聊天服务在跑，再用浏览器应用模式开个独立小窗。

双击桌面快捷方式（lulu-chat.cmd）即走这里。
- 服务已在 127.0.0.1:8686 且在跑 → 不重复起
- 没在跑 → 用 pythonw 后台起一份（不弹黑框）
- 用 Edge --app=http://127.0.0.1:8686 开独立窗口（没有 Edge 则退回默认浏览器）
"""
from __future__ import annotations

import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", 8686
URL = f"http://{HOST}:{PORT}/"
HEALTH = f"http://{HOST}:{PORT}/api/health"


def _alive(timeout=1.0) -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _ensure_server() -> bool:
    if _alive():
        return True
    py = sys.executable
    pyw = Path(py).with_name("pythonw.exe")
    if pyw.exists():
        subprocess.Popen([str(pyw), str(HERE / "server.py"), "--port", str(PORT)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        subprocess.Popen([py, str(HERE / "server.py"), "--port", str(PORT)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        if _alive(0.3):
            return True
        time.sleep(0.15)
    return False


def _find_edge() -> str | None:
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(p).exists():
            return p
    return None


def main() -> int:
    if not _ensure_server():
        print("[lulu-chat] 服务起不来，请手动执行：python tools/lulu_chat/server.py")
        return 1
    edge = _find_edge()
    if edge:
        # 独立窗口（不带地址栏/标签页），像个小应用
        subprocess.Popen([edge, f"--app={URL}", "--window-size=980,760"])
    else:
        subprocess.Popen(["cmd", "/c", "start", "", URL], shell=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
