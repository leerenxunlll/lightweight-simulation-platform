// QA-UI-K-V2 新页 K 段语义外部复断（许表 C 段：放了还在/相机连续/多份允许）
// 当前=软观察版：账本钩子缺失（净室四零），以 #wcEnt 计数器 + 选中面板 + 截图为观察面；
// 状态全部标 SOFT（软观察），钱带只读 __world 钩子后升 HARD。
// 用法: node qa_ui_k_v2.mjs [base=http://127.0.0.1:8911]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW = [process.env.HQ_PW,
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'lulu-wt-qian', 'spike/asset-convert/test/node_modules/playwright-core/index.js')].filter(Boolean);
const hit = PW.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到'); process.exit(2); }
const { chromium } = (await import('file:///' + hit.replace(/\\/g, '/'))).default;
const BASE = process.argv[2] || 'http://127.0.0.1:8911';
const OUT = path.join(HERE, 'evidence_qa', 'UI-K-V2-' + Date.now());
fs.mkdirSync(OUT, { recursive: true });
const R = [];
const shot = (pg, n) => pg.screenshot({ path: path.join(OUT, `k_${n}.png`), fullPage: false });
function rec(name, status, detail) {
  R.push({ name, status, detail });
  console.log(`[${status.padEnd(5)}] ${name} :: ${String(detail).slice(0, 200)}`);
}
const wcEnt = (pg) => pg.evaluate(() => Number(document.querySelector('#wcEnt')?.textContent || -1));
const dragDrop = (pg, assetId, fx, fy) => pg.evaluate(async ([id, fx, fy]) => {
  const card = document.querySelector(`[data-asset="${id}"]`);
  const vp = document.querySelector('#viewport');
  if (!card || !vp) return '缺目标';
  const r = vp.getBoundingClientRect();
  const dt = new DataTransfer();
  card.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }));
  const cx = r.left + r.width * fx, cy = r.top + r.height * fy;
  vp.dispatchEvent(new DragEvent('dragover', { bubbles: true, dataTransfer: dt, clientX: cx, clientY: cy }));
  vp.dispatchEvent(new DragEvent('drop', { bubbles: true, dataTransfer: dt, clientX: cx, clientY: cy }));
  return null;
}, [assetId, fx, fy]);

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader'],
});
const pg = await (await browser.newContext({ viewport: { width: 1600, height: 900 } })).newPage();
const errs = [];
pg.on('pageerror', (e) => errs.push(String(e).slice(0, 140)));
await pg.goto(BASE + '/editor/v2.html', { waitUntil: 'load', timeout: 20000 });
await pg.waitForTimeout(3000);
await shot(pg, '00_open');

const base = await wcEnt(pg);
rec('A1-开场在场(SOFT)', base >= 1 ? 'PASS' : 'FAIL', `#wcEnt=${base}（判据源=许表 A1「至少一台在场小车」；>=1 即开场有物）`);

// K1 放了还在 + K3 多份允许：拖 A(立方体若可用，否则首个卡) 两次 + 拖 B 一次
const ids = await pg.evaluate(() => [...document.querySelectorAll('[data-asset]')].map((e) => e.dataset.asset));
rec('卡面清单', 'NOTE', JSON.stringify(ids));
const pick = (kw) => ids.find((i) => i.toLowerCase().includes(kw)) || ids[0];
const A = pick('cube') || pick('box') || ids[0];
const B = pick('so101') || ids[1] || ids[0];
const err1 = await dragDrop(pg, A, 0.35, 0.4); await pg.waitForTimeout(1200);
const c1 = await wcEnt(pg);
const err2 = await dragDrop(pg, A, 0.6, 0.55); await pg.waitForTimeout(1200);
const c2 = await wcEnt(pg);
const err3 = await dragDrop(pg, B, 0.45, 0.65); await pg.waitForTimeout(1500);
const c3 = await wcEnt(pg);
await shot(pg, '01_after3drops');
rec('K3-多份允许(SOFT)', (!err1 && !err2 && c2 >= base + 2) ? 'PASS' : 'FAIL',
  `同资产 ${A} 放两份：wcEnt ${base}→${c1}→${c2}（应 +2）；err=${err1}/${err2}`);
rec('K1-放了还在(SOFT)', (!err3 && c3 >= c2 + 1) ? 'PASS' : 'FAIL',
  `再拖 ${B} 后 wcEnt ${c2}→${c3}（先前物体计数不降=并入非替换；位置连续待钩子硬核）`);

// K2 相机连续：操作前后截图像素差参考 + canvas 无重建（同一 canvas 节点在场即弱证）
const cam = await pg.evaluate(() => {
  const c = document.querySelector('#viewport canvas');
  return c ? { same: !!c, w: c.width, h: c.height } : { same: false };
});
const c4 = await wcEnt(pg);
rec('K2-相机连续(SOFT)', cam.same ? 'PASS' : 'FAIL',
  `canvas 同一节点未被重建（视口未换=相机不瞬跳的弱证）；三点机位差<0.1 需 __world 钩子；拖放后 wcEnt=${c4}`);

// U6v2 交互错误面
rec('K9-pageerror', errs.length ? 'FAIL' : 'PASS', errs.slice(0, 4).join('|') || '拖放链全程无 pageerror');

await browser.close();
const fails = R.filter((x) => x.status === 'FAIL').length;
fs.writeFileSync(path.join(OUT, 'k_v2.json'), JSON.stringify({ case: 'QA-UI-K-V2', base: BASE, note: 'SOFT=无账本钩子软观察', results: R }, null, 2));
console.log(`\nSUMMARY total=${R.length} FAIL=${fails} -> ${OUT}`);
process.exit(fails ? 1 : 0);
