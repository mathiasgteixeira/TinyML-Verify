// Reprodução, no host, da aritmética do firmware hil_infer a partir do CÓDIGO-FONTE das versões usadas:
//  - FULLY_CONNECTED: esp_nn_fully_connected_{per_ch_,}s8_ansi de ESP-NN 1.3.2 (arquivo do pacote
//    oficial, compilado sem alterações; é o objeto efetivamente ligado no firmware, ver linkmap_check.json);
//  - LOGISTIC: tflite::reference_integer_ops::Logistic do header do esp-tflite-micro 1.4.0 instalado
//    (sem alterações; o componente é compilado SEM TFLITE_SINGLE_ROUNDING);
//  - multiplicadores e parâmetros: transcritos de esp-tflite-micro v1.4.0 (Apache-2.0):
//      QuantizeMultiplier / CalculateInputRadius ......... tensorflow/lite/kernels/internal/quantization_util.cc
//      per-channel (double) .............................. tensorflow/lite/micro/kernels/fully_connected_common.cc:119-133
//      per-tensor (com bias, double) ..................... tensorflow/lite/kernels/kernel_util.cc (GetQuantizedConvolutionMultipler)
//      parâmetros da LOGISTIC int8 ....................... tensorflow/lite/micro/kernels/logistic_common.cc:45-60
//      faixa de ativação (CalculateActivationRangeQuantized, RELU: max(qmin, zp + round(0/scale)))
// Não usa nada do emulador Python (host/scripts/investigate_gate2.py).
//
// Entrada: vectors.bin (N×187 int8). Saída: out.bin (N × [32 + 16 + 1 + 1] int8: FC1, FC2, FC3, saída).
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

#include "params.h"
#include "tensorflow/lite/kernels/internal/reference/integer_ops/logistic.h"

extern "C" {
#include "esp_nn_ansi_headers.h"
}

static float f32(uint32_t b) { float f; std::memcpy(&f, &b, 4); return f; }

// quantization_util.cc (caminho sem TFLITE_EMULATE_FLOAT), TfLiteRound = std::round
static void QuantizeMultiplier(double m, int32_t *qm, int *shift) {
    if (m == 0.) { *qm = 0; *shift = 0; return; }
    const double q = std::frexp(m, shift);
    int64_t q_fixed = static_cast<int64_t>(std::round(q * (1LL << 31)));
    if (q_fixed == (1LL << 31)) { q_fixed /= 2; ++*shift; }
    if (*shift < -31) { *shift = 0; q_fixed = 0; }
    *qm = static_cast<int32_t>(q_fixed);
}

static int CalculateInputRadius(int input_integer_bits, int input_left_shift, int total_signed_bits) {
    const double max_input_rescaled = 1.0 * ((1 << input_integer_bits) - 1) *
                                      (1LL << (total_signed_bits - input_integer_bits)) / (1LL << input_left_shift);
    return static_cast<int>(std::floor(max_input_rescaled));
}

struct Layer {
    std::vector<int32_t> mult, shift;
    int32_t act_min, act_max;
};

static Layer per_channel(const uint32_t *sw_bits, int n, float s_in, float s_out, int32_t zp_out, bool relu) {
    Layer L;
    for (int i = 0; i < n; ++i) {
        const double eff = static_cast<double>(s_in) * static_cast<double>(f32(sw_bits[i])) / static_cast<double>(s_out);
        int32_t m; int sh;
        QuantizeMultiplier(eff, &m, &sh);
        L.mult.push_back(m); L.shift.push_back(sh);
    }
    L.act_min = relu ? std::max<int32_t>(-128, zp_out + static_cast<int32_t>(std::round(0.0f / s_out))) : -128;
    L.act_max = 127;
    return L;
}

int main(int argc, char **argv) {
    if (argc < 3) { std::fprintf(stderr, "uso: repro vectors.bin out.bin\n"); return 2; }
    FILE *f = std::fopen(argv[1], "rb");
    std::vector<int8_t> V;
    int8_t buf[187];
    while (std::fread(buf, 1, 187, f) == 187) V.insert(V.end(), buf, buf + 187);
    std::fclose(f);
    const size_t N = V.size() / 187;

    const float sIN = f32(S_IN_bits), sA1 = f32(S_A1_bits), sA2 = f32(S_A2_bits), sA3 = f32(S_A3_bits);
    Layer L1 = per_channel(SW1_bits, 32, sIN, sA1, Z_A1, true);
    Layer L2 = per_channel(SW2_bits, 16, sA1, sA2, Z_A2, true);
    // camada de saída: 1 canal -> scale->size == 1 -> caminho por tensor (bias presente: produto em double)
    int32_t m3; int sh3;
    QuantizeMultiplier(static_cast<double>(sA2) * static_cast<double>(f32(SW3_bits[0])) / static_cast<double>(sA3), &m3, &sh3);

    // LOGISTIC int8 (logistic_common.cc)
    constexpr int kInputIntegerBits = 4;
    const double in_real_mult = static_cast<double>(sA3) * static_cast<double>(1 << (31 - kInputIntegerBits));
    int lg_shift;
    const double q = std::frexp(in_real_mult, &lg_shift);
    const int32_t lg_mult = static_cast<int32_t>(std::round(q * (1ll << 31)));
    const int32_t lg_radius = CalculateInputRadius(kInputIntegerBits, lg_shift, 31);

    std::fprintf(stderr, "FC3 mult=%d shift=%d | LOGISTIC zp=%d mult=%d left_shift=%d radius=%d | act_min L1=%d L2=%d\n",
                 m3, sh3, Z_A3, lg_mult, lg_shift, lg_radius, L1.act_min, L2.act_min);

    FILE *o = std::fopen(argv[2], "wb");
    for (size_t k = 0; k < N; ++k) {
        int8_t h1[32], h2[16], h3[1], y[1];
        esp_nn_fully_connected_per_ch_s8_ansi(&V[k * 187], -Z_IN, 187, W1, 0, B1, h1, 32, Z_A1,
                                              L1.shift.data(), L1.mult.data(), L1.act_min, L1.act_max);
        esp_nn_fully_connected_per_ch_s8_ansi(h1, -Z_A1, 32, W2, 0, B2, h2, 16, Z_A2,
                                              L2.shift.data(), L2.mult.data(), L2.act_min, L2.act_max);
        esp_nn_fully_connected_s8_ansi(h2, -Z_A2, 16, W3, 0, B3, h3, 1, Z_A3, sh3, m3, -128, 127);
        tflite::reference_integer_ops::Logistic(Z_A3, lg_radius, lg_mult, lg_shift, 1, h3, y);
        std::fwrite(h1, 1, 32, o); std::fwrite(h2, 1, 16, o); std::fwrite(h3, 1, 1, o); std::fwrite(y, 1, 1, o);
    }
    std::fclose(o);
    std::fprintf(stderr, "%zu vetores processados\n", N);
    return 0;
}
