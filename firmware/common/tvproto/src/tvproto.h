/*
 * tvproto — protocolo serial TinyML-Verify, versão 1 (ver docs/PROTOCOL.md).
 *
 * Biblioteca C pura (sem Arduino), para ser compilada tanto no ESP32 quanto
 * nativamente nos testes. Não aloca memória e não depende de relógio próprio:
 * o tempo (ms) é sempre passado pelo chamador.
 */
#ifndef TVPROTO_H
#define TVPROTO_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define TV_SYNC0 0xA5u
#define TV_SYNC1 0x5Au
#define TV_PROTO_VERSION 1u
#define TV_HEADER_LEN 8u /* sync(2) version type request_id(2) payload_len(2) */
#define TV_CRC_LEN 2u
#define TV_OVERHEAD (TV_HEADER_LEN + TV_CRC_LEN)
#define TV_MAX_PAYLOAD 512u
#define TV_MAX_FRAME (TV_OVERHEAD + TV_MAX_PAYLOAD)
#define TV_DEFAULT_INTERBYTE_TIMEOUT_MS 100u

/* Tipos de mensagem */
enum {
    TV_T_PING = 0x01,
    TV_T_GET_INFO = 0x02,
    TV_T_GET_STATUS = 0x03,
    TV_T_INFER_INT8 = 0x10,          /* Fase 2 (hil_infer); reservado no hil_node */
    TV_T_GET_MODEL_INFO = 0x11,      /* Fase 2 (hil_infer); desconhecido no hil_node */
    TV_T_SET_MODE_ACQUISITION = 0x20, /* reservado (Fase 3) */
    TV_T_START_ACQUISITION = 0x21,   /* reservado (Fase 3) */
    TV_T_STOP_ACQUISITION = 0x22,    /* reservado (Fase 3) */
    TV_T_RESPONSE_FLAG = 0x80,
    TV_T_EVT_BOOT = 0xC0,
    TV_T_ERROR = 0xFF
};

/* Códigos de status */
enum {
    TV_OK = 0x00,
    TV_ERR_UNKNOWN_TYPE = 0x01,
    TV_ERR_BAD_PAYLOAD = 0x02,
    TV_ERR_VERSION = 0x03,
    TV_ERR_UNSUPPORTED = 0x04,
    TV_ERR_BUSY = 0x05,
    TV_ERR_INTERNAL = 0x06,
    TV_ERR_MODEL = 0x07 /* Fase 2: modelo não verificado/não alocado; inferência desabilitada */
};

/* Bits de capabilities em GET_INFO */
enum {
    TV_CAP_PING = 1u << 0,
    TV_CAP_GET_INFO = 1u << 1,
    TV_CAP_GET_STATUS = 1u << 2,
    TV_CAP_INFER_INT8 = 1u << 3,
    TV_CAP_ACQUISITION = 1u << 4,
    TV_CAP_MODEL_INFO = 1u << 5 /* Fase 2 */
};

/* CRC-32 (IEEE 802.3 / zlib): poly refletido 0xEDB88320, init/xorout 0xFFFFFFFF.
 * Encadeável: crc = tv_crc32(buf, n, crc) começando com crc = 0. Âncora: "123456789" -> 0xCBF43926.
 * Adicionado na Fase 2 (eco de integridade da entrada de INFER_INT8). */
uint32_t tv_crc32(const uint8_t *data, size_t len, uint32_t crc);
static inline uint32_t tv_get_u32(const uint8_t *b) {
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

/* CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, sem reflexão, xorout 0. */
#define TV_CRC_INIT 0xFFFFu
uint16_t tv_crc16(const uint8_t *data, size_t len, uint16_t crc);

/* Codifica um quadro completo em out. Retorna o nº de bytes ou 0 em erro
 * (payload_len > TV_MAX_PAYLOAD ou cap insuficiente). */
size_t tv_encode(uint8_t *out, size_t cap, uint8_t version, uint8_t type,
                 uint16_t request_id, const uint8_t *payload, uint16_t payload_len);

typedef struct {
    uint8_t version;
    uint8_t type;
    uint16_t request_id;
    uint16_t payload_len;
    uint16_t crc; /* CRC recebido (já validado) */
    uint8_t payload[TV_MAX_PAYLOAD];
} tv_frame_t;

typedef struct {
    uint32_t frames_ok;
    uint32_t crc_errors;
    uint32_t len_errors;
    uint32_t timeouts;
    uint32_t garbage_bytes;
    uint32_t bytes;
} tv_parser_stats_t;

typedef struct {
    int state;
    uint8_t hdr[6]; /* version type rid_lo rid_hi len_lo len_hi */
    uint16_t idx;
    uint16_t crc_rx;
    uint32_t last_byte_ms;
    uint32_t timeout_ms;
    tv_frame_t frame;
    tv_parser_stats_t stats;
} tv_parser_t;

void tv_parser_init(tv_parser_t *p, uint32_t interbyte_timeout_ms);

/* Alimenta um byte. Retorna 1 quando um quadro com CRC válido está completo
 * (disponível em p->frame até a próxima chamada), 0 caso contrário. Erros são
 * contabilizados em p->stats e o parser volta a procurar SYNC. */
int tv_parser_feed(tv_parser_t *p, uint8_t byte, uint32_t now_ms);

/* Descarta um quadro parcial se a lacuna desde o último byte exceder o
 * timeout. Retorna 1 se descartou. Chamar periodicamente. */
int tv_parser_poll(tv_parser_t *p, uint32_t now_ms);

/* Helpers little-endian */
static inline void tv_put_u16(uint8_t *b, uint16_t v) { b[0] = (uint8_t)v; b[1] = (uint8_t)(v >> 8); }
static inline void tv_put_u32(uint8_t *b, uint32_t v) {
    b[0] = (uint8_t)v; b[1] = (uint8_t)(v >> 8); b[2] = (uint8_t)(v >> 16); b[3] = (uint8_t)(v >> 24);
}
static inline uint16_t tv_get_u16(const uint8_t *b) { return (uint16_t)(b[0] | (b[1] << 8)); }

#ifdef __cplusplus
}
#endif

#endif /* TVPROTO_H */
