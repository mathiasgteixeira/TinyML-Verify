"""Dispositivo SIMULADO de aquisição (Fase 3A, testes [SIM] no PC).

Mesma semântica de protocolo do firmware hil_acq (docs/PROTOCOL.md §3.5), sem temporização real:
as amostras são geradas a cada leitura do transporte. A fonte "ADC" do simulador produz códigos
pseudoaleatórios em torno de um nível fixo — NÃO representa o circuito real nem ECG.

Injeção de falhas (para provar que o host detecta cada uma):
  drop_blocks     blocos (block_seq) descartados na "linha"
  dup_blocks      blocos enviados duas vezes
  swap_blocks     pares (a, b): o bloco a é atrasado e enviado depois de b
  corrupt_value   blocos com um valor alterado e CRC do quadro recalculado (erro "no dispositivo")
  corrupt_crc     blocos com um byte trocado depois do CRC (erro "na linha")
  overrun_at      índices k cujas amostras são descartadas no anel (contadas em overruns)
  missed_at       índices k pulados pelo temporizador (contados em missed)
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from . import acquisition as A
from . import protocol as P


@dataclass
class Faults:
    drop_blocks: set[int] = field(default_factory=set)
    dup_blocks: set[int] = field(default_factory=set)
    swap_blocks: dict[int, int] = field(default_factory=dict)
    corrupt_value: set[int] = field(default_factory=set)
    corrupt_crc: set[int] = field(default_factory=set)
    overrun_at: set[int] = field(default_factory=set)
    missed_at: set[int] = field(default_factory=set)


CALI_MV = [round(142 + 0.79 * min(i * A.CALI_STEP, 4095)) for i in range(A.CALI_POINTS)]  # reta fictícia


class SimAcqDevice:
    def __init__(self, faults: Faults | None = None, samples_per_read: int = 90, seed: int = 1, speed: float = 40.0):
        self.f = faults or Faults()
        self.speed = speed
        self.t_start = time.perf_counter()
        self.parser = P.Parser()
        self.out = bytearray()
        self.spr = samples_per_read
        self.rng = random.Random(seed)
        self.mode = A.Mode()
        self.state = A.ST_IDLE
        self.session = 0
        self.last_key = None
        self.last_resp = b""
        self.starts = 0
        self._reset_counters()

    def _reset_counters(self):
        self.k = 0
        self.samples = self.blocks = self.overruns = self.missed = 0
        self.crc = 0
        self.max_samples = 0
        self.pending: list[tuple[int, int, int, int]] = []  # (k, v, lo, t_rel)
        self.delayed: dict[int, bytes] = {}

    # ------------------------------------------------------------- transporte
    def write(self, data):
        for fr in self.parser.feed(data):
            self._handle(fr)
        return len(data)

    def read(self, size=1):
        self._produce()
        data, self.out = bytes(self.out[:size]), self.out[size:]
        return data

    @property
    def in_waiting(self):
        self._produce()
        return len(self.out)

    # ------------------------------------------------------------- geração
    def _value(self, k: int) -> int:
        if self.mode.source == A.SRC_PATTERN:
            return A.pattern(self.mode.pattern, self.mode.seed, k)
        return max(0, min(4095, int(self.rng.gauss(1900, 6))))

    def _produce(self, flush: bool = False):
        # ritmo temporizado: 360 Hz acelerado por self.speed (como no hardware, a linha fica
        # vazia entre blocos; isso permite ao cliente detectar silêncio e sair de pump()).
        if self.state == A.ST_RUNNING:
            due = int((time.perf_counter() - self.t_start) * self.mode.rate_hz * self.speed) - self.k
            for _ in range(max(0, min(due, 4 * self.spr))):
                if self.max_samples and self.samples >= self.max_samples:
                    self.state = A.ST_FINISHED
                    break
                k = self.k
                self.k += 1
                if k in self.f.missed_at:
                    self.missed += 1
                    continue
                v = self._value(k)
                self.crc = A.crc32_u16_seq([v], self.crc)
                self.samples += 1
                if k in self.f.overrun_at:
                    self.overruns += 1
                    continue
                self.pending.append((k, v, 0b11, (A.alarm_us(k) + 7) & 0xFFFFFFFF))
        if self.state == A.ST_FINISHED:
            flush = True  # como o firmware: ao atingir max_samples, o bloco parcial é enviado
        while len(self.pending) >= self.mode.per_block or (flush and self.pending):
            self._emit(self.pending[: self.mode.per_block])
            self.pending = self.pending[self.mode.per_block:]

    def _emit(self, samples):
        flags = (A.FLAG_PATTERN if self.mode.source == A.SRC_PATTERN else 0) | (A.FLAG_DIAG if self.mode.diag else 0)
        seq = self.blocks
        self.blocks += 1
        b = A.Block(self.session, seq, samples[0][0], flags, samples[0][3], self.overruns, self.missed,
                    [s[1] for s in samples], [s[2] for s in samples], [s[3] for s in samples] if self.mode.diag else None)
        if seq in self.f.corrupt_value:
            b.values[0] ^= 0x001
        raw = P.encode(P.MsgType.EVT_ACQ_BLOCK, 0, A.encode_block(b))
        if seq in self.f.corrupt_crc:
            raw = raw[:12] + bytes([raw[12] ^ 0x40]) + raw[13:]
        if seq in self.f.drop_blocks:
            return
        if seq in self.f.swap_blocks:
            self.delayed[self.f.swap_blocks[seq]] = raw
            return
        self.out += raw
        if seq in self.f.dup_blocks:
            self.out += raw
        if seq in self.delayed:
            self.out += self.delayed.pop(seq)

    # ------------------------------------------------------------- comandos
    def _resp(self, fr, type_, payload):
        return P.encode(type_, fr.request_id, payload)

    def _err(self, fr, st):
        return P.encode(P.MsgType.ERROR, fr.request_id, bytes([st, fr.type]))

    def _handle(self, fr):
        key = (fr.request_id, fr.type, P.crc16_ccitt_false(P.encode(fr.type, fr.request_id, fr.payload, fr.version)[2:-2]))
        if key == self.last_key:
            self.out += self.last_resp
            return
        t = fr.type
        if t == P.MsgType.PING:
            resp = self._resp(fr, t | 0x80, b"\x00" + fr.payload)
        elif t == P.MsgType.SET_MODE_ACQUISITION:
            if self.state == A.ST_RUNNING:
                resp = self._err(fr, P.Status.ERR_BUSY)
            elif len(fr.payload) != A.MODE_LEN or not A.Mode.decode(fr.payload).valid():
                resp = self._err(fr, P.Status.ERR_BAD_PAYLOAD)
            else:
                self.mode = A.Mode.decode(fr.payload)
                resp = self._resp(fr, t | 0x80, b"\x00" + self.mode.encode())
        elif t == P.MsgType.START_ACQUISITION:
            if self.state == A.ST_RUNNING:
                resp = self._err(fr, P.Status.ERR_BUSY)
            elif len(fr.payload) != 6:
                resp = self._err(fr, P.Status.ERR_BAD_PAYLOAD)
            else:
                self._reset_counters()
                self.session, self.max_samples = int.from_bytes(fr.payload[:2], "little"), int.from_bytes(fr.payload[2:], "little")
                self.state = A.ST_RUNNING
                self.t_start = time.perf_counter()
                self.starts += 1
                resp = self._resp(fr, t | 0x80, A.encode_start_resp(self.session, self.mode, CALI_MV))
        elif t == P.MsgType.STOP_ACQUISITION:
            if fr.payload:
                resp = self._err(fr, P.Status.ERR_BAD_PAYLOAD)
            else:
                if self.state != A.ST_IDLE:
                    self.state = A.ST_FINISHED
                self._produce(flush=True)
                for raw in self.delayed.values():
                    self.out += raw
                self.delayed.clear()
                resp = self._resp(fr, t | 0x80, A.encode_stop_resp(
                    status=0, state=self.state, session=self.session, samples=self.samples, blocks=self.blocks,
                    overruns=self.overruns, missed=self.missed, crc32=self.crc, t0_us=1_000_000,
                    t_last_rel_us=A.alarm_us(max(self.k - 1, 0)) + 7, max_late_us=9, sum_late_us=7 * self.samples))
                self.state = A.ST_IDLE if self.state == A.ST_FINISHED else self.state
        elif t == P.MsgType.GET_ACQ_STATUS:
            resp = self._err(fr, P.Status.ERR_BAD_PAYLOAD) if fr.payload else self._resp(fr, t | 0x80, A.encode_acq_status(
                status=0, state=self.state, session=self.session, samples=self.samples, blocks=self.blocks,
                overruns=self.overruns, missed=self.missed, ring_fill=len(self.pending), lo_now=3, raw_now=1900))
        elif t == P.MsgType.INFER_INT8:
            resp = self._err(fr, P.Status.ERR_UNSUPPORTED)
        else:
            resp = self._err(fr, P.Status.ERR_UNKNOWN_TYPE)
        self.last_key, self.last_resp = key, resp
        self.out += resp
