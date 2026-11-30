# TinyML-Verify — Plano da Fase 3 (aquisição de sinais pelo ESP32)

**Data:** 2026-11-29. **Revisão 3** (mesmo dia): D3-01 e D3-02 definidos pela equipe; restrição operacional de trabalho **exclusivamente remoto**.

**Status:**
- **Direcionamento aprovado** (2026-11-29): firmware independente `hil_acq`; `hil_node`/`hil_infer` preservados; aquisição temporizada a 360 Hz; amostras brutas + LO± + timestamps + contadores de perda; extensões aditivas do protocolo; conversão para mV no host; testes sem voluntários; nenhuma inferência sobre sinal adquirido; modelo, dataset, pesos e pré-processamento intocados.
- **D3-01 definido:** **nenhum instrumento** utilizável nesta etapa (não há ninguém no local). **D3-02 definido:** OUTPUT → GPIO36, LO+ → GPIO32, LO− → GPIO33, 3.3V → 3V3, GND → GND.
- **Restrição operacional:** só acesso USB/serial remoto. Nenhuma alteração física, medição externa, conexão de fonte ou manipulação do AD8232.
- A Fase 3 é dividida em **Fase 3A** (remota: software, simulação e leitura do hardware por software) e **Fase 3B** (validação física, **pendente**, não iniciada e não planejada para execução agora).
- **A3, A4 e A7 continuam metas propostas** (§13). As partes que exigem instrumento passam para a Fase 3B e **não são flexibilizadas**: ficam registradas como "não verificadas".
- ~~Executado até agora: só a leitura das eFuses~~ — **Atualização 2026-11-29 (noite): Fase 3A EXECUTADA** (aprovada pela equipe). Resultados em `docs/PHASE3A_REPORT.md`: suíte remota 7/7; 6 × 10 min com 0 perdas e CRC igual; A1, A2, A2b, A2c, A5, A9, A11 atendidos; metas A3a e A4a atendidas pelo relógio do ESP32; A6a e A7r registrados. `hil_infer` restaurado e regressão do Gate 2 idêntica. **Fase 3B continua pendente** (A3b, A4b, A6b, A7, A8, A10, T3-F07).

Base: `fcf4013` (Gate 2 aprovado sob R1–R7, decisão F2-GATE em `DECISIONS.md`) + commits locais `4746c79`, `48cc53a`.

### Legendas

Estado das afirmações:

| Marca | Significado |
|---|---|
| **[IMPL]** | já implementado no repositório |
| **[TESTADO]** | efetivamente testado, com evidência em `runs/` ou nos relatórios |
| **[FONTE]** | verificado no código-fonte ou nos headers instalados nesta máquina |
| **[HIPÓTESE]** | hipótese técnica ou informação externa ainda não verificada no projeto |
| **[INFORMADO]** | informação da equipe, não verificável remotamente |

Tipo de validação (usado nos testes e critérios, §9):

| Marca | Significado | Prova o quê |
|---|---|---|
| **[SW]** | validação por software: compilação, análise estática, testes unitários no PC (C nativo no WSL e Python) | lógica do código, independente do hardware |
| **[SIM]** | simulação: entradas ADC simuladas, seja no PC (dispositivo simulado) ou **no próprio ESP32**, com um gerador determinístico de padrões no lugar do valor do ADC | caminho de dados, temporização, buffers, protocolo e integridade, sem depender do sinal analógico |
| **[HW-REMOTO]** | execução no ESP32 real, sem intervenção física: leitura do ADC e dos GPIOs **no estado atual do circuito** (AD8232 ligado, cabo de eletrodos desconectado), relógio interno, eFuses | comportamento real do firmware e do circuito no estado em que está |
| **[FÍSICA PENDENTE]** | exige instrumento, fonte ou alteração física | **não executado na Fase 3A**; vai para a Fase 3B |

---

## 0. Auditoria do estado atual

### 0.1 Repositório

- `origin/main` = `fcf4013`; local tem 2 commits a mais (`4746c79`, `48cc53a`), sem push. Tag `fase1-gate1` → `88fce3a`.
- **Não existe `README.md`** na raiz. As referências são `artefatos/docs/ESPECIFICACAO_TECNICA_TinyML_Verify.md` (D-11) e os relatórios em `docs/`.
- `artefatos/`: inalterado desde o baseline `5e44d7f`.

### 0.2 O que existe, por componente

| Componente | Estado | Marca |
|---|---|---|
| Protocolo binário v1 (`firmware/common/tvproto`, `host/tinyml_verify/protocol.py`) | SYNC, versão, tipo, `request_id`, tamanho, CRC-16; payload máx. 512 B. Tipos `0x20/0x21/0x22` **reservados**, respondem `ERR_UNSUPPORTED` | [IMPL] [TESTADO] |
| `firmware/hil_node` (Fase 1) | PING/INFO/STATUS; 18/18 em hardware | [IMPL] [TESTADO] |
| `firmware/hil_infer` (Fase 2) | inferência INT8 por vetor do host; build `dfb7484e`, **gravado na placa**; não lê ADC nem GPIOs do AD8232 | [IMPL] [TESTADO] |
| Cliente Python (`client.py`, `cli.py`) | `request_id`, retransmissão sem reexecução, reset por RTS, suítes `suite` e `gate2` | [IMPL] [TESTADO] |
| Vazão a 115 200 baud | ~10,5 kB/s úteis por sentido, 0 perdas em 5 min | [TESTADO] (Fase 1 §5) |
| `artefatos/ad8232-test` | diagnóstico a 10 Hz por `millis()`, texto, pinagem **antiga** (LO− GPIO4, LO+ GPIO2) | [IMPL], nunca executado neste projeto; **pinagem superada por D3-02** |
| Aquisição temporizada, exportação de amostras, LO± no protocolo | inexistente | Fase 3A |

### 0.3 Hardware e condições de operação

| Item | Situação | Marca |
|---|---|---|
| Módulo | ESP32-WROOM-32D (registro oficial D-18); chip D0WD-V3 v3.1 pelo esptool e pelas eFuses; divergência aberta | [TESTADO] (esptool, eFuses) |
| Conversor | CH340 na COM5 | [TESTADO] |
| **Pinagem AD8232 (D3-02)** | OUTPUT → **GPIO36**; LO+ → **GPIO32**; LO− → **GPIO33**; 3.3V → 3V3; GND → GND | [INFORMADO], não verificável remotamente por medição |
| Pino SDN do AD8232 | **não informado** na pinagem. Não se presume estado; se estiver flutuando, o comportamento depende da placa [HIPÓTESE: muitas placas têm resistor de pull-up no SDN] | a registrar como desconhecido |
| Cabo de eletrodos | **desconectado** do jack; nenhuma pessoa | [INFORMADO] |
| Instrumentos (D3-01) | **nenhum utilizável**: sem multímetro, gerador, osciloscópio, analisador lógico ou simulador de ECG, porque não há ninguém no local | [INFORMADO] |
| Intervenção física | **indisponível** nesta etapa: nenhum fio é alterado, nenhuma fonte é ligada | [INFORMADO] |
| Reset | possível por software (RTS do CH340, já usado nas Fases 1–2). Após uso do `espefuse`, foi necessário reset explícito por RTS (§12.1) | [TESTADO] |

Consequências da pinagem (D3-02) [FONTE, `adc_channel.h`]: GPIO36 = ADC1 canal 0; GPIO32 = ADC1 canal 4; GPIO33 = ADC1 canal 5. GPIO32/33 são GPIOs comuns com entrada digital, também ligados aos pinos do cristal de 32 kHz, que não é usado no `esp32dev` [HIPÓTESE, confirmar no `sdkconfig`]. A pinagem antiga com GPIO2 (pino de strapping) deixa de ser um risco.

### 0.4 ADC do ESP32 no SDK usado (IDF 5.5.5 do Arduino-ESP32 3.3.12)

[FONTE], headers instalados:
- resolução máxima de 12 bits; 4 atenuações; **modo contínuo (DMA) com mínimo de 20 kHz** (`SOC_ADC_SAMPLE_FREQ_THRES_LOW`), logo **360 Hz não é atingível diretamente no modo contínuo** (exigiria decimação, que é uma transformação);
- esquema de calibração **line fitting**; build com eFuse Vref e Two-Point habilitados.

[TESTADO], eFuses (§12): este chip tem **apenas Vref = 1 093 mV**; **não** tem Two-Point.

[HIPÓTESE], documentação da Espressif: com 11/12 dB a faixa recomendada é ~150–2 450 mV; o ADC do ESP32 clássico tem não linearidade e ruído relevantes.

---

## 1. Objetivo e escopo

**Objetivo da Fase 3A (remota):** implementar e validar, **sem intervenção física**, a aquisição temporizada de amostras do ADC no GPIO36 e dos estados LO± em GPIO32/33, com exportação bruta e reconstruível para o host, demonstrando por software, simulação e execução remota no ESP32 real: regularidade da temporização interna, ausência de perdas, integridade ponta a ponta e regressão das Fases 1–2.

**Dentro do escopo da Fase 3A:**
1. firmware `hil_acq` (aquisição a 360 Hz, buffer, blocos, protocolo), sem alterar `hil_node` nem `hil_infer`;
2. **fonte de amostras selecionável**: ADC real ou gerador determinístico de padrões de teste (§3.2), para provar integridade bit a bit;
3. testes [SW], [SIM] e [HW-REMOTO] (§9);
4. registro do estado atual do circuito (nível e ruído na saída do AD8232 com o cabo desconectado; estados de LO±), **rotulado como "AD8232 sem eletrodos", nunca como ECG**;
5. análise documental de compatibilidade com o MIT-BIH (§7), sem implementar transformação.

**Fase 3B (validação física, pendente, fora desta etapa):** caracterização do ADC com fontes conhecidas, exatidão do relógio com referência externa, jitter medido externamente, tabela completa de LO± com cabo conectado, ganho e banda do AD8232. **Não será iniciada sem aprovação e sem disponibilidade física.**

**Fora do escopo de toda a Fase 3:**
- aquisição em pessoas; apresentar sinal sintético ou padrão de teste como ECG;
- inferência sobre sinal adquirido (especificação §8; D-06 e D-07 continuam abertas);
- filtragem, normalização, detecção de pico R, janelamento em batimentos;
- alterações em modelo, dataset, pesos, TFLite Micro, `artefatos/`, resultados das Partes I e II;
- Fase 4 e CEGIS.

**Princípio:** aquisição e inferência são etapas distintas. Uma entrada analógica funcionando não demonstra compatibilidade com o domínio do modelo. Da mesma forma, **integridade do caminho de dados (provada na Fase 3A) não demonstra exatidão da medição analógica (pendente para a Fase 3B)**.

---

## 2. Arquitetura proposta (Fase 3A)

### 2.1 Firmware

Projeto novo **`firmware/hil_acq/`** (Arduino + PlatformIO, `espressif32@8.0.0`, mesma `tvproto`), sem TFLM.

```
 temporizador de hardware (360 Hz, acumulador fracionário)
        │ ISR: registra o instante e acorda a tarefa
        ▼
 tarefa de aquisição (prioridade alta, núcleo 1)
   ├─ marca de tempo esp_timer (µs)
   ├─ leitura oneshot ADC1 canal 0 (GPIO36)          ← sempre executada
   ├─ leitura digital de LO+ (GPIO32) e LO− (GPIO33)
   ├─ fonte = ADC: grava o código lido
   │  fonte = PADRÃO: grava o valor do gerador determinístico (§3.2)
   └─ grava no buffer circular (código u16, flags LO±, flag de fonte)
        ▼
 buffer circular em RAM (2 s = 720 amostras) ──► contador de overrun se cheio
        ▼
 tarefa de comunicação (núcleo 0)
   └─ blocos de N amostras → EVT_ACQ_BLOCK → UART 115 200
```

Escolhas:
- **Oneshot disparado por temporizador**, porque o modo contínuo exige ≥ 20 kHz [FONTE].
- **A leitura do ADC é feita também no modo PADRÃO**, para que a temporização e a carga de CPU sejam as mesmas do modo ADC. Só o valor transmitido muda.
- **Sem `delay()`** (especificação §7). Período por acumulador fracionário: alterna 2 777 e 2 778 µs, média de 2 777,78 µs = 360,000 Hz (D3-05).
- **Amostra bruta** em `u16` (12 bits úteis). Sem `analogReadMilliVolts` no fluxo. Conversão para mV **no host**, com os parâmetros de calibração exportados.
- **Regras de segurança em software** (§14.1): GPIO36, GPIO32 e GPIO33 configurados **somente como entrada**, sem pull-up/pull-down; o firmware **não** ativa o DAC (GPIO25/26), não roteia a referência interna para nenhum pino e não configura nenhum desses três pinos como saída. Verificado por análise estática (T3-S04).

### 2.2 Armazenamento

- No dispositivo: só o buffer circular; nada em flash.
- No host, por execução, em `runs/phase3/<run_id>/`: `samples.bin` (u16 LE contínuo), `lo.bin` (flags), `blocks.jsonl.gz` (metadados por bloco), `meta.json` (firmware, build_id, pinagem D3-02, atenuação, Vref, fonte ADC/PADRÃO, **rótulo da condição física: "AD8232 sem eletrodos, sem fonte externa"**, taxa nominal), `results.json`, `console.txt` e SHA-256 de tudo.

---

## 3. Estratégia de teste sem voluntários e sem intervenção física

### 3.1 Fontes de amostras disponíveis na Fase 3A

| ID | Fonte | Tipo | Para que serve | Limitação |
|---|---|---|---|---|
| S0 | ADC no GPIO36 no estado atual: AD8232 alimentado, cabo de eletrodos desconectado | [HW-REMOTO] | nível DC e ruído reais na entrada do ADC; estados LO±; estabilidade em 10 min | não é ECG; sem referência externa, a exatidão em mV é **desconhecida** |
| SP | gerador determinístico de padrões **dentro do firmware** (contador, LFSR de 12 bits, rampas e degraus com valores extremos 0 e 4095) | [SIM] no hardware real | integridade bit a bit ponta a ponta: perda, duplicação, reordenação, corrupção | não exercita o ADC; os valores não são sinais |
| SH | dispositivo simulado no PC (como nas Fases 1–2) e sequências ADC sintéticas | [SIM] no PC | cliente, parser, detecção de perdas e overrun simulados, conversão para mV | não exercita o firmware real |
| SN | testes nativos em C (WSL, gcc) do buffer circular, do montador de blocos e do acumulador de período | [SW] | lógica isolada, casos limites (wrap-around, buffer cheio, u32 do índice) | não exercita a temporização real |

Os padrões SP e as sequências SH são **padrões numéricos de teste**: não têm forma de ECG e não serão apresentados como sinais fisiológicos.

### 3.2 Gerador de padrões (SP)

- Selecionado no `SET_MODE_ACQUISITION` (fonte = PADRÃO, semente, tipo de padrão).
- O valor da amostra é uma **função pura do índice global da amostra** e da semente: `v = f(seed, k)`. O host recalcula `f` e compara **cada** amostra recebida, bit a bit.
- Qualquer perda, duplicação, reordenação ou corrupção vira divergência detectável **na amostra exata**, além dos mecanismos de §4.
- Cada bloco leva a flag de fonte; o host recusa misturar blocos de fontes diferentes numa mesma execução.

### 3.3 Fontes que passam para a Fase 3B (validação física pendente)

S1 (DC conhecido no pino), S2 (gerador), S3 (injeção atenuada no AD8232), S4 (DAC do ESP32 ligado por jumper ao GPIO36). Todas exigem instrumento ou alteração física. **Não fazem parte da Fase 3A.**

---

## 4. Integridade das amostras

| Mecanismo | Detecta | Tipo de validação |
|---|---|---|
| CRC-16 por quadro (protocolo v1) | corrupção na UART | [IMPL] [TESTADO] |
| **Índice da 1ª amostra (u32) e número de amostras** por bloco; continuidade exigida no host | blocos perdidos, duplicados, fora de ordem | [SW] [SIM] [HW-REMOTO] |
| **Contador de overrun** (buffer cheio) e **contador de atraso** (disparo perdido ou tarefa atrasada além de um período) | perdas no dispositivo | [SW] [HW-REMOTO] |
| **Padrão determinístico SP**, conferido amostra a amostra | qualquer alteração de valor no caminho dispositivo → host | [SIM] no hardware real |
| CRC-32 acumulado da sessão, enviado no `STOP_ACQUISITION` e recalculado no host | confirmação ponta a ponta do conteúdo inteiro | [SW] [HW-REMOTO] |
| Marca de tempo `esp_timer` do início de cada bloco; em modo diagnóstico, por amostra | regularidade da temporização interna e jitter de software | [HW-REMOTO] |
| Injeção de falhas no simulador do PC: bloco descartado, duplicado, bit trocado, overrun | eficácia dos detectores | [SIM] |

---

## 5. ADC: frequência, resolução e limitações

| Aspecto | Valor/análise | Marca |
|---|---|---|
| Frequência alvo | 360 Hz, igual ao MIT-BIH (`.hea`: `360`) | [FONTE] |
| Mecanismo | temporizador + oneshot (contínuo exige ≥ 20 kHz) | [FONTE] |
| Custo por amostra | dezenas de µs por conversão; folga de ~2,7 ms por período | [HIPÓTESE], medido em T3-H03 |
| Resolução | 12 bits (0–4095); MIT-BIH: 11 bits, 200 un/mV | [FONTE] |
| Faixa útil | ~150–2 450 mV com 11/12 dB | [HIPÓTESE] |
| Calibração disponível | só Vref = 1 093 mV (sem Two-Point) | [TESTADO] (§12) |
| Exatidão em mV | **desconhecida** sem referência externa; não pode ser estabelecida na Fase 3A | [FÍSICA PENDENTE] |
| Ruído | o desvio-padrão em S0 é mensurável remotamente, mas mistura ruído do ADC e da saída do AD8232, sem separação | [HW-REMOTO], com essa limitação |
| Vazão | 720 B/s de amostras; ~0,9 kB/s com blocos de 36 amostras, ~8% do link medido | [TESTADO] (Fase 1) + cálculo; confirmado em T3-H05 |

---

## 6. Comunicação com o cliente Python

Extensões **aditivas** do protocolo v1, mesmas regras da Fase 2 (nenhuma mudança de tamanho do `GET_STATUS`; clientes antigos continuam funcionando):

| Tipo | Nome | Direção | Conteúdo proposto |
|---|---|---|---|
| `0x20` | `SET_MODE_ACQUISITION` | H→D | fonte (ADC/PADRÃO, tipo e semente do padrão), atenuação, taxa nominal, amostras por bloco, modo diagnóstico (marca por amostra). Pinos **fixos** pela pinagem D3-02, reportados mas não configuráveis remotamente. Aceito só com a aquisição parada |
| `0x21` | `START_ACQUISITION` | H→D | id da sessão (u16), duração opcional; resposta com parâmetros efetivos, Vref e esquema de calibração disponíveis |
| `0x22` | `STOP_ACQUISITION` | H→D | resposta com totais: amostras, overruns, atrasos, CRC-32 acumulado, tempo decorrido |
| `0x23` (novo) | `GET_ACQ_STATUS` | H→D | contadores em tempo real, LO± atual |
| `0xC1` (novo) | `EVT_ACQ_BLOCK` | D→H | sessão, índice da 1ª amostra (u32), n, `t_us` (u64), flags (fonte, LO±), contadores, amostras u16 |

- Novo bit de capacidade em `GET_INFO`; `PROTOCOL.md` ganha §3.5.
- `EVT_ACQ_BLOCK` sem confirmação individual (D3-09); perda detectada e reportada.
- Cliente: `tv-hil acquire` e `tv-hil gate3a`, com testes offline e dispositivo simulado.
- A conversão código → mV no host usa a mesma fórmula do esquema line fitting com Vref, documentada e testada em [SW]. **O resultado é rotulado "mV estimado (calibração Vref, exatidão não verificada)".**

---

## 7. Compatibilidade entre o sinal adquirido e o pré-processamento MIT-BIH

### 7.1 O que o modelo recebeu no treino [FONTE]

Fontes: `artefatos/processar_dataset.py`, `x_mitdb/*.hea`, AUDIT §4.

1. `record.p_signal[:, 0]` lido por `wfdb`, **sem filtro, sem normalização, sem remoção de linha de base**.
2. Os `.hea` declaram `200(0)`: ganho de 200 un/mV com **baseline 0** em vez do `adczero = 1024`. Logo `p_signal = adc_MIT / 200`, com **offset DC artificial de ~5,12 mV**; média do treino ≈ 4,79 mV, faixa [1,515; 7,940].
3. Taxa de 360 Hz, 11 bits.
4. Canal 0 = **MLII** em 22 registros e **V5** no registro 114.
5. Janela de 187 amostras (~0,52 s) **centrada na anotação** dos cardiologistas (`idx − 93 … idx + 93`).
6. Quantização de entrada: `q = round(x / 0,030882) − 128`, faixa representável [0; 7,875] mV.

### 7.2 Diferenças em relação ao hardware

| Aspecto | MIT-BIH (treino) | ESP32 + AD8232 | Consequência |
|---|---|---|---|
| Grandeza | mV na entrada do registrador original | código ADC da tensão de saída do AD8232 (~0–3,3 V) | exige calibração de ganho com fonte conhecida (**Fase 3B**) |
| Ganho e linha de base | 200 un/mV; baseline zero forçado (+5,12 mV) | ganho do módulo [HIPÓTESE ~1 100]; referência ~Vcc/2 [HIPÓTESE] | o offset do treino é artefato de representação; reproduzi-lo é decisão D-06 |
| Banda analógica | registrador original [HIPÓTESE: ~0,1–100 Hz, documentação PhysioNet; não verificado] | filtros da placa [HIPÓTESE: ~0,5–40 Hz em placas comuns] | morfologia diferente; não corrigível sem filtro justificado |
| Derivação | MLII (V5 no 114) | depende dos eletrodos | sem eletrodos, indefinida |
| Resolução | 5 µV/LSB | ≈ 0,6–0,8 µV/LSB [HIPÓTESE, depende do ganho] | medir ruído real |
| Janelamento | centrado em anotação humana | fluxo contínuo, sem anotação | exigiria detector de R (fora do escopo) |
| Ruído | o do registro original | 60 Hz, ADC, USB | S0 dá uma medida parcial na Fase 3A |

### 7.3 Conclusão

O sinal adquirido **não** pode alimentar o modelo. Ganho/unidade, linha de base, banda e janelamento separam os domínios, e cada transformação exigiria justificativa e validação próprias. **Sem intervenção física, nem o ganho pode ser medido.** Logo, a Fase 3A não produz nenhum dado de compatibilidade além do registro de S0. D-06 e D-07 continuam abertas.

---

## 8. Riscos

| ID | Risco | Tipo | Impacto | Mitigação na Fase 3A |
|---|---|---|---|---|
| R3-01 | Fiação real diferente da informada (D3-02), sem possibilidade de conferir fisicamente | técnico | leituras sem sentido em S0 | **indícios por software**: em S0, nível DC compatível com a saída do AD8232 [HIPÓTESE ~Vcc/2] e LO± com nível estável. Resultado registrado como "consistente/inconsistente com a pinagem informada", **nunca como confirmação** |
| R3-02 | Sem instrumentos (D3-01) | técnico | exatidão analógica, relógio e jitter externos não verificáveis | metas externas passam para a Fase 3B como "não verificadas"; nada é flexibilizado |
| R3-03 | Firmware configurar por engano um pino ligado ao AD8232 como saída | técnico/segurança | contenção com as saídas do AD8232 | entradas sem pull; proibição de DAC e de saída nesses pinos; verificação estática T3-S04 |
| R3-04 | Jitter da tarefa (UART, outras ISRs) | técnico | amostragem irregular | ISR mínima, tarefa de alta prioridade no núcleo 1, medição interna A4a |
| R3-05 | Overrun quando o host atrasa a leitura | técnico | perdas | buffer de 2 s, contadores, critério 0 perdas |
| R3-06 | Placa sem resposta após uma operação (como após o `espefuse`) e sem ninguém para apertar o botão | operacional | execução remota bloqueada | reset por RTS no cliente (já testado); procedimento documentado; o `hil_acq` é gravado por `pio run -t upload` com reset automático |
| R3-07 | Gravação de firmware falhar no meio, sem acesso físico | operacional | placa sem firmware válido | o bootloader da ROM continua acessível pela UART [HIPÓTESE padrão do ESP32, reforçada por: `UART_DOWNLOAD_DIS` = False nas eFuses]; o `hil_infer` pode ser regravado a partir do build `dfb7484e` |
| R3-08 | Confundir padrão de teste ou S0 com ECG | **científico** | alegação falsa | rótulo obrigatório da fonte e da condição física em cada bloco, no `meta.json` e nos relatórios |
| R3-09 | Tomar integridade do caminho de dados como exatidão da medição | **científico** | conclusão indevida | separação explícita [SIM]/[HW-REMOTO] × [FÍSICA PENDENTE] em todos os resultados |
| R3-10 | Tomar "o ADC funciona" como "o sinal é compatível com o modelo" | **científico** | inferência inválida | inferência sobre sinal adquirido proibida (§1, §7.3) |
| R3-11 | SDN do AD8232 em estado desconhecido | técnico | AD8232 desligado ou em estado indefinido, com saída sem sentido | registrar S0 como está; não interpretar; pendente físico |
| R3-12 | Placa única | científico | resultados não generalizam | condição de validade declarada |

---

## 9. Testes e critérios de aceitação

### 9.1 Testes da Fase 3A

| ID | Teste | Tipo |
|---|---|---|
| T3-H00 | Leitura das eFuses de calibração (só leitura) — **executado, §12** | [HW-REMOTO] |
| T3-S01 | Build reprodutível do `hil_acq`; `hil_node` e `hil_infer` inalterados; `artefatos/` íntegro | [SW] |
| T3-S02 | Testes de protocolo: codificação C × Python dos novos quadros, vetores de referência, parser, troca de bits | [SW] |
| T3-S03 | Testes nativos (WSL) do buffer circular, do montador de blocos, do acumulador de período (média exata em 10⁶ períodos), do gerador de padrões (C × Python idênticos) | [SW] |
| T3-S04 | Análise estática: GPIO36/32/33 só como entrada; nenhuma chamada a DAC, a roteamento da referência interna nem `pinMode(…, OUTPUT)` nesses pinos (busca no código + mapa de ligação) | [SW] |
| T3-M01 | Dispositivo simulado no PC com injeção de falhas (perda, duplicação, reordenação, bit trocado, overrun): 100% detectado | [SIM] |
| T3-M02 | Conversão código → mV no host conferida contra a fórmula do esquema line fitting com Vref, em casos de teste | [SW] |
| T3-H01 | Padrão SP no ESP32 real: 3 execuções de 10 min (≥ 216 000 amostras cada), comparação amostra a amostra | [SIM] no hardware real |
| T3-H02 | Mesmas execuções: continuidade, 0 overruns, 0 atrasos, CRC-32 acumulado igual | [HW-REMOTO] |
| T3-H03 | Temporização interna: contador × `esp_timer`; modo diagnóstico com marca por amostra (A4a); custo de cada conversão | [HW-REMOTO] |
| T3-H04 | S0: 3 execuções de 10 min com fonte ADC; nível DC, desvio-padrão, histograma de códigos, estados LO± ao longo do tempo; mesmos critérios de integridade de T3-H02 | [HW-REMOTO] |
| T3-H05 | Vazão real com o formato final dos blocos (ocupação do link) | [HW-REMOTO] |
| T3-H06 | Regressão: suíte da Fase 1 (18/18) no `hil_acq`; regravação do `hil_infer` `dfb7484e` ao final e verificação por `GET_INFO`/`GET_MODEL_INFO` (e, opcionalmente, reexecução do `gate2`) | [HW-REMOTO] |

### 9.2 Testes da Fase 3B (validação física pendente — não executados)

T3-F01 exatidão do relógio com referência externa (A3b); T3-F02 jitter medido por GPIO com osciloscópio/analisador (A4b); T3-F03 curva DC do ADC com multímetro (A7); T3-F04 senoide de gerador (A8); T3-F05 tabela completa de LO± com cabo conectado e desconectado; T3-F06 ganho e banda do AD8232 com injeção atenuada (A10); T3-F07 confirmação física da pinagem D3-02 e do estado do SDN.

### 9.3 Critérios de aceitação

> **A3, A4 e A7 permanecem METAS PROPOSTAS** até a viabilidade ser demonstrada (§13). As partes que dependem de instrumento ficam **não verificadas** na Fase 3A, sem alteração dos limites. Nenhum limite será mudado sem proposta explícita à equipe.

**Fase 3A (remota):**

| ID | Critério | Tipo | Validação | Testes |
|---|---|---|---|---|
| A1 | Preservação: `artefatos/`, `hil_node`, `hil_infer`, modelo, dataset; build do `hil_acq` reprodutível com `build_id` limpo | aprovação | [SW] | T3-S01 |
| A2 | Protocolo: testes offline 100%; clientes das Fases 1 e 2 funcionando (falhas só por expectativas documentadas) | aprovação | [SW] [HW-REMOTO] | T3-S02, T3-H06 |
| A2b | Lógica de buffer, blocos, acumulador e gerador de padrões: testes nativos 100% | aprovação | [SW] | T3-S03 |
| A2c | Detectores de falha: 100% das falhas injetadas detectadas | aprovação | [SIM] | T3-M01 |
| A3a | Temporização interna: 0 disparos perdidos; taxa média pelo relógio do ESP32 = 360 Hz dentro de 1 ppm (quantização do acumulador); verificação grosseira pelo relógio do PC ≤ 1 000 ppm | **meta proposta** | [HW-REMOTO] | T3-H03 |
| A4a | Jitter de software (marca interna): p99 ≤ 50 µs, máximo ≤ 500 µs | **meta proposta** | [HW-REMOTO] | T3-H03 |
| A5 | **Integridade:** padrão SP 100% idêntico amostra a amostra; 0 perdas, 0 overruns, 0 atrasos, 0 erros de CRC, CRC-32 acumulado igual, nas 3 execuções SP e nas 3 execuções S0 | aprovação | [SIM] [HW-REMOTO] | T3-H01, T3-H02, T3-H04 |
| A6a | LO±: estados observados com o cabo **desconectado** registrados ao longo de 30 min, sem interpretação presumida | registro | [HW-REMOTO] | T3-H04 |
| A7r | S0: nível DC (código e mV estimado por Vref), desvio-padrão e histograma registrados, **rotulados "AD8232 sem eletrodos; exatidão em mV não verificada"** | registro | [HW-REMOTO] | T3-H04 |
| A9 | **Separação de domínios:** nenhuma inferência sobre sinal adquirido; nenhuma transformação no fluxo exportado; fonte e condição física rotuladas; [SW]/[SIM]/[HW-REMOTO]/[FÍSICA PENDENTE] separados no relatório | aprovação | revisão | relatório |
| A11 | Segurança em software: nenhum pino ligado ao AD8232 configurado como saída; DAC e roteamento de referência ausentes | aprovação | [SW] | T3-S04 |

**Fase 3B (pendente; não verificados na Fase 3A):** A3b (exatidão do relógio ≤ 100 ppm), A4b (jitter externo), A6b (tabela completa de LO±), A7 (A7a/A7b/A7c, §13.3), A8 (senoide ±0,1%), A10 (ganho e banda do AD8232).

**Formulação do resultado da Fase 3A, se aprovada:** "Aquisição a 360 Hz implementada e validada por software, simulação e execução remota no ESP32 real quanto a temporização interna, integridade e regressão. A exatidão analógica, a exatidão do relógio, o jitter externo e o comportamento do AD8232 com sinal **não foram verificados** (validação física pendente, Fase 3B)."

Se algum limite não for atingido, o resultado é preservado e reportado, sem ajuste do critério sem aprovação da equipe.

---

## 10. Decisões D3-01 a D3-12 (tabela consolidada, revisão 3)

Situação: **definida** = informada pela equipe; **aprovada** = coberta pelo direcionamento aprovado; **pendente** = aguarda decisão; **dependente de medição** = só fecha com dados.

| ID | Descrição | Proposta técnica | Justificativa | Consequências das alternativas | Dependência de hardware | Riscos | Recomendação | Situação |
|---|---|---|---|---|---|---|---|---|
| D3-01 | Equipamentos de teste | **Nenhum** nesta etapa; trabalho só remoto | informado pela equipe | — | — | metas analógicas e externas não verificáveis | Fase 3A sem instrumentos; Fase 3B quando houver disponibilidade física | **definida** (2026-11-29) |
| D3-02 | Pinagem AD8232↔ESP32 | OUTPUT GPIO36, LO+ GPIO32, LO− GPIO33, 3.3V→3V3, GND→GND; pinos fixos no firmware | informado pela equipe; GPIO2/4 descartados | — | fiação existente | fiação real diferente sem possibilidade de conferir (R3-01); SDN não informado (R3-11) | usar; registrar indícios de S0 sem tratá-los como confirmação | **definida** (2026-11-29); confirmação física → Fase 3B |
| D3-03 | Firmware independente `hil_acq` | projeto novo com a `tvproto`, sem TFLM | preserva `hil_infer` validado | estender `hil_infer` invalidaria o Gate 2 | — | duplicação de código comum (mitigada pela `tvproto`) | seguir | **aprovada** |
| D3-04 | Aquisição e inferência no mesmo firmware | não nesta fase | inferência sobre sinal adquirido proibida | coexistir agora: mais RAM/CPU e nenhum uso permitido | — | nenhum ao adiar | adiar para depois do Gate 3 | **pendente** |
| D3-05 | Geração do período de 360 Hz | temporizador com acumulador fracionário (2 777/2 778 µs) | média exata de 360 Hz | fixo 2 778 µs: −80 ppm sistemático | — | baixo | acumulador fracionário | **pendente** |
| D3-06 | Atenuação do ADC | 11/12 dB | saída do AD8232 em torno de ~Vcc/2 [HIPÓTESE] | 6 dB: mais linear, mas pode saturar [HIPÓTESE] | AD8232 | não linearidade; só Vref | 11/12 dB; o nível DC de S0 informa se outra atenuação é segura, **sem** mudar nada fisicamente | **dependente de medição** (S0, remota) |
| D3-07 | Injeção de sinal de teste no AD8232 (S3) | não na Fase 3A | exige intervenção física | — | jack, gerador | — | Fase 3B | **adiada (Fase 3B)** |
| D3-08 | DAC do ESP32 como fonte (S4) | não na Fase 3A | exige jumper físico GPIO25→GPIO36; com o AD8232 ligado ao GPIO36, causaria contenção | — | jumper | contenção de saídas | **proibido no firmware da Fase 3A** (T3-S04); reavaliar na Fase 3B | **adiada (Fase 3B)** |
| D3-09 | Blocos sem retransmissão | perda detectada pela continuidade e reportada | fluxo contínuo; 0 perdas medidas na Fase 1 | com retransmissão: mais RAM e lógica | — | nenhuma perda silenciosa | sem retransmissão | **pendente** |
| D3-10 | Limites de A3, A4, A7, A8 | A3a e A4a na Fase 3A (metas, §9.3); A3b, A4b, A7, A8 na Fase 3B | só o que é mensurável remotamente é avaliado agora | fixar limites sem medição piloto pode torná-los inviáveis | instrumentos para a parte 3B | critério inverificável | fechar A3a/A4a após piloto remoto; os demais na Fase 3B | **dependente de medição** |
| D3-11 | Baud rate | manter 115 200 | ~0,9 kB/s estimados contra ~10,5 kB/s medidos | aumentar: troca um parâmetro validado sem necessidade demonstrada | CH340 | nenhum previsto | manter; confirmar em T3-H05 | **dependente de medição** (remota) |
| D3-12 | Extensões do protocolo | tipos `0x20`–`0x23`, evento `0xC1` (§6), bit de capacidade, seleção de fonte ADC/PADRÃO | aditivas; não mudam `GET_STATUS` | protocolo separado: dois parsers | — | quebrar clientes antigos (mitigado por T3-H06) | seguir §6 | **aprovada em direção**; formato detalhado **pendente** |
| D-06 / D-07 | Conversão AD8232 → MIT-BIH; inferência pelo caminho analógico | — | fora da Fase 3 | — | — | — | manter abertas | **abertas** |

---

## 11. Sequência proposta para a Fase 3A (após aprovação)

| Etapa | Conteúdo | Tipo | Gravação no ESP32? |
|---|---|---|---|
| E3-1 | Protocolo: tipos novos na `tvproto` e no Python; testes T3-S02 | [SW] | não |
| E3-2 | Lógica comum (buffer, blocos, acumulador, padrões) com testes nativos T3-S03; dispositivo simulado e injeção de falhas T3-M01; conversão mV T3-M02 | [SW] [SIM] | não |
| E3-3 | Firmware `hil_acq`; build, análise estática T3-S01/T3-S04 | [SW] | não |
| E3-4 | Gravação remota do `hil_acq`; T3-H01 a T3-H05 | [SIM] [HW-REMOTO] | **sim** |
| E3-5 | Regressão T3-H06, incluindo **regravar o `hil_infer` `dfb7484e`** ao final; relatório `PHASE3A_REPORT.md`; parada no gate da Fase 3A | [HW-REMOTO] | sim |

Cada etapa em commit separado, sem push sem autorização. Nenhuma etapa altera `artefatos/`, `hil_node`, `hil_infer`, modelo, dataset ou TFLite Micro.

**Nota sobre a gravação remota (E3-4/E3-5):** gravar o `hil_acq` substitui temporariamente o `hil_infer` na flash da placa. O código e o binário do `hil_infer` continuam no repositório, e ele é regravado e conferido ao final (T3-H06). Isso exige sua aprovação explícita junto com este plano.

---

### 11.1 Notas de execução (Fase 3A aprovada em 2026-11-29)

Desvios de implementação em relação ao texto do plano, sem efeito nos critérios:
- **Núcleos invertidos:** a tarefa de aquisição e a interrupção do temporizador ficaram no **núcleo 0**; o `loop()` do Arduino (protocolo, UART e montagem de blocos) ficou no **núcleo 1**, onde o core já o executa. O plano dizia o contrário. O objetivo, separar a temporização da comunicação, continua atendido, e a interrupção da UART não divide núcleo com a do temporizador.
- **Biblioteca `tvacq` em `firmware/hil_acq/lib/`**, não em `firmware/common/`: assim `firmware/common` (usado por `hil_node` e `hil_infer`) não muda, e a verificação de evidências do Gate 2 continua válida.
- **Gravação só da região do app (`0x10000`)**: bootloader e partições do `hil_acq` são idênticos aos do `hil_infer` (`docs/PHASE3A_FLASH_PROCEDURE.md`).
- **D3-05** foi implementado como proposto (grade exata `LEAD + floor(k·10⁶/360)` µs, equivalente ao acumulador fracionário).

## 12. Leitura das eFuses de calibração do ADC (T3-H00, executado em 2026-11-29)

### 12.1 Comandos

Somente comandos de **leitura** do `espefuse` v5.4.0 (pacote `tool-esptool` do PlatformIO). Nenhum comando `burn-*`, `write-protect-*` ou `read-protect-*` foi executado.

```powershell
espefuse.exe --chip esp32 --port COM5 adc-info
espefuse.exe --chip esp32 --port COM5 summary
espefuse.exe --chip esp32 --port COM5 dump
espefuse.exe --chip esp32 --port COM5 check-error
```

Saídas completas, com o comando e o código de saída (0 em todos): `runs/phase3/efuse_20261129-190604/` (`adc-info.txt`, `summary.txt`, `dump.txt`, `check-error.txt`, `SHA256SUMS.txt`).

Efeito colateral observado: cada comando coloca a placa no modo de download. Ao final, a placa **não respondeu** ao `GET_MODEL_INFO` (timeout após 3 tentativas). Depois de um reset explícito por RTS (`tv-hil --reset info`), o firmware gravado voltou normalmente: `EVT_BOOT` com build `dfb7484e`, `model_id` `a09bca37…`, capacidade `INFER_INT8` ativa. Flash e eFuses não foram escritos.

### 12.2 Resultado (campos relevantes, transcritos das saídas)

| Campo | Valor lido | Bruto |
|---|---|---|
| `adc-info` | `ADC VRef calibration: 1093mV` | — |
| `ADC_VREF` (BLOCK0) | 1 093 mV | `0b10001` |
| `BLK3_PART_RESERVE` (BLOCK0) | False | `0b0` |
| BLOCK3 | 32 bytes zerados | `00…00` |
| `CODING_SCHEME` | NONE | `0b00` |
| `WR_DIS` / `RD_DIS` | 0 / 0 | — |
| `CHIP_VER_REV1` / `REV2` / `WAFER_VERSION_MINOR` | True / True / 1 → `WAFER_VERSION_MAJOR` = 3 | — |
| `CHIP_PACKAGE` | 1 | `0b001` |
| `UART_DOWNLOAD_DIS` | False | `0b0` |
| `MAC` | `a0:dd:6c:03:cd:00` (CRC OK) | igual ao esptool e ao `GET_INFO` |
| `check-error` | `No errors detected.` | — |
| `dump` BLOCK0 palavra 4 | `0000113a` | bits 0–7 = `0x3a` (`CLK8M_FREQ` = 58); bits 8–12 = `0x11` (`ADC_VREF`) |

### 12.3 Interpretação

1. **Vref de fábrica: 1 093 mV.** O campo de 5 bits `0b10001` está em sinal e magnitude: bit 4 = negativo, magnitude 1; em passos de 7 mV, 1 100 − 7 = **1 093 mV**. A decodificação manual a partir do `dump` coincide com o `espefuse`. [TESTADO]
2. **Não há Two-Point.** No ESP32, os valores TP ficam no BLOCK3 e são sinalizados por `BLK3_PART_RESERVE = 1`; aqui o bit é 0 e o BLOCK3 está vazio. [TESTADO]
3. O esquema line fitting do IDF 5.5.5 terá `ADC_CALI_LINE_FITTING_EFUSE_VAL_EFUSE_VREF` e **não** `EFUSE_TP` (enum em `adc_cali_scheme.h`). [FONTE; o retorno de `adc_cali_scheme_line_fitting_check_efuse()` no dispositivo será observado no `hil_acq`]
4. Revisão v3.1 e MAC iguais aos já registrados. As eFuses descrevem o chip, não o módulo; a divergência WROOM-32D × D0WD-V3 continua aberta.
5. `UART_DOWNLOAD_DIS = False`: o bootloader da ROM pela UART continua disponível, o que sustenta a recuperação remota em caso de gravação falha (R3-07).

### 12.4 Consequências para a calibração

- A conversão código → mV no host pode usar a caracterização por Vref = 1 093 mV (mesmo modelo do IDF), com os parâmetros exportados no `START_ACQUISITION`.
- Essa caracterização corrige essencialmente o ganho atribuído à referência interna; **não** corrige o offset por atenuação nem a não linearidade com 11/12 dB [HIPÓTESE, documentação Espressif].
- Sem TP, a calibração disponível é a mais fraca do ESP32. Uma curva própria da placa, medida com referência externa e aplicada no host, é a forma recomendada de converter para mV, mas **depende da Fase 3B**. Na Fase 3A, todo valor em mV é "estimado, exatidão não verificada".
- O build habilita `CONFIG_ADC_CALI_LUT_ENABLE`, e a API legada declara curvas de consulta; se e como o driver as usa com Vref e 11/12 dB **não foi verificado** (só os headers estão instalados).

### 12.5 Limitações

- O Vref é um único número medido pelo fabricante, em condições não documentadas aqui.
- Não informa ruído, não linearidade, efeito da impedância da fonte nem exatidão real em mV.
- Vale para este chip apenas.

---

## 13. Medição das metas A3, A4 e A7

### 13.1 Frequência efetiva de amostragem (A3)

| Grandeza | O que é | Como medir | Fase |
|---|---|---|---|
| **Regularidade do disparo** | o temporizador dispara uma vez por período nominal, sem disparos perdidos | contador de amostras × `esp_timer_get_time()`; contador de atrasos | **3A** [HW-REMOTO] |
| **Exatidão do relógio do ESP32** | erro do cristal de 40 MHz, em ppm | só com referência externa (frequencímetro, osciloscópio, FFT de senoide de gerador) | **3B** [FÍSICA PENDENTE] |
| **Relógio do computador** | erro próprio (dezenas de ppm sem NTP [HIPÓTESE]) e atraso variável da USB/SO | contador do dispositivo × chegada no host, regressão em ≥ 10 min | **3A**, só como verificação grosseira |

Contador e `esp_timer` usam o mesmo relógio: a razão entre eles é exata por construção e **não mede a exatidão do cristal**, só a ausência de disparos perdidos. Pelo host, com variação de chegada de ±10 ms [HIPÓTESE, medir] em 600 s, a incerteza da taxa é ~17 ppm, somada ao erro desconhecido do relógio do PC. Por isso o limite pelo host é 1 000 ppm (só detecta erro grosseiro).

- **A3a (Fase 3A):** 0 disparos perdidos; taxa média pelo relógio do ESP32 = 360 Hz dentro de 1 ppm; host ≤ 1 000 ppm.
- **A3b (Fase 3B):** exatidão ≤ 100 ppm com instrumento de incerteza ≤ 30 ppm. Base da meta: cristais de 40 MHz comuns têm tolerância de algumas dezenas de ppm [HIPÓTESE]. **Na Fase 3A fica "não verificado"**; o limite não é relaxado.

### 13.2 Jitter entre amostras (A4)

| Método | Mede | Fase | Limitação |
|---|---|---|---|
| **A4a**: `esp_timer_get_time()` imediatamente antes da conversão, em modo diagnóstico (marca por amostra) | latência de software (ISR → tarefa → início da leitura) | **3A** [HW-REMOTO] | mesmo relógio; não vê o atraso interno da conversão nem o jitter do próprio `esp_timer` |
| **A4b**: GPIO alternado no início de cada conversão, medido com osciloscópio/analisador | instante físico, independente do software | **3B** [FÍSICA PENDENTE] | exige instrumento; e um GPIO livre (GPIO36/32/33 **não** podem ser usados, porque estão ligados ao AD8232) |

Estatística: intervalos sucessivos e desvio da grade ideal; p50, p99, p99,9 e máximo, por execução de 10 min.

Justificativa de p99 ≤ 50 µs: o erro de amplitude causado por jitter σ numa componente de frequência f é ~2π·f·σ. Com 50 µs: 0,47% a 15 Hz (faixa de maior energia do QRS [HIPÓTESE]) e 1,3% a 40 Hz (corte superior típico das placas AD8232 [HIPÓTESE]). O máximo de 500 µs detecta bloqueios da tarefa.

Viabilidade: será demonstrada numa medição piloto remota (A4a). Se p99 > 50 µs, a alternativa fundamentada é disparar a leitura dentro da ISR do temporizador [HIPÓTESE: permitido no IDF 5.5.5 se configurado; verificar], **não** relaxar o limite.

### 13.3 Erro do ADC (A7) e a meta de ±20 mV — **inteiramente Fase 3B**

Sem multímetro nem fonte de referência, **nenhuma** forma de A7 é verificável remotamente. Na Fase 3A só é feito o registro A7r (S0), sem afirmação de exatidão.

Para a Fase 3B, os fatores e a proposta continuam:
1. a calibração disponível é só Vref (§12): o offset não é corrigido por eFuse;
2. não linearidade com 11/12 dB, maior perto de 150 mV e acima de ~2 V [HIPÓTESE];
3. a incerteza do instrumento precisa ser ≤ 1/3 da meta (≤ ~7 mV para ±20 mV); um multímetro portátil comum dá cerca de ±10 mV a 2 V [HIPÓTESE, depende do modelo];
4. o ruído é reportado separadamente da média.

Proposta para a Fase 3B (sem substituir A7 sem aprovação): **A7a** curva registrada com incerteza do instrumento declarada; **A7b** ≤ ±20 mV, avaliada só com instrumento adequado; **A7c** ganho incremental com erro ≤ ±2% em ±500 mV em torno do nível DC da saída do AD8232. Se A7b falhar só com Vref, a alternativa é uma calibração própria da placa aplicada no host, reavaliada com níveis independentes; o resultado com Vref continua reportado.

---

## 14. Segurança elétrica

### 14.1 Fase 3A (remota): regras de software

Nenhuma conexão física é feita. Os riscos elétricos possíveis vêm do **firmware**:
1. GPIO36, GPIO32 e GPIO33 estão ligados às saídas do AD8232 (D3-02): o firmware os configura **somente como entrada**, sem pull-up/pull-down, e nunca como saída.
2. O firmware **não** ativa o DAC (GPIO25/26) nem roteia a referência interna do ADC para nenhum pino.
3. Nenhum outro GPIO é configurado como saída, exceto os usados pela UART0.
4. Verificação: análise estática do código e do mapa de ligação (T3-S04, critério A11).

### 14.2 Fase 3B (física): faixa elétrica permitida no pino ADC (GPIO36)

| Limite | Valor | Origem |
|---|---|---|
| Mínimo | **0 V**, nunca negativo | regra do plano; limite absoluto do datasheet ≈ −0,3 V [HIPÓTESE, confirmar] |
| Faixa de trabalho | **0,15–2,45 V** (11/12 dB) | [HIPÓTESE, documentação Espressif] |
| Máximo absoluto | **≤ 3,3 V**; nunca acima de VDD + 0,3 V | [HIPÓTESE, datasheet] |
| Pino | GPIO36 só entrada, sem pull | [FONTE] |

### 14.3 Fase 3B: regras para qualquer fonte externa

1. GND comum ligado antes do sinal.
2. Placa alimentada antes do sinal; sinal desligado antes da placa (evita alimentar o chip pelos diodos de proteção).
3. Resistor de 1 kΩ em série com o GPIO36 e capacitor de 100 nF ao GND junto ao pino (polo em ~1,6 kHz, desprezível abaixo de 180 Hz), registrados como parte do dispositivo de teste.
4. Medir a saída da fonte/gerador **antes** de conectar: mínimo ≥ 0,15 V, máximo ≤ 2,45 V, nunca negativo.
5. Gerador configurado para 50 Ω entrega **o dobro** da tensão indicada numa carga de alta impedância: configurar "High-Z" ou medir.
6. Notebook na bateria durante testes com gerador ligado à rede (laço de terra).
7. **Desconectar a saída do AD8232 do GPIO36** durante injeção direta (S1, S2, S4), para evitar contenção.
8. Divisor do 3V3 com resistor fixo em série com o potenciômetro, limitando a faixa a 0–2,45 V.
9. DAC do ESP32 (S4): código ≤ 189 (≈ 2,44 V [HIPÓTESE, ~12,9 mV/passo]) e 1 kΩ em série.

### 14.4 Fase 3B: injeção direta no ADC × injeção pelo AD8232

| Aspecto | Direto no ADC (S1, S2, S4) | Pelo AD8232 (S3) |
|---|---|---|
| Nível do sinal | centenas de mV a ~2 V | **mV**: o ganho do módulo [HIPÓTESE ~1 100] satura a saída com poucos mV |
| Condicionamento | resistor série + capacitor (§14.3) | atenuador ≥ 1000:1 (p.ex. 1 MΩ : 1 kΩ) até RA/LA; RL na referência; modo comum dentro dos 3,3 V |
| O que caracteriza | ADC do ESP32 | conjunto AD8232 + ADC |
| Pessoas | nenhuma | **nenhuma** |
| Requisitos | §14.2–14.3 | §14.2–14.3 + jack/cabo montados + tensões verificadas antes de ligar |
