/* M4-R1: initial access guard for the previous M3 bypass, opt-in only. */
#ifndef TVH_M4R1_GUARD_H
#define TVH_M4R1_GUARD_H
#include "mpv-m4b-access.h"

#define M4R1_WAIT_NS INT64_C(2500000000)
#define M4R1_WAIT_DTS 2.5
#define M4R1_MAX_PACKETS 256u
#define M4R1_MAX_BYTES (32u * 1024u * 1024u)

enum m4r1_access { M4R1_NONE, M4R1_IDR, M4R1_RECOVERY0 };
enum m4r1_action { M4R1_PASS, M4R1_DROP, M4R1_ADMIT, M4R1_SOFTWARE };
struct m4r1_gate {
    bool active, started, have_dts;
    int64_t start_ns;
    double first_dts;
    unsigned dropped;
    size_t bytes;
};
static inline enum m4r1_access m4r1_access_policy(const uint8_t *p, size_t n, bool key, bool allow_aux_tail, bool *tolerated)
{
    if (tolerated) *tolerated = false;
    if (!key)
        return M4R1_NONE;
    /* A fresh map requires linked in-band SPS/PPS in the admitted packet.
     * Never assume discarded parameter sets reached the decoder. */
    struct m4b_state fresh = {0};
    struct m4b_result r = m4b_inspect(&fresh, p, n);
    if (!r.linked && allow_aux_tail) {
        memset(&fresh, 0, sizeof(fresh));
        r = m4b_inspect_policy(&fresh, p, n, true);
        if (!r.aux_tail_ignored || r.kind != M4B_RECOVERY)
            return M4R1_NONE;
    }
    if (!r.linked || !r.intra_reference || r.frame_only || r.mbaff ||
        r.picture < 0 || !r.vcl)
        return M4R1_NONE;
    if (r.kind == M4B_IDR)
        return M4R1_IDR;
    /* exact_match=0 is common in this corpus; count=0 is evidence,
     * not a guarantee of pixel identity, reference validity or paired fields. */
    if (r.kind == M4B_RECOVERY && r.recovery == 0 && r.broken == 0) {
        if (tolerated) *tolerated = r.aux_tail_ignored;
        return M4R1_RECOVERY0;
    }
    return M4R1_NONE;
}
static inline enum m4r1_access m4r1_access_point(const uint8_t *p, size_t n, bool key)
{
    return m4r1_access_policy(p,n,key,false,NULL);
}
static inline enum m4r1_action m4r1_step(struct m4r1_gate *g,
                                       enum m4r1_access access,
                                       bool incompatible, int64_t now_ns,
                                       bool valid_dts, double dts, size_t bytes)
{
    if (!g->active)
        return M4R1_PASS;
    if (!g->started) {
        g->started = true;
        g->start_ns = now_ns;
    }
    if (valid_dts && !g->have_dts) {
        g->have_dts = true;
        g->first_dts = dts;
    }
    /* Never admit an unvalidated dependent packet when a budget expires.
     * A valid access point already available can be used without extra wait. */
    if (!incompatible && access != M4R1_NONE) {
        g->active = false;
        return M4R1_ADMIT;
    }
    if (incompatible || now_ns - g->start_ns >= M4R1_WAIT_NS ||
        (valid_dts && g->have_dts && dts - g->first_dts >= M4R1_WAIT_DTS) ||
        g->dropped >= M4R1_MAX_PACKETS ||
        bytes > M4R1_MAX_BYTES - g->bytes) {
        g->active = false;
        return M4R1_SOFTWARE;
    }
    g->dropped++;
    g->bytes += bytes;
    return M4R1_DROP;
}
#endif
