// Captura dos logs do TFLite Micro em RAM (nunca na UART do protocolo).
#pragma once
#include <stddef.h>
#include <stdint.h>

#define TV_DEBUGLOG_RING_BYTES 512

struct TvDebugLogStats {
    uint32_t calls;  // chamadas a DebugLog (cada MicroPrintf gera uma)
    uint32_t bytes;  // bytes formatados no total
};

TvDebugLogStats tv_debuglog_stats();
// Copia os últimos até `max` bytes do buffer circular (em ordem). Retorna o nº copiado.
size_t tv_debuglog_tail(char *out, size_t max);
