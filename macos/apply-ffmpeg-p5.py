#!/usr/bin/env python3
"""P5 experiment, applied after P4 to FFmpeg 9.1."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"libavcodec/videotoolbox.c"
s=p.read_text()
assert "VT_P4_RC1: controlled H264 recovery" in s
changes=[
  [
    "#include <Availability.h>",
    "#include <stdlib.h>\n#include <string.h>\n#include <Availability.h>"
  ],
  [
    "CFDataRef ff_videotoolbox_avcc_extradata_create(AVCodecContext *avctx)\n{",
    "/* P5: optional avcC containing the active PPS and other PPSs linked\n * to exactly the same parsed SPS. No bitstream modification. */\nstatic CFDataRef videotoolbox_p5_avcc(AVCodecContext *avctx)\n{\n    VTContext *vtctx = avctx->internal->hwaccel_priv_data;\n    H264Context *h = avctx->priv_data;\n    const char *enable = getenv(\"TVHPLAYER_EXPERIMENT_P5\");\n    if (!enable || strcmp(enable, \"1\") || !vtctx || !h->ps.sps || !h->ps.pps ||\n        h->ps.sps->frame_mbs_only_flag || h->ps.sps->mb_aff)\n        return NULL;\n\n    const SPS *sps = h->ps.sps;\n    const PPS *active = h->ps.pps;\n    if (sps->data_size < 4 || sps->data_size > sizeof(sps->data) ||\n        active->sps_id != sps->sps_id || !active->data_size ||\n        active->data_size > sizeof(active->data))\n        return NULL;\n\n    const PPS *sets[255] = {active};\n    int sizes[255] = {escape_ps(NULL, active->data, active->data_size)};\n    int sps_size = escape_ps(NULL, sps->data, sps->data_size);\n    if (sps_size <= 0 || sps_size > 65535 || sizes[0] <= 0 || sizes[0] > 65535)\n        return NULL;\n    unsigned count = 1;\n    size_t total = 9u + sps_size + 2u + sizes[0];\n    for (unsigned i = 0; i < MAX_PPS_COUNT; i++) {\n        const PPS *pps = h->ps.pps_list[i];\n        if (!pps || pps->pps_id == active->pps_id ||\n            pps->pps_id != i || pps->sps_id != sps->sps_id ||\n            !pps->sps || pps->sps->data_size != sps->data_size ||\n            memcmp(pps->sps->data, sps->data, sps->data_size))\n            continue;\n        if (!pps->data_size || pps->data_size > sizeof(pps->data) || count == 255)\n            return NULL;\n        int n = escape_ps(NULL, pps->data, pps->data_size);\n        if (n <= 0 || n > 65535)\n            return NULL;\n        sets[count] = pps;\n        sizes[count++] = n;\n        total += 2u + n;\n    }\n    if (count < 2)\n        return NULL;\n    uint8_t *data = av_malloc(total);\n    if (!data)\n        return NULL;\n    uint8_t *p = data;\n    AV_W8(p + 0, 1);\n    AV_W8(p + 1, sps->data[1]);\n    AV_W8(p + 2, sps->data[2]);\n    AV_W8(p + 3, sps->data[3]);\n    AV_W8(p + 4, 0xff);\n    AV_W8(p + 5, 0xe1);\n    AV_WB16(p + 6, sps_size);\n    p += 8;\n    p += escape_ps(p, sps->data, sps->data_size);\n    *p++ = count;\n    for (unsigned i = 0; i < count; i++) {\n        AV_WB16(p, sizes[i]);\n        p += 2;\n        p += escape_ps(p, sets[i]->data, sets[i]->data_size);\n    }\n    av_assert0(p - data == total);\n    CFDataRef result = CFDataCreate(kCFAllocatorDefault, data, total);\n    av_free(data);\n    if (result) {\n        memcpy(vtctx->sps, sps->data + 1, 3);\n        av_log(avctx, AV_LOG_VERBOSE, \"VT_P5: avcC PPS count=%u active=%u sps=%u\\n\",\n               count, active->pps_id, sps->sps_id);\n        for (unsigned i = 0; i < count; i++)\n            av_log(avctx, AV_LOG_DEBUG, \"VT_P5: included PPS id=%u bytes=%d\\n\",\n                   sets[i]->pps_id, sizes[i]);\n    }\n    return result;\n}\n\nCFDataRef ff_videotoolbox_avcc_extradata_create(AVCodecContext *avctx)\n{\n    CFDataRef p5 = videotoolbox_p5_avcc(avctx);\n    if (p5)\n        return p5;"
  ]
]
for old,new in changes:
    assert s.count(old)==1, old
    s=s.replace(old,new)
p.write_text(s)
print("P5 applied; disabled unless TVHPLAYER_EXPERIMENT_P5=1")
