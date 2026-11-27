/*
 * Implementação própria de DebugLog/DebugVsnprintf para o TFLite Micro.
 *
 * O esp-tflite-micro pré-compilado do core define ambos em debug_log.cc.obj, que escreve
 * no console via vfprintf — no ESP32 o console é a UART0, a mesma do protocolo binário.
 * Definindo AQUI os dois símbolos usados por micro_log.cc.obj, o linker não precisa puxar
 * debug_log.cc.obj do arquivo .a (membros de biblioteca estática só são incluídos para
 * resolver símbolos indefinidos). A confirmação é feita no mapa de ligação (firmware.map).
 *
 * As mensagens vão para um buffer circular em RAM, consultável por GET_MODEL_INFO.
 */
#include "tv_debug_log.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

static char g_ring[TV_DEBUGLOG_RING_BYTES];
static size_t g_head = 0;   // próxima posição de escrita
static bool g_wrapped = false;
static TvDebugLogStats g_stats = {0, 0};

static void ring_put(const char *s, size_t n) {
    for (size_t i = 0; i < n; i++) {
        g_ring[g_head++] = s[i];
        if (g_head == sizeof g_ring) {
            g_head = 0;
            g_wrapped = true;
        }
    }
}

extern "C" void DebugLog(const char *format, va_list args) {
    char line[160];
    int n = vsnprintf(line, sizeof line, format, args);
    if (n < 0) n = 0;
    size_t len = (size_t)n < sizeof line ? (size_t)n : sizeof line - 1;
    ring_put(line, len); /* MicroPrintf já emite "\r\n" numa chamada separada */
    g_stats.calls++;
    g_stats.bytes += (uint32_t)len;
}

extern "C" int DebugVsnprintf(char *buffer, size_t buf_size, const char *format, va_list vlist) {
    return vsnprintf(buffer, buf_size, format, vlist);
}

TvDebugLogStats tv_debuglog_stats() { return g_stats; }

size_t tv_debuglog_tail(char *out, size_t max) {
    size_t avail = g_wrapped ? sizeof g_ring : g_head;
    size_t n = avail < max ? avail : max;
    // os últimos n bytes terminam em g_head-1
    size_t start = (g_head + sizeof g_ring - n) % sizeof g_ring;
    for (size_t i = 0; i < n; i++) out[i] = g_ring[(start + i) % sizeof g_ring];
    return n;
}
