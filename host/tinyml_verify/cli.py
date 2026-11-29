"""CLI do host: comandos avulsos e a suíte HIL da Fase 1.

Exemplos:
  tv-hil info
  tv-hil ping --size 64 --count 10
  tv-hil status
  tv-hil suite --reset --stability-s 300
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import protocol as P
from .client import Client, DeviceError, ResponseTimeout, hard_reset, open_serial

CH340 = (0x1A86, 0x7523)


def find_port() -> str:
    from serial.tools import list_ports

    ports = list(list_ports.comports())
    for p in ports:
        if (p.vid, p.pid) == CH340:
            return p.device
    if len(ports) == 1:
        return ports[0].device
    raise SystemExit(f"porta não encontrada automaticamente; use --port. Disponíveis: {[p.device for p in ports]}")


def wire_bytes_per_s(baud: int) -> float:
    return baud / 10.0  # 8N1


# ---------------------------------------------------------------- suíte Fase 1

class Suite:
    def __init__(self, client: Client, ser, args, out: Path):
        self.c, self.ser, self.args, self.out = client, ser, args, out
        self.results: list[dict] = []
        self.rng = random.Random(args.seed)

    def record(self, test_id: str, name: str, passed: bool, **data):
        r = {"id": test_id, "name": name, "passed": bool(passed), **data}
        self.results.append(r)
        print(f"[{'PASS' if passed else 'FAIL'}] {test_id} {name}" + (f" — {data.get('detail')}" if data.get("detail") else ""))
        return r

    def expect_silence(self, s: float = 0.5) -> list[P.Frame]:
        return self.c.drain(s)

    def counters(self) -> dict:
        return self.c.get_status()

    @staticmethod
    def delta(a: dict, b: dict, *keys) -> dict:
        return {k: b[k] - a[k] for k in keys}

    # ---------------------------------------------------------------- testes
    def t_boot(self):
        if self.args.reset:
            hard_reset(self.ser)
            time.sleep(1.5)
        self.c.drain(0.5)
        if not self.args.reset:
            return self.record("T01", "EVT_BOOT após reset", True, detail="pulado (sem --reset)", skipped=True)
        ok = len(self.c.events) >= 1
        boot = P.decode_boot(self.c.events[-1].payload) if ok else None
        return self.record("T01", "EVT_BOOT após reset", ok and boot["protocol_version"] == 1, boot=boot,
                           rom_garbage_bytes=self.c.parser.stats.garbage_bytes,
                           detail=f"{boot}; bytes da ROM ignorados={self.c.parser.stats.garbage_bytes}" if ok else "sem evento")

    def t_info(self):
        info = self.c.get_info()
        # Fase 2: firmwares posteriores anunciam capacidades adicionais; exige-se que as da Fase 1 estejam presentes.
        ok = (info["status"] == 0 and info["protocol_version"] == 1 and info["max_payload"] == 512
              and {"PING", "GET_INFO", "GET_STATUS"} <= set(info["capabilities"]) and info["baud"] == self.args.baud)
        self.info = info
        return self.record("T02", "GET_INFO", ok, info=info, detail=f"fw {info['firmware_version']} build {info['build_id']} "
                           f"chip rev {info['chip_revision']} mac {info['mac']}")

    def t_status(self):
        st = self.counters()
        return self.record("T03", "GET_STATUS", st["status"] == 0, status=st,
                           detail=f"uptime {st['uptime_ms']} ms, heap livre {st['free_heap']}")

    def t_ping_sizes(self):
        rows, ok = [], True
        for size in (0, 1, 16, 64, 128, 187, 256, 511):
            rtts = []
            for _ in range(self.args.ping_count):
                pl = self.rng.randbytes(size)
                try:
                    ex = self.c.ping(pl)
                    rtts.append(ex.rtt_s)
                    ok &= ex.attempts == 1
                except Exception as e:  # noqa: BLE001
                    ok = False
                    print("  erro:", e)
            wire = 2 * (size + P.OVERHEAD) + 1  # req + resp (resp tem +1 de status)
            theo = wire / wire_bytes_per_s(self.args.baud)
            rows.append({"payload": size, "n": len(rtts), "rtt_ms_median": 1e3 * statistics.median(rtts),
                         "rtt_ms_p99": 1e3 * sorted(rtts)[max(0, int(0.99 * len(rtts)) - 1)],
                         "rtt_ms_min": 1e3 * min(rtts), "rtt_ms_max": 1e3 * max(rtts),
                         "wire_time_ms_theoretical": 1e3 * theo,
                         "goodput_Bps_each_way": size / statistics.median(rtts) if size else 0.0})
        for r in rows:
            print(f"  payload {r['payload']:3d}: RTT mediana {r['rtt_ms_median']:7.2f} ms "
                  f"(teórico na linha {r['wire_time_ms_theoretical']:6.2f} ms) p99 {r['rtt_ms_p99']:7.2f} ms")
        return self.record("T04", f"PING eco, {self.args.ping_count}× por tamanho (0–511 B)", ok, rows=rows)

    def _fault(self, tid, name, send, expect: str, counter: str | None, status: int | None = None, n_resp=None):
        before = self.counters()
        frames = send()
        got = frames if frames is not None else self.expect_silence(0.5)
        after = self.counters()
        d = (after[counter] - before[counter]) if counter else None
        if expect == "silence":
            ok = got == [] and d == 1
        elif expect == "error":
            ok = len(got) == 1 and got[0].type == P.MsgType.ERROR and got[0].payload[0] == status and (d == 1 if counter else True)
        else:  # "frames"
            ok = len(got) == n_resp and all(f.payload[:1] == b"\x00" for f in got) and (d is None or d >= 1)
        summary = [{"type": f"0x{f.type:02x}", "rid": f.request_id, "payload_hex": f.payload[:8].hex()} for f in got]
        return self.record(tid, name, ok, responses=summary, counter=counter, counter_delta=d,
                           detail=f"{len(got)} resposta(s); Δ{counter}={d}" if counter else f"{len(got)} resposta(s)")

    def t_faults(self):
        c = self.c
        rid = lambda: c.next_request_id()  # noqa: E731

        def bad_crc():
            fr = bytearray(P.encode(P.MsgType.PING, rid(), b"bad-crc"))
            fr[-1] ^= 0xFF
            c.send_raw(bytes(fr), "crc corrompido")

        def truncated():
            fr = P.encode(P.MsgType.PING, rid(), b"0123456789")
            c.send_raw(fr[: len(fr) // 2], "truncado")
            time.sleep(0.3)  # > timeout entre bytes (100 ms)

        def len_overflow():
            c.send_raw(b"\xa5\x5a" + struct.pack("<BBHH", 1, P.MsgType.PING, rid(), P.MAX_PAYLOAD + 1), "len>max")

        def raw_then_wait(raw, note, wait=0.5):
            def f():
                c.send_raw(raw, note)
                return c.drain(wait)
            return f

        self._fault("T05a", "CRC inválido → descartado sem resposta", bad_crc, "silence", "rx_crc_errors")
        self._fault("T05b", "quadro truncado → descartado por timeout", truncated, "silence", "rx_timeouts")
        self._fault("T05c", "payload_len > 512 → descartado", len_overflow, "silence", "rx_len_errors")
        self._fault("T05d", "versão 2 → ERR_VERSION", raw_then_wait(P.encode(P.MsgType.PING, rid(), b"", version=2), "versão 2"),
                    "error", "rx_version_errors", P.Status.ERR_VERSION)
        self._fault("T05e", "tipo desconhecido 0x55 → ERR_UNKNOWN_TYPE", raw_then_wait(P.encode(0x55, rid()), "tipo 0x55"),
                    "error", "rx_unknown_type", P.Status.ERR_UNKNOWN_TYPE)
        self._fault("T05f", "GET_INFO com payload → ERR_BAD_PAYLOAD", raw_then_wait(P.encode(P.MsgType.GET_INFO, rid(), b"x"), "info+payload"),
                    "error", "rx_bad_payload", P.Status.ERR_BAD_PAYLOAD)
        self._fault("T05g", "PING com 512 B (> 511) → ERR_BAD_PAYLOAD", raw_then_wait(P.encode(P.MsgType.PING, rid(), bytes(512)), "ping 512"),
                    "error", "rx_bad_payload", P.Status.ERR_BAD_PAYLOAD)
        # Tipo reservado (ainda não implementado) → ERR_UNSUPPORTED. Na Fase 1 era INFER_INT8; num firmware que já
        # implementa INFER_INT8 (Fase 2), usa-se START_ACQUISITION, que continua reservado (Fase 3).
        reserved = P.MsgType.START_ACQUISITION if "INFER_INT8" in getattr(self, "info", {}).get("capabilities", []) \
            else P.MsgType.INFER_INT8
        payload = b"" if reserved == P.MsgType.START_ACQUISITION else bytes(187)
        self._fault("T05h", f"{reserved.name} (reservado) → ERR_UNSUPPORTED, nada executado",
                    raw_then_wait(P.encode(reserved, rid(), payload), "tipo reservado"),
                    "error", None, P.Status.ERR_UNSUPPORTED)
        junk = b"\x00\xff\xa5\x11lixo\r\n\xa5"
        self._fault("T05i", "lixo antes de quadro válido → ressincroniza",
                    raw_then_wait(junk + P.encode(P.MsgType.PING, rid(), b"ok"), "lixo+ping"), "frames", "rx_garbage_bytes", n_resp=1)
        dup = P.encode(P.MsgType.PING, rid(), b"dup")
        r = self._fault("T05j", "retransmissão idêntica → resposta repetida sem reexecução",
                        raw_then_wait(dup + dup, "duplicado"), "frames", "rx_duplicates", n_resp=2)
        if r["passed"] and len(r["responses"]) == 2 and r["responses"][0] != r["responses"][1]:
            r["passed"] = False
        self._fault("T05k", "dois quadros colados numa escrita → duas respostas",
                    raw_then_wait(P.encode(P.MsgType.PING, rid(), b"a") + P.encode(P.MsgType.PING, rid(), b"b"), "colados"),
                    "frames", None, n_resp=2)
        ok = self.c.ping(b"after-faults").attempts == 1
        self.record("T05z", "comunicação normal após injeções", ok)

    def _pipelined(self, size: int, window: int, seconds: float):
        c, pending, sent, done, bad = self.c, {}, 0, 0, 0
        tx_b = rx_b = 0
        t0 = time.perf_counter()
        deadline = t0 + seconds
        while time.perf_counter() < deadline or pending:
            while len(pending) < window and time.perf_counter() < deadline:
                rid_ = c.next_request_id()
                pl = self.rng.randbytes(size)
                raw = P.encode(P.MsgType.PING, rid_, pl)
                c.t.write(raw)
                tx_b += len(raw)
                pending[rid_] = (pl, time.perf_counter())
                sent += 1
            for fr in c.pump(0.005):
                if fr.request_id in pending:
                    pl, _ = pending.pop(fr.request_id)
                    rx_b += len(fr.payload) + P.OVERHEAD
                    done += 1
                    bad += fr.payload[1:] != pl
            if pending and time.perf_counter() > deadline + 2.0:
                break
        el = time.perf_counter() - t0
        cap = wire_bytes_per_s(self.args.baud)
        return {"payload": size, "window": window, "seconds": el, "frames_sent": sent, "frames_ok": done,
                "lost": len(pending), "echo_mismatch": bad, "tx_Bps": tx_b / el, "rx_Bps": rx_b / el,
                "rx_util_pct": 100 * rx_b / el / cap, "tx_util_pct": 100 * tx_b / el / cap,
                "payload_goodput_Bps": done * size / el, "frames_per_s": done / el}

    def t_throughput(self):
        rows = []
        for size in (511, 187, 72, 16):
            r = self._pipelined(size, self.args.window, self.args.throughput_s)
            rows.append(r)
            print(f"  payload {size:3d}, janela {r['window']}: {r['frames_per_s']:7.1f} quadros/s, "
                  f"RX {r['rx_Bps']:7.0f} B/s ({r['rx_util_pct']:.1f}% de {wire_bytes_per_s(self.args.baud):.0f}), "
                  f"perdas {r['lost']}, eco divergente {r['echo_mismatch']}")
        ok = all(r["lost"] == 0 and r["echo_mismatch"] == 0 for r in rows)
        return self.record("T06", f"vazão com pipeline (janela {self.args.window}, {self.args.throughput_s:.0f} s por tamanho)", ok, rows=rows)

    def t_stability(self):
        before = self.counters()
        n = fails = retries = 0
        rtts = []
        t_end = time.perf_counter() + self.args.stability_s
        last_print = time.perf_counter()
        while time.perf_counter() < t_end:
            pl = self.rng.randbytes(self.rng.randint(0, P.MAX_PING_PAYLOAD))
            try:
                ex = self.c.ping(pl)
                rtts.append(ex.rtt_s)
                retries += ex.attempts - 1
            except (ResponseTimeout, DeviceError, RuntimeError):
                fails += 1
            n += 1
            if time.perf_counter() - last_print > 30:
                last_print = time.perf_counter()
                print(f"  … {n} trocas, {fails} falhas, {retries} retransmissões")
        after = self.counters()
        keys = ("rx_crc_errors", "rx_len_errors", "rx_timeouts", "rx_garbage_bytes", "rx_duplicates")
        d = self.delta(before, after, *keys)
        ok = fails == 0 and retries == 0 and all(v == 0 for v in d.values()) and after["reset_reason"] == before["reset_reason"] \
            and after["uptime_ms"] > before["uptime_ms"]
        return self.record("T07", f"estabilidade: PING aleatório 0–511 B por {self.args.stability_s:.0f} s", ok,
                           exchanges=n, failures=fails, retries=retries, device_error_counter_deltas=d,
                           rtt_ms_median=1e3 * statistics.median(rtts) if rtts else None,
                           rtt_ms_max=1e3 * max(rtts) if rtts else None,
                           min_free_heap=after["min_free_heap"],
                           detail=f"{n} trocas, {fails} falhas, {retries} retransmissões, Δcontadores de erro {d}")

    def run(self):
        meta = {"run_id": self.out.name, "port": self.args.port, "baud": self.args.baud, "seed": self.args.seed,
                "started_utc": datetime.now(timezone.utc).isoformat(), "host_python": sys.version.split()[0]}
        for t in (self.t_boot, self.t_info, self.t_status, self.t_ping_sizes, self.t_faults, self.t_throughput, self.t_stability):
            try:
                t()
            except Exception as e:  # noqa: BLE001
                self.record(t.__name__, t.__name__, False, detail=f"exceção: {e!r}")
        meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
        meta["final_status"] = self.counters()
        meta["host_parser_stats"] = vars(self.c.parser.stats)
        passed = sum(r["passed"] for r in self.results)
        meta["summary"] = f"{passed}/{len(self.results)} aprovados"
        (self.out / "results.json").write_text(json.dumps({"meta": meta, "results": self.results}, indent=1, default=str))
        print(f"\n{meta['summary']} — resultados em {self.out}")
        return passed == len(self.results)


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tv-hil", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="porta serial (padrão: detecta CH340 1A86:7523)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--timeout", type=float, default=1.0, help="timeout de resposta (s)")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--reset", action="store_true", help="reseta a placa via RTS antes de começar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    sub.add_parser("status")
    pp = sub.add_parser("ping")
    pp.add_argument("--size", type=int, default=0)
    pp.add_argument("--count", type=int, default=1)
    sp = sub.add_parser("suite", help="suíte HIL da Fase 1 (Gate 1)")
    sp.add_argument("--out", default="runs/phase1")
    sp.add_argument("--seed", type=int, default=20261127)
    sp.add_argument("--ping-count", type=int, default=50)
    sp.add_argument("--window", type=int, default=4)
    sp.add_argument("--throughput-s", type=float, default=10.0)
    sp.add_argument("--stability-s", type=float, default=300.0)
    g2 = sub.add_parser("gate2", help="suíte HIL do Gate 2 (equivalência bit a bit com BUILTIN_REF)")
    g2.add_argument("--out", default="runs/gate2")
    g2.add_argument("--data", default="tests/gate2", help="diretório com vetores/referência congelados + manifest.json")
    sub.add_parser("model-info")
    g3 = sub.add_parser("gate3a", help="suíte remota da Fase 3A (hil_acq): protocolo, integridade, temporização, S0")
    g3.add_argument("--out", default="runs/phase3a")
    g3.add_argument("--minutes", type=float, default=10.0, help="duração de cada execução principal")
    g3.add_argument("--reps", type=int, default=3)
    aq = sub.add_parser("acquire", help="uma sessão de aquisição (hil_acq)")
    aq.add_argument("--out", default="runs/phase3a/acquire")
    aq.add_argument("--source", choices=["adc", "pattern"], default="adc")
    aq.add_argument("--pattern", choices=["counter", "hash", "extremes"], default="hash")
    aq.add_argument("--seed", type=int, default=1)
    aq.add_argument("--seconds", type=float, default=10.0)
    aq.add_argument("--per-block", type=int, default=36)
    aq.add_argument("--diag", action="store_true")
    sub.add_parser("acq-status")
    args = ap.parse_args(argv)
    args.port = args.port or find_port()

    ser = open_serial(args.port, args.baud)
    try:
        if args.cmd == "suite":
            run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
            out = Path(args.out) / run_id
            out.mkdir(parents=True, exist_ok=True)
            with open(out / "frames.jsonl", "w", encoding="utf-8") as log:
                c = Client(ser, timeout_s=args.timeout, retries=args.retries, log=log)
                return 0 if Suite(c, ser, args, out).run() else 1
        if args.cmd == "gate2":
            from .gate2 import gzip_file, main_gate2

            out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
            out.mkdir(parents=True, exist_ok=True)
            with open(out / "frames.jsonl", "w", encoding="utf-8") as log:
                c = Client(ser, timeout_s=args.timeout, retries=args.retries, log=log)
                rc, _ = main_gate2(c, ser, args, out)
            gzip_file(out / "frames.jsonl")
            return rc
        if args.cmd in ("gate3a", "acquire"):
            from . import acquisition as A
            from .acq_run import Gate3A, run_session

            out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
            out.mkdir(parents=True, exist_ok=True)
            c = Client(ser, timeout_s=args.timeout, retries=args.retries)
            if args.reset:
                hard_reset(ser)
                time.sleep(1.5)
            c.drain(0.5)
            if args.cmd == "gate3a":
                return 0 if Gate3A(c, ser, args, out).run() else 1
            pat = {"counter": A.PAT_COUNTER, "hash": A.PAT_HASH, "extremes": A.PAT_EXTREMES}[args.pattern]
            mode = A.Mode(source=A.SRC_PATTERN if args.source == "pattern" else A.SRC_ADC, pattern=pat, seed=args.seed,
                          per_block=args.per_block, diag=int(args.diag))
            r = run_session(c, mode, 1, int(round(args.seconds * A.RATE_HZ)), out, f"acquire {args.source}")
            print(json.dumps({"passed": r["passed"], "checks": r["checks"], "stop": r["stop"],
                              "timing": r["timing_esp32_clock"], "host_rate": r["rate_host_clock"],
                              "adc": r["adc_values"], "lo": r["lo"]}, indent=1, ensure_ascii=False, default=str))
            return 0 if r["passed"] else 1
        c = Client(ser, timeout_s=args.timeout, retries=args.retries)
        if args.reset:
            hard_reset(ser)
            time.sleep(1.5)
        c.drain(0.3)
        for ev in c.events:
            print("EVT_BOOT", json.dumps(P.decode_boot(ev.payload)))
        if args.cmd == "info":
            print(json.dumps(c.get_info(), indent=1))
        elif args.cmd == "status":
            print(json.dumps(c.get_status(), indent=1))
        elif args.cmd == "model-info":
            print(json.dumps(c.get_model_info(), indent=1, ensure_ascii=False))
        elif args.cmd == "acq-status":
            print(json.dumps(c.acq_status(), indent=1))
        else:
            for _ in range(args.count):
                ex = c.ping(os.urandom(args.size))
                print(f"PONG rid={ex.response.request_id} {args.size} B rtt={ex.rtt_s * 1e3:.2f} ms tentativas={ex.attempts}")
        return 0
    finally:
        ser.close()


if __name__ == "__main__":
    raise SystemExit(main())
