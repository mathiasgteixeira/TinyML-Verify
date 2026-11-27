# TinyML-Verify — Ambiente instalado

**Data:** 2026-11-27. Instalação autorizada pelo usuário após a Fase 0.
Nenhum arquivo em `artefatos/` foi alterado. Todos os builds e verificações de teste rodaram sobre **cópias**.

## Windows (host)

| Componente | Versão | Local / como foi instalado | Validação |
|---|---|---|---|
| Git for Windows | 2.56.1 | `winget install Git.Git` → `C:\Program Files\Git` | `git --version` |
| Python (ambiente do projeto) | 3.13.18 | `uv python install 3.13`; venv em `.venv/` | — |
| TensorFlow | **2.22.0rc0** (mesma versão do `CONVERSION_METADATA` do `.tflite`) | `uv pip install` no `.venv` | Interpreter carrega o `.tflite`; `.h5` carrega |
| Keras | 3.16.0.dev2026112703 (`keras-nightly`, dependência fixada pelo TF rc) | idem | — |
| numpy / h5py / wfdb / scikit-learn / pyserial / pytest | 2.5.5 / 3.14.0 / 5.5.1 / 1.9.1 / 3.5 / 9.2.0 | idem | — |
| Lista completa | 73 pacotes | `docs/audit/python-freeze.txt` | — |
| PlatformIO Core | 6.2.0 (já existia) | `~/.platformio/penv` | — |
| Plataforma `espressif32` | 8.0.0 | `pio pkg install -g -p espressif32` | — |
| `framework-arduinoespressif32` | 4.30312.261116 (Arduino-ESP32 3.3.12) | baixado no primeiro build | cópia de `ad8232-test` compila: RAM 6,8%, Flash 21,1% |
| `framework-espidf` | 4.60100.0 (codificação PlatformIO; corresponde ao ESP-IDF 6.1.0, a confirmar) | baixado no primeiro build ESP-IDF | projeto mínimo `app_main` compila: RAM 4,2%, Flash 13,5% |
| Toolchain Xtensa | `toolchain-xtensa-esp-elf` 15.2.0+20251204 (Arduino/IDF) e 14.2.0+20260121 | PlatformIO | — |

Para recriar o ambiente Python:

```powershell
uv venv .venv --python 3.13
```

```powershell
uv pip install --python .venv\Scripts\python.exe -r docs\audit\python-freeze.txt
```

## WSL (Ubuntu 26.04.1 LTS)

| Componente | Versão | Local | Validação |
|---|---|---|---|
| ESBMC | **8.5.0** (mesma versão dos logs da Parte I) | `~/opt/esbmc-8.5/release/bin/esbmc`, link em `~/.local/bin/esbmc`; zip oficial `v8.5/esbmc-linux.zip`, sha256 `d8da304dd0dfce6c9f488379f03a72e768bce8598c22478c980e1704247352f1` | veja abaixo |
| Solvers | embutidos no binário: Bitwuzla 0.9.0 (padrão), Z3 4.13.3, Boolector 3.2.4 (as mesmas versões dos logs); também MathSAT, CVC e Yices | — | Bitwuzla, Z3 e Boolector: SUCCESSFUL num programa trivial. Com Z3, `harness_output.c` passou de 15 min sem terminar e foi interrompido (lentidão coerente com os timeouts Z3 da Parte I) |
| build-essential (gcc 15.2.0, libc6-dev) | via `apt` (como root, via `wsl -u root`) | — | necessário: sem ele o ESBMC falha com `'assert.h' file not found` |

**Teste de sanidade do ESBMC:** `esbmc harness_output.c --overflow-check`, rodado sobre uma cópia temporária, deu `0 of 24 properties failed, 24 passed — VERIFICATION SUCCESSFUL` com Bitwuzla 0.9.0. Isso reproduz `artefatos/verificacao/log_output_int8.txt`.

## Execução HIL: CLI Python e acesso à COM5 (Fase 1)

Toda a comunicação com o ESP32 rodou **nativamente no Windows**. O WSL **não** acessa a porta serial neste projeto: não há `usbipd`, e nenhum dispositivo USB foi repassado ao WSL.

| Item | Valor |
|---|---|
| Sistema | Windows 11 Home (NT 10.0.26300) |
| Shell | Windows PowerShell 5.1 |
| Interpretador | `.venv\Scripts\python.exe`, CPython 3.13.18 (venv do projeto, criado com `uv`) |
| Pacote do host | `tinyml-verify 0.1.0` instalado em modo editável (`uv pip install -e host`), CLI `.venv\Scripts\tv-hil.exe` |
| Biblioteca serial | pyserial 3.5 |
| Driver USB-serial | WCH CH340, provedor `wch.cn`, versão **3.9.2024.9** (data 2024-09-15, `oem117.inf`) |
| Porta | **COM5** (detectada automaticamente pela CLI por VID:PID `1A86:7523`) |
| Build e gravação do firmware | PlatformIO Core 6.2.0 no Windows (`~/.platformio/penv`), `pio run -t upload --upload-port COM5` |

O WSL (Ubuntu 26.04.1) foi usado só para processamento local, sem acesso ao hardware: testes nativos em C da biblioteca `tvproto` (gcc 15.2) e ESBMC.

Comandos usados na Fase 1, a partir da raiz do projeto:

```powershell
.venv\Scripts\tv-hil.exe --reset suite --stability-s 300
```

```powershell
.venv\Scripts\python.exe -m pytest host
```

```powershell
wsl -d Ubuntu -- bash firmware/common/tvproto/test/run_tests.sh
```

## Confirmação do Gate 0 via `tf.lite.Interpreter`

Script `docs/audit/confirm_interpreter.py`; saída em `docs/audit/interpreter_confirm.json`.

- **0 divergências** entre o parser FlatBuffers da auditoria e o Interpreter, nos 18 tensores (nome, shape, scale, zero_point, quantized_dimension). Os metadados do §3 do `AUDIT_REPORT.md` ficam confirmados.
- Operadores: `SHAPE, STRIDED_SLICE, PACK, RESHAPE, FULLY_CONNECTED×3, LOGISTIC`.
- Referência em `X_test` (600 janelas; limiar 0,5 sobre a probabilidade):
  - float32 (`.h5`): **77,50%**
  - INT8 (TFLite Python): **77,83%**
  - discordâncias de classe float32 × INT8: **2**
  - |p_float32 − p_int8|: máximo 0,0222; média 0,0044; p99 0,0173
- Observação: o Interpreter aplicou o delegate **XNNPACK** por padrão. Para servir de referência bit a bit contra o TFLite Micro (Fase 2), usar o resolver de referência (`experimental_op_resolver_type=BUILTIN_REF`) e documentar a diferença, se houver.
- O TF 2.22.0rc0 emite aviso de depreciação de `tf.lite.Interpreter` em favor de `ai_edge_litert`. Funciona nesta versão.

## Pendências que não são instalação

- O repositório git **não foi inicializado** (D-19: falta decidir como versionar `artefatos/`, se com LFS ou só por hash).
- A stack de firmware final (D-13) continua em aberto: Arduino e ESP-IDF estão ambos instalados e funcionais.
- O componente `esp-tflite-micro` será obtido pelo gerenciador de componentes do ESP-IDF na Fase 2, com versão fixada.
