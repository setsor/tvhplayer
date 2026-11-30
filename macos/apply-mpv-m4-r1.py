#!/usr/bin/env python3
"""Apply opt-in M4-R1 after the exact M4-C1 edits."""
from pathlib import Path
import shutil
import subprocess
import sys
src = Path(sys.argv[1])
assert subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip() == "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
path = src / "video/decode/vd_lavc.c"
source = path.read_text()
for marker in ("MPV_M3_RC1:", "MPV_M4_A:", "MPV_M4_B: attempt=", "MPV_M4_C1: initial intra candidate admitted"):
    assert marker in source, marker
assert "MPV_M4_R1:" not in source
changes = [
  [
    "#include \"mpv-m4c1-gate.h\"",
    "#include \"mpv-m4c1-gate.h\"\n#include \"mpv-m4r1-guard.h\"\n#include \"osdep/timer.h\"\n#include \"common/common.h\"\n#include <math.h>"
  ],
  [
    "    bool m4c1_armed;",
    "    bool m4c1_armed;\n    struct m4r1_gate m4r1;"
  ],
  [
    "static void force_fallback(struct mp_filter *vd)\n{",
    "/* Only the original M3 initial bypass is under trial. Other paths,\n * including M4-C1, reset, seek and normal fallback, keep their behavior. */\nstatic void m4r1_arm_initial(struct mp_filter *vd)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    const char *enable = getenv(\"TVHPLAYER_EXPERIMENT_M4R1\");\n    if (!enable || strcmp(enable, \"1\"))\n        return;\n    AVCodecContext *avctx = ctx->avctx;\n    bool arm = avctx && ctx->use_hwdec && ctx->hwdec.copying &&\n        ctx->hwdec.pix_fmt == AV_PIX_FMT_VIDEOTOOLBOX &&\n        avctx->codec_id == AV_CODEC_ID_H264 && !ctx->wait_for_keyframe &&\n        avctx->extradata && avctx->extradata_size > 0 &&\n        avctx->extradata[0] != 1 &&\n        m3_non_mbaff_sps(avctx->extradata, avctx->extradata_size);\n    ctx->m4r1 = (struct m4r1_gate){.active = arm};\n    MP_VERBOSE(vd, \"MPV_M4_R1: initial access guard armed=%d\\n\", arm);\n}\n\nstatic enum m4r1_action m4r1_inspect_packet(struct mp_filter *vd,\n                                           struct demux_packet *pkt)\n{\n    vd_ffmpeg_ctx *ctx = vd->priv;\n    if (!ctx->m4r1.active)\n        return M4R1_PASS;\n\n    bool incompatible = !pkt || !ctx->avctx || !ctx->use_hwdec ||\n        ctx->num_requeue_packets || ctx->framedrop_flags ||\n        (pkt && (pkt->back_restart || pkt->back_preroll || pkt->segmented ||\n                 pkt->is_cached || pkt->is_wrapped_avframe || !pkt->avpacket));\n    enum m4r1_access access = M4R1_NONE;\n    size_t bytes = 0;\n    bool valid_dts = false;\n    double dts = 0;\n    if (!incompatible) {\n        bytes = pkt->len;\n        dts = pkt->dts;\n        valid_dts = isfinite(dts) && dts != MP_NOPTS_VALUE;\n        size_t extra_size = 0;\n        if (av_packet_get_side_data(pkt->avpacket, AV_PKT_DATA_NEW_EXTRADATA,\n                                    &extra_size))\n            incompatible = true;\n        if (!incompatible && !(pkt->avpacket->flags & AV_PKT_FLAG_CORRUPT))\n        {\n            const char *r2s = getenv(\"TVHPLAYER_EXPERIMENT_M4R2S\");\n            bool tolerated = false;\n            access = m4r1_access_policy(pkt->buffer, pkt->len, pkt->keyframe,\n                                         r2s && !strcmp(r2s, \"1\"), &tolerated);\n            if (tolerated)\n                MP_VERBOSE(vd, \"MPV_M4_R2_S: tolerated final auxiliary SEI after recovery0\\n\");\n        }\n    }\n\n    enum m4r1_action action = m4r1_step(&ctx->m4r1, access, incompatible,\n                                       mp_time_ns(), valid_dts, dts, bytes);\n    if (action == M4R1_ADMIT) {\n        MP_VERBOSE(vd, \"MPV_M4_R1: admitted %s after %u drops pts=%.6f\\n\",\n                   access == M4R1_IDR ? \"idr\" : \"recovery0\",\n                   ctx->m4r1.dropped, pkt->pts);\n    } else if (action == M4R1_DROP) {\n        MP_DBG(vd, \"MPV_M4_R1: waiting for initial access (dropping packet) count=%u\\n\",\n               ctx->m4r1.dropped);\n    } else if (action == M4R1_SOFTWARE) {\n        MP_VERBOSE(vd, \"MPV_M4_R1: initial access unavailable; software fallback after %u drops\\n\",\n                   ctx->m4r1.dropped);\n    }\n    return action;\n}\n\nstatic void force_fallback(struct mp_filter *vd)\n{"
  ],
  [
    "    ctx->m4c1_armed = false;\n    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;",
    "    ctx->m4c1_armed = false;\n    if (ctx->m4r1.active)\n        MP_VERBOSE(vd, \"MPV_M4_R1: initial access guard disarmed by reset\\n\");\n    ctx->m4r1 = (struct m4r1_gate){0};\n    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;"
  ],
  [
    "    m4b_observe_packet(vd, pkt);\n    m4c1_try_candidate(vd, pkt);",
    "    m4b_observe_packet(vd, pkt);\n    enum m4r1_action r1 = m4r1_inspect_packet(vd, pkt);\n    if (r1 == M4R1_DROP)\n        return 0;\n    if (r1 == M4R1_SOFTWARE) {\n        // The guard has not submitted any packet to this decoder.\n        // Preserve the triggering packet via lavc_process's EAGAIN unread path.\n        // Do not enter another hardware method with missing references.\n        bool old_force_swdec = ctx->force_swdec;\n        ctx->force_swdec = true;\n        force_fallback(vd);\n        ctx->force_swdec = old_force_swdec;\n        return AVERROR(EAGAIN);\n    }\n    m4c1_try_candidate(vd, pkt);"
  ],
  [
    "    m4c1_arm_initial(vd);\n\n    if (!ctx->avctx) {",
    "    m4c1_arm_initial(vd);\n    m4r1_arm_initial(vd);\n\n    if (!ctx->avctx) {"
  ]
]
for old, new in changes:
    assert source.count(old) == 1, f"Unexpected MPV layout: {old}"
    source = source.replace(old, new)
assert source.count("m4r1_arm_initial(vd);") == 1
assert source.count("if (ctx->wait_for_keyframe > 0 && pkt)") == 1
shutil.copyfile(Path(__file__).with_name("mpv-m4r1-guard.h"), path.with_name("mpv-m4r1-guard.h"))
path.write_text(source)
print("M4-R1 applied: disabled unless TVHPLAYER_EXPERIMENT_M4R1=1")
