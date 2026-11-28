from pathlib import Path
import subprocess
import sys

src = Path(sys.argv[1])
expected = "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
assert subprocess.check_output(["git", "-C", str(src), "rev-parse", "HEAD"], text=True).strip() == expected
p = src / "video/decode/vd_lavc.c"
s = p.read_text()
old = "    if (lavc_codec->id == AV_CODEC_ID_H264 && c->first_packet) {"
new = "    const bool skip_vt_h264_probe = lavc_codec->id == AV_CODEC_ID_H264 &&\n        c->first_packet && ctx->use_hwdec &&\n        ctx->hwdec.pix_fmt == AV_PIX_FMT_VIDEOTOOLBOX;\n    if (skip_vt_h264_probe)\n        MP_VERBOSE(vd, \"MPV_M1_RC1: skipping H264 VideoToolbox first-packet probe\\n\");\n    if (lavc_codec->id == AV_CODEC_ID_H264 && c->first_packet &&\n        !skip_vt_h264_probe) {"
assert s.count(old) == 1, "Unexpected MPV H264 probe block"
p.write_text(s.replace(old, new, 1))
print("MPV M1-RC1 applied: skip H264 VideoToolbox first-packet probe and associated flush")
