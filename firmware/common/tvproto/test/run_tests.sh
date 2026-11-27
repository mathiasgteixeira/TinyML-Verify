#!/bin/bash
# Compila e executa os testes nativos do tvproto (Linux/WSL, gcc).
set -euo pipefail
cd "$(dirname "$0")"
OUT=$(mktemp -d)
gcc -std=c99 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined -I../src \
    test_tvproto.c ../src/tvproto.c -o "$OUT/test_tvproto"
"$OUT/test_tvproto" vectors.txt
rm -rf "$OUT"
