#!/usr/bin/env python3
"""Kugutsu 段1c-b-1: ダミーバックエンド。

起動されたことを示す印を、引数で渡された書き出し先フォルダに 1 つ書くだけ。
試験は、この印の有無で「バックエンドが起動したか」を見る。
"""
import os
import sys

out = sys.argv[1]
with open(os.path.join(out, "dummy-backend.started"), "w", encoding="utf-8") as f:
    f.write("started\n")
