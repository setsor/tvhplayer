#include "mpv-m4r1-guard.h"
#include <assert.h>
#include <stdio.h>

struct writer { uint8_t p[128]; unsigned bit; };
struct packet { uint8_t p[1024]; size_t n; };
static void put(struct writer *w, unsigned v, unsigned n) {
    while (n--) { assert(w->bit < sizeof(w->p)*8); w->p[w->bit/8] |= ((v>>n)&1) << (7-w->bit%8); w->bit++; }
}
static void ue(struct writer *w, unsigned v) {
    unsigned k=0,t=v+1; while(t>>=1) k++;
    put(w,0,k); put(w,v+1,k+1);
}
static void nal(struct packet *p, unsigned head, struct writer *w) {
    put(w,1,1); while(w->bit%8) put(w,0,1);
    assert(p->n+4+w->bit/8*2 < sizeof(p->p));
    p->p[p->n++]=0; p->p[p->n++]=0; p->p[p->n++]=1; p->p[p->n++]=head;
    unsigned z=0;
    for(unsigned i=0;i<w->bit/8;i++) {
        unsigned v=w->p[i];
        if(z>=2 && v<=3){ p->p[p->n++]=3; z=0; }
        p->p[p->n++]=v; z=v?0:z+1;
    }
}
static void sps(struct packet *p,unsigned sid,bool frame,bool mbaff) {
    struct writer w={0}; put(&w,100,8); put(&w,0,8); put(&w,40,8);
    ue(&w,sid); ue(&w,1); ue(&w,0); ue(&w,0); put(&w,0,2);
    ue(&w,0); ue(&w,0); ue(&w,0); ue(&w,4); put(&w,0,1);
    ue(&w,119); ue(&w,33); put(&w,frame,1); if(!frame) put(&w,mbaff,1);
    put(&w,1,1); put(&w,0,2); nal(p,0x67,&w);
}
static void pps(struct packet *p,unsigned id,unsigned sid) {
    struct writer w={0}; ue(&w,id); ue(&w,sid); put(&w,0,2); ue(&w,0); nal(p,0x68,&w);
}
static void slice(struct packet *p,unsigned head,unsigned mb,unsigned type,unsigned id,bool frame_only,unsigned picture) {
    struct writer w={0}; ue(&w,mb); ue(&w,type); ue(&w,id); put(&w,3,4);
    if(!frame_only) { put(&w,picture!=0,1); if(picture) put(&w,picture==2,1); }
    if((head&31)==5) ue(&w,0);
    nal(p,head,&w);
}
static void recovery(struct packet *p,unsigned count) {
    struct writer payload={0}, sei={0}; ue(&payload,count); put(&payload,1,1); put(&payload,0,3);
    put(&payload,1,1); while(payload.bit%8) put(&payload,0,1);
    put(&sei,6,8); put(&sei,payload.bit/8,8);
    for(unsigned i=0;i<payload.bit/8;i++) put(&sei,payload.p[i],8);
    nal(p,0x06,&sei);
}
static struct m4b_result inspect(struct m4b_state *s,struct packet *p) { return m4b_inspect(s,p->p,p->n); }
static void seed(struct m4b_state *s,bool frame,bool mbaff) {
    struct packet p={0}; sps(&p,3,frame,mbaff); pps(&p,7,3);
    assert(inspect(s,&p).kind==M4B_NON_VCL);
}
/* Exact bounded failure shapes from the diagnostic: final type 4
 * consumes all remaining RBSP, or declares one more byte. */
static void malformed_tail(struct packet *p, unsigned recovery_byte,
                           unsigned type, unsigned declared, unsigned actual)
{
    const uint8_t prefix[] = {0,0,1,6,6,1,(uint8_t)recovery_byte,(uint8_t)type,(uint8_t)declared};
    assert(p->n + sizeof(prefix) + actual < sizeof(p->p));
    memcpy(p->p+p->n,prefix,sizeof(prefix)); p->n+=sizeof(prefix);
    for(unsigned i=0;i<actual;i++) p->p[p->n++]=0x55;
}
static struct packet candidate(unsigned recovery_byte, unsigned type,
                               unsigned declared, unsigned actual,
                               unsigned slice_type, bool linked)
{
    struct packet p={0};
    sps(&p,3,false,false);
    if(linked) pps(&p,7,3);
    malformed_tail(&p,recovery_byte,type,declared,actual);
    slice(&p,0x61,0,slice_type,7,false,1);
    return p;
}
int main(void)
{
    struct m4b_state s={0};
    seed(&s,false,false);
    struct packet p={0};
    recovery(&p,0); slice(&p,0x61,0,2,7,false,1);
    assert(inspect(&s,&p).kind==M4B_RECOVERY);
    bool used=false;
    for(unsigned actual=13;actual<=14;actual++) {
        p=candidate(0x84,4,14,actual,2,true);
        assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
        assert(m4r1_access_policy(p.p,p.n,true,true,&used)==M4R1_RECOVERY0 && used);
        assert(m4r1_access_policy(p.p,p.n,false,true,&used)==M4R1_NONE && !used);
    }
    p=candidate(0xc4,4,14,13,2,true);
    assert(m4r1_access_policy(p.p,p.n,true,true,&used)==M4R1_RECOVERY0 && used);
    const unsigned invalid[][5]={{0x84,5,14,13,2},{0x84,4,14,12,2},
       {0x84,4,14,15,2},{0xa4,4,14,13,2},{0x88,4,14,13,2},
       {0x80,4,14,13,2},{0x84,4,14,13,0}};
    for(unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++){
        const unsigned *a=invalid[i];
        p=candidate(a[0],a[1],a[2],a[3],a[4],true);
        assert(m4r1_access_policy(p.p,p.n,true,true,&used)==M4R1_NONE && !used);
    }
    p=candidate(0x84,4,14,13,2,false);
    assert(m4r1_access_policy(p.p,p.n,true,true,&used)==M4R1_NONE && !used);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    recovery(&p,0); slice(&p,0x61,0,2,7,false,1);
    assert(m4r1_access_policy(p.p,p.n,true,true,&used)==M4R1_RECOVERY0 && !used);
    uint32_t rng=0x5a9136u;
    for(unsigned i=0;i<20000;i++){
        p=(struct packet){0};
        p.n=4+(i%200);
        p.p[2]=1; p.p[3]=6;
        for(size_t j=4;j<p.n;j++){
            rng^=rng<<13; rng^=rng>>17; rng^=rng<<5;
            p.p[j]=(uint8_t)rng;
        }
        (void)m4r1_access_policy(p.p,p.n,true,true,&used);
    }
    puts("M4-R2-S: bounded auxiliary-tail policy and 20000 malformed inputs passed");
}
