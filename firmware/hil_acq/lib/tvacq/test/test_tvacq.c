/* Testes nativos da tvacq (Fase 3A): vetores C × Python + casos-limite do anel SPSC e da grade. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tvacq.h"

static int g_fail, g_checks;
#define CHECK(cond, ...)                                       \
    do {                                                       \
        g_checks++;                                            \
        if (!(cond)) {                                         \
            g_fail++;                                          \
            fprintf(stderr, "FALHA %s:%d: ", __FILE__, __LINE__); \
            fprintf(stderr, __VA_ARGS__);                      \
            fprintf(stderr, "\n");                             \
        }                                                      \
    } while (0)

static int hex2bin(const char *h, uint8_t *out, size_t cap) {
    size_t n = strlen(h) / 2;
    if (n > cap) return -1;
    for (size_t i = 0; i < n; i++) {
        unsigned v;
        if (sscanf(h + 2 * i, "%2x", &v) != 1) return -1;
        out[i] = (uint8_t)v;
    }
    return (int)n;
}

static void run_vectors(const char *path) {
    FILE *f = fopen(path, "r");
    CHECK(f != NULL, "abrir %s", path);
    if (!f) return;
    static char line[16384];
    int np = 0, na = 0, nc = 0, nm = 0, nb = 0;
    while (fgets(line, sizeof line, f)) {
        char *save = NULL;
        char *tok = strtok_r(line, " \n", &save);
        if (!tok) continue;
        if (tok[0] == 'P') {
            unsigned kind = (unsigned)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            uint32_t seed = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            uint32_t k = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            unsigned v = (unsigned)strtoul(strtok_r(NULL, " \n", &save), NULL, 10);
            CHECK(tvacq_pattern((uint8_t)kind, seed, k) == v, "padrão kind=%u seed=%" PRIu32 " k=%" PRIu32, kind, seed, k);
            np++;
        } else if (tok[0] == 'A') {
            uint32_t k = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            unsigned rate = (unsigned)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            uint64_t a = strtoull(strtok_r(NULL, " \n", &save), NULL, 10);
            CHECK(tvacq_alarm_us(k, (uint16_t)rate) == a, "alarme k=%" PRIu32, k);
            na++;
        } else if (tok[0] == 'C') {
            uint32_t crc = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            int n = atoi(strtok_r(NULL, " ", &save));
            uint32_t c = 0;
            for (int i = 0; i < n; i++) c = tvacq_crc32_u16(c, (uint16_t)atoi(strtok_r(NULL, " \n", &save)));
            CHECK(c == crc, "crc n=%d", n);
            nc++;
        } else if (tok[0] == 'M') {
            int st = atoi(strtok_r(NULL, " ", &save));
            uint8_t b[64];
            int n = hex2bin(strtok_r(NULL, " \n", &save), b, sizeof b);
            tvacq_mode_t m;
            int rc = tvacq_mode_parse(b, (size_t)n, &m);
            CHECK(rc == st, "mode parse esperado %d obtido %d", st, rc);
            if (rc == 0) {
                uint8_t back[TVACQ_MODE_LEN];
                tvacq_mode_put(back, &m);
                CHECK(memcmp(back, b, TVACQ_MODE_LEN) == 0, "mode put/parse");
            }
            nm++;
        } else if (tok[0] == 'B') {
            uint8_t exp[600];
            int elen = hex2bin(strtok_r(NULL, " ", &save), exp, sizeof exp);
            tvacq_block_hdr_t h;
            h.session = (uint16_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.block_seq = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.first_k = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.flags = (uint8_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.t_first_rel = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.overruns = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.missed = (uint32_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            h.n = (uint8_t)strtoul(strtok_r(NULL, " ", &save), NULL, 10);
            tvacq_sample_t s[TVACQ_MAX_BLOCK];
            memset(s, 0, sizeof s);
            for (int i = 0; i < h.n; i++) s[i].v = (uint16_t)strtoul(strtok_r(NULL, " \n", &save), NULL, 10);
            for (int i = 0; i < h.n; i++) s[i].lo = (uint8_t)strtoul(strtok_r(NULL, " \n", &save), NULL, 10);
            if (h.flags & TVACQ_FLAG_DIAG)
                for (int i = 0; i < h.n; i++) s[i].t_rel = (uint32_t)strtoul(strtok_r(NULL, " \n", &save), NULL, 10);
            uint8_t got[600];
            size_t glen = tvacq_block_encode(got, sizeof got, &h, s);
            CHECK((int)glen == elen && memcmp(got, exp, glen) == 0, "bloco n=%u", h.n);
            CHECK(tvacq_block_len(h.n, (h.flags & TVACQ_FLAG_DIAG) != 0) == glen, "block_len");
            CHECK(tvacq_block_encode(got, glen - 1, &h, s) == 0, "cap insuficiente recusada");
            nb++;
        }
    }
    fclose(f);
    printf("vetores: %d padrão, %d grade, %d crc, %d mode, %d bloco\n", np, na, nc, nm, nb);
    CHECK(np > 0 && na > 0 && nc > 0 && nm > 0 && nb > 0, "todos os tipos de vetor presentes");
}

static void test_ring(void) {
    static tvacq_ring_t r;
    tvacq_ring_init(&r);
    tvacq_sample_t s = {0}, o;
    CHECK(tvacq_ring_pop(&r, &o) == 0, "anel vazio");
    for (uint32_t i = 0; i < TVACQ_RING_CAP; i++) { s.k = i; CHECK(tvacq_ring_push(&r, &s) == 1, "push %u", i); }
    CHECK(tvacq_ring_count(&r) == TVACQ_RING_CAP, "cheio");
    s.k = 99999;
    CHECK(tvacq_ring_push(&r, &s) == 0, "push em anel cheio recusado");
    for (uint32_t i = 0; i < TVACQ_RING_CAP; i++) { CHECK(tvacq_ring_pop(&r, &o) == 1 && o.k == i, "pop ordem %u", i); }
    CHECK(tvacq_ring_count(&r) == 0, "vazio de novo");
    /* wrap-around dos índices u32 */
    r.head = r.tail = 0xFFFFFFF0u;
    for (uint32_t i = 0; i < 100; i++) { s.k = i; CHECK(tvacq_ring_push(&r, &s) == 1, "push wrap"); }
    CHECK(tvacq_ring_count(&r) == 100, "contagem através do wrap");
    for (uint32_t i = 0; i < 100; i++) { CHECK(tvacq_ring_pop(&r, &o) == 1 && o.k == i, "pop wrap %u", i); }
    /* intercalado, muitas voltas */
    uint32_t next_in = 0, next_out = 0;
    for (int it = 0; it < 200000; it++) {
        int burst = (it * 7) % 13;
        for (int j = 0; j < burst; j++) { s.k = next_in; if (tvacq_ring_push(&r, &s)) next_in++; }
        int take = (it * 5) % 11;
        for (int j = 0; j < take; j++) { if (tvacq_ring_pop(&r, &o)) { CHECK(o.k == next_out, "ordem intercalada"); next_out++; } }
    }
    while (tvacq_ring_pop(&r, &o)) { CHECK(o.k == next_out, "esvaziamento"); next_out++; }
    CHECK(next_in == next_out, "nenhuma amostra perdida ou duplicada no anel (%u/%u)", next_in, next_out);
}

static void test_grid(void) {
    /* média exata: alarm(k) - LEAD = floor(k*1e6/360); diferenças sucessivas só 2777 ou 2778 */
    uint64_t prev = tvacq_alarm_us(0, 360);
    CHECK(prev == TVACQ_LEAD_US, "1º alarme = LEAD");
    uint32_t n2777 = 0, n2778 = 0, bad = 0;
    for (uint32_t k = 1; k <= 1000000u; k++) {
        uint64_t a = tvacq_alarm_us(k, 360);
        uint64_t d = a - prev;
        if (d == 2777) n2777++; else if (d == 2778) n2778++; else bad++;
        prev = a;
    }
    CHECK(bad == 0, "períodos só de 2777/2778 µs (%u fora)", bad);
    /* em 1e6 períodos, o total deve ser floor(1e12/360) = 2777777777 µs: erro acumulado < 1 µs */
    CHECK(tvacq_alarm_us(1000000u, 360) - TVACQ_LEAD_US == 2777777777ull, "soma exata em 1e6 períodos");
    printf("grade: %u períodos de 2777 µs, %u de 2778 µs em 1e6\n", n2777, n2778);
    /* k = 216000 (10 min) cai exatamente em 600 s */
    CHECK(tvacq_alarm_us(216000u, 360) - TVACQ_LEAD_US == 600000000ull, "10 min exatos");
    CHECK(tvacq_alarm_us(5, 0) == 0, "rate 0 protegido");
}

static void test_patterns_range(void) {
    for (uint8_t kind = 0; kind < TVACQ_PAT_COUNT; kind++)
        for (uint32_t k = 0; k < 100000; k++) CHECK(tvacq_pattern(kind, 12345, k) <= 4095, "12 bits");
    /* o padrão hash não é constante nem periódico curto */
    int same = 0;
    for (uint32_t k = 0; k < 4096; k++) same += tvacq_pattern(TVACQ_PAT_HASH, 1, k) == tvacq_pattern(TVACQ_PAT_HASH, 1, k + 1);
    CHECK(same < 20, "hash varia entre amostras vizinhas (%d iguais)", same);
    /* extremos cobrem 0 e 4095 */
    int has0 = 0, has4095 = 0;
    for (uint32_t k = 0; k < 8; k++) { uint16_t v = tvacq_pattern(TVACQ_PAT_EXTREMES, 0, k); has0 |= v == 0; has4095 |= v == 4095; }
    CHECK(has0 && has4095, "extremos 0 e 4095");
    CHECK(tvacq_pattern(9, 0, 0) == 0, "tipo inválido -> 0");
}

static void test_block_limits(void) {
    tvacq_block_hdr_t h = {0};
    tvacq_sample_t s[TVACQ_MAX_BLOCK + 1];
    memset(s, 0, sizeof s);
    uint8_t buf[1024];
    h.n = 0;
    CHECK(tvacq_block_encode(buf, sizeof buf, &h, s) == 0, "n=0 recusado");
    h.n = TVACQ_MAX_BLOCK + 1;
    CHECK(tvacq_block_encode(buf, sizeof buf, &h, s) == 0, "n>max recusado");
    h.n = TVACQ_MAX_BLOCK;
    h.flags = TVACQ_FLAG_DIAG;
    CHECK(tvacq_block_len(TVACQ_MAX_BLOCK, 1) <= 512u, "maior bloco cabe no payload máximo (512)");
    CHECK(tvacq_block_encode(buf, sizeof buf, &h, s) == tvacq_block_len(TVACQ_MAX_BLOCK, 1), "maior bloco");
}

int main(int argc, char **argv) {
    if (argc > 1) run_vectors(argv[1]);
    test_ring();
    test_grid();
    test_patterns_range();
    test_block_limits();
    printf("%d verificações, %d falhas\n", g_checks, g_fail);
    return g_fail ? 1 : 0;
}
