// UI 设计稿自检：真实打开静态页，量视口占比 / 检查 JS 错误 / 交互开关生效 / 双主题截图
// 用法：node measure.js   （复用 asset-convert 的 playwright-core + 本机 Edge）
const { createRequire } = require('module');
const path = require('path');
const fs = require('fs');
const req = createRequire(path.join(__dirname, '..', 'asset-convert', 'test', 'noop.js'));
const { chromium } = req('playwright-core');

const FILE = 'file:///' + path.join(__dirname, 'index.html').replace(/\\/g, '/');
const OUT = path.join(__dirname, 'shots');
fs.mkdirSync(OUT, { recursive: true });

const ratioOf = page => page.evaluate(() => {
  const vp = document.querySelector('#viewport').getBoundingClientRect();
  return +((vp.width * vp.height) / (innerWidth * innerHeight) * 100).toFixed(1);
});

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = [];
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });

  await page.goto(FILE, { waitUntil: 'load' });
  await page.waitForTimeout(900);

  const m = await page.evaluate(() => {
    const vp = document.querySelector('#viewport').getBoundingClientRect();
    const total = innerWidth * innerHeight;
    const r = (vp.width * vp.height) / total * 100;
    return { vw: vp.width, vh: vp.height, innerW: innerWidth, innerH: innerHeight, ratio: +r.toFixed(1) };
  });

  // 关掉自动演示的告警横幅后再量（横幅只影响视口内覆盖，不改占比）
  await page.click('#warnClose').catch(() => {});

  // 展开 dock 后占比（#dockToggle）
  await page.click('#dockToggle');
  await page.waitForTimeout(280);
  const m2 = await ratioOf(page);
  const toggleLabelOpen = await page.textContent('#dockToggle');

  // 四页签：逐个切换并确认目标 pane 可见（display 生效）
  const tabs = {};
  for (const id of ['d-events', 'd-code', 'd-term', 'd-curve']) {
    await page.click(`.dock-tab[data-dock="${id}"]`);
    await page.waitForTimeout(60);
    tabs[id] = await page.evaluate(pid => {
      const p = document.querySelector('#' + pid);
      return p.classList.contains('on') && getComputedStyle(p).display !== 'none';
    }, id);
  }

  // 通道勾选：取消 shoulder_pan 后 figure 应被置灰（.lg.off）
  await page.click('#legend .lg[title] input[data-series="0"]', { force: true }).catch(async () => {
    await page.evaluate(() => document.querySelector('#legend input[data-series="0"]').click());
  });
  await page.waitForTimeout(80);
  const legendOff = await page.evaluate(() => document.querySelector('#legend input[data-series="0"]').closest('.lg').classList.contains('off'));
  await page.evaluate(() => document.querySelector('#legend input[data-series="0"]').click());   // 还原

  // 事件页签「跳到时刻」→ 时钟落到 1.900 s
  await page.click('.dock-tab[data-dock="d-events"]');
  await page.click('.ev .jump[data-jump="1.9"]');
  await page.waitForTimeout(60);
  const tAfterJump = await page.textContent('#sTime');

  // 等价代码页签：复制按钮点击不报错
  await page.click('.dock-tab[data-dock="d-code"]');
  await page.click('#btnCopyCode');
  await page.waitForTimeout(120);
  const copyLabel = await page.textContent('#btnCopyCode');

  // 色盲模拟开关（V-03）：body.cvd 生效且提示文案切换
  await page.click('.dock-tab[data-dock="d-curve"]');
  await page.click('#btnCvd');
  await page.waitForTimeout(80);
  const cvdOn = await page.evaluate(() => ({
    bodyClass: document.body.classList.contains('cvd'),
    note: document.querySelector('#cbNote').textContent,
  }));
  await page.click('#btnCvd');
  await page.waitForTimeout(60);

  // 内置 Python 编辑器抽屉（L-07）：打开 → 点运行 → 关闭
  await page.click('#btnEditor');
  await page.waitForTimeout(240);
  const editorOpen = await page.evaluate(() => {
    const el = document.querySelector('#editor');
    const r = el.getBoundingClientRect();
    return el.classList.contains('open') && r.left >= -1 && r.width > 300;
  });
  await page.click('#editorClose');
  await page.waitForTimeout(200);
  const editorClosed = await page.evaluate(() => !document.querySelector('#editor').classList.contains('open'));

  // 交互：播放 → 时间前进；单步；HOME
  await page.click('.dock-tab[data-dock="d-curve"]');
  const t0 = await page.textContent('#sTime');
  await page.click('#btnPlay');
  await page.waitForTimeout(420);
  await page.click('#btnPlay');
  const t1 = await page.textContent('#sTime');
  await page.click('#btnStep');
  const t2 = await page.textContent('#sTime');
  await page.click('#btnHome');
  const t3 = await page.textContent('#sTime');

  // 告警横幅
  await page.click('#btnWarn');
  await page.waitForTimeout(320);
  const warnShown = await page.evaluate(() => {
    const w = document.querySelector('#warn');
    return w.classList.contains('show') && getComputedStyle(w).opacity === '1';
  });

  // 右栏页签切换
  await page.click('.tab[data-pane="p-sensor"]');
  const sensorOn = await page.evaluate(() => document.querySelector('#p-sensor').classList.contains('on'));

  // 评分面板（L-06）：切到评分页签，确认「仅同引擎内可比」提示在面板内可见
  await page.click('.tab[data-pane="p-score"]');
  await page.waitForTimeout(80);
  const scoreNote = await page.evaluate(() => {
    const el = document.querySelector('#p-score .score-note');
    return !!el && el.textContent.includes('仅同引擎内可比') && getComputedStyle(el).display !== 'none';
  });

  // 收回报警 + 折叠 dock → 默认态截图
  await page.click('#warnClose').catch(() => {});
  await page.click('.tab[data-pane="p-info"]');
  await page.click('#dockToggle');
  await page.waitForTimeout(280);
  await page.screenshot({ path: path.join(OUT, 'dark-1440x900.png') });

  // 浅色主题
  await page.click('#btnTheme');
  await page.waitForTimeout(260);
  await page.screenshot({ path: path.join(OUT, 'light-1440x900.png') });

  // 展开曲线（浅色）
  await page.click('#dockToggle');
  await page.waitForTimeout(320);
  await page.screenshot({ path: path.join(OUT, 'light-curve-open.png') });

  // 事件页签（浅色）留档
  await page.click('.dock-tab[data-dock="d-events"]');
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(OUT, 'light-events.png') });

  // 等价代码页签（深色）留档
  await page.click('#btnTheme');
  await page.waitForTimeout(260);
  await page.click('.dock-tab[data-dock="d-code"]');
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(OUT, 'dark-code.png') });

  const report = {
    file: FILE, viewport: { w: 1440, h: 900 },
    viewport_ratio_default_pct: m.ratio,
    viewport_ratio_dock_open_pct: m2,
    viewport_box: { w: Math.round(m.vw), h: Math.round(m.vh) },
    dock_toggle_label_when_open: toggleLabelOpen,
    dock_tabs_visible: tabs,
    legend_series_toggle_off: legendOff,
    event_jump_to_1_9s: tAfterJump,
    copy_code_button_label_after_click: copyLabel,
    cvd_sim: cvdOn,
    editor_drawer: { opened: editorOpen, closed_after_click: editorClosed },
    sim_time_flow: { t0, t1, t2_after_step: t2, t3_after_home: t3 },
    warn_visible: warnShown, sensor_tab_switch: sensorOn, score_panel_cross_engine_note: scoreNote,
    js_errors: errs,
  };
  fs.writeFileSync(path.join(__dirname, 'measure_report.json'), JSON.stringify(report, null, 1));
  console.log(JSON.stringify(report, null, 1));
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(2); });
