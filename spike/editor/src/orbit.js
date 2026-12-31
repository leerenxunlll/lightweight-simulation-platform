// ============================================================================
// 【V2 专属分叉体】分叉自 spike/demo/src/orbit.js
//   blob@bdb01a6aa78b3685388df333f1684452113b562e；分叉点：setView 预设 'home'
//   （原旧页专用标识符按净室机器判改名），其余相机交互契约不变。
// 轨道相机（编辑器专用，独立小模块——不往 viewport.mjs 里塞交互）
//
// 为什么独立：SnapshotViewport 的相机是「前端本地对象」（协议 §2.1），它只负责
// 首帧取景（V2=computeFrame/applyFrame 两步制）与 revision 重建不重置视角；
// 用户交互（拖拽旋转/滚轮缩放/右键平移/复位）属于页面 UI 层，放这里不混进消费面。
//
// 约定：setFrame() 之外**不写相机**——接管后本模块是唯一写 camera.position 的地方，
// 避免两边抢同一个向量。
// ============================================================================
import * as THREE from 'three';

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export class OrbitRig {
  /**
   * @param {THREE.PerspectiveCamera} camera
   * @param {HTMLElement} domElement 接收指针事件的元素（渲染画布或视口容器）
   * @param {{minDistance?:number,maxDistance?:number,elevationLimit?:number,onChange?:Function}} opts
   */
  constructor(camera, domElement, opts = {}) {
    this.camera = camera;
    this.dom = domElement;
    this.minDistance = opts.minDistance ?? 0.12;
    this.maxDistance = opts.maxDistance ?? 12;
    this.elevationLimit = opts.elevationLimit ?? 1.45;   // 弧度，防翻转
    this.onChange = opts.onChange || null;

    this.target = new THREE.Vector3(0, 0.3, 0);
    this.distance = 1.0;
    this.theta = Math.PI * 0.25;     // 方位角（绕 +Y，three y-up 世界系）
    this.phi = 1.15;                 // 极角（自 +Y 起算，0=正上方）
    this._home = null;               // 初始取景（供 reset）

    this._drag = null;               // {kind:'orbit'|'pan', x, y}
    this._pointers = new Map();
    this._bind();
  }

  /**
   * 按「框球」接管取景：target=球心，distance 由调用方按视锥反解给出。
   * 方位/极角沿用当前相机相对球心的方向（不跳视角）；若冲突则用默认右前上方。
   */
  setFrame(center, distance) {
    const c = new THREE.Vector3(center[0] ?? center.x, center[1] ?? center.y, center[2] ?? center.z);
    this.target.copy(c);
    this.distance = distance;
    const off = new THREE.Vector3().subVectors(this.camera.position, c);
    if (off.lengthSq() > 1e-12) {
      const sph = new THREE.Spherical().setFromVector3(off);
      this.theta = sph.theta;
      this.phi = clamp(sph.phi, 0.12, this.elevationLimit);
    } else {
      this.theta = Math.PI * 0.25;
      this.phi = 1.15;
    }
    this._home = { target: c.clone(), distance, theta: this.theta, phi: this.phi };
    this.update();
  }

  /** 视角预设（老板/评审点一下就好，不用自己拖） */
  setView(preset) {
    const h = this._home || { theta: Math.PI * 0.25, phi: 1.15 };
    if (preset === 'front') { this.theta = 0; this.phi = Math.PI / 2 - 0.18; }
    else if (preset === 'side') { this.theta = Math.PI / 2; this.phi = Math.PI / 2 - 0.18; }
    else if (preset === 'top') { this.theta = 0; this.phi = 0.26; }
    else if (preset === 'home') { this.theta = h.theta; this.phi = h.phi; }
    this.update();
  }

  reset() {
    if (!this._home) return;
    this.target.copy(this._home.target);
    this.distance = this._home.distance;
    this.theta = this._home.theta;
    this.phi = this._home.phi;
    this.update();
  }

  update() {
    const sinPhi = Math.sin(this.phi);
    this.camera.position.set(
      this.target.x + this.distance * sinPhi * Math.sin(this.theta),
      this.target.y + this.distance * Math.cos(this.phi),
      this.target.z + this.distance * sinPhi * Math.cos(this.theta),
    );
    this.camera.lookAt(this.target);
    this.onChange?.(this.getState());
  }

  getState() {
    return {
      target: this.target.toArray(),
      distance: +this.distance.toFixed(4),
      theta: +this.theta.toFixed(4),
      phi: +this.phi.toFixed(4),
    };
  }

  // ---- 指针交互 ---------------------------------------------------------
  _bind() {
    const dom = this.dom;
    this._onDown = (e) => {
      if (e.button !== 0 && e.button !== 2) return;
      dom.setPointerCapture?.(e.pointerId);
      this._drag = { kind: e.button === 2 || e.shiftKey ? 'pan' : 'orbit', x: e.clientX, y: e.clientY, id: e.pointerId };
      dom.style.cursor = this._drag.kind === 'pan' ? 'move' : 'grabbing';
      e.preventDefault();
    };
    this._onMove = (e) => {
      if (!this._drag || e.pointerId !== this._drag.id) return;
      const dx = e.clientX - this._drag.x;
      const dy = e.clientY - this._drag.y;
      this._drag.x = e.clientX; this._drag.y = e.clientY;
      if (this._drag.kind === 'orbit') {
        this.theta -= dx * 0.0068;
        this.phi = clamp(this.phi - dy * 0.0058, 0.12, this.elevationLimit);
      } else {
        // 平移：按当前视角的 right/up 基向量，屏幕像素 → 世界位移（随距离缩放）
        const h = dom.clientHeight || 600;
        const k = (2 * this.distance * Math.tan(THREE.MathUtils.degToRad(this.camera.fov) / 2)) / h;
        const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 0);
        const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
        this.target.addScaledVector(right, -dx * k).addScaledVector(up, dy * k);
      }
      this.update();
    };
    this._onUp = (e) => {
      if (this._drag && e.pointerId === this._drag.id) {
        dom.releasePointerCapture?.(e.pointerId);
        this._drag = null;
        dom.style.cursor = 'grab';
      }
    };
    this._onWheel = (e) => {
      e.preventDefault();
      const s = Math.sign(e.deltaY);
      this.distance = clamp(this.distance * (1 + s * 0.11), this.minDistance, this.maxDistance);
      this.update();
    };
    this._onDouble = () => this.reset();
    this._onContext = (e) => e.preventDefault();

    dom.addEventListener('pointerdown', this._onDown);
    dom.addEventListener('pointermove', this._onMove);
    dom.addEventListener('pointerup', this._onUp);
    dom.addEventListener('pointercancel', this._onUp);
    dom.addEventListener('wheel', this._onWheel, { passive: false });
    dom.addEventListener('dblclick', this._onDouble);
    dom.addEventListener('contextmenu', this._onContext);
    dom.style.cursor = 'grab';
    dom.style.touchAction = 'none';
  }

  dispose() {
    const dom = this.dom;
    dom.removeEventListener('pointerdown', this._onDown);
    dom.removeEventListener('pointermove', this._onMove);
    dom.removeEventListener('pointerup', this._onUp);
    dom.removeEventListener('pointercancel', this._onUp);
    dom.removeEventListener('wheel', this._onWheel);
    dom.removeEventListener('dblclick', this._onDouble);
    dom.removeEventListener('contextmenu', this._onContext);
  }
}
