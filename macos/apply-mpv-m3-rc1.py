from pathlib import Path
import subprocess, sys, shutil
src = Path(sys.argv[1])
assert subprocess.check_output(["git","-C",str(src),"rev-parse","HEAD"],text=True).strip() == "b0841e8c4d156b8403dc1876c4cbd9011eb583f3"
p = src / "video/decode/vd_lavc.c"
s = p.read_text()
anchor = '#include "options/m_option.h"'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + '\n#include "mpv-m3-sps.h"')
old = "    ctx->wait_for_keyframe = ctx->use_hwdec ? HWDEC_WAIT_KEYFRAME_COUNT : 0;"
assert s.count(old) == 2
new = """    bool vt_h264 = ctx->avctx && ctx->use_hwdec &&
        ctx->avctx->codec_id == AV_CODEC_ID_H264 &&
        ctx->hwdec.pix_fmt == AV_PIX_FMT_VIDEOTOOLBOX;
    bool bypass = vt_h264 && ctx->avctx->extradata_size > 0 &&
        m3_non_mbaff_sps(ctx->avctx->extradata, ctx->avctx->extradata_size);
    ctx->wait_for_keyframe = ctx->use_hwdec && !bypass
        ? HWDEC_WAIT_KEYFRAME_COUNT : 0;
    if (vt_h264)
        MP_VERBOSE(vd, "MPV_M3_RC1: SPS gate=%s extradata=%d\\n",
                   bypass ? "bypass" : "keep", ctx->avctx->extradata_size);"""
s = s.replace(old,new,1)
assert s.count(old) == 1
shutil.copyfile(Path(__file__).with_name("mpv-m3-sps.h"), p.with_name("mpv-m3-sps.h"))
p.write_text(s)
