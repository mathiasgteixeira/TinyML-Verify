# TinyML-Verify — Protocolo serial PC ↔ ESP32 (versão 1)

**Status:** Fase 1 — implementado: `PING`, `GET_INFO`, `GET_STATUS`, `EVT_BOOT` e `ERROR`.
Os tipos das fases seguintes (`INFER_INT8` e os de aquisição) estão **reservados**: o firmware da Fase 1 os reconhece e responde `ERR_UNSUPPORTED` sem executar nada.

Implementações:
- C (firmware): `firmware/common/tvproto/`
- Python (host): `host/tinyml_verify/protocol.py`

As duas são testadas contra os mesmos vetores de referência, em `firmware/common/tvproto/test/vectors.txt`.

## 1. Camada física

| Parâmetro | Valor |
|---|---|
| Interface | UART0 do ESP32 via conversor USB-serial **WCH CH340** (VID:PID `1A86:7523`), COM5 nesta máquina |
| Baud rate | **115 200** (Fase 1). Mudanças só com base em medição (ver §9) |
| Formato | 8N1, sem controle de fluxo |
| Capacidade teórica | 115 200 / 10 bits = **11 520 B/s por sentido** |

A UART0 também recebe as mensagens da ROM de boot do ESP32 (texto, em 115 200 baud) a cada reset. O firmware é compilado com `CORE_DEBUG_LEVEL=0` e **não escreve texto** nessa porta. O host ignora qualquer byte fora de um quadro válido (§4).

Abrir a porta pode resetar a placa: as linhas DTR/RTS do CH340 acionam EN/IO0 no circuito de auto-reset. O cliente Python desativa DTR/RTS ao abrir a porta e oferece um reset explícito (`--reset`), feito com pulso em RTS. Após o reset, o dispositivo anuncia `EVT_BOOT`.

## 2. Formato do quadro

Todos os campos multibyte são **little-endian**.

```
offset  tamanho  campo
0       1        SYNC0 = 0xA5
1       1        SYNC1 = 0x5A
2       1        version      (= 1)
3       1        type
4       2        request_id   (u16)
6       2        payload_len  (u16, 0 … 512)
8       N        payload
8+N     2        crc16        (u16)
```

- Overhead: 10 bytes por quadro. Tamanho máximo do quadro: 522 bytes.
- **CRC:** CRC-16/CCITT-FALSE (polinômio `0x1021`, valor inicial `0xFFFF`, sem reflexão, sem XOR final). Valor de verificação para `"123456789"`: `0x29B1`. É calculado sobre os bytes de `version` até o fim do `payload`, **excluindo** o SYNC.
- `payload_len > 512` é inválido (§4).

## 3. Tipos de mensagem

Convenção: requisições (host → dispositivo) usam `0x01–0x7F`. A resposta a uma requisição `T` tem tipo `T | 0x80` e repete o mesmo `request_id`. Eventos não solicitados usam `0xC0–0xFE`. Erros usam `0xFF`.

Todo payload de resposta começa com `status` (u8, §5).

| Tipo | Nome | Direção | Payload da requisição | Payload da resposta | Fase |
|---|---|---|---|---|---|
| `0x01` | `PING` | H→D | 0–511 bytes arbitrários | `0x81`: `status`, eco dos bytes | 1 |
| `0x02` | `GET_INFO` | H→D | vazio | `0x82`: §3.1 | 1 |
| `0x03` | `GET_STATUS` | H→D | vazio | `0x83`: §3.2 | 1 |
| `0x10` | `INFER_INT8` | H→D | *reservado* (187 × int8) | Fase 1: `ERROR / ERR_UNSUPPORTED` | 2 |
| `0x20` | `SET_MODE_ACQUISITION` | H→D | *reservado* | idem | 3 |
| `0x21` | `START_ACQUISITION` | H→D | *reservado* | idem | 3 |
| `0x22` | `STOP_ACQUISITION` | H→D | *reservado* | idem | 3 |
| `0xC0` | `EVT_BOOT` | D→H | — | §3.3, `request_id = 0` | 1 |
| `0xFF` | `ERROR` | D→H | — | `status` (u8), `req_type` (u8) | 1 |

### 3.1 `GET_INFO` (resposta `0x82`)

| Offset | Tipo | Campo |
|---|---|---|
| 0 | u8 | status |
| 1 | u8 | protocol_version |
| 2 | u8 ×3 | firmware major, minor, patch |
| 5 | u32 | capabilities (bit0 `PING`, bit1 `GET_INFO`, bit2 `GET_STATUS`, bit3 `INFER_INT8`, bit4 aquisição) |
| 9 | u16 | max_payload (512) |
| 11 | u32 | baud rate configurado |
| 15 | u8 | chip_model (`esp_chip_model_t`; 1 = ESP32) |
| 16 | u16 | chip_revision (`major*100 + minor`; ex.: 301 = v3.1) |
| 18 | u8 | núcleos |
| 19 | u16 | CPU MHz |
| 21 | u32 | tamanho da flash (bytes) |
| 25 | u8 ×6 | MAC (eFuse) |
| 31 | u8 + bytes | build_id (comprimento + ASCII; `githash[-dirty]`) |
| … | u8 + bytes | model_id (comprimento + ASCII; vazio na Fase 1) |

### 3.2 `GET_STATUS` (resposta `0x83`, 62 bytes)

Todos os contadores contam desde o boot e são u32.

| Offset | Campo | | Offset | Campo |
|---|---|---|---|---|
| 0 | status (u8) | | 33 | rx_bad_payload |
| 1 | uptime_ms | | 37 | rx_duplicates |
| 5 | rx_frames_ok | | 41 | tx_frames |
| 9 | rx_crc_errors | | 45 | tx_bytes |
| 13 | rx_len_errors | | 49 | rx_bytes |
| 17 | rx_timeouts | | 53 | free_heap |
| 21 | rx_garbage_bytes | | 57 | min_free_heap |
| 25 | rx_version_errors | | 61 | reset_reason (u8, `esp_reset_reason_t`) |
| 29 | rx_unknown_type | | | |

### 3.3 `EVT_BOOT` (`0xC0`)

É enviado uma vez após a inicialização da serial e atende ao RF-01. Payload: `protocol_version` u8, firmware major/minor/patch (u8 ×3), `reset_reason` u8, `build_id` (u8 de comprimento + bytes).

### 3.4 Extensões da Fase 2 (firmware `hil_infer` ≥ 0.2.0, protocolo continua na versão 1)

As extensões são **aditivas**. Os quadros, os tipos e os layouts da Fase 1 **não mudam**. Em especial, a resposta de `GET_STATUS` **continua com 62 bytes**, porque o decodificador da Fase 1 exige esse tamanho exato. Os contadores de inferência ficam no `GET_MODEL_INFO`. Um dispositivo anuncia as extensões pelos bits de `capabilities` (bit3 `INFER_INT8`, bit5 `GET_MODEL_INFO`). O firmware `hil_node` da Fase 1 responde `ERR_UNSUPPORTED` a `0x10` e `ERR_UNKNOWN_TYPE` a `0x11`.

**Mudança semântica para clientes antigos:** um cliente da Fase 1 que envie `0x10` com 187 bytes (antes "reservado") **dispara uma inferência** num firmware `hil_infer` e recebe `0x90`, não `ERR_UNSUPPORTED`. Isso foi verificado no Gate 2 (G10). O tipo estava reservado justamente para essa função; os formatos de todas as outras mensagens são compatíveis.

Novo status: `0x07 ERR_MODEL`. O modelo não foi verificado (SHA-256) ou não foi alocado, e a inferência está desabilitada.

**`INFER_INT8` (0x10).** A requisição tem payload de **exatamente 187 bytes** (int8 em complemento de 2, na ordem do tensor `[1,187,1]`). Com outro tamanho, a resposta é `ERROR / ERR_BAD_PAYLOAD` e **nenhuma inferência é executada**.

Resposta `0x90`, 26 bytes:

| Off | Tipo | Campo |
|---|---|---|
| 0 | u8 | status |
| 1 | i8 | `output_int8`: valor bruto do tensor de saída, antes da desquantização |
| 2 | u32 | `latency_us`: tempo de `Invoke()` (`esp_timer_get_time`) |
| 6 | u32 | `latency_cycles`: tempo de `Invoke()` em ciclos de CPU |
| 10 | u32 | `input_crc32`: CRC-32 (IEEE/zlib) dos 187 bytes recebidos |
| 14 | u32 | `infer_seq`: número da inferência desde o boot (1, 2, …) |
| 18 | u8 ×8 | os 8 primeiros bytes do SHA-256 do modelo em execução |

Se a requisição for retransmitida idêntica, a resposta guardada é reenviada, com o mesmo `infer_seq` e **sem reinferência**.

**`GET_MODEL_INFO` (0x11).** A requisição tem payload vazio. Resposta `0x91`, com todos os campos lidos em execução:

| Campo | Tipo |
|---|---|
| status | u8 |
| model_state (0 READY, 1 SHA_MISMATCH, 2 SCHEMA_ERROR, 3 ALLOC_ERROR, 4 TENSOR_MISMATCH, 5 NOT_INITIALIZED) | u8 |
| SHA-256 do array do modelo, calculado no boot | u8 ×32 |
| sha_match (1 se igual ao SHA-256 esperado, embutido no build) | u8 |
| model_size (bytes) | u32 |
| schema_version (`model->version()`) | u32 |
| n_subgraphs | u8 |
| n_operators (subgrafo 0) | u16 |
| tensor de entrada: `type` (TfLiteType), `ndims`, `dims[ndims]`, `scale` (float32 LE), `zero_point` | u8, u8, i32×n, f32, i32 |
| tensor de saída: mesmo formato | — |
| arena_size_configured, arena_used | u32 ×2 |
| heap livre: antes da inicialização do interpretador, depois dela, antes da 1ª inferência, depois da 1ª inferência, agora, mínimo desde o boot | u32 ×6 |
| tamanho da pilha da `loopTask`, marca d'água mínima livre (bytes) | u32 ×2 |
| 1ª inferência: µs, ciclos | u32 ×2 |
| infer_count, infer_errors | u32 ×2 |
| DebugLog: chamadas, bytes | u32 ×2 |
| versão do TFLM | u8 + ASCII |
| final do buffer de log do TFLM (até 128 bytes) | u8 + ASCII |

## 4. Recepção e pacotes incompletos

O parser é uma máquina de estados, alimentada byte a byte:

`ESPERA_SYNC0 → ESPERA_SYNC1 → CABEÇALHO (6 bytes) → PAYLOAD (N) → CRC (2)`

| Situação | Ação no dispositivo | Visível ao host |
|---|---|---|
| Bytes fora de quadro (ruído, mensagens da ROM) | descartados; `rx_garbage_bytes++` | nada |
| `A5` seguido de outro `A5` | continua aguardando `SYNC1` | — |
| `payload_len > 512` | quadro descartado ao fim do cabeçalho; `rx_len_errors++`; volta a procurar SYNC | **sem resposta** (o cabeçalho não está autenticado pelo CRC) |
| CRC inválido | quadro descartado; `rx_crc_errors++` | **sem resposta**: `request_id` e `type` não são confiáveis. O host trata como timeout e retransmite |
| Lacuna > **100 ms** entre bytes no meio de um quadro | quadro parcial descartado; `rx_timeouts++` | sem resposta |
| CRC válido, `version ≠ 1` | não executa | `ERROR`, `ERR_VERSION` |
| CRC válido, tipo desconhecido | não executa | `ERROR`, `ERR_UNKNOWN_TYPE` |
| CRC válido, payload com tamanho inválido para o tipo | não executa | `ERROR`, `ERR_BAD_PAYLOAD` |
| CRC válido, tipo reservado a fases futuras | não executa | `ERROR`, `ERR_UNSUPPORTED` |

**Nenhuma mensagem inválida aciona execução** (RF-07). Depois de descartar um quadro, o parser volta a procurar `A5 5A` a partir do byte seguinte. Um SYNC falso dentro de dados pode fazer o parser perder o quadro seguinte, mas nunca aceitar um quadro corrompido: o CRC impede isso.

Por que 100 ms? A 115 200 baud, um quadro de 522 bytes leva ~45 ms no total. As lacunas normais entre pacotes USB do CH340 são de poucos ms. 100 ms dá margem sem atrasar muito a recuperação.

**No host, o timeout entre bytes é de 500 ms.** O host não conhece o instante de chegada de cada byte, só o instante em que o processo leu o buffer do sistema operacional. Na execução `runs/phase1/20261127-020107`, uma pausa de agendamento acima de 100 ms no Windows fez o host descartar uma resposta íntegra (1 em 4 985 trocas), o que levou a 1 retransmissão, atendida pela deduplicação. Com 500 ms, o host continua se recuperando bem antes do timeout de resposta (1 000 ms).

## 5. Códigos de status

| Código | Nome | Significado |
|---|---|---|
| `0x00` | `OK` | sucesso |
| `0x01` | `ERR_UNKNOWN_TYPE` | tipo não definido no protocolo |
| `0x02` | `ERR_BAD_PAYLOAD` | `payload_len` incompatível com o tipo |
| `0x03` | `ERR_VERSION` | versão de protocolo não suportada |
| `0x04` | `ERR_UNSUPPORTED` | tipo definido, mas não implementado nesta versão do firmware |
| `0x05` | `ERR_BUSY` | *reservado* |
| `0x06` | `ERR_INTERNAL` | falha interna (ex.: resposta não coube no buffer; `Invoke()` falhou) |
| `0x07` | `ERR_MODEL` | (Fase 2) modelo não verificado ou não alocado; inferência desabilitada |

## 6. Correlação, timeout e retransmissão (RF-08)

- O host atribui um `request_id` (u16, incremental) a cada requisição **lógica**.
- **Timeout de resposta no host:** 1 000 ms por padrão. O pior caso na Fase 1 é PING com 511 bytes, cerca de 90 ms de ida e volta.
- **Retransmissão:** o host reenvia **o mesmo quadro, com o mesmo `request_id`**, até 2 vezes por padrão.
- **Deduplicação no dispositivo:** o firmware guarda a última resposta enviada, junto com o `(request_id, type, crc)` da requisição que a gerou. Se chegar uma requisição com a mesma tripla, ele **reenvia a resposta guardada sem executar de novo** e incrementa `rx_duplicates`. Isso evita inferência duplicada nas retransmissões a partir da Fase 2.
- O host descarta respostas cujo `request_id` não corresponde à requisição pendente (respostas atrasadas) e as registra no log.

## 7. Integridade e identificação

- CRC-16 em todo quadro, nos dois sentidos.
- `GET_INFO` e `EVT_BOOT` trazem a versão do firmware, a versão do protocolo e o `build_id` (hash git do código do firmware). A partir da Fase 2, `model_id` identificará o modelo.
- O host registra cada quadro em JSONL: timestamp, direção, tipo, `request_id`, tamanho, hex e RTT.

## 8. Limites (versão 1)

| Item | Valor |
|---|---|
| Payload máximo | 512 bytes (PING: 511, por causa do byte de status na resposta) |
| Buffer RX do UART no dispositivo | 4 096 bytes |
| Requisições simultâneas | o dispositivo processa em ordem. O cliente pode manter até 4 quadros pendentes no teste de vazão (§9) |

## 9. Vazão

Os resultados medidos estão em `docs/PHASE1_REPORT.md`. Aumentar o baud rate só será proposto se as medições mostrarem necessidade e se o teste de estabilidade passar com a nova taxa.
