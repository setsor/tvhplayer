#!/usr/bin/env python3
"""Verify trace coverage and compile the actual opt-in logging guard."""
from pathlib import Path
import os, subprocess, sys, tempfile
s = (Path(sys.argv[1]) / "libavcodec/videotoolbox.c").read_text()
a = s.index("static int p4_rca4_enabled(void)")
b = s.index("} while (0)", a) + len("} while (0)")
guard = s[a:b]
for op in ("create", "decode", "wait", "invalidate", "release_session",
           "release_format", "sample_create", "sample_release"):
    for phase in ("begin", "end"):
        assert s.count(f"op={op} phase={phase}") == 1, (op, phase)
for marker in ("callback ctx=", "callback_retained ctx=", "transfer phase=begin",
               "transfer phase=end", "postproc phase=attached", "field phase=begin",
               "field phase=returned", "accepted_first_field_no_image",
               "dpb phase="):
    assert s.count(marker) == 1, marker
assert s.count("ref phase=") == 2  # separate short- and long-reference records
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "trace.c"
    exe = Path(tmp) / "trace"
    src.write_text(
        '#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <stdint.h>\n#include <inttypes.h>\n'
        'static int64_t av_gettime_relative(void) { return 7; }\n'
        '#define av_log(ctx, level, ...) printf(__VA_ARGS__)\n'
        + guard + '\nint main(void) { int n=0; P4_RCA4_LOG(NULL, "n=%d", ++n); printf("evaluated=%d\\n", n); return 0; }\n')
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(src), "-o", str(exe)], check=True)
    for value in (None, "0", "invalid", "1"):
        env = os.environ.copy()
        env.pop("TVHPLAYER_DEBUG_P4_RCA4", None)
        if value is not None:
            env["TVHPLAYER_DEBUG_P4_RCA4"] = value
        result = subprocess.check_output([str(exe)], env=env, text=True)
        assert result == ("VT_P4_RCA4: ts_us=7 n=1\nevaluated=1\n" if value == "1"
                          else "evaluated=0\n"), (value, result)
print("P4 RCA4 trace anchors and opt-in guard passed (native decoder not exercised)")
