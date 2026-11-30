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
int main(void)
{
    struct packet p={0};
    struct m4b_state s={0};
    seed(&s,false,false);
    slice(&p,0x61,0,2,7,false,1);
    assert(inspect(&s,&p).kind==M4B_INTRA);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    slice(&p,0x65,0,7,7,false,1);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_IDR);
    assert(m4r1_access_point(p.p,p.n,false)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    recovery(&p,0); slice(&p,0x61,0,2,7,false,2);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_RECOVERY0);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    recovery(&p,0); slice(&p,0x61,0,0,7,false,1);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    recovery(&p,4); slice(&p,0x61,0,2,7,false,1);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,false,true); pps(&p,7,3);
    slice(&p,0x65,0,2,7,false,0);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,true,false); pps(&p,7,3);
    slice(&p,0x65,0,2,7,true,0);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_NONE);
    p=(struct packet){0}; sps(&p,3,false,false); pps(&p,7,3);
    slice(&p,0x65,0,2,7,false,0);
    assert(m4r1_access_point(p.p,p.n,true)==M4R1_IDR);
    assert(m4r1_access_point(NULL,0,true)==M4R1_NONE);
    struct m4r1_gate g={0};
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_PASS);
    g=(struct m4r1_gate){.active=true};
    for(unsigned i=0;i<31;i++)
        assert(m4r1_step(&g,M4R1_NONE,false,20000000*i,true,.02*i,1024)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_RECOVERY0,false,620000000,true,.62,1024)==M4R1_ADMIT);
    assert(g.dropped==31 && !g.active);
    assert(m4r1_step(&g,M4R1_NONE,false,640000000,true,.64,1024)==M4R1_PASS);
    g=(struct m4r1_gate){.active=true};
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_NONE,false,M4R1_WAIT_NS,false,0,1)==M4R1_SOFTWARE);
    g=(struct m4r1_gate){.active=true};
    assert(m4r1_step(&g,M4R1_NONE,false,0,true,100,1)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_NONE,false,1,true,102.5,1)==M4R1_SOFTWARE);
    g=(struct m4r1_gate){.active=true};
    for(unsigned i=0;i<M4R1_MAX_PACKETS;i++)
        assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_SOFTWARE);
    g=(struct m4r1_gate){.active=true};
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,M4R1_MAX_BYTES)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_SOFTWARE);
    g=(struct m4r1_gate){.active=true};
    assert(m4r1_step(&g,M4R1_RECOVERY0,true,0,false,0,1)==M4R1_SOFTWARE);
    g=(struct m4r1_gate){.active=true};
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_DROP);
    assert(m4r1_step(&g,M4R1_IDR,false,M4R1_WAIT_NS,false,0,1)==M4R1_ADMIT);
    g=(struct m4r1_gate){0};
    assert(m4r1_step(&g,M4R1_NONE,false,0,false,0,1)==M4R1_PASS);
    puts("M4-R1 candidate and bounded guard tests passed");
}
