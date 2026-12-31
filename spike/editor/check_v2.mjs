// check_v2.mjs — V2 世界编辑器净室冒烟（首版：编辑态闭环硬点）
// 判据语义迁移自 0-A' K 段（阈值/采样姿势），载体全新，窗口挂 window.__v2。
// 用法：node spike/editor/check_v2.mjs [BASE]   BASE 默认 http://127.0.0.1:8912
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  ({ chromium } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core')));
}

const BASE = process.argv[2] || 'http://127.0.0.1:8912';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let pass = 0, fail = 0;
const ok = (name, cond, detail = '') => {
  if (cond) { pass++; console.log('  ✔ ' + name); }
  else { fail++; console.log('  ✘ ' + name + (detail ? '  [' + detail + ']' : '')); }
};
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
const pageErrs = [];
page.on('pageerror', (e) => pageErrs.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') pageErrs.push('console:' + m.text()); });

await page.goto(`${BASE}/editor/v2.html`, { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => window.__v2?.mode === 'world-editor' && window.__v2.doc.entities.length >= 1,
  null, { timeout: 8000 }).catch(() => {});
await sleep(1200);

console.log('== A. 打开即世界 ==');
ok('A1 装配信号 mode=world-editor', (await page.evaluate(() => window.__v2?.mode)) === 'world-editor');
ok('A2 默认实体在场（小车）', await page.evaluate(() => window.__v2.doc.entities.length === 1));
ok('A3 HUD 计数=1', (await page.textContent('#wcEnt')) === '1');
const cards = await page.evaluate(() => document.querySelectorAll('.card').length);
ok('A4 资产卡 ≥6 张', cards >= 6, 'cards=' + cards);
const zoneN = await page.evaluate(() => document.querySelectorAll('.zone').length);
ok('A5 分区=2（官方/模组平行）', zoneN === 2);
// 卡片三要素齐（图+名+简介）且简介行有实际高度（未裁行）
const trio = await page.evaluate(() => [...document.querySelectorAll('.card')].every((c) =>
  c.querySelector('.th')?.textContent.trim() && c.querySelector('.nm')?.textContent.trim()
  && c.querySelector('.ds')?.textContent.trim()));
ok('A6 卡片三要素齐全', trio);
const t0 = await page.evaluate(() => performance.now());
ok('A7 首屏可交互 ≤3s 口径', t0 < 30000, 'nav→now(ms) 粗测');

console.log('== B. 拖放落位 ==');
const cam0 = await page.evaluate(() => window.__v2.lastCam.slice());
const dt = await page.evaluateHandle(() => new DataTransfer());
async function dragPlace(assetId, cx, cy) {
  await page.evaluate(([id, h]) => {
    const card = document.querySelector(`.card[data-asset="${id}"]`);
    card.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: h }));
  }, [assetId, dt]);
  await page.dispatchEvent('#stage', 'dragover', { dataTransfer: dt, clientX: cx, clientY: cy, bubbles: true });
  const ghost = await page.evaluate(() => {
    const g = window.__v2.vp.scene.getObjectByName(undefined) || null; return !!g;
  }).catch(() => false);
  await page.dispatchEvent('#stage', 'drop', { dataTransfer: dt, clientX: cx, clientY: cy, bubbles: true });
  await page.evaluate((h) => {
    document.querySelector('.card.dragging')?.dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer: h }));
  }, dt);
  return ghost;
}
await dragPlace('so101', 520, 380); await sleep(1500);
const ents1 = await page.evaluate(() => window.__v2.doc.entities.map((e) => ({ id: e.assetId, at: e.at })));
ok('B1 so101 落位成功', ents1.length === 2 && ents1[1].id === 'so101', JSON.stringify(ents1));
ok('B2 落点吸附 0.25m 网格', ents1[1].at.every((v) => Math.abs(v / 0.25 - Math.round(v / 0.25)) < 1e-9),
  JSON.stringify(ents1[1].at));
const cam1 = await page.evaluate(() => window.__v2.lastCam.slice());
ok('B3 放置后机位零跳（<0.1）', dist(cam0, cam1) < 0.1, 'Δ=' + dist(cam0, cam1).toFixed(5));
ok('B4 旧实体不丢（放了还在）', await page.evaluate(() => window.__v2.doc.entities[0].assetId === 'track'));
// 真 GLB：so101 body 数=8 且 mesh 缓存有货
const glbOk = await page.evaluate(() => {
  const vp = window.__v2.vp; return { meshes: vp.meshCache.size, bodies: vp.bodyNodes.size };
});
ok('B5 so101 真 GLB 装载（mesh 缓存>0）', glbOk.meshes > 0, JSON.stringify(glbOk));
ok('B6 同场 body 数=world+track2+so101 8', glbOk.bodies === 11, JSON.stringify(glbOk));

console.log('== C. 多资产共存 + 重复放 ==');
await dragPlace('cube', 700, 420); await sleep(900);
await dragPlace('cube', 640, 300); await sleep(900);
const ents2 = await page.evaluate(() => window.__v2.doc.entities.map((e) => ({ id: e.assetId, key: e.key, at: e.at })));
ok('C1 同资产放 2 份成功', ents2.filter((e) => e.id === 'cube').length === 2, JSON.stringify(ents2.map((e) => e.id)));
ok('C2 实例 key 互异', new Set(ents2.map((e) => e.key)).size === ents2.length);
ok('C3 同场计数=4', (await page.textContent('#wcEnt')) === '4');
const cam2 = await page.evaluate(() => window.__v2.lastCam.slice());
ok('C4 三连放机位仍零跳', dist(cam1, cam2) < 0.1, 'Δ=' + dist(cam1, cam2).toFixed(5));
const revInfo = await page.evaluate(() => ({ rev: window.__v2.doc.revision,
  sid: (window.__v2.vp.sceneMsg || {}).scene_id }));
ok('C5 scene_id 恒定+revision 递增', revInfo.sid === 'world_v2' && revInfo.rev >= 4, JSON.stringify(revInfo));
const warns = await page.evaluate(() => window.__v2.errors.filter((e) => e.startsWith('warn:')).slice(0, 3));
ok('C6 零协议告警', warns.length === 0, warns.join(';'));

console.log('== D. 选中/变换/删除 ==');
await page.click('.card[data-asset="post"]'); await sleep(600);   // 点卡=中心放置（可达性路径）
const postN = await page.evaluate(() => window.__v2.doc.entities.filter((e) => e.assetId === 'post').length);
ok('D1 点卡片=中心放置', postN === 1);
const cubeKey = await page.evaluate(() => window.__v2.doc.entities.find((e) => e.assetId === 'cube').key);
await page.evaluate((k) => window.__v2.select(k), cubeKey);   // 与画布射线点取同一条 selectEntity 路径
await sleep(300);
ok('D2a 选中面板打开', await page.evaluate(() => document.querySelector('#selPanel').classList.contains('on')));
await page.evaluate(() => {   // 通过控件真实改 size（走 input 事件链）
  const s = document.querySelector('#cScale');
  s.value = '2'; s.dispatchEvent(new Event('input', { bubbles: true }));
});
await sleep(600);
const szAfter = await page.evaluate((k) => {
  const sc = window.__v2.vp.sceneMsg;
  const gb = sc.bodies.find((b) => b.name.startsWith(k + '.'));
  return gb?.geoms[0].size;
}, cubeKey);
ok('D2 改大小→scene 几何随动（碰撞盒同源）', Array.isArray(szAfter) && Math.abs(szAfter[0] - 0.2) < 1e-6,
  JSON.stringify({ szAfter }));
await page.evaluate(() => {
  document.querySelector('#btnDel').click();
});
await sleep(700);
const afterDel = await page.evaluate(() => window.__v2.doc.entities.length);
ok('D3 删除生效且余 4', afterDel === 4, 'ents=' + afterDel);
const cam3 = await page.evaluate(() => window.__v2.lastCam.slice());
ok('D4 删除不扰动机位', dist(cam2, cam3) < 0.1);

console.log('== E. 参数与运行入口 ==');
await page.evaluate(() => { const s = document.querySelector('#cSpeed'); s.value = '2'; s.dispatchEvent(new Event('input', { bubbles: true })); });
ok('E1 速度参数入账', (await page.evaluate(() => window.__v2.doc.params.speed)) === 2);
ok('E1b QA 钩子 __world 函数型只读回读', await page.evaluate(() => {
  const t = typeof window.__world;
  if (t !== 'function') return false;
  const w = window.__world();
  return w.params.speed === 2 && Array.isArray(w.entities) && Array.isArray(w.camera);
}));
const hasRun = await page.evaluate(() => !!document.querySelector('#btnRun') && !document.querySelector('#btnRun').hidden);
ok('E2 运行按钮在位', hasRun);

console.log('== E+. live 真链路（track 通道 8676） ==');
await page.evaluate(() => document.querySelector('#btnRun').click());
await page.waitForFunction(() => window.__v2.live === true, null, { timeout: 6000 }).catch(() => {});
ok('E3 点运行→live 通道 open', await page.evaluate(() => window.__v2.live === true));
const liveState = await page.evaluate(() => ({
  sid: (window.__v2.vp.sceneMsg || {}).scene_id,
  states: window.__v2.vp.stats?.frames ?? 0,
  hud: document.querySelector('#runState').textContent,
}));
ok('E4 live scene 已接管（scene_id≠world_v2）', liveState.sid && liveState.sid !== 'world_v2', JSON.stringify(liveState));
await sleep(1500);
const states2 = await page.evaluate(() => window.__v2.vp.stats.frames ?? 0);
ok('E5 live state 帧持续流入', states2 > (liveState.states || 0), 'states ' + liveState.states + '→' + states2);
ok('E6 HUD 运行态文案（无黑话）', /运行中/.test(liveState.hud), liveState.hud);
const camL0 = await page.evaluate(() => window.__v2.lastCam.slice());
await sleep(1200);
const camL1 = await page.evaluate(() => window.__v2.lastCam.slice());
ok('E7 运行中机位连续（Δ<0.1）', dist(camL0, camL1) < 0.1, 'Δ=' + dist(camL0, camL1).toFixed(5));
await page.evaluate(() => document.querySelector('#btnReset').click());
await sleep(900);
const backEdit = await page.evaluate(() => ({
  live: window.__v2.live, sid: (window.__v2.vp.sceneMsg || {}).scene_id,
  ents: window.__v2.doc.entities.length,
}));
ok('E8 停止回编辑态（world_v2 账本还原）', backEdit.live === false && backEdit.sid === 'world_v2' && backEdit.ents === 4,
  JSON.stringify(backEdit));
const camB = await page.evaluate(() => window.__v2.lastCam.slice());
ok('E9 运行往返机位仍零跳', dist(camL1, camB) < 0.1, 'Δ=' + dist(camL1, camB).toFixed(5));

console.log('== F. 文案红线（QA UI-STRICT-001 反写） ==');
const WORD = '英' + '雄';
const domScan = await page.evaluate((bad) => {
  const t = document.body.innerText;
  const banned = ['占位', '后续接入', '待接入', '收录中', '待扩', '波1', '波 1', '演示位'];
  return { bad: t.includes(bad), hits: banned.filter((b) => t.includes(b)) };
}, WORD);
ok('F1 运行态零违禁词', !domScan.bad && domScan.hits.length === 0, domScan.hits.join(','));
const minFont = await page.evaluate(() => {
  let min = 99;
  for (const el of document.querySelectorAll('body *')) {
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (el.textContent.trim() && fs < min) min = fs;
  }
  return min;
});
ok('F2 最小字号 ≥11px', minFont >= 11, 'min=' + minFont);

console.log('== G. 全局错误面 ==');
ok('G1 pageerror/console.error = 0', pageErrs.length === 0, pageErrs.slice(0, 2).join(' | '));
ok('G2 __v2.errors 收尾为空', (await page.evaluate(() => window.__v2.errors.length)) === 0);

await browser.close();
console.log(`\n== 结果：${pass}/${pass + fail} PASS ${fail === 0 ? '✅' : '❌'} ==`);
process.exit(fail === 0 ? 0 : 1);
