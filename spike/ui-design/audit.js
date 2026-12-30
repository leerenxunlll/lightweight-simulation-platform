// 布局审计：多分辨率视口占比 / 横向溢出 / 文本裁剪 / 对比度 / 文案红线扫描
const { createRequire } = require('module');
const path = require('path');
const fs = require('fs');
const req = createRequire(path.join(__dirname, '..', 'asset-convert', 'test', 'noop.js'));
const { chromium } = req('playwright-core');
const FILE = 'file:///' + path.join(__dirname, 'index.html').replace(/\\/g, '/');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage();
  const errs = [];
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  await page.goto(FILE, { waitUntil: 'load' });
  await page.waitForTimeout(600);

  const out = { ratios: {}, overflow: {}, clipped: {}, redlines: {}, contrast: {}, errors: errs };
  for (const [w, h] of [[1280, 800], [1366, 768], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(220);
    const r = await page.evaluate(() => {
      const vp = document.querySelector('#viewport').getBoundingClientRect();
      const de = document.documentElement;
      const clipped = [];
      for (const el of document.querySelectorAll('#app *:not(svg *)')) {
        const cs = getComputedStyle(el);
        if (cs.overflow === 'visible' && el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0 && el.children.length === 0) {
          clipped.push((el.id || el.className || el.tagName) + ' ' + el.scrollWidth + '>' + el.clientWidth);
        }
      }
      return {
        ratio: +((vp.width * vp.height) / (innerWidth * innerHeight) * 100).toFixed(1),
        hScroll: de.scrollWidth > innerWidth,
        scrollW: de.scrollWidth, innerW: innerWidth,
        clipped: clipped.slice(0, 8),
      };
    });
    out.ratios[`${w}x${h}`] = r.ratio;
    out.overflow[`${w}x${h}`] = { hScroll: r.hScroll, scrollW: r.scrollW, innerW: r.innerW };
    if (r.clipped.length) out.clipped[`${w}x${h}`] = r.clipped;
  }

  // 红线文案扫描（P-01 / G-06 / M-01）
  const text = await page.evaluate(() => document.body.innerText);
  out.redlines = {
    has_low_spec_claim: /低配也能|低配也流畅|低配流畅/.test(text),
    has_minutes_promise: /\d+\s*分钟上手|分钟上手|15\s*分钟/.test(text),
    has_blockly_entry: null, // 见下：仅允许出现在「无积木编辑器（FR-04 REMOVED）」声明句中
    has_mock_claim: /像素级渲染|物理精确渲染|与 MuJoCo 原生渲染一致/.test(text),
  };

  // 对比度（正文三级文字 + 强调）
  await page.setViewportSize({ width: 1440, height: 900 });
  const contrast = await page.evaluate(() => {
    const lum = (c) => {
      const m = c.match(/\d+(\.\d+)?/g).slice(0, 3).map(Number).map(v => {
        v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2];
    };
    const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return +(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05))).toFixed(2); };
    const probe = (sel, bgSel) => {
      const el = document.querySelector(sel);
      const bg = document.querySelector(bgSel);
      if (!el) return null;
      return ratio(getComputedStyle(el).color, getComputedStyle(bg).backgroundColor);
    };
    const r = { dark: {}, light: {} };
    for (const theme of ['dark', 'light']) {
      document.documentElement.setAttribute('data-theme', theme);
      r[theme] = {
        tx_on_bg1: probe('.phead', '#left'),
        tx2_on_bg1: probe('.hint', '#right'),
        tx3_on_bg1: probe('.snote', '#left') || probe('.cbnote', '#dock'),
      };
    }
    document.documentElement.setAttribute('data-theme', 'dark');
    return r;
  });
  out.contrast = contrast;
  fs.writeFileSync(path.join(__dirname, 'audit_report.json'), JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out, null, 1));
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(2); });
