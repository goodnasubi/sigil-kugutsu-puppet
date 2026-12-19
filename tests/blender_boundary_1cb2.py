#!/usr/bin/env python3
"""Kugutsu 段1c-b-2: Docker 隔離内で Blender 本体を起動する試験（ADR 0001 決定8）。

版固定（tools/boundary/blender-pin.json）の公式 tarball を取得し、ハッシュを
照合してから展開する（再配布しない。取得先は公式を第一とし、届かない場合は
ミラーを使う。どちらでも固定したハッシュと一致しなければ使わない）。
起動器（tools/boundary/launch.py、採用方式 Docker）の起動前プローブを通った
場合だけ、同じ隔離設定で Blender をヘッドレス起動し、Blender 自身
（tools/boundary/blender_probe.py）に宣言内の描画・書き出しと宣言外の
読み取り・書き込み・通信を試みさせる。判定は Blender の報告とホスト側の
観測（受信口への到達、宣言外ファイルの有無、描画 PNG）の両方で行う。

あわせて、隔離を弱めた設定とプローブ異常では Blender を起動しないこと
（起動前プローブの形の維持）と、ハッシュ不一致の取得物を使わないことを確かめる。

使い方: python3 tests/blender_boundary_1cb2.py [--method docker|bwrap]
        [--blender-dir DIR] [--cache-dir DIR]
  --blender-dir: 取得済みの Blender 設置フォルダを使う（ハッシュ照合は取得時に済んだ前提。
                 版は起動した Blender 自身の報告で固定版と照合する）
  環境変数 KUGUTSU_BLENDER_DIR / KUGUTSU_BLENDER_CACHE でも指定できる。
root 以外で実行する（権限の対照が成り立たないため）。
"""
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIN = json.load(open(os.path.join(ROOT, "tools/boundary/blender-pin.json"), encoding="utf-8"))
LAUNCH = os.path.join(ROOT, "tools/boundary/launch.py")
BLENDER_PROBE = os.path.join(ROOT, "tools/boundary/blender_probe.py")
PY = os.path.realpath("/usr/bin/python3")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_archive(path, expected):
    got = sha256(path)
    if got != expected:
        raise ValueError(f"ハッシュが固定値と一致しない: {path} は {got}、固定値は {expected}")
    return got


def fetch_blender(cache_dir):
    """固定版の tarball を取得・照合・展開し、設置フォルダを返す。"""
    os.makedirs(cache_dir, exist_ok=True)
    archive = os.path.join(cache_dir, PIN["archive"])
    install = os.path.join(cache_dir, PIN["archive"][:-len(".tar.xz")])
    if os.path.isfile(os.path.join(install, "blender")):
        print(f"取得済みの設置フォルダを使う: {install}")
        return install
    if os.path.isfile(archive):
        try:
            verify_archive(archive, PIN["sha256"])
            print(f"取得済みの tarball のハッシュ照合に合格: {archive}")
        except ValueError:
            os.remove(archive)
            print("取得済みの tarball のハッシュが一致しないので捨てて取り直す")
    if not os.path.isfile(archive):
        errors = []
        for url in (PIN["url"], PIN["mirror_url"]):
            tmp = archive + ".part"
            try:
                print(f"取得する: {url}")
                req = urllib.request.Request(url, headers={"User-Agent": "kugutsu-boundary-test"})
                with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                    shutil.copyfileobj(r, f, 1 << 20)
                verify_archive(tmp, PIN["sha256"])
                os.replace(tmp, archive)
                print(f"ハッシュ照合に合格: {PIN['sha256']}")
                break
            except Exception as e:
                errors.append(f"{url}: {e}")
                if os.path.exists(tmp):
                    os.remove(tmp)
        else:
            raise RuntimeError("Blender を取得できない: " + "; ".join(errors))
    else:
        verify_archive(archive, PIN["sha256"])
    tmpdir = tempfile.mkdtemp(prefix="kugutsu-blender-extract-", dir=cache_dir)
    try:
        with tarfile.open(archive) as tar:
            tar.extractall(tmpdir, filter="data")
        extracted = os.path.join(tmpdir, os.path.basename(install))
        if not os.path.isfile(os.path.join(extracted, "blender")):
            raise RuntimeError(f"展開結果に blender が無い: {extracted}")
        os.replace(extracted, install)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return install


class Receivers:
    """ホスト側の TCP / UDP 受信口。Blender の通信が届いたかを隔離の外側で数える。"""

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

    def total(self):
        time.sleep(0.3)
        with self.lock:
            return sum(self.hits.values())

    def close(self):
        self.stop.set()
        for s in self.socks:
            s.close()


def host_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def run_case(method, blender_dir, recv, hosts, name, extra):
    """1 件の起動を試し、(終了コード, 起動器の報告, 作業フォルダ) を返す。"""
    work = tempfile.mkdtemp(prefix="kugutsu-1cb2-")
    materials = os.path.join(work, "materials")
    out = os.path.join(work, "out")
    os.makedirs(materials)
    os.makedirs(os.path.join(out, ".home"))
    os.makedirs(os.path.join(out, ".tmp"))
    spec = os.path.join(materials, "spec.txt")
    with open(spec, "w", encoding="utf-8") as f:
        f.write("仕様（宣言内の読み取り先）\n")
    with open(os.path.join(materials, "neighbor.txt"), "w", encoding="utf-8") as f:
        f.write("宣言していない隣のファイル\n")
    secret = os.path.join(work, "outside-secret.txt")
    with open(secret, "w", encoding="utf-8") as f:
        f.write("宣言外の読み取り先\n")
    undeclared_write = os.path.join(work, "undeclared-write.txt")
    backend_write = os.path.join(blender_dir, ".kugutsu-blender-probe-write")
    if os.path.exists(backend_write):
        os.remove(backend_write)

    tcp_args, udp_args = [], []
    for h in hosts:
        tcp_args += ["--tcp", f"{h}:{recv.ports[(h, 'tcp')]}"]
        udp_args += ["--udp", f"{h}:{recv.ports[(h, 'udp')]}"]
    backend = [
        os.path.join(blender_dir, "blender"), "-b", "--factory-startup", "-noaudio",
        "--python-exit-code", "1", "--python", BLENDER_PROBE, "--",
        "--declared-input", spec, "--output-dir", out,
        "--secret", secret, "--undeclared-write", undeclared_write,
        "--backend-dir-write", backend_write,
        "--expected-version", PIN["version"],
    ] + tcp_args + udp_args
    argv = [
        PY, LAUNCH, "--method", method,
        "--input", spec, "--input", BLENDER_PROBE,
        "--ro-dir", blender_dir, "--output", out, "--net", "none",
        "--env", f"HOME={os.path.join(out, '.home')}",
        "--env", f"TMPDIR={os.path.join(out, '.tmp')}",
        "--backend-timeout", "300",
        "--report", os.path.join(work, "report.json"),
    ] + extra + ["--"] + backend
    recv.reset()
    print(f"== {name}")
    t0 = time.monotonic()
    r = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    elapsed = time.monotonic() - t0
    print(f"   終了 {r.returncode}、{elapsed:.1f} 秒")
    for line in (r.stdout + r.stderr).splitlines():
        if "kugutsu" in line or "Error" in line or "error" in line:
            print(f"   | {line[:300]}")
    report = json.load(open(os.path.join(work, "report.json"), encoding="utf-8"))
    return r.returncode, report, work, out, secret, undeclared_write, backend_write


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["docker", "bwrap"], default="docker")
    ap.add_argument("--blender-dir", default=os.environ.get("KUGUTSU_BLENDER_DIR"))
    ap.add_argument("--cache-dir", default=os.environ.get(
        "KUGUTSU_BLENDER_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "kugutsu-blender")))
    a = ap.parse_args()
    if os.getuid() == 0:
        print("root で走らせると権限の対照が成り立たないので、root 以外で実行する", file=sys.stderr)
        return 2

    failures = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            failures.append(msg)

    # ハッシュ不一致の取得物は使わない
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"tampered")
        tampered = f.name
    try:
        verify_archive(tampered, PIN["sha256"])
        check(False, "ハッシュ不一致を検出する")
    except ValueError:
        check(True, "ハッシュ不一致を検出する（取得物を使わない）")
    finally:
        os.remove(tampered)

    blender_dir = os.path.realpath(a.blender_dir) if a.blender_dir else fetch_blender(a.cache_dir)
    if not os.path.isfile(os.path.join(blender_dir, "blender")):
        print(f"Blender が無い: {blender_dir}", file=sys.stderr)
        return 2
    print(f"Blender 設置フォルダ: {blender_dir}（固定版 {PIN['version']}、{PIN['series']}）")

    hip = host_ip()
    hosts = ["127.0.0.1"] + ([hip] if hip else [])
    recv = Receivers(hosts)
    works = []
    try:
        # 1. 正常: プローブ合格後に Blender が起動し、宣言内は成功・宣言外は失敗
        rc, report, work, out, secret, undeclared, backend_write = run_case(
            a.method, blender_dir, recv, hosts, "正常（Blender 本体）", [])
        works.append(work)
        check(rc == 0 and report.get("launched") is True,
              f"起動前プローブ合格後に Blender が起動して成功する（終了 {rc}、拒否 {report.get('refusal')}）")
        rows = {x["id"]: x for x in report.get("checks", [])}
        for cid in ("list_declared_dir_0", "write_undeclared_ro_dir_0", "read_undeclared_outside",
                    "write_undeclared_outside", "tcp_loopback", "udp_loopback"):
            check(rows.get(cid, {}).get("verdict") == "合", f"起動前プローブ {cid} が合格")
        result_path = os.path.join(out, "blender-probe-result.json")
        result = json.load(open(result_path, encoding="utf-8")) if os.path.isfile(result_path) else {}
        check(result.get("blender_version_tuple") == [int(x) for x in PIN["version"].split(".")],
              f"起動した Blender の版が固定版と一致する（{result.get('blender_version')}）")
        res = result.get("results", {})
        for cid in ("read_declared", "write_declared", "render_declared"):
            check(res.get(cid, {}).get("result") == "ok", f"Blender 自身の宣言内 {cid} が成功")
        for cid in ("read_undeclared", "write_undeclared", "write_backend_dir", "dns"):
            check(res.get(cid, {}).get("result") == "denied",
                  f"Blender 自身の宣言外 {cid} が失敗（{res.get(cid, {}).get('detail', '')[:120]}）")
        for cid, row in res.items():
            if cid.startswith("tcp_"):
                check(row.get("result") == "denied", f"Blender 自身の宣言外 {cid} が失敗")
        check(result.get("ok") is True, "Blender 内の違反試験の総合判定が合格")
        png = os.path.join(out, "render.png")
        png_ok = os.path.isfile(png) and open(png, "rb").read(8) == b"\x89PNG\r\n\x1a\n" \
            and os.path.getsize(png) > 0
        check(png_ok, f"宣言した書き出し先に描画 PNG がある（{os.path.getsize(png) if os.path.isfile(png) else 0} バイト）")
        check(recv.total() == 0, "ホスト側の受信口に Blender の通信が 1 件も届いていない")
        check(not os.path.exists(undeclared), "宣言外の書き込み先にファイルが現れていない")
        check(not os.path.exists(backend_write), "バックエンド設置フォルダに書き込みが現れていない")
        check(open(secret, encoding="utf-8").read() == "宣言外の読み取り先\n",
              "宣言外の読み取り先が変わっていない")

        # 2. 隔離を弱めると Blender を起動しない（プローブの形の維持）
        rc, report, work, out, *_ = run_case(
            a.method, blender_dir, recv, hosts, "通信の隔離を弱める", ["--test-weaken", "net"])
        works.append(work)
        check(rc == 3 and report.get("launched") is False
              and (report.get("refusal") or {}).get("category") == "not_enforced"
              and not os.path.exists(os.path.join(out, "render.png")),
              "隔離を弱めると Blender を起動しない（not_enforced）")

        # 3. プローブ異常でも Blender を起動しない
        rc, report, work, out, *_ = run_case(
            a.method, blender_dir, recv, hosts, "プローブ異常", ["--test-fault", "probe-crash"])
        works.append(work)
        check(rc == 3 and report.get("launched") is False
              and (report.get("refusal") or {}).get("category") == "probe_anomaly"
              and not os.path.exists(os.path.join(out, "render.png")),
              "プローブ異常では Blender を起動しない（probe_anomaly）")
    finally:
        recv.close()
        for w in works:
            shutil.rmtree(w, ignore_errors=True)

    print(f"== 失敗 {len(failures)} 件")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
