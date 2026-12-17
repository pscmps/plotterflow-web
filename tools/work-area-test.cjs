// 可動範囲チェック（work-area.js）の単体テスト。node tools/work-area-test.cjs
const assert = require("node:assert/strict");
const { check, message } = require("../work-area.js");
const area = { xMin: -1, xMax: 88, yMin: -1, yMax: 52 };

assert.equal(check("G21\nG90\nG0 X0 Y0\nG1 X87 Y51\nG1 X88 Y52\nG0 Z1", area), null);
let hit = check("G90\nG1 X10 Y10\nG1 X88.5 Y10", area);
assert.equal(hit.line, 3);
assert.match(message(hit, area), /3行目が可動範囲外/);
assert.equal(check("G1 X10 Y-1.2", area).line, 1);
// 相対移動を積算する
assert.equal(check("G91\nG1 X50\nG1 X30\nG1 X9", area).line, 4);
// インチ
assert.equal(check("G20\nG90\nG1 X3", area), null);
assert.equal(check("G20\nG90\nG1 X3.5", area).line, 3);
// G92でワーク原点を付け替えると機械座標で見る
assert.equal(check("G1 X50\nG92 X0\nG1 X40", area).line, 3);
assert.equal(check("G1 X50\nG10 L20 P0 X0\nG1 X30", area), null);
// コメント・ペン命令・Zは無視、モーダルのG1
assert.equal(check("; X999\nG1 X5 (X999)\nY60\nM3 S1000", area).line, 3);
assert.equal(check("G0 Z1\nM281 U1400 D1000 T150\nG4 P0.2", area), null);
// G28は原点へ
assert.equal(check("G1 X80\nG28\nG91\nG1 X20", area), null);
console.log("work-area test passed");
