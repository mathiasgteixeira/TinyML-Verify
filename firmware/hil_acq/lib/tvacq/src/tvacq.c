#include "tvacq.h"

#include <string.h>

#define TVACQ_ERR_BAD_PAYLOAD 0x02 /* = TV_ERR_BAD_PAYLOAD (tvproto.h); repetido para manter tvacq independente */

static const uint16_t kExtremes[8] = {0u, 4095u, 1u, 4094u, 2048u, 2047u, 0x555u, 0xAAAu};

uint16_t tvacq_pattern(uint8_t kind, uint32_t seed, uint32_t k) {
    switch (kind) {
    case TVACQ_PAT_COUNTER:
        return (uint16_t)((seed + k) & 0x0FFFu);
    case TVACQ_PAT_HASH: {
        /* mistura de 32 bits (finalizador do murmur3) sobre k*phi + seed */
        uint32_t x = k * 0x9E3779B1u + seed;
        x ^= x >> 16;
        x *= 0x85EBCA6Bu;
        x ^= x >> 13;
        x *= 0xC2B2AE35u;
        x ^= x >> 16;
        return (uint16_t)(x & 0x0FFFu);
    }
    case TVACQ_PAT_EXTREMES:
        return kExtremes[(seed + k) & 7u];
    default:
        return 0u;
    }
}

uint64_t tvacq_alarm_us(uint32_t k, uint16_t rate_hz) {
    if (rate_hz == 0) return 0;
    return (uint64_t)TVACQ_LEAD_US + ((uint64_t)k * 1000000ull) / rate_hz;
}

static uint32_t get_u32(const uint8_t *b) {
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

void tvacq_mode_default(tvacq_mode_t *m) {
    memset(m, 0, sizeof(*m));
    m->source = TVACQ_SRC_ADC;
    m->pattern = TVACQ_PAT_COUNTER;
    m->rate_hz = TVACQ_RATE_HZ;
    m->per_block = 36;
    m->atten = TVACQ_ATTEN_DB12;
}

int tvacq_mode_parse(const uint8_t *p, size_t len, tvacq_mode_t *out) {
    if (len != TVACQ_MODE_LEN) return TVACQ_ERR_BAD_PAYLOAD;
    tvacq_mode_t m;
    m.source = p[0];
    m.pattern = p[1];
    m.seed = get_u32(p + 2);
    m.rate_hz = (uint16_t)(p[6] | (p[7] << 8));
    m.per_block = p[8];
    m.diag = p[9];
    m.atten = p[10];
    m.reserved = p[11];
    if (m.source > TVACQ_SRC_PATTERN) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.source == TVACQ_SRC_PATTERN && m.pattern >= TVACQ_PAT_COUNT) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.rate_hz != TVACQ_RATE_HZ) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.per_block == 0 || m.per_block > TVACQ_MAX_BLOCK) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.diag > 1) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.atten != TVACQ_ATTEN_DB12) return TVACQ_ERR_BAD_PAYLOAD;
    if (m.reserved != 0) return TVACQ_ERR_BAD_PAYLOAD;
    *out = m;
    return 0;
}

void tvacq_mode_put(uint8_t *p, const tvacq_mode_t *m) {
    p[0] = m->source;
    p[1] = m->pattern;
    p[2] = (uint8_t)m->seed; p[3] = (uint8_t)(m->seed >> 8); p[4] = (uint8_t)(m->seed >> 16); p[5] = (uint8_t)(m->seed >> 24);
    p[6] = (uint8_t)m->rate_hz; p[7] = (uint8_t)(m->rate_hz >> 8);
    p[8] = m->per_block;
    p[9] = m->diag;
    p[10] = m->atten;
    p[11] = m->reserved;
}

/* ------------------------------------------------------------------ anel SPSC */

void tvacq_ring_init(tvacq_ring_t *r) {
    memset(r, 0, sizeof(*r));
}

int tvacq_ring_push(tvacq_ring_t *r, const tvacq_sample_t *s) {
    uint32_t head = r->head; /* só o produtor escreve head */
    uint32_t tail = __atomic_load_n(&r->tail, __ATOMIC_ACQUIRE);
    if ((uint32_t)(head - tail) >= TVACQ_RING_CAP) return 0;
    r->buf[head & (TVACQ_RING_CAP - 1u)] = *s;
    __atomic_store_n(&r->head, head + 1u, __ATOMIC_RELEASE);
    return 1;
}

uint32_t tvacq_ring_count(const tvacq_ring_t *r) {
    uint32_t head = __atomic_load_n(&r->head, __ATOMIC_ACQUIRE);
    uint32_t tail = __atomic_load_n(&r->tail, __ATOMIC_ACQUIRE);
    return head - tail;
}

int tvacq_ring_pop(tvacq_ring_t *r, tvacq_sample_t *s) {
    uint32_t tail = r->tail; /* só o consumidor escreve tail */
    uint32_t head = __atomic_load_n(&r->head, __ATOMIC_ACQUIRE);
    if (head == tail) return 0;
    *s = r->buf[tail & (TVACQ_RING_CAP - 1u)];
    __atomic_store_n(&r->tail, tail + 1u, __ATOMIC_RELEASE);
    return 1;
}

/* ------------------------------------------------------------------ blocos */

static void put_u16(uint8_t *b, uint16_t v) { b[0] = (uint8_t)v; b[1] = (uint8_t)(v >> 8); }
static void put_u32(uint8_t *b, uint32_t v) {
    b[0] = (uint8_t)v; b[1] = (uint8_t)(v >> 8); b[2] = (uint8_t)(v >> 16); b[3] = (uint8_t)(v >> 24);
}

size_t tvacq_block_len(uint8_t n, int diag) {
    return TVACQ_BLOCK_HDR_LEN + (size_t)n * (diag ? 7u : 3u);
}

size_t tvacq_block_encode(uint8_t *p, size_t cap, const tvacq_block_hdr_t *h, const tvacq_sample_t *s) {
    int diag = (h->flags & TVACQ_FLAG_DIAG) != 0;
    if (h->n == 0 || h->n > TVACQ_MAX_BLOCK) return 0;
    size_t len = tvacq_block_len(h->n, diag);
    if (cap < len) return 0;
    put_u16(p + 0, h->session);
    put_u32(p + 2, h->block_seq);
    put_u32(p + 6, h->first_k);
    p[10] = h->n;
    p[11] = h->flags;
    put_u32(p + 12, h->t_first_rel);
    put_u32(p + 16, h->overruns);
    put_u32(p + 20, h->missed);
    size_t o = TVACQ_BLOCK_HDR_LEN;
    for (uint8_t i = 0; i < h->n; i++) { put_u16(p + o, s[i].v); o += 2; }
    for (uint8_t i = 0; i < h->n; i++) p[o++] = s[i].lo;
    if (diag)
        for (uint8_t i = 0; i < h->n; i++) { put_u32(p + o, s[i].t_rel); o += 4; }
    return o;
}

uint32_t tvacq_crc32_u16(uint32_t crc, uint16_t v) {
    uint8_t b[2] = {(uint8_t)v, (uint8_t)(v >> 8)};
    crc = ~crc;
    for (int i = 0; i < 2; i++) {
        crc ^= b[i];
        for (int j = 0; j < 8; j++) crc = (crc & 1u) ? (crc >> 1) ^ 0xEDB88320u : (crc >> 1);
    }
    return ~crc;
}
