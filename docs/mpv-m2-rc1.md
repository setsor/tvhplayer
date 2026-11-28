# MPV M2-RC1 experiment

Base: cb808088906cc9fe61d334e054c1b40d81b0a002. FFmpeg P4-RC1 unchanged; M1-RC1 deliberately excluded. MPV source b0841e8c4d156b8403dc1876c4cbd9011eb583f3.

Z3 reproduced software fallback on the deterministic Kanal D capture. Standalone FFmpeg decoded 1458 frames without reported decode errors, PSNR 39.432498 dB against software. M1 did not improve the result and its runtime marker was absent. M1-D1 debug trace showed 28 keyframe-gated packet drops before hardware initialization, followed by three hardware errors and a P4-RC1 recovery-pending marker before fallback. Causality remains unproven.

M2 bypasses only the initial/reinitialization keyframe gate for H264 VideoToolbox, including copy mode. The separate reset_avctx gate, first-packet probe, other hardware decoders, software fallback, FFmpeg patch, cache and TVHeadend remain unchanged. This can expose incomplete GOPs and provoke corrupt output or additional decode errors. Experimental only.

CI retains baseline test suites, packaging and native audit. On physical Ventura Intel, compare the same Z3 capture with mode D, confirm M2 marker and keyframe gate trace, verify live behavior, image quality, seven-channel regression and seek/reset behavior. Keep the previous DMG for rollback.
