# TinyML-Verify — Relatório da Fase 3A (aquisição remota pelo ESP32)

**Data:** 2026-11-29. **Escopo:** Fase 3A, conforme `docs/PHASE3_PLAN.md` (revisão 3), aprovada pela equipe em 2026-11-29. A Fase 3B (validação física) **não foi iniciada**.

## Status

- Firmware de aquisição `hil_acq` implementado, testado por software, por simulação e **remotamente no ESP32 real**, sem nenhuma intervenção física.
- Suíte remota `gate3a`: **7/7 aprovados**. Seis execuções de 10 minutos a 360 Hz (3 com padrão numérico de teste, 3 com o ADC no estado atual do circuito): **216 000/216 000 amostras em cada uma, 0 perdas, 0 duplicações, 0 reordenações, CRC-32 igual entre ESP32 e host**. O verificador independente, que reconstrói tudo a partir dos arquivos gravados, deu **CONSISTENTE** (12 verificações por execução).
- `hil_infer` da Fase 2 **restaurado** na região `0x10000` a partir da cópia versionada e **conferido** (hash da flash = `0d8342f1…7409`). **Regressão do Gate 2:** as 3 808 saídas INT8 do ESP32 são **idênticas, vetor a vetor**, às da execução aprovada de 2026-11-27; mesmo resultado 7/9 pelo critério original; verificação de evidências CONSISTENTE. Suíte da Fase 1 no `hil_infer` restaurado: **18/18**. A placa terminou a Fase 3A com o `hil_infer` da Fase 2 em execução.
- **Não verificado (Fase 3B):** exatidão em mV, exatidão do cristal (A3b), jitter medido externamente (A4b), tabela completa de LO± com cabo conectado (A6b), ganho e banda do AD8232 (A10), curva do ADC com referência (A7).
- **As leituras do ADC registradas aqui NÃO são ECG** nem aquisição fisiológica: o cabo de eletrodos está desconectado e não há pessoa nem fonte externa.

## Tipos de validação usados neste relatório

| Marca | Significado |
|---|---|
| **[SW]** | teste de software no PC: compilação, análise estática, testes unitários C (WSL) e Python |
| **[SIM]** | simulação: dispositivo simulado no PC **ou** padrão numérico determinístico gerado **dentro do ESP32** no lugar do valor do ADC |
| **[HW-REMOTO]** | execução no ESP32 real pela USB/serial, no estado atual do circuito, sem intervenção física |
| **[FÍSICA PENDENTE]** | exige instrumento, fonte ou alteração física; **não realizado** |

---

## 1. Objetivo e escopo

Implementar e validar remotamente a aquisição temporizada a 360 Hz do ADC no GPIO36 (saída do AD8232) e dos níveis de LO+ (GPIO32) e LO− (GPIO33), com exportação bruta e reconstruível para o host, demonstrando regularidade da temporização interna, ausência de perdas, integridade ponta a ponta e regressão das Fases 1 e 2.

Fora do escopo, e não feito: aquisição em pessoas, inferência sobre sinal adquirido, filtragem/normalização/detecção de R, alterações em `artefatos/`, modelo, dataset, pesos, TFLite Micro, `hil_node`, `hil_infer` e `firmware/common`; Fase 3B; Fase 4; CEGIS.

## 2. Arquitetura implementada

```
 gptimer (1 MHz), alarmes em LEAD + floor(k·10⁶/360) µs       [núcleo 0, ISR]
        │ registra k e acorda a tarefa
        ▼
 tarefa tv_acq (prioridade 20, núcleo 0)
   ├─ t_rel = esp_timer − t0  (lido imediatamente antes da conversão)
   ├─ adc_oneshot_read(ADC1, canal 0 = GPIO36), 12 dB, 12 bits   ← sempre executada
   ├─ gpio_get_level(32), gpio_get_level(33)                       ← só entrada, sem pull
   ├─ v = código ADC  |  v = tvacq_pattern(tipo, semente, k)  (fonte PADRÃO)
   ├─ CRC-32 encadeado de v; contadores (atraso, períodos perdidos, overrun)
   └─ anel SPSC de 1 024 amostras
        ▼
 loop() do Arduino (núcleo 1): protocolo v1 + blocos EVT_ACQ_BLOCK na UART 115 200
        ▼
 host (Python): continuidade, padrão, CRC, temporização, arquivos em runs/
```

| Componente | Arquivo | Tipo |
|---|---|---|
| Lógica portável (padrões, grade, anel SPSC, blocos, CRC) | `firmware/hil_acq/lib/tvacq/src/tvacq.{h,c}` | C puro, sem Arduino |
| Firmware | `firmware/hil_acq/src/main.cpp`, `platformio.ini` | Arduino-ESP32 3.3.12 (`espressif32@8.0.0`) |
| Testes nativos | `firmware/hil_acq/lib/tvacq/test/` | gcc 15.2 (WSL) com ASan/UBSan |
| Espelho Python e verificações | `host/tinyml_verify/acquisition.py` | — |
| Dispositivo simulado com injeção de falhas | `host/tinyml_verify/sim_acq.py` | — |
| Executor de sessões e suíte `gate3a` | `host/tinyml_verify/acq_run.py`, `cli.py` (`acquire`, `gate3a`, `acq-status`) | — |
| Análise estática de segurança | `host/scripts/check_acq_safety.py` | — |
| Vetores C × Python | `host/scripts/gen_acq_vectors.py` → `lib/tvacq/test/vectors.txt` | — |
| Verificador independente | `host/scripts/verify_phase3a_evidence.py` | — |
| Comparação de regressão do Gate 2 | `host/scripts/compare_gate2_runs.py` | — |

## 3. Firmware `hil_acq`

- Versão 0.3.0, **build `74623b44`** (commit `74623b4`, árvore limpa). `firmware.bin` 289 536 B, SHA-256 `c218a0dd506e42c8c42681b839d1f72bd01f27381e864237753c41a815e1b6a0`; `firmware.elf` SHA-256 `d19335cd3d7af50749282a8d3317d5cd840c0500c5e60dff3c3de17604da2bb5`. Os binários de build não são versionados (reproduzíveis com `pio run`); os hashes ficam registrados aqui.
- Memória estática: RAM 38 204 B (11,7%), flash 285 460 B (21,8%).
- Pinagem (D3-02, informada pela equipe): OUTPUT → GPIO36 (ADC1 canal 0), LO+ → GPIO32, LO− → GPIO33. **Só entrada**, sem pull-up/pull-down. Nenhum DAC, nenhum roteamento da referência interna, nenhum outro pino como saída.
- Sem TFLite Micro e sem inferência. `INFER_INT8` → `ERR_UNSUPPORTED`; `GET_MODEL_INFO` → `ERR_UNKNOWN_TYPE`; `GET_STATUS` mantém o layout de 62 B da Fase 1.
- Calibração: o ESP32 reporta o esquema **line fitting** com **Vref de eFuse** (o chip não tem Two-Point; §12 do plano). O dispositivo envia, no START, a saída de `adc_cali_raw_to_voltage` para 65 códigos (0, 64, …, 4095); o host interpola nessa tabela.

## 4. Protocolo de aquisição

Especificado em `docs/PROTOCOL.md` §3.5: extensões **aditivas** do protocolo v1 — `SET_MODE_ACQUISITION` (0x20), `START_ACQUISITION` (0x21), `STOP_ACQUISITION` (0x22, descarrega o anel antes de responder), `GET_ACQ_STATUS` (0x23) e o evento `EVT_ACQ_BLOCK` (0xC1, sem confirmação, D3-09). Os tipos novos ficam em `tvacq.h`; `firmware/common/tvproto` **não** foi alterado.

## 5. Testes de software e simulação

| Teste | Tipo | Resultado |
|---|---|---|
| Testes nativos da `tvacq` (WSL, gcc 15.2, `-Wall -Wextra -Werror`, ASan + UBSan): 280 vetores C × Python, anel SPSC (cheio, vazio, wrap-around de u32, 200 000 iterações intercaladas), grade (10⁶ períodos só de 2 777/2 778 µs; soma exata de 2 777 777 777 µs; 216 000 períodos = 600 s exatos), padrões e limites de bloco | [SW] | **1 303 566 verificações, 0 falhas** |
| Vetores C × Python (`vectors.txt`): padrão, grade, CRC, parse de modo, codificação de bloco | [SW] | idênticos nos dois lados |
| Testes Python (`pytest host`): protocolo, cliente, dados do Gate 2, aquisição | [SW] + [SIM] | **52/52** |
| Injeção de falhas no dispositivo simulado: bloco perdido, duplicado, fora de ordem, valor corrompido com CRC válido, quadro com CRC inválido, overrun, período perdido | [SIM] | **7/7 falhas detectadas** pelos critérios esperados |
| Blocos intercalados com requisições não viram respostas "stale"; START retransmitido não reinicia; ERR_BUSY / ERR_BAD_PAYLOAD / ERR_UNSUPPORTED | [SIM] | aprovado |
| Análise estática de segurança (`check_acq_safety.py`): código-fonte e mapa de ligação | [SW] | **ok**: 0 violações; `gpio_config` só `GPIO_MODE_INPUT`; nenhum objeto de DAC, `vref_to_gpio`, LEDC ou sigma-delta ligado; controles positivos (`gpio_config`, `adc_oneshot_read`, `gptimer_start`) encontrados |
| Build do `hil_acq` sem avisos; `hil_node`, `hil_infer`, `firmware/common` e `artefatos/` inalterados | [SW] | aprovado |

## 6. Resultados no ESP32 real: H-01 a H-07

Execução `runs/phase3a/20261129-195218/` (2026-11-29, 19:52–20:55, horário local), `hil_acq` build `74623b44`. Parser do host: 46 671 quadros, **0 erros de CRC, 0 erros de tamanho, 0 timeouts, 0 bytes de lixo**; 0 respostas "stale"; heap mínimo 282 580 B.

| ID | Teste | Tipo | Resultado |
|---|---|---|---|
| H-01 | `GET_INFO`: fw 0.3.0, build `74623b44` limpo, capacidades PING/GET_INFO/GET_STATUS/ACQUISITION, sem modelo | [HW-REMOTO] | PASS |
| H-02 | 14 requisições inválidas (modo com tamanho, taxa, atenuação, bloco, fonte, padrão, diag e reservado inválidos; START com tamanho errado; STOP e GET_ACQ_STATUS com payload; INFER_INT8; GET_MODEL_INFO) → o erro esperado em todas; nada iniciado | [HW-REMOTO] | PASS (14/14) |
| H-03 | START enviado duas vezes com o mesmo `request_id` → 2 respostas idênticas, sessão iniciada uma vez; START e SET_MODE durante a aquisição → `ERR_BUSY`; parada automática em `max_samples` (1 800) | [HW-REMOTO] | PASS |
| H-04 | 3 padrões (contador, hash, extremos 0/4095) × com/sem marca de tempo por amostra, 20 s cada (7 200 amostras): integridade amostra a amostra | [SIM no hardware real] | PASS (6/6) |
| H-05 | Sobrecarga proposital do link (1 amostra por bloco com diag, ~12 kB/s > capacidade de 115 200 baud): **1 239 overruns contados no ESP32 = 1 239 lacunas detectadas no host**; 9 561/10 800 recebidas, nenhuma corrompida | [HW-REMOTO] | PASS (detecção de perda demonstrada) |
| H-06 | Padrão hash, 3 × 10 min, diag, 36 amostras/bloco | [SIM no hardware real] | PASS |
| H-07 | ADC no estado atual (AD8232 sem eletrodos), 3 × 10 min, diag, 36 amostras/bloco | [HW-REMOTO] | PASS |

## 7. Execuções de 10 minutos (H-06 e H-07)

Todas: 216 000/216 000 amostras, 6 000 blocos, `block_seq` 0…5 999 em ordem, `first_k` contínuo, 0 lacunas, 0 duplicados, 0 fora de ordem, overruns = 0, períodos perdidos = 0, atrasos > 1 período = 0, erros de ADC = 0, `dropped_on_stop` = 0, ocupação máxima do anel = 36 (um bloco).

| Execução | Fonte | CRC-32 (ESP32 = host = arquivos) | Padrão exato |
|---|---|---|---|
| H-06_SP_1 | padrão hash, semente 20261129 | `cd9c1459` | 216 000/216 000 |
| H-06_SP_2 | padrão hash, semente 20261130 | `a3af7d24` | 216 000/216 000 |
| H-06_SP_3 | padrão hash, semente 20261131 | `4dc59c47` | 216 000/216 000 |
| H-07_S0_1 | ADC GPIO36 | `39039e5a` | — |
| H-07_S0_2 | ADC GPIO36 | `705cd5d9` | — |
| H-07_S0_3 | ADC GPIO36 | `a7abe0e9` | — |

### 7.1 Taxa de amostragem, jitter e perdas

| Execução | Taxa pelo relógio do ESP32 (regressão, ppm) | Taxa pelo relógio do PC (ppm) | Atraso da leitura, mediana / máx. (µs) | Jitter \|atraso − mediana\| p99 / p99,9 / máx. (µs) | Intervalo entre amostras mín.–máx. (µs) | Conversão ADC+GPIO máx. (µs) |
|---|---|---|---|---|---|---|
| SP_1 | −0,0001 | −7,52 | 19 / 22 | 1 / 1 / 3 | 2 774–2 781 | 42 |
| SP_2 | 0,0000 | −7,41 | 19 / 22 | 1 / 3 / 3 | 2 775–2 781 | 42 |
| SP_3 | −0,0001 | −7,55 | 20 / 22 | 2 / 2 / 2 | 2 774–2 781 | 47 |
| S0_1 | −0,0000 | −7,43 | 20 / 25 | 2 / 5 / 5 | 2 771–2 784 | 42 |
| S0_2 | −0,0001 | −7,28 | 20 / 22 | 2 / 2 / 2 | 2 774–2 781 | 41 |
| S0_3 | 0,0000 | −7,17 | 19 / 28 | 6 / 6 / 9 | 2 768–2 787 | 42 |

Leitura dos números, sem exagero:
- **A3a (meta proposta, [HW-REMOTO]) atendida:** 0 disparos perdidos e taxa média = 360 Hz dentro de 1 ppm **pelo relógio do próprio ESP32**. Como contador e marcas de tempo usam o mesmo relógio, isso **não mede a exatidão do cristal**. Pelo relógio do PC, −7,2 a −7,6 ppm, dentro do limite grosseiro de 1 000 ppm; esse valor mistura o erro do relógio do PC e o do cristal, e **não** permite atribuir nenhum dos dois.
- **A4a (meta proposta, [HW-REMOTO]) atendida:** jitter de software p99 de 1–6 µs (meta ≤ 50 µs) e atraso máximo de 28 µs (meta ≤ 500 µs). É o atraso entre o instante ideal e o momento em que o software inicia a leitura, medido por `esp_timer`; **não** inclui o atraso interno da conversão nem o jitter do próprio relógio.
- **Perdas:** 0 em 1 296 000 amostras das execuções principais. A capacidade de **detectar** perdas foi demonstrada em H-05 e na injeção de falhas simulada.
- Variação de chegada dos blocos no host (resíduo da regressão): p99 ≈ 0,7 ms, máximo 2,6 ms.

### 7.2 Leitura do ADC e de LO± (estado atual do circuito; **não é ECG**)

Condição física registrada em cada execução: AD8232 alimentado pela placa; cabo/jack de eletrodos **desconectado**; nenhuma fonte externa; nenhuma pessoa; pinagem informada pela equipe (não conferida fisicamente).

| Execução | Código mín. | Código máx. | Média (código) | Desvio-padrão (código) | Códigos distintos | Amostras em 0 / 4095 | Média em mV **estimada** |
|---|---|---|---|---|---|---|---|
| S0_1 | 0 | 4095 | 1 941,8 | 504,1 | 3 052 | 87 / 133 | ≈ 1 696 |
| S0_2 | 0 | 4095 | 1 940,7 | 495,4 | 2 526 | 44 / 42 | ≈ 1 695 |
| S0_3 | 669 | 3 175 | 1 939,1 | 617,3 | 2 241 | 0 / 0 | ≈ 1 694 |

- **LO+ e LO−:** nível 1 nas **648 000** amostras das três execuções (e também nas 648 000 das execuções com padrão), **sem nenhuma transição** (A6a, registro).
- Os códigos mais frequentes foram 2 559 (`0x9FF`) e 1 535 (`0x5FF`) nas três execuções.
- **Não há interpretação dessas observações.** Possíveis explicações (saída do AD8232 em estado de eletrodos desconectados, comportamento conhecido de códigos do ADC do ESP32, interferência) **não foram verificadas** e ficam para a Fase 3B. A média em mV usa a tabela de calibração Vref do próprio ESP32; a **exatidão em mV não foi verificada**.
- **Limitação encontrada na tabela de calibração:** a saída de `adc_cali_raw_to_voltage` para os 65 pontos **não é uma reta** (142 mV no código 0, 3 129 mV no 4095; desvio máximo de 170 mV em relação ao melhor ajuste linear; inclinação menor no topo). A conversão do host usa interpolação por trechos nesses pontos, o que reproduz a tabela nos pontos; o erro de interpolação entre pontos **não foi verificado**. O campo auxiliar `std_mv_estimated_local_slope` de `result.json` usa uma inclinação global e **não deve ser usado**; o desvio-padrão válido é o em códigos.

## 8. Evidências e hashes

| Evidência | Local | SHA-256 |
|---|---|---|
| Resultados da suíte | `runs/phase3a/20261129-195218/results.json` | `6d7ec4526c7054e5639cd894a01ef34ec52dd251057e0b7ff1a927a2b8b6ff6e` |
| Saída do verificador independente (CONSISTENTE) | `runs/phase3a/20261129-195218_verify.txt` (contém o SHA-256 de cada arquivo das 6 execuções) | `14589dfa339f4b9fc25430053ad005aaeb92a4fbc2e587e72899427de9393fa4` |
| Execuções principais (amostras u16, k u32, LO u8, t_rel u32, cabeçalhos dos blocos, `result.json`) | `runs/phase3a/20261129-195218/H-06_SP_*`, `H-07_S0_*` | ver arquivo acima |
| Console da suíte | `runs/phase3a/gate3a_console.txt` | — |
| Testes rápidos de 10 s antes da suíte | `runs/phase3a/smoke/` | — |
| Gravação do `hil_acq` | `runs/phase3a/flash_hil_acq.txt`, `info_after_flash.txt` | — |
| Restauração do `hil_infer` | `runs/phase3a/restore_hil_infer.txt`, `info_after_restore.txt`, `model_info_after_restore.txt` | — |
| Regressão do Gate 2 | `runs/gate2/20261129-212135/` (`results.json` `abc218d3…1da8`, `comparison.csv` `e547d3fd…513b`); comparação `runs/phase3a/gate2_regression_compare.json` (`d123139c…c993`); `runs/phase3a/gate2_regression_verify.txt` | — |
| Suíte da Fase 1 no `hil_infer` restaurado (18/18) | `runs/phase3a/regression_phase1_suite/20261129-212421/` | — |
| Backup do `hil_infer` (leitura da flash, versionada) | `runs/phase3/backup_hil_infer_dfb7484e/device_readback/` | app `0d8342f1…7409` |
| Leitura das eFuses | `runs/phase3/efuse_20261129-190604/` | `SHA256SUMS.txt` |
| Vetores C × Python | `firmware/hil_acq/lib/tvacq/test/vectors.txt` | (conteúdo LF no repositório) |

Reprodução:

```powershell
wsl -d Ubuntu -- bash firmware/hil_acq/lib/tvacq/test/run_tests.sh
```

```powershell
.venv\Scripts\python.exe -m pytest host -q
```

```powershell
.venv\Scripts\python.exe -I host\scripts\check_acq_safety.py firmware\hil_acq
```

```powershell
.venv\Scripts\python.exe -I host\scripts\verify_phase3a_evidence.py runs\phase3a\20261129-195218
```

```powershell
.venv\Scripts\python.exe -I host\scripts\compare_gate2_runs.py runs\gate2\20261127-030240 runs\gate2\20261129-212135
```

## 9. Desvios em relação ao plano

1. **Núcleos invertidos:** aquisição e ISR do temporizador no núcleo 0; protocolo/UART no `loop()` (núcleo 1). O plano dizia o contrário; o objetivo (separar temporização e comunicação) foi mantido.
2. **`tvacq` em `firmware/hil_acq/lib/`**, não em `firmware/common/`, para não alterar o código usado por `hil_node`/`hil_infer` nem invalidar a verificação de evidências do Gate 2.
3. **Gravação e restauração só da região do app (`0x10000`)**: bootloader e partições do `hil_acq` são idênticos aos do `hil_infer`.
4. **Correção documental:** a revisão 1 de `PHASE3A_FLASH_PROCEDURE.md` dizia que a pasta `build/` do backup estava versionada; ela é excluída pelo `.gitignore`. A restauração usou a cópia **versionada** `device_readback/app_0x10000.bin` (mesmo SHA-256). Corrigido na revisão 2 do procedimento.
5. **Teste adicional H-05** (sobrecarga proposital), não previsto no plano, para demonstrar a detecção de perdas no hardware real.
6. A taxa pelo relógio do ESP32 passou a ser estimada por **regressão** sobre todas as amostras (antes da suíte), em vez da razão entre a primeira e a última amostra; as duas estão em `result.json`.
7. A sessão de conversa que acompanhava a suíte foi encerrada durante a execução; o **processo da suíte não foi interrompido** e terminou normalmente (20:55:10). Nada foi repetido.

## 10. Restauração do `hil_infer` e regressão das Fases 1 e 2

| Passo | Resultado |
|---|---|
| SHA-256 de `device_readback/app_0x10000.bin` antes da gravação | `0d8342f1bbccf33890221222391e8c333a4ec2b9537eeacea0c3ce8ae0ac7409` = valor da Fase 2; arquivo versionado e sem alteração local |
| `write-flash -z 0x10000` (só a região do app; sem `erase-flash`; bootloader e partições não regravados) | 351 248 B gravados; "Hash of data verified" |
| `verify-flash 0x10000` | "Verification successful (digest matched)" |
| `read-flash 0x10000 351248` | SHA-256 `0d8342f1…7409` |
| `GET_INFO` após reset | fw 0.2.0, build **`dfb7484e`**, `INFER_INT8` disponível, `model_id` `a09bca37…027be` |
| `GET_MODEL_INFO` | `READY`, SHA-256 do modelo `a09bca37…027be`, `sha_match` verdadeiro, arena 1 900 B, entrada scale 0,030882352963 zp −128, saída scale 1/256 zp −128, TFLM `esp-tflite-micro 1.4.0` |
| `tv-hil gate2` (`runs/gate2/20261129-212135`) | **7/9 pelo critério original**, igual à execução aprovada: G01, G02, G04a, G05, G06, G07, G08 PASS; G03 (591/600) e G04b (1 985/2 000) FAIL **pelo critério bit a bit original**, exatamente como registrado no Gate 2 (aprovado sob R1–R7) |
| Comparação vetor a vetor com `runs/gate2/20261127-030240` | **3 808/3 808 saídas do ESP32 idênticas**; conjunto de divergências em relação ao TFLite Python idêntico (42 linhas = 24 da 1ª passada + 9 × 2 das passadas repetidas do `xtest`); mesmo PASS/FAIL em cada teste |
| `verify_gate2_evidence.py` na nova execução | CONSISTENTE: manifest e vetores congelados íntegros, CRC de entrada 100% igual, build `dfb7484e` limpo, firmware inalterado desde o commit do build |
| Suíte da Fase 1 (`tv-hil --reset suite`) no `hil_infer` restaurado (`runs/phase3a/regression_phase1_suite/20261129-212421`) | **18/18**: `EVT_BOOT` build `dfb7484e`; PING 0–511 B; 11 injeções de falha com a reação esperada; vazão com pipeline sem perdas; estabilidade de 300 s com 5 030 trocas, 0 falhas, 0 retransmissões e 0 erros nos contadores |

Latência mediana do `Invoke()` na regressão: 1 114 µs (Gate 2: ~1 110–1 114 µs); pilha livre mínima 6 256/8 192 B (igual).

## 11. Critérios da Fase 3A (PHASE3_PLAN.md §9.3)

| ID | Critério | Tipo | Situação |
|---|---|---|---|
| A1 | Preservação + build reprodutível com `build_id` limpo | aprovação | **atendido** (`artefatos/`, `hil_node`, `hil_infer`, `firmware/common` inalterados; build `74623b44` limpo) |
| A2 | Protocolo: testes offline 100%; clientes das Fases 1 e 2 funcionando | aprovação | **atendido** (52/52; Gate 2 e Fase 1 no `hil_infer` restaurado, §10) |
| A2b | Testes nativos 100% | aprovação | **atendido** (1 303 566/1 303 566) |
| A2c | 100% das falhas injetadas detectadas | aprovação | **atendido** (7/7 simuladas; H-05 no hardware) |
| A3a | Temporização interna (meta proposta) | meta | **atendida** pelo relógio do ESP32 (≤ 0,0001 ppm; 0 disparos perdidos); PC −7,2 a −7,6 ppm (< 1 000) |
| A4a | Jitter de software p99 ≤ 50 µs, máx. ≤ 500 µs (meta proposta) | meta | **atendida** (p99 1–6 µs; máx. 28 µs) |
| A5 | Integridade: padrão 100%, 0 perdas/overruns/atrasos/erros de CRC, CRC igual, nas 3 SP e 3 S0 | aprovação | **atendido**, confirmado pelo verificador independente |
| A6a | LO± com cabo desconectado registrados | registro | **registrado** (nível 1/1 em todas as amostras, sem transições) |
| A7r | S0 registrado e rotulado | registro | **registrado** (§7.2), com a limitação da tabela de calibração |
| A9 | Separação de domínios | aprovação | **atendido**: sem inferência e sem transformação; fonte e condição física em cada `result.json` |
| A11 | Segurança em software | aprovação | **atendido** (`check_acq_safety.py` ok) |

## 12. Limitações da validação remota

- **Exatidão analógica desconhecida:** sem referência externa, nenhum valor em mV pode ser afirmado como exato; a calibração disponível é só Vref, e a tabela do próprio ESP32 é não linear.
- **Relógio:** a taxa "exata" vale só em relação ao relógio do próprio ESP32; a exatidão do cristal não foi medida.
- **Jitter:** medido por software com o mesmo relógio; o instante físico da amostragem não foi observado.
- **Pinagem e SDN:** a ligação informada (D3-02) não foi conferida fisicamente; o estado do pino SDN do AD8232 é desconhecido. As leituras são **consistentes** com o AD8232 ligado ao GPIO36 (código médio ~1 940, ≈ 1,7 V estimado), mas isso **não confirma** a fiação.
- **Placa única**, condição única (sem eletrodos), 3 × 10 min por fonte.
- **Padrão numérico** testa o caminho de dados, não o ADC.

## 13. Pendências da Fase 3B (validação física, não iniciada)

| ID | Pendência | Requer |
|---|---|---|
| A3b | Exatidão do cristal ≤ 100 ppm | frequencímetro/osciloscópio ou gerador com incerteza ≤ 30 ppm |
| A4b | Jitter medido externamente | osciloscópio ou analisador lógico + GPIO livre |
| A6b | Tabela completa de LO± (cabo conectado e desconectado) | jack/cabo montados, sem pessoa |
| A7 (A7a/b/c) | Curva do ADC, erro em mV, ganho incremental | multímetro com incerteza ≤ ~7 mV, fonte de referência |
| A8 | Senoide conhecida ±0,1% | gerador |
| A10 | Ganho e banda do AD8232 | jack, gerador, atenuador ≥ 1000:1 |
| T3-F07 | Confirmação física da pinagem D3-02 e do SDN | inspeção física |
| D-06 / D-07 | Conversão AD8232 → MIT-BIH; uso do caminho analógico para inferência | decisão da equipe; fora da Fase 3 |
