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
| `coordinate_system` | 必須 | 文字列＋軸の定義 | 原点・軸方向・単位。寸法と位置はすべてこの座標系で表す |
| `objects` | 必須 | 一覧 | オブジェクトごとに id、役割（体／髪／衣装／小物／背景等）、親 id |
| `dimensions` | 必須 | m ±許容差 の一覧 | 主要寸法（身長、頭高、肩幅等）。各項目に id を付ける |
| `proportions` | 任意 | 比率 ±許容差 の一覧 | 頭身などの比率。未指定なら比率検査は未検証 |
| `mesh.modifiers` | 任意 | 手順の一覧 | モディファイアの宣言（種類、対象オブジェクト、パラメータ）。左右対称化は対象部位と非対称を保つ部位を分けて書く |
| `mesh.health` | 任意 | 基準の一覧 | 非多様体の許否、法線の向き、UV 範囲などの健全性基準。未指定の基準に対応する検査は未検証 |
| `materials` | 任意 | 一覧 | マテリアルごとに id、色、トゥーン陰影の段数、輪郭線の有無 |
| `shape_keys` | 任意 | 一覧 | シェイプキーごとに id、対象オブジェクト、値の範囲、同時使用時の破綻条件への参照 |
| `rig.bones` | 任意 | 一覧 | 骨格（骨の id と親子）。リグを持たない仕様では省略可 |
| `rig.ranges` | rig 指定時は必須 | 度の一覧 | 関節ごとの可動範囲（下限〜上限）と基準ポーズ |
| `silhouette` | 任意 | 一覧 | 視点ごとに、参照画像または輪郭の約束と許容差。未指定の視点の照合は未検証 |
| `cameras` | 必須 | 一覧 | プレビューと検査描画のカメラ（位置、向き、画角） |
| `lights` | 任意 | 一覧 | 光源（種類、位置、強さ）。未指定なら既定の検査用光源を使う旨を検査結果に明記 |
| `breakage` | 任意 | 上限の一覧 | 食い込み深さ、伸び率などの破綻条件の上限。未指定の条件に対応する検査は未検証 |
| `assets` | 素材を使う場合は必須 | 一覧 | 素材ごとに id、出所、利用範囲（権利宣言） |
| `effects.reads` | 必須 | 一覧 | 読み取り対象（仕様、素材等） |
| `effects.writes` | 必須 | 一覧 | 書き出し先（指定フォルダ）と形式（glTF／VRM／画像等） |
| `effects.network` | 必須 | 列挙 | 通信の有無。既定は `none` |
| `effects.publish` | 必須 | 真偽 | 販売・公開への書き出し。真の場合は人間の承認境界が必須（ADR 0001 決定 8） |

規則:

- 必須項目の欠落、参照先の欠落、効果未宣言は仕様チェッカが理由付きで
  弾きます（段1）。
- 任意項目が無い場合、それに依存する検査は「未検証」と表示し、
  合格として扱いません（ADR 0001 決定 4）。例: `silhouette` が無ければ
  シルエット照合は未検証、`breakage` に無い条件はその条件の検査が未検証です。
- 宣言された項目に対応する検査は、その成果物の必須検査です。総合判定の
  規則は ADR 0001 決定 4 に定めます。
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
    outfit (役割: 衣装, 親: body)
  dimensions:
    height: 1.50m ±0.01m
    head_height: 0.31m ±0.01m
  proportions:
    head_units: 4.8 ±0.1
  mesh:
    modifiers: 左右対称化（対象: body, outfit。非対称を保つ: hair のサイドポニーテール）
    health: 非多様体なし、法線は外向き、UVは0〜1の範囲内
  materials:
    skin: トゥーン陰影2段、輪郭線あり
    hair_mat: トゥーン陰影2段、輪郭線あり
  shape_keys:
    blink (対象: body, 範囲: 0〜1)
    mouth_open (対象: body, 範囲: 0〜1)
  rig:
    bones: hips > spine > chest > neck > head、左右の腕と脚
    ranges: 首の回転 -30度〜+30度、肘の屈曲 0度〜140度
  silhouette:
    正面: 参照画像 front.png と輪郭のずれ 0.01m 以内
    左側面: 参照画像 left.png と輪郭のずれ 0.01m 以内
  cameras: 正面、斜め、横（プレビューと検査描画に共通）
  breakage:
    食い込み深さ 0.005m 以内、伸び率 1.5 以内
  assets:
    front.png（出所: 自作設定画、利用範囲: 制作と販売可）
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
人間がレビューする一覧と、検査器が照合する宣言は、同じ JSON を正とします。
以下は §3 と同一仕様です。

```json
{
  "name": "sample_character",
  "version": "0.1.0",
  "units": { "length": "m", "angle": "deg" },
  "coordinate_system": {
    "origin": "sole_center",
    "axes": { "x": "right", "y": "up", "z": "front" }
  },
  "objects": [
    { "id": "body", "role": "body", "parent": null },
    { "id": "hair", "role": "hair", "parent": "body" },
    { "id": "outfit", "role": "outfit", "parent": "body" }
  ],
  "dimensions": [
    { "id": "height", "nominal_m": 1.50, "tol_plus_m": 0.01, "tol_minus_m": 0.01 },
    { "id": "head_height", "nominal_m": 0.31, "tol_plus_m": 0.01, "tol_minus_m": 0.01 }
  ],
  "proportions": [
    { "id": "head_units", "nominal": 4.8, "tol_plus": 0.1, "tol_minus": 0.1 }
  ],
  "mesh": {
    "modifiers": [
      { "kind": "mirror", "targets": ["body", "outfit"],
        "keep_asymmetric": ["hair"] }
    ],
    "health": { "non_manifold": "none", "normals": "outward",
                "uv_range": [0, 1] }
  },
  "materials": [
    { "id": "skin", "toon_steps": 2, "outline": true },
    { "id": "hair_mat", "toon_steps": 2, "outline": true }
  ],
  "shape_keys": [
    { "id": "blink", "target": "body", "range": [0, 1] },
    { "id": "mouth_open", "target": "body", "range": [0, 1] }
  ],
  "rig": {
    "bones": ["hips", "spine", "chest", "neck", "head"],
    "ranges": [
      { "joint": "neck", "axis": "yaw", "min_deg": -30, "max_deg": 30 },
      { "joint": "elbow", "axis": "flex", "min_deg": 0, "max_deg": 140 }
    ]
  },
  "silhouette": [
    { "view": "front", "reference": "front.png", "tol_m": 0.01 },
    { "view": "left", "reference": "left.png", "tol_m": 0.01 }
  ],
  "cameras": ["front", "diagonal", "side"],
  "breakage": { "penetration_max_m": 0.005, "stretch_max": 1.5 },
  "assets": [
    { "id": "front.png", "source": "own_reference_sheet",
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
測定値・宣言値・判定理由を含める想定です。総合判定も同じ3状態で出します
（規則は ADR 0001 決定 4）。書き出しで失われる項目（決定 6）は、
検査結果とは別に一覧で出す想定です。項目の詳細は段1で固定します。
