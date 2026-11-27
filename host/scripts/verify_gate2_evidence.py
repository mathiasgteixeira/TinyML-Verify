"""Confere a consistência das evidências do Gate 2 (somente leitura).

Uso: python -I host/scripts/verify_gate2_evidence.py runs/gate2/<run_id>
Checa: dados congelados íntegros e iguais aos do manifest usado na execução; contagens por grupo em
comparison.csv == results.json; divergências == investigation.json; build_id da execução == commit do
firmware; firmware/ inalterado entre esse commit e HEAD (exceto nada); hashes dos arquivos.
"""
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
run = Path(sys.argv[1])
R = json.loads((run / "results.json").read_text(encoding="utf-8"))
res = {r["id"]: r for r in R["results"]}
out = {"run": run.name, "summary": R["meta"]["summary"]}

man_sha = hashlib.sha256((ROOT / "tests/gate2/manifest.json").read_bytes()).hexdigest()
out["manifest_sha256_matches_run"] = man_sha == R["meta"]["data_manifest_sha256"]
man = json.loads((ROOT / "tests/gate2/manifest.json").read_text(encoding="utf-8"))
out["frozen_files_intact"] = all(
    hashlib.sha256((ROOT / "tests/gate2" / e[f]).read_bytes()).hexdigest() == e[f + "_sha256"]
    for e in man["sets"].values() for f in ("vectors_file", "ref_file"))

rows = list(csv.DictReader(open(run / "comparison.csv", encoding="utf-8")))
cnt = Counter((r["pass"], r["set"]) for r in rows)
neq = Counter((r["pass"], r["set"]) for r in rows if r.get("equal") == "0")
out["rows_per_pass_set"] = {f"{p}/{s}": n for (p, s), n in sorted(cnt.items())}
out["mismatch_per_pass_set"] = {f"{p}/{s}": n for (p, s), n in sorted(neq.items())}
expect = {("p1", "xtest"): res["G03"]["result"]["n_mismatch"], ("p1", "edge"): res["G04a"]["result"]["n_mismatch"],
          ("p1", "random"): res["G04b"]["result"]["n_mismatch"]}
out["csv_matches_results"] = all(neq.get(k, 0) == v for k, v in expect.items())
out["crc_all_equal_in_csv"] = all(r["input_crc32_host"] == r["input_crc32_esp32"] for r in rows if r.get("input_crc32_host"))

inv = run / "investigation.json"
if inv.exists():
    I = json.loads(inv.read_text(encoding="utf-8"))
    out["investigation_mismatch_equals_p1"] = I["esp32_vs_ref_output_mismatch"] == sum(expect.values())
    out["investigation_double_explains_all_esp32"] = I["variants"]["double"]["esp32_vs_logistic_ref_of_emulated_t16_mismatch_covered"] == 0
    out["investigation_single_equals_ref_all_layers"] = (I["variants"]["single"]["fc1_vectors_diff"] == 0
                                                         and I["variants"]["single"]["fc2_vectors_diff"] == 0
                                                         and I["variants"]["single"]["fc3_vs_ref_vectors_diff"] == 0)

src = run / "source_investigation" / "source_repro_comparison.json"
if src.exists():
    S = json.loads(src.read_text(encoding="utf-8"))
    out["source_repro_equals_esp32_all"] = S["repro_output_vs_esp32_observed_mismatch"] == 0
    out["source_repro_mismatch_set_equals_esp32"] = S["mismatch_set_repro_vs_tflite_equals_esp32_vs_tflite"]

build = res["G01"]["info"]["build_id"]
git = r"C:\Program Files\Git\cmd\git.exe"
full = subprocess.run([git, "rev-parse", build.split("-")[0]], cwd=ROOT, capture_output=True, text=True).stdout.strip()
diff = subprocess.run([git, "diff", "--stat", full, "HEAD", "--", "firmware/hil_infer", "firmware/common"],
                      cwd=ROOT, capture_output=True, text=True).stdout.strip()
out["build_id"] = build
out["build_commit"] = full
out["build_clean"] = not build.endswith("-dirty")
out["firmware_unchanged_since_build_commit"] = diff == ""
out["sha256"] = {str(p.relative_to(run)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(run.rglob("*")) if p.is_file()}
print(json.dumps(out, indent=1, ensure_ascii=False))
ok = all(v for k, v in out.items() if isinstance(v, bool))
print("CONSISTENTE" if ok else "INCONSISTENTE")
sys.exit(0 if ok else 1)
