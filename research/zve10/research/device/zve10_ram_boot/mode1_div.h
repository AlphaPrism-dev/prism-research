// SPDX-License-Identifier: GPL-2.0
static uint32_t udiv64_32(uint64_t num, uint32_t den) {
    uint64_t rem = 0ULL;
    uint32_t quot = 0U;
    if (den == 0U) {
        return 0U;
    }
    for (int i = 63; i >= 0; --i) {
        rem = (rem << 1) | ((num >> i) & 1ULL);
        if (rem >= den) {
            rem -= den;
            if (i < 32) {
                quot |= (1U << i);
            }
        }
    }
    return quot;
}
