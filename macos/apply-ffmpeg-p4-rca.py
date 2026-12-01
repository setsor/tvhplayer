#!/usr/bin/env python3
"""Diagnostic isolation of P4-RC1; apply after P5. No recovery fix."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("P4 RCA anchor mismatch: " + old)
        s = s.replace(old, new, 1)
    replace("static void videotoolbox_decoder_callback(",
"""/* P4 RCA: default and unknown values retain original policy. */
static int videotoolbox_p4_mode(void)
{
    const char *mode = getenv("TVHPLAYER_EXPERIMENT_P4_MODE");
    if (mode && !strcmp(mode, "baseline"))
        return 0;
    if (mode && !strcmp(mode, "tolerance"))
        return 1;
    return 2;
}

static void videotoolbox_decoder_callback(""")
    replace("vtctx->h264_field_picture &&\n        status == noErr",
            "videotoolbox_p4_mode() != 0 && vtctx->h264_field_picture &&\n        status == noErr")
    replace("    if (!vtctx->p3_restart_done &&\n        vtctx->p3_recovery_pending &&",
            "    if (videotoolbox_p4_mode() == 2 && !vtctx->p3_restart_done &&\n        vtctx->p3_recovery_pending &&")
    replace("    if (ret == 0 &&\n        !vtctx->p3_restart_done &&",
            "    if (videotoolbox_p4_mode() == 2 && ret == 0 &&\n        !vtctx->p3_restart_done &&")
    replace("    ret = ff_videotoolbox_common_end_frame(avctx, frame);\n\n    if (videotoolbox_p4_mode()",
"""    ret = ff_videotoolbox_common_end_frame(avctx, frame);

    if (getenv("TVHPLAYER_DEBUG_P4_RCA"))
        av_log(avctx, AV_LOG_VERBOSE,
               "VT_P4_RCA: mode=%d frame_num=%d pts=%"PRId64" field=%d first=%d ret=%d image=%d drop=%d reconfig=%d pending=%d done=%d\\n",
               videotoolbox_p4_mode(), h->cur_pic_ptr->frame_num,
               frame->pts, !!FIELD_PICTURE(h), !!h->first_field, ret,
               !!vtctx->frame, !!vtctx->dropped_without_error,
               !!vtctx->reconfig_needed, !!vtctx->p3_recovery_pending,
               !!vtctx->p3_restart_done);

    if (videotoolbox_p4_mode()""")
    # Avoid relying on transitive inttypes includes.
    replace("#include <Availability.h>", "#include <inttypes.h>\n#include <Availability.h>")
    return s

if __name__ == "__main__":
    p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
    p.write_text(transform(p.read_text()))
    print("P4 RCA applied; modes baseline/tolerance/original, default original")
