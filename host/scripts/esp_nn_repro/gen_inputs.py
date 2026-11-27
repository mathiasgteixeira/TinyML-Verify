"""Gera as entradas da reprodução por código-fonte (params.h e vectors.bin).

Parâmetros lidos do .tflite ORIGINAL via Interpreter (somente leitura); vetores = arquivos
congelados de tests/gate2 na ordem xtest, edge, random.

Uso: python -I host/scripts/esp_nn_repro/gen_inputs.py <dir_saida>
"""
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host"))
from tinyml_verify import reference as R  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
it = R.load(ROOT / "artefatos" / "modelo_cardiaco_int8.tflite")
det = {d["index"]: d for d in it.get_tensor_details()}


def qp(i):
    p = det[i]["quantization_parameters"]
    return [float(x) for x in p["scales"]], [int(x) for x in p["zero_points"]]


def f32bits(xs):
    return ", ".join(f"0x{struct.unpack('<I', struct.pack('<f', x))[0]:08x}u" for x in xs)


def carr(name, ctype, a):
    a = np.asarray(a).ravel()
    return f"static const {ctype} {name}[{a.size}] = {{{', '.join(str(int(v)) for v in a)}}};\n"


lines = ["// GERADO por gen_inputs.py a partir de artefatos/modelo_cardiaco_int8.tflite (SHA-256 "
         f"{R.file_sha256(ROOT / 'artefatos' / 'modelo_cardiaco_int8.tflite')})\n#pragma once\n#include <stdint.h>\n"]
for name, idx in (("W1", 9), ("B1", 8), ("W2", 7), ("B2", 6), ("W3", 5), ("B3", 4)):
    t = it.get_tensor(idx)
    lines.append(carr(name, "int8_t" if name[0] == "W" else "int32_t", t))
    if name[0] == "W":
        s, _ = qp(idx)
        lines.append(f"static const uint32_t S{name}_bits[{len(s)}] = {{{f32bits(s)}}};\n")
for name, idx in (("IN", 0), ("A1", 14), ("A2", 15), ("A3", 16), ("OUT", 17)):
    (s,), (z,) = qp(idx)
    lines.append(f"static const uint32_t S_{name}_bits = {f32bits([s])}; static const int32_t Z_{name} = {z};\n")
(out / "params.h").write_text("".join(lines), encoding="ascii", newline="\n")

V = np.concatenate([np.load(ROOT / "tests" / "gate2" / f"vectors_{s}.npy") for s in ("xtest", "edge", "random")])
V.astype(np.int8).tofile(out / "vectors.bin")
print(f"params.h e vectors.bin ({len(V)} vetores) em {out}")
