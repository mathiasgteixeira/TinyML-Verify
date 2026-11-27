# TinyML-Verify — Fase 2: plano técnico do Gate 2 (inferência INT8 no ESP32)

**Data:** 2026-11-27
**Status:** plano aprovado e executado (E1–E5). Este documento fica preservado como foi aprovado.
**Nota pós-execução:** o critério de §10, "100% iguais à referência TFLite Python" em G03–G05, **não foi atendido** (24/2 608). Por decisão da equipe (alternativa A), os kernels não foram modificados. As mudanças em relação a este plano e a **proposta revisada de critérios** estão em `PHASE2_REPORT.md` §7–§8.
**Decisões vigentes:** Arduino + PlatformIO com o `esp-tflite-micro 1.4.0` que vem no core (D-13, Fase 2). Oráculo: TFLite Python com `BUILTIN_REF`. Critério inicial: igualdade bit a bit da saída INT8 bruta.

## 1. Escopo

**Dentro:**
- embutir o modelo INT8 original no firmware, com o SHA-256 verificado;
- comando `INFER_INT8`;
- comando `GET_MODEL_INFO` (metadados reais dos tensores, arena e memória);
- referência Python `BUILTIN_REF`;
- comparação bit a bit;
- medições de latência e memória;
- regressão da Fase 1.

**Fora:** AD8232, OOD, CEGIS, comparação com float32 (Fase 4) e qualquer alteração em modelos, datasets ou harnesses.

## 2. Verificações já feitas para este plano (somente leitura)

| Verificação | Resultado |
|---|---|
| `BUILTIN_REF` no TF 2.22.0rc0 instalado | Funciona (`tf.lite.experimental.OpResolverType.BUILTIN_REF`) |
| `BUILTIN_REF` × padrão (XNNPACK) × `BUILTIN_WITHOUT_DEFAULT_DELEGATES` em `X_test` | **Idênticos em 600/600.** SHA-256 das 600 saídas: `f97428865ae801bc…`; faixa de saída `[-123, 127]` |
| Determinismo do `BUILTIN_REF` | Duas passadas idênticas |
| Empates de arredondamento na quantização da entrada (`x/scale` com fração 0,5) | **0** em `X_test`. As regras "metade para par" e "metade para longe de zero" geram vetores idênticos |
| Operadores no resolver do TFLM incluído | os 6 presentes (§5) |
| API do `MicroInterpreter` incluído | `AllocateTensors()`, `Invoke()`, `input_tensor()`, `output_tensor()`, `arena_used_bytes()`, `initialization_status()` |
| Saída de log do TFLM | A biblioteca pré-compilada contém `debug_log.cc.obj` (`DebugLog`), que escreve no console. **No ESP32, o console é a UART0, a mesma do protocolo** (risco tratado em §9) |

## 3. Organização do código e preservação da Fase 1

- O **firmware aprovado na Fase 1 não é modificado.** `firmware/hil_node/` continua exatamente como no commit `b1a7f95`.
- A Fase 2 cria um **projeto novo, `firmware/hil_infer/`** (firmware 0.2.0): mesmo framework, a mesma plataforma fixada (`espressif32@8.0.0`) e a mesma estrutura PlatformIO. A dependência é a mesma, não há substituição de versão.
- A biblioteca `firmware/common/tvproto` recebe apenas **acréscimos** (constantes de novos tipos e `tv_crc32`). Nenhuma função ou constante existente muda. Teste objetivo: o `hil_node` recompilado deve ter **o mesmo tamanho de flash e RAM** de antes, e os testes C e Python da Fase 1 devem continuar passando.
- **Proposta (pede aprovação):** criar a tag git local `fase1-gate1` em `b1a7f95`. É uma operação não destrutiva e não envolve push.
- Commits locais pequenos, um por etapa (§12). **Nenhum `git push`.**

## 4. Contrato de dados: vetores de entrada

1. **Fonte:** `artefatos/dataset/X_test.npy`, apenas lido. Os 600 vetores são usados **exclusivamente** para equivalência numérica: não entram em calibração e não alteram parâmetros.
2. **Quantização (feita uma única vez no PC):** `q = clamp(round_half_away(x / scale) + zp, -128, 127)`, com `scale` e `zp` lidos do `.tflite` pelo Interpreter, não digitados. Escolhi "metade para longe de zero", a regra do TFLite, para consistência na Fase 4. Em `X_test` não há empates (§2).
3. Os vetores são gravados como **arquivo de entrada congelado**, `tests/gate2/vectors_int8.npz`, com o SHA-256 de cada conjunto. **Os mesmos bytes** vão para o Interpreter Python e para o ESP32. Nenhum dos lados requantiza nada.
4. **Conjuntos:**

| Conjunto | Nº | Propósito |
|---|---|---|
| `xtest` | 600 | dados reais quantizados |
| `edge` | 8 | todos −128; todos 127; todos 0; todos −1; alternância −128/127; rampa −128…58; rampa 127…−59; impulso único |
| `random` | 2 000 | int8 uniforme, semente fixa `20261127`, para cobrir caminhos de saturação ausentes nos dados reais. **Não são dados de treino nem de calibração.** *(Pede aprovação: incluir ou não.)* |

5. **Prova de que o ESP32 recebeu exatamente os mesmos 187 valores:** a resposta de `INFER_INT8` traz o **CRC-32 (IEEE) dos 187 bytes, calculado no dispositivo**. O host compara esse valor com o CRC-32 do vetor enviado, vetor por vetor. Isso é independente do CRC-16 do quadro.

## 5. Modelo embarcado e operadores

**Embutir o modelo:** o script `host/scripts/embed_model.py` lê `artefatos/modelo_cardiaco_int8.tflite` (só leitura) e gera `firmware/hil_infer/src/model_data.{h,cc}`:
- `alignas(16) const uint8_t g_model[11328]`;
- o SHA-256 esperado, como constante.

O script verifica que o array gerado é byte a byte igual ao arquivo.

**Identidade em tempo de execução:**
- no boot, o firmware calcula o SHA-256 do array em flash, usando o mbedTLS do core;
- se não coincidir com a constante, a inferência é desabilitada (`ERR_MODEL`);
- o hash de 64 caracteres é publicado como `model_id` em `GET_INFO` e em `EVT_BOOT`;
- **critério:** `model_id` = `a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be`.

**Operadores** (do `.tflite`, confirmados pelo Interpreter):

| # | Operador | Tipos | Disponível no resolver do TFLM 1.4.0 do core |
|---|---|---|---|
| 0 | `SHAPE` | int8 → int32 | sim (`AddShape`) |
| 1 | `STRIDED_SLICE` | int32 | sim (`AddStridedSlice`) |
| 2 | `PACK` | int32 | sim (`AddPack`) |
| 3 | `RESHAPE` | int8 | sim (`AddReshape`) |
| 4–6 | `FULLY_CONNECTED` | int8, pesos por canal, bias int32, ReLU fundida em 2 dos 3 | sim (`AddFullyConnected`). No ESP32 clássico usa `esp_nn_fully_connected_per_ch_s8_ansi` / `_s8_ansi` |
| 7 | `LOGISTIC` | int8 → int8 | sim (`AddLogistic`) |

Resolver: `tflite::MicroMutableOpResolver<6>`, com exatamente esses 6 registros. Falha de `AllocateTensors()` faz o firmware anunciar `ERR_MODEL` e é registrada.

**Confirmação definitiva da disponibilidade:** a etapa E3 (só build e alocação) precisa ligar o binário e terminar `AllocateTensors()` com sucesso **no hardware**, antes de qualquer comparação.

## 6. Extensões do protocolo (aditivas, versão continua 1)

Os quadros da Fase 1 não mudam. Os novos tipos ganham bits de capacidade. As mudanças serão documentadas em `PROTOCOL.md`.

**`INFER_INT8` (0x10):** requisição com exatamente 187 bytes (int8). Resposta `0x90`:

| Off | Tipo | Campo |
|---|---|---|
| 0 | u8 | status |
| 1 | i8 | `output_int8`, saída bruta do tensor (antes de desquantizar) |
| 2 | u32 | `latency_us`, só o `Invoke()` (`esp_timer_get_time`) |
| 6 | u32 | `latency_cycles`, só o `Invoke()` (contador de ciclos da CPU) |
| 10 | u32 | `input_crc32`, CRC-32 dos 187 bytes recebidos |
| 14 | u32 | `infer_seq`, contador de inferências executadas desde o boot |
| 18 | u8 ×8 | primeiros 8 bytes do SHA-256 do modelo (identifica o modelo em cada resultado) |

Erros:
- tamanho ≠ 187 → `ERR_BAD_PAYLOAD`, **sem inferência**;
- modelo inválido ou não alocado → `ERR_MODEL` (0x07, novo);
- `Invoke()` falhou → `ERR_INTERNAL`.

Retransmissão idêntica → resposta em cache, **sem reinferência**. O `infer_seq` permite provar isso.

**`GET_MODEL_INFO` (0x11), resposta `0x91`:**
- status;
- SHA-256 completo do modelo;
- versão do TFLM do core (string `"esp-tflite-micro 1.4.0"`);
- nº de operadores e de subgrafos;
- para a entrada e a saída: tipo, nº de dimensões, dimensões, `scale` (float32 bruto, 4 bytes LE) e `zero_point` (i32), **lidos do `TfLiteTensor` em execução**;
- tamanho configurado da arena e `arena_used_bytes()`;
- heap livre antes e depois da inicialização do interpretador;
- marca d'água da pilha da `loopTask`;
- contadores de mensagens do `DebugLog` (§9).

**`GET_STATUS`:** campos acrescentados **ao fim**: `infer_count` e `infer_errors`. O decodificador do host aceita respostas com ≥ 62 bytes, compatível com o firmware da Fase 1.

## 7. Comparação Python × ESP32

1. **Referência:** `host/tinyml_verify/reference.py` usa `tf.lite.Interpreter(model_path=artefatos/…, experimental_op_resolver_type=BUILTIN_REF)`. Para cada vetor congelado, registra o `output_int8` bruto. Antes da execução, também confere que o SHA-256 do arquivo é `a09bca37…`.
2. **Metadados:** o host compara os metadados lidos do ESP32 (`GET_MODEL_INFO`) com os do Interpreter, campo a campo: tipo, dimensões, os bits do `scale` em float32 e o `zero_point`.
3. **Execução:** para cada vetor, o host envia `INFER_INT8` e registra a resposta. Ele confere `input_crc32`, o prefixo do `model_id` e o `infer_seq`, que deve ser crescente sem saltos.
4. **Comparação:** sobre o **INT8 bruto**, `esp32_q == ref_q`. A desquantização `(q − zp)·scale` só aparece no relatório, como informação.
5. **Saídas:** `runs/gate2/<run_id>/comparison.csv` (vetor, conjunto, CRC, ref_q, esp_q, igual, latency_us, ciclos), `results.json` e `frames.jsonl.gz`.

**Se houver divergência, o procedimento é este, e nenhuma tolerância será proposta antes de concluí-lo:**
1. Confirmar o CRC-32 da entrada e os metadados. Se algo diferir, o problema está no transporte ou no modelo, não no cálculo.
2. Repetir o vetor e checar o determinismo dos dois lados.
3. Comparar as camadas intermediárias:
   - no PC, `experimental_preserve_all_tensors=True`;
   - no ESP32, um comando **temporário de diagnóstico**, que só é criado se for preciso e precisa de aprovação, lendo os tensores intermediários (o planejamento de memória do TFLM pode reaproveitar buffers, então a leitura teria de ser feita camada a camada).
4. Classificar a origem: requantização FC (ESP-NN ANSI × referência), LOGISTIC (implementação inteira do TFLM × TFLite) ou outra causa. Relatar o mecanismo, com evidência.

## 8. Medições

**Latência de inferência (no dispositivo):**
- `esp_timer_get_time()` (µs) e o contador de ciclos (resolução de ~4,2 ns a 240 MHz), em torno **apenas** de `Invoke()`;
- a frequência da CPU (240 MHz) é registrada via `GET_INFO`;
- estatísticas por conjunto: mínimo, mediana, p99, máximo e média; a **1ª inferência após o boot** é reportada à parte (cache da flash frio);
- **limitação a registrar:** a medida inclui interrupções que ocorrerem durante o `Invoke()`, como a ISR da UART recebendo o próximo quadro. Para quantificar isso, uma série extra mede vetores enviados um a um, sem tráfego simultâneo.

**Latência de ponta a ponta (no host):**
- RTT de `INFER_INT8`, que inclui USB/CH340 e serial;
- é reportada **separadamente** e nunca é chamada de "tempo de inferência".

**Memória:**

| Medida | Como |
|---|---|
| Flash e RAM estática | `pio run` e `xtensa-esp32-elf-size`. Comparação com o `hil_node` da Fase 1: o custo do TFLM e do modelo é a diferença |
| Tamanho do modelo em flash | símbolo `g_model` (`nm --size`) |
| Arena | configurada × `arena_used_bytes()`. A arena começa grande (32 KB), é medida e depois fixada com margem documentada |
| Heap | livre antes e depois de criar o interpretador, e mínimo desde o boot (`GET_STATUS`) |
| Pilha | `uxTaskGetStackHighWaterMark` da `loopTask` |

## 9. Risco: logs do TFLM na UART do protocolo

O `DebugLog` pré-compilado escreve no console, que é a UART0 do protocolo. **Mitigação proposta:**
- o firmware fornece seu próprio `DebugLog` (e o `DebugVsnprintf`, se a biblioteca o exigir), que grava num buffer circular em RAM e incrementa um contador. Nada é escrito na UART;
- pela semântica de ligação de bibliotecas estáticas, o objeto da biblioteca não é puxado se o símbolo já estiver definido. Isso será **confirmado pelo mapa de ligação**: `debug_log.cc.obj` não pode aparecer no `.map`;
- **teste objetivo:** durante toda a suíte do Gate 2, o parser do host deve contar **0 bytes estranhos ao protocolo depois do boot**;
- se a sobrescrita não for possível, o caso será reportado **antes** de buscar outra solução.

## 10. Testes e critérios objetivos

**Offline:**

| ID | Teste | Critério |
|---|---|---|
| O1 | `tv_crc32` em C e Python | âncora `"123456789"` → `0xCBF43926`; vetores compartilhados |
| O2 | Codificação e decodificação de `INFER_INT8` e `GET_MODEL_INFO` (Python), dispositivo simulado | testes passam |
| O3 | `embed_model.py` | array == bytes do `.tflite`; SHA-256 == `a09bca37…` |
| O4 | Geração de vetores e referência | duas execuções produzem arquivos com o mesmo SHA-256 |
| O5 | Testes da Fase 1 (C 46/46, Python 26/26) | continuam passando |

**Build:**

| ID | Teste | Critério |
|---|---|---|
| B1 | `hil_infer` compila sem avisos novos | sucesso; tamanhos registrados |
| B2 | `hil_node` (Fase 1) recompilado depois dos acréscimos em `tvproto` | **flash e RAM idênticas** às da Fase 1 |
| B3 | Mapa de ligação | `debug_log.cc.obj` ausente; `DebugLog` vem do firmware |

**Hardware (suíte `tv-hil gate2`, ESP32 real na COM5):**

| ID | Teste | Critério de aprovação |
|---|---|---|
| G01 | Boot e `GET_INFO` | fw 0.2.0; capacidades incluem `INFER_INT8` e `GET_MODEL_INFO`; `model_id` == SHA-256 do arquivo |
| G02 | `GET_MODEL_INFO` × Interpreter | entrada `[1,187,1]` int8, saída `[1,1]` int8; `scale` com **bits** iguais; zp iguais; `AllocateTensors` OK; arena usada ≤ configurada |
| G03 | Equivalência `xtest` | **600/600** `output_int8` iguais à referência; 600/600 `input_crc32` iguais |
| G04 | Equivalência `edge` e `random` | **100%** iguais (se aprovados) |
| G05 | Determinismo | 2ª passada do `xtest` e passada após reset: idênticas à 1ª |
| G06 | Erros de `INFER` | 186 e 188 bytes → `ERR_BAD_PAYLOAD` e `infer_count` inalterado; retransmissão idêntica → mesma resposta, `infer_seq` igual, `infer_count` +1 só uma vez |
| G07 | UART limpa | 0 bytes de lixo no host após o boot, durante toda a suíte; contador do `DebugLog` reportado |
| G08 | Medições registradas | latência (µs e ciclos) por vetor e estatísticas; 1ª inferência à parte; memória (§8); **sem limiar de aprovação**, por serem registros |
| G09 | Regressão da Fase 1 | a suíte da Fase 1 no `hil_infer` com os ajustes previstos (T02 aceita as novas capacidades; T05h, antes "reservado", agora usa um tipo ainda reservado, `START_ACQUISITION`) → 18/18 |

**O Gate 2 é aprovado se:** O1–O5, B1–B3 e G01–G09 passarem. **Qualquer divergência em G03–G05 reprova o gate** e dispara o procedimento de §7.

## 11. Limitações já conhecidas (serão registradas no relatório)

- O TFLM é fixado na 1.4.0, pré-compilado: não é possível desligar o ESP-NN nem instrumentar kernels sem migrar (gatilho de `PHASE2_MIGRATION_ANALYSIS.md` §6).
- Na equivalência, o oráculo é o TFLite Python, não o modelo float32. A comparação com float32 é da Fase 4.
- A latência medida inclui eventuais interrupções; a latência de ponta a ponta é dominada por USB e serial.
- Divergência de identificação do módulo (`DECISIONS.md`) segue aberta, sem impacto esperado.

## 12. Etapas de implementação (um commit local por etapa)

| Etapa | Conteúdo | Testes da etapa |
|---|---|---|
| E1 | `tvproto`: constantes novas, `ERR_MODEL`, `tv_crc32` (+ Python); `PROTOCOL.md` | O1, O5, B2 |
| E2 | `embed_model.py`, `make_vectors.py`, `reference.py`; vetores e referência congelados | O3, O4 |
| E3 | `hil_infer` mínimo: TFLM, resolver, arena, verificação de SHA-256, `DebugLog` próprio, `GET_MODEL_INFO`; **sem** `INFER` | B1, B3; no hardware: G01, G02, G07 parcial |
| E4 | `INFER_INT8` no firmware; cliente e suíte `gate2` | O2; no hardware: G03–G06 |
| E5 | Execução completa da suíte, regressão da Fase 1, `docs/PHASE2_REPORT.md` | G01–G09 |

Depois do E5, paro no Gate 2 e aguardo revisão.

## 13. Evidências para reprodução

- Vetores congelados e referência, com SHA-256 (`tests/gate2/`).
- `runs/gate2/<run_id>/`: `results.json`, `comparison.csv`, `frames.jsonl.gz`, `console.txt`, saída de `size` e trecho relevante do `.map`.
- Commit e `build_id` do firmware gravado, e SHA-256 do `firmware.bin` gravado.
- Comandos exatos e ambiente (`ENVIRONMENT.md`); script de verificação de consistência das evidências, análogo ao da Fase 1.

## 14. Pontos que pedem aprovação

1. Projeto novo `firmware/hil_infer/`, deixando `hil_node` intocado (§3).
2. Tag local `fase1-gate1` em `b1a7f95` (§3).
3. Incluir os conjuntos `edge` e `random` além do `xtest` (§4).
4. Extensões aditivas do protocolo mantendo a versão 1 (§6).
5. Sobrescrever o `DebugLog` para retirar os logs do TFLM da UART (§9).
