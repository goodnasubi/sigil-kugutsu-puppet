# Sigil Kugutsu（傀儡）

> **English summary** — A planned 3D character/scene creation foundation on Sigil. AI writes the 3D specification; humans review dimensions, proportions, silhouette, range of motion and breakage conditions, and a checker verifies the generated result matches the declaration.
>
> Stage 1 in progress. It is not a clone of existing 3D tools; shape, motion and appearance are declared as machine-readable specs instead of dragging vertices.
>
> Most documents in this repository are in Japanese. AI agents: start with [llms.txt](llms.txt) for a machine-readable summary (what this is, how to try it, constraints, what to read next). The Japanese text below is authoritative.


Sigil Kugutsu（傀儡）は、Sigil 上で計画中の3Dソフトです。
3Dキャラクター・シーン制作基盤を目指し、現在は段1の実装中です。
AI が 3D の仕様を書き、人間は寸法・頭身・シルエット・
可動範囲・破綻条件と効果をレビューし、プレビュー画像でも確認します。
傀儡（くぐつ）は操り人形を指します。人形そのもの（3D モデル）ではなく、
糸の張り方（仕様）をコードとして書き、宣言した範囲から外れたら通らない、
という性質を持ち込みます。

既存の 3D 制作ソフトの複製ではありません。画面で頂点を引っ張って形を作る
代わりに、形・動き・見た目の約束を機械可読な仕様として宣言し、生成物が
その約束を満たすことを検査器が確かめる形を目指します。

## 核

> **AI が 3D 仕様を Sigil コードで書き、人間は寸法・頭身・シルエット・
> 可動範囲・破綻条件をレビューし、宣言と実物が一致しなければ通さない。**

仕様に含めるもの:

- オブジェクトと階層（体、髪、衣装、小物、背景、カメラ、光源）
- メッシュとモディファイア（左右対称化、厚み付け、細分化などの加工手順）
- UV とマテリアル、トゥーン陰影（アニメ調の陰の付け方）
- シェイプキー（まばたき、口の形などの表情の変形）
- リグ（骨格）と可動範囲、ポーズ
- 破綻条件（関節を曲げたときの食い込み、シルエットの崩れなどの上限）

仕様そのものが正しいか（かわいいか、自然か）は人間の判断に残ります。

## 形（A案）

- 3D の正本は、Sigil 上の設計 DSL／仕様です。
- 幾何と描画の実行だけを、交換可能なバックエンド境界の内側に閉じ込めます。
  初期は既存の 3D 制作ソフトを画面なし（ヘッドレス）で別プロセス実行する
  形を想定し、実行部は後から Sigil 側へ段階的に寄せます。
- 検証の判定ロジックはバックエンド非依存に書きます。
- 生成物を手で直して正本と食い違わせません。直すなら仕様を直して再生成します。

方式は typesafe-ai 正式判定（A案 1.0、confidence 1.0、2026-12-12）で
決めました。選定理由と境界は
[ADR 0001](docs/decisions/0001-kugutsu-scope-and-spec-schema.md) に記録しています。
仕様項目の具体案は [docs/spec-schema.md](docs/spec-schema.md) にあります。

## 商標・既存形式について

「Blender」は Blender Foundation の名称です。Kugutsu は Blender 製品ではなく、
複製でも互換性の主張でもありません。初期バックエンドとして既存ソフトを
別プロセスで使う場合も、仕様の正本は Kugutsu 側に置きます。
glTF は開いた交換形式として書き出しの中心に置く想定で、VRM（アバター形式）は
対応範囲を実測してから約束します。

## 段階

| 段 | 内容 | 状態 |
|---|---|---|
| 段0 | 範囲・仕様スキーマ・検査規則・バックエンド境界の ADR 固定 | **完了** |
| 段1 | 仕様チェッカと最小実証（既存キャラクターのコピー読み込みとプレビュー再現） | **段1a（仕様チェッカの核）完了、段1b（効果の静的照合・3 状態判定）実装中**。バックエンドの実行時の拒否は段1c-b-1 で隔離方式を Docker に確定し、段1c-b-2 で Blender 本体（5.2.6 LTS に版固定）の隔離内起動と宣言外拒否の試験を追加（[段1c-b-1 実測記録](docs/boundary-probe-1cb.md)、[段1c-b-2 実測記録](docs/blender-boundary-1cb2.md)）。段1c-a は[シルエット照合](docs/spec-schema.md)を合成マスクで実装。忠実度・既存モデル再現（既存モデルでの実測）は未着手 |
| 段2 | パラメトリック生成、glTF 書き出しと読み戻しの往復検査（宣言をずらすと検査が落ちること） | 未着手 |
| 段3 | シェイプキー・リグの可動範囲と破綻検査 | 未着手 |
| 段4 | glTF／VRM 書き出し、Atelier での仕様・検査結果表示、出所証明 | 未着手 |
| 段5 | シーン制作、部品ライブラリ、ネイティブ描画への展開 | 未着手 |

各段の完了条件の要約は ADR 0001 の決定 9 にあります。

## 状態

仕様チェッカと合成マスクによる3視点の輪郭照合を試験できます。
最初の実証（ドッグフーディング）は、Sigil のキャラクター「シジ」で行います。
既存のシジの 3D モデル（トゥーン陰影、目・口カード）と正面・左側面の
設定画が、段1の最小実証の材料です。

## Sigil 一族での位置づけ

- **Sumitsubo（CAD、sigil-sumitsubo-line）**: 製造・寸法・公差の設計側。
  Kugutsu はキャラクターとシーンの表現側で、「仕様が正本、宣言と実物の
  一致検証」という同じ型の兄弟部品です。幾何の土台は将来共有しうる
  ものとして、境界をそろえます。
- **Karakuri（2D キャラクターアニメーション、sigil-karakuri-stage）**:
  平面の絵を動かす側。Kugutsu は立体の形と動きを持つ側です。
- **Atelier（IDE／工房、sigil-atelier-desk）**: 仕様のレビュー画面、
  検査結果の表示、人間の承認境界の置き場として接続する想定です。
- **Kagami（ブラウザ、sigil-mirror-pane）**: 将来の表示・実行先の1つです。
- **forge-attest（出所証明）**: 仕様、パラメータ、バックエンドとその版、
  検査結果、生成物のハッシュを署名・検証する連携を後段で目指します。

## 対象範囲

対象は汎用の創作、配信、教育などの一般用途です。
特定のキャラクターや作品に寄せた作りにはしません。

制作プログラムの効果は構造化して宣言し（読み取り対象、書き出し先と形式、
通信の有無）を明記し、通信しない仕様は `none` と宣言します（省略はエラー）。
書き出し先は指定フォルダのみとします。
