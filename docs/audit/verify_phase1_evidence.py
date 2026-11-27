"""Confere a consistência das evidências da Fase 1 (somente leitura).

Uso: python -I docs/audit/verify_phase1_evidence.py runs/phase1/20261127-020827 docs/PHASE1_REPORT.md
Checa: resultados 18/18; build_id do boot/INFO; nº de quadros no log vs contadores;
console.txt coerente com results.json; números citados no relatório presentes em results.json.
"""
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

run, report = Path(sys.argv[1]), Path(sys.argv[2])
R = json.loads((run / "results.json").read_text(encoding="utf-8"))
res = {r["id"]: r for r in R["results"]}
out = {"run": run.name}

out["passed"] = f"{sum(r['passed'] for r in R['results'])}/{len(R['results'])}"
out["build_id_boot"] = res["T01"]["boot"]["build_id"]
out["build_id_info"] = res["T02"]["info"]["build_id"]
out["mac_info"] = res["T02"]["info"]["mac"]

rx = tx = boot = 0
with gzip.open(run / "frames.jsonl.gz", "rt", encoding="utf-8") as f:
    for line in f:
        d = json.loads(line)["dir"]
        rx += d == "rx"
        tx += d in ("tx", "tx_raw")
out["log_rx_frames"], out["log_tx_writes"] = rx, tx
out["host_parser_frames_ok"] = R["meta"]["host_parser_stats"]["frames_ok"]
out["device_tx_frames_final"] = R["meta"]["final_status"]["tx_frames"]

console = (run / "console.txt").read_text(encoding="utf-8")
out["console_summary"] = re.findall(r"\d+/\d+ aprovados", console)
out["console_ids"] = sorted(set(re.findall(r"\] (T\d+\w?) ", console)))
out["console_matches_results"] = out["console_ids"] == sorted(k for k in res if k.startswith("T"))

# números do relatório
rep = report.read_text(encoding="utf-8")
checks = {}
for row in res["T04"]["rows"]:
    v = f"{row['rtt_ms_median']:.2f}".replace(".", ",")
    checks[f"rtt_{row['payload']}"] = v in rep
for row in res["T06"]["rows"]:
    checks[f"tp_{row['payload']}"] = f"{row['rx_util_pct']:.1f}".replace(".", ",") in rep
checks["T07_exchanges"] = f"{res['T07']['exchanges']:,}".replace(",", " ") in rep
checks["run_id_in_report"] = run.name in rep
out["report_numbers_match"] = checks

out["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(run.iterdir())}
print(json.dumps(out, indent=1, ensure_ascii=False))
ok = (out["passed"] == "18/18" and out["build_id_boot"] == out["build_id_info"] and out["console_matches_results"]
      and all(checks.values()) and out["log_rx_frames"] == out["host_parser_frames_ok"] - 0)
print("CONSISTENTE" if ok else "INCONSISTENTE")
sys.exit(0 if ok else 1)
