#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"

int main(void){
    int8_t x[187];
    for(int i=0;i<187;i++){
        x[i] = nondet_int8();
        __ESBMC_assume(x[i]>=-64 && x[i]<=64);
    }
    for(int i=0;i<32;i++){
        int32_t acc=0;
        for(int j=0;j<187;j++){
            acc += (int32_t)weights_layer1[i][j]*(int32_t)x[j];
            /* invariante indutivo: |acc| <= (j+1)*127*64 */
            assert(acc >= -(int32_t)((j+1)*8128) && acc <= (int32_t)((j+1)*8128));
        }
    }
    return 0;
}
