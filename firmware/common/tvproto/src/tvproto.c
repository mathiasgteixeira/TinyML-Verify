#include "tvproto.h"

#include <string.h>

enum { ST_SYNC0 = 0, ST_SYNC1, ST_HEADER, ST_PAYLOAD, ST_CRC };

uint16_t tv_crc16(const uint8_t *data, size_t len, uint16_t crc) {
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++)
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
    }
    return crc;
}

uint32_t tv_crc32(const uint8_t *data, size_t len, uint32_t crc) {
    crc = ~crc;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++)
            crc = (crc & 1u) ? (crc >> 1) ^ 0xEDB88320u : (crc >> 1);
    }
    return ~crc;
}

size_t tv_encode(uint8_t *out, size_t cap, uint8_t version, uint8_t type,
                 uint16_t request_id, const uint8_t *payload, uint16_t payload_len) {
    if (payload_len > TV_MAX_PAYLOAD) return 0;
    size_t n = TV_OVERHEAD + (size_t)payload_len;
    if (out == NULL || cap < n) return 0;
    out[0] = TV_SYNC0;
    out[1] = TV_SYNC1;
    out[2] = version;
    out[3] = type;
    tv_put_u16(&out[4], request_id);
    tv_put_u16(&out[6], payload_len);
    if (payload_len) memmove(&out[8], payload, payload_len);
    uint16_t crc = tv_crc16(&out[2], 6u + payload_len, TV_CRC_INIT);
    tv_put_u16(&out[8 + payload_len], crc);
    return n;
}

void tv_parser_init(tv_parser_t *p, uint32_t interbyte_timeout_ms) {
    memset(p, 0, sizeof(*p));
    p->state = ST_SYNC0;
    p->timeout_ms = interbyte_timeout_ms ? interbyte_timeout_ms : TV_DEFAULT_INTERBYTE_TIMEOUT_MS;
}

static void reset(tv_parser_t *p) {
    p->state = ST_SYNC0;
    p->idx = 0;
}

int tv_parser_poll(tv_parser_t *p, uint32_t now_ms) {
    if (p->state != ST_SYNC0 && (uint32_t)(now_ms - p->last_byte_ms) > p->timeout_ms) {
        p->stats.timeouts++;
        reset(p);
        return 1;
    }
    return 0;
}

int tv_parser_feed(tv_parser_t *p, uint8_t c, uint32_t now_ms) {
    tv_parser_poll(p, now_ms); /* quadro parcial antigo é descartado antes deste byte */
    p->last_byte_ms = now_ms;
    p->stats.bytes++;

    switch (p->state) {
    case ST_SYNC0:
        if (c == TV_SYNC0) p->state = ST_SYNC1;
        else p->stats.garbage_bytes++;
        return 0;

    case ST_SYNC1:
        if (c == TV_SYNC1) {
            p->state = ST_HEADER;
            p->idx = 0;
        } else if (c == TV_SYNC0) {
            p->stats.garbage_bytes++; /* o A5 anterior era lixo; este pode iniciar o quadro */
        } else {
            p->stats.garbage_bytes += 2;
            reset(p);
        }
        return 0;

    case ST_HEADER:
        p->hdr[p->idx++] = c;
        if (p->idx == sizeof(p->hdr)) {
            p->frame.version = p->hdr[0];
            p->frame.type = p->hdr[1];
            p->frame.request_id = tv_get_u16(&p->hdr[2]);
            p->frame.payload_len = tv_get_u16(&p->hdr[4]);
            if (p->frame.payload_len > TV_MAX_PAYLOAD) {
                p->stats.len_errors++;
                reset(p);
                return 0;
            }
            p->idx = 0;
            p->state = p->frame.payload_len ? ST_PAYLOAD : ST_CRC;
        }
        return 0;

    case ST_PAYLOAD:
        p->frame.payload[p->idx++] = c;
        if (p->idx == p->frame.payload_len) {
            p->idx = 0;
            p->state = ST_CRC;
        }
        return 0;

    case ST_CRC:
        if (p->idx == 0) {
            p->crc_rx = c;
            p->idx = 1;
            return 0;
        }
        p->crc_rx |= (uint16_t)c << 8;
        {
            uint16_t crc = tv_crc16(p->hdr, sizeof(p->hdr), TV_CRC_INIT);
            crc = tv_crc16(p->frame.payload, p->frame.payload_len, crc);
            reset(p);
            if (crc != p->crc_rx) {
                p->stats.crc_errors++;
                return 0;
            }
            p->frame.crc = crc;
            p->stats.frames_ok++;
            return 1;
        }
    }
    reset(p);
    return 0;
}
