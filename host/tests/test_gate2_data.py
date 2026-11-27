"""O3/O4 (parte offline): identidade do modelo embutido e integridade dos vetores congelados."""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
G2 = ROOT / "tests" / "gate2"


def _load_embed():
    spec = importlib.util.spec_from_file_location("embed_model", ROOT / "host" / "scripts" / "embed_model.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_embedded_array_identical_to_tflite():
    r = _load_embed().check()
    assert r["bytes_identical"], r
    assert r["sha_matches_audit"], r
    assert r["array_size"] == r["file_size"] == 11328


def test_embed_render_roundtrip(tmp_path):
    em = _load_embed()
    data = em.MODEL.read_bytes()
    h, cc = em.render(data)
    arr, n, sha = em.parse_cc(cc)
    assert arr == data and n == len(data) and sha.hex() == hashlib.sha256(data).hexdigest()


@pytest.mark.skipif(not (G2 / "manifest.json").exists(), reason="dados do Gate 2 ainda não gerados")
def test_frozen_vectors_match_manifest():
    man = json.loads((G2 / "manifest.json").read_text(encoding="utf-8"))
    assert man["model"]["sha256"] == "a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be"
    for name, e in man["sets"].items():
        for f in (e["vectors_file"], e["ref_file"]):
            assert hashlib.sha256((G2 / f).read_bytes()).hexdigest() == e[f.split("_")[0] + "_file_sha256"], f
        V = np.load(G2 / e["vectors_file"])
        ref = np.load(G2 / e["ref_file"])
        assert V.dtype == np.int8 and V.shape == (e["n"], 187)
        assert ref.dtype == np.int8 and ref.shape == (e["n"],)
    assert {k: v["n"] for k, v in man["sets"].items()} == {"xtest": 600, "edge": 8, "random": 2000}
