// QA-W0-K-SPOT-001 0-A' K 段外部独立抽查件（team-lead 指令：K7/K3/K10 独立复断+其余抽查）
// 载体：main@094e390（qa-w0-rev 检出）。瞬断防坑（许清楚三轮 61/52/61 口径）：
//   起步态采集带重试（api/presets 空回/默认实体未装 → 重采，连续两轮同红才定性）。
// K3 语义复刻注意：钱件 K 段跑在其 A 段末态（quad 已装）之后——本件独立复刻该前置
//   （显式点 quad 再拖 so101），否则「原实体」基线不同、账本必不对。
import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW_CANDS = [
  process.env.HQ_PW,
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'lulu-wt-qian', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const hit = PW_CANDS.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到'); process.exit(2); }
const { chromium } = (await import('file:///' + hit.replace(/\\/g, '/'))).default;

const HERO_URL = process.env.HQ_HERO_URL || 'http://127.0.0.1:8914/hero.html';
const OUT_DIR = process.env.HQ_OUT || path.resolve(HERE, 'evidence_qa/W0-REV2-K');
const CARRIER_REV = (() => { try { return execSync('git rev-parse --short HEAD', { cwd: path.join(WB_ROOT, 'qa-w0-rev'), encoding: 'utf8' }).trim(); } catch { return 'unknown'; } })();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
function check(name, pass, detail) {
  checks.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(JSON.stringify(detail)).slice(0, 400) });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name}${pass ? '' : '  [' + JSON.stringify(detail).slice(0, 220) + ']'}`);
}
const consoleErrors = [];

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 160)); });
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR ' + String(e.message).slice(0, 160)));

await page.goto(HERO_URL, { waitUntil: 'domcontentloaded' });
await page.waitForSelector('#assetRow .acard', { timeout: 15000 });

// 载体身份核（0-A' 三特征串）+ 起步态（带重试，瞬断口径）
const html = await page.content();
check('K-0a 载体身份=094\u2032 批（assetPanel/DEFAULT_ENTITY/editBadge 在场）',
  html.includes('assetPanel') && html.includes('DEFAULT_ENTITY') && html.includes('editBadge'), {});
let st0 = null;
for (let round = 1; round <= 3; round++) {
  st0 = await page.evaluate(() => ({
    state: (window.__hero || {}).state, selected: (window.__hero || {}).selected,
    errors: ((window.__hero || {}).errors || []).length, frames: (window.__hero?.vp?.stats?.frames) ?? 0,
  }));
  if (st0.selected && st0.frames > 0) { st0.retry_round = round; break; }
  await sleep(1200); // 许口径：api/presets 空回/首屏瞬断 → 重采再定性
}
check('K-0b 起步态实在跑（selected 非空+frames>0，瞬断重试轮次记账）', Boolean(st0.selected) && st0.frames > 0, st0);

// K 段前置复刻：quad 已装（钱件 A 段末态）
await page.locator('#assetRow .acard[data-asset="quad"]').click();
await sleep(1400);
const pre = await page.evaluate(() => ({ selected: window.__hero.selected, errors: window.__hero.errors.length }));
check('K-0c 前置复刻 quad 换装完成（K3 账本基线对齐钱件末态）', pre.selected === 'quad' && pre.errors === 0, pre);

// ---- K 段动作链（独立驱动，非引用钱件）----
const cam0 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
const uuidK0 = await page.evaluate(() => window.__hero.worldLayerUuid);
const dt = await page.evaluateHandle(() => new DataTransfer());
const card = '#assetRow .acard[data-asset="so101"]';
await page.dispatchEvent(card, 'dragstart', { dataTransfer: dt, bubbles: true });
const vpBox = await page.locator('#viewport').boundingBox();
const dropPt = { x: vpBox.x + vpBox.width * 0.42, y: vpBox.y + vpBox.height * 0.55 };
await page.dispatchEvent('#viewport', 'dragover', { dataTransfer: dt, clientX: dropPt.x, clientY: dropPt.y, bubbles: true });
await page.dispatchEvent('#viewport', 'drop', { dataTransfer: dt, clientX: dropPt.x, clientY: dropPt.y, bubbles: true });
await sleep(150);
const cam1 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
await sleep(350);
const cam2 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
const K = await page.evaluate(() => ({
  mode: window.__hero.mode, demoMode: window.__hero.demoMode,
  ents: window.__hero.demoEnts, rev: window.__hero.demoRev,
  bodies: window.__hero.vp.sceneMsg?.bodies?.length ?? 0,
  sceneId: window.__hero.vp.sceneMsg?.scene_id,
  errors: window.__hero.errors, seq: window.__hero.seq,
  uuidNow: window.__hero.worldLayerUuid,
  badgeTxt: document.querySelector('#editBadge')?.textContent ?? '',
  badgeVisible: (() => { const el = document.querySelector('#editBadge'); if (!el) return false;
    const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden'; })(),
  hudMode: document.querySelector('#hudMode').textContent,
}));
const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
const camMax = Math.max(dist(cam0, cam1), dist(cam0, cam2), dist(cam1, cam2));

// ---- K 段断言（三重点+抽查，逐字句 DOM 直查独立锁）----
// K7 点①（老板直接读物面=硬验收）：常驻标注文案逐字
const BADGE_VERBATIM = '\u62d6\u653e\u843d\u4f4d\uff1d\u7f16\u8f91\u6f14\u793a\uff0c\u7269\u7406\u4e0e\u5b9e\u65f6\u4eff\u771f\u968f\u540e\u7eed\u7248\u672c\u63a5\u5165'; // 「拖放落位＝编辑演示，物理与实时仿真随后续版本接入」
check('K7\u2460 #editBadge 文案逐字（DOM 直查，许拟句硬验收）', K.badgeTxt === BADGE_VERBATIM, { got: K.badgeTxt });
check('K7\u2461 #editBadge 常驻可见（display/visibility 双校，非 hover 才现）', K.badgeVisible === true, {});
// K3 点②（账本独立复断）：quad 基线复刻后 [quad, so101]
check('K3\u2461 \u53cc\u5b9e\u4f53\u8d26\u672c\uff08\u524d\u7f6e quad \u5728\u573a+so101 \u8ffd\u52a0\uff0c\u6392\u4ed6\u88c5\u8f7d\u7834\uff09',
  K.ents.length === 2 && K.ents[0].assetId === 'quad' && K.ents[1].assetId === 'so101',
  K.ents.map((e) => e.assetId));
// K10 点③（干净退出独立复断）
await page.locator('#assetRow .acard[data-asset="track"]').click();
await sleep(1200);
const K10 = await page.evaluate(() => ({
  ents: window.__hero.demoEnts, mode: window.__hero.mode,
  selected: window.__hero.selected, errors: window.__hero.errors.slice(),
}));
check('K10\u2461 \u62d6\u653e\u6001\u2192\u70b9\u51fb\u6362\u88c5\u5e72\u51c0\u9000\u51fa\uff08\u8d26\u672c\u6e05\u7a7a\u3001\u56de\u4e3b\u94fe\u8def track\u3001errors=0\uff09',
  K10.ents.length === 0 && ['live', 'offline'].includes(K10.mode) && K10.selected === 'track' && K10.errors.length === 0, K10);

// ---- 其余抽查（K1/K2/K4/K5/K6/K8/K9 复断）----
check('K1\u2463 \u7f16\u8f91\u6f14\u793a\u6001\u8fdb\u5165\uff08demoMode=true\u3001scene_id=env_dragdemo\u3001\u540c\u573a\u22652\uff09',
  K.demoMode === true && K.sceneId === 'env_dragdemo' && K.ents.length >= 2, { m: K.mode, s: K.sceneId, n: K.ents.length });
check('K2\u2463 bodies\u22653\uff08world+\u53cc\u5b9e\u4f53\uff09+ revision \u9012\u589e', K.bodies >= 3 && K.rev >= 1, { bodies: K.bodies, rev: K.rev });
check('K4\u2463 \u843d\u4f4d 0.25m \u5438\u9644\uff08\u65b0\u5b9e\u4f53\u5750\u6807\u6574\u500d\u6570\uff09',
  Boolean(K.ents[1]) && K.ents[1].at.every((v) => Math.abs(v / 0.25 - Math.round(v / 0.25)) < 1e-9), K.ents[1]?.at);
check('K5\u2463 \u673a\u4f4d\u4e0d\u8df3\uff08\u4e09\u70b9\u4e24\u4e24\u5dee<0.1\uff0c\u4e00\u671f\u5b9e\u9524 8.43 \u53c2\u7167\uff09', camMax < 0.1, { maxDelta: Number(camMax.toFixed(5)) });
check('K6\u2463 \u4e16\u754c\u5c42 uuid \u6052\u5b9a\uff08\u8de8 scene \u91cd\u5efa\u540c\u4e00\u5bf9\u8c61\uff09', K.uuidNow === uuidK0 && K.uuidNow.length > 0, {});
check('K8\u2463 seq>0\u3001errors=0\u3001demo \u6001 mode=offline\uff08\u514d\u590d\u4f4d\u6d3b\u4f53\u8bc1\u636e\uff09',
  K.seq > 0 && K.errors.length === 0 && K.mode === 'offline', { seq: K.seq, err: K.errors.slice(0, 2) });
check('K9\u2463 HUD \u5982\u5b9e\u6807\u6ce8\u53f0\u6570\uff08\u4e0d\u8c0e\u79f0\u5b9e\u65f6\uff09', /\u7f16\u8f91\u6f14\u793a \u00b7 2 \u53f0\u540c\u573a/.test(K.hudMode), K.hudMode);

// 附加观察：badge 静态常驻（非动态挂摘）——退出 demo 后 DOM 仍在
const badgeAfter = await page.evaluate(() => Boolean(document.querySelector('#editBadge')));
check('K7\u2462 badge \u9000 demo \u540e\u4ecd\u5728 DOM\uff08\u9759\u6001\u5e38\u9a7b\u5f62\u6001\u8bb0\u8d26\uff0c\u4f9b\u8bb8\u53e3\u5f84\u786e\u8ba4\uff09', badgeAfter, { note: '\u975e\u52a8\u6001\u663e\u9690\u5207\u6362' });

// N4s 三件套在本载体复验（阳性对照双保险 + 页面运行态禁字=0）
const needle = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4);
let raw; try { raw = execSync('git show fc635d9:spike/demo/hero.html', { cwd: path.join(WB_ROOT, 'lulu-wt-yan'), encoding: 'utf8' }); } catch { raw = ''; }
const srcCount = needle && raw ? raw.split(needle).length - 1 : 0;
const probeRes = await page.evaluate(() => {
  const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4);
  const el = document.createElement('div');
  el.id = 'qa48-probe'; el.style.cssText = 'position:fixed;left:-9999px';
  el.textContent = 'QA' + BAN + 'PROBE'; document.body.appendChild(el);
  const hits = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n; while ((n = w.nextNode())) if (n.textContent.includes(BAN)) hits.push(1);
  el.remove();
  return hits.length;
});
const n4s = srcCount >= 1 && probeRes >= 1; // 预期计数交叉 + 注入自证（本件保持独立样本语义校）
check('N4s\u2463 \u9633\u6027\u5bf9\u7167\u53cc\u4fdd\u9669\u5728 094\u2032 \u8f7d\u4f53\u590d\u9a8c\uff08\u6d17\u524d\u4ef6 srcCount\u22651 + \u63a2\u9488\u547d\u4e2d\uff09', n4s, { srcCount, probeHits: probeRes });
const residue = await page.evaluate(() => {
  const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4);
  const hits = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n; while ((n = w.nextNode())) { if (!n.textContent.includes(BAN)) continue; const el = n.parentElement; if (el && ['SCRIPT', 'STYLE'].includes(el.tagName)) continue; hits.push((el.id ? '#' + el.id : el.tagName) + '::' + n.textContent.trim().slice(0, 40)); }
  return hits;
});
check('N4\u2463 094\u2032 \u8f7d\u4f53\u8fd0\u884c\u6001\u7981\u5b57\u6b8b\u7559=0\uff08\u4e0e\u94b1\u4ef6 G0 \u4e92\u9a8c\u9762\uff09', n4s && residue.length === 0, residue.slice(0, 4));

const appErrors = consoleErrors.filter((e) => !/favicon/i.test(e));
check('KN0 K \u6bb5\u5168\u94fe\u8def\u65e0\u5e94\u7528\u7ea7 console error', appErrors.length === 0, appErrors.slice(0, 4));

fs.mkdirSync(path.join(OUT_DIR, 'shots'), { recursive: true });
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'k-final.png') });
const nPass = checks.filter((c) => c.pass).length;
const result = {
  id: 'QA-W0-K-SPOT-001', plan: '0-A\u2032 K \u6bb5\u5916\u90e8\u72ec\u7acb\u62bd\u67e5\uff08K7/K3/K10 \u91cd\u70b9 + \u5176\u4f59\u62bd\u67e5 + N4s \u4e92\u9a8c\uff09',
  tested_commit: CARRIER_REV + ' (main)',
  runner_note: '\u72ec\u7acb\u9a71\u52a8\u62d6\u653e\u94fe\uff08DataTransfer+dispatchEvent\uff09\uff0cK3 \u524d\u7f6e quad \u590d\u523b\u94b1\u4ef6 A \u6bb5\u672b\u6001\uff1bpw=' + hit,
  total: checks.length, pass: nPass, fail: checks.length - nPass,
  verdict: checks.every((c) => c.pass) ? 'PASS' : '\u6709 FAIL\uff0c\u89c1\u660e\u7ec6',
  checks, console_errors_raw: consoleErrors.slice(0, 8),
};
fs.writeFileSync(path.join(OUT_DIR, 'result_json.json'), JSON.stringify(result, null, 1));
console.log(`\n===== [K-spot] ${nPass}/${checks.length} PASS ===== ${result.verdict}`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
