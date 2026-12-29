// 自动化验证：Blockly demo 全链路（用本机 Edge，无独显环境）
const { chromium } = require('playwright-core');

(async () => {
  const browser = await chromium.launch({
    channel: 'msedge',
    headless: true,
    args: ['--disable-gpu']
  });
  const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });

  await page.goto('http://127.0.0.1:8765/index.html', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);

  // 1. Blockly 工作区加载 + 预置程序
  const blockCount = await page.evaluate(() => window.__demo.workspace.getAllBlocks(false).length);
  console.log('CHECK1 工作区积木数:', blockCount, blockCount >= 8 ? 'PASS' : 'FAIL');

  // 2. 中文界面（工具箱第一个积木标签）
  const toolboxText = await page.evaluate(() => document.querySelector('.blocklyFlyout')?.textContent || '');
  console.log('CHECK2 工具箱含中文标签:', toolboxText.includes('设置左轮速度') ? 'PASS' : 'FAIL', '|', toolboxText.slice(0, 60));

  // 3. Python 代码生成
  const code = await page.evaluate(() => document.getElementById('codeView').textContent);
  console.log('CHECK3 生成Python:\n' + code);
  const codeOk = code.includes('car.set_left_speed') && code.includes('car.read_gray()') && code.includes('for') && code.includes('if');
  console.log('CHECK3 判定:', codeOk ? 'PASS' : 'FAIL');

  // 4. 自定义积木 4 个全部注册
  const types = await page.evaluate(() => ['car_set_left_speed','car_set_right_speed','car_read_gray','car_wait_ms'].map(t => !!Blockly.Blocks[t]));
  console.log('CHECK4 四个自定义积木注册:', types.every(Boolean) ? 'PASS' : 'FAIL', types);

  // 5. 灰度采样：起点在赛道上应读到暗值；把车挪到空白区应读到 255
  const grayOnTrack = await page.evaluate(() => window.__demo.sampleGray());
  const grayOffTrack = await page.evaluate(() => { const d = window.__demo; const save = {x:d.car.x,y:d.car.y,t:d.car.theta}; d.car.x=280; d.car.y=150; d.car.theta=0; const g=d.sampleGray(); Object.assign(d.car, save); return g; });
  console.log('CHECK5 灰度采样 线上:', grayOnTrack, '空白:', grayOffTrack, (grayOnTrack < 128 && grayOffTrack > 200) ? 'PASS' : 'FAIL');

  // 截图：初始状态
  await page.screenshot({ path: 'shot1_initial.png' });

  // 6. 点击运行，验证小车运动（等待执行完成，最多 40s）
  const before = await page.evaluate(() => ({x: __demo.car.x, y: __demo.car.y}));
  await page.click('#btnRun');
  await page.waitForTimeout(3000);
  const mid = await page.evaluate(() => ({x: __demo.car.x, y: __demo.car.y, badge: document.getElementById('stateBadge').textContent}));
  console.log('CHECK6 运行3秒后 位置:', JSON.stringify(before), '->', JSON.stringify(mid));
  await page.screenshot({ path: 'shot2_running.png' });

  // 等待完成
  await page.waitForFunction(() => ['执行完成','已停止','执行出错'].includes(document.getElementById('stateBadge').textContent), null, { timeout: 60000 });
  const final = await page.evaluate(() => ({
    x: __demo.car.x, y: __demo.car.y, theta: __demo.car.theta,
    badge: document.getElementById('stateBadge').textContent,
    time: document.getElementById('simTime').textContent,
    trailLen: __demo.car.trail.length
  }));
  console.log('CHECK6 最终状态:', JSON.stringify(final));
  const moved = Math.hypot(final.x - before.x, final.y - before.y) > 30;
  console.log('CHECK6 小车确实运动:', moved ? 'PASS' : 'FAIL', '| 状态:', final.badge);
  await page.screenshot({ path: 'shot3_done.png' });

  // 7. 复位
  await page.click('#btnReset');
  await page.waitForTimeout(300);
  const afterReset = await page.evaluate(() => ({x: __demo.car.x, y: __demo.car.y, badge: document.getElementById('stateBadge').textContent}));
  console.log('CHECK7 复位:', JSON.stringify(afterReset), (afterReset.x === 120 && afterReset.y === 60) ? 'PASS' : 'FAIL');

  // 8. 空工作区提示
  await page.evaluate(() => __demo.workspace.clear());
  await page.waitForTimeout(300);
  await page.click('#btnRun');
  await page.waitForTimeout(300);
  const emptyBadge = await page.evaluate(() => document.getElementById('stateBadge').textContent);
  console.log('CHECK8 空工作区运行提示:', emptyBadge, emptyBadge === '工作区为空' ? 'PASS' : 'FAIL');

  console.log('页面JS错误:', errors.length === 0 ? '无' : errors.join('\n'));
  await browser.close();
})().catch(e => { console.error('VERIFY FAILED:', e); process.exit(1); });