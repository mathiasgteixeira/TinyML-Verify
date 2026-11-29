"""Fase 3A — aquisição: espelho Python de firmware/hil_acq/lib/tvacq e verificações do host.

Sem I/O. Layouts em docs/PROTOCOL.md §3.5 (little-endian).

Regras de rotulagem (PHASE3_PLAN.md §1, §3): os padrões de teste são sequências numéricas
para verificar integridade, NÃO são sinais; amostras da fonte ADC representam o estado atual
do circuito (AD8232 sem eletrodos), NÃO são ECG. Valores em mV derivados da tabela de
calibração do dispositivo são "estimados (calibração Vref), exatidão não verificada".
"""
from __future__ import annotations

import bisect
import statistics
import struct
import zlib
from dataclasses import dataclass, field

GET_ACQ_STATUS = 0x23
EVT_ACQ_BLOCK = 0xC1

SRC_ADC, SRC_PATTERN = 0, 1
PAT_COUNTER, PAT_HASH, PAT_EXTREMES = 0, 1, 2
PATTERN_NAMES = {PAT_COUNTER: "counter", PAT_HASH: "hash", PAT_EXTREMES: "extremes"}
ST_IDLE, ST_RUNNING, ST_FINISHED = 0, 1, 2
STATE_NAMES = {ST_IDLE: "IDLE", ST_RUNNING: "RUNNING", ST_FINISHED: "FINISHED"}

RATE_HZ = 360
ATTEN_DB12 = 3
LEAD_US = 2000
MAX_BLOCK = 64
BLOCK_HDR_LEN = 24
MODE_LEN = 12
CALI_POINTS = 65
CALI_STEP = 64
FLAG_PATTERN, FLAG_DIAG = 0x01, 0x02
M32 = 0xFFFFFFFF

_EXTREMES = (0, 4095, 1, 4094, 2048, 2047, 0x555, 0xAAA)


def pattern(kind: int, seed: int, k: int) -> int:
    """Mesmo valor de tvacq_pattern() no firmware (12 bits)."""
    if kind == PAT_COUNTER:
        return (seed + k) & 0x0FFF
    if kind == PAT_HASH:
        x = (k * 0x9E3779B1 + seed) & M32
        x ^= x >> 16
        x = (x * 0x85EBCA6B) & M32
        x ^= x >> 13
        x = (x * 0xC2B2AE35) & M32
        x ^= x >> 16
        return x & 0x0FFF
    if kind == PAT_EXTREMES:
        return _EXTREMES[(seed + k) & 7]
    return 0


def alarm_us(k: int, rate_hz: int = RATE_HZ) -> int:
    """Instante ideal do período k (µs desde o início do temporizador)."""
    return LEAD_US + (k * 1_000_000) // rate_hz


def crc32_u16_seq(values, crc: int = 0) -> int:
    """CRC-32 (zlib) encadeado sobre os valores u16 LE, na ordem."""
    return zlib.crc32(struct.pack(f"<{len(values)}H", *values), crc) & M32


# ------------------------------------------------------------------ configuração

@dataclass
class Mode:
    source: int = SRC_ADC
    pattern: int = PAT_COUNTER
    seed: int = 0
    rate_hz: int = RATE_HZ
    per_block: int = 36
    diag: int = 0
    atten: int = ATTEN_DB12
    reserved: int = 0

    def encode(self) -> bytes:
        return struct.pack("<BBIHBBBB", self.source, self.pattern, self.seed, self.rate_hz, self.per_block,
                           self.diag, self.atten, self.reserved)

    @classmethod
    def decode(cls, b: bytes) -> "Mode":
        return cls(*struct.unpack_from("<BBIHBBBB", b))

    def valid(self) -> bool:
        return (self.source in (SRC_ADC, SRC_PATTERN)
                and (self.source == SRC_ADC or self.pattern in PATTERN_NAMES)
                and self.rate_hz == RATE_HZ and 1 <= self.per_block <= MAX_BLOCK and self.diag in (0, 1)
                and self.atten == ATTEN_DB12 and self.reserved == 0)


def encode_start(session: int, max_samples: int) -> bytes:
    return struct.pack("<HI", session, max_samples)


START_FIXED = "<BH12sIHBBBBBBBBH"  # status session mode lead rate unit ch gpio_out gpio_lp gpio_lm scheme efuse npts step


def decode_start(p: bytes) -> dict:
    (st, session, mode, lead, rate, unit, ch, g_out, g_lp, g_lm, scheme, efuse, npts, step) = struct.unpack_from(START_FIXED, p)
    off = struct.calcsize(START_FIXED)
    mv = list(struct.unpack_from(f"<{npts}H", p, off))
    return {"status": st, "session": session, "mode": Mode.decode(mode), "lead_us": lead, "rate_hz": rate,
            "adc_unit": unit, "adc_channel": ch, "gpio_output": g_out, "gpio_lo_plus": g_lp, "gpio_lo_minus": g_lm,
            "cali_scheme": {0: "none", 1: "line_fitting"}.get(scheme, scheme),
            "cali_efuse": {0: "EFUSE_VREF", 1: "EFUSE_TP", 2: "DEFAULT_VREF", 0xFF: "n/a"}.get(efuse, efuse),
            "cali_points": npts, "cali_step": step, "cali_mv": mv}


def encode_start_resp(session: int, mode: Mode, cali_mv: list[int], scheme: int = 1, efuse: int = 0) -> bytes:
    return struct.pack(START_FIXED, 0, session, mode.encode(), LEAD_US, mode.rate_hz, 1, 0, 36, 32, 33, scheme, efuse,
                       len(cali_mv), CALI_STEP) + struct.pack(f"<{len(cali_mv)}H", *cali_mv)


STOP_FMT = "<BBHIIIIIQIiqIIIHI"  # max_late_us (i32) e sum_late_us (i64) com sinal
STOP_FIELDS = ("status state session samples blocks overruns missed crc32 t0_us t_last_rel_us max_late_us "
               "sum_late_us late_over_period max_conv_us adc_errors ring_max_fill dropped_on_stop").split()


def decode_stop(p: bytes) -> dict:
    return dict(zip(STOP_FIELDS, struct.unpack_from(STOP_FMT, p)))


def encode_stop_resp(**kw) -> bytes:
    return struct.pack(STOP_FMT, *(kw.get(f, 0) for f in STOP_FIELDS))


ACQ_STATUS_FMT = "<BBHIIIIHBHI"
ACQ_STATUS_FIELDS = "status state session samples blocks overruns missed ring_fill lo_now raw_now t_rel_now".split()


def decode_acq_status(p: bytes) -> dict:
    d = dict(zip(ACQ_STATUS_FIELDS, struct.unpack_from(ACQ_STATUS_FMT, p)))
    d["state_name"] = STATE_NAMES.get(d["state"], d["state"])
    return d


def encode_acq_status(**kw) -> bytes:
    return struct.pack(ACQ_STATUS_FMT, *(kw.get(f, 0) for f in ACQ_STATUS_FIELDS))


# ------------------------------------------------------------------ blocos

@dataclass
class Block:
    session: int
    block_seq: int
    first_k: int
    flags: int
    t_first_rel: int
    overruns: int
    missed: int
    values: list[int]
    lo: list[int]
    t_rel: list[int] | None = None


def block_len(n: int, diag: bool) -> int:
    return BLOCK_HDR_LEN + n * (7 if diag else 3)


def encode_block(b: Block) -> bytes:
    n = len(b.values)
    diag = bool(b.flags & FLAG_DIAG)
    out = struct.pack("<HIIBBIII", b.session, b.block_seq, b.first_k, n, b.flags, b.t_first_rel, b.overruns, b.missed)
    out += struct.pack(f"<{n}H", *b.values) + bytes(b.lo)
    if diag:
        out += struct.pack(f"<{n}I", *b.t_rel)
    return out


def decode_block(p: bytes) -> Block:
    session, seq, first_k, n, flags, t_first, ovr, missed = struct.unpack_from("<HIIBBIII", p)
    diag = bool(flags & FLAG_DIAG)
    if n == 0 or n > MAX_BLOCK or len(p) != block_len(n, diag):
        raise ValueError(f"EVT_ACQ_BLOCK: n={n} diag={diag} len={len(p)} inconsistente")
    off = BLOCK_HDR_LEN
    values = list(struct.unpack_from(f"<{n}H", p, off))
    off += 2 * n
    lo = list(p[off: off + n])
    off += n
    t_rel = list(struct.unpack_from(f"<{n}I", p, off)) if diag else None
    return Block(session, seq, first_k, flags, t_first, ovr, missed, values, lo, t_rel)


# ------------------------------------------------------------------ conversão (host)

def mv_estimate(raw: float, cali_mv: list[int], step: int = CALI_STEP) -> float:
    """mV ESTIMADO por interpolação linear na tabela do dispositivo (pontos raw = 0, step, ..., 4095).
    Reproduz a calibração Vref do dispositivo; a exatidão real NÃO é verificada (Fase 3B)."""
    xs = [min(i * step, 4095) for i in range(len(cali_mv))]
    if raw <= xs[0]:
        return float(cali_mv[0])
    if raw >= xs[-1]:
        return float(cali_mv[-1])
    i = bisect.bisect_right(xs, raw) - 1
    x0, x1, y0, y1 = xs[i], xs[i + 1], cali_mv[i], cali_mv[i + 1]
    return y0 + (y1 - y0) * (raw - x0) / (x1 - x0)


def cali_linearity(cali_mv: list[int], step: int = CALI_STEP) -> dict:
    """Ajuste linear da tabela: indica se a calibração do dispositivo é uma reta (esquema line fitting)."""
    xs = [min(i * step, 4095) for i in range(len(cali_mv))]
    n = len(xs)
    mx, my = sum(xs) / n, sum(cali_mv) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    a = sum((x - mx) * (y - my) for x, y in zip(xs, cali_mv)) / sxx
    b = my - a * mx
    res = [y - (a * x + b) for x, y in zip(xs, cali_mv)]
    return {"slope_mv_per_code": a, "offset_mv": b, "max_abs_residual_mv": max(abs(r) for r in res)}


# ------------------------------------------------------------------ verificação de uma sessão

@dataclass
class SessionCheck:
    """Acumula blocos e verifica continuidade, padrão, duplicação e ordem."""
    session: int
    mode: Mode
    next_k: int = 0
    next_seq: int = 0
    blocks: int = 0
    samples: int = 0
    gaps: list[tuple[int, int]] = field(default_factory=list)       # (k esperado, k recebido)
    duplicates: int = 0
    out_of_order: int = 0
    seq_errors: int = 0
    pattern_mismatch: int = 0
    first_mismatch: tuple | None = None
    wrong_session: int = 0
    wrong_flags: int = 0
    crc: int = 0
    values: list[int] = field(default_factory=list)
    lo: list[int] = field(default_factory=list)
    ks: list[int] = field(default_factory=list)
    t_rel: list[int] = field(default_factory=list)
    last_overruns: int = 0
    last_missed: int = 0
    seen_seqs: set[int] = field(default_factory=set)

    def add(self, b: Block) -> None:
        if b.session != self.session:
            self.wrong_session += 1
            return
        exp_flags = (FLAG_PATTERN if self.mode.source == SRC_PATTERN else 0) | (FLAG_DIAG if self.mode.diag else 0)
        if b.flags != exp_flags:
            self.wrong_flags += 1
        if b.block_seq in self.seen_seqs:
            self.duplicates += 1
            return
        self.seen_seqs.add(b.block_seq)
        if b.block_seq != self.next_seq:
            self.seq_errors += 1
        self.next_seq = max(self.next_seq, b.block_seq + 1)
        if b.first_k < self.next_k:
            # bloco novo, mas atrasado em relação a um posterior já recebido (fora de ordem).
            # Não é reinserido: a lacuna registrada antes continua contando como falha.
            self.out_of_order += 1
            return
        if b.first_k > self.next_k:
            self.gaps.append((self.next_k, b.first_k))
        self.blocks += 1
        for i, v in enumerate(b.values):
            k = b.first_k + i
            if self.mode.source == SRC_PATTERN:
                exp = pattern(self.mode.pattern, self.mode.seed, k)
                if v != exp:
                    self.pattern_mismatch += 1
                    if self.first_mismatch is None:
                        self.first_mismatch = (k, v, exp)
            self.ks.append(k)
        self.values += b.values
        self.lo += b.lo
        if b.t_rel is not None:
            self.t_rel += b.t_rel
        self.crc = crc32_u16_seq(b.values, self.crc)
        self.samples += len(b.values)
        self.next_k = b.first_k + len(b.values)
        self.last_overruns, self.last_missed = b.overruns, b.missed

    def missing_samples(self) -> int:
        return sum(b - a for a, b in self.gaps)


def percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return float("nan")
    i = min(len(sorted_vals) - 1, max(0, int(round(q * (len(sorted_vals) - 1)))))
    return sorted_vals[i]


def timing_stats(ks: list[int], t_rel: list[int], rate_hz: int = RATE_HZ) -> dict:
    """Atraso de cada amostra em relação à grade ideal (relógio do ESP32) e jitter (atraso − mediana)."""
    if not ks:
        return {}
    lat = [t - alarm_us(k, rate_hz) for k, t in zip(ks, t_rel)]
    med = statistics.median(lat)
    jit = sorted(abs(x - med) for x in lat)
    lat_s = sorted(lat)
    intervals = sorted(t_rel[i + 1] - t_rel[i] for i in range(len(t_rel) - 1) if ks[i + 1] == ks[i] + 1)
    # taxa pelo relógio do ESP32: regressão linear de t_rel (µs) sobre k com TODAS as amostras
    # (menos sensível ao atraso isolado da 1ª/última amostra do que a razão entre extremos)
    n = len(ks)
    mk, mt = sum(ks) / n, sum(t_rel) / n
    skk = sum((k - mk) ** 2 for k in ks)
    slope_us = sum((k - mk) * (t - mt) for k, t in zip(ks, t_rel)) / skk if skk else float("nan")
    rate_dev = 1e6 / slope_us if slope_us and slope_us == slope_us else float("nan")
    span_t = t_rel[-1] - t_rel[0]
    rate_endpoints = (ks[-1] - ks[0]) / (span_t / 1e6) if span_t > 0 else float("nan")
    return {
        "n": len(lat), "latency_us_min": lat_s[0], "latency_us_median": med, "latency_us_p99": percentile(lat_s, 0.99),
        "latency_us_max": lat_s[-1],
        "jitter_abs_us_p50": percentile(jit, 0.50), "jitter_abs_us_p99": percentile(jit, 0.99),
        "jitter_abs_us_p999": percentile(jit, 0.999), "jitter_abs_us_max": jit[-1],
        "interval_us_min": intervals[0] if intervals else None, "interval_us_max": intervals[-1] if intervals else None,
        "interval_us_median": statistics.median(intervals) if intervals else None,
        "rate_hz_esp32_clock": rate_dev, "rate_ppm_esp32_clock": (rate_dev / rate_hz - 1) * 1e6,
        "rate_method": "regressão t_rel × k, todas as amostras (relógio do próprio ESP32)",
        "rate_ppm_esp32_clock_endpoints": (rate_endpoints / rate_hz - 1) * 1e6,
    }


def host_rate(arrivals: list[tuple[float, int]], rate_hz: int = RATE_HZ) -> dict:
    """Regressão linear (k da última amostra do bloco × instante de chegada no host).
    Mede só erro GROSSEIRO: inclui o erro do relógio do PC e o atraso variável da USB/SO."""
    if len(arrivals) < 3:
        return {}
    ts = [a[0] for a in arrivals]
    ks = [a[1] for a in arrivals]
    n = len(ts)
    mt, mk = sum(ts) / n, sum(ks) / n
    stt = sum((t - mt) ** 2 for t in ts)
    slope = sum((t - mt) * (k - mk) for t, k in zip(ts, ks)) / stt  # amostras por segundo do host
    res = [k - (mk + slope * (t - mt)) for t, k in zip(ts, ks)]
    res_s = sorted(abs(r) / slope for r in res)
    return {"rate_hz_host_clock": slope, "rate_ppm_host_clock": (slope / rate_hz - 1) * 1e6,
            "arrival_residual_ms_p99": 1e3 * percentile(res_s, 0.99), "arrival_residual_ms_max": 1e3 * res_s[-1],
            "duration_s": ts[-1] - ts[0], "n_blocks": n}


def value_stats(values: list[int]) -> dict:
    if not values:
        return {}
    hist: dict[int, int] = {}
    for v in values:
        hist[v] = hist.get(v, 0) + 1
    return {"n": len(values), "min": min(values), "max": max(values), "mean": statistics.fmean(values),
            "std": statistics.pstdev(values), "distinct": len(hist),
            "n_zero": hist.get(0, 0), "n_4095": hist.get(4095, 0),
            "top_codes": sorted(hist.items(), key=lambda kv: -kv[1])[:10]}


def lo_stats(lo: list[int]) -> dict:
    hist = {0: 0, 1: 0, 2: 0, 3: 0}
    for x in lo:
        hist[x & 3] = hist.get(x & 3, 0) + 1
    transitions = sum(1 for i in range(1, len(lo)) if lo[i] != lo[i - 1])
    return {"n": len(lo), "LO+=0,LO-=0": hist[0], "LO+=1,LO-=0": hist[1], "LO+=0,LO-=1": hist[2],
            "LO+=1,LO-=1": hist[3], "transitions": transitions}
