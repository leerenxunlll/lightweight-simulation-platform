/**
 * 噜噜轻量化仿真平台 · M0 Spike：Blockly 嵌入 demo
 * 链路：Blockly 积木 → Python 代码（侧栏展示）→ 指令序列 → JS 最小仿真器驱动 2D 小车
 * 边界：正式产品由平台执行生成的 Python 并调平台 API；本 demo 用 JS 解释同源指令流（见 README）。
 */
'use strict';

/* ============================================================
 * 1. 自定义积木块（块定义即 API 文档，中文标签）
 * ============================================================ */
Blockly.common.defineBlocksWithJsonArray([
  {
    type: 'car_set_left_speed',
    message0: '设置左轮速度 %1 mm/s',
    args0: [{ type: 'field_number', name: 'SPEED', value: 100, min: -200, max: 200 }],
    previousStatement: null, nextStatement: null,
    colour: 210, tooltip: '设置左轮速度（mm/s），正数前进、负数后退',
    helpUrl: ''
  },
  {
    type: 'car_set_right_speed',
    message0: '设置右轮速度 %1 mm/s',
    args0: [{ type: 'field_number', name: 'SPEED', value: 100, min: -200, max: 200 }],
    previousStatement: null, nextStatement: null,
    colour: 210, tooltip: '设置右轮速度（mm/s），左右轮速度不同即可转弯',
    helpUrl: ''
  },
  {
    type: 'car_read_gray',
    message0: '读取循迹灰度',
    output: 'Number',
    colour: 160, tooltip: '返回车头前置传感器灰度值 0（纯黑）~ 255（纯白），< 128 视为黑线',
    helpUrl: ''
  },
  {
    type: 'car_wait_ms',
    message0: '等待 %1 毫秒',
    args0: [{ type: 'field_number', name: 'MS', value: 500, min: 0, max: 60000 }],
    previousStatement: null, nextStatement: null,
    colour: 40, tooltip: '保持当前轮速行驶指定毫秒数',
    helpUrl: ''
  }
]);

/* ============================================================
 * 2. Python 代码生成器（Blockly.Python = pythonGenerator 实例）
 *    同时给每个块挂 toOps()：与生成代码同源地产出指令序列，供 demo 仿真器执行
 * ============================================================ */
const gen = Blockly.Python;
const PyOrder = window.python.Order;  // v13 UMD：Order 枚举挂在 window.python 上

// 仿真 API 的 Python 侧“导入”声明（一次性，展示用）
gen.finish = function (code) {
  return '# 由 Blockly 积木自动生成 —— 噜噜平台机器人 API\n' +
         'from lulu_robot import car\n\n' + code;
};

gen.forBlock['car_set_left_speed'] = function (block, generator) {
  const v = block.getFieldValue('SPEED');
  return `car.set_left_speed(${v})\n`;
};
gen.forBlock['car_set_right_speed'] = function (block, generator) {
  const v = block.getFieldValue('SPEED');
  return `car.set_right_speed(${v})\n`;
};
gen.forBlock['car_read_gray'] = function (block, generator) {
  return ['car.read_gray()', PyOrder.FUNCTION_CALL];
};
gen.forBlock['car_wait_ms'] = function (block, generator) {
  const ms = block.getFieldValue('MS');
  return `car.wait_ms(${ms})\n`;
};

// 指令流编译：遍历工作区顶层积木链，产出 {op, ...} 数组（与 Python 文本一一对应）
function compileOps(workspace) {
  const walkChain = (block) => {
    const ops = [];
    while (block) {
      switch (block.type) {
        case 'car_set_left_speed':
          ops.push({ op: 'set_left', value: Number(block.getFieldValue('SPEED')), blockId: block.id }); break;
        case 'car_set_right_speed':
          ops.push({ op: 'set_right', value: Number(block.getFieldValue('SPEED')), blockId: block.id }); break;
        case 'car_wait_ms':
          ops.push({ op: 'wait', ms: Number(block.getFieldValue('MS')), blockId: block.id }); break;
        case 'controls_if': {
          // 支持「如果 灰度<128」条件分支：编译 then / else 两条子指令流
          const cond = compileCondition(block.getInputTargetBlock('IF0'));
          ops.push({
            op: 'if', cond,
            thenOps: walkChain(block.getInputTargetBlock('DO0')),
            elseOps: walkChain(block.getInputTargetBlock('ELSE')),
            blockId: block.id
          });
          break;
        }
        case 'controls_repeat_ext': {
          const timesBlock = block.getInputTargetBlock('TIMES');
          let times = 3;
          if (timesBlock && timesBlock.type === 'math_number') times = Number(timesBlock.getFieldValue('NUM'));
          ops.push({ op: 'repeat', times, bodyOps: walkChain(block.getInputTargetBlock('DO')), blockId: block.id });
          break;
        }
        default:
          ops.push({ op: 'unknown', type: block.type, blockId: block.id });
      }
      block = block.getNextBlock();
    }
    return ops;
  };
  const tops = workspace.getTopBlocks(true);
  if (tops.length === 0) return [];
  // 只执行最靠上的一条积木链（demo 约定：一个程序）
  tops.sort((a, b) => a.getRelativeToSurfaceXY().y - b.getRelativeToSurfaceXY().y);
  return walkChain(tops[0]);
}

// 条件表达式编译（仅支持 灰度 与 数字 的比较，够 demo 循迹用）
function compileCondition(block) {
  if (!block || block.type !== 'logic_compare') return null;
  const opMap = { LT: '<', LTE: '<=', GT: '>', GTE: '>=', EQ: '==', NEQ: '!=' };
  const readSide = (b) => {
    if (!b) return null;
    if (b.type === 'car_read_gray') return { kind: 'gray' };
    if (b.type === 'math_number') return { kind: 'num', value: Number(b.getFieldValue('NUM')) };
    return null;
  };
  const a = readSide(block.getInputTargetBlock('A'));
  const b = readSide(block.getInputTargetBlock('B'));
  if (!a || !b) return null;
  return { a, b, cmp: opMap[block.getFieldValue('OP')] || '<' };
}

/* ============================================================
 * 3. 最小 2D 仿真器：差速运动学 + 黑线赛道 + 灰度采样
 * ============================================================ */
const canvas = document.getElementById('simCanvas');
const ctx = canvas.getContext('2d');
const W = canvas.width, H = canvas.height;

// 赛道：圆角矩形黑线（画在离屏画布上，供灰度采样）
const trackCanvas = document.createElement('canvas');
trackCanvas.width = W; trackCanvas.height = H;
const tctx = trackCanvas.getContext('2d');
const TRACK_LINE_W = 14;
function drawTrack(c) {
  c.fillStyle = '#ffffff'; c.fillRect(0, 0, W, H);
  c.strokeStyle = '#111111'; c.lineWidth = TRACK_LINE_W; c.lineCap = 'round';
  const x0 = 70, y0 = 60, x1 = W - 70, y1 = H - 60, r = 50;
  c.beginPath();
  c.moveTo(x0 + r, y0);
  c.lineTo(x1 - r, y0); c.arcTo(x1, y0, x1, y0 + r, r);
  c.lineTo(x1, y1 - r); c.arcTo(x1, y1, x1 - r, y1, r);
  c.lineTo(x0 + r, y1); c.arcTo(x0, y1, x0, y1 - r, r);
  c.lineTo(x0, y0 + r); c.arcTo(x0, y0, x0 + r, y0, r);
  c.closePath(); c.stroke();
  // 起点标记
  c.fillStyle = '#2563eb'; c.font = '11px sans-serif';
  c.fillText('起点 ▶', x0 + r - 8, y0 - 14);
}
drawTrack(tctx);

const WHEEL_BASE = 30;      // 轮距 mm（demo 中 1px ≈ 1mm）
const SENSOR_AHEAD = 20;    // 传感器在车头前方 20mm
const START = { x: 120, y: 60, theta: 0 };  // 起点在上边直线段，朝右

const car = { x: START.x, y: START.y, theta: START.theta, vL: 0, vR: 0, trail: [] };

function resetCar() {
  car.x = START.x; car.y = START.y; car.theta = START.theta;
  car.vL = 0; car.vR = 0; car.trail = [];
}

// 灰度采样：取传感器点 3x3 邻域平均（0 黑 ~ 255 白）
function sampleGray() {
  const sx = Math.round(car.x + Math.cos(car.theta) * SENSOR_AHEAD);
  const sy = Math.round(car.y + Math.sin(car.theta) * SENSOR_AHEAD);
  if (sx < 1 || sy < 1 || sx >= W - 1 || sy >= H - 1) return 255;
  const d = tctx.getImageData(sx - 1, sy - 1, 3, 3).data;
  let sum = 0;
  for (let i = 0; i < d.length; i += 4) sum += (d[i] + d[i + 1] + d[i + 2]) / 3;
  return Math.round(sum / 9);
}

// 差速运动学积分：v=(vL+vR)/2, ω=(vR-vL)/L
function stepPhysics(dt) {
  const v = (car.vL + car.vR) / 2;
  const omega = (car.vR - car.vL) / WHEEL_BASE;
  car.x += v * Math.cos(car.theta) * dt;
  car.y += v * Math.sin(car.theta) * dt;
  car.theta += omega * dt;
  car.trail.push({ x: car.x, y: car.y });
  if (car.trail.length > 3000) car.trail.shift();
}

function render() {
  ctx.clearRect(0, 0, W, H);
  ctx.drawImage(trackCanvas, 0, 0);
  // 轨迹
  if (car.trail.length > 1) {
    ctx.strokeStyle = 'rgba(37,99,235,.35)'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(car.trail[0].x, car.trail[0].y);
    for (const p of car.trail) ctx.lineTo(p.x, p.y);
    ctx.stroke();
  }
  // 传感器采样点
  const sx = car.x + Math.cos(car.theta) * SENSOR_AHEAD;
  const sy = car.y + Math.sin(car.theta) * SENSOR_AHEAD;
  ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.arc(sx, sy, 4, 0, Math.PI * 2); ctx.stroke();
  // 车体（矩形 + 朝向箭头 + 左右轮）
  ctx.save();
  ctx.translate(car.x, car.y); ctx.rotate(car.theta);
  ctx.fillStyle = '#2563eb';
  ctx.fillRect(-14, -10, 28, 20);
  ctx.fillStyle = '#111827';
  ctx.fillRect(-10, -13, 12, 4);  // 左轮
  ctx.fillRect(-10, 9, 12, 4);    // 右轮
  ctx.fillStyle = '#ffffff';
  ctx.beginPath(); ctx.moveTo(14, 0); ctx.lineTo(4, -6); ctx.lineTo(4, 6); ctx.closePath(); ctx.fill();
  ctx.restore();
  // 状态栏
  document.getElementById('vL').textContent = car.vL;
  document.getElementById('vR').textContent = car.vR;
  const g = sampleGray();
  document.getElementById('grayVal').textContent = g;
  document.getElementById('grayChip').style.background = `rgb(${g},${g},${g})`;
}

/* ============================================================
 * 4. 指令流执行器（async，逐条执行；wait 用真实时间步进物理）
 * ============================================================ */
const badge = document.getElementById('stateBadge');
const logEl = document.getElementById('execLog');
const btnRun = document.getElementById('btnRun');
const btnStop = document.getElementById('btnStop');
let running = false, stopFlag = false, simClock = 0, rafId = null;

function setBadge(text, cls) { badge.textContent = text; badge.className = cls || ''; }
function log(msg) {
  const line = document.createElement('div');
  line.textContent = `[${simClock.toFixed(1)}s] ${msg}`;
  logEl.appendChild(line); logEl.scrollTop = logEl.scrollHeight;
}

function evalCond(cond) {
  if (!cond) return false;
  const val = (s) => s.kind === 'gray' ? sampleGray() : s.value;
  const a = val(cond.a), b = val(cond.b);
  switch (cond.cmp) {
    case '<': return a < b; case '<=': return a <= b;
    case '>': return a > b; case '>=': return a >= b;
    case '==': return a === b; case '!=': return a !== b;
  }
  return false;
}

const MAX_SIM_SECONDS = 120; // 防死循环兜底

async function execOps(ops) {
  for (const op of ops) {
    if (stopFlag) return;
    if (simClock > MAX_SIM_SECONDS) { log('达到 120s 仿真上限，自动停止（防止死循环）'); stopFlag = true; return; }
    highlightBlock(op.blockId);
    switch (op.op) {
      case 'set_left': car.vL = op.value; log(`car.set_left_speed(${op.value})`); break;
      case 'set_right': car.vR = op.value; log(`car.set_right_speed(${op.value})`); break;
      case 'wait': await runFor(op.ms); log(`car.wait_ms(${op.ms})`); break;
      case 'if': {
        const g = sampleGray();
        const taken = evalCond(op.cond);
        log(`if 条件${taken ? '成立' : '不成立'}（当前灰度=${g}）`);
        await execOps(taken ? op.thenOps : op.elseOps);
        break;
      }
      case 'repeat':
        for (let i = 0; i < op.times && !stopFlag; i++) {
          log(`repeat 第 ${i + 1}/${op.times} 轮`);
          await execOps(op.bodyOps);
        }
        break;
      default: log(`⚠ 未支持的积木类型：${op.type}（demo 仅支持小车指令与如果/循环）`);
    }
    await nextFrame();
  }
}

function nextFrame() { return new Promise(r => requestAnimationFrame(r)); }

// 以真实时间驱动 wait：每帧积分物理
function runFor(ms) {
  return new Promise((resolve) => {
    let remaining = ms / 1000;
    let last = performance.now();
    const tick = (now) => {
      if (stopFlag) { resolve(); return; }
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      const use = Math.min(dt, remaining);
      stepPhysics(use);
      simClock += use; remaining -= use;
      document.getElementById('simTime').textContent = simClock.toFixed(1);
      render();
      if (remaining <= 0) { resolve(); return; }
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
  });
}

function highlightBlock(blockId) {
  try { workspace.highlightBlock(blockId); } catch (e) { /* ignore */ }
}

/* ============================================================
 * 5. Blockly 工作区 + 代码视图联动
 * ============================================================ */
const workspace = Blockly.inject('blocklyDiv', {
  toolbox: {
    kind: 'flyoutToolbox',
    contents: [
      { kind: 'block', type: 'car_set_left_speed' },
      { kind: 'block', type: 'car_set_right_speed' },
      { kind: 'block', type: 'car_wait_ms' },
      { kind: 'block', type: 'car_read_gray' },
      { kind: 'block', type: 'controls_if' },
      { kind: 'block', type: 'logic_compare' },
      { kind: 'block', type: 'math_number' },
      { kind: 'block', type: 'controls_repeat_ext',
        inputs: { TIMES: { shadow: { type: 'math_number', fields: { NUM: 10 } } } } }
    ]
  },
  grid: { spacing: 20, length: 3, colour: '#e5e7eb', snap: true },
  zoom: { controls: true, wheel: true, startScale: 0.9 },
  trashcan: true,
  renderer: 'zelos'
});

const codeView = document.getElementById('codeView');
function refreshCode() {
  try {
    const code = gen.workspaceToCode(workspace);
    codeView.textContent = code || '# （工作区为空——从左侧拖入积木开始编程）';
  } catch (e) {
    codeView.textContent = '# 代码生成出错：' + e.message;
  }
}
workspace.addChangeListener((e) => {
  if (e.isUiEvent) return;
  refreshCode();
});

// 预置示例程序：沿直线跑 → 检测丢线就减速转弯找线（简易 bang-bang 循迹思路的展开版）
function loadDemoProgram() {
  const state = {
    blocks: {
      languageVersion: 0,
      blocks: [{
        type: 'controls_repeat_ext', x: 30, y: 30,
        inputs: {
          TIMES: { shadow: { type: 'math_number', fields: { NUM: 60 } } },
          DO: {
            block: {
              type: 'controls_if',
              extraState: { hasElse: true },
              inputs: {
                IF0: {
                  block: {
                    type: 'logic_compare', fields: { OP: 'LT' },
                    inputs: {
                      A: { block: { type: 'car_read_gray' } },
                      B: { shadow: { type: 'math_number', fields: { NUM: 128 } } }
                    }
                  }
                },
                DO0: {
                  block: {
                    type: 'car_set_left_speed', fields: { SPEED: 90 },
                    next: { block: {
                      type: 'car_set_right_speed', fields: { SPEED: 90 },
                      next: { block: { type: 'car_wait_ms', fields: { MS: 100 } } }
                    } }
                  }
                },
                ELSE: {
                  block: {
                    type: 'car_set_left_speed', fields: { SPEED: 80 },
                    next: { block: {
                      type: 'car_set_right_speed', fields: { SPEED: 20 },
                      next: { block: { type: 'car_wait_ms', fields: { MS: 100 } } }
                    } }
                  }
                }
              }
            }
          }
        }
      }]
    }
  };
  Blockly.serialization.workspaces.load(state, workspace);
}
loadDemoProgram();
refreshCode();
render();

/* ============================================================
 * 6. 运行 / 停止 / 复位
 * ============================================================ */
btnRun.addEventListener('click', async () => {
  const ops = compileOps(workspace);
  if (ops.length === 0) { setBadge('工作区为空', 'error'); log('没有可执行的积木，请先拖入积木'); return; }
  running = true; stopFlag = false;
  btnRun.disabled = true; btnStop.disabled = false;
  setBadge('运行中', 'running');
  log('—— 开始执行 ——');
  try {
    await execOps(ops);
    if (stopFlag) { setBadge('已停止', 'error'); log('—— 已停止 ——'); }
    else { setBadge('执行完成', 'done'); log('—— 执行完成 ——'); }
  } catch (e) {
    setBadge('执行出错', 'error'); log('执行出错：' + e.message);
    console.error(e);
  } finally {
    car.vL = 0; car.vR = 0; render();
    workspace.highlightBlock(null);
    running = false; btnRun.disabled = false; btnStop.disabled = true;
  }
});
btnStop.addEventListener('click', () => { stopFlag = true; });
document.getElementById('btnReset').addEventListener('click', () => {
  stopFlag = true; resetCar(); simClock = 0;
  document.getElementById('simTime').textContent = '0.0';
  setBadge('空闲'); render();
});

// 窗口尺寸变化时刷新 Blockly 布局
window.addEventListener('resize', () => Blockly.svgResize(workspace));

// 暴露给自动化验证（Playwright/控制台）
window.__demo = { workspace, compileOps, sampleGray, car, resetCar, gen };