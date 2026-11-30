"""Verificação independente das evidências da Fase 3A, só a partir dos arquivos gravados (somente leitura).

Para cada execução principal (H-06_SP_*, H-07_S0_*) em runs/phase3a/<run_id>/:
  - reconstrói o sinal recebido de samples_u16le.bin + k_u32le.bin (+ lo_u8.bin, t_rel_us_u32le.bin);
  - recalcula o CRC-32 e compara com o CRC informado pelo DISPOSITIVO no STOP (result.json);
  - confere continuidade de k (0..N-1), contagem = samples do dispositivo, e, nas execuções SP,
    o padrão determinístico amostra a amostra;
  - recalcula as estatísticas de temporização a partir de t_rel e compara com result.json;
  - lista os SHA-256 de todos os arquivos.
Uso: python -I host/scripts/verify_phase3a_evidence.py runs/phase3a/<run_id>
"""
import gzip
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tinyml_verify import acquisition as A  # noqa: E402

run = Path(sys.argv[1])
R = json.loads((run / "results.json").read_text(encoding="utf-8"))
out = {"run": run.name, "summary": R["meta"]["summary"], "runs": {}}
all_ok = True
for d in sorted(p for p in run.iterdir() if p.is_dir()):
    res = json.loads((d / "result.json").read_text(encoding="utf-8"))
    raw = (d / "samples_u16le.bin").read_bytes()
    n = len(raw) // 2
    vals = struct.unpack(f"<{n}H", raw)
    ks = struct.unpack(f"<{n}I", (d / "k_u32le.bin").read_bytes())
    lo = (d / "lo_u8.bin").read_bytes()
    trp = d / "t_rel_us_u32le.bin"
    t_rel = struct.unpack(f"<{n}I", trp.read_bytes()) if trp.exists() else None
    mode = A.Mode(**res["mode"])
    crc = zlib.crc32(raw) & 0xFFFFFFFF
    chk = {
        "crc32_files_equals_device": crc == res["stop"]["crc32"],
        "count_equals_device_samples": n == res["stop"]["samples"] == res["max_samples"],
        "k_contiguous_from_0": list(ks) == list(range(n)),
        "lo_len_ok": len(lo) == n,
        "pattern_exact_from_files": (all(v == A.pattern(mode.pattern, mode.seed, k) for k, v in zip(ks, vals))
                                     if mode.source == A.SRC_PATTERN else None),
    }
    # cabeçalhos dos blocos, na ordem de chegada ao host
    with gzip.open(d / "blocks.jsonl.gz", "rt", encoding="utf-8") as g:
        hdrs = [json.loads(line) for line in g]
    seqs = [h["seq"] for h in hdrs]
    exp_k, cont = 0, True
    for h in hdrs:
        cont &= h["first_k"] == exp_k
        exp_k = h["first_k"] + h["n"]
    chk["blocks_seq_0_to_n_in_order"] = seqs == list(range(len(hdrs)))
    chk["blocks_no_duplicates"] = len(set(seqs)) == len(seqs)
    chk["blocks_first_k_contiguous"] = cont and exp_k == n
    chk["blocks_count_equals_device"] = len(hdrs) == res["stop"]["blocks"]
    chk["blocks_overruns_missed_zero_in_every_header"] = all(h["overruns"] == 0 and h["missed"] == 0 for h in hdrs)
    chk["blocks_arrival_monotonic"] = all(hdrs[i + 1]["t_host"] >= hdrs[i]["t_host"] for i in range(len(hdrs) - 1))
    if t_rel is not None:
        ts = A.timing_stats(list(ks), list(t_rel), mode.rate_hz)
        chk["timing_recomputed_equals_result"] = all(
            abs(ts[k] - res["timing_esp32_clock"][k]) < 1e-9 for k in ("jitter_abs_us_p99", "rate_ppm_esp32_clock", "latency_us_max"))
    ok = all(v for v in chk.values() if v is not None)
    all_ok &= ok
    out["runs"][d.name] = {"ok": ok, "checks": chk, "n": n, "source_label": res["source_label"],
                           "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}}
out["top_level_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(run.iterdir()) if p.is_file()}
print(json.dumps(out, indent=1, ensure_ascii=False))
print("CONSISTENTE" if all_ok and out["runs"] else "INCONSISTENTE")
sys.exit(0 if all_ok and out["runs"] else 1)
