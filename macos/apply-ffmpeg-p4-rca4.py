#!/usr/bin/env python3
"""P4 RCA-4: opt-in native call and picture ownership trace, no policy changes."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("RCA4 source anchor mismatch: " + old)
        s = s.replace(old, new, 1)

    if "VT_P4_RCA: mode=" not in s or "VT_P5: avcC PPS count=" not in s:
        raise ValueError("Apply after P4, P5 and RCA-3")

    replace('#include "libavutil/mem.h"',
            '#include "libavutil/mem.h"\n#include "libavutil/time.h"')
    replace("} VTHWFrame;",
r"""} VTHWFrame;

/* RCA4: observation only. Do not retain, release, reset or submit any extra
 * buffers. Arguments are not evaluated when this opt-in trace is disabled. */
static int p4_rca4_enabled(void)
{
    const char *v = getenv("TVHPLAYER_DEBUG_P4_RCA4");
    return v && !strcmp(v, "1");
}

#define P4_RCA4_LOG(ctx, fmt, ...) do { \
    if (p4_rca4_enabled()) \
        av_log((ctx), AV_LOG_VERBOSE, "VT_P4_RCA4: ts_us=%" PRId64 " " fmt "\n", \
               av_gettime_relative(), __VA_ARGS__); \
} while (0)
""")

    # Observe the actual postprocess output, not merely the consumed VTContext pointer.
    replace("    if (!ref->pixbuf) {\n        av_log(avctx, AV_LOG_ERROR, \"No frame decoded?\\n\");",
r"""    P4_RCA4_LOG(avctx, "postproc phase=begin avctx=%p frame=%p owner=%p pixel=%p pts=%" PRId64,
                avctx, (void *)frame, (void *)ref, (void *)ref->pixbuf, frame->pts);
    if (!ref->pixbuf) {
        av_log(avctx, AV_LOG_ERROR, "No frame decoded?\n");""")
    replace("    frame->data[3] = (uint8_t*)ref->pixbuf;",
r"""    frame->data[3] = (uint8_t*)ref->pixbuf;
    P4_RCA4_LOG(avctx, "postproc phase=attached avctx=%p frame=%p owner=%p pixel=%p pts=%" PRId64 " flags=%d decode_flags=%d",
                avctx, (void *)frame, (void *)ref, (void *)frame->data[3],
                frame->pts, frame->flags, frame->decode_error_flags);""")

    # Session lifecycle boundaries; do not infer a native result from the P4 attempt marker.
    replace("        CFRelease(videotoolbox->cm_fmt_desc);",
r"""        P4_RCA4_LOG(avctx, "op=release_format phase=begin avctx=%p format=%p",
                    (void *)avctx, (void *)videotoolbox->cm_fmt_desc);
        CFRelease(videotoolbox->cm_fmt_desc);
        P4_RCA4_LOG(avctx, "op=release_format phase=end avctx=%p", (void *)avctx);""")
    replace("        VTDecompressionSessionInvalidate(videotoolbox->session);\n        CFRelease(videotoolbox->session);",
r"""        P4_RCA4_LOG(avctx, "op=invalidate phase=begin avctx=%p session=%p",
                    (void *)avctx, (void *)videotoolbox->session);
        VTDecompressionSessionInvalidate(videotoolbox->session);
        P4_RCA4_LOG(avctx, "op=invalidate phase=end avctx=%p session=%p",
                    (void *)avctx, (void *)videotoolbox->session);
        P4_RCA4_LOG(avctx, "op=release_session phase=begin avctx=%p session=%p",
                    (void *)avctx, (void *)videotoolbox->session);
        CFRelease(videotoolbox->session);
        P4_RCA4_LOG(avctx, "op=release_session phase=end avctx=%p", (void *)avctx);""")

    # Capture ownership at the actual transfer; the postproc data[3] is set later.
    replace("    if (ref->pixbuf)\n        CVPixelBufferRelease(ref->pixbuf);\n    ref->pixbuf = vtctx->frame;\n    vtctx->frame = NULL;",
r"""    P4_RCA4_LOG(avctx, "transfer phase=begin avctx=%p ctx=%p frame=%p owner=%p previous=%p incoming=%p pts=%" PRId64 " width=%d height=%d format=0x%x",
                (void *)avctx, (void *)vtctx, (void *)frame, (void *)ref,
                (void *)ref->pixbuf, (void *)vtctx->frame, frame->pts,
                width, height, (unsigned)pixel_format);
    if (ref->pixbuf)
        CVPixelBufferRelease(ref->pixbuf);
    ref->pixbuf = vtctx->frame;
    vtctx->frame = NULL;
    P4_RCA4_LOG(avctx, "transfer phase=end avctx=%p ctx=%p frame=%p owner=%p owned=%p ctx_frame=%p",
                (void *)avctx, (void *)vtctx, (void *)frame, (void *)ref,
                (void *)ref->pixbuf, (void *)vtctx->frame);""")

    replace("    VTContext *vtctx = opaque;\n\n    vtctx->dropped_without_error =",
r"""    VTContext *vtctx = opaque;

    P4_RCA4_LOG(vtctx->logctx, "callback ctx=%p refcon=%p status=%d flags=0x%x dropped=%d incoming=%p previous=%p cm_pts=%" PRId64 "/%d cm_pts_flags=0x%x",
                (void *)vtctx, sourceFrameRefCon, (int)status, (unsigned)flags,
                !!(flags & kVTDecodeInfo_FrameDropped), (void *)image_buffer,
                (void *)vtctx->frame, (int64_t)pts.value, (int)pts.timescale,
                (unsigned)pts.flags);

    vtctx->dropped_without_error =""")
    replace("    vtctx->frame = CVPixelBufferRetain(image_buffer);",
r"""    vtctx->frame = CVPixelBufferRetain(image_buffer);
    P4_RCA4_LOG(vtctx->logctx, "callback_retained ctx=%p retained=%p",
                (void *)vtctx, (void *)vtctx->frame);""")

    replace("    sample_buf = videotoolbox_sample_buffer_create(videotoolbox->cm_fmt_desc,",
r"""    P4_RCA4_LOG(avctx, "op=sample_create phase=begin avctx=%p ctx=%p bytes=%d",
                (void *)avctx, (void *)vtctx, vtctx->bitstream_size);
    sample_buf = videotoolbox_sample_buffer_create(videotoolbox->cm_fmt_desc,""")
    replace("    if (!sample_buf)\n        return -1;\n\n    status = VTDecompressionSessionDecodeFrame(videotoolbox->session,",
r"""    P4_RCA4_LOG(avctx, "op=sample_create phase=end avctx=%p ctx=%p sample=%p",
                (void *)avctx, (void *)vtctx, (void *)sample_buf);
    if (!sample_buf)
        return -1;

    P4_RCA4_LOG(avctx, "op=decode phase=begin avctx=%p ctx=%p session=%p",
                (void *)avctx, (void *)vtctx, (void *)videotoolbox->session);
    status = VTDecompressionSessionDecodeFrame(videotoolbox->session,""")
    replace("    if (status == noErr)\n        status = VTDecompressionSessionWaitForAsynchronousFrames(videotoolbox->session);\n\n    CFRelease(sample_buf);",
r"""    P4_RCA4_LOG(avctx, "op=decode phase=end avctx=%p ctx=%p session=%p status=%d",
                (void *)avctx, (void *)vtctx, (void *)videotoolbox->session, (int)status);
    if (status == noErr) {
        P4_RCA4_LOG(avctx, "op=wait phase=begin avctx=%p ctx=%p session=%p",
                    (void *)avctx, (void *)vtctx, (void *)videotoolbox->session);
        status = VTDecompressionSessionWaitForAsynchronousFrames(videotoolbox->session);
        P4_RCA4_LOG(avctx, "op=wait phase=end avctx=%p ctx=%p session=%p status=%d",
                    (void *)avctx, (void *)vtctx, (void *)videotoolbox->session, (int)status);
    }

    P4_RCA4_LOG(avctx, "op=sample_release phase=begin avctx=%p ctx=%p",
                (void *)avctx, (void *)vtctx);
    CFRelease(sample_buf);
    P4_RCA4_LOG(avctx, "op=sample_release phase=end avctx=%p ctx=%p",
                (void *)avctx, (void *)vtctx);""")
    replace("    status = VTDecompressionSessionCreate(NULL,",
r"""    P4_RCA4_LOG(avctx, "op=create phase=begin avctx=%p ctx=%p",
                (void *)avctx, decoder_cb.decompressionOutputRefCon);
    status = VTDecompressionSessionCreate(NULL,""")
    replace("                                          &videotoolbox->session);   // decompressionSessionOut",
r"""                                          &videotoolbox->session);   // decompressionSessionOut
    P4_RCA4_LOG(avctx, "op=create phase=end avctx=%p ctx=%p session=%p status=%d",
                (void *)avctx, decoder_cb.decompressionOutputRefCon,
                (void *)videotoolbox->session, (int)status);""")

    # FFmpeg-visible reference lists only; Apple's internal DPB is not observable.
    replace("int ff_videotoolbox_common_end_frame(AVCodecContext *avctx, AVFrame *frame)\n{",
r"""static void p4_rca4_refs(AVCodecContext *avctx, const char *phase)
{
    if (!p4_rca4_enabled() || avctx->codec_id != AV_CODEC_ID_H264)
        return;
    H264Context *h = avctx->priv_data;
    P4_RCA4_LOG(avctx, "dpb phase=%s avctx=%p short=%d long=%d",
                phase, (void *)avctx, h->short_ref_count, h->long_ref_count);
    for (int i = 0; i < 32; i++) {
        const H264Picture *p = i < h->short_ref_count ? h->short_ref[i] : NULL;
        if (p)
            P4_RCA4_LOG(avctx, "ref phase=%s avctx=%p kind=short index=%d pic=%p num=%d poc=%d reference=%d",
                        phase, (void *)avctx, i, (void *)p, p->frame_num, p->poc, p->reference);
        p = h->long_ref[i];
        if (p)
            P4_RCA4_LOG(avctx, "ref phase=%s avctx=%p kind=long index=%d pic=%p num=%d poc=%d reference=%d",
                        phase, (void *)avctx, i, (void *)p, p->frame_num, p->poc, p->reference);
    }
}

int ff_videotoolbox_common_end_frame(AVCodecContext *avctx, AVFrame *frame)
{""")
    replace("    if (vtctx->reconfig_needed == true) {\n        vtctx->reconfig_needed = false;",
r"""    if (vtctx->reconfig_needed == true) {
        p4_rca4_refs(avctx, "before_restart");
        vtctx->reconfig_needed = false;""")
    replace("        if (videotoolbox_start(avctx) != 0) {\n            return AVERROR_EXTERNAL;\n        }",
r"""        if (videotoolbox_start(avctx) != 0) {
            P4_RCA4_LOG(avctx, "restart result=failed avctx=%p ctx=%p",
                        (void *)avctx, (void *)vtctx);
            return AVERROR_EXTERNAL;
        }
        P4_RCA4_LOG(avctx, "restart result=created avctx=%p ctx=%p session=%p",
                    (void *)avctx, (void *)vtctx, (void *)videotoolbox->session);
        p4_rca4_refs(avctx, "after_restart");""")
    replace("            if (FIELD_PICTURE(h) && h->first_field)\n                return 0;",
r"""            if (FIELD_PICTURE(h) && h->first_field) {
                P4_RCA4_LOG(avctx, "accepted_first_field_no_image avctx=%p ctx=%p frame=%p",
                            (void *)avctx, (void *)vtctx, (void *)frame);
                return 0;
            }""")
    replace("    int ret;\n\n    if (videotoolbox_p4_mode() == 2 && !vtctx->p3_restart_done &&",
r"""    int ret;

    P4_RCA4_LOG(avctx, "field phase=begin avctx=%p ctx=%p frame=%p mode=%d num=%d poc=%d top_poc=%d bottom_poc=%d pts=%" PRId64 " structure=%d first=%d idr=%d recovery_count=%d reference=%d recovered=%d short=%d long=%d pending=%d done=%d",
                (void *)avctx, (void *)vtctx, (void *)frame, videotoolbox_p4_mode(),
                h->cur_pic_ptr->frame_num, h->cur_pic_ptr->poc,
                h->cur_pic_ptr->field_poc[0], h->cur_pic_ptr->field_poc[1],
                frame->pts, h->picture_structure, !!h->first_field, !!h->picture_idr,
                h->cur_pic_ptr->sei_recovery_frame_cnt, h->cur_pic_ptr->reference,
                h->cur_pic_ptr->recovered, h->short_ref_count, h->long_ref_count,
                !!vtctx->p3_recovery_pending, !!vtctx->p3_restart_done);

    if (videotoolbox_p4_mode() == 2 && !vtctx->p3_restart_done &&""")
    replace("    ret = ff_videotoolbox_common_end_frame(avctx, frame);\n\n    if (getenv(\"TVHPLAYER_DEBUG_P4_RCA\"))",
r"""    ret = ff_videotoolbox_common_end_frame(avctx, frame);

    P4_RCA4_LOG(avctx, "field phase=returned avctx=%p ctx=%p frame=%p num=%d poc=%d pts=%" PRId64 " structure=%d first=%d ret=%d ctx_frame_after=%p drop=%d reconfig=%d",
                (void *)avctx, (void *)vtctx, (void *)frame,
                h->cur_pic_ptr->frame_num, h->cur_pic_ptr->poc, frame->pts,
                h->picture_structure, !!h->first_field, ret,
                (void *)vtctx->frame, !!vtctx->dropped_without_error,
                !!vtctx->reconfig_needed);

    if (getenv("TVHPLAYER_DEBUG_P4_RCA"))""")
    return s

if __name__ == "__main__":
    p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
    p.write_text(transform(p.read_text()))
    print("P4 RCA4 native trace applied; opt-in TVHPLAYER_DEBUG_P4_RCA4=1")
