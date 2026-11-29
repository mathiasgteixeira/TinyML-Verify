# TinyML-Verify — Plano da Fase 3 (aquisição de sinais pelo ESP32)

**Data:** 2026-11-29. **Revisão 2** (mesmo dia), após a aprovação condicionada da equipe.

**Status:**
- **Direcionamento aprovado** (§1–§2): firmware independente `hil_acq`, preservação de `hil_node`/`hil_infer`, aquisição temporizada a 360 Hz, amostras brutas + LO± + timestamps + contadores, extensões aditivas do protocolo, conversão para mV no host, testes sem voluntários, nenhuma inferência sobre sinal adquirido, modelo/dataset/pré-processamento intocados.
- **Decisões D3-01 a D3-12:** situação individual em §10. D3-01 e D3-02 **não** estão resolvidas.
- **A3, A4 e A7 são metas propostas**, não critérios aprovados, até que a viabilidade seja demonstrada (§13).
- **Atividade executada:** só a leitura das eFuses de calibração do ADC (§12). **Nenhum firmware da Fase 3 foi implementado.**

Base: estado do repositório em `fcf4013` (Gate 2 aprovado sob R1–R7, decisão F2-GATE em `DECISIONS.md`).

Legenda usada em todo o documento:

| Marca | Significado |
|---|---|
| **[IMPL]** | já implementado no repositório |
| **[TESTADO]** | efetivamente testado, com evidência em `runs/` ou nos relatórios |
| **[FONTE]** | verificado no código-fonte ou nos headers instalados nesta máquina, sem teste em hardware |
| **[HIPÓTESE]** | hipótese técnica ou informação externa ainda não verificada no projeto |
| **[F3]** | será desenvolvido na Fase 3, se aprovado |

---

## 0. Auditoria do estado atual

### 0.1 Repositório

- `main` local = `origin/main` = `fcf4013`; tag `fase1-gate1` → `88fce3a`. Árvore limpa, exceto o registro da aprovação do Gate 2 em `DECISIONS.md` (commit local junto com este plano).
- **Não existe `README.md`** na raiz. As referências são `artefatos/docs/ESPECIFICACAO_TECNICA_TinyML_Verify.md` (D-11) e os relatórios em `docs/`.
- `artefatos/`: inalterado desde o baseline `5e44d7f` (`git diff 5e44d7f HEAD -- artefatos` vazio).

### 0.2 O que existe, por componente

| Componente | Estado | Marca |
|---|---|---|
| Protocolo binário v1 (`firmware/common/tvproto`, `host/tinyml_verify/protocol.py`) | quadros com SYNC, versão, tipo, `request_id`, tamanho, CRC-16; payload máx. 512 B. Tipos `0x20/0x21/0x22` (`SET_MODE_ACQUISITION`, `START_ACQUISITION`, `STOP_ACQUISITION`) **reservados**, respondem `ERR_UNSUPPORTED` | [IMPL] [TESTADO] |
| `firmware/hil_node` (Fase 1) | PING/INFO/STATUS; 18/18 em hardware | [IMPL] [TESTADO] |
| `firmware/hil_infer` (Fase 2) | inferência INT8 por vetor enviado pelo host; build `dfb7484e`; **não lê ADC nem GPIO do AD8232** | [IMPL] [TESTADO] |
| Cliente Python (`client.py`, `cli.py`) | `request_id`, retransmissão sem reexecução, suítes `suite` e `gate2` | [IMPL] [TESTADO] |
| Vazão serial a 115 200 baud | ~10,5 kB/s úteis por sentido, 0 perdas em 5 min (Fase 1 §5) | [TESTADO] |
| `artefatos/ad8232-test` | diagnóstico a 10 Hz por `millis()`, texto, OUTPUT GPIO36, LO− GPIO4, LO+ GPIO2, `ADC_11db`, 12 bits | [IMPL] **nunca executado neste projeto** |
| Aquisição temporizada, exportação de amostras, LO± no protocolo | inexistente | [F3] |

### 0.3 Hardware disponível

| Item | Situação | Marca |
|---|---|---|
| Módulo | ESP32-WROOM-32D (registro oficial D-18); chip D0WD-V3 v3.1 pelo esptool; divergência aberta | [TESTADO] (esptool) |
| Conversor | CH340 na COM5 | [TESTADO] |
| AD8232 | disponível; **cabo/jack de eletrodos não conectado**; nenhum voluntário | informação da equipe |
| Ligações AD8232 ↔ ESP32 | **não documentadas no repositório**. O único registro é a pinagem do `ad8232-test` (GPIO36/4/2). A especificação prefere LO+ GPIO32 e LO− GPIO33. Não se sabe quais fios estão de fato ligados | [HIPÓTESE] → decisão D3-02 |
| Equipamentos de teste (gerador, multímetro, osciloscópio, simulador de ECG) | **desconhecido** | decisão D3-01 |

### 0.4 ADC do ESP32 na versão do SDK usada (IDF 5.5.5 do Arduino-ESP32 3.3.12)

Verificado nos headers instalados (`framework-arduinoespressif32-esp32-libs`) [FONTE]:
- `adc_channel.h`: GPIO36 = **ADC1 canal 0**; GPIO32 = ADC1 canal 4; GPIO33 = ADC1 canal 5. Todos em ADC1, que não conflita com o Wi-Fi (o Wi-Fi não é usado).
- `soc_caps.h`: resolução máxima **12 bits**; 4 atenuações; **modo contínuo (DMA) com frequência mínima de 20 kHz** (`SOC_ADC_SAMPLE_FREQ_THRES_LOW`). Portanto **360 Hz não é atingível diretamente no modo contínuo**; exigiria decimação, que é uma transformação do sinal.
- `sdkconfig`: calibração por eFuse Vref e Two-Point habilitadas no build (`CONFIG_ADC_CALI_EFUSE_VREF_ENABLE`, `..._TP_ENABLE`). Esquema disponível no ESP32: **line fitting** (`adc_cali_schemes.h`).
- **Leitura das eFuses (T3-00, executado em 2026-11-29, §12):** este chip tem **apenas Vref de fábrica = 1 093 mV**; **não** tem valores Two-Point. [TESTADO]

[HIPÓTESE], da documentação da Espressif, a confirmar na versão usada:
- com atenuação de 11/12 dB, a faixa recomendada é ~150–2 450 mV; fora dela a não linearidade cresce;
- o ADC do ESP32 clássico tem não linearidade e ruído conhecidos (vários LSB); a calibração por eFuse corrige ganho/offset, não a não linearidade toda.

---

## 1. Objetivo e escopo

**Objetivo:** implementar e caracterizar a **aquisição** temporizada de amostras do ADC do ESP32 na saída do AD8232 (ou de uma fonte de teste no mesmo pino), com exportação **bruta e reconstruível** para o host, medindo taxa efetiva, perdas e integridade (Gate 3 da especificação, §10).

**Dentro do escopo [F3]:**
1. aquisição a 360 Hz por temporizador, em firmware novo, sem alterar `hil_node` nem `hil_infer`;
2. leitura e reporte de LO+ e LO−;
3. exportação de amostras brutas (código do ADC, 12 bits) com contador de sequência, marcas de tempo e contadores de overrun;
4. caracterização do ADC com fontes elétricas de teste conhecidas;
5. análise documental de compatibilidade com o pré-processamento do MIT-BIH (§7), **sem** implementar transformação.

**Fora do escopo:**
- aquisição em pessoas; nenhum sinal sintético será apresentado como ECG fisiológico;
- **inferência sobre sinal adquirido** (bloqueador da especificação §8, decisões D-06 e D-07 continuam abertas);
- filtragem, normalização, detecção de pico R, janelamento em batimentos;
- alterações em modelo, dataset, pesos, TFLite Micro, `artefatos/`, resultados das Partes I e II;
- Fase 4 (P4) e CEGIS.

**Princípio:** aquisição e inferência são etapas distintas. Uma entrada analógica funcionando **não** demonstra compatibilidade com o domínio do modelo.

---

## 2. Arquitetura proposta [F3]

### 2.1 Firmware

Projeto novo **`firmware/hil_acq/`** (Arduino + PlatformIO, `espressif32@8.0.0`, mesma `tvproto`). `hil_node` e `hil_infer` ficam intactos. A inferência **não** é incluída nesta fase (decisão D3-03).

```
 temporizador de hardware (360 Hz)
        │ ISR: só registra o instante e acorda a tarefa
        ▼
 tarefa de aquisição (prioridade alta, núcleo 1)
   ├─ adc_oneshot_read (ADC1, canal configurável; padrão GPIO36)
   ├─ leitura LO+ / LO− (GPIOs configuráveis)
   └─ grava (código, flags LO) no buffer circular de amostras
        ▼
 buffer circular em RAM (p.ex. 2 s = 720 amostras)  ──► contador de overrun se cheio
        ▼
 tarefa de comunicação (núcleo 0)
   └─ monta blocos de N amostras → quadro EVT_ACQ_BLOCK → UART 115 200
```

Escolhas e justificativas:
- **Oneshot disparado por temporizador**, não modo contínuo: o modo contínuo do ESP32 exige ≥ 20 kHz [FONTE], e chegar a 360 Hz exigiria decimar (transformação não justificada).
- **Sem `delay()`** (RNF, especificação §7). O período de 360 Hz é 2 777,78 µs, não inteiro. Proposta: temporizador com acumulador fracionário (alternância 2 777/2 778 µs) para média exata de 360 Hz, ou período fixo de 2 778 µs (359,97 Hz; erro de −80 ppm). Decisão D3-05.
- **Amostra bruta**: código de 12 bits em `u16`; nada de `analogReadMilliVolts` no fluxo (no `ad8232-test` o código bruto e os mV vinham de **conversões diferentes** — AUDIT §7). A conversão para mV é feita **no host**, com os parâmetros de calibração exportados pelo dispositivo (RF-04).
- **Atenuação**: 11/12 dB por padrão (como o `ad8232-test`), configurável. Decisão D3-06.

### 2.2 Armazenamento

- No dispositivo: apenas o buffer circular; nada em flash.
- No host: cada execução em `runs/phase3/<run_id>/` com `samples.bin` (u16 LE contínuo), `blocks.jsonl.gz` (metadados por bloco), `meta.json` (firmware, build_id, pinos, atenuação, calibração, taxa nominal, relógio do host), `results.json`, `console.txt`, SHA-256 de todos os arquivos. Os arquivos são suficientes para reconstruir o sinal recebido sem o dispositivo.

---

## 3. Estratégia de teste sem voluntários

Nenhum teste usa pessoas. Fontes classificadas por tipo. Todo sinal injetado é rotulado como **sinal de teste elétrico**, nunca como ECG.

| ID | Fonte | Onde é injetada | Objetivo | Requisito |
|---|---|---|---|---|
| S0 | nenhuma (AD8232 com cabo desconectado) | — | LO± em condição de eletrodos soltos; ruído de saída; estabilidade de 10 min | já disponível |
| S1 | tensões DC conhecidas (divisor resistivo do 3V3, medido com multímetro) | **direto no pino ADC**, AD8232 desligado do pino | linearidade, offset, ganho e ruído do ADC; comparação com calibração eFuse | multímetro, resistores (D3-01) |
| S2 | senoide/quadrada de gerador de funções (offset dentro de 150–2 450 mV) | direto no pino ADC | frequência efetiva de amostragem (FFT), ausência de lacunas, resposta dinâmica | gerador (D3-01) |
| S3 | gerador com **atenuador resistivo** para nível de mV, ou simulador de ECG/paciente | **entrada do AD8232** (RA/LA/RL), após conectar o jack/cabo | ganho e banda do conjunto AD8232 + ADC | decisão D3-07: exige montar o jack e confirmar segurança elétrica |
| S4 (auxiliar) | DAC do próprio ESP32 (GPIO25/26, 8 bits) ou segundo microcontrolador | pino ADC | alternativa se não houver gerador | aceitável só como **auxiliar** (erros correlacionados no mesmo chip); decisão D3-08 |

Formas de onda tipo ECG reproduzidas por gerador ou simulador, se usadas, serão sempre registradas como **sinais sintéticos de teste**, com a origem e os parâmetros no `meta.json`.

Segurança (especificação §12): toda bancada alimentada pelo USB do notebook; nenhuma pessoa conectada; sem conexão do gerador à rede sem isolamento avaliado se ele for ligado ao AD8232.

---

## 4. Integridade das amostras

| Mecanismo | Detecta | Onde |
|---|---|---|
| CRC-16 por quadro (protocolo v1) | corrupção na UART | já existe [IMPL] |
| **Índice da primeira amostra (u32) e número de amostras** em cada bloco | blocos perdidos, duplicados ou fora de ordem; o host exige continuidade exata | [F3] |
| **Contador de overrun** (amostras descartadas por buffer cheio) e **contador de atraso** (disparo do temporizador perdido ou tarefa atrasada além de um período) | perdas no dispositivo | [F3] |
| Marca de tempo `esp_timer` (µs) do início de cada bloco | taxa efetiva e jitter no relógio do dispositivo | [F3] |
| CRC-32 do bloco de amostras, ecoado no `GET_ACQ_STATUS` final ou acumulado na sessão | confirmação ponta a ponta do conteúdo acumulado | [F3] |
| Comparação contador do dispositivo × relógio do host ao longo de ≥ 10 min | deriva do relógio e perdas não contadas | [F3] |
| Sinais conhecidos (S1, S2) | erro de valor, saturação, lacunas visíveis | [F3] |
| Modo diagnóstico com marca de tempo **por amostra** | jitter de amostragem (p50/p99/máx do intervalo) | [F3], só em execuções de caracterização |

---

## 5. ADC: frequência, resolução, limitações

| Aspecto | Valor/análise | Marca |
|---|---|---|
| Frequência alvo | 360 Hz, igual ao MIT-BIH (`.hea`: `360`) | [FONTE] (headers do dataset) |
| Mecanismo | temporizador + oneshot (contínuo exige ≥ 20 kHz) | [FONTE] |
| Custo por amostra | uma conversão oneshot leva dezenas de µs; folga de ~2,7 ms por período | [HIPÓTESE], medir em T3-03 |
| Resolução | 12 bits (0–4095); MIT-BIH: 11 bits, 200 unidades/mV (5 µV/LSB) | [FONTE] |
| Faixa útil | ~150–2 450 mV com 11/12 dB | [HIPÓTESE] (documentação Espressif) |
| Resolução equivalente na entrada do AD8232 | ≈ (passo do ADC ≈ 0,6–0,8 mV) / ganho do módulo. Com ganho ~1 100 (comum em placas AD8232), ≈ 0,6–0,7 µV/LSB | [HIPÓTESE]: ganho do módulo depende dos resistores da placa específica |
| Não linearidade e ruído | relevantes no ESP32 clássico; medir em S1 e registrar | [HIPÓTESE] → medir |
| Calibração | eFuse Vref/Two-Point habilitadas no SDK; disponibilidade no chip a verificar | [FONTE] / T3-00 |
| Pinos | GPIO36 é só entrada, sem pull-up, ADC1_CH0. GPIO2 (LO+ no `ad8232-test`) é pino de strapping e costuma ter LED na placa; a especificação recomenda evitá-lo | [FONTE] / [HIPÓTESE] para a placa |
| Vazão | 360 amostras/s × 2 B = 720 B/s; em blocos de 36 amostras (100 ms), ~0,9 kB/s, ~8% do link medido. **Não justifica mudar o baud** | [TESTADO] (Fase 1) + cálculo |

---

## 6. Comunicação com o cliente Python [F3]

Extensões **aditivas** do protocolo v1, mesmas regras da Fase 2 (nenhuma mudança de tamanho em `GET_STATUS`; clientes antigos continuam funcionando):

| Tipo | Nome | Direção | Conteúdo proposto |
|---|---|---|---|
| `0x20` | `SET_MODE_ACQUISITION` | H→D | canal/pino ADC, atenuação, pinos LO±, taxa nominal, amostras por bloco. Só aceito com a aquisição parada |
| `0x21` | `START_ACQUISITION` | H→D | id da sessão (u16) e duração opcional; resposta com parâmetros efetivos e coeficientes de calibração |
| `0x22` | `STOP_ACQUISITION` | H→D | resposta com totais: amostras, overruns, atrasos, CRC-32 acumulado, tempo decorrido |
| `0x23` (novo) | `GET_ACQ_STATUS` | H→D | contadores em tempo real, estado LO± atual |
| `0xC1` (novo) | `EVT_ACQ_BLOCK` | D→H | sessão, índice da 1ª amostra (u32), n, `t_us` (u64), flags LO± por amostra (bitmask) ou por bloco, contadores, amostras u16 |

- Novo bit de capacidade em `GET_INFO`; `PROTOCOL.md` ganha §3.5.
- `EVT_ACQ_BLOCK` não é confirmado individualmente (fluxo contínuo); a perda é detectada pela continuidade do índice e reportada, sem retransmissão (o buffer do dispositivo é limitado). Decisão D3-09.
- Cliente: subcomando `tv-hil acquire` (gravação em `runs/phase3/`) e `tv-hil gate3` (suíte de aceitação). Testes offline com dispositivo simulado, como nas fases anteriores.

---

## 7. Compatibilidade entre o sinal adquirido e o pré-processamento MIT-BIH

### 7.1 O que o modelo recebeu no treino [FONTE] (`artefatos/processar_dataset.py`, `x_mitdb/*.hea`, AUDIT §4)

1. Sinal: `record.p_signal[:, 0]` lido por `wfdb`, **sem filtro, sem normalização, sem remoção de linha de base**.
2. Unidade: os `.hea` declaram `200(0)`, ou seja, ganho 200 unidades/mV com **baseline 0** em vez do `adczero = 1024`. Logo `p_signal = adc_MIT / 200`, com **offset DC artificial de ~5,12 mV**: média do treino ≈ 4,79 mV, faixa [1,515; 7,940].
3. Taxa 360 Hz, 11 bits.
4. Derivação: canal 0 = **MLII** em 22 registros e **V5** no registro 114.
5. Janela: 187 amostras (~0,52 s) **centradas na anotação** (`idx − 93 … idx + 93`), usando as anotações dos cardiologistas, não um detector.
6. Quantização de entrada do modelo: `q = round(x / 0,030882) − 128`, faixa representável [0; 7,875] mV.

### 7.2 Diferenças em relação ao que o hardware adquiriria

| Aspecto | MIT-BIH (treino) | ESP32 + AD8232 | Consequência |
|---|---|---|---|
| Grandeza | mV na entrada do registrador (após o ganho analógico original) | código ADC de uma tensão de saída do AD8232 (~0–3,3 V) | exige **calibração de ganho** (V na entrada do AD8232 por código) com fonte conhecida (S3) |
| Ganho e linha de base | 200 un/mV; baseline zero forçado (+5,12 mV) | ganho do módulo [HIPÓTESE ~1 100] e referência em ~Vcc/2 [HIPÓTESE] | o offset do treino é um **artefato de representação**; reproduzi-lo é uma escolha a decidir (D-06) |
| Filtragem analógica | a do registrador original de 1975–79 [HIPÓTESE: ~0,1–100 Hz, segundo a documentação do PhysioNet; não verificado no repositório] | filtros da placa AD8232 [HIPÓTESE: passa-altas ~0,5 Hz, passa-baixas ~40 Hz em placas comuns] | banda diferente muda a morfologia do QRS; não corrigível sem filtro justificado |
| Derivação | MLII (V5 no 114) | depende da colocação dos eletrodos | sem eletrodos, indefinido |
| Resolução | 5 µV/LSB | ≈ 0,6–0,8 µV/LSB × não linearidade do ADC [HIPÓTESE] | suficiente em princípio; medir ruído real |
| Janelamento | centrado em anotação humana | fluxo contínuo, sem anotação | exigiria detector de R → transformação **fora do escopo** |
| Ruído/interferência | o do registro original | 60 Hz da rede, ruído do ADC e da USB | caracterizar em S0/S1 |

### 7.3 Conclusão da análise

O sinal adquirido **não** pode alimentar o modelo nesta fase. Pelo menos quatro transformações não definidas separariam os dois domínios: ganho/unidade, linha de base, banda e janelamento. Cada uma exigiria justificativa e validação próprias. A Fase 3 entrega apenas os **dados para essa decisão futura** (ganho medido, ruído, resposta em frequência quando S3 estiver disponível). D-06 e D-07 continuam abertas.

---

## 8. Riscos

| ID | Risco | Tipo | Impacto | Mitigação |
|---|---|---|---|---|
| R3-01 | Ligações AD8232↔ESP32 desconhecidas ou diferentes do `ad8232-test` | técnico | pinos errados, leitura sem sentido | D3-02: confirmação física com foto/tabela antes de gravar firmware |
| R3-02 | Sem gerador nem multímetro | técnico | só S0 e S4 viáveis; caracterização fraca | D3-01; S4 apenas como auxiliar |
| R3-03 | Não linearidade do ADC | técnico | erro de amplitude | medir em S1; registrar a curva; sem correção no fluxo bruto |
| R3-04 | Jitter da tarefa (UART, ISR de outras fontes) | técnico | amostragem irregular | ISR mínima, tarefa de alta prioridade no núcleo 1, medição por amostra em modo diagnóstico |
| R3-05 | Overrun no buffer quando o host atrasa a leitura | técnico | perda de amostras | buffer de 2 s, contadores, critério 0 perdas |
| R3-06 | GPIO2 como LO+ interfere no boot (strapping) ou no LED | técnico | boot falho ou leitura errada | usar GPIO32/33 se a fiação permitir (D3-02) |
| R3-07 | Ruído de 60 Hz e da USB do notebook | técnico | qualidade do sinal | registrar; sem filtro digital nesta fase |
| R3-08 | Confundir sinal de teste com ECG | **científico** | alegação falsa | rotulagem obrigatória da fonte em `meta.json` e nos relatórios |
| R3-09 | Tomar "o ADC funciona" como "o sinal é compatível com o modelo" | **científico** | inferência inválida | inferência sobre sinal adquirido proibida na Fase 3 (§1, §7.3) |
| R3-10 | Injeção no AD8232 com gerador ligado à rede | segurança | dano ao circuito; risco se alguém tocar nos eletrodos | atenuador, nenhuma pessoa conectada, avaliação antes de S3 (D3-07) |
| R3-11 | Divergência de identificação do módulo (32D × D0WD-V3) afetar calibração | técnico | coeficientes eFuse diferentes do esperado | T3-00 lê as eFuses e registra o que existe |
| R3-12 | Placa única | científico | resultados não generalizam | declarar como condição de validade |

---

## 9. Testes e critérios de aceitação propostos (Gate 3)

### 9.1 Testes

| ID | Teste | Fonte | Precisa de |
|---|---|---|---|
| T3-00 | Leitura das eFuses de calibração do ADC (`espefuse summary`, só leitura) — **executado, §12** | — | nada |
| T3-01 | Build reprodutível; `hil_node` e `hil_infer` inalterados; `artefatos/` íntegro | — | nada |
| T3-02 | Testes offline: codificação dos novos quadros (C × Python), parser, continuidade, perda simulada, overrun simulado | — | nada |
| T3-03 | Taxa e jitter: 3 execuções de 10 min a 360 Hz (≥ 216 000 amostras cada) | S0 | nada |
| T3-04 | Integridade ponta a ponta nas mesmas execuções | S0 | nada |
| T3-05 | Tabela verdade de LO± com cabo desconectado (e conectado, quando houver jack) | S0 (S3) | — |
| T3-06 | Caracterização DC: ≥ 7 níveis em 150–2 450 mV, 1 000 amostras cada, comparação com multímetro | S1 | multímetro |
| T3-07 | Senoide conhecida: frequência estimada por FFT, ausência de lacunas, amplitude | S2 | gerador |
| T3-08 | Ganho e banda do AD8232 com sinal injetado e atenuado | S3 | jack + gerador/simulador (D3-07) |
| T3-09 | Regressão: suíte da Fase 1 (18/18) no `hil_acq`; cliente da Fase 2 com o `hil_infer` regravado inalterado | — | nada |
| T3-10 | Exportação reconstruível: `samples.bin` reconstruído a partir só de `runs/` tem o mesmo CRC-32 acumulado do dispositivo | S0 | nada |

### 9.2 Critérios de aceitação (os limites numéricos são propostas, a aprovar em D3-10)

> **A3, A4 e A7 são METAS PROPOSTAS**, não critérios de aprovação, até que a viabilidade seja demonstrada em medição piloto (§13). A forma de medir, as incertezas e as alternativas fundamentadas estão em §13. Nenhum limite será alterado sem proposta explícita à equipe.

| ID | Critério | Tipo | Teste |
|---|---|---|---|
| A1 | Preservação: `artefatos/`, `hil_node`, `hil_infer`, modelo e dataset sem alteração; build do `hil_acq` reprodutível com `build_id` limpo | aprovação | T3-01 |
| A2 | Protocolo: testes offline 100%; clientes das Fases 1 e 2 continuam funcionando (18/18; falhas só por expectativas documentadas) | aprovação | T3-02, T3-09 |
| A3 | **Taxa efetiva** pelo relógio do dispositivo: \|f − 360\| / 360 ≤ 100 ppm em cada execução de 10 min; pelo relógio do host: ≤ 1 000 ppm (relógio do PC menos preciso). **Reformulação proposta em §13.1** (A3a interna / A3b externa) | **meta proposta** | T3-03 |
| A4 | **Jitter** do intervalo entre amostras (modo diagnóstico): p99 ≤ 50 µs, máximo ≤ 500 µs. Método e justificativa em §13.2 | **meta proposta** | T3-03 |
| A5 | **Integridade:** 0 amostras perdidas, 0 overruns, 0 atrasos, 0 erros de CRC, continuidade 100% do índice e CRC-32 acumulado igual dispositivo × host, nas 3 execuções | aprovação | T3-03, T3-04, T3-10 |
| A6 | LO±: tabela verdade medida e registrada, sem interpretação presumida (RF-02) | registro | T3-05 |
| A7 | Caracterização do ADC: curva código × tensão medida, erro e ruído (desvio-padrão) por nível registrados; com calibração, erro ≤ ±20 mV na faixa 150–2 450 mV. **Justificativa e alternativa em §13.3** | registro + **meta proposta** | T3-06 |
| A8 | Sinal periódico conhecido: frequência estimada igual à do gerador dentro de ±0,1%; sem lacunas | aprovação se houver gerador | T3-07 |
| A9 | **Separação de domínios:** nenhuma inferência sobre sinal adquirido; nenhuma transformação no fluxo exportado; toda fonte rotulada; observado × inferido separados no relatório | aprovação | revisão do relatório |
| A10 | AD8232 ponta a ponta (ganho e banda) | registro, **opcional** neste gate; depende de D3-07 | T3-08 |

Se algum limite não for atingido, o resultado é preservado e reportado como na Fase 2, sem ajuste posterior do critério sem aprovação da equipe.

---

## 10. Decisões D3-01 a D3-12 (tabela consolidada)

Situação: **aprovada** = coberta explicitamente pelo direcionamento aprovado em 2026-11-29; **pendente** = aguarda decisão da equipe; **dependente de medição** = só pode ser fechada com dados de bancada.

| ID | Descrição | Proposta técnica | Justificativa | Consequências das alternativas | Dependência de hardware | Riscos | Recomendação | Situação |
|---|---|---|---|---|---|---|---|---|
| D3-01 | Equipamentos de teste disponíveis | Levantar: multímetro (modelo e exatidão), gerador (faixa, saída 50 Ω/Hi-Z), osciloscópio ou analisador lógico, simulador de ECG, 2º ESP32 | Define quais testes (S1–S4) e quais metas (A3b, A4b, A7, A8) são viáveis | Sem multímetro: sem A7. Sem gerador: sem A8 e sem A3b por FFT. Sem osciloscópio: jitter só pelo relógio interno (A4a) | todos os testes externos | metas sem instrumento capaz de verificá-las | informar a lista com modelos | **pendente (confirmação sua)** |
| D3-02 | Fiação real AD8232↔ESP32 | Tabela + foto: OUTPUT, LO+, LO−, 3V3, GND, SDN. Se viável, LO+ → GPIO32, LO− → GPIO33 | Nada na fiação está documentado; o `ad8232-test` usa GPIO2 (pino de strapping) | Manter GPIO2/4: funciona se o boot não for afetado, mas há o LED da placa no GPIO2. Mudar para 32/33: exige refazer fios | placa e protoboard | pino errado, contenção de sinais, boot falho | confirmação física antes de qualquer gravação | **pendente (confirmação sua)** |
| D3-03 | Firmware independente `firmware/hil_acq/` | Projeto novo com a `tvproto`; sem TFLM | Preserva `hil_infer` validado no Gate 2 | Estender o `hil_infer` invalidaria a validação do Gate 2 a cada mudança | — | duplicação de código comum (mitigada pela `tvproto`) | seguir | **aprovada** |
| D3-04 | Aquisição e inferência no mesmo firmware | Não nesta fase | O direcionamento proíbe inferência sobre sinal adquirido; misturar complica tempo real e regressão | Coexistir agora: mais RAM/tempo de CPU, nenhum benefício permitido nesta fase | — | nenhum ao adiar | adiar para depois do Gate 3 | **pendente** (coerente com o direcionamento) |
| D3-05 | Geração do período de 360 Hz | Temporizador de hardware com acumulador fracionário (2 777/2 778 µs alternados, média 2 777,78 µs) | 2 777,78 µs não é inteiro; período fixo de 2 778 µs dá 359,97 Hz (−80 ppm) | Fixo 2 778 µs: mais simples, erro sistemático de −80 ppm, que consome quase toda a meta de 100 ppm. Acumulador: média exata, jitter determinístico de ±0,5 µs | — | complexidade baixa | acumulador fracionário | **pendente** |
| D3-06 | Atenuação do ADC | 11/12 dB (faixa ~150–2 450 mV) | Saída do AD8232 em torno de ~Vcc/2 [HIPÓTESE] cabe só nessa atenuação | 6 dB: faixa ~150–1 750 mV [HIPÓTESE], mais linear, mas a saída do AD8232 pode saturar. 0/2,5 dB: faixa insuficiente | AD8232 (nível DC real da saída) | não linearidade maior em 11/12 dB; Vref sem TP (§12) | 11/12 dB, reavaliar após medir o nível DC em S0 | **dependente de medição** |
| D3-07 | Injeção de sinal de teste no AD8232 (S3) | Só com jack/cabo montado, atenuador ≥ 1000:1, sem pessoas, após checklist §14 | Única forma de medir ganho e banda do conjunto | Não fazer: Gate 3 caracteriza só o ADC, não o AD8232 (A10 fica sem dado) | jack, cabo, gerador, resistores | sobretensão nas entradas do AD8232; laço de terra | tratar como etapa opcional e separada | **pendente** |
| D3-08 | DAC do próprio ESP32 como fonte (S4) | GPIO25 → resistor 1 kΩ → GPIO36, códigos do DAC limitados à faixa segura | Permite testar sem gerador | Erros correlacionados (mesmo chip, mesma referência): não serve como referência absoluta | 1 resistor e 1 jumper | conflito com AD8232 se o OUTPUT não for desconectado | aceitar só como auxiliar, rotulado | **pendente** |
| D3-09 | Blocos sem retransmissão | Perda detectada pela continuidade do índice e reportada | Fluxo contínuo; retransmitir exige buffer longo no dispositivo | Com retransmissão: mais RAM e lógica, só útil com link ruim; a Fase 1 mediu 0 perdas | — | perda silenciosa: impossível, pela continuidade do índice | sem retransmissão | **pendente** |
| D3-10 | Limites numéricos A3, A4, A7, A8 | Metas de §9.2, com método e reformulação em §13 | Precisam ser mensuráveis com a incerteza dos instrumentos | Limites fixados sem medição piloto podem ser inviáveis ou inverificáveis | instrumentos (D3-01) | critério inverificável | fechar após medição piloto | **dependente de medição** |
| D3-11 | Baud rate | Manter 115 200 | ~0,9 kB/s estimados contra ~10,5 kB/s medidos na Fase 1 | Aumentar: troca o parâmetro validado nas Fases 1–2 sem necessidade demonstrada | CH340 | nenhum com a ocupação estimada | manter; confirmar com o formato real dos blocos | **dependente de medição** (confirmação) |
| D3-12 | Extensões do protocolo | Tipos `0x20`–`0x23` e evento `0xC1` (§6); novo bit de capacidade | Aditivas, sem mudar `GET_STATUS` nem os tipos existentes | Protocolo separado: dois parsers e perda da robustez já testada | — | quebrar clientes antigos (mitigado por G10-like) | seguir §6 | **aprovada em direção** (extensões aditivas); **formato detalhado pendente** |
| D-06 / D-07 | Conversão AD8232 → MIT-BIH; inferência pelo caminho analógico | — | Fora da Fase 3 | — | — | — | manter abertas | **abertas, fora do escopo** |

---

## 11. Sequência proposta (após aprovação)

| Etapa | Conteúdo | Hardware? |
|---|---|---|
| E3-1 | Protocolo: tipos novos, `tvproto` + Python + testes offline | não |
| E3-2 | `hil_acq`: temporizador, oneshot, buffer, blocos; dispositivo simulado no host | gravação |
| E3-3 | T3-00, T3-03, T3-04, T3-05, T3-10 com S0 | sim |
| E3-4 | T3-06/T3-07 (se houver equipamento) | sim |
| E3-5 | Regressão, relatório `PHASE3_REPORT.md`, parada no Gate 3 | sim |

Cada etapa em commit separado, sem push sem autorização. Nenhuma etapa altera `artefatos/`, `hil_node`, `hil_infer`, modelo, dataset ou TFLite Micro.

---

## 12. Leitura das eFuses de calibração do ADC (T3-00, executado em 2026-11-29)

### 12.1 Comandos

Somente comandos de **leitura** do `espefuse` v5.4.0 (pacote `tool-esptool` do PlatformIO). Nenhum comando `burn-*`, `write-protect-*` ou `read-protect-*` foi executado.

```powershell
espefuse.exe --chip esp32 --port COM5 adc-info
espefuse.exe --chip esp32 --port COM5 summary
espefuse.exe --chip esp32 --port COM5 dump
espefuse.exe --chip esp32 --port COM5 check-error
```

Saídas completas, com o comando e o código de saída (0 em todos): `runs/phase3/efuse_20261129-190604/` (`adc-info.txt`, `summary.txt`, `dump.txt`, `check-error.txt`, `SHA256SUMS.txt`). Efeito colateral observado: cada comando coloca a placa no modo de download. Ao final, a placa **não respondeu** ao `GET_MODEL_INFO` (timeout após 3 tentativas). Depois de um reset explícito por RTS (`tv-hil --reset info`), o firmware gravado voltou normalmente: `EVT_BOOT` com build `dfb7484e`, `model_id` `a09bca37…`, capacidade `INFER_INT8` ativa. Ou seja, o firmware do Gate 2 continua gravado e funcional. Flash e eFuses não foram escritos.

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
| `MAC` | `a0:dd:6c:03:cd:00` (CRC OK) | igual ao esptool e ao `GET_INFO` da Fase 1 |
| `check-error` | `No errors detected.` | — |
| `dump` BLOCK0 palavra 4 | `0000113a` | bits 0–7 = `0x3a` (`CLK8M_FREQ` = 58); bits 8–12 = `0x11` (`ADC_VREF`) |

### 12.3 Interpretação

1. **Vref de fábrica gravado: 1 093 mV.** O campo de 5 bits `0b10001` está em sinal-magnitude: bit 4 = sinal negativo, magnitude 1; em passos de 7 mV, 1 100 − 1×7 = **1 093 mV**. A decodificação manual a partir do `dump` coincide com o valor do `espefuse`. [TESTADO]
2. **Não há calibração Two-Point.** No ESP32, os valores TP ficam no BLOCK3 e são sinalizados por `BLK3_PART_RESERVE = 1`. Aqui o bit é 0 e o BLOCK3 está vazio. [TESTADO]
3. Logo, o esquema `line fitting` do IDF 5.5.5 terá `ADC_CALI_LINE_FITTING_EFUSE_VAL_EFUSE_VREF` disponível e **não** `EFUSE_TP` (enum em `adc_cali_scheme.h`). [FONTE; o retorno de `adc_cali_scheme_line_fitting_check_efuse()` no dispositivo ainda não foi observado]
4. Identidade: revisão de wafer v3.1 e MAC iguais aos já registrados. Isso **não** resolve a divergência WROOM-32D × D0WD-V3: as eFuses descrevem o chip, não o módulo.
5. Sem criptografia de flash, sem secure boot, sem eFuses protegidas contra escrita: irrelevante para o ADC; registrado só para completude.

### 12.4 Consequências para a calibração do ADC

- A conversão código → mV no host poderá usar a caracterização baseada em **Vref = 1 093 mV** (mesmo modelo do IDF), com os coeficientes exportados pelo dispositivo no `START_ACQUISITION`.
- Uma caracterização baseada só em Vref corrige essencialmente o **ganho** atribuído à referência interna. Ela **não** corrige o offset por atenuação nem a **não linearidade** do ADC do ESP32 clássico, que é mais acentuada com 11/12 dB nas extremidades da faixa [HIPÓTESE, documentação Espressif].
- **Sem TP, a calibração disponível é a mais fraca do ESP32.** Isso pesa contra fixar ±20 mV como critério antes de medir (§13.3). Uma calibração própria da placa (curva medida em S1, aplicada **no host**) passa a ser a forma recomendada de converter para mV, mantendo os códigos brutos intactos.
- O build do Arduino-ESP32 habilita `CONFIG_ADC_CALI_LUT_ENABLE` e a API legada declara curvas de consulta (`low_curve`/`high_curve`). Se e como o driver usa essa tabela com Vref e 11/12 dB **não foi verificado** (só headers estão instalados, não o código-fonte do driver).

### 12.5 Limitações da informação

- O Vref é **um único número**, medido pelo fabricante, em condições não documentadas aqui; não informa temperatura, tensão de alimentação nem a exatidão resultante.
- Não diz nada sobre **ruído**, **não linearidade diferencial/integral**, efeito da **impedância da fonte** (saída do AD8232, divisores) ou interferência da placa e da USB.
- Não informa a exatidão real em mV; só uma medição com referência externa (S1) pode fazê-lo.
- Vale para este chip; outra placa pode ter Vref diferente, ou TP gravado.

---

## 13. Medição das metas A3, A4 e A7 (método, incertezas e alternativas)

### 13.1 Frequência efetiva de amostragem (A3)

Três grandezas diferentes, que não devem ser confundidas:

| Grandeza | O que é | Como medir | O que **não** mede |
|---|---|---|---|
| **Regularidade do disparo** (precisão do temporizador em relação ao próprio relógio) | o temporizador dispara exatamente 1 vez a cada período nominal, sem disparos perdidos | contador de amostras × `esp_timer_get_time()` no início e no fim; contador de atrasos | a exatidão do cristal: ambos usam o mesmo relógio, então a razão é exata por construção |
| **Exatidão do relógio do ESP32** | erro do cristal de 40 MHz em ppm | referência externa: (a) osciloscópio/frequencímetro num GPIO que alterna a cada amostra; (b) senoide de gerador de frequência conhecida, estimando f_gen/f_s por FFT longa | — |
| **Relógio do computador** | o relógio do PC, também com erro próprio (dezenas de ppm sem NTP [HIPÓTESE]) e chegada dos blocos com atraso variável da USB/SO (ms) | contador do dispositivo × tempo de chegada no host, regressão linear em ≥ 10 min | a exatidão do ESP32 com incerteza melhor que a soma dos dois erros |

Incerteza do método pelo host: se a chegada dos blocos varia ±10 ms [HIPÓTESE, medir], em 600 s a incerteza da taxa é da ordem de 10 ms / 600 s ≈ **17 ppm**, somada ao erro do relógio do PC, desconhecido sem sincronização NTP registrada. Por isso o host serve para detectar erros grosseiros (limite proposto de 1 000 ppm), não para verificar 100 ppm.

**Reformulação proposta de A3 (não substitui A3 sem aprovação):**
- **A3a (interna, viável sem equipamento):** 0 disparos perdidos; taxa média pelo relógio do ESP32 = 360 Hz dentro da quantização do acumulador (≤ 1 ppm); verificação grosseira pelo host ≤ 1 000 ppm.
- **A3b (externa, só com referência — D3-01):** erro do relógio do ESP32 ≤ 100 ppm, medido com instrumento de incerteza ≤ 30 ppm. Base da meta: cristais de 40 MHz comuns têm tolerância de algumas dezenas de ppm [HIPÓTESE]; 100 ppm equivale a 0,36 s de erro por hora de gravação, irrelevante para morfologia, mas útil para detectar defeito.
- Sem instrumento: A3b fica **não verificado**, e isso é reportado, sem afrouxar o limite.

### 13.2 Jitter entre amostras (A4)

Jitter aqui = desvio do instante real de amostragem em relação à grade ideal de 1/360 s. Duas medições, com alcances diferentes:

| Método | Mede | Resolução | Limitação |
|---|---|---|---|
| **A4a: marca de tempo interna**: `esp_timer_get_time()` imediatamente antes da conversão, em modo diagnóstico (marca por amostra) | latência de software: ISR → tarefa → início da leitura | 1 µs | usa o mesmo relógio e é lida por software; não vê o atraso interno da conversão nem o jitter do próprio `esp_timer` |
| **A4b: medição externa**: GPIO alternado no início de cada conversão, com osciloscópio ou analisador lógico | instante físico, independente do software do ESP32 | depende do instrumento (≤ 1 µs típico) | exige instrumento (D3-01); o GPIO acrescenta ~1 µs constante, que não altera o jitter |

Estatística: intervalos sucessivos e desvio da grade ideal; p50, p99, p99,9 e máximo, por execução de 10 min (216 000 amostras).

Justificativa da meta p99 ≤ 50 µs: para uma componente senoidal de frequência f, o erro de amplitude causado por um jitter σ é aproximadamente 2π·f·σ em relação à amplitude. Com σ = 50 µs: 0,47% a 15 Hz (faixa de maior energia do QRS [HIPÓTESE]) e 1,3% a 40 Hz (corte superior típico das placas AD8232 [HIPÓTESE]). Ou seja, abaixo da resolução útil esperada do ADC do ESP32. O máximo de 500 µs (18% do período) existe para detectar bloqueios da tarefa.

Viabilidade: a tarefa de aquisição terá prioridade alta e núcleo dedicado; a latência típica de despertar uma tarefa no FreeRTOS do ESP32 é da ordem de poucos µs a dezenas de µs [HIPÓTESE]. **A viabilidade será demonstrada numa medição piloto (A4a)** antes de a meta virar critério. Se p99 > 50 µs, a alternativa fundamentada é disparar a leitura do ADC **dentro da ISR** do temporizador (oneshot em ISR é permitido se o driver for configurado para isso [HIPÓTESE, verificar no IDF 5.5.5]), não relaxar o limite.

### 13.3 Erro do ADC (A7) e a meta de ±20 mV

Fatores que tornam ±20 mV incerto:
1. **Calibração disponível é só Vref** (§12); sem TP, o offset não é corrigido por eFuse.
2. **Não linearidade** do ADC do ESP32 clássico com 11/12 dB, maior perto de 150 mV e acima de ~2 V [HIPÓTESE, documentação Espressif]; a Espressif não publica, para o ESP32 clássico, uma tabela de erro após calibração equivalente às dos chips mais novos [HIPÓTESE, verificar].
3. **Incerteza do instrumento**: um multímetro portátil comum tem exatidão da ordem de ±(0,5% + alguns dígitos) em DC [HIPÓTESE, depende do modelo — D3-01]. A 2 V isso dá ±10 mV ou mais, metade da meta. Uma meta só é verificável se a incerteza do instrumento for ≤ 1/3 dela, ou seja, ≤ ~7 mV para ±20 mV.
4. **Ruído**: será reduzido pela média de 1 000 amostras por nível, mas a média esconde o ruído instantâneo, que precisa ser reportado separadamente (desvio-padrão).

Para ECG, o que importa mais é o **ganho incremental e a linearidade em torno do ponto de operação** (saída do AD8232 oscilando algumas centenas de mV em torno de ~Vcc/2 [HIPÓTESE]), e não o erro absoluto em DC.

**Proposta revisada de A7 (não substitui A7 sem aprovação):**
- **A7a (registro obrigatório):** curva código × tensão com ≥ 7 níveis em 150–2 450 mV; erro absoluto com calibração Vref; desvio-padrão por nível; **incerteza do multímetro declarada**.
- **A7b (meta proposta, ≤ ±20 mV):** mantida como meta; **avaliada só se a incerteza do instrumento for ≤ 7 mV**. Caso contrário, registrada como "não verificável com o instrumento disponível".
- **A7c (meta proposta adicional):** desvio do ganho incremental ≤ ±2% numa faixa de ±500 mV em torno do nível DC medido da saída do AD8232, usando a curva de A7a. Esse é o número relevante para amplitude de ECG.
- Se A7b não for atingido com Vref, a alternativa fundamentada é a **calibração própria da placa aplicada no host** (curva de A7a), sem mexer nos códigos brutos. A meta é então reavaliada com essa curva, em conjunto separado de níveis, e o resultado com Vref continua reportado.

---

## 14. Segurança elétrica dos testes

Esta seção vale **antes de qualquer** conexão de gerador, fonte ou divisor. Nenhum teste com fonte externa foi feito.

### 14.1 Faixa elétrica permitida no pino ADC (GPIO36)

| Limite | Valor | Origem |
|---|---|---|
| Tensão mínima | **0 V** (nunca negativa) | regra do plano; limite absoluto do datasheet ≈ −0,3 V [HIPÓTESE, confirmar no datasheet do ESP32] |
| Faixa de trabalho | **0,15–2,45 V** (faixa recomendada com 11/12 dB) | [HIPÓTESE, documentação Espressif] |
| Tensão máxima absoluta | **≤ 3,3 V** (a alimentação da placa); nunca acima de VDD + 0,3 V | [HIPÓTESE, datasheet] |
| Pino | GPIO36: só entrada, sem pull-up/pull-down | [FONTE] |

Os testes usam no máximo **2,45 V** como teto operacional, com margem até o limite absoluto.

### 14.2 Regras

1. **Referência comum:** GND da fonte/gerador ligado ao GND da placa **antes** do sinal.
2. **Sequência:** placa alimentada primeiro; sinal aplicado depois; sinal desligado antes de desligar a placa. Aplicar tensão num chip sem alimentação pode alimentá-lo pelos diodos de proteção.
3. **Limitação de corrente:** resistor em série de **1 kΩ** entre a fonte e o GPIO36. Se a tensão ultrapassar por engano o limite, a corrente pelos diodos de proteção fica limitada a poucos mA. Capacitor de **100 nF** do pino ao GND, junto ao pino: polo em ~1,6 kHz, atenuação desprezível abaixo de 180 Hz (Nyquist de 360 Hz). Esse RC é parte do **dispositivo de teste**, registrado em `meta.json`, e não processamento do sinal.
4. **Verificação prévia:** antes de ligar no pino, medir a saída da fonte/gerador com multímetro ou osciloscópio **em aberto** (alta impedância). Mínimo ≥ 0,15 V, máximo ≤ 2,45 V, nunca negativo.
5. **Gerador com saída de 50 Ω:** se configurado para carga de 50 Ω, a tensão real em alta impedância é **o dobro** da indicada no painel. Configurar para "High-Z" ou medir a saída real.
6. **Laço de terra:** gerador ligado à rede e notebook na USB criam um caminho de terra; preferir o notebook na bateria durante os testes com gerador.
7. **Desconectar a saída do AD8232 do GPIO36** durante S1, S2 e S4. Duas fontes ligadas ao mesmo pino brigam entre si (contenção).
8. **Divisor resistivo do 3V3 (S1):** resistor fixo em série com o potenciômetro, para que a faixa possível fique dentro de 0–2,45 V mesmo com o potenciômetro no extremo.
9. **DAC do ESP32 (S4):** saída de 0 a ~3,3 V em 256 passos (~12,9 mV/passo [HIPÓTESE]); limitar por software ao código ≤ 189 (≈ 2,44 V), com o mesmo resistor de 1 kΩ em série.

### 14.3 Injeção direta no ADC × injeção pelo AD8232

| Aspecto | Direto no ADC (S1, S2, S4) | Pelo AD8232 (S3, só se D3-07 aprovada) |
|---|---|---|
| Nível do sinal | centenas de mV a ~2 V | **mV**: as entradas esperam sinais da ordem de ECG; o ganho do módulo [HIPÓTESE ~1 100] satura a saída com poucos mV |
| Condicionamento | resistor série + capacitor (§14.2) | atenuador ≥ 1000:1 (p.ex., 1 MΩ : 1 kΩ) entre gerador e entradas RA/LA, RL ligado à referência; faixa de modo comum dentro da alimentação de 3,3 V |
| O que caracteriza | ADC do ESP32 | conjunto AD8232 + ADC (ganho, banda, offset) |
| Pessoas | nenhuma | **nenhuma**; os eletrodos não são usados |
| Requisitos | §14.1–14.2 | §14.1–14.2 + jack/cabo montados + verificação das tensões nas entradas antes de ligar |
