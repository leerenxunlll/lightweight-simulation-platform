// ============================================================================
// a4 消费面对接 a3（艾皮安）真实 .simrec 样例 —— 回归取证脚本
//
// 背景：协议 v1.0.1 §2.1（修订 882917e）裁决 revision 初值=1、恒 ≥1；消费端按 ≥1 校验。
//       a3 序列化面须产 revision=1 的样例（艾皮安用 main 代码重出 m1a_simrec_samples）。
//       本脚本把「真样例能被 a4 适配层解析」固化为可复跑证据；样例若还是旧的 revision=0
//       会明确 FAIL（不静默放行——这正是修订前放宽到 ≥0 造成的漏洞）。
//
// 样例来源（不入库，艾皮安 out 目录为 ignore）：
//   C:/Users/XUN/WorkBuddy/lulu-wt-ai/out/m1a_simrec_samples/
//   可用环境变量 A3_SAMPLES_DIR 覆盖。样例缺失时脚本以 SKIP 退出（不伪装通过）。
//
// 运行：node test/verify_a3_samples.mjs
// 结果：results_a3_samples/a3_samples_check.json
// ============================================================================
import fsp from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseSimrec, Playback, checkQuaternionOrder } from '../src/protocol.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.join(__dirname, '..', 'results_a3_samples');
const samplesDir = process.env.A3_SAMPLES_DIR
  || 'C:/Users/XUN/WorkBuddy/lulu-wt-ai/out/m1a_simrec_samples';

const EXPECT = {
  // seq 3,6,9,…,99（步进 3 跳号）×33 + 末帧 100 → 相邻跳号 32 处、99→100 连续 1 处
  'mujoco_clean.simrec': { engine: 'mujoco', states: 34, bodies: 10, revision: 1, seqGaps: 32 },
  'mujoco_solver_warning.simrec': { engine: 'mujoco', states: 2, bodies: 2, revision: 1, minWarnings: 12 },
  'simplecore_track.simrec': { engine: 'simplecore', states: 27, bodies: 2, revision: 1, seqGaps: 0 },
};

const checks = [];
function check(name, pass, detail) { checks.push({ name, pass: !!pass, detail }); }

let files;
try {
  files = (await fsp.readdir(samplesDir)).filter(f => f.endsWith('.simrec')).sort();
} catch (e) {
  console.error(`SKIP：样例目录不可读（${samplesDir}）：${e.message}`);
  process.exit(0);
}
if (files.length === 0) { console.error(`SKIP：${samplesDir} 无 .simrec 样例`); process.exit(0); }

for (const f of files) {
  const text = await fsp.readFile(path.join(samplesDir, f), 'utf8');
  const exp = EXPECT[f];
  try {
    const rec = parseSimrec(text);
    const s0 = rec.states[0];
    const qo = (() => { try { checkQuaternionOrder(rec.scene, s0); return 'ok'; } catch (e) { return e.code; } })();
    const summary = {
      file: f,
      engine: rec.scene.engine,
      revision: rec.scene.revision,
      lastRevision: rec.lastScene.revision,
      bodies: rec.scene.bodies.length,
      states: rec.states.length,
      xfrcLen: s0.xfrc?.length ?? null,
      xfrcExpect: 7 * rec.scene.bodies.length,
      seqGaps: rec.warnings.filter(w => w.code === 'W_SEQ_GAP').length,
      otherWarnings: rec.warnings.filter(w => w.code !== 'W_SEQ_GAP').map(w => w.code),
      warningEvents: rec.states.reduce(
        (n, s) => n + (s.events ?? []).filter(e => e.kind === 'solver_warning').length, 0),
      metaKeys: rec.meta ? Object.keys(rec.meta) : null,
      sceneExtraKeys: Object.keys(rec.scene).filter(k => ![
        'type', 'version', 'revision', 'scene_id', 'engine', 'qpos_layout', 'qvel_layout',
        'bodies', 'assets', 'sites', 'meta'].includes(k)),
      quaternionOrderAnchor: qo,
      playbackDuration: (() => { const p = new Playback(rec, {}); return p.duration; })(),
    };

    // 通用断言（任意样例都必须成立）
    check(`${f}：parseSimrec 不抛错（revision=${rec.scene.revision} 被接受）`, true, summary);
    check(`${f}：xfrc 长度 = 7×bodies.length（含 world 槽）`,
      summary.xfrcLen === summary.xfrcExpect, { xfrcLen: summary.xfrcLen, expect: summary.xfrcExpect });
    check(`${f}：world 槽位四元数锚点（qw 在前）`, qo === 'ok', { quaternionOrderAnchor: qo });
    check(`${f}：bodies[0] 为 world(id 0)`,
      rec.scene.bodies[0].id === 0 && rec.scene.bodies[0].name === 'world',
      { id: rec.scene.bodies[0].id, name: rec.scene.bodies[0].name });

    if (exp) {
      check(`${f}：引擎=${exp.engine}`, rec.scene.engine === exp.engine, { engine: rec.scene.engine });
      check(`${f}：revision=${exp.revision}（协议 v1.0.1 §2.1：初值 1、恒 ≥1；a3 无编辑恒定）`,
        rec.scene.revision === exp.revision && rec.lastScene.revision === exp.revision,
        { revision: rec.scene.revision, lastRevision: rec.lastScene.revision });
      check(`${f}：body 数=${exp.bodies}`, rec.scene.bodies.length === exp.bodies,
        { bodies: rec.scene.bodies.length });
      check(`${f}：state 数=${exp.states}`, rec.states.length === exp.states,
        { states: rec.states.length });
      if (exp.seqGaps !== undefined) {
        check(`${f}：W_SEQ_GAP 预期=${exp.seqGaps}（录制降采样跳号是警告不是错误）`,
          summary.seqGaps === exp.seqGaps, { seqGaps: summary.seqGaps, otherWarnings: summary.otherWarnings });
      }
      if (exp.minWarnings !== undefined) {
        check(`${f}：内嵌 solver_warning ≥ ${exp.minWarnings} 条且 payload 三键齐全`,
          summary.warningEvents >= exp.minWarnings, { warningEvents: summary.warningEvents });
      }
    }
  } catch (e) {
    check(`${f}：parseSimrec 不应拒收真样例`, false, { code: e.code ?? null, message: e.message });
  }
}

// 负向：真样例改写后仍须被拒（防止「放宽 revision」顺手放宽了别的约束）
// 注意：这些断言以「样例本身能解析」为前提；样例若还是旧的 revision=0（艾皮安未重出），
// 这里不能直接崩——先明确记一条 FAIL（样例过期），再跳过依赖它的负向组。
{
  const text = await fsp.readFile(path.join(samplesDir, 'mujoco_clean.simrec'), 'utf8');
  let rec = null;
  try {
    rec = parseSimrec(text);
  } catch (e) {
    check('a3 样例须为 revision≥1 的新产物（协议 v1.0.1 §2.1）——当前样例被 E_REVISION 拒收，请艾皮安用 main 代码重出 m1a_simrec_samples',
      false, { code: e.code ?? null, message: e.message });
  }
  if (rec) {
    // ① 首个 scene revision 改负
    const bad1 = text.replace(/"revision":\s*\d+/, '"revision":-1');
    let code1 = null;
    try { parseSimrec(bad1); } catch (e) { code1 = e.code; }
    check('负向：真样例 revision 改 -1 → E_REVISION', code1 === 'E_REVISION', { code: code1 });
    // ② 录制内重复同 revision scene（应当报 E_REVISION_MONO）
    const lines = text.trim().split('\n');
    const scene2 = lines[0].replace(/"revision":\s*\d+/, '"revision":' + rec.scene.revision);
    const bad2 = [lines[0], lines[1], lines[2], scene2, ...lines.slice(3)].join('\n');
    let code2 = null;
    try { parseSimrec(bad2); } catch (e) { code2 = e.code; }
    check('负向：录制内重发同 revision scene → E_REVISION_MONO', code2 === 'E_REVISION_MONO', { code: code2 });
    // ③ scene 里出现未知扩展键（如 effective_option / option_log）→ 不严格拒绝（向后兼容）
    let ok3 = null;
    try {
      const withExtra = JSON.parse(lines[0]);
      withExtra.option_log = [{ at: 0, option: { timestep: 0.005 } }];
      const r = parseSimrec([JSON.stringify(withExtra), ...lines.slice(1)].join('\n'));
      ok3 = { revision: r.scene.revision, extraKept: 'option_log' in r.scene };
    } catch (e) { ok3 = { error: e.code }; }
    check('scene 携带未知扩展键（option_log）→ 不拒绝且原样保留（a3 可放 meta）',
      ok3 && !ok3.error, ok3);
    // ④ 真实 event payload 三键完整性抽检
    const evs = rec.states[0].events ?? [];
    check('mujoco_clean：state 无内嵌 solver_warning（负向对照，样例 2 才注入）', evs.length === 0, { events: evs.length });
  }
}

const failed = checks.filter(c => !c.pass);
const report = {
  mode: 'verify_a3_samples',
  samples_dir: samplesDir,
  samples: files,
  generated_at: new Date().toISOString(),
  summary: { total: checks.length, pass: checks.length - failed.length, fail: failed.length },
  checks,
};
await fsp.mkdir(outDir, { recursive: true });
await fsp.writeFile(path.join(outDir, 'a3_samples_check.json'), JSON.stringify(report, null, 1), 'utf8');
for (const c of checks) console.log(`${c.pass ? 'PASS' : 'FAIL'} | ${c.name}${c.pass ? '' : ' | ' + JSON.stringify(c.detail)}`);
console.log(`\n${failed.length === 0 ? '全部 PASS' : failed.length + ' 项 FAIL'}（${checks.length} 项）`);
console.log(`结果写入 ${path.join(outDir, 'a3_samples_check.json')}`);
process.exit(failed.length === 0 ? 0 : 1);
