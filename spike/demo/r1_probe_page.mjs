// R1 评审一次性探针（跑完即删）：层2 = 老前端实页（live.html）在浏览器里对未知 type 的真实行为
// 前置：_r1_probe_server.mjs 在 8700 跑（每次页面连接重新起算注入序列）
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
let chromium;
let fallbackPath;
try { ({ chromium } = require('playwright-core')); }
catch {
  fallbackPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core');
  ({ chromium } = require(fallbackPath));
}

const BASE = process.env.HERO_BASE || 'http://127.0.0.1:8911';
const PROBE = process.env.R1_WS || 'ws://127.0.0.1:8700/ws';
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
// live.html 是「老前端」代表；hero.html（新页）同栈同消费面，对照跑
for (const pageName of ['live', 'hero']) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  await page.goto(`${BASE}/${pageName}.html?ws=${encodeURIComponent(PROBE)}`, { waitUntil: 'networkidle' }).catch(() => {});
  await new Promise((r) => setTimeout(r, 3500));
  const D = await page.evaluate(() => {
    const d = window.__live ?? window.__hero;
    if (!d) return null;
    return {
      errors: d.errors.map((e) => `[${e?.code ?? e?.name ?? '?'}] ${String(e?.message ?? e).slice(0, 90)}`).slice(0, 8),
      connErrors: (d.connErrors ?? []).map(String).slice(0, 5),
      states: d.states ?? d.seq, frames: d.vp?.stats?.frames,
      rebuilds: d.vp?.stats?.rebuilds, streamResets: d.vp?.stats?.streamResets,
      statusLog: d.statusLog ?? null, status: d.status ?? d.link?.state ?? null,
      conn: d.link?.state ?? null, hz: d.link?.hz ?? null,
    };
  });
  console.log(`\n== 层2 ${pageName}.html（?ws= 指探针）==`);
  console.log(JSON.stringify(D, null, 1));
  console.log('pageerror（未捕获异常，必须 0）:', pageErrors.length, pageErrors.slice(0, 3).join(' ⏎ '));
  await page.screenshot({ path: path.join(path.dirname(fileURLToPath(import.meta.url)), 'results', `r1-${pageName}-unknown-type.png`) });
  await page.close();
}
await browser.close();
