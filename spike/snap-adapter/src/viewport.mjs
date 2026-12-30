// ============================================================================
// 快照协议适配层 · three.js 视口渲染器（ARCH-SNAP-001 v1.0-frozen）
// 唯一渲染路径 = xfrc 刚体直摆（协议 §2.2，前端零 FK，不按资产类型分叉）。
// scene/state 分离：场景图按 revision 构建一次，每帧只更新矩阵。
// 本模块只依赖 three 与 protocol.mjs，不 import 任何引擎。
//
// M1 实现约定（协议 §2.1 冻结条款）：
//   - 同 revision 重复 scene 直接跳过（重连重放）
//   - revision 变化重建场景图，但相机是本地对象不随重建；选中态按 body name 恢复；
//     mesh 按 asset_id+name 缓存复用（GLB 不重新加载）
//   - z-up → y-up 由根节点 rotation.x = -PI/2 一次转换（§0.2）
//   - solver_warning 不得静默：onWarning 回调 + 视口内红色横幅（B11）
// ============================================================================
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { validateScene, validateState, checkIdStability, ProtocolError } from './protocol.mjs';

export class SnapshotViewport {
  /**
   * @param {HTMLElement} container 视口容器
   * @param {object} opts { shadows=true, pixelRatioCap=2, onWarning, onStats, assetBaseUrl }
   */
  constructor(container, opts = {}) {
    this.opts = opts;
    this.container = container;
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    // 渲染预算（ARCH-M1-001 §5.3）：pixelRatio ≤2
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, opts.pixelRatioCap ?? 2));
    this.renderer.shadowMap.enabled = opts.shadows !== false;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x1a2332);
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.01, 200);
    this.camera.position.set(1.6, 1.4, 1.6);
    this.camera.lookAt(0, 0.3, 0);

    // 协议 §0.2：SI + z-up 世界，由根节点一次转换到 three y-up
    this.zupRoot = new THREE.Group();
    this.zupRoot.rotation.x = -Math.PI / 2;
    this.scene.add(this.zupRoot);

    const sun = new THREE.DirectionalLight(0xffffff, 3.0);
    sun.position.set(1.5, 3, 2);
    sun.castShadow = this.renderer.shadowMap.enabled;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.left = -3; sun.shadow.camera.right = 3;
    sun.shadow.camera.top = 3; sun.shadow.camera.bottom = -3;
    this.scene.add(sun, new THREE.AmbientLight(0xffffff, 1.1));
    const grid = new THREE.GridHelper(10, 20, 0x33465e, 0x24344a);
    grid.position.y = 0.001;
    this.scene.add(grid);

    this.loader = new GLTFLoader();
    this.meshCache = new Map();      // `${asset_id}/${name}` → gltf.scene（revision 重建不重载）
    this.sceneMsg = null;
    this.bodyNodes = new Map();      // body id → THREE.Group（平铺，xfrc 直摆）
    this.bodyIndex = new Map();      // body id → 声明序下标（xfrc 槽位）
    this.geomNodes = new Map();      // geom_id → 节点（调试/校验）
    this.selectedName = null;
    this.lastSeq = -1;
    this.stats = { frames: 0, seqGaps: 0, warnings: 0, revisionSkips: 0, rebuilds: 0 };
    this._sceneQueue = Promise.resolve();
    this._resizeObs = new ResizeObserver(() => this._resize());
    this._resizeObs.observe(container);
    this._resize();
    this._banner = null;
    this._anim = null;
    this._startLoop();
  }

  _resize() {
    const w = this.container.clientWidth || 640, h = this.container.clientHeight || 480;
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  _startLoop() {
    const loop = () => {
      this._anim = requestAnimationFrame(loop);
      this.renderer.render(this.scene, this.camera);
      this.stats.frames++;
    };
    this._anim = requestAnimationFrame(loop);
  }

  dispose() {
    cancelAnimationFrame(this._anim);
    this._resizeObs.disconnect();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  // -------------------------------------------------------------------------
  // scene 消费：revision 判定 + 场景图构建（异步 GLB 加载串行排队，防乱序）
  // -------------------------------------------------------------------------
  onScene(msg, meta = null) {
    validateScene(msg);
    if (this.sceneMsg) {
      if (msg.revision === this.sceneMsg.revision) {
        this.stats.revisionSkips++;               // 同 revision 重复 scene：跳过（锚点 2）
        return { skipped: true, revision: msg.revision };
      }
      if (msg.revision < this.sceneMsg.revision) {
        throw new ProtocolError('E_REVISION_MONO',
          `scene revision=${msg.revision} 倒退（当前 ${this.sceneMsg.revision}）`);
      }
      checkIdStability(this.sceneMsg, msg);        // 既有 body id→name 不得变（锚点 3）
    }
    const prevSelected = this.selectedName;
    // 同步预挂 sceneMsg：GLB 异步加载期间到达的 state 立即按新 scene 校验
    // （否则旧 body 数校验新 xfrc 会误报 E_XFRC_LEN——e2e 实测抓出的竞态）。
    // _build 完成前 bodyNodes 尚未就绪，此窗口内 onState 只校验+记录不摆矩阵。
    this.sceneMsg = msg;
    this.meta = meta;
    this._building = true;
    const pending = { msg, meta, prevSelected };
    this._sceneQueue = this._sceneQueue.then(async () => {
      // 串行队列合并：若排队期间已有更新 revision 入队，跳过本次直接建最新
      // （seek 快进可能连续跨多个 scene；只建最新是正确语义，stats 记跳过数）
      if (this._latestPending !== pending) { this.stats.revisionSkips++; return; }
      await this._build(pending.msg, pending.prevSelected, pending.meta);
      this._building = false;
    });
    this._latestPending = pending;
    return { skipped: false, revision: msg.revision, ready: this._sceneQueue };
  }

  async _build(msg, prevSelected, meta) {
    // 清旧场景图（保留相机/灯光/网格——相机是本地对象不随 scene 重建）
    for (const node of this.bodyNodes.values()) this.zupRoot.remove(node);
    this.bodyNodes.clear(); this.bodyIndex.clear(); this.geomNodes.clear();

    // mesh 缓存：asset_id+name 键，GLB 只加载一次
    const need = [];
    for (const a of msg.assets ?? []) {
      for (const m of a.meshes ?? []) {
        const key = `${a.asset_id}/${m.name}`;
        if (!this.meshCache.has(key)) need.push([key, m.url]);
      }
    }
    await Promise.all(need.map(async ([key, url]) => {
      const u = this.opts.assetBaseUrl ? new URL(url, this.opts.assetBaseUrl).href : url;
      const gltf = await this.loader.loadAsync(u);
      this.meshCache.set(key, gltf.scene);
    }));
    const meshByName = new Map();
    for (const a of msg.assets ?? []) for (const m of a.meshes ?? []) meshByName.set(m.name, `${a.asset_id}/${m.name}`);

    // body 平铺（xfrc 是世界位姿，不建父子链——零 FK 唯一路径）
    msg.bodies.forEach((b, i) => {
      const node = new THREE.Group();
      node.name = b.name;
      this.bodyIndex.set(b.id, i);
      for (const g of b.geoms ?? []) {
        const inst = this._makeGeom(g, meshByName);
        if (!inst) continue;
        inst.position.set(g.pos[0], g.pos[1], g.pos[2]);
        inst.quaternion.set(g.quat[1], g.quat[2], g.quat[3], g.quat[0]); // [w,x,y,z]→(x,y,z,w)
        node.add(inst);
        if (g.geom_id !== undefined) this.geomNodes.set(g.geom_id, inst);
      }
      this.zupRoot.add(node);
      this.bodyNodes.set(b.id, node);
    });

    // sites（目标点等）小球标记
    for (const s of msg.sites ?? []) {
      const mk = new THREE.Mesh(new THREE.SphereGeometry(0.015, 12, 8),
        new THREE.MeshBasicMaterial({ color: 0x4ade80 }));
      mk.position.set(s.pos[0], s.pos[1], s.pos[2]);
      const host = this.bodyNodes.get(s.body);
      (host ?? this.zupRoot).add(mk);
    }

    this.stats.rebuilds++;
    // 选中态按 name 恢复（协议 §2.1 前端实现约定）
    this.selectedName = null;
    if (prevSelected) this.selectByName(prevSelected);
    // 构建期间到达的最新 state 补摆（避免窗口内丢帧姿态）
    if (this._pendingState) {
      const st = this._pendingState;
      this._pendingState = null;
      this._applyXfrc(st);
    }
    // 相机是前端本地对象（协议 §2.1）：仅首次构建自动取景，
    // revision 重建不得重置用户视角（e2e 实测抓出过重建重置缺陷）
    if (!this._framedOnce) { this._frameScene(); this._framedOnce = true; }
    this.opts.onStats?.(this.stats, msg);
  }

  _applyXfrc(msg) {
    const xf = msg.xfrc;
    for (const b of this.sceneMsg.bodies) {
      const i = this.bodyIndex.get(b.id);
      const o = i * 7;
      const node = this.bodyNodes.get(b.id);
      if (!node) continue;
      node.position.set(xf[o], xf[o + 1], xf[o + 2]);
      node.quaternion.set(xf[o + 4], xf[o + 5], xf[o + 6], xf[o + 3]); // [w,x,y,z]
    }
  }

  _makeGeom(g, meshByName) {
    const rgba = g.rgba ?? [0.8, 0.8, 0.8, 1];
    const mat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(rgba[0], rgba[1], rgba[2]),
      roughness: 0.55, metalness: 0.25,
      transparent: rgba[3] < 1, opacity: rgba[3],
    });
    let inst = null;
    switch (g.kind) {
      case 'mesh': {
        const key = meshByName.get(g.mesh);
        const src = key && this.meshCache.get(key);
        if (!src) { this.opts.onWarning?.({ kind: 'asset_missing', mesh: g.mesh }); return null; }
        inst = src.clone(true);
        inst.traverse(o => { if (o.isMesh) { o.material = mat; o.castShadow = true; o.receiveShadow = true; } });
        return inst;
      }
      case 'box':
        inst = new THREE.Mesh(new THREE.BoxGeometry(g.size[0] * 2, g.size[1] * 2, g.size[2] * 2), mat); break;
      case 'sphere':
        inst = new THREE.Mesh(new THREE.SphereGeometry(g.size[0], 24, 16), mat); break;
      case 'cylinder':
        inst = new THREE.Mesh(new THREE.CylinderGeometry(g.size[0], g.size[0], g.size[1] * 2, 24), mat);
        inst.rotation.x = Math.PI / 2; break; // MuJoCo 圆柱主轴 = 局部 z
      case 'capsule':
        inst = new THREE.Mesh(new THREE.CapsuleGeometry(g.size[0], g.size[1] * 2, 8, 16), mat);
        inst.rotation.x = Math.PI / 2; break;
      case 'plane': {
        // MuJoCo plane size=[半宽x,半宽y,格距]；0 表示无限大，渲染取 10m 示意
        const w = g.size[0] > 0 ? g.size[0] * 2 : 10, h = g.size[1] > 0 ? g.size[1] * 2 : 10;
        inst = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat);
        inst.receiveShadow = true;
        break;
      }
      default: return null;
    }
    inst.name = g.name ?? '';
    inst.castShadow = g.kind !== 'plane';
    inst.receiveShadow = true;
    return inst;
  }

  /** 首帧自动取景（相机本地对象；用户交互后不再自动） */
  _frameScene() {
    const box = new THREE.Box3().setFromObject(this.zupRoot);
    if (box.isEmpty()) return;
    const c = box.getCenter(new THREE.Vector3());
    const r = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 0.3);
    this.camera.position.set(c.x + r * 1.6, c.y + r * 1.2, c.z + r * 1.6);
    this.camera.lookAt(c);
    this.camera.near = Math.max(r / 100, 0.005);
    this.camera.far = r * 100;
    this.camera.updateProjectionMatrix();
  }

  // -------------------------------------------------------------------------
  // state 消费：xfrc 直摆（唯一渲染路径）+ 事件分发
  // -------------------------------------------------------------------------
  onState(msg, info = {}) {
    if (!this.sceneMsg) throw new ProtocolError('E_STATE_BEFORE_SCENE', '视口尚未收到 scene');
    validateState(msg, this.sceneMsg);
    // seq 倒退拒绝（seek 回放除外——seek 是用户显式定位）
    if (!info.seek && msg.seq <= this.lastSeq) {
      throw new ProtocolError('E_SEQ_MONO', `state seq=${msg.seq} ≤ 前值 ${this.lastSeq}`);
    }
    if (!info.seek && this.lastSeq >= 0 && msg.seq > this.lastSeq + 1) this.stats.seqGaps++;
    this.lastSeq = msg.seq;

    if (this._building) {
      // scene 重建窗口：校验已通过，矩阵待 _build 完成后补摆最新帧
      this._pendingState = msg;
    } else {
      this._applyXfrc(msg);
    }
    this.lastState = msg;
    for (const e of msg.events ?? []) this._dispatchEvent(e);
    this.opts.onStats?.(this.stats, this.sceneMsg, msg);
    return msg;
  }

  _dispatchEvent(e) {
    if (e.kind === 'solver_warning') {
      this.stats.warnings++;
      this._showWarning(e);                       // B11：显著提示，不得静默
      this.opts.onWarning?.(e);
    } else {
      this.opts.onEvent?.(e);
    }
  }

  // ------------------------------------------------------------------
  // solver_warning UI 通道（派单第 3 项）：视口内红色横幅 + 回调给外层日志
  // ------------------------------------------------------------------
  _showWarning(e) {
    if (!this._banner) {
      const el = document.createElement('div');
      el.className = 'snap-warning-banner';
      el.setAttribute('role', 'alert');
      Object.assign(el.style, {
        position: 'absolute', top: '12px', left: '50%', transform: 'translateX(-50%)',
        background: 'rgba(220,38,38,0.95)', color: '#fff', padding: '10px 18px',
        borderRadius: '8px', font: '600 13px/1.5 system-ui,sans-serif', zIndex: 20,
        boxShadow: '0 4px 16px rgba(0,0,0,0.4)', maxWidth: '80%',
      });
      this.container.style.position = 'relative';
      this.container.appendChild(el);
      this._banner = el;
    }
    const p = e.payload ?? {};
    this._banner.textContent =
      `⚠ 求解器告警（sim_time=${(e.sim_time ?? 0).toFixed(2)}s）：body "${p.body}" ` +
      `单步位移 ${p.disp_m} m / 速度 ${p.speed_mps} m/s 超阈值。${p.hint ?? '疑似接触穿透/数值爆炸，检查 TCP 偏置与初始位形'}`;
    this._banner.style.display = 'block';
    clearTimeout(this._bannerTimer);
    this._bannerTimer = setTimeout(() => { if (this._banner) this._banner.style.display = 'none'; }, 8000);
  }

  // ------------------------------------------------------------------
  // 交互：拾取选中（按 name，revision 重建后可恢复）
  // ------------------------------------------------------------------
  selectByName(name) {
    this.selectedName = null;
    for (const [id, node] of this.bodyNodes) {
      const b = this.sceneMsg.bodies.find(x => x.id === id);
      const hit = b && b.name === name;
      node.traverse(o => {
        if (o.isMesh && o.material && o.material.emissive) {
          o.material.emissive.setHex(hit ? 0x2563eb : 0x000000);
          o.material.emissiveIntensity = hit ? 0.35 : 0;
        }
      });
      if (hit) this.selectedName = name;
    }
    return this.selectedName;
  }

  pick(clientX, clientY) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      -((clientY - rect.top) / rect.height) * 2 + 1);
    const rc = new THREE.Raycaster();
    rc.setFromCamera(ndc, this.camera);
    const hits = rc.intersectObjects(this.zupRoot.children, true);
    if (!hits.length) return null;
    let o = hits[0].object;
    while (o && o.parent !== this.zupRoot) o = o.parent;
    return o ? this.selectByName(o.name) : null;
  }

  /** 调试/测试钩子：导出某 body 的 three 世界位姿（y-up）供数值断言 */
  debugBodyPose(name) {
    for (const [id, node] of this.bodyNodes) {
      const b = this.sceneMsg.bodies.find(x => x.id === id);
      if (b?.name !== name) continue;
      this.scene.updateMatrixWorld(true);
      const p = new THREE.Vector3(), q = new THREE.Quaternion();
      node.getWorldPosition(p); node.getWorldQuaternion(q);
      return { id, name, pos_yup: p.toArray(), quat_xyzw: q.toArray() };
    }
    return null;
  }
}