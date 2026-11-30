// ダイレクトティーチング（rtheta-teach.js）の単体テスト。node tools/rtheta-teach-test.cjs
const assert = require("node:assert/strict");
const teach = require("../rtheta-teach.js");
const arm = require("../rtheta-arm.js");

// 1. STATE行の解析（R_UM / T_UDEG / Z_UM）。
assert.deepEqual(teach.parseStateLine("[STATE ROLE=LEADER R_UM=100000 T_UDEG=90000000 Z_UM=-1500 PT=1 PR=2 PZ=3 TS_MS=9 TORQUE=0 FOUND=111]"), { r: 100, theta: 90, z: -1.5 });
// STS3215ファームの @PF1 STATE（2行のうち1行目）。
assert.deepEqual(teach.parseStateLine("[RTHZ_STATE STAGE=RTHZ_READY MODE=CALIBRATION ARMED=0 MODAL=G90 IDS=2/1/3 PT=57 PR=4579 PZ=481 R_UM=99993 T_UDEG=90000000 Z_UM=9998 ENABLED=1 MOVING=0 TS_MS=7780 CLOCK=MCU_UPTIME]"), { r: 99.993, theta: 90, z: 9.998 });
assert.equal(teach.parseStateLine("[RTHZ_CAL PRECHECK=1 ROLES=1]"), null);
assert.equal(teach.parseStateLine("ok"), null);
assert.equal(teach.parseStateLine("error:leader_torque_must_be_off"), null);

// 2. 間引き: 0.5 mm未満の揺れは捨て、ペンの上下が変わる点と最後の点は残す。
const samples = [
  { r: 100, theta: 90, z: 5 },
  { r: 100.1, theta: 90, z: 5 },      // 揺れ（捨てる）
  { r: 100.1, theta: 90, z: 0 },      // ペンが下がる（残す）
  { r: 100.2, theta: 90.05, z: 0 },   // 揺れ（捨てる）
  { r: 101, theta: 90, z: 0 },        // 1 mm動いた（残す）
  { r: 101, theta: 91, z: 0 },        // θ1° = 約1.76 mm（残す）
  { r: 101.1, theta: 91, z: 0 }       // 最後（残す）
];
const points = teach.simplify(samples, { toleranceMm: 0.5, penDownZ: 2 });
assert.deepEqual(points.map(p => [p.r, p.theta, p.z, p.down]), [
  [100, 90, 5, false], [100.1, 90, 0, true], [101, 90, 0, true], [101, 91, 0, true], [101.1, 91, 0, true]
]);

// 3. RθZのG-code（描画モード）: 安全な高さ→水平移動→ペンを下げる→G1で描く→最後に上げる。
assert.deepEqual(teach.toRthetaGcode(points, { safeZ: 5 }), [
  "G90", "G0 Z5", "G0 X100 Y90",
  "G0 X100.1 Y90 Z0", "G1 X101 Y90 Z0", "G1 X101 Y91 Z0", "G1 X101.1 Y91 Z0", "G0 Z5"
]);
// 開始点が安全な高さより下なら、真上から下ろす行が入る。
assert.deepEqual(teach.toRthetaGcode([{ r: 100, theta: 90, z: 0, down: true }, { r: 101, theta: 90, z: 0, down: true }], { safeZ: 5 }).slice(0, 4),
  ["G90", "G0 Z5", "G0 X100 Y90", "G1 Z0"]);
// 動作モード（ペン交換向け）: 最初の接近以外はすべてG1。
const motion = teach.toRthetaGcode(points, { safeZ: 5, mode: "motion" });
assert.ok(motion.slice(3, -1).every(line => line.startsWith("G1 ")), motion.join("|"));

// 4. 可動範囲の外の点を数える。
const limits = arm.XL330_FIXED_PEN_CONFIG.limits;
assert.equal(teach.countOutside(points, limits), 0);
assert.equal(teach.countOutside([{ r: 150, theta: 90, z: 0 }, { r: 100, theta: 90, z: 30 }], limits), 2);

// 5. XYへ逆変換したG-codeを、送信時の変換（XY→RθZ）にかけると元のR/θ/Zへ戻る。
const tcp = { radial: 0, lateral: 0 };
const xy = teach.toXyGcode(points, arm.poseToXy, tcp, { safeZ: 5 });
assert.equal(xy[2], "G0 X0 Y-100");
const back = arm.convertProgram(xy.join("\n"), arm.XL330_FIXED_PEN_CONFIG, { startTool: 1 });
const finalDraw = back.sendLines.filter(line => line.startsWith("G1 X")).at(-1);
const value = letter => Number(finalDraw.match(new RegExp(letter + "(-?[\\d.]+)"))[1]);
assert.ok(Math.abs(value("X") - 101.1) < 0.01 && Math.abs(value("Y") - 91) < 0.01, finalDraw);

console.log("rtheta-teach-test passed");
