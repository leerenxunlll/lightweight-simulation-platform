// ============================================================================
// LiveLink —— 实时连接状态机（连接中 / 已连接 / 断开重连 / 延迟 / 帧率 / 慢于实时）
//
// 只做「连接」这件事：建立 WSMessageSource、心跳算 RTT、断线指数退避重连、
// 把状态写成回调事件。**不做渲染、不碰协议校验**（那两件在 viewport/protocol 里）。
//
// 设计要点
//   · 断线自动重连（指数退避 0.5→1→2→4→8s 封顶；可手动「立即重连」）
//   · 重连成功后服务端会重发 scene（同 revision 时视口自动跳过——锚点 2）
//   · 心跳 ping/pong 算 RTT；丢帧率用 seq 差分（与视口 seqGaps 互补：这里看总体验）
//   · 「慢于实时」判据：engine_tick_ms > 名义 dt·1000（200Hz → 5ms）连续 N>5 帧
//   · 回调：onStatus({state, ...}) / onRtt(ms) / onRate(hz) / onSlow(bool) / onAck(msg) / onError(e)
// ============================================================================
import { WSMessageSource, ProtocolError } from '../snap/src/protocol.mjs';

export const LinkState = Object.freeze({
  IDLE: 'idle',          // 未连接
  CONNECTING: 'connecting',
  OPEN: 'open',
  RECONNECTING: 'reconnecting',
  CLOSED: 'closed',      // 手动关闭
});

export class LiveLink {
  /**
   * @param {string} url ws://...
   * @param {object} opts {
   *   autoReconnect=true, backoffMs=[500,1000,2000,4000,8000], heartbeatMs=1000,
   *   onStatus, onScene, onState, onAck, onError, onRtt, onRate, onSlow,
   *   nominalDtMs=5   // 名义步长（200Hz），慢于实时判据用
   * }
   */
  constructor(url, opts = {}) {
    this.url = url;
    this.opts = opts;
    this.state = LinkState.IDLE;
    this.src = null;
    this.attempts = 0;          // 连续重连次数
    this.retryTimer = null;
    this.hbTimer = null;
    this.rateTimer = null;
    this.rtt = null;            // 最近 RTT ms
    this.hz = 0;                // 实测下行帧率（滑动 1s）
    this.serverPaused = null;   // 服务端真值（心跳 cmd status 的 ack 顺带回传；null=未知）
    this.serverRate = null;
    this.lastT = 0;
    this.frameCount = 0;
    this.framesInWin = 0;
    this.slow = false;
    this.slowStreak = 0;
    this.connectedAt = 0;
    this.lastSeq = null;
    this.dropped = 0;           // 本轮连接 seq 跳过的帧数（诊断用）
    this.tickMs = null;
    this.nominalDtMs = opts.nominalDtMs ?? 5;
    this.reconnects = 0;        // 累计「断开后重新连上」次数（供 UI 显示；attempts 每次重连成功会清零）
    // 首帧时延观测（yan-api 建议：preset_scene 有「先建临时 Sim 读 home TCP 再重建」的冷编译，
    // quad 若照抄首帧前会多一段编译时间——单列可测，供 RTF 分栏直接套）
    this.tConnect = 0;          // connect() 发起时刻
    this.tOpened = 0;           // WS open 时刻（每连接重置）
    this.firstSceneMs = null;   // open → 收到 scene（服务端场景构建/冷编译含在内）
    this.firstStateMs = null;   // open → 收到第一帧 state
    this._hadDisconnect = false;
    this._firstState = true;    // 新连接首帧：告知视口「这是新会话，seq 从头计数」
    this._closedByUser = false;
    this._cmdId = 0;            // 命令 id 递增（契约：ack 原样回显 id）
    this._hbSeq = 0;            // 心跳 id 递增
    this._hbPending = new Map(); // id → 发出时刻（算 RTT；心跳 ack 内部消化不上抛 onAck）
  }

  connect() {
    this._closedByUser = false;
    this.tConnect = Date.now();   // 供页面上报「发起→open」耗时（含进程侧排队）
    this._open();
    return this;
  }

  _open() {
    clearTimeout(this.retryTimer);
    this._setState(this.attempts === 0 ? LinkState.CONNECTING : LinkState.RECONNECTING, { attempts: this.attempts });
    const src = new WSMessageSource(this.url);
    this.src = src;

    // 断线处理（每条连接对象最多跑一次）：onClose 与 onError 两路都可能触发
    let downHandled = false;
    const handleDown = (info) => {
      if (downHandled) return;
      downHandled = true;
      if (this.src !== src) return;             // 已被 reconnectNow 换掉的旧连接，忽略
      this._stopTimers();
      this.rtt = null; this.hz = 0;
      if (this._closedByUser) { this._setState(LinkState.CLOSED, info); return; }
      this._hadDisconnect = true;
      this.attempts++;
      const backoff = this._backoff();
      this._setState(LinkState.RECONNECTING, { ...info, attempts: this.attempts, retryInMs: backoff });
      this.retryTimer = setTimeout(() => this._open(), backoff);
    };

    src.onOpen = () => {
      if (this._hadDisconnect) { this.reconnects++; this._hadDisconnect = false; }
      this._firstState = true;
      this.attempts = 0;
      this.connectedAt = Date.now();
      this.tOpened = Date.now(); this.firstSceneMs = null; this.firstStateMs = null;
      this.rtt = null;
      this._hbPending.clear();
      this.hz = 0; this.framesInWin = 0; this.lastT = Date.now();
      this.slow = false; this.slowStreak = 0;
      this.lastSeq = null; this.dropped = 0;
      this._setState(LinkState.OPEN, { since: this.connectedAt });
      this._startTimers();
    };
    src.onScene = (scene, meta) => {
      if (this.firstSceneMs === null && this.tOpened) this.firstSceneMs = Date.now() - this.tOpened;
      this.opts.onScene?.(scene, meta);
    };
    src.onState = (st) => {
      if (this.firstStateMs === null && this.tOpened) this.firstStateMs = Date.now() - this.tOpened;
      this.frameCount++;
      this.framesInWin++;
      if (this.lastSeq !== null && st.seq > this.lastSeq + 1) this.dropped += st.seq - this.lastSeq - 1;
      this.lastSeq = st.seq;
      if (typeof st.engine_tick_ms === 'number') {
        this.tickMs = st.engine_tick_ms;
        // 慢于实时：物理步进耗时 > 名义步长，连续 5 帧才算（避免单帧毛刺误报）
        if (st.engine_tick_ms > this.nominalDtMs) {
          this.slowStreak++;
          if (this.slowStreak >= 5 && !this.slow) { this.slow = true; this.opts.onSlow?.(true, st.engine_tick_ms); }
        } else if (this.slowStreak > 0) {
          this.slowStreak = 0;
          if (this.slow) { this.slow = false; this.opts.onSlow?.(false, st.engine_tick_ms); }
        }
      }
      // 新会话首帧：把 newSession 透传给视口（否则重连后 seq 归零会被 E_SEQ_MONO 全拒）
      const first = this._firstState;
      this._firstState = false;
      this.opts.onState?.(st, first ? { newSession: true } : undefined);
    };
    src.onAck = (msg) => {
      // (1) 旧口径 pong（mock 的 ping 回执）
      if (msg.type === 'pong' && typeof msg.t === 'number') {
        this.rtt = Math.max(0, Date.now() - msg.t);
        this.opts.onRtt?.(this.rtt);
        return;
      }
      // (2) 契约口径：lulusim.live 只吃 {"type":"cmd"}（发 ping 会回 E_ARGS），
      //     所以心跳用 cmd status（ack 带 id 回显）算 RTT；心跳 ack 内部消化，不污染命令日志。
      if (msg.type === 'ack' && typeof msg.id === 'string' && this._hbPending.has(msg.id)) {
        const t0 = this._hbPending.get(msg.id);
        this._hbPending.delete(msg.id);
        if (msg.ok) {
          this.rtt = Math.max(0, Date.now() - t0);
          this.opts.onRtt?.(this.rtt);
          // 顺带取服务端真值（status ack = /health 字段）：paused 是**全局态、跨连接保留**，
          // 新连接不等于「在跑」。UI 必须以这里为准校准暂停文案，不能按 OPEN 假定 playing。
          const prevKey = `${this.serverPaused}|${this.serverRate}`;
          if (typeof msg.paused === 'boolean') this.serverPaused = msg.paused;
          if (typeof msg.rate === 'number') this.serverRate = msg.rate;
          if (`${this.serverPaused}|${this.serverRate}` !== prevKey) {
            this.opts.onServerState?.({ paused: this.serverPaused, rate: this.serverRate });
          }
        }
        return;
      }
      this.opts.onAck?.(msg);
    };
    src.onError = (e) => {
      // E_WS = 传输层连不上：node 的 WebSocket 连接被拒只发 error 不发 close（实测 v22），
      // 浏览器则 error→close 两路都来。所以这里直接走断线处理（幂等），并对外报一次。
      this.opts.onError?.(e);
      if (e?.code === 'E_WS') handleDown({ code: 1006, reason: 'connection error', wasClean: false });
      // 其余（协议错：帧内容不合法）不断链路，只报错
    };
    src.onClose = (info) => handleDown(info || { code: 1006, reason: '', wasClean: false });
    src.connect();
  }

  _backoff() {
    const arr = this.opts.backoffMs || [500, 1000, 2000, 4000, 8000];
    return arr[Math.min(this.attempts - 1, arr.length - 1)];
  }

  _startTimers() {
    this._stopTimers();
    const hb = this.opts.heartbeatMs ?? 1000;
    this.hbTimer = setInterval(() => { this.ping(); }, hb);
    this.rateTimer = setInterval(() => {
      const now = Date.now();
      const dt = (now - this.lastT) / 1000;
      if (dt > 0) {
        this.hz = this.framesInWin / dt;
        this.opts.onRate?.(this.hz);
      }
      this.framesInWin = 0; this.lastT = now;
    }, 1000);
    this.ping();
  }
  _stopTimers() { clearInterval(this.hbTimer); clearInterval(this.rateTimer); this.hbTimer = null; this.rateTimer = null; }

  /**
   * 心跳（也供测试手动触发）。
   * 用 cmd status + 唯一 id（lulusim.live 的契约只收 cmd；ack 的 id 原样回显 → 算 RTT）
   */
  ping() {
    if (!this.src || this.state !== LinkState.OPEN) return false;
    const id = 'hb' + (++this._hbSeq);
    this._hbPending.set(id, Date.now());
    // 心跳 ack 可能在 1s 内没回：只留最近 4 条，防泄漏
    if (this._hbPending.size > 4) this._hbPending.delete(this._hbPending.keys().next().value);
    return this.send({ type: 'cmd', cmd: 'status', id });
  }

  /** 控制上行；未连接返回 false（UI 应禁用按钮/提示「未连接」） */
  send(obj) {
    if (!this.src || this.state !== LinkState.OPEN) return false;
    return this.src.send(obj);
  }
  /**
   * 发命令（自动包 {"type":"cmd"}）。
   * 自动带递增 id（契约：ack 原样回显 id，便于把回执对上请求）；extra 里的 id 可覆盖。
   */
  cmd(cmd, extra = {}) {
    this._cmdId = (this._cmdId || 0) + 1;
    return this.send({ type: 'cmd', id: this._cmdId, cmd, ...extra });
  }

  /** 手动立即重连（不等退避） */
  reconnectNow() {
    clearTimeout(this.retryTimer);
    try { this.src?.close(); } catch { /* */ }
    this.attempts = 0;
    this._open();
  }

  close() {
    this._closedByUser = true;
    clearTimeout(this.retryTimer);
    this._stopTimers();
    try { this.src?.close(); } catch { /* */ }
    this._setState(LinkState.CLOSED, {});
  }

  _setState(state, detail = {}) {
    this.state = state;
    this.opts.onStatus?.({ state, detail, rtt: this.rtt, hz: this.hz, attempts: this.attempts,
      slow: this.slow, tickMs: this.tickMs, dropped: this.dropped });
  }

  get summary() {
    return { state: this.state, rtt: this.rtt, hz: this.hz, attempts: this.attempts, slow: this.slow,
      tickMs: this.tickMs, dropped: this.dropped, url: this.url };
  }
}

export { ProtocolError };
