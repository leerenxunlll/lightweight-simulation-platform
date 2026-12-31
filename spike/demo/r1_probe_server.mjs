// R1 评审一次性探针（跑完即删，不入库）：老前端对「未来版本 type」的实际行为实测
// 注入序列（合法 scene/state 流中间混发，模拟 v2 服务端向前兼容场景）：
//   t=3  telemetry(对象)      —— 未知 type，非场景族
//   t=6  info(对象带 reason)  —— 回执家族新 kind
//   t=9  scene_delta(对象)    —— 危险样本：名字像场景但不是 scene schema
//   t=10 scene(revision=2)    —— 注入后真 scene 还能到（流续验证）
//   t=12 非 JSON 文本行        —— 坏帧
//   t=14 JSON null            —— 合法 JSON 非对象
//   t=16 JSON 字符串行         —— 合法 JSON 非对象
// WS = RFC6455 最小子集零依赖（与 mock_ws_server 同款姿势）
import http from 'node:http';
import crypto from 'node:crypto';

const PORT = Number(process.env.PORT || 8699);

const GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';
function encodeFrame(opcode, payload) {
  const len = payload.length;
  let head;
  if (len < 126) head = Buffer.from([0x80 | opcode, len]);
  else if (len < 65536) { head = Buffer.alloc(4); head[0] = 0x80 | opcode; head[1] = 126; head.writeUInt16BE(len, 2); }
  else { head = Buffer.alloc(10); head[0] = 0x80 | opcode; head[1] = 127; head.writeBigUInt64BE(BigInt(len), 2); }
  return Buffer.concat([head, payload]);
}
function decodeFrame(buf) {
  if (buf.length < 2) return null;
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
  return { opcode, payload, consumed: off + len };
}

const scene = {
  type: 'scene', version: 1, revision: 1, scene_id: 'r1_probe', engine: 'simplecore',
  physics_dt: 0.05, assets: [], sites: [], qpos_layout: [], qvel_layout: [],
  xfrc_layout: ['world', 'probe_box'],
  bodies: [
    { id: 0, name: 'world', parent: null, type: 'static', geoms: [] },
    { id: 1, name: 'probe_box', parent: 0, type: 'floating',
      geoms: [{ geom_id: 1, kind: 'box', size: [0.05, 0.05, 0.05],
        rgba: [0.4, 0.7, 0.9, 1], pos: [0, 0, 0], quat: [1, 0, 0, 0] }] },
  ],
};
const scene2 = JSON.parse(JSON.stringify(scene));
scene2.revision = 2;
scene2.bodies.push({ id: 2, name: 'probe_s2', parent: 1, type: 'floating',
  geoms: [{ geom_id: 2, kind: 'sphere', size: [0.03], rgba: [1, 0.6, 0.2, 1],
    pos: [0.1, 0, 0.1], quat: [1, 0, 0, 0] }] });

// state 的 xfrc 槽数跟随「当前已下发 scene 的 bodies 数」（真实服务端语义：
// state.xfrc 长度 = 7×当前 bodies.length）。seq / nBodies **必须每连接独立**
// （模块级会让第二个客户端继承上一连接的 seq 与 bodies 数——实测泄漏过一次，
// 导致层2 首屏就吃 E_XFRC_LEN，是探针 bug 不是协议行为）。
// 向前兼容另一半的样本：scene rev=3（bodies 结构不变，顶层/body 内各带未知字段
// = 编辑器扩展元数据类比）
const scene3 = JSON.parse(JSON.stringify(scene2));
scene3.revision = 3;
scene3.editor_meta = { grid: 0.5, theme: 'lulu' };   // 顶层未知字段
scene3.bodies[1].tags = ['hero', 'spawnable'];       // body 内未知字段

function makeSession() {
  let seq = 0;
  let nBodies = 2;
  return {
    bumpBodies: (n) => { nBodies = n; },
    stateMsg: () => {
      seq++;
      const xfrc = [0, 0, 0, 1, 0, 0, 0, Math.sin(seq * 0.1) * 0.2, 0, 0.3, 1, 0, 0, 0];
      while (xfrc.length < 7 * nBodies) xfrc.push(0.1, 0, 0.4, 1, 0, 0, 0);
      return { type: 'state', seq, sim_time: +(seq * 0.05).toFixed(3),
        xfrc, qpos: [], qvel: [], engine_tick_ms: 3.5 };
    },
  };
}

const INJECT = {
  3:  JSON.stringify({ type: 'telemetry', body: 'probe_box', force_n: [0.01, 0, -9.8] }),
  6:  JSON.stringify({ type: 'info', level: 'warn', reason: 'future field demo' }),
  9:  JSON.stringify({ type: 'scene_delta', revision: 2, ops: [{ op: 'add_body' }] }),
  12: 'this-is-not-json{{',
  14: 'null',
  16: '"a bare string line"',
};

const server = http.createServer((req, res) => {
  if (req.url === '/health') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: true, engine: 'simplecore', paused: false, presets: ['r1probe'] }));
    return;
  }
  res.writeHead(404); res.end('r1probe');
});
server.on('upgrade', (req, socket) => {
  const key = req.headers['sec-websocket-key'];
  const accept = crypto.createHash('sha1').update(key + GUID).digest('base64');
  socket.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n' +
    `Sec-WebSocket-Accept: ${accept}\r\n\r\n`);
  socket.setNoDelay(true);
  let buf = Buffer.alloc(0);
  let closed = false;
  const sendText = (s) => { if (!closed) { try { socket.write(encodeFrame(1, Buffer.from(s, 'utf8'))); } catch { /* */ } } };
  socket.on('data', (chunk) => {
    buf = Buffer.concat([buf, chunk]);
    for (;;) {
      const f = decodeFrame(buf);
      if (!f) break;
      buf = buf.subarray(f.consumed);
      if (f.opcode === 8) { closed = true; socket.end(); return; }
      if (f.opcode === 9) { try { socket.write(encodeFrame(10, f.payload)); } catch { /* */ } }
    }
  });
  socket.on('close', () => { closed = true; });
  socket.on('error', () => { closed = true; });

  const S = makeSession();                     // 每连接独立 seq/nBodies（探针泄漏教训）
  sendText(JSON.stringify(scene));
  let n = 0;
  let extraScene3 = false;
  const t = setInterval(() => {
    if (closed) { clearInterval(t); return; }
    n++;
    if (INJECT[n]) sendText(INJECT[n]);
    if (n === 10) { S.bumpBodies(3); sendText(JSON.stringify(scene2)); }  // scene_delta(9) 注入后真 scene(2) 仍到
    if (n === 18) {
      // 已知 type 内加未知字段（向前兼容另一半）：state 帧原地附加 v2 新字段
      const st = S.stateMsg();
      st.contacts = [{ body: 'probe_box', force: 0.31 }];   // state 顶层未知字段
      st.sensor_v2 = { raw: [1, 2] };                        // 未知嵌套对象
      sendText(JSON.stringify(st));
    } else if (n === 21 && !extraScene3) {
      // scene rev=3：顶层 + body 内各带未知字段，bodies 结构不变（编辑器扩展元数据类比）
      extraScene3 = true;
      sendText(JSON.stringify(scene3));
    }
    sendText(JSON.stringify(S.stateMsg()));             // 每 tick state 都在（注入帧前后都有）
    if (n > 26) { clearInterval(t); }
  }, 50);
});

server.listen(PORT, '127.0.0.1', () => console.log(`r1probe ws://127.0.0.1:${PORT}/ws ready`));
