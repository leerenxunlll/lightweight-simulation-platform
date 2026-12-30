// ============================================================================
// 演示页真机校验（playwright-core + 本机 Edge 无头，走 ANGLE→D3D11）
//
// 运行前先起服务：node spike/demo/serve.mjs   （默认 127.0.0.1:8901）
// 运行：node spike/demo/verify.mjs
// 产物：results/verify_report.json + results/shots/*.png
//
// 断言的是「页面真的能看、真的在动、数据真的是录制来的」：
//   · 11 body / 17 GLB 全加载、协议层 0 错误 0 告警
//   · 取景：相机距框球心 ≈ viewport._frameScene 反解值；地面 plane 不参与包围盒（对比改动前 11m）
//   · 逐点 seek 画面必须不同（不是静止图），且 xfrc 读数随 sim_time 变
//   · 时间轴拖动、播放/暂停/倍速、阶段跳转、视角预设、拖拽旋转、拾取选中
//   · 事件/告警计数为 0、seq 连续
// ============================================================================
import fs from 'node:fs';
import path from 'node:path';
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
const OUT = path.join(HERE, 'results');
const SHOTS = path.join(OUT, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });
const URL = process.env.DEMO_URL || 'http://127.0.0.1:8901/index.html';

const checks = [];
function check(name, pass, detail) { checks.push({ name, pass: !!pass, detail }); }

const browser = await chromium.launch({
  executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  headless: true,
  args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader', '--window-size=1440,900'],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const consoleErrors = [];
page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', e => consoleErrors.push('PAGEERROR: ' + e.message));

await page.goto(URL, { waitUntil: 'load' });
await page.waitForFunction(() => window.__sceneReady === true, null, { timeout: 60000 }).catch(() => {});
await page.waitForTimeout(1200);

// ---------- 1. 加载与资产 ----------
const s1 = await page.evaluate(() => {
  const rec = window.__demo.rec;
  const sc = rec?.scene ?? {};
  const a0 = (sc.assets ?? [])[0] ?? {};
  return {
    loaded: window.__demo.loaded,
    sceneReady: window.__demo.sceneReady,
    errors: window.__demo.errors,
    bodies: sc.bodies?.length ?? null,
    meshes: (sc.assets ?? []).flatMap(a => a.meshes ?? []).length,
    meshCache: window.__demo.vp.meshCache.size,
    geomNodes: window.__demo.vp.geomNodes.size,
    frames: rec?.states?.length ?? null,
    duration: window.__demo.pb?.duration ?? null,
    fps: window.__demo.vp.stats.frames,
    checks: window.__demo.checks,
    frameInfo: window.__demo.frameInfo,
    // assets 表来自 lulusim 正式出口（不是演示侧 bridge）：
    // 顶层四字段 + 17 条 name/url 逐字 == geoms[].mesh、url = glb/<短名>.glb、triangles 为真值
    asset: { id: a0.asset_id, license: a0.license, licenseUrl: a0.license_url,
      n: a0.meshes?.length ?? 0, triSum: (a0.meshes ?? []).reduce((s, m) => s + (m.triangles || 0), 0),
      triZero: (a0.meshes ?? []).filter(m => !m.triangles).length },
    assetMatch: (() => {
      const names = (a0.meshes ?? []).map(m => m.name);
      const geoms = new Set();
      for (const b of sc.bodies ?? []) for (const g of b.geoms ?? []) if (g.kind === 'mesh' && g.mesh) geoms.add(g.mesh);
      const byName = new Map((a0.meshes ?? []).map(m => [m.name, m]));
      const missing = [...geoms].filter(n => !byName.has(n));
      const urlBad = (a0.meshes ?? []).filter(m => m.url !== 'glb/' + m.name.split('/').pop() + '.glb').map(m => m.url);
      const extra = names.filter(n => !geoms.has(n));
      return { geomMeshes: geoms.size, missing, urlBad, extra };
    })(),
  };
});
check('页面加载 + 场景就绪，协议层 0 错误', s1.loaded && s1.sceneReady && s1.errors.length === 0, s1.errors);
check('11 body / 17 GLB 全部加载进视口', s1.bodies === 11 && s1.meshes === 17 && s1.meshCache === 17,
  { bodies: s1.bodies, meshes: s1.meshes, meshCache: s1.meshCache, geomNodes: s1.geomNodes });
// lulusim 正式 assets 出口（ai-pian 1245de2）：17 条 / 与 geoms[].mesh 逐字对上 / url 约定 / triangles 真值
check('assets 来自 lulusim 正式出口（17 条 · name==geoms[].mesh · url=glb/<短名>.glb · triangles 真值）',
  s1.asset.id === 'so101' && s1.asset.license === 'Apache-2.0' && /SO-ARM100\/blob\/main\/LICENSE/.test(s1.asset.licenseUrl || '')
  && s1.asset.n === 17 && s1.assetMatch.geomMeshes === 17 && s1.assetMatch.missing.length === 0
  && s1.assetMatch.urlBad.length === 0 && s1.assetMatch.extra.length === 0
  && s1.asset.triZero === 0 && s1.asset.triSum > 100000,
  { asset: s1.asset, assetMatch: s1.assetMatch });
check('1080 帧 / 5.4s 录制解析（seq 连续 0 跳号、world 槽恒等、xfrc 长度=77）',
  s1.frames === 1080 && Math.abs(s1.duration - 5.4) < 1e-6 + s1.checks.dt && s1.checks.seqContinuous
  && s1.checks.worldSlotOk && s1.checks.xfrcLenOk,
  { frames: s1.frames, duration: s1.duration, checks: s1.checks });
check('0 告警 / 0 事件（录制数据未触发 solver_warning）',
  s1.checks.warnings === 0 && s1.checks.evCount === 0,
  { warnings: s1.checks.warnings, events: s1.checks.evCount });

// ---------- 2. 取景：地面 plane 不进包围盒、主体（机械臂）占屏 ----------
const cam = await page.evaluate(() => {
  const vp = window.__demo.vp, rig = window.__demo.rig;
  const f = window.__demo.frameInfo;
  const dist = vp.camera.position.distanceTo(rig.target);
  // 主体占屏量测：机械臂（除 table/ground/cube）包围盒 8 角点投影到 NDC，取 10 个时刻的并集
  const V = vp.camera.position.constructor;
  const bodies = vp.sceneMsg.bodies;
  const pb = window.__demo.pb;
  const wasPaused = !pb.playing;
  pb.pause();
  return (async () => {
    let armMinX = 1e9, armMaxX = -1e9, armMinY = 1e9, armMaxY = -1e9, armOut = 0;
    const times = [0.005, 0.75, 1.35, 1.6, 2.25, 2.6, 3.15, 3.8, 4.2, 5.4];
    for (const t of times) {
      pb.seek(t);
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      let mnx = 1e9, mxx = -1e9, mny = 1e9, mxy = -1e9;
      for (const [id, node] of vp.bodyNodes) {
        const b = bodies.find(x => x.id === id);
        if (!b || /^(table|ground|cube)$/i.test(b.name)) continue;
        node.traverse(o => {
          if (!o.isMesh || o.userData.isGroundPlane) return;
          const g = o.geometry; if (!g.boundingBox) g.computeBoundingBox();
          const bb = g.boundingBox; o.updateWorldMatrix(true, false);
          for (let i = 0; i < 8; i++) {
            const v = new V(i & 1 ? bb.max.x : bb.min.x, i & 2 ? bb.max.y : bb.min.y, i & 4 ? bb.max.z : bb.min.z)
              .applyMatrix4(o.matrixWorld).project(vp.camera);
            mnx = Math.min(mnx, v.x); mxx = Math.max(mxx, v.x);
            mny = Math.min(mny, v.y); mxy = Math.max(mxy, v.y);
          }
        });
      }
      if (mnx < -1 || mxx > 1 || mny < -1 || mxy > 1) armOut++;
      armMinX = Math.min(armMinX, mnx); armMaxX = Math.max(armMaxX, mxx);
      armMinY = Math.min(armMinY, mny); armMaxY = Math.max(armMaxY, mxy);
    }
    pb.seek(0.005);
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    return { frameInfo: f, camPos: vp.camera.position.toArray().map(v => +v.toFixed(3)),
      rigDist: +rig.distance.toFixed(3), camDist: +dist.toFixed(3),
      target: rig.target.toArray().map(v => +v.toFixed(3)),
      armScreen: { width: +((armMaxX - armMinX) / 2).toFixed(3), height: +((armMaxY - armMinY) / 2).toFixed(3),
        outOfFrameTimes: armOut, sampled: times.length } };
  })();
});
// 取景以「机械臂 + 方块」为主体（frameBodyFilter 排除 table/ground）：
// 框球半径实测 0.222（全场景含 0.7m 台面时 0.513）、距 0.621（全场景 1.486）
const goodFrame = cam.frameInfo && cam.frameInfo.radius < 0.3 && cam.frameInfo.distance < 1.2
  && cam.armScreen.width >= 0.2 && cam.armScreen.height >= 0.45 && cam.armScreen.outOfFrameTimes === 0;
check('取景以机械臂为主体：框半径 <0.3m / 距 <1.2m / 机械臂占屏 ≥20%×45% 且全程不出框',
  goodFrame, { frameInfo: cam.frameInfo, armScreen: cam.armScreen });
check('相机距离 = 视锥反解值（与 rig 一致，无二次抢写）',
  Math.abs(cam.camDist - cam.rigDist) < 0.02, { camDist: cam.camDist, rigDist: cam.rigDist });

await page.screenshot({ path: path.join(SHOTS, '01-默认视角.png') });

// ---------- 3. 真的在动：逐点 seek 画面不同 + 读数变化 ----------
async function seekAndShot(t, file) {
  await page.evaluate((tt) => { const pb = window.__demo.pb; pb.pause(); pb.seek(tt); }, t);
  await page.waitForTimeout(180);
  const buf = await page.screenshot({ path: file ? path.join(SHOTS, file) : undefined });
  return buf;
}
// 01-默认视角 已是 t≈0 的画面（打开即首帧），不再另存重复的 t=0 截图
const buf0 = await seekAndShot(0.0);
const buf1 = await seekAndShot(1.6, '02-t1.6-抓取.png');
const buf2 = await seekAndShot(2.6, '03-t2.6-抬起.png');
const buf3 = await seekAndShot(3.0, '04-t3.0-搬运.png');
const diff = (a, b) => {
  let n = 0; const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i += 512) if (a[i] !== b[i]) n++;
  return n;
};
check('四个时刻截图内容不同（回放在动，不是静止图/纯动画）',
  diff(buf0, buf1) > 100 && diff(buf1, buf2) > 100 && diff(buf2, buf3) > 100,
  { d01: diff(buf0, buf1), d12: diff(buf1, buf2), d23: diff(buf2, buf3) });

const readouts = await page.evaluate(() => {
  const pb = window.__demo.pb, vp = window.__demo.vp;
  const out = [];
  for (const t of [0.0, 1.6, 2.6, 3.0, 5.4]) {
    pb.seek(t);
    const st = vp.lastState;
    const ci = window.__demo.rec.scene.bodies.findIndex(b => b.name === 'cube');
    out.push({ t: +st.sim_time.toFixed(3), seq: st.seq,
      cube: st.xfrc.slice(ci * 7, ci * 7 + 3).map(v => +v.toFixed(3)) });
  }
  return out;
});
const lifted = readouts[2].cube[2] - readouts[0].cube[2];
const moved = Math.hypot(readouts[3].cube[0] - readouts[0].cube[0], readouts[3].cube[1] - readouts[0].cube[1]);
check('方块确实被抓起来了（z 抬升 >0.1m）并搬运（水平位移 >0.05m）',
  lifted > 0.1 && moved > 0.05, { lifted: +lifted.toFixed(3), moved: +moved.toFixed(3), readouts });
check('回放读数直接来自 xfrc（seq 与 sim_time 对得上：seq = t/0.005）',
  readouts.every(r => Math.abs(r.seq - Math.round(r.t / 0.005)) <= 1),
  readouts.map(r => ({ t: r.t, seq: r.seq, expect: Math.round(r.t / 0.005) })));

// ---------- 4. 控制条 ----------
await page.evaluate(() => { const pb = window.__demo.pb; pb.pause(); pb.seek(0); window.__demo.ended = false; });
await page.click('#btnPlay');
await page.waitForTimeout(400);
const playing1 = await page.evaluate(() => ({ playing: window.__demo.pb.playing, t: window.__demo.pb.simClock }));
await page.click('#btnPlay');
const playing2 = await page.evaluate(() => ({ playing: window.__demo.pb.playing }));
check('播放 / 暂停按钮生效', playing1.playing === true && playing2.playing === false, { playing1, playing2 });

await page.evaluate(() => { const pb = window.__demo.pb; pb.seek(0); pb.play(); });
await page.selectOption('#rate', '4');
await page.waitForTimeout(150);
const rate = await page.evaluate(() => window.__demo.pb.rate);
check('倍速切换 4× 生效', rate === 4, { rate });
await page.evaluate(() => { const pb = window.__demo.pb; pb.pause(); pb.setRate(1); pb.seek(0); });

// 时间轴拖动（直接触发 input 事件，等同用户拖）
await page.evaluate(() => {
  const s = document.querySelector('#seek');
  s.value = '600';
  s.dispatchEvent(new Event('input', { bubbles: true }));
});
await page.waitForTimeout(150);
const scrubT = await page.evaluate(() => +window.__demo.pb.simClock.toFixed(3));
check('时间轴拖到 60% → simClock ≈ 0.6×5.4s', Math.abs(scrubT - 3.24) < 0.12, { scrubT });

// 阶段跳转：点「抬起」
await page.click('#phases button[data-name="抬起"]');
await page.waitForTimeout(120);
const phT = await page.evaluate(() => ({ t: +window.__demo.pb.simClock.toFixed(3), phase: window.__demo.phase?.name }));
check('点阶段「抬起」跳到该段首帧（≈1.35s）且状态栏阶段同步',
  Math.abs(phT.t - 1.35) < 0.1 && phT.phase === '抬起', phT);

// 单步
await page.click('#btnNext');
const stepT = await page.evaluate(() => +window.__demo.pb.simClock.toFixed(3));
check('单步 ► 前进一帧（+0.005s）', Math.abs(stepT - (phT.t + 0.005)) < 1e-6, { before: phT.t, after: stepT });

// ---------- 5. 视角交互 ----------
const camA = await page.evaluate(() => window.__demo.rig.getState());
await page.click('#viewBtns button[data-view="top"]');
const camTop = await page.evaluate(() => window.__demo.rig.getState());
check('视角预设「俯视」改变极角', camTop.phi < 0.5 && camA.phi > 0.5, { before: camA.phi, after: camTop.phi });

// 拖拽旋转（在画布中央按下拖 120px）
const box = await page.locator('#viewport').boundingBox();
const cx = box.x + box.width / 2, cy = box.y + box.height / 2;
await page.mouse.move(cx, cy);
await page.mouse.down();
await page.mouse.move(cx + 130, cy + 10, { steps: 8 });
await page.mouse.up();
await page.waitForTimeout(100);
const camB = await page.evaluate(() => window.__demo.rig.getState());
check('左键拖拽旋转改变方位角', Math.abs(camB.theta - camTop.theta) > 0.2, { before: camTop.theta, after: camB.theta });

// 滚轮缩放
await page.mouse.move(cx, cy);
await page.mouse.wheel(0, -300);
await page.waitForTimeout(80);
const camC = await page.evaluate(() => window.__demo.rig.getState());
check('滚轮缩放改变相机距离', camC.distance < camB.distance, { before: camB.distance, after: camC.distance });

// 复位
await page.dblclick('#viewport', { position: { x: box.width / 2, y: box.height / 3 } });
await page.waitForTimeout(80);
const camD = await page.evaluate(() => window.__demo.rig.getState());
check('双击复位回到初始取景', Math.abs(camD.distance - cam.camDist) < 0.05 || Math.abs(camD.distance - cam.rigDist) < 0.05,
  { after: camD.distance, initial: cam.rigDist });

// 拾取：点击机械臂主体（先 seek 到抬起帧，取屏幕中心附近）
await page.evaluate(() => { const pb = window.__demo.pb; pb.pause(); pb.seek(2.6); });
await page.waitForTimeout(200);
const picked = await page.evaluate(() => {
  const vp = window.__demo.vp;
  // 用投影找一个 body 的屏幕坐标，再点它——不靠运气点像素
  const target = vp.sceneMsg.bodies.find(b => b.name === 'arm/upper_arm');
  const node = vp.bodyNodes.get(target.id);
  const V = node.position.clone(); node.parent.localToWorld(V);
  V.project(vp.camera);
  const r = vp.renderer.domElement.getBoundingClientRect();
  return { name: target.name, x: r.left + (V.x * 0.5 + 0.5) * r.width, y: r.top + (-V.y * 0.5 + 0.5) * r.height };
});
await page.mouse.click(picked.x, picked.y);
await page.waitForTimeout(120);
const sel = await page.evaluate(() => ({ selected: window.__demo.selected, badge: document.querySelector('#selName').textContent }));
check('单击零件即可选中（按 body name，协议 §2.1 约定）', !!sel.selected, { clickedAt: picked.name, sel });

// ---------- 6. 信息条 / 状态条 ----------
// 数据来源条默认折叠：先量折叠态（只占一行，画面占比不被挤掉），再点开量 10 格明细
const vpCollapsed = await page.evaluate(() => {
  const b = document.querySelector('#viewport').getBoundingClientRect();
  const c = document.querySelector('#infoBar').getBoundingClientRect();
  return { infoH: Math.round(c.height), vpH: Math.round(b.height), vpPct: Math.round(b.height / innerHeight * 100) };
});
check('数据来源条默认折叠（一行 ≈ 40px），视口占屏 ≥ 60%',
  vpCollapsed.infoH < 60 && vpCollapsed.vpPct >= 60, vpCollapsed);
await page.click('#btnInfo');
await page.waitForTimeout(120);
const dom = await page.evaluate(() => ({
  infoCells: document.querySelectorAll('#infoGrid .cell').length,
  infoBad: document.querySelectorAll('#infoGrid .cell.bad').length,
  infoText: document.querySelector('#infoGrid').textContent.replace(/\s+/g, ' ').trim(),
  factsText: document.querySelector('#infoFacts').textContent.replace(/\s+/g, ' ').trim(),
  factsCount: document.querySelectorAll('#infoFacts .f').length,
  expanded: document.querySelector('#infoBar').classList.contains('collapsed') === false,
  stSeq: document.querySelector('#stSeq').textContent,
  stTime: document.querySelector('#stTime').textContent,
  stBodies: document.querySelector('#stBodies').textContent,
  stWarn: document.querySelector('#stWarn').textContent,
  stGaps: document.querySelector('#stGaps').textContent,
  stCubePos: document.querySelector('#stCubePos').textContent,
  badge: document.querySelector('#badgeEngine').textContent,
  phases: [...document.querySelectorAll('#phases button')].map(b => b.textContent),
  errShown: !document.querySelector('#err').hidden,
}));
check('「数据来源」可展开：10 格校验明细无红格（自检全绿）',
  dom.expanded && dom.infoCells === 10 && dom.infoBad === 0, { cells: dom.infoCells, bad: dom.infoBad });
check('折叠态一行事实含关键读数（录制/帧数/xfrc=7×11/seq 连续/0 告警/0 错误）',
  dom.factsCount === 8 && /grasp\.simrec/.test(dom.factsText) && /1080 帧/.test(dom.factsText)
  && /77 = 7×11/.test(dom.factsText) && /1→1080 连续/.test(dom.factsText) && /告警 0/.test(dom.factsText),
  { count: dom.factsCount, text: dom.factsText.slice(0, 300) });
check('展开明细含关键事实（引擎/帧数/xfrc 长度/seq 连续/0 告警）',
  /mujoco 4\.2\.0/.test(dom.infoText) && /1080 帧/.test(dom.infoText) && /xfrc 77/.test(dom.infoText)
  && /连续 · 0 跳号/.test(dom.infoText) && /0 条告警/.test(dom.infoText),
  dom.infoText.slice(0, 400));
await page.click('#btnInfo');   // 收回去，截图保持折叠态
await page.waitForTimeout(100);
check('底部状态条六项实时读数齐全（seq / sim_time / bodies / gaps / warnings / 原始槽位）',
  dom.stBodies === '11' && dom.stWarn === '0' && dom.stGaps === '0' && /^\[/.test(dom.stCubePos),
  { seq: dom.stSeq, time: dom.stTime, cube: dom.stCubePos });
check('阶段条 8 段齐全', dom.phases.length === 8 && dom.phases[0] === '静置' && dom.phases[7] === '抬起离开', dom.phases);
check('引擎徽标写明真实物理仿真录制', /MuJoCoCore 4\.2\.0/.test(dom.badge) && /真实物理仿真录制/.test(dom.badge), dom.badge);
check('无错误横幅（页内错误通道未触发）', dom.errShown === false, { errShown: dom.errShown });

// ---------- 7. 播到结尾：自动停 + 提示 + 可重播 ----------
await page.evaluate(() => { const pb = window.__demo.pb; pb.setRate(4); pb.seek(4.9); pb.play(); });
await page.waitForFunction(() => window.__demo.ended === true, null, { timeout: 15000 }).catch(() => {});
const ended = await page.evaluate(() => ({
  ended: window.__demo.ended,
  lastSeq: window.__demo.vp.lastState?.seq,
  lastTime: window.__demo.vp.lastState?.sim_time,
  btn: document.querySelector('#btnPlay').textContent,
}));
check('播到 5.4s 自动停（末帧 seq 1080）并提示可重播',
  ended.ended === true && ended.lastSeq === 1080 && Math.abs(ended.lastTime - 5.4) < 0.01 && /重播/.test(ended.btn),
  ended);

// ---------- 8. 控制台零报错 ----------
check('浏览器控制台 0 error（含 pageerror）', consoleErrors.length === 0, consoleErrors);

await page.screenshot({ path: path.join(SHOTS, '05-结尾.png') });

// 汇总
const failed = checks.filter(c => !c.pass);
const report = {
  mode: 'demo_verify', url: URL, generated_at: new Date().toISOString(),
  summary: { total: checks.length, pass: checks.length - failed.length, fail: failed.length },
  scene: s1, frameInfo: cam.frameInfo, readouts, dom: { ...dom, infoText: dom.infoText.slice(0, 300) },
  consoleErrors, checks,
};
fs.writeFileSync(path.join(OUT, 'verify_report.json'), JSON.stringify(report, null, 1), 'utf8');
for (const c of checks) console.log(`${c.pass ? 'PASS' : 'FAIL'} | ${c.name}${c.pass ? '' : ' | ' + JSON.stringify(c.detail)}`);
console.log(`\n${failed.length === 0 ? '全部 PASS' : failed.length + ' 项 FAIL'}（${checks.length} 项）`);
console.log('结果写入 ' + path.join(OUT, 'verify_report.json'));

await browser.close();
process.exit(failed.length === 0 ? 0 : 1);
