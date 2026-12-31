// R1 评审一次性探针（跑完即删，不入库）：协议消费面对未知 type 消息的实际行为
// 层1：WSMessageSource（适配层，live.html 底下同一份代码）直连探针服务器
// 观测点：未知 type 是否抛错/断链；scene/state 计数；onError 是否被牵连
import { WSMessageSource, ProtocolError } from '../snap-adapter/src/protocol.mjs';

const URL_WS = process.env.R1_WS || 'ws://127.0.0.1:8699/ws';
const log = [];
let scenes = 0, states = 0, acks = 0, errors = [];
let closed = null;

const src = new WSMessageSource(URL_WS);
src.onScene = (s) => { scenes++; log.push(`scene rev=${s.revision} bodies=${s.bodies.length}`); };
src.onState = (st) => { states++; if (states % 5 === 0) log.push(`state seq=${st.seq}`); };
src.onAck = (m) => { acks++; log.push(`ack 通道收到 type=${JSON.stringify(m?.type)} ${JSON.stringify(m).slice(0, 90)}`); };
src.onError = (e) => { errors.push(`${e?.code ?? e?.name}: ${String(e?.message).slice(0, 120)}`); };
src.onOpen = () => log.push('OPEN');
src.onClose = (info) => { closed = info; log.push(`CLOSE code=${info?.code} clean=${info?.wasClean}`); };
src.connect();

setTimeout(() => {
  console.log('== 层1：WSMessageSource（适配层 = live.html/hero.html 同一消费面）==');
  console.log(JSON.stringify({ scenes, states, acks, closedCode: closed?.code }, null, 0));
  console.log('-- onError 记数:', errors.length);
  for (const e of errors) console.log('   ✗', e);
  console.log('-- 时序（节选）:');
  for (const l of log.slice(0, 40)) console.log('   ·', l);
  src.close();
  process.exit(0);
}, 2200);
