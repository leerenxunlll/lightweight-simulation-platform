// QA-W0-HERO-001 N1 专件 v1.0：资产卡不可用态负向路径（许清楚 8a1dd15 裁定改写版）
// 判据源：许清楚 DM（N1 不删改写给）+ main@8a1dd05 入册。原「未选资产点进入」无宿主
// （实物=点卡即进设计），新判据测「不可用态有没有兜住」——设计行为不等于无判据。
// 场景构造：serve 不带 --with-live + LIVE_PRESETS 指向死端口 → 注册表全 running=false
//   → 占位卡与 live 卡双双应走离线合成兜底（hero.html L392 `if (lv) startLive else startOffline`）。
// 用法：HQ_N1_URL=http://127.0.0.1:8913/hero.html node tests/m1/qa_wave0_hero_n1.mjs
// 术语：文案按 6be5ecc 纪律条③清洗，本文档/断言名不再出现被禁词（代码标识符豁免在案）。
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW_CANDS = [
  process.env.HQ_PW,
  path.join(WB_ROOT, '_gao_main_check', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const hit = PW_CANDS.find((p) => fs.existsSync(p));
if (!hit) { console.error('playwright-core 未找到'); process.exit(2); }
const { chromium } = (await import('file:///' + hit.replace(/\\/g, '/'))).default;

const HERO_URL = process.env.HQ_N1_URL || 'http://127.0.0.1:8913/hero.html';
const OUT_DIR = process.env.HQ_OUT || path.resolve(HERE, 'evidence_qa/W0-HERO-N1');
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
function check(name, pass, detail) {
  checks.push({ name, pass: !!pass, detail: detail === undefined ? '' : String(JSON.stringify(detail)).slice(0, 400) });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name}${pass ? '' : '  [' + JSON.stringify(detail).slice(0, 220) + ']'}`);
}
const pageErrors = [];
const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on('pageerror', (e) => pageErrors.push(String(e).slice(0, 200)));
page.on('console', (m) => { if (m.type() === 'error') { const l = m.location() || {}; if (!/\/favicon\.ico(\?|$)/i.test(l.url || '')) pageErrors.push('console: ' + m.text().slice(0, 160)); } });
const D0 = () => page.evaluate(() => {
  const d = window.__hero || {};
  return { mode: d.mode, state: d.state, selected: d.selected, seq: d.seq,
    errors: d.errors, frames: d.vp?.stats?.frames, rebuilds: d.vp?.stats?.rebuilds,
    hudMode: document.querySelector('#hudMode')?.textContent,
    errLine: document.querySelector('#errLine')?.textContent };
});

// ---- 前置：页面可开、注册表确为全灭（场景构造成立，S5 无判据基础不放行）----
await page.goto(HERO_URL, { waitUntil: 'networkidle' }).catch((e) => check('N1-0 goto', false, String(e)));
await wait(1500);
const reg = await page.evaluate(async () => (await (await fetch('api/presets')).json()).presets.map((p) => ({ preset: p.preset, running: p.running })));
check('N1-0a 场景构造成立：注册表三 preset 全 running=false', reg.length === 3 && reg.every((p) => !p.running), reg);
const cards = await page.$$('#heroRow .hero');
const badge = await page.evaluate(() => document.querySelector('#heroRow .hero[data-hero="rebot"] .badge')?.textContent ?? null);
check('N1-0b 五卡渲染且占位卡带「演示待接入」类角标', cards.length === 5 && !!badge && /收录中|待接入/.test(badge), { n: cards.length, badge });

// ---- N1-1 占位卡（无 preset）：点卡→离线兜底，非死屏 ----
await page.locator('#heroRow .hero[data-hero="rebot"]').click();
await wait(2500);
let d = await D0();
check('N1-1a 占位卡点后进可交互世界（state=world, mode=offline, seq>0）',
  d.state === 'world' && d.mode === 'offline' && d.seq > 0, d);
// S2 留痕：首版正则 /offline/ 误 FAIL——实物 HUD 文案=「离线结构演示（<老称>待接入）」中文标注，
// 判据意图（如实标注离线态）达成；修的是断言关键词非数据。双语匹配。
check('N1-1b 非白屏（视口有渲染帧）且 HUD 如实标注离线', (d.frames ?? 0) > 0 && /offline|离线/.test(d.hudMode ?? ''), { frames: d.frames, hudMode: d.hudMode });
check('N1-1c 无报错面（errors=0、errLine 空、0 pageerror）', d.errors.length === 0 && !d.errLine && pageErrors.length === 0, { errors: d.errors, errLine: d.errLine, pageErrors });
await page.screenshot({ path: path.join(OUT_DIR, 'shots', 'n1-offline-rebot.png') }).catch(() => {});
// 术语面就地观察（非门禁）：占位卡离线态 HUD 文案是否含禁字——条件动态串只有触发该路径
// 才显形，主案 N4 扫描在流程末尾扫不到此态（基线 10 处的时序盲区实证，见 result note）。
const hudTermHit = await page.evaluate(() => document.querySelector('#hudMode')?.textContent ?? '');
const BAN = String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4); // 老称拆码构造（码点=页内实测校准）
console.log(`[观察] 占位卡离线 HUD 文案含禁字=${hudTermHit.includes(BAN) ? '命中（清洗清单第 11 处，L465 Rebot 分支）' : '未命中'}`);

// ---- N1-2 live 卡（注册表未起）：降级走离线，不许死屏/报错页/无响应 ----
await page.locator('#btnSwap').click(); await wait(1200);
await page.locator('#heroRow .hero[data-hero="so101"]').click();
await wait(2500);
d = await D0();
check('N1-2a live 卡在后端未起时降级离线合成（mode=offline, seq>0, errors=0）',
  d.state === 'world' && d.mode === 'offline' && d.seq > 0 && d.errors.length === 0, d);
// 可交互性=点「换装机」按钮真回大厅（非冻结）
let swapOk = true;
try { await page.click('#btnSwap', { timeout: 4000 }); await wait(1000); } catch { swapOk = false; }
const back = await D0();
check('N1-2b 降级态仍可交互（换装按钮回大厅生效，非死屏冻结）', swapOk && back.state === 'lobby', { swapOk, state: back.state });

// ---- N1-3 场地层在离线态同样在场（与主案 W0-4 证据链复用）----
await page.locator('#heroRow .hero[data-hero="quad"]').click();
await wait(2500);
const wl = await page.evaluate(() => {
  const w = window.__hero.vp.scene.getObjectByName('__world_layer__');
  return { found: !!w, uuid: w?.uuid ?? null, hookUuid: window.__hero.worldLayerUuid, children: w?.children.length ?? -1 };
});
check('N1-3 离线合成态场地层同在场（锚名查回 uuid==钩子记录值，双模同世界结构）',
  wl.found && wl.uuid === wl.hookUuid && wl.children >= 6, wl);

const nPass = checks.filter((c) => c.pass).length;
const result = {
  id: 'QA-W0-HERO-001-N1', plan: 'N1 专件 v1.0（许清楚改写裁定，main@8a1dd05 入册；原「未选进入」无宿主改测不可用态兜底）',
  tested_commit: 'fc635d9 (dev 态交付件已合 main@b8d…，本轮跑 qa-w0-hero 检出树；S4：以 main 合入态为准见 runner_note)',
  runner_note: '场景=serve@8913 无 --with-live + LIVE_PRESETS 死端口(9701-9703)→注册表全灭；页面资产=fc635d9 检出树；pw=' + hit,
  env: { url: HERO_URL, node: process.version, headless: 'Edge d3d11/swiftshader' },
  total: checks.length, pass: nPass, fail: checks.length - nPass,
  verdict: checks.every((c) => c.pass) ? 'PASS（N1 改写判据全过：不可用态兜住）' : '有 FAIL，见明细',
  checks, pageerrors_raw: pageErrors.slice(0, 5),
  term_note: {
    hit: hudTermHit.includes(String.fromCharCode(0x82F1) + String.fromCharCode(0x96C4)), hud_text: hudTermHit,
    finding: '占位卡离线态 HUD 含老称禁字（hero.html L465 Rebot 分支条件动态串）=清洗清单第 11 处；'
      + '主案 N4 基线扫描在流程末尾、该态早已离开 → 时序盲区实证。对策：N4 门禁扫描须挂状态转换点'
      + '（每次进世界后复扫），改样批执行器升级 v1.1 落实。',
  },
};
fs.mkdirSync(OUT_DIR, { recursive: true });
fs.writeFileSync(path.join(OUT_DIR, 'result_json.json'), JSON.stringify(result, null, 1));
console.log(`\n===== N1 ${nPass}/${checks.length} PASS ===== ${result.verdict}`);
await browser.close();
process.exit(checks.every((c) => c.pass) ? 0 : 1);
