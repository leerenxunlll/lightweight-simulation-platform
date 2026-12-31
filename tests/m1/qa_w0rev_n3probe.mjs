// 一次性归因探针：live 服务端 clients 计数在客户端 close 后是否即时递减
// 姿势复刻页面 LiveLink：new WebSocket(url) → open → close() → 轮询 /health clients
const PORT = Number(process.env.PROBE_PORT || 8675);
const wsUrl = `ws://127.0.0.1:${PORT}/ws`;
const clients = async () => (await (await fetch(`http://127.0.0.1:${PORT}/health`)).json()).clients;
console.log('base clients =', await clients());
const ws = new WebSocket(wsUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
console.log('after open =', await clients());
ws.close();
for (const t of [0, 500, 1500, 3000, 5000]) {
  await new Promise((r) => setTimeout(r, t === 0 ? 0 : (t - (t === 500 ? 0 : t === 1500 ? 500 : t === 3000 ? 1500 : 3000))));
  console.log(`after close +${t}ms =`, await clients());
}
