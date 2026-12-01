#!/usr/bin/env python3
"""Compile exact P7 pure selectors/digest formatter; assert native hook coverage."""
from pathlib import Path
import os, subprocess, sys, tempfile
s = (Path(sys.argv[1]) / "libavcodec/videotoolbox.c").read_text()
a = s.index("static int p7_field_mode(int is_h264)")
b = s.index("/* Hash only the active", a)
pure = s[a:b]
for stage in ("callback", "incoming", "previous", "postproc"):
    assert s.count(f'"{stage}",') >= 1, stage
assert s.count("p7_hash_pixel(") == 5
assert s.count("CVPixelBufferLockBaseAddress(pixel, kCVPixelBufferLock_ReadOnly)") == 1
assert s.count("CVPixelBufferUnlockBaseAddress(pixel, kCVPixelBufferLock_ReadOnly)") == 1
assert s.count("p7_configure_field_mode(avctx, videotoolbox->session)") == 1
assert s.count("VTSessionSetProperty(session, kVTDecompressionPropertyKey_FieldMode,") == 1
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "policy.c"
    exe = Path(d) / "policy"
    p.write_text("#include <stdint.h>\n#include <stdlib.h>\n#include <string.h>\n#include <stdio.h>\n" + pure +
                 '\nint main(void) { uint8_t bytes[32]; char hex[65]; for (int i=0;i<32;i++) bytes[i]=i; p7_hex_digest(bytes,hex); printf("%d %d %d %d %s\\n",p7_field_mode(0),p7_field_mode(1),p7_hash_enabled(0),p7_hash_enabled(1),hex); return 0; }\n')
    subprocess.run(["clang","-std=c11","-Wall","-Wextra","-Werror",str(p),"-o",str(exe)],check=True)
    for mode, expected in ((None,0),("",0),("invalid",0),("inspect",1),("both",2)):
        for trace, enabled in ((None,0),("0",0),("invalid",0),("1",1)):
            env = os.environ.copy()
            for key, value in (("TVHPLAYER_EXPERIMENT_P7_FIELD_MODE",mode),("TVHPLAYER_DEBUG_P7_FIELDS",trace)):
                env.pop(key,None)
                if value is not None:
                    env[key] = value
            out = subprocess.check_output([str(exe)],env=env,text=True).strip()
            assert out == f"0 {expected} 0 {enabled} {bytes(range(32)).hex()}",out
print("P7 selector, hex formatter and source anchors passed; physical native calls untested")
