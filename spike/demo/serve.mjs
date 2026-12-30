// ============================================================================
// 演示静态服务（只监听 127.0.0.1，跑在本机给老板/评审看）
//
//   node spike/demo/serve.mjs            # → http://127.0.0.1:8901/
//   PORT=9000 node spike/demo/serve.mjs  # 换端口
//
// 做三件事：
//   1. 正确 MIME（.mjs/.js/.glb/.simrec/.json）——ES module 与 GLB 都不能被当 octet-stream
//   2. **/glb/* 路径映射**：从 spike/asset-convert/out_so101/glb/ 读（GLB 不入库，
//      与 a4 同口径；可用 DEMO_GLB_DIR 指向别的资产输出目录）
//   3. 启动预检 + 清晰报错：vendor（three）缺失时自动从 unpkg 取（sha256 固定校验），
//      离线取不到 / GLB 缺失时**明确告诉你怎么补**，而不是让页面白屏
//
// 为什么不用 file:// 直接开：ES module + fetch 在 file:// 下被浏览器同源策略拦，
// 所以必须走这个本地服务；它没有任何依赖，node 自带 http 即可。
// ============================================================================
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const PORT = Number(process.env.PORT || 8901);
const GLB_DIR = path.resolve(process.env.DEMO_GLB_DIR
  || path.join(REPO, 'spike', 'asset-convert', 'out_so101', 'glb'));
const FIXTURES = path.join(HERE, 'fixtures');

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

http.createServer((req, res) => {
  const urlPath = decodeURIComponent(req.url.split('?')[0]);
  const rel = urlPath.replace(/^\/+/, '');

  if (rel === 'api/preflight') return sendJson(res, 200, preflight);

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
    console.log('      python -m mjcf_convert C:/Users/XUN/WorkBuddy/lulu-wt-ai/assets/vendor/robotstudio_so101 ./out_so101 --asset-id so101');
    console.log('    或设 DEMO_GLB_DIR 指向已有 glb 目录（如 spike/asset-convert/out_so101_g4/glb）');
  }
  if (bad.length) {
    console.log('  ⚠ vendor 缺失：' + bad.map(([k, v]) => `${k}（${v}）`).join('；'));
    console.log('    → 手动补齐：把 three@0.170.0 的 three.module.min.js / examples/jsm/loaders/GLTFLoader.js');
    console.log('      / examples/jsm/utils/BufferGeometryUtils.js 放到 spike/demo/vendor/ 对应位置');
  }
});
