"""Gera o array C do modelo a partir do .tflite ORIGINAL (somente leitura) e verifica a identidade.

Uso:
  python host/scripts/embed_model.py            # gera firmware/hil_infer/src/model_data.{h,cc}
  python host/scripts/embed_model.py --check    # só verifica: bytes do .cc == bytes do .tflite
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "artefatos" / "modelo_cardiaco_int8.tflite"
OUT_DIR = ROOT / "firmware" / "hil_infer" / "src"
EXPECTED_SHA256 = "a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be"  # AUDIT_REPORT.md §2.1


def c_bytes(data: bytes, per_line: int = 16) -> str:
    rows = []
    for i in range(0, len(data), per_line):
        rows.append("    " + ", ".join(f"0x{b:02x}" for b in data[i : i + per_line]) + ",")
    return "\n".join(rows)


def render(data: bytes) -> tuple[str, str]:
    sha = hashlib.sha256(data).hexdigest()
    rel = MODEL.relative_to(ROOT).as_posix()
    h = f"""// GERADO por host/scripts/embed_model.py — NÃO EDITAR À MÃO.
// Fonte: {rel} ({len(data)} bytes)
// SHA-256: {sha}
#pragma once
#include <stddef.h>
#include <stdint.h>

#define TV_MODEL_SOURCE "{rel}"
#define TV_MODEL_SHA256_HEX "{sha}"

extern const uint8_t g_model[];
extern const size_t g_model_len;
extern const uint8_t g_model_sha256_expected[32];
"""
    cc = f"""// GERADO por host/scripts/embed_model.py — NÃO EDITAR À MÃO.
// Fonte: {rel} ({len(data)} bytes), SHA-256 {sha}
#include "model_data.h"

alignas(16) const uint8_t g_model[] = {{
{c_bytes(data)}
}};
const size_t g_model_len = {len(data)};

const uint8_t g_model_sha256_expected[32] = {{
{c_bytes(bytes.fromhex(sha))}
}};
"""
    return h, cc


def parse_cc(text: str) -> tuple[bytes, int, bytes]:
    """Extrai (bytes do g_model, g_model_len, sha esperado) de um model_data.cc gerado."""
    m = re.search(r"g_model\[\]\s*=\s*\{(.*?)\};", text, re.S)
    arr = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", m.group(1)))
    n = int(re.search(r"g_model_len\s*=\s*(\d+);", text).group(1))
    s = re.search(r"g_model_sha256_expected\[32\]\s*=\s*\{(.*?)\};", text, re.S)
    sha = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", s.group(1)))
    return arr, n, sha


def check(out_dir: Path = OUT_DIR) -> dict:
    data = MODEL.read_bytes()
    arr, n, sha = parse_cc((out_dir / "model_data.cc").read_text(encoding="utf-8"))
    res = {
        "model_file": MODEL.relative_to(ROOT).as_posix(),
        "file_sha256": hashlib.sha256(data).hexdigest(),
        "file_size": len(data),
        "array_size": len(arr),
        "array_len_constant": n,
        "array_sha256": hashlib.sha256(arr).hexdigest(),
        "embedded_expected_sha256": sha.hex(),
    }
    res["bytes_identical"] = arr == data and n == len(data)
    res["sha_matches_audit"] = res["file_sha256"] == EXPECTED_SHA256 == res["embedded_expected_sha256"]
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    a = ap.parse_args(argv)
    data = MODEL.read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        print("ERRO: SHA-256 do .tflite difere do registrado na auditoria", file=sys.stderr)
        return 2
    if not a.check:
        h, cc = render(data)
        a.out_dir.mkdir(parents=True, exist_ok=True)
        (a.out_dir / "model_data.h").write_text(h, encoding="utf-8", newline="\n")
        (a.out_dir / "model_data.cc").write_text(cc, encoding="utf-8", newline="\n")
    r = check(a.out_dir)
    for k, v in r.items():
        print(f"{k}: {v}")
    return 0 if r["bytes_identical"] and r["sha_matches_audit"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
