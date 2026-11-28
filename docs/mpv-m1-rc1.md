# MPV M1-RC1 experiment

Base: cb808088906cc9fe61d334e054c1b40d81b0a002. FFmpeg P4-RC1 unchanged. MPV source b0841e8c4d156b8403dc1876c4cbd9011eb583f3.

Z3: same local Kanal D capture fell back to software in 6/6 libmpv trials. Z4/Z5/Z6: FFmpeg standalone decoded 1458 frames without reported hardware errors, including unsafe_output; software/hardware PSNR 39.432498 dB on the reference configuration. These do not establish the cause.

M1 skips the historical H264 first-packet probe and its associated avcodec_flush_buffers only for active VideoToolbox decoding. The original probe handles old x264 SEI metadata. This experiment may affect that compatibility case; not a production fix. No cache, fallback, TVH or application changes.

CI retains previous suites and native packaging checks; physical Ventura hardware testing is required. Compare Z3 offline/live with mode D (fallback 3), check marker at verbose logging, verify picture quality and other channels. Preserve previous DMG for rollback.
