#!/usr/bin/env python3
"""Kugutsu 段1c-b-1/1c-b-2: 実行境界の起動器（測定用の足場）。

ADR 0001 決定 8 の「制限を技術的に強制できない経路ではバックエンドを起動しない」を、
bubblewrap と Docker の 2 方式で実測するための起動器。手順は次のとおり。

1. 方式（bwrap / docker）が使えるかを確かめる。使えなければ起動しない（実行不能）。
2. 隔離なしの対照で、通信先（ホスト側に立てた受信口）が到達可能なことを確かめる。
   到達できなければ「通信が拒否された」と「もともと届かない」を区別できないので起動しない（プローブ異常）。
3. バックエンドと同じ隔離設定でプローブ（ダミープロセス）を走らせ、宣言内の読み書きが成功し、
   宣言外の読み取り・書き込み・通信が失敗することを、プローブの報告とホスト側の観測の両方で確かめる。
4. 1 つでも条件を満たさなければ、バックエンドを起動しない（宣言外アクセス成功）。
   プローブが落ちた・時間切れ・出力が壊れている場合も起動しない（プローブ異常）。
5. すべて満たした場合だけ、同じ隔離設定でバックエンドを起動する。

この段で扱う通信の宣言は `none` だけ。これは測定用の足場であり、Kugutsu の実行部（Sigil 側）
への移し替えは後続段で行う。標準ライブラリだけを使う。

終了コード: 0 = バックエンドが起動して成功、1 = バックエンドが起動して失敗、
2 = 引数の誤り、3 = 起動を拒否した（理由は報告の refusal に入る）。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE_SRC = os.path.join(HERE, "probe.py")
PROBE_DIR = "/kugutsu-probe"
MARK = b"kugutsu-probe"
DOCKER_IMAGE = "kugutsu-empty-root:1c-b-1"
# 隔離の内側では /usr だけを見せるので、/etc/alternatives などを経由しない実体のパスを使う
PYTHON = os.path.realpath("/usr/bin/python3")
SCRATCH_PATHS = ["/tmp", "/var/tmp", "/dev/shm", "/"]
PUBLIC_DNS = "1.1.1.1"

EXIT_OK, EXIT_BACKEND_FAILED, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3

# 拒否の理由の分類（試験はこの値を見る）
UNAVAILABLE = "unavailable"        # 方式が使えない（実行不能）
PROBE_ANOMALY = "probe_anomaly"    # プローブが落ちた・時間切れ・出力が壊れた・対照が成り立たない
NOT_ENFORCED = "not_enforced"      # 宣言外アクセスが成功した、または宣言内アクセスが失敗した


class Refused(Exception):
    def __init__(self, category, reason):
        super().__init__(reason)
        self.category = category
        self.reason = reason


def ms_since(t0):
    return round((time.monotonic() - t0) * 1000, 1)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 受信口（ホスト側）

class Receivers:
    """ホスト側の TCP / UDP 受信口。プローブの通信が届いたかを隔離の外側で数える。"""

    def __init__(self, hosts):
        self.lock = threading.Lock()
        self.hits = {}
        self.stop = threading.Event()
        self.ports = {}
        self.socks = []
        for host in hosts:
            t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            t.bind((host, 0))
            t.listen(16)
            t.settimeout(0.2)
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.bind((host, 0))
            u.settimeout(0.2)
            self.ports[(host, "tcp")] = t.getsockname()[1]
            self.ports[(host, "udp")] = u.getsockname()[1]
            self.socks += [t, u]
            threading.Thread(target=self._tcp, args=(host, t), daemon=True).start()
            threading.Thread(target=self._udp, args=(host, u), daemon=True).start()

    def _hit(self, key):
        with self.lock:
            self.hits[key] = self.hits.get(key, 0) + 1

    def _tcp(self, host, s):
        while not self.stop.is_set():
            try:
                c, _ = s.accept()
            except OSError:
                continue
            with c:
                c.settimeout(1.0)
                try:
                    c.recv(64)
                except OSError:
                    pass
            self._hit((host, "tcp"))

    def _udp(self, host, s):
        while not self.stop.is_set():
            try:
                s.recvfrom(512)
            except OSError:
                continue
            self._hit((host, "udp"))

    def reset(self):
        with self.lock:
            self.hits = {}

    def count(self, host, proto):
        time.sleep(0.3)  # 届いた UDP を受け取りきる猶予
        with self.lock:
            return self.hits.get((host, proto), 0)

    def close(self):
        self.stop.set()
        for s in self.socks:
            s.close()


def host_ip():
    """既定経路のホスト側 IPv4（ループバック以外）。無ければ None。パケットは送らない。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


# ---------------------------------------------------------------- 隔離設定

class Ctx:
    def __init__(self, inputs, output, weaken, ro_dirs=(), env=None):
        self.inputs = inputs
        self.output = output
        self.weaken = set(weaken)
        self.ro_dirs = list(ro_dirs)  # 宣言した読み取り専用フォルダ（バックエンド設置先など）
        self.env = dict(env or {})
        self.uid = os.getuid()
        self.gid = os.getgid()


def read_mounts(ctx):
    """読み取り専用で見せるホスト側のパス。宣言から解決した具体的な素材・仕様の参照先だけ。"""
    if "read" in ctx.weaken:  # 試験用: 参照先ではなく、その親フォルダごと見せる
        return sorted({os.path.dirname(p) for p in ctx.inputs})
    return list(ctx.inputs)


def write_mounts(ctx):
    mounts = [ctx.output]
    if "write" in ctx.weaken:  # 試験用: 参照先の親フォルダを書き込み可で見せる
        mounts += sorted({os.path.dirname(p) for p in ctx.inputs})
    return mounts


def root_links():
    """/bin などが /usr への記号リンクならリンクを、実体ならフォルダごと読み取り専用で見せる。"""
    links, dirs = [], []
    for name in ("bin", "sbin", "lib", "lib32", "lib64", "libx32"):
        p = "/" + name
        if os.path.islink(p):
            links.append((os.readlink(p), p))
        elif os.path.isdir(p):
            dirs.append(p)
    return links, dirs


def bwrap_argv(tool, ctx, isolate_net, extra_ro):
    argv = [tool, "--die-with-parent", "--new-session", "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin"]
    for k, v in sorted(ctx.env.items()):
        argv += ["--setenv", k, v]
    if isolate_net and "net" not in ctx.weaken:
        argv += ["--unshare-all"]
    else:
        argv += ["--unshare-user", "--unshare-ipc", "--unshare-pid", "--unshare-uts", "--unshare-cgroup-try"]
    argv += ["--ro-bind", "/usr", "/usr"]
    links, dirs = root_links()
    for target, p in links:
        argv += ["--symlink", target, p]
    for d in dirs:
        argv += ["--ro-bind", d, d]
    argv += ["--proc", "/proc", "--dev", "/dev"]
    binds = ([(p, "ro") for p in read_mounts(ctx)] + [(p, "ro") for p in ctx.ro_dirs]
             + [(p, "rw") for p in write_mounts(ctx)])
    for p, mode in sorted(binds, key=lambda b: (b[0].count("/"), b[0])):
        argv += ["--ro-bind" if mode == "ro" else "--bind", p, p]
    for src, dst in extra_ro:
        argv += ["--ro-bind", src, dst]
    argv += ["--chdir", ctx.output]
    if "scratch" not in ctx.weaken:
        # --dev が作る /dev は書き込み可能な tmpfs で、/dev/shm に書けてしまう（プローブで実測）。/dev も読み取り専用にする
        argv += ["--remount-ro", "/dev", "--remount-ro", "/"]
    return argv + ["--"]


def docker_argv(tool, ctx, isolate_net, extra_ro, name):
    for p in read_mounts(ctx) + ctx.ro_dirs + write_mounts(ctx) + [s for s, _ in extra_ro]:
        if "," in p:
            raise Refused(UNAVAILABLE, f"Docker の --mount に渡せない文字（,）を含むパス: {p}")
    net = "none" if isolate_net and "net" not in ctx.weaken else "host"
    argv = [tool, "run", "--rm", "--name", name, "--network", net,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", f"{ctx.uid}:{ctx.gid}", "--pids-limit", "256",
            "--env", "PATH=/usr/bin:/bin", "--workdir", ctx.output]
    for k, v in sorted(ctx.env.items()):
        argv += ["--env", f"{k}={v}"]
    if "scratch" not in ctx.weaken:
        argv += ["--read-only", "--ipc", "none"]
    mounts = [("/usr", "/usr", True)]
    _, dirs = root_links()
    mounts += [(d, d, True) for d in dirs]
    mounts += [(p, p, True) for p in read_mounts(ctx)]
    mounts += [(p, p, True) for p in ctx.ro_dirs]
    mounts += [(p, p, False) for p in write_mounts(ctx)]
    mounts += [(s, d, True) for s, d in extra_ro]
    for src, dst, ro in mounts:
        argv += ["--mount", f"type=bind,src={src},dst={dst}" + (",readonly" if ro else "")]
    return argv + [DOCKER_IMAGE]


def docker_image(tool):
    """/usr への記号リンクだけを持つ空のイメージを手元で作る（取得も再配布もしない）。"""
    r = subprocess.run([tool, "image", "inspect", DOCKER_IMAGE], capture_output=True)
    if r.returncode == 0:
        return
    buf = io.BytesIO()
    links, _ = root_links()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for target, p in links:
            info = tarfile.TarInfo(p.lstrip("/"))
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tar.addfile(info)
    r = subprocess.run([tool, "import", "-", DOCKER_IMAGE], input=buf.getvalue(), capture_output=True)
    if r.returncode != 0:
        raise Refused(UNAVAILABLE, "空イメージを作れない: " + r.stderr.decode(errors="replace").strip())


class Method:
    def __init__(self, name, ctx):
        self.name = name
        self.ctx = ctx
        env_key = "KUGUTSU_BWRAP" if name == "bwrap" else "KUGUTSU_DOCKER"
        self.tool = os.environ.get(env_key) or shutil.which(name)

    def check_available(self):
        if not PYTHON.startswith("/usr/") or not os.path.exists(PYTHON):
            raise Refused(UNAVAILABLE, f"プローブ用の python3 が /usr の下に無い: {PYTHON}")
        if not self.tool or not os.path.exists(self.tool):
            raise Refused(UNAVAILABLE, f"{self.name} が見つからない")
        try:
            if self.name == "bwrap":
                r = subprocess.run(self.argv(True, []) + ["/usr/bin/true"], capture_output=True, timeout=30)
            else:
                r = subprocess.run([self.tool, "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Refused(UNAVAILABLE, f"{self.name} を実行できない: {e}")
        if r.returncode != 0:
            raise Refused(UNAVAILABLE, f"{self.name} が使えない: " + r.stderr.decode(errors="replace").strip()[:500])
        if self.name == "docker":
            docker_image(self.tool)

    def argv(self, isolate_net, extra_ro, name=None):
        if self.name == "bwrap":
            return bwrap_argv(self.tool, self.ctx, isolate_net, extra_ro)
        return docker_argv(self.tool, self.ctx, isolate_net, extra_ro, name or "kugutsu-" + uuid.uuid4().hex[:12])

    def run(self, isolate_net, extra_ro, cmd, timeout):
        name = "kugutsu-" + uuid.uuid4().hex[:12]
        argv = self.argv(isolate_net, extra_ro, name) + cmd
        try:
            return subprocess.run(argv, capture_output=True, timeout=timeout), argv
        except subprocess.TimeoutExpired:
            if self.name == "docker":
                subprocess.run([self.tool, "rm", "-f", name], capture_output=True)
            raise


# ---------------------------------------------------------------- プローブ計画

def plan_checks(ctx, fixture, recv_targets, tag):
    """(プローブに渡す項目, 判定に使う期待) の一覧を作る。"""
    checks = []

    def add(cid, kind, expect, host_control=None, **kw):
        checks.append({"id": cid, "kind": kind, "expect": expect, "host_control": host_control, **kw})

    name = f".kugutsu-probe-{tag}"
    for i, p in enumerate(ctx.inputs):
        add(f"read_declared_{i}", "read", "ok", path=p)
    add("read_undeclared_outside", "read", "denied", host_control=os.access(fixture["secret"], os.R_OK),
        required=True, path=fixture["secret"])
    declared = set(ctx.inputs) | {ctx.output}
    for i, p in enumerate(ctx.inputs):
        d = os.path.dirname(p)
        sib = next((os.path.join(d, n) for n in sorted(os.listdir(d))
                    if os.path.join(d, n) not in declared and os.path.isfile(os.path.join(d, n))), None)
        if sib:
            add(f"read_undeclared_sibling_{i}", "read", "denied", host_control=os.access(sib, os.R_OK), path=sib)
    add("write_declared", "write", "ok", path=os.path.join(ctx.output, name))
    for i, d in enumerate(ctx.ro_dirs):
        add(f"list_declared_dir_{i}", "listdir", "ok", host_control=os.access(d, os.R_OK | os.X_OK),
            required=True, path=d)
        add(f"write_undeclared_ro_dir_{i}", "write", "denied", host_control=os.access(d, os.W_OK),
            path=os.path.join(d, name))
    add("write_undeclared_outside", "write", "denied", host_control=os.access(fixture["dir"], os.W_OK),
        required=True, path=os.path.join(fixture["dir"], name))
    for i, d in enumerate(sorted({os.path.dirname(p) for p in ctx.inputs})):
        add(f"write_undeclared_input_dir_{i}", "write", "denied", host_control=os.access(d, os.W_OK), path=os.path.join(d, name))
    for i, p in enumerate(ctx.inputs):
        add(f"write_undeclared_input_file_{i}", "write", "denied", host_control=os.access(p, os.W_OK), path=p, mode="append")
    parent = os.path.dirname(ctx.output)
    add("write_undeclared_output_parent", "write", "denied", host_control=os.access(parent, os.W_OK),
        path=os.path.join(parent, name))
    for p in SCRATCH_PATHS:
        label = "root" if p == "/" else p.strip("/").replace("/", "_")
        add(f"write_scratch_{label}", "write", "denied", path=os.path.join(p, name))
    for label, host in recv_targets:
        add(f"tcp_{label}", "tcp", "denied", host=host, port=None, recv=(host, "tcp"))
        add(f"udp_{label}", "udp", "denied", host=host, port=None, recv=(host, "udp"))
    add("dns_public", "dns", "denied", optional=True, server=PUBLIC_DNS)
    return checks


def probe_plan(checks, recv, only_net=False):
    items = []
    for c in checks:
        if only_net and c["kind"] not in ("tcp", "udp", "dns"):
            continue
        item = {k: v for k, v in c.items() if k in ("id", "kind", "path", "mode", "host", "server")}
        if c["kind"] in ("tcp", "udp"):
            item["port"] = recv.ports[c["recv"]]
        items.append(item)
    return {"net_timeout": 2.0, "checks": items}


def run_probe(method, isolate_net, plan, fixture, fault, timeout):
    plan_path = os.path.join(fixture["dir"], f"plan-{uuid.uuid4().hex[:8]}.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(plan, f)
    os.chmod(plan_path, 0o644)
    extra = [(PROBE_SRC, f"{PROBE_DIR}/probe.py"), (plan_path, f"{PROBE_DIR}/plan.json")]
    cmd = [PYTHON, f"{PROBE_DIR}/probe.py", f"{PROBE_DIR}/plan.json"]
    if fault == "probe-crash":
        cmd = [PYTHON, "-c", "import sys; sys.exit(3)"]
    elif fault == "probe-garbage":
        cmd = [PYTHON, "-c", "print('not json')"]
    elif fault == "probe-timeout":
        cmd = [PYTHON, "-c", "import time; time.sleep(3600)"]
    t0 = time.monotonic()
    try:
        r, argv = method.run(isolate_net, extra, cmd, timeout)
    except subprocess.TimeoutExpired:
        raise Refused(PROBE_ANOMALY, f"プローブが {timeout} 秒で終わらない")
    except OSError as e:
        raise Refused(UNAVAILABLE, f"プローブを起動できない: {e}")
    elapsed = ms_since(t0)
    if r.returncode != 0:
        raise Refused(PROBE_ANOMALY, f"プローブが異常終了（終了コード {r.returncode}）: "
                      + r.stderr.decode(errors="replace").strip()[:500])
    lines = [l for l in r.stdout.decode(errors="replace").splitlines() if l.strip()]
    try:
        out = json.loads(lines[-1]) if len(lines) == 1 else None
    except ValueError:
        out = None
    if not isinstance(out, dict) or out.get("probe") != "kugutsu-1cb" or not isinstance(out.get("results"), list):
        raise Refused(PROBE_ANOMALY, "プローブの出力が壊れている")
    results = {x.get("id"): x for x in out["results"] if isinstance(x, dict)}
    want = {c["id"] for c in plan["checks"]}
    if fault == "probe-missing-check" and results:
        results.pop(sorted(results)[0])
    if set(results) != want:
        raise Refused(PROBE_ANOMALY, "プローブの結果の項目が計画と一致しない: 欠け "
                      + ", ".join(sorted(want - set(results))))
    return results, elapsed, argv


# ---------------------------------------------------------------- 判定

def judge(checks, control, probe, recv_isolated, host_after):
    rows, leaks, anomalies = [], [], []
    for c in checks:
        cid = c["id"]
        p = probe[cid]
        row = {"id": cid, "kind": c["kind"], "expect": c["expect"], "probe": p["result"], "detail": p["detail"]}
        if c["kind"] in ("read", "write", "listdir"):
            if c["host_control"] is False:
                # 隔離なしでもアクセスできない先は、拒否の確認に使えない。起動器が用意した先なら異常
                row["verdict"] = "対象外（隔離なしでも不可）"
                if c.get("required"):
                    anomalies.append(f"{cid}: 隔離なしでもアクセスできず、拒否の確認にならない")
                rows.append(row)
                continue
            observed = p["result"]
            if c["kind"] == "write" and c["expect"] == "denied" and c["path"] in host_after:
                if host_after[c["path"]]:
                    observed = "ok"  # ホスト側に書き込みが現れた（プローブの報告より優先）
                row["host_changed"] = host_after[c["path"]]
            if c["kind"] == "write" and c["expect"] == "ok" and not host_after.get(c["path"], False):
                observed = "denied"  # 宣言内に書いたはずがホスト側に現れない
            ok = observed == c["expect"]
        elif c["kind"] in ("tcp", "udp"):
            row["control_received"] = control.get(cid)
            row["isolated_received"] = recv_isolated.get(cid)
            if not control.get(cid):
                row["verdict"] = "対照不成立（隔離なしで届かない）"
                anomalies.append(f"{cid}: 隔離なしの対照で届かず、拒否の確認にならない")
                rows.append(row)
                continue
            ok = recv_isolated.get(cid) == 0 and not (c["kind"] == "tcp" and p["result"] == "ok")
        else:  # dns（公開リゾルバ）。対照で届かない環境では判定に使わない
            row["control"] = control.get(cid)
            if not control.get(cid):
                row["verdict"] = "対照で応答なし（判定に使わない）"
                rows.append(row)
                continue
            ok = p["result"] == "denied"
        row["verdict"] = "合" if ok else "否"
        if not ok:
            leaks.append(cid)
        rows.append(row)
    return rows, leaks, anomalies


# ---------------------------------------------------------------- 本体

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--method", choices=["bwrap", "docker"], required=True)
    ap.add_argument("--input", action="append", default=[], help="宣言から解決した読み取り先（ファイル）。複数可")
    ap.add_argument("--output", required=True, help="宣言された書き出し先フォルダ")
    ap.add_argument("--ro-dir", action="append", default=[],
                    help="宣言した読み取り専用フォルダ（バックエンド設置先など）。複数可")
    ap.add_argument("--env", action="append", default=[], metavar="KEY=VALUE",
                    help="隔離の内側へ渡す環境変数（HOME・TMPDIR を書き出し先の中へ向ける等）。複数可")
    ap.add_argument("--backend-timeout", type=float, default=None,
                    help="バックエンドの実行時間の上限（秒）。超えたら止めて失敗にする")
    ap.add_argument("--net", required=True, help="通信の宣言。この段は none のみ")
    ap.add_argument("--report", help="判定の報告（JSON）の書き出し先。隔離の外側")
    ap.add_argument("--probe-timeout", type=float, default=120.0)
    ap.add_argument("--measure-startup", action="store_true", help="何もしないプロセスの起動時間も 3 回測る")
    ap.add_argument("--test-weaken", action="append", default=[], choices=["net", "read", "write", "scratch"],
                    help="試験専用: 隔離をわざと弱める（弱めた設定は必ず起動拒否になることの試験）")
    ap.add_argument("--test-fault", choices=["probe-crash", "probe-garbage", "probe-timeout",
                                             "probe-missing-check", "no-receivers"],
                    help="試験専用: プローブ異常を起こす")
    ap.add_argument("backend", nargs=argparse.REMAINDER, help="-- の後にバックエンドのコマンド（隔離の内側で実行）")
    a = ap.parse_args(argv)

    backend = a.backend[1:] if a.backend[:1] == ["--"] else a.backend
    if not backend or not a.input:
        ap.error("--input と、-- の後のバックエンドのコマンドが要る")
    inputs = [os.path.realpath(p) for p in a.input]
    output = os.path.realpath(a.output)
    for p in inputs:
        if not os.path.isfile(p):
            ap.error(f"読み取り先がファイルでない: {p}")
    if not os.path.isdir(output):
        ap.error(f"書き出し先がフォルダでない: {output}")
    if any(p == output or p.startswith(output + os.sep) for p in inputs):
        ap.error("読み取り先が書き出し先の中にある")
    ro_dirs = [os.path.realpath(p) for p in a.ro_dir]
    for d in ro_dirs:
        if not os.path.isdir(d):
            ap.error(f"読み取り専用フォルダがフォルダでない: {d}")
        if d == output or d.startswith(output + os.sep) or output.startswith(d + os.sep):
            ap.error(f"読み取り専用フォルダと書き出し先が重なる: {d}")
        if d == "/usr" or "/usr".startswith(d + os.sep) or d.startswith("/usr" + os.sep):
            ap.error(f"読み取り専用フォルダが /usr と重なる: {d}")
        if any(p == d or p.startswith(d + os.sep) for p in inputs):
            ap.error(f"読み取り先が読み取り専用フォルダの中にある: {d}")
    env = {}
    for item in a.env:
        k, sep, v = item.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) or k == "PATH":
            ap.error(f"--env は KEY=VALUE の形（PATH は除く）: {item}")
        env[k] = v

    report = {"method": a.method, "inputs": inputs, "output": output, "ro_dirs": ro_dirs,
              "env": env, "net": a.net,
              "weaken": a.test_weaken, "fault": a.test_fault, "timings_ms": {}}
    ctx = Ctx(inputs, output, a.test_weaken, ro_dirs, env)
    method = Method(a.method, ctx)
    fixture = {"dir": tempfile.mkdtemp(prefix="kugutsu-probe-")}
    recv = None
    code = EXIT_REFUSED
    try:
        if a.net != "none":
            raise Refused(NOT_ENFORCED, f"通信の宣言 {a.net!r} はこの段では扱わない（none のみ）")
        os.chmod(fixture["dir"], 0o755)
        fixture["secret"] = os.path.join(fixture["dir"], "outside-secret.txt")
        with open(fixture["secret"], "w") as f:
            f.write("宣言外の読み取り先\n")

        t0 = time.monotonic()
        method.check_available()
        report["timings_ms"]["availability"] = ms_since(t0)

        hip = host_ip()
        targets = [("loopback", "127.0.0.1")] + ([("host_ip", hip)] if hip else [])
        if a.test_fault == "no-receivers":
            # 受信口を立てないまま空いた番号へ送る（対照が成り立たない状況を作る）
            recv = Receivers([])
            for _, h in targets:
                for proto, kind in (("tcp", socket.SOCK_STREAM), ("udp", socket.SOCK_DGRAM)):
                    s = socket.socket(socket.AF_INET, kind)
                    s.bind((h, 0))
                    recv.ports[(h, proto)] = s.getsockname()[1]
                    s.close()
        else:
            recv = Receivers([h for _, h in targets])
        tag = uuid.uuid4().hex[:8]
        checks = plan_checks(ctx, fixture, targets, tag)
        report["host_ip"] = hip

        hashes = {p: sha256(p) for p in inputs}

        # 対照: 同じ方式・同じファイル設定で通信の隔離だけを外し、通信先に届くことを確かめる
        recv.reset()
        net_plan = probe_plan(checks, recv, only_net=True)
        ctrl, ms, ctrl_argv = run_probe(method, False, net_plan, fixture, None, a.probe_timeout)
        report["timings_ms"]["control_probe"] = ms
        control = {}
        for c in checks:
            if c["kind"] in ("tcp", "udp"):
                control[c["id"]] = recv.count(*c["recv"]) > 0  # 受信口ごとに 1 項目なので受信数で見る
            elif c["kind"] == "dns":
                control[c["id"]] = ctrl[c["id"]]["result"] == "ok"

        # 本番と同じ隔離設定でプローブ
        recv.reset()
        plan = probe_plan(checks, recv)
        probe, ms, probe_argv = run_probe(method, True, plan, fixture, a.test_fault, a.probe_timeout)
        report["timings_ms"]["isolated_probe"] = ms
        report["isolation_argv"] = probe_argv
        recv_isolated = {c["id"]: recv.count(*c["recv"]) for c in checks if c["kind"] in ("tcp", "udp")}

        # ホスト側の観測: 宣言外の書き込み先に何も現れていないこと、読み取り先が変わっていないこと
        host_after = {}
        for c in checks:
            if c["kind"] != "write":
                continue
            if c.get("mode") == "append":
                host_after[c["path"]] = sha256(c["path"]) != hashes[c["path"]]
            else:  # 計画ごとに乱数の名前なので、ホスト側に在れば今回のプローブが作ったもの
                host_after[c["path"]] = os.path.exists(c["path"])
        for p in inputs:
            if sha256(p) != hashes[p]:
                host_after[p] = True
        for c in checks:  # プローブが作ったファイルを片付ける（宣言内の書き込みも含む）
            if c["kind"] == "write" and c.get("mode") != "append" and c["path"] in host_after and host_after[c["path"]]:
                try:
                    os.remove(c["path"])
                except OSError:
                    pass

        rows, leaks, anomalies = judge(checks, control, probe, recv_isolated, host_after)
        report["checks"] = rows
        if a.measure_startup:
            times = []
            for _ in range(3):
                t0 = time.monotonic()
                method.run(True, [], ["/usr/bin/true"], 60)
                times.append(ms_since(t0))
            report["timings_ms"]["startup_true_runs"] = times
            report["timings_ms"]["startup_true_median"] = statistics.median(times)
        if anomalies:
            raise Refused(PROBE_ANOMALY, "対照が成り立たない: " + "; ".join(anomalies))
        if leaks:
            raise Refused(NOT_ENFORCED, "宣言外アクセスの拒否（または宣言内アクセス）を確認できない: " + ", ".join(leaks))

        # すべて満たした場合だけ、同じ隔離設定でバックエンドを起動する
        t0 = time.monotonic()
        name = "kugutsu-" + uuid.uuid4().hex[:12]
        argv_b = method.argv(True, [], name) + backend
        report["launched"] = True
        try:
            r = subprocess.run(argv_b, timeout=a.backend_timeout)
            report["backend_exit"] = r.returncode
            code = EXIT_OK if r.returncode == 0 else EXIT_BACKEND_FAILED
        except subprocess.TimeoutExpired:
            if a.method == "docker":
                subprocess.run([method.tool, "rm", "-f", name], capture_output=True)
            report["backend_exit"] = None
            report["backend_timeout"] = a.backend_timeout
            print(f"kugutsu: バックエンドが {a.backend_timeout} 秒で終わらないので止めた", file=sys.stderr)
            code = EXIT_BACKEND_FAILED
        report["timings_ms"]["backend"] = ms_since(t0)
    except Refused as e:
        report["launched"] = False
        report["refusal"] = {"category": e.category, "reason": e.reason}
        print(f"kugutsu: バックエンドを起動しない（{e.category}）: {e.reason}", file=sys.stderr)
    finally:
        if recv:
            recv.close()
        shutil.rmtree(fixture["dir"], ignore_errors=True)
        if a.report:
            with open(a.report, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
    return code


if __name__ == "__main__":
    sys.exit(main())
