#ifndef ZVE10_DCF_EXTENT_H
#define ZVE10_DCF_EXTENT_H
#include <stdint.h>

/* ZV-E10 2.03 DMM roots 0x22 and 0x4ec hold the page-aligned
 * prefix ahead of the high-bank RAW strip. Never rebase a DMM address.
 * This bounds descriptors, it does not establish buffer ownership. */
static inline int dcf_prefix_extent(uint32_t index, uint32_t count,
                                    uint32_t addr, uint32_t bytes) {
    if (count < 4 || index >= 3 || !bytes || bytes > 0x100000u ||
        ((addr | bytes) & 4095u)) return 0;
    uint32_t lo = index ? 0x15800000u : 0x3e000000u;
    uint32_t hi = index ? 0x1a000000u : 0x40000000u;
    return addr >= lo && addr < hi && bytes <= hi - addr;
}
#endif
