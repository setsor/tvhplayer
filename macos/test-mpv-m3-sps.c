#include "mpv-m3-sps.h"
#include <assert.h>
#include <stdio.h>
/* Synthetic SPS prefixes, including fields through VUI-present. */
struct writer { uint8_t p[128]; unsigned bit; };
static void put(struct writer *w,unsigned v,unsigned n) {
    while(n--) { w->p[w->bit/8] |= ((v>>n)&1) << (7-w->bit%8); w->bit++; }
}
static void ue(struct writer *w,unsigned v) {
    unsigned k=0,t=v+1; while(t>>=1) k++;
    put(w,0,k); put(w,v+1,k+1);
}
static size_t make(uint8_t *out, unsigned frame,unsigned mbaff,unsigned scaling) {
    struct writer w={0}; put(&w,100,8); put(&w,0,8); put(&w,40,8);
    ue(&w,0); ue(&w,1); ue(&w,0); ue(&w,0); put(&w,0,1); put(&w,scaling,1);
    if(scaling) { put(&w,1,1); for(int i=0;i<16;i++) ue(&w,0); put(&w,0,7); }
    ue(&w,0); ue(&w,0); ue(&w,0); ue(&w,4); put(&w,0,1);
    ue(&w,119); ue(&w,33); put(&w,frame,1); if(!frame) put(&w,mbaff,1);
    put(&w,1,1); put(&w,0,1); put(&w,0,1); put(&w,1,1);
    out[0]=0x67; memcpy(out+1,w.p,(w.bit+7)/8); return 1+(w.bit+7)/8;
}
int main(void) {
    uint8_t p[256]={0,0,0,1}, q[128], a[256]={1,100,0,40,255,225};
    size_t n=make(p+4,0,0,0), m=make(q,0,1,0);
    assert(m3_non_mbaff_sps(p,n+4));
    assert(!m3_non_mbaff_sps(p,6));
    assert(!m3_non_mbaff_sps(NULL,0));
    a[6]=n>>8; a[7]=n; memcpy(a+8,p+4,n); a[n+8]=0;
    assert(m3_non_mbaff_sps(a,n+9));
    assert(!m3_non_mbaff_sps(a,n+7));
    p[n+4]=0; p[n+5]=0; p[n+6]=1; memcpy(p+n+7,q,m);
    assert(!m3_non_mbaff_sps(p,n+7+m));
    n=make(p+4,1,0,0); assert(!m3_non_mbaff_sps(p,n+4));
    n=make(p+4,0,1,0); assert(!m3_non_mbaff_sps(p,n+4));
    n=make(p+4,0,0,1); assert(m3_non_mbaff_sps(p,n+4));
    puts("M3 SPS classifier tests passed");
}
