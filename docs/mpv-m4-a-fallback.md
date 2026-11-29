# Decoder startup M4-A — generic fallback-state correction

Base TVHplayer CS1: `bb161b3907856b9abe80214c28162780234928f0`. Exact MPV 0.42 source: `b0841e8c4d156b8403dc1876c4cbd9011eb583f3`.

## Defect and invariant

A hardware decoder's teardown calls `flush_all()` -> `reset_avctx()` before clearing `use_hwdec`. This can arm the 96-packet keyframe gate. `force_fallback()` then selects and initializes a software decoder without clearing the inherited counter. `send_packet()` consults that counter even for software. A paired replay on Ventura demonstrated 96 drops before the hardware failure and another 96 after software selection.

The invariant is independent of codec, service, SID, PID, frequency, server and platform: software fallback must not inherit a hardware-only startup gate. M4-A clears a nonzero counter after selection/initialization when the new decoder is software. It preserves hardware-to-hardware behavior, the normal reset path, P4, M3 and the application layer. A verbose diagnostic identifies the correction.

## Evidence and limits

The original replay used finite MPEG-TS captures, null output and a fresh libmpv context. One VT replay stayed hardware after 96 drops; the second encountered three hardware errors and fell back, with 192 drops total and playback restart at capture EOF. The software control had zero gate drops. These are local diagnostic observations, not an assertion that the patch solves hardware initialization or proves image quality. No broadcast captures or private logs are included in the repository.

## Regression and acceptance

The build applies M3, then the M4-A patch, and executes an isolated C harness with ASan/UBSan. It extracts the actual `force_fallback()`, `reset_avctx()`, and `send_packet()` gate from the pinned sources; a mocked lifecycle reproduces teardown ordering. The upstream negative control must fail the six hardware-to-software assertions; patched code must pass all 12 checks, including preservation of hardware fallback and reset behavior. This is not a full decoder integration test. The existing CS1 full correctness, responsiveness, native smoke, packaging, P4/M3 markers and Ventura Mach-O audit remain required; the packaged library must contain the M4-A marker.

Physical Ventura Intel acceptance: run the existing CS2-A2 replay on the two original captures, using the exact same script/options. For the failing capture, verify the M4-A marker when fallback occurs, zero keyframe-gate drops after software selection, and compare startup/progress and errors; no requirement that the first 96 drops disappear. A fallback that does not reproduce is inconclusive for this particular live regression. Validate a broader hardware/software matrix and image integrity before any production merge.

## Next independent experiment: M4-B / M4-C

Do not implement channel-name exceptions, blanket gate bypass, or treat arbitrary I slices as IDR. Classify packet-level access/recovery candidates by codec, parameter validity, actual picture structure and reference/recovery semantics. Distinguish initial tune, reinit, seek, and fallback. Preserve validated M3/P4 behavior; any candidate non-IDR policy requires hardware error, pixel and A/V continuity validation on representative progressive, PAFF, MBAFF, IDR, recovery-point, open-GOP, malformed and changing-parameter streams. M4-B/C are intentionally NOT included in M4-A.
