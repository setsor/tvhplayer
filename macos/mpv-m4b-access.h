/* M4-B: bounded Annex-B H.264 packet-prefix observer, NOT a decode validator. */
#ifndef TVH_M4B_ACCESS_H
#define TVH_M4B_ACCESS_H
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

struct m4b_bits { const uint8_t *p; size_t n, pos; unsigned zero, left, byte; bool bad; };
static inline unsigned m4b_byte(struct m4b_bits *b)
{
    if (b->pos >= b->n) { b->bad = true; return 0; }
    unsigned v = b->p[b->pos++];
    if (b->zero >= 2 && v == 3) {
        if (b->pos >= b->n || b->p[b->pos] > 3) { b->bad = true; return 0; }
        b->zero = 0; v = b->p[b->pos++];
    }
    b->zero = v ? 0 : b->zero + 1;
    return v;
}
static inline unsigned m4b_read(struct m4b_bits *b, unsigned n)
{
    unsigned v = 0;
    while (n-- && !b->bad) {
        if (!b->left) { b->byte = m4b_byte(b); b->left = 8; }
        v = (v << 1) | ((b->byte >> --b->left) & 1);
    }
    return v;
}
static inline unsigned m4b_ue(struct m4b_bits *b)
{
    unsigned z = 0;
    while (!m4b_read(b, 1)) {
        if (b->bad || ++z > 30) { b->bad = true; return 0; }
    }
    return (1u << z) - 1 + m4b_read(b, z);
}
static inline int m4b_se(struct m4b_bits *b)
{
    unsigned u = m4b_ue(b);
    return u & 1 ? (int)((u + 1) / 2) : -(int)(u / 2);
}
struct m4b_sps { bool seen, frame_only, mbaff; unsigned frame_bits; };
struct m4b_pps { bool seen; unsigned sps; };
struct m4b_state { struct m4b_sps sps[32]; struct m4b_pps pps[256]; };
enum m4b_kind { M4B_UNKNOWN, M4B_NON_VCL, M4B_DEPENDENT, M4B_INTRA, M4B_IDR, M4B_RECOVERY };
struct m4b_result {
    enum m4b_kind kind;
    int pps, sps, picture, frame_num, recovery, exact, broken;
    bool linked, mbaff, frame_only, intra_reference, aux_tail_ignored;
    unsigned vcl;
};
static inline const char *m4b_name(enum m4b_kind k)
{
    switch (k) {
    case M4B_NON_VCL: return "non-vcl";
    case M4B_DEPENDENT: return "dependent";
    case M4B_INTRA: return "intra-candidate";
    case M4B_IDR: return "idr";
    case M4B_RECOVERY: return "recovery-signaled";
    default: return "unknown";
    }
}
/* Structural prefix only. No assertion of full SPS/PPS, slice or AU validity. */
static inline bool m4b_sps_prefix(struct m4b_state *s, struct m4b_bits *b)
{
    unsigned profile = m4b_read(b, 8);
    m4b_read(b, 16);
    unsigned id = m4b_ue(b);
    if (b->bad || id >= 32) return false;
    switch (profile) {
    case 100: case 110: case 122: case 244: case 44: case 83:
    case 86: case 118: case 128: case 138: case 139: case 134:
    case 135: case 144: {
        unsigned chroma = m4b_ue(b);
        if (chroma > 3 || (chroma == 3 && m4b_read(b, 1))) return false;
        if (m4b_ue(b) > 6 || m4b_ue(b) > 6) return false;
        m4b_read(b, 1);
        if (m4b_read(b, 1)) {
            for (unsigned i = 0; i < (chroma == 3 ? 12u : 8u); i++) {
                if (!m4b_read(b, 1)) continue;
                int last = 8, next = 8;
                for (unsigned j = 0; j < (i < 6 ? 16u : 64u); j++) {
                    if (next) {
                        int delta = m4b_se(b);
                        if (b->bad || delta < -128 || delta > 127) return false;
                        next = (last + delta + 256) % 256;
                    }
                    if (next) last = next;
                }
            }
        }
        break;
    }
    case 66: case 77: case 88: break;
    default: return false;
    }
    unsigned fn = m4b_ue(b), poc = m4b_ue(b);
    if (fn > 12) return false;
    if (poc == 0) { if (m4b_ue(b) > 12) return false; }
    else if (poc == 1) {
        m4b_read(b, 1); m4b_se(b); m4b_se(b);
        unsigned cycle = m4b_ue(b);
        if (cycle > 255) return false;
        for (unsigned i = 0; i < cycle; i++) m4b_se(b);
    } else if (poc != 2) return false;
    if (m4b_ue(b) > 16) return false;
    m4b_read(b, 1);
    if (m4b_ue(b) > 65535 || m4b_ue(b) > 65535) return false;
    bool frame = m4b_read(b, 1), mbaff = !frame && m4b_read(b, 1);
    m4b_read(b, 1);
    if (m4b_read(b, 1)) for (unsigned i = 0; i < 4; i++) m4b_ue(b);
    m4b_read(b, 1);
    if (b->bad) return false;
    s->sps[id] = (struct m4b_sps){true, frame, mbaff, fn + 4};
    return true;
}
static inline bool m4b_pps_prefix(struct m4b_state *s, struct m4b_bits *b)
{
    unsigned pps = m4b_ue(b), sps = m4b_ue(b);
    m4b_read(b, 2);
    unsigned groups = m4b_ue(b);
    if (b->bad || pps >= 256 || sps >= 32 || groups) return false;
    s->pps[pps] = (struct m4b_pps){true, sps};
    return true;
}
static inline bool m4b_sei_policy(struct m4b_bits *b, struct m4b_result *r, bool allow_aux_tail)
{
    if (b->n > 65536) return false;
    bool complete_recovery0_here = false;
    while (b->pos < b->n && !b->bad) {
        unsigned type = 0, size = 0, v = m4b_byte(b);
        if (v == 128 && b->pos == b->n) return !b->bad;
        while (v == 255 && !b->bad) { type += v; v = m4b_byte(b); }
        type += v;
        do { v = m4b_byte(b); size += v; } while (v == 255 && !b->bad);
        if (b->bad) return false;
        /* Narrow opt-in: a complete recovery0 message in this very NAL
         * precedes the final registered user-data message (type 4).
         * Count actual unescaped bytes, not the EBSP length. No scanning
         * past the malformed tail, and never forgive invalid EPB syntax.
         * Accept only missing trailing bits or one missing payload byte. */
        if (allow_aux_tail && type == 4 && complete_recovery0_here) {
            struct m4b_bits tail = *b;
            size_t available = 0;
            while (tail.pos < tail.n && !tail.bad) {
                m4b_byte(&tail);
                available++;
            }
            if (!tail.bad && available && size &&
                (size == available || size == available + 1)) {
                r->aux_tail_ignored = true;
                b->pos = b->n;
                return true;
            }
        }
        if (size > b->n - b->pos) return false;
        if (type == 6) {
            uint8_t raw[16];
            if (!size || size > sizeof(raw) || r->recovery >= 0) return false;
            for (unsigned i = 0; i < size; i++) raw[i] = m4b_byte(b);
            /* Already unescaped bytes: recovery syntax needs only a small bit prefix.
             * Avoid interpreting emulation bytes a second time: cap UE to 16 bits. */
            unsigned bit = 0, z = 0, count = 0;
            while (bit < size * 8 && !(raw[bit / 8] & (128u >> (bit % 8)))) { bit++; z++; }
            if (b->bad || z > 16 || bit + 1 + z + 4 > size * 8) return false;
            bit++;
            for (unsigned i = 0; i < z; i++, bit++) count = (count << 1) | !!(raw[bit / 8] & (128u >> (bit % 8)));
            r->recovery = (int)((1u << z) - 1 + count);
            r->exact = !!(raw[bit / 8] & (128u >> (bit % 8))); bit++;
            r->broken = !!(raw[bit / 8] & (128u >> (bit % 8)));
            /* UE(0), exact flag, broken=0, changing_slice_group_idc=0,
             * payload_bit_equal_to_one and zero alignment. */
            complete_recovery0_here = size == 1 && (raw[0] & 0xbf) == 0x84;
        } else {
            for (unsigned i = 0; i < size && !b->bad; i++) m4b_byte(b);
        }
    }
    return false; /* missing rbsp_trailing_bits */
}
static inline size_t m4b_start(const uint8_t *p, size_t n, size_t at)
{
    for (; at + 2 < n; at++) if (!p[at] && !p[at+1] && p[at+2] == 1) return at;
    return n;
}
static inline struct m4b_result m4b_inspect_policy(struct m4b_state *s, const uint8_t *p, size_t n, bool allow_aux_tail)
{
    struct m4b_result r = {.pps=-1,.sps=-1,.picture=-1,.frame_num=-1,.recovery=-1,.exact=-1,.broken=-1};
    if (!p || n < 4 || n > 16u * 1024u * 1024u) goto invalid;
    size_t at = m4b_start(p,n,0);
    if (at == n) goto invalid; /* unsupported framing, e.g. avcC */
    for (size_t i = 0; i < at; i++) if (p[i]) goto invalid;
    bool intra = true, idr = false, reference = true;
    unsigned nals = 0;
    while (at < n) {
        size_t begin = at + 3, next = m4b_start(p,n,begin), end = next;
        while (end > begin && !p[end-1]) end--;
        if (++nals > 4096 || end <= begin || (p[begin] & 128)) goto invalid;
        unsigned type = p[begin] & 31, ref = (p[begin] >> 5) & 3;
        struct m4b_bits b = {.p=p+begin+1,.n=end-begin-1};
        if (type == 7 || type == 8) {
            if (r.vcl) goto invalid;
            if (!(type == 7 ? m4b_sps_prefix(s,&b) : m4b_pps_prefix(s,&b))) goto invalid;
        } else if (type == 6 && !r.vcl) {
            if (!m4b_sei_policy(&b,&r,allow_aux_tail)) goto invalid;
        } else if (type == 1 || type == 5) {
            unsigned mb=m4b_ue(&b), st=m4b_ue(&b), pid=m4b_ue(&b);
            if (b.bad || st > 9 || pid >= 256 || !s->pps[pid].seen) goto invalid;
            unsigned sid=s->pps[pid].sps;
            struct m4b_sps sp=s->sps[sid];
            if (!sp.seen) goto invalid;
            int fn=(int)m4b_read(&b,sp.frame_bits), picture=0;
            if (!sp.frame_only && m4b_read(&b,1)) picture=1+(int)m4b_read(&b,1);
            if (type == 5) m4b_ue(&b); /* idr_pic_id */
            if (b.bad || (!r.vcl && mb) || (r.vcl && (!mb || r.pps!=(int)pid || r.frame_num!=fn || r.picture!=picture || idr!=(type==5)))) goto invalid;
            if (type == 5 && (!ref || st%5!=2)) goto invalid;
            r.pps=(int)pid; r.sps=(int)sid; r.frame_num=fn; r.picture=picture;
            r.linked=true; r.frame_only=sp.frame_only; r.mbaff=sp.mbaff; r.vcl++;
            intra &= st%5==2; reference &= ref!=0; idr=type==5;
        } else if ((type>=2 && type<=4) || (type>=13 && type<=23) || type==0 || type>=24 || (type==9 && r.vcl)) goto invalid;
        at=next;
    }
    r.intra_reference = r.vcl && intra && reference;
    r.kind=!r.vcl ? M4B_NON_VCL : idr ? M4B_IDR : r.recovery>=0 ? M4B_RECOVERY : intra && reference ? M4B_INTRA : M4B_DEPENDENT;
    return r;
invalid:
    /* Conservative observer: do not reuse possibly stale parameter links. */
    memset(s,0,sizeof(*s));
    r.kind=M4B_UNKNOWN; r.linked=false;
    return r;
}
static inline struct m4b_result m4b_inspect(struct m4b_state *s, const uint8_t *p, size_t n)
{
    return m4b_inspect_policy(s,p,n,false);
}
#endif
