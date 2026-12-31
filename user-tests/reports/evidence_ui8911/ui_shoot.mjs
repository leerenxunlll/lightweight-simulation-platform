// 外部用户视角逐屏截图（playwright-core + Edge 无头，抄 verify.mjs 先例路径）
import path from 'node:path';
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const PW = 'C:/Users/XUN/WorkBuddy/2026-12-29-18-08-13/spike/asset-convert/test/node_modules/playwright-core';
const { chromium } = require(PW);
const OUT = 'C:/Users/XUN/WorkBuddy/lulu-wt-qaapi/temp/ui_shots';
fs.mkdirSync(OUT, { recursive: true });
const BASE = 'http://127.0.0.1:8911';

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
  args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errs = [];
page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') errs.push(`[${m.type()}] ${m.text().slice(0, 160)}`); });
page.on('pageerror', e => errs.push(`[pageerror] ${String(e).slice(0, 160)}`));

const report = {};
async function shoot(name, url, waitMs = 2600, extra = null) {
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForTimeout(waitMs);
  if (extra) await extra();
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: false });
  const info = await page.evaluate(() => ({
    title: document.title,
    bodyText: document.body.innerText.slice(0, 400),
    scrollH: document.documentElement.scrollHeight,
    canvasN: document.querySelectorAll('canvas').length,
    btns: [...document.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean).slice(0, 30),
  }));
  report[name] = { url, ...info };
  console.log('SHOT', name, JSON.stringify({ title: info.title, canvasN: info.canvasN, btnsN: info.btns.length }));
}

// 1) 主页（回放页）
await shoot('01_index', `${BASE}/index.html`, 4000);
// 信息条展开
await shoot('02_index_infobar', `${BASE}/index.html`, 3000, async () => {
  const t = await page.$('#infoBar [id*="toggle"], #infoToggle, .lead a, #infoBar b');
  try { await page.click('#infoBar .lead'); } catch {}
  try { await page.evaluate(() => { const b = document.querySelector('#infoBar'); if (b) b.hidden = false; }); } catch {}
});
// 2) live 实时页
await shoot('03_live', `${BASE}/live.html`, 4000);
// 3) hero 页（如导航可达）
await shoot('04_hero', `${BASE}/hero.html`, 4000);

// 主页交互采样：时间轴拖到中段 + 阶段按钮
await page.goto(`${BASE}/index.html`, { waitUntil: 'load' });
await page.waitForTimeout(3500);
try {
  const sl = await page.$('input[type=range]');
  if (sl) { await sl.evaluate(e => { e.value = String(Math.round(+e.max * 0.55)); e.dispatchEvent(new Event('input', { bubbles: true })); }); }
} catch {}
await page.waitForTimeout(1500);
await page.screenshot({ path: `${OUT}/05_index_seek.png` });
report._console_errs = errs.slice(0, 40);
fs.writeFileSync(`${OUT}/report.json`, JSON.stringify(report, null, 2), 'utf-8');
console.log('ERRS', errs.length);
await browser.close();
