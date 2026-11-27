// Inferência INT8 com TFLite Micro (esp-tflite-micro do core Arduino).
#pragma once
#include <stddef.h>
#include <stdint.h>

enum TvModelState : uint8_t {
    TV_MODEL_READY = 0,
    TV_MODEL_SHA_MISMATCH = 1,
    TV_MODEL_SCHEMA_ERROR = 2,
    TV_MODEL_ALLOC_ERROR = 3,
    TV_MODEL_TENSOR_MISMATCH = 4,
    TV_MODEL_NOT_INITIALIZED = 5,
};

#define TV_MODEL_INPUT_LEN 187

// Verifica o SHA-256 do modelo embutido e, só se coincidir, cria o interpretador e aloca tensores.
TvModelState tv_infer_init();
TvModelState tv_infer_state();
const uint8_t *tv_model_sha256();  // calculado no boot (32 bytes)

// Executa uma inferência. Retorna 0 em sucesso; <0 em erro (modelo indisponível / Invoke falhou).
int tv_infer_run(const int8_t *input, size_t len, int8_t *output, uint32_t *latency_us, uint32_t *latency_cycles);

uint32_t tv_infer_count();
uint32_t tv_infer_errors();

// Monta o payload de GET_MODEL_INFO (ver docs/PROTOCOL.md §3.4). Retorna o tamanho.
uint16_t tv_model_info_payload(uint8_t *p, size_t cap);
