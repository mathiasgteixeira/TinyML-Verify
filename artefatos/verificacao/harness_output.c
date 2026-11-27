#include <stdint.h>
#include <assert.h>
#include "model_weights_2.h"

int main(void){
    int32_t h2[16];
    for(int i=0;i<16;i++){
        h2[i] = nondet_int();
        __ESBMC_assume(h2[i]>=-128 && h2[i]<=127);
    }
    int32_t acc=0;
    for(int j=0;j<16;j++)
        acc += (int32_t)weights_output[0][j]*h2[j];
    assert(acc >= -260096 && acc <= 260096);       /* 16*127*127 */
    int32_t pre = acc + bias_output[0];
    int32_t s = (pre>500)?127:((pre<-500)?0:(pre+500)/8);
    assert(s>=0 && s<=127);                        /* P2 */
    return 0;
}
