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

// RθZアーム（XL330）のジョグ表示と送信内容、リロードの無効化、ペン交換G-codeの保存、
// SD欄の本体名を確認する。実機には送らない（模擬シリアル）。
await send("Runtime.enable");
await send("Page.enable");
await send("Page.navigate", { url: appUrl });
await waitUntilReady();
await evaluate(`localStorage.clear()`);
await reload();

const PROFILE = "rp2350-touch-xl330-rtheta-arm";
const fail = (label, value) => { throw new Error(`${label}: ${JSON.stringify(value)}`); };
await evaluate(`(() => { const toggle = document.querySelector('#developmentModeToggle'); toggle.checked = true; toggle.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);

// 1. M5Stackのプロファイルでは従来どおり「M5Stack」。
const m5 = await evaluate(`(() => { applyControllerProfile('m5stack-drv8835-planar'); updateSerialDestinationUi(); return { mode: document.querySelector('#deviceOperationModeLabel').textContent, sd: document.querySelector('#sdDestinationOption').textContent }; })()`);
if (m5.mode !== "M5Stackの操作モード" || m5.sd !== "M5StackのSDカードへ保存") fail("m5stack labels", m5);

// 2. XL330 Rθアームでは本体名がWaveshareになり、ジョグはRθZ表示、リロードは押せない。
const ui = await evaluate(`(() => {
  applyControllerProfile('${PROFILE}'); updateSerialDestinationUi();
  const text = selector => document.querySelector(selector)?.textContent;
  return {
    mode: text('#deviceOperationModeLabel'), sd: text('#sdDestinationOption'), hint: text('#sdTransferHint'),
    title: text('#jogTitle'), rPlus: text('[data-jog-axis="X"][data-jog-sign="1"] small'), thetaPlus: text('[data-jog-axis="Y"][data-jog-sign="1"] small'),
    zHidden: document.querySelector('#stsZJogControls').hidden, zPlus: text('#zJogPlus'), zStep: document.querySelector('#zJogPlus').dataset.jogDegrees,
    reloadDisabled: document.querySelector('#reloadButton').disabled, preview: text('#jogCommandPreview')
  };
})()`);
if (ui.mode !== "Waveshare本体の操作モード" || ui.sd !== "Waveshare本体のSDカードへ保存" || !/GCODE RUN/.test(ui.hint)) fail("waveshare labels", ui);
if (!/RθZ/.test(ui.title) || ui.rPlus !== "R+" || ui.thetaPlus !== "θ+" || ui.zHidden || ui.zPlus !== "Z +1 mm" || ui.zStep !== "1" || !ui.reloadDisabled || !/R mm/.test(ui.preview)) fail("rtheta jog ui", ui);

// 3. ジョグは変換せず $J=G91 のR/θ/Zの相対移動として送る（模擬シリアル）。
const jogs = await evaluate(`(async () => {
  window.__writes = [];
  window.state.writer = { write: async bytes => { const text = new TextDecoder().decode(bytes); window.__writes.push(text.trim()); if (text.endsWith('\\n')) setTimeout(() => handleSerialLine('ok'), 0); } };
  // sendJog は送る前に画面の欄から移動量・速度を読み直すので、欄に入れる。
  document.querySelector('#jogStep').value = '1'; document.querySelector('#jogFeed').value = '500'; window.state.settings.jogAutoDisable = false;
  await sendJog('X', 1); await sendJog('Y', -1); await sendJog('Z', 1, 1);
  window.state.writer = null;
  return window.__writes;
})()`);
if (jogs.join("|") !== "$J=G91 G21 X1 F500|$J=G91 G21 Y-1 F500|$J=G91 G21 Z1 F500") fail("jog commands", jogs);

// 4. ペン交換G-codeを追加・編集すると設定に保存され、再読み込み後も残る。
const pens = await evaluate(`(() => {
  document.querySelector('[data-tab="settings"]').click();
  document.querySelector('#rthetaPenAdd').click(); document.querySelector('#rthetaPenAdd').click();
  const rows = document.querySelectorAll('#rthetaPenList .rtheta-pen');
  const pickup = rows[1].querySelector('[data-pen-field="pickup"]');
  pickup.value = 'G0 Z15\\nG0 X70 Y4\\nG1 Z5'; pickup.dispatchEvent(new Event('input', { bubbles: true }));
  const release = rows[1].querySelector('[data-pen-field="release"]');
  release.value = 'G0 X70 Y4 Z15\\nG1 Z8'; release.dispatchEvent(new Event('input', { bubbles: true }));
  return { rows: rows.length, saved: JSON.parse(localStorage.getItem('plotterflow.settings')).rthetaPens };
})()`);
if (pens.rows !== 2 || pens.saved.length !== 2 || pens.saved[1].number !== 2 || pens.saved[1].pickup !== "G0 Z15\nG0 X70 Y4\nG1 Z5" || pens.saved[1].release !== "G0 X70 Y4 Z15\nG1 Z8") fail("pen save", pens);
await reload();
const restored = await evaluate(`(() => { const rows = [...document.querySelectorAll('#rthetaPenList .rtheta-pen')]; return rows.map(row => ({ number: row.querySelector('[data-pen-field="number"]').value, pickup: row.querySelector('[data-pen-field="pickup"]').value })); })()`);
if (restored.length !== 2 || restored[1].number !== "2" || restored[1].pickup !== "G0 Z15\nG0 X70 Y4\nG1 Z5") fail("pen restore", restored);
const removed = await evaluate(`(() => { window.confirm = () => true; document.querySelectorAll('#rthetaPenList [data-pen-remove]')[0].click(); return JSON.parse(localStorage.getItem('plotterflow.settings')).rthetaPens.map(pen => pen.number); })()`);
if (removed.join(",") !== "2") fail("pen remove", removed);

// 5. 通常のGRBLプロファイルに戻すと、ジョグ表示とリロードが元に戻る。
const back = await evaluate(`(() => { applyControllerProfile('grbl-fluidnc'); return { title: document.querySelector('#jogTitle').textContent, reload: document.querySelector('#reloadButton').disabled, z: document.querySelector('#stsZJogControls').hidden, left: document.querySelector('[data-jog-axis="X"][data-jog-sign="1"] small').textContent }; })()`);
if (back.title !== "XYジョグ" || back.reload || !back.z || back.left !== "X←") fail("standard profile restore", back);

console.log(JSON.stringify({ m5, ui, jogs, pens: pens.saved, removed }, null, 2));
socket.close();
