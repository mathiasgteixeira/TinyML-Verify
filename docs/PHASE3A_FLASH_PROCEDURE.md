# Fase 3A — Procedimento de gravação, restauração e recuperação remota

**Data:** 2026-11-29. Preparado **antes** de qualquer gravação, como exigido na autorização da Fase 3A (§2 e §3). **Revisão 2 (mesmo dia, antes da restauração):** correção da fonte versionada do binário de restauração (§1.1).

## 1.1 Correção (revisão 2): qual cópia está versionada

A revisão 1 dizia que a pasta `runs/phase3/backup_hil_infer_dfb7484e/build/` estava versionada no commit `7e0221f`. **Isso estava errado:** a regra `build/` do `.gitignore` (linha 9) exclui essa pasta, que existe só no disco desta máquina. O que está versionado no commit `7e0221f` é a **leitura da flash da própria placa**, feita antes de qualquer gravação:

| Arquivo versionado | Região | Tamanho | SHA-256 | Igual ao build do `hil_infer`? |
|---|---|---|---|---|
| `device_readback/app_0x10000.bin` | app `0x10000` | 351 248 B | `0d8342f1bbccf33890221222391e8c333a4ec2b9537eeacea0c3ce8ae0ac7409` | sim (= `firmware.bin` registrado em `PHASE2_REPORT.md`) |
| `device_readback/bootloader_0x1000.bin` | `0x1000` | 23 520 B | `f7ec7b7d9026e12dd3616bf79cee0e78974a2605afbc2863fcfb0ac9aeb159d4` | sim |
| `device_readback/partitions_0x8000.bin` | `0x8000` | 3 072 B | `148b959cbff1c38aa8e1d5c0ba9d612c54997b945e56a63f41223eef650653a1` | sim |
| `device_readback/otadata_0xe000.bin` | `0xE000` | 8 192 B | `f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0` | sim (= `boot_app0.bin`) |

Origem: `esptool v5.4.0 read-flash` na COM5 em 2026-11-29, só leitura (`device_readback/readback_log.txt`), com o `hil_infer` build `dfb7484e` em execução na placa.

**Fonte oficial para restauração: `runs/phase3/backup_hil_infer_dfb7484e/device_readback/app_0x10000.bin`** (versionada, SHA-256 acima). A cópia em `build/` (não versionada, mesmos hashes) fica só como alternativa local.

Ferramenta: `esptool.exe` v5.4.0 do pacote `tool-esptool` do PlatformIO (`%USERPROFILE%\.platformio\packages\tool-esptool\esptool.exe`). Porta: COM5 (CH340). Reset automático por DTR/RTS (`--before default-reset`), já usado com sucesso nas leituras.

## 1. Verificações prévias (condições obrigatórias da autorização)

| # | Condição | Resultado | Evidência |
|---|---|---|---|
| 1 | Localizar o binário exato do `hil_infer` validado | `firmware/hil_infer/.pio/build/esp32dev/firmware.bin`, 351 248 B | — |
| 2 | Correspondência com o commit e SHA-256 | SHA-256 `0d8342f1bbccf33890221222391e8c333a4ec2b9537eeacea0c3ce8ae0ac7409` = valor registrado em `PHASE2_REPORT.md`; `build_id` do dispositivo = `dfb7484e`; `firmware/hil_infer` e `firmware/common` sem alteração desde `dfb7484` | `runs/phase3/backup_hil_infer_dfb7484e/metadata.json` |
| 3 | Cópia independente do binário e metadados | leitura da flash da placa (4 regiões) versionada no commit `7e0221f` em `device_readback/`, com `metadata.json` e `SHA256SUMS.txt`. Cópia do build em `build/` **só local** (excluída pelo `.gitignore`; ver §1.1) | `SHA256SUMS.txt` |
| 3b | Conteúdo real da flash da placa | `read-flash` (só leitura) das 4 regiões: **byte a byte idênticas** aos binários do build | `device_readback/`, `readback_log.txt` |
| 4 | ESP32 responde pela serial | `GET_INFO`: fw 0.2.0, build `dfb7484e`, `model_id` `a09bca37…` | — |
| 5 | Sem apagamento completo da flash | o comando usa só `write-flash` numa região; **sem** `erase-flash` e **sem** `--erase-all` | §2 |
| 6 | Regiões modificadas | ver §2 | — |
| 7 | Comandos de recuperação e restauração prontos | §3 e §4 | — |

## 2. Regiões da flash

Layout atual (lido do dispositivo): bootloader em `0x1000` (23 520 B), tabela de partições em `0x8000` (3 072 B), otadata/boot_app0 em `0xE000` (8 192 B), app em `0x10000`.

O `bootloader.bin` e o `partitions.bin` gerados pelo build do `hil_acq` são **idênticos** (SHA-256) aos do `hil_infer` (`f7ec7b7d…59d4` e `148b959c…53a1`). Por isso **só a região do app é gravada**:

| Região | Antes | Depois da gravação do `hil_acq` |
|---|---|---|
| `0x1000` bootloader | inalterada | inalterada (não é escrita) |
| `0x8000` partições | inalterada | inalterada (não é escrita) |
| `0xE000` otadata | inalterada | inalterada (não é escrita) |
| `0x10000` app | `hil_infer` 351 248 B | `hil_acq` `firmware.bin` (build `74623b44`, 289 536 B, SHA-256 `c218a0dd…b6a0`): setores de 4 KiB de `0x10000` a `0x56FFF` apagados e escritos pelo próprio `write-flash`. Os bytes antigos do `hil_infer` acima de `0x56B00` ficam sem uso (a imagem do app tem tamanho e hash próprios) e são sobrescritos na restauração |
| NVS, demais partições | — | não são escritas |

## 3. Gravação do `hil_acq` e restauração do `hil_infer`

Gravação (só a região do app; o `write-flash` do esptool v5 confere o hash dos dados escritos):

```powershell
& "$env:USERPROFILE\.platformio\packages\tool-esptool\esptool.exe" --chip esp32 --port COM5 --baud 460800 --before default-reset --after hard-reset write-flash -z 0x10000 firmware\hil_acq\.pio\build\esp32dev\firmware.bin
```

Conferência (só leitura) e identificação:

```powershell
& "$env:USERPROFILE\.platformio\packages\tool-esptool\esptool.exe" --chip esp32 --port COM5 --before default-reset --after hard-reset verify-flash 0x10000 firmware\hil_acq\.pio\build\esp32dev\firmware.bin
```

```powershell
.venv\Scripts\tv-hil.exe --reset info
```

**Restauração obrigatória ao final**, a partir da cópia **versionada** `device_readback/app_0x10000.bin` (§1.1). Antes de gravar: conferir o SHA-256 do arquivo (`0d8342f1…7409`).

```powershell
(Get-FileHash runs\phase3\backup_hil_infer_dfb7484e\device_readback\app_0x10000.bin -Algorithm SHA256).Hash
```

```powershell
& "$env:USERPROFILE\.platformio\packages\tool-esptool\esptool.exe" --chip esp32 --port COM5 --baud 460800 --before default-reset --after hard-reset write-flash -z 0x10000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\app_0x10000.bin
```

```powershell
& "$env:USERPROFILE\.platformio\packages\tool-esptool\esptool.exe" --chip esp32 --port COM5 --before default-reset --after hard-reset verify-flash 0x10000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\app_0x10000.bin
```

Depois: SHA-256 do binário usado, `tv-hil --reset info` (build `dfb7484e`), `tv-hil model-info` (SHA-256 do modelo, `sha_match`), `tv-hil gate2` (regressão da Fase 2) e, para fechar, `read-flash` da região do app comparada com o SHA-256 `0d8342f1…7409`.

## 4. Recuperação remota (se a gravação, o boot ou a restauração falharem)

Somente estes passos, nesta ordem. **Nunca** `erase-flash`, `--erase-all` ou gravação de eFuses.

1. Reset por RTS e nova tentativa de identificação: `tv-hil --reset info`.
2. Confirmar que o bootloader da ROM responde (só leitura): `esptool.exe --chip esp32 --port COM5 chip-id`. As eFuses mostram `UART_DOWNLOAD_DIS = False`, então o modo de download pela UART não está desabilitado.
3. Regravar o app do `hil_infer` a partir da cópia (§3) e conferir com `verify-flash`.
4. Se o boot ainda falhar, regravar **as quatro regiões** a partir da cópia versionada, sem apagar o restante:

```powershell
& "$env:USERPROFILE\.platformio\packages\tool-esptool\esptool.exe" --chip esp32 --port COM5 --baud 460800 --before default-reset --after hard-reset write-flash -z 0x1000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\bootloader_0x1000.bin 0x8000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\partitions_0x8000.bin 0xe000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\otadata_0xe000.bin 0x10000 runs\phase3\backup_hil_infer_dfb7484e\device_readback\app_0x10000.bin
```

(Este passo 4 regrava bootloader e partições e **só** seria usado com nova autorização da equipe; a autorização atual restringe a restauração à região `0x10000`.)

5. Se o passo 2 não obtiver resposta da ROM, **parar**: a recuperação exigirá intervenção física (por exemplo, manter o botão BOOT pressionado durante o reset). Isso será informado à equipe, sem outras tentativas.
