/*
 * Inferência INT8 com o esp-tflite-micro 1.4.0 incluído no core Arduino.
 *
 * Regras (docs/PHASE2_PLAN.md):
 *  - o SHA-256 do array do modelo é calculado no boot e comparado com o esperado (gerado por
 *    host/scripts/embed_model.py a partir do .tflite original); sem coincidência, a inferência
 *    fica desabilitada;
 *  - parâmetros de quantização NÃO são codificados aqui: são lidos do tensor em execução e
 *    reportados ao host, que os compara com o TFLite Python;
 *  - verificações estruturais (tipo int8, 187 elementos de entrada, 1 de saída) só bloqueiam
 *    um modelo incompatível com o protocolo.
 */
#include "tv_inference.h"

#include <Arduino.h>
#include <esp_timer.h>
#include <mbedtls/sha256.h>
#include <string.h>

#include "model_data.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_log.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/schema/schema_generated.h"
#include "tv_debug_log.h"
#include "tvproto.h"

#ifndef TV_TENSOR_ARENA_BYTES
#define TV_TENSOR_ARENA_BYTES 32768
#endif
#ifndef TV_TFLM_VERSION
#define TV_TFLM_VERSION "unknown"
#endif
#ifndef TFLITE_SCHEMA_VERSION
#define TFLITE_SCHEMA_VERSION 3
#endif

namespace {

alignas(16) uint8_t g_arena[TV_TENSOR_ARENA_BYTES];
alignas(tflite::MicroInterpreter) uint8_t g_interp_storage[sizeof(tflite::MicroInterpreter)];
tflite::MicroMutableOpResolver<6> g_resolver;
tflite::MicroInterpreter *g_interp = nullptr;
const tflite::Model *g_model_fb = nullptr;

TvModelState g_state = TV_MODEL_NOT_INITIALIZED;
uint8_t g_sha[32];
bool g_sha_match = false;

uint32_t g_heap_before_init = 0, g_heap_after_init = 0;
uint32_t g_heap_before_first = 0, g_heap_after_first = 0;
uint32_t g_first_us = 0, g_first_cycles = 0;
uint32_t g_infer_count = 0, g_infer_errors = 0;

bool tensor_ok(const TfLiteTensor *t, size_t elems) {
    return t && t->type == kTfLiteInt8 && t->bytes == elems;
}

size_t put_tensor_desc(uint8_t *p, const TfLiteTensor *t) {
    size_t o = 0;
    if (!t) {
        p[o++] = 0; /* kTfLiteNoType */
        p[o++] = 0;
        tv_put_u32(p + o, 0); o += 4; /* scale 0.0f */
        tv_put_u32(p + o, 0); o += 4;
        return o;
    }
    int nd = t->dims ? t->dims->size : 0;
    if (nd > 8) nd = 8;
    p[o++] = (uint8_t)t->type;
    p[o++] = (uint8_t)nd;
    for (int i = 0; i < nd; i++) { tv_put_u32(p + o, (uint32_t)t->dims->data[i]); o += 4; }
    uint32_t scale_bits;
    memcpy(&scale_bits, &t->params.scale, 4);
    tv_put_u32(p + o, scale_bits); o += 4;
    tv_put_u32(p + o, (uint32_t)t->params.zero_point); o += 4;
    return o;
}

size_t put_lstr(uint8_t *b, const char *s, size_t n) {
    if (n > 255) n = 255;
    b[0] = (uint8_t)n;
    memcpy(b + 1, s, n);
    return 1 + n;
}

}  // namespace

TvModelState tv_infer_state() { return g_state; }
const uint8_t *tv_model_sha256() { return g_sha; }
uint32_t tv_infer_count() { return g_infer_count; }
uint32_t tv_infer_errors() { return g_infer_errors; }

TvModelState tv_infer_init() {
    /* 1) identidade do modelo, ANTES de qualquer uso */
    mbedtls_sha256(g_model, g_model_len, g_sha, 0);
    g_sha_match = memcmp(g_sha, g_model_sha256_expected, 32) == 0;
    if (!g_sha_match) return g_state = TV_MODEL_SHA_MISMATCH;

    /* 2) esquema */
    g_model_fb = tflite::GetModel(g_model);
    if (!g_model_fb || g_model_fb->version() != TFLITE_SCHEMA_VERSION) return g_state = TV_MODEL_SCHEMA_ERROR;

    /* 3) exatamente os 6 operadores do modelo (AUDIT_REPORT.md §3.2) */
    if (g_resolver.AddShape() != kTfLiteOk || g_resolver.AddStridedSlice() != kTfLiteOk ||
        g_resolver.AddPack() != kTfLiteOk || g_resolver.AddReshape() != kTfLiteOk ||
        g_resolver.AddFullyConnected() != kTfLiteOk || g_resolver.AddLogistic() != kTfLiteOk)
        return g_state = TV_MODEL_ALLOC_ERROR;

    /* 4) interpretador + alocação na arena estática */
    g_heap_before_init = ESP.getFreeHeap();
    g_interp = new (g_interp_storage) tflite::MicroInterpreter(g_model_fb, g_resolver, g_arena, sizeof g_arena);
    TfLiteStatus st = g_interp->AllocateTensors();
    g_heap_after_init = ESP.getFreeHeap();
    if (st != kTfLiteOk) return g_state = TV_MODEL_ALLOC_ERROR;

    /* 5) compatibilidade estrutural com o protocolo (não usa valores de quantização) */
    if (!tensor_ok(g_interp->input(0), TV_MODEL_INPUT_LEN) || !tensor_ok(g_interp->output(0), 1))
        return g_state = TV_MODEL_TENSOR_MISMATCH;

    /* 6) autoteste do redirecionamento de log: uma mensagem explícita e uma interna do TFLM
     *    (índice de entrada inexistente). Ambas devem aparecer no buffer em RAM, nunca na UART. */
    MicroPrintf("tv: autoteste DebugLog (mensagem explicita)");
    (void)g_interp->input(99);

    return g_state = TV_MODEL_READY;
}

int tv_infer_run(const int8_t *input, size_t len, int8_t *output, uint32_t *latency_us, uint32_t *latency_cycles) {
    if (g_state != TV_MODEL_READY) return -1;
    if (len != TV_MODEL_INPUT_LEN) return -2;
    TfLiteTensor *in = g_interp->input(0);
    memcpy(in->data.int8, input, TV_MODEL_INPUT_LEN);

    bool first = g_infer_count == 0;
    if (first) g_heap_before_first = ESP.getFreeHeap();
    uint32_t c0 = ESP.getCycleCount();
    int64_t t0 = esp_timer_get_time();
    TfLiteStatus st = g_interp->Invoke();
    int64_t t1 = esp_timer_get_time();
    uint32_t c1 = ESP.getCycleCount();
    if (first) g_heap_after_first = ESP.getFreeHeap();

    g_infer_count++;
    if (st != kTfLiteOk) {
        g_infer_errors++;
        return -3;
    }
    *output = g_interp->output(0)->data.int8[0];
    *latency_us = (uint32_t)(t1 - t0);
    *latency_cycles = c1 - c0;
    if (first) { g_first_us = *latency_us; g_first_cycles = *latency_cycles; }
    return 0;
}

uint16_t tv_model_info_payload(uint8_t *p, size_t cap) {
    if (cap < 512) return 0;
    size_t o = 0;
    p[o++] = TV_OK;
    p[o++] = (uint8_t)g_state;
    memcpy(p + o, g_sha, 32); o += 32;
    p[o++] = g_sha_match ? 1 : 0;
    tv_put_u32(p + o, (uint32_t)g_model_len); o += 4;
    tv_put_u32(p + o, g_model_fb ? g_model_fb->version() : 0); o += 4;
    uint8_t nsub = 0;
    uint16_t nops = 0;
    if (g_model_fb && g_model_fb->subgraphs()) {
        nsub = (uint8_t)g_model_fb->subgraphs()->size();
        if (nsub && g_model_fb->subgraphs()->Get(0)->operators())
            nops = (uint16_t)g_model_fb->subgraphs()->Get(0)->operators()->size();
    }
    p[o++] = nsub;
    tv_put_u16(p + o, nops); o += 2;
    bool ready = g_state == TV_MODEL_READY || g_state == TV_MODEL_TENSOR_MISMATCH;
    o += put_tensor_desc(p + o, ready ? g_interp->input(0) : nullptr);
    o += put_tensor_desc(p + o, ready ? g_interp->output(0) : nullptr);
    tv_put_u32(p + o, (uint32_t)sizeof g_arena); o += 4;
    tv_put_u32(p + o, g_interp ? (uint32_t)g_interp->arena_used_bytes() : 0); o += 4;
    const uint32_t heap[6] = {g_heap_before_init, g_heap_after_init, g_heap_before_first, g_heap_after_first,
                              ESP.getFreeHeap(), ESP.getMinFreeHeap()};
    for (uint32_t h : heap) { tv_put_u32(p + o, h); o += 4; }
    tv_put_u32(p + o, (uint32_t)getArduinoLoopTaskStackSize()); o += 4;
    tv_put_u32(p + o, (uint32_t)uxTaskGetStackHighWaterMark(NULL)); o += 4; /* bytes (ESP-IDF: StackType_t = uint8_t) */
    tv_put_u32(p + o, g_first_us); o += 4;
    tv_put_u32(p + o, g_first_cycles); o += 4;
    tv_put_u32(p + o, g_infer_count); o += 4;
    tv_put_u32(p + o, g_infer_errors); o += 4;
    TvDebugLogStats dl = tv_debuglog_stats();
    tv_put_u32(p + o, dl.calls); o += 4;
    tv_put_u32(p + o, dl.bytes); o += 4;
    o += put_lstr(p + o, TV_TFLM_VERSION, strlen(TV_TFLM_VERSION));
    char tail[128];
    size_t n = tv_debuglog_tail(tail, sizeof tail);
    o += put_lstr(p + o, tail, n);
    return (uint16_t)o;
}
