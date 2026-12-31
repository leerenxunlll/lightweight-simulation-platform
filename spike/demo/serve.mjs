// ============================================================================
// 演示静态服务（只监听 127.0.0.1，跑在本机给老板/评审/客户看）
//
//   node spike/demo/serve.mjs                  # → http://127.0.0.1:8901/（回放页）
//   node spike/demo/serve.mjs --with-live      # 同上一条命令 + 自动拉起实时服务
//   PORT=9000 node spike/demo/serve.mjs --with-live
//
// 做四件事：
//   1. 正确 MIME（.mjs/.js/.glb/.simrec/.json）——ES module 与 GLB 都不能被当 octet-stream
//   2. **/glb/* 路径映射**：从 spike/asset-convert/out_so101/glb/ 读（GLB 不入库，
//      与 a4 同口径；可用 DEMO_GLB_DIR 指向别的资产输出目录）
//   3. 启动预检 + 清晰报错：vendor（three）缺失时自动从 unpkg 取（sha256 固定校验），
//      离线取不到 / GLB 缺失时**明确告诉你怎么补**，而不是让页面白屏
//   4. `--with-live`：探测/拉起艾皮安的 lulusim.live 实时服务（每 preset 一进程一端口），
//      并向页面提供 `/api/presets`（preset→端口 注册表，页面选择器读它，不硬编码）。
//      · 默认拉起 LIVE_PRESETS（缺省 "so101=8675,track=8676,quad=8677"，与后端 PRESETS 同源）
//      · 端口已被占用且 /health 通 → 视为已在跑，不重复起
//      · 解释器探测：LULUSIM_PYTHON → python → py -3，要求能在 LULUSIM_DIR 下
//        `import lulusim.live`；找不到 → 明确报「未检测到 lulusim」并给手动起法，不崩
//      · `--no-spawn`：只探测不拉起（你自己起服务时用）
//      · **serve 退出时带走自己 spawn 的子进程**（不留孤儿占端口）
//
// 为什么不用 file:// 直接开：ES module + fetch 在 file:// 下被浏览器同源策略拦，
// 所以必须走这个本地服务；它没有任何依赖，node 自带 http 即可。
// ============================================================================
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const PORT = Number(process.env.PORT || 8901);
const GLB_DIR = path.resolve(process.env.DEMO_GLB_DIR
  || path.join(REPO, 'spike', 'asset-convert', 'out_so101', 'glb'));
const FIXTURES = path.join(HERE, 'fixtures');

// ---- --with-live 相关配置（全部可 env 覆盖，方便 verify_live 用假后端跑同一条链路） ----
const ARGS = process.argv.slice(2);
const WITH_LIVE = ARGS.includes('--with-live');
const NO_SPAWN = ARGS.includes('--no-spawn');
const LIVE_PRESETS = (process.env.LIVE_PRESETS || 'so101=8675,track=8676,quad=8677')
  .split(',').map((s) => s.trim()).filter(Boolean).map((kv) => {
    const [preset, port] = kv.split('=');
    return { preset: preset.trim(), port: Number(port) };
  });
// lulusim 包所在目录（艾皮安 worktree 根；也可指到任何 pip install -e 后的仓库根）
const LULUSIM_DIR = path.resolve(process.env.LULUSIM_DIR
  || path.resolve(REPO, '..', 'lulu-wt-ai'));
// 探测/spawn 的实际 cwd：目录不存在时回退本仓库根（tag 复核发现的客户坑：纯 pip 装包
// 没有源码 clone 时 LULUSIM_DIR 默认值不存在，Windows 上 spawnSync 对坏 cwd 直接 ENOENT，
// 明明解释器能 import lulusim 也报「未检测到」。回退后解释器走 site-packages 即可命中）
const PROBE_DIR = fs.existsSync(LULUSIM_DIR) ? LULUSIM_DIR : REPO;

// vendor：three 0.170.0（MIT）+ GLTFLoader/BufferGeometryUtils。不入库（仓库第三方 vendor 纪律），
// 缺失时自动取；sha256 与仓库内已有副本一致（spike/snap-adapter/web/ 实测同值）
const VENDOR = [
  { rel: 'three.module.min.js', url: 'https://unpkg.com/three@0.170.0/build/three.module.min.js',
    sha256: '08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7' },
  { rel: 'loaders/GLTFLoader.js', url: 'https://unpkg.com/three@0.170.0/examples/jsm/loaders/GLTFLoader.js',
    sha256: '45139faddd5aaf48ed2d62203d976e5cbd703db1a592de40527f9f6cf58abd44' },
  { rel: 'utils/BufferGeometryUtils.js', url: 'https://unpkg.com/three@0.170.0/examples/jsm/utils/BufferGeometryUtils.js',
    sha256: 'c25b7930e570e9ec56173cd3b866ec8d2e10016630db3937efb439daf1cedbf6' },
];
const VENDOR_DIR = path.join(HERE, 'vendor');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.glb': 'model/gltf-binary',
  '.simrec': 'application/x-ndjson; charset=utf-8',
  '.png': 'image/png',
  '.md': 'text/markdown; charset=utf-8',
};

const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const preflight = { vendor: {}, glb: { dir: GLB_DIR, ok: false, missing: [] } };

async function ensureVendor() {
  for (const v of VENDOR) {
    const fp = path.join(VENDOR_DIR, v.rel);
    if (fs.existsSync(fp)) { preflight.vendor[v.rel] = 'present'; continue; }
    try {
      const res = await fetch(v.url);
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const buf = Buffer.from(await res.arrayBuffer());
      const got = sha256(buf);
      if (got !== v.sha256) throw new Error(`sha256 不符（got ${got.slice(0, 12)}…）`);
      fs.mkdirSync(path.dirname(fp), { recursive: true });
      fs.writeFileSync(fp, buf);
      preflight.vendor[v.rel] = 'fetched';
    } catch (e) {
      preflight.vendor[v.rel] = 'MISSING: ' + e.message;
    }
  }
}

function checkGlb() {
  // 从夹具的 assets 表反推需要的 GLB（不硬编码文件名）
  const simrec = path.join(FIXTURES, 'grasp.simrec');
  const need = [];
  try {
    const head = fs.readFileSync(simrec, 'utf8').split('\n', 1)[0];
    const scene = JSON.parse(head);
    for (const a of scene.assets ?? []) for (const m of a.meshes ?? []) need.push(m.url.replace(/^glb\//, ''));
  } catch (e) {
    preflight.glb.error = '读不到夹具 ' + simrec + '：' + e.message;
    return;
  }
  preflight.glb.missing = need.filter(f => !fs.existsSync(path.join(GLB_DIR, f)));
  preflight.glb.need = need.length;
  preflight.glb.ok = need.length > 0 && preflight.glb.missing.length === 0;
}

function sendFile(res, fp, extra = {}) {
  res.writeHead(200, {
    'Content-Type': MIME[path.extname(fp).toLowerCase()] || 'application/octet-stream',
    'Cache-Control': 'no-store',
    ...extra,
  });
  fs.createReadStream(fp).pipe(res);
}

function sendJson(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(obj, null, 1));
}

await ensureVendor();
checkGlb();

// ============================================================================
// --with-live：探测 / 拉起 lulusim.live（每 preset 一进程一端口，官方 alpha 姿势）
// ============================================================================
const live = { enabled: WITH_LIVE, spawned: [], already: [], failed: [], py: null, resumed: [] };

/** 候选解释器探测：LULUSIM_PYTHON → python → py -3；要在 LULUSIM_DIR 下能 import lulusim.live */
function findPython() {
  const cands = [];
  if (process.env.LULUSIM_PYTHON) cands.push({ exe: process.env.LULUSIM_PYTHON, args: [] });
  cands.push({ exe: 'python', args: [] });
  cands.push({ exe: 'py', args: ['-3'] });
  for (const c of cands) {
    try {
      const r = spawnSync(c.exe, [...c.args, '-c', 'import lulusim.live'], {
        cwd: PROBE_DIR, encoding: 'utf8', timeout: 20000, windowsHide: true,
      });
      if (r.status === 0) return { ...c, version: (r.stdout || '').trim() };
    } catch { /* 这个候选不行，试下一个 */ }
  }
  return null;
}

async function healthOk(port) {
  try {
    const r = await fetch(`http://127.0.0.1:${port}/health`);
    if (!r.ok) return false;
    const j = await r.json();
    return j.ok === true && typeof j.engine === 'string';
  } catch { return false; }
}

async function waitHealth(port, ms = 20000) {
  const t0 = Date.now();
  for (;;) {
    if (await healthOk(port)) return true;
    if (Date.now() - t0 > ms) return false;
    await new Promise((r) => setTimeout(r, 150));
  }
}

/** 起服清暂停（演示防呆）：以 WS 脚本客户端对端口显式发 resume。
 *  契约 v0.1.3 §5.1：paused 是进程级全局态、跨连接保留、reset 也不清——上一会话留下的
 *  「暂停现场」会让新观众以为画面坏了。显式 resume ≠ 服务端隐式行为（条款禁的是那个），
 *  等价于人手点「▶ 继续」；live.py 对无 Origin 头的脚本客户端放行（CLI 同款姿势）。
 *  3s 内拿不到 ack 就放弃（不阻塞起服），页面浮层 + 心跳校准仍兜底。 */
function sendResume(port, ms = 3000) {
  return new Promise((resolve) => {
    let ws = null;
    let done = false;
    const finish = (v) => { if (!done) { done = true; clearTimeout(timer); try { ws?.close(); } catch { /* ignore */ } resolve(v); } };
    const timer = setTimeout(() => finish(false), ms);
    try {
      ws = new WebSocket(`ws://127.0.0.1:${port}/ws`);
      ws.onopen = () => ws.send(JSON.stringify({ type: 'cmd', cmd: 'resume', id: 'serve-boot' }));
      ws.onmessage = (e) => {
        try {
          const m = JSON.parse(e.data);
          if (m.type === 'ack' && m.id === 'serve-boot' && m.ok) finish(m.paused === false);
        } catch { /* 非 JSON 帧忽略 */ }
      };
      ws.onerror = () => finish(false);
    } catch { finish(false); }
  });
}

async function resumeRunning(tag) {
  for (const { preset, port } of LIVE_PRESETS) {
    if (live.failed.some((f) => f.port === port)) continue;
    if (!(await healthOk(port))) continue;
    const ok = await sendResume(port);
    live.resumed.push({ preset, port, ok });
    console.log(`    ${ok ? '✔' : '·'} ${preset}:${port} → ${tag}${ok ? '（已继续）' : '（未确认，页面上仍可手动继续）'}`);
  }
}

if (WITH_LIVE) {
  live.py = findPython();
  for (const { preset, port } of LIVE_PRESETS) {
    if (await healthOk(port)) { live.already.push({ preset, port }); continue; }
    if (!live.py) {
      live.failed.push({ preset, port, why: NO_SPAWN ? '未运行且 --no-spawn（请手动起）'
        : `未检测到能 import lulusim 的 python（探测目录=${PROBE_DIR}${PROBE_DIR !== LULUSIM_DIR ? '（LULUSIM_DIR 不存在，已回退本仓库根）' : ''}；候选解释器 python / py -3 / LULUSIM_PYTHON。`
        + '装了 lulusim 的客户直接设 LULUSIM_PYTHON=<解释器路径> 即可；或设 LULUSIM_DIR=<lulusim 仓库根>，或手动起 python -m lulusim.live）' });
      continue;
    }
    if (NO_SPAWN) { live.failed.push({ preset, port, why: '未运行且 --no-spawn' }); continue; }
    const proc = spawn(live.py.exe, [...live.py.args, '-m', 'lulusim.live', '--preset', preset, '--port', String(port)], {
      cwd: PROBE_DIR, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true,
    });
    proc._out = '';
    proc.stdout.on('data', (d) => { proc._out += d.toString(); });
    proc.stderr.on('data', (d) => { proc._out += d.toString(); });
    live.spawned.push({ preset, port, proc });
    if (!(await waitHealth(port))) {
      live.failed.push({ preset, port, why: '拉起后 /health 未就绪：' + proc._out.slice(-200) });
      try { proc.kill(); } catch { /* 已退出 */ }
    }
  }
  // 起服清暂停：对每个在跑端口（含 external 复用的）显式 resume，老板开箱即动
  await resumeRunning('起服清暂停');
}

// 退出时带走自己 spawn 的子进程（不留孤儿占端口）——SIGINT/SIGTERM/正常退出都盖
function killLive() {
  for (const { proc } of live.spawned) { try { proc.kill(); } catch { /* ignore */ } }
}
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { killLive(); process.exit(0); });
process.on('exit', killLive);

http.createServer((req, res) => {
  const urlPath = decodeURIComponent(req.url.split('?')[0]);
  const rel = urlPath.replace(/^\/+/, '');

  if (rel === 'api/preflight') return sendJson(res, 200, preflight);

  // 优雅收尾（只监听 127.0.0.1，用途：脚本/客户一键关页 + 带走 lulusim.live 子进程）。
  // Windows 上 taskkill/kill() 不触发信号 handler，孤儿清理只能靠这条路，故必须显式提供。
  if (rel === 'api/shutdown') {
    sendJson(res, 200, { ok: true, stopping: live.spawned.map((s) => `${s.preset}:${s.port}`) });
    setTimeout(() => { killLive(); process.exit(0); }, 80);
    return;
  }

  // preset 注册表：页面选择器读这里（不硬编码名单）。running = /health 当前可达；
  // server_presets = 后端 /health 自己报的 PRESETS 注册表（c7f25fb 起有）——供对照/校验与自动发现
  if (rel === 'api/presets') {
    Promise.all(LIVE_PRESETS.map(async ({ preset, port }) => {
      let h = null;
      try {
        const r = await fetch(`http://127.0.0.1:${port}/health`);
        if (r.ok) h = await r.json();
      } catch { /* 没起 */ }
      return { preset, port, ws: `ws://127.0.0.1:${port}/ws`,
        running: h?.ok === true && typeof h?.engine === 'string',  // 同 healthOk 判据：ok+engine 才算我们的服务
        health: h,
        by: live.spawned.find((s) => s.preset === preset) ? 'serve' : h ? 'external' : null };
    })).then((list) => {
      const withH = list.map((p) => ({ ...p, health: undefined, server_presets: p.health?.presets ?? null,
        engine: p.health?.engine ?? null }));
      const anyServer = list.find((p) => Array.isArray(p.health?.presets))?.health?.presets ?? null;
      sendJson(res, 200, {
        with_live: WITH_LIVE, python: live.py ? live.py.exe : null,
        lulusim_dir: LULUSIM_DIR, presets: withH, failed: live.failed,
        server_presets: anyServer,   // 后端注册表原样（发现新 preset 用；旧后端无此字段则 null）
        resumed: live.resumed,       // 起服清暂停记录 [{preset,port,ok}]（契约 §5.1 显式 resume，非服务端隐式）
      });
    });
    return;
  }

  // /glb/* → GLB_DIR（GLB 不入库，路径映射到资产管线产物目录）
  if (rel.startsWith('glb/')) {
    const name = rel.slice(4);
    if (name.includes('/') || name.includes('..')) { res.writeHead(400); res.end('bad name'); return; }
    const fp = path.join(GLB_DIR, name);
    if (!fs.existsSync(fp)) {
      // 清晰 404 JSON：页面拿到后显示可读横幅，而不是白屏
      return sendJson(res, 404, {
        error: 'GLB_MISSING', file: name, glb_dir: GLB_DIR,
        hint: 'GLB 不入库，需由资产管线生成：python -m mjcf_convert <vendor>/robotstudio_so101 '
            + './out_so101 --asset-id so101（在 spike/asset-convert 下跑），或用 DEMO_GLB_DIR 指定已有目录',
      });
    }
    return sendFile(res, fp);
  }

  // /editor/* → V2 净室新载体（spike/editor/，与旧壳并存；老板 22:3x 令实时可见）
  if (rel === 'editor' || rel.startsWith('editor/')) {
    const sub = rel === 'editor' ? 'v2.html' : rel.slice(7) || 'v2.html';
    if (sub.includes('..')) { res.writeHead(400); res.end('bad alias'); return; }
    // QA 首闸 U4 修（22:38）：v2.html importmap 相对 ./vendor/* 在 /editor/ 下 404
    // → vendor 子路径回落到 spike/demo/vendor/（three/GLTFLoader 已铺处），一行映射最小面
    if (sub.startsWith('vendor/')) {
      const fpv = path.resolve(HERE, sub);
      if (fpv.startsWith(path.join(HERE, 'vendor') + path.sep) && fs.existsSync(fpv) && !fs.statSync(fpv).isDirectory()) {
        return sendFile(res, fpv);
      }
    }
    const fp3 = path.resolve(REPO, 'spike', 'editor', sub);
    if (!fp3.startsWith(path.resolve(REPO, 'spike', 'editor') + path.sep) || !fs.existsSync(fp3) || fs.statSync(fp3).isDirectory()) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('404 ' + rel); return;
    }
    return sendFile(res, fp3);
  }

  // /snap/* → a4 适配层源码（唯一消费面，不复制粘贴第二份 protocol/viewport）
  if (rel.startsWith('snap/')) {
    const sub = rel.slice(5);
    if (!sub.startsWith('src/') || sub.includes('..')) { res.writeHead(400); res.end('bad alias'); return; }
    const fp2 = path.resolve(REPO, 'spike', 'snap-adapter', sub);
    if (!fp2.startsWith(path.resolve(REPO, 'spike', 'snap-adapter') + path.sep) || !fs.existsSync(fp2)) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('404 ' + rel); return;
    }
    return sendFile(res, fp2);
  }

  const fp = path.resolve(HERE, rel || 'index.html');
  if (!(fp === HERE || fp.startsWith(HERE + path.sep)) || !fs.existsSync(fp) || fs.statSync(fp).isDirectory()) {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('404 ' + rel);
    return;
  }
  return sendFile(res, fp);
}).listen(PORT, '127.0.0.1', () => {
  const bad = Object.entries(preflight.vendor).filter(([, v]) => v.startsWith('MISSING'));
  console.log(`演示服务：http://127.0.0.1:${PORT}/`);
  console.log(`  GLB 目录：${GLB_DIR}  → ${preflight.glb.ok ? `OK（${preflight.glb.need} 个）` : `缺 ${preflight.glb.missing.length}/${preflight.glb.need} 个：${preflight.glb.missing.join(', ')}`}`);
  if (preflight.glb.error) console.log('  ' + preflight.glb.error);
  if (!preflight.glb.ok) {
    console.log('  ⚠ 缺 GLB：机械臂会显示不全。补法：在 spike/asset-convert 下运行');
    // 用本仓库自身的 vendor 资产（客户 clone 里就有；早先硬编码过开发机的相邻 worktree 路径）
    console.log(`      python -m mjcf_convert ${path.join(REPO, 'assets', 'vendor', 'robotstudio_so101')} ./out_so101 --asset-id so101`);
    console.log('    或设 DEMO_GLB_DIR 指向已有 glb 目录（如 spike/asset-convert/out_so101_g4/glb）');
  }
  if (bad.length) {
    console.log('  ⚠ vendor 缺失：' + bad.map(([k, v]) => `${k}（${v}）`).join('；'));
    console.log('    → 手动补齐：把 three@0.170.0 的 three.module.min.js / examples/jsm/loaders/GLTFLoader.js');
    console.log('      / examples/jsm/utils/BufferGeometryUtils.js 放到 spike/demo/vendor/ 对应位置');
  }
  if (WITH_LIVE) {
    console.log(`  实时服务（--with-live）：解释器 ${live.py ? live.py.exe : '未检测到'} · lulusim ${LULUSIM_DIR}`);
    for (const { preset, port } of LIVE_PRESETS) {
      const sp = live.spawned.find((s) => s.preset === preset);
      const ex = live.already.find((a) => a.preset === preset);
      const fail = live.failed.find((f) => f.preset === preset);
      console.log(sp ? `    ✔ ${preset} → 已拉起 ws://127.0.0.1:${port}/ws`
        : ex ? `    ✔ ${preset} → 端口 ${port} 已在运行（外部进程，不重复起）`
        : `    ✗ ${preset} → ${fail?.why || '未就绪'}`);
    }
    if (!live.py && live.failed.length) {
      console.log('    ⚠ 未检测到 lulusim：pip install -e 后用 LULUSIM_PYTHON=<解释器> / LULUSIM_DIR=<仓库根> 指定，');
      console.log('      或手动起：python -m lulusim.live --preset so101 --port 8675');
    }
    console.log(`  实时页：http://127.0.0.1:${PORT}/live.html`);
  }
});
