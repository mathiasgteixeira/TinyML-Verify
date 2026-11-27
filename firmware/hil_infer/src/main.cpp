/*
 * TinyML-Verify — nó HIL com inferência INT8 (Fase 2).
 * Derivado de firmware/hil_node/src/main.cpp (Fase 1; preservado). Protocolo v1 com as
 * extensões aditivas da Fase 2 (docs/PROTOCOL.md §3.4): INFER_INT8 e GET_MODEL_INFO.
 *
 * A UART0 é exclusiva do protocolo: nenhum texto é impresso (CORE_DEBUG_LEVEL=0) e os logs
 * do TFLite Micro vão para um buffer em RAM (tv_debug_log.cpp).
 */
#include <Arduino.h>
#include <esp_chip_info.h>
#include <esp_mac.h>
#include <esp_system.h>
#include <string.h>

#include "tv_inference.h"
#include "tvproto.h"

#ifndef TV_UART_BAUD
#define TV_UART_BAUD 115200
#endif
#ifndef TV_BUILD_ID
#define TV_BUILD_ID "unknown"
#endif
#ifndef TV_ENABLE_INFER
#define TV_ENABLE_INFER 1
#endif

static uint32_t capabilities() {
    uint32_t c = TV_CAP_PING | TV_CAP_GET_INFO | TV_CAP_GET_STATUS | TV_CAP_MODEL_INFO;
    if (TV_ENABLE_INFER && tv_infer_state() == TV_MODEL_READY) c |= TV_CAP_INFER_INT8;
    return c;
}
static const size_t kUartRxBuffer = 4096;

static tv_parser_t g_parser;

static struct {
    uint32_t version_errors, unknown_type, bad_payload, duplicates, tx_frames, tx_bytes;
} g_cnt;

static struct {
    bool valid;
    uint16_t request_id;
    uint8_t type;
    uint16_t req_crc;
    size_t len;
    uint8_t buf[TV_MAX_FRAME];
} g_last;

static uint8_t g_tx[TV_MAX_FRAME];
static uint8_t g_pl[TV_MAX_PAYLOAD];

static void send_frame(const uint8_t *buf, size_t len) {
    Serial.write(buf, len);
    g_cnt.tx_frames++;
    g_cnt.tx_bytes += len;
}

static void respond(const tv_frame_t &req, uint8_t type, const uint8_t *payload, uint16_t len) {
    size_t n = tv_encode(g_tx, sizeof g_tx, TV_PROTO_VERSION, type, req.request_id, payload, len);
    if (n == 0) {
        uint8_t err[2] = {TV_ERR_INTERNAL, req.type};
        n = tv_encode(g_tx, sizeof g_tx, TV_PROTO_VERSION, TV_T_ERROR, req.request_id, err, 2);
    }
    g_last.valid = true;
    g_last.request_id = req.request_id;
    g_last.type = req.type;
    g_last.req_crc = req.crc;
    g_last.len = n;
    memcpy(g_last.buf, g_tx, n);
    send_frame(g_tx, n);
}

static void respond_error(const tv_frame_t &req, uint8_t status) {
    uint8_t p[2] = {status, req.type};
    respond(req, TV_T_ERROR, p, 2);
}

static size_t put_lstr(uint8_t *b, const char *s) {
    size_t n = strlen(s);
    if (n > 255) n = 255;
    b[0] = (uint8_t)n;
    memcpy(b + 1, s, n);
    return 1 + n;
}

static uint16_t build_info(uint8_t *p) {
    esp_chip_info_t ci;
    esp_chip_info(&ci);
    uint8_t mac[6] = {0};
    esp_efuse_mac_get_default(mac);
    size_t o = 0;
    p[o++] = TV_OK;
    p[o++] = TV_PROTO_VERSION;
    p[o++] = TV_FW_MAJOR;
    p[o++] = TV_FW_MINOR;
    p[o++] = TV_FW_PATCH;
    tv_put_u32(p + o, capabilities()); o += 4;
    tv_put_u16(p + o, TV_MAX_PAYLOAD); o += 2;
    tv_put_u32(p + o, TV_UART_BAUD); o += 4;
    p[o++] = (uint8_t)ci.model;
    tv_put_u16(p + o, ci.revision); o += 2;
    p[o++] = ci.cores;
    tv_put_u16(p + o, (uint16_t)getCpuFrequencyMhz()); o += 2;
    tv_put_u32(p + o, ESP.getFlashChipSize()); o += 4;
    memcpy(p + o, mac, 6); o += 6;
    o += put_lstr(p + o, TV_BUILD_ID);
    /* model_id: SHA-256 hex do modelo, somente se verificado e pronto */
    char hex[65] = {0};
    if (tv_infer_state() == TV_MODEL_READY) {
        const uint8_t *s = tv_model_sha256();
        for (int i = 0; i < 32; i++) snprintf(hex + 2 * i, 3, "%02x", s[i]);
    }
    o += put_lstr(p + o, hex);
    return (uint16_t)o;
}

/* GET_STATUS: layout da Fase 1 INALTERADO (62 bytes) — compatibilidade com clientes da Fase 1. */
static uint16_t build_status(uint8_t *p) {
    const tv_parser_stats_t &s = g_parser.stats;
    const uint32_t v[] = {
        millis(),          s.frames_ok,         s.crc_errors,     s.len_errors,
        s.timeouts,        s.garbage_bytes,     g_cnt.version_errors, g_cnt.unknown_type,
        g_cnt.bad_payload, g_cnt.duplicates,    g_cnt.tx_frames,  g_cnt.tx_bytes,
        s.bytes,           ESP.getFreeHeap(),   ESP.getMinFreeHeap()};
    size_t o = 0;
    p[o++] = TV_OK;
    for (uint32_t x : v) { tv_put_u32(p + o, x); o += 4; }
    p[o++] = (uint8_t)esp_reset_reason();
    return (uint16_t)o;
}

static void handle_infer(const tv_frame_t &f) {
#if TV_ENABLE_INFER
    if (f.payload_len != TV_MODEL_INPUT_LEN) { g_cnt.bad_payload++; respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
    if (tv_infer_state() != TV_MODEL_READY) { respond_error(f, TV_ERR_MODEL); return; }
    int8_t out = 0;
    uint32_t us = 0, cyc = 0;
    int rc = tv_infer_run((const int8_t *)f.payload, f.payload_len, &out, &us, &cyc);
    if (rc != 0) { respond_error(f, TV_ERR_INTERNAL); return; }
    size_t o = 0;
    g_pl[o++] = TV_OK;
    g_pl[o++] = (uint8_t)out;
    tv_put_u32(g_pl + o, us); o += 4;
    tv_put_u32(g_pl + o, cyc); o += 4;
    tv_put_u32(g_pl + o, tv_crc32(f.payload, f.payload_len, 0)); o += 4;
    tv_put_u32(g_pl + o, tv_infer_count()); o += 4;
    memcpy(g_pl + o, tv_model_sha256(), 8); o += 8;
    respond(f, TV_T_INFER_INT8 | TV_T_RESPONSE_FLAG, g_pl, (uint16_t)o);
#else
    respond_error(f, TV_ERR_UNSUPPORTED);
#endif
}

static void handle(const tv_frame_t &f) {
    if (g_last.valid && f.request_id == g_last.request_id && f.type == g_last.type && f.crc == g_last.req_crc) {
        g_cnt.duplicates++;
        send_frame(g_last.buf, g_last.len);
        return;
    }
    if (f.version != TV_PROTO_VERSION) {
        g_cnt.version_errors++;
        respond_error(f, TV_ERR_VERSION);
        return;
    }
    switch (f.type) {
    case TV_T_PING:
        if (f.payload_len > TV_MAX_PAYLOAD - 1) { g_cnt.bad_payload++; respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        g_pl[0] = TV_OK;
        memcpy(g_pl + 1, f.payload, f.payload_len);
        respond(f, TV_T_PING | TV_T_RESPONSE_FLAG, g_pl, (uint16_t)(f.payload_len + 1));
        return;
    case TV_T_GET_INFO:
        if (f.payload_len) { g_cnt.bad_payload++; respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, TV_T_GET_INFO | TV_T_RESPONSE_FLAG, g_pl, build_info(g_pl));
        return;
    case TV_T_GET_STATUS:
        if (f.payload_len) { g_cnt.bad_payload++; respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, TV_T_GET_STATUS | TV_T_RESPONSE_FLAG, g_pl, build_status(g_pl));
        return;
    case TV_T_GET_MODEL_INFO:
        if (f.payload_len) { g_cnt.bad_payload++; respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, TV_T_GET_MODEL_INFO | TV_T_RESPONSE_FLAG, g_pl, tv_model_info_payload(g_pl, sizeof g_pl));
        return;
    case TV_T_INFER_INT8:
        handle_infer(f);
        return;
    case TV_T_SET_MODE_ACQUISITION:
    case TV_T_START_ACQUISITION:
    case TV_T_STOP_ACQUISITION:
        respond_error(f, TV_ERR_UNSUPPORTED); /* reservado (Fase 3): nenhuma ação */
        return;
    default:
        g_cnt.unknown_type++;
        respond_error(f, TV_ERR_UNKNOWN_TYPE);
        return;
    }
}

static void send_boot_event() {
    size_t o = 0;
    g_pl[o++] = TV_PROTO_VERSION;
    g_pl[o++] = TV_FW_MAJOR;
    g_pl[o++] = TV_FW_MINOR;
    g_pl[o++] = TV_FW_PATCH;
    g_pl[o++] = (uint8_t)esp_reset_reason();
    o += put_lstr(g_pl + o, TV_BUILD_ID);
    size_t n = tv_encode(g_tx, sizeof g_tx, TV_PROTO_VERSION, TV_T_EVT_BOOT, 0, g_pl, (uint16_t)o);
    send_frame(g_tx, n);
}

void setup() {
    Serial.setRxBufferSize(kUartRxBuffer);
    Serial.begin(TV_UART_BAUD);
    tv_parser_init(&g_parser, TV_DEFAULT_INTERBYTE_TIMEOUT_MS);
    tv_infer_init(); /* verifica SHA-256 antes de habilitar a inferência */
    delay(50);
    send_boot_event();
}

void loop() {
    int avail = Serial.available();
    while (avail-- > 0) {
        int c = Serial.read();
        if (c < 0) break;
        if (tv_parser_feed(&g_parser, (uint8_t)c, millis())) handle(g_parser.frame);
    }
    tv_parser_poll(&g_parser, millis());
}
