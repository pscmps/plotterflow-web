const base = process.env.PLOTTERFLOW_CDP_BASE || "http://127.0.0.1:9333";
const appUrl = process.argv[2] || "http://127.0.0.1:8765/";
const target = await (await fetch(`${base}/json/new?about:blank`, { method: "PUT" })).json();
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener("open", resolve, { once: true });
  socket.addEventListener("error", reject, { once: true });
});

let sequence = 0;
const pending = new Map();
socket.addEventListener("message", event => {
  const message = JSON.parse(event.data);
  if (!message.id || !pending.has(message.id)) return;
  const callbacks = pending.get(message.id);
  pending.delete(message.id);
  message.error ? callbacks.reject(new Error(message.error.message)) : callbacks.resolve(message.result);
});
function send(method, params = {}) {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
}
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
async function evaluate(expression) {
  for (let attempt = 0; attempt < 40; attempt++) {
    try {
      const response = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
      if (response.exceptionDetails) throw new Error(response.exceptionDetails.exception?.description || response.exceptionDetails.text);
      return response.result.value;
    } catch (error) {
      if (!/execution context|Cannot find context/i.test(error.message) || attempt === 39) throw error;
      await delay(50);
    }
  }
}
async function waitUntilReady() {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await evaluate(`document.documentElement?.dataset.plotterflowReady==='true'`)) return;
    await delay(100);
  }
  throw new Error(`PlotterFlow did not become ready at ${appUrl}`);
}
async function reload() {
  await send("Page.reload", { ignoreCache: true });
  await delay(250);
  await waitUntilReady();
}

// Rθアーム変換後のG-codeとプレビュー（G-codeタブ、開発中のみ）。
// 第3引数にフォルダを渡すと、3つの表示の画像を保存する。
const shotDir = process.argv[3] || "";
await send("Runtime.enable");
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1400, height: 1000, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: appUrl });
await waitUntilReady();
await evaluate(`localStorage.clear()`);
await reload();

const PROFILE = "rp2350-touch-xl330-rtheta-arm";
const fail = (label, value) => { throw new Error(`${label}: ${JSON.stringify(value)}`); };
const square = "G90\nG0 X-10 Y-110 Z5\nG1 Z0\nG1 X10 Y-110\nG1 X10 Y-90\nG1 X-10 Y-90\nG1 X-10 Y-110\nG0 Z5\nG0 X0 Y-100 Z5";
const cardState = `(() => { const card = document.querySelector('#rthetaPreviewCard'); return { hidden: card.hidden || getComputedStyle(card).display === 'none', status: document.querySelector('#rthetaPreviewStatus').textContent, error: document.querySelector('#rthetaPreviewStatus').classList.contains('error'), code: document.querySelector('#rthetaPreviewCode').value, polylines: document.querySelectorAll('#rthetaPreviewSvg polyline').length, polygon: document.querySelectorAll('#rthetaPreviewSvg polygon').length, viewBox: document.querySelector('#rthetaPreviewSvg').getAttribute('viewBox') }; })()`;
const setEditor = code => evaluate(`(() => { document.querySelector('[data-tab="gcode"]').click(); const editor = document.querySelector('#gcodeEditor'); editor.value = ${JSON.stringify(code)}; editor.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);

// 1. 通常表示では出ない。
await setEditor(square); await delay(400);
if (!(await evaluate(cardState)).hidden) fail("hidden in normal mode", false);

// 2. 開発中オンでも、Rθアーム以外のプロファイルでは出ない。
await evaluate(`(() => { const toggle = document.querySelector('#developmentModeToggle'); toggle.checked = true; toggle.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
await delay(400);
if (!(await evaluate(cardState)).hidden) fail("hidden for non-arm profile", false);

// 3. XL330 Rθアームを選ぶと、変換後のG-codeと図が出る。
await evaluate(`(() => { applyControllerProfile('${PROFILE}'); window.state.settings.rthetaArmStartTool = 1; renderRthetaPreview(); return true; })()`);
await setEditor(square); await delay(400);
const shown = await evaluate(cardState);
if (shown.hidden || shown.error || !/変換OK/.test(shown.status)) fail("arm preview", shown);
const lines = shown.code.split("\n");
if (lines[0] !== "G90" || lines[1] !== "G0 X110.454 Y95.194 Z5" || lines.length !== 85) fail("converted code", lines.slice(0, 4).concat([String(lines.length)]));
if (!shown.polylines || shown.polygon !== 1) fail("preview svg", shown);

const shots = {};
for (const view of ["top", "fit", "joint"]) {
  const result = await evaluate(`(() => { document.querySelector('[data-rtheta-view="${view}"]').click(); const card = document.querySelector('#rthetaPreviewCard'); card.scrollIntoView(); const r = card.getBoundingClientRect(); return { viewBox: document.querySelector('#rthetaPreviewSvg').getAttribute('viewBox'), active: document.querySelector('[data-rtheta-view="${view}"]').classList.contains('active'), rect: { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height } }; })()`);
  if (!result.active || !result.viewBox) fail(`view ${view}`, result);
  shots[view] = result.viewBox;
  if (shotDir) {
    const image = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { ...result.rect, scale: 1 } });
    const fs = await import("node:fs");
    fs.writeFileSync(`${shotDir}/rtheta-preview-${view}.png`, Buffer.from(image.data, "base64"));
  }
}
if (shots.top === shots.fit) fail("fit view must zoom", shots);

// 3b. プロファイルでキャンバスが 100×60 mm になり、キャンバス全体に描いた非対称の「F」が
//     届く範囲に収まり、上から見て鏡像にならない（縦棒が左、横棒が右へ伸びる。上辺が旋回中心側）。
const canvas = await evaluate(`({ width: document.querySelector('#drawingWidth').value, height: document.querySelector('#drawingHeight').value, preset: document.querySelector('#drawingCanvasPreset').value, s: (({ offsetX, offsetY, yFlip, scale }) => ({ offsetX, offsetY, yFlip, scale }))(window.state.settings) })`);
if (canvas.width !== "100" || canvas.height !== "60" || canvas.preset !== "100x60" || canvas.s.offsetX !== -50 || canvas.s.offsetY !== -125 || canvas.s.yFlip !== true) fail("arm canvas", canvas);
const letterF = await evaluate(`(() => {
  // キャンバス座標（mm、Yは下向き）。縦棒 x=0、上の横棒 y=0、中の横棒 y=30。四隅いっぱいまで使う。
  window.PlotterFlow.generateFromPaths([[{x:0,y:60},{x:0,y:0},{x:100,y:0}], [{x:0,y:30},{x:60,y:30}]], 'f.json');
  const code = document.querySelector('#gcodeEditor').value;
  const pts = code.split('\\n').map(l => l.match(/^G1 X(-?[\\d.]+) Y(-?[\\d.]+)/)).filter(Boolean).map(m => ({ x: +m[1], y: +m[2] }));
  renderRthetaPreview();
  return { pts, status: document.querySelector('#rthetaPreviewStatus').textContent, error: document.querySelector('#rthetaPreviewStatus').classList.contains('error') };
})()`);
const xs = letterF.pts.map(p => p.x), ys = letterF.pts.map(p => p.y);
if (letterF.error || Math.min(...xs) < -50.01 || Math.max(...xs) > 50.01 || Math.min(...ys) < -125.01 || Math.max(...ys) > -64.99) fail("F inside reach", { status: letterF.status, xs: [Math.min(...xs), Math.max(...xs)], ys: [Math.min(...ys), Math.max(...ys)] });
// 上の横棒（キャンバス y=0）は旋回中心側 = 機械Y最大（−65）。中の横棒は x=−50〜10 で Y=−95。
const topBar = letterF.pts.filter(p => Math.abs(p.y + 65) < 0.01), midBar = letterF.pts.filter(p => Math.abs(p.y + 95) < 0.01);
if (!topBar.some(p => Math.abs(p.x - 50) < 0.01) || !midBar.some(p => Math.abs(p.x - 10) < 0.01)) fail("F orientation", letterF.pts);
if (shotDir) {
  const rect = await evaluate(`(() => { document.querySelector('[data-rtheta-view="top"]').click(); const card = document.querySelector('#rthetaPreviewCard'); card.scrollIntoView(); const r = card.getBoundingClientRect(); return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height }; })()`);
  const image = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { ...rect, scale: 1 } });
  (await import("node:fs")).writeFileSync(`${shotDir}/rtheta-preview-canvas-f.png`, Buffer.from(image.data, "base64"));
}

// 4. 可動範囲の外は、エラー表示になって図とコードが空になる。
await setEditor("G90\nG0 X0 Y-300 Z5"); await delay(400);
const bad = await evaluate(cardState);
if (!bad.error || bad.code !== "" || !/可動範囲の外/.test(bad.status)) fail("out of range", bad);

// 5. 開発中をオフにすると消える。
await evaluate(`(() => { window.confirm = () => true; const toggle = document.querySelector('#developmentModeToggle'); toggle.checked = false; toggle.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
await delay(400);
if (!(await evaluate(cardState)).hidden) fail("hidden after development mode off", false);

console.log(JSON.stringify({ status: shown.status, lines: lines.length, views: shots }, null, 2));
socket.close();
