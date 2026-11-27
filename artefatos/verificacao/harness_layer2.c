#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"

int main(void){
    int32_t h1[32];
    for(int i=0;i<32;i++){
        h1[i] = nondet_int();
        __ESBMC_assume(h1[i]>=0 && h1[i]<=127);
    }
    for(int i=0;i<16;i++){
        int32_t acc=0;
        for(int j=0;j<32;j++)
            acc += (int32_t)weights_layer2[i][j]*h1[j];
        assert(acc >= -516128 && acc <= 516128);   /* 32*127*127 */
    }
    return 0;
}
