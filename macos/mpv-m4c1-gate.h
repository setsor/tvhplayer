/* M4-C1: experimental single-picture candidate admission, not a safety proof. */
#ifndef TVH_M4C1_GATE_H
#define TVH_M4C1_GATE_H
#include "mpv-m4b-access.h"

/* Deliberately use a fresh map: SPS and PPS must occur within this very packet.
 * Do not assume the decoder received parameter sets from discarded packets.
 * A single observed intra slice header is still not proof of full coverage,
 * reference recovery or valid pixels. This policy is opt-in only. */
static inline bool m4c1_candidate(const uint8_t *data, size_t size)
{
    struct m4b_state fresh = {0};
    struct m4b_result r = m4b_inspect(&fresh, data, size);
    return r.kind == M4B_INTRA && r.linked && r.picture == 0 &&
           r.vcl == 1 && r.recovery < 0;
}
#endif
