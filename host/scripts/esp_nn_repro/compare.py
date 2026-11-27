"""Compara a reprodução por código-fonte (out.bin) com o ESP32 (observado) e com o TFLite Python.

Uso: python -I host/scripts/esp_nn_repro/compare.py <out.bin> runs/gate2/<run_id> [--json saida.json]
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host"))
SETS = ("xtest", "edge", "random")

argv = sys.argv[1:]
rep = np.fromfile(argv[0], dtype=np.int8).reshape(-1, 50)
run = Path(argv[1])
names = [(s, k) for s in SETS for k in range(len(np.load(ROOT / "tests/gate2" / f"vectors_{s}.npy")))]
V = np.concatenate([np.load(ROOT / "tests/gate2" / f"vectors_{s}.npy") for s in SETS])
ref_out = np.concatenate([np.load(ROOT / "tests/gate2" / f"ref_{s}.npy") for s in SETS])
esp = {}
for r in csv.DictReader(open(run / "comparison.csv", encoding="utf-8")):
    if r["pass"] == "p1" and r.get("esp32_q"):
        esp[(r["set"], int(r["idx"]))] = int(r["esp32_q"])
esp_out = np.array([esp[n] for n in names], dtype=np.int8)

import tensorflow as tf  # noqa: E402

it = tf.lite.Interpreter(model_path=str(ROOT / "artefatos/modelo_cardiaco_int8.tflite"), experimental_preserve_all_tensors=True,
                         experimental_op_resolver_type=tf.lite.experimental.OpResolverType.BUILTIN_REF)
it.allocate_tensors()
inp = it.get_input_details()[0]
R14, R15, R16 = [], [], []
for v in V:
    it.set_tensor(inp["index"], v.reshape(inp["shape"]))
    it.invoke()
    R14.append(it.get_tensor(14).ravel().copy()); R15.append(it.get_tensor(15).ravel().copy()); R16.append(it.get_tensor(16).ravel()[0])
R14, R15, R16 = np.array(R14), np.array(R15), np.array(R16)
h1, h2, h3, y = rep[:, :32], rep[:, 32:48], rep[:, 48], rep[:, 49]

per_set = {}
off = 0
for s in SETS:
    n = len(np.load(ROOT / "tests/gate2" / f"vectors_{s}.npy"))
    sl = slice(off, off + n)
    per_set[s] = {"n": n, "repro_eq_esp32": int(np.sum(y[sl] == esp_out[sl])), "repro_eq_tflite_python": int(np.sum(y[sl] == ref_out[sl])),
                  "esp32_eq_tflite_python": int(np.sum(esp_out[sl] == ref_out[sl]))}
    off += n
res = {
    "n_vectors": len(V),
    "repro_output_vs_esp32_observed_mismatch": int(np.sum(y != esp_out)),
    "repro_output_vs_tflite_python_mismatch": int(np.sum(y != ref_out)),
    "esp32_vs_tflite_python_mismatch": int(np.sum(esp_out != ref_out)),
    "repro_vs_tflite_python_intermediates": {
        "fc1_vectors_diff": int(np.sum(np.any(h1 != R14, 1))), "fc2_vectors_diff": int(np.sum(np.any(h2 != R15, 1))),
        "fc3_vectors_diff": int(np.sum(h3 != R16)), "fc3_max_abs_diff": int(np.abs(h3.astype(int) - R16.astype(int)).max())},
    "mismatch_set_repro_vs_tflite_equals_esp32_vs_tflite": bool(np.array_equal(y != ref_out, esp_out != ref_out)),
    "per_set": per_set,
}
out = json.dumps(res, indent=1, ensure_ascii=False)
print(out)
if "--json" in argv:
    Path(argv[argv.index("--json") + 1]).write_text(out, encoding="utf-8")
