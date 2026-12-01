#!/usr/bin/env python3
"""Opt-in P6 backend isolation. No change to the default decoder policy."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("P6 source anchor mismatch: " + old)
        s = s.replace(old, new, 1)
    if "VT_P4_RCA4: ts_us=" not in s or "VT_P6_BACKEND:" in s:
        raise ValueError("Expected the RCA4 source without P6")
    replace("static CFDictionaryRef videotoolbox_decoder_config_create(",
"""/* Explicit comparison backend for H.264 only. Unset or invalid values
 * preserve the exact original selection, including other codecs. */
static int p6_vt_backend(int is_h264)
{
    const char *v = getenv("TVHPLAYER_EXPERIMENT_P6_VT_BACKEND");
    if (!is_h264 || !v)
        return 0;
    if (!strcmp(v, "software"))
        return 1;
    if (!strcmp(v, "hardware"))
        return 2;
    return 0;
}

static CFDictionaryRef videotoolbox_decoder_config_create(""")
    replace("""    CFDictionarySetValue(config_info,
                        avctx->codec_id == AV_CODEC_ID_HEVC
                        || avctx->codec_id == AV_CODEC_ID_PRORES
                        || avctx->codec_id == AV_CODEC_ID_PRORES_RAW
                            ?
                            kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder :
                            kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder,
                         kCFBooleanTrue);""",
"""    if (p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264) == 1) {
        /* Do not set RequireHardware: that key would imply EnableHardware. */
        CFDictionarySetValue(config_info,
                             kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder,
                             kCFBooleanFalse);
    } else {
        CFDictionarySetValue(config_info,
                            avctx->codec_id == AV_CODEC_ID_HEVC
                            || avctx->codec_id == AV_CODEC_ID_PRORES
                            || avctx->codec_id == AV_CODEC_ID_PRORES_RAW
                                ?
                                kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder :
                                kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder,
                             kCFBooleanTrue);
    }""")
    replace("""    if (buf_attr)
        CFRelease(buf_attr);

    switch (status) {""",
r"""    if (buf_attr)
        CFRelease(buf_attr);

    /* A VT pixel format does not establish that the Apple hardware decoder
     * is in use. Verify each newly created session in explicit test mode.
     * Reject a mismatch or unavailable property rather than mislabeling the
     * result or accidentally exercising the known blocking hardware path.
     * The default path performs no additional native call. */
    int p6_backend = p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264);
    if (p6_backend) {
        if (status != noErr) {
            av_log(avctx, AV_LOG_WARNING,
                   "VT_P6_BACKEND: requested=%s create_status=%d verified=0\n",
                   p6_backend == 1 ? "software" : "hardware", (int)status);
        } else {
            CFTypeRef actual = NULL;
            OSStatus query_status = VTSessionCopyProperty(
                videotoolbox->session,
                kVTDecompressionPropertyKey_UsingHardwareAcceleratedVideoDecoder,
                kCFAllocatorDefault, &actual);
            int using_hw = -1;
            if (query_status == noErr && actual &&
                CFGetTypeID(actual) == CFBooleanGetTypeID())
                using_hw = CFBooleanGetValue((CFBooleanRef)actual) ? 1 : 0;
            if (actual)
                CFRelease(actual);
            int verified = using_hw == (p6_backend == 2);
            av_log(avctx, AV_LOG_INFO,
                   "VT_P6_BACKEND: requested=%s session=%p create_status=0 query_status=%d using_hw=%d verified=%d\n",
                   p6_backend == 1 ? "software" : "hardware",
                   (void *)videotoolbox->session, (int)query_status,
                   using_hw, verified);
            if (!verified) {
                videotoolbox_stop(avctx);
                return AVERROR(ENOSYS);
            }
        }
    }

    switch (status) {""")
    return s

if __name__ == "__main__":
    p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
    p.write_text(transform(p.read_text()))
    print("P6 VT backend isolation applied; default unchanged")
