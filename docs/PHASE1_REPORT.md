# TinyML-Verify — Relatório da Fase 1 (protocolo serial)

**Data:** 2026-11-27
**Escopo:** protocolo serial binário v1 com `PING`, `GET_INFO`, `GET_STATUS`, `EVT_BOOT` e `ERROR`, testado no ESP32 real.
**Fora do escopo (não implementado):** aquisição AD8232, inferência TFLite Micro, OOD e CEGIS. Os tipos reservados para essas funções respondem `ERR_UNSUPPORTED` sem executar nada.
**Status:** __STATUS__

## 1. Hardware verificado

Identificação feita no ambiente, sem presumir nada:

| Item | Valor | Fonte |
|---|---|---|
| Conversor USB-serial | **WCH CH340**, VID:PID `1A86:7523`, driver `wch.cn` | `Get-PnpDevice`, `pio device list` |
| Porta | **COM5** | idem |
| Chip | **ESP32-D0WD-V3, revisão v3.1**, 2 núcleos, 240 MHz, cristal de 40 MHz | `esptool flash-id` (leitura) |
| Flash | 4 MB | idem |
| MAC | `a0:dd:6c:03:cd:00` | esptool **e** `GET_INFO` (coincidem) |

Observação: a equipe informou módulo **WROOM-32D**, e o chip lido é **D0WD-V3**, que é o típico do WROOM-32E. Fica registrado sem conclusão; vale conferir a marcação física do módulo. Não há impacto na Fase 1.

## 2. Arquivos criados e modificados

Nenhum arquivo de `artefatos/` foi modificado: o hash de todos os 116 confere com `docs/audit/audit_data.json`. O firmware original `artefatos/ad8232-test` continua intacto como baseline.

| Arquivo | Função |
|---|---|
| `docs/PROTOCOL.md` | Especificação do protocolo v1: quadro, tipos, status, timeouts, quadros incompletos, integridade |
| `docs/DECISIONS.md` | Registro das decisões aprovadas (D-11, D-12, D-13, D-18, D-20, D-24, baud) e limitações do dataset |
| `docs/PHASE1_REPORT.md` | Este relatório |
| `firmware/common/tvproto/src/tvproto.{h,c}` | Biblioteca C pura: CRC-16/CCITT-FALSE, codificador, parser incremental com timeout entre bytes |
| `firmware/common/tvproto/test/` | Testes nativos (gcc + ASan/UBSan), `vectors.txt` (vetores compartilhados com o Python), `run_tests.sh` |
| `firmware/hil_node/` | Firmware Arduino/PlatformIO da Fase 1 (`platformio.ini` com plataforma fixada, `src/main.cpp`, `scripts/build_id.py`) |
| `host/tinyml_verify/{protocol,client,cli}.py` | Protocolo, cliente serial (correlação, timeout, retransmissão) e CLI `tv-hil` com a suíte HIL |
| `host/tests/` | Testes unitários (pytest) |
| `host/scripts/gen_vectors.py` | Geração dos vetores de referência |
| `runs/phase1/<run_id>/` | Evidências da execução em hardware (`results.json`, `frames.jsonl`) |
| `.gitignore`, `.gitattributes` | `artefatos/` versionado byte a byte; `.sh` e vetores sempre com LF |

Commits: `5e44d7f` (baseline), `b1a7f95` (implementação da Fase 1; é o código gravado no ESP32, `build_id = b1a7f953`) e o commit deste relatório.

## 3. Decisões técnicas

- **Biblioteca única em C** (`tvproto`), sem dependência de Arduino. O mesmo código roda no ESP32 e nos testes nativos, e os vetores de referência garantem que C e Python codificam de forma idêntica. A âncora independente é o valor de verificação padrão do CRC (`"123456789"` → `0x29B1`).
- **CRC inválido não gera resposta.** Com o CRC inválido, `request_id` e `type` não são confiáveis. O host trata o caso como timeout e retransmite.
- **Deduplicação no dispositivo** por `(request_id, type, crc)`, preparada para que retransmissões de `INFER_INT8` (Fase 2) não causem inferência duplicada (RF-08).
- **UART exclusiva do protocolo**: o firmware é compilado com `CORE_DEBUG_LEVEL=0` e não imprime texto. As mensagens da ROM no boot são descartadas pelo parser (304 bytes medidos).
- **Sem reset ao abrir a porta**: o cliente abre com DTR e RTS desativados. O reset só acontece de forma explícita (`--reset`, pulso em RTS), seguido de `EVT_BOOT` (RF-01).
- **Buffer RX do UART de 4 096 bytes** no firmware, o que permite manter até 4 quadros máximos pendentes.
- `build_id` = hash git do código, injetado no build. O sufixo `-dirty` indica alterações não commitadas.

## 4. Testes e resultados

### 4.1 Offline

| Suíte | Comando | Resultado |
|---|---|---|
| C nativa (gcc 15.2, `-Wall -Wextra -Werror`, ASan + UBSan) | `bash firmware/common/tvproto/test/run_tests.sh` (WSL) | **46/46**: 9 vetores, caminhos de erro, wrap de `millis()`, fuzz com 20 000 iterações |
| Python | `.venv\Scripts\python.exe -m pytest host` | **25/25**: vetores, troca de **cada bit** de um quadro (100% rejeitado), lixo, `len>max`, timeout, decodificadores, cliente com dispositivo simulado (retransmissão sem reexecução, timeout, respostas atrasadas, `EVT_BOOT`) |

Resultado do fuzz em C:
- **0 aceitações indevidas** em todos os cenários.
- Com a espera de timeout que o host faz antes de retransmitir: 0 quadros válidos perdidos.
- Sem essa espera (caso patológico): 137 de 15 977 quadros válidos são "engolidos" quando um bit trocado aumenta `payload_len`. Isso é inerente a um cabeçalho que só é autenticado ao fim do quadro, já está documentado em `PROTOCOL.md` §4 e é resolvido pelo timeout entre bytes somado à retransmissão.

### 4.2 Hardware real (ESP32, COM5, 115 200 baud)

Comando: `.venv\Scripts\tv-hil.exe --reset suite --stability-s 300`
Evidências: `runs/phase1/__RUN_ID__/results.json` (resultados) e `frames.jsonl` (todos os quadros trocados).

__HIL_TABLE__

## 5. Vazão a 115 200 baud

Capacidade teórica (8N1): 115 200 / 10 = **11 520 B/s por sentido**.

### 5.1 Ida e volta sem pipeline (uma requisição por vez)

__RTT_TABLE__

Há uma latência fixa de ~20 ms por troca mesmo com payload vazio, enquanto o tempo teórico na linha seria 1,8 ms. Essa latência vem do caminho USB/CH340/driver do Windows, não da UART. Também se observa um salto entre 128 e 187 B que não acompanha o tempo de linha. Ele é atribuído, por hipótese ainda não verificada, ao agrupamento de pacotes USB no driver do CH340. Esse ponto pode ser investigado se a latência de uma única troca virar requisito (por exemplo, na latência total de `INFER_INT8`).

### 5.2 Vazão sustentada (pipeline, 4 requisições em voo)

__TP_TABLE__

### 5.3 Leitura para as próximas fases

Sobre o ponto levantado pela equipe, a taxa de aquisição não determina sozinha o volume transmitido. Projeções a partir das medidas acima, que **não são alegações** e devem ser confirmadas com o protocolo de aquisição real na Fase 3:

- **Inferência (Fase 2):** uma requisição `INFER_INT8` tem 197 B e a resposta é pequena. A medida com 187 B em ida e volta (eco completo) ficou em ~55 ms. A transmissão não é gargalo para inferência por vetor.
- **Aquisição a 360 Hz:** se cada amostra bruta ocupar 2 bytes (ADC de 12 bits em u16), são 720 B/s de dados. Em blocos de 36 amostras (100 ms), cada quadro teria 72 B de payload + 10 B de overhead (+ metadados do bloco), ou seja, ~0,9 kB/s, cerca de **8% da capacidade** em um sentido. A medição com payload de 72 B mostrou que o link sustenta essa taxa de quadros com folga.
- **Conclusão para o Gate 1:** __BAUD_CONCLUSION__

## 6. Requisitos atendidos nesta fase

| Requisito | Estado | Evidência |
|---|---|---|
| RF-01 inicialização / versão | atendido para o protocolo | T01 (`EVT_BOOT`), T02 (`GET_INFO`: versões do firmware e do protocolo, `build_id`) |
| RF-07 protocolo robusto | atendido | T05a–k; testes offline (cada bit trocado é rejeitado; fuzz) |
| RF-08 cliente Python (parte serial) | atendido para PING/INFO/STATUS | correlação por `request_id`, retransmissão com o mesmo id e deduplicação (T05j, `test_client.py`) |
| RNF build reproduzível | parcial | plataforma fixada (`espressif32@8.0.0`) e `build_id`. Falta registrar o hash do binário por build (proposto para a Fase 2) |
| RNF logs estruturados | atendido para a serial | `frames.jsonl` |
| RNF sem texto na UART do protocolo | atendido | `CORE_DEBUG_LEVEL=0`; parser ignora a ROM |

## 7. Pendências e riscos

- **D-13:** a análise de migração Arduino → ESP-IDF será apresentada **antes** de qualquer mudança na Fase 2, como solicitado.
- A diferença entre o módulo informado (WROOM-32D) e o chip lido (D0WD-V3) segue pendente de conferência física.
- A latência USB do CH340 (~20 ms por troca) entrará na medida de latência de ponta a ponta. Para medir só a inferência, o firmware reportará `latency_us` medido no próprio dispositivo (RF-06).
- O teste de estabilidade cobriu 5 minutos. Uma execução longa (por exemplo, 1 h) pode ser feita a pedido, com o mesmo comando e `--stability-s 3600`.

## 8. Gate 1

**Critério da especificação:** "testes de protocolo passam em hardware real".
__GATE__

Aguardando aprovação para iniciar a Fase 2.
