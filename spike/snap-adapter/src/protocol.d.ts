// ============================================================================
// ARCH-SNAP-001 v1.0-frozen · TypeScript 类型声明（three 消费端 / GUI M2 直接引用）
// 真源：docs/state-snapshot-protocol.md；本文件零独立语义，仅类型化冻结文本。
// ============================================================================

/** 四元数 [qw, qx, qy, qz]（标量在前，协议 §0.3，无例外） */
export type QuatWXYZ = [number, number, number, number];
export type Vec3 = [number, number, number];
export type RGBA = [number, number, number, number];

export type GeomKind = 'box' | 'sphere' | 'cylinder' | 'capsule' | 'mesh' | 'plane';

export interface Geom {
  geom_id?: number;
  name?: string;
  kind: GeomKind;
  /** box: 半长 xyz；sphere: [r]；cylinder/capsule: [r, 半长]；plane: [半宽x, 半宽y, 格距] */
  size: number[];
  pos: Vec3;
  quat: QuatWXYZ;
  rgba: RGBA;
  /** kind=mesh 时引用 assets[].meshes[].name */
  mesh: string | null;
  group?: number;
  /** group4 白名单功能件（ASSET-SPEC-001 v1.5） */
  functional?: boolean;
}

export interface Joint {
  name: string;
  type: 'hinge' | 'slide' | 'free' | 'ball';
  axis?: Vec3;
  range?: [number, number];
}

export interface Body {
  /** 终身稳定 id（§0.5）：一经声明不重排不复用，删除后退役 */
  id: number;
  name: string;
  parent: number | null;
  pos?: Vec3;
  quat?: QuatWXYZ;
  geoms?: Geom[];
  joint?: Joint | null;
}

export interface AssetMesh {
  name: string;
  url: string;
  /** A9 面数审计 */
  triangles?: number;
}

export interface Asset {
  asset_id: string;
  meshes: AssetMesh[];
}

export interface Site {
  name: string;
  body: number;
  pos: Vec3;
}

/** .simrec 首行 meta（§2.3）：回放界面显示录制版本，复现争议有据可查 */
export interface SimrecMeta {
  platform_version: string;
  engine: 'simplecore' | 'mujoco';
  engine_version: string;
  seed?: number;
  task_id?: string;
  created_utc: string;
}

export interface SceneMessage {
  type: 'scene';
  /** schema 版本（协议文本版本，当前 1）——不得当内容版本用 */
  version: 1;
  /** 场景内容版本：每次编辑 +1，前端据此跳过/重建 */
  revision: number;
  scene_id: string;
  engine: 'simplecore' | 'mujoco';
  qpos_layout: string[];
  qvel_layout: string[];
  bodies: Body[];
  assets?: Asset[];
  sites?: Site[];
  meta?: SimrecMeta;
}

export type EventKind = 'lap' | 'grasp' | 'collision' | 'task_done' | 'solver_warning' | 'custom';

export interface SimEvent {
  seq?: number;
  sim_time: number;
  kind: EventKind | string; // 未知 kind 向后兼容忽略（冻结纪律）
  payload?: Record<string, unknown> & {
    /** solver_warning 必含（B11） */
    body?: string;
    disp_m?: number;
    speed_mps?: number;
    hint?: string;
  };
}

export interface StateMessage {
  type: 'state';
  /** 严格单调递增；跳号=丢帧（警告），倒退/重复=错误 */
  seq: number;
  /** 物理时钟（评分/曲线 x 轴），不得倒退 */
  sim_time: number;
  qpos: number[];
  qvel: number[];
  /** [x,y,z,qw,qx,qy,qz]×nbody 扁平；序=scene.bodies 声明序含 world（恒等槽） */
  xfrc: number[];
  sensors?: Record<string, number[] | number>;
  ctrl?: number[];
  engine_tick_ms?: number;
  events?: SimEvent[];
}

export type SimMessage = SceneMessage | StateMessage;

export interface Simrec {
  /** 录制起点 scene（首个） */
  scene: SceneMessage;
  /** 最终 scene（中途编辑后的最新 revision；无编辑时 = scene） */
  lastScene: SceneMessage;
  meta: SimrecMeta | null;
  states: StateMessage[];
  warnings: Array<{ line: number; code: 'W_SEQ_GAP'; from: number; to: number }>;
  /** 中途 scene 消息（seek 跨越时按序补发，revision 单调语义不可跳） */
  sceneEvents: Array<{ afterStateIndex: number; scene: SceneMessage }>;
}

export declare class ProtocolError extends Error {
  code: string;
  constructor(code: string, message: string);
}

export declare const PROTOCOL_VERSION: 1;
export declare function validateScene(scene: unknown): SceneMessage;
export declare function validateState(state: unknown, scene: SceneMessage): StateMessage;
export declare function validateQuat(q: unknown, label: string): QuatWXYZ;
export declare function checkQuaternionOrder(scene: SceneMessage, state: StateMessage): void;
export declare function checkIdStability(prev: SceneMessage, next: SceneMessage, lineNo?: number): void;
export declare function parseSimrec(text: string): Simrec;

export interface PlaybackSinks {
  onScene?: (scene: SceneMessage, meta: SimrecMeta | null) => void;
  onState?: (state: StateMessage, info: { seek: boolean }) => void;
  onEnd?: () => void;
}

export declare class Playback {
  constructor(rec: Simrec, sinks?: PlaybackSinks);
  rate: number;
  readonly duration: number;
  readonly done: boolean;
  play(): void;
  pause(): void;
  setRate(r: number): void;
  seek(t: number): void;
}

/** MessageSource 双载体接口（§4.4）：WS 开发期 / pywebview 桥打包期 / 文件回放 */
export interface MessageSource {
  onScene: ((scene: SceneMessage, meta: SimrecMeta | null) => void) | null;
  onState: ((state: StateMessage, info: { seek: boolean }) => void) | null;
  onError: ((e: ProtocolError) => void) | null;
  connect(): unknown;
  close(): void;
}

export declare class FileMessageSource implements MessageSource {
  constructor(simrecText: string, opts?: { autoplay?: boolean });
  onScene: ((scene: SceneMessage, meta: SimrecMeta | null) => void) | null;
  onState: ((state: StateMessage, info: { seek: boolean }) => void) | null;
  onError: ((e: ProtocolError) => void) | null;
  onEnd: (() => void) | null;
  playback: Playback | null;
  connect(): Playback;
  close(): void;
}

export declare class WSMessageSource implements MessageSource {
  constructor(url: string);
  onScene: ((scene: SceneMessage, meta: SimrecMeta | null) => void) | null;
  onState: ((state: StateMessage, info: { seek: boolean }) => void) | null;
  onError: ((e: ProtocolError) => void) | null;
  connect(): this;
  close(): void;
}