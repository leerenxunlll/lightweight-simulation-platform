// ============================================================================
// V2 世界编辑器 · 资产目录（净室新写·硬编码真件清单）
// 纪律：①禁接 PRESETS 注册表当资产清单（错位核查 A：响应体无出口）——波 1 前
//   以本目录为准；②只有真的或不出现：占位/收录中/自导入假件一律不上架；
// ③quad 物理真·外观示意（木棍已坐实）→ 卡面明标「示意外形」，名实对齐；
// ④so101 真 GLB 分件位姿导出自 fixtures/grasp.simrec 首帧（实测非手填）。
// ============================================================================

export const ZONES = [
  { id: 'official', label: '官方机器人' },
  { id: 'module', label: '场景模组' },
];

// so101：8 mesh 部件（name/mesh/url/pos/quat=wxyz），来源 grasp.simrec scene#1 state#1
// url 前缀 /glb/ 绝对路径：页面挂在 /editor/ 子路径下，相对路径会错解（冒烟 E3 抓出）
const SO101_PARTS = [
  { name: 'base', mesh: 'base_motor_holder_so101_v1', url: '/glb/base_motor_holder_so101_v1.glb', pos: [0.0, 0.0, 0.0], quat: [1.0, 0.0, 0.0, 0.0] },
  { name: 'shoulder', mesh: 'sts3215_03a_v1', url: '/glb/sts3215_03a_v1.glb', pos: [0.0388, 0.0, 0.0624], quat: [0.0, 0.0002, -1.0, 0.0] },
  { name: 'upper_arm', mesh: 'sts3215_03a_v1', url: '/glb/sts3215_03a_v1.glb', pos: [0.0692, -0.0183, 0.1166], quat: [-0.4999, 0.5002, -0.4998, -0.5001] },
  { name: 'lower_arm', mesh: 'under_arm_so101_v1', url: '/glb/under_arm_so101_v1.glb', pos: [0.0972, -0.0183, 0.2292], quat: [0.1659, -0.1656, -0.6874, -0.6874] },
  { name: 'wrist', mesh: 'sts3215_03a_no_horn_v1', url: '/glb/sts3215_03a_no_horn_v1.glb', pos: [0.2197, -0.0182, 0.1723], quat: [0.0283, -0.028, -0.7066, -0.7065] },
  { name: 'gripper', mesh: 'sts3215_03a_v1', url: '/glb/sts3215_03a_v1.glb', pos: [0.2148, -0.0001, 0.1114], quat: [0.7187, 0.0277, 0.0287, 0.6942] },
  { name: 'cam_mount', mesh: 'wrist_roll_follower_so101_camera_mount', url: '/glb/wrist_roll_follower_so101_camera_mount.glb', pos: [0.2148, -0.0001, 0.1114], quat: [0.7187, 0.0277, 0.0287, 0.6942] },
  { name: 'jaw', mesh: 'moving_jaw_so101_v1', url: '/glb/moving_jaw_so101_v1.glb', pos: [0.1949, 0.0207, 0.0895], quat: [0.412, 0.5988, 0.4256, 0.539] },
];

export const CATALOG = [
  { id: 'so101', zone: 'official', name: 'SO-101 机械臂', icon: '🦾',
    intro: '六轴·真 GLB 分件（Apache-2.0）', motion: 'arm', parts: SO101_PARTS },
  { id: 'track', zone: 'official', name: '循迹小车', icon: '🏎️',
    intro: '差速底盘，沿圈跑动', motion: 'runner',
    parts: [
      { name: 'chassis', shape: 'box', x: 0, y: 0, z: 0.045, r: 0.085, h: 0.04, rgba: [0.32, 0.66, 0.95, 1] },
      { name: 'sensor', shape: 'cylinder', x: 0, y: 0.02, z: 0.1, r: 0.05, h: 0.02, rgba: [0.95, 0.78, 0.3, 1] },
    ] },
  { id: 'quad', zone: 'official', name: '四旋翼（示意外形）', icon: '🛸', placeholder: true,
    intro: '四轴悬停，外形为简化示意', motion: 'hover',
    parts: [
      { name: 'body', shape: 'box', x: 0, y: 0, z: 0.55, r: 0.07, h: 0.025, rgba: [0.75, 0.55, 0.95, 1] },
      { name: 'b1', shape: 'cylinder', x: 0.13, y: 0.13, z: 0.57, r: 0.055, h: 0.008, rgba: [0.85, 0.85, 0.9, 1], blade: true },
      { name: 'b2', shape: 'cylinder', x: -0.13, y: 0.13, z: 0.57, r: 0.055, h: 0.008, rgba: [0.85, 0.85, 0.9, 1], blade: true },
      { name: 'b3', shape: 'cylinder', x: 0.13, y: -0.13, z: 0.57, r: 0.055, h: 0.008, rgba: [0.85, 0.85, 0.9, 1], blade: true },
      { name: 'b4', shape: 'cylinder', x: -0.13, y: -0.13, z: 0.57, r: 0.055, h: 0.008, rgba: [0.85, 0.85, 0.9, 1], blade: true },
    ] },
  // 场景模组：几何真件——所见即所得，可调尺寸/颜色（非占位）
  { id: 'cube', zone: 'module', name: '立方体', icon: '🧊', intro: '可调大小与颜色', motion: 'static',
    parts: [{ name: 'box', shape: 'box', x: 0, y: 0, z: 0.1, r: 0.1, h: 0.1, rgba: [0.95, 0.62, 0.4, 1] }] },
  { id: 'post', zone: 'module', name: '圆柱', icon: '🪵', intro: '可调大小与颜色', motion: 'static',
    parts: [{ name: 'cyl', shape: 'cylinder', x: 0, y: 0, z: 0.3, r: 0.05, h: 0.3, rgba: [0.8, 0.55, 0.35, 1] }] },
  { id: 'ball', zone: 'module', name: '球体', icon: '⚽', intro: '可调大小与颜色', motion: 'static',
    parts: [{ name: 'sph', shape: 'sphere', x: 0, y: 0, z: 0.09, r: 0.09, h: 0.09, rgba: [0.4, 0.85, 0.65, 1] }] },
];

export const byId = (id) => CATALOG.find((a) => a.id === id) || null;
