#ifndef MODEL_WEIGHTS_H
#define MODEL_WEIGHTS_H

#include <stdint.h>

// ============================================================
// PESOS E BIASES EXTRAÍDOS AUTOMATICAMENTE DO MODELO INT8
// Atenção: Os pesos foram transpostos para o formato C [out][in]
// ============================================================

// Bias da Camada 1: [1]
int32_t bias_layer1[1] = {-459};

// Bias da Camada 2: [16]
int32_t bias_layer2[16] = {90, 484, 392, -564, -40, -540, 0, 0, 454, -685, -445, 392, -44, -18, -525, -192};

// Bias da Camada 3: [32]
int32_t bias_layer3[32] = {1343, -1067, -67, -524, 1265, 1544, -1601, 1235, -1663, 0, -140, -122, -1642, -1477, 0, 0, -121, 0, -1547, 1659, 1194, -116, -124, 0, 0, -135, -124, -620, 529, -203, -431, 1411};

#endif // MODEL_WEIGHTS_H
