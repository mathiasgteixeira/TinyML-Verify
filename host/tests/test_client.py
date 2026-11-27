"""Testes do cliente contra um dispositivo simulado com a mesma semântica do firmware
(deduplicação por (request_id, type, crc), ERROR para versão/tipo/payload, silêncio em CRC ruim)."""
import io
import json

import pytest

from tinyml_verify import protocol as P
from tinyml_verify.client import Client, DeviceError, ResponseTimeout


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.001  # cada consulta avança 1 ms
        return self.t


class FakeDevice:
    def __init__(self, drop_first_responses=0):
        self.parser = P.Parser()
        self.out = bytearray()
        self.executions = 0
        self.drop = drop_first_responses
        self.last_key = None
        self.last_resp = None

    # Transport
    def write(self, data):
        for fr in self.parser.feed(data):
            self._handle(fr)
        return len(data)

    def read(self, size=1):
        data, self.out = bytes(self.out[:size]), self.out[size:]
        return data

    @property
    def in_waiting(self):
        return len(self.out)

    def _send(self, raw):
        if self.drop:
            self.drop -= 1
            return
        self.out += raw

    def _handle(self, fr):
        key = (fr.request_id, fr.type, P.crc16_ccitt_false(P.encode(fr.type, fr.request_id, fr.payload, fr.version)[2:-2]))
        if key == self.last_key:
            self._send(self.last_resp)
            return
        if fr.version != P.PROTO_VERSION:
            resp = P.encode(P.MsgType.ERROR, fr.request_id, bytes([P.Status.ERR_VERSION, fr.type]))
        elif fr.type == P.MsgType.PING:
            self.executions += 1
            resp = P.encode(P.MsgType.PING | 0x80, fr.request_id, b"\x00" + fr.payload)
        elif fr.type == P.MsgType.INFER_INT8:
            resp = P.encode(P.MsgType.ERROR, fr.request_id, bytes([P.Status.ERR_UNSUPPORTED, fr.type]))
        else:
            resp = P.encode(P.MsgType.ERROR, fr.request_id, bytes([P.Status.ERR_UNKNOWN_TYPE, fr.type]))
        self.last_key, self.last_resp = key, resp
        self._send(resp)


def make(dev, **kw):
    log = io.StringIO()
    return Client(dev, timeout_s=0.05, clock=FakeClock(), log=log, **kw), log


def test_ping_echo_and_request_ids_increment():
    dev = FakeDevice()
    c, _ = make(dev)
    a = c.ping(b"abc")
    b = c.ping(b"")
    assert a.response.payload == b"\x00abc" and b.request.request_id == a.request.request_id + 1


def test_retry_uses_same_request_id_and_device_executes_once():
    dev = FakeDevice(drop_first_responses=1)  # 1ª resposta "perdida"
    c, log = make(dev, retries=2)
    ex = c.ping(b"x")
    assert ex.attempts == 2
    assert dev.executions == 1  # retransmissão não reexecuta (deduplicação)
    txs = [json.loads(line) for line in log.getvalue().splitlines() if '"dir": "tx"' in line]
    assert len({t["request_id"] for t in txs}) == 1


def test_timeout_after_all_retries():
    dev = FakeDevice(drop_first_responses=10)
    c, log = make(dev, retries=2)
    with pytest.raises(ResponseTimeout):
        c.ping(b"x")
    assert log.getvalue().count('"dir": "timeout"') == 3


def test_device_error_mapped():
    c, _ = make(FakeDevice())
    with pytest.raises(DeviceError) as e:
        c.request(P.MsgType.INFER_INT8, bytes(187))
    assert e.value.status == P.Status.ERR_UNSUPPORTED
    with pytest.raises(DeviceError) as e:
        c.request(P.MsgType.PING, version=2)
    assert e.value.status == P.Status.ERR_VERSION


def test_stale_response_ignored():
    dev = FakeDevice()
    c, _ = make(dev)
    dev.out += P.encode(P.MsgType.PING | 0x80, 999, b"\x00old")  # resposta atrasada de outra requisição
    ex = c.ping(b"new")
    assert ex.response.payload == b"\x00new"
    assert [f.request_id for f in c.stale] == [999]


def test_host_tolerates_read_stall_between_chunks():
    """Regressão (runs/phase1/20261127-020107): a resposta chega inteira na UART, mas o
    processo do host lê a 2ª metade 150 ms depois. Não deve haver descarte nem retransmissão."""
    from tinyml_verify.client import Client

    class Clock:
        t = 0.0

        def __call__(self):
            return self.t

    clk = Clock()
    dev = FakeDevice()
    c = Client(dev, timeout_s=1.0, clock=clk)
    raw = P.encode(P.MsgType.PING | 0x80, 5, b"\x00" + bytes(300))
    c.parser.feed(raw[:100], clk())
    clk.t += 0.150
    assert c.parser.feed(raw[100:], clk()) != []
    assert c.parser.stats.timeouts == 0
    assert c.parser.interbyte_timeout_s == P.HOST_INTERBYTE_TIMEOUT_S


def test_boot_event_collected():
    dev = FakeDevice()
    dev.out += P.encode(P.MsgType.EVT_BOOT, 0, bytes([1, 0, 1, 0, 1]) + b"\x03abc")
    c, _ = make(dev)
    c.ping()
    assert len(c.events) == 1 and P.decode_boot(c.events[0].payload)["build_id"] == "abc"
