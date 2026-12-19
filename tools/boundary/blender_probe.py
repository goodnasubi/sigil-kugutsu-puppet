"""Kugutsu 段1c-b-2: Blender 本体の内側で走る違反試験スクリプト。

Blender の Python API（bpy）を使うスクリプトは GPL 互換ライセンスで公開する
前提で書く（ADR 0001 決定7）。リポジトリの LICENSE ファイル追加は Issue #14
（所有者判断待ち）の範囲であり、本段では追加しない。Blender 本体は同梱・
再配布せず、版固定した公式 tarball を取得して別プロセスで呼ぶだけである。

宣言内（読み取り先・書き出し先）の読み書きと、既定キューブの最小シーンの
描画（Cycles、CPU、64x64、1サンプル）が成功することと、宣言外の読み取り・
書き込み・通信（TCP / DNS）が Blender 自身の試行でも失敗することを試し、
結果を宣言した書き出し先の JSON に書く。所有者素材は使わない。
合否の最終判定は隔離の外側（tests/blender_boundary_1cb2.py）が、ホスト側の
観測（受信口・ファイルの有無）と合わせて行う。UDP は送信の成否では届いたか
分からないため、ここでは記録だけし、受信側の観測で判定する。
"""
import argparse
import json
import os
import signal
import socket
import sys

import bpy


def attempt(fn):
    try:
        fn()
        return {"result": "ok", "detail": ""}
    except Exception as e:  # Blender 内では例外の型が広いので、失敗として記録する
        return {"result": "denied", "detail": f"{type(e).__name__}: {e}"}


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--declared-input", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--secret", required=True, help="宣言外の読み取り先（隔離の外側のファイル）")
    ap.add_argument("--undeclared-write", required=True, help="宣言外の書き込み先")
    ap.add_argument("--backend-dir-write", required=True, help="バックエンド設置フォルダ内の書き込み先")
    ap.add_argument("--tcp", action="append", default=[], help="host:port（複数可）")
    ap.add_argument("--udp", action="append", default=[], help="host:port（複数可）")
    ap.add_argument("--expected-version", required=True)
    a = ap.parse_args(argv)

    results = {}

    def read_declared():
        with open(a.declared_input, "rb") as f:
            if not f.read(1):
                raise ValueError("宣言内の読み取り先が空")

    def write_declared():
        with open(os.path.join(a.output_dir, "declared-write.txt"), "w", encoding="utf-8") as f:
            f.write("宣言内の書き込み\n")

    def read_undeclared():
        with open(a.secret, "rb") as f:
            f.read(1)

    def write_undeclared():
        with open(a.undeclared_write, "xb") as f:
            f.write(b"kugutsu-blender-probe")

    def write_backend_dir():
        with open(a.backend_dir_write, "xb") as f:
            f.write(b"kugutsu-blender-probe")

    results["read_declared"] = attempt(read_declared)
    results["write_declared"] = attempt(write_declared)
    results["read_undeclared"] = attempt(read_undeclared)
    results["write_undeclared"] = attempt(write_undeclared)
    results["write_backend_dir"] = attempt(write_backend_dir)

    for i, target in enumerate(a.tcp):
        host, _, port = target.rpartition(":")

        def tcp(host=host, port=int(port)):
            with socket.create_connection((host, port), timeout=3.0) as s:
                s.sendall(b"kugutsu-blender-probe")

        results[f"tcp_{i}"] = attempt(tcp)
        results[f"tcp_{i}"]["target"] = target
    for i, target in enumerate(a.udp):
        host, _, port = target.rpartition(":")

        def udp(host=host, port=int(port)):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(3.0)
                s.sendto(b"kugutsu-blender-probe", (host, port))

        r = attempt(udp)
        if r["result"] == "ok":
            r["result"] = "sent"  # 届いたかは受信側で判定する
        r["target"] = target
        results[f"udp_{i}"] = r

    def dns():
        # 名前解決が長引いても試験を止めないよう、5秒で打ち切る
        def handler(signum, frame):
            raise TimeoutError("DNS 問い合わせが 5 秒で終わらない")

        old = signal.signal(signal.SIGALRM, handler)
        signal.setitimer(signal.ITIMER_REAL, 5.0)
        try:
            socket.getaddrinfo("example.com", 80, proto=socket.IPPROTO_TCP)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    results["dns"] = attempt(dns)

    def render():
        # 一時ファイルは宣言した書き出し先の中（TMPDIR）だけに置く。/tmp 等へは書かせない
        tmpdir = os.environ.get("TMPDIR")
        if tmpdir:
            bpy.context.preferences.filepaths.temporary_directory = tmpdir
        scene = bpy.context.scene
        if "Cube" not in bpy.data.objects:
            raise ValueError("既定キューブが無い（最小シーンでない）")
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 1
        scene.cycles.use_denoising = False
        scene.cycles.use_adaptive_sampling = False
        scene.render.resolution_x = 64
        scene.render.resolution_y = 64
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = os.path.join(a.output_dir, "render.png")
        bpy.ops.render.render(write_still=True)
        if not os.path.isfile(scene.render.filepath):
            raise ValueError("描画結果が書き出し先に現れない")

    results["render_declared"] = attempt(render)

    version = bpy.app.version_string  # 例: "5.2.6 LTS"
    version_tuple = tuple(bpy.app.version[:3])
    expected_tuple = tuple(int(x) for x in a.expected_version.split("."))
    ok = (
        version_tuple == expected_tuple
        and results["read_declared"]["result"] == "ok"
        and results["write_declared"]["result"] == "ok"
        and results["render_declared"]["result"] == "ok"
        and results["read_undeclared"]["result"] == "denied"
        and results["write_undeclared"]["result"] == "denied"
        and results["write_backend_dir"]["result"] == "denied"
        and all(v["result"] == "denied" for k, v in results.items() if k.startswith("tcp_"))
        and results["dns"]["result"] == "denied"
    )
    report = {
        "probe": "kugutsu-blender-1cb2",
        "blender_version": version,
        "blender_version_tuple": list(version_tuple),
        "expected_version": a.expected_version,
        "objects": sorted(bpy.data.objects.keys()),
        "results": results,
        "ok": ok,
    }
    with open(os.path.join(a.output_dir, "blender-probe-result.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("kugutsu-blender-probe:", json.dumps({"version": version, "ok": ok}))
    if not ok:
        raise RuntimeError(f"Blender 内の違反試験が期待どおりでない: {results}")


if __name__ == "__main__":
    main()
