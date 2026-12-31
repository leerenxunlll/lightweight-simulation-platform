// QA-W0-HERO-001 v2.0 改样批验收执行器（对准 dev@bfa0727「环境编辑器」形态）
// 判据逻辑沿用 v1.0（许并版裁定：一条不少），路径断言按新形态重映射：
//   门厅撤销→打开即「已装起步机器人环境」：无 lobby 态、无 #btnSwap；
//   锚点迁移 #heroRow .hero→#assetRow .acard、#heroBar→#assetPanel、#wcHero→#wcEnt；
//   面板开合 #btnPanel(aria-pressed) 承接旧「收起/回到门厅」交互面；
//   W0-4d「换机器人」以「点卡装入 + 场地层同 uuid + link 单实例」等价语义断言（钱端方对齐案）。
// 双场景：--live（正常）与 --alldead（LIVE_PRESETS 死端口→off/pend 卡兜底=N1 归并口径）。
// 用法：node qa_wave0_rev.mjs --live      HQ_HERO_URL=…:8912/hero.html
//       node qa_wave0_rev.mjs --alldead   HQ_HERO_URL=…:8913/hero.html
// 门禁：HQ_REQUIRE_TERM_CLEAN=1 → N4 术语断言入判据（team-lead 裁定界面零容忍）。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW_CANDS = [
  process.env.HQ_PW,
  path.join(WB_ROOT, '_gao_main_check', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const hit = PW_CANDS.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到'); process.exit(2); }
const { chromium } = (await import('file:///' + hit.replace(/\\/g, '/'))).default;

const MODE = process.argv.includes('--alldead') ? 'alldead' : 'live';
const HERO_URL = process.env.HQ_HERO_URL
  || (MODE === 'live' ? 'http://127.0.0.1:8912/hero.html' : 'http://127.0.0.1:8913/hero.html');
const OUT_DIR = process.env.HQ_OUT || path.resolve(HERE, `evidence_qa/W0-REV-${MODE}`);
// 端口从 /api/presets 动态取（N3 隔离改造：可配自 spawn 干净后端，不硬编 8675-8677——
// 共享端口实测有外部噪声连接（老板 msedge/python 挂着 8676），归因不干净）
let LIVE_PORTS = [];
let PRESET_PORT = {};
try {
  const pj = await (await fetch(HERO_URL.replace(/hero\.html.*$/, '') + 'api/presets')).json();
  for (const p of pj.presets ?? []) { PRESET_PORT[p.preset] = p.port; if (p.running) LIVE_PORTS.push(p.port); }
} catch { /* alldead 场景取不到也无妨 */ }
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
function check(name, pass, detail) {
  checks.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(JSON.stringify(detail)).slice(0, 400) });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name}${pass ? '' : '  [' + JSON.stringify(detail).slice(0, 220) + ']'}`);
}
// BLOCKED 三态（队纪律：无有效阳性对照的负向断言记 BLOCKED 不记 PASS，也不误报产品缺陷）
function checkB(name, pass, blocked, detail) {
  const status = blocked ? 'BLOCKED' : (pass ? 'PASS' : 'FAIL');
  checks.push({ name, pass: status === 'PASS', blocked: !!blocked, detail: detail === undefined ? '' : String(JSON.stringify(detail)).slice(0, 400) });
  console.log(`${status} | ${name}${status === 'PASS' ? '' : '  [' + JSON.stringify(detail).slice(0, 220) + ']'}`);
}
const MARKER = 'qa48-' + Math.random().toString(36).slice(2);
const consoleErrors = [];
const clientsOf = async (port) => {
  try { const r = await fetch(`http://127.0.0.1:${port}/health`); if (!r.ok) return null; return (await r.json()).clients; } catch { return null; }
};
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on('console', (m) => { if (m.type() === 'error') { const l = m.location() || {}; consoleErrors.push(m.text() + ' @' + (l.url || '')); } });
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR: ' + String(e).slice(0, 200)));
const clientsBase = {}; for (const p of LIVE_PORTS) clientsBase[p] = await clientsOf(p);
const D0 = () => page.evaluate(() => {
  const d = window.__hero || {};
  return { mode: d.mode, state: d.state, selected: d.selected, panelOpen: d.panelOpen,
    errors: d.errors, seq: d.seq, worldKept: d.worldKept,
    rebuilds: d.vp?.stats?.rebuilds, frames: d.vp?.stats?.frames,
    worldUuid: d.worldLayerUuid, linkUrl: d.link?.url ?? null };
});
// 术语扫描（v1.1 多态并集姿势沿用：状态转换点复扫，堵条件动态串时序盲区）
const scanTerm = (pg = page) => pg.evaluate(() => { // 载体参数化（页集全载体扩面，钱端方 index/i18n 发现+team-lead 令）
  const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4); // 老称拆码构造（码点=页内实测校准，38598 系「集」为错码已修）
  const hits = [];
  const where = (el) => (el.id ? '#' + el.id : el.tagName.toLowerCase());
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    if (!n.textContent.includes(BAN)) continue;
    const el = n.parentElement;
    if (el && ['SCRIPT', 'STYLE'].includes(el.tagName)) continue;
    hits.push({ kind: 'text', where: where(el), text: n.textContent.trim().slice(0, 60) });
  }
  for (const el of document.querySelectorAll('[aria-label],[title],[placeholder]'))
    for (const k of ['aria-label', 'title', 'placeholder']) {
      const v = el.getAttribute(k);
      if (v && v.includes(BAN)) hits.push({ kind: k, where: where(el), text: v.slice(0, 60) });
    }
  if (document.title.includes(BAN)) hits.push({ kind: 'document.title', where: 'head', text: document.title });
  return hits;
});
// 阳性对照 v2（S1-a 根治 + 高见远自证循环加固，team-lead 转单 2026-12-31 夜）：
// 旧姿势=探针用 needle 自身构造（'QA'+BAN+'PROBE'）→ 错码点也必中，验的只是「扫描器会扫」，
// 不验「扫的是对的词」——自证循环。双保险新姿势：
// ① 独立样本源：探针注入洗前 git 原件（fc635d9:spike/demo/hero.html）提取的**真实文本行**
//    （运行时 git show 取，源文件不落老称字面，纪律兼容）——needle 若为错码，对真实历史
//    片段必不命中 → N4s 当场红，真断言随之记 BLOCKED 不记 PASS（许/队纪律口径）。
// ② 预期计数交叉：提取时在 Node 侧统计 needle 于洗前源码中的出现次数（独立事实锚，
//    实测应为 10+），0 即判 needle 语义错，探针不落 DOM 直接失败。
import { execSync } from 'node:child_process';
const PROBE_SRC = { rev: 'fc635d9', file: 'spike/demo/hero.html' };
const getProbeSample = () => {
  const needle = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4);
  let raw;
  try {
    raw = execSync(`git -C "${path.resolve(HERE, '..', '..')}" show ${PROBE_SRC.rev}:${PROBE_SRC.file}`, { encoding: 'utf8', maxBuffer: 8 << 20 });
  } catch (e) { return { err: '洗前原件 git show 失败: ' + String(e.message).slice(0, 80) }; }
  const srcCount = raw.split(needle).length - 1; // ② 预期计数交叉（洗前源码含老称，应为 10+）
  if (srcCount < 1) return { err: `needle 在洗前原件中 0 命中（srcCount=${srcCount}）= 码点/词形错，探针无效` };
  const lines = raw.split('\n');
  const idx = lines.findIndex((l) => l.includes(needle));
  const frag = lines[idx].replace(/<[^>]+>/g, '').replace(/[^\u0020-\uFFFF]/g, '').trim().slice(0, 40);
  return { frag, line: idx + 1, srcCount };
};
const selfTestScan = async (frag) => {
  const probe = await page.evaluate((f) => {
    const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4);
    const el = document.createElement('div');
    el.id = 'qa48-probe'; el.style.cssText = 'position:fixed;left:-9999px'; el.textContent = 'QA' + f + 'PROBE'; // 独立样本注入，非 needle 自构
    document.body.appendChild(el);
    const hits = [];
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n; while ((n = w.nextNode())) if (n.textContent.includes(BAN)) hits.push(n.parentElement?.id || n.parentElement?.tagName);
    el.remove();
    return hits.length;
  }, frag);
  return probe >= 1;
};
const termAll = [];
const keyOf = (h) => (h.kind + '@' + h.where + (h.text || '')).slice(0, 120);
const mergeScan = async (tag, pg) => { for (const h of await scanTerm(pg)) if (!termAll.some((x) => keyOf(x) === keyOf(h))) termAll.push({ ...h, seen_at: tag }); };
// 页集全载体扩扫（判据侧真缺口整改：index.html/live.html 运行态，导航共用面）
const scanOtherPages = async () => {
  const found = {};
  for (const p of ['index.html', 'live.html']) {
    const pg = await browser.newPage();
    try {
      await pg.goto(HERO_URL.replace(/hero\.html.*$/, p), { waitUntil: 'domcontentloaded' });
      await wait(800);
      found[p] = await scanTerm(pg);
    } catch (e) { found[p] = [{ kind: 'nav-error', where: p, text: String(e.message).slice(0, 60) }]; }
    await pg.close();
  }
  return found;
};

// ---- W0-1 打开即环境（主状态=已装起步机器人，空环境作废）----
let ok = false; let html = '';
try { const rr = await fetch(HERO_URL); ok = rr.ok; html = await rr.text(); } catch { ok = false; }
check('W0-1a 页面 HTTP 可达', ok, HERO_URL);
// 载体身份核（alldead 首跑教训：端口被旧检出 serve 占用时 200≠测的是本批页面）——
// bfa0727 特征串必须出现，否则测错树整轮无效（S4 载体态的执行器自防）。
check('W0-1a2 载体身份=改样批+0-A\u2032 批（assetPanel/DEFAULT_ENTITY/editBadge 三特征串在场）',
  html.includes('assetPanel') && html.includes('DEFAULT_ENTITY') && html.includes('editBadge'), { sig_assetPanel: html.includes('assetPanel'), sig_default: html.includes('DEFAULT_ENTITY'), sig_badge: html.includes('editBadge') });
await page.goto(HERO_URL, { waitUntil: 'networkidle' }).catch((e) => check('W0-1b goto', false, String(e)));
await wait(MODE === 'live' ? 7000 : 2000); // live 起步机装配+冷编译余量
let d = await D0();
check('W0-1b __hero 钩子在位且 state=world（打开即环境，门厅作废）',
  d.state === 'world' && (MODE === 'live' ? d.mode === 'live' : true), d);
const cards = await page.$$('#assetRow .acard');
check('W0-1c 五卡渲染（#assetRow .acard）', cards.length === 5, { n: cards.length });
check('W0-1d 起步默认机在场（selected 非空、errors=0）', !!d.selected && d.errors.length === 0, d);
check('W0-1e 画面活的（frames>0）+ 非白屏', (d.frames ?? 0) > 0, { frames: d.frames });
const tri = await page.evaluate(() => {
  const c = document.querySelector('#assetRow .acard');
  return { pic: !!c?.querySelector('.pic'), nm: !!c?.querySelector('.nm'), intro: !!c?.querySelector('.in'), title: !!c?.title };
});
check('W0-1f 卡片三要素同屏（图+名+简介 + title 全文，§8 口径）', tri.pic && tri.nm && tri.intro && tri.title, tri);
await mergeScan('W0-1');
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'rev-01-env.png') }).catch(() => {});

// ---- W0-2 资产栏可点（换装入环境；live/键盘/pend-offline 三路）----
const reg = await page.evaluate(async () => (await (await fetch('api/presets')).json()).presets.map((p) => p.running));
check(`W0-2r 场景构造对账（live 期望 [true,true,true] / alldead 期望全 false）：${JSON.stringify(reg)}`,
  MODE === 'live' ? reg.every(Boolean) : reg.every((x) => !x), reg);
if (MODE === 'live') {
  await page.locator('#assetRow .acard[data-asset="quad"]').click();
  await wait(6000);
  d = await D0();
  check('W0-2a 点卡换装（quad：mode=live, selected=quad, seq>0）',
    d.mode === 'live' && d.selected === 'quad' && d.seq > 0, d);
  await mergeScan('W0-2a-quad');
  // 键盘：Enter 与 Space 双键（新页卡绑了两键）
  await page.evaluate(() => document.querySelector('#assetRow .acard[data-asset="track"]').focus());
  const foc = await page.evaluate(() => document.activeElement?.matches('#assetRow .acard[data-asset="track"]') === true);
  await page.keyboard.press('Space'); await wait(5000);
  d = await D0();
  check('W0-2b 键盘可达（focus+Space 换装入 track）', foc && d.selected === 'track' && d.mode === 'live', { foc, d });
  await mergeScan('W0-2b-track');
} else {
  // N1 归并口径：pend 卡与 live-未起卡都须兜住
  await page.locator('#assetRow .acard[data-asset="rebot"]').click();
  await wait(2500);
  d = await D0();
  check('N1a pend 卡点后走离线合成兜底（mode=offline, seq>0, errors=0）',
    d.mode === 'offline' && d.seq > 0 && d.errors.length === 0, d);
  await mergeScan('N1a-offline');
  await page.locator('#assetRow .acard[data-asset="so101"]').click();
  await wait(2500);
  d = await D0();
  check('N1b live 卡（后端未起）降级离线不死屏（mode=offline, seq>0, errors=0）',
    d.mode === 'offline' && d.seq > 0 && d.errors.length === 0, d);
  check('N1c 降级态可交互（暂停按钮真响应）',
    await (async () => { try { await page.click('#btnPlay', { timeout: 3000 }); return (await page.evaluate(() => document.querySelector('#btnPlay').textContent)).includes('继续'); } catch { return false; } })(), {});
  await mergeScan('N1c');
}

// ---- W0-3 同一世界实例（换装全程无导航：哨兵+timeOrigin+对象 identity）----
const t0 = await page.evaluate(() => performance.timeOrigin);
await page.evaluate((m) => { window.__qa48_marker = m; window.__qa48_vp = window.__hero.vp; window.__qa48_canvas = document.querySelector('#viewport canvas'); }, MARKER);
if (MODE === 'live') { await page.locator('#assetRow .acard[data-asset="so101"]').click(); await wait(6000); }
else { await page.locator('#assetRow .acard[data-asset="mycobot"]').click(); await wait(2500); }
d = await D0();
const r3 = await page.evaluate(() => ({
  marker: window.__qa48_marker ?? null, tOrigin: performance.timeOrigin,
  vpSame: window.__qa48_vp === window.__hero.vp,
  canvasSame: window.__qa48_canvas === document.querySelector('#viewport canvas'),
}));
check('W0-3a 换装后哨兵仍在（无整页重载）', r3.marker === MARKER, r3);
check('W0-3b timeOrigin 未变（同一文档=同一世界）', r3.tOrigin === t0, { t0, t1: r3.tOrigin });
check('W0-3c 视口/canvas 同一对象实例（同窗物证跨改样仍立）', r3.vpSame && r3.canvasSame, r3);
check('W0-3d 换装=环境内动作（state 恒 world、世界在位、errors=0）',
  d.state === 'world' && d.errors.length === 0 && d.seq > 0, d);
await mergeScan('W0-3');

// ---- W0-4 换装不丢场地（锚名查回直证，逻辑与 v1.0 相同）----
const wlSnap = () => page.evaluate(() => {
  const w = window.__hero.vp.scene.getObjectByName('__world_layer__');
  return { uuid: w?.uuid ?? null, children: w?.children.length ?? -1, hookUuid: window.__hero.worldLayerUuid,
    rebuilds: window.__hero.vp.stats.rebuilds, inScene: !!w && window.__hero.vp.scene.children.includes(w) };
});
const before = await wlSnap();
if (MODE === 'live') { await page.locator('#assetRow .acard[data-asset="quad"]').click(); await wait(6000); }
else { await page.locator('#assetRow .acard[data-asset="rebot"]').click(); await wait(2500); }
const after = await wlSnap();
check('W0-4a 换装后场地层同 uuid 同 children 仍挂 vp.scene（锚名查回）',
  after.uuid === before.uuid && after.uuid === after.hookUuid && after.children === before.children && after.inScene, { before, after });
check('W0-4b scene 确已重建（rebuilds 增加=实体真换了）', after.rebuilds > before.rebuilds, { b: before.rebuilds, a: after.rebuilds });
const d4 = await D0();
check('W0-4c 换后无旧实体残留（selected=末次点选、单 link 指向对应 preset 端口或 offline）',
  (MODE === 'live' ? d4.selected === 'quad' && (d4.linkUrl || '').includes(String(PRESET_PORT.quad)) : d4.selected === 'rebot' && d4.linkUrl === null)
  && d4.errors.length === 0, d4);
await mergeScan('W0-4');

// ---- W0-4d（等价面）面板开合交互 + 场地层不因收起消失 ----
// S5 自查修正：首版写成 `hidden===false ? … : true` 绕口式=永真嫌疑，重写为双向精确断言
//（收起必 panelOpen=false 且 hide 且 aria-pressed=false；再开必恢复；场地层两点都必须在位）。
await page.click('#btnPanel'); await wait(800);
const pClose = await page.evaluate(() => ({ open: window.__hero.panelOpen,
  hidden: document.querySelector('#assetPanel').classList.contains('hide'),
  pressed: document.querySelector('#btnPanel').getAttribute('aria-pressed'),
  worldStill: !!window.__hero.vp.scene.getObjectByName('__world_layer__') }));
check('W0-4d 面板收起三键一致（open=false 且 hide 且 aria-pressed=false）+ 场地层恒在',
  pClose.open === false && pClose.hidden === true && pClose.pressed === 'false' && pClose.worldStill, pClose);
await page.click('#btnPanel'); await wait(800);
const pOpen = await page.evaluate(() => ({ open: window.__hero.panelOpen,
  hidden: document.querySelector('#assetPanel').classList.contains('hide'),
  pressed: document.querySelector('#btnPanel').getAttribute('aria-pressed') }));
check('W0-4d2 面板再开恢复（open=true 且 hide 移除且 aria-pressed=true）',
  pOpen.open === true && pOpen.hidden === false && pOpen.pressed === 'true', pOpen);

// ---- N2 快速连点 ----
for (const a of (MODE === 'live' ? ['track', 'quad'] : ['rebot', 'mycobot'])) {
  await page.locator(`#assetRow .acard[data-asset="${a}"]`).click(); await wait(600);
}
await wait(MODE === 'live' ? 5000 : 2000);
const n2 = await D0();
check('N2 快速切换终态=最后一次且单 link 无串台（errors=0）',
  n2.errors.length === 0 && !!n2.selected && (MODE === 'live' ? (n2.linkUrl || '').includes(String(PRESET_PORT[n2.selected] ?? -1)) : n2.mode === 'offline'), n2);

// ---- N3 孤儿连接核（live 场景专属；alldead 无后端记 N/A 非 PASS）----
// S2 修正留痕：v1.0 语义「回大厅后全端回落基线」在新形态不成立——**无大厅可回**，
// 环境是主状态、页面恒持当前实体一条活连接。等价断言重写为：
// 当前实体端口 clients=1（活连接在场）+ 其余端口=0（换装链上无孤儿残留）。
// 首跑 21/22 的 N3 FAIL 即本断言语境错（终态 quad 在位 8677=1 属正常），非交付物缺陷。
if (MODE === 'live') {
  await wait(3000);
  const ca = {}; for (const p of LIVE_PORTS) ca[p] = await clientsOf(p);
  const cur = (await D0()).selected;
  const curPort = PRESET_PORT[cur] ?? -1;
  const bad = LIVE_PORTS.filter((p) => (ca[p] ?? 0) !== ((clientsBase[p] ?? 0) + (p === curPort ? 1 : 0)));
  check('N3 当前实体端口 clients=1 且其余=0（活连接一条+换装无孤儿）',
    cur && bad.length === 0, { cur, curPort, clientsBase, clientsAfter: ca, bad });
} else {
  console.log('SKIP | N3（alldead 场景无 live 后端，不适用记 N/A）');
}

// ---- N4 术语门禁（v1.1 多态并集）----
await mergeScan('final');
// 页集全载体扩扫并入 termAll（seen_at 标页名，N4 门禁自然覆盖 index/live 运行态）
const otherPages = await scanOtherPages();
for (const [p, hits] of Object.entries(otherPages)) for (const h of hits) if (!termAll.some((x) => keyOf(x) === keyOf(h))) termAll.push({ ...h, seen_at: 'page:' + p });
const termScan = termAll;
const requireClean = process.env.HQ_REQUIRE_TERM_CLEAN === '1';
if (requireClean) {
  // 阳性对照双保险（高见远加固案）：探针样本取自洗前 git 原件真实行（独立于 needle 构造）
  // + 预期计数交叉（srcCount≥1 才落探针）。若 needle 为错码，探针当场红 → 真断言不记 PASS。
  const ps = getProbeSample();
  const st = ps.frag ? await selfTestScan(ps.frag) : false;
  check('W0-N4s 扫描自证（阳性对照·独立样本源：洗前件真实禁词行必被抓；预期计数交叉+语义校）', st, { probe_line: ps.line ?? null, src_count: ps.srcCount ?? null, err: ps.err ?? null });
  checkB('W0-N4 界面 0 禁字（页集全载体=hero 多态并集+index/live 运行态；DOM+aria/title+title）', termScan.length === 0, !st, { gate: st ? '对照绿' : 'BLOCKED：N4s 对照未过，负向不记 PASS', pages: Object.fromEntries(Object.entries(otherPages).map(([p, h]) => [p, h.length])), hits: termScan.slice(0, 6) });
  // N4b 双向钉（许清楚对接单 22:0x 建议采纳）：清洗不能靠「抹掉文案」过负向——
  // 正向锚=产品语言（机器人/资产）必须在场，负向=禁字 0，两向同绿才算真清洗。
  const pos = await page.evaluate(() => {
    const txt = (document.body.innerText || '') + ' ' + (document.querySelector('#assetPanel .aph')?.textContent || '');
    return { robot: txt.includes('机器人'), asset: txt.includes('资产'), len: (document.body.innerText || '').length };
  });
  check('W0-N4b 正向锚在场（「机器人」「资产」产品语言可见，防抹文案空过）', pos.robot && pos.asset && pos.len > 50, pos);
} else {
  console.log(`== 术语扫描基线（非门禁）：${termScan.length} 处 ==`);
  for (const h of termScan) console.log(`   [${h.seen_at}] ${h.kind} @${h.where} :: ${h.text}`);
}

// ---- N0 console 洁净 ----
const appErrors = consoleErrors.filter((e) => !/\/favicon\.ico(\?|$)/i.test(e));
check('N0 全程 0 应用级 console error / pageerror（favicon 除外）', appErrors.length === 0, appErrors.slice(0, 4));

const nPass = checks.filter((c) => c.pass).length;
const result = {
  id: 'QA-W0-HERO-001-REV-' + MODE, plan: 'v2.0 改样批（dev@bfa0727 环境编辑器形态；判据逻辑=并版口径，路径断言重映射）',
  // 载体 rev 动态取（纪律：记录只写实测之物，禁硬编——本轮曾以 bfa0727 硬编跑 094e390，虚记即改根）
  tested_commit: (process.env.HQ_CARRIER_REV || 'unknown') + ' (main，QA_CARRIER_REV 由检出 git rev-parse 注入)',
  runner_note: '独立检出 qa-w0-rev@bfa0727；serve:' + (MODE === 'live' ? '8912 --with-live(external 8675-8677)' : '8913 死端口 9701-9703 全灭场景') + '；pw=' + hit,
  env: { mode: MODE, url: HERO_URL, node: process.version, gate: requireClean ? 'N4 入门禁' : 'N4 基线' },
  total: checks.length, pass: nPass, fail: checks.length - nPass,
  verdict: checks.every((c) => c.pass) ? 'PASS' : '有 FAIL，见明细',
  checks, term_scan: termScan, console_errors_raw: consoleErrors.slice(0, 8),
};
fs.mkdirSync(path.join(OUT_DIR, 'shots'), { recursive: true });
fs.writeFileSync(path.join(OUT_DIR, 'result_json.json'), JSON.stringify(result, null, 1));
console.log(`\n===== [${MODE}] ${nPass}/${checks.length} PASS ===== ${result.verdict}`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
