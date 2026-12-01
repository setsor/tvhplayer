#!/usr/bin/env python3
"""Compile exact P6B selector and admission policy; no native decoder exercised."""
from pathlib import Path
import os, subprocess, sys, tempfile
s = (Path(sys.argv[1]) / "libavcodec/videotoolbox.c").read_text()
a = s.index("static int p6_vt_backend(int is_h264)")
b = s.index("\n}", a) + 2
selector = s[a:b]
a = s.index("static int p6b_accept(")
b = s.index("\n}", a) + 2
accept = s[a:b]
assert s.count("CFDictionaryGetValue(decoder_spec,") == 1
assert s.count("!CFDictionaryContainsKey(decoder_spec,") == 1
assert s.count("if (!accepted) {\n                videotoolbox_stop(avctx);") == 1
assert s.index("int spec_no_hw = 0;") < s.index("status = VTDecompressionSessionCreate(NULL,")
with tempfile.TemporaryDirectory() as t:
    src = Path(t) / "policy.c"
    exe = Path(t) / "policy"
    src.write_text(
        '#include <assert.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n'
        '#define kVTPropertyNotSupportedErr (-12900)\n' + selector + '\n' + accept +
        '\nint main(void) {'
        ' assert(p6b_accept(1,1,0,0,1));'
        ' assert(p6b_accept(2,0,0,1,1));'
        ' assert(p6b_accept(3,1,0,0,1));'
        ' assert(p6b_accept(3,1,-12900,-1,0));'
        ' assert(!p6b_accept(1,1,-12900,-1,0));'
        ' assert(!p6b_accept(2,1,-12900,-1,0));'
        ' assert(!p6b_accept(3,0,-12900,-1,0));'
        ' assert(!p6b_accept(3,1,-12900,-1,1));'
        ' assert(!p6b_accept(3,1,-12903,-1,0));'
        ' assert(!p6b_accept(3,1,0,1,1));'
        ' assert(!p6b_accept(3,1,0,-1,0));'
        ' assert(!p6b_accept(3,0,0,0,1));'
        ' assert(!p6b_accept(0,1,-12900,-1,0));'
        ' printf("%d %d\\n", p6_vt_backend(0), p6_vt_backend(1)); return 0; }\n')
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(src), "-o", str(exe)], check=True)
    for value, expected in ((None,0), ("",0), ("invalid",0), ("software",1),
                            ("hardware",2), ("software-spec",3)):
        env = os.environ.copy()
        env.pop("TVHPLAYER_EXPERIMENT_P6_VT_BACKEND", None)
        if value is not None:
            env["TVHPLAYER_EXPERIMENT_P6_VT_BACKEND"] = value
        assert subprocess.check_output([str(exe)], env=env, text=True) == f"0 {expected}\n"
print("P6B admission policy passed (Apple software decoder remains physically unverified)")
