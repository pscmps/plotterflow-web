// RθZアームのダイレクトティーチング（開発中）。
// トルクOFFのアームを手で動かし、ファームの @PF1 STATE（R/θ/Z）を一定間隔で読んで記録する。
// ここは画面に依存しない処理だけを持つ: 受信行の解析、点の間引き、G-code化（RθZのまま／XYへ逆変換）。
(function (root) {
  "use strict";

  // XL330: [STATE ROLE=LEADER R_UM=100000 T_UDEG=90000000 Z_UM=0 ...]
  // STS3215: [RTHZ_STATE STAGE=... R_UM=100000 T_UDEG=90000000 Z_UM=0 ...]
  // → { r, theta, z }（mm・度・mm）
  function parseStateLine(text) {
    const match = String(text || "").match(/^\[(?:STATE ROLE=LEADER|RTHZ_STATE)\b[^\]]*?\bR_UM=(-?\d+) T_UDEG=(-?\d+) Z_UM=(-?\d+)\b/);
    if (!match) return null;
    return { r: Number(match[1]) / 1000, theta: Number(match[2]) / 1e6, z: Number(match[3]) / 1000 };
  }

  const fmt = value => {
    const text = (Math.round(value * 1000) / 1000).toFixed(3).replace(/\.?0+$/, "");
    return text === "-0" ? "0" : text;
  };

  // 前に残した点から、R・θの円弧長・Zのどれかが tolerance 以上動いたら残す。
  // ペンの上下（z <= penDownZ）が変わる点と、最後の点は必ず残す。
  function simplify(samples, options = {}) {
    const tolerance = Math.max(0.01, Number(options.toleranceMm ?? 0.5));
    const penDownZ = Number(options.penDownZ ?? 2);
    const points = (samples || []).filter(p => [p.r, p.theta, p.z].every(Number.isFinite))
      .map(p => ({ r: p.r, theta: p.theta, z: p.z, down: p.z <= penDownZ }));
    if (points.length <= 2) return points;
    const kept = [points[0]];
    for (let i = 1; i < points.length - 1; i++) {
      const last = kept[kept.length - 1], point = points[i];
      const arc = Math.abs(point.theta - last.theta) * Math.max(point.r, last.r) * Math.PI / 180;
      if (point.down !== last.down || Math.abs(point.r - last.r) >= tolerance || arc >= tolerance || Math.abs(point.z - last.z) >= tolerance) kept.push(point);
    }
    kept.push(points[points.length - 1]);
    return kept;
  }

  // 可動範囲の外にある点の数（limits は { r:[min,max], theta:[..], z:[..] }）。
  function countOutside(points, limits) {
    if (!limits) return 0;
    const inside = (v, range) => v >= range[0] - 1e-9 && v <= range[1] + 1e-9;
    return points.filter(p => !(inside(p.r, limits.r) && inside(p.theta, limits.theta) && inside(p.z, limits.z))).length;
  }

  // 点列をG-codeにする。axes(p) が {a, b} を返す（RθZなら R/θ、XYなら X/Y）。
  // mode "drawing": ペンが下がっている区間はG1、それ以外はG0。
  // mode "motion": 最初の接近だけG0で、あとはすべてG1（ペン交換など、ゆっくり確実に動かす用途）。
  // 開始時は安全な高さ（safeZ）まで上げてから水平に移動し、最後も safeZ へ上げる。
  function toGcode(points, axes, options = {}) {
    const mode = options.mode === "motion" ? "motion" : "drawing";
    const safeZ = Number(options.safeZ ?? 5);
    const lines = ["G90"];
    if (!points.length) return lines;
    const xy = p => { const v = axes(p); return `X${fmt(v.a)} Y${fmt(v.b)}`; };
    const first = points[0];
    lines.push(`G0 Z${fmt(Math.max(safeZ, first.z))}`, `G0 ${xy(first)}`);
    if (first.z < safeZ) lines.push(`${mode === "motion" || first.down ? "G1" : "G0"} Z${fmt(first.z)}`);
    for (let i = 1; i < points.length; i++) {
      const point = points[i], previous = points[i - 1];
      const code = mode === "motion" || (point.down && previous.down) ? "G1" : "G0";
      lines.push(`${code} ${xy(point)} Z${fmt(point.z)}`);
    }
    if (points[points.length - 1].z < safeZ) lines.push(`G0 Z${fmt(safeZ)}`);
    return lines;
  }

  // RθZのまま（ファームの直接入力: X=R mm / Y=θ deg / Z=Z mm）。
  function toRthetaGcode(points, options) {
    return toGcode(points, p => ({ a: p.r, b: p.theta }), options);
  }

  // XYへ逆変換（PlotterFlowのエディタ・プレビュー・SD保存と同じ流れで使える）。
  // poseToXy は rtheta-arm.js のもの、tcp はペン先オフセット。
  function toXyGcode(points, poseToXy, tcp, options) {
    return toGcode(points, p => { const v = poseToXy(tcp, p.r, p.theta); return { a: v.x, b: v.y }; }, options);
  }

  const api = { parseStateLine, simplify, countOutside, toRthetaGcode, toXyGcode };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.PlotterFlowRthetaTeach = api;
})(typeof window !== "undefined" ? window : globalThis);
