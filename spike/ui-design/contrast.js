// 对比度核算（WCAG 2.1）：直接读 index.html 的令牌值，算 前景×背景 全部组合，落 contrast_report.json
const fs = require('fs');
const path = require('path');
const css = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const grab = (block) => {
  const out = {};
  const re = /--([\w-]+)\s*:\s*([^;]+);/g; let m;
  while ((m = re.exec(block))) out[m[1]] = m[2].trim();
  return out;
};
const dark = grab(css.match(/html\[data-theme="dark"\]\{([\s\S]*?)\}/)[1]);
const light = grab(css.match(/html\[data-theme="light"\]\{([\s\S]*?)\}/)[1]);
const hex2rgb = h => { h = h.replace('#', ''); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)); };
const lum = rgb => { const m = rgb.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]; };
const ratio = (a, b) => { const l1 = lum(hex2rgb(a)), l2 = lum(hex2rgb(b)); return +(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05))).toFixed(2); };
const report = {};
for (const [name, t] of [['dark', dark], ['light', light]]) {
  const r = {};
  for (const bg of ['bg', 'bg-1', 'bg-2', 'bg-3']) {
    r[bg] = {};
    for (const fg of ['tx', 'tx-2', 'tx-3', 'acc', 'ok', 'warn', 'danger']) r[bg][fg] = ratio(t[fg], t[bg]);
  }
  report[name] = r;
}
// 判定：正文级 tx/tx-2 需 ≥4.5（AA），低一级 tx-3 亦按 ≥4.5 自查（本稿取更严口径）
const summary = {};
for (const th of ['dark', 'light']) {
  const vals = [];
  for (const bg of ['bg', 'bg-1', 'bg-2', 'bg-3']) for (const fg of ['tx', 'tx-2', 'tx-3']) vals.push(report[th][bg][fg]);
  summary[th] = { min_text_contrast: Math.min(...vals), worst: Object.entries(report[th]).flatMap(([bg, o]) => Object.entries(o).filter(([k]) => ['tx', 'tx-2', 'tx-3'].includes(k)).map(([k, v]) => [bg + '/' + k, v])).sort((a, b) => a[1] - b[1])[0] };
}
report._summary = summary;
fs.writeFileSync(path.join(__dirname, 'contrast_report.json'), JSON.stringify(report, null, 1));
console.log(JSON.stringify(report, null, 1));
