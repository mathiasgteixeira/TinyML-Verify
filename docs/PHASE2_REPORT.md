# TinyML-Verify — Relatório da Fase 2 (Gate 2: inferência INT8 no ESP32)

**Data:** 2026-11-27
**Status:** **Gate 2 NÃO aprovado pelo critério de igualdade bit a bit.** Houve 24 divergências em 2 608 vetores. A origem foi investigada e identificada (§5): diferença no **modo de arredondamento da requantização** das camadas `FULLY_CONNECTED` entre o TFLite Python e o kernel ESP-NN do ESP32. Os demais critérios foram atendidos. **Uma decisão da equipe é necessária (§9).** Nenhuma tolerância foi aplicada.

## 1. Resumo

| Critério (pedido da equipe) | Resultado |
|---|---|
| 1. ESP32 recebe exatamente os mesmos 187 int8 da referência | **Atendido**: CRC-32 calculado no ESP32 igual ao do host em **3 808/3 808** inferências |
| 2. Modelo embarcado idêntico ao `.tflite`, com SHA-256 registrado | **Atendido**: array C byte a byte igual ao arquivo; SHA-256 recalculado no boot pelo ESP32 = `a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be`; inferência só habilitada se coincidir |
| 3. Metadados reais de quantização | **Atendido**: tipo, dimensões, bits do `scale` (float32) e zero-point lidos do tensor em execução e **idênticos** aos do Interpreter Python |
| 4. Comparação sobre o INT8 bruto | Feita antes de qualquer desquantização |
| 5. Igualdade bit a bit | **NÃO atendido**: `xtest` 591/600, `edge` 8/8, `random` 1 985/2 000 |
| 6. Investigar antes de propor tolerância | **Feito** (§5): mecanismo identificado e reproduzido por emulação em 2 608/2 608 vetores |
| 7. Latência, memória e limitações à parte | §6, §7, §8 |

## 2. Arquivos e commits

| Commit | Etapa | Conteúdo |
|---|---|---|
| tag `fase1-gate1` → `88fce3a` | — | Estado final aprovado da Fase 1. A escolha do commit está justificada no histórico: o código não muda depois dele, e ele contém a execução 18/18 e o relatório aprovado |
| `4c1d6b6` | E1 | `tvproto`: `TV_T_GET_MODEL_INFO`, `TV_ERR_MODEL`, `TV_CAP_MODEL_INFO`, `tv_crc32` (aditivos); `PROTOCOL.md` §3.4 |
| `8a1f99f` | E2 | `host/scripts/embed_model.py`, `make_gate2_data.py`, `host/tinyml_verify/reference.py`; `firmware/hil_infer/src/model_data.{h,cc}`; `tests/gate2/` (vetores, referência e manifest congelados) |
| `6140c5f` | E3 | `firmware/hil_infer/` (TFLM do core, SHA-256 no boot, `DebugLog` em RAM, `GET_MODEL_INFO`; inferência desligada); `host/scripts/check_linkmap.py` |
| `dfb7484` | E4 | `INFER_INT8` habilitado; arena de 4 096 B; `host/tinyml_verify/gate2.py`; CLI `tv-hil gate2` e `model-info`; suíte da Fase 1 ciente de capacidades. **Firmware gravado e testado** (`build_id = dfb7484e`, sem `-dirty`) |
| (commit deste relatório) | E5 | `runs/gate2/20261127-030240/` (evidências), `host/scripts/investigate_gate2.py`, `host/scripts/verify_gate2_evidence.py`, este relatório, `DECISIONS.md`, `PROTOCOL.md` |

**Preservação:**
- `firmware/hil_node/`: `git diff fase1-gate1 HEAD -- firmware/hil_node` está vazio.
- `artefatos/`: 116/116 hashes conferem.
- Nenhum `git push` foi feito; não há remoto configurado.

## 3. Mudança em relação ao plano aprovado

**`GET_STATUS` não foi estendido.** O plano (§6) previa acrescentar `infer_count` e `infer_errors` ao fim do `GET_STATUS`. Na implementação, verifiquei que o decodificador do cliente da Fase 1 exige **exatamente 62 bytes**, então a extensão quebraria esse cliente. Atendendo à condição de compatibilidade, os contadores foram para o `GET_MODEL_INFO`, que é novo, e o `GET_STATUS` continua idêntico. Nenhuma outra mudança de projeto.

## 4. Testes e resultados

### 4.1 Offline e build

| ID | Teste | Resultado |
|---|---|---|
| O1 | `tv_crc32` (C: âncora `0xCBF43926` e encadeamento; Python: `zlib`) | C **50/50**; Python incluído nos 35/35 |
| O2 | `INFER_INT8` e `GET_MODEL_INFO` no dispositivo simulado (tamanhos inválidos sem execução; retransmissão sem reexecução) | **35/35** testes Python |
| O3 | Array C × `.tflite` | 11 328 = 11 328 bytes; SHA-256 do array = do arquivo = da auditoria |
| O4 | Determinismo dos dados congelados | duas gerações **byte a byte idênticas** (7 arquivos) |
| O5 | Testes da Fase 1 | C e Python passam |
| B1 | Build `hil_infer` | sem avisos |
| B2 | `hil_node` recompilado após os acréscimos na `tvproto` | **tamanhos idênticos em todas as seções** (`tv_crc32` removido pelo linker) |
| B3 | Mapa de ligação | `debug_log.cc.obj` **não ligado**; `.text.DebugLog`/`.text.DebugVsnprintf` vêm de `src/tv_debug_log.cpp.o`; `nm`: `DebugLog` em `0x400d22b8` → `tv_debug_log.cpp:33`. Do ESP-NN, só `esp_nn_fully_connected_ansi.c.obj` foi ligado (o `softmax_opt`, que usa `printf`, ficou de fora) |

### 4.2 Hardware (ESP32 na COM5, execução `runs/gate2/20261127-030240/`)

| ID | Teste | Resultado | Evidência |
|---|---|---|---|
| G01 | Boot, `GET_INFO`, identidade do modelo | **PASS** | fw 0.2.0, build `dfb7484e`; capacidades + `INFER_INT8`, `GET_MODEL_INFO`; `model_id` = SHA-256 do arquivo |
| G02 | Metadados × Interpreter | **PASS** | entrada int8 `[1,187,1]`, scale `0x3cfcfcfd` (0,030882353), zp −128; saída int8 `[1,1]`, scale `0x3b800000` (1/256), zp −128 — todos idênticos; `model_state = READY`, esquema 3, 8 operadores |
| G03 | Equivalência — `xtest` (600 janelas reais quantizadas) | **FAIL** | 591/600 iguais; 9 divergentes; CRC 600/600; erros 0 |
| G04a | Equivalência — `edge` (8 sintéticos, não-ECG) | **PASS** | 8/8 |
| G04b | Equivalência — `random` (2 000 sintéticos, não-ECG) | **FAIL** | 1 985/2 000; 15 divergentes; CRC 2 000/2 000 |
| G05 | Determinismo | **PASS** | 2ª passada e passada após reset **idênticas** à 1ª (inclusive nas 9 divergências) |
| G06 | `INFER` inválido e retransmissão | **PASS** | 0, 186 e 188 bytes → `ERR_BAD_PAYLOAD`, `infer_count` inalterado (2 608 → 2 608); quadro duplicado → 2 respostas idênticas, `infer_count` +1 só (2 608 → 2 609), `rx_duplicates` +1 |
| G07 | UART limpa | **PASS** | **0 bytes** fora do protocolo após os boots (os únicos 608 bytes estranhos são 2 × 304 da ROM, nos 2 resets); `DebugLog` 4 chamadas no boot (autoteste) e 4 no fim; 0 resets inesperados |
| G08 | Medições registradas | **PASS** | §6 e §7 |
| G09 | Regressão: suíte da Fase 1 (host atual) no `hil_infer` | **PASS 18/18** | `g09_phase1_suite/20261127-030700/`, estabilidade de 300 s: 4 995 trocas, 0 falhas, 0 retransmissões |
| G10 | Compatibilidade: cliente **da tag `fase1-gate1`, sem modificação** × firmware novo | **16/18, ver abaixo** | `g10_phase1_client_compat/20261127-031322/` |

**G10.** As 16 verificações de protocolo passaram:
- `decode_info` do cliente antigo decodificou integralmente o `GET_INFO` novo: bits de capacidade 47; o bit 5, desconhecido para ele, foi ignorado; `model_id` de 64 caracteres;
- `decode_status` (exige 62 B) funciona;
- tipo desconhecido 0x55 continua dando `ERR_UNKNOWN_TYPE`;
- erros de CRC, tamanho, timeout e versão funcionam, bem como deduplicação, vazão e estabilidade.

As 2 reprovações são **expectativas do teste antigo**, não incompatibilidade de formato:
- **T02:** o teste antigo exigia que as capacidades fossem **exatamente** {PING, GET_INFO, GET_STATUS}.
- **T05h:** o teste antigo usava `INFER_INT8` como exemplo de tipo "reservado". **Mudança semântica a registrar:** um cliente antigo que envie `0x10` com 187 bytes **agora recebe uma inferência** (resposta `0x90`). Isso está de acordo com o protocolo, que reservava o tipo justamente para a Fase 2, e está documentado em `PROTOCOL.md`.

**Conclusão de compatibilidade:** a extensão é compatível no formato com o cliente da Fase 1. Não é preciso versionar o protocolo.

## 5. Comparação numérica e investigação das divergências

### 5.1 Divergências (1ª passada)

| Grupo | n | Iguais | Divergentes | ESP32 − referência (LSB) |
|---|---|---|---|---|
| `xtest` (reais) | 600 | 591 | 9 (1,5%) | −3 (2), −2 (2), +2 (2), +3 (3) |
| `edge` (sintéticos) | 8 | 8 | 0 | — |
| `random` (sintéticos) | 2 000 | 1 985 | 15 (0,75%) | entre −3 e +2 |
| **Total** | 2 608 | 2 584 | 24 | distribuição: −3 (3), −2 (4), −1 (3), +1 (5), +2 (6), +3 (3) |

As diferenças são de ±1 a ±3 LSB da saída (resolução 1/256). São maiores perto do centro da sigmoide e de 1 LSB nas caudas. O detalhe por vetor está em `comparison.csv` e `investigation.json`.

### 5.2 Mecanismo identificado

`host/scripts/investigate_gate2.py` emula **bit a bit** as 3 camadas `FULLY_CONNECTED` int8 por canal, com duas variantes da `MultiplyByQuantizedMultiplier`:
- **dupla:** `SaturatingRoundingDoublingHighMul` + `RoundingDivideByPOT` (gemmlowp, que é o que o ESP-NN usa);
- **simples:** `(acc·M + 2^(n−1)) >> n`, a `TFLITE_SINGLE_ROUNDING`.

A emulação é comparada com:
- os **tensores intermediários reais** da referência Python (`BUILTIN_REF`, `experimental_preserve_all_tensors`);
- as **saídas do ESP32**, aplicando a LOGISTIC observada na própria referência. A LOGISTIC é uma função de um único int8, e a tabela dela, extraída da referência, é consistente e cobre os 2 608 casos.

| Verificação (2 608 vetores) | Arredondamento simples | Arredondamento duplo |
|---|---|---|
| FC1 × referência Python | **0** vetores diferentes | 20 |
| FC2 × referência Python | **0** | 101 |
| FC3 (pré-sigmoide) × referência Python | **0** | 37 (sempre ±1 LSB) |
| Saída do ESP32 × LOGISTIC_ref(FC3 emulado) | 24 diferentes | **0** (2 608/2 608 iguais) |

**Conclusões:**
1. O TFLite Python 2.22.0rc0 (`BUILTIN_REF`) requantiza as FC com **arredondamento simples**.
2. O ESP32 (TFLM 1.4.0 + ESP-NN ANSI, que é o kernel de FC efetivamente ligado, §4.1 B3) se comporta como **arredondamento duplo**, seguido de uma LOGISTIC **idêntica** à da referência nos casos observados.
3. A diferença nasce na requantização (no máximo 1 LSB por camada, propagando até o pré-sigmoide). A inclinação da sigmoide (≈ 2,7 LSB de saída por LSB do pré-sigmoide no centro) amplia isso para até ±3 LSB na saída.
4. Não há indício de erro de transporte, de modelo, de metadados ou de não determinismo.

**Limite desta conclusão:** o comportamento do ESP32 é **inferido**. A emulação de arredondamento duplo reproduz 2 608/2 608 saídas, mas os tensores intermediários **do ESP32** não foram observados diretamente. Isso exigiria um comando de diagnóstico, previsto no plano (§7) apenas mediante aprovação.

## 6. Desempenho (ESP32 a 240 MHz)

**Latência de inferência:** só `Invoke()`, medida no dispositivo por `esp_timer` e pelo contador de ciclos. A série é *stop-and-wait*: nenhum byte chega pela UART durante o `Invoke()`, porque o host espera a resposta antes de enviar o próximo vetor.

| Série | n | mín (µs) | mediana (µs) | p99 (µs) | máx (µs) | média (µs) | mediana (ciclos) |
|---|---|---|---|---|---|---|---|
| `xtest` (1ª passada) | 600 | 1 098 | 1 114 | 1 122 | 2 139* | 1 110,9 | 267 452 |
| `edge` | 8 | 1 099 | 1 109 | 1 119 | 1 119 | 1 109,1 | 266 303 |
| `random` | 2 000 | 1 098 | 1 110 | 1 121 | 1 122 | 1 108,9 | 266 482 |
| `xtest` (2ª passada) | 600 | 1 101 | 1 110 | 1 117 | 1 309 | 1 109,4 | 266 487 |
| `xtest` (após reset) | 600 | 1 086 | 1 106 | 1 113 | 2 019* | 1 100,7 | 265 544 |

\* **1ª inferência após o boot:** 2 139 µs (513 412 ciclos) e, após o reset, 2 019 µs (484 646 ciclos). É cerca de 2× o regime, o que é compatível com o cache da flash ainda frio. Essa explicação é uma hipótese, não foi medida.

- **Latência de ponta a ponta** (host, RTT de `INFER_INT8`, incluindo USB/CH340 e serial): mediana de ~34,8 ms, p99 de ~35,9 ms. **Isso não é tempo de inferência.** A inferência é ~3% do RTT.
- **Correção de uma estimativa anterior:** a `PHASE2_MIGRATION_ANALYSIS.md` estimou "dezenas a poucas centenas de µs". O valor medido (~1,1 ms, ~266 mil ciclos para 6 512 MACs, ou seja, ~41 ciclos/MAC) é **maior**. Ele inclui a sobrecarga do interpretador para 8 operadores (3 deles de forma), a FC ANSI do ESP-NN sem otimização para o ESP32 clássico, e a execução a partir da flash. A estimativa estava errada. A conclusão daquela análise (latência dominada pela serial) continua válida.

## 7. Memória (distinções pedidas)

| Categoria | Valor | Como foi obtido |
|---|---|---|
| **Memória estática do firmware: RAM** | `.dram0.data` 16 897 B + `.dram0.bss` 12 592 B = **29 489 B** (PlatformIO: 29 492 B, 9,0% de 327 680) | `xtensa-esp32-elf-size -A` |
| … diferença para o `hil_node` (Fase 1) | `.bss` +5 160 B (inclui arena 4 096 B, armazenamento do interpretador 212 B, resolver e buffers de log 512 B); `.iram0.text` +300 B | idem |
| **Memória estática do firmware: flash** | 347 104 B (26,5% da partição de 1 310 720 B). Diferença para o `hil_node`: **+78 032 B** (`.flash.text` +52 728 B, código do TFLM/ESP-NN; `.flash.rodata` +25 004 B, que inclui o modelo) | idem |
| Modelo em flash | `g_model` = 11 328 B, em `.flash.rodata` (endereço `0x3f40xxxx`); **não ocupa RAM** | `nm -S` |
| **Arena de tensores configurada** | **4 096 B** (estática, `.bss`) | `TV_TENSOR_ARENA_BYTES` |
| **Arena efetivamente utilizada** | **1 900 B** (`arena_used_bytes()`; o mesmo valor com 32 768 B configurados no E3) | `GET_MODEL_INFO` |
| Heap livre antes / depois da inicialização do interpretador | 319 404 / 319 404 B (TFLM aloca só na arena estática) | `ESP.getFreeHeap()` |
| **Heap livre antes / depois da 1ª inferência** | 319 404 / 319 404 B (a inferência não usa heap) | idem |
| Heap livre agora / mínimo desde o boot | 319 404 / 291 776 B (o mínimo ocorre na inicialização do sistema, antes do primeiro comando) | `ESP.getMinFreeHeap()` |
| **Pilha da tarefa de inferência** (`loopTask`, que também executa `setup()`) | tamanho 8 192 B; menor folga livre registrada **6 256 B**, ou seja, **pico de uso ≤ 1 936 B**. A folga mínima já era 6 256 B antes da 1ª inferência e não mudou depois de 3 808 inferências. O pico ocorre na inicialização, e a inferência não o ultrapassa | `uxTaskGetStackHighWaterMark` (bytes, ESP-IDF) |

## 8. Limitações encontradas

1. **Igualdade bit a bit com o TFLite Python não é atingida** com o kernel FC do ESP-NN pré-compilado (§5). Na stack Arduino, não é possível recompilar o TFLM/ESP-NN para trocar o modo de arredondamento. Esse é o gatilho de migração 1 da `PHASE2_MIGRATION_ANALYSIS.md` §6. As alternativas estão em §9.
2. O comportamento interno do ESP32 foi **inferido por emulação** (2 608/2 608), não observado nos tensores intermediários.
3. Os caminhos de **pânico** (`abort`/`assert` no TFLM) imprimiriam na UART e reiniciariam a placa. Não ocorreram (G07: 0 resets inesperados). Não podem ser redirecionados sem recompilar o core.
4. A latência da 1ª inferência (~2 ms) é cerca de 2× o regime; a causa provável (cache) não foi verificada.
5. A latência de ponta a ponta (~35 ms) é dominada pelo USB/CH340 e pela serial.
6. **Implicação para as Fases 4 e 5:** como `fINT8` "do dispositivo" e `fINT8` "do TFLite Python" diferem em até 3 LSB (24/2 608 vetores), a definição de P4 (D-02) e o harness formal precisam dizer **qual aritmética modelam**. Um harness fiel ao dispositivo teria de usar arredondamento duplo nas FC.

## 9. Decisão necessária (Gate 2)

Investigação concluída. Apresento as alternativas **sem aplicar nenhuma**:

| Opção | Descrição | Prós | Contras |
|---|---|---|---|
| **A** | Manter o firmware como está. **Acrescentar** um oráculo bit a bit da aritmética do dispositivo: o emulador de §5.2 (FC com arredondamento duplo + LOGISTIC da referência), já em 2 608/2 608. Relatar a diferença em relação ao TFLite Python como **desvio explicado** (≤ 3 LSB, 24/2 608, mecanismo identificado) | O dispositivo continua rodando o runtime padrão, que é o objeto real do HIL; resultado explicado e reprodutível | Muda o critério aprovado (o oráculo principal deixa de ser só o TFLite Python); o emulador passa a ser um artefato a validar |
| **B** | Registrar no firmware um kernel `FULLY_CONNECTED` próprio com arredondamento simples, no lugar do kernel ESP-NN (`MicroMutableOpResolver::AddFullyConnected(registration)`) | Busca a igualdade bit a bit com o TFLite Python sem migrar de stack | O dispositivo deixa de rodar o kernel padrão; é código novo de kernel a validar (latência e memória mudam) |
| **C** | Migrar para ESP-IDF (`PHASE2_MIGRATION_ANALYSIS.md` §6) para recompilar o TFLM sem ESP-NN ou com arredondamento simples | Controle total da configuração | Maior custo; o kernel de referência do TFLM também precisaria ser verificado (não se sabe qual arredondamento usa) |
| **D** | Tolerância numérica (ex.: ≤ 3 LSB na saída) | Simples | Não recomendada isoladamente: perde a informação de mecanismo que já foi obtida |

**Recomendação: A.** Opcionalmente, combinar com um comando de diagnóstico, que exige aprovação, para confirmar os intermediários do ESP32 diretamente, sem depender só da inferência por emulação. Escolher B é preferível se a equipe exigir que o ESP32 reproduza o TFLite Python bit a bit.

## 10. Reprodução

```powershell
.venv\Scripts\python.exe -I host\scripts\embed_model.py --check
```

```powershell
.venv\Scripts\python.exe -I host\scripts\make_gate2_data.py --out <dir_temporario>
```

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware\hil_infer -t upload --upload-port COM5
```

```powershell
.venv\Scripts\tv-hil.exe gate2
```

```powershell
.venv\Scripts\python.exe -I host\scripts\investigate_gate2.py runs\gate2\20261127-030240
```

```powershell
.venv\Scripts\python.exe -I host\scripts\verify_gate2_evidence.py runs\gate2\20261127-030240
```

O último comando dá **CONSISTENTE**: dados congelados íntegros; contagens do CSV = `results.json`; divergências = investigação; `build_id dfb7484e` limpo; firmware inalterado desde esse commit; SHA-256 de todos os arquivos da execução.

- **Hashes principais:** `firmware.bin` (gravado) `0d8342f1bbccf33890221222391e8c333a4ec2b9537eeacea0c3ce8ae0ac7409`; `results.json` `954474e9…`; `comparison.csv` `716769bc…`; `investigation.json` `42504b40…` (a lista completa é impressa pelo script de verificação).
- **Ambiente:** `docs/ENVIRONMENT.md` (Windows, `.venv` Python 3.13.18, TF 2.22.0rc0, pyserial 3.5, PlatformIO `espressif32@8.0.0`, CH340 na COM5).
