"""Investigação das divergências do Gate 2 (sem alterar firmware nem modelo).

Emula em Python, bit a bit, as 3 camadas FULLY_CONNECTED int8 por canal com duas variantes da
requantização MultiplyByQuantizedMultiplier usadas no ecossistema TFLite:
  - "double": SaturatingRoundingDoublingHighMul + RoundingDivideByPOT (gemmlowp; também ESP-NN)
  - "single": (acc * M + 2^(n-1)) >> n, int64 (TFLITE_SINGLE_ROUNDING)
e compara:
  (1) tensores intermediários da referência (BUILTIN_REF, preserve_all_tensors) × emulação;
  (2) saídas do ESP32 (comparison.csv) × LOGISTIC_da_referência(t16 emulado), usando a tabela
      t16 -> saída observada na própria referência (a LOGISTIC é função de um único int8).

Uso: python host/scripts/investigate_gate2.py runs/gate2/<run_id> [--json saida.json]
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
MODEL = ROOT / "artefatos" / "modelo_cardiaco_int8.tflite"
G2 = ROOT / "tests" / "gate2"
SETS = ("xtest", "edge", "random")
I32_MIN, I32_MAX = -(2**31), 2**31 - 1


def quantize_multiplier(real: float) -> tuple[int, int]:
    """tflite::QuantizeMultiplier (double)."""
    if real == 0.0:
        return 0, 0
    q, shift = math.frexp(real)
    q_fixed = int(round(q * (1 << 31)))  # std::round: metade para longe de zero (q>0)
    if q_fixed == (1 << 31):
        q_fixed //= 2
        shift += 1
    if shift < -31:
        return 0, 0
    return q_fixed, shift


def srdhm(a: np.ndarray, b: int) -> np.ndarray:
    """gemmlowp SaturatingRoundingDoublingHighMul (vetorizado, int64)."""
    a = a.astype(np.int64)
    ab = a * b
    nudge = np.where(ab >= 0, 1 << 30, 1 - (1 << 30))
    num = ab + nudge
    # divisão inteira truncada em direção a zero (C++), não floor
    res = np.where(num >= 0, num // (1 << 31), -((-num) // (1 << 31)))
    overflow = (a == I32_MIN) & (b == I32_MIN)
    return np.where(overflow, I32_MAX, res)


def rdbpot(x: np.ndarray, exponent: int) -> np.ndarray:
    """gemmlowp RoundingDivideByPOT."""
    if exponent == 0:
        return x
    mask = (1 << exponent) - 1
    rem = x & mask
    thr = (mask >> 1) + (x < 0)
    return (x >> exponent) + (rem > thr)


def mbqm(acc: np.ndarray, m: int, shift: int, variant: str) -> np.ndarray:
    if variant == "double":
        left = shift if shift > 0 else 0
        right = -shift if shift < 0 else 0
        return rdbpot(srdhm(acc * (1 << left), m), right)
    # single rounding (TFLITE_SINGLE_ROUNDING)
    total = 31 - shift
    rnd = np.int64(1) << (total - 1)
    return (acc.astype(np.int64) * m + rnd) >> total


def fc(x: np.ndarray, W: np.ndarray, b: np.ndarray, s_in: float, zp_in: int, s_w: np.ndarray, s_out: float,
       zp_out: int, relu: bool, variant: str) -> np.ndarray:
    acc = (x.astype(np.int64) - zp_in) @ W.astype(np.int64).T + b.astype(np.int64)
    out = np.empty_like(acc)
    for c in range(W.shape[0]):
        sw = s_w[c] if len(s_w) > 1 else s_w[0]
        m, sh = quantize_multiplier(float(s_in) * float(sw) / float(s_out))
        out[:, c] = mbqm(acc[:, c], m, sh, variant)
    out = out + zp_out
    lo = zp_out if relu else -128  # ReLU fundida: grampo em zero real = zero_point
    return np.clip(out, max(lo, -128), 127).astype(np.int8)


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    run = Path(argv[0])
    import tensorflow as tf

    it = tf.lite.Interpreter(model_path=str(MODEL), experimental_preserve_all_tensors=True,
                             experimental_op_resolver_type=tf.lite.experimental.OpResolverType.BUILTIN_REF)
    it.allocate_tensors()
    det = {d["index"]: d for d in it.get_tensor_details()}
    q = lambda i: (det[i]["quantization_parameters"]["scales"], int(det[i]["quantization_parameters"]["zero_points"][0]) if len(det[i]["quantization_parameters"]["zero_points"]) else 0)  # noqa: E731
    W1, b1, W2, b2, W3, b3 = (it.get_tensor(i) for i in (9, 8, 7, 6, 5, 4))
    (s0,), z0 = q(0)
    (s14,), z14 = q(14)
    (s15,), z15 = q(15)
    (s16,), z16 = q(16)
    sw1, sw2, sw3 = q(9)[0], q(7)[0], q(5)[0]

    V = np.concatenate([np.load(G2 / f"vectors_{s}.npy") for s in SETS])
    names = [(s, k) for s in SETS for k in range(len(np.load(G2 / f"vectors_{s}.npy")))]
    # referência: intermediários
    ref = {14: [], 15: [], 16: [], 17: []}
    inp = it.get_input_details()[0]
    for v in V:
        it.set_tensor(inp["index"], v.reshape(inp["shape"]))
        it.invoke()
        for t in ref:
            ref[t].append(it.get_tensor(t).reshape(-1).copy())
    ref = {t: np.array(a) for t, a in ref.items()}

    # ESP32 (1ª passada)
    esp = {}
    for r in csv.DictReader(open(run / "comparison.csv", encoding="utf-8")):
        if r["pass"] == "p1" and r.get("esp32_q"):
            esp[(r["set"], int(r["idx"]))] = int(r["esp32_q"])
    esp_out = np.array([esp[n] for n in names], dtype=np.int64)

    # tabela LOGISTIC da referência: t16 -> saída
    table = {}
    consistent = True
    for a, o in zip(ref[16][:, 0], ref[17][:, 0]):
        if table.setdefault(int(a), int(o)) != int(o):
            consistent = False

    res = {"n_vectors": len(V), "logistic_table_is_function": consistent, "logistic_table_size": len(table),
           "esp32_vs_ref_output_mismatch": int(np.sum(esp_out != ref[17][:, 0])), "variants": {}}
    for variant in ("double", "single"):
        h1 = fc(V, W1, b1, s0, z0, sw1, s14, z14, True, variant)
        h2 = fc(h1, W2, b2, s14, z14, sw2, s15, z15, True, variant)
        h3 = fc(h2, W3, b3, s15, z15, sw3, s16, z16, False, variant)
        covered = np.array([int(a) in table for a in h3[:, 0]])
        pred = np.array([table.get(int(a), 999) for a in h3[:, 0]])
        res["variants"][variant] = {
            "fc1_vs_ref_elements_diff": int(np.sum(h1 != ref[14])), "fc1_vectors_diff": int(np.sum(np.any(h1 != ref[14], 1))),
            "fc2_vs_ref_elements_diff": int(np.sum(h2 != ref[15])), "fc2_vectors_diff": int(np.sum(np.any(h2 != ref[15], 1))),
            "fc3_vs_ref_vectors_diff": int(np.sum(h3[:, 0] != ref[16][:, 0])),
            "logistic_table_coverage": int(covered.sum()),
            "esp32_vs_logistic_ref_of_emulated_t16_mismatch_covered": int(np.sum((pred != esp_out) & covered)),
            "max_abs_t16_diff_vs_ref": int(np.abs(h3[:, 0].astype(int) - ref[16][:, 0].astype(int)).max()),
        }
        # onde a variante difere da referência, de que camada vem a 1ª diferença?
        first = {"fc1": 0, "fc2": 0, "fc3": 0}
        for k in range(len(V)):
            if np.any(h1[k] != ref[14][k]):
                first["fc1"] += 1
            elif np.any(h2[k] != ref[15][k]):
                first["fc2"] += 1
            elif h3[k, 0] != ref[16][k, 0]:
                first["fc3"] += 1
        res["variants"][variant]["first_divergent_layer_vs_ref"] = first
        if variant == "single":
            res["divergent_vectors_detail"] = [
                {"set": names[k][0], "idx": names[k][1], "ref_t16": int(ref[16][k, 0]), "single_t16": int(h3[k, 0]),
                 "ref_out": int(ref[17][k, 0]), "esp32_out": int(esp_out[k]),
                 "logistic_ref_of_single_t16": table.get(int(h3[k, 0]))}
                for k in np.nonzero(esp_out != ref[17][:, 0])[0][:40]]
    out = json.dumps(res, indent=1, ensure_ascii=False)
    print(out)
    if "--json" in argv:
        Path(argv[argv.index("--json") + 1]).write_text(out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
