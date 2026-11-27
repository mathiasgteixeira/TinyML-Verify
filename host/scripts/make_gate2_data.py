"""Gera e congela os vetores INT8 do Gate 2 e as saídas de referência (BUILTIN_REF).

Uso: python host/scripts/make_gate2_data.py [--out tests/gate2]

Lê (somente leitura) artefatos/dataset/X_test.npy e artefatos/modelo_cardiaco_int8.tflite.
Uso EXCLUSIVO para equivalência numérica ESP32 × TFLite Python: os vetores NÃO entram em
calibração (CEGIS) nem alteram parâmetros. Os grupos 'edge' e 'random' são SINTÉTICOS e NÃO são ECG.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
from tinyml_verify import reference as R  # noqa: E402

MODEL = ROOT / "artefatos" / "modelo_cardiaco_int8.tflite"
XTEST = ROOT / "artefatos" / "dataset" / "X_test.npy"
SEED = 20261127
N_RANDOM = 2000


def edge_vectors(n: int = 187) -> tuple[np.ndarray, list[str]]:
    i = np.arange(n)
    rows = [
        ("todos_-128", np.full(n, -128)),
        ("todos_127", np.full(n, 127)),
        ("todos_0", np.zeros(n)),
        ("todos_-1", np.full(n, -1)),
        ("alternado_-128_127", np.where(i % 2 == 0, -128, 127)),
        ("rampa_-128_a_58", -128 + i),
        ("rampa_127_a_-59", 127 - i),
        ("impulso_127_em_93_base_-128", np.where(i == 93, 127, -128)),
    ]
    return np.array([r for _, r in rows], dtype=np.int16).astype(np.int8), [name for name, _ in rows]


def sha_arr(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "tests" / "gate2")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)

    import tensorflow as tf

    it = R.load(MODEL)
    meta = R.tensor_meta(it)
    s, z = meta["input"]["scale"], meta["input"]["zero_point"]

    X = np.load(XTEST, allow_pickle=False)
    sets = {
        "xtest": R.quantize_half_away(X, s, z),
        "edge": edge_vectors()[0],
        "random": np.random.default_rng(SEED).integers(-128, 128, size=(N_RANDOM, 187), dtype=np.int16).astype(np.int8),
    }
    manifest = {
        "uso": "EXCLUSIVO para equivalência numérica ESP32 × TFLite Python (Gate 2). NÃO usar em calibração/CEGIS.",
        "model": {"path": MODEL.relative_to(ROOT).as_posix(), "sha256": R.file_sha256(MODEL)},
        "reference": {"engine": "tf.lite.Interpreter", "op_resolver": "BUILTIN_REF", "tensorflow": tf.__version__,
                      "numpy": np.__version__},
        "tensor_meta": meta,
        "sets": {},
    }
    for name, V in sets.items():
        assert V.dtype == np.int8 and V.shape[1] == 187
        ref = R.run(it, V)
        np.save(a.out / f"vectors_{name}.npy", V, allow_pickle=False)
        np.save(a.out / f"ref_{name}.npy", ref, allow_pickle=False)
        entry = {
            "n": int(len(V)),
            "vectors_file": f"vectors_{name}.npy",
            "vectors_file_sha256": R.file_sha256(a.out / f"vectors_{name}.npy"),
            "vectors_data_sha256": sha_arr(V),
            "ref_file": f"ref_{name}.npy",
            "ref_file_sha256": R.file_sha256(a.out / f"ref_{name}.npy"),
            "ref_data_sha256": sha_arr(ref),
            "ref_output_range": [int(ref.min()), int(ref.max())],
            "ref_output_distinct": int(len(np.unique(ref))),
        }
        if name == "xtest":
            entry["origem"] = "artefatos/dataset/X_test.npy (sha256 " + R.file_sha256(XTEST) + ")"
            entry["quantizacao"] = "q = clamp(round_half_away_from_zero(x/scale) + zp, -128, 127); scale/zp do tensor de entrada"
            entry["natureza"] = "janelas MIT-BIH reais do conjunto de teste, quantizadas"
            v = X / s
            entry["empates_de_arredondamento"] = int(np.sum(np.abs(v - np.floor(v) - 0.5) < 1e-9))
        elif name == "edge":
            entry["natureza"] = "SINTÉTICO — padrões extremos; NÃO é ECG"
            entry["nomes"] = edge_vectors()[1]
        else:
            entry["natureza"] = "SINTÉTICO — int8 uniforme; NÃO é ECG"
            entry["gerador"] = f"numpy.random.default_rng({SEED}).integers(-128, 128, (2000,187), int16) -> int8"
        manifest["sets"][name] = entry
        print(f"{name}: n={len(V)} vetores sha={entry['vectors_data_sha256'][:16]} ref sha={entry['ref_data_sha256'][:16]} "
              f"faixa={entry['ref_output_range']}")
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
