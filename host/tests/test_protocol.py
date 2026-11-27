import struct
from pathlib import Path

import pytest

from tinyml_verify import protocol as P

VECTORS = Path(__file__).resolve().parents[2] / "firmware/common/tvproto/test/vectors.txt"


def load_vectors():
    for line in VECTORS.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        name, ver, typ, rid, phex, fhex = line.split()
        yield name, int(ver), int(typ), int(rid), b"" if phex == "-" else bytes.fromhex(phex), bytes.fromhex(fhex)


def test_crc_anchor():
    assert P.crc16_ccitt_false(b"123456789") == 0x29B1


def test_crc32_anchor():
    assert P.crc32(b"123456789") == 0xCBF43926
    assert P.crc32(b"") == 0


def test_phase1_status_layout_unchanged():
    """Compatibilidade: GET_STATUS continua com 62 bytes exatos (não foi estendido na Fase 2)."""
    assert P.STATUS_LEN == 62


@pytest.mark.parametrize("vec", list(load_vectors()), ids=lambda v: v[0])
def test_vectors_encode_and_parse(vec):
    name, ver, typ, rid, payload, frame = vec
    assert P.encode(typ, rid, payload, version=ver) == frame
    frames = P.Parser().feed(frame)
    assert frames == [P.Frame(ver, typ, rid, payload)]


def test_vectors_byte_by_byte_and_concatenated():
    vecs = list(load_vectors())
    stream = b"".join(v[5] for v in vecs)
    p = P.Parser()
    got = []
    for b in stream:
        got += p.feed(bytes([b]))
    assert [f.request_id for f in got] == [v[3] for v in vecs]


def test_encode_limits():
    with pytest.raises(ValueError):
        P.encode(1, 0, bytes(P.MAX_PAYLOAD + 1))
    with pytest.raises(ValueError):
        P.encode(1, 0x10000)


def test_crc_error_rejected():
    fr = bytearray(P.encode(P.MsgType.PING, 7, b"hello"))
    fr[-1] ^= 1
    p = P.Parser()
    assert p.feed(bytes(fr)) == [] and p.stats.crc_errors == 1


def test_every_single_bit_flip_is_rejected():
    fr = P.encode(P.MsgType.PING, 0x55AA, b"tinyml")
    for i in range(2, len(fr)):  # SYNC excluído: flip nele só causa perda, nunca aceitação
        for bit in range(8):
            bad = bytearray(fr)
            bad[i] ^= 1 << bit
            assert P.Parser().feed(bytes(bad)) == [], (i, bit)


def test_garbage_resync():
    fr = P.encode(P.MsgType.GET_INFO, 3)
    junk = b"\x00\xa5\x11ets Jun  8 2016\r\n\xa5"
    p = P.Parser()
    assert [f.request_id for f in p.feed(junk + fr)] == [3]
    assert p.stats.garbage_bytes == len(junk)


def test_len_error():
    p = P.Parser()
    hdr = b"\xa5\x5a" + struct.pack("<BBHH", 1, 1, 0, P.MAX_PAYLOAD + 1)
    assert p.feed(hdr) == [] and p.stats.len_errors == 1
    assert len(p.feed(P.encode(1, 9))) == 1


def test_interbyte_timeout():
    fr = P.encode(P.MsgType.PING, 1, b"abcdef")
    p = P.Parser(interbyte_timeout_s=0.1)
    assert p.feed(fr[:-3], now_s=10.0) == []
    assert p.poll(10.05) is False
    assert len(p.feed(fr, now_s=10.2)) == 1
    assert p.stats.timeouts == 1


def test_decode_status_roundtrip():
    vals = list(range(1, len(P.STATUS_FIELDS) + 1))
    payload = struct.pack("<B" + "I" * len(vals) + "B", 0, *vals, 4)
    d = P.decode_status(payload)
    assert d["uptime_ms"] == 1 and d["min_free_heap"] == len(vals) and d["reset_reason"] == 4
    with pytest.raises(ValueError):
        P.decode_status(payload[:-1])


def _tdesc(typ, dims, scale, zp):
    return struct.pack("<BB", typ, len(dims)) + struct.pack(f"<{len(dims)}i", *dims) + struct.pack("<fi", scale, zp)


def test_decode_model_info_roundtrip():
    sha = bytes(range(32))
    p = bytes([0, 0]) + sha + b"\x01" + struct.pack("<IIBH", 11328, 3, 1, 8)
    p += _tdesc(9, [1, 187, 1], 0.030882352963, -128) + _tdesc(9, [1, 1], 0.00390625, -128)
    p += struct.pack("<16I", *range(100, 116)) + b"\x05TFLM!" + b"\x03a\nb"
    d = P.decode_model_info(p)
    assert d["model_state"] == "READY" and d["sha256"] == sha.hex() and d["sha_match"]
    assert d["n_operators"] == 8 and d["input"]["dims"] == [1, 187, 1] and d["input"]["zero_point"] == -128
    assert d["output"]["scale_f32_hex"] == struct.pack("<f", 0.00390625).hex()
    assert d["arena_size_configured"] == 100 and d["debuglog_bytes"] == 115
    assert d["tflm_version"] == "TFLM!" and d["debuglog_tail"] == "a\nb" and d["payload_len"] == len(p)


def test_decode_infer():
    p = struct.pack("<BbIIII", 0, -123, 150, 36000, 0xCBF43926, 7) + bytes.fromhex("a09bca3725c99869")
    d = P.decode_infer(p)
    assert d["output_int8"] == -123 and d["input_crc32"] == 0xCBF43926 and d["model_sha8"] == "a09bca3725c99869"
    with pytest.raises(ValueError):
        P.decode_infer(p[:-1])


def test_decode_info():
    payload = struct.pack("<BBBBBIHIBHBHI", 0, 1, 0, 1, 0, 0b111, 512, 115200, 1, 301, 2, 240, 4 << 20)
    payload += bytes.fromhex("a0dd6c03cd00") + b"\x07abc1234" + b"\x00"
    d = P.decode_info(payload)
    assert d["firmware_version"] == "0.1.0" and d["capabilities"] == ["PING", "GET_INFO", "GET_STATUS"]
    assert d["chip_revision"] == "v3.1" and d["mac"] == "a0:dd:6c:03:cd:00" and d["build_id"] == "abc1234"
