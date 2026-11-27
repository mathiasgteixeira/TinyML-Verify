# TinyML-Verify --- Especificação Técnica da Contribuição ESP32/HIL/CEGIS

**Versão:** 0.1 --- especificação inicial baseada nos artefatos
recebidos em `artefatos.zip` e nas decisões confirmadas pelo grupo.\
**Status:** proposta para orientar a implementação; parâmetros ainda não
confirmados estão explicitamente marcados como pendentes.

## 1. Objetivo

Desenvolver a infraestrutura embarcada e de integração experimental
necessária à Parte II do TinyML-Verify, contemplando:

1.  aquisição opcional de ECG pelo módulo AD8232 conectado ao ESP32;
2.  recepção de vetores de entrada de 187 elementos pela interface
    serial;
3.  execução do modelo quantizado INT8 no ESP32 com TensorFlow Lite
    Micro;
4.  retorno de resultados, latência e metadados ao computador;
5.  comparação, no computador, entre o modelo de referência float32 e a
    inferência INT8 executada no dispositivo;
6.  registro de entradas candidatas a contraexemplo;
7.  integração com uma extensão formal P4 baseada em ESBMC;
8.  automação controlada do ciclo CEGIS: inclusão do contraexemplo no
    conjunto de calibração, nova PTQ, extração dos parâmetros,
    atualização do harness e re-verificação;
9.  repetição do mesmo vetor no dispositivo após o refinamento e
    avaliação de regressões.

O ESP32 não executa o ESBMC. A verificação formal e o refinamento são
executados no computador/WSL. O AD8232 é uma fonte adicional de
aquisição e demonstração; a reprodução digital de vetores MIT-BIH
permanece necessária para experimentos controlados e reprodutíveis.

## 2. Escopo e limites científicos

### 2.1 Dentro do escopo

-   Firmware de aquisição e diagnóstico do AD8232.
-   Temporização de aquisição com taxa-alvo inicial de 360 Hz.
-   Bufferização de amostras.
-   Protocolo serial para receber vetores e devolver resultados.
-   Integração do modelo TFLite INT8 existente com TFLite Micro.
-   Cliente Python para orquestrar experimentos.
-   Comparação numérica entre saída float32 e saída INT8 desquantizada.
-   Registro de divergências e candidatos OOD.
-   Harness P4 e integração com ESBMC.
-   Pipeline de re-PTQ e re-extração de parâmetros, com preservação dos
    artefatos anteriores.
-   Testes, logs, documentação e reprodutibilidade.

### 2.2 Fora do escopo, salvo decisão científica posterior

-   Diagnóstico médico ou uso clínico.
-   Alegar que um sinal sintético representa uma arritmia clinicamente
    validada.
-   Criar novas classes no classificador.
-   Alterar silenciosamente arquitetura, pesos, pré-processamento,
    partições do dataset ou resultados da Parte I.
-   Executar ESBMC no ESP32 ou em tempo real.
-   Alegar prova universal a partir de uma única execução concreta.
-   Alegar equivalência entre harness e TFLite Micro sem validação
    semântica específica.

## 3. Artefatos existentes

A pasta recebida contém, entre outros:

``` text
artefatos/
├── processar_dataset.py
├── train_and_quantize.py
├── inspecionar_dataset.py
├── debug_tflite.py
├── extract_weights_to_c.py
├── extract_weights_to_c2.py
├── modelo_cardiaco_float32.h5
├── modelo_cardiaco_int8.tflite
├── dataset/
│   ├── X_train.npy
│   ├── y_train.npy
│   ├── X_test.npy
│   └── y_test.npy
├── verificacao/
│   ├── harness.c
│   ├── harness_composicional.c
│   ├── harness_layer1.c
│   ├── harness_layer1_neuron.c
│   ├── harness_layer2.c
│   ├── harness_layer2_neuron.c
│   ├── harness_output.c
│   ├── model_weights.h
│   ├── model_weights_2.h
│   └── logs de verificação
├── x_mitdb/
└── ad8232-test/
    ├── platformio.ini
    ├── src/main.cpp
    └── include/, lib/, test/
```

Os arquivos de treinamento, modelo e harnesses são os artefatos oficiais
informados pelo grupo como correspondentes aos resultados da Parte I.
Não os sobrescrever. Criar versões novas, diretórios de saída e backups
identificáveis.

## 4. Fatos confirmados nos scripts recebidos

### 4.1 Processamento do dataset

`processar_dataset.py`:

-   usa 23 registros listados explicitamente;
-   lê `record.p_signal[:, 0]`;
-   usa anotações `annotation.symbol` e índices `annotation.sample`;
-   janela de 187 amostras;
-   `HALF_WINDOW = 93`;
-   janela extraída como `signal[idx - 93 : idx + 94]`;
-   classes binárias: símbolos em `['N', 'L', 'R', 'e', 'j']` recebem
    rótulo 0; demais símbolos anotados recebem rótulo 1;
-   seleciona até 1500 exemplos de cada classe com `np.random.choice`
    sem `random_state`;
-   embaralha os selecionados com `random_state=42`;
-   divide 80/20 após o embaralhamento;
-   salva os quatro arrays `.npy`.

Não introduzir normalização, filtragem, remoção de baseline ou detecção
de pico R no caminho de inferência sem demonstrar que isso reproduz o
pré-processamento e a semântica dos dados do treinamento. O script
fornecido usa índices anotados para centralizar batimentos MIT-BIH; não
implementa detecção online de pico R.

### 4.2 Treinamento e quantização

`train_and_quantize.py`:

-   expande a dimensão dos dados para `(amostras, 187, 1)`;
-   MLP: Flatten, Dense(32, ReLU), Dense(16, ReLU), Dense(1, sigmoid);
-   Adam com learning rate 0,001;
-   binary crossentropy;
-   30 épocas, batch size 32, `validation_split=0.2`;
-   salva `modelo_cardiaco_float32.h5`;
-   PTQ com `tf.lite.Optimize.DEFAULT`;
-   `representative_dataset()` fornece as primeiras 100 amostras de
    `X_train` como float32;
-   força builtins INT8 e entrada/saída `tf.int8`;
-   salva `modelo_cardiaco_int8.tflite`.

O agente deve consultar no arquivo TFLite real os detalhes de
entrada/saída: shape, dtype, scale, zero-point e quantização por tensor.
Não presumir valores.

### 4.3 Firmware inicial

`ad8232-test/src/main.cpp`:

-   `ECG_OUTPUT = 36`;
-   `ECG_LO_MINUS = 4`;
-   `ECG_LO_PLUS = 2`;
-   `SAMPLE_INTERVAL = 100` ms;
-   usa `analogRead`, `analogReadMilliVolts`, resolução 12 bits e
    atenuação `ADC_11db`;
-   serial a 115200 baud.

Esse firmware é um teste diagnóstico de baixa frequência (10
amostras/s), não o firmware final de aquisição a 360 Hz. Preservar como
baseline. A pinagem preferencial proposta para a próxima versão é OUTPUT
GPIO36, LO+ GPIO32 e LO- GPIO33, mas confirmar a disponibilidade física
dos pinos na placa exata e manter configurável. GPIO2 é pino de
strapping em variantes ESP32 clássicas; evitar seu uso para LO+ na nova
versão se possível.

### 4.4 Harnesses

Os harnesses existentes demonstram trabalho de P1/P2 e verificações
composicionais. `harness.c` documenta P4 como omitida na versão inicial.
`harness_composicional.c` contém suposições de domínio e verificações de
limites por camada. `model_weights_2.h` é gerado pelo script
`extract_weights_to_c2.py`.

Não declarar que P4 já está implementada ou provada. Desenvolver harness
P4 separado e versionado. Inspecionar os arquivos completos e logs antes
de escolher comandos, solver, limites ou hipóteses.

## 5. Arquitetura lógica

### Camada A --- ESP32

Responsabilidades:

-   Inicialização e diagnóstico do AD8232.
-   Aquisição temporizada do ADC, quando solicitado.
-   Bufferização e exportação de amostras brutas.
-   Recepção serial de vetores de 187 valores INT8.
-   Execução de TFLite Micro sobre o modelo INT8.
-   Medição de latência de inferência.
-   Retorno de saída INT8, latência, status e identificação da
    entrada/modelo.
-   Não executar OOD, CEGIS ou ESBMC no microcontrolador.

### Camada B --- Computador/Python

Responsabilidades:

-   Carregar o modelo float32 e o modelo TFLite de referência.
-   Inspecionar parâmetros de quantização reais.
-   Preparar os vetores de entrada de acordo com o contrato de dados.
-   Enviar vetores INT8 ao ESP32.
-   Receber resposta e validar integridade.
-   Executar a mesma entrada no modelo float32, usando a representação
    de entrada correta.
-   Desquantizar a saída INT8 com `real = (q - zero_point) * scale`.
-   Calcular diferença `Delta` somente após confirmar unidades e
    semântica compatíveis.
-   Registrar OOD como análise estatística separada, com método e limiar
    documentados.
-   Armazenar logs e candidatos a contraexemplo.
-   Orquestrar ESBMC/CEGIS sem misturar resultados empíricos e formais.

### Camada C --- ESBMC/CEGIS no computador/WSL

Responsabilidades:

-   Modelar a propriedade P4 de forma explícita e auditável.
-   Distinguir entrada concreta (replay de candidato) de entrada
    simbólica (propriedade universal sobre domínio).
-   Verificar o harness e reportar escopo, hipóteses, solver, limites e
    resultado.
-   Em caso de violação formal, exportar contraexemplo reproduzível.
-   Incorporar o vetor à calibração somente após aprovação
    explícita/execução controlada.
-   Executar nova PTQ e re-extração de parâmetros.
-   Atualizar cópias versionadas do harness.
-   Re-verificar P1/P2 e P4.
-   Comparar antes/depois e testar regressões em conjunto independente.

## 6. Requisitos funcionais

### RF-01 --- Inicialização

O firmware deve iniciar serial, GPIOs e ADC e publicar versão do
firmware, versão/protocolo e estado de inicialização.

### RF-02 --- Estado de eletrodos

Ler LO+ e LO- e reportar seu estado. A interpretação lógica dos níveis
deve ser validada com o módulo específico e não presumida sem teste.

### RF-03 --- Aquisição

Disponibilizar modo de aquisição de amostras ADC com taxa-alvo
configurável de 360 Hz. A temporização deve usar mecanismo apropriado
(timer, tarefa temporizada ou ADC continuous quando compatível), não
`delay(2)` nem polling impreciso. Registrar taxa efetiva,
perdas/overruns e timestamps ou contador de amostras.

### RF-04 --- Exportação de sinal

Exportar amostras brutas e metadados sem aplicar transformação
irreversível. O computador deve conseguir reconstruir o sinal recebido.

### RF-05 --- Inferência por vetor

Receber um vetor de exatamente 187 valores INT8 e executar uma
inferência no TFLite Micro.

### RF-06 --- Resultado de inferência

Retornar saída INT8 bruta, latência, status e identificador da
requisição. Não retornar apenas uma classe arredondada; preservar a
saída numérica para análise.

### RF-07 --- Protocolo robusto

Validar tamanho, checksum/CRC, versão e timeout. Mensagens inválidas não
devem acionar inferência.

### RF-08 --- Cliente Python

Enviar vetores, aguardar respostas, correlacionar request_id, registrar
logs e lidar com timeout/retry sem duplicar inferências
inadvertidamente.

### RF-09 --- Comparação

Executar a mesma entrada lógica no modelo float32 e no ESP32 INT8.
Aplicar a transformação de entrada e desquantização de saída conforme os
metadados reais dos modelos.

### RF-10 --- Candidato P4

Registrar divergência acima de delta como candidato experimental. Não
declarar automaticamente que o ESBMC confirmou violação.

### RF-11 --- Harness P4

Criar harness separado que modele explicitamente a propriedade e
documente se o resultado é para uma entrada concreta ou para todas as
entradas do domínio assumido.

### RF-12 --- CEGIS

Implementar pipeline reproduzível de calibração adicional, re-PTQ,
exportação de novo TFLite, extração de pesos e atualização do harness.
Nunca sobrescrever os modelos originais.

### RF-13 --- Regressão

Após refinamento, reavaliar o mesmo vetor, P1/P2, P4 e conjunto de teste
independente. Registrar qualquer regressão.

### RF-14 --- AD8232 opcional

Permitir que aquisição AD8232 seja executada e exportada
independentemente do teste HIL por replay digital.

## 7. Requisitos não funcionais

-   Código modular, documentado e com responsabilidades claras.
-   Build reproduzível com versões fixadas.
-   Sem valores de quantização hardcoded antes de inspecionar o modelo.
-   Sem uso de `delay()` para temporização de 360 Hz.
-   Logs em formato estruturado (CSV ou JSONL).
-   Identificação de firmware, modelo, protocolo e execução.
-   Tratamento de erros e recuperação serial.
-   Testes unitários no computador para protocolo, quantização e cálculo
    de Delta.
-   Testes de integração com vetor conhecido.
-   Separação entre artefatos originais, intermediários e refinados.
-   Não alegar segurança clínica, diagnóstico ou certificação médica.

## 8. Contrato de dados e quantização --- bloqueador antes da inferência

O modelo de treino recebe janelas float32 de shape `(187, 1)`. O TFLite
é configurado com entrada e saída INT8. Antes de implementar a
inferência:

1.  Consultar `get_input_details()` e `get_output_details()` no arquivo
    `.tflite`.
2.  Registrar shape, dtype, scale, zero-point e quantized_dimension.
3.  Confirmar se o modelo possui quantização por tensor ou por canal em
    parâmetros internos.
4.  Definir conversão de entrada `q = round(x / scale) + zero_point`,
    com saturação ao intervalo INT8, conforme metadados reais.
5.  Definir desquantização de saída `y = (q - zero_point) * scale`.
6.  Comparar inferência TFLite Python com inferência TFLite Micro para
    vetores de referência antes de conectar o AD8232.
7.  Não assumir que valores ADC do AD8232 correspondem diretamente aos
    valores `p_signal` do MIT-BIH. Calibração/transformação entre
    unidades físicas e sinal do dataset é uma tarefa experimental
    separada e deve ser validada.

**Bloqueador:** o caminho de aquisição analógica não deve alimentar o
modelo até existir uma transformação documentada e validada que torne o
sinal compatível com a distribuição/unidades do treinamento. Não
inventar escala, offset, filtro, normalização ou detecção de R.

## 9. Protocolo serial proposto

O agente deve propor e documentar um protocolo binário ou textual
robusto. Preferência inicial: protocolo de comandos com cabeçalho,
versão, tipo, request_id, payload_length e CRC.

Comandos mínimos:

-   `PING`
-   `GET_INFO`
-   `SET_MODE_ACQUISITION`
-   `START_ACQUISITION`
-   `STOP_ACQUISITION`
-   `INFER_INT8` com 187 bytes signed
-   `GET_STATUS`

Resposta `INFER_RESULT` deve incluir request_id, status, output_int8,
latency_us e versão/model_id. O formato exato deve ser escolhido e
documentado antes da implementação. Se usar texto para facilitar
depuração inicial, garantir parsing robusto e delimitação explícita.

## 10. Plano de implementação por fases e gates

### Fase 0 --- Auditoria sem alterações

-   Listar arquivos e dependências.
-   Ler scripts, harnesses, logs e firmware existentes.
-   Inspecionar TFLite input/output metadata.
-   Verificar compatibilidade de TFLite Micro com placa/SDK escolhidos.
-   Produzir relatório de riscos, decisões pendentes e plano.
-   Não alterar artefatos existentes.

**Gate 0:** relatório revisado; metadados do modelo conhecidos.

### Fase 1 --- Contrato e protocolo

-   Definir formato serial.
-   Criar testes Python do protocolo.
-   Criar firmware mínimo PING/INFO.
-   Validar ida e volta com request_id e CRC.

**Gate 1:** testes de protocolo passam em hardware real.

### Fase 2 --- Inferência INT8 embarcada

-   Integrar TFLite Micro e modelo existente.
-   Validar arena de memória.
-   Implementar INFER_INT8.
-   Comparar resultados com TFLite Python para vetores fixos.

**Gate 2:** saída INT8 embarcada corresponde à referência TFLite dentro
dos critérios numéricos documentados.

### Fase 3 --- Aquisição AD8232

-   Preservar firmware de teste original.
-   Implementar aquisição temporizada 360 Hz.
-   Reportar LO+/LO-, overrun, taxa efetiva e amostras brutas.
-   Validar continuidade e qualidade do sinal sem inferência.
-   Não inferir diagnóstico.

**Gate 3:** taxa e integridade da aquisição medidas e documentadas.

### Fase 4 --- Integração PC/float32

-   Cliente Python.
-   Mesmo vetor lógico para ambos os modelos.
-   Desquantização correta.
-   Cálculo de Delta.
-   Logs reproduzíveis.
-   OOD opcional, separado de P4.

**Gate 4:** replay reproduzível gera resultados comparáveis e logs
completos.

### Fase 5 --- P4 formal

-   Definir semântica exata de P4 e delta com pesquisadores.
-   Criar harness independente.
-   Distinguir verificação concreta de prova universal.
-   Validar fidelidade do harness frente ao runtime.
-   Executar ESBMC e documentar resultados/limitações.

**Gate 5:** resultado formal reproduzível e corretamente delimitado.

### Fase 6 --- CEGIS

-   Incorporar contraexemplo ao conjunto de calibração de forma
    versionada.
-   Reexecutar PTQ.
-   Gerar novo TFLite.
-   Reextrair pesos e parâmetros.
-   Atualizar harness.
-   Reexecutar P1/P2/P4.
-   Reproduzir mesmo vetor no ESP32.
-   Avaliar regressões no conjunto de teste independente.

**Gate 6:** ciclo antes/depois documentado; não declarar convergência se
não ocorrer.

## 11. Métricas e evidências

Registrar no mínimo:

-   Frequência de amostragem solicitada e efetiva.
-   Número de amostras recebidas/perdidas.
-   Estados LO+/LO-.
-   Latência de inferência em microssegundos ou milissegundos.
-   Flash e RAM/arena usada pelo firmware/modelo.
-   Entrada INT8 exata e hash do vetor.
-   Saída INT8 bruta e saída desquantizada.
-   Saída float32.
-   Delta e delta_threshold.
-   Identificador/hash do modelo.
-   Resultado ESBMC, comando, solver, hipóteses e limites.
-   Métricas do modelo antes/depois no conjunto independente.
-   Hashes dos arquivos de modelo e harness.

## 12. Segurança e integridade experimental

-   Não realizar testes que induzam arritmia em pessoas.
-   Não apresentar sinais sintéticos como eventos clínicos reais.
-   A aquisição com eletrodos deve ser feita apenas em condições
    elétricas seguras, com alimentação por bateria e sem conexão
    simultânea a equipamentos ligados à rede, salvo isolamento
    apropriado e avaliação de segurança.
-   Power bank reduz determinados caminhos de conexão, mas não constitui
    certificação de isolamento médico.
-   O sistema é protótipo de pesquisa, não dispositivo médico.
-   Não usar saída do classificador para decisões clínicas.
-   Preservar dataset de teste e não incorporá-lo à calibração CEGIS.
-   Preservar os resultados originais da Parte I.

## 13. Questões que exigem decisão dos pesquisadores

O agente deve produzir uma lista explícita destas questões, sem inventar
respostas:

1.  Valor e unidade de `delta` para P4.
2.  Definição formal de `f32` e `fINT8`: logits, probabilidades ou outra
    saída.
3.  Domínio de entrada assumido no harness P4.
4.  Se P4 é avaliada para vetor concreto, domínio simbólico restrito ou
    ambos.
5.  Método OOD e limiar, caso OOD seja incluído.
6.  Como converter sinal AD8232 para unidades/representação compatíveis
    com MIT-BIH.
7.  Se o caminho analógico fará apenas aquisição/demonstração ou também
    inferência.
8.  Versões de ESP32, framework, TFLite Micro e toolchain.
9.  Critério de parada e limite de iterações do CEGIS.
10. Critério de não-regressão da acurácia e P1/P2.

## 14. Critério geral de conclusão

A contribuição só deve ser considerada concluída quando houver:

-   firmware versionado e reproduzivelmente compilável;
-   protocolo serial documentado e testado;
-   inferência INT8 no ESP32 validada contra referência;
-   aquisição AD8232 caracterizada separadamente;
-   cliente Python e logs reproduzíveis;
-   harness P4 com semântica e limites explícitos;
-   pipeline CEGIS versionado e executável;
-   replay antes/depois do mesmo contraexemplo;
-   relatório de regressões e limitações;
-   nenhuma alegação científica além do que os experimentos e provas
    sustentam.
