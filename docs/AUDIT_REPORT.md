# TinyML-Verify — Relatório de Auditoria Técnica (Fase 0)

**Data:** 2026-11-27
**Escopo:** auditoria somente leitura de `artefatos/` frente à Especificação Técnica v0.1 e ao prompt de engenharia.
**Status do Gate 0:** **metadados confirmados; aguarda revisão da equipe.** Os metadados foram extraídos pelo esquema FlatBuffers e, depois da instalação do ambiente, **confirmados com `tf.lite.Interpreter` (TF 2.22.0rc0), com 0 divergências** (ver `docs/ENVIRONMENT.md`). Acurácia de referência em `X_test`: float32 77,50%, INT8 77,83%.

> **Atualização (pós-auditoria):** o ambiente descrito no §2.3 foi instalado depois, com autorização. O estado atual está em `docs/ENVIRONMENT.md`. Os itens R-01, D-14, D-15 e I-11 estão resolvidos quanto à instalação. D-19 (inicializar o git) segue pendente como decisão.

> Nenhum arquivo em `artefatos/` foi criado, modificado, movido ou removido. Os únicos arquivos novos estão em `docs/`:
> `docs/AUDIT_REPORT.md` (este relatório) e `docs/audit/` (scripts de auditoria somente leitura e suas saídas brutas em JSON).

---

## Sumário executivo

| # | Achado | Severidade | Seção |
|---|---|---|---|
| A1 | Os harnesses **não modelam a semântica real do TFLite**. Eles ignoram os zero-points (`-128` na entrada e nas ativações), a quantização **por canal** dos pesos, a requantização entre camadas e a LOGISTIC INT8. A sigmoide dos harnesses é uma aproximação inventada, `(x+500)/8`. `harness_composicional.c` se declara "FIEL ao TFLite", o que não procede. | **Crítica** | §5 |
| A2 | A **P1 da camada 1 nunca foi verificada com sucesso**: os logs mostram k-indução UNKNOWN em k=50 e 32/32 neurônios com timeout. O harness monolítico `harness.c` também nunca concluiu. Só há resultados SUCCESSFUL para a camada 2 (por neurônio) e para a camada de saída. | **Crítica** (afeta a alegação "P1/P2 da Parte I") | §6 |
| A3 | **24,7% das janelas rotuladas como classe 1 ("arritmia") vêm de anotações que não são batimentos** (`"` comentário, `+` mudança de ritmo, `~` ruído, `\|` artefato, `x` onda P não conduzida). | **Alta** (validade científica do rótulo) | §4.2 |
| A4 | O sinal de treino tem **offset DC de ~4,8 mV**, porque os headers do `x_mitdb` declaram `baseline = 0` (formato `200(0)`). A entrada real representável pelo TFLite é `[0, 7,875] mV`. | **Alta** (contrato de dados e AD8232) | §4.1, §3 |
| A5 | O domínio de entrada `[-64, 64]` usado nos harnesses cobre **apenas 49,3% das janelas reais**. Os valores INT8 observados vão de `-79` a `127`. | **Alta** | §5.3 |
| A6 | Vários logs **não correspondem às revisões atuais dos harnesses** (números de linha e limites diferentes). Nenhum log registra o comando, as flags, o timeout ou o unwind usados. | **Alta** (reprodutibilidade) | §6.2 |
| A7 | O `.tflite` contém 8 operadores, incluindo `SHAPE`, `STRIDED_SLICE` e `PACK`, gerados pelo `Flatten` dinâmico. O resolver do TFLite Micro precisa registrá-los. | Média | §3.2 |
| A8 | O dataset **não é reprodutível** a partir do script (`np.random.choice` sem semente) e o treino também não tem semente. Os `.npy` e o `.h5` existentes são a única fonte de verdade. | Média | §4.3 |
| A9 | O CEGIS tem um **conflito de regras**: se os vetores de replay HIL vierem de `X_test`, um candidato divergente **não pode** entrar na calibração (regra 12). Falta definir a origem dos contraexemplos. | Alta (decisão) | §8 |
| A10 | O ambiente atual não tem TensorFlow, ESBMC, `wfdb`, `h5py`, git nem a plataforma `espressif32` do PlatformIO. | Bloqueador operacional | §2.3 |

---

## 1. Inconsistências entre a solicitação, a especificação e o workspace

| ID | Inconsistência | Implicação |
|---|---|---|
| I-01 | A solicitação cita `docs/ESPECIFICACAO_TECNICA.md` e `docs/PROMPT_CLAUDE_CODE.md`. Esses arquivos **não existem**: os documentos estão em `artefatos/docs/ESPECIFICACAO_TECNICA_TinyML_Verify.md` e `artefatos/docs/PROMPT_CLAUDE_CODE_TinyML_Verify.md`. Também não existia `docs/` na raiz. | Foram usadas as versões em `artefatos/docs/`. Falta definir qual é o local canônico e se esses documentos fazem parte dos "artefatos originais" congelados. |
| I-02 | O prompt afirma que "os harnesses fornecidos são as versões finais usadas nos resultados". Os logs `log_comp_output.txt`, `log_layer2_all.txt` e `log_bmc_*.txt` referenciam revisões **diferentes** das atuais (§6.2). | Não é possível reproduzir esses resultados com os arquivos entregues. A rastreabilidade arquivo → log está quebrada. |
| I-03 | O cabeçalho de `harness_composicional.c` diz "verificação composicional FIEL ao TFLite. Ativações intermediárias INT8 pós-ReLU => [0,127]". No `.tflite` real, as ativações pós-ReLU têm `zero_point = -128`, então o intervalo INT8 é `[-128, 127]` e o operando efetivo é `[0, 255]`. | A alegação de fidelidade não se sustenta. Os resultados valem para um modelo aritmético diferente. |
| I-04 | A P2 está codificada como `prediction ∈ [0,127]`. Na saída real (LOGISTIC), `scale = 1/256` e `zero_point = -128`, então **todo** o intervalo `[-128,127]` é válido e corresponde a probabilidades `[0; 0,996]`. | A P2 dos harnesses se refere à sigmoide aproximada, não ao modelo implantado. |
| I-05 | A especificação (§3/§4.4) e o prompt tratam a Parte I como tendo "resultados ESBMC para P1/P2". Os logs mostram a camada 1 sem prova e o harness completo sem veredito. | Qualquer texto que afirme que P1 está provada para a rede inteira precisa ser revisto pela equipe. |
| I-06 | `train_and_quantize.py` comenta "Usamos 100 amostras **aleatórias** do treino", mas o código usa as **100 primeiras** (`X_train[i:i+1]`). A especificação descreve corretamente o código. | Só o comentário está errado. Para o CEGIS vale o código (primeiras 100). |
| I-07 | `extract_weights_to_c.py` afirma que o TFLite armazena pesos como `[in, out]` e transpõe. O TFLite real armazena `[out, in]` (`[32,187]`). O filtro por nome (`kernel`/`weight`) também não casa com os nomes reais (`.../MatMul`). | `model_weights.h` contém **só biases**, rotulados na ordem inversa (`bias_layer1[1]` é o bias da saída, `bias_layer3[32]` é o da camada 1). Nenhum harness inclui esse arquivo, então não há impacto nos resultados, mas ele é um artefato enganoso. |
| I-08 | A especificação descreve a MLP como Flatten → Dense → Dense → Dense. O `.tflite` tem 8 operadores: `SHAPE`, `STRIDED_SLICE`, `PACK`, `RESHAPE`, 3× `FULLY_CONNECTED` e `LOGISTIC`. | O resolver TFLM precisa de 6 kernels distintos, não 3 (§3.2). |
| I-09 | `processar_dataset.py` usa `p_signal[:, 0]` assumindo a derivação MLII. Em `x_114.hea`, o canal 0 é **V5** (MLII está no canal 1). | Os batimentos do registro 114 vêm de outra derivação. Isso é heterogeneidade não documentada no dataset congelado. |
| I-10 | A especificação descreve a classe 1 como "demais símbolos anotados". Isso é fiel ao código, mas não deixa explícito que inclui anotações de não-batimento (A3). | Afeta a interpretação de "arritmia" e de qualquer contraexemplo. |
| I-11 | A especificação (§10, Fase 0) pede inspeção via `tf.lite.Interpreter`. O TF não está instalado e o prompt proíbe instalar sem autorização. | Os metadados foram extraídos pelo esquema FlatBuffers. Eles batem 100% com `model_weights_2.h` (que foi gerado pelo Interpreter), mas a confirmação formal pelo Interpreter fica pendente. |

---

## 2. Inventário

### 2.1 Árvore e hashes (SHA-256, primeiros 16 hex)

```text
artefatos/
├── processar_dataset.py          2bb46ada9152b4ba
├── train_and_quantize.py         6d60d788207699bd
├── inspecionar_dataset.py        bb876480a336559f
├── debug_tflite.py               1a80a3043c1cefa3
├── extract_weights_to_c.py       d7211f5a3088b2e7
├── extract_weights_to_c2.py      40db81cc7afc7d4b
├── modelo_cardiaco_float32.h5    b3249f318181dabf  (111 912 B)
├── modelo_cardiaco_int8.tflite   a09bca3725c99869  (11 328 B; sha256 completo: a09bca3725c998697cb5498973bde0f62f7f0980c2523db5952a87c6ab5027be)
├── .vscode/settings.json
├── dataset/
│   ├── X_train.npy  afcca7557784c4e4   (2400×187 float64)
│   ├── y_train.npy  aab9d51024cc45e4   (2400 int64)
│   ├── X_test.npy   199dae7575d1defb   (600×187 float64)
│   └── y_test.npy   b79cba4e96c2e747   (600 int64)
├── verificacao/
│   ├── harness.c                49ba81864694cddc
│   ├── harness_composicional.c  428f03f9cc780afe
│   ├── harness_layer1.c         6136b320305918e3
│   ├── harness_layer1_neuron.c  ebefb87dcd5169c7
│   ├── harness_layer2.c         3b512e08085725fd
│   ├── harness_layer2_neuron.c  b90db12d4c882db3
│   ├── harness_output.c         9e5b6f797d587c1f
│   ├── model_weights.h          910d4d5e329183de  (só biases; ver I-07)
│   ├── model_weights_2.h        597b67900361cf39  (idêntico ao .tflite; ver §3.3)
│   └── 15 logs (ver §6)
├── x_mitdb/   23 registros (x_108 … x_234): .hea/.dat/.atr + RECORDS + ANNOTATORS
├── ad8232-test/   platformio.ini, src/main.cpp, include/lib/test (READMEs padrão PlatformIO)
└── docs/      especificação e prompt (ver I-01)
```

A lista completa de hashes (incluindo `x_mitdb/`) está em `docs/audit/audit_data.json` (chave `sha256`).

### 2.2 Dependências implícitas nos scripts

| Script | Dependências | Observação |
|---|---|---|
| `processar_dataset.py` | `wfdb`, `numpy`, `scikit-learn` | Caminhos relativos ao CWD; `except Exception` engole erros por registro |
| `train_and_quantize.py` | `tensorflow`, `numpy` | Sem seeds; versão do TF não fixada |
| `debug_tflite.py`, `extract_weights_to_c*.py` | `tensorflow`, `numpy` | Escrevem em `verificacao/` — **executá-los sobrescreveria artefatos originais** |
| `inspecionar_dataset.py` | `numpy` | — |
| Firmware | PlatformIO, `espressif32` (sem versão), Arduino | Sem `lib_deps` |
| Harnesses | ESBMC 8.5.0 (pelos logs), Bitwuzla 0.9.0 / Z3 4.13.3 / Boolector 3.2.4 | Usam `nondet_*` e `__ESBMC_assume` (específicos do ESBMC) |

Versão do conversor registrada no `CONVERSION_METADATA` do `.tflite`: **`2.22.0-rc0`** (string literal no arquivo). O `.h5` usa nomes de camada típicos de Keras 3 (`input_layer`), mas a versão exata não pôde ser lida sem `h5py`.

### 2.3 Ambiente desta máquina (verificado, nada instalado)

| Item | Windows | WSL (Ubuntu, WSL2) |
|---|---|---|
| Python | 3.15.2 (+ CPython 3.15.2 via `uv`) | 3.14.4 |
| numpy / scikit-learn | sim / sim | não / não |
| tensorflow / tflite-runtime / ai-edge-litert | **não** | **não** |
| wfdb / h5py | **não** | **não** |
| ESBMC / Bitwuzla / Z3 / Boolector | **não** | **não** |
| PlatformIO Core | 6.2.0 (`~/.platformio/penv`) | não |
| Plataforma `espressif32` | **não instalada** (só `contrib-piohome`) | — |
| git | **não encontrado** | — |

Implicações: (a) o firmware de diagnóstico nunca foi compilado nesta máquina; (b) os resultados ESBMC vieram de outra máquina; (c) o workspace **não é um repositório git**; (d) é provável que o TF não tenha wheels para Python 3.15/3.14, então será necessário um ambiente com versão de Python suportada (decisão D-14).

---

## 3. Contrato real do modelo INT8 (extraído do `.tflite`)

Ferramenta: `docs/audit/audit_tflite.py` (parser FlatBuffers, somente leitura). Saída completa: `docs/audit/tflite_meta.json`.

### 3.1 Entrada e saída

| Tensor | Nome | Shape | dtype | scale | zero_point | quantized_dimension | Faixa real representável |
|---|---|---|---|---|---|---|---|
| Entrada (idx 0) | `serving_default_keras_tensor:0` | `[1, 187, 1]` | INT8 | 0.030882352963 (= 7,875/255) | **-128** | 0 | `[0,000; 7,875]` (unidade de `p_signal`, mV) |
| Saída (idx 17) | `StatefulPartitionedCall_1:0` | `[1, 1]` | INT8 | 0.00390625 (= 1/256) | **-128** | 0 | `[0; 0,99609]` (probabilidade sigmoide) |

Conversões, usando os metadados reais:

- entrada: `q = clamp(round(x / 0.030882352963) - 128, -128, 127)`
- saída: `p = (q + 128) / 256`. A resolução da saída INT8 é **1/256 ≈ 0,0039**. Um `delta` de P4 abaixo desse valor não é observável na saída do dispositivo.

### 3.2 Grafo de operadores

| # | Operador (código) | Versão | Entradas → saída | Opções |
|---|---|---|---|---|
| 0 | `SHAPE` (77) | 1 | t0 → t10 | — |
| 1 | `STRIDED_SLICE` (45) | 1 | t10,t1,t2,t2 → t11 | — |
| 2 | `PACK` (83) | 1 | t11,t3 → t12 | — |
| 3 | `RESHAPE` (22) | 1 | t0,t12 → t13 `[1,187]` | — |
| 4 | `FULLY_CONNECTED` (9) | 4 | t13,W1,b1 → t14 `[1,32]` | **ReLU fundida** |
| 5 | `FULLY_CONNECTED` | 4 | t14,W2,b2 → t15 `[1,16]` | **ReLU fundida** |
| 6 | `FULLY_CONNECTED` | 4 | t15,W3,b3 → t16 `[1,1]` | sem ativação |
| 7 | `LOGISTIC` (14) | 2 | t16 → t17 | — |

Metadado `min_runtime_version = 1.14.0`. Há 1 subgrafo.

### 3.3 Parâmetros internos

| Tensor | Shape | Quantização | Observação |
|---|---|---|---|
| W1 `dense_1/MatMul` | `[32, 187]` INT8 | **por canal** (32 escalas, ~1,3e-3 a 1,7e-3), zp = 0 | layout `[out][in]` |
| b1 | `[32]` INT32 | por canal (scale = s_in·s_w[c]) | |
| ativação 1 (t14) | `[1,32]` INT8 | scale 0.051872, **zp -128** | ReLU ⇒ grampo inferior em -128 |
| W2 `dense_2/MatMul` | `[16, 32]` INT8 | **por canal** (16 escalas), zp = 0 | |
| ativação 2 (t15) | `[1,16]` INT8 | scale 0.035062, **zp -128** | |
| W3 `output/MatMul` | `[1, 16]` INT8 | scale 0.004526, zp = 0 | por tensor (1 canal) |
| pré-sigmoide (t16) | `[1,1]` INT8 | scale 0.042085, **zp -33** | logit quantizado; não é exposto como saída |

**Conferência de procedência:** os 6 arrays de `model_weights_2.h` são **idênticos elemento a elemento** aos tensores do `.tflite` (5984 + 32 + 512 + 16 + 16 + 1 valores). Isso confirma que os harnesses usam os pesos do modelo implantado.

### 3.4 Semântica INT8 que um harness fiel precisaria modelar

Para cada FC (kernel de referência TFLite/TFLM, pesos simétricos):

```
acc_c   = Σ_j W[c][j] · (x_j − zp_in) + b[c]                (int32)
y_c     = zp_out + MultiplyByQuantizedMultiplier(acc_c, M_c, shift_c)
          com M_c·2^shift_c ≈ s_in · s_w[c] / s_out          (por canal; aritmética de ponto fixo int64)
y_c     = clamp(y_c, act_min, act_max)                       (ReLU: act_min = zp_out = -128)
```

A LOGISTIC INT8 no TFLM usa uma implementação inteira em ponto fixo própria, que não corresponde a `(x+500)/8`. A fidelidade bit a bit entre harness, TFLite Python e TFLite Micro precisa ser **testada empiricamente** e não pode ser presumida (Fase 2 / Fase 5).

### 3.5 Compatibilidade com o TFLite Micro (sem instalar nada)

- Kernels necessários: `SHAPE`, `STRIDED_SLICE`, `PACK`, `RESHAPE`, `FULLY_CONNECTED` (INT8, pesos por canal) e `LOGISTIC` (INT8). Todos existem na árvore de referência do TFLite Micro, mas **o registro e o suporte a INT32 em `STRIDED_SLICE`/`PACK` devem ser confirmados compilando um `MicroMutableOpResolver<6>` na Fase 2**.
- Caminhos possíveis para o ESP32 (decisão D-13):
  1. **ESP-IDF + componente oficial `espressif/esp-tflite-micro`** (com ESP-NN). É mantido pela Espressif e usável via PlatformIO `framework = espidf` ou ESP-IDF puro.
  2. **Arduino + port comunitário** do TFLite Micro. Mantém o código atual em Arduino, mas os ports costumam ficar defasados do TFLM upstream.
  3. **Arduino como componente do ESP-IDF** + `esp-tflite-micro`. Permite usar a API Arduino e o componente oficial juntos.
- Recomendação para validação da equipe: opção 1 ou 3, com versões **fixadas** de ESP-IDF, `esp-tflite-micro` e plataforma PlatformIO. As versões exatas devem ser escolhidas na Fase 1, depois de confirmar a placa (D-18). Não proponho números de versão sem testá-los.
- Tamanho: modelo de 11,3 KB. A arena estimada é pequena (maior ativação: 187 B), mas o valor real deve ser medido com `arena_used_bytes()`.

---

## 4. Dados e pré-processamento

Ferramenta: `docs/audit/audit_data.py`. Saída: `docs/audit/audit_data.json`.

### 4.1 Estatísticas do dataset congelado

| Array | Shape | dtype | min | max | média | desvio |
|---|---|---|---|---|---|---|
| X_train | 2400×187 | float64 | 1,515 | 7,940 | 4,788 | 0,524 |
| X_test | 600×187 | float64 | 2,325 | 7,845 | 4,789 | 0,533 |
| y_train | 2400 | int64 | 0: 1205 / 1: 1195 | | | |
| y_test | 600 | int64 | 0: 295 / 1: 305 | | | |

- **Offset DC:** todos os 23 headers declaram ganho `200(0)`, ou seja, baseline explícito 0 em vez do `adczero = 1024`. Com isso, `p_signal = adc/200`, que gira em torno de 4,8 mV. O modelo foi treinado nessa representação. Isso é central para qualquer mapeamento AD8232 → modelo (D-06) e **não** está documentado na especificação.
- Quantização de entrada aplicada aos dados reais: `q ∈ [-79, 127]`. A saturação superior é rara (fração 1,8e-5 das amostras, porque `max = 7,94 > 7,875`).
- Calibração PTQ (100 primeiras de X_train): faixa `[2,645; 7,875]`, rótulos 54 × 0 / 46 × 1.
- Duplicatas e vazamento exato: 0 janelas idênticas entre treino e teste, 0 janelas com rótulos conflitantes, 0 janelas de teste que compartilham um segmento de 160 amostras com o treino (deslocamento de até ±9).
- **Divisão intra-paciente:** a divisão é por batimento, não por paciente. Os mesmos 23 pacientes aparecem em treino e teste. Isso não é vazamento exato, mas limita o que "conjunto de teste independente" significa no RF-13 (D-25).

### 4.2 Rótulos (anotações `.atr`, lidas pelo formato MIT sem `wfdb`)

Reaplicando a lógica do script sobre os 23 registros: 16 529 janelas válidas, 14 756 com rótulo 0 e 1 773 com rótulo 1. Como a classe 1 tem só 1 773 exemplos e o script toma 1 500 de cada classe, isso é consistente com 3 000 janelas no total (2 400 + 600).

Composição da classe 1 nas janelas válidas:

| Símbolo | Significado (WFDB) | Nº | É batimento? |
|---|---|---|---|
| V | contração ventricular prematura | 761 | sim |
| A | batimento atrial prematuro | 518 | sim |
| `"` | comentário | 170 | **não** |
| `+` | mudança de ritmo | 161 | **não** |
| `~` | mudança de qualidade de sinal/ruído | 71 | **não** |
| `\|` | artefato isolado tipo QRS | 30 | **não** |
| J | prematuro juncional | 30 | sim |
| F | fusão | 22 | sim |
| x | onda P não conduzida | 6 | **não** (não-QRS) |
| a | atrial prematuro aberrante | 4 | sim |

São **438 de 1 773 (24,7%)** janelas de classe 1 centradas em anotações que não são batimentos. É esperado que cerca de um quarto da classe "arritmia" de treino e teste seja desse tipo. Os `.npy` congelados não guardam o símbolo de origem, então não é possível dizer quais amostras exatas são afetadas sem reprocessar (o que não é reprodutível, ver §4.3).

### 4.3 Reprodutibilidade

- `processar_dataset.py`: `np.random.choice` **sem semente**. Reexecutá-lo produziria outra amostragem e outro split. Os `.npy` existentes devem ser tratados como congelados.
- `train_and_quantize.py`: treino sem semente. Reexecutá-lo produziria outro `.h5`. **Um pipeline CEGIS deve partir do `.h5` existente e refazer apenas a conversão PTQ**, nunca retreinar (D-22).
- Ao rodar `train_and_quantize.py`, o `.h5`, o `.tflite` e o dataset (lido) seriam sobrescritos no CWD. Executar esses scripts originais dentro de `artefatos/` é um **risco de destruição de artefatos**.

---

## 5. Harnesses: fidelidade semântica

### 5.1 Divergências harness × TFLite real

| Aspecto | TFLite real | `harness.c` | `harness_composicional.c` / `harness_layer*.c` / `harness_output.c` |
|---|---|---|---|
| Offset da entrada (`zp_in = -128`) | operando `x - zp ∈ [0,255]` | ignora: usa `x` cru | ignora |
| Domínio de entrada | `q ∈ [-128,127]`; dados reais `[-79,127]` | `assume [-64,64]` (variante `V1`: irrestrito) | `assume [-64,64]` |
| Bias | somado antes da requantização | somado | **não somado** nas camadas 1 e 2; somado na saída |
| Requantização por canal (M_c, shift_c) | sim | **ausente**: passa `int32` cru adiante | ausente |
| Ativações intermediárias | INT8, zp -128 | `int32` sem limite | `[0,127]` (`composicional`, `layer2.c`) ou `[-128,127]` (`layer2_neuron.c`, `output.c`). Os arquivos **são inconsistentes entre si** |
| Sigmoide | LOGISTIC INT8 de ponto fixo, saída zp -128 | `(x+500)/8` com grampos ±500 | idem |
| P2 | saída ∈ `[-128,127]` sempre (tautológico por tipo) | `∈ [0,127]` | `∈ [0,127]` |
| P1 (overflow int32) | — | `assert(acc >= INT32_MIN && acc <= INT32_MAX)` é **tautológico** para `int32_t`; a detecção real depende de `--overflow-check` | limites indutivos explícitos (não tautológicos) |

Consequência: os resultados SUCCESSFUL existentes valem para **um modelo aritmético diferente do implantado**. Eles podem ser úteis como resultado sobre "acumuladores com estes pesos inteiros em dado domínio", mas não como prova sobre o TFLite. No `harness.c`, passar acumuladores `int32` não requantizados para a camada seguinte (valores de até ~10⁶ multiplicados por pesos e somados 32 vezes) pode gerar overflows que **não existem** no TFLite.

### 5.2 Observação quantitativa sobre P1 (cálculo próprio)

Análise intervalar com os pesos reais e o operando TFLite `x - zp ∈ [0,255]`, para **todo** o domínio INT8:

| Camada | |acc| máximo (sem bias) | Limite asserido nos harnesses |
|---|---|---|
| FC1 | [-1 734 000; 1 586 355] | (por `j`) 1 519 616 para entrada `[-64,64]` cru |
| FC2 | [-343 740; 387 090] | 516 128 / 520 192 |
| Saída | [-169 320; 147 900] | 258 064 / 260 096 |

Todos ficam ordens de grandeza abaixo de 2³¹. Assim, **a ausência de overflow no acumulador int32 vale para qualquer entrada INT8 por aritmética intervalar simples**, sem SMT. Os timeouts da camada 1 vêm do custo do solver, não da dificuldade da propriedade. Essa observação é minha e não substitui uma decisão da equipe sobre como redefinir ou reapresentar P1 (D-16). A requantização (multiplicação int64 com arredondamento) não foi coberta por essa análise.

### 5.3 Domínio `[-64,64]`

- Fração de amostras com `q ∈ [-64,64]`: 97,1%.
- Fração de **janelas inteiras** com todas as 187 amostras em `[-64,64]`: **49,3%**.
- Em valores reais, `q ∈ [-64,64]` corresponde a `[1,98; 5,93] mV`. Picos de QRS acima de ~5,9 mV ficam fora do domínio.

O comentário do harness ("sinais ECG quantizados raramente saturam") não se confirma nos dados reais.

---

## 6. Logs ESBMC

### 6.1 Resultados por log

| Log | Harness | Solver | Resultado | Observação |
|---|---|---|---|---|
| `log_output_int8.txt` | `harness_output.c` (atual, `[-128,127]`) | Bitwuzla 0.9.0 | **SUCCESSFUL** (24/24) | corresponde ao arquivo atual |
| `log_comp_output.txt` | `harness_output.c` (**revisão anterior**, `[0,127]`, limite 258 064) | Bitwuzla | SUCCESSFUL (23/23) | arquivo dessa revisão ausente |
| `log_layer2_int8_all.txt` | `harness_layer2_neuron.c` (provável atual), 16 neurônios | Bitwuzla | **16/16 SUCCESSFUL** (23 props) | sem cabeçalho/comando |
| `log_layer2_all.txt` | `harness_layer2_neuron.c` (provável revisão `[0,127]`), 16 neurônios | Bitwuzla | 16/16 SUCCESSFUL (22 props) | revisão ausente |
| `log_comp_layer2.txt` | `harness_layer2.c` (monolítico) | Bitwuzla | **Timeout** | 1219 VCCs |
| `log_layer2_z3.txt` | `harness_layer2.c` | Z3 4.13.3 | **Timeout** | |
| `log_comp_layer1.txt` | `harness_layer1.c` | Bitwuzla, k-indução | **UNKNOWN** (k = 1..50) | forward condition nunca prova |
| `log_layer1_all.txt` | `harness_layer1_neuron.c` × 32 | Bitwuzla | **32/32 Timeout** | contém só os trechos finais |
| `log_bmc_overflow.txt` | `harness.c` (revisão anterior) | Bitwuzla | **Timeout** | 20 160 VCCs |
| `log_bmc_z3.txt` | `harness.c` (revisão anterior) | Z3 | **sem veredito** (log termina em "Solving…") | execução interrompida? |
| `log_bmc_boolector.txt` | `harness.c` (revisão anterior) | Boolector 3.2.4 | **sem veredito** | idem |
| `log_kind_seq_v1.txt` | `harness.c -DV1` | Bitwuzla, k-indução | Timeout em k=6 | |
| `log_kind_seq_v2.txt` | `harness.c` (atual) | Bitwuzla, k-indução | Timeout em k=6 | |
| `log_kind_parallel.txt` | `harness.c` (revisão anterior) | Bitwuzla, k-indução paralela | **UNKNOWN** / timeout | |
| `log_anexo_a3.txt` | resumo editado manualmente | — | — | contém "[repetição do padrão…]"; codificação quebrada (`SaÃ­da`) |

### 6.2 Problemas de procedência

- `log_bmc_*.txt` e `log_kind_parallel.txt` referenciam o laço de `main` em `harness.c` **linha 168**. No arquivo atual, o laço está na linha 169. `log_kind_seq_v2.txt` já referencia a 169.
- `log_comp_output.txt` e `log_layer2_all.txt` asserem limites ou domínios que não existem nos arquivos atuais.
- **Nenhum log contém a linha de comando**, as flags (`--k-induction`, `--overflow-check`, `--unwind`, `--timeout`, `-DNEURON=`), o timeout usado, a data ou o hash do harness. A versão `ESBMC 8.5.0` aparece só no rodapé de alguns logs.

---

## 7. Firmware `ad8232-test`

| Item | Estado | Observação |
|---|---|---|
| Pinos | OUTPUT GPIO36, LO- GPIO4, LO+ GPIO2 | Coincide com a especificação §4.3. GPIO2 é pino de strapping e, em muitos DevKits, também está ligado ao LED onboard |
| Amostragem | `millis()` + 100 ms (10 Hz, polling) | Diagnóstico; inadequado para 360 Hz (RF-03) |
| ADC | `analogRead` **e** `analogReadMilliVolts` em conversões separadas | Os dois valores impressos **não são da mesma amostra** |
| Saída serial | texto verboso, ~150 B por amostra a 115 200 baud | A 360 Hz isso exigiria ~54 kB/s, acima dos ~11,5 kB/s do link. Protocolo binário e/ou baud maior são obrigatórios (D-18) |
| LO± | `digitalRead` com `INPUT` (sem pull) | A lógica dos níveis não foi validada (RF-02) |
| Build | `platform = espressif32` **sem versão**; `board = esp32dev` genérico; sem `lib_deps` | Build não reprodutível (RNF). Nunca compilado nesta máquina (a plataforma não está instalada) |
| Versão/ID | nenhuma | RF-01 não atendido |

O firmware deve ser preservado como baseline. A pinagem proposta (LO+ GPIO32, LO- GPIO33) usa pinos ADC1 de uso geral no ESP32 clássico. A disponibilidade física depende da placa exata (D-18).

---

## 8. Riscos e bloqueadores

| ID | Risco / bloqueador | Prob. | Impacto | Mitigação proposta (a aprovar) |
|---|---|---|---|---|
| R-01 | Ambiente sem TF, ESBMC, wfdb, h5py, git e `espressif32` | certo | bloqueia as Fases 1–6 | Autorizar a criação de um ambiente isolado com versões fixadas (D-14, D-15, D-19) |
| R-02 | A re-PTQ com outra versão do TF não reproduz o `.tflite` original | média | invalida a comparação antes/depois do CEGIS | **Teste de baseline**: reconverter o `.h5` com as 100 primeiras amostras e comparar escalas, zps e pesos com o original **antes** de qualquer CEGIS (D-22) |
| R-03 | O `.h5` não carrega em Keras/TF modernos (formato legado vs Keras 3) | média | bloqueia a referência float32 e a re-PTQ | Testar o carregamento na Fase 4; fixar a versão |
| R-04 | Harness ≠ TFLite (A1) | certo | qualquer P4 formal sobre o harness atual seria sobre outro modelo | Novo harness fiel, validado contra TFLite Python bit a bit (D-16) |
| R-05 | Contraexemplos só podem vir de dados fora de `X_test` (regra 12) | certo | o ciclo CEGIS pode ficar sem fonte de candidatos legítima | Definir a fonte: `X_train`, registros/anotações não usados, vetores sintéticos do ESBMC (D-21) |
| R-06 | Adicionar 1 vetor a 100 de calibração pode não alterar as faixas (se estiver dentro do min/max) **ou** alterar todas as escalas | alta | CEGIS pode não convergir ou causar regressão global | Registrar diffs de todos os parâmetros por iteração; critérios D-09 e D-10 |
| R-07 | Mapeamento AD8232 → representação de treino (offset ~4,8 mV, ganho 200 ADC/mV, 11 bits) indefinido | certo | o caminho analógico não pode alimentar o modelo (bloqueador §8 da especificação) | Manter o AD8232 só para aquisição até D-06 e D-07 |
| R-08 | Ruído de rótulo (A3) e divisão intra-paciente | certo | limita as alegações de acurácia e "arritmia" | Documentar como limitação. Os artefatos estão congelados, não alterar |
| R-09 | `delta` < 1/256 inobservável na saída INT8 | — | P4 empírica degenerada | Definir `delta` em unidades de probabilidade ≥ resolução (D-01, D-02) |
| R-10 | Precisão do ADC do ESP32 (não linearidade com 11 dB) e taxa serial | alta | qualidade da aquisição | Calibração eFuse/`esp_adc_cali`; protocolo binário |
| R-11 | Executar os scripts originais sobrescreve artefatos | média | perda de evidência | Nunca executar scripts com CWD em `artefatos/`; usar cópias com saída redirecionada |
| R-12 | Segurança elétrica com eletrodos | — | segurança pessoal | Bateria, sem conexão à rede; protocolo da especificação §12 |

---

## 9. Matriz de rastreabilidade (requisito → artefato → lacuna → teste)

| Req. | Artefato existente | Estado | Lacuna | Teste necessário | Fase |
|---|---|---|---|---|---|
| RF-01 Inicialização/versão | `ad8232-test/src/main.cpp` | parcial | sem versão de firmware/protocolo/modelo; sem `GET_INFO` | integração: `PING`/`GET_INFO` retornam versão, `model_id` e estado | 1 |
| RF-02 LO± | `main.cpp` (GPIO2/4) | parcial | lógica dos níveis não validada; pinos novos a confirmar | bancada: eletrodos conectados/desconectados × níveis lidos (registrar a tabela) | 3 |
| RF-03 Aquisição 360 Hz | — (só 10 Hz por polling) | ausente | timer/tarefa/ADC contínuo; contador; overrun | medição de taxa efetiva (contador vs relógio do PC, ≥ 10 min); contagem de perdas | 3 |
| RF-04 Exportação bruta | — | ausente | formato binário + metadados | unitário: parser reconstrói N amostras; integração: CRC e contador sem lacunas | 3 |
| RF-05 Inferência 187×INT8 | `.tflite` (contrato §3) | ausente no firmware | integração TFLM; resolver com 6 ops; arena | unitário embarcado: tamanho ≠ 187 é rejeitado; arena medida | 2 |
| RF-06 Resultado bruto | — | ausente | `output_int8`, `latency_us`, `request_id`, `model_id` | integração: campos presentes; saída igual à do TFLite Python | 2 |
| RF-07 Protocolo robusto | — | ausente | framing, CRC, versão, timeout | unitário (PC): CRC, frames truncados/corrompidos, versão errada ⇒ sem inferência; fuzz | 1 |
| RF-08 Cliente Python | — | ausente | correlação por `request_id`, retry idempotente | unitário com porta serial simulada; teste de retry sem inferência duplicada | 1/4 |
| RF-09 Comparação float32 × INT8 | `.h5`, `.tflite` | ausente | ambiente TF; carregar `.h5`; quantização de entrada §3.1 | unitário: quant/dequant com metadados reais; integração: 3 caminhos (float32, TFLite Py, ESP32) no mesmo vetor | 4 |
| RF-10 Candidato P4 | — | ausente | `delta` (D-01); log JSONL | unitário: cálculo de Delta e limiar; o rótulo "candidato" ≠ "formal" | 4 |
| RF-11 Harness P4 | `harness.c` (P4 omitida) | ausente | semântica (D-02..D-04); fidelidade (A1) | fidelidade: harness × TFLite Python bit a bit em N vetores; ESBMC concreto + simbólico | 5 |
| RF-12 CEGIS | `train_and_quantize.py`, `extract_weights_to_c2.py` | parcial (scripts não parametrizados, sobrescrevem saída) | pipeline versionado, sem retreino | reprodução de baseline (R-02); verificação de que `X_test` ∉ calibração; hashes por iteração | 6 |
| RF-13 Regressão | `X_test`, logs P1/P2 | parcial | P1 da camada 1 nunca provada; métricas de baseline não registradas nos artefatos | acurácia float32/INT8 em `X_test` antes/depois; P1/P2/P4 re-executados com comando registrado | 4/6 |
| RF-14 AD8232 independente | `ad8232-test` | parcial | modo de aquisição separado do HIL | integração: aquisição sem modelo carregado/sem inferência | 3 |
| RNF build reproduzível | `platformio.ini` | não atende | versões não fixadas; sem git | build limpo em máquina nova gera binário com hash registrado | 1 |
| RNF sem quantização hardcoded | — | — | valores devem vir do `.tflite` | teste: parâmetros lidos do modelo coincidem com `tflite_meta.json` | 1/2 |
| RNF logs estruturados | logs ESBMC em texto livre | não atende | JSONL com comando, hash e versão | unitário: schema dos logs; wrapper ESBMC registra o comando | 4/5 |
| RNF separação de artefatos | — | — | estrutura §10 | teste: hashes de `artefatos/` inalterados ao fim de cada fase | todas |
| §8 contrato de dados | — | **metadados obtidos (§3)**; falta confirmar com o Interpreter | ambiente TF | teste: Interpreter × `tflite_meta.json` idênticos | 0→1 |

---

## 10. Estrutura de diretórios proposta (não criada)

```text
TinyML-Verify/
├── artefatos/                 # ORIGINAIS da Parte I — somente leitura (hashes em docs/audit)
├── docs/
│   ├── AUDIT_REPORT.md
│   ├── audit/                 # scripts e saídas da Fase 0
│   ├── PROTOCOL.md            # Fase 1
│   └── DECISIONS.md           # registro das decisões D-xx aprovadas
├── firmware/
│   ├── common/                # framing, CRC, definições do protocolo (C)
│   ├── hil_infer/             # PING/INFO → INFER_INT8 (Fases 1–2)
│   └── ad8232_acq/            # aquisição 360 Hz (Fase 3)
├── host/
│   ├── pyproject.toml         # dependências com versões fixadas
│   ├── tinyml_verify/         # protocol, serial_client, quant, reference, compare, ood, runlog
│   └── tests/
├── verification/
│   ├── p4/                    # harnesses P4 novos, versionados
│   ├── faithful/              # harness fiel ao TFLite (se aprovado, D-16)
│   └── run_esbmc.py           # wrapper que registra comando, versão, hashes, tempo
├── cegis/                     # pipeline: calibração versionada → PTQ → extração → harness
└── runs/<run_id>/             # manifest.json, entradas, logs JSONL, modelos/harness gerados
```

---

## 11. Decisões que a equipe precisa validar antes da Fase 1

**Da especificação (§13), agora com os dados da auditoria:**

| ID | Decisão | Insumo da auditoria |
|---|---|---|
| D-01 | Valor e unidade de `delta` (P4) | A saída INT8 tem resolução 1/256 ≈ 0,0039 em probabilidade |
| D-02 | Definição de `f32` e `fINT8`: probabilidade, logit ou outra | O TFLite expõe só a probabilidade. O logit INT8 (t16, scale 0,042, zp -33) é intermediário e não é exposto sem alterar a forma de execução |
| D-03 | Domínio de entrada de P4 | `[-64,64]` cobre 49% das janelas; dados reais `[-79,127]`; domínio completo `[-128,127]` |
| D-04 | P4 concreta, simbólica restrita ou ambas | — |
| D-05 | Método e limiar OOD (se incluído) | — |
| D-06 | Conversão AD8232 → representação MIT-BIH | Representação de treino: `adc_MIT/200` com baseline 0 (offset ~4,8 mV), 360 Hz, faixa quantizável `[0; 7,875]` |
| D-07 | O caminho analógico fará só aquisição/demonstração ou também inferência? | Bloqueador §8 da especificação permanece |
| D-08 | Versões de ESP32/placa, framework, TFLM e toolchain | §3.5 |
| D-09 | Critério de parada e limite de iterações do CEGIS | R-06 |
| D-10 | Critério de não-regressão (acurácia, P1/P2) | Não há métricas de baseline gravadas nos artefatos; P1 da camada 1 nunca foi provada |

**Novas, levantadas pela auditoria:**

| ID | Decisão |
|---|---|
| D-11 | Qual é o local canônico dos documentos (`docs/` ou `artefatos/docs/`) e eles entram no conjunto congelado? (I-01) |
| D-12 | Como reportar o ruído de rótulo (24,7% da classe 1 vinda de anotações que não são batimentos) e o canal V5 do registro 114? Proposta: documentar como limitação **sem** alterar o dataset congelado. |
| D-13 | Stack de firmware: ESP-IDF + `esp-tflite-micro`, Arduino como componente, ou port Arduino (§3.5) |
| D-14 | Ambiente Python: qual versão de Python e de TF usar? O conversor original foi `2.22.0-rc0`. Usar a mesma versão (se disponível) ou aceitar diferença validada pelo teste de baseline (R-02)? Onde criar o ambiente (venv via `uv` no Windows ou no WSL)? |
| D-15 | Autorizar a instalação de ESBMC (8.5.0, para reproduzir) e de quais solvers, no WSL |
| D-16 | Harnesses: (a) criar um harness **fiel ao TFLite** (zp, por canal, requantização, LOGISTIC) para P1/P2/P4; (b) manter os harnesses atuais como "modelo aritmético simplificado" com limitação documentada; ou (c) ambos. Também: como reapresentar a P1, dado que a análise intervalar já a garante para os acumuladores (§5.2) |
| D-17 | A equipe pode fornecer os comandos ESBMC, flags, timeouts e as revisões de harness que geraram cada log (§6.2)? Se não, os logs ficam marcados como "procedência parcial" |
| D-18 | Placa exata (modelo, revisão do módulo), pinos finais LO+/LO-, baud rate (115 200 é insuficiente para 360 Hz em texto) |
| D-19 | Instalar git e inicializar o repositório (com `artefatos/` versionado em LFS ou só por hash?) |
| D-20 | Confirmar a regra de nunca reexecutar `processar_dataset.py`/`train_and_quantize.py` originais e que o CEGIS parte do `.h5` congelado, sem retreino |
| D-21 | **Fonte dos contraexemplos CEGIS**, já que vetores de `X_test` são proibidos na calibração: `X_train` fora das 100 de calibração, janelas MIT-BIH não selecionadas, ou vetores sintéticos do ESBMC? |
| D-22 | Critério do teste de reprodução de baseline: re-PTQ deve dar arquivo byte-idêntico, parâmetros idênticos ou parâmetros dentro de uma tolerância? |
| D-23 | O que conta como "candidato" quando o replay HIL usa vetores de `X_test` (permitido para medir, proibido para calibrar)? |
| D-24 | Formato do protocolo serial: binário com framing (preferência da especificação) ou texto com delimitação? |
| D-25 | Como qualificar "conjunto de teste independente" (RF-13), dado que a divisão é intra-paciente? |

---

## 12. Reprodução desta auditoria

```powershell
python -I docs/audit/audit_tflite.py artefatos/modelo_cardiaco_int8.tflite docs/audit/tflite_meta.json
```

```powershell
python -I docs/audit/audit_data.py artefatos docs/audit
```

Requisito: apenas `numpy`. Os scripts só leem `artefatos/`. O segundo gera `docs/audit/audit_data.json` e lê `docs/audit/tflite_meta.json` e `docs/audit/tflite_meta_arrays.npz` (gerados pelo primeiro; o `.npz` não foi copiado e é recriado pelo comando acima).

**Gate 0 — o que falta para o fechamento:** (1) revisão deste relatório pela equipe; (2) respostas, ao menos, para D-08, D-13, D-14, D-15, D-18, D-19 e D-24, necessárias à Fase 1; (3) autorização para criar o ambiente e confirmar §3 via `tf.lite.Interpreter`.
