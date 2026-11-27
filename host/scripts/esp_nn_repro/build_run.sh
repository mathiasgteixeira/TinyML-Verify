#!/bin/bash
# Compila e executa a reprodução por código-fonte (Linux/WSL, gcc/g++).
# Uso: build_run.sh <esp-nn-1.3.2 extraído> <include do esp-tflite-micro instalado> <dir com params.h e vectors.bin> <common.cc>
#   - common.cc: tensorflow/lite/kernels/internal/common.cc de espressif/esp-tflite-micro tag v1.4.0
#     (define tflite::MultiplyByQuantizedMultiplier usada pela LOGISTIC; compilado SEM TFLITE_SINGLE_ROUNDING,
#     como no CMakeLists.txt do componente v1.4.0)
#   - o pacote ESP-NN é o zip oficial do ESP Component Registry
#     (espressif__esp-nn-v1.3.2.zip, sha256 3aab3c1d24b7c2c34f83f027d68a7832375725da54297b2dab21959ba103c442)
#   - o include do TFLM é o do core Arduino instalado:
#     ~/.platformio/packages/framework-arduinoespressif32-esp32-libs/include/espressif__esp-tflite-micro
set -euo pipefail
NN="$1"; TFLM="$2"; WORK="$3"; COMMON_CC="$4"
HERE="$(cd "$(dirname "$0")" && pwd)"
g++ -std=c++17 -O2 -DTF_LITE_STATIC_MEMORY -DTF_LITE_DISABLE_X86_NEON -I "$TFLM" -I "$TFLM/third_party/gemmlowp" \
    -I "$TFLM/third_party/flatbuffers/include" -I "$TFLM/third_party/ruy" -c "$COMMON_CC" -o "$WORK/tflm_common.o"
gcc -std=c11 -O2 -Wall -Wno-unused-function -c "$NN/src/fully_connected/esp_nn_fully_connected_ansi.c" \
    -I "$NN/include" -I "$NN/src/common" -o "$WORK/esp_nn_fc_ansi.o"
g++ -std=c++17 -O2 -Wall -DTF_LITE_STATIC_MEMORY -DTF_LITE_DISABLE_X86_NEON \
    -I "$WORK" -I "$NN/include" -I "$TFLM" -I "$TFLM/third_party/gemmlowp" -I "$TFLM/third_party/flatbuffers/include" \
    -I "$TFLM/third_party/ruy" "$HERE/repro.cc" "$WORK/esp_nn_fc_ansi.o" "$WORK/tflm_common.o" -o "$WORK/repro"
"$WORK/repro" "$WORK/vectors.bin" "$WORK/out.bin"
sha256sum "$NN/src/fully_connected/esp_nn_fully_connected_ansi.c" "$NN/src/common/common_functions.h" "$COMMON_CC"
