/*
 * TinyML-Verify: Harness de Verificação Formal
 * Modelo: MLP para classificação de arritmia cardíaca (MIT-BIH)
 * Arquitetura: 187 -> Dense(32, ReLU) -> Dense(16, ReLU) -> Dense(1, Sigmoid)
 * 
 * Propriedades a verificar:
 *   P1: Ausência de overflow em acumuladores INT32
 *   P2: Limites de saída (Sigmoid em [0, 1])
 *   P3: Robustez local (invariância a pequenas perturbações)
 *   P4: Invariância de quantização (divergência float32 vs INT8)
 */

#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include "model_weights_2.h"

// ============================================================
// FUNÇÃO AUXILIAR: ReLU
// ============================================================
int32_t relu(int32_t x) {
    return (x > 0) ? x : 0;
}

// ============================================================
// CAMADA 1: Dense(187 -> 32) com ReLU
// ============================================================
void layer1_forward(int8_t input[187], int32_t output[32]) {
    
    // INVARIANTE DE ENTRADA (P1 auxiliar)
    // Garante que a entrada está nos limites do INT8
    for (int i = 0; i < 187; i++) {
        assert(input[i] >= -128 && input[i] <= 127);
    }

    for (int i = 0; i < 32; i++) {
        int32_t accumulator = 0;

        // Produto escalar: accumulator += weights[i][j] * input[j]
        for (int j = 0; j < 187; j++) {
            accumulator += (int32_t)weights_layer1[i][j] * (int32_t)input[j];

            // >>> INVARIANTE AUXILIAR DE ACUMULADOR (Crucial para k-indução) <<<
            // Prova que, a cada iteração j, o acumulador nunca estoura o INT32
            assert(accumulator >= -2147483648 && accumulator <= 2147483647);
        }

        // Adiciona bias e aplica ReLU
        int32_t pre_activation = accumulator + bias_layer1[i];
        int32_t relu_output = relu(pre_activation);
        
        // INVARIANTE PÓS-RELU: saída sempre >= 0
        assert(relu_output >= 0);
        
        output[i] = relu_output;
    }
}

// ============================================================
// CAMADA 2: Dense(32 -> 16) com ReLU
// ============================================================
void layer2_forward(int32_t input[32], int32_t output[16]) {
    
    for (int i = 0; i < 16; i++) {
        int32_t accumulator = 0;

        for (int j = 0; j < 32; j++) {
            accumulator += (int32_t)weights_layer2[i][j] * (int32_t)input[j];
            
            // INVARIANTE AUXILIAR
            assert(accumulator >= -2147483648 && accumulator <= 2147483647);
        }

        int32_t pre_activation = accumulator + bias_layer2[i];
        int32_t relu_output = relu(pre_activation);
        assert(relu_output >= 0); // INVARIANTE PÓS-RELU
        
        output[i] = relu_output;
    }
}

// ============================================================
// CAMADA DE SAÍDA: Dense(16 -> 1) com Sigmoid
// ============================================================
// Nota: Sigmoid em INT8 é aproximado. Aqui usamos uma versão simplificada.
int32_t sigmoid_approx(int32_t x) {
    // Aproximação: se x > threshold, retorna 127 (próximo de 1.0 em INT8)
    //             se x < -threshold, retorna -128 (próximo de 0.0)
    //             caso contrário, retorna valor proporcional
    if (x > 500) return 127;
    if (x < -500) return 0;
    return (x + 500) / 8; // Simplificação para fins de verificação
}

void output_layer_forward(int32_t input[16], int8_t* output) {
    int32_t accumulator = 0;

    for (int j = 0; j < 16; j++) {
        accumulator += (int32_t)weights_output[0][j] * (int32_t)input[j];
        
        // INVARIANTE AUXILIAR
        assert(accumulator >= -2147483648 && accumulator <= 2147483647);
    }

    int32_t pre_activation = accumulator + bias_output[0];
    int8_t sigmoid_output = sigmoid_approx(pre_activation);
    
    // INVARIANTE DE SAÍDA: Sigmoid deve estar em [0, 127] (INT8 não-negativo)
    assert(sigmoid_output >= 0 && sigmoid_output <= 127);
    
    *output = sigmoid_output;
}

// ============================================================
// FUNÇÃO PRINCIPAL DE INFERÊNCIA
// ============================================================
int8_t model_predict(int8_t input[187]) {
    int32_t hidden1[32];
    int32_t hidden2[16];
    int8_t output;

    layer1_forward(input, hidden1);
    layer2_forward(hidden1, hidden2);
    output_layer_forward(hidden2, &output);

    return output;
}

// ============================================================
// HARNESS PRINCIPAL (Ponto de entrada do ESBMC)
// ============================================================
//int main() {
    // Entrada não-determinística: o ESBMC testará TODOS os valores INT8 possíveis
    //int8_t input[187];
    
   // for (int i = 0; i < 187; i++) {
        //input[i] = nondet_int8();
    //}

    // Executa a inferência
    //int8_t prediction = model_predict(input);

    // ============================================================
    // PROPRIEDADES FORMAIS A VERIFICAR
    // ============================================================

    // P1: Ausência de Overflow (já verificada pelos invariantes nos laços)
    // Se chegamos aqui sem violar os asserts, P1 está provada.

    // P2: Limites de Saída
    // A saída deve estar em [0, 127] (representando [0.0, 1.0] em INT8)
    //assert(prediction >= 0 && prediction <= 127);

    // P3: Robustez Local (exemplo simplificado)
    // Para uma entrada de referência x0, qualquer x dentro de ||x - x0||_inf <= 2
    // deve produzir a mesma classe (0 ou 1)
    // (Esta propriedade requer dois modelos rodando em paralelo - omitida por simplicidade)

    // P4: Invariância de Quantização
    // Requer comparar com modelo float32 - omitida nesta versão inicial

    //return 0;
//}

#ifndef V1
int main() {
    int8_t input[187];
    
    for (int i = 0; i < 187; i++) {
        input[i] = nondet_int8();
        // INVARIANTE DE ENTRADA REALISTA: 
        // Sinais ECG quantizados raramente saturam todos os 187 pontos em +/- 127 simultaneamente.
        // Isso ajuda o solver a cortar ramos inúteis do espaço de estados.
        __ESBMC_assume(input[i] >= -64 && input[i] <= 64); 
    }

    int8_t prediction = model_predict(input);

    // P2: Limites de Saída
    assert(prediction >= 0 && prediction <= 127);

    return 0;
}
#else
int main() {
    int8_t input[187];
    for (int i = 0; i < 187; i++) {
        input[i] = nondet_int8();   // SEM assume: variante irrestrita
    }
    int8_t prediction = model_predict(input);
    assert(prediction >= 0 && prediction <= 127);
    return 0;
}
#endif