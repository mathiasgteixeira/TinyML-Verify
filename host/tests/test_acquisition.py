"""Fase 3A — testes [SW] do espelho Python da tvacq e [SIM] do executor de sessões contra o
dispositivo simulado, incluindo injeção de falhas (cada falha precisa ser detectada)."""
from pathlib import Path

import pytest

from tinyml_verify import acquisition as A
from tinyml_verify import protocol as P
from tinyml_verify.acq_run import run_session
from tinyml_verify.client import Client, DeviceError
from tinyml_verify.sim_acq import Faults, SimAcqDevice

VECTORS = Path(__file__).resolve().parents[2] / "firmware/hil_acq/lib/tvacq/test/vectors.txt"


# ------------------------------------------------------------------ [SW] espelho Python × vetores

def test_vectors_file_matches_python_mirror():
    """Os mesmos vetores conferidos pelo teste C nativo (test_tvacq.c) batem com o Python."""
    n = 0
    for line in VECTORS.read_text(encoding="ascii").splitlines():
        f = line.split()
        if f[0] == "P":
            assert A.pattern(int(f[1]), int(f[2]), int(f[3])) == int(f[4])
        elif f[0] == "A":
            assert A.alarm_us(int(f[1]), int(f[2])) == int(f[3])
        elif f[0] == "C":
            assert A.crc32_u16_seq([int(x) for x in f[3:]]) == int(f[1])
        elif f[0] == "M":
            b = bytes.fromhex(f[2])
            ok = len(b) == A.MODE_LEN and A.Mode.decode(b).valid()
            assert ok == (f[1] == "0")
        elif f[0] == "B":
            blk = A.decode_block(bytes.fromhex(f[1]))
            assert A.encode_block(blk).hex() == f[1]
            assert (blk.session, blk.block_seq, blk.first_k) == (int(f[2]), int(f[3]), int(f[4]))
        n += 1
    assert n > 200


def test_alarm_grid_mean_is_exact():
    d = {A.alarm_us(k + 1) - A.alarm_us(k) for k in range(100000)}
    assert d == {2777, 2778}
    assert A.alarm_us(216000) - A.LEAD_US == 600_000_000


def test_block_roundtrip_and_length_errors():
    b = A.Block(5, 9, 100, A.FLAG_DIAG, 77, 0, 0, [1, 2, 4095], [0, 1, 3], [10, 20, 30])
    raw = A.encode_block(b)
    assert len(raw) == A.block_len(3, True)
    assert A.decode_block(raw) == b
    with pytest.raises(ValueError):
        A.decode_block(raw[:-1])


def test_mv_estimate_linear_table():
    table = [round(100 + 0.8 * min(i * 64, 4095)) for i in range(65)]
    assert A.mv_estimate(0, table) == table[0]
    assert A.mv_estimate(4095, table) == table[-1]
    assert abs(A.mv_estimate(2000, table) - (100 + 0.8 * 2000)) < 1.0
    lin = A.cali_linearity(table)
    assert abs(lin["slope_mv_per_code"] - 0.8) < 1e-3 and lin["max_abs_residual_mv"] <= 0.6


def test_timing_stats_detects_jitter():
    ks = list(range(1000))
    t = [A.alarm_us(k) + 10 for k in ks]
    t[500] += 300
    s = A.timing_stats(ks, t)
    assert s["latency_us_median"] == 10 and s["jitter_abs_us_max"] == 300 and s["jitter_abs_us_p99"] == 0


# ------------------------------------------------------------------ [SIM] dispositivo simulado

def client(dev):
    return Client(dev, timeout_s=0.5)


PAT = A.Mode(source=A.SRC_PATTERN, pattern=A.PAT_HASH, seed=42, per_block=36, diag=1)


def test_clean_session_passes_all_checks():
    r = run_session(client(SimAcqDevice()), PAT, 7, 3600, None, progress=False)
    assert r["passed"], r["checks"]
    assert r["received"]["samples"] == 3600 and r["stop"]["crc32"] == r["received"]["crc32_host"]


def test_adc_source_session_and_labels():
    mode = A.Mode(source=A.SRC_ADC, per_block=64, diag=0)
    r = run_session(client(SimAcqDevice()), mode, 8, 1000, None, progress=False)  # 1000 não é múltiplo de 64
    assert r["passed"], r["checks"]
    assert r["checks"]["pattern_exact"] is None
    assert "não é ECG" in r["source_label"] and "DESCONECTADO" in r["physical_condition"]


@pytest.mark.parametrize("faults,failed", [
    (Faults(drop_blocks={3}), {"no_gaps", "crc32_equal", "block_seq_continuous", "complete", "blocks_equal"}),
    (Faults(dup_blocks={3}), {"no_duplicates"}),
    (Faults(swap_blocks={2: 3}), {"no_out_of_order", "no_gaps"}),
    (Faults(corrupt_value={4}), {"pattern_exact", "crc32_equal"}),
    (Faults(corrupt_crc={5}), {"host_frame_crc_errors_zero", "no_gaps", "crc32_equal"}),
    (Faults(overrun_at={100, 101, 102}), {"device_overruns_zero", "no_gaps", "crc32_equal"}),
    (Faults(missed_at={200}), {"device_missed_zero", "no_gaps"}),
])
def test_each_injected_fault_is_detected(faults, failed):
    r = run_session(client(SimAcqDevice(faults)), PAT, 9, 720, None, progress=False)
    assert not r["passed"]
    bad = {k for k, v in r["checks"].items() if v is False}
    assert failed <= bad, (failed, bad)


def test_blocks_never_become_stale_responses():
    dev = SimAcqDevice()
    c = client(dev)
    c.acq_set_mode(PAT)
    c.acq_start(1, 0)
    for _ in range(5):
        c.ping(b"x")  # blocos chegam entre requisição e resposta
    c.acq_stop()
    assert c.stale == [] and len(c.acq_blocks) > 0


def test_busy_and_bad_payload_and_unsupported():
    dev = SimAcqDevice()
    c = client(dev)
    with pytest.raises(DeviceError) as e:
        c.request(P.MsgType.SET_MODE_ACQUISITION, A.Mode(rate_hz=250).encode())
    assert e.value.status == P.Status.ERR_BAD_PAYLOAD
    c.acq_set_mode(PAT)
    c.acq_start(1, 0)
    with pytest.raises(DeviceError) as e:
        c.request(P.MsgType.START_ACQUISITION, A.encode_start(2, 0))
    assert e.value.status == P.Status.ERR_BUSY
    with pytest.raises(DeviceError) as e:
        c.request(P.MsgType.INFER_INT8, bytes(187))
    assert e.value.status == P.Status.ERR_UNSUPPORTED
    st = c.acq_stop()
    assert st["session"] == 1 and dev.starts == 1


def test_start_retransmission_does_not_restart():
    dev = SimAcqDevice()
    c = client(dev)
    c.acq_set_mode(PAT)
    raw = P.encode(P.MsgType.START_ACQUISITION, 77, A.encode_start(3, 0))
    c.send_raw(raw + raw)
    resp = [f for f in c.pump(0.05) if f.request_id == 77]
    assert len(resp) == 2 and resp[0].payload == resp[1].payload and dev.starts == 1
    c.acq_stop()
