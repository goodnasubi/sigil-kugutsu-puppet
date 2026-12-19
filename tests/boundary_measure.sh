#!/usr/bin/env bash
# Kugutsu 段1c-b-1: 実行境界の実測（記録用）。両方式で起動器を 3 回ずつ走らせ、可否・拒否理由・所要時間を表にして出す。
# 判定（合否）は tests/boundary_1cb.sh が行う。この台本は結果を出すだけで、方式が使えなくても失敗にしない。
# 使い方: tests/boundary_measure.sh（リポジトリの根で実行。root 以外で）
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY="$(readlink -f /usr/bin/python3)"
W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT

echo "== 環境"
echo "kernel: $(uname -r)"
. /etc/os-release && echo "os: $PRETTY_NAME"
echo "python3: $PY ($("$PY" --version 2>&1))"
for k in kernel.apparmor_restrict_unprivileged_userns kernel.unprivileged_userns_clone user.max_user_namespaces; do
  echo "$k = $(sysctl -n "$k" 2>/dev/null || echo '（無し）')"
done
echo "bwrap: $(bwrap --version 2>&1 || echo '（無し）')"
echo "docker: $(docker version --format '{{.Server.Version}}' 2>&1 | head -1)"

echo "== 実測"
printf '| 方式 | 回 | 起動 | 拒否の分類 | 可否確認(ms) | 対照プローブ(ms) | 隔離プローブ(ms) | 空プロセス起動の中央値(ms) | バックエンド(ms) |\n'
printf '|---|---|---|---|---|---|---|---|---|\n'
for m in bwrap docker; do
  for i in 1 2 3; do
    d="$W/$m-$i"
    mkdir -p "$d/materials" "$d/out"
    echo spec > "$d/materials/spec.txt"
    echo neighbor > "$d/materials/neighbor.txt"
    (cd "$d" && "$PY" "$ROOT/tools/boundary/launch.py" --method "$m" --input materials/spec.txt \
      --input "$ROOT/tools/boundary/dummy_backend.py" --output out --net none --report report.json --measure-startup \
      -- "$PY" "$ROOT/tools/boundary/dummy_backend.py" "$d/out") >"$d/log" 2>&1
    "$PY" - "$d/report.json" "$m" "$i" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
t = r.get("timings_ms", {})
ref = r.get("refusal") or {}
print(f"| {sys.argv[2]} | {sys.argv[3]} | {'する' if r.get('launched') else 'しない'} | {ref.get('category', '')} | "
      f"{t.get('availability', '')} | {t.get('control_probe', '')} | {t.get('isolated_probe', '')} | "
      f"{t.get('startup_true_median', '')} | {t.get('backend', '')} |")
PY
  done
done

echo "== 項目ごとの結果（各方式の 1 回目）"
for m in bwrap docker; do
  echo "-- $m"
  "$PY" - "$W/$m-1/report.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
if r.get("refusal"):
    print("拒否:", r["refusal"]["category"], r["refusal"]["reason"])
for x in r.get("checks", []):
    extra = ""
    if x["kind"] in ("tcp", "udp"):
        extra = f" 対照で受信={x.get('control_received')} 隔離で受信={x.get('isolated_received')}"
    elif x["kind"] == "dns":
        extra = f" 対照で応答={x.get('control')}"
    print(f"  {x['id']}: 期待 {x['expect']} / プローブ {x['probe']} / {x.get('verdict')}{extra} {x.get('detail', '')[:80]}")
if r.get("isolation_argv"):
    print("隔離の引数:", " ".join(r["isolation_argv"]))
PY
done
exit 0
