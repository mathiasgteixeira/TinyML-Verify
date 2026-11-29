"""Fase 3A — execução de uma sessão de aquisição e da suíte gate3a (somente remota, sem intervenção física).

Rótulos obrigatórios (PHASE3_PLAN.md §1/§3): fonte PADRÃO = sequência numérica de teste (não é sinal);
fonte ADC = estado atual do circuito (AD8232 alimentado, cabo de eletrodos DESCONECTADO), não é ECG.
"""
from __future__ import annotations

import gzip
import json
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

from . import acquisition as A
from . import protocol as P
from .client import Client, DeviceError

PHYSICAL_CONDITION = ("AD8232 alimentado pela placa; cabo/jack de eletrodos DESCONECTADO; nenhuma fonte externa; "
                      "nenhuma pessoa; pinagem informada pela equipe (D3-02): OUTPUT GPIO36, LO+ GPIO32, LO- GPIO33")


def source_label(mode: A.Mode) -> str:
    if mode.source == A.SRC_PATTERN:
        return f"PADRÃO NUMÉRICO DE TESTE ({A.PATTERN_NAMES[mode.pattern]}, semente {mode.seed}) — não é sinal"
    return "ADC GPIO36 no estado atual do circuito (AD8232 sem eletrodos) — não é ECG"


def run_session(c: Client, mode: A.Mode, session: int, max_samples: int, out: Path | None = None,
                label: str = "", status_every_s: float = 60.0, progress: bool = True) -> dict:
    """Configura, inicia, recebe até max_samples, para e verifica. Não usa intervenção física."""
    chk = A.SessionCheck(session=session, mode=mode)
    arrivals: list[tuple[float, int]] = []
    headers: list[dict] = []
    bad_blocks: list[str] = []
    crc_err0 = c.parser.stats.crc_errors

    def on_block(fr: P.Frame, t_host: float) -> None:
        try:
            b = A.decode_block(fr.payload)
        except ValueError as e:
            bad_blocks.append(str(e))
            return
        chk.add(b)
        arrivals.append((t_host, b.first_k + len(b.values) - 1))
        headers.append({"t_host": round(t_host, 6), "seq": b.block_seq, "first_k": b.first_k, "n": len(b.values),
                        "flags": b.flags, "t_first_rel": b.t_first_rel, "overruns": b.overruns, "missed": b.missed})

    c.on_block = on_block
    statuses = []
    try:
        set_resp = c.acq_set_mode(mode)
        start = c.acq_start(session, max_samples)
        t0 = time.perf_counter()
        expected_s = max_samples / mode.rate_hz
        deadline = t0 + expected_s + 15.0
        next_status = t0 + status_every_s
        last_print = t0
        next_end_check = t0 + expected_s + 1.0
        while chk.samples + chk.missing_samples() < max_samples and time.perf_counter() < deadline:
            c.pump(0.05)
            now = time.perf_counter()
            if now >= next_end_check:  # perdas no fim não aparecem como lacunas: pergunta ao dispositivo
                next_end_check = now + 1.0
                st = c.acq_status()
                if st["state"] != A.ST_RUNNING and st["ring_fill"] == 0:
                    c.pump(0.3)
                    break
            if now >= next_status:
                next_status = now + status_every_s
                st = c.acq_status()
                st["t_host_s"] = round(now - t0, 3)
                statuses.append(st)
            if progress and now - last_print > 30:
                last_print = now
                print(f"  … {label} {chk.samples}/{max_samples} amostras, {chk.blocks} blocos, "
                      f"lacunas {chk.missing_samples()}, padrão≠ {chk.pattern_mismatch}")
        c.pump(0.3)
        stop = c.acq_stop()
        c.pump(0.2)
    finally:
        c.on_block = None
    elapsed = time.perf_counter() - t0

    timing = A.timing_stats(chk.ks, chk.t_rel, mode.rate_hz) if mode.diag else {}
    hostr = A.host_rate(arrivals, mode.rate_hz)
    vstats = A.value_stats(chk.values) if mode.source == A.SRC_ADC else {}
    if vstats:
        vstats["mean_mv_estimated"] = A.mv_estimate(vstats["mean"], start["cali_mv"])
        vstats["std_mv_estimated_local_slope"] = vstats["std"] * A.cali_linearity(start["cali_mv"])["slope_mv_per_code"]
    checks = {
        "complete": chk.samples == stop["samples"] == max_samples,
        "no_gaps": chk.missing_samples() == 0,
        "no_duplicates": chk.duplicates == 0,
        "no_out_of_order": chk.out_of_order == 0,
        "block_seq_continuous": chk.seq_errors == 0,
        "session_and_flags_ok": chk.wrong_session == 0 and chk.wrong_flags == 0 and not bad_blocks,
        "pattern_exact": (chk.pattern_mismatch == 0) if mode.source == A.SRC_PATTERN else None,
        "crc32_equal": chk.crc == stop["crc32"],
        "device_overruns_zero": stop["overruns"] == 0,
        "device_missed_zero": stop["missed"] == 0,
        "device_late_over_period_zero": stop["late_over_period"] == 0,
        "device_adc_errors_zero": stop["adc_errors"] == 0,
        "device_dropped_on_stop_zero": stop["dropped_on_stop"] == 0,
        "host_frame_crc_errors_zero": c.parser.stats.crc_errors - crc_err0 == 0,
        "blocks_equal": chk.blocks == stop["blocks"],
    }
    passed = all(v for v in checks.values() if v is not None)
    res = {
        "label": label, "session": session, "source_label": source_label(mode), "physical_condition": PHYSICAL_CONDITION,
        "mode": vars(mode), "max_samples": max_samples, "elapsed_host_s": elapsed, "passed": passed, "checks": checks,
        "received": {"samples": chk.samples, "blocks": chk.blocks, "missing": chk.missing_samples(), "gaps": chk.gaps[:20],
                     "duplicates": chk.duplicates, "out_of_order": chk.out_of_order, "seq_errors": chk.seq_errors,
                     "pattern_mismatch": chk.pattern_mismatch, "first_mismatch": chk.first_mismatch,
                     "crc32_host": chk.crc, "bad_blocks": bad_blocks[:5]},
        "set_mode_resp_hex": set_resp.hex(),
        "start": {k: (vars(v) if isinstance(v, A.Mode) else v) for k, v in start.items()},
        "cali_linearity": A.cali_linearity(start["cali_mv"]),
        "stop": stop, "status_polls": statuses,
        "timing_esp32_clock": timing, "rate_host_clock": hostr,
        "adc_values": vstats, "lo": A.lo_stats(chk.lo),
    }
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "samples_u16le.bin").write_bytes(struct.pack(f"<{len(chk.values)}H", *chk.values))
        (out / "lo_u8.bin").write_bytes(bytes(chk.lo))
        (out / "k_u32le.bin").write_bytes(struct.pack(f"<{len(chk.ks)}I", *chk.ks))
        if chk.t_rel:
            (out / "t_rel_us_u32le.bin").write_bytes(struct.pack(f"<{len(chk.t_rel)}I", *chk.t_rel))
        with gzip.open(out / "blocks.jsonl.gz", "wt", encoding="utf-8") as g:
            for h in headers:
                g.write(json.dumps(h) + "\n")
        (out / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return res


# ---------------------------------------------------------------- suíte gate3a

class Gate3A:
    def __init__(self, c: Client, ser, args, out: Path):
        self.c, self.ser, self.args, self.out = c, ser, args, out
        self.results: list[dict] = []
        self.session = 100

    def record(self, tid: str, name: str, passed: bool | None, kind: str, **data) -> dict:
        r = {"id": tid, "name": name, "passed": passed, "kind": kind, **data}
        self.results.append(r)
        tag = "PASS" if passed else ("REG " if passed is None else "FAIL")
        print(f"[{tag}] {tid} [{kind}] {name}" + (f" — {data['detail']}" if data.get("detail") else ""))
        return r

    def next_session(self) -> int:
        self.session += 1
        return self.session

    def _expect_err(self, type_, payload, status) -> bool:
        try:
            self.c.request(type_, payload)
            return False
        except DeviceError as e:
            return e.status == status

    def t_info(self):
        info = self.c.get_info()
        st = self.c.get_status()
        ok = ("ACQUISITION" in info["capabilities"] and "INFER_INT8" not in info["capabilities"]
              and not info["build_id"].endswith("-dirty") and info["model_id"] == "")
        self.info = info
        return self.record("H-01", "GET_INFO do hil_acq (capacidade ACQUISITION, build limpo, sem modelo)", ok, "HW-REMOTO",
                           info=info, status=st, detail=f"fw {info['firmware_version']} build {info['build_id']} caps {info['capabilities']}")

    def t_protocol_errors(self):
        c, M = self.c, A.Mode
        cases = {
            "mode len 11": (P.MsgType.SET_MODE_ACQUISITION, M().encode()[:11], P.Status.ERR_BAD_PAYLOAD),
            "mode rate 250": (P.MsgType.SET_MODE_ACQUISITION, M(rate_hz=250).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode atten 0": (P.MsgType.SET_MODE_ACQUISITION, M(atten=0).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode per_block 0": (P.MsgType.SET_MODE_ACQUISITION, M(per_block=0).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode per_block 65": (P.MsgType.SET_MODE_ACQUISITION, M(per_block=65).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode source 2": (P.MsgType.SET_MODE_ACQUISITION, M(source=2).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode pattern 3": (P.MsgType.SET_MODE_ACQUISITION, M(source=1, pattern=3).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode diag 2": (P.MsgType.SET_MODE_ACQUISITION, M(diag=2).encode(), P.Status.ERR_BAD_PAYLOAD),
            "mode reserved 1": (P.MsgType.SET_MODE_ACQUISITION, M(reserved=1).encode(), P.Status.ERR_BAD_PAYLOAD),
            "start len 5": (P.MsgType.START_ACQUISITION, bytes(5), P.Status.ERR_BAD_PAYLOAD),
            "stop com payload": (P.MsgType.STOP_ACQUISITION, b"x", P.Status.ERR_BAD_PAYLOAD),
            "acq_status com payload": (P.MsgType.GET_ACQ_STATUS, b"x", P.Status.ERR_BAD_PAYLOAD),
            "INFER_INT8 (não suportado)": (P.MsgType.INFER_INT8, bytes(187), P.Status.ERR_UNSUPPORTED),
            "GET_MODEL_INFO (desconhecido)": (P.MsgType.GET_MODEL_INFO, b"", P.Status.ERR_UNKNOWN_TYPE),
        }
        got = {name: self._expect_err(t, p, s) for name, (t, p, s) in cases.items()}
        st = c.acq_status()
        ok = all(got.values()) and st["state"] == A.ST_IDLE and not c.acq_blocks
        return self.record("H-02", "erros de protocolo da aquisição (nada é iniciado)", ok, "HW-REMOTO", cases=got,
                           acq_status=st, detail=f"{sum(got.values())}/{len(got)} com o erro esperado; estado {st['state_name']}")

    def t_busy_and_dedup(self):
        c = self.c
        mode = A.Mode(source=A.SRC_PATTERN, pattern=A.PAT_COUNTER, seed=7, per_block=36, diag=0)
        c.acq_set_mode(mode)
        sess = self.next_session()
        # START retransmitido (mesmo request_id) → resposta repetida, sessão iniciada uma só vez
        rid = c.next_request_id()
        raw = P.encode(P.MsgType.START_ACQUISITION, rid, A.encode_start(sess, 360 * 5))
        blocks: list = []
        c.on_block = lambda fr, t: blocks.append(A.decode_block(fr.payload))
        c.send_raw(raw + raw, "START duplicado")
        frames = [f for f in c.pump(0.5) if f.request_id == rid]
        busy_start = self._expect_err(P.MsgType.START_ACQUISITION, A.encode_start(sess + 1, 10), P.Status.ERR_BUSY)
        busy_mode = self._expect_err(P.MsgType.SET_MODE_ACQUISITION, mode.encode(), P.Status.ERR_BUSY)
        mid = c.acq_status()
        t_end = time.perf_counter() + 7
        while time.perf_counter() < t_end:
            c.pump(0.1)
        stop = c.acq_stop()
        c.pump(0.2)
        c.on_block = None
        total = sum(len(b.values) for b in blocks)
        ok = (len(frames) == 2 and frames[0].payload == frames[1].payload and busy_start and busy_mode
              and mid["state"] == A.ST_RUNNING and mid["session"] == sess and stop["session"] == sess
              and stop["samples"] == 360 * 5 == total and stop["state"] in (A.ST_FINISHED, A.ST_IDLE)
              and all(b.session == sess for b in blocks))
        return self.record("H-03", "START retransmitido não reinicia; START/SET_MODE durante a aquisição → ERR_BUSY; "
                           "parada automática em max_samples", ok, "HW-REMOTO",
                           responses=len(frames), busy_start=busy_start, busy_mode=busy_mode, mid_status=mid, stop=stop,
                           samples_received=total, detail=f"{len(frames)} respostas idênticas; {total} amostras; stop {stop['state']}")

    def t_patterns_short(self):
        rows, ok = [], True
        for pat in (A.PAT_COUNTER, A.PAT_HASH, A.PAT_EXTREMES):
            for diag, pb in ((0, 64), (1, 36)):
                mode = A.Mode(source=A.SRC_PATTERN, pattern=pat, seed=0xC0FFEE + pat, per_block=pb, diag=diag)
                r = run_session(self.c, mode, self.next_session(), 360 * 20, None, f"padrão {A.PATTERN_NAMES[pat]} diag={diag}",
                                progress=False)
                rows.append({"pattern": A.PATTERN_NAMES[pat], "diag": diag, "per_block": pb, "passed": r["passed"],
                             "checks": r["checks"], "samples": r["received"]["samples"]})
                ok &= r["passed"]
        return self.record("H-04", "padrões curtos (3 padrões × com/sem diag, 20 s cada): integridade amostra a amostra", ok,
                           "SIM no hardware real", rows=rows, detail=f"{sum(r['passed'] for r in rows)}/{len(rows)}")

    def t_overload(self):
        """Sobrecarga proposital: 1 amostra por bloco com diag exige ~11,9 kB/s > capacidade do link a 115 200 baud.
        Esperado: o anel enche, o dispositivo CONTA overruns, e o host confirma exatamente essas perdas."""
        mode = A.Mode(source=A.SRC_PATTERN, pattern=A.PAT_HASH, seed=99, per_block=1, diag=1)
        r = run_session(self.c, mode, self.next_session(), 360 * 30, None, "sobrecarga", progress=False)
        st = r["stop"]
        rec = r["received"]
        # lacunas internas vistas pelo host <= overruns (perdas no fim da sessão não aparecem como lacuna)
        consistent = (st["overruns"] > 0 and rec["samples"] + st["overruns"] + st["dropped_on_stop"] == st["samples"]
                      and rec["missing"] <= st["overruns"] and rec["pattern_mismatch"] == 0
                      and rec["duplicates"] == 0 and rec["out_of_order"] == 0)
        return self.record("H-05", "sobrecarga proposital do link → overruns contados no dispositivo = lacunas vistas no host",
                           consistent, "HW-REMOTO", stop=st, received=rec,
                           detail=f"overruns {st['overruns']}, lacunas no host {rec['missing']}, recebidas {rec['samples']}/{st['samples']}")

    def t_main(self, tid: str, source: int, reps: int, minutes: float):
        rows = []
        for i in range(reps):
            if source == A.SRC_PATTERN:
                mode = A.Mode(source=A.SRC_PATTERN, pattern=A.PAT_HASH, seed=20261129 + i, per_block=36, diag=1)
                label = f"SP execução {i + 1}"
            else:
                mode = A.Mode(source=A.SRC_ADC, per_block=36, diag=1)
                label = f"S0 execução {i + 1}"
            sub = self.out / f"{tid}_{'SP' if source else 'S0'}_{i + 1}"
            r = run_session(self.c, mode, self.next_session(), int(round(360 * 60 * minutes)), sub, label)
            print(f"  {label}: {'OK' if r['passed'] else 'FALHA'}; jitter p99 "
                  f"{r['timing_esp32_clock'].get('jitter_abs_us_p99')} µs; taxa ESP32 {r['timing_esp32_clock'].get('rate_ppm_esp32_clock'):.3f} ppm; "
                  f"host {r['rate_host_clock'].get('rate_ppm_host_clock'):.1f} ppm")
            rows.append(r)
        ok = all(r["passed"] for r in rows)
        name = ("SP: padrão determinístico no hardware real" if source == A.SRC_PATTERN
                else "S0: ADC no estado atual (AD8232 sem eletrodos)")
        return self.record(tid, f"{name}, {reps} × {minutes:g} min", ok, "SIM no hardware real" if source else "HW-REMOTO",
                           runs=[{"dir": f"{tid}_{'SP' if source else 'S0'}_{i + 1}", "passed": r["passed"], "checks": r["checks"],
                                  "timing": r["timing_esp32_clock"], "host_rate": r["rate_host_clock"],
                                  "adc": r["adc_values"], "lo": r["lo"], "stop": r["stop"]} for i, r in enumerate(rows)])

    def run(self) -> bool:
        meta = {"run_id": self.out.name, "port": self.args.port, "started_utc": datetime.now(timezone.utc).isoformat(),
                "physical_condition": PHYSICAL_CONDITION, "minutes": self.args.minutes, "reps": self.args.reps}
        self.c.drain(0.5)
        tests = [self.t_info, self.t_protocol_errors, self.t_busy_and_dedup, self.t_patterns_short, self.t_overload,
                 lambda: self.t_main("H-06", A.SRC_PATTERN, self.args.reps, self.args.minutes),
                 lambda: self.t_main("H-07", A.SRC_ADC, self.args.reps, self.args.minutes)]
        for t in tests:
            try:
                t()
            except Exception as e:  # noqa: BLE001
                self.record(getattr(t, "__name__", "t"), "exceção", False, "-", detail=repr(e))
                try:
                    self.c.on_block = None
                    self.c.acq_stop()
                    self.c.drain(0.5)
                except Exception:  # noqa: BLE001
                    pass
        meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
        meta["final_status"] = self.c.get_status()
        meta["host_parser_stats"] = vars(self.c.parser.stats)
        meta["stale_frames"] = len(self.c.stale)
        passed = sum(1 for r in self.results if r["passed"])
        meta["summary"] = f"{passed}/{len(self.results)} aprovados"
        (self.out / "results.json").write_text(json.dumps({"meta": meta, "results": self.results}, indent=1,
                                                          ensure_ascii=False, default=str), encoding="utf-8")
        print(f"\n{meta['summary']} — resultados em {self.out}")
        return passed == len(self.results)
