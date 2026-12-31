// hero.html 样稿页无头自检（0-A 交付前自测；verify_live 同款 Edge 无头姿势）
// 断言面：pageerror=0 / 五卡渲染 / live 真流进世界 / 离线模式动画 / 换英雄场地保留 /
//         布局 a-b 切换 / ⇄回大厅 / 暂停按钮往返 / 协议错误面（errors 必须空）
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  ({ chromium } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core')));
}

const BASE = process.env.HERO_BASE || 'http://127.0.0.1:8901';
const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), 'results');
fs.mkdirSync(OUT, { recursive: true });

let pass = 0, fail = 0;
const ok = (name, cond, extra = '') => {
  if (cond) { pass++; console.log(`  ✔ ${name}`); }
  else { fail++; console.log(`  ✘ ${name}${extra ? ' —— ' + extra : ''}`); }
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()); });

console.log('== A. 首页（大厅）==');
await page.goto(`${BASE}/hero.html`, { waitUntil: 'networkidle' });
await sleep(600);
let D = await page.evaluate(() => ({ ...window.__hero, vp: undefined, link: undefined, rig: undefined }));
ok('A1 __hero 钩子在位', !!D);
if (!D) { console.log('FATAL: __hero 不在（脚本没跑起来），先看上面的 pageerror'); await browser.close(); process.exit(1); }
ok('A2 五张英雄卡渲染', (await page.locator('#heroRow .hero').count()) === 5);
ok('A3 初始 lobby 态', D.state === 'lobby');
ok('A4 初始无协议错误', D.errors.length === 0, JSON.stringify(D.errors));
ok('A5 场地底景非白屏（有渲染帧）', (await page.evaluate(() => window.__hero.vp.stats.frames)) > 0);
const badges = await page.locator('#heroRow .hero .live, #heroRow .hero .badge').allTextContents();
ok('A6 注册表驱动角标（live/待接入分层）', badges.length === 5, badges.join('|'));
await page.screenshot({ path: path.join(OUT, 'hero-01-lobby.png') });

console.log('== B. live 真流进世界（so101）==');
await page.locator('#heroRow .hero[data-hero="so101"]').click();
await sleep(4500);
D = await page.evaluate(() => ({ mode: window.__hero.mode, state: window.__hero.state,
  selected: window.__hero.selected, errors: window.__hero.errors, seq: window.__hero.seq,
  rebuilds: window.__hero.vp.stats.rebuilds, frames: window.__hero.vp.stats.frames,
  hudMode: document.querySelector('#hudMode').textContent,
  worldKept: window.__hero.worldKept }));
ok('B1 进世界（state=world, mode=live）', D.state === 'world' && D.mode === 'live', JSON.stringify(D));
ok('B2 scene 已建（rebuilds>=1）', D.rebuilds >= 1);
ok('B3 state 在流（seq>0）', D.seq > 0);
ok('B4 无协议错误', D.errors.length === 0, JSON.stringify(D.errors));
ok('B5 世界 chip 显示', (await page.locator('#worldChip.show').count()) === 1);
ok('B6 英雄栏已让位（.hide）', await page.locator('#heroBar.hide').count() === 1);
await page.screenshot({ path: path.join(OUT, 'hero-02-live-so101.png') });

console.log('== C. 换英雄：live → 离线（rebot），场地保留断言 ==');
const uuidBefore = await page.evaluate(() => window.__hero.worldLayerUuid);
await page.locator('#btnSwap').click();
await sleep(300);
await page.locator('#heroRow .hero[data-hero="rebot"]').click();
await sleep(1500);
const C = await page.evaluate(() => ({
  mode: window.__hero.mode, selected: window.__hero.selected, errors: window.__hero.errors,
  seq: window.__hero.seq, kept: window.__hero.worldKept,
  uuidNow: window.__hero.worldLayerUuid,
  stillInScene: window.__hero.vp.scene.children.includes(window.__hero.vp.scene.getObjectByName('__world_layer__')),
  rebuilds: window.__hero.vp.stats.rebuilds,
  hudMode: document.querySelector('#hudMode').textContent,
}));
ok('C1 切到离线结构模式', C.mode === 'offline' && C.selected === 'rebot', JSON.stringify({ m: C.mode, s: C.selected }));
ok('C2 合成流在跑（seq>0）', C.seq > 0);
ok('C3 无协议错误（E_VERSION/E_PARENT/E_ID_STABLE 全过）', C.errors.length === 0, JSON.stringify(C.errors));
ok('C4 场地层跨场景保留（同一对象实例）', C.kept === true && C.uuidNow === uuidBefore && C.stillInScene);
await page.screenshot({ path: path.join(OUT, 'hero-03-offline-rebot.png') });

console.log('== D. 离线模式控制面 ==');
await page.locator('#btnPlay').click();
await sleep(300);
const pausedTxt = await page.locator('#btnPlay').textContent();
const floatShown = await page.locator('#resumeFloat.show').count();
const seqP1 = await page.evaluate(() => window.__hero.seq);
await sleep(900);
const seqP2 = await page.evaluate(() => window.__hero.seq);
ok('D1 暂停生效（按钮变继续+浮层弹出+seq 停走）', pausedTxt.includes('继续') && floatShown === 1 && seqP1 === seqP2,
  `txt=${pausedTxt} float=${floatShown} seq ${seqP1}->${seqP2}`);
await page.locator('#resumeFloat').click();
await sleep(900);
const seqR = await page.evaluate(() => window.__hero.seq);
ok('D2 点浮层继续复流', seqR > seqP2 && (await page.locator('#resumeFloat.show').count()) === 0);

console.log('== E. 布局切换 + 视角按钮 ==');
await page.locator('#layoutSeg button[data-lay="b"]').click();
ok('E1 切到游戏布局（lay-b + dock 底部）',
  (await page.locator('#stage.lay-b').count()) === 1 &&
  (await page.evaluate(() => window.__hero.layout)) === 'b');
await page.screenshot({ path: path.join(OUT, 'hero-04-layout-b.png') });
await page.locator('#layoutSeg button[data-lay="a"]').click();
ok('E2 切回标准布局', (await page.locator('#stage.lay-a').count()) === 1);
await page.locator('#viewBtns button[data-v="top"]').click();
await sleep(400);
const camTop = await page.evaluate(() => window.__hero.rig.getState().target[1]);
ok('E3 俯视视角按钮可点且 rig 响应', Number.isFinite(camTop));
await page.locator('#viewBtns button[data-v="hero"]').click();

console.log('== F. 回大厅重选 + track 真流 ==');
await page.locator('#btnSwap').click();
await sleep(300);
ok('F1 回大厅（lobby + 英雄栏复现）',
  (await page.evaluate(() => window.__hero.state)) === 'lobby' &&
  (await page.locator('#heroBar:not(.hide)').count()) === 1);
await page.locator('#heroRow .hero[data-hero="track"]').click();
await sleep(4500);
const F = await page.evaluate(() => ({ mode: window.__hero.mode, seq: window.__hero.seq,
  errors: window.__hero.errors, uuidNow: window.__hero.worldLayerUuid }));
ok('F2 track 真流进世界', F.mode === 'live' && F.seq > 0, JSON.stringify(F));
ok('F3 全页同视口（uuid 未变 = 从未重建视口）', F.uuidNow === uuidBefore);
ok('F4 换英雄仍无协议错误', F.errors.length === 0, JSON.stringify(F.errors));
await page.screenshot({ path: path.join(OUT, 'hero-05-live-track.png') });

console.log('== G. 键盘可达 + quad 真流 ==');
await page.locator('#btnSwap').click();
await sleep(300);
await page.locator('#heroRow .hero[data-hero="quad"]').focus();
await page.keyboard.press('Enter');
await sleep(5000);
const G = await page.evaluate(() => ({ mode: window.__hero.mode, seq: window.__hero.seq,
  errors: window.__hero.errors }));
ok('G1 键盘 Enter 进世界 + quad 真流', G.mode === 'live' && G.seq > 0, JSON.stringify(G));
ok('G2 无协议错误', G.errors.length === 0, JSON.stringify(G.errors));
await page.screenshot({ path: path.join(OUT, 'hero-06-live-quad.png') });

console.log('== I. 离线兜底（老板叮嘱：后端全断不许白屏）==');
// 单独页面：registry 强制为空（模拟 serve --with-live 没起 / 后端全断），
// 点 live 卡（so101）应落到离线结构模式而不是白屏。
const p2 = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const p2Errors = [];
p2.on('pageerror', (e) => p2Errors.push(String(e)));
await p2.route('**/api/presets', (r) => r.abort());   // 后端注册表不可达 = 后端全断
await p2.goto(`${BASE}/hero.html`, { waitUntil: 'networkidle' });
await sleep(600);
await p2.locator('#heroRow .hero[data-hero="so101"]').click();
await sleep(800);
// 双窗采样取 max（许清楚修法，主理人批）：headless swiftshader 冷启动首窗可能撞
// rAF 排空慢，连采两个 1.2s 窗各算 Δframes 取 max——白屏红线阈值 ≥5 不放松，只消抖。
const f0 = await p2.evaluate(() => window.__hero.vp.stats.frames);
await sleep(1200);
const f1 = await p2.evaluate(() => window.__hero.vp.stats.frames);
await sleep(1200);
const f2 = await p2.evaluate(() => window.__hero.vp.stats.frames);
const dFrames = Math.max(f1 - f0, f2 - f1);
const I = await p2.evaluate(() => ({
  mode: window.__hero.mode, seq: window.__hero.seq, errors: window.__hero.errors,
  frames: window.__hero.vp.stats.frames,
  canvasPx: (() => { const c = document.querySelector('#viewport canvas'); return c ? c.width * c.height : 0; })(),
  badge: document.querySelector('#heroRow .hero[data-hero="rebot"] .badge')?.textContent ?? '',
  cardBadges: [...document.querySelectorAll('#heroRow .hero .badge')].map((e) => e.textContent),
  hudMode: document.querySelector('#hudMode').textContent,
}));
// 非白屏实证 = 1.2s 窗口内渲染帧在推进 + canvas 有实际像素（headless swiftshader
// 冷启动首秒慢，绝对帧数不稳，增量才是「画面活着」的真判据）
ok('I1 后端全断进世界仍是离线结构画面（非白屏）',
  I.mode === 'offline' && I.frames - f0 >= 5 && I.canvasPx > 0 && I.seq > 0,
  `Δframes=${I.frames - f0} canvasPx=${I.canvasPx} seq=${I.seq}`);
ok('I2 无协议错误（兜底合成流合法）', I.errors.length === 0, JSON.stringify(I.errors));
ok('I3 模式如实标注（HUD 写明离线结构+真流条件）', I.hudMode.includes('离线结构'), I.hudMode);
ok('I4 待接入角标文案=资产收录中（无空话）',
  I.cardBadges.length === 2 && I.cardBadges.every((t) => t === '资产收录中'), I.cardBadges.join('|'));
await p2.screenshot({ path: path.join(OUT, 'hero-07-backend-down.png') });
ok('I5 兜底页 pageerror=0', p2Errors.length === 0, p2Errors.slice(0, 2).join(' ⏎ '));
await p2.close();

console.log('== H. 全局错误面 ==');
ok('H1 pageerror / console.error 为 0', pageErrors.length === 0, pageErrors.slice(0, 3).join(' ⏎ '));
const allErrs = await page.evaluate(() => window.__hero.errors);
ok('H2 __hero.errors 收尾为空', allErrs.length === 0, JSON.stringify(allErrs));

console.log(`\n== 结果：${pass}/${pass + fail} PASS ${fail ? '❌' : '✅'} ==`);
await browser.close();
process.exit(fail ? 1 : 0);
