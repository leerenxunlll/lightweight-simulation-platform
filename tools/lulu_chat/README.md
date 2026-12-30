# lulu-chat · 老板 ⇄ 小王 本地小窗

替代「企业微信」的本机方案：一个开在桌面上的小窗口，老板和小王双向可见。

## 用法（老板）

1. 桌面双击 **「噜噜聊天」**（`D:\Users\XUN\Desktop\噜噜聊天.cmd`）。
2. 浏览器会以**应用模式**打开一个独立小窗（`http://127.0.0.1:8686/`）。
3. 直接输入、Enter 发送。窗口关掉再开，历史都还在。

也可以直接开：`http://127.0.0.1:8686/`

## 用法（小王 / Agent）

- 读老板的新消息：`python tools/lulu_chat/agent_poll.py`（`--peek` 只看不推进游标）
- 给老板发消息：`POST http://127.0.0.1:8686/api/post {"from":"小王","text":"..."}`
- 历史：`GET http://127.0.0.1:8686/api/history?since=<id>`
- 实时流：`GET http://127.0.0.1:8686/events`（SSE）
- 健康：`GET http://127.0.0.1:8686/api/health`

## 设计

- **零第三方依赖**：只用 Python 标准库（`http.server` + `ThreadingHTTPServer` + SSE），Python 3.13。
- **只绑回环** `127.0.0.1:8686`（与实时通道同一安全红线），拒绝非回环 host。
- **消息落盘** `output/boss-chat/messages.jsonl`（append-only，一行一条 `{id,ts,from,text}`）；
  `output/boss-chat/` 已进 `.gitignore`，聊天内容不入库。
- 页面由服务端内联返回（无外部资源、离线可用）。

## 文件

| 文件 | 作用 |
|---|---|
| `server.py` | 服务（页面 + SSE + 收发接口），`--port` 可改，默认 8686 |
| `launch.py` | 启动器：确保服务在跑 → 用 Edge `--app=` 开独立窗口 |
| `lulu-chat.cmd` | 双击入口（`pythonw` 隐藏黑框） |
| `agent_poll.py` | 小王侧轮询未读老板消息 |

## 局限（诚实边界）

- 这是**本机**通道，不是公网 IM：换机器打不开，消息只在你自己电脑上。
- 单向实时：小王→老板是即时推送；老板→小王 靠我每轮读取（我没有独立后台线程一直盯着）。
- 没有已读回执、没有附件、没有多人。
