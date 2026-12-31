// ============================================================================
// 实时交互 alpha · 真机校验（playwright-core + 本机 Edge 无头）
//
// 不用先起任何服务：脚本自己起 serve.mjs（随机端口）+ 两个 mock WS（默认 / 慢于实时）。
//   node spike/demo/verify_live.mjs
//   REAL_WS=ws://127.0.0.1:8675/ws node spike/demo/verify_live.mjs   # 额外对艾皮安真服务跑一遍
// 产物：results/live_report.json + results/shots/live-*.png
//
// 断言的是「实时交互真的能用」——不是「页面能打开」：
//   A. 连接态 UI：connecting → open；徽标文案/配色；连接遮罩消失；未连接时控制按钮禁用（负向）
//   B. 指标：RTT>0（心跳 cmd status 的 ack 算出来的）、下行 Hz>0、tick 有读数
//   C. 控制面板真点：⏸ 暂停（停推帧 + 按钮文案变「▶ 继续」）→ 单步（恰好 +1 帧）→ ▶ 继续（复流）
//      → 倍速 2×（ack rate=2，下行 Hz 上升）→ ⏮ 重置（ack scope=scene、sim_time 回 0、seq 不归零）
//   D. 断线重连：test_drop（mock 专有）→ 徽标进 reconnecting + 红条 + 按钮禁用 → 自动连回 open
//      → 画面继续更新（states 继续增长）、重连计数 1、遮罩不在、无 E_SEQ_MONO 报错
//   E. 慢于实时：MOCK_SLOW=1（engine_tick_ms=7.5 > 名义 5ms）→ 黄条出现 + 状态条「慢于实时 是」
//   F. 负向：连不上的地址 → 不伪装成已连接（徽标非 open、按钮仍禁用、重连红条在）
//   G. 全程无未捕获 JS 异常、协议 errors 为空
// ============================================================================
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  ({ chromium } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core')));
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, 'results');
const SHOTS = path.join(OUT, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });
const MOCK = path.join(HERE, 'live', 'mock_ws_server.mjs');
const SERVE = path.join(HERE, 'serve.mjs');
const REAL_WS = process.env.REAL_WS || '';

const checks = [];
function check(name, pass, detail) { checks.push({ name, pass: !!pass, detail }); }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- 起服务 ----------
let _seq = 0;
const basePort = 16000 + (process.pid % 3000) * 3;
const nextPort = () => basePort + (_seq++);

const procs = [];
function spawnNode(script, env, tag, argv = []) {
  const p = spawn(process.execPath, [script, ...argv], { env: { ...process.env, ...env }, stdio: ['ignore', 'pipe', 'pipe'] });
  p._out = '';
  p.stdout.on('data', (d) => { p._out += d.toString(); });
  p.stderr.on('data', (d) => { p._out += d.toString(); });
  procs.push(p);
  return p;
}

async function isHealthUp(port) {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/health`);
    if (!r.ok) return false;
    const j = await r.json();
    return j.ok === true;
  } catch { return false; }
}

async function waitHttp(url, ok, ms = 15000) {
  const t0 = Date.now();
  for (;;) {
    try { const r = await fetch(url); if (r.ok) { const j = await r.json(); if (!ok || ok(j)) return j; } } catch { /* 还没起 */ }
    if (Date.now() - t0 > ms) throw new Error(`服务未就绪：${url}`);
    await wait(120);
  }
}

/** 起一个 mock WS，必须由「我起的那个子进程」应答（/health.pid === proc.pid） */
async function startMock(env = {}) {
  const port = nextPort();
  const proc = spawnNode(MOCK, { MOCK_PORT: String(port), ...env }, 'mock');
  const h = await waitHttp(`http://127.0.0.1:${port}/health`, (j) => j.pid === proc.pid, 10000);
  return { url: `ws://127.0.0.1:${port}/ws`, port, health: h, proc };
}

const results = { mode: 'live_alpha_verify', generated_at: new Date().toISOString(), runs: [] };

let browser;
try {
  const servePort = nextPort();
  const serve = spawnNode(SERVE, { PORT: String(servePort) }, 'serve');
  const pf = await waitHttp(`http://127.0.0.1:${servePort}/api/preflight`, null, 15000);
  if (!pf.glb?.ok) throw new Error('GLB 未就绪，先跑资产管线或用 DEMO_GLB_DIR 指定：' + JSON.stringify(pf.glb));
  const BASE = `http://127.0.0.1:${servePort}`;

  browser = await chromium.launch({
    executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
    args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
  });

  const openPage = async (wsUrl) => {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const consoleErrors = [];
    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
    page.on('pageerror', (e) => consoleErrors.push('PAGEERROR: ' + e.message));
    await page.goto(`${BASE}/live.html?ws=${encodeURIComponent(wsUrl)}`, { waitUntil: 'load' });
    return { page, consoleErrors };
  };
  const snap = (page) => page.evaluate(() => {
    const D = window.__live;
    const T = (s) => document.querySelector(s)?.textContent;
    return {
      loaded: D.loaded, sceneReady: D.sceneReady, states: D.states, errors: D.errors,
      connErrors: D.connErrors.length, warnings: D.warnings.length,
      status: D.status?.state, statusLog: D.statusLog, acks: D.acks.slice(-8), cmdErrors: D.cmdErrors,
      hasScene: !!D.scene, bodies: D.scene?.bodies?.length ?? null, rev: D.scene?.revision ?? null,
      connText: T('#connText'), connClass: document.querySelector('#connBadge')?.className,
      pauseShown: document.querySelector('#pauseMask')?.classList.contains('show') ?? null,
      pauseTxt: T('#pauseResume'),
      rtt: T('#stRtt'), hz: T('#stHz'), tick: T('#stTick'), seq: T('#stSeq'), seqStep: T('#stSeqStep'),
      slow: T('#stSlow'), slowBar: document.querySelector('#slowBar')?.classList.contains('show'),
      dropBar: document.querySelector('#dropBar')?.classList.contains('show'),
      dropTxt: T('#dropTxt'), maskHidden: document.querySelector('#connMask')?.hidden,
      errShown: document.querySelector('#errBox')?.classList.contains('show'),
      errText: T('#errBox'), logLines: [...document.querySelectorAll('#logPanel .lg')].map((e) => e.textContent).slice(0, 10),
      btnPlay: { txt: T('#btnPlay'), disabled: document.querySelector('#btnPlay')?.disabled },
      btnStepDisabled: document.querySelector('#btnStep')?.disabled,
      btnResetDisabled: document.querySelector('#btnReset')?.disabled,
      rateDisabled: document.querySelector('#rate')?.disabled,
      ctlHint: T('#ctlHint'), clk: T('#clkNow'), fps: T('#stFps'), att: T('#stAtt'),
      reconnects: D.link?.reconnects ?? null,
    };
  });
  const waitOpen = (page, ms = 20000) => page.waitForFunction(
    () => window.__live?.status?.state === 'open' && window.__live.sceneReady === true, null, { timeout: ms })
    .catch(() => {});

  // =========================================================================
  // 主场景：mock WS（默认 60 帧/墙秒）
  // =========================================================================
  const mock = await startMock({});
  {
    const { page, consoleErrors } = await openPage(mock.url);

    // 连接前（第一刻）：按钮必须禁用（负向）——在 open 之前采样
    const early = await page.evaluate(() => ({
      disabled: document.querySelector('#btnPlay').disabled,
      status: window.__live?.status?.state ?? null,
    })).catch(() => null);
    check('连接建立前控制按钮为禁用（负向：不允许对未连接状态发命令）',
      early && (early.disabled === true || early.status === 'open'),
      early);

    await waitOpen(page);
    await wait(1600);
    const s1 = await snap(page);

    check('连接态：徽标「已连接（实时）」+ 状态 open + 连接遮罩消失',
      s1.status === 'open' && /已连接/.test(s1.connText) && s1.connClass === 'st-open' && s1.maskHidden === true,
      { status: s1.status, connText: s1.connText, connClass: s1.connClass, maskHidden: s1.maskHidden, log: s1.statusLog });
    check('连接态迁移序：idle → connecting → open（先「连接中」再「已连接」，不是一步到位）',
      s1.statusLog.indexOf('connecting') >= 0
      && s1.statusLog.indexOf('connecting') < s1.statusLog.indexOf('open'),
      s1.statusLog);
    check('scene 到达并构建：11 body / revision≥1 / 无协议错',
      s1.hasScene && s1.bodies === 11 && s1.rev >= 1 && s1.errors.length === 0,
      { bodies: s1.bodies, rev: s1.rev, errors: s1.errors });
    check('state 在流：states 持续增长且 engine_tick_ms 有读数',
      s1.states > 20 && s1.tick !== '–' && !Number.isNaN(Number(s1.tick)),
      { states: s1.states, tick: s1.tick });
    check('RTT 有读数（心跳 = cmd status + ack id 回显算出）', Number(s1.rtt) >= 0 && s1.rtt !== '–', { rtt: s1.rtt });
    check('下行帧率有读数（≈60 帧/墙秒契约）', Number(s1.hz) > 20, { hz: s1.hz });
    check('已连接后 4 个控制元素解除禁用', !s1.btnPlay.disabled && !s1.btnStepDisabled && !s1.btnResetDisabled && !s1.rateDisabled,
      { btnPlay: s1.btnPlay.disabled, step: s1.btnStepDisabled, reset: s1.btnResetDisabled, rate: s1.rateDisabled });

    await page.screenshot({ path: path.join(SHOTS, 'live-01-connected.png') });

    // ---------- C1. ⏸ 暂停 ----------
    await page.click('#btnPlay');
    await page.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'pause' && a.ok === true), null, { timeout: 5000 }).catch(() => {});
    await wait(200);
    const p1 = await snap(page);
    const nPaused = p1.states;
    await wait(500);
    const p2 = await snap(page);
    check('⏸ 暂停：ack(paused:true) 到 + 按钮文案变「▶ 继续」+ 推帧停住（500ms 内 states 不增）',
      p1.acks.some((a) => a.cmd === 'pause' && a.ok === true && a.paused === true)
      && /继续/.test(p1.btnPlay.txt) && p2.states === nPaused,
      { pausedAck: p1.acks.find((a) => a.cmd === 'pause'), btnTxt: p1.btnPlay.txt, states: [nPaused, p2.states] });
    check('⏸ 暂停：视口浮层「▶ 已暂停，点击继续」出现（全局暂停残留防呆，老板演示踩坑实证）',
      p1.pauseShown === true && /已暂停/.test(p1.pauseTxt || ''),
      { pauseShown: p1.pauseShown, pauseTxt: p1.pauseTxt });

    // ---------- C2. 单步 ----------
    await page.click('#btnStep');
    await page.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'step' && a.ok === true), null, { timeout: 5000 }).catch(() => {});
    await wait(300);
    const st1 = await snap(page);
    const stepAck = st1.acks.find((a) => a.cmd === 'step');
    check('单步：ack(steps:1) 到，且恰好前进 1 帧（画面真的到位）',
      stepAck && stepAck.ok === true && stepAck.steps === 1 && st1.states === nPaused + 1,
      { stepAck, statesBefore: nPaused, statesAfter: st1.states });

    // ---------- C3. ▶ 继续 ----------
    await page.click('#btnPlay');
    await page.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'resume' && a.ok === true), null, { timeout: 5000 }).catch(() => {});
    await wait(600);
    const r1 = await snap(page);
    check('▶ 继续：ack(paused:false) 到，推帧恢复、按钮文案回「⏸ 暂停」',
      r1.acks.some((a) => a.cmd === 'resume' && a.ok === true && a.paused === false)
      && r1.states > st1.states && /暂停/.test(r1.btnPlay.txt),
      { resumeAck: r1.acks.find((a) => a.cmd === 'resume'), btnTxt: r1.btnPlay.txt, states: [st1.states, r1.states] });
    check('▶ 继续：浮层收起（paused=false 后不再挡视口）', r1.pauseShown === false, { pauseShown: r1.pauseShown });

    // ---------- C4. 倍速 2× ----------
    await page.selectOption('#rate', '2');
    await page.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'set_rate' && a.ok === true), null, { timeout: 5000 }).catch(() => {});
    await wait(1500);
    const rt = await snap(page);
    const rateAck = rt.acks.find((a) => a.cmd === 'set_rate');
    check('倍速：ack(rate:2) 到，且下行帧率随之上升（> 1× 时的 60）',
      rateAck && rateAck.ok === true && rateAck.rate === 2 && Number(rt.hz) > 80,
      { rateAck, hz: rt.hz });
    await page.selectOption('#rate', '1');
    await wait(400);

    // ---------- C5. ⏮ 重置 ----------
    const beforeReset = await snap(page);
    await page.click('#btnReset');
    await page.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'reset' && a.ok === true), null, { timeout: 5000 }).catch(() => {});
    await wait(500);
    const rs = await snap(page);
    const resetAck = rs.acks.find((a) => a.cmd === 'reset');
    check('⏮ 重置：ack(scope:scene, sim_time:0) 到 + sim_time 回 0 + seq 仍单调递增不归零',
      resetAck && resetAck.ok === true && resetAck.scope === 'scene'
      && Number(rs.clk) < Number(beforeReset.clk) + 1 && Number(rs.seq) > Number(beforeReset.seq),
      { resetAck, clkBefore: beforeReset.clk, clkAfter: rs.clk, seqBefore: beforeReset.seq, seqAfter: rs.seq });
    check('核对 reset 后无 E_SEQ_MONO / 协议错（视口接受新回合）', rs.errors.length === 0,
      rs.errors.slice(0, 2));
    check('日志区有命令回执（ack 可见，含 id 回显）',
      rs.logLines.some((l) => /^ack · reset#\d+/.test(l)), rs.logLines.slice(0, 4));
    check('状态条有 seq 步长读数（live 语义：seq=物理步数，不是丢帧）',
      rs.seqStep !== '–' && Number(rs.seqStep) >= 1, { seqStep: rs.seqStep });

    // ---------- D. 断线重连（test_drop 是 mock 专有钩子） ----------
    const beforeDrop = await snap(page);
    await page.evaluate(() => window.__live.link.cmd('test_drop'));
    await page.waitForFunction(() => window.__live.status?.state === 'reconnecting', null, { timeout: 5000 }).catch(() => {});
    await wait(120);
    const d1 = await snap(page);
    check('断线：徽标进 reconnecting + 红条出现 + 按钮全部禁用（负向：断线时不能发命令）',
      d1.status === 'reconnecting' && /重连/.test(d1.connText) && d1.dropBar === true
      && d1.btnPlay.disabled && d1.btnStepDisabled && d1.btnResetDisabled && d1.rateDisabled,
      { status: d1.status, connText: d1.connText, dropBar: d1.dropBar, dropTxt: d1.dropTxt, disabled: d1.btnPlay.disabled });
    await page.screenshot({ path: path.join(SHOTS, 'live-02-reconnecting.png') });

    await waitOpen(page, 12000);
    await wait(900);
    const d2 = await snap(page);
    check('自动重连成功：回 open、画面继续更新（states 增长）、重连计数 1、遮罩不在',
      d2.status === 'open' && d2.maskHidden === true && d2.states > beforeDrop.states
      && d2.reconnects === 1 && d2.att === '1',
      { status: d2.status, states: [beforeDrop.states, d2.states], reconnects: d2.reconnects, att: d2.att, maskHidden: d2.maskHidden });
    check('重连后无 E_SEQ_MONO 报错（seq 跨重连仍递增，视口不拒绝）', d2.errors.length === 0, d2.errors.slice(0, 2));

    await page.screenshot({ path: path.join(SHOTS, 'live-03-reconnected.png') });

    // 全程无未捕获 JS 异常
    const uncaught = consoleErrors.filter((s) => /PAGEERROR/.test(s));
    check('全程无未捕获 JS 异常（pageerror = 0）', uncaught.length === 0, uncaught.slice(0, 3));

    results.runs.push({ name: 'mock', ws: mock.url, health: mock.health, snapshot: d2 });
    await page.close();
  }

  // =========================================================================
  // 慢于实时（MOCK_SLOW=1：engine_tick_ms=7.5 > 名义 5ms）
  // =========================================================================
  {
    const slow = await startMock({ MOCK_SLOW: '1' });
    const { page } = await openPage(slow.url);
    await waitOpen(page);
    await wait(1200);
    const s = await snap(page);
    check('慢于实时：黄条出现 + 状态条「慢于实时 是」（engine_tick_ms=7.5 > 5ms 连续 ≥5 帧）',
      s.slowBar === true && s.slow === '是', { slowBar: s.slowBar, slow: s.slow, tick: s.tick });
    await page.screenshot({ path: path.join(SHOTS, 'live-04-slow.png') });
    results.runs.push({ name: 'mock_slow', ws: slow.url, health: slow.health, slow: s.slow, slowBar: s.slowBar });
    await page.close();
  }

  // =========================================================================
  // F. 负向：连不上的地址 → 不伪装成已连接
  // =========================================================================
  {
    const deadPort = nextPort();
    const { page } = await openPage(`ws://127.0.0.1:${deadPort}/ws`);
    await page.waitForFunction(() => window.__live.status?.state === 'reconnecting', null, { timeout: 10000 }).catch(() => {});
    await wait(400);
    const f = await snap(page);
    check('负向：连不上时徽标是重连中（不是「已连接」）、按钮仍禁用、红条在',
      f.status === 'reconnecting' && !/已连接/.test(f.connText) && f.btnPlay.disabled === true && f.dropBar === true,
      { status: f.status, connText: f.connText, disabled: f.btnPlay.disabled, dropBar: f.dropBar });
    check('负向：连不上时控制命令发不出去（link.cmd 返回 false，不静默排队）',
      await page.evaluate(() => window.__live.link.cmd('pause') === false), null);
    results.runs.push({ name: 'mock_unreachable', status: f.status, connText: f.connText });
    await page.close();
  }

  // =========================================================================
  // G. V1 一条命令：serve.mjs --with-live 自己拉起 lulusim.live（真服务，非 mock）
  //    前置同 REAL_WS：这台机器要能 import lulusim（serve 自己探测解释器）
  // =========================================================================
  if (REAL_WS) {
    // 要验的 preset 名单（缺省三选；隔离环境缺 quad 时 VERIFY_PRESETS=so101,track 即回退两选）。
    // 断言不硬编码数量：注册表/选择器都按这份配置动态核对。
    const vPresets = (process.env.VERIFY_PRESETS || 'so101,track,quad')
      .split(',').map((s) => s.trim()).filter(Boolean);
    // 每个 preset 的画面预期（艾皮安答复的实况：track=b7 无几何；quad=机体+4 桨盘基本体有几何）
    const PRESET_EXPECT = {
      so101: { geom: 'pos' },                       // 机械臂：11 body / 53 geom
      track: { geom: 0, gray: 'gray' },             // SimpleCore 车：无可见几何 → 占位 + 灰度面板
      quad: { geom: 'pos' },                         // MuJoCo 真动力学四旋翼（承诺带可见 geom）
    };
    const livePort = nextPort();
    const presetPorts = vPresets.map(() => nextPort());  // 随机端口，不碰老板在用的 8675/8676
    const serveLive = spawnNode(SERVE, {
      PORT: String(livePort),
      LIVE_PRESETS: vPresets.map((p, i) => `${p}=${presetPorts[i]}`).join(','),
    }, 'serve-with-live', ['--with-live']);
    // serve 在 listen 前完成拉起/探测（python 进程冷启动 + import mujoco），给足余量
    const pf2 = await waitHttp(`http://127.0.0.1:${livePort}/api/preflight`, null, 90000).catch(() => null);
    let pres = null;
    try { pres = await (await fetch(`http://127.0.0.1:${livePort}/api/presets`)).json(); } catch { /* 起失败 */ }
    check(`一条命令 \`node serve.mjs --with-live\`：/api/presets 注册表 = 配置名单（${vPresets.join('/')}），全 running 且 by=serve`,
      !!pf2 && !!pres && pres.with_live === true
      && pres.presets.length === vPresets.length
      && vPresets.every((p) => pres.presets.some((x) => x.preset === p && x.running && x.by === 'serve'))
      && pres.failed.length === 0,
      { preflight: !!pf2, presets: pres?.presets, failed: pres?.failed, python: pres?.python });
    // 后端 presets 注册表透传（c7f25fb）：前端自动发现的数据源，quad 落地后此处应含第三项
    check('/api/presets 透传后端 /health.presets（注册表非前端硬编码，quad 自动可见）',
      Array.isArray(pres?.server_presets) && pres.server_presets.length >= vPresets.length
      && vPresets.every((p) => pres.server_presets.includes(p)),
      { server_presets: pres?.server_presets, configured: vPresets });
    if (pres?.presets?.length) {
      const BASE2 = `http://127.0.0.1:${livePort}`;
      const openPreset = async (preset) => {
        const p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
        const errs = [];
        p.on('pageerror', (e) => errs.push(String(e)));
        await p.goto(`${BASE2}/live.html?preset=${preset}`, { waitUntil: 'load' });
        await p.waitForFunction(() => window.__live?.link?.state === 'open', null, { timeout: 20000 }).catch(() => {});
        await wait(1500);
        return { page: p, errs };
      };
      const pages = [];
      for (let i = 0; i < vPresets.length; i++) {
        const preset = vPresets[i];
        const exp = PRESET_EXPECT[preset] ?? {};
        const { page, errs } = await openPreset(preset);
        await page.screenshot({ path: path.join(SHOTS, `live-0${6 + i}-preset-${preset}.png`) });
        const s = await page.evaluate(() => ({
          preset: window.__live.preset, geom: window.__live.visibleGeom,
          bodies: window.__live.scene?.bodies?.length, states: window.__live.states,
          errors: window.__live.errors,
          // 首帧时延单列（yan-api 建议：preset_scene 冷编译对 quad 可能明显；苏算子 RTF 分栏可套）
          firstSceneMs: window.__live.link?.firstSceneMs ?? null,
          firstStateMs: window.__live.link?.firstStateMs ?? null,
          noGeom: document.querySelector('#noGeomMask').classList.contains('show'),
          gray: document.querySelector('#grayPanel').classList.contains('show'),
          sensors: window.__live.lastSensors,
          opts: [...document.querySelectorAll('#presetSel option')].length,
        }));
        const parts = [];
        let ok = s.preset === preset && s.errors.length === 0 && errs.length === 0 && s.bodies >= 1;
        parts.push(`连上且 preset=${preset}、body≥1、0 协议错/0 pageerror`);
        if (exp.geom === 'pos') { ok = ok && s.geom > 0; parts.push('有可见几何正常渲染'); }
        if (exp.geom === 0) {
          ok = ok && s.geom === 0 && s.noGeom === true && s.gray === true
            && s.sensors?.key === exp.gray;
          parts.push(`无几何占位 + ${exp.gray} 传感器面板（b7 客户可见化）`);
        }
        check(`preset=${preset}（serve 自拉真后端）：${parts.join(' + ')}`,
          ok, { ...s, errs });
        check(`preset=${preset} 首帧时延有读数（open→scene / open→state，冷编译监控）`,
          typeof s.firstSceneMs === 'number' && s.firstSceneMs >= 0
          && typeof s.firstStateMs === 'number' && s.firstStateMs >= s.firstSceneMs,
          { firstSceneMs: s.firstSceneMs, firstStateMs: s.firstStateMs });
        pages.push({ page, preset, s });
      }
      // 选择器选项数 = 配置 preset 数（说明读的是 /api/presets 注册表而非写死）
      check('preset 选择器可读（选项来自 /api/presets，非硬编码）',
        pages.every(({ s }) => s.opts === vPresets.length),
        { opts: pages.map(({ s }) => s.opts), want: vPresets.length });
      for (const { page } of pages) await page.close();
    }
    // 收尾：/api/shutdown 要带走自己 spawn 的子进程（不留孤儿占端口）
    const ports = (pres?.presets ?? []).map((p) => p.port);
    await fetch(`http://127.0.0.1:${livePort}/api/shutdown`).catch(() => {});
    await wait(900);
    const orphan = [];
    for (const pp of ports) if (await isHealthUp(pp)) orphan.push(pp);
    check('收尾：serve 退出（/api/shutdown）带走自拉 lulusim.live，无孤儿占端口',
      orphan.length === 0, { ports, orphan });
    procs.splice(procs.indexOf(serveLive), 1);
    try { serveLive.kill(); } catch { /* 已退出 */ }
  }

  // =========================================================================
  // H. paused 防呆（老板演示踩坑实证，契约 v0.1.3 §5.1）：起服清暂停 + 页面浮层
  //    纯 mock，不依赖 REAL_WS —— MOCK_INIT_PAUSED=1 复刻「上一会话留下的暂停现场」
  // =========================================================================
  {
    // H1. 起服清暂停：serve --with-live 复用一个「初始即暂停」的 external 后端，
    //     起服须显式 resume 把它清成运行态（external 复用也清，开箱即动）
    const hMock = await startMock({ MOCK_INIT_PAUSED: '1' });
    check('前置：paused-mock 初始即暂停（/health.paused=true，模拟残留现场）',
      hMock.health.paused === true, { paused: hMock.health.paused });
    const hPort = nextPort();
    const serveH = spawnNode(SERVE, { PORT: String(hPort), LIVE_PRESETS: `so101=${hMock.port}` },
      'serve-bootresume', ['--with-live']);
    await waitHttp(`http://127.0.0.1:${hPort}/api/preflight`, null, 15000).catch(() => {});
    let presH = null;
    try { presH = await (await fetch(`http://127.0.0.1:${hPort}/api/presets`)).json(); } catch { /* 起失败 */ }
    const rec = presH?.resumed?.find((r) => r.port === hMock.port);
    check('起服清暂停：serve --with-live 对 external 在跑端口显式发 resume（/api/presets.resumed.ok=true）',
      presH?.with_live === true && rec?.ok === true,
      { resumed: presH?.resumed, by: presH?.presets?.find((p) => p.port === hMock.port)?.by });
    const hAfter = await fetch(`http://127.0.0.1:${hMock.port}/health`).then((r) => r.json()).catch(() => ({}));
    check('起服清暂停：后端被清成运行态（/health.paused true→false，§5.1 显式 resume 非服务端隐式）',
      hAfter.paused === false, { before: true, after: hAfter.paused });
    procs.splice(procs.indexOf(serveH), 1);
    try { serveH.kill(); } catch { /* 已退出 */ }
    try { hMock.proc.kill(); } catch { /* */ }
    procs.splice(procs.indexOf(hMock.proc), 1);

    // H2. 页面浮层：直连暂停态 mock（模拟老板新开会话撞残留暂停），OPEN 后靠心跳 status ack
    //     校准出 paused=true → 浮层弹出 → 点浮层发 resume → 收起 + 复流（服务端真值，非本地推断）
    const hMock2 = await startMock({ MOCK_INIT_PAUSED: '1' });
    const { page: hp1 } = await openPage(hMock2.url);
    await waitOpen(hp1);
    await hp1.waitForFunction(() => document.querySelector('#pauseMask')?.classList.contains('show'),
      null, { timeout: 6000 }).catch(() => {});
    const hp = await snap(hp1);
    check('页面浮层：连暂停态服务，OPEN 后靠心跳校准弹出「▶ 已暂停，点击继续」（不假定已连接=在跑）',
      hp.pauseShown === true && /已暂停/.test(hp.pauseTxt || '') && /继续/.test(hp.btnPlay.txt),
      { pauseShown: hp.pauseShown, pauseTxt: hp.pauseTxt, btnPlay: hp.btnPlay.txt });
    await hp1.screenshot({ path: path.join(SHOTS, 'live-09-paused-overlay.png') });
    const baseStates = hp.states;
    await hp1.click('#pauseResume');
    await hp1.waitForFunction(() => window.__live.acks.some((a) => a.cmd === 'resume' && a.ok === true),
      null, { timeout: 5000 }).catch(() => {});
    await wait(700);
    const hr = await snap(hp1);
    check('页面浮层：点「继续」发 resume，ack 回来浮层收起 + 推帧恢复（服务端真值驱动）',
      hr.pauseShown === false && hr.acks.some((a) => a.cmd === 'resume' && a.ok === true) && hr.states > baseStates,
      { pauseShown: hr.pauseShown, states: [baseStates, hr.states] });
    await hp1.close();
    try { hMock2.proc.kill(); } catch { /* */ }
    procs.splice(procs.indexOf(hMock2.proc), 1);

    // H3. tag 复核发现的客户坑回归：LULUSIM_DIR 指向不存在的目录（纯 pip 客户没有相邻源码
    //     布局）→ 探测必须回退本仓库根而不是 ENOENT 崩，且错误文案如实显示回退后的探测路径
    const ePort = nextPort();
    const serveE = spawnNode(SERVE, {
      PORT: String(ePort),
      LULUSIM_DIR: path.resolve(HERE, '__no_such_lulusim_dir__'),
      LIVE_PRESETS: `so101=${nextPort()}`,
    }, 'serve-bad-lulusim-dir', ['--with-live']);
    const pfE = await waitHttp(`http://127.0.0.1:${ePort}/api/preflight`, null, 20000).catch(() => null);
    let presE = null;
    try { presE = await (await fetch(`http://127.0.0.1:${ePort}/api/presets`)).json(); } catch { /* 崩了 */ }
    const whyE = presE?.failed?.[0]?.why ?? '';
    check('客户坑回归：LULUSIM_DIR 不存在不 ENOENT 崩（回退本仓库根继续探测，serve 照常可服务）',
      !!pfE && !!presE && presE.with_live === true,
      { preflight: !!pfE, presets: !!presE });
    check('客户坑回归：探测失败文案如实标「已回退本仓库根」并给 LULUSIM_PYTHON 设法（客户可读）',
      presE ? (presE.failed.length === 0 || /回退本仓库根/.test(whyE)) : false,
      { failed: presE?.failed });
    procs.splice(procs.indexOf(serveE), 1);
    try { serveE.kill(); } catch { /* 已退出 */ }
  }

  // =========================================================================
  // 可选：对艾皮安真服务（lulusim.live）跑一遍同一页
  // =========================================================================
  if (REAL_WS) {
    const { page } = await openPage(REAL_WS);
    const ok = await waitOpen(page, 20000).then(() => true).catch(() => false);
    const opened = await page.evaluate(() => window.__live.status?.state);
    if (opened === 'open') {
      await wait(1600);
      const a = await snap(page);
      await page.click('#btnPlay');
      await page.waitForFunction(() => window.__live.acks.some((x) => x.cmd === 'pause'), null, { timeout: 5000 }).catch(() => {});
      await wait(300);
      const b = await snap(page);
      const n0 = b.states;
      await wait(450);
      const c = await snap(page);
      await page.click('#btnStep');
      await page.waitForFunction(() => window.__live.acks.some((x) => x.cmd === 'step'), null, { timeout: 5000 }).catch(() => {});
      await wait(300);
      const d = await snap(page);
      await page.click('#btnPlay');   // resume
      await wait(500);
      const e = await snap(page);
      await page.screenshot({ path: path.join(SHOTS, 'live-05-real-service.png') });

      check(`真服务 ${REAL_WS}：连上 open、scene 11 body、无协议错`,
        a.status === 'open' && a.bodies === 11 && a.errors.length === 0,
        { status: a.status, bodies: a.bodies, errors: a.errors });
      check(`真服务：RTT/Hz/tick 有读数（心跳改 cmd status 后 RTT 不再为 –）`,
        a.rtt !== '–' && Number(a.hz) > 20 && a.tick !== '–', { rtt: a.rtt, hz: a.hz, tick: a.tick });
      check('真服务：⏸ 暂停生效（停推帧）+ 单步 +1 帧 + ▶ 继续复流',
        b.acks.some((x) => x.cmd === 'pause' && x.ok === true) && c.states === n0
        && d.acks.some((x) => x.cmd === 'step' && x.ok === true) && d.states === n0 + 1 && e.states > d.states,
        { paused: [n0, c.states], stepped: d.states, resumed: e.states, acks: d.acks.map((x) => x.cmd) });
      results.runs.push({ name: 'real_lulusim_live', ws: REAL_WS, snapshot: e });
    } else {
      check(`真服务 ${REAL_WS} 可连`, false, { status: opened });
    }
    await page.close();
  }
} finally {
  if (browser) await browser.close().catch(() => {});
  for (const p of procs) { try { p.kill(); } catch { /* */ } }
}

const failed = checks.filter((c) => !c.pass);
const report = { ...results, summary: { total: checks.length, pass: checks.length - failed.length, fail: failed.length }, checks };
fs.writeFileSync(path.join(OUT, 'live_report.json'), JSON.stringify(report, null, 1), 'utf8');

for (const c of checks) console.log(`${c.pass ? 'PASS' : 'FAIL'} | ${c.name}${c.pass ? '' : ' | ' + JSON.stringify(c.detail)}`);
console.log(`\n${failed.length === 0 ? '全部 PASS' : failed.length + ' 项 FAIL'}（${checks.length} 项）`);
console.log('结果写入 ' + path.join(OUT, 'live_report.json'));
process.exit(failed.length === 0 ? 0 : 1);
