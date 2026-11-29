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

// ダイレクトティーチング: 模擬シリアルが @PF1 STATE に「手で円を描いた」動きを返す。
// 録画 → 停止 → 間引き・G-code化 → エディタ（XY）・ペン表への保存までを確認する。実機には送らない。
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
const cardHidden = `document.querySelector('#rthetaTeachCard').hidden`;

// 1. 通常表示・Rθ以外のプロファイルでは出ない。
if (!(await evaluate(cardHidden))) fail("hidden in normal mode", false);
await evaluate(`(() => { const toggle = document.querySelector('#developmentModeToggle'); toggle.checked = true; toggle.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
if (!(await evaluate(cardHidden))) fail("hidden for non-arm profile", false);
await evaluate(`applyControllerProfile('${PROFILE}')`);
if (await evaluate(cardHidden)) fail("visible for the XL330 arm", true);

// 2. 模擬シリアル: M18 は ok、@PF1 STATE は円（中心 R100・θ90、ペン下げ Z0）を1点ずつ返す。
await evaluate(`(() => {
  window.__writes = []; window.__step = 0; window.confirm = () => true;
  window.state.writer = { write: async bytes => {
    const text = new TextDecoder().decode(bytes).trim(); window.__writes.push(text);
    setTimeout(() => {
      if (text === '@PF1 STATE') {
        // 1点あたり約0.13 mm（手で動かしたときの細かい記録）。間引き0.5 mmで点が減る。
        const i = window.__step++, a = i / 400 * Math.PI * 2;
        const z = i < 3 ? 5 : 0;  // 最初の数点はペン上げ
        const r = 100 + 8 * Math.cos(a), theta = 90 + 5 * Math.sin(a);
        handleSerialLine('[STATE ROLE=LEADER R_UM=' + Math.round(r * 1000) + ' T_UDEG=' + Math.round(theta * 1e6) + ' Z_UM=' + Math.round(z * 1000) + ' PT=0 PR=0 PZ=0 TS_MS=0 TORQUE=0 FOUND=111]');
      }
      handleSerialLine('ok');
    }, 0);
  } };
  document.querySelector('#teachInterval').value = '20';
  return true;
})()`);
await evaluate(`(() => { document.querySelector('[data-tab="serial"]').click(); document.querySelector('#teachStart').click(); return true; })()`);
await delay(1500);
const live = await evaluate(`({ state: document.querySelector('#rthetaTeachState').textContent, live: document.querySelector('#teachLive').textContent, stopEnabled: !document.querySelector('#teachStop').disabled })`);
if (!/録画中/.test(live.state) || !/^R [\d.]+ mm/.test(live.live) || !live.stopEnabled) fail("recording", live);
await evaluate(`document.querySelector('#teachStop').click()`);
await delay(300);
const result = await evaluate(`({ writes: window.__writes.slice(0, 3), samples: teachState.samples.length, points: teachState.points.length, code: document.querySelector('#teachCode').value, result: document.querySelector('#teachResult').textContent, error: document.querySelector('#teachResult').classList.contains('error'), editorEnabled: !document.querySelector('#teachToEditor').disabled })`);
if (result.writes[0] !== "M18" || result.writes[1] !== "@PF1 STATE") fail("torque off first", result.writes);
if (result.samples < 20 || result.points < 10 || result.points >= result.samples || result.error || !result.editorEnabled) fail("recorded result", result);
const code = result.code.split("\n");
if (code[0] !== "G90" || code[1] !== "G0 Z5" || !/^G0 X108 Y90$/.test(code[2]) || !code.some(line => /^G1 X[\d.]+ Y[\d.]+ Z0$/.test(line)) || code.at(-1) !== "G0 Z5") fail("rtheta gcode", code.slice(0, 6));
if (shotDir) {
  const rect = await evaluate(`(() => { const card = document.querySelector('#rthetaTeachCard'); card.scrollIntoView(); const r = card.getBoundingClientRect(); return { x: r.x + window.scrollX, y: r.y + window.scrollY, width: r.width, height: r.height }; })()`);
  const image = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { ...rect, scale: 1 } });
  (await import("node:fs")).writeFileSync(`${shotDir}/rtheta-teach.png`, Buffer.from(image.data, "base64"));
}

// 3. XYのG-codeとしてエディタへ: 変換プレビューが通り、元のRθZに戻る（円の右端 R108・θ90 → XY(0,-108)）。
const editor = await evaluate(`(() => {
  window.state.writer = null;
  document.querySelector('#teachToEditor').click();
  renderRthetaPreview();
  return { name: document.querySelector('#gcodeName').value, code: document.querySelector('#gcodeEditor').value.split('\\n').slice(0, 3), status: document.querySelector('#rthetaPreviewStatus').textContent, error: document.querySelector('#rthetaPreviewStatus').classList.contains('error'), tab: document.querySelector('.tab.active').dataset.tab };
})()`);
if (!/^teach-\d{8}-\d{6}\.gcode$/.test(editor.name) || editor.code[2] !== "G0 X0 Y-108" || editor.error || !/変換OK/.test(editor.status) || editor.tab !== "gcode") fail("to editor", editor);

// 4. ペン表のキャッチへ保存（すべてG1のRθZ）。
const pen = await evaluate(`(() => {
  document.querySelector('#teachPenNumber').value = '3';
  document.querySelector('#teachToPickup').click();
  const saved = JSON.parse(localStorage.getItem('plotterflow.settings')).rthetaPens;
  return saved;
})()`);
const pen3 = pen.find(entry => entry.number === 3);
if (!pen3 || !pen3.pickup.startsWith("G90\nG0 Z5\nG0 X108 Y90\nG1 X") || pen3.pickup.split("\n").slice(3, -1).some(line => !line.startsWith("G1 "))) fail("pen pickup", pen);

// 5. 破棄すると空になる。
const discarded = await evaluate(`(() => { document.querySelector('#teachDiscard').click(); return { samples: teachState.samples.length, code: document.querySelector('#teachCode').value, state: document.querySelector('#rthetaTeachState').textContent }; })()`);
if (discarded.samples !== 0 || discarded.code !== "" || discarded.state !== "停止中") fail("discard", discarded);

console.log(JSON.stringify({ samples: result.samples, points: result.points, result: result.result, firstLines: code.slice(0, 6), editor, pen3: pen3.pickup.split("\n").slice(0, 5) }, null, 2));
socket.close();
