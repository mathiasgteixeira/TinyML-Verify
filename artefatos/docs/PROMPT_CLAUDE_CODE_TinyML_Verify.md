# PROMPT PARA CLAUDE CODE --- IMPLEMENTAÇÃO TINYML-VERIFY (ESP32 + HIL + CEGIS)

Você atuará como engenheiro de sistemas embarcados, TinyML e integração
experimental para o projeto acadêmico TinyML-Verify. Sua tarefa é
auditar o repositório existente, propor a implementação e desenvolvê-la
incrementalmente, preservando os artefatos científicos já produzidos.

## CONTEXTO

O projeto estuda verificação formal de uma MLP binária para
classificação de batimentos cardíacos, quantizada para INT8 e destinada
a execução em microcontrolador. A Parte I já produziu um modelo float32,
um modelo TFLite INT8 e harnesses/resultados ESBMC para propriedades
P1/P2. A Parte II pretende executar validação hardware-in-the-loop (HIL)
em ESP32, investigar P4 (invariância de quantização) e implementar
refinamento CEGIS guiado por contraexemplo.

O ESP32 NÃO executa ESBMC. O computador/WSL executa o modelo float32,
compara resultados, orquestra o ESBMC e o refinamento. O AD8232 é fonte
adicional de aquisição e demonstração; replay digital de vetores MIT-BIH
continua sendo necessário para testes controlados.

## ARTEFATOS DE ENTRADA

O pacote recebido foi extraído para uma pasta `artefatos/` contendo:

-   `processar_dataset.py`
-   `train_and_quantize.py`
-   `inspecionar_dataset.py`
-   `debug_tflite.py`
-   `extract_weights_to_c.py`
-   `extract_weights_to_c2.py`
-   `modelo_cardiaco_float32.h5`
-   `modelo_cardiaco_int8.tflite`
-   `dataset/X_train.npy`, `y_train.npy`, `X_test.npy`, `y_test.npy`
-   `verificacao/harness.c`
-   `verificacao/harness_composicional.c`
-   harnesses por camada/neurônio
-   `verificacao/model_weights.h`, `model_weights_2.h`
-   logs ESBMC
-   `x_mitdb/`
-   `ad8232-test/` com PlatformIO e firmware inicial.

Antes de agir, confirme a estrutura real do workspace. Se os artefatos
não estiverem na raiz esperada, localize-os sem mover ou sobrescrever
arquivos.

## FATOS EXTRAÍDOS DOS ARTEFATOS --- NÃO ALTERAR SEM AUTORIZAÇÃO

`processar_dataset.py`: - 23 registros MIT-BIH explicitamente
listados; - sinal `record.p_signal[:, 0]`; - janelas de 187 amostras
centralizadas em `annotation.sample`; - início `idx - 93`, fim exclusivo
`idx + 94`; - rótulo 0 para símbolos `N`, `L`, `R`, `e`, `j`; demais
símbolos anotados recebem 1; - até 1500 exemplos por classe por
`np.random.choice` sem semente fixa; - shuffle com `random_state=42`; -
divisão 80/20 após shuffle; - não há normalização/filtro explícito nesse
script.

`train_and_quantize.py`: - entrada de treino `(187, 1)` após
expand_dims; - Flatten → Dense(32, ReLU) → Dense(16, ReLU) → Dense(1,
sigmoid); - Adam 0,001, binary crossentropy, 30 épocas, batch size 32,
validation_split 0,2; - PTQ TFLite Optimize.DEFAULT; - representative
dataset usa as primeiras 100 amostras de X_train; - entrada e saída
forçadas para INT8.

Firmware inicial: - GPIO36 OUTPUT; - GPIO4 LO-; - GPIO2 LO+; - intervalo
de 100 ms (10 Hz); - ADC 12 bits, atenuação ADC_11db, serial 115200; - é
firmware de diagnóstico, não aquisição final de 360 Hz.

O grupo confirmou: 1. O `.tflite` é o modelo utilizado na Parte I. 2. Os
harnesses fornecidos são as versões finais usadas nos resultados. 3. O
AD8232 será usado para demonstração e como possibilidade adicional de
aquisição. 4. O escopo desejado inclui HIL e ciclo CEGIS completo.

## REGRAS INEGOCIÁVEIS

1.  **FASE DE AUDITORIA PRIMEIRO.** Não comece alterando código. Leia os
    scripts, firmware, harnesses e logs relevantes.
2.  Não sobrescreva nem modifique os modelos, datasets, harnesses e logs
    originais. Crie cópias/versionamento e diretórios separados para
    artefatos gerados.
3.  Não invente scale, zero-point, formato de entrada, unidade, delta,
    limiar OOD, frequência de corte, filtro, normalização ou parâmetros
    de quantização.
4.  Inspecione o arquivo TFLite real com TensorFlow Lite Interpreter e
    registre shape, dtype, scale, zero-point e quantized_dimension de
    entrada/saída.
5.  Não assuma que a leitura ADC do AD8232 pode ser enviada diretamente
    ao modelo. O modelo foi treinado com `record.p_signal[:,0]` e
    janelas anotadas de 187 amostras. A conversão da
    unidade/representação do AD8232 para a representação de treinamento
    é um problema experimental separado.
6.  Não implemente detecção online de pico R como se já fizesse parte do
    treinamento. O script existente usa índices de anotação do MIT-BIH
    para centralizar as janelas.
7.  Não trate OOD como diagnóstico de arritmia.
8.  Não trate divergência experimental como confirmação formal ESBMC.
9.  Não alegue que uma única execução concreta prova uma propriedade
    universal.
10. Não alegue equivalência entre harness C e TFLite Micro sem validar a
    semântica de operações, quantização, requantização e sigmoid.
11. Não altere a arquitetura binária nem crie classes novas.
12. Não inclua dados do conjunto de teste na calibração CEGIS.
13. Não declare CEGIS convergente se a divergência não for resolvida ou
    se ocorrer regressão.
14. Não executar experimentos com indução de arritmia em pessoas. O
    sistema é protótipo de pesquisa, não dispositivo médico.
15. Faça alterações pequenas, compiláveis e testadas por fase. Não
    implemente tudo em um único passo.

## ARQUITETURA ALVO

### ESP32

-   Aquisição opcional AD8232/ADC.
-   Bufferização e exportação de amostras brutas.
-   Recepção serial de vetor INT8 com 187 elementos.
-   Inferência TFLite Micro.
-   Retorno de saída INT8 bruta, latência e status.
-   Sem ESBMC/OOD/CEGIS no dispositivo.

### PC/Python

-   Modelo float32 de referência.
-   Envio do mesmo vetor ao ESP32.
-   Desquantização da saída INT8 com metadados reais.
-   Cálculo de Delta somente após confirmar unidades/semântica.
-   Análise OOD opcional separada.
-   Logs e identificação/hash de modelo e entrada.
-   Orquestração ESBMC/CEGIS.

### WSL/ESBMC

-   Harness P4 separado e versionado.
-   Verificação formal com hipóteses explícitas.
-   Distinção entre replay concreto e domínio simbólico.
-   Exportação de contraexemplo.
-   Re-PTQ, re-extração, re-verificação e análise de regressão.

## FASE 0 --- AUDITORIA OBRIGATÓRIA (EXECUTAR AGORA)

Não escreva ainda o firmware completo. Faça:

1.  Liste a árvore do workspace e identifique os artefatos.
2.  Leia integralmente os scripts de processamento e treinamento.
3.  Leia integralmente `ad8232-test/src/main.cpp` e `platformio.ini`.
4.  Leia os harnesses principais, os scripts de extração e logs de
    P1/P2.
5.  Inspecione o TFLite e produza relatório dos metadados de
    entrada/saída e operadores.
6.  Verifique se há runtime TFLite Micro compatível com o ESP32/ambiente
    escolhido e identifique versões recomendadas, sem instalar ou
    alterar o ambiente sem autorização.
7.  Identifique divergências entre o harness e a semântica real do
    TFLite.
8.  Liste riscos, bloqueadores, decisões pendentes e dependências.
9.  Proponha estrutura de diretórios para código novo e artefatos de
    saída.
10. Gere `docs/AUDIT_REPORT.md` e uma tabela de rastreabilidade
    requisito → arquivo → teste.

Ao terminar a Fase 0, PARE e apresente o relatório. Não avance para Fase
1 sem aprovação explícita.

## FASE 1 --- PROTOCOLO SERIAL

Após aprovação: - Defina protocolo com versão, tipo de mensagem,
request_id, payload_length e CRC/checksum. - Comandos mínimos: PING,
GET_INFO, INFER_INT8, START_ACQUISITION, STOP_ACQUISITION, GET_STATUS. -
INFER_INT8 transporta exatamente 187 bytes signed. - Respostas devem
incluir request_id, status, output_int8 e latency_us. - Crie cliente
Python e testes unitários do parser/serial. - Crie firmware mínimo
PING/INFO antes de integrar o modelo. - Documente formato, endianness,
limites, timeout e erros.

## FASE 2 --- INFERÊNCIA TFLITE MICRO

Após aprovação: - Integrar o `.tflite` existente ao TFLite Micro. - Não
converter manualmente a arquitetura se for possível usar o modelo real
via ferramenta de conversão suportada. - Registrar tensor arena usada,
Flash e RAM. - Implementar inferência por vetor de 187 elementos. -
Comparar com TFLite Python usando vetores fixos e quantização real. -
Retornar saída INT8 bruta e latência. - Criar testes de regressão.

Gate: a saída embarcada deve ser comparada com a referência TFLite
Python e diferenças precisam ser explicadas/documentadas.

## FASE 3 --- AQUISIÇÃO AD8232

Após aprovação: - Preservar o firmware de diagnóstico original. - Nova
configuração proposta: OUTPUT GPIO36, LO+ GPIO32, LO- GPIO33. Verificar
placa e pinos antes de assumir. - Aquisição alvo inicial 360 Hz. - Usar
temporização apropriada (timer/tarefa temporizada/ADC continuous
compatível); não `delay(2)`. - Reportar amostras brutas, contador, taxa
efetiva, perdas e estado LO. - Não adicionar filtros, normalização ou
detecção R sem especificação/validação. - Testar aquisição
independentemente da inferência.

Gate: demonstrar taxa e integridade de aquisição com logs.

## FASE 4 --- CLIENTE PYTHON E COMPARAÇÃO

-   Carregar modelo float32 e TFLite.
-   Preparar vetor segundo metadados reais.
-   Enviar entrada ao ESP32.
-   Executar o mesmo vetor no modelo float32.
-   Desquantizar saída INT8.
-   Calcular Delta com definição e unidade documentadas.
-   Salvar JSONL/CSV com input hash, model hash, saída, latência, Delta
    e timestamp.
-   Separar OOD da comparação P4.

Gate: replay determinístico e reprodutível.

## FASE 5 --- P4 FORMAL

Antes de implementar, produza uma proposta matemática precisa e peça
decisão do pesquisador para: - definição de `f32` e `fINT8`; - delta e
unidade; - domínio de entrada; - entrada concreta versus simbólica; -
relação entre harness e runtime.

Crie harness separado, não modifique os existentes. Documente
assumptions, solver, limites e o que o resultado realmente prova. Se a
semântica de float32 não puder ser modelada com fidelidade no ESBMC,
explique a limitação e proponha alternativas sem alegar equivalência.

Gate: pesquisador aprova definição P4 e relatório de fidelidade.

## FASE 6 --- CEGIS

-   Gerar candidato experimental quando Delta \> delta.
-   Só chamar de contraexemplo formal após ESBMC confirmar violação da
    propriedade modelada.
-   Adicionar vetor à calibração com controle de versão.
-   Reexecutar PTQ sem usar conjunto de teste.
-   Gerar novo `.tflite` em diretório separado.
-   Extrair parâmetros e atualizar cópia do harness.
-   Reexecutar P1/P2/P4.
-   Reproduzir exatamente o mesmo vetor no ESP32.
-   Avaliar regressões em dados independentes.
-   Registrar número de iterações, sucesso, falha, timeout ou UNKNOWN.

Gate: relatório antes/depois, incluindo resultados negativos.

## PADRÃO DE ENGENHARIA

-   C/C++ legível e modular.
-   Python tipado quando apropriado.
-   Comentários explicam decisões e restrições, não cada linha óbvia.
-   Tratamento de erro explícito.
-   Sem segredos ou caminhos absolutos hardcoded.
-   Dependências e versões documentadas.
-   Scripts com argumentos CLI e ajuda.
-   Testes automatizados.
-   Logs estruturados.
-   README de build, flash, execução e reprodução.
-   Não adicionar Docker como requisito antes de justificar; primeiro
    auditar toolchain e compatibilidade do ESP32.

## FORMATO DAS SUAS RESPOSTAS

Em cada fase, apresente: 1. O que inspecionou ou alterou. 2. Arquivos
criados/modificados. 3. Decisões técnicas e justificativas. 4. Comandos
executados e resultados. 5. Testes aprovados/reprovados. 6. Riscos e
pendências. 7. Critério do gate e o que precisa de aprovação.

**Comece exclusivamente pela FASE 0 --- AUDITORIA. Não escreva o
firmware final ainda.**
