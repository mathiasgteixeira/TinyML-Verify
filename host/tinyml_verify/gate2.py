"""Suíte HIL do Gate 2: equivalência bit a bit ESP32 (TFLM) × TFLite Python BUILTIN_REF.

Os vetores e as saídas de referência são os arquivos CONGELADOS em tests/gate2/ (manifest.json
com SHA-256). Nada é requantizado aqui: os mesmos bytes int8 vão ao ESP32.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import shutil
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import protocol as P
from .client import Client, DeviceError, hard_reset

SETS = ("xtest", "edge", "random")


def _stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    pick = lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]  # noqa: E731
    return {"n": len(xs), "min": xs[0], "median": statistics.median(xs), "mean": statistics.fmean(xs),
            "p99": pick(0.99), "max": xs[-1]}


class Gate2:
    def __init__(self, client: Client, ser, data_dir: Path, out: Path):
        self.c, self.ser, self.out = client, ser, out
        self.man = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
        self.V, self.R = {}, {}
        for name in SETS:
            e = self.man["sets"][name]
            for f, key in ((e["vectors_file"], "vectors_file_sha256"), (e["ref_file"], "ref_file_sha256")):
                if hashlib.sha256((data_dir / f).read_bytes()).hexdigest() != e[key]:
                    raise RuntimeError(f"{f}: SHA-256 difere do manifest (dados congelados alterados)")
            self.V[name] = np.load(data_dir / e["vectors_file"])
            self.R[name] = np.load(data_dir / e["ref_file"])
        self.results: list[dict] = []
        self.rows: list[dict] = []
        self.garbage_after_boot = 0
        self.boots: list[dict] = []

    def record(self, tid, name, passed, **data):
        r = {"id": tid, "name": name, "passed": bool(passed), **data}
        self.results.append(r)
        print(f"[{'PASS' if passed else 'FAIL'}] {tid} {name}" + (f" — {data['detail']}" if data.get("detail") else ""))
        sys.stdout.flush()
        return r

    # ------------------------------------------------------------------ util
    def reset_and_boot(self) -> dict:
        if hasattr(self, "_g_mark"):  # acumula o lixo pós-boot da sessão que está terminando
            self.garbage_after_boot += self.garbage_since_boot()
        n_ev = len(self.c.events)
        g0 = self.c.parser.stats.garbage_bytes
        hard_reset(self.ser)
        time.sleep(1.5)
        self.c.drain(0.5)
        rom = self.c.parser.stats.garbage_bytes - g0
        ev = self.c.events[n_ev:]
        b = {"events": [P.decode_boot(e.payload) for e in ev], "rom_garbage_bytes": rom}
        self.boots.append(b)
        self._g_mark = self.c.parser.stats.garbage_bytes  # tudo após este ponto conta como lixo pós-boot
        return b

    def garbage_since_boot(self) -> int:
        return self.c.parser.stats.garbage_bytes - self._g_mark

    def run_set(self, name: str, pass_id: str, expect_seq_start: int | None) -> dict:
        V, R = self.V[name], self.R[name]
        mism, crc_bad, sha_bad, seq_bad, errs = [], 0, 0, 0, 0
        sha8 = self.man["model"]["sha256"][:16]
        seq = expect_seq_start
        lat_us, lat_cyc, rtt = [], [], []
        out = np.empty(len(V), dtype=np.int8)
        for k, v in enumerate(V):
            vb = v.tobytes()
            try:
                d, ex = self.c.infer(vb)
            except (DeviceError, Exception) as e:  # noqa: BLE001
                errs += 1
                self.rows.append({"pass": pass_id, "set": name, "idx": k, "error": repr(e)})
                continue
            ok_crc = d["input_crc32"] == P.crc32(vb)
            crc_bad += not ok_crc
            sha_bad += d["model_sha8"] != sha8
            if seq is not None:
                seq_bad += d["infer_seq"] != seq
                seq = d["infer_seq"] + 1
            out[k] = d["output_int8"]
            eq = d["output_int8"] == int(R[k])
            if not eq:
                mism.append({"idx": k, "ref": int(R[k]), "esp32": d["output_int8"]})
            lat_us.append(d["latency_us"])
            lat_cyc.append(d["latency_cycles"])
            rtt.append(ex.rtt_s * 1e6)
            self.rows.append({"pass": pass_id, "set": name, "idx": k, "input_crc32_host": f"{P.crc32(vb):08x}",
                              "input_crc32_esp32": f"{d['input_crc32']:08x}", "ref_q": int(R[k]),
                              "esp32_q": d["output_int8"], "equal": int(eq), "latency_us": d["latency_us"],
                              "latency_cycles": d["latency_cycles"], "rtt_us": round(ex.rtt_s * 1e6),
                              "infer_seq": d["infer_seq"], "attempts": ex.attempts})
        return {"set": name, "pass": pass_id, "n": len(V), "equal": len(V) - len(mism) - errs, "mismatches": mism[:50],
                "n_mismatch": len(mism), "errors": errs, "crc_mismatch": crc_bad, "model_sha_mismatch": sha_bad,
                "seq_mismatch": seq_bad, "outputs": out, "latency_us": _stats(lat_us),
                "latency_cycles": _stats(lat_cyc), "rtt_us": _stats(rtt)}

    @staticmethod
    def _pub(r: dict) -> dict:
        return {k: v for k, v in r.items() if k != "outputs"}

    # ---------------------------------------------------------------- testes
    def run(self) -> bool:
        man = self.man
        # G01
        b = self.reset_and_boot()
        info = self.c.get_info()
        ok = (len(b["events"]) == 1 and b["events"][0]["firmware_version"] == "0.2.0"
              and {"INFER_INT8", "GET_MODEL_INFO"} <= set(info["capabilities"])
              and info["model_id"] == man["model"]["sha256"])
        self.info = info
        self.record("G01", "boot, GET_INFO e identidade do modelo", ok, boot=b, info=info,
                    detail=f"fw {info['firmware_version']} build {info['build_id']} model_id {info['model_id'][:16]}…")
        # G02
        mi0 = self.c.get_model_info()
        self.mi_boot = mi0
        chk = {}
        for side in ("input", "output"):
            e, r = mi0[side], man["tensor_meta"][side]
            chk[side] = {"type": e["type"] == r["dtype"], "dims": e["dims"] == r["shape"],
                         "scale_bits": e["scale_f32_hex"] == r["scale_f32_hex"], "zero_point": e["zero_point"] == r["zero_point"]}
        ok = (mi0["model_state"] == "READY" and mi0["sha_match"] and mi0["sha256"] == man["model"]["sha256"]
              and mi0["schema_version"] == 3 and mi0["n_operators"] == 8 and mi0["arena_used"] <= mi0["arena_size_configured"]
              and all(all(v.values()) for v in chk.values()))
        self.record("G02", "GET_MODEL_INFO × metadados do Interpreter (bits do scale, zp, dims, tipo)", ok,
                    model_info=mi0, comparison=chk,
                    detail=f"arena usada {mi0['arena_used']}/{mi0['arena_size_configured']} B; comparação {chk}")
        # G03/G04 — 1ª passada
        p1 = {}
        seq = 1
        for name in SETS:
            r = self.run_set(name, "p1", seq)
            seq += r["n"] - r["errors"]
            p1[name] = r
        x = p1["xtest"]
        self.record("G03", "equivalência bit a bit — xtest (600 reais quantizados)",
                    x["n_mismatch"] == 0 and x["errors"] == 0 and x["crc_mismatch"] == 0 and x["model_sha_mismatch"] == 0
                    and x["seq_mismatch"] == 0, result=self._pub(x),
                    detail=f"{x['equal']}/{x['n']} iguais; CRC entrada divergentes {x['crc_mismatch']}; erros {x['errors']}")
        for name, tid in (("edge", "G04a"), ("random", "G04b")):
            r = p1[name]
            self.record(tid, f"equivalência bit a bit — {name} ({r['n']} sintéticos, não-ECG)",
                        r["n_mismatch"] == 0 and r["errors"] == 0 and r["crc_mismatch"] == 0 and r["model_sha_mismatch"] == 0
                        and r["seq_mismatch"] == 0, result=self._pub(r),
                        detail=f"{r['equal']}/{r['n']} iguais; CRC divergentes {r['crc_mismatch']}; erros {r['errors']}")
        # G06 — erros e retransmissão (antes do reset, sequência conhecida)
        before = self.c.get_model_info()["infer_count"]
        st0 = self.c.get_status()
        res = {}
        for n in (186, 188, 0):
            try:
                self.c.request(P.MsgType.INFER_INT8, bytes(n))
                res[n] = "sem erro"
            except DeviceError as e:
                res[n] = P.decode_error(e.frame.payload)["status"]
        mid = self.c.get_model_info()["infer_count"]
        rid = self.c.next_request_id()
        raw = P.encode(P.MsgType.INFER_INT8, rid, self.V["xtest"][0].tobytes())
        self.c.send_raw(raw + raw, "INFER duplicado")
        dup = self.c.drain(0.5)
        after = self.c.get_model_info()["infer_count"]
        st1 = self.c.get_status()
        dd = [P.decode_infer(f.payload) for f in dup if f.type == (P.MsgType.INFER_INT8 | 0x80)]
        ok = (all(v == "ERR_BAD_PAYLOAD" for v in res.values()) and mid == before and len(dd) == 2 and dd[0] == dd[1]
              and after == before + 1 and st1["rx_duplicates"] - st0["rx_duplicates"] == 1
              and dd[0]["output_int8"] == int(self.R["xtest"][0]))
        self.record("G06", "INFER inválido não executa; retransmissão não reexecuta", ok, invalid=res,
                    infer_count={"antes": before, "apos_invalidos": mid, "apos_duplicado": after}, duplicate_responses=dd,
                    detail=f"tamanhos inválidos {res}; infer_count {before}->{mid}->{after}; respostas duplicadas idênticas {len(dd) == 2 and dd[0] == dd[1]}")
        # G05 — determinismo: 2ª passada xtest (mesma sessão) e 3ª após reset
        mi_mid = self.c.get_model_info()
        p2 = self.run_set("xtest", "p2", None)
        b2 = self.reset_and_boot()
        p3 = self.run_set("xtest", "p3_pos_reset", 1)
        same2 = bool(np.array_equal(p2["outputs"], p1["xtest"]["outputs"]))
        same3 = bool(np.array_equal(p3["outputs"], p1["xtest"]["outputs"]))
        self.record("G05", "determinismo (2ª passada e passada após reset idênticas à 1ª)",
                    same2 and same3 and p2["errors"] == 0 and p3["errors"] == 0 and p3["seq_mismatch"] == 0,
                    second_pass=self._pub(p2), after_reset_pass=self._pub(p3), boot=b2,
                    detail=f"2ª passada idêntica: {same2}; após reset idêntica: {same3}")
        mi_end = self.c.get_model_info()
        # G07 — UART limpa
        g = self.garbage_after_boot + self.garbage_since_boot()  # todas as sessões, excluídos só os bytes da ROM no boot
        dl_boot = self.mi_boot["debuglog_calls"]
        ok = (g == 0 and mi_mid["debuglog_calls"] == dl_boot and mi_end["debuglog_calls"] == dl_boot
              and mi_end["infer_errors"] == 0 and len(self.c.events) == len(self.boots))
        self.record("G07", "UART do protocolo limpa (nenhum log/pânico do TFLM)", ok, garbage_bytes_after_last_boot=g,
                    debuglog_calls_boot=dl_boot, debuglog_calls_end=mi_end["debuglog_calls"],
                    debuglog_tail=mi_end["debuglog_tail"], unexpected_boot_events=len(self.c.events) - len(self.boots),
                    detail=f"lixo pós-boot {g} B; DebugLog chamadas boot={dl_boot} fim={mi_end['debuglog_calls']} "
                           f"(só o autoteste); eventos de boot inesperados {len(self.c.events) - len(self.boots)}")
        # G08 — medições
        lat = {f"{n}_{p['pass']}": {"latency_us": p["latency_us"], "latency_cycles": p["latency_cycles"], "rtt_us": p["rtt_us"]}
               for n, p in list(p1.items()) + [("xtest", p2), ("xtest", p3)]}
        mem = {k: mi_end[k] for k in ("arena_size_configured", "arena_used", "heap_free_before_init", "heap_free_after_init",
                                       "heap_free_before_first_invoke", "heap_free_after_first_invoke", "heap_free_now",
                                       "heap_min_free_ever", "loop_stack_size", "loop_stack_min_free")}
        first = {"boot1": self.mi_boot_first(p1),
                 "apos_reset": {"us": mi_end["first_invoke_us"], "cycles": mi_end["first_invoke_cycles"]}}
        self.record("G08", "medições de latência e memória registradas", True, latency=lat, memory=mem,
                    first_invoke=first, cpu_mhz=self.info["cpu_mhz"],
                    detail=f"Invoke mediana {p1['xtest']['latency_us']['median']} µs; arena {mem['arena_used']}/{mem['arena_size_configured']} B; "
                           f"pilha livre mín. {mem['loop_stack_min_free']}/{mem['loop_stack_size']} B")
        self.mi_end = mi_end
        self.p1 = p1
        return all(r["passed"] for r in self.results)

    def mi_boot_first(self, p1):
        # a 1ª inferência após o 1º boot é a linha xtest idx 0 da passada p1
        for row in self.rows:
            if row.get("pass") == "p1" and row.get("set") == "xtest" and row.get("idx") == 0:
                return {"us": row.get("latency_us"), "cycles": row.get("latency_cycles")}
        return None

    def save(self, meta: dict):
        with open(self.out / "comparison.csv", "w", newline="", encoding="utf-8") as f:
            cols = ["pass", "set", "idx", "input_crc32_host", "input_crc32_esp32", "ref_q", "esp32_q", "equal",
                    "latency_us", "latency_cycles", "rtt_us", "infer_seq", "attempts", "error"]
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in self.rows:
                w.writerow(r)
        meta["summary"] = f"{sum(r['passed'] for r in self.results)}/{len(self.results)} aprovados"
        (self.out / "results.json").write_text(json.dumps({"meta": meta, "results": self.results}, indent=1,
                                                          default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o),
                                                          ensure_ascii=False), encoding="utf-8")


def main_gate2(client: Client, ser, args, out: Path):
    g = Gate2(client, ser, Path(args.data), out)
    meta = {"run_id": out.name, "port": args.port, "baud": args.baud, "started_utc": datetime.now(timezone.utc).isoformat(),
            "data_manifest_sha256": hashlib.sha256((Path(args.data) / "manifest.json").read_bytes()).hexdigest(),
            "model_sha256": g.man["model"]["sha256"], "reference": g.man["reference"]}
    ok = False
    try:
        ok = g.run()
    finally:
        meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
        meta["host_parser_stats"] = vars(client.parser.stats)
        meta["boots"] = g.boots
        g.save(meta)
        print(f"\n{meta['summary']} — resultados em {out}")
    return (0 if ok else 1), out


def gzip_file(path: Path) -> Path:
    gz = path.with_suffix(path.suffix + ".gz")
    with open(path, "rb") as a, gzip.open(gz, "wb", compresslevel=9) as b:
        shutil.copyfileobj(a, b)
    path.unlink()
    return gz
