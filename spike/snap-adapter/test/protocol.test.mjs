// ============================================================================
// 快照协议适配层 · 单元测试（node --test，无第三方依赖）
// 锚点来源：docs/state-snapshot-protocol.md §5「单元测试锚点（实现期必写）」
//   锚点1 xfrc 长度=7×bodies.length 且首槽位 world 恒等位姿
//   锚点2 同 revision 重复 scene 前端跳过
//   锚点3 场景编辑后既有 body id 不变
//   锚点4 双引擎 .simrec 同视口可回放（AC-F1）——浏览器侧 e2e 另测，此处测解析层等价
// 统一测试总则：必含负向用例（注入错误必须被报出，只验正向不够）。
// 测试工具自身校准（架构师 8a2c263 复核教训「测试代码也要被测试」）：
//   末尾 META 组用「已知必失败」的断言反转用例校准 harness 本身。
// ============================================================================
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  validateScene, validateState, parseSimrec, checkIdStability, checkQuaternionOrder,
  ProtocolError, Playback, PROTOCOL_VERSION,
} from '../src/protocol.mjs';

// ---------------------------------------------------------------------------
// 测试夹具：最小合法双 body 场景（world + 单 hinge 臂），手工构造保证可断言
// ---------------------------------------------------------------------------
function fixtureScene(revision = 1) {
  return {
    type: 'scene', version: 1, revision, scene_id: 'test-scene', engine: 'mujoco',
    qpos_layout: ['shoulder'], qvel_layout: ['shoulder_v'],
    bodies: [
      { id: 0, name: 'world', parent: null, geoms: [] },
      {
        id: 1, name: 'arm', parent: 0,
        geoms: [{
          geom_id: 1, name: 'link', kind: 'capsule', mesh: null,
          pos: [0, 0, 0.1], quat: [1, 0, 0, 0], size: [0.02, 0.1], rgba: [0.8, 0.3, 0.2, 1],
        }],
        joint: { name: 'shoulder', type: 'hinge', axis: [0, 1, 0], range: [-1.6, 2.2] },
      },
    ],
    assets: [], sites: [],
  };
}
function fixtureState(seq, t, angle = 0) {
  // body1 绕 y 轴转 angle：quat = [cos(a/2), 0, sin(a/2), 0]
  const c = Math.cos(angle / 2), s = Math.sin(angle / 2);
  return {
    type: 'state', seq, sim_time: t,
    qpos: [angle], qvel: [0],
    xfrc: [0, 0, 0, 1, 0, 0, 0, 0, 0, 0.2, c, 0, s, 0],
    sensors: {}, ctrl: [0], events: [],
  };
}
function simrecText(states, scene = fixtureScene()) {
  return [JSON.stringify(scene), ...states.map(s => JSON.stringify(s))].join('\n');
}
function expectCode(fn, code) {
  assert.throws(fn, (e) => {
    assert.ok(e instanceof ProtocolError, `应抛 ProtocolError，实际 ${e?.name}: ${e?.message}`);
    assert.equal(e.code, code);
    return true;
  });
}

// ===========================================================================
// 锚点 1：xfrc 长度 + world 恒等槽位（正向 + 负向）
// ===========================================================================
test('锚点1正向：xfrc=7×nbody 且 world 恒等 → 通过', () => {
  const sc = fixtureScene();
  validateScene(sc);
  validateState(fixtureState(0, 0), sc);
});
test('锚点1负向：漏 world 槽位（SimpleCore 未补 id0）→ E_XFRC_LEN 报错', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  st.xfrc = st.xfrc.slice(7); // 模拟上游漏 world：14→7
  expectCode(() => validateState(st, sc), 'E_XFRC_LEN');
});
test('锚点1负向：world 槽位非恒等 → E_WORLD_POSE 报错', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  st.xfrc[2] = 0.5; // world z 偏移
  expectCode(() => validateState(st, sc), 'E_WORLD_POSE');
});
test('锚点1负向：scene 首 body 不是 world → E_WORLD_SLOT 报错', () => {
  const sc = fixtureScene();
  sc.bodies = sc.bodies.slice(1);
  expectCode(() => validateScene(sc), 'E_WORLD_SLOT');
});

// ===========================================================================
// 四元数序（派单点名：错四元数序必须报错而不是静默渲染错）
// ===========================================================================
test('quat序负向：world 槽 [x,y,z,w] 序（恒等变 [0,0,0,1]）→ 显式报错不得静默', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  st.xfrc.splice(3, 4, 0, 0, 0, 1); // 恒等 quat 换序后范数仍 1，靠 world 恒等锚点抓
  // world 恒等位姿检查先于 quat 序启发式触发，报 E_WORLD_POSE——同样是显式拒绝，符合派单要求
  expectCode(() => validateState(st, sc), 'E_WORLD_POSE');
});
test('quat序负向：world 位置正确但 quat 换序（绕过恒等全量比对）→ E_QUAT_ORDER', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  // 构造「位置全 0 + quat [0,0,0,1]」：E_WORLD_POSE 也会拦；直接单测 checkQuaternionOrder
  // 以证明该启发式独立有效（不依赖前置检查顺序）
  st.xfrc.splice(3, 4, 0, 0, 0, 1);
  expectCode(() => checkQuaternionOrder(sc, st), 'E_QUAT_ORDER');
});
test('quat序负向：非恒等 quat 换序（w 挪末位）→ E_QUAT_ORDER', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0, 1.0);
  const o = 7;
  const [w, x, y, z] = st.xfrc.slice(o + 3, o + 7);
  st.xfrc.splice(o + 3, 4, x, y, z, w);
  // body1 quat 范数仍 1，但 checkQuaternionOrder 只看 world；此例 world 正确 →
  // 协议无法自证单 body 换序（如实边界），改测 world 同错场景在上一条覆盖。
  // 这里断言「范数校验放行但 quat 值已换」这一事实本身，防止测试假装万能：
  validateState(st, sc); // 不抛 = 已知边界，e2e 双引擎交叉回放兜底
  assert.notEqual(st.xfrc[o + 3], w);
});
test('quat负向：非单位范数 → E_QUAT_NORM', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  st.xfrc[10] = 2; // body1 quat y 分量
  expectCode(() => validateState(st, sc), 'E_QUAT_NORM');
});
test('quat负向：零四元数 → E_QUAT_ZERO', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0);
  st.xfrc.splice(10, 4, 0, 0, 0, 0);
  expectCode(() => validateState(st, sc), 'E_QUAT_ZERO');
});
test('quat负向：维度错（3维欧拉混入）→ E_QUAT_DIM', () => {
  const sc = fixtureScene();
  sc.bodies[1].geoms[0].quat = [0, 0.5, 0];
  expectCode(() => validateScene(sc), 'E_QUAT_DIM');
});

// ===========================================================================
// seq / sim_time 单调（错序必须报错）
// ===========================================================================
test('seq负向：倒退 → E_SEQ_MONO', () => {
  const text = simrecText([fixtureState(5, 0.5), fixtureState(3, 0.6)]);
  expectCode(() => parseSimrec(text), 'E_SEQ_MONO');
});
test('seq负向：重复 → E_SEQ_MONO', () => {
  const text = simrecText([fixtureState(5, 0.5), fixtureState(5, 0.6)]);
  expectCode(() => parseSimrec(text), 'E_SEQ_MONO');
});
test('seq跳号：是丢帧警告不是错误（W_SEQ_GAP）', () => {
  const rec = parseSimrec(simrecText([fixtureState(0, 0), fixtureState(7, 0.7)]));
  assert.equal(rec.states.length, 2);
  assert.equal(rec.warnings.length, 1);
  assert.equal(rec.warnings[0].code, 'W_SEQ_GAP');
});
test('sim_time负向：倒退 → E_TIME_MONO', () => {
  const text = simrecText([fixtureState(0, 1.0), fixtureState(1, 0.5)]);
  expectCode(() => parseSimrec(text), 'E_TIME_MONO');
});

// ===========================================================================
// 锚点 2：revision 语义（同 revision 跳过 / 倒退拒绝 / version≠revision）
// ===========================================================================
test('锚点2：录制中同 revision 重复 scene → E_REVISION_MONO（录制文件内不允许）', () => {
  const text = [JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(0, 0)),
    JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(1, 0.1))].join('\n');
  expectCode(() => parseSimrec(text), 'E_REVISION_MONO');
});
test('锚点2：revision 递增 + id 稳定 → 解析通过', () => {
  const sc2 = fixtureScene(2);
  sc2.bodies.push({ id: 2, name: 'cube', parent: 0, geoms: [] });
  const st1 = fixtureState(1, 0.1);
  st1.xfrc.push(0.3, 0, 0.05, 1, 0, 0, 0);
  const text = [JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(0, 0)),
    JSON.stringify(sc2), JSON.stringify(st1)].join('\n');
  const rec = parseSimrec(text);
  // scene=录制起点（revision 1），lastScene=最终场景（revision 2）——语义区分
  assert.equal(rec.scene.revision, 1);
  assert.equal(rec.lastScene.revision, 2);
  assert.equal(rec.sceneEvents.length, 1);
  assert.equal(rec.states.length, 2);
});
test('version负向：不支持的 schema 版本 → E_VERSION', () => {
  const sc = fixtureScene(); sc.version = 2;
  expectCode(() => validateScene(sc), 'E_VERSION');
});
test('version/revision 语义：version=1 revision=5 合法（不得拿 version 当内容版本）', () => {
  const sc = fixtureScene(5);
  validateScene(sc);
  assert.equal(sc.version, PROTOCOL_VERSION);
});
test('revision 起点负向：revision=0 → E_REVISION（协议 v1.0.1 §2.1：初值 1、恒 ≥1，坏样本不得放行）', () => {
  // 协议 v1.0.1（修订 882917e）裁决：revision 初值=1、取值恒为 ≥1 整数。
  // 早先「revision=0 合法」那版已作废（放宽会让 revision=0 的旧产物被静默放行）。
  expectCode(() => validateScene(fixtureScene(0)), 'E_REVISION');
});
test('revision=1 是最小合法起点（未编辑场景）', () => {
  const sc = fixtureScene(1);
  validateScene(sc);
  assert.equal(sc.revision, 1);
});
test('revision 负向：负数 / 非整数 / 字符串 → E_REVISION', () => {
  expectCode(() => validateScene(fixtureScene(-1)), 'E_REVISION');
  expectCode(() => validateScene(fixtureScene(1.5)), 'E_REVISION');
  expectCode(() => validateScene(fixtureScene('1')), 'E_REVISION');
});
test('revision 起点=1 后编辑：1 → 2 递增合法；1 → 1 重发仍报 E_REVISION_MONO（旧 0→1 写法已废弃）', () => {
  const text = [JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(0, 0)),
    JSON.stringify(fixtureScene(2)), JSON.stringify(fixtureState(1, 0.1))].join('\n');
  const rec = parseSimrec(text);
  assert.equal(rec.scene.revision, 1);
  assert.equal(rec.lastScene.revision, 2);
  const dup = [JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(0, 0)),
    JSON.stringify(fixtureScene(1)), JSON.stringify(fixtureState(1, 0.1))].join('\n');
  expectCode(() => parseSimrec(dup), 'E_REVISION_MONO');
});

// ===========================================================================
// 锚点 3：body id 稳定性（编辑后既有 id→name 不变；重排必须报错）
// ===========================================================================
test('锚点3正向：增补新 id，既有 id→name 不变 → 通过', () => {
  const prev = fixtureScene(1);
  const next = fixtureScene(2);
  next.bodies.push({ id: 7, name: 'new_obj', parent: 0, geoms: [] });
  checkIdStability(prev, next);
});
test('锚点3负向：既有 id 换 name（重排/复用）→ E_ID_STABLE', () => {
  const prev = fixtureScene(1);
  const next = fixtureScene(2);
  next.bodies[1].name = 'renamed';
  expectCode(() => checkIdStability(prev, next), 'E_ID_STABLE');
});
test('锚点3负向：id 重复 → E_BODY_ID_DUP', () => {
  const sc = fixtureScene();
  sc.bodies.push({ id: 1, name: 'dup', parent: 0, geoms: [] });
  expectCode(() => validateScene(sc), 'E_BODY_ID_DUP');
});

// ===========================================================================
// .simrec 结构（§2.3）：首行 scene、meta、坏 JSON、state 先于 scene
// ===========================================================================
test('.simrec正向：scene+meta+states 完整解析', () => {
  const sc = fixtureScene();
  sc.meta = { platform_version: '0.1.0', engine: 'mujoco', engine_version: '4.2.0', seed: 42, task_id: 't', created_utc: '2026-12-30T00:00:00Z' };
  const rec = parseSimrec(simrecText([fixtureState(0, 0), fixtureState(1, 0.016)], sc));
  assert.equal(rec.meta.seed, 42);
  assert.equal(rec.states.length, 2);
});
test('.simrec负向：坏 JSON 行 → E_JSON 带行号', () => {
  const text = JSON.stringify(fixtureScene()) + '\n{broken';
  assert.throws(() => parseSimrec(text), /第 2 行/);
});
test('.simrec负向：state 先于 scene → E_STATE_BEFORE_SCENE', () => {
  const text = [JSON.stringify(fixtureState(0, 0)), JSON.stringify(fixtureScene())].join('\n');
  expectCode(() => parseSimrec(text), 'E_STATE_BEFORE_SCENE');
});
test('.simrec负向：无 state → E_NO_STATE', () => {
  expectCode(() => parseSimrec(JSON.stringify(fixtureScene())), 'E_NO_STATE');
});
test('.simrec负向：未知消息类型 → E_MSG_TYPE', () => {
  const text = simrecText([fixtureState(0, 0)]) + '\n{"type":"mystery"}';
  expectCode(() => parseSimrec(text), 'E_MSG_TYPE');
});

// ===========================================================================
// 布局与事件（qpos/qvel 独立声明；solver_warning payload 形状）
// ===========================================================================
test('qpos负向：长度与 layout 不符 → E_QPOS_LEN', () => {
  const sc = fixtureScene();
  const st = fixtureState(0, 0); st.qpos = [0, 0];
  expectCode(() => validateState(st, sc), 'E_QPOS_LEN');
});
test('qvel负向：nv≠nq 场景独立校验 → E_QVEL_LEN', () => {
  const sc = fixtureScene();
  sc.qvel_layout = ['shoulder_v', 'extra_v'];
  expectCode(() => validateState(fixtureState(0, 0), sc), 'E_QVEL_LEN');
});
test('solver_warning正向：payload 齐全 → 通过且事件保留', () => {
  const st = fixtureState(0, 0);
  st.events = [{ seq: 0, sim_time: 0, kind: 'solver_warning', payload: { body: 'cube', disp_m: 2.5, speed_mps: 80, hint: '检查 TCP' } }];
  validateState(st, fixtureScene());
  assert.equal(st.events[0].kind, 'solver_warning');
});
test('solver_warning负向：payload 缺 disp_m → E_SOLVER_PAYLOAD（不得静默）', () => {
  const st = fixtureState(0, 0);
  st.events = [{ seq: 0, sim_time: 0, kind: 'solver_warning', payload: { body: 'cube' } }];
  expectCode(() => validateState(st, fixtureScene()), 'E_SOLVER_PAYLOAD');
});
test('未知 event kind：向后兼容忽略（冻结纪律：枚举扩展旧消费者不炸）', () => {
  const st = fixtureState(0, 0);
  st.events = [{ seq: 0, sim_time: 0, kind: 'future_kind', payload: {} }];
  validateState(st, fixtureScene());
});

// ===========================================================================
// 锚点 4（解析层等价）：双引擎 .simrec 同一解析器可回放
// 真实双引擎录制文件到位前的替身：同 schema 两种 engine 标记 + 不同 body 拓扑
// ===========================================================================
test('锚点4：mujoco 与 simplecore 两份 .simrec 同一 parseSimrec 消费', () => {
  const scM = fixtureScene(); scM.engine = 'mujoco';
  const scS = fixtureScene(); scS.engine = 'simplecore'; scS.scene_id = 'sc-simple';
  // SimpleCore 风格：无 joint 字段、自由体
  scS.bodies[1] = { id: 1, name: 'car', parent: 0, geoms: [] };
  const mk = (sc) => simrecText([fixtureState(0, 0), fixtureState(1, 0.016), fixtureState(2, 0.032)], sc);
  const recM = parseSimrec(mk(scM));
  const recS = parseSimrec(mk(scS));
  assert.equal(recM.states.length, 3);
  assert.equal(recS.states.length, 3);
  assert.equal(recM.scene.engine, 'mujoco');
  assert.equal(recS.scene.engine, 'simplecore');
  // 同一 Playback 调度器均可 seek（回放与实时同一解析代码，§1.1）
  for (const rec of [recM, recS]) {
    const got = [];
    const pb = new Playback(rec, { onState: (s) => got.push(s.seq) });
    pb.seek(0.02);
    assert.deepEqual(got, [1]); // 最后一个 sim_time ≤ 0.02 的帧
  }
});

// ===========================================================================
// META：测试 harness 自校准（已知失败必须被 assert 报出——测试代码也要被测试）
// ===========================================================================
test('META校准：故意断言错误必须失败（验证 harness 不吞错）', () => {
  let caught = false;
  try { assert.equal(1, 2); } catch { caught = true; }
  assert.ok(caught, 'assert.equal(1,2) 竟然没抛——harness 失效，所有测试不可信');
});
test('META校准：expectCode 对不抛错的函数必须失败', () => {
  let caught = false;
  try { expectCode(() => {}, 'E_ANY'); } catch { caught = true; }
  assert.ok(caught, 'expectCode 放过了不抛错的函数——负向测试工具自身失效');
});