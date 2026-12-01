#!/usr/bin/env python3
"""P6B: separate readback verification from documented software-only selection."""
from pathlib import Path
import sys

def transform(s):
    def replace(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError("P6B anchor mismatch: " + old)
        s = s.replace(old, new, 1)
    if "VT_P6_BACKEND:" not in s or "p6b_accept(" in s:
        raise ValueError("Expected P6 source")
    replace('    if (!strcmp(v, "hardware"))\n        return 2;\n    return 0;',
            '    if (!strcmp(v, "hardware"))\n        return 2;\n    if (!strcmp(v, "software-spec"))\n        return 3;\n    return 0;')
    replace("static CFDictionaryRef videotoolbox_decoder_config_create(",
"""/* P6B is diagnostic-only. Never equate an unavailable property with
 * hardware=false. Apple's documented creation option prohibits hardware.
 * Only mode 3 may proceed on this basis, and only on the exact unsupported
 * property error, a checked dictionary, and no returned property value. */
static int p6b_accept(int mode, int spec_no_hw, int query_status,
                      int using_hw, int has_value)
{
    if (mode == 2)
        return query_status == 0 && using_hw == 1;
    if (mode != 1 && mode != 3)
        return 0;
    if (!spec_no_hw)
        return 0;
    if (query_status == 0 && using_hw == 0)
        return 1;
    return mode == 3 && query_status == kVTPropertyNotSupportedErr &&
           using_hw == -1 && !has_value;
}

static CFDictionaryRef videotoolbox_decoder_config_create(""")
    replace("    if (p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264) == 1) {",
"""    int p6_mode = p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264);
    if (p6_mode == 1 || p6_mode == 3) {""")
    # Verify the exact dictionary supplied to Create, not a reconstruction.
    replace('    P4_RCA4_LOG(avctx, "op=create phase=begin avctx=%p ctx=%p",',
"""    int p6_backend = p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264);
    int spec_no_hw = 0;
    if ((p6_backend == 1 || p6_backend == 3) && decoder_spec) {
        spec_no_hw =
            CFDictionaryGetValue(decoder_spec,
                kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder)
                == kCFBooleanFalse &&
            !CFDictionaryContainsKey(decoder_spec,
                kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder);
    }
    const char *p6_requested = p6_backend == 3 ? "software-spec" :
                               p6_backend == 1 ? "software" : "hardware";

    P4_RCA4_LOG(avctx, "op=create phase=begin avctx=%p ctx=%p",""")
    replace("    int p6_backend = p6_vt_backend(avctx->codec_id == AV_CODEC_ID_H264);\n    if (p6_backend) {",
            "    if (p6_backend) {")
    replace('     * Reject a mismatch or unavailable property rather than mislabeling the\n     * result or accidentally exercising the known blocking hardware path.',
            '     * Reject all mismatches. P6B software-spec may admit an unsupported\n     * readback only under the verified no-hardware creation specification.')
    replace(r'''                   "VT_P6_BACKEND: requested=%s create_status=%d verified=0\n",
                   p6_backend == 1 ? "software" : "hardware", (int)status);''',
r'''                   "VT_P6_BACKEND: requested=%s create_status=%d verified=0 accepted=0 spec_no_hw=%d admitted_by_spec=0\n",
                   p6_requested, (int)status, spec_no_hw);''')
    replace(r'''            if (actual)
                CFRelease(actual);
            int verified = using_hw == (p6_backend == 2);
            av_log(avctx, AV_LOG_INFO,
                   "VT_P6_BACKEND: requested=%s session=%p create_status=0 query_status=%d using_hw=%d verified=%d\n",
                   p6_backend == 1 ? "software" : "hardware",
                   (void *)videotoolbox->session, (int)query_status,
                   using_hw, verified);
            if (!verified) {''',
r'''            int has_value = actual != NULL;
            if (actual)
                CFRelease(actual);
            int verified = query_status == noErr && using_hw == (p6_backend == 2);
            int accepted = p6b_accept(p6_backend, spec_no_hw, (int)query_status,
                                      using_hw, has_value);
            av_log(avctx, AV_LOG_INFO,
                   "VT_P6_BACKEND: requested=%s session=%p create_status=0 query_status=%d using_hw=%d verified=%d accepted=%d spec_no_hw=%d admitted_by_spec=%d\n",
                   p6_requested, (void *)videotoolbox->session, (int)query_status,
                   using_hw, verified, accepted, spec_no_hw, accepted && !verified);
            if (!accepted) {''')
    return s

if __name__ == "__main__":
    p = Path(sys.argv[1]) / "libavcodec/videotoolbox.c"
    p.write_text(transform(p.read_text()))
    print("P6B: separate property readback from checked software-only specification; default unchanged")
