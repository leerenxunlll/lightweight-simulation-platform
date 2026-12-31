// ============================================================================
// v2 世界编辑器 · 世界账本（净室新写）
// 「放了还在」的结构保证：entities 只追加、id 段只分配不回收、scene_id 恒定。
// 本模块零 DOM、零 three —— 纯状态机，可单测。
// ============================================================================
import { allocate, sceneMsg, stateMsg } from './protocol.js';

export const SNAP_M = 0.25;                       // Minecraft 式网格落位
export const snap = (v) => Math.round(v / SNAP_M) * SNAP_M;

export function createWorld() {
  return {
    revision: 0,           // sceneMsg 内先 +1，首帧 scene revision=1（协议下限）
    nextBodyId: 1,         // 0 = world 槽，实体 id 从 1 起只追加
    entities: [],          // { key, assetId, label, at:[x,y], baseId, parts, motion, phase, orbit }
    seq: 0,
    placeSeq: 0,         // 放置序号只增不减（删除后 key 不重号）
    version: 0,            // 账本版本号（每次增删 +1，UI 同步用）
  };
}

/** 放置：返回新增实体；失败（未知资产/落点非法）返回 null。 */
export function place(doc, asset, atXY) {
  if (!asset || !Array.isArray(atXY) || atXY.length !== 2) return null;
  if (!atXY.every((v) => Number.isFinite(v))) return null;
  const key = `${asset.id}_${++doc.placeSeq}`;
  const baseId = allocate(doc, asset.parts.length);
  const e = {
    key, assetId: asset.id, label: asset.name,
    at: [snap(atXY[0]), snap(atXY[1])],
    baseId, parts: asset.parts,
    motion: asset.motion, phase: (doc.entities.length * 1.7) % 6.28,
    orbit: asset.orbit ?? 0, yaw0: 0,
  };
  doc.entities.push(e);
  doc.version += 1;
  return e;
}

/** 移除（编辑操作，与「只追加」不矛盾：id 段永不回收，后续实体 id 不变）。 */
export function remove(doc, key) {
  const i = doc.entities.findIndex((e) => e.key === key);
  if (i < 0) return false;
  doc.entities.splice(i, 1);
  doc.version += 1;
  return true;
}

export function sceneOf(doc) { return sceneMsg(doc); }
export function stateOf(doc, t) { return stateMsg(doc, t, ++doc.seq); }
