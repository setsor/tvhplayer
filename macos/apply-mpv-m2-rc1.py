from pathlib import Path
import subprocess
import sys

src = Path(sys.argv[1])
expected = "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
assert subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip() == expected
p = src / "video/decode/vd_lavc.c"
s = p.read_text()
old = "    // Wait for the first keyframe after reinit to ensure the decoder state is\n    // valid and to avoid decoding errors that could cause hwdec to fail and\n    // fall back immediately after a reinit.\n    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;"
new = "    // Wait for the first keyframe after reinit to ensure the decoder state is\n    // valid and to avoid decoding errors that could cause hwdec to fail and\n    // fall back immediately after a reinit.\n    // M2-RC1: isolate the initial packet gate for H264 VideoToolbox.\n    const bool vt_h264 = ctx->avctx &&\n        ctx->avctx->codec_id == AV_CODEC_ID_H264 && ctx->use_hwdec &&\n        ctx->hwdec.pix_fmt == AV_PIX_FMT_VIDEOTOOLBOX;\n    ctx->wait_for_keyframe = ctx->use_hwdec && !vt_h264\n        ? HWDEC_WAIT_KEYFRAME_COUNT : 0;\n    if (vt_h264)\n        MP_VERBOSE(vd, \"MPV_M2_RC1: bypass initial H264 VT keyframe gate\\n\");"
assert s.count(old) == 1, "Unexpected MPV initial keyframe gate"
assert s.count("ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;") == 2
s = s.replace(old, new, 1)
assert s.count("ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;") == 1
assert "MPV_M1_RC1" not in s
p.write_text(s)
print("MPV M2-RC1 applied: initial H264 VideoToolbox gate bypass; reset gate unchanged")
