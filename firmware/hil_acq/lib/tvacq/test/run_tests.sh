#!/bin/bash
# Compila e executa os testes nativos da tvacq (Linux/WSL, gcc), com sanitizadores.
set -euo pipefail
cd "$(dirname "$0")"
OUT=$(mktemp -d)
gcc -std=gnu99 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined -I../src \
    test_tvacq.c ../src/tvacq.c -o "$OUT/test_tvacq"
"$OUT/test_tvacq" vectors.txt
rm -rf "$OUT"
