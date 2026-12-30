// ============================================================================
// 负向校验：GLB 缺失时「拉代码即开」是否成立（页面不白屏、错误清晰可操作）
//
// 不用手动改环境：本脚本自己起一个 serve.mjs（PORT=8912、DEMO_GLB_DIR 指向
// 不存在的目录），用无头 Edge 打开，断言：
//   · 页面结构仍在（顶部品牌 / 时间轴 / 状态条 / canvas 都在，不是白页）
//   · 页内出现黄条，写明缺了多少个 GLB、缺哪些文件名、给出生成命令 / DEMO_GLB_DIR
//   · 引擎徽标不再停在「读取中…」
//   · 浏览器控制台无未捕获异常（asset_missing 走的是视口 onWarning，不抛）
//   · 服务端 /api/preflight → glb.ok=false 且 missing 非空；/glb/<x>.glb → 404 JSON 带 hint
//
// 运行：node spike/demo/verify_degraded.mjs   （不需要先起 serve，脚本自带）
// 产物：results/degraded_report.json
// ============================================================================
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  ({ chromium } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core')));
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PORT = 8912;
const BASE = `http://127.0.0.1:${PORT}`;
const BAD_GLB_DIR = path.join(HERE, 'results', '_no_such_glb_dir');

const checks = [];
function check(name, pass, detail) { checks.push({ name, pass: !!pass, detail }); }

// 1) 子进程起 serve：GLB 目录指向不存在的路径
const server = spawn(process.execPath, [path.join(HERE, 'serve.mjs')], {
  env: { ...process.env, PORT: String(PORT), DEMO_GLB_DIR: BAD_GLB_DIR },
  stdio: ['ignore', 'pipe', 'pipe'],
});
let serverOut = '';
server.stdout.on('data', d => { serverOut += d.toString(); });
server.stderr.on('data', d => { serverOut += d.toString(); });

async function waitUp(ms = 8000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try { const r = await fetch(`${BASE}/api/preflight`); if (r.ok) return await r.json(); } catch { /* 还没起来 */ }
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error('serve 未在 8s 内就绪：' + serverOut.slice(0, 400));
}

let browser;
try {
  const pf = await waitUp();
  check('preflight 报 glb.ok=false 且列出缺失清单（不静默）',
    pf.glb && pf.glb.ok === false && Array.isArray(pf.glb.missing) && pf.glb.missing.length > 0,
    { ok: pf.glb?.ok, need: pf.glb?.need, missing: pf.glb?.missing?.length, dir: pf.glb?.dir });

  const r404 = await fetch(`${BASE}/glb/base_so101_v2.glb`);
  const j404 = await r404.json();
  check('缺 GLB 请求 → 404 JSON（error=GLB_MISSING + hint 怎么补）',
    r404.status === 404 && j404.error === 'GLB_MISSING' && /mjcf_convert|DEMO_GLB_DIR/.test(j404.hint || ''),
    { status: r404.status, hint: j404.hint });

  browser = await chromium.launch({
    executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    headless: true,
    args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const consoleErrors = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => consoleErrors.push('PAGEERROR: ' + e.message));
  // 缺 GLB 场景下浏览器会给 17 条 "Failed to load resource: 404" 网络日志（预期）；
  // 这里只关心未捕获异常 / 页面级 error
  const uncaught = () => consoleErrors.filter(s => /PAGEERROR/.test(s)
    || !/Failed to load resource: the server responded with a status of 404/.test(s));

  await page.goto(`${BASE}/index.html`, { waitUntil: 'load' });
  await page.waitForTimeout(3500);

  const dom = await page.evaluate(() => ({
    errShown: !document.querySelector('#err').hidden,
    errText: document.querySelector('#err').textContent,
    badge: document.querySelector('#badgeEngine').textContent,
    hasCanvas: !!document.querySelector('#viewport canvas'),
    hasSeek: !!document.querySelector('#seek'),
    hasStatus: !!document.querySelector('#statusbar'),
    brand: document.querySelector('.brand')?.textContent || '',
    viewportH: document.querySelector('#viewport').clientHeight,
  }));

  check('页面不是白屏：品牌 / 3D canvas / 时间轴 / 状态条都在',
    dom.hasCanvas && dom.hasSeek && dom.hasStatus && dom.viewportH > 300 && /so101/.test(dom.brand),
    { hasCanvas: dom.hasCanvas, hasSeek: dom.hasSeek, hasStatus: dom.hasStatus, viewportH: dom.viewportH });
  check('页内黄条写明缺多少 GLB + 文件名 + 生成命令',
    dom.errShown && /缺 \d+\/\d+ 个 GLB/.test(dom.errText) && /\.glb/.test(dom.errText)
    && /mjcf_convert/.test(dom.errText) && /DEMO_GLB_DIR/.test(dom.errText),
    dom.errText.slice(0, 400));
  check('引擎徽标不再停在「读取中…」', !/读取中/.test(dom.badge), dom.badge);
  check('无未捕获 JS 异常（asset_missing 走 onWarning 不抛；17 条 404 网络日志属预期）',
    uncaught().length === 0, { uncaught: uncaught(), expected404Logs: consoleErrors.length - uncaught().length });

  fs.writeFileSync(path.join(HERE, 'results', 'degraded_report.json'), JSON.stringify({
    mode: 'demo_degraded_verify', generated_at: new Date().toISOString(),
    glb_dir: BAD_GLB_DIR, preflight: pf, dom: { ...dom, errText: dom.errText.slice(0, 500) },
    consoleErrors, checks,
  }, null, 1), 'utf8');
} finally {
  if (browser) await browser.close().catch(() => {});
  server.kill();
}

const failed = checks.filter(c => !c.pass);
for (const c of checks) console.log(`${c.pass ? 'PASS' : 'FAIL'} | ${c.name}${c.pass ? '' : ' | ' + JSON.stringify(c.detail)}`);
console.log(`\n${failed.length === 0 ? '全部 PASS' : failed.length + ' 项 FAIL'}（${checks.length} 项）`);
console.log('结果写入 ' + path.join(HERE, 'results', 'degraded_report.json'));
process.exit(failed.length === 0 ? 0 : 1);
