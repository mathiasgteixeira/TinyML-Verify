"""Protocolo serial TinyML-Verify v1 — codificação, parser incremental e decodificadores.

Espelha firmware/common/tvproto (ver docs/PROTOCOL.md). Sem dependência de I/O.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum

SYNC = b"\xA5\x5A"
PROTO_VERSION = 1
HEADER_LEN = 8
CRC_LEN = 2
OVERHEAD = HEADER_LEN + CRC_LEN
MAX_PAYLOAD = 512
MAX_PING_PAYLOAD = MAX_PAYLOAD - 1
DEFAULT_INTERBYTE_TIMEOUT_S = 0.100  # valor do firmware (tempo de chegada real na UART)
# No host, o "tempo do byte" é o instante em que o processo LEU o buffer do SO, não o de
# chegada; pausas de agendamento do Windows > 100 ms já causaram 1 descarte falso
# (runs/phase1/20261127-020107). Por isso o host usa um limite maior.
HOST_INTERBYTE_TIMEOUT_S = 0.500


class MsgType(IntEnum):
    PING = 0x01
    GET_INFO = 0x02
    GET_STATUS = 0x03
    INFER_INT8 = 0x10
    GET_MODEL_INFO = 0x11
    SET_MODE_ACQUISITION = 0x20
    START_ACQUISITION = 0x21
    STOP_ACQUISITION = 0x22
    GET_ACQ_STATUS = 0x23  # Fase 3A (hil_acq)
    EVT_BOOT = 0xC0
    EVT_ACQ_BLOCK = 0xC1  # Fase 3A (hil_acq), request_id = 0
    ERROR = 0xFF


RESPONSE_FLAG = 0x80


class Status(IntEnum):
    OK = 0x00
    ERR_UNKNOWN_TYPE = 0x01
    ERR_BAD_PAYLOAD = 0x02
    ERR_VERSION = 0x03
    ERR_UNSUPPORTED = 0x04
    ERR_BUSY = 0x05
    ERR_INTERNAL = 0x06
    ERR_MODEL = 0x07


CAPABILITIES = {0: "PING", 1: "GET_INFO", 2: "GET_STATUS", 3: "INFER_INT8", 4: "ACQUISITION", 5: "GET_MODEL_INFO"}


def crc32(data: bytes) -> int:
    """CRC-32 IEEE (zlib) — mesmo algoritmo de tv_crc32 no firmware."""
    import zlib

    return zlib.crc32(data) & 0xFFFFFFFF


def crc16_ccitt_false(data: bytes, crc: int = 0xFFFF) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, sem reflexão, xorout 0)."""
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class Frame:
    version: int
    type: int
    request_id: int
    payload: bytes = b""

    @property
    def status(self) -> int | None:
        """Status de respostas/erros (1º byte do payload)."""
        return self.payload[0] if self.payload and (self.type & RESPONSE_FLAG) else None


def encode(type_: int, request_id: int, payload: bytes = b"", version: int = PROTO_VERSION) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload de {len(payload)} bytes excede {MAX_PAYLOAD}")
    if not (0 <= request_id <= 0xFFFF and 0 <= type_ <= 0xFF and 0 <= version <= 0xFF):
        raise ValueError("campo fora do intervalo")
    body = struct.pack("<BBHH", version, type_, request_id, len(payload)) + payload
    return SYNC + body + struct.pack("<H", crc16_ccitt_false(body))


@dataclass
class ParserStats:
    frames_ok: int = 0
    crc_errors: int = 0
    len_errors: int = 0
    timeouts: int = 0
    garbage_bytes: int = 0
    bytes: int = 0


@dataclass
class Parser:
    """Parser incremental, mesma máquina de estados do firmware.

    feed() devolve a lista de quadros válidos completados. now_s é opcional;
    se fornecido, aplica o timeout entre bytes.
    """

    interbyte_timeout_s: float = DEFAULT_INTERBYTE_TIMEOUT_S
    stats: ParserStats = field(default_factory=ParserStats)

    def __post_init__(self) -> None:
        self._reset()
        self._last: float | None = None

    def _reset(self) -> None:
        self._state = 0  # 0 SYNC0, 1 SYNC1, 2 HEADER, 3 PAYLOAD, 4 CRC
        self._buf = bytearray()
        self._plen = 0

    @property
    def in_frame(self) -> bool:
        return self._state != 0

    def poll(self, now_s: float) -> bool:
        if self._state != 0 and self._last is not None and now_s - self._last > self.interbyte_timeout_s:
            self.stats.timeouts += 1
            self._reset()
            return True
        return False

    def feed(self, data: bytes, now_s: float | None = None) -> list[Frame]:
        out: list[Frame] = []
        for c in data:
            if now_s is not None:
                self.poll(now_s)
                self._last = now_s
            self.stats.bytes += 1
            st = self._state
            if st == 0:
                if c == 0xA5:
                    self._state = 1
                else:
                    self.stats.garbage_bytes += 1
            elif st == 1:
                if c == 0x5A:
                    self._state, self._buf = 2, bytearray()
                elif c == 0xA5:
                    self.stats.garbage_bytes += 1
                else:
                    self.stats.garbage_bytes += 2
                    self._reset()
            elif st == 2:
                self._buf.append(c)
                if len(self._buf) == 6:
                    self._plen = struct.unpack_from("<H", self._buf, 4)[0]
                    if self._plen > MAX_PAYLOAD:
                        self.stats.len_errors += 1
                        self._reset()
                    else:
                        self._state = 3 if self._plen else 4
            elif st == 3:
                self._buf.append(c)
                if len(self._buf) == 6 + self._plen:
                    self._state = 4
            else:  # CRC
                self._buf.append(c)
                if len(self._buf) == 6 + self._plen + 2:
                    body, crc_rx = bytes(self._buf[:-2]), struct.unpack_from("<H", self._buf, len(self._buf) - 2)[0]
                    self._reset()
                    if crc16_ccitt_false(body) != crc_rx:
                        self.stats.crc_errors += 1
                    else:
                        self.stats.frames_ok += 1
                        ver, typ, rid, _ = struct.unpack_from("<BBHH", body)
                        out.append(Frame(ver, typ, rid, body[6:]))
        return out


# ---------------------------------------------------------------- decodificadores

def _lstr(p: bytes, off: int) -> tuple[str, int]:
    n = p[off]
    return p[off + 1 : off + 1 + n].decode("ascii", errors="replace"), off + 1 + n


def decode_info(payload: bytes) -> dict:
    (status, proto, fmaj, fmin, fpat, caps, maxp, baud, model, rev, cores, mhz, flash) = struct.unpack_from(
        "<BBBBBIHIBHBHI", payload, 0
    )
    mac = payload[25:31]
    build, off = _lstr(payload, 31)
    model_id, off = _lstr(payload, off)
    return {
        "status": status,
        "protocol_version": proto,
        "firmware_version": f"{fmaj}.{fmin}.{fpat}",
        "capabilities": [name for bit, name in CAPABILITIES.items() if caps & (1 << bit)],
        "capabilities_raw": caps,
        "max_payload": maxp,
        "baud": baud,
        "chip_model": model,
        "chip_revision": f"v{rev // 100}.{rev % 100}",
        "cores": cores,
        "cpu_mhz": mhz,
        "flash_size": flash,
        "mac": ":".join(f"{b:02x}" for b in mac),
        "build_id": build,
        "model_id": model_id,
    }


STATUS_FIELDS = (
    "uptime_ms rx_frames_ok rx_crc_errors rx_len_errors rx_timeouts rx_garbage_bytes rx_version_errors "
    "rx_unknown_type rx_bad_payload rx_duplicates tx_frames tx_bytes rx_bytes free_heap min_free_heap"
).split()
STATUS_LEN = 1 + 4 * len(STATUS_FIELDS) + 1


def decode_status(payload: bytes) -> dict:
    if len(payload) != STATUS_LEN:
        raise ValueError(f"GET_STATUS: esperado {STATUS_LEN} bytes, recebido {len(payload)}")
    vals = struct.unpack_from("<B" + "I" * len(STATUS_FIELDS) + "B", payload)
    d = {"status": vals[0], **dict(zip(STATUS_FIELDS, vals[1:-1]))}
    d["reset_reason"] = vals[-1]
    return d


def decode_boot(payload: bytes) -> dict:
    proto, fmaj, fmin, fpat, rr = struct.unpack_from("<BBBBB", payload)
    build, _ = _lstr(payload, 5)
    return {"protocol_version": proto, "firmware_version": f"{fmaj}.{fmin}.{fpat}", "reset_reason": rr, "build_id": build}


MODEL_STATES = {0: "READY", 1: "SHA_MISMATCH", 2: "SCHEMA_ERROR", 3: "ALLOC_ERROR", 4: "TENSOR_MISMATCH",
                5: "NOT_INITIALIZED"}
TFLITE_TYPES = {0: "notype", 1: "float32", 2: "int32", 3: "uint8", 4: "int64", 9: "int8"}  # TfLiteType


def _tensor_desc(p: bytes, off: int) -> tuple[dict, int]:
    typ, nd = p[off], p[off + 1]
    off += 2
    dims = list(struct.unpack_from(f"<{nd}i", p, off))
    off += 4 * nd
    scale_bits = p[off : off + 4]
    (scale,) = struct.unpack_from("<f", p, off)
    (zp,) = struct.unpack_from("<i", p, off + 4)
    return {"type": TFLITE_TYPES.get(typ, typ), "type_code": typ, "dims": dims, "scale": scale,
            "scale_f32_hex": scale_bits.hex(), "zero_point": zp}, off + 8


def decode_model_info(payload: bytes) -> dict:
    p = payload
    d = {"status": p[0], "model_state": MODEL_STATES.get(p[1], p[1]), "sha256": p[2:34].hex(), "sha_match": bool(p[34])}
    d["model_size"], d["schema_version"], d["n_subgraphs"], d["n_operators"] = struct.unpack_from("<IIBH", p, 35)
    off = 35 + 11
    d["input"], off = _tensor_desc(p, off)
    d["output"], off = _tensor_desc(p, off)
    names = ("arena_size_configured arena_used heap_free_before_init heap_free_after_init heap_free_before_first_invoke "
             "heap_free_after_first_invoke heap_free_now heap_min_free_ever loop_stack_size loop_stack_min_free "
             "first_invoke_us first_invoke_cycles infer_count infer_errors debuglog_calls debuglog_bytes").split()
    vals = struct.unpack_from(f"<{len(names)}I", p, off)
    d.update(zip(names, vals))
    off += 4 * len(names)
    d["tflm_version"], off = _lstr(p, off)
    d["debuglog_tail"], off = _lstr(p, off)
    d["payload_len"] = off
    return d


INFER_RESP_LEN = 26


def decode_infer(payload: bytes) -> dict:
    if len(payload) != INFER_RESP_LEN:
        raise ValueError(f"INFER_INT8: esperado {INFER_RESP_LEN} bytes, recebido {len(payload)}")
    status, out, us, cyc, crc, seq = struct.unpack_from("<BbIIII", payload)
    return {"status": status, "output_int8": out, "latency_us": us, "latency_cycles": cyc, "input_crc32": crc,
            "infer_seq": seq, "model_sha8": payload[18:26].hex()}


def decode_error(payload: bytes) -> dict:
    return {"status": Status(payload[0]).name if payload[0] in Status._value2member_map_ else payload[0],
            "req_type": payload[1] if len(payload) > 1 else None}
