"""Gera firmware/common/tvproto/test/vectors.txt (vetores de referência C ↔ Python).

Uso: python host/scripts/gen_vectors.py [saida]
Formato por linha: nome version type request_id payload_hex|- frame_hex
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tinyml_verify.protocol import crc16_ccitt_false, encode  # noqa: E402

assert crc16_ccitt_false(b"123456789") == 0x29B1, "CRC-16/CCITT-FALSE fora do padrão"

CASES = [
    ("ping_empty", 1, 0x01, 0x0000, b""),
    ("ping_abc", 1, 0x01, 0x1234, b"abc"),
    ("get_info", 1, 0x02, 0x0001, b""),
    ("get_status", 1, 0x03, 0xFFFF, b""),
    ("payload_with_sync", 1, 0x01, 0x00A5, bytes([0xA5, 0x5A, 0xA5, 0x5A, 0x00, 0xFF])),
    ("infer_187", 1, 0x10, 0x0102, bytes((i * 37 - 128) & 0xFF for i in range(187))),
    ("version2", 2, 0x01, 0x0007, b""),
    ("error_resp", 1, 0xFF, 0x0042, bytes([0x04, 0x10])),
    ("max_payload", 1, 0x01, 0x0200, bytes(i & 0xFF for i in range(512))),
]

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "firmware/common/tvproto/test/vectors.txt"
lines = ["# nome version type request_id payload_hex frame_hex  (gerado por host/scripts/gen_vectors.py)",
         "# ancora: crc16_ccitt_false('123456789') = 0x29B1"]
for name, ver, typ, rid, pl in CASES:
    lines.append(f"{name} {ver} {typ} {rid} {pl.hex() or '-'} {encode(typ, rid, pl, version=ver).hex()}")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
print(f"{len(CASES)} vetores escritos em {out}")
