// ============================================================================
// V2 世界编辑器 · 协议层（净室新写）
// 世界文档 → 快照协议 scene/state 消息（scene schema=前后端契约面）。
// 三条结构性硬约束：
//   1. world 槽 id=0 / parent=null / 位姿恒等 [0,0,0,1,0,0,0]
//   2. body id 全局唯一且只追加不复用（E_ID_STABLE 规避）
//   3. 同 scene_id revision 连续递增 = 同进程免复位热换场景
// ============================================================================

export const SCENE_ID = 'world_v2';

/** 追加式分配 body id 段。 */
export function allocate(doc, partCount) {
  const base = doc.nextBodyId;
  doc.nextBodyId += partCount;
  return base;
}

/** 世界文档 → scene 消息。parts 两形态：
 *  mesh:      { name, mesh, url, pos:[x,y,z], quat:[w,x,y,z] }
 *  primitive: { name, shape, r, h, x, y, z, rgba } */
export function sceneMsg(doc) {
  const bodies = [{ id: 0, name: 'world', parent: null, type: 'static', geoms: [] }];
  const assetMap = new Map();
  for (const e of doc.entities) {
    e.parts.forEach((p, i) => {
      const geom = p.mesh ? {
        geom_id: e.baseId + i, kind: 'mesh', mesh: p.mesh,
        rgba: p.rgba || [0.82, 0.85, 0.9, 1],
        pos: p.pos, quat: p.quat || [1, 0, 0, 0], contype: 0, conaffinity: 0,
      } : {
        geom_id: e.baseId + i, kind: p.shape,
        size: p.shape === 'box' ? [p.r * (e.sx ?? 1), p.r * (e.sy ?? 1), p.h * (e.sz ?? 1)]
          : p.shape === 'sphere' ? [p.r * (e.sx ?? 1)]
            : [p.r * (e.sx ?? 1), p.h * (e.sz ?? 1)],
        rgba: e.tint || p.rgba,
        pos: [p.x ?? 0, p.y ?? 0, p.z ?? 0], quat: [1, 0, 0, 0], contype: 0, conaffinity: 0,
      };
      bodies.push({
        id: e.baseId + i, name: `${e.key}.${p.name || i}`,
        parent: 0, type: 'floating', geoms: [geom],
      });
      if (p.mesh && p.url) {
        if (!assetMap.has(e.assetId)) assetMap.set(e.assetId, new Map());
        assetMap.get(e.assetId).set(p.mesh, p.url);
      }
    });
  }
  const assets = [...assetMap].map(([asset_id, ms]) => ({
    asset_id,
    license: 'Apache-2.0',
    license_url: 'https://github.com/TheRobotStudio/SO-ARM100/blob/main/LICENSE',
    meshes: [...ms].map(([name, url]) => ({ name, url })),
  }));
  doc.revision += 1;
  return {
    type: 'scene', version: 1, revision: doc.revision, scene_id: SCENE_ID,
    engine: 'simplecore', physics_dt: 0.05, assets, sites: [],
    qpos_layout: [], qvel_layout: [],
    xfrc_layout: bodies.map((b, i) => (i === 0 ? 'world' : bodies[i].name)),
    bodies,
  };
}

/** quat(wxyz) 右乘绕 z 航向。 */
function yawMul(q, rot) {
  const [w, x, y, z] = q;
  const hw = rot / 2, cz = Math.cos(hw), sz = Math.sin(hw);
  return [cz * w - sz * z, cz * x + sz * y, cz * y - sz * x, cz * z + sz * w];
}

/**
 * 世界文档 → state 消息：实体整机平移到落点（z-up 协议系），
 * 部件位置按整机航向旋转，motion 动画分派；speed 参数真生效。
 */
export function stateMsg(doc, t, seq) {
  const xfrc = [0, 0, 0, 1, 0, 0, 0];
  const spd = doc.params?.speed ?? 1;
  for (const e of doc.entities) {
    const [ox, oy] = e.at;
    const rot = e.yaw0 || 0, c = Math.cos(rot), s = Math.sin(rot);
    const a = t * 1.1 * spd + e.phase;
    const lift = e.motion === 'hover' ? Math.sin(t * 1.7 * spd + e.phase) * 0.12 : 0;
    e.parts.forEach((p, i) => {
      const bx = p.pos ? p.pos[0] : (p.x ?? 0);
      const by = p.pos ? p.pos[1] : (p.y ?? 0);
      const bz = p.pos ? p.pos[2] : (p.z ?? 0);
      const rx = bx * c - by * s, ry = bx * s + by * c;
      if (e.motion === 'runner') {          // 轮式底盘：绕落点小圈跑动
        const rr = 0.35;
        xfrc.push(ox + Math.cos(a) * rr, oy + Math.sin(a) * rr, bz * (e.sz ?? 1),
          Math.cos((a + Math.PI / 2) / 2), 0, 0, Math.sin((a + Math.PI / 2) / 2));
        return;
      }
      if (e.motion === 'hover') {           // 旋翼：机体微浮+桨叶反撒
        const spin = p.blade ? (i % 2 ? t * 9 * spd : -t * 9 * spd) : t * 0.5 * spd;
        xfrc.push(ox + rx, oy + ry, (bz + lift) * (e.sz ?? 1),
          Math.cos(spin / 2), 0, 0, Math.sin(spin / 2));
        return;
      }
      const wob = e.motion === 'arm' ? Math.sin(t * 0.6 * spd + e.phase) * 0.2 : 0;
      const q = yawMul(p.quat || [1, 0, 0, 0], rot + wob);
      xfrc.push(ox + rx, oy + ry, bz * (e.sz ?? 1), q[0], q[1], q[2], q[3]);
    });
  }
  return { type: 'state', seq, sim_time: +t.toFixed(3), xfrc, qpos: [], qvel: [], engine_tick_ms: 4.2 };
}
