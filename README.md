# PlotterFlow

> 自作ペンプロッタらっくん6Sの仕様に合わせているため、普通のペンプロッタでは使用しづらい部分がある可能性があります。ご了承ください。

SVG、手書き線、図形、テキスト、スタンプを同じキャンバスへ配置し、GRBLやFluidNC向けG-codeへ変換・保存・送信するペンプロッタ用レイアウト編集Webアプリです。サーバー処理やビルドは不要です。

ユーザーが読み込んだSVGも `svgObject` として扱い、スタンプと同じキャンバスで移動・拡大縮小・回転・反転・複製・レイヤ順変更ができます。

## 起動

Web Serialはセキュアコンテキストが必要です。ChromeまたはEdgeで、HTTPS配信かlocalhostを使用してください。

```powershell
python -m http.server 8000
```

ブラウザで `http://localhost:8000` を開きます。GitHub Pagesや一般的な静的ホスティングにもそのまま配置できます。

## 基本操作

1. 「編集」でSVG、手書き線、図形、テキスト、スタンプを配置する
2. オブジェクトを選択し、移動・複製・レイヤ順・サイズ・回転・反転を調整する
3. 「G-code生成」でキャンバス全体を変換する
4. 「G-code」でプレビューを確認して保存する
5. 「Serial」で接続し、1行ごとの `ok` 応答を待ちながら送信する

G-codeタブでは生成結果のプレビューと編集を行い、`.gcode`、`.nc`、`.tap` ファイルも直接読み込めます。

G-codeの送信操作はSerialタブのXYジョグより上に配置しています。G-codeタブから送信するとSerialタブへ切り替わり、送信対象の描画・空走軌跡まで自動スクロールするため、実機の動きと画面上の軌跡を見比べられます。

設定の「リロード動作 G-code」は用紙送り用の動作を初期値にしています。Serialの「リロード」ボタンと、ジョブ選択の「リロード動作（設定）」はこの共通設定を実行します。描画・空走Feedrateの初期値はともに `500 mm/min` です。

保存済みG-codeは「ジョブ実行」で回数、前後Delay、前後コマンド、全体ループを設定して連続実行できます。

SerialタブにはXYジョグパッドがあります。移動量を `0.1 / 1 / 10 / 50 mm`、速度をmm/minで指定し、矢印を1回タップするごとにGRBL/FluidNC系の相対ジョグコマンド `$J=G91 G21 ...` を送信します。中央のSTOPはリアルタイム・ジョグキャンセル `0x85` を送信します。誤操作防止のためG-code送信中はジョグ移動できません。

設定の`XL330 ID1 単体安全テスト（開発中）`は、`dynamixel-pio-xl330-m077-t-rp2040`のPico SDK Cファーム`0.4.0-safe-test`向けです。初期化は`SCAN 1`、X左右は`TESTJOG`へ変換され、回転量とProfile Velocity raw値を指定します。Y方向、通常G-code、M17、ペン指令は無効のままです。初期値は1/16回転・raw 20、1操作は最大2回転で、ファームは毎回最後にTorqueをOFFにします。

PCではXYジョグの「矢印キー」トグルをONにすると、Serialタブ表示中だけ上下左右キーから同じジョグコマンドを送信できます。入力欄や選択欄の操作中とキー長押しによる自動リピートはジョグしません。ページを開いた直後は安全のためOFFです。

接続中は750msごとにGRBL/FluidNC系コントローラーへ `?` を送り、現在のワーク座標X/Yとコントローラー状態を表示します。`WPos` を優先し、`MPos` と `WCO` のみ返る構成では差分からワーク座標を算出します。「XYを0セット」は `G10 L20 P0 X0 Y0` を送り、機械座標を変更せず現在位置を選択中のワーク座標の原点に設定します。

## 編集キャンバス

初期キャンバスは30 × 30 mmです。プリセットまたは幅・高さ入力で変更できます。座標はキャンバス左上を `(0, 0)` とするmm単位で、そのままG-code座標になります。従来のSVG変換とお絵描きは「編集」タブへ統合されています。

- ペン: Pointer Events対応。マウス、タッチ、Apple Pencil、スタイラスで自由線を描画
- 四角、丸、星: ドラッグで作成。星は3〜24頂点
- テキスト: Noto Sans JPで日本語をアウトライン化。横書き・縦書き、ドラッグ移動、ピンチ拡大縮小
- 選択: 近くのオブジェクトを選択し、ドラッグで移動
- 線の属性: 選択したオブジェクトを実線・破線・点線へ変更し、線部分の長さと空白間隔をmm単位で指定
- 消しゴム: 指やペンで触れた範囲だけを部分消去。直径をmm単位で変更可能
- Undo / Redo: ボタン、`Ctrl+Z`、`Ctrl+Y`（macOS/iPadの外部キーボードではCommandにも対応）
- 自由線: 描画終了時にRamer-Douglas-Peucker法で自動単純化

最後に編集した内容はlocalStorageへ自動保存されます。「保存 / 上書き」でブラウザ内ライブラリにも登録できます。

`.plotter.json` の読み込み・ダウンロード、Inkscapeで編集できるSVGのダウンロード、既存設定を使用したGRBLやFluidNC向けG-codeの直接生成に対応しています。

部分消去された図形は、残った線ごとに自由線オブジェクトへ分割されます。G-codeでは分割区間の間にペンアップと空走が入るため、消した範囲には線を描きません。

### SVGオブジェクト

「SVGを読み込んで配置」またはSVGテキスト貼り付けから、ユーザーSVGをキャンバス中央へ追加できます。内部では `type: "svgObject"` として、サニタイズ済みSVG要素、viewBox、mmサイズ、位置、倍率、回転、反転を `.plotter.json` に保存します。ノード・ベジェ・パス結合などの内部編集と部分消去は行わず、ひとつの素材として操作します。`text` と画像要素は取り込まないため、文字は事前にパス化してください。

選択したオブジェクトは種類を問わず複製・最前面・最背面・削除ができます。テキストとSVG素材はピンチで拡大縮小でき、SVG素材は選択枠のつまみまたはプロパティから回転できます。

選択ツールでオブジェクトを選ぶと、種類を問わず編集ツール欄へ中心X/Y、幅、高さ、回転角度を表示します。幅と高さは縦横比を保って変更され、自由線・四角・円・星にも回転を適用できます。テキストとSVG素材は「詳細」から従来の専用プロパティも開けます。

同じ欄の「線の属性」では実線・破線・点線を選べます。破線と点線は線部分の長さと間隔をmm単位で指定でき、編集画面とSVGダウンロードへ反映されます。G-code生成時は線部分ごとにパスを分割し、空白部分をペンアップで移動するため、実機でも途切れた線として描画します。「折れ目のところで必ず点を打つ」を有効にすると、進行方向が30°以上変わる角へ0.3 mm以下の短い描画区間を追加します。円弧の細かなサンプリング点は折れ目として扱いません。従来の保存データに線属性がない場合は実線、折れ目の点はOFFとして読み込みます。

### スタンプ

編集タブの「スタンプを追加」から、キャラクター・吹き出し・効果・定型線画を配置できます。スタンプはSVG本体ではなく、`stampId`、位置、倍率、回転、左右・上下反転とオブジェクト配列内のレイヤ順を `.plotter.json` に保存します。ドラッグ移動、ピンチ拡大縮小、選択枠上の回転つまみ、右クリック／長押し／プロパティボタンからの変形・削除・最前面／最背面移動に対応しています。

素材一覧は [`assets/stamps/catalog.json`](assets/stamps/catalog.json) で管理します。SVGファイルを `assets/stamps/` 以下へ追加し、ID・カテゴリ・パス・初期mmサイズをカタログへ登録すると一覧に表示されます。素材は `path`、`line`、`polyline`、`polygon`、`rect`、`circle`、`ellipse` の線画で作成し、文字は事前にパス化してください。素材はローカル配信され、表示・SVG出力・G-code生成時に読み込まれます。

テキストは入力後にキャンバス中央へ追加されます。選択すると「文字プロパティ」ボタンが表示され、PCでは右クリック、スマホでは長押しでも編集画面を開けます。フォントサイズ、文字間隔、行間、方向、回転角度を変更できます。保存データには文字列と設定を保持し、表示・SVG・G-code生成時に輪郭パスを再生成します。`renderMode: "outline"` を持つため、将来シングルライン方式を追加できます。

JSONは次の形式です。

```json
{
  "version": 1,
  "canvas": { "widthMm": 100, "heightMm": 100 },
  "objects": [
    { "type": "freehand", "points": [[10, 10], [15, 12], [20, 20]] },
    { "type": "rect", "x": 30, "y": 30, "width": 20, "height": 10, "lineStyle": "dashed", "lineLengthMm": 2, "lineGapMm": 1, "forceCornerDots": true },
    { "type": "text", "text": "展示会", "x": 50, "y": 50, "fontSize": 8, "letterSpacing": 0, "lineHeight": 1.2, "writingMode": "horizontal", "rotation": 0, "renderMode": "outline" },
    { "type": "stamp", "stampId": "mekatororo_face", "x": 70, "y": 65, "scale": 1.2, "rotation": 15, "flipX": false, "flipY": false },
    { "type": "svgObject", "name": "logo.svg", "x": 50, "y": 40, "scale": 1, "rotation": 0, "flipX": false, "flipY": false, "widthMm": 30, "heightMm": 20, "viewBox": { "x": 0, "y": 0, "width": 300, "height": 200 }, "markup": "...", "presentation": { "fill": "none", "stroke": "#000" } }
  ]
}
```

## Delayと最適化

- `safe`: ペンアップ後に必要時間をすべて待ってから空走します。
- `overlap_up`: 空走時間をペンアップ待ち時間へ充当し、不足分だけ待ちます（推奨）。
- `overlap_down`: 開始点の手前でペンダウンを開始します。機構によっては線を引きずるため実験モードです。
- `off`: 移動時間を考慮せず設定Delayを適用します。

アップDelayは固定、移動距離しきい値、距離比例から選択できます。Delayが0のとき `G4` は出力しません。

## 対応SVG

`path`, `line`, `polyline`, `polygon`, `rect`, `circle`, `ellipse` とブラウザが解釈できる `transform` に対応します。曲線は `getTotalLength()` と `getPointAtLength()` で直線列へ変換します。

設定タブの「Y軸反転」は実機の描画方向を補正します。編集キャンバスから生成した全オブジェクトへ、scale・offset X/Yとともに適用されます。

アップロードSVGのCSS、クリッピング、マスク、`text` 要素、ストローク幅、塗りつぶし領域のCAM化には対応していません。アップロードSVG内の文字はInkscapeでパスへ変換してください。編集タブのテキスト機能は別途アウトライン変換に対応しています。

## データ保存

設定、G-codeライブラリ、ジョブ設定はブラウザのlocalStorageへ保存します。ブラウザデータを消去すると削除されるため、重要なG-codeはダウンロードしてください。

### 実機向け反転と引きずり対策

Y軸反転をONにした場合、G-code座標には実機向けの反転を適用し、G-codeプレビューは編集キャンバスと同じ向きに戻して表示します。

`移動前リフト待ち`は、`overlap_up`でも空走前に必ず待つ最低クリアランス時間です。初期値は0.1秒です。残りのアップ待ち時間だけを空走時間と重ね、移動開始直後の引きずりを防ぎます。

## ライセンスと依存関係

- PlotterFlow本体: MIT License。詳細は [`LICENSE`](LICENSE) を参照
- [opentype.js](https://github.com/opentypejs/opentype.js) 2.0.0: MIT License。`vendor/opentypejs/` に同梱
- [three.js](https://threejs.org/): MIT License。`vendor/three/` に同梱
- Noto Sans JP: SIL Open Font License 1.1。`vendor/noto-sans-jp/` にフォントとライセンスを同梱

上記はすべてローカル配信され、実行時にCDNや外部APIへアクセスしません。SVG解析、保存、Serial通信はブラウザ標準APIを利用しています。

## コントローラープロファイルと開発中モード

通常表示では、GRBL / FluidNC、STS3215 XYZ直結、カスタムの各プロファイルだけを表示します。試作中のXL330、TMC2209、DRV8835、M5Stack向けプロファイルを使用するときは、設定タブで「開発中機能を表示」を有効にしてください。開発中モードでは、対象プロファイルに付随する試験用Jog、SD管理、位置センサー／アーム校正などの専用操作も利用できます。

開発中モードの選択はブラウザの`localStorage`へ保存されます。以前の版で開発プロファイルを選択済みのブラウザは、更新後の初回起動時に開発中モードを自動的に有効化し、保存済み設定を維持します。開発中モードを明示的に無効化するとき、開発プロファイルを使用中なら確認後にGRBL / FluidNCへ切り替わります。保存済みG-codeやジョブセットは削除しません。

Serial接続中、G-code送信中、Jog中、SD転送・管理中は、表示と実行状態の食い違いを避けるため開発中モードを切り替えられません。先に処理を停止してSerialを切断してください。

プロファイルを切り替えると、Baudrate、G-codeヘッダ／フッタ、ペン命令、`ok`応答timeout、停止方式、初期化・切断コマンドが関連欄とSerialタブへ反映されます。反映後も個別の値を調整でき、`カスタム（値を維持）`へ切り替えると現在値を保ったまま手動設定できます。

GitHub Pagesは`main`ブランチのrepository rootを直接公開します。開発中の変更はbranchとPull Requestでsmoke testを通し、内容を確認してから`main`へmergeします。公開後はブラウザを再読込し、通常表示で試作機能が隠れることと、開発中モードで再表示できることを確認します。

### 色ごとのツール交換（開発中）

`開発中機能を表示`がオンのときだけ、設定の「変換」に`色ごとにツール交換（T<n> M6・開発中）`が表示されます。オンにすると、SVGの線色（strokeがなければfill）ごとに描画要素をまとめ、色が変わる所へ`T<n> M6 ; tool-color #rrggbb`、最後のペンアップ後に`T0 M6`を出力します。tool番号は色がSVGに最初に現れた順の1始まりです。G-codeプレビューはtoolの色で描画線を表示します。開発中モードをオフにすると、保存済みの設定がオンでも出力しません。

通常のGRBL / FluidNCは`T<n> M6`に対応せずエラーになるため、ツールチェンジャー対応の送り先専用です。確認は`node tools/tool-change-smoke.mjs`で行います（Chrome/EdgeのCDPを`9333`、アプリを`8765`で起動しておきます）。

### RP2040-GEEK STS3215 RθZアーム XY変換・ツール交換（開発中・実機未確認）

STS3215を3台使う差動RθZアーム（PlotterFlow firmware coreの`sts3215_rtheta_arm`ファームウェア）へ、PlotterFlowからUSB Serialだけで描画とツール交換を指令するためのプロファイルです。ファームウェアは変更しません。ファームウェアが受け付けるRθZ直接入力（`X=R mm / Y=θ deg / Z=Z mm`）へ、PlotterFlowが送信直前に変換します。

```text
SVG → XY G-code（エディタ・プレビューはXYのまま）
   → [送信時] rtheta-arm.js: XY→Rθ変換・直線の分割・T<n> M6の展開・範囲検査
   → G0/G1 X<R> Y<θ> Z<Z> → Web Serial → RθZファームウェア
```

- 座標はθ旋回中心が原点、θ=0°が+X、θ=90°が-Y、θは上から見て時計回りが正です。紙面の位置は`offset X / Y`で合わせます。
- 描画（`G1`）は紙面上で直線になるよう`drawStepMm`（初期1 mm）ごとに分けて変換します。空走（`G0`）は1回の関節移動で、直線にはなりません。
- `T<n> M6`はラック動作のRθZ行へ展開します。移送は「Z上昇→R→θ」の1軸ずつ、取得は「高さ合わせ→差し込み→持ち上げ→後退」、返却は「スロット上→降ろす→引き抜き→退避」です。`T`や`M6`はファームウェアへ送りません。
- 1行でも変換できない（可動範囲外、ツール未装着でのXY移動、`G91`など）場合は、行番号つきのエラーを出して何も送りません。
- 装着センサーはありません。装着中のツールはPlotterFlowが送信結果から追跡し、初回・停止・エラー・切断の後は「開始時のツール番号」を確認ダイアログで確かめてから送ります。
- 設定の「RθZアーム」欄で、開始時のツール番号とアーム設定（JSON: 可動範囲、`drawStepMm`、ラック動作の`rackFeed`、ツールごとのペン先オフセット`tcp`とラック座標`approach / pickup / release`）を編集します。「エディタのG-codeで変換を確認」で結果を確認でき、「変換後G-codeをダウンロード」で送信される内容を保存できます。
- 同梱の初期値は**仮値**で、実機・CADに基づきません。返却動作で実際にペンが外れるか、ラックや紙と干渉しないかは未確認です。
- ジョグと手入力のコマンドは変換されず、R/θ/Zの直接指令として送られます。ファームウェアは`F`を受け取りますが、現状は固定の補間速度で動きます。
- 2026-11-30からXL330と同じ機能に対応しました（ファームは`agent/sts3215-sd-teach`ブランチ、実機未確認）。
  - キャンバス: 選ぶと 420 × 210 mm、上辺中央が旋回中心（offset X −210 / Y −210、キャンバスの高さ基準のY反転）。届く範囲を薄い緑で表示します。
  - SD: 送り先「RP2040-GEEK本体のSDカードへ保存」（TFスロット）とSDカード管理。本体メニュー「SD GCODE RUN」で実行します。
  - ジョグ: ←→でR（mm）、↑↓でθ（°）、Zボタン±1 mm（`$J=G91`）。変換後G-code・Rθプレビュー・ペン表もXL330と同じです。
  - ダイレクトティーチング: STS3215はバックドライブが重いので、トルクを切らずにパワーアシスト（`@PF1 ASSIST ON LEASE_MS=1500`）で録画し、終わったら`@PF1 ASSIST OFF`で保持します。R・Zはファームで押す方向を実機で決めるまで動きません（θは確定済み）。

- 開発中機能を表示していてRθアームのプロファイルを選んでいるときは、G-codeタブに「Rθアーム変換後」の欄が出ます。実機へ送る変換後のG-code（コピー・ダウンロード可）と、その動きの図（上から見た全体・図形の拡大、横軸θ・縦軸Rの関節空間）を表示します。空走は関節移動なので、上から見ると曲線になります。

ホスト確認は`node tools/rtheta-arm-test.cjs`（変換の単体テスト）と`node tools/rtheta-arm-smoke.mjs`、`node tools/rtheta-preview-smoke.mjs`（ブラウザ。CDP `9333`、アプリ`8765`）で行います。ジョグ・ペン表は`node tools/rtheta-jog-pens-smoke.mjs`、ダイレクトティーチングは`node tools/rtheta-teach-test.cjs`（単体）と`node tools/rtheta-teach-smoke.mjs`（ブラウザ）です。

### RP2350-Touch-LCD-2 XL330 RθZアーム XY変換（開発中）

Waveshare RP2350-Touch-LCD-2とXL330-M288×3（ID1=Z、ID2=θ、ID3=R、各軸独立）のRθZアーム用です。変換は上と同じ`rtheta-arm.js`で、ペンは付けっぱなし（開始ツール1、ツール交換なし）として扱います。

- ジョグ: Serial画面のジョグは、←→でR（mm）、↑↓でθ（°）、Zボタンで±1 mmです。ファーム0.6.0以降の`$J=G91`（R/θ/Zの相対移動）で動き、ファームはR 60〜140 mm・θ 0〜180°・Z −5〜20 mmの外を拒否します。
- ペン交換のG-code: 設定の「RθZアーム」欄で、ペン番号ごとにキャッチ（つかむ）とリリース（離す）のG-codeを保存できます。今は保存だけで、送信や変換には使いません。
- SD欄の表示名は「Waveshare本体」です。リロード動作はこのプロファイルでは使いません。
- ダイレクトティーチング（Serial画面）: 「トルクOFFで録画開始」で全軸のトルクを切り、手で動かしたアームの姿勢を`@PF1 STATE`で一定間隔（初期50 ms）に読みます。停止すると、0.5 mm（初期値）未満の動きを間引いてG-codeにします。Zが「ペン下げとみなすZ」以下の区間はG1、それ以外はG0で、開始と終了は「安全な高さZ」まで上げます。出し先は、XYへ逆変換してエディタへ（送信・SD保存のときにいつもどおりRθZへ変換）、RθZのままダウンロード、ペン表のキャッチ／リリース（すべてG1）です。可動範囲の外の点があると件数を表示します。録画中はZが自重で下がることがあるので、アームを手で支えてください。

- ファームウェアは`rp2350_touch_xl330`の0.4.0以降（G-code受付付き）が必要です。サーボのDATAはGP22（ピンヘッダ25番）です。
- 最初に一度だけ、アームを基準姿勢に置いて`SCAN` → `CALZERO`を送ります。その姿勢がR100 mm・θ90°・Z0 mmになり、XY座標では(0, −100)です。
- 初期化で`SCAN` → `M17` → `G90`を送ります。`M17`は3軸をその場で保持し、位置制御ゲインをP1500 I300 D0に設定します。
- 描画中のXY移動は止まらずに続けて動き、空走・ペンの上げ下げで到達を確かめます。届かない場合は`error:move_not_reached`／`error:move_tracking`で止まります。
- アーム設定(JSON)を空にしておくと、このアーム用の既定値（R60〜140 mm、θ0〜180°、Z−5〜20 mm、ペン先オフセット0）を使います。範囲は控えめな仮値です。
- 20 mm角の四角を通しで送れることは確認済みです。描いた形の寸法精度は未確認です。

### MicroPython RP STEP/DIR（開発中・動作未確認）

「開発中」タブでMicroPython RP STEP/DIR XY（開発中・動作未確認）を選びます。汎用4層 v0.7 r2の4構成（Pico 2 W、RP2350-LCD-1.47-A、RP2350-Touch-LCD-2/-C、RP2350-PiZero）と、専用2層 v0.1 r2の3構成（Pico 2 W、LCD1.47-A、LCD2/-C）を選べます。新基板は「専用2層」を選んでください。既存の選択・初期値（汎用Pico 2 W）は勝手に変更しません。[r2更新・制限事項](docs/micropython-shield-r2.md)を確認してください。

単体ボードへ配線する場合だけ「自分でPIN設定をする」にチェックを入れます。Pico Blocksと同じPico / Pico W / Pico 2 / Pico 2 W / RP2040-GEEK / RP2350-GEEK / XIAO RP2040 / XIAO RP2350から選び、X_STEP・X_DIR・Y_STEP・Y_DIR・ENABLE・PEN_PWMを指定します。XIAOはD番号とGPIO番号を併記し、GEEKを含め外部に出ている端子だけを候補にしています。ATOM LiteはRP版対象外のため選択できません。固定基板と単体ボードの選択、およびボード別の自由配線をブラウザへ保存します。以前のボード選択だけから自由配線を自動で有効にはしません。

ピン変更に追従するSVG配線図と、永続保存する`board_config.py`は同じ設定から生成します。GPIO重複・範囲外の設定では転送できません。標準の「機能配線図」はPico Blocksの`wiring.js`を元にした機能接続図で、実物の端子順を示す図ではありません。電源は図の名前付き接続先で確認し、MCU・ドライバ・外部電源のGNDだけを共通にします。外部電源の＋同士をつないだり、サーボをGPIO/3V3から給電したりしないでください。シールドモードの信号配線は基板内部で固定です。

配線図の上にある「機能配線図 / 基板の端子位置」トグルで、必要なときだけ実端子位置を表示できます。Pico系・XIAOはPico Blocksの外形・端子配列を流用したUSBが上の表面図で、ピン変更に合わせて実端子から配線が出ます。Motor Shield v0.7はKiCadから照合したコネクタ側の裏面図で、J5/J6（モータ）、J7/J8（電源）、J9（PWMサーボ）の位置とピン番号を示します。表示選択は保存しますが、ファームウェア設定は変更しません。GEEKはコネクタ実物の向きが未照合のため実端子位置図を保留し、公式回路図への案内を表示します。外形は模式図・縮尺不同です。[表示の対象・出典・注意点](docs/micropython-wiring-views.md)も参照してください。

接続先もBIGTREETECH TMC2209 V1.2の長方形StepStickとして表示します。金色の放熱面（TOP）・右上のトリマ・左右16端子を描き、X/YのSTEP/DIR/共通ENだけでなく、VDD・VM・GND、モータ巻線、PWMサーボ・外部電源まで線をつなぎます。単体ボード例はUARTなし・MS1=MS2=GNDの1/8マイクロステップなので、`steps/mm`は機構に合わせて設定してください。シールド側のMS/UARTは基板内配線に従います。全電源OFFで実物の印字と照合し、電流調整・放熱を行ってください。図は横スクロールできます。

実装は`micropython-setup.js`（ピン候補・検証・Python設定生成・SVG）、`app.js`（設定保存・画面・転送）に分離しています。ホスト側確認は`node tools/micropython-setup-test.cjs`、`python tools/micropython-pio-test.py`で実行できます。公開バンドルのPIOはXをOUT、Yをside-setへ割り当て、非連番のSTEP GPIOでも同じ命令で出力する構成です。PWM・PIO波形・電圧・実機配線は未検証です。現状の試作は速度指令の厳密な反映、加減速、移動中の即時STOP、FIFO完了待ちが未完成なので、機械を接続した通常運転にはまだ使用しないでください。TMC UART設定、シリアルサーボ、LCD/SD操作もこのSTEP/DIR版には含みません。

初回だけ、次の手順でMicroPython本体を導入します。

1. 画面の「公式MicroPythonの取得ページを開く」から対象ボードの公式ページを開き、UF2ファイルを取得する。
2. ボードごとの案内に従い、BOOTSELまたはBOOTを押したままUSB接続してUF2ドライブを表示する。RP2350系は公式ページで指定されたArm版UF2を使う。
3. UF2を表示されたドライブへコピーし、ボードが再起動するまで待つ。
4. 通常のUSBシリアルとして再接続し、同じ画面の「Serial接続」を押す。

初回UF2のブラウザ自動書き込みはまだ行わず、公式UF2の取得とコピーは手動です。MicroPython本体が入った後は、「PlotterFlow MicroPythonファームウェアを永続保存」を押すだけで、PlotterFlowに同梱したmain.py、G-code parser、planner、PIO stepper、pen、protocol、update storeをWeb Serialのraw REPL経由で転送します。ボード選択に応じたboard_config.pyを先頭に保存し、各ファイルを一時名からリネームしてからmain.pyを最後に保存するため、Pico Blocksの「保存して実行」と同じく再起動後もファイルシステムに残る永続保存です。任意の.pyファイルを選ぶ方式ではありません。

PlotterFlow Motor ShieldのPico 2 W版は、X STEP/DIR=GP2/GP4（J1-4/J1-6）、Y STEP/DIR=GP3/GP5（J1-5/J1-7）、共通ENABLE=GP7（J1-10、active-low）、Z PWM=GP12（J1-16）です。LIMITはX=GP6（J1-9）、Y=GP8（J1-11）。r2では内部プルアップを有効化し、コマンド開始前にLOWを検査します。3ボタンはUP=GP9、DOWN=GP10、OK=GP11をプルアップ入力に初期化しますが、ボタン操作の割り当ては未実装です。TMC UARTのTX=GP0/RX=GP1、シリアルサーボDATA=GP13は後続backend用の予約値です。LCD2小型版は3ボタンを`None`にしてGPIOを触りません。

同じMotor ShieldのLCD-1.47-A（J2）、Touch-LCD-2/-C（J3）、RP2350-PiZero（J4）も、選択したボードのGPIO・物理端子へ切り替わります。LCD-1.47-AはX/Y=GP2/4・GP3/5、ENABLE=GP7、Z=GP9、DATA=GP28、Touch-LCD-2/-CはX/Y=GP2/4・GP3/5、ENABLE=GP7、Z=GP9、DATA=GP21、RP2350-PiZeroはX/Y=GP17/18・GP22/23、ENABLE=GP14、Z=GP12、DATA=GP9です。各画面の配線案内にはJ2/J3/J4の物理端子も表示します。LinuxのPi Zero（BCM版）はRP2350用MicroPythonとは別物なので候補に含めていません。LCD/Touch/PiZeroの初回UF2は公式製品ページで対応版を確認してから導入してください。

この機能はファームウェア・転送処理・PIO波形・モータ接続を含めて実機未確認です。まずはUSBシリアル接続、G-codeのG0/G1、G90/G91、M3/M5、M17/M18、G92を対象に確認します。公開ページから取得するため、転送バンドルのPythonソースはこのリポジトリにも含まれます。開発元の専用リポジトリは https://github.com/pscmps/plotterflow-micropython-rp です。

r2対応では入力処理の`inputs.py`を含む9ファイルを一括転送します。初期化はENABLE無効→STEP/DIR LOW→PIO初期化、PWMはPin出力LOW→duty=0です。最初のペン命令までPWMパルスを出しません。`M119`は`limits X:OPEN Y:OPEN`等と`ok`を返します。LIMIT作動中の`M17/G0/G1`は`error:limit_triggered`で拒否し、座標を進めずENABLEを無効化します。移動中の常時監視・即時停止・ホーミングはまだありません。電源投入からPython起動までの端子状態や実波形は、ソフトウェアテストでは保証できません。

### GRBL / FluidNC（標準）

従来互換の既定プロファイルです。

- Baudrate: 115200
- Header: `G21`, `G90`
- Pen: `M3 S1400` / `M3 S1000`
- `ok` timeout: 15秒
- Stop: feed hold `!`の後にペンアップ
- 初期化・切断コマンド: なし

### Pico 2 TMC2209 XY Planar（開発中）

[KiCad 10 one-axis planar stepper](https://github.com/pscmps/kicad-10-one-axis-planar-stepper) のPico 2 + TMC2209ファームウェアを、PlotterFlowのUSBシリアルからペンプロッタ相当として操作するためのプロファイルです。TMC2209はSTEP/DIRでX/Y相当の平面リニアステッパを駆動し、PlotterFlow側はGRBL/FluidNC互換に近いG-code、`ok`応答、`?`ステータス、`$J`ジョグを使います。

- Web Serial: 115200設定（USB CDC）
- G-code Header: `M17`, `G21`, `G90`, `G10 L20 P0 X0 Y0`
- Pen: `M3 S1400` / `M3 S1000`（M3互換。実際のペン、電磁石、外部アクチュエータ割り当てはPico側で扱う）
- Feed初期値: 描画 300 mm/min、空走 500 mm/min
- Jog初期値: 40 mm、2400 mm/min（10 mmの電気周期を4サイクル、約1秒）
- `ok` timeout: 30秒
- Stop: motion cancel `0x85`、250 ms待機、ペンアップ
- 初期化: `M17`, `G21`, `G90`
- 切断: `M18`
- Status: `?<Idle|WPos:...|MPos:...|WCO:...>`形式
- Jog: `$J=G91 G21 X... Y... F...`
- Job footer: `M122 P`でX/Yを簡易診断した後、`M18`でドライバを無効化します。
- Debug log: このプロファイルの選択中だけ、送信中に受信した`[MSG:PFDBG ...]`をSerialログへ表示します。他プロファイルと通常メッセージは従来どおり送信中に抑制します。既にこのプロファイルを保存済みの場合は、設定画面で一度選び直すと新しいFooterが反映されます。

プロファイルを選択し直すとSerialタブのJog移動量と速度も即時に更新されます。Pico平面モータでは初回捕捉試験用に`0.625 mm / 30 mm/min`を設定し、各Jog完了後に`M18`を自動送信して発熱を抑えます。初期化ボタンも`M18`、`G21`、`G90`のみを送り、移動前からドライバを有効にしません。

初期キャンバスと実機確認範囲は30×30 mmを推奨します。まずTMCの電流制限、コイル発熱、XYの向き、ワーク原点を確認し、0.1 mmジョグで短距離移動を確認してから描画ジョブを流してください。プロファイルのHeaderはジョブ送信ごとに現在位置を `G10 L20 P0 X0 Y0` でワーク原点にするため、送信前に機構を安全な原点位置へ置いてください。

XL330 PIOプロファイルはDYNAMIXELのExtended Position Control Modeとセッション原点を使います。一方、このPico 2 TMC2209 XY PlanarプロファイルはTMCのSTEP/DIR駆動とPico側の現在座標を前提にし、`M17`でドライバ有効化、`M18`で無効化、`M3 S...`はペン互換の状態コマンドとして扱います。

### Pico 2 DRV8835 XY Planar（開発中）

[KiCad 10 one-axis planar stepper](https://github.com/pscmps/kicad-10-one-axis-planar-stepper)の
`pico2_gcode_drv8835_xy.uf2`を標準G-codeで操作するプロファイルです。TMC2209版とは別に残し、
DRV8835版を選んだ場合だけ`M980`を送ります。

- G-code Header: `M18`、`M281 U1000 D1800 T150 Z0.5`、`M980 U1 X100 Y100 H500 A1 C100`、`G0 Z1`、`M17`、`G21`、`G90`、`G10 L20 P0 X0 Y0 Z1`
- 初期化: `M18`、`M281 U1000 D1800 T150 Z0.5`、`M980 U1 X100 Y100 H500 A1 C100`、`G0 Z1`、`G21`、`G90`
- Pen: `G0 Z1` / `G1 Z0`
- Job footer: `M122`、`M18`
- Feed初期値: 描画300mm/min、空走500mm/min
- Jog初期値: 2.5mm、300mm/min
- Jog: `$J=G91 G21 X... Y... F...`
- Stop: motion cancel `0x85`、切断時は`M18`
- ジョブ開始時の原点から最初の描画位置までの空走だけは、斜め移動を避けるためX単独移動、Y単独移動の順で出力します。以後の空走と描画は通常どおりXY同時移動です。

`M980`の`U`は2.5mmの1状態を分割する数、`X/Y`は各軸のピークPWM duty、`H`は
移動終了後の保持時間msです。DRV8835は電流値を直接設定しないため、`X100/Y100`は100mAではなく
100% dutyを表します。`C100`はHi-Z解除時またはX/Y切替時に現在相を100ms保持し、磁石を捕捉してから
移動を始めます。既定の`U1`は1相だけを100%励磁する確実動作です。`U8`は滑らか動作用の実験設定で、
0.625mmジョグなどと組み合わせて比較できます。`A1`は移動軸だけ励磁し、X/Y単独移動時に停止軸をLowへします。斜め移動では
両軸を励磁します。従来どおり常に両軸を励磁する場合は`A0`です。VM 3V、電源制限1.5A、各相1.5Ω直列抵抗から確認してください。

PWMサーボの信号線はPico 2 / Pico 2 WのGP12（物理16番）です。サーボ電源は外部5 Vから供給し、Pico、サーボ、DRV8835のGNDを共通にします。Picoの3V3端子からサーボへ給電しないでください。実機取付方向に合わせてペン上を1000 us、ペン下を1800 usとします。`M281`の`U/D`は上下のパルス幅us、`T`は動作待機ms、`Z`は上下判定しきい値です。DYNAMIXELプロファイルは従来の`M3 S1400` / `M3 S1000`を維持し、DRV8835プロファイルを選んだ場合だけZ指令へ切り替わります。

Pico 2 DRV8835プロファイルを選ぶと、SerialタブのXYジョグ直下へAS5600 J1/J2を使う2関節アーム表示が現れます。「位置センサ通信」は起動時OFFで、ONにした場合だけ`M983 S1`を送り、`?`の取得周期を750msから250msへ変更します。OFFでは`M983 S0`へ戻すため、通常の描画中に不要なI2C読出しやシリアル転送は発生しません。J1/J2の片方または両方が未接続でもジョグとG-code送信は継続できます。「現在を真下基準」は両センサ接続時の現在角を`180 deg / 180 deg`として保存し、J1/J2反転はブラウザごとに保持します。

### M5Stack Basic DRV8835 XY Planar（開発中）

M5Stack Basic版ファームウェアでは、従来のUSBシリアル実行に加えて、PlotterFlowから
本体microSDへG-codeを保存できます。

1. M5Stackを起動し、画面で`USB SERIAL`を選択します。
2. 設定タブで`M5Stack Basic DRV8835 XY Planar`を選択します。
3. Serialタブから115200 bpsで接続します。
4. 送信対象を選び、送信先を`M5StackのSDカードへ保存`へ変更します。
5. 48文字以内のASCIIファイル名を確認して`SDカードへ転送`を押します。
6. 完了後にM5Stackを再起動し、`SD CARD`モードからファイルを選択します。

転送には`M28 filename.gcode`、G-code本文、`M29`の行単位プロトコルを使用します。
転送開始時にモータ出力をLowへ戻し、本文は実行せず一時ファイルへ保存します。`M29`が
成功した場合だけ正式名へ変更されます。停止、切断、書き込みエラー時はCtrl-Xで転送を
中止し、未完成ファイルを破棄します。

同名ファイルは安全のため上書きしません。M5Stackから既存ファイルを残したまま再転送する
場合は、PlotterFlowのSDファイル名を変更してください。

SD転送の選択肢はこのM5Stackプロファイルでだけ表示されます。他のプロファイルは
従来どおり接続先でG-codeを即時実行します。SDへ保存される内容には、エディタ内の
ヘッダ、ペン命令、移動命令、フッタがすべて含まれます。

同じSerial画面の`M5Stackの操作モード`を`SDカード管理`へ変更すると、PlotterFlowが
`M21`でPC管理モードを指定し、続けて`M20`でmicroSD内のG-code一覧を同期します。
M5Stackが起動直後のモード選択画面でも、PCからこの操作を行えば本体ボタンで
`USB SERIAL`を選び直す必要はありません。

一覧では48文字以内のASCII名を入力して`名前変更`を押すか、確認ダイアログ後に
`削除`できます。使用するコマンドは`M993 old.gcode new.gcode`と
`M30 filename.gcode`です。管理終了時は`M22`を送り、通常操作へ戻ります。

- 対象はmicroSDルート直下の`.gcode`、`.gc`、`.nc`、`.tap`です。
- サブフォルダと安全なASCII名規則に合わないファイルは表示・変更しません。
- 改名先の同名ファイルは上書きしません。
- SD管理中はジョグ、通常送信、ジョブ実行を無効にします。
- この管理UIもM5Stack DRV8835プロファイルだけに表示します。

### RP2040/RP2350-GEEK STS3215 direct-axis G-code

Select `RP2040/RP2350-GEEK STS3215 XYZ直結G-code` to send generated G-code without applying machine kinematics.

- Web Serial: USB CDC at 115200 baud
- 暫定軸割当: X = STS3215 ID 2、Y = ID 1、ペンZ = ID 3（有効）
- Settings: per-axis servo ID, pulses/mm, direction inversion, and Z enable
- Configuration: PlotterFlow sends `M950 ...`, then `M17` captures the current positions as G-code XYZ zero
- Motion: generated `G0` / `G1` millimetre coordinates map directly to signed multi-turn servo positions
- Jog command: `TESTJOG <id> <delta>`
- Available increments: 11.25 to 2520 degrees (up to 7 turns per command)
- Firmware velocity: raw 3400 with acceleration raw 150 (fixed maximum-speed profile)
- Command timeout: 20 seconds in PlotterFlow; firmware calculates motion timeout from pulse distance plus a 4-second margin
- Requires Operating Mode 0, Min/Max Angle Limit 0, Phase BIT4 enabled, and Angle Resolution 1
- Each jog adds to the servo's current signed multi-turn position, does not return, then turns torque off
- Stop sends byte `0x85`
- GRBL status polling is disabled; normal G-code and job transfer are enabled

7.4V版のmodel 777と12V版のmodel 2057は同じSTS3215プロファイルで使用できます。現在の12V版実機ではID 1/2/3がmodel 2057として応答しています。ID 3をペンZ軸へ暫定的に割り当て、
ペンアップボタンは`G0 Z1`、ペンダウンボタンは`G0 Z0`を送ります。既定の128 pulse/mmでは
上下差は128 pulse（約11.25度）です。電源投入後の`M17`時点がZ=0になり、取付方向が逆の場合は
設定画面の「Z反転」を有効にします。各移動後にファームウェアが全軸をTorque OFFにします。

Serialタブには、ID 3を固定で−5度／+5度動かすZ確認ボタンも表示します。これはRθ差動入力を実装する前の単体確認専用で、最終的なXYZ機械座標を表すものではありません。
実機では`+57`／`-57` pulseの往復が成功し、原点差は−1 pulse、各終了時のTorque OFFも確認済みです。

「矢印＋W/S」キージョグをONにすると、このプロファイルに限りWキーでZ正方向、SキーでZ負方向へ、角度欄で選択した量だけ`TESTJOG`します。入力欄の編集中、キー長押し、Serialタブ以外では動作しません。画面のZボタンは従来どおり固定±5度です。

Zephyr 0.2.6との実機確認では、model 2057のID 1/2/3に対してPlotterFlowと同じ初期化、XY 0.5 mm往復、`G0 Z1` / `G0 Z0`、5°確認ジョグが成功しました。既定の128 pulses/mmでは32 mmが1回転です。PlotterFlowはサーボIDやEEPROMを自動変更せず、`SETID`と`ENABLEMULTITURN`はファームウェアの明示的な保守コマンドとして扱います。角度指定の`TESTJOG`は設定されたX/Y/Z IDを使用します。

Settings saved by the earlier jog-only profile (`SCAN 2` / `SCAN 3`) are migrated automatically to the direct-axis initialization sequence. The initialization field is multiline so saving settings preserves each command as a separate line.

G-code編集画面の「SD用ダウンロード」は、このSTS3215直結プロファイルを選んだ場合だけ表示されます。
通常のダウンロード内容へ、現在の軸設定から生成した`M950`、`M17`、`G21`、`G90`、
`G10 L20 P0 X0 Y0`を先頭に追加し、末尾へ`M18`を追加した`*-sd.gcode`を生成します。
FAT32でフォーマットしたGEEK本体のSDカードのルートへコピーし、LCDのファイルメニューから選択します。
RP2040-GEEK/RP2350-GEEK共通で、GP3=上、GP4=下、GP5=決定です。実行中はGP5を1秒長押しすると
中止し、STS3215のTorqueをOFFにします。XL330の`MOTION_LOCKED=1`版では同じメニューから
ファイル名を確認できますが、SDからの運転はできません。

### XL330 PIO / Pico・Pico 2（開発中）

[DYNAMIXEL XL330-M077-T direct half-duplex with Pico PIO](https://github.com/pscmps/dynamixel-pio-xl330-m077-t-rp2040) のMicroPythonファームウェアを、PlotterFlowのUSBシリアルから操作するためのプロファイルです。X/YのXL330はExtended Position Control Modeで符号付き多回転位置を扱い、ID 3はペンサーボとして使用します。

- Web Serial: 115200設定（USB CDC。DYNAMIXELバス自体は初期57,600 bps）
- G-code Header: `G21`, `G90`
- Pen: `M3 S1400` / `M3 S1000`
- `ok` timeout: 120秒
- Stop: motion cancel `0x85`、250 ms待機、ペンアップ
- 初期化: `M17`
- 切断: `M18`
- Status: `?<Idle|WPos:...|MPos:...|WCO:...>`形式
- Jog: `$J=G91 G21 X... Y... F...`

`M17`はX/YをExtended Position Control Modeへ設定してトルクを有効にし、その時点の現在位置をセッション原点にします。ジョブごとのG-codeヘッダへ自動挿入すると原点を取り直すため、XL330 PIOプロファイルではSerialタブにだけ `初期化 (M17)` ボタンを表示します。電源投入後、機構の安全と基準位置を確認してから1回実行してください。

Stop時は、通常のfeed holdでは後続のペンアップが処理されない可能性があるため、このプロファイルでは`0x85`で現在移動をキャンセルしてからペンアップを送ります。切断時には`M18`を送り、X/Y/ペンのトルクを無効にしてからUSBシリアルを閉じます。

XL330の多回転絶対位置は、電源再投入、Reboot、Operating Mode変更などをまたいで保持されません。現段階では電源投入ごとに原点確認が必要です。また、PIOの送受信切替、実サーボ応答、3台接続、停止シーケンスは実機検証前のため、このプロファイルは「開発中」として扱います。

関連実装ブランチ: [`feature/plotter-flow-serial-multiturn`](https://github.com/pscmps/dynamixel-pio-xl330-m077-t-rp2040/tree/feature/plotter-flow-serial-multiturn)
