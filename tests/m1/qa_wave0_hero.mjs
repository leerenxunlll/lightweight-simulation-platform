// QA-W0-HERO-001 波次 0 验收：选英雄首页样稿页（playwright 实测骨架）
// 判据单：tests/m1/qa_wave0_hero_plan.md；选择器全部顶部旋钮，21:00 交付后对准即跑。
// 用法：HQ_HERO_URL=http://127.0.0.1:PORT/hero.html node tests/m1/qa_wave0_hero.mjs
// 姿势沿用 verify_live 已验证：Edge headless + d3d11/swiftshader（无独显基准机）。
// playwright-core 为本机现成产物（不入库）：HQ_PW 指其安装目录，缺省按常见检出探测。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const PW_CANDS = [
  process.env.HQ_PW,
  path.resolve(HERE, '../../_gao_main_check/spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.resolve(HERE, '../../lulu-wt-qian/spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.resolve(HERE, '../spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const hit = PW_CANDS.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到，设 HQ_PW 指向其 index.js'); process.exit(2); }
const pkg = await import('file:///' + hit.replace(/\\/g, '/'));
const { chromium } = pkg.default;

// ===== 旋钮区（交付后对准，勿改判定逻辑）=====
const HERO_URL = process.env.HQ_HERO_URL || 'http://127.0.0.1:8901/hero.html';
const SEL_HERO_CARD = process.env.HQ_SEL_CARD || '.hero-card';           // 英雄卡
const SEL_ENTER = process.env.HQ_SEL_ENTER || '#btnEnterWorld';          // 进入世界
const SEL_SELECTED = process.env.HQ_SEL_SELECTED || '.hero-card.selected, .hero-card[aria-pressed="true"]';
const SEL_WORLD_MARK = process.env.HQ_SEL_WORLD || '#liveRoot, canvas';  // 世界视图在场标志
const SEL_PLACEBACK = process.env.HQ_SEL_PLACEBACK || '[data-qa-placeholder]'; // 场地占位（样稿实际为准）
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const checks = [];
function check(name, pass, detail) {
  checks.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(detail).slice(0, 300) });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name}${pass ? '' : '  [' + JSON.stringify(detail).slice(0, 200) + ']'}`);
}
const MARKER = 'qa48-' + Math.random().toString(36).slice(2);

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR: ' + String(e).slice(0, 160)));

// ---- W0-1 页面可打开 ----
let ok = false;
try { const r = await fetch(HERO_URL); ok = r.ok; } catch { ok = false; }
check('W0-1a 首页 HTTP 可达', ok, HERO_URL);
await page.goto(HERO_URL, { waitUntil: 'load' }).catch((e) => check('W0-1b goto', false, String(e)));
await wait(1200);
const cards = await page.$$(SEL_HERO_CARD);
check('W0-1c 英雄容器在场且卡数 ≥2', cards.length >= 2, { n: cards.length, sel: SEL_HERO_CARD });

// ---- W0-2 英雄栏可点 ----
if (cards.length >= 1) {
  await cards[0].click();
  await wait(300);
  const sel0 = await page.$$(SEL_SELECTED);
  check('W0-2a 点选产生选中态', sel0.length === 1, { selected: sel0.length });
  // 键盘可达抽查：focus 首卡后 activeElement 必须命中卡选择器（真断言，非永真）
  await page.evaluate((s) => document.querySelector(s)?.focus(), SEL_HERO_CARD);
  const focusOnCard = await page.evaluate((s) => document.activeElement?.matches(s) === true, SEL_HERO_CARD);
  check('W0-2b 键盘 focus 可达（抽查首卡）', focusOnCard, { focusOnCard });
}

// ---- W0-3 同一世界实例（不重载跳页）：哨兵法 ----
await page.evaluate((m) => { window.__qa48_marker = m; }, MARKER);
await page.click(SEL_ENTER).catch((e) => check('W0-3z 进入按钮点击失败', false, String(e)));
await wait(2000);
const markerAlive = await page.evaluate(() => window.__qa48_marker ?? null);
const navCount = await page.evaluate(() => performance.getEntriesByType('navigate').length);
check('W0-3a 进入世界后哨兵仍在（无整页重载）', markerAlive === MARKER, { markerAlive, expect: MARKER });
check('W0-3b navigate 计数不增（SPA 内切换）', navCount <= 1, { navCount });
const worldIn = await page.$(SEL_WORLD_MARK);
check('W0-3c 世界视图元素在场', !!worldIn, SEL_WORLD_MARK);

// ---- W0-4 换英雄不丢场地占位（A→世界→回→B→世界 两次快照比对）----
const snap = async () => page.$$eval(SEL_PLACEBACK, (els) => els.map((e) => e.dataset.qaPlaceholder || e.className).sort());
const world1 = await snap();
await page.goBack().catch(() => {});
await wait(800);
const backHero = await page.$$(SEL_HERO_CARD);
if (backHero.length >= 2) {
  await backHero[1].click();
  await page.click(SEL_ENTER);
  await wait(2000);
  const world2 = await snap();
  check('W0-4a 换英雄后场地占位集合一致', JSON.stringify(world1) === JSON.stringify(world2), { world1, world2 });
} else {
  check('W0-4a 换英雄路径', false, '返回首页后卡数不足或选择器失配——对准实物旋钮');
}

// ---- 负向：console 洁净 ----
check('W0-N0 全程 0 console error / pageerror', consoleErrors.length === 0, consoleErrors.slice(0, 3));

console.log(`\n===== ${checks.filter((c) => c.pass).length}/${checks.length} PASS =====`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
