// ============================================================================
// 实时交互 alpha 的「假 lulusim」（mock WS 推流服务）
//
// 目的：艾皮安的 lulusim 实时服务（`python -m lulusim.live --preset so101 --port 8675`）
// 还没上线时，前端侧先把「连接态 UI + 运行控制面板」做出来、真机验过。
// **消息口径逐字对齐艾皮安定稿的契约**（他发我的那版），他上线后只换 URL：
//
//   服务地址   ws://127.0.0.1:<port>/ws   （路径任意非 /health 都收）
//   HTTP       GET /health → {ok,engine,paused,rate,hz,seq,sim_time,revision,clients,...}
//   启动       node spike/demo/live/mock_ws_server.mjs           # 默认 8911（真实服务 8675）
//              MOCK_PORT=9001 MOCK_HZ=60 MOCK_SLOW=1 MOCK_LAG_MS=25 MOCK_RATE=1 node ...
//
// 下行（server → client，JSON 文本帧）
//   {"type":"scene", ...scene}                      连上立刻发（sim.scene_message() 原样）
//   {"type":"state", ...state}                      每步一帧（sim.snapshot_with_diagnostics() 原样，
//                                                   含 engine_tick_ms；pause 期间不发）
//   {"type":"pong","t":<client t>,"server_t":<ms>}  心跳回执（算 RTT）
//   {"type":"ack","cmd":"pause","id":<回显>,"ok":true,...}        命令成功
//   {"type":"ack","cmd":"x","id":<回显>,"ok":false,"error":{"code":"E_…","message":"…","available":[…]}}  失败
// 上行（client → server）
//   {"type":"ping","t":<ms>}
//   {"type":"cmd","cmd":"pause"|"resume"|"step","n":1|"reset"|"set_rate","rate"|
//                     "set_ctrl","robot","target"|"set_wheels","car","wl","wr"|"status","id":<任意>}
//   {"type":"cmd","cmd":"test_drop"}   仅 mock 有：服务端主动掐线（验前端自动重连）
//
// 会话语义（按艾皮安契约）
//   · 默认 60 帧/墙秒（MOCK_HZ 可改；1 帧 = 录制件 1 步，名义 dt=5ms）
//   · **没有客户端时不推进**；首个客户端连上才开始；连上先发 1 scene + 1 当前 state 帧
//   · pause 期间不发 state（连接保持）；step 执行 n 步并推 1 帧；reset 整场景回初始 + 时钟归零
//   · **seq 全局严格递增，reset 也不归零**（协议 §2.4 丢帧检测跨 reset 不误报 gap）
//   · 多客户端同一帧广播、seq 一致
//
// 诚实边界（README 也写了）：这里的物理是「回放录制件」——set_ctrl/set_wheels 只回 ack
// 不驱动录制的轨迹（真物理要艾皮安那边的 lulusim.live）；engine_tick_ms 是常量
// （MOCK_SLOW=1 时 7.5ms，用来验「慢于实时」提示）。
//
// WS 实现：RFC6455 最小子集，零依赖（node 自带 crypto/http，不装 ws 包）。
// ============================================================================
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DEMO = path.resolve(HERE, '..');
const SIMREC = process.env.SIMREC || path.join(DEMO, 'fixtures', 'grasp.simrec');
const PORT = Number(process.env.MOCK_PORT || 8911);
const HZ = Number(process.env.MOCK_HZ || 60);          // 帧/墙秒（艾皮安契约默认 60）
const SLOW = process.env.MOCK_SLOW === '1';
const LAG_MS = Number(process.env.MOCK_LAG_MS || 0);
const INIT_RATE = Number(process.env.MOCK_RATE || 1);
// 初始即暂停（验「paused 跨连接残留 → 页面浮层/serve 自动 resume」时用，模拟上一会话留下的暂停现场）
const INIT_PAUSED = process.env.MOCK_INIT_PAUSED === '1';
const WS_PATH = '/ws';

// ---------- 读录制件当「仿真快照源」（与真实录制同一 schema） ----------
const lines = fs.readFileSync(SIMREC, 'utf8').split(/\r?\n/).filter(Boolean);
const SCENE = JSON.parse(lines[0]);
const STATES = lines.slice(1).map((l) => JSON.parse(l));
const DT = STATES.length > 1 ? STATES[1].sim_time - STATES[0].sim_time : 0.005;
console.log(`[mock] 读入 ${STATES.length} 帧 / ${DT * 1000} ms 步长 · 推送 ${HZ} 帧/墙秒 · scene rev ${SCENE.revision} · ` +
  `${SCENE.bodies.length} body · ${(SCENE.assets ?? []).flatMap((a) => a.meshes ?? []).length} mesh`);

// ---------- RFC6455 最小实现 ----------
const GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';

function encodeFrame(opcode, payload) {
  const len = payload.length;
  let head;
  if (len < 126) {
    head = Buffer.from([0x80 | opcode, len]);
  } else if (len < 65536) {
    head = Buffer.alloc(4);
    head[0] = 0x80 | opcode; head[1] = 126; head.writeUInt16BE(len, 2);
  } else {
    head = Buffer.alloc(10);
    head[0] = 0x80 | opcode; head[1] = 127; head.writeBigUInt64BE(BigInt(len), 2);
  }
  return Buffer.concat([head, payload]);
}

/** 从缓冲区里切出完整帧；不完整返回 null（等更多数据） */
function decodeFrame(buf) {
  if (buf.length < 2) return null;
  const fin = (buf[0] & 0x80) !== 0;
  const opcode = buf[0] & 0x0f;
  const masked = (buf[1] & 0x80) !== 0;
  let len = buf[1] & 0x7f;
  let off = 2;
  if (len === 126) { if (buf.length < 4) return null; len = buf.readUInt16BE(2); off = 4; }
  else if (len === 127) { if (buf.length < 10) return null; len = Number(buf.readBigUInt64BE(2)); off = 10; }
  let mask = null;
  if (masked) { if (buf.length < off + 4) return null; mask = buf.subarray(off, off + 4); off += 4; }
  if (buf.length < off + len) return null;
  let payload = Buffer.from(buf.subarray(off, off + len));
  if (masked) for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i & 3];
  return { fin, opcode, payload, consumed: off + len };
}

// ---------- 全局仿真状态（多客户端共享：同一帧广播、seq 一致） ----------
const clients = new Set();
const AVAILABLE = ['pause', 'resume', 'step', 'reset', 'set_rate', 'set_ctrl', 'set_wheels', 'status', 'test_drop'];

const G = {
  cursor: 0,                 // 录制帧下标（仿真步游标）
  seq: 0,                    // 全局 seq：严格递增，reset 不归零
  playing: !INIT_PAUSED,
  rate: INIT_RATE,
  wallBase: Date.now(),      // 对齐墙钟的基准
  cursorBase: 0,
  started: false,
  sent: 0,
  dropped: 0,
  lastTick: SLOW ? 7.5 : 0.4,
  ctrl: {},                  // set_ctrl 写入的假状态（mock 不驱动物理）
  wheels: null,
};
const TICK = SLOW ? 7.5 : 0.4;   // 名义 dt=5ms；7.5 > 5 → 慢于实时（测 UI 提示）

function align() { G.wallBase = Date.now(); G.cursorBase = G.cursor; }
function simTimeNow() { return G.cursor * DT; }

/** 当前「画面帧」（cursor 指向的下一帧的前一帧 = 最近发出的那帧） */
function currentState() {
  const idx = Math.max(0, G.cursor - 1);
  const rec = STATES[idx % STATES.length];
  return { ...rec, type: 'state', seq: G.seq, sim_time: +(idx * DT).toFixed(6), engine_tick_ms: TICK };
}

function broadcast(obj) {
  const buf = encodeFrame(1, Buffer.from(JSON.stringify(obj)));
  for (const c of clients) c.writeRaw(buf);
}

/** 推 1 帧（步进 1 个物理步） */
function emitOne() {
  const rec = STATES[G.cursor % STATES.length];
  G.cursor++;
  G.seq++;
  G.sent++;
  broadcast({ ...rec, type: 'state', seq: G.seq, sim_time: +(rec.sim_time).toFixed(6), engine_tick_ms: TICK });
}

/** 墙钟 → 应推进的步数（倍速下按 rate 缩放） */
function pump() {
  if (!clients.size || !G.playing) return;          // 没客户端不推进；暂停不推进
  const due = Math.floor(((Date.now() - G.wallBase) / 1000) * HZ * G.rate);
  const target = G.cursorBase + due;
  let n = target - G.cursor;
  if (n <= 0) return;
  if (n > Math.max(30, HZ)) {                        // 背压兜底：别一口气补太多
    G.dropped += n - Math.max(30, HZ);
    G.cursor += n - Math.max(30, HZ);
    n = Math.max(30, HZ);
  }
  for (let i = 0; i < n; i++) emitOne();
}

// ---------- 每个连接 ----------
class Conn {
  constructor(socket) {
    this.socket = socket;
    this.buf = Buffer.alloc(0);
    this.closed = false;
    this.pendingClose = null;
  }
  writeRaw(buf) {
    if (this.closed) return;
    try { this.socket.write(buf); } catch { this.closed = true; }
  }
  send(obj) { this.writeRaw(encodeFrame(1, Buffer.from(JSON.stringify(obj)))); }

  close(code = 1000, reason = 'bye') {
    if (this.closed) return;
    this.closed = true;
    try { this.socket.write(encodeFrame(8, Buffer.concat([Buffer.from([code >> 8, code & 0xff]), Buffer.from(reason)]))); } catch { /* 已断 */ }
    try { this.socket.end(); } catch { /* 已断 */ }
    clients.delete(this);
  }

  ackOk(req, extra = {}) { this.send({ type: 'ack', cmd: req.cmd, id: req.id ?? null, ok: true, ...extra }); }
  ackErr(req, code, message, extra = {}) {
    this.send({ type: 'ack', cmd: req.cmd ?? null, id: req.id ?? null, ok: false,
      error: { code, message, available: AVAILABLE, ...extra } });
  }

  onMessage(raw) {
    let msg;
    try { msg = JSON.parse(raw); } catch {
      this.send({ type: 'ack', cmd: null, id: null, ok: false,
        error: { code: 'E_JSON', message: '非法 JSON', available: AVAILABLE } });
      return;
    }
    if (msg.type === 'ping') { this.send({ type: 'pong', t: msg.t, server_t: Date.now() }); return; }
    if (msg.type !== 'cmd') {
      this.send({ type: 'ack', cmd: null, id: msg.id ?? null, ok: false,
        error: { code: 'E_CMD_UNKNOWN', message: `未知 type=${msg.type}`, available: AVAILABLE } });
      return;
    }
    switch (msg.cmd) {
      case 'pause':
        G.playing = false;
        this.ackOk(msg, { paused: true });
        break;
      case 'resume':
        align(); G.playing = true;
        this.ackOk(msg, { paused: false });
        break;
      case 'step': {
        const n = Number(msg.n ?? 1);
        if (!Number.isFinite(n) || n < 1 || n > 600 || n !== Math.floor(n)) {
          this.ackErr(msg, 'E_ARGS', `step n 需为 1..600 的整数，收到 ${msg.n}`);
          return;
        }
        G.playing = false;
        for (let i = 0; i < n - 1; i++) G.cursor++;    // 先走 n-1 步
        emitOne();                                      // 第 n 步 + 推 1 帧（契约：执行 n 步推 1 帧）
        this.ackOk(msg, { steps: n, seq: G.seq });
        break;
      }
      case 'reset': {
        G.cursor = 0; align();
        G.ctrl = {}; G.wheels = null;
        emitOne();                                      // 推 1 帧（初始位形）
        this.ackOk(msg, { scope: 'scene', sim_time: 0.0, seq: G.seq });
        break;
      }
      case 'set_rate': {
        const r = Number(msg.rate);
        if (!Number.isFinite(r) || r < 0.05 || r > 64) {
          this.ackErr(msg, 'E_ARGS', `rate 需在 0.05..64，收到 ${msg.rate}`);
          return;
        }
        align(); G.rate = r;
        this.ackOk(msg, { rate: r });
        break;
      }
      case 'set_ctrl': {
        const robot = msg.robot ?? 'arm';
        const target = msg.target;
        if (!target || typeof target !== 'object') { this.ackErr(msg, 'E_ARGS', 'set_ctrl 需要 target 对象'); return; }
        const applied = [];
        for (const [k, v] of Object.entries(target)) {
          if (!Number.isFinite(Number(v))) { this.ackErr(msg, 'E_ARGS', `target.${k} 需为数值`); return; }
          G.ctrl[k] = Number(v); applied.push(k);
        }
        this.ackOk(msg, { robot, applied, ctrl: { ...G.ctrl } });
        break;
      }
      case 'set_wheels': {
        const car = msg.car ?? 'c';
        const wl = Number(msg.wl), wr = Number(msg.wr);
        if (!Number.isFinite(wl) || !Number.isFinite(wr)) { this.ackErr(msg, 'E_ARGS', 'set_wheels 需要 wl/wr 数值'); return; }
        G.wheels = { car, wl, wr };
        this.ackOk(msg, { car, wl, wr });
        break;
      }
      case 'status':
        this.ackOk(msg, {
          paused: !G.playing, rate: G.rate, hz: HZ, seq: G.seq, sim_time: simTimeNow(),
          revision: SCENE.revision, clients: clients.size, engine: SCENE.engine ?? null,
          engine_version: 'mock', mock: true,
        });
        break;
      case 'test_drop':                                    // 仅 mock：掐线验重连
        this.pendingClose = { code: 1011, reason: 'test_drop' };
        break;
      default:
        this.ackErr(msg, 'E_CMD_UNKNOWN', `未知命令 ${msg.cmd}`);
    }
  }
}

// ---------- 定时 pump ----------
setInterval(() => {
  for (const c of clients) {
    if (c.pendingClose) { const x = c.pendingClose; c.pendingClose = null; c.close(x.code, x.reason); continue; }
  }
  pump();
}, 4);

// ---------- HTTP + upgrade ----------
const server = http.createServer((req, res) => {
  const u = (req.url || '').split('?')[0];
  if (u === '/health') {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({
      ok: true, engine: SCENE.engine ?? null, engine_version: 'mock', pid: process.pid,
      paused: !G.playing,
      rate: G.rate, hz: HZ, seq: G.seq, sim_time: simTimeNow(), revision: SCENE.revision,
      clients: clients.size,
      // mock 专有（真实服务没有，前端不用）
      mock: true, ws: `ws://127.0.0.1:${PORT}${WS_PATH}`, slow: SLOW, lagMs: LAG_MS,
      frames: STATES.length, dropped: G.dropped,
    }));
    return;
  }
  res.writeHead(404, { 'Content-Type': 'text/plain' });
  res.end('mock_ws_server: 只有 /health 与 ws（任意路径）');
});

server.on('upgrade', (req, socket) => {
  if ((req.url || '').split('?')[0] === '/health') { socket.destroy(); return; }
  const key = req.headers['sec-websocket-key'];
  const accept = crypto.createHash('sha1').update(key + GUID).digest('base64');
  socket.write(
    'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n' +
    `Sec-WebSocket-Accept: ${accept}\r\n\r\n`);
  socket.setNoDelay(true);
  const c = new Conn(socket);
  clients.add(c);

  const lag = (fn) => (LAG_MS > 0 ? setTimeout(fn, LAG_MS) : fn());
  lag(() => {
    if (c.closed) return;
    c.send(SCENE);                                      // 连上立刻 scene
    if (!G.started) { G.started = true; align(); }      // 首个客户端连上才开始推进
    if (!G.playing) c.send(currentState());             // 暂停时也先发 1 帧当前 state（契约）
  });

  socket.on('data', (chunk) => {
    c.buf = Buffer.concat([c.buf, chunk]);
    for (;;) {
      const f = decodeFrame(c.buf);
      if (!f) break;
      c.buf = c.buf.subarray(f.consumed);
      if (f.opcode === 8) { c.close(1000, 'client'); return; }
      if (f.opcode === 9) { try { socket.write(encodeFrame(10, f.payload)); } catch { /* */ } continue; }
      if (f.opcode === 10) continue;
      if (f.opcode === 1 || f.opcode === 0) {
        const raw = f.payload.toString('utf8');
        if (LAG_MS > 0) setTimeout(() => c.onMessage(raw), LAG_MS); else c.onMessage(raw);
      }
    }
  });
  socket.on('close', () => { c.closed = true; clients.delete(c); });
  socket.on('error', () => { c.closed = true; clients.delete(c); });
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[mock] 实时推流（假 lulusim）：ws://127.0.0.1:${PORT}${WS_PATH}`);
  console.log(`[mock] 选项：hz=${HZ} slow=${SLOW} lagMs=${LAG_MS} initRate=${INIT_RATE}`);
  console.log(`[mock] /health → http://127.0.0.1:${PORT}/health`);
});
