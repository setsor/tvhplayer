# Decoder startup M4-B — access-unit evidence (observer only)

Base M4-A: `62a840bd88fc4a16d3548c50315dc8b73d852214`. MPV source: `b0841e8c4d156b8403dc1876c4cbd9011eb583f3`. M3 and P4 are unchanged. The M4-A correction passed the upstream-negative-control test and the paired physical replay (96 rather than 192 drops after a reproduced hardware failure). That is a specific fallback regression result, not full pixel validation.

## Scope and contract

M4-B is a bounded, opt-in Annex-B H.264 packet-prefix classifier. It is not a full H.264 parser, access-unit validator or a decoder. It does not assign keyframe flags, change gate counters, suppress errors, alter seek, promote I pictures to IDR, choose a hardware backend, or release the decoder. No channel, operator, SID, PID or frequency selection is used. Other codecs retain their original behavior. avcC/length-prefixed, unsupported slice-group/extension syntax and ambiguous packets are not classified as candidates.

The observer follows SPS IDs, PPS -> SPS references, slice header prefixes, frame_num, actual frame/field flag, SPS frame_mbs_only and mb_adaptive_frame_field capability. It distinguishes non-VCL, dependent, intra-candidate, IDR and a signaled prefix SEI recovery point (including recovery_frame_cnt, exact_match and broken_link evidence). Unknown/malformed input clears the parameter map. It accepts only consistent observed slice prefixes; it does not verify POC identity, complete macroblock coverage, full SPS/PPS/VUI semantics, reference availability or recovery correctness. MBAFF=1 reports SPS capability, not proof every macroblock uses it. An intra-candidate is never a guarantee of a closed GOP or valid output.

The observer is disabled unless TVHPLAYER_DEBUG_M4B=1. When enabled, it reports up to 128 send attempts per decoder init/reset, including the gate counter and original keyframe flag. Repeated send attempts may represent the same packet. Parameters are seeded from decoder extradata and updated from packet side data or in-band SPS/PPS. A reset may seed historical extradata; evidence must be revalidated before any future policy action. Corrupt and unsupported packets remain unknown. No transport data or URL is logged. Diagnostic timing may differ from normal playback.

## Evidence

The exact classifier source and test harness were compiled locally with Clang ASan/UBSan. Synthetic cases cover IDR, all-intra versus mixed slices, missing PPS, multi-picture ambiguity, frame/top/bottom fields, MBAFF capability, zero/nonzero SEI recovery, unsupported avcC, truncation and 20000 bounded malformed inputs. An additional progressive x264 control yielded 4 IDR / 46 dependent packets. With FFmpeg/ffprobe 7.1.5 packet extraction, two private diagnostic captures yielded 13 intra candidates each (205 / 201 video packets, no IDR or recovery signals); candidate #15 was the first in each. The private captures are not stored in GitHub. MPV/FFmpeg 9.1 integration and physical trace must still be validated.

## Acceptance

The existing M4-A negative control, M3 tests, P4 rebuild, full application test counts, Ventura audit and packaged library markers must pass. M4-B tests run separately before native compilation. On physical Ventura use the original A2 replay and export TVHPLAYER_DEBUG_M4B=1. Read MPV_M4_B lines from the raw logs and correlate candidate classes, original keyframe flags, gate counter, reset and fallback markers. No performance improvement is expected from M4-B by design.

## M4-C (separate future change)

Use independently validated access-point evidence and decoder outcome to choose an adaptive startup/recovery policy. Do not treat the prefix classifier as authority for safe display. Validate reference integrity, real hardware decoding, first correct picture and sustained A/V playback across the codec/structure/access matrix. Keep fallback policy M4-A independent.
