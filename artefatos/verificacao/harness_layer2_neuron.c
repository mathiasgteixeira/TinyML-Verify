#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"
#ifndef NEURON
#define NEURON 0
#endif
int main(void){
    int32_t h1[32];
    for(int j=0;j<32;j++){ h1[j]=nondet_int(); __ESBMC_assume(h1[j]>=-128 && h1[j]<=127); }
    int32_t acc=0;
    for(int j=0;j<32;j++){
        acc += (int32_t)weights_layer2[NEURON][j]*h1[j];
        assert(acc >= -(int32_t)((j+1)*16256) && acc <= (int32_t)((j+1)*16256));
    }
    assert(acc >= -520192 && acc <= 520192);     /* 32*127*127 */
    return 0;
}