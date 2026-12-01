#!/usr/bin/env python3
"""Check exact P6 selector and native-verification source anchors."""
from pathlib import Path
import os, subprocess, sys, tempfile
s = (Path(sys.argv[1]) / "libavcodec/videotoolbox.c").read_text()
a = s.index("static int p6_vt_backend(int is_h264)")
b = s.index("\n}", a) + 2
selector = s[a:b]
assert s.count("kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder,\n                             kCFBooleanFalse") == 1
assert s.count("kVTDecompressionPropertyKey_UsingHardwareAcceleratedVideoDecoder,") == 1
assert s.count("int verified = using_hw == (p6_backend == 2);") == 1
assert s.count("if (!verified) {\n                videotoolbox_stop(avctx);\n                return AVERROR(ENOSYS);") == 1
with tempfile.TemporaryDirectory() as t:
    src = Path(t) / "selector.c"
    exe = Path(t) / "selector"
    src.write_text("#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n" + selector +
                   '\nint main(void) { printf("%d %d\\n", p6_vt_backend(0), p6_vt_backend(1)); return 0; }\n')
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(src), "-o", str(exe)], check=True)
    for value, expected in ((None,0), ("",0), ("invalid",0), ("software",1), ("hardware",2)):
        env = os.environ.copy()
        env.pop("TVHPLAYER_EXPERIMENT_P6_VT_BACKEND", None)
        if value is not None:
            env["TVHPLAYER_EXPERIMENT_P6_VT_BACKEND"] = value
        assert subprocess.check_output([str(exe)], env=env, text=True) == f"0 {expected}\n"
print("P6 selector and verification anchors passed (Apple backend availability requires physical test)")
