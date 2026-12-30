const { createRequire } = require('module');
const path = require('path');
const req = createRequire(path.join(__dirname, '..', 'asset-convert', 'test', 'noop.js'));
const { chromium } = req('playwright-core');
(async () => {
  const b = await chromium.launch({ channel: 'msedge', headless: true });
  const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('file:///' + path.join(__dirname, 'index.html').replace(/\\/g, '/'));
  await p.waitForTimeout(700);
  await p.click('#warnClose').catch(() => {});
  await p.click('.tab[data-pane="p-prop"]');
  const before = await p.evaluate(() => document.querySelector('#d-code .code pre:nth-of-type(8)') ? null : [...document.querySelectorAll('#d-code .code pre')].map(x => x.textContent).filter(t => /add_box|rev/.test(t)));
  const box = await p.locator('#cube1').boundingBox();
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2 + 20, { steps: 6 });
  await p.mouse.up();
  await p.waitForTimeout(150);
  const after = await p.evaluate(() => ({
    code: [...document.querySelectorAll('#d-code .code pre')].map(x => x.textContent).filter(t => /add_box|rev/.test(t)),
    propPos: [...document.querySelectorAll('#p-prop .kv-row')].filter(r => r.querySelector('.k')?.textContent === '位置').map(r => r.querySelector('.v').textContent)[0],
    propRev: [...document.querySelectorAll('#p-prop .kv-row')].filter(r => r.querySelector('.k')?.textContent === 'revision').map(r => r.querySelector('.v').textContent)[0],
  }));
  console.log('BEFORE', JSON.stringify(before));
  console.log('AFTER', JSON.stringify(after));
  console.log('error', errs);
  await b.close();
})();
