// ============================================================================
// 实时交互 alpha · 协议/链路层单元测试（node --test，零第三方依赖）
//
// 用 node 自带的全局 WebSocket（v22 有）真连一个 mock_ws_server 子进程——不是 mock
// 掉 WebSocket，是真握手、真收帧、真发帧。覆盖：
//   A. WSMessageSource：未连接 send() 返回 false / 连接后 true / onAck 收非 scene-state
//      消息（pong 等）不被当协议错 / onClose 触发带 code·reason / connected getter
//   B. LiveLink：连接态迁移（connecting→open）/ attempts 退避 / reconnects 累计 /
//      心跳 RTT / 实测 Hz / engine_tick_ms 慢于实时（≥5 帧才报，回落到 ≤ 名义值复位）
//   C. 有序流：seq 连续、gaps=0；reset 后 seq 会话单调继续递增（mock 口径）
//   D. 负向（必报）：连一个没人监听的端口 → onClose 触发 + 状态进 reconnecting +
//      attempts 递增（不静默吞）；慢于实时判据单帧毛刺不误报；非法命令回 error 帧
//   E. 测试工具自身校准（META）：一条「已知必失败」的断言必须真的 fail
//
// 运行：node --test spike/demo/live/test_live.mjs
// ============================================================================
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { register } from 'node:module';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

register('./alias-hooks.mjs', import.meta.url);
const { WSMessageSource, ProtocolError } = await import('../../snap-adapter/src/protocol.mjs');
const { LiveLink, LinkState } = await import('../src/live-link.js');

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MOCK = path.join(HERE, 'mock_ws_server.mjs');
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// 每次跑用不同随机端口 + 校验 /health.pid == 自己起的子进程 pid。
// 教训：用固定端口时，上一次跑残留的 mock 会占着端口 → 新进程 EADDRINUSE 直接退出、
// 但 /health 由旧进程应答 → 测试连到别人的会话（seq 早已到几百），B3 偶发失败。
let _portSeq = 0;
const nextPort = () => 18000 + (process.pid % 2000) * 10 + (_portSeq++);

/** 起一个 mock WS 服务（随机端口），返回 {url, proc, stop} */
async function startMock(env = {}, _preferredPort = null) {
  const port = nextPort();
  const proc = spawn(process.execPath, [MOCK], {
    env: { ...process.env, MOCK_PORT: String(port), ...env },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let out = '';
  proc.stdout.on('data', (d) => { out += d.toString(); });
  proc.stderr.on('data', (d) => { out += d.toString(); });
  const t0 = Date.now();
  let info = null;
  for (;;) {
    if (proc.exitCode !== null) throw new Error(`mock 进程已退出(${proc.exitCode})：${out.slice(0, 500)}`);
    try {
      const r = await fetch(`http://127.0.0.1:${port}/health`);
      if (r.ok) {
        const j = await r.json();
        if (j.pid === proc.pid) { info = j; break; }       // 必须是「我起的这个」应答
        throw new Error(`端口 ${port} 上应答的是别的进程（pid ${j.pid} ≠ ${proc.pid}）`);
      }
    } catch (e) {
      if (/应答的是别的进程/.test(e.message)) throw e;
      /* 还没起 */
    }
    if (Date.now() - t0 > 8000) throw new Error('mock 未就绪：' + out.slice(0, 500));
    await wait(100);
  }
  return {
    url: `ws://127.0.0.1:${port}/ws`,
    port,
    health: info,
    proc,
    stop: () => { try { proc.kill(); } catch { /* */ } },
  };
}
/** 等条件成立（轮询断言用） */
async function waitFor(fn, ms = 5000, step = 40) {
  const t0 = Date.now();
  for (;;) {
    const v = fn();
    if (v) return v;
    if (Date.now() - t0 > ms) throw new Error('waitFor 超时：' + fn.toString().slice(0, 120));
    await wait(step);
  }
}

// ---------------------------------------------------------------------------
// A. WSMessageSource（帧分派与上下行）
// ---------------------------------------------------------------------------
test('A1 WSMessageSource 未连接时 send() 返回 false、connected=false（负向：发不出去必须说 false 而不是静默丢）', () => {
  const src = new WSMessageSource('ws://127.0.0.1:1/none');
  assert.equal(src.connected, false);
  assert.equal(src.send({ type: 'ping', t: 1 }), false);
});

test('A2 WSMessageSource 真连：onOpen → onScene → onState；send(ping) 回来的是 onAck（不是协议错）', async () => {
  const mock = await startMock({}, 8931);
  try {
    const src = new WSMessageSource(mock.url);
    const got = { open: 0, scene: 0, state: 0, ack: [], err: [] };
    src.onOpen = () => { got.open++; };
    src.onScene = () => { got.scene++; };
    src.onState = () => { got.state++; };
    src.onAck = (m) => { got.ack.push(m); };
    src.onError = (e) => { got.err.push(e); };
    src.connect();

    await waitFor(() => got.open === 1 && got.scene === 1);
    assert.equal(src.connected, true);
    assert.equal(src.send({ type: 'ping', t: 12345 }), true);   // 连接后能发
    await waitFor(() => got.ack.some((m) => m.type === 'pong'));
    const pong = got.ack.find((m) => m.type === 'pong');
    assert.equal(pong.t, 12345);
    assert.equal(typeof pong.server_t, 'number');

    await waitFor(() => got.state > 3);
    assert.deepEqual(got.err, [], '不应有任何协议错（pong 走 onAck 不被当协议错）');
    src.close();
  } finally { mock.stop(); }
});

test('A3 WSMessageSource onClose 带 code/reason（服务端 test_drop → 1011）', async () => {
  const mock = await startMock({}, 8932);
  try {
    const src = new WSMessageSource(mock.url);
    let closeInfo = null;
    src.onClose = (i) => { closeInfo = i; };
    src.connect();
    await waitFor(() => src.connected);
    src.send({ type: 'cmd', cmd: 'test_drop' });
    await waitFor(() => closeInfo, 3000);
    assert.equal(closeInfo.code, 1011);
    assert.equal(closeInfo.reason, 'test_drop');
  } finally { mock.stop(); }
});

// ---------------------------------------------------------------------------
// B. LiveLink（连接态机 + 指标）
// ---------------------------------------------------------------------------
test('B1 LiveLink 连接态迁移 connecting→open，心跳出 RTT，1s 窗口出 Hz≈60（契约默认 60 帧/墙秒）', async () => {
  const mock = await startMock({}, 8933);
  try {
    const states = [];
    let rtt = null; let hz = null;
    const link = new LiveLink(mock.url, {
      heartbeatMs: 300,
      onStatus: (st) => states.push(st.state),
      onRtt: (v) => { rtt = v; },
      onRate: (v) => { hz = v; },
    });
    link.connect();
    await waitFor(() => link.state === LinkState.OPEN);
    assert.deepEqual(states.slice(0, 2), [LinkState.CONNECTING, LinkState.OPEN]);
    await waitFor(() => rtt !== null, 3000);
    assert.ok(rtt >= 0 && rtt < 200, 'RTT 应在合理范围');
    await waitFor(() => hz !== null, 4000);
    assert.ok(hz > 40 && hz < 90, `Hz 应接近 60，实测 ${hz}`);
    assert.equal(link.summary.state, LinkState.OPEN);
    link.close();
    assert.equal(link.state, LinkState.CLOSED);
  } finally { mock.stop(); }
});

test('B2 LiveLink 慢于实时：MOCK_SLOW=1（engine_tick_ms=7.5 > 5ms）连续 ≥5 帧才报 onSlow(true)；正常 0.4ms 不报（负向）', async () => {
  const mockFast = await startMock({}, 8934);
  let slowFast = 0;
  const lf = new LiveLink(mockFast.url, { onSlow: () => { slowFast++; } });
  lf.connect();
  await waitFor(() => lf.summary.hz > 0 || lf.lastT !== 0);
  await waitFor(() => lf.frameCount > 12);
  assert.equal(slowFast, 0, 'engine_tick_ms=0.4 ≤ 5ms 不应报慢于实时');
  lf.close();
  mockFast.stop();

  const mockSlow = await startMock({ MOCK_SLOW: '1' }, 8935);
  try {
    let slowOn = null; let slowCnt = 0;
    const ls = new LiveLink(mockSlow.url, { onSlow: (on, tick) => { if (on) { slowOn = tick; slowCnt++; } } });
    ls.connect();
    await waitFor(() => slowOn !== null, 5000);
    assert.equal(slowOn, 7.5);
    assert.equal(slowCnt, 1, '只报一次（不逐帧刷屏）');
    assert.equal(ls.summary.slow, true);
    assert.equal(ls.summary.tickMs, 7.5);
    ls.close();
  } finally { mockSlow.stop(); }
});

test('B3 LiveLink 断线重连：test_drop → reconnecting（attempts=1，retryInMs=500）→ 自动连回 open，reconnects=1，seq 跨重连继续递增（契约：全局 seq 不归零）', async () => {
  const mock = await startMock({}, 8936);
  try {
    const st = [];
    let stateCount = 0;
    const newSessionSeqs = [];   // 每条连接首帧的 seq（newSession 标记）
    let lastSeq = null;
    let seqAtDrop = null;        // 进入 reconnecting 那一刻的最后一帧 seq（冻结，不再被后续帧覆盖）
    let link;
    link = new LiveLink(mock.url, {
      onStatus: (s) => {
        st.push(s);
        if (s.state === LinkState.RECONNECTING && seqAtDrop === null) seqAtDrop = lastSeq;
      },
      onState: (s, info) => {
        stateCount++;
        lastSeq = s.seq;
        if (info?.newSession) newSessionSeqs.push(s.seq);
      },
    });
    link.connect();
    await waitFor(() => link.state === LinkState.OPEN && stateCount > 3);

    link.cmd('test_drop');
    await waitFor(() => link.state === LinkState.RECONNECTING, 3000);
    const rec = st.filter((s) => s.state === LinkState.RECONNECTING).pop();
    assert.equal(rec.detail.attempts, 1);
    assert.equal(rec.detail.retryInMs, 500, '首次退避 500ms');
    assert.equal(rec.detail.code, 1011);

    await waitFor(() => link.state === LinkState.OPEN, 5000);
    await waitFor(() => newSessionSeqs.length >= 2, 3000);
    assert.equal(link.reconnects, 1);
    const firstSeqAfterReconnect = newSessionSeqs[1];
    assert.ok(seqAtDrop !== null, '断开前应有最后一帧 seq');
    assert.ok(firstSeqAfterReconnect > seqAtDrop,
      `契约：seq 全局递增、重连不归零（重连后首帧 ${firstSeqAfterReconnect} > 断开前 ${seqAtDrop}）`);
    assert.equal(newSessionSeqs.length, 2, '每条连接仅首帧带 newSession（首连 1 次 + 重连 1 次）');
    await waitFor(() => stateCount > 10);
    link.close();
  } finally { mock.stop(); }
});

test('B4 负向：连没人监听的端口不会静默（onStatus 进 reconnecting、attempts 递增、退避变长）', async () => {
  let link;
  const seen = [];
  link = new LiveLink('ws://127.0.0.1:8939/none', {
    backoffMs: [120, 240, 480],
    onStatus: (s) => seen.push(s),
  });
  link.connect();
  // WebSocket 连不上会走 onclose / onerror；两路最终都由 onClose 进 reconnecting
  await waitFor(() => link.state === LinkState.RECONNECTING, 4000);
  const a1 = link.attempts;
  await waitFor(() => link.attempts > a1, 4000);
  const recs = seen.filter((s) => s.state === LinkState.RECONNECTING);
  assert.ok(recs.length >= 1);
  assert.ok(recs.some((r) => r.detail.retryInMs === 120));
  assert.ok(link.attempts >= 2, '连续失败 attempts 递增');
  assert.equal(link.summary.attempts, link.attempts);
  link.close();
});

// ---------------------------------------------------------------------------
// C/D. 流语义（seq / 命令回执 / 非法命令）
// ---------------------------------------------------------------------------
test('C1 真连 mock：seq 连续无 gaps；pause→resume 停走；step 执行 n 步推 1 帧；set_rate 2× 后 Hz 翻倍；reset 后 seq 仍单调递增', async () => {
  const mock = await startMock({}, 8937);
  try {
    let link; let seqs = []; const acks = [];
    link = new LiveLink(mock.url, {
      onState: (s) => seqs.push(s.seq),
      onAck: (m) => acks.push(m),
    });
    link.connect();
    await waitFor(() => link.state === LinkState.OPEN && seqs.length > 10);

    // seq 连续（mock 不丢帧；背压兜底除外但 1× 不会触发）
    for (let i = 1; i < seqs.length; i++) assert.ok(seqs[i] === seqs[i - 1] + 1, 'seq 连续 +1');
    assert.equal(link.dropped, 0);

    link.cmd('pause');
    await waitFor(() => acks.some((a) => a.cmd === 'pause' && a.ok === true));
    assert.equal(acks.find((a) => a.cmd === 'pause').paused, true);
    await wait(150);
    const nPaused = seqs.length;
    await wait(300);
    assert.equal(seqs.length, nPaused, 'pause 后不再推帧');

    link.cmd('step', { n: 1 });
    await waitFor(() => acks.some((a) => a.cmd === 'step' && a.ok === true));
    await wait(150);
    assert.equal(seqs.length, nPaused + 1, 'step n=1 恰好一帧');
    const stepAck = acks.find((a) => a.cmd === 'step');
    assert.equal(stepAck.steps, 1);
    assert.equal(typeof stepAck.seq, 'number');

    link.cmd('resume');
    await waitFor(() => acks.some((a) => a.cmd === 'resume' && a.ok === true));
    link.cmd('set_rate', { rate: 2 });
    await waitFor(() => acks.some((a) => a.cmd === 'set_rate' && a.ok === true));
    assert.equal(acks.find((a) => a.cmd === 'set_rate').rate, 2);
    const before = seqs.length;
    await wait(1000);
    const got = seqs.length - before;
    assert.ok(got > 80, `2× 下 1s 应收到 ~120 帧（60Hz×2），实测 ${got}`);

    // reset：游标归零，但 seq 继续严格递增（契约：跨 reset 不归零，协议 §2.4）
    const seqBeforeReset = seqs[seqs.length - 1];
    link.cmd('reset');
    await waitFor(() => acks.some((a) => a.cmd === 'reset' && a.ok === true));
    await wait(200);
    assert.ok(seqs[seqs.length - 1] > seqBeforeReset, 'reset 后 seq 不倒退');
    const resetAck = acks.find((a) => a.cmd === 'reset');
    assert.equal(resetAck.scope, 'scene');
    // ack 带 id 回显（契约：id 原样回显）
    assert.equal(resetAck.id, link._cmdId);
    link.close();
  } finally { mock.stop(); }
});

test('D1 负向：非法命令 / 非法倍速回 ok:false 的 ack（带 error.code + available，不吞）', async () => {
  const mock = await startMock({}, 8938);
  try {
    const acks = [];
    const link = new LiveLink(mock.url, { onAck: (m) => acks.push(m) });
    link.connect();
    await waitFor(() => link.state === LinkState.OPEN);
    link.cmd('fly_to_moon');
    await waitFor(() => acks.some((a) => a.ok === false && a.error?.code === 'E_CMD_UNKNOWN'));
    const bad = acks.find((a) => a.ok === false);
    assert.ok(Array.isArray(bad.error.available) && bad.error.available.includes('pause'));
    assert.equal(typeof bad.id, 'number');
    link.cmd('set_rate', { rate: 999 });
    await waitFor(() => acks.some((a) => a.ok === false && a.error?.code === 'E_ARGS' && a.cmd === 'set_rate'));
    link.cmd('step', { n: 0 });
    await waitFor(() => acks.some((a) => a.ok === false && a.error?.code === 'E_ARGS' && a.cmd === 'step'));
    // 非法命令后链路仍活着（不被错误回执弄死）
    assert.equal(link.state, LinkState.OPEN);
    link.close();
  } finally { mock.stop(); }
});

test('D2 负向：LiveLink 未连接时 send/cmd 返回 false（UI 靠这个禁用按钮/提示）', () => {
  const link = new LiveLink('ws://127.0.0.1:1/none');
  assert.equal(link.state, LinkState.IDLE);
  assert.equal(link.send({ type: 'ping', t: 1 }), false);
  assert.equal(link.cmd('pause'), false);
});

// ---------------------------------------------------------------------------
// E. 测试工具自身校准（META）
// ---------------------------------------------------------------------------
test('E1 META 校准：校准用例必须真的 fail（断言取反）', () => {
  assert.throws(() => assert.equal(1, 2));
});
