# TinyML-Verify — Parte II: infraestrutura HIL no ESP32

Protótipo de pesquisa para verificar, em hardware real, um classificador de batimentos (MLP 187→32→16→1, INT8, TFLite) treinado com janelas do MIT-BIH. Inclui o protocolo serial PC ↔ ESP32, a inferência INT8 embarcada com TFLite Micro, a aquisição temporizada do ADC e as ferramentas do host para comparação e auditoria.

> **Não é um dispositivo médico.** Nenhum resultado deste repositório deve ser usado para diagnóstico ou decisão clínica. Os sinais de teste e as leituras do ADC sem eletrodos **não são ECG**.

## Estágio atual (2026-11-29)

| Fase | Situação | Relatório |
|---|---|---|
| 0 — Auditoria | concluída | [`docs/AUDIT_REPORT.md`](docs/AUDIT_REPORT.md) |
| 1 — Protocolo serial (Gate 1) | aprovada (tag `fase1-gate1`) | [`docs/PHASE1_REPORT.md`](docs/PHASE1_REPORT.md), [`docs/PROTOCOL.md`](docs/PROTOCOL.md) |
| 2 — Inferência INT8 no ESP32 (Gate 2) | aprovada sob os critérios revisados R1–R7; **o critério original de igualdade bit a bit com o TFLite Python não foi atendido** (24/2 608 divergências de até 3 LSB, origem identificada) | [`docs/PHASE2_REPORT.md`](docs/PHASE2_REPORT.md) |
| 3A — Aquisição remota (software, simulação, ESP32 real sem intervenção física) | executada; aguarda aprovação de encerramento | [`docs/PHASE3A_REPORT.md`](docs/PHASE3A_REPORT.md), [`docs/PHASE3_PLAN.md`](docs/PHASE3_PLAN.md) |
| 3B — Validação física da aquisição | **pendente** (exige instrumentos e acesso físico) | [`docs/PHASE3_PLAN.md`](docs/PHASE3_PLAN.md) §9.2 |
| 4–6 — P4 empírica/formal, CEGIS | não iniciadas | especificação em `artefatos/docs/` |

Decisões da equipe: [`docs/DECISIONS.md`](docs/DECISIONS.md). Ambiente: [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md).

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `artefatos/` | artefatos originais da Parte I (modelo, dataset, harnesses, logs). **Preservados byte a byte**; não modificar |
| `firmware/common/tvproto/` | biblioteca C do protocolo v1 (usada por `hil_node` e `hil_infer`) |
| `firmware/hil_node/` | firmware da Fase 1 (PING/INFO/STATUS) |
| `firmware/hil_infer/` | firmware da Fase 2 (inferência INT8, TFLite Micro do core) |
| `firmware/hil_acq/` | firmware da Fase 3A (aquisição a 360 Hz) e biblioteca `lib/tvacq` com testes nativos |
| `host/` | pacote Python `tinyml_verify` (cliente, CLI `tv-hil`, suítes `suite`/`gate2`/`gate3a`, simulador), testes e scripts de verificação |
| `tests/gate2/` | vetores congelados e referência do Gate 2 (`manifest.json` com hashes) |
| `runs/` | evidências das execuções em hardware (resultados, arquivos brutos, hashes) |
| `docs/` | relatórios, plano, protocolo, decisões e procedimentos |

## Hardware

ESP32-WROOM-32D (registro oficial da equipe; o esptool informa chip D0WD-V3 v3.1 — divergência documentada em `docs/DECISIONS.md`), placa de 30 pinos (`esp32dev`), conversor CH340, 115 200 baud. AD8232: OUTPUT → GPIO36, LO+ → GPIO32, LO− → GPIO33 (informado pela equipe; cabo de eletrodos desconectado).

## Reprodução

Ambiente Python (Windows): `.venv` com o pacote `host/` instalado em modo editável (ver `docs/ENVIRONMENT.md`). Firmware: PlatformIO com `espressif32@8.0.0`.

```powershell
.venv\Scripts\python.exe -m pytest host -q
```

```powershell
wsl -d Ubuntu -- bash firmware/common/tvproto/test/run_tests.sh
```

```powershell
wsl -d Ubuntu -- bash firmware/hil_acq/lib/tvacq/test/run_tests.sh
```

```powershell
.venv\Scripts\python.exe -I host\scripts\verify_gate2_evidence.py runs\gate2\20261127-030240
```

```powershell
.venv\Scripts\python.exe -I host\scripts\verify_phase3a_evidence.py runs\phase3a\20261129-195218
```

Gravação e restauração de firmware: somente pelo procedimento documentado em [`docs/PHASE3A_FLASH_PROCEDURE.md`](docs/PHASE3A_FLASH_PROCEDURE.md) (só a região do app; nunca `erase-flash`).
