// ============================================================================
// node 侧测试用的模块别名钩子（浏览器侧由 serve.mjs 的 /snap/* 路由负责，两边同一份源码）
//
// 为什么需要：live-link.js 里写的是 `../snap/src/protocol.mjs`（页面走 serve 的 /snap/*
// 别名，指向 spike/snap-adapter/src）。node 直接 import 时这个相对路径不存在，
// 所以测试用 node:module 的 register() 把 `../snap/src/*` 解析到 snap-adapter 源码，
// 不复制第二份 protocol.mjs。
//
// 用法（见 test_live.mjs 开头）：
//   import { register } from 'node:module';
//   register('./alias-hooks.mjs', import.meta.url);
//   const { LiveLink } = await import('../src/live-link.js');
// ============================================================================
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const DEMO = path.resolve(import.meta.dirname, '..');          // spike/demo
const SNAP_SRC = path.resolve(DEMO, '..', 'snap-adapter', 'src');

export async function resolve(specifier, context, nextResolve) {
  const m = /^\.\.\/snap\/src\/(.+)$/.exec(specifier);
  if (m) return { url: pathToFileURL(path.join(SNAP_SRC, m[1])).href, shortCircuit: true };
  return nextResolve(specifier, context);
}
