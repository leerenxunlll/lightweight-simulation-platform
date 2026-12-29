# 状态快照协议草案（ARCH-SNAP-001 v0.1-draft）

- 编制：研发与架构部 · 高见远（总架构师）
- 日期：2026-12-29
- 状态：**草案，供钱端方评审前端消费面**；随 M1 路线拍板后升 v1.0 冻结
- 依据：FE-VIEWPORT-001 §6.1（快照协议先行）、ARCH-M1-001 §5（视口/曲线/回放共流）、
  B5（record() 数据 API）、AC-F1（双引擎共用视口）、AC-F4（曲线面板）、AC-C6（GUI=API 等价）
- 纪律：本协议属 L2 平台内核契约，**引擎无关**——SimpleCore 与 MuJoCoCore 各自实现
  `snapshot()`，输出同一 schema；视口/曲线/评分/回放不 import 任何引擎。

---

## 1. 设计原则

1. **一条流三种消费**：实时视口（渲染节拍的实时子集）、曲线面板（时序字段）、
   回放（同一份录制数据重放）。录制文件 = 快照序列，回放与实时走同一解析代码。
2. **场景描述与状态分离**：几何/资产/关节树只在会话开始发一次（`scene` 消息），
   每帧只发变换与标量（`state` 消息）。对应 three.js「场景图一次加载、每帧更新矩阵」。
3. **序号+仿真时间双时钟**：`seq` 单调递增用于丢帧检测与回放定位；`sim_time` 是物理
   时钟（评分/曲线 x 轴），墙钟仅传输层诊断用，不进业务数据。
4. **先 JSON 后可选二进制**：M1 首版 JSON（调试友好、几十刚体量级带宽无压力，
   实测口径：31 刚体 ≈ 3KB/帧 × 60Hz ≈ 180KB/s）；schema 预留 `bin` 变体（Float32Array），
   接口不变，仅换编码。不预先过度工程。

## 2. 消息类型（WebSocket / pywebview 桥共用）

### 2.1 `scene`（会话开始/场景变更时，全量）

```json
{
  "type": "scene",
  "version": 1,
  "scene_id": "uuid",
  "engine": "simplecore | mujoco",
  "bodies": [
    {"id": 0, "name": "world", "parent": null},
    {"id": 3, "name": "arm_upper", "parent": 2,
     "geoms": [{"kind": "capsule", "size": [0.03, 0.12], "pos": [0,0,0.12],
                "quat": [1,0,0,0], "rgba": [0.8,0.3,0.2,1], "mesh": null}],
     "joint": {"name": "shoulder", "type": "hinge", "axis": [0,1,0],
               "range": [-1.6, 2.2]}}
  ],
  "assets": [{"asset_id": "ur5e", "meshes": [{"name": "base", "url": "/assets/ur5e/base.glb",
              "triangles": 12400}]}],
  "sites": [{"name": "target", "body": 0, "pos": [1.2, 0, 0.05]}]
}
```

- `geoms.kind`：box/sphere/cylinder/capsule/mesh/plane（MJCF→three 转换器同枚举）。
- mesh 经转换器输出 **glTF/GLB**（three.js 原生加载，含材质），`triangles` 供面数预算审计（A9）。
- 场景变更（FR-23 add_object/add_robot）→ 重发 `scene`（M1 简单可靠；增量 patch 留 v2）。

### 2.2 `state`（每渲染节拍，30/60Hz）

```json
{
  "type": "state",
  "seq": 1234,
  "sim_time": 12.340,
  "qpos": [/* 全关节+自由体位姿，扁平数组，顺序=scene 声明 */],
  "xfrc": [/* 每 body 世界位姿 [x,y,z,qw,qx,qy,qz]×nbody，扁平 */],
  "sensors": {"gray": [0.12, 0.87, 0.91, 0.85, 0.10], "contact_n": 4},
  "ctrl": [/* 执行器输入，回放调参用 */],
  "events": []
}
```

- **视口只用 `xfrc`+`qpos`**（刚体直摆 or 关节树驱动，二选一由前端按资产类型定）；
- **曲线用 `sensors`+`ctrl`+派生量**（速度由前端差分或后端补 `qvel`，评审定）；
- `events`：任务事件（圈数/抓取成功/碰撞超限），评分面板与 B3 判定 API 同源。

### 2.3 `record` 元消息与录制文件

- `record()`（L5 用户 API，B5）落盘 **JSONL**：首行 `scene`，后续每行 `state`。
- 回放 = 读文件按 `sim_time` 重播同一消息流；视口/曲线/事件天然同步（预研 §6.1 结论）。
- 文件扩展名 `.simrec`；M1 不做压缩（4s 循迹 ≈ 数千行 × 3KB，量级 MB，可接受）。

## 3. 双引擎实现责任

| 字段 | SimpleCore | MuJoCoCore |
|---|---|---|
| scene.bodies/geoms | World 树直接映射 | mjModel 遍历（body/geom/joint），mesh 走转换器 |
| xfrc | 刚体位姿直取 | `d.xpos`/`d.xquat` |
| qpos | 关节状态+自由体位姿拼序 | `d.qpos` 原样（顺序即 MJCF 声明序） |
| sensors | GraySensorArray 等 | 平台传感器封装（M1 契约面，见 ARCH-M1-001 §1 缺口） |
| events | 任务层判定 | 同左（任务层引擎无关） |

**验收锚点**：同一任务脚本在双引擎跑出的 `.simrec` 都能被同一视口回放（AC-F1 的机器可验形式）。

## 4. 待评审决策点（钱端方重点看）

1. `xfrc` 全量刚体位姿 vs 仅关节角+根位姿（带宽 vs 前端 FK 成本）——草案取全量，
   几十刚体带宽无压力，前端零 FK；1000 刚体压力场景约 100KB/帧×60Hz=6MB/s，
   届时切 bin 变体。是否同意？
2. 曲线派生量（速度/偏差）前端差分 or 后端 `qvel` 直发？草案倾向后端直发 `qvel`（评分同源）。
3. `scene` 全量重发（场景编辑时）会不会打断 three.js 侧交互状态（选中/相机）？前端确认。
4. pywebview 桥与 WebSocket 二选一还是并存（打包壳内桥、开发期 WS）？草案倾向**传输抽象层
   统一消息 schema，两种载体都实现**，成本一个 adapter。
5. 单位与坐标系：全 SI + 右手系 z-up（MuJoCo 原生）；three.js y-up 由前端根节点旋转一次转换，
   协议不做坐标系妥协。确认前端无异议。

## 5. 里程碑挂钩

- 本协议 v1.0 冻结 = M1 W1 出口条件之一（与 MJCF→three 转换器 spike 同周）；
- 转换器 spike 的验证输入：艾皮安 SO-101/UR5e 真实 mesh（A9 面数表）；
- B5 `record()` API 签名以本协议 §2.3 为准，API 测试员 T2/T3 复测时验收。