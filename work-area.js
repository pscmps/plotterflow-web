// 機械の可動範囲（ソフトリミット）を送信前に確かめる。
// ファームは範囲外の移動をエラーで止めるので、描画の途中で止まらないよう、
// 送る前に全行をたどって1行でも範囲外なら何も送らない。
// 座標はファームと同じ「電源投入（M17）時の原点からの機械座標」で見る。
// G20/G21、G90/G91、G92・G10 L20 P0（ワーク原点の付け替え）、G28（原点へ戻る）をたどる。
(function (root) {
  "use strict";

  const EPS = 1e-6;

  function words(line) {
    const code = line.replace(/\([^)]*\)/g, " ").replace(/;.*$/, "").toUpperCase();
    const out = [];
    const re = /([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))/g;
    let m;
    while ((m = re.exec(code))) out.push([m[1], Number(m[2])]);
    return out;
  }

  // area: { xMin, xMax, yMin, yMax }（mm）。範囲外があれば最初の1件を返し、なければnull。
  function check(code, area) {
    if (!area) return null;
    let unit = 1, absolute = true, motion = null;
    let mx = 0, my = 0, ox = 0, oy = 0;
    const lines = String(code || "").replace(/\r\n?/g, "\n").split("\n");
    for (let i = 0; i < lines.length; i++) {
      const w = words(lines[i]);
      if (!w.length) continue;
      const g = w.filter(([k]) => k === "G").map(([, v]) => v);
      const val = key => { const hit = w.find(([k]) => k === key); return hit ? hit[1] : undefined; };
      const x = val("X"), y = val("Y");
      if (g.includes(20)) unit = 25.4;
      if (g.includes(21)) unit = 1;
      if (g.includes(90)) absolute = true;
      if (g.includes(91)) absolute = false;
      if (g.includes(92) || (g.includes(10) && val("L") === 20)) {
        if (x !== undefined) ox = mx - x * unit;
        if (y !== undefined) oy = my - y * unit;
        continue;
      }
      if (g.includes(28)) { mx = 0; my = 0; continue; }
      if (g.includes(0)) motion = 0;
      if (g.includes(1)) motion = 1;
      if (motion === null || (x === undefined && y === undefined)) continue;
      if (w.some(([k]) => k === "M") && !g.length) continue;
      if (x !== undefined) mx = absolute ? x * unit + ox : mx + x * unit;
      if (y !== undefined) my = absolute ? y * unit + oy : my + y * unit;
      if (mx < area.xMin - EPS || mx > area.xMax + EPS || my < area.yMin - EPS || my > area.yMax + EPS) {
        return { line: i + 1, text: lines[i].trim(), x: mx, y: my };
      }
    }
    return null;
  }

  function message(hit, area) {
    const f = n => Number(n.toFixed(3)).toString();
    return `${hit.line}行目が可動範囲外です（X ${f(hit.x)} / Y ${f(hit.y)}、範囲 X ${f(area.xMin)}〜${f(area.xMax)} / Y ${f(area.yMin)}〜${f(area.yMax)} mm）: ${hit.text}`;
  }

  const api = { check, message };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.PlotterFlowWorkArea = api;
})(typeof window !== "undefined" ? window : globalThis);
