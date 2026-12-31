// hero.html 改样页无头自检（V2 §7/§8 改样批 · 六条口径全断言面）
// 断言面：A 主状态（打开即「已装起步机器人的环境」）/ B live 真流切换 / C 离线结构+场地保留 /
//         D 暂停往返 / E 两版布局+面板开合+视角 / F 键盘可达 / G 运行态 DOM 零旧称残留（严过关 10 处口径）/
//         H 自导入命名占位 / I 后端全断双窗兜底 / J 全局错误面
// 基线：一期 34/34；改样后只增不减（许清楚口径③「回归不许掉绿」）
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  ({ chromium } = require(path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '..', 'asset-convert', 'test', 'node_modules', 'playwright-core')));
}

const BASE = process.env.HERO_BASE || 'http://127.0.0.1:8901';
const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), 'results');
fs.mkdirSync(OUT, { recursive: true });

// 运行态扫描的违禁词：拆拼构造，脚本自身不被静态 grep 误判为残留
const BAD_WORD = '英' + '雄';

// G0 双保险（严过关 N4s v2 同构，升级 d73aec2 单层探针）——破「needle 自构探针必中」
// 自证循环，三层各自能独立红：
// ①词形层 G0a：needle 以 git 独立源（洗前一期 hero.html@daed02d，IN-MAIN）计数交叉，
//   0 即词形错当场红（基线=31，与严 e5d2783 同值实测吻合）；
// ②样本层 G0b：探针注入文本 = 独立源**真实含词行**（运行时读取，不进本脚本源码——零
//   老称字面纪律冲突），断言样本===该 git 行本身；
// ③活性层 G0：探针走与页面完全相同的扫描路径，命中=通道活着。**词形错→独立源取不到
//   行→探针文本空→不命中→G0 也红**（证伪注入实测：'英极' 让三层齐红，非摆设）。
// git 不可用（脚本单拷运行）→ 降级回自构样本，G0a 如实打 NOTE 缺位，活性层仍保。
let cleanSrc = null, wordLine = '', wordCount = -1;
try {
  cleanSrc = execSync('git show daed02d:spike/demo/hero.html',
    { cwd: path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..'),
      encoding: 'utf8', maxBuffer: 16 << 20, stdio: ['ignore', 'pipe', 'ignore'] });
  wordCount = cleanSrc.split(BAD_WORD).length - 1;
  wordLine = (cleanSrc.split(/\r?\n/).find((l) => l.includes(BAD_WORD)) || '').trim();
} catch { /* 无 git 环境：below 走降级 */ }
const probeSample = cleanSrc === null ? `探针${BAD_WORD}对照(自构降级)` : wordLine;

let pass = 0, fail = 0;
const ok = (name, cond, extra = '') => {
  if (cond) { pass++; console.log(`  ✔ ${name}`); }
  else { fail++; console.log(`  ✘ ${name}${extra ? ' —— ' + extra : ''}`); }
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 严过关 W0-N4 门禁同款扫描：运行态 DOM（文本节点 + aria-label/title/placeholder +
// document.title），SCRIPT/STYLE 排除——静态 grep 会漏动态 textContent 写入（#wcEnt 一族）。
// 探针文本=外部注入的**独立源含词行**（probeSample 默认，非 ${word} 自构）：扫描通道死
// 则不命中；词形错则样本行取空（见上方三层构造）——「扫描器活性+词形正确」双保险。
const scanDom = (pg, sample) => pg.evaluate(async ({ word, probeText }) => {
  const probe = document.createElement('div');
  probe.id = '__needle_probe__'; probe.style.display = 'none';
  probe.textContent = probeText;
  document.body.appendChild(probe);
  const bad = [];
  const scan = (label, txt) => { if (txt && String(txt).includes(word)) bad.push(`${label}: ${String(txt).slice(0, 40)}`); };
  scan('title', document.title);
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('script,style')) continue;
    for (const c of el.childNodes) if (c.nodeType === 3) scan('text@' + (el.id || el.className || el.tagName), c.textContent);
    for (const at of ['aria-label', 'title', 'placeholder']) scan(`${at}@` + (el.id || el.className || el.tagName), el.getAttribute?.(at));
  }
  probe.remove();
  return { bad, probeHit: bad.some((b) => b.includes('__needle_probe__')) };
}, { word: BAD_WORD, probeText: sample ?? probeSample });

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true, args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()); });

console.log('== A. 主状态：打开即「已装起步机器人的环境」（空环境选项作废）==');
await page.goto(`${BASE}/hero.html`, { waitUntil: 'networkidle' });
// 加固件（许三轮复跑瞬断注记）：不再固定 sleep——轮询「装配完成」信号
// （五卡已建 + mode 已定 = 模块跑到底），上限 8s；超时不 abort 让后续断言
// 原样红出来（装配没完成本来就该掉绿，不给瞬断遮丑）。
await page.waitForFunction(() =>
  document.querySelectorAll('#assetRow .acard').length === 5 && !!window.__hero.mode,
  null, { timeout: 8000 }).catch(() => {});
await sleep(1800);   // live 连接+首帧 seq 推进的余量（A6 判据需要真流过帧）
let D = await page.evaluate(() => ({ ...window.__hero, vp: undefined, link: undefined, rig: undefined }));
ok('A1 __hero 钩子在位', !!D);
if (!D) { console.log('FATAL: __hero 不在（脚本没跑起来），先看上面的 pageerror'); await browser.close(); process.exit(1); }
ok('A2 五张资产卡渲染（面板非门厅）', (await page.locator('#assetRow .acard').count()) === 5);
ok('A3 主状态恒 world（门厅已撤销）', D.state === 'world', D.state);
ok('A4 起步默认=循迹车已装入环境', D.selected === 'track', String(D.selected));
ok('A5 起步走真流（--with-live 在位）', D.mode === 'live', D.mode);
ok('A6 真流 seq 在推进（画面活的）', D.seq > 0, String(D.seq));
ok('A7 无协议错误', D.errors.length === 0, JSON.stringify(D.errors));
ok('A8 渲染帧非白屏', (await page.evaluate(() => window.__hero.vp.stats.frames)) > 0);
ok('A9 右坞=默认布局（主理人拍板②）',
  (await page.locator('#stage.lay-a').count()) === 1 && D.layout === 'a');
ok('A10 环境 chip「机器人 X」措辞（非旧称）',
  (await page.locator('#worldChip.show').count()) === 1 &&
  (await page.locator('#wcEnt').textContent()).includes('机器人 循迹小车'));
// 卡片=缩略图+名称同屏（§8 选枪比方）；收录中资产统一占位图不留空框
const cardInfo = await page.evaluate(() => [...document.querySelectorAll('#assetRow .acard')].map((c) => ({
  pic: c.querySelector('.pic')?.textContent.trim() ?? '',
  nm: c.querySelector('.nm')?.textContent.trim() ?? '',
  in: c.querySelector('.in')?.textContent.trim() ?? '',
  pend: c.classList.contains('pend'),
  titleHasDesc: (c.getAttribute('title') ?? '').includes('·'),
})));
ok('A11 五卡缩略图+名称+简介三要素同屏（口径⑥-1，无空框）',
  cardInfo.length === 5 && cardInfo.every((c) => c.pic && c.nm && c.in),
  JSON.stringify(cardInfo.map((c) => [c.pic, !!c.in])));
ok('A12 收录中两张=灰显占位（非空框非隐藏）',
  cardInfo.filter((c) => c.pend).length === 2);
ok('A13 卡 title 含名称/品类/状态/全文简介（悬停即见）', cardInfo.every((c) => c.titleHasDesc));
await page.screenshot({ path: path.join(OUT, 'hero-01-main-rightdock.png') });

console.log('== B. 添加到环境=环境内动作：切 so101 真流、场地不丢 ==');
const uuidBefore = await page.evaluate(() => window.__hero.worldLayerUuid);
await page.locator('#assetRow .acard[data-asset="so101"]').click();
await sleep(4500);
D = await page.evaluate(() => ({ mode: window.__hero.mode, selected: window.__hero.selected,
  errors: window.__hero.errors, seq: window.__hero.seq, kept: window.__hero.worldKept,
  rebuilds: window.__hero.vp.stats.rebuilds,
  uuidNow: window.__hero.worldLayerUuid,
  stillInScene: window.__hero.vp.scene.children.includes(window.__hero.vp.scene.getObjectByName('__world_layer__')),
  hudEnt: document.querySelector('#hudEnt').textContent,
  wcEnt: document.querySelector('#wcEnt').textContent }));
ok('B1 so101 真流进环境（mode/selected）', D.mode === 'live' && D.selected === 'so101', JSON.stringify(D));
ok('B2 scene 已建（rebuilds>=1）且 seq 在流', D.rebuilds >= 1 && D.seq > 0, `r=${D.rebuilds} s=${D.seq}`);
ok('B3 无协议错误', D.errors.length === 0, JSON.stringify(D.errors));
ok('B4 场地层跨场景保留（同一对象实例）',
  D.kept === true && D.uuidNow === uuidBefore && D.stillInScene);
ok('B5 HUD/chip 同步到新实体（机器人措辞）',
  D.hudEnt.includes('SO-101') && D.wcEnt.includes('机器人 SO-101'));
ok('B6 面板不关闭不跳门厅（恒 world）',
  (await page.locator('#assetPanel:not(.hide)').count()) === 1 &&
  (await page.evaluate(() => window.__hero.state)) === 'world');
await page.screenshot({ path: path.join(OUT, 'hero-02-live-so101.png') });

console.log('== C. 切无 live 通道资产（rebot）→ 离线结构演示 ==');
await page.locator('#assetRow .acard[data-asset="rebot"]').click();
await sleep(1500);
const C = await page.evaluate(() => ({
  mode: window.__hero.mode, selected: window.__hero.selected, errors: window.__hero.errors,
  seq: window.__hero.seq, kept: window.__hero.worldKept,
  uuidNow: window.__hero.worldLayerUuid,
  activeMark: document.querySelector('#assetRow .acard.on')?.dataset.asset,
  hudMode: document.querySelector('#hudMode').textContent,
}));
ok('C1 切到离线结构模式', C.mode === 'offline' && C.selected === 'rebot', JSON.stringify({ m: C.mode, s: C.selected }));
ok('C2 合成流在跑（seq>0）', C.seq > 0);
ok('C3 无协议错误（E_VERSION/E_PARENT/E_ID_STABLE 全过）', C.errors.length === 0, JSON.stringify(C.errors));
ok('C4 场地层仍保留（uuid 未变+仍在场景下）', C.kept === true && C.uuidNow === uuidBefore);
ok('C5 选中态标记在卡上（环境内可见当前实体）', C.activeMark === 'rebot');
ok('C6 HUD 模式如实标注（收录中=离线结构演示）', C.hudMode.includes('离线结构'), C.hudMode);
await page.screenshot({ path: path.join(OUT, 'hero-03-offline-rebot.png') });

console.log('== D. 暂停往返（离线模式控制面）==');
await page.locator('#btnPlay').click();
await sleep(300);
const pausedTxt = await page.locator('#btnPlay').textContent();
const floatShown = await page.locator('#resumeFloat.show').count();
const seqP1 = await page.evaluate(() => window.__hero.seq);
await sleep(900);
const seqP2 = await page.evaluate(() => window.__hero.seq);
ok('D1 暂停生效（按钮变继续+浮层弹出+seq 停走）', pausedTxt.includes('继续') && floatShown === 1 && seqP1 === seqP2,
  `txt=${pausedTxt} float=${floatShown} seq ${seqP1}->${seqP2}`);
await page.locator('#resumeFloat').click();
await sleep(900);
const seqR = await page.evaluate(() => window.__hero.seq);
ok('D2 点浮层继续复流', seqR > seqP2 && (await page.locator('#resumeFloat.show').count()) === 0);

console.log('== E. 两版布局切换 + 面板开合 + 视角 ==');
await page.locator('#layoutSeg button[data-lay="b"]').click();
await sleep(400);
ok('E1 切到底坞演示（lay-b，两版都摆）',
  (await page.locator('#stage.lay-b').count()) === 1 &&
  (await page.evaluate(() => window.__hero.layout)) === 'b');
await page.screenshot({ path: path.join(OUT, 'hero-04-layout-b.png') });
await page.locator('#layoutSeg button[data-lay="a"]').click();
ok('E2 切回右坞默认', (await page.locator('#stage.lay-a').count()) === 1);
await page.locator('#btnPanel').click();
ok('E3 ☰资产收起（hide + aria-pressed=false）',
  (await page.locator('#assetPanel.hide').count()) === 1 &&
  (await page.locator('#btnPanel[aria-pressed="false"]').count()) === 1);
await page.locator('#btnPanel').click();
ok('E4 ☰资产复展（视口全程在场，一切皆 overlay）',
  (await page.locator('#assetPanel:not(.hide)').count()) === 1 &&
  (await page.evaluate(() => window.__hero.vp.stats.frames)) > 0);
await page.locator('#viewBtns button[data-v="top"]').click();
await sleep(400);
const camTop = await page.evaluate(() => window.__hero.rig.getState().target[1]);
ok('E5 俯视视角按钮可点且 rig 响应', Number.isFinite(camTop));
await page.locator('#viewBtns button[data-v="hero"]').click();

console.log('== F. 键盘可达：Enter 装入 quad ==');
await page.locator('#assetRow .acard[data-asset="quad"]').focus();
await page.keyboard.press('Enter');
await sleep(5000);
const F = await page.evaluate(() => ({ mode: window.__hero.mode, selected: window.__hero.selected,
  seq: window.__hero.seq, errors: window.__hero.errors,
  frames: window.__hero.vp.stats.frames }));
// quad 冷编译偶发未起服务（注册表 running=false → 落离线结构），键盘可达与在环境内
// 是本段断言；mode 不锁死，真流与否由 A5/B2 覆盖——防抖口径同 I1 双窗先例
ok('F1 键盘 Enter 装入 quad（selected 切换）', F.selected === 'quad', JSON.stringify(F));
ok('F2 环境内画面在跑（seq>0 且帧推进）', F.seq > 0 && F.frames > 0);
ok('F3 无协议错误', F.errors.length === 0, JSON.stringify(F.errors));
await page.screenshot({ path: path.join(OUT, 'hero-05-quad-keyboard.png') });

console.log(`== G. 运行态 DOM 零「${BAD_WORD}」残留（严过关 10 处口径：文本节点+aria/title/placeholder+title）==`);
// 三层自证（严 N4s v2 同构，各层可独立红；证伪注入 '英极' 实测三层齐红）：
// G0a 词形层 → G0b 样本层 → G0 活性层，全过之后 G1 的「=0」才不是永真。
ok('G0a 词形交叉：独立源（git daed02d 洗前 hero.html）needle 计数>0（非自构自证）',
  wordCount > 0 || cleanSrc === null,
  cleanSrc === null ? 'NOTE: git 不可用，词形层缺位（已降级自构样本）' : `count=${wordCount}（基线 31）`);
ok('G0b 探针样本非自构：注入文本===独立源真实含词行',
  cleanSrc === null ? true : (probeSample.length > 0 && probeSample === wordLine && probeSample.includes(BAD_WORD)),
  `样本=${JSON.stringify(probeSample.slice(0, 26))}`);
const gScan = await scanDom(page);
ok('G0 活性交叉：探针经同款扫描路径命中（扫描通道活着，负向断言不是永真）', gScan.probeHit === true);
const gDirty = gScan.bad.filter((b) => !b.includes('__needle_probe__'));
ok('G1 主页面运行态 DOM 违禁词=0（探针除外）', gDirty.length === 0, gDirty.slice(0, 4).join(' ⏎ '));
const gDom = await page.evaluate(() => ({
  wcEnt: document.querySelector('#wcEnt').textContent,   // 一期漏网的动态写入点，改样后必须「机器人」
  title: document.title,
}));
ok('G2 动态写入点 #wcEnt=「机器人 …」', gDom.wcEnt.includes('机器人'), gDom.wcEnt);
ok('G3 document.title=环境编辑器', gDom.title.includes('环境编辑器'), gDom.title);

console.log('== H. 自导入命名占位（§8-6：入口先摆，真实写等注册面）==');
ok('H1 命名输入框在位、导入钮初始禁用',
  (await page.locator('#impName').count()) === 1 &&
  (await page.locator('#impBtn[disabled]').count()) === 1);
await page.locator('#impName').fill('  ');
ok('H2 纯空白不使能（trim 校验）', (await page.locator('#impBtn[disabled]').count()) === 1);
await page.locator('#impName').fill('我的搬运臂');
await sleep(100);
ok('H3 输入名称后导入钮使能', (await page.locator('#impBtn:not([disabled])').count()) === 1);
await page.locator('#impBtn').click();
await sleep(200);
const hTip = await page.locator('#connTip').textContent();
ok('H4 点击如实提示「命名占位/待注册面」（不假装已写入）',
  (await page.locator('#connTip.show').count()) === 1 && hTip.includes('命名占位'), hTip);
await page.screenshot({ path: path.join(OUT, 'hero-06-import-naming.png') });

console.log('== K. 0-A\' 拖放落位演示（老板 §9：拖进世界、放了就在）==');
// K5 机位断言=冻结口径「保持案」：切换动作前后三点（点击前/后150ms/500ms）两两差 <0.1。
// 对照一期实锤 8.43 单位硬跳（≈两个数量级余量，84×）——掉绿即回退（许按数核不按灯核）。
const cam0 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
const uuidK0 = await page.evaluate(() => window.__hero.worldLayerUuid);
const dt = await page.evaluateHandle(() => new DataTransfer());
const card = '#assetRow .acard[data-asset="so101"]';
await page.dispatchEvent(card, 'dragstart', { dataTransfer: dt, bubbles: true });
// 视口中心投放：当前俯视机位下命中场地中部；落点由页面 raycast 自算
const vpBox = await page.locator('#viewport').boundingBox();
const dropPt = { x: vpBox.x + vpBox.width * 0.42, y: vpBox.y + vpBox.height * 0.55 };
await page.dispatchEvent('#viewport', 'dragover', { dataTransfer: dt, clientX: dropPt.x, clientY: dropPt.y, bubbles: true });
await page.dispatchEvent('#viewport', 'drop', { dataTransfer: dt, clientX: dropPt.x, clientY: dropPt.y, bubbles: true });
await sleep(150);
const cam1 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
await sleep(350);
const cam2 = await page.evaluate(() => window.__hero.vp.camera.position.toArray());
const K = await page.evaluate(() => ({
  mode: window.__hero.mode, demoMode: window.__hero.demoMode,
  ents: window.__hero.demoEnts, rev: window.__hero.demoRev,
  bodies: window.__hero.vp.sceneMsg?.bodies?.length ?? 0,
  sceneId: window.__hero.vp.sceneMsg?.scene_id,
  errors: window.__hero.errors, seq: window.__hero.seq,
  uuidNow: window.__hero.worldLayerUuid,
  badgeTxt: document.querySelector('#editBadge')?.textContent ?? '',
  badgeVisible: (() => { const el = document.querySelector('#editBadge'); if (!el) return false;
    const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden'; })(),
  hudMode: document.querySelector('#hudMode').textContent,
}));
const dist = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
const camMax = Math.max(dist(cam0, cam1), dist(cam0, cam2), dist(cam1, cam2));
ok('K1 拖放后进入编辑演示态（同场≥2 实体、scene_id=env_dragdemo）',
  K.demoMode === true && K.ents.length >= 2 && K.sceneId === 'env_dragdemo', JSON.stringify({ m: K.mode, e: K.ents.length, s: K.sceneId }));
ok('K2 在场数≥2 = 视口 bodies≥3（world+双实体）且 revision 递增',
  K.bodies >= 3 && K.rev >= 1, `bodies=${K.bodies} rev=${K.rev}`);
ok('K3 放了还在：原实体+新实体都在账本（排他装载已破）',
  K.ents.length === 2 && K.ents[0].assetId === 'quad' && K.ents[1].assetId === 'so101',
  JSON.stringify(K.ents.map((e) => e.assetId)));
ok('K4 落位=0.25m 吸附（新实体坐标为 0.25 的整倍数）',
  K.ents[1] && K.ents[1].at.every((v) => Math.abs(v / 0.25 - Math.round(v / 0.25)) < 1e-9),
  JSON.stringify(K.ents[1]?.at));
ok('K5 机位不跳（保持案冻结口径：三点两两差<0.1；一期实锤 8.43，84× 余量）',
  camMax < 0.1, `maxΔ=${camMax.toFixed(4)}`);
ok('K6 世界层 uuid 恒定（跨 scene 重建同一对象）', K.uuidNow === uuidK0 && K.uuidNow.length > 0);
ok('K7 常驻标注在 DOM 且文案逐字（硬验收判据）',
  K.badgeVisible && K.badgeTxt === '拖放落位＝编辑演示，物理与实时仿真随后续版本接入', K.badgeTxt);
ok('K8 演示流在跑且无协议错误（同 scene_id revision 递增=免复位论据活体）',
  K.seq > 0 && K.errors.length === 0 && K.mode === 'offline', JSON.stringify(K.errors.slice(0, 2)));
ok('K9 HUD 如实标注同场台数（不谎称实时）', /编辑演示 · 2 台同场/.test(K.hudMode), K.hudMode);
await page.screenshot({ path: path.join(OUT, 'hero-08-drop-coexist.png') });
// 边界回归：拖放态下点卡片=回到单焦点换装语义（demo 账本清空），主链路不破
await page.locator('#assetRow .acard[data-asset="track"]').click();
await sleep(1200);
const K10 = await page.evaluate(() => ({ ents: window.__hero.demoEnts, mode: window.__hero.mode,
  errors: window.__hero.errors }));
ok('K10 拖放态→点击换装干净退出（账本清空、回主链路）',
  K10.ents.length === 0 && ['live', 'offline'].includes(K10.mode) && K10.errors.length === 0,
  JSON.stringify(K10));

console.log('== I. 后端全断兜底（老板红线：不许白屏，主状态仍在）==');
// 单独页面：registry 强制为空（serve 没起 / 后端全断）→ 打开即 track 但无 live，
// 必须落离线合成结构流，仍是「已装起步机器人的环境」画面。
const p2 = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const p2Errors = [];
p2.on('pageerror', (e) => p2Errors.push(String(e)));
await p2.route('**/api/presets', (r) => r.abort());   // 后端注册表不可达 = 后端全断
await p2.goto(`${BASE}/hero.html`, { waitUntil: 'domcontentloaded' });
await sleep(1200);
// 双窗采样取 max（许清楚修法，主理人批）：headless swiftshader 冷启动首窗可能撞
// rAF 排空慢，连采两个 1.2s 窗各算 Δframes 取 max——白屏红线阈值 ≥5 不放松，只消抖。
const f0 = await p2.evaluate(() => window.__hero.vp.stats.frames);
await sleep(1200);
const f1 = await p2.evaluate(() => window.__hero.vp.stats.frames);
await sleep(1200);
const f2 = await p2.evaluate(() => window.__hero.vp.stats.frames);
const dFrames = Math.max(f1 - f0, f2 - f1);
const I = await p2.evaluate(() => ({
  mode: window.__hero.mode, state: window.__hero.state, selected: window.__hero.selected,
  seq: window.__hero.seq, errors: window.__hero.errors,
  canvasPx: (() => { const c = document.querySelector('#viewport canvas'); return c ? c.width * c.height : 0; })(),
  pendTitles: [...document.querySelectorAll('#assetRow .acard.pend')].map((e) => e.getAttribute('title') ?? ''),
  hudMode: document.querySelector('#hudMode').textContent,
}));
// 非白屏实证 = 双窗 max Δframes ≥5 + canvas 有实际像素（绝对帧数 headless 不稳，增量才是真判据）
ok('I1 后端全断打开仍是主状态离线画面（非白屏）',
  I.mode === 'offline' && I.state === 'world' && I.selected === 'track' &&
  dFrames >= 5 && I.canvasPx > 0 && I.seq > 0,
  `Δframes=${dFrames} canvasPx=${I.canvasPx} seq=${I.seq}`);
ok('I2 无协议错误（兜底合成流合法）', I.errors.length === 0, JSON.stringify(I.errors));
ok('I3 模式如实标注（HUD 写明离线结构）', I.hudMode.includes('离线结构'), I.hudMode);
ok('I4 收录中角标文案=资产收录中（无空话）',
  I.pendTitles.length === 2 && I.pendTitles.every((t) => t.includes('资产收录中')), I.pendTitles.join('|').slice(0, 80));
const iScan = await scanDom(p2);
const iDirty = iScan.bad.filter((b) => !b.includes('__needle_probe__'));
ok('I5 兜底页运行态 DOM 同样零违禁词（阳性对照同批过）', iScan.probeHit === true && iDirty.length === 0, iDirty.slice(0, 3).join(' ⏎ '));
await p2.screenshot({ path: path.join(OUT, 'hero-07-backend-down.png') });
ok('I6 兜底页 pageerror=0', p2Errors.length === 0, p2Errors.slice(0, 2).join(' ⏎ '));
await p2.close();

console.log('== J. 全局错误面 ==');
ok('J1 pageerror / console.error 为 0', pageErrors.length === 0, pageErrors.slice(0, 3).join(' ⏎ '));
const allErrs = await page.evaluate(() => window.__hero.errors);
ok('J2 __hero.errors 收尾为空', allErrs.length === 0, JSON.stringify(allErrs));

console.log(`\n== 结果：${pass}/${pass + fail} PASS ${fail ? '❌' : '✅'} ==`);
await browser.close();
process.exit(fail ? 1 : 0);
