// QA-W0-HERO-001 波次 0 验收：选英雄首页样稿页（playwright 实测骨架）
// 判据单：tests/m1/qa_wave0_hero_plan.md；选择器全部顶部旋钮，21:00 交付后对准即跑。
// 用法：HQ_HERO_URL=http://127.0.0.1:PORT/hero.html node tests/m1/qa_wave0_hero.mjs
// 姿势沿用 verify_live 已验证：Edge headless + d3d11/swiftshader（无独显基准机）。
// playwright-core 为本机现成产物（不入库）：HQ_PW 指其安装目录，缺省按常见检出探测。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..'); // WorkBuddy 根（各工作区兄弟目录）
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
page.on('console', (m) => {
  if (m.type() === 'error') {
    const loc = m.location() || {};
    consoleErrors.push(m.text() + ' @' + (loc.url || ''));
  }
});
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
} else {
  // S5 通则：选择器失配时不跳过记 PASS——显式 FAIL 逼对准实物旋钮
  check('W0-2a 点选产生选中态', false, '英雄卡未找到（选择器失配），判据无基础不放行');
  check('W0-2b 键盘 focus 可达（抽查首卡）', false, '同上');
}

// ---- W0-3 同一世界实例（不重载跳页）----
// 自校准负向发现（bad mock 实测）：①navigate 计数在整页重载后新文档重置为 1，
// 根本抓不到跳页——换用 performance.timeOrigin（同文档恒定，重载必变）；
// ②进入失败时「哨兵仍在」是空转真（压根没走）——W0-3a/3b 以 enterOk 为前置门控，
// 门控不满足判 FAIL 记「无判据基础」，不放行 suspicious-PASS（§0.1 S5）。
const tOrigin0 = await page.evaluate(() => performance.timeOrigin);
await page.evaluate((m) => { window.__qa48_marker = m; }, MARKER);
let enterOk = false;
try { await page.click(SEL_ENTER, { timeout: 8000 }); enterOk = true; }
catch (e) { check('W0-3z 进入世界点击', false, String(e).slice(0, 120)); }
await wait(2000);
const worldIn = await page.$(SEL_WORLD_MARK);
check('W0-3c 世界视图元素在场（正断言：真进了世界）', !!worldIn, SEL_WORLD_MARK);
if (enterOk && worldIn) {
  const markerAlive = await page.evaluate(() => window.__qa48_marker ?? null);
  const tOrigin1 = await page.evaluate(() => performance.timeOrigin);
  check('W0-3a 进入世界后哨兵仍在（无整页重载）', markerAlive === MARKER, { markerAlive, expect: MARKER });
  check('W0-3b document timeOrigin 未变（同一文档=同一世界实例）',
    tOrigin0 !== null && tOrigin1 === tOrigin0, { tOrigin0, tOrigin1 });
} else {
  check('W0-3a 进入世界后哨兵仍在（无整页重载）', false, '前置未满足：未成功进入世界，判据空转不放行（S5）');
  check('W0-3b document timeOrigin 未变（同一文档=同一世界实例）', false, '同上，无判据基础记 FAIL 不记 PASS');
}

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
// favicon 噪音过滤须按 **资源 URL** 判定而非报错文本（自校准实证：playwright console.text()
// 只有 "Failed to load resource: … 404"，不含文件名；按 /favicon/ 匹配 text 会漏过滤，
// 反之过宽匹配会把真应用错误抹掉——双刃，故收紧到 location.url 且只放行 favicon.ico）。
const appErrors = consoleErrors.filter((e) => !/\/favicon\.ico(\?|$)/i.test(e));
check('W0-N0 全程 0 应用级 console error / pageerror（favicon.ico 噪音除外）', appErrors.length === 0, appErrors.slice(0, 3));

console.log(`\n===== ${checks.filter((c) => c.pass).length}/${checks.length} PASS =====`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
