#!/usr/bin/env python3
"""小王侧：读取老板在「噜噜聊天」窗口里发的新消息。

用法：
    python tools/lulu_chat/agent_poll.py          # 打印未读的老板消息（JSON，并推进游标）
    python tools/lulu_chat/agent_poll.py --peek   # 只看不推进游标
    python tools/lulu_chat/agent_poll.py --all    # 打印全部历史

游标存在 output/boss-chat/.read_cursor（只记老板消息的最大 id）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DATA = REPO / "output" / "boss-chat"
STORE = DATA / "messages.jsonl"
CURSOR = DATA / ".read_cursor"


def _load() -> list[dict]:
    if not STORE.exists():
        return []
    out = []
    for line in STORE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _cursor() -> int:
    if not CURSOR.exists():
        return 0
    try:
        return int(CURSOR.read_text(encoding="utf-8").strip() or 0)
    except ValueError:
        return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--peek", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    msgs = _load()
    cur = 0 if a.all else _cursor()
    new = [m for m in msgs if m.get("from") == "老板" and int(m.get("id", 0)) > cur]
    print(json.dumps({"unread": len(new), "messages": new}, ensure_ascii=False, indent=1))
    if new and not a.peek:
        DATA.mkdir(parents=True, exist_ok=True)
        CURSOR.write_text(str(max(int(m["id"]) for m in new)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
