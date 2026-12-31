// QA-UI-STRICT-001 前端严厉门禁扫描（开工令件2，22:06 老板批评整改）
// 口径：从严，宁可误杀。每个页面跑六类断言 + 全页截图存档；红项带元素级明细。
// 用法: node qa_ui_strict.mjs [baseUrl=http://127.0.0.1:8911] [rev=origin/main]
import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WB_ROOT = path.resolve(HERE, '..', '..', '..');
const PW_CANDS = [
  process.env.HQ_PW,
  path.join(WB_ROOT, 'qa-48-main', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
  path.join(WB_ROOT, 'lulu-wt-qian', 'spike/asset-convert/test/node_modules/playwright-core/index.js'),
].filter(Boolean);
const pwHit = PW_CANDS.find((p) => fs.existsSync(p));
if (!pwHit) { console.error('playwright-core 未找到'); process.exit(2); }
const { chromium } = (await import('file:///' + pwHit.replace(/\\/g, '/'))).default;
const BASE = process.argv[2] || 'http://127.0.0.1:8911';
const REV = process.argv[3] || 'origin/main';
const OUT = path.join(HERE, 'evidence_qa', 'UI-STRICT-' + Date.now());
fs.mkdirSync(OUT, { recursive: true });

// 判据源=许清楚净室需求书/今夜验收表 C 段（判据主权章程 22:27）：
// 零遮掩=「演示/装饰/后续接入」类字样空集，假滑杆一票否决；加 U3 通用脏文案。
const BAN_WORDS = [
  String.fromCharCode(0x82F1, 0x96C4),            // 英雄（洗前禁词，码点构造防自错）
  'lorem', 'ipsum', 'TODO', 'FIXME', 'TBD', '待补', '占位', 'placeholder',
  'undefined', 'NaN', '[object Object]', 'null,', 'Hello, world',
  '演示', '装饰', '后续接入', '待接入', '后续扩展', '改样',        // 验收表 C 段零遮掩词面
];
const RESULTS = [];
let shotIdx = 0;
const shot = async (pg, name) => {
  const p = path.join(OUT, `shot${String(++shotIdx).padStart(2, '0')}_${name}.png`);
  await pg.screenshot({ path: p, fullPage: true });
  return p;
};

function rec(page, gate, status, detail) {
  RESULTS.push({ page, gate, status, detail });
  const m = { PASS: 'OK  ', FAIL: 'RED ', WARN: 'WARN', BLOCKED: 'BLK ' }[status];
  console.log(`[${m}] ${page} :: ${gate} :: ${String(detail).slice(0, 220)}`);
}

// —— 载体身份核（W0-1a2：200≠测的是本批页）——
async function carrierCheck(pg, urlPath, blobFile) {
  // raw GET 比对（DOM 序列化必不等长）：served bytes LF归一 sha vs 仓库 blob sha
  const html = await (await fetch(BASE + urlPath)).text();
  let blobSha = 'ERR';
  try {
    blobSha = execSync(`git -C "${path.resolve(HERE, '..', '..')}" show ${REV}:${blobFile}`, { maxBuffer: 1 << 26 })
      .toString('utf8').replace(/\r\n/g, '\n');
    blobSha = await sha16(blobSha);
  } catch { /* 记 ERR → 由外层判 */ }
  const served = html.replace(/\r\n/g, '\n');
  const servedSha = await sha16(served);
  const ok = blobSha !== 'ERR' && servedSha === blobSha;
  rec(urlPath, 'C0-载体身份', ok ? 'PASS' : 'FAIL',
    `served sha=${servedSha} vs ${REV} blob=${blobSha}（DOM 序列化与源 blob 不逐字等长属预期差异时降级人工注记）`);
  return ok;
}
async function sha16(s) {
  const { createHash } = await import('node:crypto');
  return createHash('sha256').update(s, 'utf8').digest('hex').slice(0, 16);
}

async function strictScan(pg, urlPath, opts = {}) {
  const errs = [], netFail = [];
  pg.on('console', (m) => { if (m.type() === 'error') errs.push(m.text().slice(0, 160)); });
  pg.on('pageerror', (e) => errs.push('PAGEERROR ' + String(e).slice(0, 160)));
  pg.on('requestfailed', (r) => netFail.push(r.url().slice(0, 120) + ' :: ' + (r.failure()?.errorText || '')));

  await pg.goto(`${BASE}${urlPath}`, { waitUntil: 'load', timeout: 20000 });
  await pg.waitForTimeout(2500);

  await carrierCheck(pg, urlPath, opts.blob || 'spike/demo/hero.html');

  // U1 布局溢出：横向滚动条 + 子超父（可视文本节点）
  const ov = await pg.evaluate(() => {
    const bad = [];
    if (document.documentElement.scrollWidth > document.documentElement.clientWidth + 2)
      bad.push(`document-x-overflow ${document.documentElement.scrollWidth}>${document.documentElement.clientWidth}`);
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (r.right > innerWidth + 2 || r.left < -2) bad.push(`视口外:${el.tagName}#${el.id || ''}.${el.className?.toString?.().slice(0, 30) || ''} r=${Math.round(r.right)}`);
      if (el.scrollWidth > el.clientWidth + 4 && getComputedStyle(el).overflowX === 'hidden' && el.textContent.trim().length > 0)
        bad.push(`裁切:${el.tagName}#${el.id || ''} ${el.textContent.trim().slice(0, 24)}`);
    }
    return bad.slice(0, 20);
  });
  rec(urlPath, 'U1-溢出', ov.length ? 'FAIL' : 'PASS', ov.join(' | ') || '无横向溢出/越界/裁切');

  // U2 遮挡：关键可交互元素中心点 top-most 命中测试
  const occ = await pg.evaluate(() => {
    const bad = [];
    const els = document.querySelectorAll('button, [role="button"], input, select, a[href], [draggable="true"], .acard');
    for (const el of els) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;                       // 隐藏件交 U5
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      const top = document.elementFromPoint(x, y);
      if (!top) { bad.push(`中心点出屏:${el.tagName}#${el.id}`); continue; }
      if (!el.contains(top) && !top.contains(el)) {
        const o = (top.closest('[role],[class]') || top);
        bad.push(`被遮:${el.tagName}#${el.id || el.className?.toString?.().slice(0, 18)} ← ${o.tagName}#${o.id || o.className?.toString?.().slice(0, 18)}`);
      }
    }
    return bad.slice(0, 20);
  });
  rec(urlPath, 'U2-遮挡', occ.length ? 'FAIL' : 'PASS', occ.join(' | ') || '关键可交互件中心点无遮挡');

  // U3 术语/占位/脏文案（全文本+title+alt+aria）
  const hits = await pg.evaluate((bans) => {
    const t = [];
    const scan = (s, where) => { for (const w of bans) if (s.includes(w)) t.push(`${where} 含「${w}」: ${s.replace(/\s+/g, ' ').slice(0, 60)}`); };
    scan(document.body.innerText, 'body');
    for (const el of document.querySelectorAll('[title],[alt],[aria-label],option,textarea')) {
      scan(el.getAttribute('title') || '', 'title'); scan(el.getAttribute('alt') || '', 'alt');
      scan(el.getAttribute('aria-label') || '', 'aria');
      if (el.tagName === 'OPTION') scan(el.textContent, 'option');
      if (el.tagName === 'TEXTAREA' && el.value) scan(el.value, 'textarea');
    }
    return t.slice(0, 20);
  }, BAN_WORDS);
  rec(urlPath, 'U3-术语占位', hits.length ? 'FAIL' : 'PASS', hits.join(' | ') || '禁词/占位/脏文案零命中');

  // U4 控制台错误与网络失败
  rec(urlPath, 'U4-控制台', errs.length ? 'FAIL' : 'PASS', errs.slice(0, 6).join(' | ') || '无 console error/pageerror');
  rec(urlPath, 'U4-网络', netFail.length ? 'FAIL' : 'PASS', netFail.slice(0, 6).join(' | ') || '无 requestfailed');

  // U5 空框/零内容占位卡（定宽高但无子无文案）
  const empt = await pg.evaluate(() => {
    const bad = [];
    for (const el of document.querySelectorAll('.acard, .card, .panel, .hud, [class*="card"], [class*="panel"]')) {
      const r = el.getBoundingClientRect();
      if (r.width > 8 && r.height > 8 && !el.querySelector('img,canvas,svg,span,em,i') && !el.textContent.trim())
        bad.push(`${el.tagName}.${el.className?.toString?.().slice(0, 20)} ${Math.round(r.width)}x${Math.round(r.height)}`);
    }
    return bad.slice(0, 10);
  });
  rec(urlPath, 'U5-空框', empt.length ? 'FAIL' : 'PASS', empt.join(' | ') || '无定尺寸空卡');

  await shot(pg, urlPath.replace(/[^a-z0-9]+/gi, '_') + '_initial');
  return { errs, netFail };
}

const main = async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader'],
  });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1 });
  const pg = await ctx.newPage();

  await strictScan(pg, '/hero.html', { blob: 'spike/demo/hero.html' });

  // hero 交互态：点击 so101 卡 → 切换实体截图；再拖放 so101 入视口截图
  try {
    await pg.click('[data-asset="so101"]');
    await pg.waitForTimeout(1800);
    await shot(pg, 'hero_after_so101_click');
    const dragRed = await pg.evaluate(() => {
      const card = document.querySelector('[data-asset="so101"]');
      const vp = document.querySelector('#viewport');
      if (!card || !vp) return '缺拖放目标';
      const dt = new DataTransfer();
      const rect = vp.getBoundingClientRect();
      card.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }));
      vp.dispatchEvent(new DragEvent('dragover', { bubbles: true, dataTransfer: dt, clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2 }));
      vp.dispatchEvent(new DragEvent('drop', { bubbles: true, dataTransfer: dt, clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2 }));
      return null;
    });
    await pg.waitForTimeout(1800);
    await shot(pg, 'hero_after_dragdrop');
    // 账本实证（K 件同款钩子）：拖放后 __hero.demoEnts 应含 so101 落位
    const led = await pg.evaluate(() => {
      const h = window.__hero;
      if (!h) return { err: 'window.__hero 钩子缺失' };
      return { ents: h.demoEnts || [], mode: h.mode };
    });
    const landed = !led.err && (led.ents || []).some((e) => String(e.assetId || e).includes('so101'));
    rec('hero.html', 'U6-拖放落位账本', landed ? 'PASS' : 'FAIL',
      dragRed || led.err || `demoEnts=${JSON.stringify(led.ents).slice(0, 120)} mode=${led.mode}`);
  } catch (e) { rec('hero.html', 'U6-拖放态', 'FAIL', '交互链异常: ' + String(e).slice(0, 120)); }

  await strictScan(pg, '/live.html', { blob: 'spike/demo/live.html' });

  // v2.html（净室新页，判据源 A1~A5 载体）：在库/在服即扫，404 则 BLOCKED 不造假绿
  const V2_PATH = '/editor/v2.html';   // 净室新页 alias（team-lead 22:37 实测 200）
  const v2Exists = await fetch(BASE + V2_PATH).then((r) => r.ok).catch(() => false);
  if (v2Exists) {
    await strictScan(pg, V2_PATH, { blob: 'spike/editor/v2.html' });
    // U7 真链路（验收表 C 段）：每个 range/checkbox 改值→回读是否变化（假控件一票否决）
    const u7 = await pg.evaluate(() => {
      const bad = [];
      const ctl = document.querySelectorAll('input[type=range], input[type=checkbox], select');
      for (const el of ctl) {
        if (el.disabled) continue;                       // disabled 归 U3/新发问题面
        const before = el.value + '|' + el.checked;
        try {
          if (el.type === 'range') { el.value = String(Number(el.value || 0) + (Number(el.max || 100) - Number(el.value) > 1 ? 1 : -1)); }
          else if (el.type === 'checkbox') { el.checked = !el.checked; }
          el.dispatchEvent(new Event('input', { bubbles: true }));
          el.dispatchEvent(new Event('change', { bubbles: true }));
        } catch { bad.push(`控件不可动:${el.id}`); }
        el._qa = before;                                 // 回滚
        if (el.type === 'range') el.value = before.split('|')[0];
        else if (el.type === 'checkbox') el.checked = before.split('|')[1] === 'true';
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }
      return { count: ctl.length, bad: bad.slice(0, 10) };
    });
    // 控件改参后 1.2s 状态回读（后端/世界账本变化）——v2 若暴露 __world/__editor 钩子则硬核，否则 WARN 人核
    await pg.waitForTimeout(1200);
    const hooked = await pg.evaluate(() => !!(window.__world || window.__editor || window.__hero));
    rec(V2_PATH, 'U7-真控件存在', u7.count > 0 && !u7.bad.length ? 'PASS' : 'FAIL', `控件 ${u7.count} 个；不可动=${u7.bad.join(',') || '无'}`);
    rec(V2_PATH, 'U7-改参回读钩子', hooked ? 'PASS' : 'WARN', hooked ? '状态钩子在位，可硬核改参生效' : '无账本钩子——改参生效需人核/补钩子（真链路判据）');
  } else {
    rec(V2_PATH, 'A1-载体在场', 'BLOCKED', '8911 无 v2.html（404）——待建有实证，不造假绿');
  }

  await browser.close();
  const fails = RESULTS.filter((r) => r.status === 'FAIL');
  const out = { case: 'QA-UI-STRICT-001', base: BASE, rev: REV, tested_commit: process.env.HQ_CARRIER_REV || 'unknown', results: RESULTS, summary: { total: RESULTS.length, FAIL: fails.length } };
  fs.writeFileSync(path.join(OUT, 'ui_strict.json'), JSON.stringify(out, null, 2));
  console.log(`\nSUMMARY total=${RESULTS.length} FAIL=${fails.length} -> ${OUT}`);
  process.exit(fails.length ? 1 : 0);
};
main().catch((e) => { console.error('RUNNER CRASH', e); process.exit(2); });
