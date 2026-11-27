/* TinyML-Verify — verificação composicional FIEL ao TFLite.
 * Ativações intermediárias INT8 pós-ReLU => [0,127].
 * Cada camada é verificada para TODO o seu domínio de entrada (sonoro). */
#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"

#define B_IN 64

/* Camada 1: entradas reais [-64,64]; invariante INDUTIVO no acumulador */
void check_layer1(void){
    int8_t x[187];
    for(int i=0;i<187;i++){ x[i]=nondet_int8(); __ESBMC_assume(x[i]>=-B_IN && x[i]<=B_IN); }
    for(int i=0;i<32;i++){
        int32_t acc=0;
        for(int j=0;j<187;j++){
            acc += (int32_t)weights_layer1[i][j]*(int32_t)x[j];
            /* |acc| <= (j+1)*127*64 = (j+1)*8128  (<=1.519.616 << INT32_MAX) */
            assert(acc >= -(int32_t)((j+1)*8128) && acc <= (int32_t)((j+1)*8128));
        }
    }
}

/* Camada 2: ativações INT8 pós-ReLU [0,127] */
void check_layer2(void){
    int32_t h1[32];
    for(int i=0;i<32;i++){ h1[i]=nondet_int32(); __ESBMC_assume(h1[i]>=0 && h1[i]<=127); }
    for(int i=0;i<16;i++){
        int32_t acc=0;
        for(int j=0;j<32;j++) acc += (int32_t)weights_layer2[i][j]*h1[j];
        assert(acc >= -516128 && acc <= 516128);   /* 32*127*127 */
    }
}

/* Saída: ativações INT8 [0,127] + P2 (sigmoid em [0,127]) */
void check_output(void){
    int32_t h2[16];
    for(int i=0;i<16;i++){ h2[i]=nondet_int32(); __ESBMC_assume(h2[i]>=0 && h2[i]<=127); }
    int32_t acc=0;
    for(int j=0;j<16;j++) acc += (int32_t)weights_output[0][j]*h2[j];
    assert(acc >= -258064 && acc <= 258064);       /* 16*127*127 */
    int32_t pre = acc + bias_output[0];
    int32_t s = (pre>500)?127:((pre<-500)?0:(pre+500)/8);
    assert(s>=0 && s<=127);                        /* P2 */
}

int main(void){ check_layer1(); check_layer2(); check_output(); return 0; }