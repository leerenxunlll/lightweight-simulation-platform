// MJCF→three.js 转换器预验证：数值一致性 + LOD0 帧率矩阵 + 对比截图
// 用本机 Edge（无独显环境，ANGLE→D3D11→Radeon 780M 核显）
// 用法：node test/verify.js <web_dir_name> <label> [--bench]
//   node test/verify.js web ur5e --bench
// 凭证保护（FE-CONVERT-001 §6 第 10 项，M1 管线通用约束样板）：
//   results.json 是 bench 原始凭证，仅由真实 --bench 运行产生；
//   无 --bench 的校验运行写独立 results_verify.json，绝不触碰 results.json。
//   双保险：--bench 运行若 bench 为空（全部失败），拒写 results.json。
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const WEB_DIR = process.argv[2] || 'web';
const LABEL = process.argv[3] || 'asset';
const DO_BENCH = process.argv.includes('--bench');
const ROOT = path.resolve(__dirname, '..');
// 支持外部绝对路径目录（艾皮安联测反馈：Windows 下 join(ROOT, 绝对路径) 拼接错乱致 404）
const WEB = path.resolve(path.isAbsolute(WEB_DIR) ? WEB_DIR : path.join(ROOT, WEB_DIR));
const PORT = Number(process.env.PORT || 8791);
const BASE_URL = `http://127.0.0.1:${PORT}/`;
const OUT = path.join(ROOT, `results_${LABEL}`);
fs.mkdirSync(OUT, { recursive: true });

// 极简静态服务（避免依赖 python http.server）
const http = require('http');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8', '.glb': 'model/gltf-binary', '.png': 'image/png' };
const server = http.createServer((req, res) => {
  const rel = decodeURIComponent(req.url.split('?')[0]).replace(/^\/+/, '') || 'index.html';
  const fp = path.resolve(WEB, rel);
  // 路径穿越防护：按分隔符边界比较（避免 startsWith 把 web_evil 误判为 web 子目录）
  if (!(fp === WEB || fp.startsWith(WEB + path.sep)) || !fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
    res.writeHead(404); res.end('404'); return;
  }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
  fs.createReadStream(fp).pipe(res);
});

const results = { label: LABEL, checks: [], bench: [], errors: [] };
function check(name, pass, detail) {
  results.checks.push({ name, pass: !!pass, detail });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name} | ${typeof detail === 'object' ? JSON.stringify(detail) : detail}`);
}

(async () => {
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  // 不加 --disable-gpu：走 ANGLE→D3D11 核显硬件加速（与真实 GUI 环境一致）
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1960, height: 1160 } });
  page.on('pageerror', e => results.errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') results.errors.push('console: ' + m.text()); });

  // ---------- 1. 数值一致性校验 ----------
  await page.goto(BASE_URL + 'index.html?verify=1&anim=0&clean=1', { waitUntil: 'networkidle' });
  await page.waitForFunction(() => window.__verifyResult || window.__error, null, { timeout: 90000 });
  const err = await page.evaluate(() => window.__error || null);
  if (err) { check('页面加载无错误', false, err); }
  const v = await page.evaluate(() => window.__verifyResult);
  if (v) {
    check('逐 geom 世界位姿一致性（位置≤1e-4m 且旋转矩阵元素≤1e-4）', v.PASS,
      { geom_count: v.geom_count, max_pos_err_m: v.max_pos_err_m, max_rot_err: v.max_rot_err });
    fs.writeFileSync(path.join(OUT, 'verify_geom_result.json'), JSON.stringify(v, null, 1));
    const worst = [...v.rows].sort((a, b) => (b.pos_err_m || 0) - (a.pos_err_m || 0)).slice(0, 5);
    console.log('  误差最大的 5 个 geom:', JSON.stringify(worst.map(r => ({ g: r.geom, e: r.pos_err_m }))));
  }
  const dbg = await page.evaluate(() => window.__debug());
  check('渲染 draw call / 三角面统计', dbg.calls > 0 && dbg.triangles > 0,
    { calls: dbg.calls, triangles: dbg.triangles, centerNDC: dbg.centerNDC.map(x => +x.toFixed(4)) });

  // ---------- 2. 对比截图（three 侧，与 native_home/front.png 同视角同分辨率） ----------
  for (const cam of ['home', 'front']) {
    await page.goto(BASE_URL + `index.html?verify=1&anim=0&clean=1&cam=${cam}`, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => window.__verifyResult || window.__error, null, { timeout: 90000 });
    await page.waitForTimeout(600);
    const canvas = await page.$('canvas');
    await canvas.screenshot({ path: path.join(OUT, `three_${cam}.png`) });
    const proj = await page.evaluate(() => window.__proj());
    fs.writeFileSync(path.join(OUT, `three_proj_${cam}.json`), JSON.stringify(proj));
    console.log(`  截图 three_${cam}.png + 投影采样 three_proj_${cam}.json (${proj.geoms.length} geom)`);
  }

  // ---------- 3. LOD0 帧率矩阵 ----------
  if (DO_BENCH) {
    const cases = [
      { res: '720', anim: '0', shadow: '1' },
      { res: '720', anim: '1', shadow: '1' },
      { res: '720', anim: '1', shadow: '0' },
      { res: '1080', anim: '0', shadow: '1' },
      { res: '1080', anim: '1', shadow: '1' },
      { res: '1080', anim: '1', shadow: '0' },
    ];
    for (const c of cases) {
      const url = BASE_URL + `index.html?res=${c.res}&anim=${c.anim}&shadow=${c.shadow}&clean=1&secs=6`;
      await page.goto(url, { waitUntil: 'networkidle' });
      await page.waitForFunction(() => window.__result || window.__error, null, { timeout: 120000 });
      const r = await page.evaluate(() => window.__result);
      if (!r || r.mode === 'verify') { check(`基准 ${JSON.stringify(c)}`, false, 'no result'); continue; }
      results.bench.push({ ...c, ...r });
      console.log(`BENCH ${c.res}p anim=${c.anim} shadow=${c.shadow} → ${r.avgFps} FPS ` +
        `avg=${r.avgMs}ms p95=${r.p95Ms}ms tris=${r.triangles} calls=${r.calls} gpu=${r.gpu}`);
    }
    const allFull = results.bench.every(b => b.avgFps >= 55);
    check('LOD0 全工况满帧（≥55FPS）', allFull,
      { minFps: Math.min(...results.bench.map(b => b.avgFps)), cases: results.bench.length });
  }

  check('运行期无 JS 错误', results.errors.length === 0, results.errors.slice(0, 5));
  // ---------- 凭证保护写入（方案 B：权限分离，见文件头注释） ----------
  results.generated_at = new Date().toISOString();
  results.mode = DO_BENCH ? 'bench' : 'verify';
  let outFile;
  if (!DO_BENCH) {
    // 校验运行写独立文件，results.json（bench 凭证）零接触
    outFile = path.join(OUT, 'results_verify.json');
    fs.writeFileSync(outFile, JSON.stringify(results, null, 1));
  } else if (results.bench.length === 0) {
    // 双保险：bench 运行但 6 工况全失败时拒写，防止空 bench 覆盖历史凭证
    console.error('WARN: 本次 --bench 未产出任何工况数据，拒写 results.json 以保护既有凭证');
    outFile = path.join(OUT, 'results_bench_failed.json');
    fs.writeFileSync(outFile, JSON.stringify(results, null, 1));
  } else {
    outFile = path.join(OUT, 'results.json');
    fs.writeFileSync(outFile, JSON.stringify(results, null, 1));
  }
  console.log(`\n结果写入 ${outFile}（mode=${results.mode}）`);
  await browser.close();
  server.close();
  const failed = results.checks.filter(c => !c.pass);
  console.log(failed.length ? `\n${failed.length} 项 FAIL` : '\n全部 PASS');
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error('FATAL', e); server.close(); process.exit(2); });