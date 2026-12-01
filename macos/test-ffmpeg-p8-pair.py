#!/usr/bin/env python3
"""Exercise the actual P8 row-copy and identity helpers, not native Apple code."""
from pathlib import Path
import os, subprocess, sys, tempfile
root = Path(sys.argv[1]) / "libavcodec"
s = (root / "videotoolbox.c").read_text()
h = (root / "vt_internal.h").read_text()
a = s.index("static int p8_pair_mode(")
b = s.index("static CFDictionaryRef videotoolbox_buffer_attributes_create(", a)
pure = s[a:b]
assert "uint64_t                    p8_generation;" in h
assert s.count("p8_pair_output(avctx, frame, vtctx, ref);") == 1
assert s.count("p8_prepare(avctx, frame, vtctx);") == 1
assert s.count("p8_ctx->p8_generation++;") == 1
assert s.count("CVPixelBufferRelease(ref->p8_output);") == 1
assert "CVPixelBufferRef output = ref->p8_output ? ref->p8_output : ref->pixbuf;" in s
assert "frame->data[3] = (uint8_t*)output;" in s
with tempfile.TemporaryDirectory() as d:
    p, exe = Path(d) / "policy.c", Path(d) / "policy"
    p.write_text("#include <assert.h>\n#include <stdint.h>\n#include <stdlib.h>\n#include <stdio.h>\n#include <string.h>\n"+pure+r'''
int main(void) {
    uint8_t a[24], b[32], out[40];
    memset(a, 0xaa, sizeof(a)); memset(b, 0xbb, sizeof(b));
    for (int alternate=0; alternate<2; alternate++) {
        memset(out, 0xcc, sizeof(out));
        p8_copy_rows(out,10,a,6,b,8,4,4,alternate);
        for (int y=0;y<4;y++) for (int x=0;x<10;x++)
            assert(out[y*10+x] == (x>=4 ? 0xcc : alternate && !(y&1) ? 0xaa : 0xbb));
    }
    for (size_t i=0;i<sizeof(a);i++) assert(a[i]==0xaa);
    for (size_t i=0;i<sizeof(b);i++) assert(b[i]==0xbb);
    assert(p8_pair_identity(1,10,11,2,2,52,52,100,100,101,500,500));
    assert(!p8_pair_identity(0,10,11,2,2,52,52,100,100,101,500,500));
    assert(!p8_pair_identity(1,10,12,2,2,52,52,100,100,101,500,500));
    assert(!p8_pair_identity(1,10,11,2,3,52,52,100,100,101,500,500));
    assert(!p8_pair_identity(1,10,11,2,2,52,53,100,100,101,500,500));
    assert(!p8_pair_identity(1,10,11,2,2,52,52,100,102,103,500,500));
    assert(!p8_pair_identity(1,10,11,2,2,52,52,100,100,103,500,500));
    assert(!p8_pair_identity(1,10,11,2,2,52,52,100,100,101,500,501));
    assert(!p8_pair_identity(1,10,11,2,2,52,52,100,100,101,INT64_MIN,INT64_MIN));
    printf("%d %d\n", p8_pair_mode(0), p8_pair_mode(1));
    return 0;
}
''')
    subprocess.run(["clang","-std=c11","-Wall","-Wextra","-Werror",str(p),"-o",str(exe)],check=True)
    for mode,n in ((None,0),("",0),("invalid",0),("luma",1),("nv12",2)):
        env = os.environ.copy()
        env.pop("TVHPLAYER_EXPERIMENT_P8_PAIR",None)
        if mode is not None:
            env["TVHPLAYER_EXPERIMENT_P8_PAIR"]=mode
        assert subprocess.check_output([str(exe)],env=env,text=True)==f"0 {n}\n"
print("P8 pure row-copy and pair guards passed; native allocation, attachments and UV layout require physical validation")
