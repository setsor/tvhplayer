#!/usr/bin/env python3
"""Compile the actual P5 avcC function and FFmpeg escape_ps in a host stub."""
import os, subprocess, sys, tempfile
from pathlib import Path
s=(Path(sys.argv[1])/"libavcodec/videotoolbox.c").read_text()
a=s.index("static int escape_ps(")
b=s.index("CFDataRef ff_videotoolbox_avcc_extradata_create(",a)
body=s[a:b]
head=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#define MAX_PPS_COUNT 256
#define AV_W8(p,v) (*(p)=(v))
#define AV_WB16(p,v) do {(p)[0]=(uint8_t)((v)>>8);(p)[1]=(uint8_t)(v);} while(0)
#define av_assert0 assert
#define av_malloc malloc
#define av_free free
#define kCFAllocatorDefault NULL
#define AV_LOG_VERBOSE 1
#define AV_LOG_DEBUG 2
#define av_log(...) ((void)0)
typedef struct { unsigned sps_id; int frame_mbs_only_flag, mb_aff; size_t data_size; uint8_t data[4096]; } SPS;
typedef struct { unsigned pps_id,sps_id; size_t data_size; uint8_t data[4096]; const SPS *sps; } PPS;
typedef struct { const SPS *sps; const PPS *pps; const PPS *pps_list[256]; } PS;
typedef struct { PS ps; } H264Context;
typedef struct { uint8_t sps[3]; } VTContext;
typedef struct { VTContext *hwaccel_priv_data; } Internal;
typedef struct { Internal *internal; H264Context *priv_data; } AVCodecContext;
typedef struct { size_t n; uint8_t *p; } *CFDataRef;
static CFDataRef CFDataCreate(void *unused, const uint8_t *p, size_t n) {
    (void)unused;
    CFDataRef d=malloc(sizeof(*d)); assert(d);
    d->n=n; d->p=malloc(n); assert(d->p); memcpy(d->p,p,n); return d;
}
static void release(CFDataRef d) { free(d->p); free(d); }
'''
tail=r'''
static void check(CFDataRef d,const SPS *s,const PPS *a,const PPS *b)
{
    assert(d && d->n>=13);
    const uint8_t *p=d->p,*end=p+d->n;
    assert(p[0]==1 && p[5]==0xe1);
    unsigned n=(p[6]<<8)|p[7];p+=8;
    uint8_t escaped[8192];
    int expect=escape_ps(escaped,s->data,s->data_size);
    assert(n==(unsigned)expect && end-p>=(ptrdiff_t)(n+1));
    assert(!memcmp(p,escaped,n));p+=n;
    assert(*p++==2);
    const PPS *items[]={a,b};
    for(unsigned i=0;i<2;i++){
        assert(end-p>=2);
        n=(p[0]<<8)|p[1];p+=2;
        expect=escape_ps(escaped,items[i]->data,items[i]->data_size);
        assert(n==(unsigned)expect && end-p>=(ptrdiff_t)n);
        assert(!memcmp(p,escaped,n));p+=n;
    }
    assert(p==end);
    release(d);
}
int main(void)
{
    /* Actual parameter-set bytes from the diagnostic, no video payload. */
    SPS s={.sps_id=0,.data_size=7,.data={0x67,0x64,0,0x28,0,0,2}};
    SPS identical=s, other=s; other.data[3]=0x29;
    PPS a={.pps_id=1,.sps_id=0,.sps=&s,.data_size=5,.data={0x68,0x5e,0xa3,0xcc,3}};
    PPS b={.pps_id=0,.sps_id=0,.sps=&identical,.data_size=4,.data={0x68,0xfa,0x8f,0x2c}};
    PPS c={.pps_id=9,.sps_id=0,.sps=&other,.data_size=2,.data={0x68,0x11}};
    H264Context h={.ps={.sps=&s,.pps=&a}};
    h.ps.pps_list[1]=&a;h.ps.pps_list[0]=&b;h.ps.pps_list[9]=&c;
    VTContext vt={0}; Internal in={&vt};AVCodecContext ctx={&in,&h};
    assert(!videotoolbox_p5_avcc(&ctx)); /* default off */
    assert(!setenv("TVHPLAYER_EXPERIMENT_P5","1",1));
    check(videotoolbox_p5_avcc(&ctx),&s,&a,&b);
    h.ps.pps=&b;check(videotoolbox_p5_avcc(&ctx),&s,&b,&a);
    h.ps.pps=&a;
    h.ps.pps_list[0]=NULL;assert(!videotoolbox_p5_avcc(&ctx));
    h.ps.pps_list[0]=&b;s.mb_aff=1;assert(!videotoolbox_p5_avcc(&ctx));
    s.mb_aff=0;s.frame_mbs_only_flag=1;assert(!videotoolbox_p5_avcc(&ctx));
    s.frame_mbs_only_flag=0;in.hwaccel_priv_data=NULL;assert(!videotoolbox_p5_avcc(&ctx));
    in.hwaccel_priv_data=&vt;
    b.data_size=sizeof(b.data)+1;assert(!videotoolbox_p5_avcc(&ctx));
    puts("P5: actual avcC encoder, escaping, ordering, exact SPS link, disabled and bounds checks passed");
}
'''
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"test.c";p.write_text(head+"\n"+body+"\n"+tail)
    e=Path(d)/"test"
    subprocess.run(["clang","-std=c11","-D_POSIX_C_SOURCE=200809L","-Wall","-Wextra","-Werror","-Wno-sign-compare","-fsanitize=address,undefined",str(p),"-o",str(e)],check=True)
    env=os.environ.copy();env.pop("TVHPLAYER_EXPERIMENT_P5",None)
    subprocess.run([str(e)],check=True,env=env)
