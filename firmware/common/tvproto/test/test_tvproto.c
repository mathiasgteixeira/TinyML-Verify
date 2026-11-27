/* Testes nativos da biblioteca tvproto (compilar no host com gcc).
 * Uso: ./run_tests.sh   (ou: gcc -std=c99 -Wall -Wextra -Werror -I../src test_tvproto.c ../src/tvproto.c)
 *      ./test_tvproto vectors.txt
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tvproto.h"

static int failures = 0, checks = 0;
#define CHECK(cond, ...)                                                   \
    do {                                                                   \
        checks++;                                                          \
        if (!(cond)) {                                                     \
            failures++;                                                    \
            printf("FALHA %s:%d: ", __FILE__, __LINE__);                   \
            printf(__VA_ARGS__);                                           \
            printf("\n");                                                  \
        }                                                                  \
    } while (0)

static size_t unhex(const char *s, uint8_t *out, size_t cap) {
    if (strcmp(s, "-") == 0) return 0;
    size_t n = strlen(s) / 2;
    if (n > cap) return (size_t)-1;
    for (size_t i = 0; i < n; i++) {
        unsigned v;
        sscanf(s + 2 * i, "%2x", &v);
        out[i] = (uint8_t)v;
    }
    return n;
}

static int feed_all(tv_parser_t *p, const uint8_t *b, size_t n, uint32_t t, int *frames) {
    int last = 0;
    for (size_t i = 0; i < n; i++)
        if (tv_parser_feed(p, b[i], t)) { (*frames)++; last = 1; }
    return last;
}

static void test_vectors(const char *path) {
    FILE *f = fopen(path, "r");
    CHECK(f != NULL, "nao abriu %s", path);
    if (!f) return;
    static char line[4096], name[64], phex[2048], fhex[2100];
    static uint8_t payload[TV_MAX_PAYLOAD + 8], expect[TV_MAX_FRAME + 8], got[TV_MAX_FRAME + 8];
    int nvec = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] == '\n') continue;
        unsigned ver, typ, rid;
        if (sscanf(line, "%63s %u %u %u %2047s %2099s", name, &ver, &typ, &rid, phex, fhex) != 6) continue;
        size_t pl = unhex(phex, payload, sizeof payload);
        size_t fl = unhex(fhex, expect, sizeof expect);
        size_t n = tv_encode(got, sizeof got, (uint8_t)ver, (uint8_t)typ, (uint16_t)rid, payload, (uint16_t)pl);
        CHECK(n == fl && memcmp(got, expect, n) == 0, "vetor %s: codificacao difere", name);
        tv_parser_t p;
        tv_parser_init(&p, 100);
        int frames = 0;
        feed_all(&p, expect, fl, 0, &frames);
        CHECK(frames == 1, "vetor %s: parser nao reconheceu", name);
        CHECK(p.frame.version == ver && p.frame.type == typ && p.frame.request_id == rid &&
                  p.frame.payload_len == pl && memcmp(p.frame.payload, payload, pl) == 0,
              "vetor %s: campos decodificados diferem", name);
        nvec++;
    }
    fclose(f);
    CHECK(nvec >= 9, "poucos vetores lidos (%d)", nvec);
    printf("vetores verificados: %d\n", nvec);
}

static void test_crc_anchor(void) {
    CHECK(tv_crc16((const uint8_t *)"123456789", 9, TV_CRC_INIT) == 0x29B1, "crc check value");
    /* CRC-32 (Fase 2): âncora padrão e encadeamento */
    CHECK(tv_crc32((const uint8_t *)"123456789", 9, 0) == 0xCBF43926u, "crc32 check value");
    uint32_t c = tv_crc32((const uint8_t *)"12345", 5, 0);
    CHECK(tv_crc32((const uint8_t *)"6789", 4, c) == 0xCBF43926u, "crc32 encadeado");
    CHECK(tv_crc32(NULL, 0, 0) == 0u, "crc32 vazio");
    CHECK(tv_get_u32((const uint8_t *)"\x78\x56\x34\x12") == 0x12345678u, "get_u32 LE");
}

static void test_error_paths(void) {
    uint8_t fr[TV_MAX_FRAME], two[2 * 32];
    tv_parser_t p;
    int frames;
    size_t n = tv_encode(fr, sizeof fr, 1, TV_T_PING, 7, (const uint8_t *)"hello", 5);

    /* CRC errado: descartado, sem quadro */
    tv_parser_init(&p, 100); frames = 0;
    fr[n - 1] ^= 0x01;
    feed_all(&p, fr, n, 0, &frames);
    CHECK(frames == 0 && p.stats.crc_errors == 1, "crc corrompido deveria ser rejeitado");
    fr[n - 1] ^= 0x01;

    /* bit trocado no payload */
    tv_parser_init(&p, 100); frames = 0;
    fr[9] ^= 0x40;
    feed_all(&p, fr, n, 0, &frames);
    CHECK(frames == 0 && p.stats.crc_errors == 1, "payload corrompido deveria ser rejeitado");
    fr[9] ^= 0x40;

    /* lixo antes, inclusive A5 solto e A5 A5 5A */
    tv_parser_init(&p, 100); frames = 0;
    const uint8_t junk[] = {0x00, 0xA5, 0x11, 'b', 'o', 'o', 't', 0xA5};
    feed_all(&p, junk, sizeof junk, 0, &frames);
    feed_all(&p, fr, n, 0, &frames);
    CHECK(frames == 1 && p.frame.request_id == 7, "deveria ressincronizar apos lixo");
    CHECK(p.stats.garbage_bytes == sizeof junk, "garbage_bytes=%u", (unsigned)p.stats.garbage_bytes);

    /* payload_len > max */
    tv_parser_init(&p, 100); frames = 0;
    const uint8_t big[] = {0xA5, 0x5A, 1, 1, 0, 0, 0x01, 0x02}; /* len = 513 */
    feed_all(&p, big, sizeof big, 0, &frames);
    CHECK(frames == 0 && p.stats.len_errors == 1, "len>max deveria ser rejeitado");
    feed_all(&p, fr, n, 0, &frames);
    CHECK(frames == 1, "deveria aceitar quadro valido apos len_error");

    /* quadro truncado + lacuna > timeout, seguido de quadro válido */
    tv_parser_init(&p, 100); frames = 0;
    feed_all(&p, fr, n - 3, 1000, &frames);
    CHECK(tv_parser_poll(&p, 1050) == 0, "nao deveria expirar antes do timeout");
    feed_all(&p, fr, n, 1201, &frames);
    CHECK(frames == 1 && p.stats.timeouts == 1, "truncado deveria expirar (timeouts=%u frames=%d)",
          (unsigned)p.stats.timeouts, frames);

    /* lacuna dentro do limite não descarta */
    tv_parser_init(&p, 100); frames = 0;
    feed_all(&p, fr, 4, 0, &frames);
    feed_all(&p, fr + 4, n - 4, 90, &frames);
    CHECK(frames == 1 && p.stats.timeouts == 0, "lacuna de 90 ms nao deveria descartar");

    /* wrap de millis() */
    tv_parser_init(&p, 100); frames = 0;
    feed_all(&p, fr, 4, 0xFFFFFFF0u, &frames);
    feed_all(&p, fr + 4, n - 4, 0x00000010u, &frames);
    CHECK(frames == 1, "wrap de millis nao deveria gerar timeout");

    /* dois quadros colados */
    tv_parser_init(&p, 100); frames = 0;
    size_t a = tv_encode(two, sizeof two, 1, TV_T_GET_INFO, 1, NULL, 0);
    size_t b = tv_encode(two + a, sizeof two - a, 1, TV_T_GET_STATUS, 2, NULL, 0);
    feed_all(&p, two, a + b, 0, &frames);
    CHECK(frames == 2 && p.frame.request_id == 2, "dois quadros colados");

    /* encode: payload grande demais / buffer pequeno */
    CHECK(tv_encode(fr, sizeof fr, 1, 1, 0, fr, TV_MAX_PAYLOAD + 1) == 0, "encode len>max");
    CHECK(tv_encode(fr, 5, 1, 1, 0, NULL, 0) == 0, "encode cap insuficiente");
}

/* Fuzz: lixo aleatório (sem A5) + quadros válidos ou com 1 bit trocado.
 * Invariante 1 (segurança, RF-07): nenhum quadro corrompido/lixo é aceito.
 * Invariante 2 (recuperação): como no uso real, após uma requisição sem
 * resposta o host espera > timeout antes de retransmitir; modelamos isso
 * avançando o relógio após cada quadro corrompido. Com isso, todo quadro
 * válido subsequente deve ser recuperado.
 * Também medimos, sem o atraso, quantos quadros válidos seriam "engolidos"
 * por um payload_len corrompido (limitação documentada em PROTOCOL.md §4). */
static void fuzz_run(int with_gap, int *accepted_invalid, int *lost_valid, int *sent_valid) {
    srand(12345);
    tv_parser_t p;
    tv_parser_init(&p, 100);
    uint8_t fr[TV_MAX_FRAME], pl[64];
    uint32_t t = 0;
    *accepted_invalid = *lost_valid = *sent_valid = 0;
    for (int it = 0; it < 20000; it++) {
        int k = rand() % 40;
        for (int i = 0; i < k; i++) {
            uint8_t c = (uint8_t)(rand() & 0xFF);
            if (c == 0xA5) c = 0x00;
            if (tv_parser_feed(&p, c, t)) (*accepted_invalid)++;
        }
        uint16_t l = (uint16_t)(rand() % 64);
        for (int i = 0; i < l; i++) pl[i] = (uint8_t)rand();
        size_t n = tv_encode(fr, sizeof fr, 1, TV_T_PING, (uint16_t)it, pl, l);
        int corrupt = (rand() % 5) == 0;
        if (corrupt) fr[2 + rand() % (n - 2)] ^= (uint8_t)(1u << (rand() % 8));
        int got = 0;
        feed_all(&p, fr, n, t, &got);
        if (corrupt) {
            if (got) (*accepted_invalid)++;
            if (with_gap) t += 250; /* host aguarda timeout de resposta e retransmite */
        } else {
            (*sent_valid)++;
            if (got != 1 || p.frame.request_id != (uint16_t)it ||
                memcmp(p.frame.payload, pl, l) != 0) (*lost_valid)++;
        }
        t += 1;
    }
}

static void test_fuzz(void) {
    int bad, lost, sent;
    fuzz_run(1, &bad, &lost, &sent);
    CHECK(bad == 0, "fuzz(com timeout): %d aceitacoes indevidas", bad);
    CHECK(lost == 0, "fuzz(com timeout): %d de %d validos perdidos", lost, sent);
    printf("fuzz com timeout: %d validos, %d perdidos, %d aceitacoes indevidas\n", sent, lost, bad);
    fuzz_run(0, &bad, &lost, &sent);
    CHECK(bad == 0, "fuzz(sem timeout): %d aceitacoes indevidas", bad);
    printf("fuzz sem timeout (limitacao documentada): %d de %d validos perdidos, %d aceitacoes indevidas\n",
           lost, sent, bad);
}

int main(int argc, char **argv) {
    test_crc_anchor();
    test_vectors(argc > 1 ? argv[1] : "vectors.txt");
    test_error_paths();
    test_fuzz();
    printf("%d verificacoes, %d falhas\n", checks, failures);
    return failures ? 1 : 0;
}
