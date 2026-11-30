# TinyML-Verify — Registro de decisões

As decisões abaixo foram aprovadas pela equipe em 2026-11-27, na liberação da Fase 1. Os identificadores seguem `docs/AUDIT_REPORT.md` §11.

| ID | Decisão | Observações de execução |
|---|---|---|
| D-11 | Os documentos de referência originais ficam em `artefatos/docs/` e são preservados. Relatórios novos ficam em `docs/`. | Caminhos confirmados: `artefatos/docs/ESPECIFICACAO_TECNICA_TinyML_Verify.md` e `artefatos/docs/PROMPT_CLAUDE_CODE_TinyML_Verify.md`. Relatórios novos: `docs/AUDIT_REPORT.md`, `docs/ENVIRONMENT.md`, `docs/PROTOCOL.md`, `docs/PHASE1_REPORT.md`, este arquivo. Não existem `docs/ESPECIFICACAO_TECNICA.md` nem `docs/PROMPT_CLAUDE_CODE.md`. |
| D-12 | As limitações do dataset são documentadas sem modificá-lo. | Ver a seção "Limitações do dataset" abaixo. |
| D-13 | Na Fase 1, o firmware usa Arduino + PlatformIO. A migração para ESP-IDF será avaliada na Fase 2, com uma análise prévia de compatibilidade, vantagens, desvantagens e impacto. | `firmware/hil_node/` usa `framework = arduino`, com a plataforma fixada em `espressif32@8.0.0` (Arduino-ESP32 3.3.12). |
| D-18 | Hardware: **modelo comercial do módulo = ESP32-WROOM-32D**, conferido fisicamente pela equipe (inscrição na blindagem metálica, 2026-11-27). Placa de 30 pinos, `board = esp32dev`. **Esta é a identificação oficial do hardware no projeto e não deve ser alterada sem nova confirmação.** | Ver "Divergência de identificação do hardware" abaixo. Conversor USB-serial **WCH CH340** (VID:PID `1A86:7523`) na **COM5**. |

## Decisões da Fase 2 (aprovadas em 2026-11-27)

| ID | Decisão | Execução |
|---|---|---|
| D-13 (F2) | Arduino + PlatformIO com o `esp-tflite-micro 1.4.0` do core; sem migração para ESP-IDF | `firmware/hil_infer/`, `espressif32@8.0.0` (sem dependência nova) |
| F2-arq | Projeto novo `firmware/hil_infer/`; `firmware/hil_node/` preservado | `git diff fase1-gate1 HEAD -- firmware/hil_node` vazio |
| F2-tag | Tag `fase1-gate1` no commit do estado final validado do Gate 1 | `88fce3a`, escolhido pela análise do histórico (`PHASE2_REPORT.md` §2) |
| F2-vet | Vetores `xtest` (600), `edge` (8) e `random` (2 000) congelados, com hashes; grupos reportados separadamente; uso exclusivo em equivalência; `edge`/`random` não são ECG | `tests/gate2/manifest.json` |
| F2-proto | Extensões aditivas do protocolo v1, condicionadas à compatibilidade | **`GET_STATUS` não foi estendido** (o cliente da Fase 1 exige 62 B); os contadores foram para o `GET_MODEL_INFO`. Compatibilidade demonstrada (G10) |
| F2-log | `DebugLog` do TFLM redirecionado para RAM, com prova | mapa de ligação + `nm` + autoteste com mensagem interna do TFLM; 0 bytes na UART |
| F2-arena | Arena fixada em 4 096 B após medir 1 900 B usados (margem de 2,15×) | medido no E3 com 32 768 B configurados |
| F2-oráculo | TFLite Python `BUILTIN_REF`; critério inicial: igualdade bit a bit do INT8 bruto | **não atingido**: 24/2 608 divergências (preservadas em `PHASE2_REPORT.md` §3.2) |
| **F2-A** (equipe, 2026-11-27) | **Alternativa A:** manter o TFLite Micro padrão no ESP32, **sem modificar kernels**. O TFLite Python continua sendo a referência de comparação; o TFLM embarcado é a implementação avaliada. Divergências preservadas, sem tolerância. Investigar o arredondamento no código-fonte do ESP-NN usado. Emulador e reproduções são ferramentas auxiliares, não prova formal. O Gate 2 **não** deve ser declarado aprovado pelo critério original | Feito: `PHASE2_REPORT.md` §4 (fonte ESP-NN 1.3.2 + binário + reprodução por código-fonte 2 608/2 608). Critérios revisados R1–R7 propostos (§8) |
| **F2-R** (equipe, 2026-11-29) | Alternativa A e critérios revisados **R1–R7 aprovados**, com a condição de que o relatório deixe explícito que a igualdade bit a bit com o TFLite Python **não** foi atendida. Evidências observadas no hardware, reproduções por código-fonte e conclusões inferidas ficam separadas; a reprodução não é prova formal de equivalência universal | `PHASE2_REPORT.md` revisão 3, §8 |
| **F2-AD8232** (equipe, 2026-11-29) | O cabo de eletrodos não está conectado ao AD8232 e não há voluntário. Não há aquisição de ECG humano, e ela não é requisito da Fase 2. A inferência usa só os vetores congelados enviados pelo computador. A aquisição pelo AD8232 fica para depois, planejada e validada separadamente; na Fase 3 o circuito pode ser avaliado com sinais de teste, sem voluntários | `PHASE2_REPORT.md` "Escopo físico" |
| **F2-GATE** (equipe, 2026-11-29) | **Gate 2 APROVADO sob os critérios revisados R1–R7** (`PHASE2_REPORT.md` revisão 3, commit `fcf4013`). Ficam registrados sem alteração: (1) o critério original de igualdade bit a bit entre TFLite Python e ESP32 **não** foi atendido; (2) foram observadas **24 divergências em 2 608 inferências**, com \|Δ\| ≤ 3 LSB; (3) a reprodução das saídas pelo código-fonte ESP-NN 1.3.2 + TFLM 1.4.0 é **evidência auxiliar, não prova formal universal**; (4) o TFLite Micro padrão permanece **inalterado**; (5) as limitações experimentais e as condições de validade (placa única, vetores enviados pelo host, versões identificadas, firmware `dfb7484e`) continuam explícitas | Resultados experimentais e classificação das evidências não foram alterados |
| **F3-DIR** (equipe, 2026-11-29) | Direcionamento da Fase 3 aprovado (`PHASE3_PLAN.md`): firmware independente `hil_acq`; `hil_node`/`hil_infer` preservados; aquisição a 360 Hz com amostras brutas, LO±, timestamps e contadores; extensões aditivas do protocolo; mV no host; sem voluntários; sem inferência sobre sinal adquirido. Decisões D3-03 a D3-12 com situação individual no plano. **Implementação não autorizada até aprovação do plano revisado** | — |
| **D3-01** (equipe, 2026-11-29) | **Nenhum instrumento utilizável nesta etapa** (multímetro, gerador, osciloscópio, analisador lógico, simulador de ECG), porque não há ninguém no local do hardware. Nenhum teste dependente de uso físico de equipamento é planejado | Fase 3 dividida em 3A (remota) e 3B (validação física, pendente) |
| **D3-02** (equipe, 2026-11-29) | **Pinagem AD8232 → ESP32 (última informada):** OUTPUT → GPIO36; LO+ → GPIO32; LO− → GPIO33; 3.3V → 3V3; GND → GND. GPIO2/GPIO4 (do `ad8232-test`) **não** são considerados conexões atuais. SDN não informado | Não verificável remotamente por medição; confirmação física fica para a Fase 3B |
| **F3-REMOTO** (equipe, 2026-11-29) | Restrição operacional desta etapa: desenvolvimento **exclusivamente remoto** (USB/serial). Sem alterações físicas, medições externas, conexão de fontes ou manipulação do AD8232. Prioridades: leitura do hardware por software, eFuses, compilação, análise estática, firmware, testes automatizados, simulação de entradas ADC, protocolo, buffers, integridade, regressão | `PHASE3_PLAN.md` revisão 3 |
| **F3A-EXEC** (equipe, 2026-11-29) | Fase 3A autorizada e executada: firmware `hil_acq` (build `74623b44`) gravado só na região `0x10000`; suíte remota 7/7; `hil_infer` `dfb7484e` restaurado a partir de `device_readback/app_0x10000.bin` (SHA-256 `0d8342f1…7409`, conferido por `verify-flash` e `read-flash`); regressão do Gate 2 com saídas idênticas vetor a vetor. D3-05 implementado como proposto; D3-09 adotado (blocos sem retransmissão; perda detectada e contada, demonstrado em H-05). **Encerramento formal da Fase 3A e publicação aguardam aprovação da equipe** | `docs/PHASE3A_REPORT.md`; `docs/PHASE3A_FLASH_PROCEDURE.md` rev. 2 |
| **Git remoto** (equipe, 2026-11-27/29) | Publicação autorizada em `https://github.com/mathiasgteixeira/TinyML-Verify.git` com push normal (sem force) de `main` e das tags. Autenticação pelo fluxo oficial do GitHub no navegador (Git Credential Manager); nenhum token ou senha é armazenado no projeto | resultado registrado no relatório final da publicação |

## Divergência de identificação do hardware (pendência aberta)

Os dois registros são mantidos **separados**. Nenhum substitui o outro.

| Fonte | Resultado |
|---|---|
| Inscrição física na blindagem do módulo (equipe, 2026-11-27) | **ESP32-WROOM-32D** (modelo comercial do módulo) |
| `esptool v5.4.0 flash-id` na COM5 (2026-11-27) | Chip **ESP32-D0WD-V3, revisão v3.1**, 2 núcleos, 240 MHz, cristal de 40 MHz, flash de 4 MB, MAC `a0:dd:6c:03:cd:00` |
| Firmware `hil_node` (`GET_INFO`) | `chip_model = 1` (ESP32), `chip_revision = v3.1`; o MAC coincide com o esptool |

**Por que há divergência:** pelo que se costuma associar a esses módulos, o WROOM-32D integra o ESP32-D0WD (revisões v1.x), e o D0WD-V3 (v3.x) é o chip do WROOM-32E. Verificação na documentação oficial da Espressif, feita em 2026-11-27:
- O diagrama de blocos do datasheet do **ESP32-WROOM-32E/32UE** indica o chip **ESP32-D0WD-V3**. Verificado nos rótulos do diagrama.
- No datasheet do **ESP32-WROOM-32D/32U**, o nome do chip **não pôde ser extraído**. O PDF usa fontes codificadas, e a extração exigiria uma ferramenta de PDF que não foi instalada.
- A Espressif publicou o PCN **PCN20220901, "Upgrade Chip Revision of ESP32 Series Products"** (liberado em 2022-10-25). Ele **pode** explicar módulos com rótulo antigo e chip v3, mas **seu conteúdo não foi lido**, então não se sabe se abrange o WROOM-32D.

**Status:** divergência **não esclarecida**. Hipóteses não verificadas: (a) lote do WROOM-32D fabricado após a atualização de revisão do chip; (b) módulo com marcação que não corresponde ao conteúdo. Nenhuma das duas é assumida.

**Impacto técnico conhecido:** nenhum na Fase 1. Para as próximas fases, o que vale para toolchain, kernels e desempenho é o **chip** reportado pelo esptool (ESP32 clássico, Xtensa LX6, revisão v3.1). As análises técnicas usam esse dado, sem alterar o modelo comercial registrado.
| D-20 | Os scripts originais e o `.h5` ficam congelados. O CEGIS não retreina o modelo. | — |
| D-24 | Protocolo binário `SYNC | versão | tipo | request_id | payload_len | payload | CRC-16/CCITT`. | Especificado em `docs/PROTOCOL.md`. |
| Baud | A Fase 1 começa em 115 200. Aumentar a velocidade só com base em medição de vazão e estabilidade. | Medições em `docs/PHASE1_REPORT.md`. |
| Git | Commit inicial antes das modificações, com identidade local do repositório. | Baseline `5e44d7f` com `artefatos/` byte a byte. Nenhum token é usado nem armazenado; não há remoto configurado. |

## Limitações do dataset (D-12)

Os artefatos de dados ficam **inalterados**. As limitações abaixo devem acompanhar qualquer resultado que use `artefatos/dataset/` ou o modelo treinado com ele. Os detalhes e o método estão em `docs/AUDIT_REPORT.md` §4.

1. **Rótulo da classe 1:** 438 das 1 773 janelas elegíveis à classe 1 (24,7%) estão centradas em anotações que **não são batimentos**: `"` (170), `+` (161), `~` (71), `|` (30), `x` (6). Logo, "classe 1" significa "anotação diferente de N/L/R/e/j", e não "batimento arrítmico". Os `.npy` não guardam o símbolo de origem, então não é possível saber quais amostras foram afetadas.
2. **Derivação heterogênea:** no registro 114, o canal 0 (`p_signal[:,0]`) é V5. Nos demais 22 registros, é MLII.
3. **Offset DC:** os headers do `x_mitdb` declaram baseline 0, de modo que o sinal de treino tem média de ~4,8 mV. Esse valor não é fisiológico; é uma consequência da representação. Qualquer fonte nova de sinal, como o AD8232, precisa reproduzir essa representação, o que depende da decisão D-06.
4. **Divisão intra-paciente:** treino e teste foram divididos por batimento, então os mesmos 23 pacientes aparecem nos dois conjuntos. Não há janelas idênticas nem sobrepostas entre eles, mas o conjunto de teste não é independente por paciente.
5. **Não reprodutibilidade da amostragem:** `np.random.choice` foi usado sem semente. Os `.npy` existentes são a única versão válida do dataset.
6. **Saturação da entrada INT8:** 1,8×10⁻⁵ das amostras excedem 7,875 mV e saturam em 127 na quantização de entrada.
7. **Métricas de referência** (recalculadas; não estavam registradas nos artefatos): acurácia em `X_test` de 77,50% em float32 e 77,83% em INT8 (TFLite Python), com 2 discordâncias de classe.
