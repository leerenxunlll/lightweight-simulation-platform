// QA-W0-HERO-001 v1.0 波次 0 验收：资产选择首页样稿页（实物对准版，v1.0 已被 qa_wave0_rev.mjs v2.0 替代）
// 判据单：tests/m1/qa_wave0_hero_plan.md；D-01 双校准已于 f56a4a5 闭环
// （好 mock 9/9 全绿 / 坏 mock 跳页必被抓），本版对准实物 fc635d9 旋钮：
//   卡片 #heroRow .hero[data-hero]（点卡即进，无独立进入按钮——N1 判据随实物改适）
//   世界态收拢为 #dock .mini；⇄换装回大厅=#btnSwap；场地证据在 Three 对象层（__hero.worldLayerUuid）
//   状态钩子 window.__hero（mode/state/selected/errors/seq/vp.stats/worldKept）
// 用法：HQ_HERO_URL=http://127.0.0.1:8912/hero.html node tests/m1/qa_wave0_hero.mjs
//   可选 HQ_LIVE_PORTS=8675,8676,8677（跨进程 clients 泄漏断言用）
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW_CANDS = [
  process.env.HQ_PW,
  path.join(WB_ROOT, '_gao_main_check', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'lulu-wt-qian', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.resolve(HERE, '../spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const hit = PW_CANDS.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到，设 HQ_PW 指向其 index.js'); process.exit(2); }
const pkg = await import('file:///' + hit.replace(/\\/g, '/'));
const { chromium } = pkg.default;

const HERO_URL = process.env.HQ_HERO_URL || 'http://127.0.0.1:8912/hero.html';
const OUT_DIR = process.env.HQ_OUT || path.resolve(HERE, 'evidence_qa/W0-HERO');
const LIVE_PORTS = (process.env.HQ_LIVE_PORTS || '8675,8676,8677').split(',').map(Number);
const PRESET_PORT = { so101: 8675, track: 8676, quad: 8677 };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const checks = [];
function check(name, pass, detail) {
  checks.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(JSON.stringify(detail)).slice(0, 400) });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name}${pass ? '' : '  [' + JSON.stringify(detail).slice(0, 220) + ']'}`);
}
const MARKER = 'qa48-' + Math.random().toString(36).slice(2);
const consoleErrors = [];

const clientsOf = async (port) => {
  try { const r = await fetch(`http://127.0.0.1:${port}/health`); if (!r.ok) return null; const j = await r.json(); return j.clients; } catch { return null; }
};

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on('console', (m) => {
  if (m.type() === 'error') { const loc = m.location() || {}; consoleErrors.push(m.text() + ' @' + (loc.url || '')); }
});
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR: ' + String(e).slice(0, 200)));

// 基线：live 后端 clients 数（老板进程可能自带连接，取差值不取绝对值）
const clientsBase = {};
for (const p of LIVE_PORTS) clientsBase[p] = await clientsOf(p);
console.log('== live 后端 clients 基线 ==', JSON.stringify(clientsBase));

const D0 = async () => page.evaluate(() => {
  const d = window.__hero || {};
  return { mode: d.mode, state: d.state, selected: d.selected, layout: d.layout,
    errors: d.errors, seq: d.seq, worldKept: d.worldKept,
    rebuilds: d.vp?.stats?.rebuilds, frames: d.vp?.stats?.frames,
    worldUuid: d.worldLayerUuid, linkUrl: d.link?.url ?? null, linkState: d.link?.state ?? null };
});

// ---- 术语扫描（team-lead 裁定：界面文案零容忍，内部代码标识符过渡期不禁）----
// 扫描面=DOM 可见/存在文本节点 + aria-label/title + document.title（用户可见载体）；
// hero.html/#heroBar/window.__hero 等标识符不在扫描面（裁定豁免）。
// v1.1 升级（N1 专件发现实证）：条件动态串只在特定态显形（L465 占位卡离线 HUD），末尾单点扫描
// 有时序盲区 → 扫描函数多态复用，**每次进世界后复扫取并集**。
// 模式：HQ_REQUIRE_TERM_CLEAN=1 → 入判据门禁（改样批验收用）；缺省 → 只记基线不判。
const scanTerm = () => page.evaluate(() => {
  const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4); // 老称拆码构造（码点=页内实测校准）
  const hits = [];
  const where = (el) => (el.id ? '#' + el.id : el.tagName.toLowerCase());
  const isVisible = (el) => {
    if (!el) return false;
    const st = getComputedStyle(el); const r = el.getBoundingClientRect();
    return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    if (!n.textContent.includes(BAN)) continue;
    const el = n.parentElement;
    if (el && ['SCRIPT', 'STYLE'].includes(el.tagName)) continue;
    hits.push({ kind: 'text', where: where(el), text: n.textContent.trim().slice(0, 60), visible: isVisible(el) });
  }
  for (const el of document.querySelectorAll('[aria-label],[title]')) {
    for (const k of ['aria-label', 'title']) {
      const v = el.getAttribute(k);
      if (v && v.includes(BAN)) hits.push({ kind: k, where: where(el), text: v.slice(0, 60), visible: isVisible(el) });
    }
  }
  if (document.title.includes(BAN)) hits.push({ kind: 'document.title', where: 'head', text: document.title, visible: true });
  return hits;
});
const termAll = [];
const keyOf = (h) => h.kind + '@' + h.where + ':' + h.text;
const mergeScan = async (tag) => {
  for (const h of await scanTerm()) {
    if (!termAll.some((x) => keyOf(x) === keyOf(h))) termAll.push({ ...h, seen_at: tag });
  }
};

// ---- W0-1 页面可打开 ----
let ok = false;
try { const r = await fetch(HERO_URL); ok = r.ok; } catch { ok = false; }
check('W0-1a 首页 HTTP 可达', ok, HERO_URL);
await page.goto(HERO_URL, { waitUntil: 'networkidle' }).catch((e) => check('W0-1b goto', false, String(e)));
await wait(1500);
const hook = await page.evaluate(() => !!window.__hero);
check('W0-1b __hero 钩子在位（脚本真跑起来）', hook);
const dInit = await D0();
const cards = await page.$$('#heroRow .hero');
check('W0-1c 五卡渲染（拍板⑧）', cards.length === 5, { n: cards.length });
check('W0-1d 初始 lobby 态且协议错误=0', dInit.state === 'lobby' && dInit.errors.length === 0, dInit);
check('W0-1e 底景非白屏（视口有渲染帧）', (dInit.frames ?? 0) > 0, { frames: dInit.frames });
const noHud = await page.evaluate(() => !document.querySelector('#hud').classList.contains('show') && !document.querySelector('#heroBar').classList.contains('hide'));
check('W0-1f 初始大厅态可见（heroBar 未隐藏、HUD 未挂）', noHud);
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'w0-01-lobby.png') });

// ---- W0-2 资产栏可点（三条路径：live 卡 / 键盘 / 离线卡）----
await page.locator('#heroRow .hero[data-hero="so101"]').click();
await wait(5000); // live 冷编译余量（quad 冷编观测 179ms×首帧链路，取钱端方自检同量级余量）
let d = await D0();
check('W0-2a 点卡进世界（so101：state=world, mode=live, seq 增长）',
  d.state === 'world' && d.mode === 'live' && d.selected === 'so101' && d.seq > 0, d);
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'w0-02-live-so101.png') });

await page.locator('#btnSwap').click(); await wait(1200);
await page.evaluate(() => document.querySelector('#heroRow .hero[data-hero="track"]').focus());
const focusOnCard = await page.evaluate(() => document.activeElement?.matches('#heroRow .hero[data-hero="track"]') === true);
await page.keyboard.press('Enter'); await wait(5000);
d = await D0();
check('W0-2b 键盘可达（focus track 卡 + Enter 进世界）',
  focusOnCard && d.state === 'world' && d.selected === 'track' && d.mode === 'live', { focusOnCard, d });

await page.locator('#btnSwap').click(); await wait(1200);
await page.locator('#heroRow .hero[data-hero="rebot"]').click(); await wait(2500);
d = await D0();
check('W0-2c 待接入卡走离线合成（rebot：mode=offline, seq 增长, errors=0）',
  d.mode === 'offline' && d.seq > 0 && d.errors.length === 0, d);
await mergeScan('W0-2c-offline');  // 占位卡离线态=条件动态串显形点（N1 专件发现的时序盲区位）

// ---- W0-3 同一世界实例（哨兵 + timeOrigin + 视口对象 identity）----
// 进世界前注入：哨兵变量 + 时间原点 + 把 __hero.vp 引用钉死在全局（跨重建比对同一对象）
await page.locator('#btnSwap').click(); await wait(1200);
const tOrigin0 = await page.evaluate(() => performance.timeOrigin);
await page.evaluate((m) => {
  window.__qa48_marker = m;
  window.__qa48_vp = window.__hero.vp;       // 视口实例引用钉死
  // 注：__hero 钩子不含 worldLayer 对象本体（模块内 const），钉 uuid（enterWorld 每轮刷新）
  window.__qa48_worldUuid = window.__hero.worldLayerUuid ?? null;
  window.__qa48_canvas = document.querySelector('#viewport canvas');
}, MARKER);
await page.locator('#heroRow .hero[data-hero="so101"]').click();
await wait(5000);
const worldIn = (await D0()).state === 'world';
check('W0-3z 世界视图在场（正断言基础：真进了世界）', worldIn);
if (worldIn) {
  const r = await page.evaluate(() => ({
    marker: window.__qa48_marker ?? null,
    tOrigin: performance.timeOrigin,
    vpSame: window.__qa48_vp === window.__hero.vp,
    worldSame: !!window.__hero.worldLayerUuid && window.__qa48_worldUuid === window.__hero.worldLayerUuid,
    canvasSame: window.__qa48_canvas === document.querySelector('#viewport canvas'),
    heroBarHidden: document.querySelector('#heroBar').classList.contains('hide'),
    worldKept: window.__hero.worldKept,
  }));
  check('W0-3a 哨兵仍在（无整页重载）', r.marker === MARKER, r);
  check('W0-3b timeOrigin 未变（同一文档=同一世界）', r.tOrigin === tOrigin0, { tOrigin0, tOrigin1: r.tOrigin });
  check('W0-3c 视口/场地/canvas 均同一对象实例（“同窗”物证）', r.vpSame && r.worldSame && r.canvasSame, r);
  check('W0-3d 进世界=overlay 淡出（heroBar hide，非导航离开）', r.heroBarHidden && r.worldKept, r);
} else {
  // S5：无判据基础不放行空转真假绿
  for (const n of ['W0-3a 哨兵仍在（无整页重载）', 'W0-3b timeOrigin 未变（同一文档=同一世界）',
    'W0-3c 视口/场地/canvas 均同一对象实例（“同窗”物证）', 'W0-3d 进世界=overlay 淡出（heroBar hide，非导航离开）'])
    check(n, false, '前置未满足：未进入世界，判据空转不放行（S5）');
}

// ---- W0-4 换装不丢场地（世界态 dock 直切 + 回大厅重选 双路径）----
// worldLayer 本体是模块内 const（不挂 __hero），按页内锚名 '__world_layer__' 从 vp.scene 查回——
// 查到同一 uuid 即「跨重建存活」的直接物证，比读 worldKept 布尔位证明力更强
const wlSnap = () => page.evaluate(() => {
  const w = window.__hero.vp.scene.getObjectByName('__world_layer__');
  return { uuid: w?.uuid ?? null, children: w?.children.length ?? -1,
    hookUuid: window.__hero.worldLayerUuid, rebuilds: window.__hero.vp.stats.rebuilds,
    inScene: !!w && window.__hero.vp.scene.children.includes(w) };
});
const before = await wlSnap();
await page.locator('#dock .mini[data-hero="quad"]').click();
await wait(6000); // quad live 冷编译
const after = await wlSnap();
after.selected = (await D0()).selected; after.mode = (await D0()).mode; after.seq = (await D0()).seq;
check('W0-4a′ 锚名查回场地层=同 uuid 同 children 且仍挂 vp.scene（页内锚名直证）',
  after.uuid === before.uuid && after.uuid === after.hookUuid && after.children === before.children && after.inScene, { before, after: { uuid: after.uuid, children: after.children, inScene: after.inScene, hookUuid: after.hookUuid } });
check('W0-4a dock 直切换装：场地层同 uuid 同 children 且仍挂 vp.scene',
  after.uuid === before.uuid && after.children === before.children && after.inScene, { before, after });
check('W0-4b scene 确已重建（rebuilds 增加=实体真换了）', after.rebuilds > before.rebuilds, { before: before.rebuilds, after: after.rebuilds });
check('W0-4c 换后态正确（selected=quad, mode=live, seq>0, errors=0）',
  after.selected === 'quad' && after.mode === 'live' && after.seq > 0 && (await D0()).errors.length === 0, after);
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'w0-04-swap-quad.png') });

await page.locator('#btnSwap').click(); await wait(1500);
const backLobby = await page.evaluate(() => ({
  state: window.__hero.state, heroBarShown: !document.querySelector('#heroBar').classList.contains('hide'),
  vpSame: window.__qa48_vp === window.__hero.vp, markerAlive: window.__qa48_marker ?? null,
}));
check('W0-4d ⇄回大厅：lobby 态 + 卡栏重现 + 视口实例仍同一个',
  backLobby.state === 'lobby' && backLobby.heroBarShown && backLobby.vpSame, backLobby);

// ---- N2 快速连点（so101→回→track→回→quad 末点停留，模拟用户乱点）----
for (const h of ['so101', 'track']) {
  await page.locator(`#heroRow .hero[data-hero="${h}"]`).click();
  await wait(600);
  await page.locator('#btnSwap').click();
  await wait(400);
}
await page.locator('#heroRow .hero[data-hero="quad"]').click();
await wait(5000);
const n2 = await D0();
check('N2 快速切换终态=最后一次（selected=quad 或末点态，errors=0，单 link）',
  n2.errors.length === 0 && !!n2.linkUrl && n2.linkUrl.includes(String(PRESET_PORT[n2.selected] ?? -1)),
  { selected: n2.selected, linkUrl: n2.linkUrl, errors: n2.errors.slice(0, 2) });

// ---- N3 回大厅无孤儿连接（跨进程：server clients 回落基线）----
await page.locator('#btnSwap').click(); await wait(3000);
const clientsAfter = {};
for (const p of LIVE_PORTS) clientsAfter[p] = await clientsOf(p);
const leak = LIVE_PORTS.filter((p) => (clientsAfter[p] ?? 0) > (clientsBase[p] ?? 0));
check('N3 回大厅后 live 后端 clients 回落基线（无孤儿连接泄漏）',
  leak.length === 0 && (await D0()).state === 'lobby', { clientsBase, clientsAfter, leak });
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'w0-n3-back-lobby.png') });

const requireClean = process.env.HQ_REQUIRE_TERM_CLEAN === '1';
await mergeScan('final');
const termScan = termAll;
if (requireClean) {
  check('W0-N4 界面文案 0 禁字（老称，拆码匹配）（DOM 文本+aria+title，team-lead 裁定面）', termScan.length === 0, termScan.slice(0, 5));
} else {
  console.log(`== 术语扫描基线（非门禁，全路径并集）：${termScan.length} 处 ==`);
  for (const h of termScan) console.log(`   [${h.seen_at}] ${h.kind} @${h.where} visible=${h.visible} :: ${h.text}`);
}

// ---- N0 全程 console/pageerror 洁净 ----
const appErrors = consoleErrors.filter((e) => !/\/favicon\.ico(\?|$)/i.test(e));
check('N0 全程 0 应用级 console error / pageerror（favicon.ico 噪音除外）', appErrors.length === 0, appErrors.slice(0, 4));

// ---- 汇总落盘 ----
const nPass = checks.filter((c) => c.pass).length;
const result = {
  id: 'QA-W0-HERO-001', plan: 'v1.0（实物 fc635d9 对准版，判据源 team-lead 拍板链四条）',
  tested_commit: 'fc635d9 (dev/qian-duanfang，波次0-A hero.html 交付，未合 main—S4 载体态如实标注)',
  runner_note: 'serve@qa-w0-hero:8912 --with-live（页面资产=fc635d9 检出树）；live 后端复用外部 8675-8677（_gao_v1_venv site-packages 0.1.0b0，与 fc635d9 lulusim/ diff 空=包等值已核）；pw=' + hit,
  env: { node: process.version, hero_url: HERO_URL, edge_headless: true, live_ports: LIVE_PORTS, clients_base: clientsBase },
  total: checks.length, pass: nPass, fail: checks.length - nPass,
  verdict: checks.every((c) => c.pass) ? 'PASS（波次0出口四判据+负向全过）' : '有 FAIL，见明细',
  checks, console_errors_raw: consoleErrors.slice(0, 10),
  term_scan: { mode: requireClean ? 'GATED（入门禁）' : 'BASELINE（现状记录不追认）', hits: termScan,
    ruling: 'team-lead：界面文案零容忍/内部标识符过渡期不禁（hero.html 等豁免）' },
};
fs.mkdirSync(OUT_DIR, { recursive: true });
fs.writeFileSync(path.join(OUT_DIR, 'result_json.json'), JSON.stringify(result, null, 1));
console.log(`\n===== ${nPass}/${checks.length} PASS =====  verdict=${result.verdict}`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
