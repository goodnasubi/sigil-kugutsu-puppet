# 3D 仕様スキーマ案（段0）

[ADR 0001](decisions/0001-kugutsu-scope-and-spec-schema.md) 決定 3 の具体案です。
**構文は未決定です。** 本書の宣言例は項目のイメージであり、DSL の構文として
確定したものではありません。構文は段1の実測で決めます。
ただし項目の意味と、項目表・宣言例・JSON案の対応は段0で固定します。

## 1. 項目表

単位は原則 m（長さ）、度（角度）とし、項目ごとに明記します。
頭身などの比率は無次元です。単位の混在は仕様チェッカが弾きます。

| 項目 | 必須／任意 | 単位・型 | 内容 |
|---|---|---|---|
| `name` | 必須 | 文字列 | キャラクター／シーン名 |
| `version` | 必須 | 文字列 | 仕様の版。仕様を変えたら版も変える |
| `coordinate_system` | 必須 | オブジェクト（`origin`、`axes`、`unit`） | 原点・軸方向・単位。寸法と位置はすべてこの座標系で表す |
| `objects` | 必須 | 一覧 | オブジェクトごとに id、役割（体／髪／衣装／小物／背景等）、親 id |
| `dimensions` | 必須 | m ±許容差 の一覧 | 主要寸法（身長、頭高、肩幅等）。各項目に id、測定対象と基準点（例: 身長は足裏から頭頂までで髪と装飾を含めない）を付ける |
| `proportions` | 任意 | 比率 ±許容差 の一覧 | 頭身などの比率。各項目に分子・分母として参照する寸法 id を付ける。未指定なら比率検査は未検証 |
| `mesh.modifiers` | 任意 | 手順の一覧 | モディファイアの宣言（種類、対象オブジェクト、パラメータ）。左右対称化は対象部位と非対称を保つ部位を分けて書く |
| `mesh.health` | 任意 | 基準のオブジェクト | 非多様体の許否、法線の向き、UV 範囲、UV 重なりの許否、制作段ごとの三角形数上限（§5）などの健全性基準。未指定の基準に対応する検査は未検証 |
| `materials` | 任意 | 一覧 | マテリアルごとに id、適用先オブジェクト、色、トゥーン陰影の段数、輪郭線の有無 |
| `shape_keys` | 任意 | 一覧 | シェイプキーごとに id、対象オブジェクト、値の範囲、同時使用時の破綻条件への参照（`breakage` の項目 id） |
| `rig.bones` | 任意 | 一覧 | 骨格（骨の id、親 id、関節 id）。リグを持たない仕様では省略可。`rig.ranges` の関節はここで定義した関節 id を参照する |
| `rig.ranges` | rig 指定時は必須 | 度の一覧 | 関節 id ごとの可動範囲（下限〜上限） |
| `rig.rest_pose` | rig 指定時は必須 | 文字列 | 基準ポーズの宣言（例: 直立、両腕は下ろした姿勢） |
| `silhouette` | 任意 | 一覧 | 視点ごとに、使用するカメラ id、参照素材 id、参照種別と許容差（§4）。未指定の視点の照合は未検証 |
| `references` | 任意 | 一覧 | 補助資料ごとに種類、参照する素材 id、部位単体なら対象のオブジェクト id（§5） |
| `cameras` | 必須 | 一覧 | プレビューと検査描画のカメラ。id、位置、注視点、画角に加え、照合用に解像度と画角軸を宣言（§4） |
| `lights` | 任意 | 一覧 | 光源（種類、位置、強さ）。未指定なら既定の検査用光源を使う旨を検査結果に明記 |
| `breakage` | 任意 | 上限のオブジェクト | 食い込み深さ、伸び率などの破綻条件の上限。各条件に id を付け、シェイプキー等から参照できる。未指定の条件に対応する検査は未検証 |
| `assets` | 素材を使う場合は必須 | 一覧 | 素材ごとに id、出所、利用範囲（権利宣言） |
| `effects.reads` | 必須 | 一覧 | 読み取り対象（仕様、素材等） |
| `effects.writes` | 必須 | 一覧 | 書き出し先（指定フォルダ）と形式（glTF／VRM／画像等） |
| `effects.network` | 必須 | 列挙 | 通信の有無。省略は仕様チェッカが弾く（既定値で補わない）。通常は `none` を明記する |
| `effects.publish` | 必須 | 真偽 | 販売・公開への書き出し。真の場合は人間の承認境界が必須（ADR 0001 決定 8） |

規則:

- 必須項目の欠落、参照先の欠落、効果未宣言は仕様チェッカが理由付きで
  弾きます（段1）。
- 任意項目が無い場合、それに依存する検査は「未検証」と表示し、
  合格として扱いません（ADR 0001 決定 4）。例: `silhouette` が無ければ
  シルエット照合は未検証、`breakage` に無い条件はその条件の検査が未検証です。
- 宣言された項目に対応する検査は、その成果物の必須検査です。宣言済みだが
  検査器が未実装の項目は未検証として必須集合に含めます。段の完了判定の
  必須集合（完了用サンプルに対するもの）との区別と総合判定の規則は
  ADR 0001 決定 4 に定めます。
- 項目表の各項目は §4 の JSON の同名パスに対応します。`coordinate_system`
  の単位は JSON では `coordinate_system.unit` に置きます。
- 権利が未宣言の素材（`assets` の利用範囲が無い）を含む仕様は、
  `effects.publish` が真の場合に仕様チェッカが弾きます。

## 2. 許容差と範囲の表し方

- 寸法は「基準値 ±許容差」で書きます（例: `1.50m ±0.01m`）。
  上下で異なる場合は「基準値 +上限偏差 / −下限偏差」で書きます。
- 比率は「基準値 ±許容差」で書きます（例: 頭身 `4.8 ±0.1`）。
- 可動範囲は「下限〜上限」で書きます（例: 首の回転 `-30度〜+30度`）。
  下限が上限を超える宣言は矛盾として弾きます。
- 偏差の大きさは非負とし、片側ゼロを許容します。両側ゼロは完全一致の
  要求になるため、寸法・比率では矛盾として弾きます（測定誤差の扱いは
  未決定事項のため）。
- 正の大きさを持つ寸法（身長、頭高など）では、許容差を引いた下限が
  0以下になる宣言を矛盾として弾きます。位置座標にはこの制約を
  適用しません。

## 3. 宣言例（キャラクター1体、構文は未決定のイメージ）

§4 の JSON と同一仕様です。数値は例であり、特定キャラクターの正本値では
ありません。

```text
character sample_character {
  name: "sample_character"
  version: "0.1.0"
  coordinate_system: 原点は足裏中心、x=右、y=上、z=手前、単位m
  objects:
    body (役割: 体, 親: なし)
    hair (役割: 髪, 親: body)
    hair_side_ponytail (役割: 髪の部位, 親: hair)
    outfit (役割: 衣装, 親: body)
  dimensions:
    height: 1.50m ±0.01m（足裏から頭頂まで、髪と装飾を含めない）
    head_height: 0.31m ±0.01m（顎下から頭頂まで、髪を含めない）
  proportions:
    head_units: 4.8 ±0.1（height ÷ head_height）
  mesh:
    modifiers: 左右対称化（対象: body, outfit。非対称を保つ: hair_side_ponytail）
    health: 非多様体なし、法線は外向き、UVは0〜1の範囲内、UV重なりなし
  materials:
    skin (適用先: body, 色: #f2d5c4, トゥーン陰影2段、輪郭線あり)
    hair_mat (適用先: hair, hair_side_ponytail, 色: #7fd8c0, トゥーン陰影2段、輪郭線あり)
  shape_keys:
    blink (対象: body, 範囲: 0〜1, 同時使用時の破綻条件: breakage.face)
    mouth_open (対象: body, 範囲: 0〜1, 同時使用時の破綻条件: breakage.face)
  rig:
    bones: hips > spine > chest > neck(関節: neck) > head、
      chest > upper_arm_l > forearm_l(関節: elbow_l) > hand_l、右腕も同様、
      hips > thigh_l > shin_l > foot_l、右脚も同様
    rest_pose: 直立、両腕は下ろした姿勢
    ranges: neck の回転 -30度〜+30度、elbow_l / elbow_r の屈曲 0度〜140度
  cameras:
    cam_front (位置: 正面 3m、注視点: 体の中心、水平画角: 40度)
    cam_diagonal (位置: 斜め前 3m、注視点: 体の中心、水平画角: 40度)
    cam_left (位置: 左側面 3m、注視点: 体の中心、水平画角: 40度)
  silhouette:
    正面 (カメラ: cam_front): 設定画 front.png（照合は未検証）
    斜め (カメラ: cam_diagonal): 設定画 diagonal.png（照合は未検証）
    左側面 (カメラ: cam_left): 設定画 left.png（照合は未検証）
  breakage:
    face: 食い込み深さ 0.005m 以内、伸び率 1.5 以内
  assets:
    front.png（出所: 自作設定画、利用範囲: 制作と販売可）
    diagonal.png（出所: 自作設定画、利用範囲: 制作と販売可）
    left.png（出所: 自作設定画、利用範囲: 制作と販売可）
  effects:
    reads: [spec, assets]
    writes: [gltf -> out/, png -> out/]
    network: none
    publish: false
}
```

## 4. 機械可読な仕様一覧（JSON）の項目案

仕様チェッカ（段1）は、仕様を次の形の JSON で出す想定です。
この JSON は DSL 仕様から生成する照合用の一覧であり、正本ではありません
（ADR 0001 決定 1）。生成物には仕様の版とハッシュを含め、仕様と一致しない
JSON は検査に使わず再生成します。人間がレビューする一覧と検査器が照合する
宣言は、同じ版の仕様から生成した同じ JSON を参照します。
以下は §3 と同一仕様です。

```json
{
  "name": "sample_character",
  "version": "0.1.0",
  "spec_hash": "sha256:<仕様のハッシュ>",
  "coordinate_system": {
    "origin": "sole_center",
    "axes": { "x": "right", "y": "up", "z": "front" },
    "unit": "m"
  },
  "objects": [
    { "id": "body", "role": "body", "parent": null },
    { "id": "hair", "role": "hair", "parent": "body" },
    { "id": "hair_side_ponytail", "role": "hair_part", "parent": "hair" },
    { "id": "outfit", "role": "outfit", "parent": "body" }
  ],
  "dimensions": [
    { "id": "height", "nominal_m": 1.50, "tol_plus_m": 0.01, "tol_minus_m": 0.01,
      "measure": "sole_to_head_top_excluding_hair_and_accessories" },
    { "id": "head_height", "nominal_m": 0.31, "tol_plus_m": 0.01, "tol_minus_m": 0.01,
      "measure": "chin_to_head_top_excluding_hair" }
  ],
  "proportions": [
    { "id": "head_units", "nominal": 4.8, "tol_plus": 0.1, "tol_minus": 0.1,
      "numerator": "height", "denominator": "head_height" }
  ],
  "mesh": {
    "modifiers": [
      { "kind": "mirror", "targets": ["body", "outfit"],
        "keep_asymmetric": ["hair_side_ponytail"] }
    ],
    "health": { "non_manifold": "none", "normals": "outward",
                "uv_range": [0, 1], "uv_overlap": "none" }
  },
  "materials": [
    { "id": "skin", "applies_to": ["body"], "color": "#f2d5c4",
      "toon_steps": 2, "outline": true },
    { "id": "hair_mat", "applies_to": ["hair", "hair_side_ponytail"],
      "color": "#7fd8c0", "toon_steps": 2, "outline": true }
  ],
  "shape_keys": [
    { "id": "blink", "target": "body", "range": [0, 1],
      "breakage_ref": "face" },
    { "id": "mouth_open", "target": "body", "range": [0, 1],
      "breakage_ref": "face" }
  ],
  "rig": {
    "bones": [
      { "id": "hips", "parent": null },
      { "id": "spine", "parent": "hips" },
      { "id": "chest", "parent": "spine" },
      { "id": "neck", "parent": "chest", "joint": "neck" },
      { "id": "head", "parent": "neck" },
      { "id": "upper_arm_l", "parent": "chest" },
      { "id": "forearm_l", "parent": "upper_arm_l", "joint": "elbow_l" },
      { "id": "hand_l", "parent": "forearm_l" },
      { "id": "upper_arm_r", "parent": "chest" },
      { "id": "forearm_r", "parent": "upper_arm_r", "joint": "elbow_r" },
      { "id": "hand_r", "parent": "forearm_r" },
      { "id": "thigh_l", "parent": "hips" },
      { "id": "shin_l", "parent": "thigh_l" },
      { "id": "foot_l", "parent": "shin_l" },
      { "id": "thigh_r", "parent": "hips" },
      { "id": "shin_r", "parent": "thigh_r" },
      { "id": "foot_r", "parent": "shin_r" }
    ],
    "rest_pose": "standing_arms_down",
    "ranges": [
      { "joint": "neck", "axis": "yaw", "min_deg": -30, "max_deg": 30 },
      { "joint": "elbow_l", "axis": "flex", "min_deg": 0, "max_deg": 140 },
      { "joint": "elbow_r", "axis": "flex", "min_deg": 0, "max_deg": 140 }
    ]
  },
  "cameras": [
    { "id": "cam_front", "position_m": [0, 0.8, 3], "look_at": [0, 0.8, 0],
      "fov_deg": 40, "fov_axis": "horizontal" },
    { "id": "cam_diagonal", "position_m": [2.1, 0.8, 2.1],
      "look_at": [0, 0.8, 0], "fov_deg": 40, "fov_axis": "horizontal" },
    { "id": "cam_left", "position_m": [-3, 0.8, 0], "look_at": [0, 0.8, 0],
      "fov_deg": 40, "fov_axis": "horizontal" }
  ],
  "silhouette": [
    { "view": "front", "camera": "cam_front", "reference": "front.png",
      "reference_kind": "sheet" },
    { "view": "diagonal", "camera": "cam_diagonal",
      "reference": "diagonal.png", "reference_kind": "sheet" },
    { "view": "left", "camera": "cam_left", "reference": "left.png",
      "reference_kind": "sheet" }
  ],
  "breakage": {
    "face": { "penetration_max_m": 0.005, "stretch_max": 1.5 }
  },
  "assets": [
    { "id": "front.png", "source": "own_reference_sheet",
      "license": "production_and_sale" },
    { "id": "diagonal.png", "source": "own_reference_sheet",
      "license": "production_and_sale" },
    { "id": "left.png", "source": "own_reference_sheet",
      "license": "production_and_sale" }
  ],
  "effects": {
    "reads": ["spec", "assets"],
    "writes": [
      { "format": "gltf", "dir": "out/" },
      { "format": "png", "dir": "out/" }
    ],
    "network": "none",
    "publish": false
  }
}
```

検査結果（段1以降）も JSON で出し、項目ごとに
`pass`（合格）／`fail`（不合格）／`unverified`（未検証）と、
測定値・宣言値・判定理由を含める想定です。総合判定も同じ3状態で出し、
人間の画像レビュー状態（`unreviewed`／`pass`／`fail`）を別項目で持ちます。
最終適合は機械検査の総合が `pass` で画像レビューも `pass` の場合に限ります
（規則は ADR 0001 決定 4）。交換成果物（glTF 等）の検査結果には、適用した
書き出しプロファイルの id、判定対象の項目集合、明示的に除外した項目、
書き出しで失われた項目を機械可読に含めます。失われた宣言項目は項目単位で
`unverified` とし、総合は不合格優先で集約します（決定 6）。項目の詳細は
段1で固定します。

### 透視カメラとシルエット照合（段1c-a）

- 各カメラの解像度は正の整数 `width_px` と `height_px`。画角
  `fov_deg`（0 度より大きく 180 度未満）の軸 `fov_axis` は
  `horizontal`（水平）または `vertical`（垂直）です。正方画素を前提とします。
- 各視点の `reference` は素材 id、`reference_kind` は設定画 `sheet` または
  参照描画 `render` です。決定9の照合には同じカメラ・光源条件の参照描画を使います。
  `tol_m` は視点ごとの正の許容差（m）です。上の例は設定画で、解像度と
  シルエット許容差は未宣言です。具体値は段1c-c 以降に実測で決めます。
- Sigil では未宣言の解像度各辺と許容差は `None`、未宣言の軸は空文字列です。
  宣言した値の不正は仕様チェッカが指摘します。

注視点を通り視線に垂直な平面までの距離を
`d = ‖position_m − look_at‖₂` とします。視野の半分が作る直角三角形から、
画角軸方向の全長は `2 d tan(π fov_deg / 360)` m です。これを水平なら
`width_px`、垂直なら `height_px` で割った値が両方向共通の m/px です。

[照合関数](../kugutsu/silhouette.py) の `compare(spec, references, actual)` は
上記の仕様一覧、素材 id ごとの参照マスク、視点名ごとの検査マスクを受け取ります。
各マスクは宣言解像度の行列（背景 0、前景 1）です。画像外を背景とし、上下左右の
いずれかが背景の前景画素の中心を輪郭とします。穴の縁も含めます。
輪郭集合 A, B について `h(A,B) = max_{a∈A} min_{b∈B} ‖a−b‖₂` とし、
`max(h(A,B), h(B,A))` px に上の尺度を掛けた値が `tol_m` 以下なら視点合格です。

`front`、`diagonal`、`left` の全視点合格で合格です。視点・参照描画・
解像度・画角軸・許容差の欠落、空の輪郭、解像度の不一致は未検証です。
決定4に従い、他に未検証があっても超過が1件あれば不合格です。

## 5. 段1の完了用サンプルへの追補（#11）

### 部品と左右対称化

§4 の `objects` に次の行を追加すると、毛束・衣装の段・装飾を一つずつ
選択して色替えや削除ができます。部品数に上限は設けません。

| id | role | parent |
|---|---|---|
| fringe_01 | hair_part | hair |
| fringe_02 | hair_part | hair |
| tier_01 | outfit | outfit |
| tier_02 | outfit | outfit |
| clasp | accessory | outfit |

§4 の `mesh.modifiers` の左右対称化を次のように置き換えます。
衣装の段は左右対称にし、片側の留め具とサイドポニーは非対称のまま保ちます。

```json
{ "kind": "mirror", "targets": ["body", "tier_01", "tier_02"],
  "keep_asymmetric": ["clasp", "hair_side_ponytail"] }
```

### 参照資料と画像レビュー

完了用の `silhouette` は §4 の正面・斜め・横の3視点を維持します。
任意の背面図や部位単体図は次のように追加できます。これらは3視点の代用には
なりません。各 `reference` は `assets` の id を指し、出所・利用範囲の宣言は
補助資料にも必要です。

```json
{
  "references": [
    { "kind": "back", "reference": "back.png" },
    { "kind": "part", "object": "hair", "reference": "hair_breakdown.png" },
    { "kind": "part", "object": "outfit", "reference": "outfit.png" }
  ],
  "assets": [
    { "id": "back.png", "source": "own_reference_sheet", "license": "production_and_sale" },
    { "id": "hair_breakdown.png", "source": "own_reference_sheet", "license": "production_and_sale" },
    { "id": "outfit.png", "source": "own_reference_sheet", "license": "production_and_sale" }
  ]
}
```

上の `assets` は追加分です。権利・出所の確認とは別に、資料セットを点検します。

- 視点間で装飾の個数と位置が整合し、正面の装飾が背面に複製されていないか。
- 衣装の段数と上からの色順が、各視点と単体図で一致するか。
- 分解図などに格子背景や不要な文字・ロゴが混入していないか。

描画結果の側面レビューでは、横髪が顔の輪郭を隠さず、鼻先・口元・顎先から
顎下までの起伏が読み取れることを確認します。正面だけでは判断できません。
機械照合の尺度・比較規則と実装は #9 の 1c-a（ADR 0001 未決定事項3）に残します。

### 三角形数の上限

`mesh.health.triangle_limits` は任意の一覧です。各制作段の着手前に、
段を識別する `stage` と、その段のモデル全体の三角形数の上限 `max`（整数）を
宣言します。次の値は例です。

```json
[
  { "stage": "head", "max": 20000 },
  { "stage": "full_body", "max": 50000 }
]
```

対象段の上限が未宣言、検査器が未実装、または計測できない場合は、この項目を
未検証とします。宣言と計測値が揃えば、上限超過は不合格、上限以下は合格です。
