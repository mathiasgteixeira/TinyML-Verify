/*
 * tvacq — lógica de aquisição da Fase 3A (TinyML-Verify), em C puro, sem Arduino/IDF.
 *
 * Compilada no ESP32 (firmware/hil_acq) e nativamente nos testes (test/run_tests.sh).
 * Fica DENTRO de firmware/hil_acq/lib para não alterar firmware/common (usado pelos
 * firmwares validados hil_node e hil_infer). Os tipos 0x20–0x22 e o bit de capacidade
 * TV_CAP_ACQUISITION já existem em tvproto.h; os novos tipos 0x23 e 0xC1 ficam aqui.
 *
 * Layouts dos payloads: docs/PROTOCOL.md §3.5 (little-endian).
 */
#ifndef TVACQ_H
#define TVACQ_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Novos tipos (aditivos) */
enum {
    TV_T_GET_ACQ_STATUS = 0x23,
    TV_T_EVT_ACQ_BLOCK = 0xC1
};

/* Fonte das amostras */
enum { TVACQ_SRC_ADC = 0, TVACQ_SRC_PATTERN = 1 };

/* Padrões numéricos determinísticos (NÃO são sinais; só testes de integridade) */
enum { TVACQ_PAT_COUNTER = 0, TVACQ_PAT_HASH = 1, TVACQ_PAT_EXTREMES = 2, TVACQ_PAT_COUNT = 3 };

/* Estado da sessão */
enum { TVACQ_ST_IDLE = 0, TVACQ_ST_RUNNING = 1, TVACQ_ST_FINISHED = 2 };

#define TVACQ_RATE_HZ 360u           /* única taxa aceita na Fase 3A */
#define TVACQ_ATTEN_DB12 3u          /* única atenuação aceita (ADC_ATTEN_DB_12) */
#define TVACQ_LEAD_US 2000u          /* 1º alarme do temporizador após o início */
#define TVACQ_MAX_BLOCK 64u          /* amostras por bloco (com diag: 24 + 64*7 = 472 B <= 512) */
#define TVACQ_BLOCK_HDR_LEN 24u
#define TVACQ_MODE_LEN 12u
#define TVACQ_START_REQ_LEN 6u
#define TVACQ_CALI_POINTS 65u        /* raw = 0, 64, ..., 4032, 4095 */
#define TVACQ_CALI_STEP 64u
#define TVACQ_RING_CAP 1024u         /* potência de 2; 2,84 s a 360 Hz */

typedef struct {
    uint8_t source;       /* TVACQ_SRC_* */
    uint8_t pattern;      /* TVACQ_PAT_* (ignorado com fonte ADC) */
    uint32_t seed;
    uint16_t rate_hz;     /* deve ser 360 */
    uint8_t per_block;    /* 1..TVACQ_MAX_BLOCK */
    uint8_t diag;         /* 1 = marca de tempo por amostra no bloco */
    uint8_t atten;        /* deve ser TVACQ_ATTEN_DB12 */
    uint8_t reserved;     /* deve ser 0 */
} tvacq_mode_t;

/* Valor do padrão para o índice global k (função pura, 12 bits). */
uint16_t tvacq_pattern(uint8_t kind, uint32_t seed, uint32_t k);

/* Instante ideal (µs, relativo ao início do temporizador) do alarme do período k:
 * LEAD + floor(k * 1e6 / rate). A média do período é exatamente 1e6/rate. */
uint64_t tvacq_alarm_us(uint32_t k, uint16_t rate_hz);

/* Configuração: retorna 0 (OK) ou o status de erro do tvproto (TV_ERR_BAD_PAYLOAD). */
int tvacq_mode_parse(const uint8_t *p, size_t len, tvacq_mode_t *out);
void tvacq_mode_put(uint8_t *p, const tvacq_mode_t *m); /* escreve TVACQ_MODE_LEN bytes */
void tvacq_mode_default(tvacq_mode_t *m);

/* Amostra no anel */
typedef struct {
    uint32_t k;       /* índice do período (grade ideal) */
    uint32_t t_rel;   /* µs desde o início (esp_timer), lido logo antes da conversão */
    uint16_t v;       /* código ADC de 12 bits ou valor do padrão */
    uint8_t lo;       /* bit0 = LO+ (GPIO32), bit1 = LO− (GPIO33), níveis lidos */
    uint8_t pad;
} tvacq_sample_t;

/* Anel SPSC (um produtor, um consumidor, possivelmente em núcleos diferentes). */
typedef struct {
    tvacq_sample_t buf[TVACQ_RING_CAP];
    volatile uint32_t head; /* escrito só pelo produtor */
    volatile uint32_t tail; /* escrito só pelo consumidor */
} tvacq_ring_t;

void tvacq_ring_init(tvacq_ring_t *r);
int tvacq_ring_push(tvacq_ring_t *r, const tvacq_sample_t *s); /* 1 = ok, 0 = cheio */
uint32_t tvacq_ring_count(const tvacq_ring_t *r);
int tvacq_ring_pop(tvacq_ring_t *r, tvacq_sample_t *s);         /* 1 = ok, 0 = vazio */

/* Cabeçalho de bloco (EVT_ACQ_BLOCK) */
typedef struct {
    uint16_t session;
    uint32_t block_seq;
    uint32_t first_k;
    uint8_t n;
    uint8_t flags;        /* bit0 = fonte PADRÃO, bit1 = diag */
    uint32_t t_first_rel; /* t_rel da 1ª amostra */
    uint32_t overruns;    /* acumulados na sessão até a montagem */
    uint32_t missed;      /* períodos perdidos acumulados */
} tvacq_block_hdr_t;

#define TVACQ_FLAG_PATTERN 0x01u
#define TVACQ_FLAG_DIAG 0x02u

/* Tamanho do payload de um bloco com n amostras. */
size_t tvacq_block_len(uint8_t n, int diag);
/* Codifica o payload do bloco: cabeçalho, v[n] (u16), lo[n] (u8) e, se diag, t_rel[n] (u32).
 * Retorna o tamanho, ou 0 se cap insuficiente/n inválido. */
size_t tvacq_block_encode(uint8_t *p, size_t cap, const tvacq_block_hdr_t *h, const tvacq_sample_t *s);

/* CRC-32 encadeável sobre o valor u16 LE de uma amostra (mesmo algoritmo de tv_crc32). */
uint32_t tvacq_crc32_u16(uint32_t crc, uint16_t v);

#ifdef __cplusplus
}
#endif

#endif /* TVACQ_H */
