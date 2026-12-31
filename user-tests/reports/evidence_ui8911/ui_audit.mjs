// 外部用户视角 · 页面可编程审计（文本/布局/交互面 + WS 资产交叉核验）
import path from 'node:path';
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { chromium } = require('C:/Users/XUN/WorkBuddy/2026-12-29-18-08-13/spike/asset-convert/test/node_modules/playwright-core');
const OUT = 'C:/Users/XUN/WorkBuddy/lulu-wt-qaapi/temp/ui_shots';
const BASE = 'http://127.0.0.1:8911';

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
  args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const findings = {};

const AUDIT_FN = () => {
  const out = { textBlocks: [], buttons: [], overlaps: [], overflowX: [], tinyFont: [], brokenImgs: [], inputs: [], hiddenNav: [], canvas: null, title: document.title };
  // 可见文本块（含被截断检测）
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode.textContent.trim();
    if (!t || seen.has(t)) continue;
    const el = walker.currentNode.parentElement;
    if (!el || el.tagName === 'SCRIPT' || el.tagName === 'STYLE') continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    seen.add(t);
    const clipped = el.scrollWidth > el.clientWidth + 2 && getComputedStyle(el).overflow === 'hidden';
    if (out.textBlocks.length < 220)
      out.textBlocks.push({ t: t.slice(0, 120), x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), clipped, fsz: getComputedStyle(el).fontSize });
  }
  // 按钮/可点面
  for (const b of document.querySelectorAll('button,select,input,a')) {
    const r = b.getBoundingClientRect();
    const cs = getComputedStyle(b);
    out.buttons.push({ tag: b.tagName, label: (b.innerText || b.title || b.id || b.name || '').trim().slice(0, 40),
      vis: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden', disabled: b.disabled === true,
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] });
    if (b.tagName === 'INPUT') out.inputs.push({ type: b.type, id: b.id, min: b.min, max: b.max, value: b.value });
  }
  // 视口右侧溢出（布局乱的硬指标）
  const vw = document.documentElement.clientWidth;
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.right > vw + 4 && getComputedStyle(el).position !== 'fixed') {
      const cs = getComputedStyle(el); if (cs.overflow === 'auto' || cs.overflowX === 'auto') continue;
      if (out.overflowX.length < 15) out.overflowX.push({ id: el.id || el.className?.toString().slice(0, 30) || el.tagName, right: Math.round(r.right) });
    }
  }
  // 文字小于 11px
  for (const b of out.textBlocks) { if (parseFloat(b.fsz) < 11 && out.tinyFont.length < 10) out.tinyFont.push(b); }
  // 破图
  for (const im of document.querySelectorAll('img')) if (im.complete && im.naturalWidth === 0) out.brokenImgs.push(im.src);
  // canvas 状态
  const c = document.querySelector('canvas');
  if (c) { const r = c.getBoundingClientRect(); out.canvas = { css: [Math.round(r.width), Math.round(r.height)], buf: [c.width, c.height] }; }
  // 导航可达面 vs 实际页面
  out.navLinks = [...document.querySelectorAll('#pageNav a,nav a')].map(a => a.getAttribute('href'));
  return out;
};

for (const [name, url] of [['index', '/index.html'], ['live', '/live.html'], ['hero', '/hero.html']]) {
  await page.goto(BASE + url, { waitUntil: 'load' });
  await page.waitForTimeout(3800);
  findings[name] = await page.evaluate(AUDIT_FN);
  console.log('AUDITED', name, 'texts=', findings[name].textBlocks.length, 'btns=', findings[name].buttons.length,
    'overflowX=', findings[name].overflowX.length, 'tiny=', findings[name].tinyFont.length,
    'nav=', JSON.stringify(findings[name].navLinks));
}

// ---- WS 资产交叉：live 页 8675 首帧 scene 消息 ----
findings.ws_assets = await page.evaluate(async () => {
  return await new Promise((res) => {
    const ws = new WebSocket('ws://127.0.0.1:8675');
    const got = [];
    const timer = setTimeout(() => { ws.close(); res(got.slice(0, 2)); }, 9000);
    ws.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === 'scene') {
        got.push({
          assets: (d.assets || []).map(a => ({ asset_id: a.asset_id, license: a.license, meshes: (a.meshes || []).map(x => [x.name, x.url, x.triangles]) })),
          bodies: (d.bodies || []).map(b => ({ name: b.name || b.id, geom: b.geom_type ?? b.shape ?? null })),
          engine: d.engine, scene_id: d.scene_id,
          has_assets_field: 'assets' in d,
        });
        clearTimeout(timer); ws.close(); res(got);
      }
    };
    ws.onerror = () => { clearTimeout(timer); res([{ error: 'ws error' }]); };
  });
});
console.log('WS scene captured:', JSON.stringify(findings.ws_assets).slice(0, 300));

fs.writeFileSync(`${OUT}/audit.json`, JSON.stringify(findings, null, 2), 'utf-8');
await browser.close();
console.log('DONE');
