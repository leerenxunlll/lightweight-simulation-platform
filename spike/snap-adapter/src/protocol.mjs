// ============================================================================
// 快照协议适配层 · 协议解析与校验（ARCH-SNAP-001 v1.0-frozen）
// 引擎无关纯逻辑模块：不 import three / 不 import 任何引擎（L2 契约纪律）。
// 消费面：.simrec JSONL（录制/回放）与实时消息流共用同一解析代码（协议 §1.1）。
//
// 错误策略（M1 派单：错序/错四元数序必须报错而不是静默渲染错）：
//   凡「能确定性判错」的输入 → 抛 ProtocolError，消费方必须处理，不得吞掉后继续渲染；
//   凡「协议无法自证」的输入（如四元数序整体交换后仍是单位范数）→ 提供启发式检查
//   checkQuaternionOrder()，以「首槽 world 恒等位姿」为锚点（协议 §2.2 硬约束）。
// ============================================================================

export const PROTOCOL_VERSION = 1;

/** 协议违规错误。code 供测试断言与 UI 分类，message 面向开发者。 */
export class ProtocolError extends Error {
  constructor(code, message) {
    super(`[${code}] ${message}`);
    this.name = 'ProtocolError';
    this.code = code;
  }
}

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const isNumArray = (a) => Array.isArray(a) && a.every(isNum);
const isStrArray = (a) => Array.isArray(a) && a.every(x => typeof x === 'string');

function require_(cond, code, msg) {
  if (!cond) throw new ProtocolError(code, msg);
}

// ---------------------------------------------------------------------------
// scene 消息校验（§2.1 + §0）
// ---------------------------------------------------------------------------
export function validateScene(scene) {
  require_(scene && typeof scene === 'object', 'E_SCENE_TYPE', 'scene 必须是对象');
  require_(scene.type === 'scene', 'E_SCENE_TYPE', `type 应为 "scene"，实际 "${scene.type}"`);
  require_(scene.version === PROTOCOL_VERSION, 'E_VERSION',
    `schema version=${scene.version} 不受支持（本适配层实现 v${PROTOCOL_VERSION}；协议冻结纪律：版本升级须前端消费面复核）`);
  // revision = 场景内容版本（每次编辑 +1）。协议 v1.0.1（docs/state-snapshot-protocol.md §2.1，
  // 修订记录 882917e）已裁决：**初值 = 1、取值恒 ≥1 整数**，故消费端校验 revision ≥ 1。
  // （早先按「协议未规定初值」放宽到 ≥0 的那版已作废：会让 revision=0 的坏样本被静默放行。）
  require_(Number.isInteger(scene.revision) && scene.revision >= 1, 'E_REVISION',
    `revision 必须为 ≥1 的整数（场景内容版本，初值 1），实际 ${scene.revision}`);
  require_(typeof scene.scene_id === 'string' && scene.scene_id.length > 0, 'E_SCENE_ID', 'scene_id 缺失');
  require_(scene.engine === 'simplecore' || scene.engine === 'mujoco', 'E_ENGINE',
    `engine 应为 simplecore|mujoco，实际 "${scene.engine}"`);
  require_(isStrArray(scene.qpos_layout ?? []),
    'E_LAYOUT', 'qpos_layout 必须是字符串数组（逐元素命名，禁止猜顺序）');
  require_(isStrArray(scene.qvel_layout ?? []),
    'E_LAYOUT', 'qvel_layout 必须是字符串数组');

  const bodies = scene.bodies;
  require_(Array.isArray(bodies) && bodies.length > 0, 'E_BODIES', 'bodies 必须为非空数组');
  // §2.2 硬约束：首槽位必须是 world body id 0（xfrc 数组序 = bodies 声明序含 world）
  require_(bodies[0].id === 0 && bodies[0].name === 'world', 'E_WORLD_SLOT',
    `bodies[0] 必须是 world（id 0），实际 id=${bodies[0].id} name="${bodies[0].name}"。` +
    'SimpleCore 若原生不含 world 必须在适配层补齐（协议 §3），否则 xfrc 整体错位 7 个 float');
  const ids = new Set();
  const names = new Set();
  for (const b of bodies) {
    require_(Number.isInteger(b.id) && b.id >= 0, 'E_BODY_ID', `body id 必须为非负整数，实际 ${b.id}`);
    require_(!ids.has(b.id), 'E_BODY_ID_DUP', `body id ${b.id} 重复（id 稳定性硬约束 §0.5）`);
    require_(typeof b.name === 'string' && b.name.length > 0, 'E_BODY_NAME', `body ${b.id} 缺 name`);
    require_(!names.has(b.name), 'E_BODY_NAME_DUP', `body name "${b.name}" 重复（选中态/曲线绑定以 name 为键）`);
    ids.add(b.id); names.add(b.name);
    for (const g of b.geoms ?? []) validateGeom(g, b.id);
    if (g_quatOf(b)) validateQuat(g_quatOf(b), `body ${b.name}.quat`);
  }
  // parent 引用必须存在（world 的 parent 为 null）
  require_(bodies[0].parent === null || bodies[0].parent === undefined, 'E_WORLD_PARENT', 'world.parent 必须为 null');
  for (const b of bodies.slice(1)) {
    require_(ids.has(b.parent), 'E_PARENT', `body ${b.id}(${b.name}) 的 parent=${b.parent} 不存在`);
  }
  for (const a of scene.assets ?? []) {
    require_(typeof a.asset_id === 'string', 'E_ASSET', 'assets[].asset_id 缺失');
    for (const m of a.meshes ?? []) {
      require_(typeof m.name === 'string' && typeof m.url === 'string', 'E_ASSET_MESH',
        `asset ${a.asset_id} 的 mesh 条目缺 name/url`);
    }
  }
  return scene;
}

const g_quatOf = (b) => (Array.isArray(b.quat) ? b.quat : null);

const GEOM_KINDS = new Set(['box', 'sphere', 'cylinder', 'capsule', 'mesh', 'plane']);
function validateGeom(g, bodyId) {
  require_(GEOM_KINDS.has(g.kind), 'E_GEOM_KIND',
    `body ${bodyId} geom "${g.name}" kind="${g.kind}" 不在协议枚举 box/sphere/cylinder/capsule/mesh/plane`);
  require_(isNumArray(g.pos) && g.pos.length === 3, 'E_GEOM_POS', `geom "${g.name}".pos 必须为 3 维数值数组`);
  validateQuat(g.quat, `geom "${g.name}".quat`);
  require_(isNumArray(g.rgba) && g.rgba.length === 4, 'E_GEOM_RGBA', `geom "${g.name}".rgba 必须为 4 维`);
  if (g.kind === 'mesh') {
    require_(typeof g.mesh === 'string' && g.mesh.length > 0, 'E_GEOM_MESH',
      `mesh geom "${g.name}" 必须引用 assets 中的 mesh name`);
  }
}

/** 四元数校验：4 维、有限、非零、归一化容差内（协议 §0.3 [qw,qx,qy,qz]）。 */
export function validateQuat(q, label) {
  require_(isNumArray(q) && q.length === 4, 'E_QUAT_DIM',
    `${label} 必须为 4 维数值数组 [qw,qx,qy,qz]，实际 ${JSON.stringify(q)}`);
  const n = Math.hypot(q[0], q[1], q[2], q[3]);
  require_(n > 1e-8, 'E_QUAT_ZERO', `${label} 为零四元数`);
  require_(Math.abs(n - 1) <= 1e-3, 'E_QUAT_NORM',
    `${label} 范数 ${n.toFixed(6)} 偏离 1 超过 1e-3（协议要求单位四元数）`);
  return q;
}

/**
 * 四元数序启发式检查（负向防线，非充分判据——如实声明边界）：
 * 协议锚点 = world 槽位（bodies[0]）位姿恒 [0,0,0,1,0,0,0]。
 * 若首槽 quat 为 [x,y,z,w] 序（w 在末位），非恒等旋转时 q[0]≠1 而 q[3]=±1 可被抓出；
 * 恒等旋转 [1,0,0,0] 交换序后变 [0,0,0,1]（范数仍 1）——同样被 world 锚点抓出。
 * 局限：若上游把全部 quat 一致地换序且 world 槽也伪造，协议无法自证，须靠双引擎
 * 交叉回放测试（test_anchor4）兜底。此边界写入交付说明，不假装万能。
 */
export function checkQuaternionOrder(scene, state) {
  const q0 = state.xfrc.slice(3, 7);
  const ok = Math.abs(q0[0] - 1) < 1e-6 && Math.abs(q0[1]) < 1e-6 &&
             Math.abs(q0[2]) < 1e-6 && Math.abs(q0[3]) < 1e-6;
  require_(ok, 'E_QUAT_ORDER',
    `world 槽位四元数 ${JSON.stringify(q0)} ≠ [1,0,0,0]（qw 在前）。` +
    '疑似四元数序错误（[x,y,z,w]？）或 world 槽位错位——拒绝渲染，请核对上游 quat 序（协议 §0.3）');
}

// ---------------------------------------------------------------------------
// state 消息校验（§2.2）
// ---------------------------------------------------------------------------
export function validateState(state, scene) {
  require_(state && state.type === 'state', 'E_STATE_TYPE', `type 应为 "state"，实际 "${state?.type}"`);
  require_(Number.isInteger(state.seq) && state.seq >= 0, 'E_SEQ', `seq 必须为非负整数，实际 ${state.seq}`);
  require_(isNum(state.sim_time) && state.sim_time >= 0, 'E_SIM_TIME', `sim_time 非法：${state.sim_time}`);

  const n = scene.bodies.length;
  require_(isNumArray(state.xfrc), 'E_XFRC_TYPE', 'xfrc 必须为数值扁平数组');
  // 锚点 1（协议 §2.2 原文）：xfrc 长度 = 7 × bodies.length（含 world 槽位）
  require_(state.xfrc.length === 7 * n, 'E_XFRC_LEN',
    `xfrc 长度 ${state.xfrc.length} ≠ 7×bodies.length=${7 * n}。` +
    '常见根因：上游漏 world 槽位（SimpleCore 适配层未补 id 0）或 body 数与 scene 不同步');
  // world 槽位恒等位姿（锚点 1 后半）
  const w = state.xfrc.slice(0, 7);
  const expect = [0, 0, 0, 1, 0, 0, 0];
  require_(w.every((v, i) => Math.abs(v - expect[i]) < 1e-6), 'E_WORLD_POSE',
    `world 槽位位姿 ${JSON.stringify(w)} ≠ 恒等 [0,0,0,1,0,0,0]（协议 §2.2）`);
  // 每槽 quat 单位范数（错序常伴范数异常，能抓则抓）
  for (let i = 0; i < n; i++) {
    validateQuat(state.xfrc.slice(i * 7 + 3, i * 7 + 7), `xfrc[${i}](${scene.bodies[i].name}).quat`);
  }
  checkQuaternionOrder(scene, state);

  require_(isNumArray(state.qpos) && state.qpos.length === scene.qpos_layout.length, 'E_QPOS_LEN',
    `qpos 长度 ${state.qpos?.length} ≠ qpos_layout 长度 ${scene.qpos_layout.length}`);
  require_(isNumArray(state.qvel) && state.qvel.length === scene.qvel_layout.length, 'E_QVEL_LEN',
    `qvel 长度 ${state.qvel?.length} ≠ qvel_layout 长度 ${scene.qvel_layout.length}（nv≠nq，各自独立声明）`);
  if (state.ctrl !== undefined) require_(isNumArray(state.ctrl), 'E_CTRL', 'ctrl 必须为数值数组');
  if (state.engine_tick_ms !== undefined) {
    require_(isNum(state.engine_tick_ms) && state.engine_tick_ms >= 0, 'E_TICK', 'engine_tick_ms 非法');
  }
  for (const e of state.events ?? []) validateEvent(e);
  return state;
}

const EVENT_KINDS = new Set(['lap', 'grasp', 'collision', 'task_done', 'solver_warning', 'custom']);
function validateEvent(e) {
  require_(e && typeof e === 'object', 'E_EVENT', 'event 必须是对象');
  // 冻结纪律：旧消费者忽略未知 kind（向后兼容），但已知 kind 形状必须合法
  if (!EVENT_KINDS.has(e.kind)) return;
  require_(isNum(e.sim_time), 'E_EVENT_TIME', `event ${e.kind} 缺 sim_time`);
  if (e.kind === 'solver_warning') {
    const p = e.payload ?? {};
    require_(p.body !== undefined && isNum(p.disp_m) && isNum(p.speed_mps), 'E_SOLVER_PAYLOAD',
      'solver_warning payload 必须含 {body, disp_m, speed_mps}（B11：GUI 须显著提示，不得静默）');
  }
}

// ---------------------------------------------------------------------------
// .simrec JSONL 解析（§2.3）：首行 scene + meta，后续每行 state
// ---------------------------------------------------------------------------
export function parseSimrec(text) {
  const lines = text.split(/\r?\n/);
  let scene = null, meta = null;
  const states = [];
  const errors = [];
  const sceneEvents = []; // 中途 scene：{afterStateIndex, scene}，seek 跨越时按序补发
  let firstScene = null;
  let lastSeq = -1, lastTime = -1;
  let lineNo = 0;
  for (const raw of lines) {
    lineNo++;
    const line = raw.trim();
    if (!line) continue;
    let msg;
    try { msg = JSON.parse(line); }
    catch (e) { throw new ProtocolError('E_JSON', `.simrec 第 ${lineNo} 行不是合法 JSON：${e.message}`); }
    if (msg.type === 'scene') {
      validateScene(msg);
      if (!scene) {
        require_(states.length === 0, 'E_SCENE_ORDER',
          `.simrec 第 ${lineNo} 行：首个 scene 必须出现在任何 state 之前（录制文件首行 scene，§2.3）`);
        firstScene = msg;
      } else {
        // 录制中途场景变更（B14 运行时编辑 → revision+1 全量重发，协议 §2.1）：
        // revision 严格递增 + body id 稳定性；后续 state 按新 scene 校验（body 数可增）
        require_(msg.revision > scene.revision, 'E_REVISION_MONO',
          `第 ${lineNo} 行 scene revision=${msg.revision} 未大于前值 ${scene.revision}（同 revision 重发只允许在实时流跳过，录制文件内必须递增）`);
        checkIdStability(scene, msg, lineNo);
        sceneEvents.push({ afterStateIndex: states.length - 1, scene: msg });
      }
      scene = msg;
      if (msg.meta) meta = msg.meta;
    } else if (msg.type === 'state') {
      require_(scene, 'E_STATE_BEFORE_SCENE', `.simrec 第 ${lineNo} 行：state 出现在 scene 之前`);
      validateState(msg, scene);
      // seq 严格单调（丢帧检测：允许跳号=gap，不允许倒退/重复）
      require_(msg.seq > lastSeq, 'E_SEQ_MONO',
        `第 ${lineNo} 行 seq=${msg.seq} ≤ 前值 ${lastSeq}（seq 必须严格单调递增；回放定位依赖它）`);
      require_(msg.sim_time >= lastTime, 'E_TIME_MONO',
        `第 ${lineNo} 行 sim_time=${msg.sim_time} < 前值 ${lastTime}（物理时钟不得倒退）`);
      if (lastSeq >= 0 && msg.seq > lastSeq + 1) {
        errors.push({ line: lineNo, code: 'W_SEQ_GAP', from: lastSeq, to: msg.seq }); // 丢帧是警告不是错误
      }
      lastSeq = msg.seq; lastTime = msg.sim_time;
      states.push(msg);
    } else {
      throw new ProtocolError('E_MSG_TYPE', `.simrec 第 ${lineNo} 行：未知消息 type="${msg.type}"`);
    }
  }
  require_(scene, 'E_NO_SCENE', '.simrec 缺少 scene 首行');
  require_(states.length > 0, 'E_NO_STATE', '.simrec 没有任何 state 行');
  // 注：scene 字段返回首个 scene（录制起点）；最终 scene 见 sceneEvents 末项或 lastScene
  return { scene: firstScene, lastScene: scene, meta, states, warnings: errors, sceneEvents };
}

/** §0.5 body id 稳定性：新 scene 不得重排/复用/删除既有 id 的语义（删除后 id 退役）。 */
export function checkIdStability(prev, next, lineNo = 0) {
  const prevById = new Map(prev.bodies.map(b => [b.id, b]));
  for (const b of next.bodies) {
    const old = prevById.get(b.id);
    if (old) {
      require_(old.name === b.name, 'E_ID_STABLE',
        `第 ${lineNo} 行：body id ${b.id} 的 name 由 "${old.name}" 变为 "${b.name}"——id 一经声明终身稳定（§0.5），重排即前端选中态/曲线绑定错位`);
    }
  }
  // 退役 id 不得复用为不同 name（上面已覆盖）；此处不再额外限制删除
}

// ---------------------------------------------------------------------------
// 回放调度器：按 sim_time 重播（§2.3），支持变速/seek/暂停；与实时共用消费回调
// ---------------------------------------------------------------------------
export class Playback {
  /**
   * @param {{scene:object, meta:object|null, states:object[]}} rec parseSimrec 产物
   * @param {{onScene?:Function, onState?:Function, onEnd?:Function}} sinks
   */
  constructor(rec, sinks = {}) {
    this.rec = rec;
    this.sinks = sinks;
    this.rate = 1;
    this.cursor = 0;          // 下一条待播 state 的下标
    this.simClock = rec.states[0].sim_time;
    this.playing = false;
    this._raf = null;
    this._lastWall = 0;
    this.sceneEmitted = false;
  }
  get duration() { return this.rec.states[this.rec.states.length - 1].sim_time; }
  get done() { return this.cursor >= this.rec.states.length; }
  _emitScene() {
    if (!this.sceneEmitted) { this.sinks.onScene?.(this.rec.scene, this.rec.meta); this.sceneEmitted = true; }
  }
  play() {
    if (this.playing || this.done) return;
    this._emitScene();
    this.playing = true;
    this._lastWall = performance.now();
    const tick = (now) => {
      if (!this.playing) return;
      this.simClock += ((now - this._lastWall) / 1000) * this.rate;
      this._lastWall = now;
      this._drain();
      if (this.done) { this.playing = false; this.sinks.onEnd?.(); return; }
      this._raf = requestAnimationFrame(tick);
    };
    this._raf = requestAnimationFrame(tick);
  }
  pause() { this.playing = false; if (this._raf) cancelAnimationFrame(this._raf); }
  setRate(r) { require_(isNum(r) && r > 0 && r <= 16, 'E_RATE', `回放倍率非法：${r}`); this.rate = r; }
  /** seek 到指定仿真时间：定位到最后一个 sim_time ≤ t 的帧并立即呈现。
   *  途中跨过的 scene 消息按序全部发出（revision 单调语义不可跳——
   *  直接跳到目标帧会让视口拿旧 scene 校验新 body 数的 xfrc，e2e 实测抓出）。 */
  seek(t) {
    this._emitScene();
    const st = this.rec.states;
    let lo = 0, hi = st.length - 1, idx = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (st[mid].sim_time <= t) { idx = mid; lo = mid + 1; } else hi = mid - 1;
    }
    // 补发 (上次播放位置, 目标] 区间内的 scene 消息
    for (const ev of this.rec.sceneEvents ?? []) {
      if (ev.afterStateIndex < idx && ev.afterStateIndex >= this.cursor - 1) {
        this.sinks.onScene?.(ev.scene, ev.scene.meta ?? null);
      }
    }
    this.cursor = idx;
    this.simClock = st[idx].sim_time;
    this.sinks.onState?.(st[idx], { seek: true });
    this.cursor = idx + 1;
  }
  _drain() {
    const st = this.rec.states;
    while (this.cursor < st.length && st[this.cursor].sim_time <= this.simClock) {
      this.sinks.onState?.(st[this.cursor], { seek: false });
      this.cursor++;
    }
  }
}

// ---------------------------------------------------------------------------
// MessageSource 抽象（协议 §4.4 双载体）：WS 开发期 / pywebview 桥打包期 / 文件回放
// 接口：connect() / close()；回调 onScene/onState/onError。实时与回放同一消费面。
// ---------------------------------------------------------------------------
export class FileMessageSource {
  constructor(simrecText, opts = {}) {
    this.text = simrecText;
    this.opts = opts;
    this.onScene = null; this.onState = null; this.onError = null; this.onEnd = null;
    this.playback = null;
  }
  connect() {
    try {
      const rec = parseSimrec(this.text);
      this.playback = new Playback(rec, {
        onScene: (s, m) => this.onScene?.(s, m),
        onState: (st, info) => this.onState?.(st, info),
        onEnd: () => this.onEnd?.(),
      });
      if (this.opts.autoplay !== false) this.playback.play();
      else this.playback._emitScene();
      return this.playback;
    } catch (e) {
      this.onError?.(e);
      throw e;
    }
  }
  close() { this.playback?.pause(); }
}

/** WebSocket 实时源（开发期载体；打包期换 pywebview 桥 adapter，接口不变）
 *  与 FileMessageSource 同一消费面：onScene/onState/onError。
 *  实时链路另需三样（加在消费层，不碰校验口径）：
 *   · onOpen/onClose —— 连接态 UI 与自动重连（LiveLink）依赖
 *   · onAck(msg)      —— 服务端回执类消息（ack / pong / error / info），非 scene/state 一律走这里，不吞成解析错
 *   · send(obj)       —— 消费端 → 引擎的控制上行（协议 §4.4 双载体；上行 schema 见 spike/demo/README）
 */
export class WSMessageSource {
  constructor(url) {
    this.url = url; this.ws = null;
    this.onScene = null; this.onState = null; this.onError = null;
    this.onOpen = null; this.onClose = null; this.onAck = null;
    this.scene = null;
  }
  connect() {
    this.ws = new WebSocket(this.url);
    this.ws.onopen = (ev) => this.onOpen?.(ev);
    this.ws.onclose = (ev) => this.onClose?.({ code: ev.code, reason: ev.reason, wasClean: !!ev.wasClean });
    this.ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'scene') { validateScene(msg); this.scene = msg; this.onScene?.(msg, msg.meta ?? null); }
        else if (msg.type === 'state') {
          require_(this.scene, 'E_STATE_BEFORE_SCENE', '实时流收到 state 但尚无 scene');
          validateState(msg, this.scene);
          this.onState?.(msg, { seek: false });
        } else {
          // 回执/心跳/提示：不属于快照协议帧，交消费层（连接态/延迟/命令结果）
          this.onAck?.(msg);
        }
      } catch (e) { this.onError?.(e); }
    };
    this.ws.onerror = () => this.onError?.(new ProtocolError('E_WS', 'WebSocket 连接错误'));
    return this;
  }
  /** 控制上行（对象或字符串）。未连接返回 false，由调用方决定是否排队/禁用按钮 */
  send(msg) {
    if (!this.ws || this.ws.readyState !== 1) return false;
    this.ws.send(typeof msg === 'string' ? msg : JSON.stringify(msg));
    return true;
  }
  get connected() { return this.ws?.readyState === 1; }
  close() { this.ws?.close(); }
}