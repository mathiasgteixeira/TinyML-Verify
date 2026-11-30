"""Regressão do Gate 2: compara, vetor a vetor, as saídas INT8 do ESP32 de duas execuções gate2
(comparison.csv), por passada e grupo. Somente leitura.

Uso: python -I host/scripts/compare_gate2_runs.py runs/gate2/<referencia> runs/gate2/<nova>
"""
import csv
import json
import sys
from pathlib import Path


def load(run: Path):
    rows = list(csv.DictReader(open(run / "comparison.csv", encoding="utf-8")))
    out_col = "esp32_q"
    return {(r["pass"], r["set"], r["idx"]): r for r in rows}, out_col


ref_dir, new_dir = Path(sys.argv[1]), Path(sys.argv[2])
ref, col_r = load(ref_dir)
new, col_n = load(new_dir)
res = {"reference": ref_dir.as_posix(), "new": new_dir.as_posix(), "output_column": [col_r, col_n]}
res["same_keys"] = set(ref) == set(new)
diff = [k for k in ref if k in new and ref[k][col_r] != new[k][col_n]]
res["esp32_outputs_identical"] = not diff
res["n_compared"] = sum(1 for k in ref if k in new)
res["differences"] = [list(k) for k in diff[:20]]
mm_ref = sorted(k for k, r in ref.items() if r.get("equal") == "0")
mm_new = sorted(k for k, r in new.items() if r.get("equal") == "0")
res["mismatch_vs_tflite_ref"] = len(mm_ref)
res["mismatch_vs_tflite_new"] = len(mm_new)
res["mismatch_sets_identical"] = mm_ref == mm_new
R0 = json.loads((ref_dir / "results.json").read_text(encoding="utf-8"))
R1 = json.loads((new_dir / "results.json").read_text(encoding="utf-8"))
res["summary_ref"], res["summary_new"] = R0["meta"]["summary"], R1["meta"]["summary"]
res["per_test"] = {r["id"]: [next((x["passed"] for x in R0["results"] if x["id"] == r["id"]), None), r["passed"]]
                   for r in R1["results"]}
ok = res["same_keys"] and res["esp32_outputs_identical"] and res["mismatch_sets_identical"] \
    and all(a == b for a, b in res["per_test"].values())
res["regression_ok"] = ok
print(json.dumps(res, indent=1, ensure_ascii=False))
sys.exit(0 if ok else 1)
