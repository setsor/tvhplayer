#!/usr/bin/env python3
"""Apply the opt-in M4-B observer after M3 and M4-A on the pinned MPV source."""
from pathlib import Path
import shutil
import subprocess
import sys

src = Path(sys.argv[1])
pin = "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
head = subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip()
assert head == pin, head
path = src / "video/decode/vd_lavc.c"
source = path.read_text()
assert source.count("MPV_M3_RC1: SPS gate=") == 1
assert source.count("MPV_M4_A: cleared residual keyframe gate=") == 1
assert "MPV_M4_B:" not in source
changes = [
  [
    "#include \"mpv-m3-sps.h\"",
    "#include \"mpv-m3-sps.h\"\n#include \"mpv-m4b-access.h\""
  ],
  [
    "    int wait_for_keyframe; // max number of frames to wait for keyframe after reset",
    "    int wait_for_keyframe; // max number of frames to wait for keyframe after reset\n    struct m4b_state m4b_access;\n    unsigned m4b_remaining;\n    bool m4b_length_prefixed;"
  ],
  [
    "static void force_fallback(struct mp_filter *vd)\n{",
    "/* Diagnostic only: observe bounded packet prefixes without changing decoding. */\n#define M4B_TRACE_ATTEMPTS 128\n\nstatic void m4b_seed_observer(vd_ffmpeg_ctx *ctx, const uint8_t *p, size_t n)\n{\n    memset(&ctx->m4b_access, 0, sizeof(ctx->m4b_access));\n    ctx->m4b_length_prefixed = p && n && p[0] == 1;\n    if (p && n && !ctx->m4b_length_prefixed)\n        (void)m4b_inspect(&ctx->m4b_access, p, n);\n}\n\nstatic void m4b_reset_observer(struct mp_filter *vd)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    ctx->m4b_remaining = 0;\n    const char *enable = getenv(\"TVHPLAYER_DEBUG_M4B\");\n    if (!enable || strcmp(enable, \"1\") || !ctx->avctx ||\n        ctx->avctx->codec_id != AV_CODEC_ID_H264)\n        return;\n\n    AVCodecContext *avctx = ctx->avctx;\n    m4b_seed_observer(ctx, avctx->extradata,\n                      avctx->extradata_size > 0 ? avctx->extradata_size : 0);\n    ctx->m4b_remaining = M4B_TRACE_ATTEMPTS;\n    MP_VERBOSE(vd, \"MPV_M4_B: reset observer hw=%d extra=%d length_prefixed=%d\\n\",\n               ctx->use_hwdec, avctx->extradata_size, ctx->m4b_length_prefixed);\n}\n\nstatic void m4b_observe_packet(struct mp_filter *vd, struct demux_packet *pkt)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    if (!ctx->m4b_remaining || !pkt)\n        return;\n\n    unsigned attempt = M4B_TRACE_ATTEMPTS + 1 - ctx->m4b_remaining--;\n    struct m4b_result r = {\n        .pps = -1, .sps = -1, .picture = -1, .frame_num = -1,\n        .recovery = -1, .exact = -1, .broken = -1,\n    };\n    bool usable = !pkt->is_cached && !pkt->is_wrapped_avframe;\n    bool corrupt = usable && pkt->avpacket &&\n                   (pkt->avpacket->flags & AV_PKT_FLAG_CORRUPT);\n\n    if (usable && !corrupt && pkt->avpacket) {\n        size_t extra_size = 0;\n        const uint8_t *extra = av_packet_get_side_data(\n            pkt->avpacket, AV_PKT_DATA_NEW_EXTRADATA, &extra_size);\n        if (extra)\n            m4b_seed_observer(ctx, extra, extra_size);\n    }\n    if (usable && !corrupt && !ctx->m4b_length_prefixed) {\n        r = m4b_inspect(&ctx->m4b_access, pkt->buffer, pkt->len);\n    } else if (corrupt || !usable) {\n        memset(&ctx->m4b_access, 0, sizeof(ctx->m4b_access));\n    }\n\n    MP_VERBOSE(vd, \"MPV_M4_B: attempt=%u gate=%d hw=%d key=%d class=%s \"\n               \"linked=%d picture=%d mbaff=%d frame_only=%d pps=%d sps=%d \"\n               \"vcl=%u recovery=%d exact=%d broken=%d corrupt=%d\\n\",\n               attempt, ctx->wait_for_keyframe, ctx->use_hwdec,\n               pkt->keyframe, m4b_name(r.kind), r.linked, r.picture, r.mbaff,\n               r.frame_only, r.pps, r.sps, r.vcl, r.recovery, r.exact,\n               r.broken, corrupt);\n}\n\nstatic void force_fallback(struct mp_filter *vd)\n{"
  ],
  [
    "        avcodec_flush_buffers(ctx->avctx);\n    }\n\n    return;\n\nerror:",
    "        avcodec_flush_buffers(ctx->avctx);\n    }\n\n    m4b_reset_observer(vd);\n    return;\n\nerror:"
  ],
  [
    "    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;",
    "    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;\n    m4b_reset_observer(vd);"
  ],
  [
    "    prepare_decoding(vd);\n\n    if (ctx->wait_for_keyframe > 0 && pkt) {",
    "    prepare_decoding(vd);\n    m4b_observe_packet(vd, pkt);\n\n    if (ctx->wait_for_keyframe > 0 && pkt) {"
  ]
]
for old, new in changes:
    assert source.count(old) == 1, f"Unexpected MPV layout: {old}"
    source = source.replace(old, new)
# The existing gate block and fallback correction must still be present.
assert source.count("if (ctx->wait_for_keyframe > 0 && pkt)") == 1
assert source.count("MPV_M4_A: cleared residual keyframe gate=") == 1
assert source.count("MPV_M3_RC1: SPS gate=") == 1
shutil.copyfile(Path(__file__).with_name("mpv-m4b-access.h"), path.with_name("mpv-m4b-access.h"))
path.write_text(source)
print("M4-B observer applied; decoding policy unchanged")
