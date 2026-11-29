#!/usr/bin/env python3
"""M4-C1 opt-in initial candidate admission after M4-B on exact MPV."""
from pathlib import Path
import shutil
import subprocess
import sys
src = Path(sys.argv[1])
head = subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip()
assert head == "b0841e8c4d156b8403dc1876c4cbd9011eb583f3", head
path = src / "video/decode/vd_lavc.c"
source = path.read_text()
for marker in ("MPV_M3_RC1:", "MPV_M4_A:", "MPV_M4_B: attempt="):
    assert marker in source, marker
assert "MPV_M4_C1:" not in source
changes = [
  [
    "#include \"mpv-m4b-access.h\"",
    "#include \"mpv-m4b-access.h\"\n#include \"mpv-m4c1-gate.h\""
  ],
  [
    "    bool m4b_length_prefixed;",
    "    bool m4b_length_prefixed;\n    bool m4c1_armed;"
  ],
  [
    "static void force_fallback(struct mp_filter *vd)\n{",
    "/* First decoder creation only. Never re-arm on reinit, seek or fallback. */\nstatic void m4c1_arm_initial(struct mp_filter *vd)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    const char *enable = getenv(\"TVHPLAYER_EXPERIMENT_M4C1\");\n    if (!enable || strcmp(enable, \"1\"))\n        return;\n    AVCodecContext *avctx = ctx->avctx;\n    ctx->m4c1_armed = avctx && ctx->use_hwdec && ctx->hwdec.copying &&\n        ctx->hwdec.pix_fmt == AV_PIX_FMT_VIDEOTOOLBOX &&\n        avctx->codec_id == AV_CODEC_ID_H264 &&\n        avctx->extradata && avctx->extradata_size > 0 &&\n        avctx->extradata[0] != 1 && ctx->wait_for_keyframe > 0;\n    MP_VERBOSE(vd, \"MPV_M4_C1: initial candidate trial armed=%d gate=%d\\n\",\n               ctx->m4c1_armed, ctx->wait_for_keyframe);\n}\n\nstatic void m4c1_try_candidate(struct mp_filter *vd, struct demux_packet *pkt)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    if (!ctx->m4c1_armed)\n        return;\n    if (!pkt || !ctx->use_hwdec || ctx->wait_for_keyframe <= 0 ||\n        pkt->keyframe || pkt->back_restart || pkt->back_preroll ||\n        pkt->segmented || ctx->framedrop_flags || ctx->num_requeue_packets ||\n        ctx->avctx->skip_frame == AVDISCARD_ALL) {\n        ctx->m4c1_armed = false;\n        return;\n    }\n    if (pkt->is_cached || pkt->is_wrapped_avframe || !pkt->avpacket ||\n        (pkt->avpacket->flags & AV_PKT_FLAG_CORRUPT))\n        return;\n    size_t extra_size = 0;\n    if (av_packet_get_side_data(pkt->avpacket, AV_PKT_DATA_NEW_EXTRADATA,\n                                &extra_size)) {\n        ctx->m4c1_armed = false;\n        return;\n    }\n    if (m4c1_candidate(pkt->buffer, pkt->len)) {\n        MP_VERBOSE(vd, \"MPV_M4_C1: initial intra candidate admitted gate=%d pts=%.6f bytes=%zu\\n\",\n                   ctx->wait_for_keyframe, pkt->pts, pkt->len);\n        ctx->m4c1_armed = false;\n        ctx->wait_for_keyframe = 0;\n    }\n}\n\nstatic void force_fallback(struct mp_filter *vd)\n{"
  ],
  [
    "    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;\n    m4b_reset_observer(vd);",
    "    if (ctx->m4c1_armed)\n        MP_VERBOSE(vd, \"MPV_M4_C1: candidate trial disarmed by decoder reset\\n\");\n    ctx->m4c1_armed = false;\n    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;\n    m4b_reset_observer(vd);"
  ],
  [
    "    m4b_observe_packet(vd, pkt);\n\n    if (ctx->wait_for_keyframe > 0 && pkt) {",
    "    m4b_observe_packet(vd, pkt);\n    m4c1_try_candidate(vd, pkt);\n\n    if (ctx->wait_for_keyframe > 0 && pkt) {"
  ],
  [
    "    reinit(vd);\n\n    if (!ctx->avctx) {",
    "    reinit(vd);\n    m4c1_arm_initial(vd);\n\n    if (!ctx->avctx) {"
  ]
]
for old, new in changes:
    assert source.count(old) == 1, f"Unexpected MPV layout: {old}"
    source = source.replace(old, new)
assert source.count("if (ctx->wait_for_keyframe > 0 && pkt)") == 1
assert source.count("m4c1_arm_initial(vd);") == 1
shutil.copyfile(Path(__file__).with_name("mpv-m4c1-gate.h"), path.with_name("mpv-m4c1-gate.h"))
path.write_text(source)
print("M4-C1 applied: disabled unless TVHPLAYER_EXPERIMENT_M4C1=1")
