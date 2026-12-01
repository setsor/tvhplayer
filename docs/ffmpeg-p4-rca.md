# P4 Recovery RCA — diagnostic only

Parent: 9ee487803524e64576c5c776cb94135d9e88bc9a (M4-R2).

GUI reported green artifacts/pixelation on PRO ARENA HD, green artifacts on MDI TV (MPEG-2 software), and freezes/green artifacts on TLC HD. Direct FFmpeg comparisons reproduced severe hardware/software image differences on historical PRO ARENA and TLC captures. These observations do not establish P4 causality.

Modes via TVHPLAYER_EXPERIMENT_P4_MODE:
- baseline: disable P4 first-field drop tolerance and its dependent controlled restart.
- tolerance: preserve P4 first-field tolerance, disable controlled restart and its arming.
- original (default, including unknown values): preserve P4-RC1.

P5 and MPV policy unchanged. No bitstream manipulation, DPB changes, retry policy changes, output suppression or fallback changes are intended. Set the mode before starting each isolated process. TVHPLAYER_DEBUG_P4_RCA=1 enables verbose per-field outcome logging; the logged frame PTS is the AVFrame value at end_frame, not necessarily the final presentation timestamp. A successful return without image on the first field is not proof of complete-frame success. The existing controlled-recovery message denotes an attempt, not confirmed recovery.

Physical test: same four PRO ARENA/TLC captures, modes A/B/C, P5 enabled, native NV12/YUV420p comparison with full software reference, independent PTS alignment, frame counts, per-plane hashes, PSNR, worst-frame visual review and event chronology. First reproduce original mode against M4-R2; if reproduction fails, block attribution. Then test controls including P5 multi-PPS and R2-S cases before any fix. MDI MPEG-2 and audio/cache issues remain separate. Main and M4-R2 branches remain unchanged.
