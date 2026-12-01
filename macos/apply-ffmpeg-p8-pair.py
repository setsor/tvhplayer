#!/usr/bin/env python3
"""P8: isolated opt-in NV12 top-first field-pair output reconstruction."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("P8 anchor mismatch: " + old[:160])
        s = s.replace(old, new, 1)
    if "VT_P7_FIELDS:" not in s or "VT_P8_PAIR:" in s:
        raise ValueError("Expected P7 source")
    replace("typedef struct VTHWFrame {\n    CVPixelBufferRef pixbuf;\n    AVBufferRef *hw_frames_ctx;\n} VTHWFrame;",
"""typedef struct VTHWFrame {
    CVPixelBufferRef pixbuf;
    AVBufferRef *hw_frames_ctx;
    /* The decoder-owned pixbuf remains unchanged. This optional output
     * surface is owned by the same AVBufferRef and released with it. */
    CVPixelBufferRef p8_output;
    CVPixelBufferRef p8_first_pixel; /* non-owning, must equal pixbuf */
    uint64_t p8_first_serial, p8_first_generation;
    int p8_first_num, p8_first_poc;
    int64_t p8_first_pts;
    int p8_first_valid;
} VTHWFrame;""")
    replace("static void videotoolbox_buffer_release(void *opaque, uint8_t *data)",
r"""/* P8 is disabled unless explicitly selected. Only observed top-first,
 * complementary bottom-second pairs are candidates. */
static int p8_pair_mode(int is_h264)
{
    const char *v = getenv("TVHPLAYER_EXPERIMENT_P8_PAIR");
    if (!is_h264 || !v)
        return 0;
    if (!strcmp(v, "luma"))
        return 1;
    if (!strcmp(v, "nv12"))
        return 2;
    return 0;
}

static int p8_pair_identity(int valid, uint64_t first_serial, uint64_t serial,
                            uint64_t first_generation, uint64_t generation,
                            int first_num, int num, int first_poc, int top,
                            int bottom, int64_t first_pts, int64_t pts)
{
    return valid && serial > 0 && first_serial == serial - 1 &&
           first_generation == generation && first_num == num &&
           first_poc == top && (int64_t)bottom - top == 1 &&
           pts != INT64_MIN && first_pts == pts;
}

/* Source A supplies even rows; source B supplies odd rows, or all rows
 * when alternate is false. Geometry and strides are checked by caller. */
static void p8_copy_rows(uint8_t *out, size_t os, const uint8_t *a, size_t as,
                         const uint8_t *b, size_t bs, size_t bytes, size_t rows,
                         int alternate)
{
    for (size_t y = 0; y < rows; y++) {
        const int from_a = alternate && !(y & 1);
        memcpy(out + y * os, from_a ? a + y * as : b + y * bs, bytes);
    }
}

static CFDictionaryRef videotoolbox_buffer_attributes_create(int width,
                                                              int height,
                                                              OSType pix_fmt);

static int p8_nv12_geometry(CVPixelBufferRef p, size_t w, size_t h, OSType fmt)
{
    return p && (fmt == kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange ||
                 fmt == kCVPixelFormatType_420YpCbCr8BiPlanarFullRange) &&
           CVPixelBufferGetPixelFormatType(p) == fmt &&
           CVPixelBufferGetWidth(p) == w && CVPixelBufferGetHeight(p) == h &&
           CVPixelBufferIsPlanar(p) && CVPixelBufferGetPlaneCount(p) == 2 &&
           CVPixelBufferGetWidthOfPlane(p, 0) == w &&
           CVPixelBufferGetHeightOfPlane(p, 0) == h &&
           CVPixelBufferGetWidthOfPlane(p, 1) == w / 2 &&
           CVPixelBufferGetHeightOfPlane(p, 1) == h / 2;
}

/* Neither input is modified or retained here. The result is a separate
 * IOSurface-compatible CVPixelBuffer, not a native decoder reference.
 * Alternating UV rows is a hypothesis tested against native SW (mode 2).
 * Luma-only mode copies all UV from the second callback as a control. */
static CVPixelBufferRef p8_compose(CVPixelBufferRef a, CVPixelBufferRef b,
                                  int mode)
{
    if (!a || !b || a == b)
        return NULL;
    const size_t w = CVPixelBufferGetWidth(b), h = CVPixelBufferGetHeight(b);
    const OSType fmt = CVPixelBufferGetPixelFormatType(b);
    if (!w || !h || w > 8192 || h > 8192 || (w & 1) || (h & 3) ||
        !p8_nv12_geometry(a, w, h, fmt) || !p8_nv12_geometry(b, w, h, fmt))
        return NULL;
    CVPixelBufferRef out = NULL;
    CFDictionaryRef attrs = videotoolbox_buffer_attributes_create((int)w, (int)h, fmt);
    if (!attrs)
        return NULL;
    CVReturn status = CVPixelBufferCreate(kCFAllocatorDefault, w, h, fmt, attrs, &out);
    CFRelease(attrs);
    int la = 0, lb = 0, lo = 0, ok = 0;
    if (status != kCVReturnSuccess || !p8_nv12_geometry(out, w, h, fmt))
        goto finish;
    if (CVPixelBufferLockBaseAddress(a, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess)
        goto finish;
    la = 1;
    if (CVPixelBufferLockBaseAddress(b, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess)
        goto finish;
    lb = 1;
    if (CVPixelBufferLockBaseAddress(out, 0) != kCVReturnSuccess)
        goto finish;
    lo = 1;
    for (size_t plane = 0; plane < 2; plane++) {
        const uint8_t *ap = CVPixelBufferGetBaseAddressOfPlane(a, plane);
        const uint8_t *bp = CVPixelBufferGetBaseAddressOfPlane(b, plane);
        uint8_t *op = CVPixelBufferGetBaseAddressOfPlane(out, plane);
        size_t as = CVPixelBufferGetBytesPerRowOfPlane(a, plane);
        size_t bs = CVPixelBufferGetBytesPerRowOfPlane(b, plane);
        size_t os = CVPixelBufferGetBytesPerRowOfPlane(out, plane);
        if (!ap || !bp || !op || as < w || bs < w || os < w)
            goto finish;
        p8_copy_rows(op, os, ap, as, bp, bs, w, plane ? h / 2 : h,
                     plane == 0 || mode == 2);
    }
    ok = 1;
finish:
    if (lo && CVPixelBufferUnlockBaseAddress(out, 0) != kCVReturnSuccess)
        ok = 0;
    if (lb && CVPixelBufferUnlockBaseAddress(b, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess)
        ok = 0;
    if (la && CVPixelBufferUnlockBaseAddress(a, kCVPixelBufferLock_ReadOnly) != kCVReturnSuccess)
        ok = 0;
    if (!ok) {
        if (out)
            CVPixelBufferRelease(out);
        return NULL;
    }
    CVBufferPropagateAttachments(b, out);
    return out;
}

static void p8_prepare(AVCodecContext *avctx, AVFrame *frame, VTContext *vtctx)
{
    if (!p8_pair_mode(avctx->codec_id == AV_CODEC_ID_H264))
        return;
    H264Context *h = avctx->priv_data;
    vtctx->p8_serial++;
    vtctx->p8_callbacks = 0;
    vtctx->p8_good = 0;
    if (frame->buf[0] && (h->first_field || !FIELD_PICTURE(h))) {
        VTHWFrame *ref = (VTHWFrame *)frame->buf[0]->data;
        ref->p8_first_valid = 0;
    }
}

static void p8_pair_output(AVCodecContext *avctx, AVFrame *frame,
                           VTContext *vtctx, VTHWFrame *ref)
{
    const int mode = p8_pair_mode(avctx->codec_id == AV_CODEC_ID_H264);
    if (!mode)
        return;
    H264Context *h = avctx->priv_data;
    if (!FIELD_PICTURE(h))
        return;
    H264Picture *p = h->cur_pic_ptr;
    const int good = vtctx->p8_callbacks == 1 && vtctx->p8_good &&
                     !vtctx->reconfig_needed && !vtctx->dropped_without_error;
    if (h->first_field) {
        ref->p8_first_valid = good && h->picture_structure == PICT_TOP_FIELD &&
                              !ref->p8_output;
        ref->p8_first_pixel = vtctx->frame;
        ref->p8_first_serial = vtctx->p8_serial;
        ref->p8_first_generation = vtctx->p8_generation;
        ref->p8_first_num = p->frame_num;
        ref->p8_first_poc = p->field_poc[0];
        ref->p8_first_pts = frame->pts;
        av_log(avctx, AV_LOG_VERBOSE,
               "VT_P8_PAIR: action=first valid=%d mode=%d num=%d pts=%" PRId64 " serial=%" PRIu64 " generation=%" PRIu64 "\n",
               ref->p8_first_valid, mode, p->frame_num, frame->pts,
               vtctx->p8_serial, vtctx->p8_generation);
        return;
    }
    int eligible = good && !ref->p8_output &&
                   h->picture_structure == PICT_BOTTOM_FIELD &&
                   ref->pixbuf && ref->pixbuf == ref->p8_first_pixel &&
                   p8_pair_identity(ref->p8_first_valid,
                       ref->p8_first_serial, vtctx->p8_serial,
                       ref->p8_first_generation, vtctx->p8_generation,
                       ref->p8_first_num, p->frame_num, ref->p8_first_poc,
                       p->field_poc[0], p->field_poc[1],
                       ref->p8_first_pts, frame->pts);
    ref->p8_first_valid = 0;
    ref->p8_first_pixel = NULL;
    if (eligible)
        ref->p8_output = p8_compose(ref->pixbuf, vtctx->frame, mode);
    av_log(avctx, AV_LOG_VERBOSE,
           "VT_P8_PAIR: action=%s mode=%d num=%d pts=%" PRId64 " serial=%" PRIu64 " generation=%" PRIu64 " output=%p\n",
           ref->p8_output && eligible ? "composed" : eligible ? "compose_failed" : "guard_skip",
           mode, p->frame_num, frame->pts, vtctx->p8_serial, vtctx->p8_generation,
           (void *)ref->p8_output);
}

static void videotoolbox_buffer_release(void *opaque, uint8_t *data)""")
    replace("    CVPixelBufferRelease(ref->pixbuf);\n\n    av_free(data);",
"""    CVPixelBufferRelease(ref->pixbuf);
    if (ref->p8_output)
        CVPixelBufferRelease(ref->p8_output);

    av_free(data);""")
    replace("    VTHWFrame *ref = (VTHWFrame *)frame->buf[0]->data;\n\n    P4_RCA4_LOG(avctx,",
"""    VTHWFrame *ref = (VTHWFrame *)frame->buf[0]->data;
    CVPixelBufferRef output = ref->p8_output ? ref->p8_output : ref->pixbuf;

    P4_RCA4_LOG(avctx,""")
    replace("av_vt_pixbuf_set_attachments(avctx, ref->pixbuf, frame)",
            "av_vt_pixbuf_set_attachments(avctx, output, frame)")
    replace("    frame->data[3] = (uint8_t*)ref->pixbuf;\n    p7_hash_pixel((AVCodecContext *)avctx, ref->pixbuf,",
            "    frame->data[3] = (uint8_t*)output;\n    p7_hash_pixel((AVCodecContext *)avctx, output,")
    replace('    p7_hash_pixel(avctx, vtctx->frame, "incoming", ref, frame->pts);',
"""    p7_hash_pixel(avctx, vtctx->frame, "incoming", ref, frame->pts);
    p8_pair_output(avctx, frame, vtctx, ref);""")
    replace("    VTContext *vtctx = opaque;\n\n    P4_RCA4_LOG(vtctx->logctx,",
"""    VTContext *vtctx = opaque;

    if (p8_pair_mode(((AVCodecContext *)vtctx->logctx)->codec_id == AV_CODEC_ID_H264)) {
        if (vtctx->p8_callbacks < 2)
            vtctx->p8_callbacks++;
        vtctx->p8_good = vtctx->p8_callbacks == 1 && status == noErr &&
                         image_buffer && !(flags & kVTDecodeInfo_FrameDropped);
    }

    P4_RCA4_LOG(vtctx->logctx,""")
    replace("    status = videotoolbox_session_decode_frame(avctx);",
"""    p8_prepare(avctx, frame, vtctx);
    status = videotoolbox_session_decode_frame(avctx);""")
    replace('    P4_RCA4_LOG(avctx, "op=create phase=begin avctx=%p ctx=%p",',
"""    if (p8_pair_mode(avctx->codec_id == AV_CODEC_ID_H264)) {
        VTContext *p8_ctx = decoder_cb.decompressionOutputRefCon;
        if (p8_ctx)
            p8_ctx->p8_generation++;
    }
    P4_RCA4_LOG(avctx, "op=create phase=begin avctx=%p ctx=%p",""")
    return s

def transform_header(s):
    anchor = "    bool                        p3_restart_done;"
    if s.count(anchor) != 1 or "p8_generation" in s:
        raise ValueError("P8 VTContext anchor mismatch")
    return s.replace(anchor, anchor + """
    uint64_t                    p8_serial;
    uint64_t                    p8_generation;
    int                         p8_callbacks;
    int                         p8_good;""", 1)

if __name__ == "__main__":
    root = Path(sys.argv[1]) / "libavcodec"
    c, h = root / "videotoolbox.c", root / "vt_internal.h"
    c_new, h_new = transform(c.read_text()), transform_header(h.read_text())
    c.write_text(c_new)
    h.write_text(h_new)
    print("P8 top-first NV12 field-pair candidate applied; default unchanged")
