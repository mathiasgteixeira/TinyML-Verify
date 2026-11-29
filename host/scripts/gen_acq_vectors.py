"""Gera os vetores de referência C × Python da Fase 3A (firmware/hil_acq/lib/tvacq/test/vectors.txt).

Uso: python -I host/scripts/gen_acq_vectors.py <saida.txt>
Formato (uma linha por caso, campos separados por espaço):
  P kind seed k valor                       padrão determinístico
  A k rate alarm_us                         grade ideal de amostragem
  C crc n v1..vn                            CRC-32 encadeado sobre u16 LE
  M status hex                              parse de SET_MODE (status 0 = aceito, 2 = ERR_BAD_PAYLOAD)
  B hex session seq first_k flags t_first ovr missed n v1..vn lo1..lon [t1..tn]   bloco codificado
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tinyml_verify import acquisition as A  # noqa: E402

rng = random.Random(20261129)
lines = []
for kind in (A.PAT_COUNTER, A.PAT_HASH, A.PAT_EXTREMES):
    for seed in (0, 1, 0xC0FFEE, 0xFFFFFFFF):
        for k in [0, 1, 2, 7, 8, 4095, 4096, 65535, 216000, 0x7FFFFFFF, 0xFFFFFFFF] + [rng.randrange(1 << 32) for _ in range(8)]:
            lines.append(f"P {kind} {seed} {k} {A.pattern(kind, seed, k)}")
for k in [0, 1, 2, 3, 8, 9, 359, 360, 361, 216000, 1_000_000, 0xFFFFFFFF] + [rng.randrange(1 << 32) for _ in range(20)]:
    lines.append(f"A {k} 360 {A.alarm_us(k)}")
for n in (1, 2, 36, 64):
    vs = [rng.randrange(4096) for _ in range(n)]
    lines.append(f"C {A.crc32_u16_seq(vs)} {n} " + " ".join(map(str, vs)))
good = [A.Mode(), A.Mode(source=1, pattern=2, seed=5, per_block=64, diag=1), A.Mode(per_block=1)]
bad = [A.Mode(rate_hz=250), A.Mode(atten=0), A.Mode(per_block=0), A.Mode(per_block=65), A.Mode(source=2),
       A.Mode(source=1, pattern=3), A.Mode(diag=2), A.Mode(reserved=1)]
for m in good:
    lines.append(f"M 0 {m.encode().hex()}")
for m in bad:
    lines.append(f"M 2 {m.encode().hex()}")
lines.append(f"M 2 {A.Mode().encode()[:11].hex()}")
for n, diag in ((1, 0), (36, 0), (36, 1), (64, 1)):
    vs = [rng.randrange(4096) for _ in range(n)]
    lo = [rng.randrange(4) for _ in range(n)]
    ts = [rng.randrange(1 << 32) for _ in range(n)]
    flags = (A.FLAG_DIAG if diag else 0) | A.FLAG_PATTERN
    b = A.Block(0xBEEF, 123456, 987654, flags, ts[0], 3, 4, vs, lo, ts if diag else None)
    fields = [0xBEEF, 123456, 987654, flags, ts[0], 3, 4, n] + vs + lo + (ts if diag else [])
    lines.append(f"B {A.encode_block(b).hex()} " + " ".join(map(str, fields)))
Path(sys.argv[1]).write_text("\n".join(lines) + "\n", encoding="ascii")
print(f"{len(lines)} vetores")
