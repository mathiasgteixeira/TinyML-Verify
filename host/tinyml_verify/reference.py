"""Oráculo de referência: TFLite Python com kernels de referência (BUILTIN_REF).

Requer tensorflow (o venv do projeto usa 2.22.0rc0, a mesma versão que converteu o modelo).
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import numpy as np

MODEL_SHA256 = "a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(model_path: Path, expected_sha256: str = MODEL_SHA256):
    import tensorflow as tf

    sha = file_sha256(model_path)
    if sha != expected_sha256:
        raise RuntimeError(f"SHA-256 do modelo {sha} difere do esperado {expected_sha256}")
    it = tf.lite.Interpreter(
        model_path=str(model_path),
        experimental_op_resolver_type=tf.lite.experimental.OpResolverType.BUILTIN_REF,
    )
    it.allocate_tensors()
    return it


def _desc(d: dict) -> dict:
    scale, zp = d["quantization"]
    return {
        "dtype": np.dtype(d["dtype"]).name,
        "shape": [int(x) for x in d["shape"]],
        "scale": float(scale),
        "scale_f32_hex": struct.pack("<f", scale).hex(),
        "zero_point": int(zp),
    }


def tensor_meta(it) -> dict:
    return {"input": _desc(it.get_input_details()[0]), "output": _desc(it.get_output_details()[0])}


def run(it, vectors: np.ndarray) -> np.ndarray:
    """Executa vetores int8 (N,187) e devolve as saídas INT8 brutas (N,)."""
    i, o = it.get_input_details()[0], it.get_output_details()[0]
    if vectors.dtype != np.int8 or vectors.ndim != 2 or vectors.shape[1] != int(np.prod(i["shape"])):
        raise ValueError(f"vetores devem ser int8 (N,{int(np.prod(i['shape']))}); recebido {vectors.dtype} {vectors.shape}")
    out = np.empty(len(vectors), dtype=np.int8)
    for k, v in enumerate(vectors):
        it.set_tensor(i["index"], v.reshape(i["shape"]))
        it.invoke()
        out[k] = it.get_tensor(o["index"]).reshape(-1)[0]
    return out


def quantize_half_away(x: np.ndarray, scale: float, zero_point: int) -> np.ndarray:
    """q = clamp(round_half_away_from_zero(x/scale) + zp, -128, 127) — regra do TFLite."""
    v = np.asarray(x, dtype=np.float64) / scale
    r = np.sign(v) * np.floor(np.abs(v) + 0.5)
    return np.clip(r + zero_point, -128, 127).astype(np.int8)
