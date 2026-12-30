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
  const box = await p.locator('#cube1').boundingBox();
  console.log('cube1 box', JSON.stringify(box));
  // 1) 拖到桌面内（右下 80px）
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2 + 20, { steps: 6 });
  await p.mouse.up();
  await p.waitForTimeout(150);
  const after = await p.evaluate(() => ({
    transform: document.querySelector('#cube1').getAttribute('transform'),
    cls: document.querySelector('#cube1').getAttribute('class'),
    revStatus: [...document.querySelectorAll('.sitem b')].map(b => b.textContent).find(t => /revision/.test(t)),
    hint: document.querySelector('#dragHint').textContent,
    hintShown: document.querySelector('#dragHint').classList.contains('show'),
  }));
  console.log('after drag in table:', JSON.stringify(after));

  // 2) 拖到桌面外（上方远处 → 冲突）
  await p.mouse.move(box.x + box.width / 2 + 80, box.y + box.height / 2 + 20);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width / 2 + 80, box.y - 200, { steps: 6 });
  await p.mouse.up();
  await p.waitForTimeout(120);
  const after2 = await p.evaluate(() => ({
    transform: document.querySelector('#cube1').getAttribute('transform'),
    cls: document.querySelector('#cube1').getAttribute('class'),
    hint: document.querySelector('#dragHint').textContent,
    hintBad: document.querySelector('#dragHint').classList.contains('bad'),
  }));
  console.log('after drag out:', JSON.stringify(after2));

  // 3) 删除确认 + 撤销
  await p.click('#p-prop .btn:has-text("删除物件")');
  const armed = await p.textContent('#p-prop .btn:has-text("确认删除")');
  await p.click('#p-prop .btn:has-text("确认删除")');
  await p.waitForTimeout(100);
  const deleted = await p.evaluate(() => ({ disp: document.querySelector('#cube1').style.display, rev: [...document.querySelectorAll('.sitem b')].map(b => b.textContent).find(t => /revision/.test(t)) }));
  await p.click('#p-prop .btn:has-text("撤销编辑")');
  await p.waitForTimeout(100);
  const undone = await p.evaluate(() => ({ disp: document.querySelector('#cube1').style.display, rev: [...document.querySelectorAll('.sitem b')].map(b => b.textContent).find(t => /revision/.test(t)) }));
  console.log('delete armed:', armed, 'deleted:', JSON.stringify(deleted), 'undone:', JSON.stringify(undone));
  await p.screenshot({ path: path.join(__dirname, 'shots', 'dark-prop-drag.png') });
  console.log('errors', errs);
  await b.close();
})();
