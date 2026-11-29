# TinyML-Verify — Plano da Fase 3 (aquisição de sinais pelo ESP32)

**Data:** 2026-11-29. **Status: PROPOSTA, aguardando aprovação da equipe. Nada da Fase 3 foi implementado.**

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
- `sdkconfig`: calibração por eFuse Vref e Two-Point habilitadas no build (`CONFIG_ADC_CALI_EFUSE_VREF_ENABLE`, `..._TP_ENABLE`). **Não se sabe quais eFuses de calibração este chip tem gravadas** (leitura com `espefuse` prevista no teste T3-00).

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
| T3-00 | Leitura das eFuses de calibração do ADC (`espefuse summary`, só leitura) | — | nada |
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

| ID | Critério | Tipo | Teste |
|---|---|---|---|
| A1 | Preservação: `artefatos/`, `hil_node`, `hil_infer`, modelo e dataset sem alteração; build do `hil_acq` reprodutível com `build_id` limpo | aprovação | T3-01 |
| A2 | Protocolo: testes offline 100%; clientes das Fases 1 e 2 continuam funcionando (18/18; falhas só por expectativas documentadas) | aprovação | T3-02, T3-09 |
| A3 | **Taxa efetiva** pelo relógio do dispositivo: \|f − 360\| / 360 ≤ 100 ppm em cada execução de 10 min; pelo relógio do host: ≤ 1 000 ppm (relógio do PC menos preciso) | aprovação | T3-03 |
| A4 | **Jitter** do intervalo entre amostras (modo diagnóstico): p99 ≤ 50 µs, máximo ≤ 500 µs | aprovação | T3-03 |
| A5 | **Integridade:** 0 amostras perdidas, 0 overruns, 0 atrasos, 0 erros de CRC, continuidade 100% do índice e CRC-32 acumulado igual dispositivo × host, nas 3 execuções | aprovação | T3-03, T3-04, T3-10 |
| A6 | LO±: tabela verdade medida e registrada, sem interpretação presumida (RF-02) | registro | T3-05 |
| A7 | Caracterização do ADC: curva código × tensão medida, erro e ruído (desvio-padrão) por nível registrados; com calibração, erro ≤ ±20 mV na faixa 150–2 450 mV | registro + limite proposto | T3-06 |
| A8 | Sinal periódico conhecido: frequência estimada igual à do gerador dentro de ±0,1%; sem lacunas | aprovação se houver gerador | T3-07 |
| A9 | **Separação de domínios:** nenhuma inferência sobre sinal adquirido; nenhuma transformação no fluxo exportado; toda fonte rotulada; observado × inferido separados no relatório | aprovação | revisão do relatório |
| A10 | AD8232 ponta a ponta (ganho e banda) | registro, **opcional** neste gate; depende de D3-07 | T3-08 |

Se algum limite não for atingido, o resultado é preservado e reportado como na Fase 2, sem ajuste posterior do critério sem aprovação da equipe.

---

## 10. Dependências e decisões que precisam da sua aprovação

| ID | Decisão | Proposta |
|---|---|---|
| D3-01 | Quais equipamentos estão disponíveis: multímetro, gerador de funções, osciloscópio, simulador de ECG, segundo ESP32 | — (preciso da lista) |
| D3-02 | Fiação real AD8232↔ESP32: quais GPIOs estão ligados a OUTPUT, LO+, LO−; alimentação (3V3); pino SDN | confirmar fisicamente; se possível migrar LO+/LO− para GPIO32/33 (especificação §4.3) |
| D3-03 | Firmware novo `firmware/hil_acq/` só de aquisição, sem inferência | sim (preserva `hil_infer` validado) |
| D3-04 | Coexistência aquisição + inferência no mesmo firmware | adiar para depois do Gate 3 |
| D3-05 | Período: acumulador fracionário (360,000 Hz médio) ou 2 778 µs fixos (359,97 Hz) | acumulador fracionário |
| D3-06 | Atenuação do ADC | 11/12 dB, como no `ad8232-test`; reavaliar com a medida de S0 |
| D3-07 | Montar o jack/cabo e injetar sinal de teste atenuado no AD8232 (S3) nesta fase, sem pessoas | opcional; só após avaliação de segurança |
| D3-08 | Aceitar o DAC do próprio ESP32 como fonte auxiliar (S4) | sim, só como auxiliar e rotulado |
| D3-09 | Blocos sem retransmissão (perda detectada e reportada) | sim |
| D3-10 | Limites numéricos de A3, A4, A7, A8 | os de §9.2 |
| D3-11 | Baud | manter 115 200 (~8% de ocupação estimada) |
| D3-12 | Extensões do protocolo (§6), incluindo os novos tipos `0x23` e `0xC1` | conforme §6 |
| D-06 / D-07 | Conversão AD8232 → representação MIT-BIH; se o caminho analógico fará inferência | **continuam abertas**; não fazem parte da Fase 3 |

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
