/* Experimental conservative H264 SPS classifier. No private FFmpeg API. */
#ifndef TVH_M3_SPS_H
#define TVH_M3_SPS_H
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

struct m3_bits { const uint8_t *p; size_t n, bit; bool bad; };
static unsigned m3_read(struct m3_bits *b, unsigned n)
{
    unsigned v = 0;
    if (n > 32 || b->bit > b->n * 8 || n > b->n * 8 - b->bit) {
        b->bad = true;
        return 0;
    }
    while (n--) {
        v = (v << 1) | ((b->p[b->bit / 8] >> (7 - b->bit % 8)) & 1);
        b->bit++;
    }
    return v;
}
static unsigned m3_ue(struct m3_bits *b)
{
    unsigned z = 0;
    while (!m3_read(b, 1)) {
        if (b->bad || ++z > 30) { b->bad = true; return 0; }
    }
    return ((1u << z) - 1) + m3_read(b, z);
}
static int m3_se(struct m3_bits *b)
{
    unsigned u = m3_ue(b);
    return u & 1 ? (int)((u + 1) / 2) : -(int)(u / 2);
}
/* -1 unknown, 0 keep gate, 1 non-MBAFF field-capable SPS. */
static int m3_sps(const uint8_t *p, size_t n)
{
    uint8_t rbsp[4096];
    size_t len = 0;
    unsigned zeros = 0;
    if (n < 5 || n > sizeof(rbsp) || (p[0] & 0x9f) != 7) return -1;
    for (size_t i = 1; i < n; i++) {
        unsigned v = p[i];
        if (zeros >= 2 && v == 3) {
            if (i + 1 >= n || p[i+1] > 3) return -1;
            zeros = 0;
            continue;
        }
        rbsp[len++] = v;
        zeros = v == 0 ? zeros + 1 : 0;
    }
    struct m3_bits b = {rbsp, len, 0, false};
    unsigned profile = m3_read(&b, 8);
    m3_read(&b, 8); m3_read(&b, 8);
    if (m3_ue(&b) > 31) return -1;
    switch (profile) {
    case 100: case 110: case 122: case 244: case 44: case 83:
    case 86: case 118: case 128: case 138: case 139: case 134:
    case 135: case 144: {
        unsigned chroma = m3_ue(&b);
        if (chroma > 3) return -1;
        if (chroma == 3) m3_read(&b, 1);
        if (m3_ue(&b) > 6 || m3_ue(&b) > 6) return -1;
        m3_read(&b, 1);
        if (m3_read(&b, 1)) {
            for (unsigned i = 0; i < (chroma == 3 ? 12u : 8u); i++) {
                if (!m3_read(&b, 1)) continue;
                int last = 8, next = 8;
                for (unsigned j = 0; j < (i < 6 ? 16u : 64u); j++) {
                    if (next) {
                        int delta = m3_se(&b);
                        if (b.bad || delta < -128 || delta > 127) return -1;
                        next = (last + delta + 256) % 256;
                    }
                    if (next) last = next;
                }
            }
        }
        break;
    }
    case 66: case 77: case 88: break;
    default: return -1;
    }
    if (m3_ue(&b) > 12) return -1;
    unsigned poc = m3_ue(&b);
    if (poc == 0) {
        if (m3_ue(&b) > 12) return -1;
    } else if (poc == 1) {
        m3_read(&b, 1); m3_se(&b); m3_se(&b);
        unsigned cycle = m3_ue(&b);
        if (cycle > 255) return -1;
        for (unsigned i = 0; i < cycle; i++) m3_se(&b);
    } else if (poc != 2) return -1;
    if (m3_ue(&b) > 16) return -1;
    m3_read(&b, 1);
    if (m3_ue(&b) > 65535 || m3_ue(&b) > 65535) return -1;
    unsigned frame = m3_read(&b, 1);
    unsigned mbaff = frame ? 0 : m3_read(&b, 1);
    m3_read(&b, 1); /* direct_8x8_inference_flag */
    if (m3_read(&b, 1)) for (int i = 0; i < 4; i++) m3_ue(&b);
    m3_read(&b, 1); /* vui_parameters_present_flag; VUI not classified */
    if (b.bad) return -1;
    return !frame && !mbaff;
}
static size_t m3_start(const uint8_t *p, size_t n, size_t from, size_t *prefix)
{
    for (size_t i = from; i + 2 < n; i++) {
        if (p[i] || p[i+1]) continue;
        if (p[i+2] == 1) { *prefix = 3; return i; }
        if (i+3 < n && !p[i+2] && p[i+3] == 1) { *prefix = 4; return i; }
    }
    return n;
}
static bool m3_non_mbaff_sps(const uint8_t *p, size_t n)
{
    if (!p || n < 5 || n > 65536) return false;
    unsigned seen = 0;
    if (p[0] == 1) {
        if (n < 7 || (p[4] & 0xfc) != 0xfc || (p[5] & 0xe0) != 0xe0) return false;
        size_t pos = 6;
        unsigned count = p[5] & 31;
        for (unsigned i = 0; i < count; i++) {
            if (n-pos < 2) return false;
            size_t len = ((size_t)p[pos] << 8) | p[pos+1]; pos += 2;
            if (len > n-pos || m3_sps(p+pos,len) != 1) return false;
            pos += len; seen++;
        }
        if (pos >= n) return false;
        unsigned pps = p[pos++];
        for (unsigned i = 0; i < pps; i++) {
            if (n-pos < 2) return false;
            size_t len = ((size_t)p[pos] << 8) | p[pos+1]; pos += 2;
            if (!len || len > n-pos || (p[pos] & 31) != 8) return false;
            pos += len;
        }
    } else {
        size_t pre = 0, at = m3_start(p,n,0,&pre);
        if (at == n) return false;
        for (size_t i=0;i<at;i++) if(p[i]) return false;
        while (at < n) {
            size_t begin = at + pre, nextpre = 0;
            size_t end = m3_start(p,n,begin,&nextpre);
            if (begin == end) return false;
            if ((p[begin] & 31) == 7) {
                if (m3_sps(p+begin,end-begin) != 1) return false;
                seen++;
            }
            at=end; pre=nextpre;
        }
    }
    return seen > 0;
}
#endif
