#!/usr/bin/env python3
"""P7: opt-in native FieldMode trial and read-only NV12 luma provenance."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("P7 anchor mismatch: " + old[:160])
        s = s.replace(old, new, 1)
    if "VT_P7_FIELDS:" in s or "admitted_by_spec=" not in s:
        raise ValueError("Expected P6B source")
    replace('#include "libavutil/time.h"',
            '#include "libavutil/time.h"\n#include "libavutil/sha.h"')
    replace("static void videotoolbox_buffer_release(void *opaque, uint8_t *data)",
r"""/* P7 does not change timestamps, sample boundaries, DPB or pixel ownership. */
static int p7_field_mode(int is_h264)
{
    const char *v = getenv("TVHPLAYER_EXPERIMENT_P7_FIELD_MODE");
    if (!is_h264 || !v)
        return 0;
    if (!strcmp(v, "inspect"))
        return 1;
    if (!strcmp(v, "both"))
        return 2;
    return 0;
}

static int p7_hash_enabled(int is_h264)
{
    const char *v = getenv("TVHPLAYER_DEBUG_P7_FIELDS");
    return is_h264 && v && !strcmp(v, "1");
}

static void p7_hex_digest(const uint8_t *digest, char out[65])
{
    static const char digits[] = "0123456789abcdef";
    for (int i = 0; i < 32; i++) {
        out[i * 2] = digits[digest[i] >> 4];
        out[i * 2 + 1] = digits[digest[i] & 15];
    }
    out[64] = 0;
}

/* Hash only the active 8-bit luma rectangle, excluding row padding.
 * Callback time and pointer identity are evidence, not proof of POC ownership.
 * No H264Context dereference from the callback. */
static void p7_hash_pixel(AVCodecContext *avctx, CVPixelBufferRef pixel,
                          const char *stage, const void *owner, int64_t pts)
{
    if (!avctx || !p7_hash_enabled(avctx->codec_id == AV_CODEC_ID_H264) || !pixel)
        return;
    const int width = avctx->width, height = avctx->height;
    const OSType format = CVPixelBufferGetPixelFormatType(pixel);
    if ((format != kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange &&
         format != kCVPixelFormatType_420YpCbCr8BiPlanarFullRange) ||
        !CVPixelBufferIsPlanar(pixel) || CVPixelBufferGetPlaneCount(pixel) < 1 ||
        width <= 0 || height <= 0 || width > 8192 || height > 8192 ||
        (size_t)width > CVPixelBufferGetWidthOfPlane(pixel, 0) ||
        (size_t)height > CVPixelBufferGetHeightOfPlane(pixel, 0)) {
        av_log(avctx, AV_LOG_VERBOSE,
               "VT_P7_HASH_SKIP: stage=%s pixel=%p reason=format_or_geometry\n",
               stage, (void *)pixel);
        return;
    }
    struct AVSHA *even = av_sha_alloc(), *odd = av_sha_alloc();
    if (!even || !odd || av_sha_init(even, 256) < 0 || av_sha_init(odd, 256) < 0) {
        av_free(even);
        av_free(odd);
        av_log(avctx, AV_LOG_VERBOSE, "VT_P7_HASH_SKIP: stage=%s reason=sha\n", stage);
        return;
    }
    CVReturn lock_status = CVPixelBufferLockBaseAddress(pixel, kCVPixelBufferLock_ReadOnly);
    if (lock_status != kCVReturnSuccess) {
        av_log(avctx, AV_LOG_VERBOSE,
               "VT_P7_HASH_SKIP: stage=%s reason=lock status=%d\n", stage, (int)lock_status);
        av_free(even);
        av_free(odd);
        return;
    }
    const uint8_t *data = CVPixelBufferGetBaseAddressOfPlane(pixel, 0);
    const size_t stride = CVPixelBufferGetBytesPerRowOfPlane(pixel, 0);
    if (data && stride >= (size_t)width) {
        uint8_t digest_even[32], digest_odd[32];
        char hex_even[65], hex_odd[65];
        for (int y = 0; y < height; y++)
            av_sha_update(y & 1 ? odd : even, data + (size_t)y * stride, width);
        av_sha_final(even, digest_even);
        av_sha_final(odd, digest_odd);
        p7_hex_digest(digest_even, hex_even);
        p7_hex_digest(digest_odd, hex_odd);
        av_log(avctx, AV_LOG_VERBOSE,
               "VT_P7_FIELDS: stage=%s ts_us=%" PRId64 " avctx=%p owner=%p pixel=%p pts=%" PRId64 " w=%d h=%d stride=%zu y_even=%s y_odd=%s\n",
               stage, av_gettime_relative(), (void *)avctx, owner, (void *)pixel,
               pts, width, height, stride, hex_even, hex_odd);
    } else {
        av_log(avctx, AV_LOG_VERBOSE, "VT_P7_HASH_SKIP: stage=%s reason=base_or_stride\n", stage);
    }
    CVPixelBufferUnlockBaseAddress(pixel, kCVPixelBufferLock_ReadOnly);
    av_free(even);
    av_free(odd);
}

static int p7_read_field_mode(VTDecompressionSessionRef session, OSStatus *status)
{
    CFTypeRef actual = NULL;
    *status = VTSessionCopyProperty(session, kVTDecompressionPropertyKey_FieldMode,
                                    kCFAllocatorDefault, &actual);
    int result = 0; /* unavailable */
    if (*status == noErr && actual) {
        if (CFGetTypeID(actual) != CFStringGetTypeID())
            result = -1;
        else
            result = CFEqual(actual, kVTDecompressionProperty_FieldMode_BothFields) ? 1 : 2;
    }
    if (actual)
        CFRelease(actual);
    return result;
}

static int p7_configure_field_mode(AVCodecContext *avctx,
                                    VTDecompressionSessionRef session)
{
    const int mode = p7_field_mode(avctx->codec_id == AV_CODEC_ID_H264);
    if (!mode)
        return 0;
    OSStatus before_status, after_status, set_status = noErr;
    const int before = p7_read_field_mode(session, &before_status);
    int after = before;
    after_status = before_status;
    if (mode == 2) {
        set_status = VTSessionSetProperty(session, kVTDecompressionPropertyKey_FieldMode,
                                         kVTDecompressionProperty_FieldMode_BothFields);
        after = p7_read_field_mode(session, &after_status);
    }
    const int accepted = mode == 1 ||
        (set_status == noErr && after_status == noErr && after == 1);
    av_log(avctx, AV_LOG_INFO,
           "VT_P7_FIELDMODE: mode=%s session=%p before_status=%d before=%d set_attempted=%d set_status=%d after_status=%d after=%d accepted=%d\n",
           mode == 1 ? "inspect" : "both", (void *)session,
           (int)before_status, before, mode == 2, (int)set_status,
           (int)after_status, after, accepted);
    return accepted ? 0 : AVERROR(ENOSYS);
}

static void videotoolbox_buffer_release(void *opaque, uint8_t *data)""")
    replace("    frame->data[3] = (uint8_t*)ref->pixbuf;",
"""    frame->data[3] = (uint8_t*)ref->pixbuf;
    p7_hash_pixel((AVCodecContext *)avctx, ref->pixbuf, "postproc", ref, frame->pts);""")
    replace("    if (ref->pixbuf)\n        CVPixelBufferRelease(ref->pixbuf);\n    ref->pixbuf = vtctx->frame;\n    vtctx->frame = NULL;",
"""    p7_hash_pixel(avctx, ref->pixbuf, "previous", ref, frame->pts);
    p7_hash_pixel(avctx, vtctx->frame, "incoming", ref, frame->pts);
    if (ref->pixbuf)
        CVPixelBufferRelease(ref->pixbuf);
    ref->pixbuf = vtctx->frame;
    vtctx->frame = NULL;""")
    replace("    vtctx->frame = CVPixelBufferRetain(image_buffer);",
"""    vtctx->frame = CVPixelBufferRetain(image_buffer);
    p7_hash_pixel((AVCodecContext *)vtctx->logctx, vtctx->frame,
                  "callback", vtctx, AV_NOPTS_VALUE);""")
    replace("    switch (status) {\n    case kVTVideoDecoderNotAvailableNowErr:",
"""    if (status == noErr && p7_configure_field_mode(avctx, videotoolbox->session) < 0) {
        videotoolbox_stop(avctx);
        return AVERROR(ENOSYS);
    }

    switch (status) {
    case kVTVideoDecoderNotAvailableNowErr:""")
    return s

if __name__ == "__main__":
    p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
    p.write_text(transform(p.read_text()))
    print("P7 applied: independent opt-in FieldMode and NV12 luma provenance; default unchanged")
