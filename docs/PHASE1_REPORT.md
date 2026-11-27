# TinyML-Verify — Relatório da Fase 1 (protocolo serial)

**Data:** 2026-11-27
**Escopo:** protocolo serial binário v1 com `PING`, `GET_INFO`, `GET_STATUS`, `EVT_BOOT` e `ERROR`, testado no ESP32 real.
**Fora do escopo (não implementado):** aquisição AD8232, inferência TFLite Micro, OOD e CEGIS. Os tipos reservados para essas funções respondem `ERR_UNSUPPORTED` sem executar nada.
**Status:** **todos os testes passaram em hardware real (18/18).** Gate 1 aguardando aprovação.

## 1. Hardware verificado

Identificação feita no ambiente, sem presumir nada:

| Item | Valor | Fonte |
|---|---|---|
| Conversor USB-serial | **WCH CH340**, VID:PID `1A86:7523`, driver `wch.cn` | `Get-PnpDevice`, `pio device list` |
| Porta | **COM5** | idem |
| Chip | **ESP32-D0WD-V3, revisão v3.1**, 2 núcleos, 240 MHz, cristal de 40 MHz | `esptool flash-id` (leitura) |
| Flash | 4 MB | idem |
| MAC | `a0:dd:6c:03:cd:00` | esptool **e** `GET_INFO` (coincidem) |

**Modelo comercial do módulo:** ESP32-WROOM-32D, confirmado fisicamente pela equipe. O chip lido pelo esptool (D0WD-V3, v3.1) fica registrado à parte. A divergência entre os dois **não está esclarecida** e é tratada em `docs/DECISIONS.md` ("Divergência de identificação do hardware"). Não há impacto na Fase 1.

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
| `runs/phase1/<run_id>/` | Evidências das execuções em hardware (`results.json`, `frames.jsonl.gz`, `console.txt`) |
| `.gitignore`, `.gitattributes` | `artefatos/` versionado byte a byte; `.sh` e vetores sempre com LF |

Commits:
- `5e44d7f`: baseline;
- `b1a7f95`: implementação da Fase 1. É o código gravado no ESP32 (`build_id = b1a7f953`);
- correção do host (timeout entre bytes, §4.3), em commit separado e sem mudança no firmware;
- este relatório, no commit final da fase.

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
| Python | `.venv\Scripts\python.exe -m pytest host` | **26/26**: vetores, troca de **cada bit** de um quadro (100% rejeitado), lixo, `len>max`, timeout, decodificadores, cliente com dispositivo simulado (retransmissão sem reexecução, timeout, respostas atrasadas, `EVT_BOOT`) e regressão da pausa de leitura do host (§4.3) |

Resultado do fuzz em C:
- **0 aceitações indevidas** em todos os cenários.
- Com a espera de timeout que o host faz antes de retransmitir: 0 quadros válidos perdidos.
- Sem essa espera (caso patológico): 137 de 15 977 quadros válidos são "engolidos" quando um bit trocado aumenta `payload_len`. Isso é inerente a um cabeçalho que só é autenticado ao fim do quadro, já está documentado em `PROTOCOL.md` §4 e é resolvido pelo timeout entre bytes somado à retransmissão.

### 4.2 Hardware real (ESP32, COM5, 115 200 baud)

Comando: `.venv\Scripts\tv-hil.exe --reset suite --stability-s 300`
Execução aprovada: **`runs/phase1/20261127-020827/`**, de 06:08:27 a 06:14:36 UTC. Contém `results.json`, `console.txt` e `frames.jsonl.gz`, este com todos os quadros trocados: 5 435 escritas do host e 10 525 quadros recebidos.

| ID | Teste | Resultado | Evidência |
|---|---|---|---|
| T01 | Reset por RTS → `EVT_BOOT` | PASS | `{protocol 1, fw 0.1.0, reset_reason 1, build b1a7f953}`; 304 bytes da ROM ignorados |
| T02 | `GET_INFO` | PASS | fw 0.1.0, protocolo 1, capacidades PING/GET_INFO/GET_STATUS, chip v3.1, 240 MHz, 4 MB, MAC `a0:dd:6c:03:cd:00` (igual ao esptool), `model_id` vazio |
| T03 | `GET_STATUS` | PASS | 62 bytes decodificados; heap livre 324 980 B |
| T04 | PING com eco, 50× em cada tamanho (0, 1, 16, 64, 128, 187, 256, 511 B) | PASS | 400/400 ecos idênticos, todos na 1ª tentativa |
| T05a | CRC inválido | PASS | sem resposta; Δ`rx_crc_errors` = 1 |
| T05b | Quadro truncado + 300 ms | PASS | sem resposta; Δ`rx_timeouts` = 1 |
| T05c | `payload_len` = 513 | PASS | sem resposta; Δ`rx_len_errors` = 1 |
| T05d | Versão 2 | PASS | `ERROR/ERR_VERSION`; Δ`rx_version_errors` = 1 |
| T05e | Tipo 0x55 | PASS | `ERROR/ERR_UNKNOWN_TYPE`; Δ`rx_unknown_type` = 1 |
| T05f | `GET_INFO` com payload | PASS | `ERROR/ERR_BAD_PAYLOAD` |
| T05g | PING com 512 B | PASS | `ERROR/ERR_BAD_PAYLOAD` |
| T05h | `INFER_INT8` (reservado) | PASS | `ERROR/ERR_UNSUPPORTED`; nenhuma ação |
| T05i | 11 bytes de lixo + PING | PASS | ressincronizou; Δ`rx_garbage_bytes` = 11 |
| T05j | Mesmo quadro enviado 2× | PASS | 2 respostas idênticas; Δ`rx_duplicates` = 1 (sem reexecução) |
| T05k | 2 quadros numa única escrita | PASS | 2 respostas |
| T05z | PING depois das injeções | PASS | 1ª tentativa |
| T06 | Vazão com pipeline (§5.2) | PASS | 0 perdas, 0 ecos divergentes |
| T07 | Estabilidade: PING com tamanho aleatório (0–511 B) por 300 s | PASS | **4 996 trocas, 0 falhas, 0 retransmissões**; Δ de todos os contadores de erro = 0; RTT mediano 60,8 ms, máximo 133,8 ms; menor heap livre 297 244 B |

**Contadores finais do dispositivo** (`GET_STATUS` no fim da execução, uptime de 369,5 s):
- erros: `rx_crc_errors = 1`, `rx_len_errors = 1`, `rx_timeouts = 1`, `rx_version_errors = 1`, `rx_unknown_type = 1`, `rx_bad_payload = 2`, `rx_duplicates = 1`, `rx_garbage_bytes = 11`. São **exatamente** as falhas injetadas em T05, sem nenhum erro espúrio;
- tráfego: 10 524 quadros válidos recebidos e enviados, ~1,79 MB recebidos e ~1,80 MB enviados.

Parser do host ao fim: 10 525 quadros, 0 erros de CRC, 0 timeouts, 304 bytes de lixo (a ROM no boot). Há 1 quadro a mais no host do que o `tx_frames = 10 524` do dispositivo. Ele é a própria resposta do `GET_STATUS` final: o dispositivo monta o instantâneo dos contadores antes de enviá-la.

### 4.3 Falha encontrada e corrigida durante a fase

A primeira execução completa (`runs/phase1/20261127-020107/`, mantida como evidência) ficou em **17/18**: o T07 reprovou com **1 retransmissão em 4 985 trocas** (0 falhas).

Diagnóstico pelo log de quadros e pelos contadores:
- o dispositivo **não** registrou erro: 0 CRC, 0 timeout e 1 duplicata, ou seja, recebeu a retransmissão e reenviou a resposta guardada;
- o **parser do host** registrou 1 timeout entre bytes;
- o host aplicava o mesmo limite de 100 ms do firmware, mas mede o tempo de **leitura** do buffer do sistema operacional, não o de chegada do byte. Uma pausa de agendamento do Windows acima de 100 ms bastou para descartar uma resposta íntegra.

Correção: o host passou a usar um timeout próprio de 500 ms (`HOST_INTERBYTE_TIMEOUT_S`), documentado em `PROTOCOL.md` §4 e coberto por teste de regressão. O firmware não mudou.

A falha **demonstrou na prática** o caminho de recuperação projetado: timeout, retransmissão com o mesmo `request_id` e deduplicação no dispositivo, sem reexecução. A reexecução completa passou 18/18. Uma limitação: 300 s sem retransmissão não provam que o evento não volte a ocorrer. Um teste longo (por exemplo, 1 h) daria mais confiança.

## 5. Vazão a 115 200 baud

Capacidade teórica (8N1): 115 200 / 10 = **11 520 B/s por sentido**.

### 5.1 Ida e volta sem pipeline (uma requisição por vez)

| Payload (B) | RTT mediana (ms) | RTT p99 (ms) | Tempo teórico na linha, ida + volta (ms) |
|---|---|---|---|
| 0 | 20,87 | 21,47 | 1,82 |
| 1 | 20,79 | 21,30 | 2,00 |
| 16 | 20,68 | 21,74 | 4,60 |
| 64 | 23,62 | 24,23 | 12,93 |
| 128 | 29,43 | 30,18 | 24,05 |
| 187 | 55,77 | 56,80 | 34,29 |
| 256 | 61,00 | 62,27 | 46,27 |
| 511 | 103,70 | 104,75 | 90,54 |

Há uma latência fixa de ~20 ms por troca mesmo com payload vazio, enquanto o tempo teórico na linha seria 1,8 ms. Essa latência vem do caminho USB/CH340/driver do Windows, não da UART. Também se observa um salto entre 128 e 187 B que não acompanha o tempo de linha. Ele é atribuído, por hipótese ainda não verificada, ao agrupamento de pacotes USB no driver do CH340. Esse ponto pode ser investigado se a latência de uma única troca virar requisito (por exemplo, na latência total de `INFER_INT8`).

### 5.2 Vazão sustentada (pipeline, 4 requisições em voo)

| Payload (B) | Quadros/s | Recebido no host (B/s) | Utilização do link (sentido D→H) | Perdas | Ecos divergentes |
|---|---|---|---|---|---|
| 511 | 18,8 | 9 808 | 85,1% | 0 | 0 |
| 187 | 53,6 | 10 612 | 92,1% | 0 | 0 |
| 72 | 126,0 | 10 462 | 90,8% | 0 | 0 |
| 16 | 309,5 | 8 357 | 72,5% | 0 | 0 |

Com quadros pequenos, a utilização cai porque o overhead de 10 bytes por quadro e o processamento por quadro passam a pesar. Com quadros a partir de ~72 B, o link chega a ~90% da capacidade teórica.

### 5.3 Leitura para as próximas fases

Sobre o ponto levantado pela equipe, a taxa de aquisição não determina sozinha o volume transmitido. Projeções a partir das medidas acima, que **não são alegações** e devem ser confirmadas com o protocolo de aquisição real na Fase 3:

- **Inferência (Fase 2):** uma requisição `INFER_INT8` tem 197 B e a resposta é pequena. A medida com 187 B em ida e volta (eco completo) ficou em ~55 ms. A transmissão não é gargalo para inferência por vetor.
- **Aquisição a 360 Hz:** se cada amostra bruta ocupar 2 bytes (ADC de 12 bits em u16), são 720 B/s de dados. Em blocos de 36 amostras (100 ms), cada quadro teria 72 B de payload + 10 B de overhead (+ metadados do bloco), ou seja, ~0,9 kB/s, cerca de **8% da capacidade** em um sentido. A medição com payload de 72 B mostrou que o link sustenta essa taxa de quadros com folga.
- **Conclusão para o Gate 1:** as medições **não justificam aumentar o baud rate** nesta fase. Os 115 200 baud sustentaram ~10,5 kB/s úteis por sentido, sem perdas e sem erros em 5 min de estabilidade. A reavaliação fica para a Fase 3, com o formato real dos blocos de aquisição e medição da taxa efetiva.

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

**Situação:** atendido.
- 18/18 testes no ESP32 real (`runs/phase1/20261127-020827/`);
- 46/46 testes nativos em C;
- 26/26 testes Python;
- ida e volta validada com `request_id` e CRC: PING, INFO, STATUS, `EVT_BOOT` e todos os caminhos de erro;
- `artefatos/` intacto, com os hashes conferidos.

**Gate 1 aprovado pela equipe em 2026-11-27.**

## 9. Verificações pós-aprovação (2026-11-27)

**Integridade dos artefatos originais.**
- Os 116 arquivos de `artefatos/` conferem com os hashes de `docs/audit/audit_data.json`: 0 divergentes, 0 faltando, 0 extras.
- `git diff 5e44d7f HEAD -- artefatos` tem 0 linhas.

**Correspondência das evidências com a execução aprovada.** O script `docs/audit/verify_phase1_evidence.py` (somente leitura) deu **CONSISTENTE**:
- `results.json`: 18/18. O `build_id` do `EVT_BOOT` é igual ao do `GET_INFO`: `b1a7f953`, que corresponde ao commit `b1a7f953490f2bc7821686d06290bad4c6414d0f`.
- O diretório `firmware/` não mudou entre `b1a7f95` e `HEAD` (diff vazio). O binário testado é, portanto, o do código commitado.
- `frames.jsonl.gz` tem 10 525 quadros recebidos, igual a `host_parser_stats.frames_ok`.
- Os IDs de teste e o resumo em `console.txt` (18/18) coincidem com `results.json`.
- Todos os números citados neste relatório (RTT de 8 tamanhos, utilização de 4 tamanhos, trocas do T07, id da execução) aparecem idênticos em `results.json`.

SHA-256 das evidências da execução aprovada (`runs/phase1/20261127-020827/`):

| Arquivo | SHA-256 |
|---|---|
| `results.json` | `c3c75052c7cd581920a7d7f535830a0475e782c147fe3b2c99a891d57027f1ec` |
| `frames.jsonl.gz` | `38c17e6c89364b24a2902c731a6ee7e92d6f704f7f842ced6dcb6205f2ef040c` |
| `console.txt` | `3a9496036eaab5680074e1a70a017b1961ab93714f7891c04486d67958a14dff` |

A execução com falha (`runs/phase1/20261127-020107/`, 17/18) é mantida apenas como evidência do defeito do host descrito em §4.3. Ela **não** é a execução aprovada.

**Ambiente da CLI:** Windows nativo, com o venv do projeto (Python 3.13.18, pyserial 3.5) e o driver CH340 `wch.cn` 3.9.2024.9 na COM5. Detalhes em `docs/ENVIRONMENT.md`, seção "Execução HIL".
