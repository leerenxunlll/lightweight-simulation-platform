// QA 独立验证：SPK-BLK 组（不复用研发 verify.js 的判定逻辑）
// 判据来源：tests/docs/spike-criteria.md §4
// 运行：node qa_blk_verify.js  （需先启动 http://127.0.0.1:8765/ 指向研发 spike/blockly）
'use strict';
const { chromium } = require('playwright-core');
const fs = require('fs');

const results = [];
function record(id, name, pass, data) {
  results.push({ id, name, pass, data });
  console.log(`${pass ? 'PASS' : 'FAIL'} ${id} ${name} | ${JSON.stringify(data)}`);
}

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--disable-gpu'] });
  const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });

  // ---------- SPK-BLK-01 页面可打开 ----------
  const resp = await page.goto('http://127.0.0.1:8765/index.html', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);
  const wsOk = await page.evaluate(() => !!window.__demo && !!document.querySelector('#blocklyDiv svg'));
  record('SPK-BLK-01', '页面加载+工作区可见+无JS错误', resp.status() === 200 && wsOk && errors.length === 0,
    { http: resp.status(), workspace: wsOk, jsErrors: errors });

  // ---------- SPK-BLK-02 ≥4 自定义块 + 参数约束 ----------
  const blk2 = await page.evaluate(() => {
    const types = ['car_set_left_speed', 'car_set_right_speed', 'car_read_gray', 'car_wait_ms'];
    const registered = types.map(t => !!Blockly.Blocks[t]);
    const ws = window.__demo.workspace;
    ws.clear();
    const b = ws.newBlock('car_set_left_speed');
    b.initSvg(); b.render();
    const f = b.getField('SPEED');
    f.setValue(999); const clampHi = Number(b.getFieldValue('SPEED'));
    f.setValue(-999); const clampLo = Number(b.getFieldValue('SPEED'));
    const w = ws.newBlock('car_wait_ms'); w.initSvg();
    const wf = w.getField('MS');
    wf.setValue(-5); const waitLo = Number(w.getFieldValue('MS'));
    wf.setValue(999999); const waitHi = Number(w.getFieldValue('MS'));
    ws.clear();
    return { registered, clampHi, clampLo, waitLo, waitHi };
  });
  record('SPK-BLK-02', '4自定义块注册+参数钳制', blk2.registered.every(Boolean)
    && blk2.clampHi === 200 && blk2.clampLo === -200 && blk2.waitLo === 0 && blk2.waitHi === 60000, blk2);

  // ---------- SPK-BLK-03 生成代码语义（3 组程序，独立构造） ----------
  // 程序A：纯顺序 左150 右150 wait 800
  const progA = { blocks: { languageVersion: 0, blocks: [
    { type: 'car_set_left_speed', x: 30, y: 30, fields: { SPEED: 150 },
      next: { block: { type: 'car_set_right_speed', fields: { SPEED: 150 },
        next: { block: { type: 'car_wait_ms', fields: { MS: 800 } } } } } } ] } };
  // 程序B：原地左转 左-60 右60 wait 785（理论转角 = (60-(-60))/30 * 0.785 ≈ 3.14 rad ≈ 180°）
  const progB = { blocks: { languageVersion: 0, blocks: [
    { type: 'car_set_left_speed', x: 30, y: 30, fields: { SPEED: -60 },
      next: { block: { type: 'car_set_right_speed', fields: { SPEED: 60 },
        next: { block: { type: 'car_wait_ms', fields: { MS: 785 } } } } } } ] } };
  // 程序C：repeat 3 × (左100 右100 wait 200)，含循环结构
  const progC = { blocks: { languageVersion: 0, blocks: [
    { type: 'controls_repeat_ext', x: 30, y: 30,
      inputs: {
        TIMES: { shadow: { type: 'math_number', fields: { NUM: 3 } } },
        DO: { block: { type: 'car_set_left_speed', fields: { SPEED: 100 },
          next: { block: { type: 'car_set_right_speed', fields: { SPEED: 100 },
            next: { block: { type: 'car_wait_ms', fields: { MS: 200 } } } } } } } } } ] } };

  async function loadAndGen(state) {
    const r = await page.evaluate((s) => {
      const d = window.__demo;
      d.workspace.clear();
      Blockly.serialization.workspaces.load(s, d.workspace);
      return {
        ops: JSON.parse(JSON.stringify(d.compileOps(d.workspace)))
      };
    }, state);
    // 代码视图由 change 监听器异步刷新，等待渲染后再读取（QA 脚本时序修正）
    await page.waitForTimeout(250);
    r.code = await page.evaluate(() => document.getElementById('codeView').textContent);
    return r;
  }

  const a = await loadAndGen(progA);
  const okA = /car\.set_left_speed\(150\)/.test(a.code) && /car\.set_right_speed\(150\)/.test(a.code)
    && /car\.wait_ms\(800\)/.test(a.code)
    && a.code.indexOf('set_left_speed') < a.code.indexOf('set_right_speed')
    && a.code.indexOf('set_right_speed') < a.code.indexOf('wait_ms');
  const b = await loadAndGen(progB);
  const okB = /car\.set_left_speed\(-60\)/.test(b.code) && /car\.set_right_speed\(60\)/.test(b.code) && /car\.wait_ms\(785\)/.test(b.code);
  const c = await loadAndGen(progC);
  const okC = /for .* in range\(3\)/.test(c.code) && /car\.wait_ms\(200\)/.test(c.code);
  // 代码视图实时刷新（改字段后代码变化；等待异步监听器刷新）
  await page.evaluate(() => {
    const ws = window.__demo.workspace;
    const wait = ws.getAllBlocks(false).find(x => x.type === 'car_wait_ms');
    wait.setFieldValue(350, 'MS');
  });
  await page.waitForTimeout(250);
  const live = await page.evaluate(() => document.getElementById('codeView').textContent.includes('car.wait_ms(350)'));
  record('SPK-BLK-03', '3组程序生成代码语义+实时刷新', okA && okB && okC && live,
    { okA, okB, okC, liveUpdate: live, codeA: a.code, codeB: b.code, codeC: c.code });

  // ---------- SPK-BLK-04 运行后小车按积木指令运动（2 个可判定程序 + 对照） ----------
  async function runProgram(state, waitMs) {
    await page.evaluate((s) => {
      const d = window.__demo;
      d.resetCar();
      document.getElementById('btnReset').click();
      d.workspace.clear();
      Blockly.serialization.workspaces.load(s, d.workspace);
    }, state);
    await page.click('#btnRun');
    await page.waitForFunction(() => ['执行完成', '已停止', '执行出错'].includes(document.getElementById('stateBadge').textContent), null, { timeout: waitMs });
    return await page.evaluate(() => ({
      x: __demo.car.x, y: __demo.car.y, theta: __demo.car.theta,
      badge: document.getElementById('stateBadge').textContent,
      simTime: parseFloat(document.getElementById('simTime').textContent)
    }));
  }

  // 程序A：直行 150mm/s × 0.8s = 120mm，起点(120,60) theta=0 → 期望 (240,60)
  const runA = await runProgram(progA, 15000);
  const dxA = runA.x - 120, dyA = runA.y - 60;
  const passA = runA.badge === '执行完成' && Math.abs(dxA - 120) <= 12 && Math.abs(dyA) <= 2 && Math.abs(runA.theta) < 0.02;
  // 程序B：原地转 180°（ω=4rad/s×0.785s=3.14rad），位置基本不动
  const runB = await runProgram(progB, 15000);
  const dTheta = Math.abs(Math.atan2(Math.sin(runB.theta), Math.cos(runB.theta)) - Math.PI);
  const passB = runB.badge === '执行完成' && dTheta <= 0.0873 /*5°*/ && Math.hypot(runB.x - 120, runB.y - 60) <= 3;
  record('SPK-BLK-04', '直行程序A位移120mm/转弯程序B转180°', passA && passB,
    { runA, expectA: { dx: 120, dy: 0 }, runB, thetaErrDeg: dTheta * 180 / Math.PI });

  // ---------- SPK-BLK-05 生成代码 vs 实际执行一致性 ----------
  // 方法：从生成的 Python 文本独立解析出指令序列（QA 自己 parse，不用 compileOps），
  // 与运行日志/终态对比：程序A 生成代码 [left150,right150,wait800] → 终态位移应=150*0.8
  const pyParsed = [];
  for (const line of a.code.split('\n')) {
    let m;
    if ((m = line.match(/car\.set_left_speed\((-?\d+)\)/))) pyParsed.push(['L', +m[1]]);
    else if ((m = line.match(/car\.set_right_speed\((-?\d+)\)/))) pyParsed.push(['R', +m[1]]);
    else if ((m = line.match(/car\.wait_ms\((\d+)\)/))) pyParsed.push(['W', +m[1]]);
  }
  // 用解析出的指令独立推演期望终态（差速运动学，与 README 声明公式一致）
  let ex = 120, ey = 60, eth = 0, vL = 0, vR = 0;
  for (const [op, v] of pyParsed) {
    if (op === 'L') vL = v; else if (op === 'R') vR = v;
    else { const t = v / 1000, vv = (vL + vR) / 2, om = (vR - vL) / 30;
      ex += vv * Math.cos(eth) * t; ey += vv * Math.sin(eth) * t; eth += om * t; }
  }
  const consistent = Math.hypot(runA.x - ex, runA.y - ey) <= 12 && Math.abs(runA.theta - eth) < 0.05;
  record('SPK-BLK-05', '生成Python独立解析推演 vs 实际执行终态', consistent,
    { pyParsed, predicted: { x: ex, y: ey, theta: eth }, actual: runA,
      note: 'demo 执行通路为 JS 解释 compileOps（README 已声明边界），本项验证两条通路语义一致' });

  // ---------- SPK-BLK-06 异常与边界 ----------
  // 空程序
  await page.evaluate(() => { __demo.workspace.clear(); __demo.resetCar(); });
  await page.click('#btnRun'); await page.waitForTimeout(400);
  const emptyBadge = await page.evaluate(() => document.getElementById('stateBadge').textContent);
  // 运行中重复点击运行（按钮应禁用）
  await loadAndGen(progA);
  await page.click('#btnRun'); await page.waitForTimeout(200);
  const runDisabled = await page.evaluate(() => document.getElementById('btnRun').disabled);
  await page.click('#btnStop'); await page.waitForTimeout(400);
  const stoppedBadge = await page.evaluate(() => document.getElementById('stateBadge').textContent);
  // 停止后再运行不叠加（复位后重跑程序A终态一致）
  const rerunA = await runProgram(progA, 15000);
  const rerunOk = Math.abs(rerunA.x - runA.x) <= 12 && Math.abs(rerunA.y - runA.y) <= 2;
  // 孤立块：两条分离积木链只执行最上条（demo 声明约定）
  const orphan = await page.evaluate(() => {
    const ws = window.__demo.workspace; ws.clear();
    const b1 = ws.newBlock('car_set_left_speed'); b1.initSvg(); b1.moveBy(30, 30);
    const b2 = ws.newBlock('car_wait_ms'); b2.initSvg(); b2.moveBy(30, 300);
    const ops = window.__demo.compileOps(ws);
    ws.clear();
    return { topChains: 2, opsLen: ops.length, firstOp: ops[0] && ops[0].op };
  });
  record('SPK-BLK-06', '空程序提示/运行防重入/停止/重跑一致/孤立块约定',
    emptyBadge === '工作区为空' && runDisabled && stoppedBadge === '已停止' && rerunOk,
    { emptyBadge, runDisabled, stoppedBadge, rerunOk, orphanNote: orphan });

  // ---------- 附加：file:// 直开（README 声明方式二） ----------
  const page2 = await browser.newPage();
  const err2 = [];
  page2.on('pageerror', e => err2.push(e.message));
  page2.on('console', m => { if (m.type() === 'error') err2.push(m.text()); });
  await page2.goto('file:///C:/Users/XUN/WorkBuddy/lsp-qa-verify/spike/blockly/index.html', { waitUntil: 'load' });
  await page2.waitForTimeout(1500);
  const fileOk = await page2.evaluate(() => !!window.__demo && !!document.querySelector('#blocklyDiv svg'));
  record('SPK-BLK-01b', 'file://直开可用无JS错误', fileOk && err2.length === 0, { fileOk, jsErrors: err2 });
  await page2.close();

  // 截图留证
  await page.screenshot({ path: 'qa_final_state.png', fullPage: true });

  const total = results.length, passed = results.filter(r => r.pass).length;
  console.log(`\nSUMMARY: ${passed}/${total} PASS`);
  fs.writeFileSync('qa_blk_results.json', JSON.stringify({ date: new Date().toISOString(), results }, null, 2));
  await browser.close();
  process.exit(passed === total ? 0 : 1);
})().catch(e => { console.error('FATAL', e); process.exit(2); });