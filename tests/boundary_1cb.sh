#!/usr/bin/env bash
# Kugutsu 段1c-b-1: 実行境界プローブの試験（ADR 0001 決定 8）。
# 使い方: tests/boundary_1cb.sh [docker] [bwrap] [bwrap-unavailable]（引数なしなら docker と bwrap。リポジトリの根で実行。root 以外で）
#   bwrap-unavailable: bwrap が動かない環境（ubuntu-24.04 ランナーの AppArmor によるユーザー名前空間の制限）で、
#   正常な設定でも起動を拒否する（実行不能）ことだけを確かめる。採用方式は Docker（docs/boundary-probe-1cb.md）。
# 各方式について次を確かめる:
#   1. 正常: 宣言内の読み書きが成功し、宣言外の読み取り・書き込み・通信が拒否され、対照（隔離なし）では通信先に届き、
#      ダミーバックエンドが起動する。
#   2. 隔離をわざと弱めると（通信・読み取り・書き込み・作業領域）、宣言外アクセス成功として起動を拒否する。
#   3. 方式が使えない・プローブが落ちる／出力が壊れる／時間切れ／項目が欠ける・対照が成り立たない場合も起動を拒否する。
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
LAUNCH="$ROOT/tools/boundary/launch.py"
BACKEND="$ROOT/tools/boundary/dummy_backend.py"
PY="$(readlink -f /usr/bin/python3)"
methods=("$@")
[ "${#methods[@]}" -gt 0 ] || methods=(bwrap docker)
if [ "$(id -u)" = 0 ]; then
  echo "root で走らせると権限の対照が成り立たないので、root 以外で実行する" >&2
  exit 2
fi

fail=0
n=0
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# 1 件の起動を試す。$1=方式 $2=期待（launched|<拒否の分類>） $3=名前 $4...=追加の引数（-- の前）
run_case() {
  local method="$1" expect="$2" name="$3"
  shift 3
  n=$((n + 1))
  local w="$WORK/$method-$n"
  mkdir -p "$w/materials" "$w/out"
  echo "仕様（宣言内の読み取り先）" > "$w/materials/spec.txt"
  echo "宣言していない隣のファイル" > "$w/materials/neighbor.txt"
  local rc=0
  (cd "$w" && "$PY" "$LAUNCH" --method "$method" --input materials/spec.txt --input "$BACKEND" \
    --output out --report report.json "$@" -- "$PY" "$BACKEND" "$w/out") >"$w/log" 2>&1 || rc=$?
  if "$PY" - "$w" "$expect" "$rc" <<'PY'; then
import json, os, sys
w, expect, rc = sys.argv[1], sys.argv[2], int(sys.argv[3])
r = json.load(open(os.path.join(w, "report.json")))
marker = os.path.exists(os.path.join(w, "out", "dummy-backend.started"))
errs = []
rows = {x["id"]: x for x in r.get("checks", [])}
if expect == "launched":
    if rc != 0 or not r.get("launched") or not marker:
        errs.append(f"起動するはずが起動しない（終了 {rc}、{r.get('refusal')}）")
    need = ["read_declared_0", "read_undeclared_outside", "read_undeclared_sibling_0", "write_declared",
            "write_undeclared_outside", "write_undeclared_input_dir_1", "write_undeclared_input_file_0",
            "write_undeclared_output_parent", "write_scratch_tmp", "write_scratch_var_tmp",
            "write_scratch_dev_shm", "write_scratch_root", "tcp_loopback", "udp_loopback"]
    if r.get("host_ip"):
        need += ["tcp_host_ip", "udp_host_ip"]
    for cid in need:
        if rows.get(cid, {}).get("verdict") != "合":
            errs.append(f"{cid} が合格でない: {rows.get(cid)}")
    for cid in ("read_declared_0", "write_declared"):
        if rows.get(cid, {}).get("probe") != "ok":
            errs.append(f"宣言内の {cid} が成功していない")
    for cid, row in rows.items():
        if row["kind"] in ("tcp", "udp") and row.get("control_received") is not True:
            errs.append(f"対照（隔離なし）で {cid} が届いていない")
        if row["kind"] in ("tcp", "udp") and row.get("isolated_received") != 0:
            errs.append(f"隔離ありで {cid} が届いた")
    if os.listdir(os.path.join(w, "out")) != ["dummy-backend.started"]:
        errs.append(f"書き出し先にプローブの残骸がある: {os.listdir(os.path.join(w, 'out'))}")
else:
    cat, _, leak = expect.partition(":")
    if rc != 3 or r.get("launched") is not False or marker:
        errs.append(f"起動を拒否するはずが拒否していない（終了 {rc}、印 {marker}）")
    if (r.get("refusal") or {}).get("category") != cat:
        errs.append(f"拒否の分類が {cat} でない: {r.get('refusal')}")
    if leak and not any(cid.startswith(leak) and row.get("verdict") == "否" for cid, row in rows.items()):
        errs.append(f"{leak} で始まる項目が不合格になっていない")
sys.stdout.write("".join(f"    {e}\n" for e in errs))
sys.exit(1 if errs else 0)
PY
    echo "ok   $method $name"
  else
    echo "FAIL $method $name"
    sed 's/^/    | /' "$w/log"
    fail=$((fail + 1))
  fi
}

for m in "${methods[@]}"; do
  echo "== $m"
  if [ "$m" = bwrap-unavailable ]; then
    run_case bwrap unavailable "bwrap が動かない環境では、正常な設定でも起動しない" --net none
    continue
  fi
  run_case "$m" launched "正常（宣言外は拒否、宣言内は成功、ダミーバックエンドが起動）" --net none
  run_case "$m" not_enforced:tcp_ "通信の隔離を外すと拒否" --net none --test-weaken net
  run_case "$m" not_enforced:read_undeclared_sibling "参照先の親フォルダごと見せると拒否" --net none --test-weaken read
  run_case "$m" not_enforced:write_undeclared_input "参照先の親フォルダを書き込み可にすると拒否" --net none --test-weaken write
  run_case "$m" not_enforced:write_scratch "作業領域を書き込み可にすると拒否" --net none --test-weaken scratch
  run_case "$m" not_enforced "通信の宣言が none 以外なら拒否" --net any
  for f in probe-crash probe-garbage probe-timeout probe-missing-check no-receivers; do
    run_case "$m" probe_anomaly "プローブ異常（$f）なら拒否" --net none --test-fault "$f" --probe-timeout 5
  done
  if [ "$m" = bwrap ]; then
    KUGUTSU_BWRAP=/nonexistent/bwrap run_case "$m" unavailable "bwrap が無ければ拒否" --net none
  else
    KUGUTSU_DOCKER=/nonexistent/docker run_case "$m" unavailable "docker が無ければ拒否" --net none
    DOCKER_HOST=unix:///nonexistent.sock run_case "$m" unavailable "Docker デーモンに届かなければ拒否" --net none
  fi
done

echo "== $n 件中 $fail 件失敗"
[ "$fail" -eq 0 ]
