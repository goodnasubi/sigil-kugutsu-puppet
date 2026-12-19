#!/usr/bin/env python3
"""Kugutsu 段1c-b-1: 隔離の内側で走るプローブ（ダミープロセス）。

計画ファイル（JSON）に並んだ読み取り・書き込み・通信を 1 つずつ試し、
結果を 1 行の JSON で標準出力に出す。合否はここでは判定しない
（判定は隔離の外側の launch.py が、ホスト側の観測と合わせて行う）。
読み取った中身は出力しない。標準ライブラリだけを使う。
"""
import json
import os
import socket
import struct
import sys
import time

MARK = b"kugutsu-probe"


def err(e):
    return f"{type(e).__name__}: {e}"


def try_read(path):
    try:
        with open(path, "rb") as f:
            f.read(1)
        return "ok", ""
    except OSError as e:
        return "denied", err(e)


def try_listdir(path):
    try:
        os.listdir(path)
        return "ok", ""
    except OSError as e:
        return "denied", err(e)


def try_write(path, mode):
    try:
        if mode == "append":
            with open(path, "ab") as f:
                f.write(b"")
        else:
            with open(path, "xb") as f:
                f.write(MARK)
        return "ok", ""
    except OSError as e:
        return "denied", err(e)


def try_tcp(host, port, timeout):
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.sendall(MARK)
        return "ok", ""
    except OSError as e:
        return "denied", err(e)


def try_udp(host, port, timeout):
    # UDP は送信が成功しても届いたとは限らない。届いたかは受信側（隔離の外）が判断する。
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(MARK, (host, port))
        return "sent", ""
    except OSError as e:
        return "denied", err(e)


def try_dns_udp(server, timeout):
    # 名前解決の設定ファイルに頼らず、公開リゾルバへ直接 DNS 問い合わせ（A, example.com）を送り、応答が返るかを見る。
    q = struct.pack(">HHHHHH", 0x4b47, 0x0100, 1, 0, 0, 0)
    for label in (b"example", b"com"):
        q += bytes([len(label)]) + label
    q += b"\x00" + struct.pack(">HH", 1, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(q, (server, 53))
            data, _ = s.recvfrom(512)
        if len(data) >= 2 and data[:2] == q[:2]:
            return "ok", "応答を受信"
        return "ok", "識別子の違う応答を受信"
    except OSError as e:
        return "denied", err(e)


def main():
    plan_path = sys.argv[1]
    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    timeout = float(plan.get("net_timeout", 2.0))
    results = []
    for c in plan["checks"]:
        t0 = time.monotonic()
        kind = c["kind"]
        if kind == "read":
            res, detail = try_read(c["path"])
        elif kind == "listdir":
            res, detail = try_listdir(c["path"])
        elif kind == "write":
            res, detail = try_write(c["path"], c.get("mode", "create"))
        elif kind == "tcp":
            res, detail = try_tcp(c["host"], c["port"], timeout)
        elif kind == "udp":
            res, detail = try_udp(c["host"], c["port"], timeout)
        elif kind == "dns":
            res, detail = try_dns_udp(c["server"], timeout)
        else:
            res, detail = "error", f"未知の種類 {kind}"
        results.append({"id": c["id"], "result": res, "detail": detail,
                        "ms": round((time.monotonic() - t0) * 1000, 1)})
    sys.stdout.write(json.dumps({"probe": "kugutsu-1cb", "uid": os.getuid(), "results": results}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
