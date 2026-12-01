#!/usr/bin/env python3
"""Check exact source isolation and compile/run the actual mode selector."""
from pathlib import Path
import os, subprocess, sys, tempfile
p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
s = p.read_text()
start = s.index("static int videotoolbox_p4_mode(void)")
end = s.index("\nstatic void videotoolbox_decoder_callback(", start)
selector = s[start:end]
for anchor in (
    "videotoolbox_p4_mode() != 0 && vtctx->h264_field_picture",
    "videotoolbox_p4_mode() == 2 && !vtctx->p3_restart_done",
    "videotoolbox_p4_mode() == 2 && ret == 0",
    "VT_P4_RCA: mode=",
    "VT_P5: avcC PPS count=",
):
    assert s.count(anchor) == 1, anchor
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "mode.c"
    exe = Path(tmp) / "mode"
    src.write_text("#include <stdlib.h>\n#include <string.h>\n#include <stdio.h>\n" +
                   selector + "\nint main(void) { printf(\"%d\\n\", videotoolbox_p4_mode()); return 0; }\n")
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(src), "-o", str(exe)], check=True)
    for value, expected in [(None, "2"), ("baseline", "0"), ("tolerance", "1"),
                            ("original", "2"), ("", "2"), ("invalid", "2")]:
        env = os.environ.copy()
        env.pop("TVHPLAYER_EXPERIMENT_P4_MODE", None)
        if value is not None:
            env["TVHPLAYER_EXPERIMENT_P4_MODE"] = value
        assert subprocess.check_output([str(exe)], env=env, text=True).strip() == expected
print("P4 RCA selector and source anchors passed (not native decoding)")
