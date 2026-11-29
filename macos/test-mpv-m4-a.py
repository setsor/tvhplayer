#!/usr/bin/env python3
"""Regression harness for the actual pinned MPV fallback and gate code.

This is a mocked decoder lifecycle, not a hardware decoding or picture test.
Compile both the unmodified upstream functions (negative control) and the
patched functions. Extract the functions from source rather than copying
a second implementation of the policy.
"""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

PIN = "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
PATH = "video/decode/vd_lavc.c"


def extract_function(source, name):
    pattern = rf"^static void {name}\(struct mp_filter \*vd\)\n\{{.*?^\}}"
    matches = re.findall(pattern, source, re.M | re.S)
    assert len(matches) == 1, name
    return matches[0]


def extract_gate(source):
    matches = re.findall(
        r"^    if \(ctx->wait_for_keyframe > 0 && pkt\) \{.*?^    \}",
        source, re.M | re.S,
    )
    assert len(matches) == 1, "send_packet gate"
    return matches[0]


PRELUDE = r"""
#include <stdbool.h>
#include <stdio.h>
#define HWDEC_WAIT_KEYFRAME_COUNT 96
#define MSGL_WARN 1
#define MSGL_V 2
#define mp_msg(log, lev, ...) ((void)(lev))
#define MP_VERBOSE(vd, ...) ((void)(vd))
#define MP_DBG(vd, ...) ((void)(vd))

typedef struct {
    bool use_hwdec, flushing, hwdec_request_reinit, hwdec_notified, intra_only;
    int wait_for_keyframe;
    void *avctx;
} vd_ffmpeg_ctx;
struct mp_filter { void *priv; };
struct demux_packet { bool keyframe; };
static bool next_hwdec;
static int codec_token;
static bool avcodec_is_open(void *avctx) { return avctx != NULL; }
static void avcodec_flush_buffers(void *avctx) { (void)avctx; }
"""

MOCKS = r"""
/* Model the relevant ordering of upstream uninit_avctx()/flush_all():
 * reset while use_hwdec still describes the OLD decoder, then clear it. */
static void uninit_avctx(struct mp_filter *vd)
{
    vd_ffmpeg_ctx *ctx = vd->priv;
    reset_avctx(vd);
    ctx->avctx = NULL;
    ctx->use_hwdec = false;
}
static void select_and_set_hwdec(struct mp_filter *vd)
{
    vd_ffmpeg_ctx *ctx = vd->priv;
    ctx->use_hwdec = next_hwdec;
}
static void init_avctx(struct mp_filter *vd)
{
    vd_ffmpeg_ctx *ctx = vd->priv;
    ctx->avctx = &codec_token;
}
"""

TESTS = r"""
static int failures;
static void check(bool condition, const char *name)
{
    if (!condition) {
        fprintf(stderr, "FAIL %s\n", name);
        failures++;
    } else {
        printf("PASS %s\n", name);
    }
}

int main(void)
{
    vd_ffmpeg_ctx ctx = {0};
    struct mp_filter vd = { .priv = &ctx };
    struct demux_packet inter = { .keyframe = false };
    struct demux_packet key = { .keyframe = true };

    /* Exhausted, partial, and fully armed gates all rearm during teardown. */
    int counts[] = {0, 17, 96};
    for (unsigned i = 0; i < sizeof(counts)/sizeof(counts[0]); i++) {
        ctx = (vd_ffmpeg_ctx){
            .use_hwdec = true, .avctx = &codec_token,
            .wait_for_keyframe = counts[i]
        };
        next_hwdec = false;
        force_fallback(&vd);
        check(!ctx.use_hwdec && ctx.wait_for_keyframe == 0,
              "hw_to_sw gate cleared");
        check(gate_send(&vd, &inter) == 1,
              "hw_to_sw first non-key packet forwarded");
    }

    ctx = (vd_ffmpeg_ctx){ .use_hwdec = true, .avctx = &codec_token };
    next_hwdec = true;
    force_fallback(&vd);
    check(ctx.use_hwdec && ctx.wait_for_keyframe == 96,
          "hw_to_hw original gate retained");
    check(gate_send(&vd, &inter) == 0 && ctx.wait_for_keyframe == 95,
          "hw_to_hw non-key packet still gated");
    check(gate_send(&vd, &key) == 1 && ctx.wait_for_keyframe == 0,
          "hw_to_hw key packet releases gate");

    ctx = (vd_ffmpeg_ctx){ .use_hwdec = false, .avctx = &codec_token };
    next_hwdec = false;
    force_fallback(&vd);
    check(!ctx.use_hwdec && ctx.wait_for_keyframe == 0,
          "software gate remains clear");
    ctx.wait_for_keyframe = 17;
    reset_avctx(&vd);
    check(ctx.wait_for_keyframe == 0, "software reset");
    ctx.use_hwdec = true;
    reset_avctx(&vd);
    check(ctx.wait_for_keyframe == 96, "hardware reset");
    return failures ? 1 : 0;
}
"""


def build_and_run(source, directory, label):
    reset = extract_function(source, "reset_avctx")
    fallback = extract_function(source, "force_fallback")
    gate = extract_gate(source)
    code = (
        PRELUDE + "\n" + reset + "\n" + MOCKS + "\n" + fallback
        + "\nstatic int gate_send(struct mp_filter *vd, struct demux_packet *pkt)\n"
        + "{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n"
        + gate + "\n    return 1;\n}\n" + TESTS
    )
    cfile = directory / (label + ".c")
    exe = directory / label
    cfile.write_text(code)
    subprocess.run(
        [os.environ.get("CC", "clang"), "-std=c11", "-Wall", "-Wextra",
         "-Werror", "-fsanitize=address,undefined", str(cfile), "-o", str(exe)],
        check=True,
    )
    result = subprocess.run([str(exe)], text=True, capture_output=True)
    print(label, "exit", result.returncode, flush=True)
    print(result.stdout, end="", flush=True)
    print(result.stderr, end="", flush=True)
    return result


def main():
    src = Path(sys.argv[1])
    head = subprocess.check_output(
        ["git", "-C", str(src), "rev-parse", "HEAD"], text=True
    ).strip()
    assert head == PIN, head
    original = subprocess.check_output(
        ["git", "-C", str(src), "show", f"{PIN}:{PATH}"], text=True
    )
    patched = (src / PATH).read_text()
    assert "MPV_M3_RC1: SPS gate=" in patched
    assert "MPV_M4_A: cleared residual keyframe gate=" in patched
    assert extract_function(original, "reset_avctx") == extract_function(patched, "reset_avctx")
    assert extract_gate(original) == extract_gate(patched)
    with tempfile.TemporaryDirectory(prefix="mpv-m4-a-") as tmp:
        directory = Path(tmp)
        old = build_and_run(original, directory, "upstream_negative_control")
        assert old.returncode == 1, "negative control must fail normally"
        assert old.stderr.count("FAIL hw_to_sw gate cleared") == 3
        assert old.stderr.count("FAIL hw_to_sw first non-key packet forwarded") == 3
        assert "AddressSanitizer" not in old.stderr and "runtime error:" not in old.stderr
        new = build_and_run(patched, directory, "patched")
        assert new.returncode == 0 and "FAIL" not in new.stderr
        assert new.stdout.count("PASS ") == 12
        assert "AddressSanitizer" not in new.stderr and "runtime error:" not in new.stderr
    print("M4-A regression: negative control reproduced, all 12 patched checks passed")


if __name__ == "__main__":
    main()
