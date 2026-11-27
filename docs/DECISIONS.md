# TinyML-Verify — Registro de decisões

As decisões abaixo foram aprovadas pela equipe em 2026-11-27, na liberação da Fase 1. Os identificadores seguem `docs/AUDIT_REPORT.md` §11.

| ID | Decisão | Observações de execução |
|---|---|---|
| D-11 | Os documentos de referência originais ficam em `artefatos/docs/` e são preservados. Relatórios novos ficam em `docs/`. | Caminhos confirmados: `artefatos/docs/ESPECIFICACAO_TECNICA_TinyML_Verify.md` e `artefatos/docs/PROMPT_CLAUDE_CODE_TinyML_Verify.md`. Relatórios novos: `docs/AUDIT_REPORT.md`, `docs/ENVIRONMENT.md`, `docs/PROTOCOL.md`, `docs/PHASE1_REPORT.md`, este arquivo. Não existem `docs/ESPECIFICACAO_TECNICA.md` nem `docs/PROMPT_CLAUDE_CODE.md`. |
| D-12 | As limitações do dataset são documentadas sem modificá-lo. | Ver a seção "Limitações do dataset" abaixo. |
| D-13 | Na Fase 1, o firmware usa Arduino + PlatformIO. A migração para ESP-IDF será avaliada na Fase 2, com uma análise prévia de compatibilidade, vantagens, desvantagens e impacto. | `firmware/hil_node/` usa `framework = arduino`, com a plataforma fixada em `espressif32@8.0.0` (Arduino-ESP32 3.3.12). |
| D-18 | Hardware: módulo ESP32-WROOM-32D (informado pela equipe), placa de 30 pinos, `board = esp32dev`. | Verificado com o esptool: chip **ESP32-D0WD-V3, revisão v3.1**, flash de 4 MB, MAC `a0:dd:6c:03:cd:00`, cristal de 40 MHz. Conversor USB-serial **WCH CH340** (VID:PID `1A86:7523`) na **COM5**. *Observação, sem conclusão:* o D0WD-V3 é o chip típico do WROOM-32E. Vale conferir a marcação física do módulo. Isso não afeta a Fase 1. |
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
