const { createRequire } = require('module');
const path = require('path');
const req = createRequire(path.join(__dirname, '..', 'asset-convert', 'test', 'noop.js'));
const { chromium } = req('playwright-core');
(async () => {
  const b = await chromium.launch({ channel: 'msedge', headless: true });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('file:///' + path.join(__dirname, 'index.html').replace(/\\/g, '/'));
  await p.waitForTimeout(600);
  await p.click('#warnClose').catch(() => {});
  await p.click('.tab[data-pane="p-prop"]');
  await p.click('#btnRotate'); await p.waitForTimeout(120);
  const r1 = await p.evaluate(() => ({ tf: document.querySelector('#cube1').getAttribute('transform'), rev: [...document.querySelectorAll('.sitem b')].map(b => b.textContent).find(t => /revision/.test(t)) }));
  await p.click('#btnCopyObj'); await p.waitForTimeout(120);
  const r2 = await p.evaluate(() => ({ copies: document.querySelectorAll('#cube1_copy').length, rev: [...document.querySelectorAll('.sitem b')].map(b => b.textContent).find(t => /revision/.test(t)), hint: document.querySelector('#dragHint').textContent }));
  console.log(JSON.stringify({ r1, r2, errs }));
  await b.close();
})();
