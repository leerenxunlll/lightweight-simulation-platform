// ============================================================================
// 快照协议适配层 · 浏览器 e2e（playwright-core + 本机 Edge 无头，走 ANGLE→D3D11）
// 运行：node test/e2e.mjs
// 前置：python test/make_fixtures.py（夹具）+ web/glb/（UR5e GLB 副本）
//
// 凭证纪律（方案 B 制度化）：e2e 结果写 results_e2e/e2e_check.json（校验产物），
// 不触碰任何 bench 凭证；断言读页面内归档对象而非仅退出码。
// 覆盖：锚点 4（.simrec 同一视口回放）+ 锚点 2/3 联动（中途编辑）+ B11 告警 UI
//       + 全部负向夹具必须显式报错 + seek/变速 + 拾取选中。
// ============================================================================
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

// playwright-core 复用 asset-convert/test 的既有安装（vendor 不重复入库）
const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require('playwright-core')); }
catch {
  const pwPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)),
    '../../asset-convert/test/node_modules/playwright-core');
  ({ chromium } = require(pwPath));
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const WEB = path.join(ROOT, 'web');
const OUT = path.join(ROOT, 'results_e2e');
fs.mkdirSync(OUT, { recursive: true });
const PORT = Number(process.env.PORT || 8793);
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.glb': 'model/gltf-binary', '.simrec': 'application/x-ndjson; charset=utf-8', '.png': 'image/png' };

// 服务根 = snap-adapter 根（浏览器把 ../src/ 规范化为 /src/，故不能只服务 web/）
const server = http.createServer((req, res) => {
  const rel = decodeURIComponent(req.url.split('?')[0]).replace(/^\/+/, '') || 'web/index.html';
  const fp = path.resolve(ROOT, rel);
  // 路径穿越防护：按分隔符边界比较（verify.js c2ac65a 同款）
  if (!(fp === ROOT || fp.startsWith(ROOT + path.sep)) || !fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
    res.writeHead(404); res.end('404'); return;
  }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
  fs.createReadStream(fp).pipe(res);
});

const results = { mode: 'verify', generated_at: null, checks: [], errors: [] };
function check(name, pass, detail) {
  results.checks.push({ name, pass: !!pass, detail });
  console.log(`${pass ? 'PASS' : 'FAIL'} | ${name} | ${typeof detail === 'object' ? JSON.stringify(detail) : detail}`);
}

async function loadPage(page, fixture, autoplay = false) {
  await page.goto(`http://127.0.0.1:${PORT}/web/index.html?fixture=${fixture}${autoplay ? '&autoplay=1' : ''}`,
    { waitUntil: 'networkidle' });
  await page.waitForFunction(() => window.__loaded === true, null, { timeout: 60000 });
}

(async () => {
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.on('pageerror', e => results.errors.push('pageerror: ' + e.message));

  // ---------- 1. 正向回放（锚点 4：真实 UR5e .simrec 同一视口消费） ----------
  await loadPage(page, 'ur5e_swing.simrec');
  await page.waitForFunction(() => window.__sceneReady === true, null, { timeout: 60000 });
  const sceneInfo = await page.evaluate(() => ({
    revision: window.__vp.sceneMsg.revision, bodies: window.__vp.sceneMsg.bodies.length,
    rebuilds: window.__vp.stats.rebuilds,
  }));
  check('正向：scene 构建（8 body 含 world）', sceneInfo.bodies === 8 && sceneInfo.rebuilds === 1, sceneInfo);

  // seek 到 1.0s：断言 three 世界位姿与 xfrc 槽位一致（z-up→y-up 换算独立复算）
  const seekCheck = await page.evaluate(() => {
    window.__pb.seek(1.0);
    const st = window.__lastState;
    const b = window.__vp.sceneMsg.bodies[3]; // 声明序第 4 个 body
    const i = 3, o = i * 7;
    const pose = window.__vp.debugBodyPose(b.name);
    // 期望 y-up：pos=(x, z, -y)；quat_xyzw 经 Rzup(-90°x) 左乘
    const [x, y, z, qw, qx, qy, qz] = st.xfrc.slice(o, o + 7);
    // Rzup = 绕 x 转 -90°：quat_wxyz = [cos(-45°), sin(-45°), 0, 0]
    const c = Math.SQRT1_2, s = -Math.SQRT1_2;
    // Hamilton 积 q_expect = qzup ⊗ q_body（wxyz；three Quaternion.multiply 同式）
    const mul = (a, b2) => {
      const [aw, ax, ay, az] = a, [bw, bx, by, bz] = b2;
      return [
        aw*bw - ax*bx - ay*by - az*bz,
        aw*bx + ax*bw + ay*bz - az*by,
        aw*by - ax*bz + ay*bw + az*bx,
        aw*bz + ax*by - ay*bx + az*bw];
    };
    const qe = mul([c, s, 0, 0], [qw, qx, qy, qz]);
    const pe = [x, z, -y];
    const posErr = Math.hypot(pose.pos_yup[0]-pe[0], pose.pos_yup[1]-pe[1], pose.pos_yup[2]-pe[2]);
    // three 的 Quaternion.toArray() 是 xyzw 序（与协议 wxyz 不同！），换算后再比
    const poseWxyz = [pose.quat_xyzw[3], pose.quat_xyzw[0], pose.quat_xyzw[1], pose.quat_xyzw[2]];
    // quat 双覆盖（q 与 -q 同旋转）
    const qd = Math.min(
      Math.hypot(...poseWxyz.map((v, k) => v - qe[k])),
      Math.hypot(...poseWxyz.map((v, k) => v + qe[k])));
    return { body: b.name, sim_time: st.sim_time, posErr, quatErr: qd };
  });
  check('seek(1.0s)：three 世界位姿 = xfrc 槽位独立换算（pos≤1e-6, quat≤1e-6）',
    seekCheck.posErr <= 1e-6 && seekCheck.quatErr <= 1e-6, seekCheck);

  // 播放 2 秒真实回放：seq 推进、无协议错误
  await page.evaluate(() => { window.__pb.seek(0); window.__pb.play(); });
  await page.waitForTimeout(2000);
  const playInfo = await page.evaluate(() => ({
    seq: window.__lastState.seq, sim_time: window.__lastState.sim_time,
    errors: window.__errors, gaps: window.__vp.stats.seqGaps,
  }));
  check('实时回放 2s：seq 推进且零协议错误', playInfo.seq > 30 && playInfo.errors.length === 0, playInfo);
  await page.screenshot({ path: path.join(OUT, 'playback.png') });

  // 变速 4× 播到结尾
  await page.evaluate(() => { window.__pb.setRate(4); window.__pb.play(); });
  await page.waitForFunction(() => window.__ended === true, null, { timeout: 30000 });
  const endInfo = await page.evaluate(() => ({
    seq: window.__lastState.seq, sim_time: window.__lastState.sim_time, errors: window.__errors.length }));
  check('4× 变速播完：末帧 seq=179 / sim_time≈2.983', endInfo.seq === 179 && endInfo.errors === 0, endInfo);

  // 拾取选中（按 body 投影点点击；不点「视口正中」——取景收紧后正中可能落在机械臂间隙，
  // 射线打到世界地面 plane 会返回 'world'，断言会空过）
  const picked = await page.evaluate(() => {
    const vp = window.__vp;
    const r = vp.renderer.domElement.getBoundingClientRect();
    const V = vp.camera.position.constructor;
    const tried = [];
    for (const b of vp.sceneMsg.bodies) {
      if (b.name === 'world') continue;
      const pose = vp.debugBodyPose(b.name);
      if (!pose) continue;
      const p = new V(...pose.pos_yup).project(vp.camera);
      const x = r.left + (p.x + 1) / 2 * r.width;
      const y = r.top + (1 - p.y) / 2 * r.height;
      const hit = vp.pick(x, y);
      tried.push({ body: b.name, hit });
      if (hit && hit !== 'world') return { ok: hit, tried };
    }
    return { ok: null, tried };
  });
  check('拾取选中返回 body name（按 body 投影点，命中非 world）',
    typeof picked.ok === 'string' && picked.ok.length > 0 && picked.ok !== 'world', picked);

  // ---------- 2. solver_warning UI（B11：显著提示不得静默） ----------
  await loadPage(page, 'ur5e_warning.simrec');
  await page.waitForFunction(() => window.__sceneReady === true, null, { timeout: 60000 });
  await page.evaluate(() => window.__pb.seek(1.5)); // 精确落在第 90 帧（告警帧）
  await page.waitForTimeout(300);
  const warnInfo = await page.evaluate(() => {
    const banner = document.querySelector('.snap-warning-banner');
    return {
      warnings: window.__warnings.length,
      bannerVisible: banner && banner.style.display !== 'none',
      bannerText: banner ? banner.textContent : null,
      payload: window.__warnings[0]?.payload,
    };
  });
  check('solver_warning：onWarning 回调 + 红色横幅可见且含 body/位移/速度',
    warnInfo.warnings === 1 && warnInfo.bannerVisible &&
    warnInfo.bannerText.includes('wrist_3_link') && warnInfo.bannerText.includes('1.8'),
    { warnings: warnInfo.warnings, bannerVisible: warnInfo.bannerVisible, text: warnInfo.bannerText?.slice(0, 80) });
  await page.screenshot({ path: path.join(OUT, 'solver_warning.png') });

  // ---------- 3. 中途编辑（锚点 2/3：revision+1 重建、相机不重置、新 body 出现） ----------
  await loadPage(page, 'ur5e_edit.simrec');
  await page.waitForFunction(() => window.__sceneReady === true, null, { timeout: 60000 });
  const camBefore = await page.evaluate(() => { window.__pb.seek(1.0); return window.__vp.camera.position.toArray(); });
  await page.evaluate(() => window.__pb.seek(2.5)); // 越过第 120 帧编辑点
  await page.waitForFunction(() => window.__vp.sceneMsg.revision === 2, null, { timeout: 30000 });
  await page.waitForTimeout(500);
  const editInfo = await page.evaluate((camBefore) => {
    const vp = window.__vp;
    const cube = vp.debugBodyPose('e2e_cube');
    const camMoved = vp.camera.position.toArray().some((v, i) => Math.abs(v - camBefore[i]) > 1e-9);
    return {
      revision: vp.sceneMsg.revision, bodies: vp.sceneMsg.bodies.length,
      rebuilds: vp.stats.rebuilds, cubePose: cube, camMoved,
      errors: window.__errors,
    };
  }, camBefore);
  check('中途编辑：revision=2 / 9 body / cube 直摆到位 / 相机不被重置 / 零错误',
    editInfo.revision === 2 && editInfo.bodies === 9 && editInfo.cubePose !== null &&
    !editInfo.camMoved && editInfo.errors.length === 0,
    { revision: editInfo.revision, bodies: editInfo.bodies, rebuilds: editInfo.rebuilds,
      cube: editInfo.cubePose?.pos_yup, camMoved: editInfo.camMoved });
  await page.screenshot({ path: path.join(OUT, 'after_edit.png') });

  // ---------- 4. 负向夹具：必须显式报错，禁止静默渲染 ----------
  const negatives = [
    ['bad_missing_world.simrec', 'E_XFRC_LEN'],
    ['bad_quat_order.simrec', 'E_WORLD_POSE'],
    ['bad_seq.simrec', 'E_SEQ_MONO'],
    ['bad_version.simrec', 'E_VERSION'],
  ];
  for (const [fixture, code] of negatives) {
    await loadPage(page, fixture);
    const info = await page.evaluate(() => ({ errors: window.__errors }));
    const hit = info.errors.some(e => e.code === code);
    check(`负向 ${fixture} → ${code} 显式报错`, hit, info.errors);
  }
  await page.screenshot({ path: path.join(OUT, 'negative_rejected.png') });

  // ---------- 收尾 ----------
  check('运行期无未捕获 JS 错误', results.errors.length === 0, results.errors.slice(0, 5));
  results.generated_at = new Date().toISOString();
  const failed = results.checks.filter(c => !c.pass);
  results.PASS = failed.length === 0;
  fs.writeFileSync(path.join(OUT, 'e2e_check.json'), JSON.stringify(results, null, 1));
  console.log(`\n结果写入 ${path.join(OUT, 'e2e_check.json')}`);
  await browser.close();
  server.close();
  console.log(failed.length ? `\n${failed.length} 项 FAIL` : '\n全部 PASS');
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error('FATAL', e); server.close(); process.exit(2); });