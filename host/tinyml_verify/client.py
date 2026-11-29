"""Cliente serial do protocolo TinyML-Verify v1.

- correlação por request_id; respostas atrasadas são descartadas e registradas;
- timeout de resposta + retransmissão do MESMO quadro (mesmo request_id), para que
  a deduplicação do firmware evite execução repetida (RF-08);
- eventos não solicitados (EVT_BOOT) guardados em .events;
- log JSONL opcional de todos os quadros.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import IO, Callable, Protocol

from . import protocol as P


class Transport(Protocol):
    def write(self, data: bytes) -> int | None: ...
    def read(self, size: int = 1) -> bytes: ...
    @property
    def in_waiting(self) -> int: ...


class ResponseTimeout(TimeoutError):
    pass


class DeviceError(RuntimeError):
    def __init__(self, frame: P.Frame):
        self.frame = frame
        d = P.decode_error(frame.payload)
        super().__init__(f"ERROR do dispositivo: status={d['status']} req_type=0x{(d['req_type'] or 0):02x}")
        self.status = frame.payload[0]


@dataclass
class Exchange:
    request: P.Frame
    response: P.Frame
    rtt_s: float
    attempts: int
    tx_bytes: int
    rx_bytes: int


class Client:
    def __init__(self, transport: Transport, timeout_s: float = 1.0, retries: int = 2,
                 log: IO[str] | None = None, clock: Callable[[], float] = time.perf_counter):
        self.t = transport
        self.timeout_s = timeout_s
        self.retries = retries
        self.log = log
        self.clock = clock
        self.parser = P.Parser(interbyte_timeout_s=P.HOST_INTERBYTE_TIMEOUT_S)
        self._next_id = 1
        self.events: list[P.Frame] = []
        self.stale: list[P.Frame] = []
        self._rxq: list[P.Frame] = []
        # Fase 3A: blocos de aquisição (EVT_ACQ_BLOCK) vão para on_block(frame, t_host) se definido,
        # senão para acq_blocks; nunca são tratados como respostas nem como "stale".
        self.on_block: Callable[[P.Frame, float], None] | None = None
        self.acq_blocks: list[tuple[P.Frame, float]] = []

    # ------------------------------------------------------------------ util
    def next_request_id(self) -> int:
        rid = self._next_id
        self._next_id = (self._next_id + 1) & 0xFFFF
        return rid

    def _log(self, direction: str, frame_bytes: bytes | None = None, frame: P.Frame | None = None, **extra) -> None:
        if not self.log:
            return
        rec = {"t": time.time(), "dir": direction, **extra}
        if frame is not None:
            rec.update(type=frame.type, request_id=frame.request_id, version=frame.version,
                       payload_len=len(frame.payload), payload_hex=frame.payload.hex())
        if frame_bytes is not None:
            rec["raw_len"] = len(frame_bytes)
        self.log.write(json.dumps(rec) + "\n")

    def send_raw(self, data: bytes, note: str = "") -> None:
        self.t.write(data)
        self._log("tx_raw", data, raw_hex=data.hex(), note=note)

    def pump(self, wait_s: float = 0.0) -> list[P.Frame]:
        """Lê o que houver (até wait_s) e devolve quadros recebidos (não eventos)."""
        deadline = self.clock() + wait_s
        while True:
            n = self.t.in_waiting
            data = self.t.read(n) if n else b""
            if data:
                now = self.clock()
                for fr in self.parser.feed(data, now):
                    if fr.type == P.MsgType.EVT_ACQ_BLOCK:
                        if self.on_block is not None:
                            self.on_block(fr, now)
                        else:
                            self.acq_blocks.append((fr, now))
                        continue
                    self._log("rx", frame=fr)
                    if fr.type == P.MsgType.EVT_BOOT:
                        self.events.append(fr)
                    else:
                        self._rxq.append(fr)
            else:
                self.parser.poll(self.clock())
                if self.clock() < deadline:
                    time.sleep(0.0005)
            if self.clock() >= deadline and not self.t.in_waiting:
                break
        out, self._rxq = self._rxq, []
        return out

    def drain(self, quiet_s: float = 0.3) -> list[P.Frame]:
        """Consome tudo até a linha ficar em silêncio por quiet_s."""
        got = []
        while True:
            new = self.pump(quiet_s)
            got += new
            if not new:
                return got

    # ------------------------------------------------------------- requisição
    def request(self, type_: int, payload: bytes = b"", request_id: int | None = None,
                version: int = P.PROTO_VERSION, raise_on_error: bool = True) -> Exchange:
        rid = self.next_request_id() if request_id is None else request_id
        raw = P.encode(type_, rid, payload, version=version)
        req = P.Frame(version, type_, rid, payload)
        rx_before = self.parser.stats.bytes
        t0 = self.clock()
        for attempt in range(1, self.retries + 2):
            self.t.write(raw)
            self._log("tx", raw, frame=req, attempt=attempt)
            deadline = self.clock() + self.timeout_s
            while self.clock() < deadline:
                for fr in self.pump(min(0.02, max(0.0, deadline - self.clock()))):
                    if fr.request_id == rid and fr.type in (type_ | P.RESPONSE_FLAG, P.MsgType.ERROR):
                        rtt = self.clock() - t0
                        self._log("match", frame=fr, rtt_us=round(rtt * 1e6), attempts=attempt)
                        # quadros extras pendentes voltam para a fila
                        ex = Exchange(req, fr, rtt, attempt, len(raw) * attempt, self.parser.stats.bytes - rx_before)
                        if fr.type == P.MsgType.ERROR and raise_on_error:
                            raise DeviceError(fr)
                        return ex
                    self.stale.append(fr)
                    self._log("stale", frame=fr, expected_request_id=rid)
            self._log("timeout", request_id=rid, attempt=attempt)
        raise ResponseTimeout(f"sem resposta para type=0x{type_:02x} request_id={rid} após {self.retries + 1} tentativas")

    def ping(self, payload: bytes = b"") -> Exchange:
        ex = self.request(P.MsgType.PING, payload)
        if ex.response.payload[1:] != payload or ex.response.payload[0] != P.Status.OK:
            raise RuntimeError("PING: eco divergente")
        return ex

    def get_info(self) -> dict:
        return P.decode_info(self.request(P.MsgType.GET_INFO).response.payload)

    def get_status(self) -> dict:
        return P.decode_status(self.request(P.MsgType.GET_STATUS).response.payload)

    def get_model_info(self) -> dict:
        return P.decode_model_info(self.request(P.MsgType.GET_MODEL_INFO).response.payload)

    def infer(self, vector: bytes) -> tuple[dict, Exchange]:
        ex = self.request(P.MsgType.INFER_INT8, vector)
        return P.decode_infer(ex.response.payload), ex

    # Fase 3A (hil_acq)
    def acq_set_mode(self, mode) -> bytes:
        return self.request(P.MsgType.SET_MODE_ACQUISITION, mode.encode()).response.payload

    def acq_start(self, session: int, max_samples: int) -> dict:
        from . import acquisition as A

        return A.decode_start(self.request(P.MsgType.START_ACQUISITION, A.encode_start(session, max_samples)).response.payload)

    def acq_stop(self) -> dict:
        from . import acquisition as A

        # o dispositivo descarrega o anel (blocos pendentes) ANTES de responder: timeout maior
        saved, self.timeout_s = self.timeout_s, max(self.timeout_s, 5.0)
        try:
            return A.decode_stop(self.request(P.MsgType.STOP_ACQUISITION).response.payload)
        finally:
            self.timeout_s = saved

    def acq_status(self) -> dict:
        from . import acquisition as A

        return A.decode_acq_status(self.request(P.MsgType.GET_ACQ_STATUS).response.payload)


# ---------------------------------------------------------------- serial real

def open_serial(port: str, baud: int = 115200):
    """Abre a porta sem acionar o auto-reset (DTR/RTS desativados antes do open)."""
    import serial  # pyserial

    s = serial.Serial()
    s.port, s.baudrate, s.timeout, s.write_timeout = port, baud, 0, 2.0
    s.dtr = False
    s.rts = False
    s.open()
    return s


def hard_reset(ser) -> None:
    """Pulso em EN via RTS (circuito de auto-reset da placa), mantendo IO0 alto (DTR=False)."""
    ser.dtr = False
    ser.rts = True
    time.sleep(0.12)
    ser.rts = False
