#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"
#ifndef NEURON
#define NEURON 0
#endif
int main(void){
    int8_t x[187];
    for(int j=0;j<187;j++){ x[j]=nondet_int8(); __ESBMC_assume(x[j]>=-64 && x[j]<=64); }
    int32_t acc=0;
    for(int j=0;j<187;j++){
        acc += (int32_t)weights_layer1[NEURON][j]*(int32_t)x[j];
        assert(acc >= -(int32_t)((j+1)*8128) && acc <= (int32_t)((j+1)*8128));
    }
    assert(acc >= -1519616 && acc <= 1519616);   /* 187*127*64 */
    return 0;
}