# TinyML-Verify — Relatório da Fase 2 (Gate 2: inferência INT8 no ESP32)

**Data:** 2026-11-27, revisão 2. **Revisão 3 em 2026-11-29**, após a aprovação da alternativa A e dos critérios revisados R1–R7 pela equipe.

## Status

- **O critério original do Gate 2, igualdade bit a bit entre ESP32 e TFLite Python, NÃO foi atendido:** 24 de 2 608 saídas diferem. Isso continua valendo e não é reclassificado.
- **Decisão da equipe (alternativa A, aprovada):** manter o TFLite Micro padrão no ESP32, sem modificar os kernels. O TFLite Python continua sendo a **referência de comparação**, e o TFLite Micro embarcado é a **implementação efetivamente avaliada**.
- As 24 divergências estão **preservadas sem alteração** (§3.2). **Nenhuma tolerância** foi aplicada.
- **Critérios revisados R1–R7: aprovados pela equipe em 2026-11-29.** A avaliação critério a critério, com as limitações que permanecem, está em §8. **A aprovação formal do encerramento do Gate 2 cabe à equipe**, e a Fase 3 não foi iniciada.

### Mapa das evidências (apresentação separada pedida pela equipe)

| Tema | Seção |
|---|---|
| Equivalência do modelo incorporado | §1 e §8 (R1): SHA-256 no dispositivo e metadados |
| Integridade dos vetores transmitidos | §1 e §8 (R1): CRC-32 e manifest congelado |
| Comparação numérica Python × ESP32 | §2 e §3 |
| Reprodução aritmética pelos códigos-fonte | §4 |
| Latência e uso de memória | §5 |
| Testes de regressão e compatibilidade | §6 |

### Escopo físico (registro da equipe, 2026-11-29)

O cabo de eletrodos **não está conectado** ao jack do AD8232, e não há voluntário para aquisição. **Não houve aquisição de ECG humano** nesta fase, e ela **não é requisito** do Gate 2. Toda a inferência usa os vetores congelados enviados pelo computador; os grupos `edge` e `random` não são ECG. A aquisição pelo AD8232 fica como atividade posterior, a planejar e validar separadamente.

## Papéis dos componentes da comparação

| Componente | Papel |
|---|---|
| TFLite Micro 1.4.0 + ESP-NN 1.3.2 no ESP32 (firmware `hil_infer`, build `dfb7484e`) | **Implementação avaliada** |
| TFLite Python 2.22.0rc0, `BUILTIN_REF` | **Referência de comparação** (oráculo do critério original) |
| Emulador Python (`host/scripts/investigate_gate2.py`) e reprodução por código-fonte (`host/scripts/esp_nn_repro/`) | **Ferramentas auxiliares de investigação.** Não substituem a referência e **não** são prova formal de equivalência universal. Valem apenas para os 2 608 vetores testados e para as versões de código identificadas |

## 1. Observado × inferido

Esta distinção vale para todo o relatório.

| Afirmação | Natureza | Base |
|---|---|---|
| Os 187 bytes recebidos pelo ESP32 são os enviados | **Observado no hardware** | CRC-32 calculado no ESP32 = host, 3 808/3 808 |
| O modelo em execução é o `.tflite` original | **Observado no hardware** | SHA-256 calculado no ESP32 no boot = `a09bca37…` |
| Metadados (tipo, dims, bits do scale, zp) iguais ao Python | **Observado no hardware** | `GET_MODEL_INFO` × Interpreter |
| Saídas INT8 do ESP32 (as 24 divergências e a repetibilidade) | **Observado no hardware** | `comparison.csv`, 3 passadas |
| Latência, arena, heap, pilha | **Observado no hardware** | `GET_MODEL_INFO`, `INFER_INT8` |
| Tensores intermediários do TFLite Python | **Observado (Python)** | `experimental_preserve_all_tensors` |
| O kernel FC ligado é `esp_nn_fully_connected_*_ansi` | **Observado no binário** | mapa de ligação (`linkmap_check.json`) |
| Esse kernel usa requantização com arredondamento duplo | **Observado no código-fonte e no binário** | fonte do ESP-NN 1.3.2 (§4.2) + constantes no objeto ligado (§4.3) |
| Valores intermediários (FC1, FC2, pré-sigmoide) **dentro do ESP32** | **Inferido** | reprodução por código-fonte e emulador; **não** foram lidos do dispositivo |
| "A divergência ocorre por arredondamento na requantização FC" | **Conclusão inferida, fortemente sustentada** | código-fonte + binário + duas reproduções independentes, 2 608/2 608 |

## 2. Igualdade bit a bit ESP32 × TFLite Python (critério original)

| Grupo | n | Iguais | Divergentes | Taxa de igualdade |
|---|---|---|---|---|
| `xtest`: janelas MIT-BIH reais quantizadas | 600 | 591 | 9 | 98,50% |
| `edge`: sintéticos, **não-ECG** | 8 | 8 | 0 | 100% |
| `random`: sintéticos, **não-ECG** | 2 000 | 1 985 | 15 | 99,25% |
| **Total** | **2 608** | **2 584** | **24** | 99,08% |

**Resultado: critério original NÃO atendido.** As mesmas 9 divergências do `xtest` se repetem idênticas na 2ª passada e na passada após reset (observado).

## 3. Divergências numéricas

### 3.1 Distribuição (ESP32 − TFLite Python, em LSB da saída, resolução 1/256)

| Δ | −3 | −2 | −1 | +1 | +2 | +3 |
|---|---|---|---|---|---|---|
| `xtest` | 2 | 2 | 0 | 0 | 2 | 3 |
| `random` | 1 | 2 | 3 | 5 | 4 | 0 |
| **Total** | 3 | 4 | 3 | 5 | 6 | 3 |

O máximo é |Δ| = 3 LSB (≈ 0,0117 em probabilidade).

### 3.2 As 24 divergências, preservadas integralmente

| # | Grupo | Índice | Saída TFLite Python (obs.) | Saída ESP32 (obs.) | Δ (LSB) | Pré-sigmoide TFLite Python (obs.) | Pré-sigmoide reprodução ESP-NN (**inferido**) | Saída da reprodução |
|---|---|---|---|---|---|---|---|---|
| 1 | xtest | 78 | 19 | 16 | -3 | -26 | -27 | 16 |
| 2 | xtest | 236 | 60 | 58 | -2 | -9 | -10 | 58 |
| 3 | xtest | 275 | 3 | 0 | -3 | -32 | -33 | 0 |
| 4 | xtest | 276 | 39 | 42 | +3 | -18 | -17 | 42 |
| 5 | xtest | 284 | 37 | 39 | +2 | -19 | -18 | 39 |
| 6 | xtest | 378 | -58 | -60 | -2 | -56 | -57 | -60 |
| 7 | xtest | 399 | 3 | 5 | +2 | -32 | -31 | 5 |
| 8 | xtest | 506 | 39 | 42 | +3 | -18 | -17 | 42 |
| 9 | xtest | 517 | 24 | 27 | +3 | -24 | -23 | 27 |
| 10 | random | 145 | -68 | -66 | +2 | -61 | -60 | -66 |
| 11 | random | 227 | 121 | 122 | +1 | 53 | 54 | 122 |
| 12 | random | 401 | 98 | 99 | +1 | 15 | 16 | 99 |
| 13 | random | 722 | 0 | -3 | -3 | -33 | -34 | -3 |
| 14 | random | 733 | -115 | -116 | -1 | -103 | -104 | -116 |
| 15 | random | 845 | 89 | 91 | +2 | 8 | 9 | 91 |
| 16 | random | 1089 | 72 | 73 | +1 | -3 | -2 | 73 |
| 17 | random | 1109 | 82 | 83 | +1 | 3 | 4 | 83 |
| 18 | random | 1413 | 83 | 85 | +2 | 4 | 5 | 85 |
| 19 | random | 1459 | 86 | 88 | +2 | 6 | 7 | 88 |
| 20 | random | 1552 | -104 | -105 | -1 | -87 | -88 | -105 |
| 21 | random | 1646 | 105 | 104 | -1 | 22 | 21 | 104 |
| 22 | random | 1789 | 122 | 123 | +1 | 57 | 58 | 123 |
| 23 | random | 1862 | 13 | 11 | -2 | -28 | -29 | 11 |
| 24 | random | 1936 | -73 | -75 | -2 | -64 | -65 | -75 |

Em todos os 24 casos, o pré-sigmoide inferido difere do observado no Python em exatamente 1 LSB. O efeito na saída é maior perto do centro da sigmoide (inclinação de ≈ 2,7 LSB de saída por LSB de pré-sigmoide) e menor nas caudas.

## 4. Investigação no código-fonte e no binário

### 4.1 Versões e procedência

- O ESP-NN **1.3.2** (versão ligada, segundo o `versions.txt` do core) foi obtido do ESP Component Registry: `espressif__esp-nn-v1.3.2.zip`, sha256 `3aab3c1d…c442`. Os 4 headers do pacote são **byte a byte idênticos** aos instalados no core.
- O esp-tflite-micro **v1.4.0** foi obtido da tag no GitHub. Os 5 headers comparados são **idênticos** aos instalados.
- Os SHA-256 de todas as fontes usadas estão em `runs/gate2/20261127-030240/source_investigation/source_and_binary_evidence.txt`.

### 4.2 O que o código-fonte mostra

1. `esp_nn_generic_opt.h:40–41`: no alvo ESP32 clássico, `esp_nn_fully_connected_s8` e `esp_nn_fully_connected_per_ch_s8` são mapeadas para as versões **`_ansi`**.
2. `esp_nn_fully_connected_ansi.c:44` e `:77`: o kernel chama **diretamente** `esp_nn_multiply_by_quantized_mult`, sem passar pela macro `esp_nn_requantize`. Por isso, `SKIP_NUDGE` não altera esse caminho.
3. `common_functions.h:140–146`: `esp_nn_multiply_by_quantized_mult` faz `esp_nn_sat_round_doubling_high_mul` (arredondamento 1, linhas 91–110) seguido de `esp_nn_div_by_power_of_two` (arredondamento 2, linhas 124–138). Isso é **arredondamento duplo** (gemmlowp). O próprio arquivo chama esse caminho de "bit-exact TFLite-reference path" (linha 231), ou seja, bit-exato em relação à referência TFLite **sem** `TFLITE_SINGLE_ROUNDING`.
4. `sdkconfig` do core: `CONFIG_NN_OPTIMIZED=y`, `CONFIG_NN_SKIP_NUDGE` **não definido**.
5. TFLM 1.4.0, `micro/kernels/esp_nn/fully_connected.cc:178` e `:225`: chama as funções do ESP-NN acima. Multiplicadores por canal calculados em `double` com `QuantizeMultiplier` (`fully_connected_common.cc:119–133`).
6. `CMakeLists.txt` do esp-tflite-micro v1.4.0: **não define `TFLITE_SINGLE_ROUNDING`**. A LOGISTIC (`reference_integer_ops::Logistic`) usa portanto a `MultiplyByQuantizedMultiplier` de arredondamento duplo de `common.cc:67–76`.

### 4.3 O que o binário efetivamente ligado mostra

O objeto `esp_nn_fully_connected_ansi.c.obj`, extraído do `libespressif__esp-nn.a` do core (o mesmo que o mapa de ligação mostra no firmware), tem no pool de literais de **ambas** as funções:
- `0x7fffffff` e `0x80000000`: saturação e detecção de overflow;
- `0x40000000` = `1<<30` e `0xc0000001` = `1−(1<<30)`: o "nudge" dependente do sinal.

Essas são as constantes de `esp_nn_sat_round_doubling_high_mul`. A variante "fast" não usa `0xc0000001` nem saturação.

### 4.4 Reproduções auxiliares (não são prova formal)

| Ferramenta | O que usa | Saídas = ESP32 (observado) | Intermediários × TFLite Python (observado) |
|---|---|---|---|
| **Reprodução por código-fonte** (`host/scripts/esp_nn_repro/`, compilada com gcc 15.2 no WSL) | `esp_nn_fully_connected_ansi.c` **do pacote 1.3.2, sem alteração**; LOGISTIC do header **TFLM 1.4.0, sem alteração**; `common.cc` v1.4.0 compilado sem `TFLITE_SINGLE_ROUNDING`; multiplicadores e parâmetros transcritos das linhas citadas em §4.2 | **2 608/2 608** (xtest 600/600, edge 8/8, random 2 000/2 000) | FC1 20, FC2 101 e FC3 37 vetores diferentes, no máximo 1 LSB |
| Emulador Python (`investigate_gate2.py`), variante "dupla" | NumPy; LOGISTIC = tabela observada no TFLite Python | 2 608/2 608 | os mesmos 20 / 101 / 37 |
| Emulador Python, variante "simples" | idem | 2 584/2 608 | **0 / 0 / 0** (reproduz o TFLite Python) |

O conjunto de vetores em que a reprodução por código-fonte difere do TFLite Python é **idêntico** ao conjunto observado no ESP32 (`mismatch_set_..._equals_...: true`).

**Conclusão (inferida, com sustentação no código, no binário e em duas reproduções):** a divergência vem do **modo de arredondamento da requantização** das camadas `FULLY_CONNECTED`. O TFLite Python usa arredondamento simples e o ESP-NN/TFLM no ESP32 usa arredondamento duplo. As duas formas são implementações documentadas do TFLite, e nenhuma é um defeito.

**Limites:**
- os intermediários do ESP32 **não foram observados** no dispositivo;
- as reproduções valem para os 2 608 vetores e as versões identificadas;
- não há afirmação sobre outras entradas além dessas.

## 5. Latência e uso de memória (observados no hardware)

### 5.1 Latência de inferência

Só `Invoke()`, a 240 MHz, em série *stop-and-wait*, sem tráfego na UART durante a inferência.

| Série | n | mín (µs) | mediana (µs) | p99 (µs) | máx (µs) | mediana (ciclos) |
|---|---|---|---|---|---|---|
| `xtest` (1ª passada) | 600 | 1 098 | 1 114 | 1 122 | 2 139* | 267 452 |
| `edge` | 8 | 1 099 | 1 109 | 1 119 | 1 119 | 266 303 |
| `random` | 2 000 | 1 098 | 1 110 | 1 121 | 1 122 | 266 482 |
| `xtest` (2ª passada) | 600 | 1 101 | 1 110 | 1 117 | 1 309 | 266 487 |
| `xtest` (após reset) | 600 | 1 086 | 1 106 | 1 113 | 2 019* | 265 544 |

\* 1ª inferência após o boot. A causa (cache da flash frio) é uma hipótese, não foi verificada.

- RTT de ponta a ponta (USB/CH340 + serial + inferência): mediana de ~34,8 ms. **Não é tempo de inferência.**
- A estimativa da análise de migração ("dezenas a poucas centenas de µs") estava **errada**: o valor medido é ~1,1 ms.

### 5.2 Memória

| Categoria | Valor |
|---|---|
| Memória estática do firmware: RAM | 29 489 B (`.dram0.data` 16 897 + `.dram0.bss` 12 592); +5 160 B de `.bss` em relação ao `hil_node` |
| Memória estática do firmware: flash | 347 104 B (26,5% de 1 310 720); +78 032 B em relação ao `hil_node`. O modelo (`g_model`, 11 328 B) fica em `.flash.rodata`, **fora da RAM** |
| **Arena configurada** | 4 096 B |
| **Arena efetivamente usada** | 1 900 B (`arena_used_bytes()`) |
| Heap antes / depois da inicialização | 319 404 / 319 404 B |
| **Heap antes / depois da 1ª inferência** | 319 404 / 319 404 B (a inferência não usa heap) |
| Heap mínimo desde o boot | 291 776 B (ocorre na inicialização do sistema) |
| **Pilha da tarefa de inferência** (`loopTask`) | 8 192 B; folga mínima 6 256 B, ou seja, pico ≤ 1 936 B. O pico ocorre na inicialização; 3 808 inferências não o ultrapassaram |

## 6. Testes de regressão e compatibilidade com a Fase 1

| Teste | Resultado | Evidência |
|---|---|---|
| G09: suíte completa da Fase 1 (host atual) no firmware `hil_infer` | **18/18** (estabilidade de 300 s: 4 995 trocas, 0 falhas, 0 retransmissões) | `g09_phase1_suite/20261127-030700/` |
| G10: cliente da tag `fase1-gate1`, **sem modificação**, × firmware novo | **16/18**. Todas as verificações de formato passam: `GET_INFO` decodificado integralmente (bit de capacidade novo ignorado), `GET_STATUS` de 62 B, `ERR_UNKNOWN_TYPE` para 0x55, CRC, timeout, versão, deduplicação, vazão, estabilidade. As 2 reprovações são **expectativas do teste antigo**: (T02) exigia um conjunto exato de capacidades; (T05h) tratava `0x10` como reservado, e agora `0x10` executa inferência, mudança semântica documentada em `PROTOCOL.md` | `g10_phase1_client_compat/20261127-031322/` |
| `firmware/hil_node` (Fase 1) | inalterado (`git diff fase1-gate1 HEAD -- firmware/hil_node` vazio); recompilado com tamanhos idênticos por seção | — |
| Offline | C 50/50; Python 35/35 | — |

### Demais resultados do Gate 2 (sem alteração)

| ID | Resultado |
|---|---|
| G01: boot, `GET_INFO`, identidade do modelo | PASS |
| G02: metadados × Interpreter (bits do scale, zp, dims, tipo) | PASS |
| G05: determinismo (2ª passada e após reset) | PASS |
| G06: INFER inválido não executa; retransmissão não reexecuta | PASS |
| G07: UART limpa (0 bytes fora do protocolo; `DebugLog` só com o autoteste) | PASS |
| G08: medições registradas | PASS |
| B1–B3: build, `hil_node` inalterado, mapa de ligação (`DebugLog` próprio; `debug_log.cc.obj` não ligado) | PASS |

## 7. Mudanças em relação ao plano aprovado (`PHASE2_PLAN.md`)

1. **`GET_STATUS` não foi estendido.** Isso preserva o cliente da Fase 1, que exige 62 bytes; os contadores foram para o `GET_MODEL_INFO`.
2. **O critério de equivalência original não foi atendido.** Por decisão da equipe (alternativa A), os kernels não foram modificados, e é proposto o critério revisado de §8.
3. **Ferramentas auxiliares acrescentadas:** emulador e reprodução por código-fonte, com o papel limitado descrito acima.

## 8. Critérios revisados de aceitação do Gate 2 (R1–R7, aprovados pela equipe em 2026-11-29)

**Critério do plano aprovado (§10 do plano):** "G03–G05: 100% das saídas `output_int8` iguais à referência TFLite Python `BUILTIN_REF`". Resultado: **NÃO atendido** (2 584/2 608). Este resultado permanece registrado como está.

**Critérios revisados.** O critério original **continua sendo reportado** (R2), mas deixa de ser o único requisito de aprovação:

| ID | Critério | Tipo | Situação na execução `20261127-030240` | Natureza da evidência | Limitação que permanece |
|---|---|---|---|---|---|
| R1 | Integridade: CRC-32 da entrada 100% igual; SHA-256 do modelo verificado no dispositivo; metadados bit a bit iguais ao Interpreter | aprovação | **atendido** (CRC 3 808/3 808; SHA-256 `a09bca37…` no boot; metadados iguais) | observado no hardware | o CRC-32 detecta erro de transmissão, não adulteração intencional |
| R2 | **Comparação com a referência TFLite Python** (critério original), por grupo, com distribuição de Δ e lista completa das divergências, **sem tolerância** | reporte obrigatório | **reportado**: 2 584/2 608 iguais; 24 divergências (§3.2), \|Δ\| ≤ 3 LSB | observado no hardware | **igualdade bit a bit não atendida**; o resultado vale só para os 2 608 vetores |
| R3 | **Explicação integral das divergências:** cada divergência de R2 deve estar no conjunto previsto pela reprodução por código-fonte das versões ligadas (ESP-NN 1.3.2 + TFLM 1.4.0), e a reprodução deve coincidir com as saídas observadas no ESP32 em 100% dos vetores | aprovação | **atendido**: 2 608/2 608; conjunto de divergências idêntico | reprodução por código-fonte (ferramenta auxiliar) + inspeção do fonte e do binário | **não é prova formal nem equivalência universal**; os intermediários do ESP32 são inferidos, não observados; vale só para os vetores e as versões testados |
| R4 | Determinismo: passadas repetidas e após reset idênticas | aprovação | **atendido** | observado no hardware | 3 passadas em uma única placa |
| R5 | Robustez do protocolo e da UART (G06, G07) | aprovação | **atendido** | observado no hardware | cabeçalho sem autenticação (limitação documentada na Fase 1) |
| R6 | Regressão da Fase 1 (18/18) e compatibilidade de formato com o cliente da Fase 1 (falhas só por expectativas documentadas) | aprovação | **atendido**: 18/18; cliente antigo 16/18, com as 2 falhas explicadas em §6 | observado no hardware | a mudança semântica do `0x10` afeta clientes antigos que o tratavam como reservado |
| R7 | Latência e memória medidas e registradas separadamente | registro | **atendido** (§5) | observado no hardware | a causa da 1ª inferência mais lenta (~2,1 ms) é hipótese não verificada |

**Limitações gerais que permanecem:**
- placa única (módulo registrado como WROOM-32D, chip D0WD-V3 v3.1; divergência de identificação ainda aberta em `DECISIONS.md`);
- nenhuma aquisição fisiológica; somente vetores enviados pelo computador;
- os resultados valem para o firmware `dfb7484e` e as versões ESP-NN 1.3.2 e TFLM 1.4.0. Qualquer atualização do core exige repetir o Gate 2.

**O que muda em relação ao plano:**
- **(a)** A igualdade bit a bit com o TFLite Python passa de critério de aprovação a **reporte obrigatório** (R2).
- **(b)** Entra um critério de **explicação integral** das divergências (R3), baseado no código das versões efetivamente ligadas.
- **(c)** O registro passa a separar o que é observado do que é inferido (§1).

**O que não muda:**
- o oráculo (TFLite Python `BUILTIN_REF`);
- os vetores congelados;
- o firmware e os kernels;
- os demais testes.

**Formulação de encerramento** (aplicável quando a equipe aprovar formalmente o encerramento): *"Gate 2 concluído sob os critérios revisados R1–R7. O critério original de igualdade bit a bit com o TFLite Python NÃO foi atendido (24/2 608 divergências de até 3 LSB), com origem identificada no arredondamento da requantização FULLY_CONNECTED do ESP-NN."*

## 9. Implicações registradas para as próximas fases

- **Fase 4 (P4 empírica):** `fINT8` deve ser definido como a saída do **dispositivo**. A diferença em relação ao TFLite Python (≤ 3 LSB nos vetores testados) deve aparecer separada de qualquer `Δ` float32 × INT8.
- **Fase 5 (harness formal):** um harness que pretenda representar o dispositivo deve modelar a requantização com **arredondamento duplo** (`esp_nn_multiply_by_quantized_mult`) e a LOGISTIC do TFLM 1.4.0. Os harnesses da Parte I não foram alterados.
- **Diagnóstico opcional, não executado:** um comando para ler os intermediários no próprio ESP32 transformaria a parte inferida de §1 em observada. Exige aprovação, porque altera o firmware, embora não os kernels.

## 10. Arquivos, commits e reprodução

| Commit | Conteúdo |
|---|---|
| tag `fase1-gate1` → `88fce3a` | estado final aprovado da Fase 1 |
| `4c1d6b6` | E1: extensões aditivas do protocolo |
| `8a1f99f` | E2: modelo embutido, vetores e referência congelados |
| `6140c5f` | E3: `hil_infer` (SHA-256, `DebugLog` em RAM, `GET_MODEL_INFO`) |
| `dfb7484` | E4: `INFER_INT8`, cliente e suíte `gate2`. **Firmware gravado e testado** |
| `dd58505` | E5: execução do Gate 2, investigação inicial e relatório (revisão 1) |
| `ad9b0b4` | investigação por código-fonte e binário, reprodução por código-fonte |
| `a9bc4a8` | revisão 2 do relatório (decisão A, observado × inferido, proposta R1–R7) |
| (commit desta revisão 3) | R1–R7 aprovados e avaliados; registro do escopo físico (AD8232 sem eletrodos) |

Comandos de reprodução:

```powershell
.venv\Scripts\tv-hil.exe gate2
```

```powershell
.venv\Scripts\python.exe -I host\scripts\investigate_gate2.py runs\gate2\20261127-030240
```

```powershell
.venv\Scripts\python.exe -I host\scripts\esp_nn_repro\gen_inputs.py <dir_trabalho>
```

```powershell
wsl -d Ubuntu -- bash host/scripts/esp_nn_repro/build_run.sh <esp-nn-1.3.2> <include-tflm-instalado> <dir_trabalho> <common.cc-v1.4.0>
```

```powershell
.venv\Scripts\python.exe -I host\scripts\esp_nn_repro\compare.py <dir_trabalho>\out.bin runs\gate2\20261127-030240
```

```powershell
.venv\Scripts\python.exe -I host\scripts\verify_gate2_evidence.py runs\gate2\20261127-030240
```

As fontes externas (ESP-NN 1.3.2 e esp-tflite-micro v1.4.0) **não** são versionadas neste repositório. Suas origens e SHA-256 estão em `source_investigation/source_and_binary_evidence.txt`.

**Hashes principais:** `firmware.bin` gravado `0d8342f1bbccf33890221222391e8c333a4ec2b9537eeacea0c3ce8ae0ac7409`. Os demais aparecem na saída do script de verificação.

**Ambiente:** `docs/ENVIRONMENT.md`.
