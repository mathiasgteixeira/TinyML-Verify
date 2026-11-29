/*
 * TinyML-Verify — nó HIL de aquisição (Fase 3A).
 *
 * Protocolo v1 (PING, GET_INFO, GET_STATUS com o layout da Fase 1) + extensões aditivas da Fase 3A
 * (docs/PROTOCOL.md §3.5): SET_MODE_ACQUISITION, START_ACQUISITION, STOP_ACQUISITION,
 * GET_ACQ_STATUS e o evento EVT_ACQ_BLOCK.
 *
 * Aquisição: temporizador de hardware (gptimer, 1 MHz) com alarmes na grade exata
 * LEAD + floor(k*1e6/360) µs; a ISR só registra o período e acorda a tarefa de aquisição
 * (núcleo 0), que lê o ADC1 canal 0 (GPIO36) em modo oneshot e os níveis de LO+ (GPIO32)
 * e LO− (GPIO33). O código bruto do ADC é exportado SEM transformação; a conversão para mV
 * é feita no host com a tabela de calibração (Vref de eFuse) enviada no START.
 * Fonte PADRÃO: a leitura do ADC continua sendo feita (mesma temporização), mas o valor
 * enviado é o padrão determinístico tvacq_pattern(k) — só para testes de integridade.
 *
 * Segurança (PHASE3_PLAN §14.1): GPIO36/32/33 só como entrada, sem pull; nenhum DAC; nenhum
 * roteamento da referência interna; nenhum outro pino como saída além da UART0.
 * Sem inferência (D3-04): nada de TFLite Micro neste firmware.
 */
#include <Arduino.h>
#include <driver/gpio.h>
#include <driver/gptimer.h>
#include <esp_adc/adc_cali.h>
#include <esp_adc/adc_cali_scheme.h>
#include <esp_adc/adc_oneshot.h>
#include <esp_chip_info.h>
#include <esp_mac.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <string.h>

#include "tvacq.h"
#include "tvproto.h"

#ifndef TV_UART_BAUD
#define TV_UART_BAUD 115200
#endif
#ifndef TV_BUILD_ID
#define TV_BUILD_ID "unknown"
#endif

#define PIN_ECG_OUT 36 /* ADC1 canal 0 */
#define PIN_LO_PLUS 32
#define PIN_LO_MINUS 33
static const adc_channel_t kAdcChannel = ADC_CHANNEL_0;
static const size_t kUartRxBuffer = 4096;
static const size_t kUartTxBuffer = 4096;

/* ------------------------------------------------------------------ protocolo (como hil_infer) */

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
    if (status == TV_ERR_BAD_PAYLOAD) g_cnt.bad_payload++;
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

static void put_u64(uint8_t *b, uint64_t v) {
    tv_put_u32(b, (uint32_t)v);
    tv_put_u32(b + 4, (uint32_t)(v >> 32));
}

/* ------------------------------------------------------------------ aquisição */

static adc_oneshot_unit_handle_t g_adc = NULL;
static adc_cali_handle_t g_cali = NULL;
static uint8_t g_cali_scheme = 0;      /* 0 = nenhum, 1 = line fitting */
static uint8_t g_cali_efuse = 0xFF;    /* adc_cali_line_fitting_efuse_val_t, ou 0xFF */
static uint16_t g_cali_mv[TVACQ_CALI_POINTS];
static bool g_hw_ok = false;

static gptimer_handle_t g_timer = NULL;
static TaskHandle_t g_acq_task = NULL;
static volatile uint32_t g_k_next = 0;   /* próximo período a disparar (ISR) */
static volatile uint32_t g_k_fired = 0;  /* último período disparado (ISR) */

static tvacq_ring_t g_ring;
static tvacq_mode_t g_mode;

static struct {
    volatile uint8_t state;
    uint16_t session;
    uint32_t max_samples;
    int64_t t0_us;
    /* escritos pela tarefa de aquisição */
    volatile uint32_t samples, overruns, missed, late_over_period, adc_errors;
    volatile uint32_t t_last_rel_us, max_conv_us;
    volatile int32_t max_late_us;
    volatile int64_t sum_late_us;
    volatile uint32_t crc;
    volatile uint16_t ring_max_fill, raw_now;
    volatile uint8_t lo_now;
    /* escritos pelo loop (consumidor) */
    uint32_t blocks;
} g_s;

static bool IRAM_ATTR on_alarm(gptimer_handle_t timer, const gptimer_alarm_event_data_t *, void *) {
    uint32_t k = g_k_next;
    g_k_fired = k;
    g_k_next = k + 1u;
    gptimer_alarm_config_t a = {};
    a.alarm_count = tvacq_alarm_us(k + 1u, TVACQ_RATE_HZ);
    gptimer_set_alarm_action(timer, &a);
    BaseType_t hp = pdFALSE;
    vTaskNotifyGiveFromISR(g_acq_task, &hp);
    return hp == pdTRUE;
}

static void acq_take_sample(uint32_t pending) {
    uint32_t k = g_k_fired;
    if (pending > 1u) g_s.missed = g_s.missed + (pending - 1u); /* períodos cujo disparo não foi atendido a tempo */
    int64_t t_before = esp_timer_get_time();
    uint32_t t_rel = (uint32_t)(t_before - g_s.t0_us);
    int raw = 0;
    if (adc_oneshot_read(g_adc, kAdcChannel, &raw) != ESP_OK) {
        g_s.adc_errors = g_s.adc_errors + 1u;
        raw = 0;
    }
    uint8_t lo = (uint8_t)((gpio_get_level((gpio_num_t)PIN_LO_PLUS) & 1) | ((gpio_get_level((gpio_num_t)PIN_LO_MINUS) & 1) << 1));
    uint32_t conv = (uint32_t)(esp_timer_get_time() - t_before);
    uint16_t v = (g_mode.source == TVACQ_SRC_PATTERN) ? tvacq_pattern(g_mode.pattern, g_mode.seed, k) : (uint16_t)raw;

    tvacq_sample_t s;
    s.k = k;
    s.t_rel = t_rel;
    s.v = v;
    s.lo = lo;
    s.pad = 0;
    g_s.crc = tvacq_crc32_u16(g_s.crc, v);
    g_s.samples = g_s.samples + 1u;
    int32_t late = (int32_t)((int64_t)t_rel - (int64_t)tvacq_alarm_us(k, TVACQ_RATE_HZ));
    if (late > g_s.max_late_us) g_s.max_late_us = late;
    g_s.sum_late_us = g_s.sum_late_us + late;
    if (late > (int32_t)(1000000u / TVACQ_RATE_HZ)) g_s.late_over_period = g_s.late_over_period + 1u;
    if (conv > g_s.max_conv_us) g_s.max_conv_us = conv;
    g_s.t_last_rel_us = t_rel;
    g_s.raw_now = (uint16_t)raw;
    g_s.lo_now = lo;
    if (!tvacq_ring_push(&g_ring, &s)) g_s.overruns = g_s.overruns + 1u;
    uint32_t fill = tvacq_ring_count(&g_ring);
    if (fill > g_s.ring_max_fill) g_s.ring_max_fill = (uint16_t)fill;
    if (g_s.max_samples && g_s.samples >= g_s.max_samples) {
        gptimer_stop(g_timer);
        g_s.state = TVACQ_ST_FINISHED;
    }
}

static void acq_task(void *) {
    /* O temporizador é criado AQUI para que sua interrupção fique no núcleo desta tarefa (0). */
    gptimer_config_t tc = {};
    tc.clk_src = GPTIMER_CLK_SRC_DEFAULT;
    tc.direction = GPTIMER_COUNT_UP;
    tc.resolution_hz = 1000000u;
    bool ok = gptimer_new_timer(&tc, &g_timer) == ESP_OK;
    gptimer_event_callbacks_t cbs = {};
    cbs.on_alarm = on_alarm;
    ok = ok && gptimer_register_event_callbacks(g_timer, &cbs, NULL) == ESP_OK;
    ok = ok && gptimer_enable(g_timer) == ESP_OK;
    if (!ok) g_hw_ok = false;
    for (;;) {
        uint32_t n = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        if (g_s.state == TVACQ_ST_RUNNING && n > 0) acq_take_sample(n);
    }
}

static void hw_init() {
    g_hw_ok = true;
    /* LO+ / LO−: SOMENTE entrada, sem pull-up/pull-down (saídas do AD8232) */
    gpio_config_t io = {};
    io.pin_bit_mask = (1ULL << PIN_LO_PLUS) | (1ULL << PIN_LO_MINUS);
    io.mode = GPIO_MODE_INPUT;
    io.pull_up_en = GPIO_PULLUP_DISABLE;
    io.pull_down_en = GPIO_PULLDOWN_DISABLE;
    io.intr_type = GPIO_INTR_DISABLE;
    if (gpio_config(&io) != ESP_OK) g_hw_ok = false;

    /* ADC1 canal 0 (GPIO36, só entrada), 12 dB, 12 bits */
    adc_oneshot_unit_init_cfg_t u = {};
    u.unit_id = ADC_UNIT_1;
    u.ulp_mode = ADC_ULP_MODE_DISABLE;
    if (adc_oneshot_new_unit(&u, &g_adc) != ESP_OK) g_hw_ok = false;
    adc_oneshot_chan_cfg_t cc = {};
    cc.atten = ADC_ATTEN_DB_12;
    cc.bitwidth = ADC_BITWIDTH_12;
    if (g_adc && adc_oneshot_config_channel(g_adc, kAdcChannel, &cc) != ESP_OK) g_hw_ok = false;

    /* Calibração: line fitting (único esquema do ESP32); o tipo de eFuse disponível é reportado */
    adc_cali_line_fitting_efuse_val_t ev;
    if (adc_cali_scheme_line_fitting_check_efuse(&ev) == ESP_OK) g_cali_efuse = (uint8_t)ev;
    adc_cali_line_fitting_config_t cal = {};
    cal.unit_id = ADC_UNIT_1;
    cal.atten = ADC_ATTEN_DB_12;
    cal.bitwidth = ADC_BITWIDTH_12;
    cal.default_vref = 1100; /* usado só se não houver eFuse (não é o caso deste chip: Vref 1093 mV) */
    if (adc_cali_create_scheme_line_fitting(&cal, &g_cali) == ESP_OK) g_cali_scheme = 1;
    for (unsigned i = 0; i < TVACQ_CALI_POINTS; i++) {
        int raw = (int)(i * TVACQ_CALI_STEP);
        if (raw > 4095) raw = 4095;
        int mv = 0;
        if (g_cali_scheme) adc_cali_raw_to_voltage(g_cali, raw, &mv);
        g_cali_mv[i] = (uint16_t)(mv < 0 ? 0 : mv);
    }

    tvacq_ring_init(&g_ring);
    tvacq_mode_default(&g_mode);
    memset((void *)&g_s, 0, sizeof g_s);
    g_s.state = TVACQ_ST_IDLE;
    /* Tarefa de aquisição no núcleo 0 (o loop/UART fica no núcleo 1), prioridade alta */
    if (xTaskCreatePinnedToCore(acq_task, "tv_acq", 4096, NULL, 20, &g_acq_task, 0) != pdPASS) g_hw_ok = false;
}

static bool acq_start(uint16_t session, uint32_t max_samples) {
    if (!g_hw_ok || g_timer == NULL) return false;
    gptimer_stop(g_timer); /* pode já estar parado: erro ignorado */
    tvacq_ring_init(&g_ring);
    g_s.session = session;
    g_s.max_samples = max_samples;
    g_s.samples = 0; g_s.overruns = 0; g_s.missed = 0; g_s.late_over_period = 0; g_s.adc_errors = 0;
    g_s.t_last_rel_us = 0; g_s.max_conv_us = 0;
    g_s.max_late_us = INT32_MIN;
    g_s.sum_late_us = 0;
    g_s.crc = 0;
    g_s.ring_max_fill = 0;
    g_s.blocks = 0;
    g_k_next = 0;
    g_k_fired = 0;
    ulTaskNotifyValueClear(g_acq_task, 0xFFFFFFFFu);
    gptimer_set_raw_count(g_timer, 0);
    gptimer_alarm_config_t a = {};
    a.alarm_count = tvacq_alarm_us(0, TVACQ_RATE_HZ);
    gptimer_set_alarm_action(g_timer, &a);
    g_s.t0_us = esp_timer_get_time();
    g_s.state = TVACQ_ST_RUNNING;
    return gptimer_start(g_timer) == ESP_OK;
}

/* Envia um bloco com até per_block amostras do anel (todas as disponíveis se force). Retorna 1 se enviou. */
static int send_block(bool force) {
    uint32_t avail = tvacq_ring_count(&g_ring);
    uint32_t want = g_mode.per_block;
    if (avail == 0 || (avail < want && !force)) return 0;
    if (avail < want) want = avail;
    static tvacq_sample_t s[TVACQ_MAX_BLOCK];
    uint8_t n = 0;
    while (n < want && tvacq_ring_pop(&g_ring, &s[n])) n++;
    if (n == 0) return 0;
    tvacq_block_hdr_t h;
    h.session = g_s.session;
    h.block_seq = g_s.blocks;
    h.first_k = s[0].k;
    h.n = n;
    h.flags = (uint8_t)((g_mode.source == TVACQ_SRC_PATTERN ? TVACQ_FLAG_PATTERN : 0) | (g_mode.diag ? TVACQ_FLAG_DIAG : 0));
    h.t_first_rel = s[0].t_rel;
    h.overruns = g_s.overruns;
    h.missed = g_s.missed;
    static uint8_t pl[TV_MAX_PAYLOAD];
    size_t len = tvacq_block_encode(pl, sizeof pl, &h, s);
    if (len == 0) return 0;
    size_t fn = tv_encode(g_tx, sizeof g_tx, TV_PROTO_VERSION, TV_T_EVT_ACQ_BLOCK, 0, pl, (uint16_t)len);
    send_frame(g_tx, fn);
    g_s.blocks++;
    return 1;
}

/* ------------------------------------------------------------------ respostas */

static uint32_t capabilities() {
    uint32_t c = TV_CAP_PING | TV_CAP_GET_INFO | TV_CAP_GET_STATUS;
    if (g_hw_ok) c |= TV_CAP_ACQUISITION;
    return c;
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
    o += put_lstr(p + o, ""); /* model_id: nenhum modelo neste firmware */
    return (uint16_t)o;
}

/* GET_STATUS: layout da Fase 1 INALTERADO (62 bytes). */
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

static uint16_t build_start_resp(uint8_t *p) {
    size_t o = 0;
    p[o++] = TV_OK;
    tv_put_u16(p + o, g_s.session); o += 2;
    tvacq_mode_put(p + o, &g_mode); o += TVACQ_MODE_LEN;
    tv_put_u32(p + o, TVACQ_LEAD_US); o += 4;
    tv_put_u16(p + o, TVACQ_RATE_HZ); o += 2;
    p[o++] = 1;              /* ADC1 */
    p[o++] = (uint8_t)kAdcChannel;
    p[o++] = PIN_ECG_OUT;
    p[o++] = PIN_LO_PLUS;
    p[o++] = PIN_LO_MINUS;
    p[o++] = g_cali_scheme;
    p[o++] = g_cali_efuse;
    p[o++] = (uint8_t)TVACQ_CALI_POINTS;
    tv_put_u16(p + o, TVACQ_CALI_STEP); o += 2;
    for (unsigned i = 0; i < TVACQ_CALI_POINTS; i++) { tv_put_u16(p + o, g_cali_mv[i]); o += 2; }
    return (uint16_t)o;
}

static uint16_t build_stop_resp(uint8_t *p, uint32_t dropped_on_stop) {
    size_t o = 0;
    p[o++] = TV_OK;
    p[o++] = g_s.state;
    tv_put_u16(p + o, g_s.session); o += 2;
    tv_put_u32(p + o, g_s.samples); o += 4;
    tv_put_u32(p + o, g_s.blocks); o += 4;
    tv_put_u32(p + o, g_s.overruns); o += 4;
    tv_put_u32(p + o, g_s.missed); o += 4;
    tv_put_u32(p + o, g_s.crc); o += 4;
    put_u64(p + o, (uint64_t)g_s.t0_us); o += 8;
    tv_put_u32(p + o, g_s.t_last_rel_us); o += 4;
    tv_put_u32(p + o, (uint32_t)(g_s.samples ? g_s.max_late_us : 0)); o += 4;
    put_u64(p + o, (uint64_t)g_s.sum_late_us); o += 8;
    tv_put_u32(p + o, g_s.late_over_period); o += 4;
    tv_put_u32(p + o, g_s.max_conv_us); o += 4;
    tv_put_u32(p + o, g_s.adc_errors); o += 4;
    tv_put_u16(p + o, g_s.ring_max_fill); o += 2;
    tv_put_u32(p + o, dropped_on_stop); o += 4;
    return (uint16_t)o;
}

static uint16_t build_acq_status(uint8_t *p) {
    size_t o = 0;
    p[o++] = TV_OK;
    p[o++] = g_s.state;
    tv_put_u16(p + o, g_s.session); o += 2;
    tv_put_u32(p + o, g_s.samples); o += 4;
    tv_put_u32(p + o, g_s.blocks); o += 4;
    tv_put_u32(p + o, g_s.overruns); o += 4;
    tv_put_u32(p + o, g_s.missed); o += 4;
    tv_put_u16(p + o, (uint16_t)tvacq_ring_count(&g_ring)); o += 2;
    p[o++] = g_s.lo_now;
    tv_put_u16(p + o, g_s.raw_now); o += 2;
    uint32_t t_rel = g_s.state == TVACQ_ST_RUNNING ? (uint32_t)(esp_timer_get_time() - g_s.t0_us) : g_s.t_last_rel_us;
    tv_put_u32(p + o, t_rel); o += 4;
    return (uint16_t)o;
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
        if (f.payload_len > TV_MAX_PAYLOAD - 1) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        g_pl[0] = TV_OK;
        memcpy(g_pl + 1, f.payload, f.payload_len);
        respond(f, TV_T_PING | TV_T_RESPONSE_FLAG, g_pl, (uint16_t)(f.payload_len + 1));
        return;
    case TV_T_GET_INFO:
        if (f.payload_len) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, TV_T_GET_INFO | TV_T_RESPONSE_FLAG, g_pl, build_info(g_pl));
        return;
    case TV_T_GET_STATUS:
        if (f.payload_len) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, TV_T_GET_STATUS | TV_T_RESPONSE_FLAG, g_pl, build_status(g_pl));
        return;
    case TV_T_SET_MODE_ACQUISITION: {
        if (g_s.state == TVACQ_ST_RUNNING) { respond_error(f, TV_ERR_BUSY); return; }
        tvacq_mode_t m;
        if (tvacq_mode_parse(f.payload, f.payload_len, &m) != 0) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        g_mode = m;
        g_pl[0] = TV_OK;
        tvacq_mode_put(g_pl + 1, &g_mode);
        respond(f, TV_T_SET_MODE_ACQUISITION | TV_T_RESPONSE_FLAG, g_pl, 1 + TVACQ_MODE_LEN);
        return;
    }
    case TV_T_START_ACQUISITION: {
        if (f.payload_len != TVACQ_START_REQ_LEN) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        if (g_s.state == TVACQ_ST_RUNNING) { respond_error(f, TV_ERR_BUSY); return; }
        if (!g_hw_ok) { respond_error(f, TV_ERR_INTERNAL); return; }
        /* bloco parcial de uma sessão anterior terminada por max_samples ainda não enviado é descartado */
        uint16_t session = tv_get_u16(f.payload);
        uint32_t max_samples = tv_get_u32(f.payload + 2);
        g_s.session = session;
        uint16_t n = build_start_resp(g_pl); /* resposta montada ANTES de iniciar (tabela e modo) */
        if (!acq_start(session, max_samples)) { g_s.state = TVACQ_ST_IDLE; respond_error(f, TV_ERR_INTERNAL); return; }
        respond(f, TV_T_START_ACQUISITION | TV_T_RESPONSE_FLAG, g_pl, n);
        return;
    }
    case TV_T_STOP_ACQUISITION: {
        if (f.payload_len) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        if (g_s.state == TVACQ_ST_RUNNING) {
            gptimer_stop(g_timer);
            g_s.state = TVACQ_ST_FINISHED;
            vTaskDelay(pdMS_TO_TICKS(5)); /* uma amostra em andamento termina (< 100 µs) */
        }
        /* descarrega o anel inteiro em blocos ANTES de responder: o host recebe tudo */
        while (send_block(true)) {}
        uint32_t dropped = tvacq_ring_count(&g_ring);
        uint16_t n = build_stop_resp(g_pl, dropped);
        if (g_s.state == TVACQ_ST_FINISHED) g_s.state = TVACQ_ST_IDLE;
        g_pl[1] = g_s.state;
        respond(f, TV_T_STOP_ACQUISITION | TV_T_RESPONSE_FLAG, g_pl, n);
        return;
    }
    case TV_T_GET_ACQ_STATUS:
        if (f.payload_len) { respond_error(f, TV_ERR_BAD_PAYLOAD); return; }
        respond(f, (uint8_t)TV_T_GET_ACQ_STATUS | TV_T_RESPONSE_FLAG, g_pl, build_acq_status(g_pl));
        return;
    case TV_T_INFER_INT8:
        respond_error(f, TV_ERR_UNSUPPORTED); /* sem inferência neste firmware */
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
    Serial.setTxBufferSize(kUartTxBuffer);
    Serial.begin(TV_UART_BAUD);
    tv_parser_init(&g_parser, TV_DEFAULT_INTERBYTE_TIMEOUT_MS);
    hw_init();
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
    /* até 2 blocos por volta; ao terminar por max_samples, o bloco parcial também sai */
    for (int i = 0; i < 2; i++)
        if (!send_block(g_s.state == TVACQ_ST_FINISHED)) break;
}
