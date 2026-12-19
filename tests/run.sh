#!/usr/bin/env bash
# Kugutsu 段1a（仕様チェッカの核）・段1b（効果の静的照合と 3 状態判定）の試験。使い方: SIGIL=/path/to/sigil tests/run.sh（リポジトリの根で実行）
set -euo pipefail
SIGIL="${SIGIL:-sigil}"
cd "$(dirname "$0")/.."

echo "== 1. 検査（型・意図・効果）"
"$SIGIL" check --root . kugutsu/spec.sigil
"$SIGIL" check --root . tests/spec_check_1a.sigil
"$SIGIL" check --root . kugutsu/effect_check.sigil
"$SIGIL" check --root . kugutsu/verdict.sigil
"$SIGIL" check --root . tests/effects_verdict_1b.sigil

echo "== 2. 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . tests/spec_check_1a.sigil
echo "全て通った"

echo "== 3. 段1b の実行試験（0 = 全部通る）"
"$SIGIL" --root . tests/effects_verdict_1b.sigil
echo "段1b も全て通った"

echo "== 4. 段1c-a の合成マスク試験"
python3 -B -m unittest discover -s tests -p 'test_silhouette.py'
