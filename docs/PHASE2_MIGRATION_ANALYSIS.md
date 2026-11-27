# TinyML-Verify — Fase 2: análise de stack (Arduino + PlatformIO × ESP-IDF) para o TFLite Micro

**Data:** 2026-11-27
**Natureza:** análise técnica. Nenhum firmware foi modificado, nenhuma dependência foi instalada e nenhuma inferência foi implementada.
**Status:** aguardando decisão da equipe (D-13).

## 1. Resumo e recomendação

**Recomendação: manter Arduino + PlatformIO na Fase 2 e usar o TFLite Micro oficial da Espressif (`esp-tflite-micro`) que já vem compilado dentro do core Arduino instalado.** Essa opção não exige instalar nada novo nem migrar o firmware da Fase 1.

O ponto decisivo foi verificado localmente. O pacote `framework-arduinoespressif32-esp32-libs 3.3.12`, fixado por `platform = espressif32@8.0.0`, foi compilado sobre o **ESP-IDF v5.5.5** e já inclui:
- `espressif__esp-tflite-micro` **1.4.0**;
- `espressif__esp-nn` **1.3.2**;
- os headers no caminho de include e o link (`-lespressif__esp-tflite-micro`) de toda build Arduino.

O resolver dessa biblioteca tem os **6 operadores** que o modelo exige.

A migração para ESP-IDF (opção C) fica como **alternativa documentada**, a ser acionada só se ocorrer algum dos gatilhos de §6. Usar o Arduino como componente do ESP-IDF (opção D) não se justifica agora.

## 2. Premissas verificadas

| Item | Valor | Como foi verificado |
|---|---|---|
| Chip | ESP32 clássico (Xtensa LX6), **D0WD-V3 rev. v3.1**, 2 núcleos, 240 MHz, flash de 4 MB | esptool + `GET_INFO`. O modelo comercial do módulo é WROOM-32D, e a divergência está em `DECISIONS.md`. Para toolchain e kernels, vale o chip |
| Modelo | `modelo_cardiaco_int8.tflite`, 11 328 B. Operadores: `SHAPE`, `STRIDED_SLICE`, `PACK`, `RESHAPE`, `FULLY_CONNECTED` ×3 (INT8, pesos por canal), `LOGISTIC` (INT8) | Interpreter do TF 2.22.0rc0 (`AUDIT_REPORT.md` §3) |
| Custo computacional | 187·32 + 32·16 + 16·1 = **6 512 MACs** por inferência | calculado |
| Firmware da Fase 1 | RAM estática 24 332 B (7,4% de 327 680), flash 269 072 B (20,5% da partição de app de 1 310 720) | saída do build de `firmware/hil_node` |
| Plataforma PlatformIO | `espressif32@8.0.0`. Arduino: core 3.3.12 sobre ESP-IDF **5.5.5**. ESP-IDF puro: `framework-espidf` **6.1.0** | `package.json`, `versions.txt` e `version.cmake` dos pacotes instalados |
| TFLM no core Arduino | `esp-tflite-micro 1.4.0`, `esp-nn 1.3.2`; `libespressif__esp-tflite-micro.a` (3,3 MB de arquivo; o linker só inclui os kernels usados); define `TF_LITE_STATIC_MEMORY` | `versions.txt`, `flags/includes`, `flags/ld_libs`, `flags/defines` |
| Resolver | `AddShape`, `AddStridedSlice`, `AddPack`, `AddReshape`, `AddFullyConnected` e `AddLogistic` presentes em `micro_mutable_op_resolver.h` da biblioteca incluída | leitura do header |
| ESP-NN no ESP32 clássico (biblioteca incluída) | FC usa `esp_nn_fully_connected_per_ch_s8_ansi` / `_s8_ansi`, ou seja, **C genérico**. Conv, depthwise e softmax usam `_opt`. LOGISTIC não passa pelo ESP-NN | símbolos referenciados na `.a` |
| Versão atual do componente | `esp-tflite-micro` **1.4.3** (registry, tag de 2026-11-10); requer ESP-IDF ≥ 5.1. A tabela de suporte do README vai até `release/v6.0` | GitHub e ESP Component Registry, consultados em 2026-11-27 |
| ESP-NN por chip | S3, P4 e S31 usam assembly. ESP32 e C3 recebem "generic optimisations". Não há medição de FC para o ESP32 clássico | README e `docs/performance.md` do esp-nn |
| Bibliotecas Arduino de terceiros | `Arduino_TensorFlowLite_ESP32` se declara "no longer recommended" e desatualizada, indicando o esp-tflite-micro do core. `Chirale_TensorFlowLite` é experimental e não foi testada no ESP32 clássico | README dos repositórios |

Pontos **não verificados** que influenciam a análise:
1. Se o `esp-tflite-micro 1.4.3` suporta o ESP-IDF **6.1**, que vem no `framework-espidf` da plataforma 8.0.0. O README lista até a 6.0.
2. Se o PlatformIO 6.2 / `espressif32@8.0.0` aceita `framework = arduino, espidf`.
3. Se, no `esp-tflite-micro 1.4.3`, o FC no ESP32 clássico usa outro caminho que não o ANSI.
4. O commit exato do TFLite Micro upstream em cada versão do componente: o README não informa.

## 3. Alternativas

| ID | Alternativa | Descrição |
|---|---|---|
| **A** | **Arduino + PlatformIO + `esp-tflite-micro` incluído no core** | Mesmo projeto e estrutura da Fase 1. Incluir os headers do TFLM, embutir o modelo como array `const` e registrar 6 operadores |
| B | Arduino + biblioteca TFLM de terceiros | Descartada: os autores não a recomendam ou ela é experimental; versões do TFLM desconhecidas; sem teste no ESP32 clássico |
| C | ESP-IDF puro via PlatformIO (`framework = espidf`) + `esp-tflite-micro` pelo Component Manager | Migração do firmware para as APIs do ESP-IDF (UART driver, `esp_timer`, etc.) |
| D | Arduino como componente do ESP-IDF | Projeto ESP-IDF com `arduino-esp32` como componente. Mantém a API Arduino com controle de `sdkconfig` |

## 4. Comparação

| Critério | A: Arduino + TFLM do core | C: ESP-IDF puro | D: Arduino como componente do ESP-IDF |
|---|---|---|---|
| **Compatibilidade com o ESP32 identificado** | Sim. A biblioteca foi compilada para `CONFIG_IDF_TARGET="esp32"`, e o mesmo core já roda o firmware da Fase 1 nesta placa | Sim no nível do chip. A build mínima com IDF 6.1.0 compilou na instalação. O suporte do `esp-tflite-micro` ao IDF 6.1 **não está documentado** (o README vai até 6.0) | Provável, mas a configuração é não trivial (ex.: `CONFIG_FREERTOS_HZ=1000`). O suporte multi-framework no PlatformIO não foi verificado |
| **Disponibilidade e manutenção do TFLM** | Componente oficial, na versão **1.4.0**, congelada com o core. Atualizar o TFLM exige outra versão da plataforma/core | Componente oficial, versão escolhida pelo projeto (atual 1.4.3), fixada por `idf_component.yml` + `dependencies.lock` | Igual a C |
| **Integração com o modelo INT8 existente** | Os 6 operadores existem no resolver. O modelo entra como array C gerado do `.tflite` original, sem conversão manual | Igual a A; o modelo e o código de inferência são os mesmos | Igual a A |
| **RAM e flash** | Firmware atual: 269 KB de flash de 1,31 MB de app e 24 KB de RAM estática. Sobram ~1 MB de flash e ~300 KB de heap. Modelo: 11,3 KB. A arena e o código dos kernels **serão medidos**, mas a ordem de grandeza (dezenas de KB) cabe com folga | A base do IDF é menor (o smoke test deu 142 KB de flash e 13,6 KB de RAM contra 269 KB e 24 KB do Arduino). A diferença de ~130 KB é irrelevante diante da folga disponível | A maior das três (IDF + camada Arduino) |
| **Desempenho de inferência** | 6 512 MACs. Mesmo em C genérico a 240 MHz, a ordem de grandeza esperada é de **dezenas a poucas centenas de µs** (estimativa, a confirmar com `latency_us` medido no dispositivo). Só a troca serial do vetor de 187 B leva ~55 ms de ida e volta (Fase 1), então o cálculo é desprezível na latência de ponta a ponta. FC no ESP32 clássico usa ESP-NN ANSI | Potencialmente igual. O ESP-NN para o ESP32 clássico não tem FC otimizado documentado, então não há ganho esperado para este modelo | Igual a C |
| **Complexidade de implementação** | **Baixa:** um arquivo do modelo, um módulo de inferência e o handler `INFER_INT8`. `tvproto` sem mudança | **Média/alta:** reescrever a camada de plataforma (`Serial` → `uart_driver_install`/`uart_read_bytes`, `millis` → `esp_timer`, `ESP.*` → `esp_flash_get_size`/`esp_get_free_heap_size`); `CMakeLists`, `sdkconfig` e `idf_component.yml`. `tvproto` (C puro) é reaproveitado | **Alta:** dois sistemas de configuração sobrepostos, integração do PlatformIO não verificada |
| **Impacto sobre o firmware da Fase 1** | Incremental: `firmware/hil_node` ganha um módulo. O protocolo, o cliente e os testes não mudam. A suíte da Fase 1 é reexecutada como regressão | Reescrita do `main.cpp` (ou novo projeto). A suíte da Fase 1 precisa passar de novo. Possível mudança de comportamento da UART (buffers, timing) a revalidar | Médio: `main.cpp` quase sem mudança, mas a build muda totalmente |
| **Manutenção e reprodução dos experimentos** | **Uma única versão fixada** (`espressif32@8.0.0`) determina core, IDF base, TFLM e ESP-NN, e tudo já está instalado. Limitação: a biblioteca é **pré-compilada**, então não dá para mudar opções Kconfig do TFLM (ex.: desligar o ESP-NN para comparar com o kernel de referência) nem aplicar patches | Controle total, com `dependencies.lock` versionado. Mais peças para fixar (plataforma, IDF, componente, `sdkconfig`). O par IDF 6.1 + componente não está validado | O pior caso: duas camadas de versão e de configuração |

## 5. Riscos que valem para qualquer opção

Estes riscos estão no centro do Gate 2 e **não** são resolvidos pela escolha de framework:

1. **Equivalência bit a bit TFLM × TFLite Python.** A referência no PC (TF 2.22.0rc0) usa por padrão o delegate XNNPACK. Para o Gate 2, a referência será o Interpreter com `BUILTIN_REF`. Pode haver diferença de ±1 LSB em `LOGISTIC` ou na requantização entre implementações (TFLite × TFLM × ESP-NN ANSI). Isso precisa ser **medido** em todo o `X_test` e explicado, não presumido.
2. **Versão do TFLM.** A opção A fixa o TFLM na 1.4.0. A versão precisa ser registrada em `GET_INFO` e nos logs, para que os resultados da Fase 2 fiquem atrelados a ela.
3. **Comparação ESP-NN × referência.** Na opção A não é possível compilar o FC sem ESP-NN para isolar uma diferença, caso apareça. Se for necessário, esse é um gatilho para C (§6).
4. **Arena.** O tamanho será determinado com `arena_used_bytes()` e registrado. Ele não será chutado.

## 6. Gatilhos para migrar para ESP-IDF (opção C)

Proponho migrar **somente** se, durante a Fase 2, ocorrer pelo menos um destes casos:
- a saída INT8 do ESP32 diverge da referência e a investigação exige recompilar o TFLM (ex.: desligar o ESP-NN ou instrumentar kernels);
- for preciso um operador ou correção que não existe na versão 1.4.0;
- for preciso ajustar uma opção de `sdkconfig` que o core pré-compilado não expõe (ex.: tick do FreeRTOS, configuração da UART, partições);
- houver restrição de flash ou RAM que a base do Arduino não comporte (improvável pelos números de §4).

Se a migração for necessária, recomendo fixar uma combinação documentada como suportada (ESP-IDF 5.5.x ou 6.0 com `esp-tflite-micro` ≥ 1.4.3) em vez do IDF 6.1, até que o suporte seja confirmado. Também recomendo manter `tvproto` e o cliente Python sem mudanças e repetir integralmente a suíte da Fase 1.

## 7. Plano proposto para a Fase 2 com a opção A (não executado; aguarda aprovação)

1. **Teste só de build:** compilar e ligar o modelo com os 6 operadores numa **nova versão** do `hil_node` (0.2.0), registrando flash, RAM e `arena_used_bytes()`. O firmware da Fase 1 fica preservado no commit `b1a7f95`.
2. Embutir o modelo como array C gerado por script a partir de `artefatos/modelo_cardiaco_int8.tflite`, sem modificar o original. Verificar o hash do array contra o arquivo, e usar o hash como `model_id` em `GET_INFO`.
3. Implementar `INFER_INT8`: 187 int8 de entrada; saída com `output_int8`, `latency_us` medido no dispositivo, `status` e `model_id`. Validar a entrada pelos metadados do tensor em tempo de execução (shape, tipo, scale, zp).
4. Escrever a referência no PC: Interpreter `BUILTIN_REF` sobre os mesmos vetores INT8.
5. Executar o critério do Gate 2: comparar a saída de todo o `X_test` (600 vetores), registrar cada divergência e explicá-la.
6. Rodar a regressão da suíte da Fase 1.

## 8. Decisão solicitada

- **D-13 (Fase 2):** aprovar a opção A (Arduino + `esp-tflite-micro 1.4.0` do core), com os gatilhos de migração de §6? Ou preferir C desde já?
- **Critério do Gate 2:** confirmar a proposta de que a saída INT8 do ESP32 deve ser **idêntica** à do TFLite Python `BUILTIN_REF` em 600/600 vetores, ou definir uma tolerância (ex.: ±1 LSB) com justificativa.
