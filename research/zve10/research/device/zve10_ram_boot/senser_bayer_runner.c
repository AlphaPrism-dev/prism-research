/* SPDX-License-Identifier: GPL-2.0 */
#include <stdint.h>
#include "bayer_sensor_tables.h"
#include "cxd90057_hw.h"

#define BAYER_DST_PA       0x25200000U
#define BAYER_DST_MAP_SIZE 0x00500000U
#define BAYER_M37_WIDTH    6048U
#define BAYER_M37_HEIGHT   4024U
#define BAYER_M37_BYTES    (BAYER_M37_WIDTH * BAYER_M37_HEIGHT * 2U)
#define BAYER_M37_TAIL     0x51a4b83eU

#define SEQ_PORT           0xfc088300U
#define SEQ_RUN            0xfc088e00U
#define SEQ_IRQ            0xfc088f00U
#define RDCW0_BASE         0xfc0a9200U
#define ISP0_AIF3_BASE     0xf3002380U
#define TIMER_READ_PA      0xf240310cU
#define BAYER_PSAVE_DDRC_B 0xf0105000U
#define PMU_BASE_PA        0xf290e000U
#define SYSTEM_DELAY_CACHE_PA 0x045d1888U /* av-cam SystemDelay.cpp, VA 0x645d1888 */

#define SYS_exit           1U
#define SYS_write          4U
#define SYS_open           5U
#define SYS_close          6U
#define SYS_unlink         10U
#define SYS_ioctl          54U
#define SYS_munmap         91U
#define SYS_nanosleep      162U
#define SYS_mmap2          192U
#define LINUX_EINTR        4

#define O_RDWR             2U
#define O_RDWR_SYNC        (2U | 0x101000U)
#define O_WR_CREATE_TRUNC  (1U | 0x40U | 0x200U)
#define PROT_RW            3U
#define MAP_SHARED         1U

struct linux_timespec {
    long tv_sec;
    long tv_nsec;
};

struct mmio_region {
    uint32_t pa_base;
    uint32_t size;
    volatile uint8_t *va;
};

static struct mmio_region regions[13];
static uint32_t mode1_dma_pa;
static int mode1_writer_may_be_active;
static uint32_t sa_usb3_max_frames = 300U;
static uint32_t seq_irqs = 0U;
static uint32_t seq_timeouts = 0U;

void *memset(void *dst, int c, unsigned int n) {
    volatile uint8_t *p = (volatile uint8_t *)dst;
    uint8_t b = (uint8_t)c;
    for (unsigned int i = 0U; i < n; ++i) {
        p[i] = b;
    }
    return dst;
}

static inline int32_t sys_call1(uint32_t nr, uint32_t a0) {
    register uint32_t r0 __asm__("r0") = a0;
    register uint32_t r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r7) : "memory");
    return (int32_t)r0;
}

static inline int32_t sys_call2(uint32_t nr, uint32_t a0, uint32_t a1) {
    register uint32_t r0 __asm__("r0") = a0;
    register uint32_t r1 __asm__("r1") = a1;
    register uint32_t r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r7) : "memory");
    return (int32_t)r0;
}

static inline int32_t sys_call3(uint32_t nr, uint32_t a0, uint32_t a1, uint32_t a2) {
    register uint32_t r0 __asm__("r0") = a0;
    register uint32_t r1 __asm__("r1") = a1;
    register uint32_t r2 __asm__("r2") = a2;
    register uint32_t r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return (int32_t)r0;
}

static inline int32_t sys_call6(uint32_t nr, uint32_t a0, uint32_t a1, uint32_t a2,
                                uint32_t a3, uint32_t a4, uint32_t a5) {
    register uint32_t r0 __asm__("r0") = a0;
    register uint32_t r1 __asm__("r1") = a1;
    register uint32_t r2 __asm__("r2") = a2;
    register uint32_t r3 __asm__("r3") = a3;
    register uint32_t r4 __asm__("r4") = a4;
    register uint32_t r5 __asm__("r5") = a5;
    register uint32_t r7 __asm__("r7") = nr;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r3), "r"(r4), "r"(r5), "r"(r7) : "memory");
    return (int32_t)r0;
}

static uint32_t write_all(int32_t fd, const void *buf, uint32_t len) {
    const uint8_t *p = (const uint8_t *)buf;
    uint32_t sent = 0U;
    while (sent < len) {
        int32_t n = sys_call3(SYS_write, (uint32_t)fd, (uint32_t)(uintptr_t)(p + sent), len - sent);
        if (n <= 0) {
            break;
        }
        sent += (uint32_t)n;
    }
    return sent;
}

static void prints(const char *s) {
    uint32_t n = 0U;
    while (s[n]) {
        ++n;
    }
    write_all(1, s, n);
}

static void print_hex8(uint32_t v) {
    static const char hex[] = "0123456789abcdef";
    char buf[8];
    for (uint32_t i = 0U; i < 8U; ++i) {
        buf[i] = hex[(v >> (28U - i * 4U)) & 15U];
    }
    write_all(1, buf, 8U);
}

static void print_dec(uint32_t v) {
    char buf[12];
    uint32_t pos = 0U;
    if (v == 0U) {
        prints("0");
        return;
    }
    while (v > 0U) {
        buf[pos++] = (char)('0' + (v % 10U));
        v /= 10U;
    }
    for (uint32_t i = 0U; i < pos / 2U; ++i) {
        char tmp = buf[i];
        buf[i] = buf[pos - 1U - i];
        buf[pos - 1U - i] = tmp;
    }
    write_all(1, buf, pos);
}

#include "mode1_div.h"

static void die(const char *msg, int32_t err) {
    prints("ERR: ");
    prints(msg);
    prints(" rc=0x");
    print_hex8((uint32_t)err);
    prints("\n");
    sys_call1(SYS_exit, 1U);
}

static int str_eq(const char *a, const char *b) {
    while (*a && *b && *a == *b) {
        ++a;
        ++b;
    }
    return *a == '\0' && *b == '\0';
}

static inline void dsb(void) {
    __asm__ volatile("dsb sy" ::: "memory");
}

static inline uint32_t r32(uint32_t pa);
static int sim_timer_delays;
static int sleep_us(uint32_t us) {
    if (sim_timer_delays) {
        uint32_t start = r32(TIMER_READ_PA);
        while (r32(TIMER_READ_PA) - start < 2U*us) {}
        return 1;
    }
    struct linux_timespec req;
    struct linux_timespec remaining;
    int32_t result;

    req.tv_sec = (long)(us / 1000000U);
    req.tv_nsec = (long)((us % 1000000U) * 1000U);
    do {
        result = sys_call2(SYS_nanosleep, (uint32_t)(uintptr_t)&req,
                           (uint32_t)(uintptr_t)&remaining);
        if (result == -LINUX_EINTR) {
            req = remaining;
        }
    } while (result == -LINUX_EINTR);
    return result == 0;
}

static void delay_us(uint32_t us) {
    (void)sleep_us(us);
}

static void init_regions(int32_t fd, int use_legacy_destination) {
    static const uint32_t cfg[13][2] = {
        { 0xf2403000U, 0x00001000U },
        { 0xf2900000U, 0x00040000U },
        { 0xf2a00000U, 0x00040000U },
        { 0xf3120000U, 0x00004000U },
        { 0xfc000000U, 0x00100000U },
        { BAYER_DST_PA, BAYER_DST_MAP_SIZE },
        { BAYER_PSAVE_DDRC_B, 0x00001000U },
        { 0xf3000000U, 0x00040000U },
        { 0xf3e00000U, 0x00001000U },
        { 0x0426b000U, 0x003f0000U },
        { 0xf3400000U, 0x00004000U },
        { 0xf3100000U, 0x00001000U },
        { 0xf2804000U, 0x00004000U },
    };
    for (uint32_t i = 0U; i < 13U; ++i) {
        if (i == 5U && !use_legacy_destination) {
            continue;
        }
        uint32_t pa = cfg[i][0];
        uint32_t sz = cfg[i][1];
        int32_t va = sys_call6(SYS_mmap2, 0U, sz, PROT_RW, MAP_SHARED, (uint32_t)fd, pa >> 12);
        if (va < 0 && va >= -4095) {
            prints("mmap fail pa=0x");
            print_hex8(pa);
            prints(" ");
            die("mmap2", va);
        }
        regions[i].pa_base = pa;
        regions[i].size = sz;
        regions[i].va = (volatile uint8_t *)(uintptr_t)(uint32_t)va;
    }
}

#ifdef SENSER_DMM
extern void *dlopen(const char *name, int flags);
extern void *dlsym(void *library, const char *name);
extern int dlclose(void *library);
extern char *dlerror(void);

/* DmmCh returns the handle and first extent in a 24-byte completion. */
struct dmm_completion {
    uint16_t command;
    int16_t status;
    uint16_t handle;
    uint16_t queue;
    uint16_t extent_count;
    uint16_t reserved;
    uint32_t type;
    uint32_t address;
    uint32_t size;
};
_Static_assert(sizeof(struct dmm_completion) == 24U, "DMM completion ABI");

static struct {
    uint32_t vtable;
    uint32_t reply_queue;
    uint32_t channel_storage[62];
} dmm_channel __attribute__((aligned(8)));
static void *dmm_library;
static uint16_t dmm_handle;
static uint32_t dmm_map_base;
static uint32_t dmm_map_size;
static void (*dmm_destruct)(void *);
static int (*dmm_free)(void *, struct dmm_completion *, uint16_t, uint16_t);

/* DmmConfig rules for single extents that hold the entire Mode-1 frame.
 * Try each configured type only after a definitive no-allocation reply. */
static const uint32_t bayer_dmm_types[] = {0x2b0U, 0x94c69U, 0x2f4U};

static int open_capture_destination(int map_buffer, int still) {
    static const uint32_t still_dmm_type[] = {0x347U};
    const uint32_t *types = still ? still_dmm_type : bayer_dmm_types;
    uint32_t type_count = still ? 1U : sizeof(bayer_dmm_types) / sizeof(bayer_dmm_types[0]);
    uint32_t bytes = still ? BAYER_M37_BYTES : BAYER_LIVE_FRAME_BYTES;
    dmm_library = dlopen("/usr/lib/libBizFw.so", 1); /* RTLD_LAZY: unrelated dataflow PLT calls use im.elf symbols. */
    if (!dmm_library) {
        const char *error = dlerror();
        prints("DMM could not load libBizFw.so");
        if (error) {
            prints(" ");
            prints(error);
        }
        prints("\n");
        return 0;
    }
    void (*construct)(void *, uint16_t) =
        dlsym(dmm_library, "_ZN17OBJAVBBCBASECLASS5DmmChC1Et");
    void (*destruct)(void *) =
        dlsym(dmm_library, "_ZN17OBJAVBBCBASECLASS5DmmChD1Ev");
    int (*alloc_new)(void *, struct dmm_completion *, uint32_t, uint16_t, uint32_t) =
        dlsym(dmm_library, "_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj");
    dmm_free = dlsym(dmm_library, "_ZN17OBJAVBBCBASECLASS5DmmCh4freeEP18dmm_comp_free_unittt");
    if (!construct || !destruct || !alloc_new || !dmm_free) {
        prints("DMM native entry point unavailable\n");
        return 0;
    }

    construct(&dmm_channel, 1U);
    dmm_destruct = destruct;
    if (dmm_channel.reply_queue == 0U) {
        prints("DMM private reply queue unavailable\n");
        return 0;
    }
    struct dmm_completion reply = {0};
    for (uint32_t i = 0U; i < type_count; ++i) {
        uint32_t type = types[i];
        reply = (struct dmm_completion){0};
        int rc = alloc_new(&dmm_channel, &reply, type, 1U, 0U);
        prints("DMM alloc type="); print_hex8(type);
        prints(" rc="); print_hex8((uint32_t)rc);
        prints(" cmd="); print_hex8(reply.command);
        prints(" status="); print_hex8((uint32_t)(int32_t)reply.status);
        prints(" handle="); print_hex8(reply.handle);
        prints(" extents="); print_hex8(reply.extent_count);
        prints(" pa="); print_hex8(reply.address);
        prints(" bytes="); print_hex8(reply.size); prints("\n");

        if (rc || reply.command != 0x8001U || reply.type != type ||
            reply.queue != (uint16_t)dmm_channel.reply_queue) {
            return 0;
        }
        if (reply.status < 0 && reply.handle == UINT16_MAX && !reply.extent_count) {
            continue;
        }
        if (reply.status != 0 || !reply.handle || reply.handle == UINT16_MAX) {
            return 0;
        }
        dmm_handle = reply.handle;
        break;
    }
    if (!dmm_handle) {
        return 0;
    }
    if (reply.extent_count != 1U || reply.address < 0x1000U ||
        reply.address >= 0x40000000U || (reply.address & 7U) ||
        reply.size < bytes || reply.size > 0x40000000U - reply.address) {
        prints("DMM allocation does not contain one usable DDR span\n");
        return 0;
    }
    if (!map_buffer) {
        return 1;
    }

    uint32_t offset = reply.address & 4095U;
    uint32_t map_size = (offset + bytes + 4095U) & ~4095U;
    int32_t fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)"/dev/mem", O_RDWR_SYNC);
    if (fd < 0) {
        prints("DMM could not open the DMA mapping\n");
        return 0;
    }
    int32_t addr = sys_call6(SYS_mmap2, 0U, map_size, PROT_RW, MAP_SHARED,
                              (uint32_t)fd, reply.address >> 12);
    sys_call1(SYS_close, (uint32_t)fd);
    if (addr < 0 && addr >= -4095) {
        prints("DMM could not map the DMA extent\n");
        return 0;
    }
    dmm_map_base = (uint32_t)addr;
    dmm_map_size = map_size;
    regions[5].va = (volatile uint8_t *)(uintptr_t)(dmm_map_base + offset);
    mode1_dma_pa = reply.address;
    return 1;
}

static int close_capture_destination(void) {
    int rc = 0;
    if (dmm_map_size && sys_call2(SYS_munmap, dmm_map_base, dmm_map_size) < 0) {
        prints("DMM could not unmap the DMA extent\n");
        return 4;
    }
    if (dmm_handle && mode1_writer_may_be_active) {
        prints("DMM allocation retained because writer idle was not verified\n");
        rc = 4;
    } else if (dmm_handle) {
        struct dmm_completion reply = {0};
        int result = dmm_free(&dmm_channel, &reply, dmm_handle, 2U);
        prints("DMM free rc="); print_hex8((uint32_t)result);
        prints(" cmd="); print_hex8(reply.command);
        prints(" status="); print_hex8((uint32_t)(int32_t)reply.status);
        prints(" handle="); print_hex8(reply.handle); prints("\n");
        if (result || reply.command != 0x8004U || reply.status != 0 ||
            reply.handle != dmm_handle || reply.queue != (uint16_t)dmm_channel.reply_queue) {
            rc = 4;
        }
    }
    if (dmm_destruct) {
        dmm_destruct(&dmm_channel);
    }
    if (dmm_library) {
        dlclose(dmm_library);
    }
    return rc;
}
#else
struct dmm_completion {
    uint16_t command;
    int16_t status;
    uint16_t handle;
    uint16_t queue;
    uint16_t extent_count;
    uint16_t reserved;
    uint32_t type;
    uint32_t address;
    uint32_t size;
};
static void *dmm_library;
static uint16_t dmm_handle;
static uint32_t dmm_map_base;
static uint32_t dmm_map_size;
static void (*dmm_destruct)(void *);
static int (*dmm_free)(void *, struct dmm_completion *, uint16_t, uint16_t);
static int open_capture_destination(int map_buffer, int still) {
    (void)map_buffer;
    (void)still;
    prints("Capture requires the Senser DMM build\n");
    return 0;
}

static int close_capture_destination(void) {
    return 0;
}
#endif

static volatile uint32_t *reg_ptr(uint32_t pa) {
    for (uint32_t i = 0U; i < 13U; ++i) {
        if (i == 5U) {
            continue;
        }
        if (pa >= regions[i].pa_base && (pa - regions[i].pa_base) <= (regions[i].size - 4U)) {
            return (volatile uint32_t *)(regions[i].va + (pa - regions[i].pa_base));
        }
    }
    prints("unmapped pa=0x");
    print_hex8(pa);
    prints("\n");
    sys_call1(SYS_exit, 2U);
    return (volatile uint32_t *)0;
}

static inline uint32_t r32(uint32_t pa) {
    return *reg_ptr(pa);
}

static inline void w32(uint32_t pa, uint32_t val) {
    *reg_ptr(pa) = val;
}

static void write_table(const struct bayer_reg_op *ops, uint32_t count, uint32_t patch_dst_pa) {
    for (uint32_t i = 0U; i < count; ++i) {
        uint32_t addr = ops[i].addr;
        uint32_t val = (addr == BAYER_RDCW0_BASE_REG && patch_dst_pa) ? patch_dst_pa : ops[i].value;
        w32(addr, val);
    }
    dsb();
}

#define WRITE_TABLE(tbl, dst) write_table((tbl), (uint32_t)(sizeof(tbl) / sizeof((tbl)[0])), (dst))

#include "mode1_sensor_io.h"
#ifdef MOVIE_LINK
#include "b5_link.h"
#endif

static void print_poll_sample(uint32_t idx) {
    prints("S");
    print_dec(idx);
    prints(" W0=");
    print_hex8(r32(RDCW0_BASE + 4U));
    prints(" C=");
    print_hex8(r32(RDCW0_BASE + 0x10U));
    prints(" ERR=");
    print_hex8(r32(RDCW0_BASE + 8U));
    prints(" I=");
    print_dec(seq_irqs);
    prints(" T=");
    print_dec(seq_timeouts);
    prints(" SQ=");
    print_hex8(r32(SEQ_PORT));
    prints(":");
    print_hex8(r32(SEQ_RUN));
    prints(":");
    print_hex8(r32(SEQ_IRQ + 4U));
    prints(" SL=");
    print_hex8(r32(0xfc0f0000U));
    prints(":");
    print_hex8(r32(0xfc0f0050U));
    prints(":");
    print_hex8(r32(0xfc029028U));
    prints(" DF=");
    print_hex8(r32(0xfc0a0014U));
    prints(":");
    print_hex8(r32(0xfc0a002cU));
    prints(" ST=");
    print_hex8(r32(0xfc02a040U));
    prints(":");
    print_hex8(r32(0xfc0a1110U));
    prints(":");
    print_hex8(r32(0xfc0a1210U));
    prints(":");
    print_hex8(r32(0xfc098808U));
    prints(" R=");
    print_hex8(r32(SEQ_IRQ));
    prints("\n");
}

static void dump_reg_list(const char *tag, const char *label, const uint32_t *addrs, uint32_t count) {
    prints(tag);
    prints(" ");
    prints(label);
    for (uint32_t i = 0U; i < count; ++i) {
        prints(" ");
        print_hex8(r32(addrs[i]));
    }
    prints("\n");
}

static uint32_t slv_p0[0xc0U];

static void dump_nonzero_range(const char *tag, const char *label, uint32_t start, uint32_t end) {
    prints(tag);
    prints(" ");
    prints(label);
    for (uint32_t a = start; a <= end; a += 4U) {
        uint32_t v = r32(a);
        if (v != 0U) {
            prints(" ");
            print_hex8(a);
            prints("=");
            print_hex8(v);
        }
    }
    prints("\n");
}

static void dump_regs_bin(const char *path) {
    static const uint32_t ranges[][2] = {
        {0xf2900000U, 0x0100U}, {0xf290e000U, 0x0040U}, {0xf2910000U, 0x0080U},
        {0xf2910a00U, 0x0050U}, {0xf2911200U, 0x0060U}, {0xf2912000U, 0x0080U},
        {0xf2912a00U, 0x0080U}, {0xf2913200U, 0x0060U}, {0xf2914000U, 0x0040U},
        {0xf2915100U, 0x0060U}, {0xf292a000U, 0x0100U}, {0xf292b000U, 0x0040U},
        {0xf292e000U, 0x0050U}, {0xf2931000U, 0x0180U}, {0xf2932000U, 0x0100U},
        {0xf2932400U, 0x0020U}, {0xf2a00000U, 0x0100U}, {0xf2a01000U, 0x01a0U},
        {0xf2a10000U, 0x0040U}, {0xf2a11000U, 0x0180U}, {0xf2a12000U, 0x0180U},
        {0xf2a20000U, 0x0040U}, {0xf2a21000U, 0x0140U}, {0xf2a22000U, 0x0120U},
        {0xf2a30000U, 0x0100U}, {0xf2a31000U, 0x01c0U}, {0xf2a32000U, 0x01c0U},
        {0xfc01c000U, 0x0200U}, {0xfc01e000U, 0x0040U}, {0xfc01e100U, 0x0080U},
        {0xfc01f000U, 0x0200U}, {0xfc020000U, 0x0200U}, {0xfc021000U, 0x0100U},
        {0xfc029000U, 0x0080U}, {0xfc02a000U, 0x0100U}, {0xfc02b000U, 0x0040U},
        {0xfc02bc00U, 0x0040U}, {0xfc02c000U, 0x0220U}, {0xfc02c800U, 0x0060U},
        {0xfc02cf00U, 0x0060U}, {0xfc02d000U, 0x0080U}, {0xfc030000U, 0x0040U},
        {0xfc0300e0U, 0x0020U},
        {0xfc080000U, 0x0140U}, {0xfc098000U, 0x0040U}, {0xfc098200U, 0x0100U},
        {0xfc098800U, 0x0040U}, {0xfc098900U, 0x0040U}, {0xfc099100U, 0x0060U},
        {0xfc0a0000U, 0x0220U}, {0xfc0a0220U, 0x01e0U}, {0xfc0a0400U, 0x0200U},
        {0xfc0a1100U, 0x0100U}, {0xfc0a1200U, 0x0100U}, {0xfc0a1300U, 0x0100U},
        {0xfc0a1400U, 0x0100U}, {0xfc0a1500U, 0x0080U},
        {0xfc010000U, 0x0040U}, {0xfc01f200U, 0x0200U},
        {0xfc088e00U, 0x0040U}, {0xfc099a00U, 0x0040U},
        {0xfc0a3000U, 0x0040U},
        {0xfc0a3200U, 0x0040U}, {0xfc0a3900U, 0x0200U}, {0xfc0a4200U, 0x0040U},
        {0xfc0a4900U, 0x0200U}, {0xfc0a8000U, 0x0200U}, {0xfc0a9000U, 0x0200U},
        {0xfc098840U, 0x00c0U}, {0xfc098940U, 0x00c0U},
        {0xfc0a7000U, 0x0100U}, {0xfc0a9200U, 0x0100U}, {0xfc0ad600U, 0x0080U}, {0xfc0f0000U, 0x0200U},
        {0xf2403000U, 0x0400U}, {0xf2403400U, 0x0400U}, {0xf2403800U, 0x0400U},
        {0xf2403c00U, 0x0400U},
        {0xf3000000U, 0x0200U}, {0xf3002000U, 0x0400U},
        {0xf3100000U, 0x0100U},
        {0xf3120000U, 0x0200U}, {0xf3120200U, 0x0200U}, {0xf3122000U, 0x0200U}, {0xf3123000U, 0x0200U},
        {0xf3400000U, 0x0400U}, {0xf3400400U, 0x0400U}, {0xf3400800U, 0x0400U},
        {0xf3400c00U, 0x0400U}, {0xf3402000U, 0x0240U},
        {0xf3e00000U, 0x0200U},
        {0xfc000000U, 0x0100U}, {0xfc001000U, 0x0100U}, {0xfc00a000U, 0x0100U},
        {0xfc036d00U, 0x0100U}, {0xfc038000U, 0x0200U},
        {0xfc088000U, 0x0400U}, {0xfc088800U, 0x0200U}, {0xfc088e40U, 0x01c0U},
        {0xfc0a0500U, 0x0100U}, {0xfc0a1b80U, 0x0100U},
        {0xfc0a2500U, 0x0080U}, {0xfc0ab500U, 0x0080U},
        {0x0426b1c0U, 0x0080U}, {0x0426b384U, 0x0400U}, {0x0426b784U, 0x0040U},
        {0x0449ace0U, 0x0040U}, {0x04618600U, 0x0380U},
    };
    int32_t fd = sys_call3(SYS_open, (uint32_t)(uintptr_t)path, O_WR_CREATE_TRUNC, 0644U);
    if (fd < 0) {
        return;
    }
    uint32_t rec[512];
    for (uint32_t i = 0U; i < (uint32_t)(sizeof(ranges) / sizeof(ranges[0])); ++i) {
        uint32_t cnt = ranges[i][1] >> 2;
        for (uint32_t k = 0U; k < cnt; ++k) {
            uint32_t a = ranges[i][0] + (k << 2);
            rec[2U * k] = a;
            rec[2U * k + 1U] = r32(a);
        }
        write_all(fd, rec, cnt * 8U);
    }
    sys_call1(SYS_close, (uint32_t)fd);
}

static void dump_pipeline(const char *tag) {
    static const uint32_t dfe_addrs[] = {
        0xfc0a0000U, 0xfc0a0010U, 0xfc0a0014U, 0xfc0a0028U, 0xfc0a002cU,
        0xfc0a0500U, 0xfc0a0504U, 0xfc0a0560U, 0xfc0a0564U,
    };
    static const uint32_t sgc_addrs[] = {
        0xfc0a1100U, 0xfc0a1110U, 0xfc0a1200U, 0xfc0a1210U,
        0xfc0a1300U, 0xfc0a1310U, 0xfc0a1400U, 0xfc0a1410U,
    };
    static const uint32_t w0_addrs[] = {
        0xfc0a9200U, 0xfc0a9204U, 0xfc0a9208U, 0xfc0a9210U,
        0xfc0a9220U, 0xfc0a9224U, 0xfc0a9228U, 0xfc0a922cU,
    };
    static const uint32_t fmt_addrs[] = {
        0xfc0a8900U, 0xfc0a8904U, 0xfc0a8908U, 0xfc0a890cU,
        0xfc0a8910U, 0xfc0a8914U, 0xfc0a8918U, 0xfc0a891cU,
        0xfc0a9000U, 0xfc0a9280U, 0xfc0a9284U, 0xfc0a9290U,
    };
    dump_reg_list(tag, "DFE:", dfe_addrs, (uint32_t)(sizeof(dfe_addrs) / sizeof(dfe_addrs[0])));
    dump_reg_list(tag, "SGC:", sgc_addrs, (uint32_t)(sizeof(sgc_addrs) / sizeof(sgc_addrs[0])));
    dump_reg_list(tag, "W0R:", w0_addrs, (uint32_t)(sizeof(w0_addrs) / sizeof(w0_addrs[0])));
    dump_reg_list(tag, "FMT:", fmt_addrs, (uint32_t)(sizeof(fmt_addrs) / sizeof(fmt_addrs[0])));
    if (tag[1] == '0') {
        prints(tag);
        prints(" SLV:");
        for (uint32_t i = 0U; i < 0xc0U; ++i) {
            uint32_t a = 0xfc0f0000U + i * 4U;
            uint32_t v = r32(a);
            slv_p0[i] = v;
            if (a >= 0xfc0f0070U && v != 0U) {
                prints(" ");
                print_hex8(a);
                prints("=");
                print_hex8(v);
            }
        }
        prints("\n");
        dump_nonzero_range(tag, "SL0:", 0xfc0f0000U, 0xfc0f006cU);
        dump_nonzero_range(tag, "TOP:", 0xfc0a0040U, 0xfc0a05fcU);
        dump_nonzero_range(tag, "SIF:", 0xfc0a3000U, 0xfc0a3340U);
        dump_nonzero_range(tag, "W0P:", 0xfc0a8000U, 0xfc0a8930U);
        dump_nonzero_range(tag, "RDC:", 0xfc0a9000U, 0xfc0a91fcU);
        dump_nonzero_range(tag, "AIF:", 0xfc0a9200U, 0xfc0a95fcU);
        dump_nonzero_range(tag, "FOP:", 0xfc0ad600U, 0xfc0ad65cU);
        dump_nonzero_range(tag, "WIN:", 0xfc0a1c00U, 0xfc0a1c7cU);
        dump_nonzero_range(tag, "SG1:", 0xfc0a1200U, 0xfc0a12ccU);
        dump_nonzero_range(tag, "SG2:", 0xfc0a1300U, 0xfc0a13ecU);
        prints(tag);
        prints(" MON:");
        for (uint32_t k = 0U; k < 5U; ++k) {
            if (k > 0U) {
                delay_us(10000U);
            }
            prints(" [");
            print_hex8(r32(0xfc0f00b0U));
            prints("/");
            print_hex8(r32(0xfc0f00b4U));
            prints("/");
            print_hex8(r32(0xfc0f00b8U));
            prints("|");
            print_hex8(r32(0xfc0f01b0U));
            prints("/");
            print_hex8(r32(0xfc0f01b4U));
            prints("/");
            print_hex8(r32(0xfc0f01b8U));
            prints("|");
            print_hex8(r32(0xfc0a0010U));
            prints("]");
        }
        prints("\n");
    } else if (tag[1] == '4') {
        uint32_t chg = 0U;
        prints(tag);
        prints(" SLV_CHG:");
        for (uint32_t i = 0U; i < 0xc0U; ++i) {
            uint32_t a = 0xfc0f0000U + i * 4U;
            uint32_t v = r32(a);
            if (v != slv_p0[i]) {
                prints(" ");
                print_hex8(a);
                prints("=");
                print_hex8(slv_p0[i]);
                prints("->");
                print_hex8(v);
                chg++;
            }
        }
        if (chg == 0U) {
            prints(" (none)");
        }
        prints("\n");
    }
}

static int dump_file(const char *path, const uint8_t *buf, uint32_t len) {
    int32_t fd = sys_call3(SYS_open, (uint32_t)(uintptr_t)path, O_WR_CREATE_TRUNC, 0x1a4U);
    if (fd < 0) {
        prints("WARN: open dump failed rc=0x");
        print_hex8((uint32_t)fd);
        prints("\n");
        return 0;
    }
    uint32_t written = write_all(fd, buf, len);
    int32_t close_status = sys_call1(SYS_close, (uint32_t)fd);
    if (written != len || close_status != 0) {
        prints("WARN: incomplete RAW dump bytes=");
        print_dec(written);
        prints("\n");
        return 0;
    }
    prints("SAVED ");
    prints(path);
    prints(" bytes=");
    print_dec(len);
    prints("\n");
    return 1;
}

static uint32_t analyze_and_maybe_dump(const char *dump_path, uint32_t width,
                                      uint32_t height, uint32_t stride) {
    const volatile uint16_t *pix = (const volatile uint16_t *)regions[5].va;
    uint32_t nonzero = 0U;
    uint16_t pmin[4];
    uint16_t pmax[4];
    uint64_t psum[4];
    uint32_t pcnt[4];

    for (uint32_t k = 0U; k < 4U; ++k) {
        pmin[k] = 0xFFFFU;
        pmax[k] = 0U;
        psum[k] = 0ULL;
        pcnt[k] = 0U;
    }

    for (uint32_t y = 0U; y < height; ++y) {
        uint32_t row = y * stride;
        uint32_t ybit = (y & 1U) << 1;
        for (uint32_t x = 0U; x < width; ++x) {
            uint16_t v = pix[row + x];
            uint32_t ph = ybit | (x & 1U);
            if (v != 0U) {
                nonzero++;
            }
            if (v < pmin[ph]) {
                pmin[ph] = v;
            }
            if (v > pmax[ph]) {
                pmax[ph] = v;
            }
            psum[ph] += v;
            pcnt[ph]++;
        }
    }

    prints("PIX nonzero=");
    print_dec(nonzero);
    for (uint32_t k = 0U; k < 4U; ++k) {
        prints(" p");
        print_dec(k);
        prints("=");
        print_dec(pmin[k]);
        prints("/");
        print_dec(udiv64_32(psum[k], pcnt[k]));
        prints("/");
        print_dec(pmax[k]);
    }
    prints("\n");

    if (nonzero > 0U && dump_path) {
        dump_file(dump_path, (const uint8_t *)(uintptr_t)regions[5].va, stride * height * 2U);
    }
    return nonzero;
}

static void clear_dst_buf(uint32_t bytes) {
    volatile uint32_t *p = (volatile uint32_t *)regions[5].va;
    uint32_t words = bytes / 4U;
    for (uint32_t i = 0U; i < words; ++i) {
        p[i] = 0U;
    }
    dsb();
}

static int stop_rdcw0(void) {
    w32(RDCW0_BASE + 4U, r32(RDCW0_BASE + 4U) & ~1U);
    w32(RDCW0_BASE, r32(RDCW0_BASE) & ~1U);
    w32(RDCW0_BASE + 4U, r32(RDCW0_BASE + 4U) | (1U << 30));
    dsb();
    for (uint32_t i = 0U; i < 10000U; ++i) {
        if ((r32(RDCW0_BASE + 4U) & (1U << 31)) == 0U) {
            break;
        }
    }
    if ((r32(RDCW0_BASE + 4U) & (1U << 31)) != 0U) {
        w32(0xfc0a9000U, 4U);
        dsb();
        w32(0xfc0a9000U, 2U);
        dsb();
    }
    return (r32(RDCW0_BASE + 4U) & (1U << 31)) == 0U;
}

static int is_ptr_like(uint32_t v) {
    return (v >= 0xc0000000U && v <= 0xcfffffffU) || (v >= 0x63000000U && v <= 0x64ffffffU);
}

static int run_check(void) {
    const volatile uint32_t *mem = (const volatile uint32_t *)regions[5].va;
    uint32_t nz = 0U;
    uint32_t snap[64];
    uint32_t changed = 0U;
    uint32_t ptr_like = 0U;
    prints("CHECK 25200000:");
    for (uint32_t i = 0U; i < 16U; ++i) {
        uint32_t v = mem[i];
        if (v != 0U) {
            nz++;
        }
        prints(" ");
        print_hex8(v);
    }
    prints("\nREGS");
    static const uint32_t addrs[] = {
        0xf290e004U, 0xf290e008U, 0xfc020028U, 0xfc021024U,
        0xfc029008U, 0xfc029028U, 0xfc088e00U,
        0xfc0a9200U, 0xfc0a9204U, 0xfc0a9210U,
    };
    for (uint32_t i = 0U; i < (uint32_t)(sizeof(addrs) / sizeof(addrs[0])); ++i) {
        prints(" ");
        print_hex8(addrs[i]);
        prints("=");
        print_hex8(r32(addrs[i]));
    }
    for (uint32_t i = 0U; i < 64U; ++i) {
        snap[i] = mem[i * 0x5000U];
    }
    delay_us(50000U);
    for (uint32_t i = 0U; i < 64U; ++i) {
        uint32_t v2 = mem[i * 0x5000U];
        if (v2 != snap[i]) {
            changed++;
        }
        if (is_ptr_like(snap[i]) || is_ptr_like(v2)) {
            ptr_like++;
        }
    }
    prints("\nCHECK_NZ=");
    print_dec(nz);
    prints(" CHECK_CHANGED=");
    print_dec(changed);
    prints(" CHECK_PTR=");
    print_dec(ptr_like);
    prints("\n");
    return (changed > 0U || ptr_like >= 8U) ? 2 : 0;
}

static void psave_imager_wake(void) {
    prints("PSAVE_PRE dd68=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x68U));
    prints(" dd90=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x90U));
    prints(" dd138=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x138U));
    prints(" dd148=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x148U));
    prints("\n");

    for (uint32_t i = 0U; i < 100000U; ++i) {
        if ((r32(BAYER_PSAVE_DDRC_B + 0xa0U) & 0x01000000U) != 0U &&
            (r32(BAYER_PSAVE_DDRC_B + 0xa4U) & 1U) != 0U) {
            break;
        }
    }
    w32(BAYER_PSAVE_DDRC_B + 0x138U, r32(BAYER_PSAVE_DDRC_B + 0x138U) | 0x300U);
    dsb();

    for (uint32_t i = 0U; i < 100000U; ++i) {
        uint32_t st = r32(BAYER_PSAVE_DDRC_B + 0x148U);
        if ((st & 0x20000000U) != 0U && (st & 0x00200000U) != 0U) {
            break;
        }
    }
    w32(BAYER_PSAVE_DDRC_B + 0x14cU, 0x1fffffffU);
    w32(BAYER_PSAVE_DDRC_B + 0x68U, r32(BAYER_PSAVE_DDRC_B + 0x68U) & ~0x10000U);
    dsb();

    w32(BAYER_PSAVE_DDRC_B + 0x218U, 0U);
    w32(BAYER_PSAVE_DDRC_B + 0x118U, 0U);
    dsb();

    w32(BAYER_PSAVE_DDRC_B + 0x90U, 0x26U);
    dsb();
    for (uint32_t i = 0U; i < 100000U; ++i) {
        uint32_t st = r32(BAYER_PSAVE_DDRC_B + 0x148U);
        if ((st & 0x20000000U) != 0U && (st & 0x10U) != 0U) {
            break;
        }
    }
    w32(BAYER_PSAVE_DDRC_B + 0x14cU, 0x1fffffffU);

    uint32_t cfg = r32(BAYER_PSAVE_DDRC_B + 0x138U);
    uint32_t mask = (cfg & 0x20000U) ? 0x3f3f0000U : 0x003f0000U;
    uint32_t want = (cfg & 0x20000U) ? 0x24240000U : 0x00240000U;
    for (uint32_t i = 0U; i < 100000U; ++i) {
        if ((r32(BAYER_PSAVE_DDRC_B + 0x90U) & mask) == want) {
            break;
        }
    }
    dsb();

    w32(PMU_BASE_PA + 0x210U, 0U);
    dsb();
    w32(PMU_BASE_PA + 0x008U, 0U);
    dsb();
    w32(PMU_BASE_PA + 0x004U, 0U);
    dsb();

    prints("PSAVE_POST dd68=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x68U));
    prints(" dd90=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x90U));
    prints(" dd138=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x138U));
    prints(" dd148=");
    print_hex8(r32(BAYER_PSAVE_DDRC_B + 0x148U));
    prints("\n");
}

static int dst_has_nonzero(void) {
    const volatile uint32_t *p = (const volatile uint32_t *)regions[5].va;
    uint32_t words = BAYER_LIVE_FRAME_BYTES / 4U;
    for (uint32_t i = 0U; i < words; ++i) {
        if (p[i] != 0U) {
            return 1;
        }
    }
    return 0;
}

static void print_still_poll_sample(uint32_t idx) {
    prints("M37_S");
    print_dec(idx);
    prints(" AIF=");
    print_hex8(r32(ISP0_AIF3_BASE + 0x00U));
    prints(":");
    print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
    prints(":");
    print_hex8(r32(ISP0_AIF3_BASE + 0x08U));
    prints(" C=");
    print_hex8(r32(ISP0_AIF3_BASE + 0x10U));
    prints(" B=");
    print_hex8(r32(ISP0_AIF3_BASE + 0x20U));
    prints(" SGC=");
    print_hex8(r32(0xfc0a1110U));
    prints(":");
    print_hex8(r32(0xfc0a1210U));
    prints(":");
    print_hex8(r32(0xfc0a1310U));
    prints(":");
    print_hex8(r32(0xfc0a1410U));
    prints(" FOPD=");
    print_hex8(r32(0xfc0ad610U));
    prints(" SL=");
    print_hex8(r32(0xfc0f00b0U));
    prints("/");
    print_hex8(r32(0xfc0f00b4U));
    prints("/");
    print_hex8(r32(0xfc0f00b8U));
    prints(":");
    print_hex8(r32(0xfc0f01b0U));
    prints(" ISP0=");
    print_hex8(r32(0xf3002000U));
    prints(":");
    print_hex8(r32(0xf3002008U));
    prints(" SQ=");
    print_hex8(r32(SEQ_RUN));
    prints(":");
    print_hex8(r32(SEQ_IRQ + 4U));
    prints("\n");
}

static int stop_isp0_aif3(void) {
    w32(ISP0_AIF3_BASE + 0x00U, r32(ISP0_AIF3_BASE + 0x00U) & ~1U);
    if (r32(ISP0_AIF3_BASE + 0x04U) & (1U << 31)) {
        w32(ISP0_AIF3_BASE + 0x04U, r32(ISP0_AIF3_BASE + 0x04U) | (1U << 30));
    }
    dsb();
    for (uint32_t i = 0U; i < 10000U; ++i) {
        if (!(r32(ISP0_AIF3_BASE + 0x04U) & 0xc0000000U) &&
            !(r32(ISP0_AIF3_BASE) & 1U)) {
            return 1;
        }
    }
    return 0;
}

static int observe_isp0_aif3(uint32_t dst_pa, uint32_t seq_before_frame) {
    uint32_t began = r32(TIMER_READ_PA), last = began, samples = 0U;
    uint32_t busy_seen = 0U, idle_after_busy = 0U, peak = 0U, errors = 0U;
    int local_trigger_tried = 0;
    int local_frame_sampled = 0, local_edge_seen = 0;
    int software_commit = 0, commit_done = 0;
    uint32_t local_frame = 0U, local_edge_at = 0U;
    uint32_t commit_delay = udiv64_32(2ULL * r32(SYNCSEQ_EXT_TRIG_TIMER), 72U);
    for (uint32_t i = 0U; i < 4000000U; ++i) {
        uint32_t status = r32(ISP0_AIF3_BASE + 4U);
        uint32_t cursor = r32(ISP0_AIF3_BASE + 0x10U);
        uint32_t offset = cursor - dst_pa;
        uint32_t busy = status >> 31;
        idle_after_busy |= busy_seen & (busy ^ 1U);
        busy_seen |= busy;
        errors |= r32(ISP0_AIF3_BASE + 8U);
        if (busy && offset <= BAYER_M37_BYTES && offset > peak) {
            peak = offset;
        }
        uint32_t now = r32(TIMER_READ_PA);
        if (!commit_done && ((r32(SEQ_IRQ) | r32(SEQ_IRQ + 4U)) & 1U)) {
            seq_ack();
            ++seq_irqs;
            commit_done = 1;
        }
        /* Match the ZVOS still fallback when primary sync never starts SGC0. */
        if (!local_trigger_tried && !busy_seen && !errors &&
            now - began >= 400000U && (r32(ISP0_AIF3_BASE) & 1U) &&
            !(status & BIT(30)) && seq_irqs == seq_before_frame &&
            !(r32(SEQ_IRQ + 4U) & 1U) &&
            (r32(SLVSEC_PORT_LOCK(0U)) & SLVSEC_PORT_LANE_MASK) != SLVSEC_PORT_LANE_MASK &&
            (r32(DFE_DRVSGC0_START_STAT) & (BIT(16) | BIT(0))) == BIT(0)) {
            local_trigger_tried = 1;
            w32(DFE_DRVSGC0_START_STAT, 0U);
            w32(DFE_DRVSGC0_INT_TRIG, r32(DFE_DRVSGC0_INT_TRIG) | BIT(0));
            dsb();
            w32(DFE_DRVSGC0_START_STAT, BIT(0));
            dsb();
            prints("M37 primary sync stalled; requested internal SGC0 trigger\n");
        }
        if (local_trigger_tried && !commit_done && !software_commit && !busy_seen && !errors &&
            (r32(DFE_DRVSGC0_START_STAT) & BIT(16))) {
            uint32_t frame = dfe_sgc0_read_counters().frames;
            if (!local_frame_sampled) {
                local_frame = frame;
                local_frame_sampled = 1;
            } else if (!local_edge_seen && frame != local_frame) {
                local_edge_seen = 1;
                local_edge_at = now;
            }
            /* The internal SGC0 trigger may not clock the SyncSeq event.
             * Follow the Mode-1 fallback: wait for a real frame edge, then
             * launch the already-loaded burst once at the programmed phase. */
            if (local_edge_seen && now - local_edge_at >= commit_delay &&
                !((r32(SEQ_IRQ) | r32(SEQ_IRQ + 4U)) & 1U)) {
                seq_run(2U);
                software_commit = 1;
            }
        }
        if (now - last >= 200000U) {
            print_still_poll_sample(samples++);
            last = now;
        }
        if (idle_after_busy || now - began >= 1200000U) {
            break;
        }
    }
    prints("M37 commit frame_edge="); print_dec((uint32_t)local_edge_seen);
    prints(" software="); print_dec((uint32_t)software_commit);
    prints(" ack="); print_dec((uint32_t)commit_done); prints("\n");
    prints("M37 DMA busy_seen="); print_dec(busy_seen);
    prints(" idle_after_busy="); print_dec(idle_after_busy);
    prints(" peak_offset="); print_dec(peak);
    prints(" errors="); print_hex8(errors);
    prints("\n");
    uint32_t status = r32(ISP0_AIF3_BASE + 4U);
    const volatile uint32_t *tail =
        (const volatile uint32_t *)(regions[5].va + BAYER_M37_BYTES - 8U);
    return idle_after_busy && peak >= BAYER_M37_BYTES / 2U && !errors &&
           !(status & 0xc0000000U) && !(r32(ISP0_AIF3_BASE) & 1U) &&
           r32(ISP0_AIF3_BASE + 0x10U) == 0U &&
           r32(ISP0_AIF3_BASE + 0x20U) == dst_pa &&
           tail[0] != BAYER_M37_TAIL && tail[1] != ~BAYER_M37_TAIL;
}

__attribute__((unused)) static void slvsec_relock_mode5(void) {
    /* Replay indices 98..140 of imx284_wake_pre_writes (0x637AEBD0 43-write SLVS-EC relock). */
    write_table(&imx284_wake_pre_writes[98U], 43U, 0U);
}

static void stop_slvs_receivers(void) {
    w32(0xfc0f0050U, 0U);
    w32(0xfc0f0150U, 0U);
    w32(0xfc0f0000U, 0U);
    dsb();
}

static int run_still_capture(void) {
    prints("M37 DFE clocks and route\n");
    for (uint32_t i = 0U; i < sizeof(dfe_still_clock_writes) / sizeof(dfe_still_clock_writes[0]); ++i) {
        const struct bayer_reg_op *op = &dfe_still_clock_writes[i];
        if (op->addr != DFE_DRVSGC0_START_STAT) {
            w32(op->addr, op->value);
            dsb();
        }
    }
    WRITE_TABLE(dfe_still_setup_writes, 0U);
    WRITE_TABLE(imx284_still_pre_writes, 0U);
    run_seq_burst(imx284_still_upload_0, sizeof(imx284_still_upload_0), 2U, 1);
    run_seq_burst(imx284_still_upload_1, sizeof(imx284_still_upload_1), 2U, 1);
    /* Queue the frame-synchronous commit before arming the still writer. */
    uint32_t seq_before_frame = seq_irqs;
    seq_ack();
    run_seq_burst(imx284_still_upload_2, sizeof(imx284_still_upload_2), 0U, 0);

    volatile uint32_t *tail = (volatile uint32_t *)(regions[5].va + BAYER_M37_BYTES - 8U);
    tail[0] = BAYER_M37_TAIL;
    tail[1] = ~BAYER_M37_TAIL;
    w32(ISP0_AIF3_BASE + 0x00U, 2U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, mode1_dma_pa);
    w32(ISP0_AIF3_BASE + 0x24U, BAYER_M37_WIDTH * 2U);
    w32(ISP0_AIF3_BASE + 0x28U, 0U);
    w32(ISP0_AIF3_BASE + 0x2cU, BAYER_M37_HEIGHT - 1U);
    dsb();
    mode1_writer_may_be_active = 1;
    w32(ISP0_AIF3_BASE + 0x00U, 3U);
    dsb();

    WRITE_TABLE(dfe_still_start_writes, 0U);
    if (!(r32(DFE_DRVSGC0_START_STAT) & (BIT(16) | BIT(0)))) {
        w32(DFE_DRVSGC0_START_STAT, BIT(0));
        dsb();
    }

    int complete = observe_isp0_aif3(mode1_dma_pa, seq_before_frame);
    mode1_writer_may_be_active = !stop_isp0_aif3();
    int result = 4;
    if (mode1_writer_may_be_active) {
        prints("M37 ISP0 writer still busy after stop; skipping readback\n");
    } else if (complete) {
        if (analyze_and_maybe_dump(0, BAYER_M37_WIDTH, BAYER_M37_HEIGHT, BAYER_M37_WIDTH) &&
            dump_file("/tmp/bayer_m37.raw", (const uint8_t *)(uintptr_t)regions[5].va,
                      BAYER_M37_BYTES)) {
            result = 0;
        }
    } else {
        prints("M37 no completed Bayer frame verified\n");
    }
    w32(0xfc099110U, 0U);
    w32(0xfc098280U, 0U);
    w32(0xfc0ad610U, 0U);
    w32(0xfc0ad600U, 0U);
    w32(0xfc0a1110U, 0U);
    w32(DFE_DRVSGC0_INT_TRIG, r32(DFE_DRVSGC0_INT_TRIG) & ~BIT(0));
    w32(0xfc0a1210U, 0U);
    w32(0xfc0a1310U, 0U);
    w32(0xfc0a0004U, 0x10U);
    stop_slvs_receivers();
    return result;
}

static struct mode1_input_sample sample_mode1_input(void) {
    struct mode1_input_sample sample;
    sample.ticks = r32(TIMER_READ_PA);
    sample.syncseq_count = r32(SYNCSEQ_COUNTER);
    sample.syncseq_timing = r32(SYNCSEQ_EXT_TRIG_TIMER);
    sample.sgc0_status = r32(DFE_DRVSGC0_START_STAT);
    sample.slvs_lock = r32(SLVSEC_PORT_LOCK(0U));
    sample.spi_irqs = seq_irqs;
    sample.spi_timeouts = seq_timeouts;
    return sample;
}

static void print_mode1_input(const char *stage, const struct mode1_input_sample *sample) {
    prints("MODE1_INPUT "); prints(stage);
    prints(" ticks="); print_hex8(sample->ticks);
    prints(" 8030="); print_hex8(sample->syncseq_count);
    prints(" 80f4="); print_hex8(sample->syncseq_timing);
    prints(" 1110="); print_hex8(sample->sgc0_status);
    prints(" ocma0="); print_hex8(sample->slvs_lock);
    prints(" I="); print_dec(sample->spi_irqs);
    prints(" T="); print_dec(sample->spi_timeouts);
    prints("\n");
}

static void print_mode1_power(const char *stage) {
    prints("MODE1_POWER "); prints(stage);
    prints(" req0="); print_hex8(r32(PMU_PWR_REQ0));
    prints(" req1="); print_hex8(r32(PMU_PWR_REQ1));
    prints("\n");
}

static void print_frame_sync_state(const char *stage, uint32_t vertical_before) {
    prints("MODE1_SYNC "); prints(stage);
    prints(" sysv_v="); print_hex8(vertical_before);
    prints(":"); print_hex8(r32(SYSV_COUNTER_V));
    prints(" sysv="); print_hex8(r32(SYSV_MODE));
    prints(":"); print_hex8(r32(SYSV_PHASE_DELAY));
    prints(" port0="); print_hex8(r32(DFE_PORT0_EN));
    prints(":"); print_hex8(r32(DFE_PORT0_RUN));
    prints(" ctrl="); print_hex8(r32(SYNCSEQ_BASE));
    prints(" arb="); print_hex8(r32(SYNCSEQ_ARB_CTRL));
    prints(":"); print_hex8(r32(SYNCSEQ_ARB_MASK));
    prints(":"); print_hex8(r32(SYNCSEQ_ARB_STAT));
    prints("\n");
}

static int wait_for_sysv_vertical_step(void) {
    uint32_t previous = r32(SYSV_COUNTER_V);
    uint32_t start = r32(TIMER_READ_PA);
    while (r32(SYSV_COUNTER_V) == previous) {
        if (r32(TIMER_READ_PA) - start >= 80000U) {
            return 0;
        }
    }
    return 1;
}

static int wait_for_sysv_delay_window(void) {
    if (!wait_for_sysv_vertical_step()) {
        return 0;
    }
    /* Both aligned probes observed the baseline return within 150 us. */
    uint32_t start = r32(TIMER_READ_PA);
    while (r32(TIMER_READ_PA) - start < 1000U) {
    }
    return 1;
}

enum ifmt_probe_mode { IFMT_MONITOR, IFMT_START_NOW, IFMT_START_AT_FRAME, IFMT_START_WITH_IIF };

static int sample_mode1_vertical_start(struct sgc0_counters *phase) {
    uint32_t start = r32(TIMER_READ_PA);
    while (r32(TIMER_READ_PA) - start < 80000U) {
        *phase = dfe_sgc0_read_counters();
        if ((phase->hv >> 16) <= 1U) {
            return 1;
        }
    }
    return 0;
}

static int observe_ifmt_timing(enum ifmt_probe_mode mode) {
    // IIF0 start/enable leaves and the separate SGC timing request words.
    static const uint16_t iif_offsets[] = {
        0x000U, 0x008U, 0x074U, 0x100U, 0x110U, 0x120U,
        0x200U, 0x20cU, 0x210U, 0x234U, 0x238U,
        0x300U, 0x310U, 0x400U, 0x410U,
    };
    enum { iif_count = sizeof(iif_offsets) / sizeof(iif_offsets[0]) };
    uint32_t iif_before[iif_count];
    uint32_t iif_at_active[iif_count] = {0U};
    for (uint32_t i = 0; i < iif_count; ++i) {
        iif_before[i] = r32(SGC1_TOP_BASE + iif_offsets[i]);
    }
    // Registers written by the native DFE DRAM ticket transition at 0x6379fef0.
    static const uint32_t dram_ticket_registers[] = {
        0xfc01c044U, 0xfc01c05cU, 0xfc01c060U, 0xfc01c070U,
    };
    enum { dram_count = sizeof(dram_ticket_registers) / sizeof(dram_ticket_registers[0]) };
    uint32_t dram_before[dram_count];
    uint32_t dram_at_active[dram_count] = {0U};
    int captured_active_registers = 0;
    for (uint32_t i = 0; i < dram_count; ++i) {
        dram_before[i] = r32(dram_ticket_registers[i]);
    }
    uint32_t first_frame = dfe_ifmt_read_frame_count();
    uint32_t samples = 0U, active = 0U, h_nonzero = 0U, max_h = 0U, max_v = 0U;
    uint32_t first_hv = 0x3fff3fffU, last_hv = first_hv;
    uint32_t sif_at_active = 0U;
    uint32_t bof_before = r32(DFE_LNKSGC_BOF) & 1U;
    uint32_t bof_seen = bof_before;
    uint32_t header_seen[2] = {0U, 0U};
    uint32_t errors_before[2] = {r32(SLVSEC_PORT_ERR_COUNT(0U)), r32(SLVSEC_PORT_ERR_COUNT(1U))};
    // Ofmt_Mwrap0::Dump reports these two low-25-bit tcnt fields.
    const uint32_t mwrap_tcnt_mask = (1U << 25) - 1U;
    uint32_t mwrap_before[2] = {r32(0xfc0a7044U) & mwrap_tcnt_mask,
                                r32(0xfc0a7054U) & mwrap_tcnt_mask};
    uint32_t mwrap_changes[2] = {0U, 0U};
    struct sgc0_counters start_phase = {0};
    if (mode == IFMT_START_AT_FRAME && !sample_mode1_vertical_start(&start_phase)) {
        prints("IFMT_START vertical start timeout\n");
        return 0;
    }
    if (mode != IFMT_MONITOR) {
        if (mode != IFMT_START_AT_FRAME) {
            start_phase = dfe_sgc0_read_counters();
        }
        dfe_ifmt_start_mode1(0);
    }
    uint32_t start = r32(TIMER_READ_PA);
    uint32_t previous_sample = start - 23U;
    while (r32(TIMER_READ_PA) - start < 240000U) {
        uint32_t now = r32(TIMER_READ_PA);
        if (now - previous_sample < 23U) {
            continue;
        }
        previous_sample = now;
        ++samples;
        bof_seen |= r32(DFE_LNKSGC_BOF) & 1U;
        header_seen[0] |= r32(SLVSEC_PORT_HEADER_STATUS(0U));
        header_seen[1] |= r32(SLVSEC_PORT_HEADER_STATUS(1U));
        if (!(r32(DFE_RCVSGC_BASE + 0x10U) & BIT(16))) {
            continue;
        }
        ++active;
        mwrap_changes[0] |= (r32(0xfc0a7044U) & mwrap_tcnt_mask) ^ mwrap_before[0];
        mwrap_changes[1] |= (r32(0xfc0a7054U) & mwrap_tcnt_mask) ^ mwrap_before[1];
        if (!captured_active_registers) {
            for (uint32_t i = 0; i < iif_count; ++i) {
                iif_at_active[i] = r32(SGC1_TOP_BASE + iif_offsets[i]);
            }
            for (uint32_t i = 0; i < dram_count; ++i) {
                dram_at_active[i] = r32(dram_ticket_registers[i]);
            }
            captured_active_registers = 1;
        }
        uint32_t hv = dfe_ifmt_read_hv_count();
        if (hv == 0x3fff3fffU) {
            continue;
        }
        if (first_hv == 0x3fff3fffU) {
            first_hv = hv;
            sif_at_active = r32(DFE_SIF2_STATUS);
        }
        last_hv = hv;
        uint32_t h = hv & 0x3fffU;
        uint32_t v = (hv >> 16) & 0x3fffU;
        h_nonzero += h != 0U;
        if (h > max_h) {
            max_h = h;
        }
        if (v > max_v) {
            max_v = v;
        }
    }
    if (mode != IFMT_MONITOR) {
        prints("IFMT_START SGC0 hv="); print_hex8(start_phase.hv);
        prints(" frame="); print_hex8(start_phase.frames); prints("\n");
    }
    prints("IFMT_TIMING samples="); print_dec(samples);
    prints(" active="); print_dec(active);
    prints(" h_nonzero="); print_dec(h_nonzero);
    prints(" max_h="); print_dec(max_h);
    prints(" max_v="); print_dec(max_v);
    prints(" hv="); print_hex8(first_hv);
    prints(":"); print_hex8(last_hv);
    prints(" frames="); print_hex8(first_frame);
    prints(":"); print_hex8(dfe_ifmt_read_frame_count());
    prints(" sif="); print_hex8(sif_at_active);
    prints(" output_gates="); print_hex8(r32(DFE_TOP_BRIDGE_SET)); prints("\n");
    prints("IFMT_LINK dpath="); print_dec(r32(DFE_LNKSGC_DPATH) & 0xfU);
    prints(" bof="); print_dec(bof_before);
    prints(":"); print_dec(bof_seen);
    prints(":"); print_dec(r32(DFE_LNKSGC_BOF) & 1U);
    prints(" hdr="); print_hex8(header_seen[0]); prints(":"); print_hex8(header_seen[1]);
    for (uint32_t port = 0; port < 2U; ++port) {
        prints(" errcnt"); print_dec(port); prints("="); print_hex8(errors_before[port]);
        prints(":"); print_hex8(r32(SLVSEC_PORT_ERR_COUNT(port)));
    }
    prints("\n");
    prints("IFMT_DRAM active="); print_dec(captured_active_registers);
    for (uint32_t i = 0; i < dram_count; ++i) {
        prints(" "); print_hex8(dram_ticket_registers[i]); prints("=");
        print_hex8(dram_before[i]); prints(":");
        print_hex8(dram_at_active[i]); prints(":");
        print_hex8(r32(dram_ticket_registers[i]));
    }
    prints("\n");
    prints("IFMT_MWRAP tcnt0="); print_hex8(mwrap_before[0]);
    prints(" changed_bits="); print_hex8(mwrap_changes[0]);
    prints(" tcnt1="); print_hex8(mwrap_before[1]);
    prints(" changed_bits="); print_hex8(mwrap_changes[1]);
    prints("\n");
    prints("IFMT_IIF0 active="); print_dec(captured_active_registers);
    for (uint32_t i = 0; i < iif_count; ++i) {
        prints(" "); print_hex8(iif_offsets[i]); prints("=");
        print_hex8(iif_before[i]); prints(":"); print_hex8(iif_at_active[i]);
    }
    prints("\n");
    return 1;
}

/* Match the passive stock ISP route trace and include the Mwrap port enable. */
static const uint32_t mode1_route_words[] = {
    DFE_TOP_BRIDGE_SET, 0xfc0a7000U, 0xfc0a7004U, 0xfc0a7044U, 0xfc0a7054U,
    IIF0_SGC2_ENABLE, IIF0_SGC2_REQUEST, IIF0_SGC3_ENABLE, IIF0_SGC3_REQUEST,
    0xf3122000U, 0xf3122130U, 0xf3122138U, 0xf3122144U, 0xf3122148U, 0xf3122160U,
    0xf3123000U, 0xf3123130U, 0xf3123138U, 0xf3123144U, 0xf3123148U, 0xf3123160U,
    ISP0_AIF3_BASE, ISP0_AIF3_BASE + 4U, ISP0_AIF3_BASE + 0x10U,
    DFE_RDCW0_CTL, DFE_RDCW0_STATUS, DFE_RDCW0_CURSOR,
};

#define MODE1_ROUTE_WORD_COUNT (sizeof(mode1_route_words) / sizeof(mode1_route_words[0]))

static void sample_mode1_route(uint32_t *values) {
    for (uint32_t i = 0U; i < MODE1_ROUTE_WORD_COUNT; ++i) {
        values[i] = r32(mode1_route_words[i]);
    }
}

static void print_mode1_route(const char *phase, const uint32_t *values) {
    prints("MODE1_ROUTE "); prints(phase);
    for (uint32_t i = 0U; i < MODE1_ROUTE_WORD_COUNT; ++i) {
        prints(" "); print_hex8(mode1_route_words[i]);
        prints("="); print_hex8(values[i]);
    }
    prints("\n");
}

#include "standalone_aif3.h"
#ifdef MOVIE_LINK
#include "movie_aif3.h"
#endif
#ifdef SENSER_DMM
#define ZVOS_SENSER
static int sim_iif40;
#include "zvos_raw.h"
#undef ZVOS_SENSER

static int run_zvos_sim(int test_iif40) {
    if (!raw_path_idle(0) || !raw_path_idle(1) || r32(0x043d6c7cU) >= 3U) {
        prints("ZSIM BUSY\n");
        return 3;
    }
    const uint32_t bytes = RAW_HISTORY * SA_FRAME;
    uint32_t va = (uint32_t)sys_call6(SYS_mmap2, 0, bytes, PROT_RW,
                                     0x22U /* PRIVATE | ANONYMOUS */, UINT32_MAX, 0);
    if (!va || va >= 0xfffff001U) return 3;
    raw.history = (uint32_t *)(uintptr_t)va;
    memset(raw.history, 0, bytes);
    int rc = 3;
    if (open_capture_destination(1, 1)) {
        raw.dma = (volatile uint32_t *)regions[5].va;
        uint32_t start = zvrt_timer_ticks();
        uint32_t entry40 = r32(0xf3120040U);
        sim_iif40 = test_iif40;
        sim_timer_delays = 1;
        const char *err = raw_run();
        sim_timer_delays = 0;
        uint32_t duration = zvrt_timer_ticks() - start;
        uint32_t mismatches = 0;
        if (!err && !mode1_writer_may_be_active && raw.count >= RAW_HISTORY) {
            /* raw_accept replaces both boundary words with canaries. */
            for (unsigned n=raw.count-RAW_HISTORY; n<raw.count; ++n) {
                volatile uint32_t *src = raw.dma + ((n+raw.stream.done-raw.count)&3U)*(SA_FRAME/4);
                uint32_t *dst = raw.history + (n%RAW_HISTORY)*(SA_FRAME/4);
                mismatches += raw.boundaries[n%RAW_HISTORY][0] != dst[0];
                mismatches += raw.boundaries[n%RAW_HISTORY][1] != dst[SA_FRAME/4-1];
                for (unsigned i=1; i<SA_FRAME/4-1; ++i) mismatches += src[i] != dst[i];
            }
            rc = mismatches || raw.count != 32U ? 4 : 0;
        } else rc = 4;
        prints("ZSIM iif40="); print_hex8(entry40); prints(" ");
        print_hex8(raw.pre[0]); prints(" "); print_hex8(raw.iif40_end);
        prints(" edge="); print_hex8(raw.i40_trace); prints("\n");
        if (test_iif40) {
            prints("ZSIM restored="); print_hex8(r32(0xf3120040U)); prints("\n");
            if (r32(0xf3120040U) != entry40) rc = 4;
        }
        prints("ZSIM result="); prints(err ? err : (rc ? "COPY FAILED" : "OK"));
        prints(" frames="); print_dec(raw.count);
        prints(" done="); print_dec(raw.stream.done);
        prints(" arms="); print_dec(raw.stream.arms);
        prints(" copy_ticks="); print_dec(raw.copy_ticks);
        prints(" span_ticks="); print_dec(raw.last_eof-raw.first_eof);
        prints(" total_ticks="); print_dec(duration);
        prints(" copy_errors="); print_dec(mismatches); prints("\n");
        prints("ZSIM seen="); print_hex8(raw.stream.seen);
        prints(" peak="); print_hex8(raw.peak);
        prints(" irq="); print_hex8(raw.stream.irq);
        prints(" cursor_before="); print_hex8(raw.cursor_before);
        prints(" cursor="); print_hex8(raw.stream.cursor);
        prints(" seq="); print_dec(seq_irqs); prints("\n");
        for (unsigned i=0; i<raw.diff_count; ++i) {
            unsigned k=raw.diff_index[i];
            prints("ZDIFF "); print_hex8(sa_preflight_regs[k]); prints(" ");
            print_hex8(raw_reference[k]); prints(" "); print_hex8(raw.pre[k]); prints("\n");
        }
        prints(mode1_writer_may_be_active ? "CLEANED_WRITER_PENDING\n" : "CLEANED_IDLE\n");
    }
    sys_call2(SYS_munmap, va, bytes);
    int release = close_capture_destination();
    return rc ? rc : release;
}
#endif
enum mode1_dma_route { MODE1_ISP0, MODE1_RDCW0, MODE1_RDCW0_PACKED, SA_TPG, SA_LIVE, SA_USB3 };

_Static_assert(IMX284_MODE1_STRIDE_PIXELS % 16U == 0, "packed W0 needs whole blocks");

static int run_full(int still_only, int frame_sync, int test_phase_delay,
                    enum ifmt_probe_mode ifmt_probe, enum mode1_dma_route route) {
    int standalone = route == SA_TPG || route == SA_LIVE || route == SA_USB3;
    int direct_raw = route == MODE1_RDCW0 || route == MODE1_RDCW0_PACKED;
    int packed = route == MODE1_RDCW0_PACKED;
    if (!standalone) prints("FULL check RdcW0\n");
    uint32_t initial_status = standalone ? 0 : r32(RDCW0_BASE + 4U);
    prints("FULL check ISP0 AIF3\n");
    uint32_t isp0_status = r32(ISP0_AIF3_BASE + 4U);
    if ((initial_status & 0xc0000000U) || (!standalone && (r32(DFE_RDCW0_CTL) & 1U)) ||
        (r32(ISP0_AIF3_BASE) & 1U) || (isp0_status & 0xc0000000U)) {
        prints("RAW writer busy or stopping at entry: rdc=");
        print_hex8(initial_status);
        prints(" isp0=");
        print_hex8(isp0_status);
        prints("\n");
        return 3;
    }
    if (r32(DFE_DRVSGC0_START_STAT) & (BIT(16) | BIT(0))) {
        prints("Stock sensor timing is active or armed\n");
        return 3;
    }
    if (!ifmt_probe) {
        if (!still_only && (r32(IIF0_SGC2_ENABLE) || r32(IIF0_SGC2_REQUEST) ||
                            r32(IIF0_SGC3_ENABLE) || r32(IIF0_SGC3_REQUEST))) {
            prints("MODE1 requires idle and disabled IIF SGC2 and SGC3\n");
            return 3;
        }
        if (!open_capture_destination(1, still_only || standalone)) {
            return 3;
        }
    }
    uint32_t entry_req0 = r32(PMU_PWR_REQ0);
    uint32_t entry_req1 = r32(PMU_PWR_REQ1);
    prints("FULL power-save wake\n");
    psave_imager_wake();

    if (!ifmt_probe) {
        if (standalone) stage0_fill_canary(0, 4*SA_FRAME+4096, UINT32_MAX);
        else clear_dst_buf(still_only ? BAYER_M37_BYTES : BAYER_LIVE_FRAME_BYTES);
    }

    if (still_only) {
        uint32_t pwr_cnt = (uint32_t)(sizeof(imx284_power_on_ops) / sizeof(imx284_power_on_ops[0]));
        for (uint32_t i = 0U; i < pwr_cnt; ++i) {
            if (imx284_power_on_ops[i].addr == 0U) {
                delay_us(imx284_power_on_ops[i].value);
            } else {
                w32(imx284_power_on_ops[i].addr, imx284_power_on_ops[i].value);
                dsb();
            }
        }
        w32(IMAGER_GPIO_EN(1U), 0x000000f2U);
        w32(IMAGER_GPIO_EN(2U), 0x00000077U);
        dsb();
        delay_us(5000U);

        soc_crg_enable(SOC_CLK_SLVS_IMAGER);
        w32(DFE_IRQ_VEC(26U), 9U);
        w32(DFE_IRQ_EDGE_CLR, BIT(26));
        w32(DFE_IRQ_EN_SET, BIT(26));
        w32(DFE_IRQ_VEC(17U), 0x0eU);
        w32(DFE_IRQ_EN_SET, BIT(17));
        w32(DFE_IRQ_MASK, r32(DFE_IRQ_MASK) | BIT(16));
        w32(DFE_IRQ_CPU_MASK, r32(DFE_IRQ_CPU_MASK) | 0x08010000U);
        w32(DFE_IRQ_CPU_STAT, r32(DFE_IRQ_CPU_STAT) | 0x00200000U);
        w32(SYNCSEQ_ARB_CTRL, 0x000001ffU);
        w32(SYNCSEQ_ARB_CLR, 0x00000002U);
        w32(SYNCSEQ_ARB_MASK, 0x00000002U);
        w32(SYNCSEQ_AUX_EN, 0x00000001U);
        w32(DFE_PORT0_EN, 1U);
        w32(DFE_MPHY_GLOBAL_CTRL, r32(DFE_MPHY_GLOBAL_CTRL) & ~1U);
        dsb();
        delay_us(1000U);

        WRITE_TABLE(dfe_mode5_pll_phy_writes, 0U);
        delay_us(1000U);
        WRITE_TABLE(imx284_wake_pre_writes, 0U);
        imx284_pmic_spi_enable();

        seq_irq_enable(0U);
        run_seq_burst(imx284_wake_upload_0, sizeof(imx284_wake_upload_0), 2U, 1);
        run_seq_burst(imx284_wake_upload_0, sizeof(imx284_wake_upload_0), 2U, 1);
        delay_us(12000U);
        run_seq_burst(imx284_wake_upload_1, sizeof(imx284_wake_upload_1), 2U, 1);
        run_seq_burst(imx284_wake_upload_2, sizeof(imx284_wake_upload_2), 2U, 1);
        delay_us(6000U);
        WRITE_TABLE(imx284_wake_post_writes, 0U);
        delay_us(20000U);

        prints("MODE37 direct cold start\n");
        int result = run_still_capture();
        w32(0xfc0a1410U, 0U);

        w32(SEQ_PORT, r32(SEQ_PORT) & ~1U);
        seq_irq_enable(0U);
        w32(SYNCSEQ_AUX_EN, 0U);
        w32(DFE_IRQ_CPU_STAT, r32(DFE_IRQ_CPU_STAT) & ~0x00200000U);
        dfe_irq_disable_channel(DFE_IRQ_CH_DFE_EVENT);
        dfe_irq_disable_channel(DFE_IRQ_CH_SYNCSEQ_AUX);
        soc_crg_disable(SOC_CLK_SLVS_IMAGER);
        imx284_power_off();
        if (entry_req0) {
            w32(PMU_PWR_REQ0, entry_req0);
        }
        if (entry_req1) {
            w32(PMU_PWR_REQ1, entry_req1);
        }
        dsb();
        prints(mode1_writer_may_be_active ? "CLEANED_WRITER_PENDING\n" : "CLEANED_IDLE\n");
        return result;
    }

    /* ---- Standalone Mode-1 Readout (Ghidra-verified behavioral pipeline) ---- */
    static const struct sgc_timing_cfg mode1_timing = {
#ifdef MOVIE_LINK
        /* Native DFE scales V by DrvParam VDNum (2). Preserve the known
         * 1062 us software commit offset for the first link trial. */
#ifdef B4_MOVIE
        /* Native B4 timing. */
        72U, 2860U, 840U, 0U, 0U, 0U, 32305U
#elif defined(B5_V1430)
        /* VDNum experiment: undo the V doubling (native V=1430). Keep the
         * same 1062 us SyncSeq commit offset (20847-1062=19785). */
        72U, 1430U, 1050U, 0U, 0U, 0U, 19785U
#elif defined(B5_H525)
        /* H-halving experiment: receiver tick = 525*2860/72MHz = 20.85 ms.
         * B4 (H840) already proved tick and capture rate scale with H. */
        72U, 2860U, 525U, 0U, 0U, 0U, 19799U
#else
        72U, 2860U, 1050U, 0U, 0U, 0U, 40646U
#endif
#else
        72U, IMX284_MODE1_H_TOTAL, IMX284_MODE1_V_TOTAL,
        IMX284_MODE1_NLR_DELTA, IMX284_MODE1_NLR_NUM, IMX284_MODE1_NLR_DEN,
        IMX284_MODE1_LEAD_US
#endif
    };
    uint32_t dfe_timer_gate = 0U;
    uint32_t vertical_before_commit = 0U;
    int result = 0;

    /* Kernel upm owns the PMU requests and the DDR-B transition. */
    print_mode1_power("ENTRY");
    imx284_power_on();
    soc_crg_enable(SOC_CLK_SLVS_IMAGER);

    prints("ENTRY 1e="); print_hex8(r32(DFE_IRQ_CPU_BASE));
    prints(":"); print_hex8(r32(DFE_IRQ_CPU_MASK));
    prints(":"); print_hex8(r32(DFE_IRQ_CPU_STAT));
    prints(" 1f="); print_hex8(r32(DFE_IRQ_MASK));
    prints(":"); print_hex8(r32(DFE_IRQ_EN_SET));
    prints(":"); print_hex8(r32(DFE_IRQ_STAT_ID));
    prints(" a000="); print_hex8(r32(DFE_TOP_CORE_EN_SET));
    prints("\n");

    dfe_irq_enable_channel(DFE_IRQ_CH_DFE_EVENT, 9U, 1);
    dfe_irq_enable_channel(DFE_IRQ_CH_SYNCSEQ_AUX, 0x0eU, 0);
    dfe_irq_set_cpu_masks();

    uint32_t aux = r32(SYNCSEQ_AUX_EN);
    w32(SYNCSEQ_AUX_CLR, 1U & ~aux);
    w32(SYNCSEQ_AUX_EN, aux | 1U);
    dsb();

    if (!dfe_coproc_start()) {
        prints("MODE1 DFE mailbox start failed\n");
        dfe_coproc_stop();
        imx284_pmic_spi_enable();
        result = 4;
        goto mode1_release_control;
    }
    if ((r32(DFE_TIMER_GATE_SET) & 0x003c0006U) != 0x003c0006U) {
        prints("WARN DFE coproc did not set 98808; forcing fallback\n");
        w32(DFE_TIMER_GATE_SET, 0x003c0006U & ~r32(DFE_TIMER_GATE_SET));
        w32(DFE_TIMER_AUX_GATE, r32(DFE_TIMER_AUX_GATE) | BIT(17));
    }

    prints("FULL DFE PLL and PHY\n");
    dfe_crg_and_pll_init(mode1_timing.freq_mhz);

    prints("FULL Phase-1 clocks (Mode 1, DfeTop off)\n");
    dfe_drv_sgc0_and_syncseq_init();
    camcore_sgc1_init(mode1_timing.freq_mhz);
    dfe_sif0_init();
    struct mode1_input_sample dfe_init = sample_mode1_input();

    combophy_afe_and_slvsec_init();
    imx284_pin_enable(IMX284_PIN_WAKE_A0);
    imx284_pin_enable(IMX284_PIN_WAKE_A1);
    imx284_pin_enable(IMX284_PIN_WAKE_A2);
    dsb();
    delay_us(1000U);

    seq_irq_enable(0U);
    if (!imx284_wake_sequence()) {
        prints("MODE1 sensor wake did not complete\n");
        result = 4;
        goto mode1_stop_input;
    }
    soc_crg_enable(SOC_CLK_SLVS_IMAGER);
    dsb();

    struct mode1_input_sample sensor_wake = sample_mode1_input();
#ifdef MOVIE_LINK
    if (!run_seq_burst(b5_spi_0, sizeof b5_spi_0, 2U, 1) ||
        !run_seq_burst(b5_spi_1, sizeof b5_spi_1, 2U, 1) || !sleep_us(1000U)) {
#else
    if (!imx284_prepare_mode1() || !sleep_us(1000U)) {
#endif
        prints("MODE1 sensor configuration did not complete\n");
        result = 4;
        goto mode1_stop_input;
    }

    struct mode1_input_sample mode_uploads = sample_mode1_input();
    syncseq_configure_timing(&mode1_timing);
    print_mode1_power("BEFORE_SGC0");
    uint32_t request_before = r32(DFE_DRVSGC0_START_STAT);
    if ((request_before & (BIT(16) | BIT(0))) == BIT(0)) {
        dfe_sgc0_set_start_request(0U);
    }
    prints("MODE1 SGC0 pre-start request="); print_hex8(request_before);
    prints(":"); print_hex8(r32(DFE_DRVSGC0_START_STAT)); prints("\n");
    /* Establish sensor timing and receiver lock before enabling the DFE route. */
    if (frame_sync) {
        seq_ack();
        if (!imx284_commit_mode1_stream(&imx284_live_mode1_profile, 0)) {
            prints("MODE1 could not queue the frame-synchronous stream commit\n");
            result = 4;
            goto mode1_stop_input;
        }
        struct mode1_input_sample armed = sample_mode1_input();
        print_mode1_input("SPI2_ARMED", &armed);
        vertical_before_commit = r32(SYSV_COUNTER_V);
        print_frame_sync_state("SPI2_ARMED", vertical_before_commit);
    }
    uint32_t irqs_before_commit = seq_irqs;
    /* SystemDelay.cpp passes the selected delay through FUN_63d9165a (×54). */
    const uint32_t sysv_delay_scale = 54U;
    const uint32_t selected_delay = 857U;
    const uint32_t phase_target = selected_delay * sysv_delay_scale;
    uint32_t phase_original = 0U;
    uint32_t phase_latched = 0U;
    uint32_t phase_vertical = 0U;
    struct phase_delay_check phase = {phase_target, 0U, 0U};
    if (test_phase_delay) {
        phase_original = r32(SYSV_PHASE_DELAY);
        if (r32(SYSV_MODE) != 0U || phase_original != 500U * sysv_delay_scale) {
            prints("MODE1 phase test requires SYSV mode 0 and original delay 500\n");
            result = 4;
            goto mode1_stop_input;
        }
        if (!wait_for_sysv_delay_window() || r32(SYSV_PHASE_DELAY) != phase_original) {
            prints("MODE1 no stable SYSV baseline at the next vertical step\n");
            result = 4;
            goto mode1_stop_input;
        }
        phase_vertical = r32(SYSV_COUNTER_V);
        w32(SYSV_PHASE_DELAY, phase_target);
        dsb();
        phase_latched = r32(SYSV_PHASE_DELAY);
    }
    dfe_drv_sgc0_configure_and_start(&mode1_timing, frame_sync ? 1U : 0U, 1U);
    struct mode1_input_sample sgc_request = sample_mode1_input();
    if (frame_sync) {
        seq_wait_irq(100000U, test_phase_delay ? &phase : 0);
    } else {
#ifdef MOVIE_LINK
        if (!wait_mode1_frame_count_change()) { result = 4; goto mode1_stop_input; }
        delay_us(1062U);
        uint8_t commit[sizeof b5_spi_2];
        for (unsigned i=0;i<sizeof commit;i++) commit[i]=b5_spi_2[i];
        if (b5_frame_requested) commit[5]=commit[11]=IMX284_LINK_MODE_STREAM_LATCH;
        if (!run_seq_burst(commit, sizeof commit, 2U, 1)) {
#else
        if (!commit_mode1_on_internal_frame(&mode1_timing)) {
#endif
            prints("MODE1 internal frame or stream commit did not complete\n");
        }
    }
    struct mode1_input_sample stream_upload = sample_mode1_input();
    if (test_phase_delay) {
        uint32_t phase_end = r32(SYSV_PHASE_DELAY);
        uint32_t phase_end_vertical = r32(SYSV_COUNTER_V);
        if (phase_end == phase_target) {
            w32(SYSV_PHASE_DELAY, phase_original);
            dsb();
        }
        uint32_t phase_restored = r32(SYSV_PHASE_DELAY);
        prints("MODE1_PHASE original="); print_hex8(phase_original);
        prints(" expected="); print_hex8(phase_target);
        prints(" latched="); print_hex8(phase_latched);
        prints(" observed="); print_hex8(phase.observed);
        prints(" end="); print_hex8(phase_end);
        prints(" restored="); print_hex8(phase_restored);
        prints(" cache="); print_dec(r32(SYSTEM_DELAY_CACHE_PA));
        prints(" sysv_v="); print_hex8(phase_vertical);
        prints(":"); print_hex8(phase_end_vertical);
        prints(" wait_us="); print_dec(phase.elapsed_ticks / 2U);
        prints("\n");
        if (phase_latched != phase_target || phase.observed != phase_target || phase_end != phase_target ||
            phase_restored != phase_original) {
            prints("MODE1 phase delay did not hold or restore as expected\n");
            result = 4;
        }
    }
    if (frame_sync) {
        print_frame_sync_state("AFTER_WAIT", vertical_before_commit);
    }
    if (result != 0 || stream_upload.spi_irqs == irqs_before_commit) {
        print_mode1_input("SGC_REQUEST", &sgc_request);
        prints("MODE1 SGC0 trigger selector="); print_hex8(r32(DFE_DRVSGC0_INT_TRIG));
        prints(":"); print_hex8(r32(DFE_DRVSGC0_EXT_SYNC)); prints("\n");
        print_mode1_input(test_phase_delay && phase.observed != phase.expected ?
                          "SPI2_PHASE_REVERTED" : "SPI2_TIMEOUT", &stream_upload);
        if (stream_upload.spi_irqs == irqs_before_commit) {
            prints("MODE1 stream commit did not complete\n");
        }
        result = 4;
        goto mode1_stop_input;
    }
    delay_us(15000U);
    struct mode1_input_sample link = sample_mode1_input();
    print_mode1_power("RX_LINK");

    print_mode1_input("DFE_INIT", &dfe_init);
    print_mode1_input("SENSOR_WAKE", &sensor_wake);
    print_mode1_input("MODE_SPI01", &mode_uploads);
    print_mode1_input("SGC_REQUEST", &sgc_request);
    print_mode1_input("SPI2_COMMITTED", &stream_upload);
    print_mode1_input("RX_LINK", &link);

    /* Read the native counter latches before handing a destination to RdcW0. */
    struct sgc0_counters first = dfe_sgc0_read_counters();
    delay_us(20000U);
    struct sgc0_counters second = dfe_sgc0_read_counters();
    prints("SGC0_COUNTERS hv="); print_hex8(first.hv);
    prints(":"); print_hex8(second.hv);
    prints(" frames="); print_hex8(first.frames);
    prints(":"); print_hex8(second.frames); prints("\n");
    if (first.hv == second.hv && first.frames == second.frames) {
        prints("MODE1 SGC0 timing counters are stalled before DFE route\n");
        result = 4;
        goto mode1_stop_input;
    }

    prints("POST_LINK 1110="); print_hex8(r32(DFE_DRVSGC0_START_STAT));
    prints(" 8030="); print_hex8(r32(SYNCSEQ_COUNTER));
    prints(" ocma0="); print_hex8(link.slvs_lock);
    prints(" ocma1="); print_hex8(r32(SLVSEC_PORT_LOCK(1U)));
    prints(" oerr0="); print_hex8(r32(SLVSEC_PORT_ERROR(0U)));
    prints(" oerr1="); print_hex8(r32(SLVSEC_PORT_ERROR(1U)));
    prints(" I="); print_dec(seq_irqs);
    prints(" T="); print_dec(seq_timeouts);
    prints("\n");

    if ((link.sgc0_status & BIT(16)) == 0U ||
        (link.slvs_lock & SLVSEC_PORT_LANE_MASK) != SLVSEC_PORT_LANE_MASK) {
        prints("MODE1 SGC0 or SLVS-EC inactive before DFE route\n");
        result = 4;
        goto mode1_stop_input;
    }

#ifdef MOVIE_LINK
    uint32_t b5_start = r32(TIMER_READ_PA);
    uint32_t b5_first = dfe_sgc0_read_counters().frames;
    for (unsigned i=0; i<8; ++i) {
        if (!wait_mode1_frame_count_change()) { result=4; break; }
        prints("B5 VD ticks="); print_dec(r32(TIMER_READ_PA)-b5_start);
        prints(" locks="); print_hex8(r32(SLVSEC_PORT_LOCK(0U)));
        prints(":"); print_hex8(r32(SLVSEC_PORT_LOCK(1U)));
        prints(" errors="); print_hex8(r32(SLVSEC_PORT_ERROR(0U)));
        prints(":"); print_hex8(r32(SLVSEC_PORT_ERROR(1U))); prints("\n");
    }
    if (((dfe_sgc0_read_counters().frames-b5_first)&255U)!=8U) result=4;
    if (!result) {
        prints("B5 LINK OK\n");
        dump_nonzero_range("B5", "SL0:", 0xfc0f0000U, 0xfc0f006cU);
        dump_nonzero_range("B5", "SLV0:", 0xfc0f0070U, 0xfc0f00fcU);
        dump_nonzero_range("B5", "SL1:", 0xfc0f0100U, 0xfc0f016cU);
        dump_nonzero_range("B5", "SLV1:", 0xfc0f0170U, 0xfc0f01fcU);
    }
    if (!result && b5_frame_requested) {
        dfe_top_enable_and_route_mode1(&dfe_timer_gate, 0, 1);
        camcore_sgc1_start_mode1(&mode1_timing);
        result = b5_single();
        goto mode1_disable_top;
    }
    dfe_sgc0_set_start_request(0U);
    slvsec_rx_stop();
    goto mode1_stop_input;
#endif
    /* In stock Mode 1, lock is present before the formatter starts. */
    dfe_top_enable_and_route_mode1(&dfe_timer_gate, direct_raw, standalone);
    camcore_sgc1_start_mode1(&mode1_timing);
    prints("CAMCORE_ROUTE sgc1="); print_hex8(r32(CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE)));
    prints(" isp0="); print_hex8(r32(CAMCORE_SYNC_ROUTE(ISP0_SYNC_BASE))); prints("\n");

    uint32_t sgc0_a = r32(DFE_DRVSGC0_START_STAT);
    delay_us(10000U);
    uint32_t sgc0_c = r32(DFE_DRVSGC0_START_STAT);
    prints("SGC0 a="); print_hex8(sgc0_a);
    prints(" c="); print_hex8(sgc0_c);
    prints(" m="); print_hex8(r32(DFE_DRVSGC0_INT_TRIG));
    prints(" r2c="); print_hex8(r32(DFE_DRVSGC0_RUN_FLAG));
    prints(" timing="); print_hex8(r32(DFE_DRVSGC0_HV_CYCLE));
    prints(":"); print_hex8(r32(DFE_DRVSGC0_V_END));
    prints(":"); print_hex8(r32(DFE_DRVSGC0_NLR_CFG));
    prints(" a000="); print_hex8(r32(DFE_TOP_CORE_EN_SET));
    prints(" 0200="); print_hex8(r32(DFE_TOP_BRIDGE_SET));
    prints(" 0560="); print_hex8(r32(DFE_TOP_ERR_MASK_SET));
    prints("\n");

    if (standalone) {
        result = (route == SA_USB3) ? sa_capture_usb3(sa_usb3_max_frames) : sa_capture(route == SA_TPG);
        goto mode1_disable_top;
    }
    if (ifmt_probe) {
        int test_iif = ifmt_probe == IFMT_START_WITH_IIF;
        if (test_iif && (r32(IIF0_SGC2_ENABLE) || r32(IIF0_SGC2_REQUEST) ||
                         r32(IIF0_SGC3_ENABLE) || r32(IIF0_SGC3_REQUEST))) {
            prints("IFMT IIF test requires idle and disabled SGC2 and SGC3\n");
            result = 4;
            goto mode1_disable_top;
        }
        if (test_iif) {
            camcore_iif0_set_aux_sgc_enable(1U);
        }
        if (!observe_ifmt_timing(ifmt_probe)) {
            result = 4;
        }
        if (test_iif) {
            camcore_iif0_set_aux_sgc_enable(0U);
            prints("IFMT IIF test restored SGC2/3 enables\n");
        }
        goto mode1_disable_top;
    }

    uint32_t receive_before = dfe_ifmt_read_frame_count();
    prints("MODE1 IFMT at DMA arm frames="); print_hex8(receive_before); prints("\n");
    uint32_t route_before[MODE1_ROUTE_WORD_COUNT];
    uint32_t route_first_receive[MODE1_ROUTE_WORD_COUNT];
    uint32_t route_end[MODE1_ROUTE_WORD_COUNT];
    /* Native IIF start (0x637767c0) enables SGC2/3 only for CamCore/ISP0 routes;
     * direct RdcW0 (res=0x2f) stays inside DFE without touching IIF0 SGC2/3. */
    if (!direct_raw) {
        camcore_iif0_set_aux_sgc_enable(1U);
    }
    sample_mode1_route(route_before);
    uint32_t bof_at_arm = r32(DFE_LNKSGC_BOF) & 1U;
    uint32_t capture_start = r32(TIMER_READ_PA);
    mode1_writer_may_be_active = 1;
    uint32_t writer_base = direct_raw ? DFE_RDCW0_BASE : ISP0_AIF3_BASE;
    uint32_t stride_bytes = packed ? IMX284_MODE1_STRIDE_PIXELS / 16U * 24U
                                   : IMX284_MODE1_STRIDE_PIXELS * 2U;
    uint32_t frame_bytes = stride_bytes * IMX284_MODE1_HEIGHT;
    if (direct_raw) {
        prints(packed ? "MODE1 DMA route=rdcw0-packed\n" : "MODE1 DMA route=rdcw0\n");
        /* Aligned test rectangle. The actual RdcW0 input width is unverified. */
        uint32_t width = packed ? IMX284_MODE1_STRIDE_PIXELS : IMX284_MODE1_WIDTH;
        dfe_rdcw0_configure_and_start(mode1_dma_pa, width, IMX284_MODE1_HEIGHT,
                                      IMX284_MODE1_STRIDE_PIXELS, packed);
    } else {
        w32(0xf3002000U, 0x00001000U);
        w32(ISP0_AIF3_BASE + 0x00U, 2U);
        w32(ISP0_AIF3_BASE + 0x0cU, 0U);
        w32(ISP0_AIF3_BASE + 0x20U, mode1_dma_pa);
        w32(ISP0_AIF3_BASE + 0x24U, IMX284_MODE1_WIDTH * 2U);
        w32(ISP0_AIF3_BASE + 0x28U, (IMX284_MODE1_STRIDE_PIXELS - IMX284_MODE1_WIDTH) * 2U);
        w32(ISP0_AIF3_BASE + 0x2cU, IMX284_MODE1_HEIGHT - 1U);
        dsb();
        w32(ISP0_AIF3_BASE + 0x00U, 3U);
        dsb();
    }
    dfe_ifmt_start_mode1(direct_raw);

    uint32_t peak = 0U, busy_seen = 0U, completed = 0U, fifo_errors = 0U;
    uint32_t receive_active_seen = 0U, link_active_seen = 0U;
    uint32_t active_receive_hv = 0x3fff3fffU;
    uint32_t first_busy = UINT32_MAX, first_receive = UINT32_MAX, first_bof = UINT32_MAX;
    uint32_t aif_status = 0U;
    for (uint32_t s = 0U; s < 5U; ++s) {
        uint32_t started = r32(TIMER_READ_PA);
        uint32_t next_latch = 0U;
        do {
            uint32_t busy = r32(writer_base + 4U) >> 31;
            uint32_t offset = r32(writer_base + 0x10U) - mode1_dma_pa;
            if (offset <= frame_bytes && offset > peak) {
                peak = offset;
            }
            completed |= busy_seen & (busy ^ 1U);
            busy_seen |= busy;
            fifo_errors |= r32(writer_base + 8U) & 0x1fU;
            uint32_t receive_active = r32(DFE_RCVSGC_BASE + 0x10U) & BIT(16);
            receive_active_seen |= receive_active;
            link_active_seen |= r32(DFE_LNKSGC_BASE + 0x10U) & BIT(16);
            uint32_t now = r32(TIMER_READ_PA);
            uint32_t since_arm = now - capture_start;
            if (busy && first_busy == UINT32_MAX) {
                first_busy = since_arm;
            }
            if (first_bof == UINT32_MAX && (r32(DFE_LNKSGC_BOF) & 1U)) {
                first_bof = since_arm;
            }
            if (receive_active && first_receive == UINT32_MAX) {
                first_receive = since_arm;
                sample_mode1_route(route_first_receive);
            }
            aif_status |= r32(DFE_AIF_TOP_BASE + 4U) & (BIT(2) | BIT(1));
            uint32_t elapsed = now - started;
            if (receive_active && active_receive_hv == 0x3fff3fffU && elapsed >= next_latch) {
                active_receive_hv = dfe_ifmt_read_hv_count();
                next_latch = elapsed + 1000U;
            }
        } while (!completed && r32(TIMER_READ_PA) - started < 400000U);
        uint32_t receive_hv = dfe_ifmt_read_hv_count();
        uint32_t receive_frames = dfe_ifmt_read_frame_count();
        prints("MODE1 IFMT HVcnt="); print_hex8(receive_hv);
        prints(" Fcnt="); print_hex8(receive_frames); prints("\n");
        print_poll_sample(s);
        prints("POLL s="); print_dec(s);
        prints(" 8030="); print_hex8(r32(SYNCSEQ_COUNTER));
        prints(" sgc0="); print_hex8(r32(DFE_DRVSGC0_START_STAT));
        prints("\n");
        if (s == 0U) {
            dump_pipeline("P0");
            dump_regs_bin("/tmp/regs_bayer.bin");
        }
        if (completed) {
            break;
        }
    }

    sample_mode1_route(route_end);
    print_mode1_route("before_arm", route_before);
    if (first_receive != UINT32_MAX) {
        print_mode1_route("first_receive", route_first_receive);
    }
    print_mode1_route("end", route_end);
    prints("MODE1 IFMT receive_active_seen="); print_dec(receive_active_seen != 0U);
    prints(" link_active_seen="); print_dec(link_active_seen != 0U); prints("\n");
    prints("MODE1 IFMT active HVcnt="); print_hex8(active_receive_hv); prints("\n");
    prints("MODE1 DMA busy="); print_dec(busy_seen);
    prints(" completed="); print_dec(completed);
    prints(" peak="); print_dec(peak);
    prints(" fifo_errors="); print_hex8(fifo_errors); prints("\n");
    prints("MODE1 W0 timing ticks busy="); print_hex8(first_busy);
    prints(" receive="); print_hex8(first_receive);
    prints(" bof="); print_dec(bof_at_arm); prints(":"); print_hex8(first_bof);
    prints(" aif_err_dly="); print_hex8(aif_status); prints("\n");
    if (direct_raw) {
        /* Native CamAif stop (0x63d23408) stops the formatter before AIF. */
        dfe_rdcw0_disable_formatter();
    }
    int rdc_idle = direct_raw ? stop_rdcw0() : stop_isp0_aif3();
    mode1_writer_may_be_active = !rdc_idle;
    if (!rdc_idle) {
        prints("MODE1 writer still busy after stop; skipping readback\n");
        result = 4;
    } else if (completed && !fifo_errors &&
               peak >= (packed ? frame_bytes : frame_bytes - stride_bytes) &&
               dst_has_nonzero()) {
        if (packed) {
            dump_file("/tmp/bayer_packed.bin", (const uint8_t *)(uintptr_t)regions[5].va,
                      frame_bytes);
        } else if (!analyze_and_maybe_dump("/tmp/bayer_full.raw", IMX284_MODE1_WIDTH,
                                    IMX284_MODE1_HEIGHT, IMX284_MODE1_STRIDE_PIXELS)) {
            result = 4;
        }
    } else {
        prints("MODE1 no completed Bayer frame verified\n");
        result = 4;
    }

    if (!rdc_idle) {
        mode1_writer_may_be_active = !(direct_raw ? stop_rdcw0() : stop_isp0_aif3());
    }
mode1_disable_top:
    dfe_top_disable(dfe_timer_gate, standalone);
    if (!ifmt_probe) {
        camcore_iif0_set_aux_sgc_enable(0U);
    }

mode1_stop_input:
    if (result != 0) {
        dfe_sgc0_set_start_request(0U);
        slvsec_rx_stop();
    }
    camcore_sgc1_stop();
    w32(SEQ_PORT, r32(SEQ_PORT) & ~1U);
    seq_irq_enable(0U);
    dfe_coproc_stop();
    dfe_irq_disable_channel(DFE_IRQ_CH_SYNCSEQ_SPI);
    dfe_irq_disable_channel(DFE_IRQ_CH_SGC0_VD0);
    dfe_irq_disable_channel(DFE_IRQ_CH_SGC0_VD1);

mode1_release_control:
    w32(SYNCSEQ_AUX_EN, aux);
    dfe_irq_disable_channel(DFE_IRQ_CH_DFE_EVENT);
    dfe_irq_disable_channel(DFE_IRQ_CH_SYNCSEQ_AUX);
    soc_crg_disable(SOC_CLK_SLVS_IMAGER);
    imx284_power_off();
    if (entry_req0) {
        w32(PMU_PWR_REQ0, entry_req0);
    }
    if (entry_req1) {
        w32(PMU_PWR_REQ1, entry_req1);
    }
    dsb();
    prints(mode1_writer_may_be_active ? "CLEANED_WRITER_PENDING\n" : "CLEANED_IDLE\n");
    return result;
}

static int run_rdcw0(void) {
    clear_dst_buf(BAYER_LIVE_FRAME_BYTES);
    uint32_t orig_a0154 = r32(0xfc0a0154U);
    uint32_t orig_a0180 = r32(0xfc0a0180U);
    uint32_t orig_a8700 = r32(0xfc0a8700U);
    uint32_t orig_a1200 = r32(0xfc0a1200U);
    uint32_t orig_a1300 = r32(0xfc0a1300U);
    uint32_t orig_a1354 = r32(0xfc0a1354U);
    uint32_t orig_a13d0 = r32(0xfc0a13d0U);
    w32(0xfc0a0000U, 0x00000002U);
    w32(0xfc0a0000U, 0x00000080U);
    w32(0xfc0a0000U, 0x00008000U);
    dsb();
    w32(0xfc0a0154U, 0x40000000U);
    w32(0xfc0a0180U, 0x00010000U);
    w32(0xfc0a1300U, 0x00000001U);
    w32(0xfc0a1200U, 0x00000001U);
    dsb();
    uint32_t su_cnt = (uint32_t)(sizeof(dfe_mode5_setup_writes) / sizeof(dfe_mode5_setup_writes[0]));
    for (uint32_t i = 0U; i < su_cnt; ++i) {
        uint32_t a = dfe_mode5_setup_writes[i].addr;
        if (a >= 0xfc0a1200U && a <= 0xfc0a13ecU) {
            w32(a, dfe_mode5_setup_writes[i].value);
        }
    }
    w32(0xfc0a1350U, 0x00000000U);
    w32(0xfc0a1354U, 0x01fb0497U);
    w32(0xfc0a1358U, 0x3ffe3ffeU);
    w32(0xfc0a135cU, 0x3ffe3ffeU);
    w32(0xfc0a132cU, 0x00000000U);
    w32(0xfc0a13d0U, 0x08c00000U);
    w32(0xfc0a8700U, 0x00000100U);
    w32(0xfc0a8704U, 0x00000001U);
    w32(0xfc0a8804U, 0x00000001U);
    w32(0xfc0a8900U, 0x00000001U);
    w32(0xfc0a0504U, 0x000001c0U);
    w32(0xfc0a0564U, 0x000001c0U);
    w32(0xfc0a8014U, 0x00000000U);
    w32(0xfc0a9000U, 0x00000004U);
    w32(0xfc0a9000U, 0x00000002U);
    w32(0xfc0a9204U, 0x00000000U);
    w32(0xfc0a9274U, 0x00000000U);
    w32(0xfc0a9278U, 0x00000000U);
    dsb();
    w32(RDCW0_BASE + 0x20U, BAYER_DST_PA);
    w32(RDCW0_BASE + 0x24U, 0xf98U);
    w32(RDCW0_BASE + 0x28U, 0x28U);
    w32(RDCW0_BASE + 0x2cU, 0x240U);
    dsb();
    w32(RDCW0_BASE, 3U);
    dsb();
    w32(0xfc0a13dcU, 0U);
    w32(0xfc0a1310U, 1U);
    w32(0xfc0a1210U, 1U);
    dsb();

    for (uint32_t s = 0U; s < 3U; ++s) {
        delay_us(100000U);
        print_poll_sample(s);
        if (s == 0U) {
            dump_pipeline("P0");
        }
    }

    (void)analyze_and_maybe_dump("/tmp/bayer_rdcw0.raw", BAYER_LIVE_WIDTH,
                                 BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
    stop_rdcw0();
    w32(0xfc0a1310U, 0U);
    w32(0xfc0a1210U, 0U);
    w32(0xfc0a13d0U, orig_a13d0);
    w32(0xfc0a1354U, orig_a1354);
    w32(0xfc0a1300U, orig_a1300);
    w32(0xfc0a1200U, orig_a1200);
    w32(0xfc0a0154U, orig_a0154);
    w32(0xfc0a0180U, orig_a0180);
    w32(0xfc0a8700U, orig_a8700);
    w32(0xfc0a8014U, 0x00010000U);
    dsb();
    return 0;
}

static int run_rdcw0_live(int packed) {
    if ((r32(RDCW0_BASE + 4U) & 0xc0000000U) || (r32(DFE_RDCW0_CTL) & 1U)) {
        prints("LIVE RdcW0 pre-busy: st=");
        print_hex8(r32(RDCW0_BASE + 4U));
        prints(" ctl=");
        print_hex8(r32(DFE_RDCW0_CTL));
        prints(" — resetting AIF/RdcW0...\n");
        w32(DFE_TOP_CORE_EN_SET, DFE_CORE_BIT_RDC | DFE_CORE_BIT_AIF | BIT(19) | BIT(24));
        w32(0xfc0a9000U, 0x00000004U);
        w32(0xfc0a9000U, 0x00000002U);
        dsb();
        dfe_rdcw0_disable_formatter();
        (void)stop_rdcw0();
        if ((r32(RDCW0_BASE + 4U) & 0x80000000U) || (r32(DFE_RDCW0_CTL) & 1U)) {
            prints("LIVE RdcW0 still busy after reset: st=");
            print_hex8(r32(RDCW0_BASE + 4U));
            prints("\n");
            return 3;
        }
    }
    if (!open_capture_destination(1, 0)) {
        return 3;
    }
    uint32_t width = BAYER_LIVE_WIDTH;
    uint32_t stride_bytes = packed ? (BAYER_LIVE_STRIDE_PIXELS / 16U) * 24U
                                   : BAYER_LIVE_STRIDE_PIXELS * 2U;
    uint32_t frame_bytes = stride_bytes * BAYER_LIVE_HEIGHT;
    clear_dst_buf(BAYER_LIVE_FRAME_BYTES);

    uint32_t orig_xbar_in0 = r32(0xfc0a0150U);
    uint32_t orig_xbar_in1 = r32(0xfc0a0154U);
    uint32_t orig_xbar_out2 = r32(0xfc0a0178U);
    uint32_t orig_xbar_out4 = r32(0xfc0a0180U);
    uint32_t orig_a0500 = r32(0xfc0a0500U);
    uint32_t orig_a0504 = r32(0xfc0a0504U);
    uint32_t orig_a0560 = r32(0xfc0a0560U);
    uint32_t orig_a0564 = r32(0xfc0a0564U);
    uint32_t orig_a8014 = r32(DFE_RDC_CTL);
    prints("LIVE_PRE top="); print_hex8(r32(DFE_TOP_CORE_EN_SET));
    prints(" xbar0="); print_hex8(orig_xbar_in0);
    prints(" xbar1="); print_hex8(orig_xbar_in1);
    prints(" out2="); print_hex8(orig_xbar_out2);
    prints(" out4="); print_hex8(orig_xbar_out4);
    prints(" sif="); print_hex8(r32(DFE_SIF2_STATUS));
    prints(" sg2="); print_hex8(r32(0xfc0a1310U));
    prints(" d0="); print_hex8(r32(0xfc0a13d0U));
    prints(" dst="); print_hex8(mode1_dma_pa);
    prints("\n");
    prints("LIVE_RDC 0500="); print_hex8(orig_a0500);
    prints(" 0504="); print_hex8(orig_a0504);
    prints(" 0560="); print_hex8(orig_a0560);
    prints(" 0564="); print_hex8(orig_a0564);
    prints(" 1354="); print_hex8(r32(0xfc0a1354U));
    prints(" 1c0c="); print_hex8(r32(0xfc0a1c0cU));
    prints(" 1c20="); print_hex8(r32(0xfc0a1c20U));
    prints(" 1c50="); print_hex8(r32(0xfc0a1c50U));
    prints(" 1c5c="); print_hex8(r32(0xfc0a1c5cU));
    prints(" 800c="); print_hex8(r32(0xfc0a800cU));
    prints(" 8014="); print_hex8(orig_a8014);
    prints(" 8900="); print_hex8(r32(0xfc0a8900U));
    prints(" 9000="); print_hex8(r32(0xfc0a9000U));
    prints(" 9004="); print_hex8(r32(0xfc0a9004U));
    prints(" mwrap="); print_hex8(r32(0xfc0a7000U));
    prints(":"); print_hex8(r32(0xfc0a7040U));
    prints(":"); print_hex8(r32(0xfc0a7044U));
    prints(" isp3="); print_hex8(r32(0xf3002380U));
    prints(":"); print_hex8(r32(0xf3002384U));
    prints(":"); print_hex8(r32(0xf3002390U));
    prints(":"); print_hex8(r32(0xf30023a0U));
    prints("\n");

    w32(DFE_TOP_CORE_EN_SET, DFE_CORE_BIT_RDC | DFE_CORE_BIT_AIF | BIT(19) | BIT(24));
    w32(0xfc0a0150U, orig_xbar_in0 | 0x40000000U);
    w32(0xfc0a0180U, orig_xbar_out4 | 0x00020000U);
    w32(0xfc0a9000U, 0x00000004U);
    w32(0xfc0a9000U, 0x00000002U);
    if (packed) {
        w32(0xfc0a0504U, 0x000000c0U);
        w32(0xfc0a0564U, 0x000000c0U);
        w32(0xfc0a0500U, 0x00000100U);
        w32(0xfc0a0560U, 0x00000100U);
    }
    dsb();

    mode1_writer_may_be_active = 1;
    dfe_rdcw0_configure_and_start(mode1_dma_pa, width, BAYER_LIVE_HEIGHT,
                                  BAYER_LIVE_STRIDE_PIXELS, packed);
    prints("LIVE_POST x0="); print_hex8(r32(0xfc0a0150U));
    prints(" o4="); print_hex8(r32(0xfc0a0180U));
    prints(" 0500="); print_hex8(r32(0xfc0a0500U));
    prints(" 0560="); print_hex8(r32(0xfc0a0560U));
    prints(" 8014="); print_hex8(r32(DFE_RDC_CTL));
    prints(" 8900="); print_hex8(r32(0xfc0a8900U));
    prints(" 8910="); print_hex8(r32(0xfc0a8910U));
    prints(" 9224="); print_hex8(r32(DFE_RDCW0_LINE_BYTES));
    prints(" 9228="); print_hex8(r32(DFE_RDCW0_LINE_GAP));
    prints(" 922c="); print_hex8(r32(DFE_RDCW0_HEIGHT_M1));
    prints(" 9004="); print_hex8(r32(0xfc0a9004U));
    prints(" 9208="); print_hex8(r32(DFE_RDCW0_BASE + 8U));
    prints(" 9274="); print_hex8(r32(DFE_RDCW0_BASE + 0x74U));
    prints(" 9278="); print_hex8(r32(DFE_RDCW0_BASE + 0x78U));
    prints("\n");

    uint32_t peak = 0U, busy_seen = 0U, idle_after_busy = 0U, errors = 0U;
    uint32_t began = r32(TIMER_READ_PA), next_log = 0U;
    for (;;) {
        uint32_t elapsed = r32(TIMER_READ_PA) - began;
        uint32_t status = r32(RDCW0_BASE + 4U);
        uint32_t cursor = r32(RDCW0_BASE + 0x10U);
        uint32_t offset = cursor - mode1_dma_pa;
        uint32_t busy = status >> 31;
        idle_after_busy |= busy_seen & (busy ^ 1U);
        busy_seen |= busy;
        errors |= r32(RDCW0_BASE + 8U);
        if (offset <= frame_bytes && offset > peak) {
            peak = offset;
        }
        if (elapsed >= next_log) {
            prints("LIVE_POLL ctl="); print_hex8(r32(RDCW0_BASE));
            prints(" st="); print_hex8(status);
            prints(" err="); print_hex8(r32(RDCW0_BASE + 8U));
            prints(" cur="); print_hex8(cursor);
            prints(" fcnt="); print_hex8(dfe_ifmt_read_frame_count());
            prints("\n");
            next_log += 120000U;
        }
        if (idle_after_busy && peak >= stride_bytes) {
            break;
        }
        if (elapsed >= 700000U) {
            break;
        }
    }

    prints("LIVE DMA busy="); print_dec(busy_seen);
    prints(" completed="); print_dec(idle_after_busy);
    prints(" peak="); print_dec(peak);
    prints(" err="); print_hex8(errors);
    prints("\n");

    dfe_rdcw0_disable_formatter();
    int idle = stop_rdcw0();
    mode1_writer_may_be_active = !idle;
    if ((idle || peak > 0U) && dst_has_nonzero()) {
        if (packed) {
            dump_file("/tmp/bayer_packed.bin", (const uint8_t *)(uintptr_t)regions[5].va, frame_bytes);
        } else {
            (void)analyze_and_maybe_dump("/tmp/bayer_rdcw0.raw", BAYER_LIVE_WIDTH,
                                         BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
        }
    } else {
        (void)analyze_and_maybe_dump(0, BAYER_LIVE_WIDTH, BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
    }

    w32(0xfc0a0150U, orig_xbar_in0);
    w32(0xfc0a0154U, orig_xbar_in1);
    w32(0xfc0a0180U, orig_xbar_out4);
    w32(0xfc0a0500U, orig_a0500);
    w32(0xfc0a0504U, orig_a0504);
    w32(0xfc0a0560U, orig_a0560);
    w32(0xfc0a0564U, orig_a0564);
    w32(DFE_RDC_CTL, orig_a8014);
    dsb();
    return idle ? 0 : 4;
}

static void log_nonzero_range(const char *tag, uint32_t base, uint32_t bytes) {
    uint32_t printed = 0U;
    prints(tag);
    for (uint32_t off = 0U; off < bytes; off += 4U) {
        uint32_t v = r32(base + off);
        if (!v) {
            continue;
        }
        if ((printed % 6U) == 0U && printed > 0U) {
            prints("\n");
            prints(tag);
        }
        prints(" "); print_hex8(base + off);
        prints("="); print_hex8(v);
        ++printed;
        if (printed >= 64U) {
            prints(" ...");
            break;
        }
    }
    if (!printed) {
        prints(" (all zero)");
    }
    prints("\n");
}

static void log_isp0_snapshot(const char *tag) {
    prints(tag);
    prints(" top="); print_hex8(r32(0xf3000000U));
    prints(" r08="); print_hex8(r32(0xf3000008U));
    prints(" r10="); print_hex8(r32(0xf3000010U));
    prints(" c38="); print_hex8(r32(0xf3000038U));
    prints(" irq="); print_hex8(r32(0xf3000048U));
    prints(" 050="); print_hex8(r32(0xf3000050U));
    prints(" 118="); print_hex8(r32(0xf3000118U));
    prints(" 11c="); print_hex8(r32(0xf300011cU));
    prints(" 178="); print_hex8(r32(0xf3000178U));
    prints(" 180="); print_hex8(r32(0xf3000180U));
    prints(" 2000="); print_hex8(r32(0xf3002000U));
    prints(" 2008="); print_hex8(r32(0xf3002008U));
    prints("\n");
    for (uint32_t ch = 0U; ch < 6U; ++ch) {
        uint32_t base = 0xf3002200U + ch * 0x80U;
        uint32_t ctl = r32(base + 0x00U), st = r32(base + 0x04U);
        uint32_t cur = r32(base + 0x10U), pa = r32(base + 0x20U);
        uint32_t stride = r32(base + 0x24U), rows = r32(base + 0x2cU);
        if (!(ctl | st | cur | pa | stride | rows)) {
            continue;
        }
        prints(tag);
        prints("_AIF"); print_hex8(ch);
        prints(" ctl="); print_hex8(ctl);
        prints(" st="); print_hex8(st);
        prints(" cur="); print_hex8(cur);
        prints(" pa="); print_hex8(pa);
        prints(" line="); print_hex8(stride);
        prints(" rows="); print_hex8(rows);
        prints("\n");
    }
    prints(tag);
    prints("_DFE top="); print_hex8(r32(0xfc0a0000U));
    prints(" xbar0="); print_hex8(r32(0xfc0a0010U));
    prints(" out2="); print_hex8(r32(0xfc0a0018U));
    prints(" sif="); print_hex8(r32(0xfc0a1354U));
    prints(" mwrap="); print_hex8(r32(0xfc0a7000U));
    prints(":"); print_hex8(r32(0xfc0a7040U));
    prints(":"); print_hex8(r32(0xfc0a7044U));
    prints(" aif4="); print_hex8(r32(0xfc0ac200U));
    prints(":"); print_hex8(r32(0xfc0ac220U));
    prints(" mif="); print_hex8(r32(0xf3120000U));
    prints(":"); print_hex8(r32(0xf3122000U));
    prints(":"); print_hex8(r32(0xf3123000U));
    prints(" r488="); print_hex8(r32(0xf3120488U));
    prints(" r48c="); print_hex8(r32(0xf312048cU));
    prints(" m2004="); print_hex8(r32(0xf3122004U));
    prints(" c00="); print_hex8(r32(0xf3010000U));
    prints(":"); print_hex8(r32(0xf3010008U));
    prints(":"); print_hex8(r32(0xf301000cU));
    prints(":"); print_hex8(r32(0xf3010018U));
    prints("\n");
    log_nonzero_range("ISP0_000", 0xf3000000U, 0x0500U);
    log_nonzero_range("ISP0_500", 0xf3000500U, 0x0480U);
    log_nonzero_range("ISP0_2000", 0xf3002000U, 0x0500U);
    log_nonzero_range("ARB_4000", 0xf2804000U, 0x0140U);
    log_nonzero_range("DFE_AC000", 0xfc0ac000U, 0x0300U);
    log_nonzero_range("CAMCORE_000", 0xf3010000U, 0x0400U);
    log_nonzero_range("CAMCORE_400", 0xf3010400U, 0x0700U);
}

static int arm_and_poll_isp0_aif3(const char *tag, uint32_t line_bytes,
                                  uint32_t gap_bytes, uint32_t frame_bytes,
                                  int pulse_camcore, uint32_t *out_peak) {
    if (!stop_isp0_aif3()) {
        prints(tag);
        prints(" pre-busy ctl="); print_hex8(r32(ISP0_AIF3_BASE + 0x00U));
        prints(" st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
        prints("\n");
        return 0;
    }
    w32(ISP0_AIF3_BASE + 0x00U, 2U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, mode1_dma_pa);
    w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
    w32(ISP0_AIF3_BASE + 0x28U, gap_bytes);
    w32(ISP0_AIF3_BASE + 0x2cU, BAYER_LIVE_HEIGHT - 1U);
    dsb();
    mode1_writer_may_be_active = 1;
    w32(ISP0_AIF3_BASE + 0x00U, 3U);
    if (pulse_camcore) {
        dsb();
        w32(0xf3010004U, 0U);
        dsb();
        w32(0xf3010004U, 1U);
        dsb();
    }

    uint32_t began = r32(TIMER_READ_PA), next_log = 0U, logs = 0U;
    uint32_t busy_seen = 0U, active_seen = 0U, peak = 0U, completed = 0U;
    uint32_t prev_ctl = 0xffffffffU, prev_st = 0xffffffffU, prev_cur = 0xffffffffU;
    uint32_t fcnt_start = dfe_ifmt_read_frame_count();
    for (;;) {
        uint32_t elapsed = r32(TIMER_READ_PA) - began;
        uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
        uint32_t status = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t cursor = r32(ISP0_AIF3_BASE + 0x10U);
        if (cursor >= mode1_dma_pa && (cursor - mode1_dma_pa) <= (frame_bytes + 4096U)) {
            uint32_t off = cursor - mode1_dma_pa;
            if (off > peak) {
                peak = off;
            }
        }
        if ((ctl & 1U) || (status & 0x80000000U)) {
            busy_seen = 1U;
        }
        if (status & 0x80000000U) {
            active_seen = 1U;
        }
        if (active_seen && !(status & 0x80000000U) && !(ctl & 1U) && peak > 0U) {
            completed = 1U;
        }
        int changed = (ctl != prev_ctl || status != prev_st || cursor != prev_cur) && logs < 12U;
        if (changed || elapsed >= next_log || completed || elapsed >= 180000U) {
            prints(tag);
            prints("_POLL t="); print_hex8(elapsed);
            prints(" ctl="); print_hex8(ctl);
            prints(" st="); print_hex8(status);
            prints(" cur="); print_hex8(cursor);
            prints(" top="); print_hex8(r32(0xf3000000U));
            prints(" irq="); print_hex8(r32(0xf3000048U));
            prints(" fcnt="); print_hex8(dfe_ifmt_read_frame_count());
            prints("\n");
            prev_ctl = ctl; prev_st = status; prev_cur = cursor;
            ++logs;
            if (elapsed >= next_log) {
                next_log = elapsed + 60000U;
            }
        }
        if (completed || elapsed >= 180000U) {
            break;
        }
    }
    int idle = stop_isp0_aif3();
    mode1_writer_may_be_active = !idle;
    prints(tag);
    prints(" summary idle="); print_dec(idle);
    prints(" busy="); print_dec((int)busy_seen);
    prints(" completed="); print_dec((int)completed);
    prints(" peak="); print_dec((int)peak);
    prints(" fcnt_d="); print_dec((int)(dfe_ifmt_read_frame_count() - fcnt_start));
    prints("\n");
    if (out_peak) {
        *out_peak = peak;
    }
    return idle;
}

static void isp0_log_head(const char *tag) {
    const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
    prints(tag);
    prints("_HEAD");
    for (uint32_t i = 0U; i < 8U; ++i) {
        prints(" "); print_hex8(w[i]);
    }
    uint32_t first_row = 0xffffffffU, last_row = 0U, nz_rows = 0U;
    uint32_t row_words = (BAYER_LIVE_STRIDE_PIXELS * 2U) / 4U;
    uint32_t active_words = (BAYER_LIVE_WIDTH * 2U) / 4U;
    for (uint32_t y = 0U; y < BAYER_LIVE_HEIGHT; ++y) {
        const volatile uint32_t *row = w + y * row_words;
        int any = 0;
        for (uint32_t x = 0U; x < active_words; ++x) {
            if (row[x] != 0U) {
                any = 1;
                break;
            }
        }
        if (any) {
            if (first_row == 0xffffffffU) {
                first_row = y;
            }
            last_row = y;
            ++nz_rows;
        }
    }
    prints(" rows="); print_dec((int)nz_rows);
    prints("["); print_dec((int)first_row);
    prints(".."); print_dec((int)last_row);
    prints("]\n");
}

static int run_isp0_live(void) {
    if (!open_capture_destination(1, 1) && !open_capture_destination(1, 0)) {
        prints("ISP0_LIVE DMM allocation failed\n");
        return 1;
    }
    log_isp0_snapshot("ISP0_PRE");
    uint32_t line_bytes = BAYER_LIVE_WIDTH * 2U;
    uint32_t gap_bytes = (BAYER_LIVE_STRIDE_PIXELS - BAYER_LIVE_WIDTH) * 2U;
    uint32_t frame_bytes = BAYER_LIVE_FRAME_BYTES;

    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0038 = r32(0xf3000038U);
    uint32_t orig_0090 = r32(0xf3000090U);
    uint32_t orig_0178 = r32(0xf3000178U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_arb_4114 = r32(0xf2804114U);

    uint32_t orig_d018 = r32(0xfc0a0018U);
    uint32_t orig_d028 = r32(0xfc0a0028U);
    uint32_t orig_d030 = r32(0xfc0a0030U);
    uint32_t orig_d150 = r32(0xfc0a0150U);
    uint32_t orig_d15c = r32(0xfc0a015cU);
    uint32_t orig_d160 = r32(0xfc0a0160U);
    uint32_t orig_d164 = r32(0xfc0a0164U);
    uint32_t orig_d178 = r32(0xfc0a0178U);
    uint32_t orig_d184 = r32(0xfc0a0184U);

    /* Pass 1: STOCK_LIVE ISP0/ARB bits only, DFE untouched. */
    w32(0xf3000008U, 0x08U);
    w32(0xf3000000U, 0x08U);
    w32(0xf2804114U, 0x40000470U);
    w32(0xf300017cU, 0x38U);
    w32(0xf3000090U, 2U);
    w32(0xf30001c0U, 0x00007fbcU);
    w32(0xf3000478U, 1U);
    dsb();
    prints("ISP0_P1_MUX 0090="); print_hex8(r32(0xf3000090U));
    prints(" 0178="); print_hex8(r32(0xf3000178U));
    prints(" 01c0="); print_hex8(r32(0xf30001c0U));
    prints(" 0478="); print_hex8(r32(0xf3000478U));
    prints(" arb4114="); print_hex8(r32(0xf2804114U));
    prints("\n");

    clear_dst_buf(frame_bytes);
    uint32_t peak = 0U, nz = 0U;
    int idle = arm_and_poll_isp0_aif3("ISP0_P1", line_bytes, gap_bytes, frame_bytes, 0, &peak);
    if (idle) {
        nz = analyze_and_maybe_dump(0, BAYER_LIVE_WIDTH, BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
        if (nz > 0U) {
            isp0_log_head("ISP0_P1");
        }
    }

    /* Pass 2: Add DFE ISP0_AIF3 crossbar bits OR-ed with LiveView's 0150/0178/0018/0030. */
    if (idle && nz < (BAYER_LIVE_WIDTH * BAYER_LIVE_HEIGHT) / 4U) {
        w32(0xfc0a0150U, orig_d150 | 0x00040000U);
        w32(0xfc0a015cU, 0x02000000U);
        w32(0xfc0a0160U, 0x00020400U);
        w32(0xfc0a0164U, 0x08000000U);
        w32(0xfc0a0178U, orig_d178 | 0x00100000U);
        w32(0xfc0a0184U, 0x00080010U);
        w32(0xfc0a0018U, orig_d018 | 0x00080000U);
        w32(0xfc0a0030U, orig_d030 | 0x00001000U);
        dsb();
        prints("ISP0_P2_DFE 0150="); print_hex8(r32(0xfc0a0150U));
        prints(" 015c="); print_hex8(r32(0xfc0a015cU));
        prints(" 0160="); print_hex8(r32(0xfc0a0160U));
        prints(" 0178="); print_hex8(r32(0xfc0a0178U));
        prints(" 0184="); print_hex8(r32(0xfc0a0184U));
        prints(" 0018="); print_hex8(r32(0xfc0a0018U));
        prints(" 0030="); print_hex8(r32(0xfc0a0030U));
        prints("\n");
        clear_dst_buf(frame_bytes);
        idle = arm_and_poll_isp0_aif3("ISP0_P2", line_bytes, gap_bytes, frame_bytes, 0, &peak);
        if (idle) {
            nz = analyze_and_maybe_dump(0, BAYER_LIVE_WIDTH, BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
            if (nz > 0U) {
                isp0_log_head("ISP0_P2");
            }
        }
    }

    /* Pass 3: Exact STOCK_LIVE DFE crossbar + 0xf3000038 = 0x100. */
    if (idle && nz < (BAYER_LIVE_WIDTH * BAYER_LIVE_HEIGHT) / 4U) {
        w32(0xfc0a0150U, 0x00040000U);
        w32(0xfc0a0178U, 0x00100000U);
        w32(0xfc0a0028U, 0U);
        w32(0xf3000038U, 0x00000100U);
        dsb();
        prints("ISP0_P3_DFE 0150="); print_hex8(r32(0xfc0a0150U));
        prints(" 0178="); print_hex8(r32(0xfc0a0178U));
        prints(" 0028="); print_hex8(r32(0xfc0a0028U));
        prints(" 0038="); print_hex8(r32(0xf3000038U));
        prints("\n");
        clear_dst_buf(frame_bytes);
        idle = arm_and_poll_isp0_aif3("ISP0_P3", line_bytes, gap_bytes, frame_bytes, 0, &peak);
        if (idle) {
            nz = analyze_and_maybe_dump(0, BAYER_LIVE_WIDTH, BAYER_LIVE_HEIGHT, BAYER_LIVE_STRIDE_PIXELS);
            if (nz > 0U) {
                isp0_log_head("ISP0_P3");
            }
        }
    }

    w32(0xfc0a0184U, orig_d184);
    w32(0xfc0a0178U, orig_d178);
    w32(0xfc0a0164U, orig_d164);
    w32(0xfc0a0160U, orig_d160);
    w32(0xfc0a015cU, orig_d15c);
    w32(0xfc0a0150U, orig_d150);
    w32(0xfc0a0030U, orig_d030);
    w32(0xfc0a0028U, orig_d028);
    w32(0xfc0a0018U, orig_d018);

    w32(0xf3000038U, orig_0038);
    w32(0xf3000090U, orig_0090);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3000478U, orig_0478);
    if (orig_0178 & 0x38U) {
        w32(0xf3000178U, orig_0178 & 0x38U);
    }
    if (idle) {
        w32(0xf2804114U, orig_arb_4114);
        if (!(orig_0000 & 0x08U)) {
            w32(0xf3000004U, 0x08U);
        }
        if (!(orig_0008 & 0x08U)) {
            w32(0xf300000cU, 0x08U);
        }
    }
    dsb();

    if (!idle) {
        prints("ISP0_LIVE wedged after stop\n");
        return 4;
    }
    if (nz >= (BAYER_LIVE_WIDTH * BAYER_LIVE_HEIGHT) / 4U) {
        (void)dump_file("/tmp/bayer_isp0.raw", (const uint8_t *)(uintptr_t)regions[5].va, frame_bytes);
        return 0;
    }
    return 4;
}

/* Observe native preview. Only latch mode writes the two position requests. */
static int run_iif0_monitor(int latch) {
    static const uint16_t offsets[] = {
        0x300,0x310,0x314,0x318,0x32c,0x330,0x334,0x338,0x33c,0x358,0x35c,
        0x400,0x410,0x428,0x42c,0x438,0x43c,0x478,0x47c
    };
    enum { count = sizeof(offsets) / sizeof(offsets[0]) };
    uint32_t low[count], high[count], previous[count], changes[count] = {0};
    uint32_t prior = r32(TIMER_READ_PA), start = prior, gap = 0;
    uint32_t frames = 0, first = 0, last = 0;
    uint32_t prior_state = 0, events = 0;
    struct { uint32_t tick, state; } edges[96];
    struct { uint32_t tick, s2, s3, p2, p3, ack; } counters[24];
    unsigned samples = 0;
    for (unsigned i = 0; i < count; ++i)
        low[i] = high[i] = previous[i] = r32(SGC1_TOP_BASE + offsets[i]);
    while (r32(TIMER_READ_PA) - start < 800000U) {
        uint32_t tick = r32(TIMER_READ_PA);
        if (tick - prior > gap) gap = tick - prior;
        prior = tick;
        uint32_t state = ((r32(0xf3002404U) >> 31) |
                          ((r32(0xf3120310U) >> 15) & 2U) |
                          ((r32(0xf3120410U) >> 14) & 4U) |
                          ((r32(0xf3000410U) >> 13) & 8U));
        if (tick != start && ((state ^ prior_state) || !events) && events < 96U) {
            edges[events].tick = tick - start;
            edges[events++].state = state;
        }
        if ((state & 1U) && !(prior_state & 1U)) {
            if (!frames) first = tick;
            last = tick;
            ++frames;
        }
        prior_state = state;
        if (latch && (state & 6U) == 6U && samples < 24U &&
            (!samples || tick - start - counters[samples-1].tick >= 4000U) &&
            !(r32(0xf3120314U) & 1U) && !(r32(0xf3120414U) & 1U)) {
            w32(0xf3120314U, 1U);
            w32(0xf3120414U, 1U);
            dsb();
            counters[samples].tick = tick - start;
            counters[samples].ack = (r32(0xf3120314U) & 1U) | ((r32(0xf3120414U) & 1U) << 1);
            counters[samples].s2 = r32(0xf3120310U);
            counters[samples].s3 = r32(0xf3120410U);
            counters[samples].p2 = r32(0xf3120318U);
            counters[samples++].p3 = r32(0xf3120418U);
        }
        for (unsigned i = 0; i < count; ++i) {
            uint32_t value = r32(SGC1_TOP_BASE + offsets[i]);
            if (value < low[i]) low[i] = value;
            if (value > high[i]) high[i] = value;
            if (value != previous[i]) ++changes[i];
            previous[i] = value;
        }
        (void)sleep_us(100U);
    }
    for (unsigned i = 0; i < samples; ++i) {
        prints("IIF0_LATCH "); print_dec(counters[i].tick);
        prints(" "); print_hex8(counters[i].s2); prints(" "); print_hex8(counters[i].s3);
        prints(" "); print_hex8(counters[i].p2); prints(" "); print_hex8(counters[i].p3);
        prints(" "); print_dec(counters[i].ack); prints("\n");
    }
    for (unsigned i = 0; i < events; ++i) {
        prints("IIF0_EDGE "); print_dec(edges[i].tick); prints(" ");
        print_hex8(edges[i].state); prints("\n");
    }
    for (unsigned i = 0; i < count; ++i) {
        prints("IIF0_RANGE "); print_hex8(offsets[i]); prints(" ");
        print_hex8(low[i]); prints(" "); print_hex8(high[i]); prints(" ");
        print_dec(changes[i]); prints("\n");
    }
    prints("IIF0_TRACE frames="); print_dec(frames);
    prints(" elapsed_ticks="); print_dec(last-first);
    prints(" max_gap_ticks="); print_dec(gap); prints("\n");
    log_nonzero_range("IIF0_SNAPSHOT", SGC1_TOP_BASE, 0x04a0U);
    log_nonzero_range("IIF0_MIF2", 0xf3122000U, 0x0200U);
    log_nonzero_range("IIF0_MIF3", 0xf3123000U, 0x0200U);
    log_nonzero_range("IIF0_CAMHEAD", 0xf3000400U, 0x0090U);
    return 0;
}

static int run_isp0_stock_snap(void) {
    log_isp0_snapshot("STOCK_PRE");
    log_nonzero_range("PRE_ISP0_000", 0xf3000000U, 0x0220U);
    log_nonzero_range("PRE_ISP0_400", 0xf3000400U, 0x0100U);
    log_nonzero_range("PRE_ARB_4100", 0xf2804100U, 0x0040U);
    log_nonzero_range("PRE_MIF_000", 0xf3120000U, 0x0500U);
    log_nonzero_range("PRE_MIF_2000", 0xf3122000U, 0x0500U);
    log_nonzero_range("PRE_DFE_TOP", 0xfc0a0000U, 0x0570U);

    uint32_t began = r32(TIMER_READ_PA);
    for (;;) {
        uint32_t elapsed = r32(TIMER_READ_PA) - began;
        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t pa = r32(ISP0_AIF3_BASE + 0x20U);
        uint32_t line = r32(ISP0_AIF3_BASE + 0x24U);
        if (((st & 0x80000000U) != 0U) && (pa != 0U) && (line != 0U)) {
            prints("STOCK_AIF3_TRIGGER t="); print_hex8(elapsed);
            prints(" cur="); print_hex8(r32(ISP0_AIF3_BASE + 0x10U));
            prints(" pa="); print_hex8(pa);
            prints(" line="); print_hex8(line);
            prints(" rows="); print_hex8(r32(ISP0_AIF3_BASE + 0x2cU));
            prints("\n");
            log_isp0_snapshot("STOCK_LIVE");
            log_nonzero_range("LIVE_ISP0_000", 0xf3000000U, 0x0220U);
            log_nonzero_range("LIVE_ISP0_400", 0xf3000400U, 0x0100U);
            log_nonzero_range("LIVE_ARB_4100", 0xf2804100U, 0x0040U);
            log_nonzero_range("LIVE_MIF_000", 0xf3120000U, 0x0500U);
            log_nonzero_range("LIVE_MIF_2000", 0xf3122000U, 0x0500U);
            log_nonzero_range("LIVE_DFE_TOP", 0xfc0a0000U, 0x0570U);
            return 0;
        }
        if (elapsed >= 10000000U) {
            break;
        }
    }
    prints("STOCK_AIF3_TIMEOUT\n");
    return 4;
}

static void stage0_fill_canary(uint32_t off, uint32_t bytes, uint32_t pat) {
    volatile uint32_t *p = (volatile uint32_t *)(regions[5].va + off);
    for (uint32_t i = 0U; i < bytes / 4U; ++i) {
        p[i] = pat;
    }
    dsb();
}

static void stage0_report_region(const char *tag, uint32_t off, uint32_t bytes, uint32_t pat) {
    const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + off);
    uint32_t words = bytes / 4U;
    uint32_t changed_words = 0U;
    uint32_t first_off = 0xffffffffU, last_off = 0U;
    uint32_t sample[4] = {0U, 0U, 0U, 0U};
    for (uint32_t i = 0U; i < words; ++i) {
        uint32_t v = p[i];
        if (v != pat) {
            if (changed_words < 4U) {
                sample[changed_words] = v;
            }
            if (first_off == 0xffffffffU) {
                first_off = off + i * 4U;
            }
            last_off = off + i * 4U;
            ++changed_words;
        }
    }
    prints(tag);
    prints(" changed_words="); print_dec(changed_words);
    prints(" changed_bytes="); print_dec(changed_words * 4U);
    prints(" first_off="); print_hex8(first_off);
    prints(" last_off="); print_hex8(last_off);
    if (changed_words > 0U) {
        prints(" w0..w3=");
        for (uint32_t j = 0U; j < 4U && j < changed_words; ++j) {
            if (j) prints(":");
            print_hex8(sample[j]);
        }
    }
    prints("\n");
}

static int stage0_poll_aif3(const char *tag, uint32_t timeout_us) {
    uint32_t began = r32(TIMER_READ_PA);
    uint32_t logs = 0U;
    uint32_t prev_ctl = 0xffffffffU, prev_st = 0xffffffffU, prev_fifo = 0xffffffffU;
    uint32_t prev_cur = 0xffffffffU, prev_irq = 0xffffffffU;
    uint32_t busy_seen = 0U, done = 0U;
    uint32_t ctl = 0U, st = 0U, fifo = 0U, cur = 0U, irq = 0U;
    for (;;) {
        uint32_t elapsed = r32(TIMER_READ_PA) - began;
        ctl = r32(ISP0_AIF3_BASE + 0x00U);
        st = r32(ISP0_AIF3_BASE + 0x04U);
        fifo = r32(ISP0_AIF3_BASE + 0x08U);
        cur = r32(ISP0_AIF3_BASE + 0x10U);
        irq = r32(0xf3002000U) & 0x0000f000U;
        if ((st & 0x80000000U) != 0U) {
            busy_seen = 1U;
        }
        if (busy_seen && !(st & 0x80000000U) && !(ctl & 1U)) {
            done = 1U;
        }
        if ((ctl != prev_ctl || st != prev_st || fifo != prev_fifo ||
             cur != prev_cur || irq != prev_irq) && logs < 16U) {
            prints(tag);
            prints("_T t="); print_hex8(elapsed);
            prints(" ctl="); print_hex8(ctl);
            prints(" st="); print_hex8(st);
            prints(" fifo="); print_hex8(fifo);
            prints(" cur="); print_hex8(cur);
            prints(" irq="); print_hex8(irq >> 12);
            prints(" fcnt="); print_hex8(r32(0xfc0a1114U));
            prints("\n");
            prev_ctl = ctl;
            prev_st = st;
            prev_fifo = fifo;
            prev_cur = cur;
            prev_irq = irq;
            ++logs;
        }
        if (done || elapsed >= timeout_us) {
            break;
        }
    }
    prints(tag);
    prints("_SUM busy="); print_dec(busy_seen);
    prints(" done="); print_dec(done);
    prints(" irq="); print_hex8(irq >> 12);
    prints(" fifo="); print_hex8(fifo);
    prints(" cur="); print_hex8(cur);
    prints(" st="); print_hex8(st);
    prints(" ctl="); print_hex8(ctl);
    prints("\n");
    return (int)done;
}

static void stage0_program_2d(uint32_t pa, uint32_t size, uint32_t ofs0, uint32_t loop0, uint32_t ctl_mode) {
    w32(ISP0_AIF3_BASE + 0x00U, ctl_mode & ~1U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, pa);
    w32(ISP0_AIF3_BASE + 0x24U, size);
    w32(ISP0_AIF3_BASE + 0x28U, ofs0);
    w32(ISP0_AIF3_BASE + 0x2cU, loop0);
    for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    for (uint32_t off = 0x50U; off <= 0x5cU; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, ctl_mode | 1U);
    dsb();
}

static int run_stage0_aif3(void) {
    if (!open_capture_destination(1, 1) && !open_capture_destination(1, 0)) {
        prints("STAGE0 DMM allocation failed\n");
        return 1;
    }
    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_2008 = r32(0xf3002008U);
    const uint32_t pat = 0xdeadbeefU;

    /* T0: Read-only CAP & Initial State */
    prints("STAGE0_T0 base_pa="); print_hex8(base_pa);
    prints(" CAP="); print_hex8(r32(ISP0_AIF3_BASE + 0x1cU));
    prints(" top0000="); print_hex8(orig_0000);
    prints(" top0008="); print_hex8(orig_0008);
    prints(" irq2000="); print_hex8(r32(0xf3002000U));
    prints(" irq2008="); print_hex8(orig_2008);
    prints(" arb4114="); print_hex8(r32(0xf2804114U));
    prints("\n");
    log_nonzero_range("STAGE0_T0_CH", ISP0_AIF3_BASE, 0x60U);

    /* T1: 0xf3000000 bit 3 Gate Test (keep 0xf3000008 bit 3 = 1 to avoid APB bus hang) */
    w32(0xf3000004U, 0x08U);
    dsb();
    prints("STAGE0_T1_GATED top0000="); print_hex8(r32(0xf3000000U));
    prints(" top0008="); print_hex8(r32(0xf3000008U));
    prints("\n");
    stage0_fill_canary(0x00000U, 0x00400U, pat);
    stage0_program_2d(base_pa, 0x80U, 0U, 0U, 2U);
    (void)stage0_poll_aif3("STAGE0_T1_GATED", 50000U);
    stage0_report_region("STAGE0_T1_GATED_MEM", 0x00000U, 0x00400U, pat);
    int stop_ok = stage0_stop_aif3();
    prints("STAGE0_T1_GATED_STOP ok="); print_dec(stop_ok); prints("\n");

    /* Enable bit 3 in exact Sony order: 0xf3000008 = 0x08, then 0xf3000000 = 0x08 */
    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    prints("STAGE0_T1_ENABLED top0000="); print_hex8(r32(0xf3000000U));
    prints(" top0008="); print_hex8(r32(0xf3000008U));
    prints("\n");

    /* T2: CLR_FIFO + STARTADRS Relocation + Exact Burst Size (SIZE=0x400) */
    stop_ok = stage0_stop_aif3();
    prints("STAGE0_T2_PRE_STOP ok="); print_dec(stop_ok); prints("\n");
    stage0_fill_canary(0x10000U, 0x00800U, pat);
    stage0_program_2d(base_pa + 0x10000U, 0x400U, 0U, 0U, 2U);
    (void)stage0_poll_aif3("STAGE0_T2", 60000U);
    stop_ok = stage0_stop_aif3();
    prints("STAGE0_T2_STOP ok="); print_dec(stop_ok); prints("\n");
    stage0_report_region("STAGE0_T2_MEM", 0x10000U, 0x00800U, pat);

    /* T3: Exact 128-Byte Completion + INT_STAT W1C Test */
    (void)stage0_stop_aif3();
    stage0_fill_canary(0x20000U, 0x00400U, pat);
    stage0_program_2d(base_pa + 0x20000U, 0x80U, 0U, 0U, 2U);
    (void)stage0_poll_aif3("STAGE0_T3", 60000U);
    uint32_t irq_before = r32(0xf3002000U);
    w32(0xf3002000U, 0x0000f000U);
    dsb();
    uint32_t irq_after = r32(0xf3002000U);
    prints("STAGE0_T3_IRQ before="); print_hex8(irq_before);
    prints(" after_w1c="); print_hex8(irq_after);
    prints("\n");
    (void)stage0_stop_aif3();
    stage0_report_region("STAGE0_T3_MEM", 0x20000U, 0x00400U, pat);

    /* T4: Sub-Burst 64-Byte Exact Truncation Test */
    (void)stage0_stop_aif3();
    stage0_fill_canary(0x30000U, 0x00400U, pat);
    stage0_program_2d(base_pa + 0x30000U, 0x40U, 0U, 0U, 2U);
    (void)stage0_poll_aif3("STAGE0_T4", 60000U);
    prints("STAGE0_T4_PRE_STOP fifo="); print_hex8(r32(ISP0_AIF3_BASE + 0x08U)); prints("\n");
    (void)stage0_stop_aif3();
    stage0_report_region("STAGE0_T4_HEAD64", 0x30000U, 0x00040U, pat);
    stage0_report_region("STAGE0_T4_TAIL", 0x30040U, 0x003c0U, pat);

    /* T5: 2D Stride OFS0 & Multi-Row LOOP0 Test (2 rows x 64B with 64B gap) */
    (void)stage0_stop_aif3();
    stage0_fill_canary(0x40000U, 0x00400U, pat);
    stage0_program_2d(base_pa + 0x40000U, 0x40U, 0x40U, 1U, 2U);
    (void)stage0_poll_aif3("STAGE0_T5", 60000U);
    (void)stage0_stop_aif3();
    stage0_report_region("STAGE0_T5_ROW0", 0x40000U, 0x00040U, pat);
    stage0_report_region("STAGE0_T5_GAP", 0x40040U, 0x00040U, pat);
    stage0_report_region("STAGE0_T5_ROW1", 0x40080U, 0x00040U, pat);
    stage0_report_region("STAGE0_T5_POST", 0x400c0U, 0x00040U, pat);

    /* T6: Hardware REPEAT Ring Test (mode 1 + rptadrs1 = +0x51000) */
    (void)stage0_stop_aif3();
    stage0_fill_canary(0x50000U, 0x00200U, pat);
    stage0_fill_canary(0x51000U, 0x00200U, pat);
    w32(ISP0_AIF3_BASE + 0x00U, 2U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, base_pa + 0x50000U);
    w32(ISP0_AIF3_BASE + 0x24U, 0x40U);
    w32(ISP0_AIF3_BASE + 0x28U, 0U);
    w32(ISP0_AIF3_BASE + 0x2cU, 0U);
    w32(ISP0_AIF3_BASE + 0x50U, 0x00000001U);
    w32(ISP0_AIF3_BASE + 0x54U, base_pa + 0x51000U);
    w32(ISP0_AIF3_BASE + 0x58U, 0U);
    w32(ISP0_AIF3_BASE + 0x5cU, 0U);
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, 3U);
    dsb();
    (void)stage0_poll_aif3("STAGE0_T6A", 80000U);
    prints("STAGE0_T6A_STAT0 st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U)); prints("\n");
    (void)stage0_stop_aif3();
    stage0_report_region("STAGE0_T6A_BUF0", 0x50000U, 0x00100U, pat);
    stage0_report_region("STAGE0_T6A_BUF1", 0x51000U, 0x00100U, pat);

    /* T6B: Same REPEAT ring with CTRL[2:1]=3 (0x06 -> 0x07) */
    stage0_fill_canary(0x50000U, 0x00200U, pat);
    stage0_fill_canary(0x51000U, 0x00200U, pat);
    w32(ISP0_AIF3_BASE + 0x00U, 6U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, base_pa + 0x50000U);
    w32(ISP0_AIF3_BASE + 0x24U, 0x40U);
    w32(ISP0_AIF3_BASE + 0x28U, 0U);
    w32(ISP0_AIF3_BASE + 0x2cU, 0U);
    w32(ISP0_AIF3_BASE + 0x50U, 0x00000001U);
    w32(ISP0_AIF3_BASE + 0x54U, base_pa + 0x51000U);
    w32(ISP0_AIF3_BASE + 0x58U, 0U);
    w32(ISP0_AIF3_BASE + 0x5cU, 0U);
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, 7U);
    dsb();
    (void)stage0_poll_aif3("STAGE0_T6B", 80000U);
    prints("STAGE0_T6B_STAT0 st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U)); prints("\n");
    (void)stage0_stop_aif3();
    stage0_report_region("STAGE0_T6B_BUF0", 0x50000U, 0x00100U, pat);
    stage0_report_region("STAGE0_T6B_BUF1", 0x51000U, 0x00100U, pat);

    /* T7: Clean Abort + CLR_FIFO + Recovery Test */
    (void)stage0_stop_aif3();
    stage0_fill_canary(0x60000U, 0x00400U, pat);
    stage0_fill_canary(0x70000U, 0x00400U, pat);
    stage0_program_2d(base_pa + 0x60000U, 0x1000U, 0U, 0x10U, 2U);
    (void)stage0_poll_aif3("STAGE0_T7_STALL", 40000U);
    stop_ok = stage0_stop_aif3();
    prints("STAGE0_T7_ABORT ok="); print_dec(stop_ok);
    prints(" ctl="); print_hex8(r32(ISP0_AIF3_BASE + 0x00U));
    prints(" st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
    prints(" fifo="); print_hex8(r32(ISP0_AIF3_BASE + 0x08U));
    prints(" cur="); print_hex8(r32(ISP0_AIF3_BASE + 0x10U));
    prints("\n");
    stage0_report_region("STAGE0_T7_STALL_MEM", 0x60000U, 0x00400U, pat);

    stage0_program_2d(base_pa + 0x70000U, 0x80U, 0U, 0U, 2U);
    (void)stage0_poll_aif3("STAGE0_T7_RECOVER", 60000U);
    stop_ok = stage0_stop_aif3();
    prints("STAGE0_T7_RECOVER_STOP ok="); print_dec(stop_ok); prints("\n");
    stage0_report_region("STAGE0_T7_RECOVER_MEM", 0x70000U, 0x00400U, pat);

    /* Restore hardware state */
    (void)stage0_stop_aif3();
    for (uint32_t off = 0x50U; off <= 0x5cU; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE0_DONE ok="); print_dec(stop_ok); prints("\n");
    return stop_ok ? 0 : 4;
}

static void stage1_run_case(const char *label, uint32_t base_pa, uint32_t off, int kick_cas0) {
    int pre_stop = stage0_stop_aif3();
    if (!pre_stop) {
        prints(label); prints("_PRE_STOP_FAIL\n");
    }
    stage0_fill_canary(off, 0x1400U, 0xdeadbeefU);
    stage0_program_2d(base_pa + off, 0x400U, 0U, 3U, 2U);
    if (kick_cas0) {
        w32(0xf3000410U, 1U);
        dsb();
    }
    prints(label);
    prints("_PRE cas0_410="); print_hex8(r32(0xf3000410U));
    prints(" 0090="); print_hex8(r32(0xf3000090U));
    prints(" 0100="); print_hex8(r32(0xf3000100U));
    prints(" 01c0="); print_hex8(r32(0xf30001c0U));
    prints(" 0408="); print_hex8(r32(0xf3000408U));
    prints(" 040c="); print_hex8(r32(0xf300040cU));
    prints(" 0478="); print_hex8(r32(0xf3000478U));
    prints(" 3300="); print_hex8(r32(0xf3003300U));
    prints("\n");
    (void)stage0_poll_aif3(label, 60000U);
    prints(label);
    prints("_POST cas0_410="); print_hex8(r32(0xf3000410U));
    prints(" 0038="); print_hex8(r32(0xf3000038U));
    prints("\n");
    (void)stage0_stop_aif3();
    stage0_report_region(label, off, 0x1400U, 0xdeadbeefU);
}

static int run_stage1_camhead(void) {
    if (!open_capture_destination(1, 1) && !open_capture_destination(1, 0)) {
        prints("STAGE1 DMM allocation failed\n");
        return 1;
    }
    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0038 = r32(0xf3000038U);
    uint32_t orig_0090 = r32(0xf3000090U);
    uint32_t orig_0100 = r32(0xf3000100U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0408 = r32(0xf3000408U);
    uint32_t orig_040c = r32(0xf300040cU);
    uint32_t orig_0410 = r32(0xf3000410U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t orig_3300[11];
    for (uint32_t i = 0U; i < 11U; ++i) {
        orig_3300[i] = r32(0xf3003300U + i * 4U);
    }

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();

    /* S0: Unmodified LiveView CamHead baseline + dump 0xf3003300..3328 */
    prints("STAGE1_INIT base_pa="); print_hex8(base_pa);
    prints(" top0000="); print_hex8(r32(0xf3000000U));
    prints(" 0038="); print_hex8(orig_0038);
    prints("\n");
    log_nonzero_range("STAGE1_INIT_3300", 0xf3003300U, 0x2cU);
    stage1_run_case("S0_BASE_LV", base_pa, 0x00000U, 0);

    /* S1a: Toggle ONLY 0xf3000478 = orig_0478 | 1 */
    w32(0xf3000478U, orig_0478 | 1U);
    dsb();
    stage1_run_case("S1A_0478_OR_W0", base_pa, 0x10000U, 0);

    /* S1b: Toggle ONLY 0xf3000478 = 1, then restore 0478 */
    w32(0xf3000478U, 1U);
    dsb();
    stage1_run_case("S1B_0478_W0_ONLY", base_pa, 0x12000U, 0);
    w32(0xf3000478U, orig_0478);
    dsb();

    /* S2a: Toggle ONLY 0xf30001c0 = 0x7fbc (478 stays orig) */
    w32(0xf30001c0U, 0x00007fbcU);
    dsb();
    stage1_run_case("S2A_01C0_RAW_ONLY", base_pa, 0x20000U, 0);

    /* S2b: 0xf30001c0 = 0x7fbc + 0xf3000478 = 1 */
    w32(0xf3000478U, 1U);
    dsb();
    stage1_run_case("S2B_01C0_PLUS_0478", base_pa, 0x22000U, 0);

    /* S3a: Keeping 01c0=7fbc, 0478=1, set 0xf3000090 = 1 */
    w32(0xf3000090U, 1U);
    dsb();
    stage1_run_case("S3A_0090_1", base_pa, 0x30000U, 0);

    /* S3b: 0xf3000090 = 2 */
    w32(0xf3000090U, 2U);
    dsb();
    stage1_run_case("S3B_0090_2", base_pa, 0x32000U, 0);

    /* S4a: Keeping 01c0=7fbc, 0478=1, 0090=2, kick 0xf3000410 = 1 (ext sync) */
    stage1_run_case("S4A_CAS0_EXT_KICK", base_pa, 0x40000U, 1);

    /* S4b: Switch CAS0 to standalone internal sync (040c=3, 0408|=1) + kick 0410=1 */
    w32(0xf300040cU, 3U);
    w32(0xf3000408U, orig_0408 | 1U);
    dsb();
    stage1_run_case("S4B_CAS0_INT_KICK", base_pa, 0x42000U, 1);

    /* S5a: Enable CamHead TPG (0100=1, 3300=0x001000f1, levels) + kick */
    w32(0xf3000100U, 1U);
    w32(0xf3003300U, 0x001000f1U);
    w32(0xf3003304U, 0U);
    w32(0xf300330cU, 0x01000020U);
    w32(0xf3003310U, 0x01000000U);
    w32(0xf3003314U, 0x0fff0000U);
    w32(0xf3003318U, 0x0aaa0000U);
    w32(0xf300331cU, 0x05550000U);
    dsb();
    stage1_run_case("S5A_TPG_MODE1_MUX1", base_pa, 0x50000U, 1);

    /* S5b: Alternate TPG levels to confirm pixel data comes from TPG */
    w32(0xf3003314U, 0x01230456U);
    w32(0xf3003318U, 0x07890abcU);
    w32(0xf300331cU, 0x0def0321U);
    dsb();
    stage1_run_case("S5B_TPG_ALT_LEVELS", base_pa, 0x52000U, 1);

    /* S5c: Restore 0100=orig while TPG remains enabled */
    w32(0xf3000100U, orig_0100);
    dsb();
    stage1_run_case("S5C_TPG_MUX_ORIG", base_pa, 0x54000U, 1);

    /* S6: Disable TPG, restore 3300..3328 & 0100 & 0408/040c/0410, toggle 0038[0]=0 */
    w32(0xf3003300U, 0U);
    for (uint32_t i = 0U; i < 11U; ++i) {
        w32(0xf3003300U + i * 4U, orig_3300[i]);
    }
    w32(0xf3000100U, orig_0100);
    w32(0xf3000408U, orig_0408);
    w32(0xf300040cU, orig_040c);
    w32(0xf3000410U, orig_0410);
    w32(0xf3000038U, orig_0038 & ~1U);
    dsb();
    stage1_run_case("S6_0038_BIT0_OFF", base_pa, 0x60000U, 0);

    /* Restore all modified registers */
    int stop_ok = stage0_stop_aif3();
    for (uint32_t i = 0U; i < 11U; ++i) {
        w32(0xf3003300U + i * 4U, orig_3300[i]);
    }
    w32(0xf3000410U, orig_0410);
    w32(0xf3000408U, orig_0408);
    w32(0xf300040cU, orig_040c);
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3000100U, orig_0100);
    w32(0xf3000090U, orig_0090);
    w32(0xf3000038U, orig_0038);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_DONE ok="); print_dec(stop_ok); prints("\n");
    return stop_ok ? 0 : 4;
}

static void stage1_unlink(const char *path) {
    (void)sys_call1(SYS_unlink, (uint32_t)(uintptr_t)path);
}

static int stage1_path_exists(const char *path) {
    int32_t fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)path, 0U);
    if (fd >= 0) {
        (void)sys_call1(SYS_close, (uint32_t)fd);
        return 1;
    }
    return 0;
}

static int stage1_touch(const char *path) {
    int32_t fd = sys_call3(SYS_open, (uint32_t)(uintptr_t)path, O_WR_CREATE_TRUNC, 0x1a4U);
    if (fd < 0) {
        return 0;
    }
    (void)write_all(fd, "1", 1U);
    return sys_call1(SYS_close, (uint32_t)fd) == 0;
}

static int run_stage1_pic(void) {
    if (!open_capture_destination(1, 1) && !open_capture_destination(1, 0)) {
        prints("STAGE1_PIC DMM allocation failed\n");
        return 1;
    }
    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);

    const uint32_t width = 1996U;
    const uint32_t height = 1122U;
    const uint32_t line_bytes = width * 2U; /* 0x0f98 = 3992 */
    const uint32_t ofs0 = 0U;
    const uint32_t loop0 = height - 1U;    /* 0x0461 = 1121 */
    const uint32_t frame_bytes = line_bytes * height; /* 4479024 */

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();

    int captured = 0;
    const uint32_t targets[2] = { orig_0478 | 1U, 1U };
    for (uint32_t pass = 0U; pass < 2U; ++pass) {
        uint32_t target_0478 = targets[pass];
        (void)stage0_stop_aif3();
        clear_dst_buf(frame_bytes);
        dsb();

        w32(0xf30001c0U, 0x00007fbcU);
        w32(0xf3000478U, target_0478);
        dsb();
        stage0_program_2d(base_pa, line_bytes, ofs0, loop0, 2U);

        uint32_t began = r32(TIMER_READ_PA);
        uint32_t busy_seen = 0U, peak = 0U, irq = 0U;
        uint32_t rewrites_1c0 = 0U, rewrites_478 = 0U;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf30001c0U) != 0x00007fbcU) {
                w32(0xf30001c0U, 0x00007fbcU);
                ++rewrites_1c0;
            }
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rewrites_478;
            }
            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if (st & 0x80000000U) {
                busy_seen = 1U;
            }
            if (cur >= base_pa && (cur - base_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - base_pa;
                if (off > peak) {
                    peak = off;
                }
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - began) >= 160000U) {
                break;
            }
        }
        (void)stage0_stop_aif3();

        prints("PIC_P"); print_dec(pass);
        prints(" target478="); print_hex8(target_0478);
        prints(" busy="); print_dec(busy_seen);
        prints(" irq="); print_hex8(irq >> 12);
        prints(" peak="); print_dec(peak);
        prints(" rewrites="); print_dec(rewrites_1c0); prints(":"); print_dec(rewrites_478);
        prints(" st="); print_hex8(st);
        prints(" cur="); print_hex8(cur);
        prints("\n");

        uint32_t nz = analyze_and_maybe_dump(0, width, height, width);
        const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
        uint32_t row_words = line_bytes / 4U;
        uint32_t first_row = 0xffffffffU, last_row = 0U, nz_rows = 0U;
        for (uint32_t y = 0U; y < height; ++y) {
            const volatile uint32_t *row = w + y * row_words;
            int any = 0;
            for (uint32_t x = 0U; x < row_words; ++x) {
                if (row[x] != 0U) {
                    any = 1;
                    break;
                }
            }
            if (any) {
                if (first_row == 0xffffffffU) first_row = y;
                last_row = y;
                ++nz_rows;
            }
        }
        prints("PIC_P"); print_dec(pass);
        prints("_ROWS rows="); print_dec(nz_rows);
        prints("["); print_dec(first_row); prints(".."); print_dec(last_row); prints("] w0=");
        for (uint32_t i = 0U; i < 8U; ++i) {
            if (i) prints(":");
            print_hex8(w[i]);
        }
        prints(" mid=");
        uint32_t mid_off = 560U * row_words;
        for (uint32_t i = 0U; i < 4U; ++i) {
            if (i) prints(":");
            print_hex8(w[mid_off + i]);
        }
        prints("\n");

        if (peak > 100000U || nz >= (width * height) / 4U || (irq & 0x1000U)) {
            captured = 1;
            break;
        }
    }

    /* Restore all MMIO registers immediately before streaming over /tmp_bt */
    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;

    int streamed = 0;
    if (captured) {
        streamed = 1;
        const uint32_t chunk_sz = 524288U; /* 512 KiB in RAM-backed /tmp_bt */
        for (uint32_t off = 0U; off < frame_bytes; off += chunk_sz) {
            uint32_t rem = frame_bytes - off;
            uint32_t len = rem < chunk_sz ? rem : chunk_sz;
            stage1_unlink("/tmp_bt/rdy");
            if (!dump_file("/tmp_bt/c.bin",
                           (const uint8_t *)(uintptr_t)(regions[5].va + off), len) ||
                !stage1_touch("/tmp_bt/rdy")) {
                streamed = 0;
                break;
            }
            int consumed = 0;
            for (uint32_t t = 0U; t < 750U; ++t) {
                (void)sleep_us(20000U);
                if (!stage1_path_exists("/tmp_bt/rdy")) {
                    consumed = 1;
                    break;
                }
            }
            if (!consumed) {
                prints("WARN: chunk consume timeout off=");
                print_dec(off);
                prints("\n");
                streamed = 0;
                break;
            }
        }
        stage1_unlink("/tmp_bt/c.bin");
        stage1_unlink("/tmp_bt/rdy");
    }
    prints("STAGE1_PIC_DONE streamed="); print_dec(streamed);
    prints(" stop_ok="); print_dec(stop_ok);
    prints("\n");
    return (streamed && stop_ok) ? 0 : 4;
}

static int stage1_stream_slot(uint32_t slot_off, uint32_t frame_bytes) {
    int streamed = 1;
    const uint32_t chunk_sz = 524288U;
    for (uint32_t off = 0U; off < frame_bytes; off += chunk_sz) {
        uint32_t rem = frame_bytes - off;
        uint32_t len = rem < chunk_sz ? rem : chunk_sz;
        stage1_unlink("/tmp_bt/rdy");
        if (!dump_file("/tmp_bt/c.bin",
                       (const uint8_t *)(uintptr_t)(regions[5].va + slot_off + off), len) ||
            !stage1_touch("/tmp_bt/rdy")) {
            streamed = 0;
            break;
        }
        int consumed = 0;
        for (uint32_t t = 0U; t < 750U; ++t) {
            (void)sleep_us(20000U);
            if (!stage1_path_exists("/tmp_bt/rdy")) {
                consumed = 1;
                break;
            }
        }
        if (!consumed) {
            prints("WARN: s1s chunk consume timeout off=");
            print_dec(off);
            prints("\n");
            streamed = 0;
            break;
        }
    }
    stage1_unlink("/tmp_bt/c.bin");
    stage1_unlink("/tmp_bt/rdy");
    return streamed;
}

static int run_stage1_stream(void) {
    const uint32_t width = 2016U;
    const uint32_t height = 1122U;
    const uint32_t line_bytes = width * 2U;        /* 0x0fc0 = 4032 */
    const uint32_t ofs0 = 0U;
    const uint32_t loop0 = height - 1U;            /* 0x0461 = 1121 */
    const uint32_t frame_bytes = line_bytes * height; /* 4523904 = 0x00450780 */
    const uint32_t slot_stride = 0x00480000U;      /* 4.5 MiB aligned slot */

    if (!open_capture_destination(1, 1)) {
        prints("S1S DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1S mapped size too small size=");
        print_dec(dmm_map_size);
        prints("\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;

    prints("S1S_INIT base_pa="); print_hex8(base_pa);
    prints(" aif4_size="); print_hex8(r32(0xf3002424U));
    prints(" aif4_ofs="); print_hex8(r32(0xf3002428U));
    prints(" aif4_loop="); print_hex8(r32(0xf300242cU));
    prints(" cam_0420="); print_hex8(r32(0xf3000420U));
    prints(" cam_0424="); print_hex8(r32(0xf3000424U));
    prints(" orig_01c0="); print_hex8(orig_01c0);
    prints(" orig_0478="); print_hex8(orig_0478);
    prints("\n");

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    /* ---- Test A: Software re-arm across slots 0..3 (16 frames) ---- */
    for (uint32_t s = 0U; s < 4U; ++s) {
        stage0_fill_canary(s * slot_stride, 4096U, 0U);
        stage0_fill_canary(s * slot_stride + frame_bytes - 4096U, 4096U, 0U);
    }

    uint16_t prev_sample[256];
    uint32_t a_ok = 0U;
    uint32_t a_sum_dt = 0U, a_min_dt = 0xffffffffU, a_max_dt = 0U;
    uint32_t a_first_t = 0U, a_last_t = 0U, prev_t = 0U;
    uint32_t a_fcnt_first = 0U, a_fcnt_last = 0U;
    int slot0_captured = 0;

    for (uint32_t k = 0U; k < 16U; ++k) {
        uint32_t slot = k & 3U;
        uint32_t slot_off = slot * slot_stride;
        uint32_t buf_pa = base_pa + slot_off;

        w32(0xf3002000U, 0x0000f000U);
        w32(0xf30001c0U, 0x00007fbcU);
        w32(0xf3000478U, target_0478);
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        stage0_program_2d(buf_pa, line_bytes, ofs0, loop0, 2U);

        uint32_t busy_seen = 0U, peak = 0U, irq = 0U;
        uint32_t t_busy = t_arm;
        uint32_t rw1c0 = 0U, rw478 = 0U;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf30001c0U) != 0x00007fbcU) {
                w32(0xf30001c0U, 0x00007fbcU);
                ++rw1c0;
            }
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if ((st & 0x80000000U) && !busy_seen) {
                busy_seen = 1U;
                t_busy = r32(TIMER_READ_PA);
            }
            if (cur >= buf_pa && (cur - buf_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - buf_pa;
                if (off > peak) {
                    peak = off;
                }
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - t_arm) >= 120000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        uint32_t fcnt = r32(0xfc0a1114U);
        if ((st & 0x80000000U) || (ctl & 1U)) {
            (void)stage0_stop_aif3();
        }
        int frame_ok = ((irq & 0x1000U) != 0U ||
                        (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U));

        uint32_t dt_us = (k == 0U) ? ((t_done - t_arm) / 2U) : ((t_done - prev_t) / 2U);
        uint32_t xfer_us = busy_seen ? ((t_done - t_busy) / 2U) : 0U;
        if (k == 0U) {
            a_first_t = t_done;
            a_fcnt_first = fcnt;
        } else {
            a_sum_dt += dt_us;
            if (dt_us < a_min_dt) a_min_dt = dt_us;
            if (dt_us > a_max_dt) a_max_dt = dt_us;
        }
        a_last_t = t_done;
        a_fcnt_last = fcnt;
        prev_t = t_done;
        if (frame_ok) {
            ++a_ok;
            if (slot == 0U && !slot0_captured) {
                slot0_captured = 1;
            }
        }

        const volatile uint16_t *pix = (const volatile uint16_t *)(regions[5].va + slot_off);
        uint32_t sum = 0U, xor_val = 0U, changed = 0U;
        for (uint32_t i = 0U; i < 256U; ++i) {
            uint16_t v = pix[i * 8192U];
            sum += v;
            xor_val ^= ((uint32_t)v << ((i & 1U) * 16U));
            if (k > 0U && v != prev_sample[i]) {
                ++changed;
            }
            prev_sample[i] = v;
        }

        prints("S1A_F"); print_dec(k);
        prints(" slot="); print_dec(slot);
        prints(" ok="); print_dec((uint32_t)frame_ok);
        prints(" dt_us="); print_dec(dt_us);
        prints(" xfer_us="); print_dec(xfer_us);
        prints(" peak="); print_dec(peak);
        prints(" irq="); print_hex8(irq >> 12);
        prints(" rw="); print_dec(rw1c0); prints(":"); print_dec(rw478);
        prints(" fcnt="); print_hex8(fcnt);
        prints(" diff="); print_dec(changed);
        prints(" sum="); print_hex8(sum);
        prints(" xor="); print_hex8(xor_val);
        prints("\n");
    }

    uint32_t a_avg_dt = udiv64_32((uint64_t)a_sum_dt, 15U);
    uint32_t a_span_us = (a_last_t - a_first_t) / 2U;
    uint32_t a_fps_x100 = a_span_us ? udiv64_32(15ULL * 100000000ULL, a_span_us) : 0U;
    prints("S1A_SUM ok="); print_dec(a_ok); prints("/16");
    prints(" avg_dt_us="); print_dec(a_avg_dt);
    prints(" min_dt_us="); print_dec(a_min_dt == 0xffffffffU ? 0U : a_min_dt);
    prints(" max_dt_us="); print_dec(a_max_dt);
    prints(" fps_x100="); print_dec(a_fps_x100);
    prints(" fcnt_span="); print_dec(a_fcnt_last - a_fcnt_first);
    prints("\n");

    /* ---- Test B: Hardware 4-buffer REPEAT ring across slots 4..7 ---- */
    (void)stage0_stop_aif3();
    for (uint32_t s = 4U; s < 8U; ++s) {
        stage0_fill_canary(s * slot_stride, 256U, 0xdeadbeefU);
    }

    w32(ISP0_AIF3_BASE + 0x00U, 2U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
    w32(ISP0_AIF3_BASE + 0x28U, ofs0);
    w32(ISP0_AIF3_BASE + 0x2cU, loop0);
    for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    w32(ISP0_AIF3_BASE + 0x50U, 3U);
    w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
    w32(0xf30001c0U, 0x00007fbcU);
    w32(0xf3000478U, target_0478);
    w32(0xf3002000U, 0x0000f000U);
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, 3U);
    dsb();

    struct {
        uint32_t t_ticks;
        uint32_t st;
        uint32_t ctl;
        uint32_t cur;
        uint32_t fcnt;
    } b_ev[16];
    uint32_t b_cnt = 0U, b_rw1c0 = 0U, b_rw478 = 0U;
    uint32_t b_start = r32(TIMER_READ_PA);
    while ((r32(TIMER_READ_PA) - b_start) < 400000U) {
        if (r32(0xf30001c0U) != 0x00007fbcU) {
            w32(0xf30001c0U, 0x00007fbcU);
            ++b_rw1c0;
        }
        if (r32(0xf3000478U) != target_0478) {
            w32(0xf3000478U, target_0478);
            ++b_rw478;
        }
        if ((r32(0xf3002000U) & 0x1000U) != 0U) {
            uint32_t now = r32(TIMER_READ_PA);
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            uint32_t fcnt = r32(0xfc0a1114U);
            w32(0xf3002000U, 0x1000U);
            dsb();
            if (b_cnt < 16U) {
                b_ev[b_cnt].t_ticks = now;
                b_ev[b_cnt].st = st;
                b_ev[b_cnt].ctl = ctl;
                b_ev[b_cnt].cur = cur;
                b_ev[b_cnt].fcnt = fcnt;
                ++b_cnt;
            }
            if (b_cnt >= 10U) {
                break;
            }
        }
    }
    int stop_ok = stage0_stop_aif3();

    uint32_t b_sum_dt = 0U;
    for (uint32_t i = 0U; i < b_cnt; ++i) {
        uint32_t dt_us = (i == 0U) ? ((b_ev[i].t_ticks - b_start) / 2U)
                                   : ((b_ev[i].t_ticks - b_ev[i - 1U].t_ticks) / 2U);
        if (i > 0U) {
            b_sum_dt += dt_us;
        }
        prints("S1B_E"); print_dec(i);
        prints(" dt_us="); print_dec(dt_us);
        prints(" st="); print_hex8(b_ev[i].st);
        prints(" ctl="); print_hex8(b_ev[i].ctl);
        prints(" cur="); print_hex8(b_ev[i].cur);
        prints(" fcnt="); print_hex8(b_ev[i].fcnt);
        prints("\n");
    }
    for (uint32_t s = 4U; s < 8U; ++s) {
        char tag[10] = "S1B_SLOT4";
        tag[8] = (char)('0' + s);
        stage0_report_region(tag, s * slot_stride, 256U, 0xdeadbeefU);
    }
    uint32_t b_avg_dt = (b_cnt > 1U) ? udiv64_32((uint64_t)b_sum_dt, b_cnt - 1U) : 0U;
    uint32_t b_span_us = (b_cnt > 1U) ? ((b_ev[b_cnt - 1U].t_ticks - b_ev[0].t_ticks) / 2U) : 0U;
    uint32_t b_fps_x100 = b_span_us ? udiv64_32((uint64_t)(b_cnt - 1U) * 100000000ULL, b_span_us) : 0U;
    prints("S1B_SUM events="); print_dec(b_cnt);
    prints(" avg_dt_us="); print_dec(b_avg_dt);
    prints(" fps_x100="); print_dec(b_fps_x100);
    prints(" rw="); print_dec(b_rw1c0); prints(":"); print_dec(b_rw478);
    prints("\n");

    /* Restore all MMIO registers immediately before streaming slot 0 over /tmp_bt */
    stop_ok = stage0_stop_aif3() && stop_ok;
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;

    int streamed = slot0_captured && stop_ok && stage1_stream_slot(0U, frame_bytes);
    prints("STAGE1_STREAM_DONE streamed="); print_dec((uint32_t)streamed);
    prints(" stop_ok="); print_dec((uint32_t)stop_ok);
    prints("\n");
    return (streamed && stop_ok) ? 0 : 4;
}

static int s1b_probe_01c0(const char *tag, uint32_t val_01c0, uint32_t val_0478,
                          uint32_t base_pa, uint32_t slot_off) {
    const uint32_t pat = 0xdeadbeefU;
    (void)stage0_stop_aif3();
    stage0_fill_canary(slot_off, 4096U, pat);
    w32(0xf3002000U, 0x0000f000U);
    w32(0xf30001c0U, val_01c0);
    w32(0xf3000478U, val_0478);
    dsb();

    uint32_t began = r32(TIMER_READ_PA);
    stage0_program_2d(base_pa + slot_off, 4032U, 0U, 0U, 2U);

    uint32_t busy_seen = 0U, peak = 0U, irq = 0U;
    uint32_t rw1c0 = 0U, rw478 = 0U, aif4_runs = 0U;
    uint32_t prev_aif4_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t buf_pa = base_pa + slot_off;
    for (;;) {
        if (r32(0xf30001c0U) != val_01c0) {
            w32(0xf30001c0U, val_01c0);
            ++rw1c0;
        }
        if (r32(0xf3000478U) != val_0478) {
            w32(0xf3000478U, val_0478);
            ++rw478;
        }
        uint32_t aif4_run = (r32(0xf3002404U) >> 31) & 1U;
        if (!prev_aif4_run && aif4_run) {
            ++aif4_runs;
        }
        prev_aif4_run = aif4_run;

        uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
        irq = r32(0xf3002000U) & 0x0000f000U;
        if (st & 0x80000000U) {
            busy_seen = 1U;
        }
        if (cur >= buf_pa && (cur - buf_pa) <= 8192U) {
            uint32_t off = cur - buf_pa;
            if (off > peak) {
                peak = off;
            }
        }
        if ((irq & 0x1000U) != 0U ||
            (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 64U)) {
            break;
        }
        if ((r32(TIMER_READ_PA) - began) >= 200000U) {
            break;
        }
    }
    uint32_t elapsed_us = (r32(TIMER_READ_PA) - began) / 2U;
    (void)stage0_stop_aif3();

    const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + slot_off);
    uint32_t changed = 0U;
    for (uint32_t i = 0U; i < 4032U / 4U; ++i) {
        if (p[i] != pat) {
            ++changed;
        }
    }
    uint32_t changed_bytes = changed * 4U;
    int ok = (changed_bytes >= 3900U);

    prints(tag);
    prints(" c0="); print_hex8(val_01c0);
    prints(" 478="); print_hex8(val_0478);
    prints(" ok="); print_dec((uint32_t)ok);
    prints(" t_us="); print_dec(elapsed_us);
    prints(" bytes="); print_dec(changed_bytes);
    prints(" rw="); print_dec(rw1c0); prints(":"); print_dec(rw478);
    prints(" aif4_runs="); print_dec(aif4_runs);
    prints(" w0="); print_hex8(p[0]); prints(":"); print_hex8(p[1]);
    prints("\n");
    return ok;
}

static void s1b_test_repeat(const char *tag, uint32_t rpt_reg, uint32_t val_01c0,
                            uint32_t val_0478, uint32_t base_pa) {
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t pat = 0xdeadbeefU;

    (void)stage0_stop_aif3();
    for (uint32_t s = 4U; s < 8U; ++s) {
        stage0_fill_canary(s * slot_stride, 256U, pat);
    }

    w32(ISP0_AIF3_BASE + 0x00U, 0x12U); /* CTRL[4]=REPEAT_EN, CTRL[2:1]=1 */
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
    w32(ISP0_AIF3_BASE + 0x28U, 0U);
    w32(ISP0_AIF3_BASE + 0x2cU, loop0);
    for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    w32(ISP0_AIF3_BASE + 0x50U, rpt_reg);
    w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
    w32(0xf30001c0U, val_01c0);
    w32(0xf3000478U, val_0478);
    w32(0xf3002000U, 0x0000f000U);
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, 0x13U);
    dsb();

    struct {
        uint32_t t_ticks;
        uint32_t st;
        uint32_t ctl;
        uint32_t cur;
    } ev[8];
    uint32_t cnt = 0U, rw1c0 = 0U, rw478 = 0U;
    uint32_t start = r32(TIMER_READ_PA);
    while ((r32(TIMER_READ_PA) - start) < 600000U) {
        if (r32(0xf30001c0U) != val_01c0) {
            w32(0xf30001c0U, val_01c0);
            ++rw1c0;
        }
        if (r32(0xf3000478U) != val_0478) {
            w32(0xf3000478U, val_0478);
            ++rw478;
        }
        if ((r32(0xf3002000U) & 0x1000U) != 0U) {
            uint32_t now = r32(TIMER_READ_PA);
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            w32(0xf3002000U, 0x1000U);
            dsb();
            if (cnt < 8U) {
                ev[cnt].t_ticks = now;
                ev[cnt].st = st;
                ev[cnt].ctl = ctl;
                ev[cnt].cur = cur;
                ++cnt;
            }
            if (cnt >= 8U) {
                break;
            }
        }
    }
    (void)stage0_stop_aif3();

    uint32_t sum_dt = 0U;
    for (uint32_t i = 0U; i < cnt; ++i) {
        uint32_t dt_us = (i == 0U) ? ((ev[i].t_ticks - start) / 2U)
                                   : ((ev[i].t_ticks - ev[i - 1U].t_ticks) / 2U);
        if (i > 0U) {
            sum_dt += dt_us;
        }
        prints(tag); prints("_E"); print_dec(i);
        prints(" dt_us="); print_dec(dt_us);
        prints(" st="); print_hex8(ev[i].st);
        prints(" ctl="); print_hex8(ev[i].ctl);
        prints(" cur="); print_hex8(ev[i].cur);
        prints("\n");
    }

    uint32_t sb[4] = {0U, 0U, 0U, 0U};
    for (uint32_t s = 0U; s < 4U; ++s) {
        const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + (4U + s) * slot_stride);
        uint32_t chg = 0U;
        for (uint32_t i = 0U; i < 64U; ++i) {
            if (p[i] != pat) {
                ++chg;
            }
        }
        sb[s] = chg * 4U;
    }
    uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
    uint32_t span_us = (cnt > 1U) ? ((ev[cnt - 1U].t_ticks - ev[0].t_ticks) / 2U) : 0U;
    uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
    prints(tag); prints("_SUM events="); print_dec(cnt);
    prints(" avg_dt_us="); print_dec(avg_dt);
    prints(" fps_x100="); print_dec(fps_x100);
    prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
    prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
    prints(" rw="); print_dec(rw1c0); prints(":"); print_dec(rw478);
    prints("\n");
}

static int run_stage1_bits(void) {
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t frame_bytes = line_bytes * (loop0 + 1U);
    const uint32_t slot_stride = 0x00480000U;

    if (!open_capture_destination(1, 1)) {
        prints("S1BITS DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1BITS mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;

    /* Passive baseline measurement of LiveView ISP0_AIF4 cadence */
    uint32_t base_start = r32(TIMER_READ_PA);
    uint32_t prev_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t aif4_runs = 0U, first_run_t = 0U, last_run_t = 0U;
    while ((r32(TIMER_READ_PA) - base_start) < 300000U) {
        uint32_t run = (r32(0xf3002404U) >> 31) & 1U;
        if (!prev_run && run) {
            uint32_t now = r32(TIMER_READ_PA);
            if (aif4_runs == 0U) first_run_t = now;
            last_run_t = now;
            ++aif4_runs;
        }
        prev_run = run;
    }
    uint32_t base_avg_us = (aif4_runs > 1U)
                               ? udiv64_32((uint64_t)((last_run_t - first_run_t) / 2U), aif4_runs - 1U)
                               : 0U;
    prints("S1BITS_BASE aif4_runs="); print_dec(aif4_runs);
    prints(" avg_dt_us="); print_dec(base_avg_us);
    prints(" orig_01c0="); print_hex8(orig_01c0);
    prints(" orig_0478="); print_hex8(orig_0478);
    prints("\n");

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    /* Part 1: Single-bit ablation of 0x68b4 ^ 0x7fbc = 0x1708 (bits 3, 8, 9, 10, 12) */
    static const uint32_t masks[5] = { 0x0008U, 0x0100U, 0x0200U, 0x0400U, 0x1000U };
    static const char *const add_tags[5] = {
        "B_ADD_3", "B_ADD_8", "B_ADD_9", "B_ADD_10", "B_ADD_12"
    };
    static const char *const sub_tags[5] = {
        "B_SUB_3", "B_SUB_8", "B_SUB_9", "B_SUB_10", "B_SUB_12"
    };
    int add_ok[5], sub_ok[5];
    for (uint32_t i = 0U; i < 5U; ++i) {
        add_ok[i] = s1b_probe_01c0(add_tags[i], 0x000068b4U | masks[i], target_0478, base_pa, 0U);
    }
    for (uint32_t i = 0U; i < 5U; ++i) {
        sub_ok[i] = s1b_probe_01c0(sub_tags[i], 0x00007fbcU & ~masks[i], target_0478, base_pa, 0U);
    }

    uint32_t min_01c0 = 0x000068b4U;
    for (uint32_t i = 0U; i < 5U; ++i) {
        if (!sub_ok[i]) {
            min_01c0 |= masks[i];
        }
    }
    if (min_01c0 == 0x000068b4U) {
        int picked = 0;
        for (uint32_t i = 0U; i < 5U; ++i) {
            if (add_ok[i]) {
                min_01c0 |= masks[i];
                picked = 1;
                break;
            }
        }
        if (!picked) {
            min_01c0 = 0x00007fbcU;
        }
    }
    int b_min_ok = s1b_probe_01c0("B_MIN", min_01c0, target_0478, base_pa, 0U);
    uint32_t use_01c0 = b_min_ok ? min_01c0 : 0x00007fbcU;
    prints("S1BITS_MIN_SEL min_01c0="); print_hex8(min_01c0);
    prints(" ok="); print_dec((uint32_t)b_min_ok);
    prints(" use="); print_hex8(use_01c0);
    prints("\n");

    /* Part 2: 8-frame full-frame cadence test with use_01c0 */
    uint32_t m_ok = 0U, m_sum_dt = 0U, m_first_t = 0U, m_last_t = 0U, m_prev_t = 0U;
    for (uint32_t k = 0U; k < 8U; ++k) {
        uint32_t slot_off = (k & 3U) * slot_stride;
        uint32_t buf_pa = base_pa + slot_off;
        w32(0xf3002000U, 0x0000f000U);
        w32(0xf30001c0U, use_01c0);
        w32(0xf3000478U, target_0478);
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        stage0_program_2d(buf_pa, line_bytes, 0U, loop0, 2U);

        uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
        uint32_t rw1c0 = 0U, rw478 = 0U, f4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf30001c0U) != use_01c0) {
                w32(0xf30001c0U, use_01c0);
                ++rw1c0;
            }
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) {
                ++f4_runs;
            }
            p_f4 = c_f4;

            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if ((st & 0x80000000U) && !busy_seen) {
                busy_seen = 1U;
                t_busy = r32(TIMER_READ_PA);
            }
            if (cur >= buf_pa && (cur - buf_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - buf_pa;
                if (off > peak) peak = off;
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - t_arm) >= 200000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        if ((st & 0x80000000U) || (ctl & 1U)) {
            (void)stage0_stop_aif3();
        }
        int ok = ((irq & 0x1000U) != 0U ||
                  (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U));
        uint32_t dt_us = (k == 0U) ? ((t_done - t_arm) / 2U) : ((t_done - m_prev_t) / 2U);
        uint32_t xfer_us = busy_seen ? ((t_done - t_busy) / 2U) : 0U;
        if (k == 0U) m_first_t = t_done;
        else m_sum_dt += dt_us;
        m_last_t = t_done;
        m_prev_t = t_done;
        if (ok) ++m_ok;

        prints("S1M_F"); print_dec(k);
        prints(" ok="); print_dec((uint32_t)ok);
        prints(" dt_us="); print_dec(dt_us);
        prints(" xfer_us="); print_dec(xfer_us);
        prints(" peak="); print_dec(peak);
        prints(" rw="); print_dec(rw1c0); prints(":"); print_dec(rw478);
        prints(" aif4_runs="); print_dec(f4_runs);
        prints("\n");
    }
    uint32_t m_avg_dt = udiv64_32((uint64_t)m_sum_dt, 7U);
    uint32_t m_span_us = (m_last_t - m_first_t) / 2U;
    uint32_t m_fps_x100 = m_span_us ? udiv64_32(7ULL * 100000000ULL, m_span_us) : 0U;
    prints("S1M_SUM ok="); print_dec(m_ok); prints("/8");
    prints(" avg_dt_us="); print_dec(m_avg_dt);
    prints(" fps_x100="); print_dec(m_fps_x100);
    prints("\n");

    /* Part 3: Hardware REPEAT ring with CTRL[4]=REPEAT_EN (0x12 -> 0x13) */
    s1b_test_repeat("R_03", 0x00000003U, use_01c0, target_0478, base_pa);
    s1b_test_repeat("R_30", 0x00000030U, use_01c0, target_0478, base_pa);
    s1b_test_repeat("R_33", 0x00000033U, use_01c0, target_0478, base_pa);

    /* Restore all MMIO registers */
    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_BITS_DONE stop_ok="); print_dec((uint32_t)stop_ok); prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_clean(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t frame_bytes = line_bytes * (loop0 + 1U);
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t pat = 0xdeadbeefU;

    if (!open_capture_destination(1, 1)) {
        prints("S1C DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1C mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;

    /* C0: Passive 100 ms baseline observation */
    uint32_t c0_start = r32(TIMER_READ_PA);
    uint32_t prev_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t base_aif4 = 0U;
    while ((r32(TIMER_READ_PA) - c0_start) < 200000U) {
        uint32_t run = (r32(0xf3002404U) >> 31) & 1U;
        if (!prev_run && run) {
            ++base_aif4;
        }
        prev_run = run;
    }
    uint32_t sele_init = r32(SELE_CNT_PA);
    prints("S1C_C0 aif4_runs="); print_dec(base_aif4);
    prints(" orig_01c0="); print_hex8(orig_01c0);
    prints(" orig_0478="); print_hex8(orig_0478);
    prints(" sele="); print_dec(sele_init);
    prints("\n");

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    int c1_ok = 0;
    uint32_t c1_sele_after = sele_init;

    /* C1: 0478-ONLY (01c0 untouched!) single full frame */
    if (sele_init < 4U) {
        uint32_t sele_before = r32(SELE_CNT_PA);
        stage0_fill_canary(0U, 256U, pat);
        w32(0xf3002000U, 0x0000f000U);
        w32(0xf3000478U, target_0478);
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        stage0_program_2d(base_pa, line_bytes, 0U, loop0, 2U);

        uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
        uint32_t rw478 = 0U, aif4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t c0_seen = r32(0xf30001c0U);
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) {
                ++aif4_runs;
            }
            p_f4 = c_f4;

            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            c0_seen = r32(0xf30001c0U);
            if ((st & 0x80000000U) && !busy_seen) {
                busy_seen = 1U;
                t_busy = r32(TIMER_READ_PA);
            }
            if (cur >= base_pa && (cur - base_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - base_pa;
                if (off > peak) peak = off;
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - t_arm) >= 160000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        (void)stage0_stop_aif3();
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(40000U);
        c1_sele_after = r32(SELE_CNT_PA);

        const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
        c1_ok = ((irq & 0x1000U) != 0U ||
                 (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U)) &&
                (w[0] != pat || w[1] != pat);

        prints("S1C_C1 ok="); print_dec((uint32_t)c1_ok);
        prints(" dt_us="); print_dec((t_done - t_arm) / 2U);
        prints(" xfer_us="); print_dec(busy_seen ? ((t_done - t_busy) / 2U) : 0U);
        prints(" peak="); print_dec(peak);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_runs="); print_dec(aif4_runs);
        prints(" c0="); print_hex8(c0_seen);
        prints(" sele="); print_dec(sele_before); prints("->"); print_dec(c1_sele_after);
        prints(" w0="); print_hex8(w[0]); prints(":"); print_hex8(w[1]);
        prints("\n");
    }

    /* C2: Continuous 6-frame software re-arm with 0478-only */
    if (c1_ok && r32(SELE_CNT_PA) < 4U) {
        uint16_t prev_sample[256];
        uint32_t c2_ok = 0U, c2_done = 0U;
        uint32_t sum_dt = 0U, first_t = 0U, last_t = 0U, prev_t = 0U;
        for (uint32_t k = 0U; k < 6U; ++k) {
            if (r32(SELE_CNT_PA) >= 4U) {
                break;
            }
            uint32_t slot = k & 3U;
            uint32_t slot_off = slot * slot_stride;
            uint32_t buf_pa = base_pa + slot_off;

            w32(0xf3002000U, 0x0000f000U);
            w32(0xf3000478U, target_0478);
            dsb();

            uint32_t t_arm = r32(TIMER_READ_PA);
            stage0_program_2d(buf_pa, line_bytes, 0U, loop0, 2U);

            uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
            uint32_t rw478 = 0U, f4_runs = 0U;
            uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
            uint32_t ctl = 0U, st = 0U, cur = 0U;
            for (;;) {
                if (r32(0xf3000478U) != target_0478) {
                    w32(0xf3000478U, target_0478);
                    ++rw478;
                }
                uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
                if (!p_f4 && c_f4) ++f4_runs;
                p_f4 = c_f4;

                ctl = r32(ISP0_AIF3_BASE + 0x00U);
                st = r32(ISP0_AIF3_BASE + 0x04U);
                cur = r32(ISP0_AIF3_BASE + 0x10U);
                irq = r32(0xf3002000U) & 0x0000f000U;
                if ((st & 0x80000000U) && !busy_seen) {
                    busy_seen = 1U;
                    t_busy = r32(TIMER_READ_PA);
                }
                if (cur >= buf_pa && (cur - buf_pa) <= (frame_bytes + 4096U)) {
                    uint32_t off = cur - buf_pa;
                    if (off > peak) peak = off;
                }
                if ((irq & 0x1000U) != 0U ||
                    (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                    break;
                }
                if ((r32(TIMER_READ_PA) - t_arm) >= 120000U) {
                    break;
                }
            }
            uint32_t t_done = r32(TIMER_READ_PA);
            if ((st & 0x80000000U) || (ctl & 1U)) {
                (void)stage0_stop_aif3();
            }
            int ok = ((irq & 0x1000U) != 0U ||
                      (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U));
            uint32_t dt_us = (k == 0U) ? ((t_done - t_arm) / 2U) : ((t_done - prev_t) / 2U);
            uint32_t xfer_us = busy_seen ? ((t_done - t_busy) / 2U) : 0U;
            if (k == 0U) first_t = t_done;
            else sum_dt += dt_us;
            last_t = t_done;
            prev_t = t_done;
            if (ok) ++c2_ok;
            ++c2_done;

            const volatile uint16_t *pix = (const volatile uint16_t *)(regions[5].va + slot_off);
            uint32_t changed = 0U;
            for (uint32_t i = 0U; i < 256U; ++i) {
                uint16_t v = pix[i * 8192U];
                if (k > 0U && v != prev_sample[i]) ++changed;
                prev_sample[i] = v;
            }
            uint32_t sele_now = r32(SELE_CNT_PA);
            prints("S1C_C2_F"); print_dec(k);
            prints(" ok="); print_dec((uint32_t)ok);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(xfer_us);
            prints(" peak="); print_dec(peak);
            prints(" rw478="); print_dec(rw478);
            prints(" aif4_runs="); print_dec(f4_runs);
            prints(" diff="); print_dec(changed);
            prints(" sele="); print_dec(sele_now);
            prints("\n");
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        uint32_t avg_dt = (c2_done > 1U) ? udiv64_32((uint64_t)sum_dt, c2_done - 1U) : 0U;
        uint32_t span_us = (c2_done > 1U) ? ((last_t - first_t) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(c2_done - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1C_C2_SUM ok="); print_dec(c2_ok); prints("/"); print_dec(c2_done);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* C3: Hardware 4-buffer REPEAT (CTRL=0x12->0x13, +0x50=3) with 0478-only */
    if (c1_ok && r32(SELE_CNT_PA) < 4U) {
        (void)stage0_stop_aif3();
        for (uint32_t s = 4U; s < 8U; ++s) {
            stage0_fill_canary(s * slot_stride, 256U, pat);
        }
        w32(ISP0_AIF3_BASE + 0x00U, 0x12U);
        w32(ISP0_AIF3_BASE + 0x0cU, 0U);
        w32(ISP0_AIF3_BASE + 0x14U, 0U);
        w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
        w32(ISP0_AIF3_BASE + 0x28U, 0U);
        w32(ISP0_AIF3_BASE + 0x2cU, loop0);
        for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
            w32(ISP0_AIF3_BASE + off, 0U);
        }
        w32(ISP0_AIF3_BASE + 0x50U, 3U);
        w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
        w32(0xf3000478U, target_0478);
        w32(0xf3002000U, 0x0000f000U);
        dsb();
        w32(ISP0_AIF3_BASE + 0x00U, 0x13U);
        dsb();

        struct {
            uint32_t t_ticks;
            uint32_t st;
            uint32_t ctl;
            uint32_t cur;
            uint32_t sele;
        } ev[6];
        uint32_t cnt = 0U, rw478 = 0U;
        uint32_t start = r32(TIMER_READ_PA);
        while ((r32(TIMER_READ_PA) - start) < 440000U) {
            if (r32(SELE_CNT_PA) >= 4U) {
                break;
            }
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            if ((r32(0xf3002000U) & 0x1000U) != 0U) {
                uint32_t now = r32(TIMER_READ_PA);
                uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
                uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
                uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                uint32_t sele_now = r32(SELE_CNT_PA);
                w32(0xf3002000U, 0x1000U);
                dsb();
                if (cnt < 6U) {
                    ev[cnt].t_ticks = now;
                    ev[cnt].st = st;
                    ev[cnt].ctl = ctl;
                    ev[cnt].cur = cur;
                    ev[cnt].sele = sele_now;
                    ++cnt;
                }
                if (cnt >= 6U) {
                    break;
                }
            }
        }
        (void)stage0_stop_aif3();
        w32(0xf3000478U, orig_0478);
        dsb();

        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((ev[i].t_ticks - start) / 2U)
                                       : ((ev[i].t_ticks - ev[i - 1U].t_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("S1C_C3_E"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" st="); print_hex8(ev[i].st);
            prints(" ctl="); print_hex8(ev[i].ctl);
            prints(" cur="); print_hex8(ev[i].cur);
            prints(" sele="); print_dec(ev[i].sele);
            prints("\n");
        }
        uint32_t sb[4] = {0U, 0U, 0U, 0U};
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + (4U + s) * slot_stride);
            uint32_t chg = 0U;
            for (uint32_t i = 0U; i < 64U; ++i) {
                if (p[i] != pat) ++chg;
            }
            sb[s] = chg * 4U;
        }
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((ev[cnt - 1U].t_ticks - ev[0].t_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1C_C3_SUM events="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
        prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
        prints(" rw478="); print_dec(rw478);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* C4A: Diagnostic if C1 failed OR incremented sele */
    if ((!c1_ok || c1_sele_after > sele_init) && r32(SELE_CNT_PA) < 4U) {
        uint32_t sele_b = r32(SELE_CNT_PA);
        uint32_t c4_start = r32(TIMER_READ_PA);
        uint32_t rw478 = 0U, f4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        w32(0xf3000478U, target_0478);
        dsb();
        while ((r32(TIMER_READ_PA) - c4_start) < 120000U) {
            if (r32(SELE_CNT_PA) >= 4U) break;
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) ++f4_runs;
            p_f4 = c_f4;
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(40000U);
        uint32_t sele_a = r32(SELE_CNT_PA);
        prints("S1C_C4A aif4_runs="); print_dec(f4_runs);
        prints(" rw478="); print_dec(rw478);
        prints(" sele="); print_dec(sele_b); prints("->"); print_dec(sele_a);
        prints("\n");
    }

    /* Restore all MMIO registers */
    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_CLEAN_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static void s1i_print_sele_transition(uint32_t sele_b, uint32_t sele_a) {
    const uint32_t SELE_FLAG_PA = 0x0451f964U;
    const uint32_t SELE_STAT_PA = 0x043bbd3cU;
    prints(" sele="); print_dec(sele_b); prints("->"); print_dec(sele_a);
    prints(" f964="); print_hex8(r32(SELE_FLAG_PA) & 0xffU);
    prints(" bd3f="); print_hex8((r32(SELE_STAT_PA) >> 24) & 0xffU);
}

static int run_stage1_iso(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t SELE_FLAG_PA = 0x0451f964U;
    const uint32_t SELE_STAT_PA = 0x043bbd3cU;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t frame_bytes = line_bytes * (loop0 + 1U);
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t pat = 0xdeadbeefU;

    if (!open_capture_destination(1, 1)) {
        prints("S1I DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1I mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;
    uint32_t masked_2008 = orig_2008 & ~0x0000f000U;

    /* I0: 100 ms passive baseline */
    uint32_t i0_start = r32(TIMER_READ_PA);
    uint32_t prev_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t base_aif4 = 0U;
    while ((r32(TIMER_READ_PA) - i0_start) < 200000U) {
        uint32_t run = (r32(0xf3002404U) >> 31) & 1U;
        if (!prev_run && run) {
            ++base_aif4;
        }
        prev_run = run;
    }
    uint32_t sele_init = r32(SELE_CNT_PA);
    prints("S1I_I0 aif4="); print_dec(base_aif4);
    prints(" 2008="); print_hex8(orig_2008);
    prints(" 0478="); print_hex8(orig_0478);
    prints(" sele="); print_dec(sele_init);
    prints(" f964="); print_hex8(r32(SELE_FLAG_PA) & 0xffU);
    prints(" bd3f="); print_hex8((r32(SELE_STAT_PA) >> 24) & 0xffU);
    prints("\n");

    /* I1: Gate + Stop ONLY (no 0478 write, no AIF3 start) */
    uint32_t i1_b = r32(SELE_CNT_PA);
    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();
    (void)sleep_us(80000U);
    uint32_t i1_a = r32(SELE_CNT_PA);
    prints("S1I_I1");
    s1i_print_sele_transition(i1_b, i1_a);
    prints("\n");

    /* I2: Hold 0478 = orig_0478 | 1U ONLY for 60 ms (no AIF3 start) */
    if (r32(SELE_CNT_PA) < 4U) {
        uint32_t i2_b = r32(SELE_CNT_PA);
        uint32_t i2_start = r32(TIMER_READ_PA);
        uint32_t rw478 = 0U, f4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        w32(0xf3000478U, target_0478);
        dsb();
        while ((r32(TIMER_READ_PA) - i2_start) < 120000U) {
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) ++f4_runs;
            p_f4 = c_f4;
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(60000U);
        uint32_t i2_a = r32(SELE_CNT_PA);
        prints("S1I_I2 rw478="); print_dec(rw478);
        prints(" aif4="); print_dec(f4_runs);
        s1i_print_sele_transition(i2_b, i2_a);
        prints("\n");
    }

    /* I3A: Mask port-3 IRQ (0xf3002008 &= ~0xf000) + hold 0478 + 1 full frame */
    int i3a_ok = 0;
    uint32_t i3a_sele_b = r32(SELE_CNT_PA), i3a_sele_a = i3a_sele_b;
    if (r32(SELE_CNT_PA) < 4U) {
        w32(0xf3002008U, masked_2008);
        dsb();
        stage0_fill_canary(0U, 256U, pat);
        w32(0xf3002000U, 0x0000f000U);
        w32(0xf3000478U, target_0478);
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        stage0_program_2d(base_pa, line_bytes, 0U, loop0, 2U);

        uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
        uint32_t rw478 = 0U, f4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) ++f4_runs;
            p_f4 = c_f4;

            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if ((st & 0x80000000U) && !busy_seen) {
                busy_seen = 1U;
                t_busy = r32(TIMER_READ_PA);
            }
            if (cur >= base_pa && (cur - base_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - base_pa;
                if (off > peak) peak = off;
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - t_arm) >= 160000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        (void)stage0_stop_aif3();
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(60000U);
        i3a_sele_a = r32(SELE_CNT_PA);

        const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
        i3a_ok = ((irq & 0x1000U) != 0U ||
                  (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U)) &&
                 (w[0] != pat || w[1] != pat);

        prints("S1I_I3A ok="); print_dec((uint32_t)i3a_ok);
        prints(" dt_us="); print_dec((t_done - t_arm) / 2U);
        prints(" xfer_us="); print_dec(busy_seen ? ((t_done - t_busy) / 2U) : 0U);
        prints(" peak="); print_dec(peak);
        prints(" irq="); print_hex8(irq >> 12);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4="); print_dec(f4_runs);
        s1i_print_sele_transition(i3a_sele_b, i3a_sele_a);
        prints(" w0="); print_hex8(w[0]); prints(":"); print_hex8(w[1]);
        prints("\n");
    }

    /* I3B + I3C: Only if I3A succeeded WITHOUT incrementing sele */
    if (i3a_ok && i3a_sele_a == i3a_sele_b && r32(SELE_CNT_PA) < 4U) {
        uint16_t prev_sample[256];
        uint32_t ok_cnt = 0U, done_cnt = 0U;
        uint32_t sum_dt = 0U, first_t = 0U, last_t = 0U, prev_t = 0U;
        w32(0xf3002008U, masked_2008);
        dsb();

        for (uint32_t k = 0U; k < 8U; ++k) {
            if (r32(SELE_CNT_PA) >= 4U) break;
            uint32_t slot = k & 3U;
            uint32_t slot_off = slot * slot_stride;
            uint32_t buf_pa = base_pa + slot_off;

            w32(0xf3002000U, 0x0000f000U);
            w32(0xf3000478U, target_0478);
            dsb();

            uint32_t t_arm = r32(TIMER_READ_PA);
            stage0_program_2d(buf_pa, line_bytes, 0U, loop0, 2U);

            uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
            uint32_t rw478 = 0U, f4_runs = 0U;
            uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
            uint32_t ctl = 0U, st = 0U, cur = 0U;
            for (;;) {
                if (r32(0xf3000478U) != target_0478) {
                    w32(0xf3000478U, target_0478);
                    ++rw478;
                }
                uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
                if (!p_f4 && c_f4) ++f4_runs;
                p_f4 = c_f4;

                ctl = r32(ISP0_AIF3_BASE + 0x00U);
                st = r32(ISP0_AIF3_BASE + 0x04U);
                cur = r32(ISP0_AIF3_BASE + 0x10U);
                irq = r32(0xf3002000U) & 0x0000f000U;
                if ((st & 0x80000000U) && !busy_seen) {
                    busy_seen = 1U;
                    t_busy = r32(TIMER_READ_PA);
                }
                if (cur >= buf_pa && (cur - buf_pa) <= (frame_bytes + 4096U)) {
                    uint32_t off = cur - buf_pa;
                    if (off > peak) peak = off;
                }
                if ((irq & 0x1000U) != 0U ||
                    (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                    break;
                }
                if ((r32(TIMER_READ_PA) - t_arm) >= 120000U) {
                    break;
                }
            }
            uint32_t t_done = r32(TIMER_READ_PA);
            if ((st & 0x80000000U) || (ctl & 1U)) {
                (void)stage0_stop_aif3();
            }
            int ok = ((irq & 0x1000U) != 0U ||
                      (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U));
            uint32_t dt_us = (k == 0U) ? ((t_done - t_arm) / 2U) : ((t_done - prev_t) / 2U);
            uint32_t xfer_us = busy_seen ? ((t_done - t_busy) / 2U) : 0U;
            if (k == 0U) first_t = t_done;
            else sum_dt += dt_us;
            last_t = t_done;
            prev_t = t_done;
            if (ok) ++ok_cnt;
            ++done_cnt;

            const volatile uint16_t *pix = (const volatile uint16_t *)(regions[5].va + slot_off);
            uint32_t changed = 0U;
            for (uint32_t i = 0U; i < 256U; ++i) {
                uint16_t v = pix[i * 8192U];
                if (k > 0U && v != prev_sample[i]) ++changed;
                prev_sample[i] = v;
            }
            prints("S1I_I3B_F"); print_dec(k);
            prints(" ok="); print_dec((uint32_t)ok);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(xfer_us);
            prints(" peak="); print_dec(peak);
            prints(" rw478="); print_dec(rw478);
            prints(" aif4="); print_dec(f4_runs);
            prints(" diff="); print_dec(changed);
            prints(" sele="); print_dec(r32(SELE_CNT_PA));
            prints("\n");
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        uint32_t avg_dt = (done_cnt > 1U) ? udiv64_32((uint64_t)sum_dt, done_cnt - 1U) : 0U;
        uint32_t span_us = (done_cnt > 1U) ? ((last_t - first_t) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(done_cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1I_I3B_SUM ok="); print_dec(ok_cnt); prints("/"); print_dec(done_cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");

        /* I3C: Hardware REPEAT ring (CTRL=0x12->0x13, +0x50=3) with masked port-3 IRQ */
        if (r32(SELE_CNT_PA) < 4U) {
            (void)stage0_stop_aif3();
            for (uint32_t s = 4U; s < 8U; ++s) {
                stage0_fill_canary(s * slot_stride, 256U, pat);
            }
            w32(ISP0_AIF3_BASE + 0x00U, 0x12U);
            w32(ISP0_AIF3_BASE + 0x0cU, 0U);
            w32(ISP0_AIF3_BASE + 0x14U, 0U);
            w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
            w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
            w32(ISP0_AIF3_BASE + 0x28U, 0U);
            w32(ISP0_AIF3_BASE + 0x2cU, loop0);
            for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
                w32(ISP0_AIF3_BASE + off, 0U);
            }
            w32(ISP0_AIF3_BASE + 0x50U, 3U);
            w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
            w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
            w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
            w32(0xf3000478U, target_0478);
            w32(0xf3002000U, 0x0000f000U);
            dsb();
            w32(ISP0_AIF3_BASE + 0x00U, 0x13U);
            dsb();

            struct {
                uint32_t t_ticks;
                uint32_t st;
                uint32_t ctl;
                uint32_t cur;
                uint32_t sele;
            } ev[6];
            uint32_t cnt = 0U, rw478 = 0U;
            uint32_t start = r32(TIMER_READ_PA);
            while ((r32(TIMER_READ_PA) - start) < 440000U) {
                if (r32(SELE_CNT_PA) >= 4U) break;
                if (r32(0xf3000478U) != target_0478) {
                    w32(0xf3000478U, target_0478);
                    ++rw478;
                }
                if ((r32(0xf3002000U) & 0x1000U) != 0U) {
                    uint32_t now = r32(TIMER_READ_PA);
                    uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
                    uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
                    uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                    uint32_t sele_now = r32(SELE_CNT_PA);
                    w32(0xf3002000U, 0x1000U);
                    dsb();
                    if (cnt < 6U) {
                        ev[cnt].t_ticks = now;
                        ev[cnt].st = st;
                        ev[cnt].ctl = ctl;
                        ev[cnt].cur = cur;
                        ev[cnt].sele = sele_now;
                        ++cnt;
                    }
                    if (cnt >= 6U) break;
                }
            }
            (void)stage0_stop_aif3();
            w32(0xf3000478U, orig_0478);
            dsb();

            uint32_t c_sum_dt = 0U;
            for (uint32_t i = 0U; i < cnt; ++i) {
                uint32_t dt_us = (i == 0U) ? ((ev[i].t_ticks - start) / 2U)
                                           : ((ev[i].t_ticks - ev[i - 1U].t_ticks) / 2U);
                if (i > 0U) c_sum_dt += dt_us;
                prints("S1I_I3C_E"); print_dec(i);
                prints(" dt_us="); print_dec(dt_us);
                prints(" st="); print_hex8(ev[i].st);
                prints(" ctl="); print_hex8(ev[i].ctl);
                prints(" cur="); print_hex8(ev[i].cur);
                prints(" sele="); print_dec(ev[i].sele);
                prints("\n");
            }
            uint32_t sb[4] = {0U, 0U, 0U, 0U};
            for (uint32_t s = 0U; s < 4U; ++s) {
                const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + (4U + s) * slot_stride);
                uint32_t chg = 0U;
                for (uint32_t i = 0U; i < 64U; ++i) {
                    if (p[i] != pat) ++chg;
                }
                sb[s] = chg * 4U;
            }
            uint32_t c_avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)c_sum_dt, cnt - 1U) : 0U;
            uint32_t c_span_us = (cnt > 1U) ? ((ev[cnt - 1U].t_ticks - ev[0].t_ticks) / 2U) : 0U;
            uint32_t c_fps_x100 = c_span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, c_span_us) : 0U;
            prints("S1I_I3C_SUM events="); print_dec(cnt);
            prints(" avg_dt_us="); print_dec(c_avg_dt);
            prints(" fps_x100="); print_dec(c_fps_x100);
            prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
            prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
            prints(" rw478="); print_dec(rw478);
            prints(" sele="); print_dec(r32(SELE_CNT_PA));
            prints("\n");
        }
    }

    /* I4: Only if I3A STILL incremented sele */
    if (i3a_sele_a > i3a_sele_b && r32(SELE_CNT_PA) < 4U) {
        uint32_t i4_b = r32(SELE_CNT_PA);
        w32(0xf3002008U, masked_2008);
        dsb();
        stage0_fill_canary(0U, 256U, pat);
        w32(0xf3002000U, 0x0000f000U);
        w32(0xf3000478U, target_0478);
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        stage0_program_2d(base_pa, 64U, 0U, 0U, 2U);

        uint32_t busy_seen = 0U, peak = 0U, irq = 0U;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
            }
            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if (st & 0x80000000U) busy_seen = 1U;
            if (cur >= base_pa && (cur - base_pa) <= 4096U) {
                uint32_t off = cur - base_pa;
                if (off > peak) peak = off;
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= 64U)) {
                break;
            }
            if ((r32(TIMER_READ_PA) - t_arm) >= 160000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        (void)stage0_stop_aif3();
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(60000U);
        uint32_t i4_a = r32(SELE_CNT_PA);

        const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
        int i4_ok = ((irq & 0x1000U) != 0U || peak >= 64U) && (w[0] != pat);
        prints("S1I_I4_64B ok="); print_dec((uint32_t)i4_ok);
        prints(" dt_us="); print_dec((t_done - t_arm) / 2U);
        prints(" peak="); print_dec(peak);
        s1i_print_sele_transition(i4_b, i4_a);
        prints("\n");
    }

    /* Restore all MMIO registers */
    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_ISO_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_eof(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t line_bytes = 4032U;
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t pat = 0xdeadbeefU;

    if (!open_capture_destination(1, 1)) {
        prints("S1E DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1E mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    /* E1: Oversized LOOP0=1300 (armed BEFORE 0478|=1) to measure exact W0 frame bytes */
    uint32_t p_lines = 1122U, p_rem = 0U;
    uint32_t e1_sele_b = r32(SELE_CNT_PA), e1_sele_a = e1_sele_b;
    if (e1_sele_b < 4U) {
        stage0_fill_canary(0U, 256U, pat);
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(base_pa, line_bytes, 0U, 1300U, 2U); /* ARM FIRST */
        w32(0xf3000478U, target_0478);                        /* THEN open W0 gate */
        dsb();

        uint32_t start = r32(TIMER_READ_PA);
        uint32_t last_sample = start;
        uint32_t max_off = 0U, prev_off = 0U, plateau_off = 0U, same_cnt = 0U, rw478 = 0U;
        while ((r32(TIMER_READ_PA) - start) < 110000U) {
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            if (cur >= base_pa && (cur - base_pa) <= 5400000U) {
                uint32_t off = cur - base_pa;
                if (off > max_off) max_off = off;
                uint32_t now = r32(TIMER_READ_PA);
                if ((now - last_sample) >= 1000U) {
                    last_sample = now;
                    if (off > 4000000U && off == prev_off) {
                        ++same_cnt;
                        if (same_cnt >= 2U) {
                            plateau_off = off;
                            break;
                        }
                    } else {
                        same_cnt = 0U;
                    }
                    prev_off = off;
                }
            }
        }
        /* Shutdown order: close W0 gate first, settle 2 ms, then stop AIF3 */
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(2000U);
        (void)stage0_stop_aif3();
        (void)sleep_us(60000U);
        e1_sele_a = r32(SELE_CNT_PA);

        if (plateau_off == 0U) plateau_off = max_off;
        p_lines = udiv64_32((uint64_t)plateau_off, line_bytes);
        p_rem = plateau_off - p_lines * line_bytes;
        uint32_t m_lines = udiv64_32((uint64_t)max_off, line_bytes);

        prints("S1E_E1 plateau_bytes="); print_dec(plateau_off);
        prints(" plateau_lines="); print_dec(p_lines);
        prints(" plateau_rem="); print_dec(p_rem);
        prints(" max_bytes="); print_dec(max_off);
        prints(" max_lines="); print_dec(m_lines);
        prints(" rw478="); print_dec(rw478);
        s1i_print_sele_transition(e1_sele_b, e1_sele_a);
        prints("\n");
    }

    if (e1_sele_a > e1_sele_b) {
        (void)sleep_us(150000U);
    }

    /* E2: Exact-size 4-buffer hardware REPEAT (armed BEFORE 0478|=1) */
    if (r32(SELE_CNT_PA) < 4U) {
        uint32_t e2_b = r32(SELE_CNT_PA);
        uint32_t exact_lines = (p_lines >= 1120U && p_lines <= 1200U) ? p_lines : 1122U;
        if (p_lines >= 1120U && p_lines <= 1200U && p_rem >= 3840U) {
            exact_lines = p_lines + 1U;
        }
        (void)stage0_stop_aif3();
        for (uint32_t s = 4U; s < 8U; ++s) {
            stage0_fill_canary(s * slot_stride, 256U, pat);
        }
        w32(ISP0_AIF3_BASE + 0x00U, 0x12U);
        w32(ISP0_AIF3_BASE + 0x0cU, 0U);
        w32(ISP0_AIF3_BASE + 0x14U, 0U);
        w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
        w32(ISP0_AIF3_BASE + 0x28U, 0U);
        w32(ISP0_AIF3_BASE + 0x2cU, exact_lines - 1U);
        for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
            w32(ISP0_AIF3_BASE + off, 0U);
        }
        w32(ISP0_AIF3_BASE + 0x50U, 3U);
        w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
        w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
        w32(0xf3002000U, 0x0000f000U);
        dsb();
        w32(ISP0_AIF3_BASE + 0x00U, 0x13U); /* ARM REPEAT FIRST */
        dsb();
        w32(0xf3000478U, target_0478);      /* THEN open W0 gate */
        dsb();

        struct {
            uint32_t t_ticks;
            uint32_t st;
            uint32_t ctl;
            uint32_t cur;
            uint32_t sele;
            uint32_t aif4;
        } ev[7];
        uint32_t cnt = 0U, rw478 = 0U, aif4_runs = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t start = r32(TIMER_READ_PA);
        while ((r32(TIMER_READ_PA) - start) < 500000U) {
            if (r32(SELE_CNT_PA) >= 4U) break;
            if (r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4) ++aif4_runs;
            p_f4 = c_f4;

            if ((r32(0xf3002000U) & 0x1000U) != 0U) {
                uint32_t now = r32(TIMER_READ_PA);
                uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
                uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
                uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                uint32_t sele_now = r32(SELE_CNT_PA);
                w32(0xf3002000U, 0x1000U);
                dsb();
                if (cnt < 7U) {
                    ev[cnt].t_ticks = now;
                    ev[cnt].st = st;
                    ev[cnt].ctl = ctl;
                    ev[cnt].cur = cur;
                    ev[cnt].sele = sele_now;
                    ev[cnt].aif4 = aif4_runs;
                    ++cnt;
                }
                if (cnt >= 7U) break;
            }
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)sleep_us(2000U);
        (void)stage0_stop_aif3();
        (void)sleep_us(60000U);
        uint32_t e2_a = r32(SELE_CNT_PA);

        prints("S1E_E2_CFG lines="); print_dec(exact_lines); prints("\n");
        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((ev[i].t_ticks - start) / 2U)
                                       : ((ev[i].t_ticks - ev[i - 1U].t_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("S1E_E2_E"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" st="); print_hex8(ev[i].st);
            prints(" ctl="); print_hex8(ev[i].ctl);
            prints(" cur="); print_hex8(ev[i].cur);
            prints(" sele="); print_dec(ev[i].sele);
            prints(" aif4="); print_dec(ev[i].aif4);
            prints("\n");
        }
        uint32_t sb[4] = {0U, 0U, 0U, 0U};
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + (4U + s) * slot_stride);
            uint32_t chg = 0U;
            for (uint32_t i = 0U; i < 64U; ++i) {
                if (p[i] != pat) ++chg;
            }
            sb[s] = chg * 4U;
        }
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((ev[cnt - 1U].t_ticks - ev[0].t_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1E_E2_SUM events="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
        prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4="); print_dec(aif4_runs);
        s1i_print_sele_transition(e2_b, e2_a);
        prints("\n");
    }

    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_EOF_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_camout(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t frame_bytes = line_bytes * (loop0 + 1U);
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t pat = 0xdeadbeefU;

    if (!open_capture_destination(1, 1)) {
        prints("S1O DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1O mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_2008 = r32(0xf3002008U);
    uint32_t target_0478 = orig_0478 | 1U;

    /* M0: Passive dump + baseline ISP0_AIF4 period and active transfer duration */
    log_nonzero_range("S1O_CAM", 0xf3000400U, 0x84U);
    log_nonzero_range("S1O_MIF", 0xf3120400U, 0x94U);

    uint32_t m0_start = r32(TIMER_READ_PA);
    uint32_t prev_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t aif4_runs = 0U, first_edge = 0U, last_edge = 0U;
    uint32_t pulse_start = 0U, aif4_xfer_us = 0U;
    int in_pulse = 0;
    while ((r32(TIMER_READ_PA) - m0_start) < 240000U) {
        uint32_t run = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!prev_run && run) {
            if (aif4_runs == 0U) first_edge = now;
            last_edge = now;
            ++aif4_runs;
            if (aif4_xfer_us == 0U) {
                pulse_start = now;
                in_pulse = 1;
            }
        } else if (prev_run && !run && in_pulse) {
            aif4_xfer_us = (now - pulse_start) / 2U;
            in_pulse = 0;
        }
        prev_run = run;
    }
    uint32_t aif4_avg_dt = (aif4_runs > 1U)
                               ? udiv64_32((uint64_t)((last_edge - first_edge) / 2U), aif4_runs - 1U)
                               : 0U;
    prints("S1O_M0 aif4_runs="); print_dec(aif4_runs);
    prints(" dt_us="); print_dec(aif4_avg_dt);
    prints(" xfer_us="); print_dec(aif4_xfer_us);
    prints(" sele="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_66="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    /* M1: Pulse 0478|=1 ONLY until ISP0_AIF3 RUN==1, then immediately restore orig_0478 */
    int m1_ok = 0;
    uint32_t m1_sele_b = r32(SELE_CNT_PA), m1_sele_a = m1_sele_b;
    if (m1_sele_b < 4U) {
        uint32_t sticky_b = (r32(CAMOUT_STICKY_PA) >> 16) & 0xffU;
        stage0_fill_canary(0U, 256U, pat);
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(base_pa, line_bytes, 0U, loop0, 2U); /* ARM FIRST */
        w32(0xf3000478U, target_0478);                         /* THEN enable W0 */
        dsb();

        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
        uint32_t rw478 = 0U;
        uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t f4_start = 0U, f4_xfer = 0U;
        int f4_active = 0;
        uint32_t ctl = 0U, st = 0U, cur = 0U;
        for (;;) {
            uint32_t now = r32(TIMER_READ_PA);
            if (!busy_seen && r32(0xf3000478U) != target_0478) {
                w32(0xf3000478U, target_0478);
                ++rw478;
            }
            uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
            if (!p_f4 && c_f4 && f4_xfer == 0U) {
                f4_start = now;
                f4_active = 1;
            } else if (p_f4 && !c_f4 && f4_active) {
                f4_xfer = (now - f4_start) / 2U;
                f4_active = 0;
            }
            p_f4 = c_f4;

            ctl = r32(ISP0_AIF3_BASE + 0x00U);
            st = r32(ISP0_AIF3_BASE + 0x04U);
            cur = r32(ISP0_AIF3_BASE + 0x10U);
            irq = r32(0xf3002000U) & 0x0000f000U;
            if ((st & 0x80000000U) && !busy_seen) {
                busy_seen = 1U;
                t_busy = now;
                w32(0xf3000478U, orig_0478); /* IMMEDIATE RELEASE */
                dsb();
            }
            if (cur >= base_pa && (cur - base_pa) <= (frame_bytes + 4096U)) {
                uint32_t off = cur - base_pa;
                if (off > peak) peak = off;
            }
            if ((irq & 0x1000U) != 0U ||
                (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                break;
            }
            if ((now - t_arm) >= 160000U) {
                break;
            }
        }
        uint32_t t_done = r32(TIMER_READ_PA);
        w32(0xf3000478U, orig_0478);
        dsb();
        (void)stage0_stop_aif3();
        (void)sleep_us(60000U);
        m1_sele_a = r32(SELE_CNT_PA);
        uint32_t sticky_a = (r32(CAMOUT_STICKY_PA) >> 16) & 0xffU;

        const volatile uint32_t *w = (const volatile uint32_t *)regions[5].va;
        m1_ok = ((irq & 0x1000U) != 0U ||
                 (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U)) &&
                (w[0] != pat || w[1] != pat);

        prints("S1O_M1_PULSE ok="); print_dec((uint32_t)m1_ok);
        prints(" dt_us="); print_dec((t_done - t_arm) / 2U);
        prints(" xfer_us="); print_dec(busy_seen ? ((t_done - t_busy) / 2U) : 0U);
        prints(" peak="); print_dec(peak);
        prints(" aif4_xfer_us="); print_dec(f4_xfer);
        prints(" rw478="); print_dec(rw478);
        prints(" sele="); print_dec(m1_sele_b); prints("->"); print_dec(m1_sele_a);
        prints(" sticky="); print_dec(sticky_b); prints("->"); print_dec(sticky_a);
        prints(" w0="); print_hex8(w[0]); prints(":"); print_hex8(w[1]);
        prints("\n");
    }

    /* M2: 6 consecutive pulsed full frames if M1 succeeded cleanly without sele increment */
    if (m1_ok && m1_sele_a == m1_sele_b && r32(SELE_CNT_PA) < 4U) {
        uint32_t ok_cnt = 0U, done_cnt = 0U;
        uint32_t sum_dt = 0U, first_t = 0U, last_t = 0U, prev_t = 0U;
        for (uint32_t k = 0U; k < 6U; ++k) {
            if (r32(SELE_CNT_PA) >= 4U) break;
            uint32_t slot = k & 3U;
            uint32_t slot_off = slot * slot_stride;
            uint32_t buf_pa = base_pa + slot_off;

            w32(0xf3002000U, 0x0000f000U);
            stage0_program_2d(buf_pa, line_bytes, 0U, loop0, 2U);
            w32(0xf3000478U, target_0478);
            dsb();

            uint32_t t_arm = r32(TIMER_READ_PA);
            uint32_t busy_seen = 0U, peak = 0U, irq = 0U, t_busy = t_arm;
            uint32_t ctl = 0U, st = 0U, cur = 0U;
            for (;;) {
                uint32_t now = r32(TIMER_READ_PA);
                if (!busy_seen && r32(0xf3000478U) != target_0478) {
                    w32(0xf3000478U, target_0478);
                }
                ctl = r32(ISP0_AIF3_BASE + 0x00U);
                st = r32(ISP0_AIF3_BASE + 0x04U);
                cur = r32(ISP0_AIF3_BASE + 0x10U);
                irq = r32(0xf3002000U) & 0x0000f000U;
                if ((st & 0x80000000U) && !busy_seen) {
                    busy_seen = 1U;
                    t_busy = now;
                    w32(0xf3000478U, orig_0478);
                    dsb();
                }
                if (cur >= buf_pa && (cur - buf_pa) <= (frame_bytes + 4096U)) {
                    uint32_t off = cur - buf_pa;
                    if (off > peak) peak = off;
                }
                if ((irq & 0x1000U) != 0U ||
                    (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak > 4096U)) {
                    break;
                }
                if ((now - t_arm) >= 120000U) {
                    break;
                }
            }
            uint32_t t_done = r32(TIMER_READ_PA);
            w32(0xf3000478U, orig_0478);
            dsb();
            if ((st & 0x80000000U) || (ctl & 1U)) {
                (void)stage0_stop_aif3();
            }
            int ok = ((irq & 0x1000U) != 0U ||
                      (busy_seen && !(st & 0x80000000U) && !(ctl & 1U) && peak >= frame_bytes / 2U));
            uint32_t dt_us = (k == 0U) ? ((t_done - t_arm) / 2U) : ((t_done - prev_t) / 2U);
            uint32_t xfer_us = busy_seen ? ((t_done - t_busy) / 2U) : 0U;
            if (k == 0U) first_t = t_done;
            else sum_dt += dt_us;
            last_t = t_done;
            prev_t = t_done;
            if (ok) ++ok_cnt;
            ++done_cnt;

            prints("S1O_M2_F"); print_dec(k);
            prints(" ok="); print_dec((uint32_t)ok);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(xfer_us);
            prints(" peak="); print_dec(peak);
            prints(" sele="); print_dec(r32(SELE_CNT_PA));
            prints("\n");
        }
        uint32_t avg_dt = (done_cnt > 1U) ? udiv64_32((uint64_t)sum_dt, done_cnt - 1U) : 0U;
        uint32_t span_us = (done_cnt > 1U) ? ((last_t - first_t) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(done_cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1O_M2_SUM ok="); print_dec(ok_cnt); prints("/"); print_dec(done_cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    int stop_ok = stage0_stop_aif3();
    w32(0xf3000478U, orig_0478);
    w32(0xf30001c0U, orig_01c0);
    w32(0xf3002008U, orig_2008);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_CAMOUT_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" sticky_final="); print_hex8((r32(CAMOUT_STICKY_PA) >> 16) & 0xffU);
    prints("\n");
    return stop_ok ? 0 : 4;
}

static uint32_t s2a_measure_aif4(uint32_t max_edges, uint32_t max_us, uint32_t *out_dt_us, uint32_t *out_xfer_us) {
    uint32_t start = r32(TIMER_READ_PA);
    uint32_t prev_run = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t runs = 0U, first_edge = 0U, last_edge = 0U;
    uint32_t pulse_start = 0U, xfer_us = 0U;
    int in_pulse = 0;
    while ((r32(TIMER_READ_PA) - start) < (max_us * 2U)) {
        uint32_t run = (r32(0xf3002404U) >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!prev_run && run) {
            if (runs == 0U) first_edge = now;
            last_edge = now;
            ++runs;
            pulse_start = now;
            in_pulse = 1;
        } else if (prev_run && !run && in_pulse) {
            if (xfer_us == 0U) {
                xfer_us = (now - pulse_start) / 2U;
            }
            in_pulse = 0;
            if (runs >= max_edges) {
                break;
            }
        }
        prev_run = run;
    }
    *out_dt_us = (runs > 1U) ? udiv64_32((uint64_t)((last_edge - first_edge) / 2U), runs - 1U) : 0U;
    *out_xfer_us = xfer_us;
    return runs;
}

static int run_s2a_burst(const char *tag, uint32_t base_pa, uint32_t slot_stride,
                         uint32_t line_bytes, uint32_t loop0, uint32_t pat,
                         uint32_t orig_0478, uint32_t target_0478, uint32_t orig_524,
                         uint32_t *out_frames, uint32_t *out_sele_after) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    for (uint32_t s = 4U; s < 8U; ++s) {
        stage0_fill_canary(s * slot_stride, 256U, pat);
    }

    uint32_t sele_b = r32(SELE_CNT_PA);
    w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
    dsb();

    w32(ISP0_AIF3_BASE + 0x00U, 0x12U);
    w32(ISP0_AIF3_BASE + 0x0cU, 0U);
    w32(ISP0_AIF3_BASE + 0x14U, 0U);
    w32(ISP0_AIF3_BASE + 0x20U, base_pa + 4U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x24U, line_bytes);
    w32(ISP0_AIF3_BASE + 0x28U, 0U);
    w32(ISP0_AIF3_BASE + 0x2cU, loop0);
    for (uint32_t off = 0x30U; off <= 0x44U; off += 4U) {
        w32(ISP0_AIF3_BASE + off, 0U);
    }
    w32(ISP0_AIF3_BASE + 0x50U, 3U);
    w32(ISP0_AIF3_BASE + 0x54U, base_pa + 5U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x58U, base_pa + 6U * slot_stride);
    w32(ISP0_AIF3_BASE + 0x5cU, base_pa + 7U * slot_stride);
    w32(0xf3002000U, 0x0000f000U);
    dsb();
    w32(ISP0_AIF3_BASE + 0x00U, 0x13U);
    dsb();
    w32(0xf3000478U, target_0478);
    dsb();

    struct {
        uint32_t done_ticks;
        uint32_t xfer_us;
        uint32_t st;
        uint32_t cur;
        uint32_t rw478;
        uint32_t aif4;
        uint32_t sele;
        uint32_t f964;
    } rec[20];
    uint32_t cnt = 0U, rw478 = 0U, aif4_runs = 0U;
    uint32_t p_f4 = (r32(0xf3002404U) >> 31) & 1U;
    uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
    uint32_t t_arm = r32(TIMER_READ_PA);
    uint32_t t_busy = t_arm;

    while ((r32(TIMER_READ_PA) - t_arm) < 1100000U) {
        if (r32(SELE_CNT_PA) >= 2U) {
            break;
        }
        if (r32(0xf3000478U) != target_0478) {
            w32(0xf3000478U, target_0478);
            ++rw478;
        }
        uint32_t c_f4 = (r32(0xf3002404U) >> 31) & 1U;
        if (!p_f4 && c_f4) {
            ++aif4_runs;
        }
        p_f4 = c_f4;

        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t c_run = (st >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!p_run && c_run) {
            t_busy = now;
        } else if (p_run && !c_run) {
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            uint32_t sele_now = r32(SELE_CNT_PA);
            uint32_t f964_now = r32(CAMOUT_STICKY_PA);
            if (cnt < 20U) {
                rec[cnt].done_ticks = now;
                rec[cnt].xfer_us = (now - t_busy) / 2U;
                rec[cnt].st = st;
                rec[cnt].cur = cur;
                rec[cnt].rw478 = rw478;
                rec[cnt].aif4 = aif4_runs;
                rec[cnt].sele = sele_now;
                rec[cnt].f964 = f964_now;
                ++cnt;
            }
            if (cnt >= 20U) {
                break;
            }
        }
        p_run = c_run;
    }

    /* Always restore 0478, stop AIF3, check AIF4 recovery, then restore 0x043bf524 */
    w32(0xf3000478U, orig_0478);
    dsb();
    int stop_ok = stage0_stop_aif3();
    uint32_t rec_dt_us = 0U, rec_xfer_us = 0U;
    uint32_t aif4_rec = s2a_measure_aif4(2U, 150000U, &rec_dt_us, &rec_xfer_us);
    uint32_t sele_a = r32(SELE_CNT_PA);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();

    uint32_t sum_dt = 0U;
    for (uint32_t i = 0U; i < cnt; ++i) {
        uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                   : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
        if (i > 0U) sum_dt += dt_us;
        prints(tag); prints("_F"); print_dec(i);
        prints(" dt_us="); print_dec(dt_us);
        prints(" xfer_us="); print_dec(rec[i].xfer_us);
        prints(" slot="); print_dec((rec[i].st >> 8) & 3U);
        prints(" st="); print_hex8(rec[i].st);
        prints(" cur="); print_hex8(rec[i].cur);
        prints(" rw478="); print_dec(rec[i].rw478);
        prints(" aif4="); print_dec(rec[i].aif4);
        prints(" sele="); print_dec(rec[i].sele);
        prints(" f964="); print_hex8(rec[i].f964);
        prints("\n");
    }

    uint32_t sb[4] = {0U, 0U, 0U, 0U};
    for (uint32_t s = 0U; s < 4U; ++s) {
        const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + (4U + s) * slot_stride);
        uint32_t chg = 0U;
        for (uint32_t i = 0U; i < 64U; ++i) {
            if (p[i] != pat) ++chg;
        }
        sb[s] = chg * 4U;
    }

    const volatile uint16_t *p4 = (const volatile uint16_t *)(regions[5].va + 4U * slot_stride);
    const volatile uint16_t *p5 = (const volatile uint16_t *)(regions[5].va + 5U * slot_stride);
    uint32_t diff = 0U;
    for (uint32_t i = 0U; i < 256U; ++i) {
        if (p4[i * 8192U] != p5[i * 8192U]) ++diff;
    }

    uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
    uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
    uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;

    prints(tag); prints("_SUM frames="); print_dec(cnt);
    prints(" avg_dt_us="); print_dec(avg_dt);
    prints(" fps_x100="); print_dec(fps_x100);
    prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
    prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
    prints(" diff="); print_dec(diff);
    prints(" rw478="); print_dec(rw478);
    prints(" aif4_during="); print_dec(aif4_runs);
    prints(" aif4_rec="); print_dec(aif4_rec);
    prints(" rec_dt="); print_dec(rec_dt_us);
    prints(" sele="); print_dec(sele_b); prints("->"); print_dec(sele_a);
    prints(" stop_ok="); print_dec((uint32_t)stop_ok);
    prints("\n");

    *out_frames = cnt;
    *out_sele_after = sele_a;
    return stop_ok;
}

static int run_stage2_30fps(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t slot_stride = 0x00480000U;
    const uint32_t pat = 0xdeadbeefU;

    if (!open_capture_destination(1, 1)) {
        prints("S2A DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S2A mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    /* S2A_0: Baseline state and 4 LiveView ISP0_AIF4 frames */
    uint32_t base_dt = 0U, base_xfer = 0U;
    uint32_t base_runs = s2a_measure_aif4(4U, 250000U, &base_dt, &base_xfer);
    prints("S2A_0 orig_524="); print_hex8(orig_524);
    prints(" orig_ee="); print_hex8((orig_524 >> 16) & 0xffU);
    prints(" orig_0478="); print_hex8(orig_0478);
    prints(" sele="); print_dec(r32(SELE_CNT_PA));
    prints(" f964="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints(" aif4_runs="); print_dec(base_runs);
    prints(" dt_us="); print_dec(base_dt);
    prints(" xfer_us="); print_dec(base_xfer);
    prints("\n");

    int stop_ok = 1;
    uint32_t s1_frames = 0U, s1_sele = r32(SELE_CNT_PA);
    if (s1_sele < 2U) {
        stop_ok = run_s2a_burst("S2A_1", base_pa, slot_stride, line_bytes, loop0, pat,
                                orig_0478, orig_0478 | 1U, orig_524, &s1_frames, &s1_sele);
    }

    uint32_t s2_frames = 0U, s2_sele = s1_sele;
    if (stop_ok && s1_sele == 0U && s1_frames >= 4U) {
        stop_ok = run_s2a_burst("S2A_2", base_pa, slot_stride, line_bytes, loop0, pat,
                                orig_0478, 0x00000001U, orig_524, &s2_frames, &s2_sele);
    }

    w32(0xf3000478U, orig_0478);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    int final_stop = stage0_stop_aif3();
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    stop_ok = stop_ok && final_stop;
    mode1_writer_may_be_active = !stop_ok;

    prints("STAGE2_30FPS_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" s1_frames="); print_dec(s1_frames);
    prints(" s2_frames="); print_dec(s2_frames);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static void s1r_dump_state(const char *tag) {
    prints(tag);
    prints("_AIF3 ctl="); print_hex8(r32(ISP0_AIF3_BASE + 0x00U));
    prints(" st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
    prints(" fifo="); print_hex8(r32(ISP0_AIF3_BASE + 0x08U));
    prints(" cur="); print_hex8(r32(ISP0_AIF3_BASE + 0x10U));
    prints(" AIF4 ctl="); print_hex8(r32(0xf3002400U));
    prints(" st="); print_hex8(r32(0xf3002404U));
    prints(" fifo="); print_hex8(r32(0xf3002408U));
    prints(" cur="); print_hex8(r32(0xf3002410U));
    prints(" IRQ="); print_hex8(r32(0xf3002000U));
    prints("/"); print_hex8(r32(0xf3002008U));
    prints("\n");

    prints(tag);
    prints("_CAM 0400="); print_hex8(r32(0xf3000400U));
    prints(" 0408="); print_hex8(r32(0xf3000408U));
    prints(" 040c="); print_hex8(r32(0xf300040cU));
    prints(" 0410="); print_hex8(r32(0xf3000410U));
    prints(" 0478="); print_hex8(r32(0xf3000478U));
    prints(" 0900="); print_hex8(r32(0xf3000900U));
    prints(" 0904="); print_hex8(r32(0xf3000904U));
    prints(" 0910="); print_hex8(r32(0xf3000910U));
    prints("\n");

    prints(tag);
    prints("_SUB 0c10="); print_hex8(r32(0xf3000c10U));
    prints(" 0d10="); print_hex8(r32(0xf3000d10U));
    prints(" 0e10="); print_hex8(r32(0xf3000e10U));
    prints(" 0f10="); print_hex8(r32(0xf3000f10U));
    prints(" MIF="); print_hex8(r32(0xf3120400U));
    prints(":"); print_hex8(r32(0xf3120410U));
    prints(":"); print_hex8(r32(0xf3120478U));
    prints(" SGC="); print_hex8(r32(0xfc0a1110U));
    prints(":"); print_hex8(r32(0xfc0a1114U));
    prints("/"); print_hex8(r32(0xfc0a1210U));
    prints(":"); print_hex8(r32(0xfc0a1214U));
    prints("/"); print_hex8(r32(0xfc0a1310U));
    prints(":"); print_hex8(r32(0xfc0a1314U));
    prints("\n");
}

static void s1r_arm_repeat4(uint32_t base_pa, uint32_t slot_stride, uint32_t line_bytes, uint32_t loop0) {
    s1r_arm_repeat4_addrs(base_pa + 4U * slot_stride,
                          base_pa + 5U * slot_stride,
                          base_pa + 6U * slot_stride,
                          base_pa + 7U * slot_stride,
                          line_bytes, loop0);
}

static uint32_t s1r_poll_frames(const char *tag, uint32_t duration_us, uint32_t target_0478,
                                uint32_t sele_abort, uint32_t *out_rw478) {
    struct {
        uint32_t done_ticks;
        uint32_t xfer_us;
        uint32_t st;
        uint32_t cur;
        uint32_t rw478;
        uint32_t aif4_st;
        uint32_t st410;
        uint32_t st910;
    } rec[16];
    uint32_t cnt = 0U, rw478 = 0U;
    uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
    uint32_t t_arm = r32(TIMER_READ_PA);
    uint32_t t_busy = t_arm;

    while ((r32(TIMER_READ_PA) - t_arm) < (duration_us * 2U)) {
        if (r32(0x043d6c7cU) >= sele_abort) {
            break;
        }
        if (r32(0xf3000478U) != target_0478) {
            w32(0xf3000478U, target_0478);
            ++rw478;
        }
        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t c_run = (st >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!p_run && c_run) {
            t_busy = now;
        } else if (p_run && !c_run) {
            if (cnt < 16U) {
                rec[cnt].done_ticks = now;
                rec[cnt].xfer_us = (now - t_busy) / 2U;
                rec[cnt].st = st;
                rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                rec[cnt].rw478 = rw478;
                rec[cnt].aif4_st = r32(0xf3002404U);
                rec[cnt].st410 = r32(0xf3000410U);
                rec[cnt].st910 = r32(0xf3000910U);
                ++cnt;
            }
            if (cnt >= 16U) {
                break;
            }
        }
        p_run = c_run;
    }

    for (uint32_t i = 0U; i < cnt; ++i) {
        uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                   : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
        prints(tag); prints("_F"); print_dec(i);
        prints(" dt_us="); print_dec(dt_us);
        prints(" xfer_us="); print_dec(rec[i].xfer_us);
        prints(" slot="); print_dec((rec[i].st >> 8) & 3U);
        prints(" cur="); print_hex8(rec[i].cur);
        prints(" rw478="); print_dec(rec[i].rw478);
        prints(" aif4_st="); print_hex8(rec[i].aif4_st);
        prints(" 410="); print_hex8(rec[i].st410);
        prints(" 910="); print_hex8(rec[i].st910);
        prints("\n");
    }
    *out_rw478 = rw478;
    return cnt;
}

static int run_stage1_remap(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t slot_stride = 0x00480000U;

    if (!open_capture_destination(1, 1)) {
        prints("S1R DMM 48MiB allocation failed\n");
        return 1;
    }
    if (dmm_map_size < 8U * slot_stride) {
        prints("S1R mapped size too small\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_0904 = r32(0xf3000904U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    /* R0: Passive complete Stage 1 baseline */
    log_nonzero_range("S1R_R0_TOP", 0xf3000000U, 0x01e0U);
    log_nonzero_range("S1R_R0_CAM", 0xf3000400U, 0x0090U);
    log_nonzero_range("S1R_R0_900", 0xf3000900U, 0x0040U);
    log_nonzero_range("S1R_R0_C00", 0xf3000c00U, 0x0120U);
    log_nonzero_range("S1R_R0_E00", 0xf3000e00U, 0x0150U);
    log_nonzero_range("S1R_R0_IRQ", 0xf3002000U, 0x0010U);
    log_nonzero_range("S1R_R0_AIF3", 0xf3002380U, 0x0060U);
    log_nonzero_range("S1R_R0_AIF4", 0xf3002400U, 0x0060U);
    s1r_dump_state("S1R_R0_A");
    (void)sleep_us(40000U);
    s1r_dump_state("S1R_R0_B");

    /* Enable AIF3 gate cleanly before active tests */
    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    (void)stage0_stop_aif3();

    /* R1: Capture exact hardware state WHILE STALLED after F0 */
    w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
    dsb();
    s1r_arm_repeat4(base_pa, slot_stride, line_bytes, loop0);
    uint32_t r1_tgt = orig_0478 | 1U;
    w32(0xf3000478U, r1_tgt);
    dsb();

    uint32_t t0 = r32(TIMER_READ_PA);
    uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
    uint32_t f0_done = 0U, f_after = 0U, rw478_1 = 0U;
    uint32_t t_f0 = 0U, t_f0_busy = t0;
    while ((r32(TIMER_READ_PA) - t0) < 240000U) {
        if (r32(0xf3000478U) != r1_tgt) {
            w32(0xf3000478U, r1_tgt);
            ++rw478_1;
        }
        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t c_run = (st >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!p_run && c_run && !f0_done) {
            t_f0_busy = now;
        } else if (p_run && !c_run) {
            if (!f0_done) {
                f0_done = 1U;
                t_f0 = now;
            } else {
                ++f_after;
            }
        }
        p_run = c_run;
        if (f0_done && (now - t_f0) >= 160000U) {
            break;
        }
    }
    prints("S1R_R1_WAIT f0="); print_dec(f0_done);
    prints(" xfer_us="); print_dec(f0_done ? ((t_f0 - t_f0_busy) / 2U) : 0U);
    prints(" f_after="); print_dec(f_after);
    prints(" rw478="); print_dec(rw478_1);
    prints(" sele="); print_dec(r32(SELE_CNT_PA));
    prints(" f964="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    s1r_dump_state("S1R_R1_STALL_A");
    (void)sleep_us(40000U);
    s1r_dump_state("S1R_R1_STALL_B");

    w32(0xf3000478U, orig_0478);
    dsb();
    int stop_ok = stage0_stop_aif3();
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    (void)sleep_us(200000U);
    uint32_t r1_dt = 0U, r1_xfer = 0U;
    uint32_t aif4_rec = s2a_measure_aif4(3U, 180000U, &r1_dt, &r1_xfer);
    prints("S1R_R1_REC aif4_rec="); print_dec(aif4_rec);
    prints(" dt_us="); print_dec(r1_dt);
    prints(" xfer_us="); print_dec(r1_xfer);
    prints(" sele="); print_dec(r32(SELE_CNT_PA));
    prints("\n");

    /* R2: Pure W0 0xf3000478 = 0x00000001 (ch1/ch2 OFF before F0) */
    uint32_t r2_frames = 0U, r2_rw478 = 0U, r2_rec = aif4_rec;
    if (r32(SELE_CNT_PA) < 2U && aif4_rec >= 2U) {
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        dsb();
        s1r_arm_repeat4(base_pa, slot_stride, line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        dsb();
        r2_frames = s1r_poll_frames("S1R_R2", 300000U, 0x00000001U, 3U, &r2_rw478);
        s1r_dump_state("S1R_R2_END");

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t r2_dt = 0U, r2_xfer = 0U;
        r2_rec = s2a_measure_aif4(3U, 180000U, &r2_dt, &r2_xfer);
        prints("S1R_R2_SUM frames="); print_dec(r2_frames);
        prints(" rw478="); print_dec(r2_rw478);
        prints(" aif4_rec="); print_dec(r2_rec);
        prints(" dt_us="); print_dec(r2_dt);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* R3: 0xf3000904[9:8]=1 + stop ISP0_AIF4 + 0xf3000478 = 0x00000001 */
    uint32_t r3_frames = 0U, r3_rw478 = 0U;
    if (r2_frames <= 1U && r32(SELE_CNT_PA) < 3U) {
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3000904U, (orig_0904 & ~0x00000300U) | 0x00000100U);
        dsb();
        if (r32(0xf3002404U) & 0x80000000U) {
            w32(0xf3002404U, r32(0xf3002404U) | (1U << 30));
            dsb();
            for (uint32_t i = 0U; i < 100000U; ++i) {
                if (!(r32(0xf3002404U) & 0x80000000U)) break;
            }
        }
        w32(0xf3002408U, r32(0xf3002408U) | (1U << 31));
        dsb();

        s1r_arm_repeat4(base_pa, slot_stride, line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        dsb();
        r3_frames = s1r_poll_frames("S1R_R3", 300000U, 0x00000001U, 4U, &r3_rw478);
        s1r_dump_state("S1R_R3_END");

        w32(0xf3000904U, orig_0904);
        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        prints("S1R_R3_SUM frames="); print_dec(r3_frames);
        prints(" rw478="); print_dec(r3_rw478);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    w32(0xf3000904U, orig_0904);
    w32(0xf3000478U, orig_0478);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_REMAP_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" r2_frames="); print_dec(r2_frames);
    prints(" r3_frames="); print_dec(r3_frames);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int s1r_open_capture_with_fallback(uint32_t *out_slot_base_off, uint32_t *out_slot_stride) {
    if (open_capture_destination(1, 1)) {
        *out_slot_base_off = 4U * 0x00480000U;
        *out_slot_stride = 0x00480000U;
        return 1;
    }
    (void)close_capture_destination();
    dmm_destruct = 0;
    dmm_library = 0;
    dmm_handle = 0;
    dmm_map_size = 0;
    if (!open_capture_destination(1, 0)) {
        return 0;
    }
    *out_slot_base_off = 0U;
    *out_slot_stride = 0x00080000U;
    return 1;
}

static int run_stage1_r2_cont(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1C2 DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    /* T1: 0478 = 0x00000001 + 4-buffer REPEAT=3 + ACK 0xf3002000 = 0x1000 on every frame */
    uint32_t t1_frames = 0U, t1_rw478 = 0U, t1_rec = 0U;
    {
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        dsb();
        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t ctl;
            uint32_t st;
            uint32_t cur;
            uint32_t irq;
            uint32_t rw478;
        } rec[16];
        uint32_t cnt = 0U, rw478 = 0U;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;

        while ((r32(TIMER_READ_PA) - t_arm) < 700000U) {
            if (r32(SELE_CNT_PA) >= 2U) {
                break;
            }
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
                ++rw478;
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t irq = r32(0xf3002000U) & 0x00001000U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!p_run && c_run) {
                t_busy = now;
            }
            if ((p_run && !c_run) || irq != 0U) {
                uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
                uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                w32(0xf3002000U, 0x00001000U);
                dsb();
                if (cnt < 16U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].ctl = ctl;
                    rec[cnt].st = st;
                    rec[cnt].cur = cur;
                    rec[cnt].irq = irq >> 12;
                    rec[cnt].rw478 = rw478;
                    ++cnt;
                }
                if (cnt >= 16U) {
                    break;
                }
            }
            p_run = c_run;
        }

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        t1_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("T1_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" ctl="); print_hex8(rec[i].ctl);
            prints(" st="); print_hex8(rec[i].st);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" irq="); print_hex8(rec[i].irq);
            prints(" rw478="); print_dec(rec[i].rw478);
            prints("\n");
        }
        uint32_t sb[4] = {0U, 0U, 0U, 0U};
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *p = (const volatile uint32_t *)(regions[5].va + slot_base_off + s * slot_stride);
            uint32_t chg = 0U;
            for (uint32_t i = 0U; i < 64U; ++i) {
                if (p[i] != pat) ++chg;
            }
            sb[s] = chg * 4U;
        }
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("T1_SUM frames="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" slots="); print_dec(sb[0]); prints(":"); print_dec(sb[1]);
        prints(":"); print_dec(sb[2]); prints(":"); print_dec(sb[3]);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(t1_rec);
        prints(" rec_dt="); print_dec(rec_dt);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
        t1_frames = cnt;
        t1_rw478 = rw478;
    }

    /* T2: 0478 = 0x00000001 + manual single-shot re-arm stage0_program_2d per frame */
    uint32_t t2_frames = 0U, t2_rw478 = 0U, t2_rec = t1_rec;
    if (t1_frames <= 1U && r32(SELE_CNT_PA) < 2U && t1_rec >= 2U) {
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        struct {
            uint32_t dt_us;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t rw478;
        } rec[8];
        uint32_t cnt = 0U, rw478 = 0U;
        uint32_t budget_start = r32(TIMER_READ_PA);

        for (uint32_t k = 0U; k < 8U; ++k) {
            if (r32(SELE_CNT_PA) >= 3U || (r32(TIMER_READ_PA) - budget_start) >= 700000U) {
                break;
            }
            uint32_t slot = k & 3U;
            uint32_t dst_pa = base_pa + slot_base_off + slot * slot_stride;
            w32(0xf3002000U, 0x0000f000U);
            stage0_program_2d(dst_pa, line_bytes, 0U, loop0, 2U);

            uint32_t f_arm = r32(TIMER_READ_PA);
            uint32_t f_busy = f_arm;
            uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
            if (p_run) f_busy = f_arm;
            int done = 0;
            while ((r32(TIMER_READ_PA) - budget_start) < 700000U) {
                if (r32(SELE_CNT_PA) >= 3U) {
                    break;
                }
                if (r32(0xf3000478U) != 0x00000001U) {
                    w32(0xf3000478U, 0x00000001U);
                    ++rw478;
                }
                uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
                uint32_t c_run = (st >> 31) & 1U;
                uint32_t irq = r32(0xf3002000U) & 0x00001000U;
                uint32_t now = r32(TIMER_READ_PA);
                if (!p_run && c_run) {
                    f_busy = now;
                }
                if ((p_run && !c_run) || irq != 0U) {
                    rec[cnt].dt_us = (now - f_arm) / 2U;
                    rec[cnt].xfer_us = (now - f_busy) / 2U;
                    rec[cnt].slot = slot;
                    rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                    rec[cnt].rw478 = rw478;
                    ++cnt;
                    done = 1;
                    break;
                }
                p_run = c_run;
            }
            if (!done) {
                break;
            }
        }

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        t2_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        for (uint32_t i = 0U; i < cnt; ++i) {
            prints("T2_F"); print_dec(i);
            prints(" dt_us="); print_dec(rec[i].dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" rw478="); print_dec(rec[i].rw478);
            prints("\n");
        }
        prints("T2_SUM frames="); print_dec(cnt);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(t2_rec);
        prints(" rec_dt="); print_dec(rec_dt);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
        t2_frames = cnt;
        t2_rw478 = rw478;
    }

    /* T3: Microsecond transition trace after F0 if BOTH T1 and T2 got <= 1 frame */
    if (t1_frames <= 1U && t2_frames <= 1U && r32(SELE_CNT_PA) < 3U && t2_rec >= 2U) {
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(base_pa + slot_base_off, line_bytes, 0U, loop0, 2U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        uint32_t t0 = r32(TIMER_READ_PA);
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        int f0_ok = 0;
        while ((r32(TIMER_READ_PA) - t0) < 240000U) {
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t irq = r32(0xf3002000U) & 0x00001000U;
            if ((p_run && !c_run) || irq != 0U) {
                f0_ok = 1;
                break;
            }
            p_run = c_run;
        }

        struct {
            uint32_t t_us;
            uint32_t mask;
            uint32_t sgc1;
            uint32_t sgc2;
            uint32_t mif410;
            uint32_t cam410;
            uint32_t r478;
            uint32_t aif3_st;
        } ev[32];
        uint32_t ev_cnt = 0U;
        if (f0_ok) {
            w32(0xf3002000U, 0x00001000U);
            stage0_program_2d(base_pa + slot_base_off + slot_stride, line_bytes, 0U, loop0, 2U);
            uint32_t tr_start = r32(TIMER_READ_PA);
            uint32_t prev[6] = {
                r32(0xfc0a1210U), r32(0xfc0a1310U), r32(0xf3120410U),
                r32(0xf3000410U), r32(0xf3000478U), r32(ISP0_AIF3_BASE + 0x04U),
            };
            ev[ev_cnt].t_us = 0U;
            ev[ev_cnt].mask = 0x3fU;
            ev[ev_cnt].sgc1 = prev[0];
            ev[ev_cnt].sgc2 = prev[1];
            ev[ev_cnt].mif410 = prev[2];
            ev[ev_cnt].cam410 = prev[3];
            ev[ev_cnt].r478 = prev[4];
            ev[ev_cnt].aif3_st = prev[5];
            ++ev_cnt;

            while ((r32(TIMER_READ_PA) - tr_start) < 240000U) {
                uint32_t cur[6] = {
                    r32(0xfc0a1210U), r32(0xfc0a1310U), r32(0xf3120410U),
                    r32(0xf3000410U), r32(0xf3000478U), r32(ISP0_AIF3_BASE + 0x04U),
                };
                uint32_t mask = 0U;
                for (uint32_t j = 0U; j < 6U; ++j) {
                    if (cur[j] != prev[j]) mask |= (1U << j);
                }
                if (cur[4] != 0x00000001U) {
                    w32(0xf3000478U, 0x00000001U);
                }
                if (mask != 0U) {
                    uint32_t now = r32(TIMER_READ_PA);
                    if (ev_cnt < 32U) {
                        ev[ev_cnt].t_us = (now - tr_start) / 2U;
                        ev[ev_cnt].mask = mask;
                        ev[ev_cnt].sgc1 = cur[0];
                        ev[ev_cnt].sgc2 = cur[1];
                        ev[ev_cnt].mif410 = cur[2];
                        ev[ev_cnt].cam410 = cur[3];
                        ev[ev_cnt].r478 = cur[4];
                        ev[ev_cnt].aif3_st = cur[5];
                        ++ev_cnt;
                    }
                    for (uint32_t j = 0U; j < 6U; ++j) prev[j] = cur[j];
                    prev[4] = 0x00000001U;
                }
            }
        }

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        prints("T3_TRACE f0_ok="); print_dec((uint32_t)f0_ok);
        prints(" ev_cnt="); print_dec(ev_cnt);
        prints("\n");
        for (uint32_t i = 0U; i < ev_cnt; ++i) {
            prints("T3_E"); print_dec(i);
            prints(" t_us="); print_dec(ev[i].t_us);
            prints(" m="); print_hex8(ev[i].mask);
            prints(" sgc1="); print_hex8(ev[i].sgc1);
            prints(" sgc2="); print_hex8(ev[i].sgc2);
            prints(" mif="); print_hex8(ev[i].mif410);
            prints(" cam="); print_hex8(ev[i].cam410);
            prints(" 478="); print_hex8(ev[i].r478);
            prints(" aif3="); print_hex8(ev[i].aif3_st);
            prints("\n");
        }
    }

    w32(0xf3000478U, orig_0478);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_R2_CONT_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" t1_frames="); print_dec(t1_frames);
    prints(" t2_frames="); print_dec(t2_frames);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints(" rw="); print_dec(t1_rw478); prints(":"); print_dec(t2_rw478);
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_lines(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1L DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    /* L1: Measure EXACT W0 line count with 0478=0x00000001, sele suppressed, oversized LOOP0=1200 */
    uint32_t exact_lines = 1134U;
    uint32_t l1_rec = 0U;
    {
        uint32_t dst_pa = base_pa + slot_base_off;
        stage0_fill_canary(slot_base_off, 256U, pat);
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(dst_pa, line_bytes, 0U, 1200U, 2U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        uint32_t max_off = 0U, mif_zero = 0U, rw478 = 0U;
        uint32_t t0 = r32(TIMER_READ_PA);
        while ((r32(TIMER_READ_PA) - t0) < 140000U) {
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
                ++rw478;
            }
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            if (cur >= dst_pa && (cur - dst_pa) <= (1202U * line_bytes)) {
                uint32_t off = cur - dst_pa;
                if (off > max_off) {
                    max_off = off;
                }
            }
            if ((r32(0xf3120410U) & 0x00010000U) == 0U && max_off > 4096U) {
                mif_zero = 1U;
            }
        }
        uint32_t mif410 = r32(0xf3120410U);
        uint32_t cam410 = r32(0xf3000410U);
        uint32_t aif3_st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t aif3_fifo = r32(ISP0_AIF3_BASE + 0x08U);

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        l1_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t exact_bytes = max_off + 128U;
        uint32_t lines = udiv64_32((uint64_t)exact_bytes, line_bytes);
        uint32_t rem = exact_bytes - lines * line_bytes;
        if (lines >= 1120U && lines <= 1200U) {
            exact_lines = lines;
        }
        prints("S1L_L1 max_off="); print_dec(max_off);
        prints(" exact_bytes="); print_dec(exact_bytes);
        prints(" lines="); print_dec(lines);
        prints(" rem="); print_dec(rem);
        prints(" mif_zero="); print_dec(mif_zero);
        prints(" mif410="); print_hex8(mif410);
        prints(" cam410="); print_hex8(cam410);
        prints(" aif3_st="); print_hex8(aif3_st);
        prints(" aif3_fifo="); print_hex8(aif3_fifo);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(l1_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* L2: Continuous 4-buffer REPEAT=3 at LOOP0 = exact_lines - 1 with 0478 = 0x00000001 */
    uint32_t l2_frames = 0U, l2_rec = l1_rec;
    if (r32(SELE_CNT_PA) < 2U && l1_rec >= 2U) {
        uint32_t loop0 = exact_lines - 1U;
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        dsb();
        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t ctl;
            uint32_t st;
            uint32_t cur;
            uint32_t mif410;
            uint32_t cam410;
            uint32_t rw478;
        } rec[16];
        uint32_t cnt = 0U, rw478 = 0U, mif_zero_cnt = 0U;
        uint32_t p_mif_busy = (r32(0xf3120410U) >> 16) & 1U;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;

        while ((r32(TIMER_READ_PA) - t_arm) < 700000U) {
            if (r32(SELE_CNT_PA) >= 3U) {
                break;
            }
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
                ++rw478;
            }
            uint32_t mif410 = r32(0xf3120410U);
            uint32_t c_mif_busy = (mif410 >> 16) & 1U;
            if (p_mif_busy && !c_mif_busy) {
                ++mif_zero_cnt;
            }
            p_mif_busy = c_mif_busy;

            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t irq = r32(0xf3002000U) & 0x00001000U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!p_run && c_run) {
                t_busy = now;
            }
            if ((p_run && !c_run) || irq != 0U) {
                uint32_t ctl = r32(ISP0_AIF3_BASE + 0x00U);
                uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                uint32_t cam410 = r32(0xf3000410U);
                w32(0xf3002000U, 0x00001000U);
                dsb();
                if (cnt < 16U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].ctl = ctl;
                    rec[cnt].st = st;
                    rec[cnt].cur = cur;
                    rec[cnt].mif410 = mif410;
                    rec[cnt].cam410 = cam410;
                    rec[cnt].rw478 = rw478;
                    ++cnt;
                }
                if (cnt >= 16U) {
                    break;
                }
            }
            p_run = c_run;
        }

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        l2_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("S1L_L2_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" ctl="); print_hex8(rec[i].ctl);
            prints(" st="); print_hex8(rec[i].st);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" mif="); print_hex8(rec[i].mif410);
            prints(" cam="); print_hex8(rec[i].cam410);
            prints(" rw="); print_dec(rec[i].rw478);
            prints("\n");
        }
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1L_L2_SUM lines="); print_dec(exact_lines);
        prints(" frames="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" mif_zero_cnt="); print_dec(mif_zero_cnt);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(l2_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
        l2_frames = cnt;
    }

    /* L3: Manual single-shot re-arm at LOOP0 = exact_lines - 1 if L2 got <= 1 frame */
    uint32_t l3_frames = 0U;
    if (l2_frames <= 1U && r32(SELE_CNT_PA) < 3U && l2_rec >= 2U) {
        uint32_t loop0 = exact_lines - 1U;
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        struct {
            uint32_t dt_us;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t rw478;
        } rec[8];
        uint32_t cnt = 0U, rw478 = 0U, mif_zero_cnt = 0U;
        uint32_t p_mif_busy = (r32(0xf3120410U) >> 16) & 1U;
        uint32_t budget_start = r32(TIMER_READ_PA);

        for (uint32_t k = 0U; k < 8U; ++k) {
            if (r32(SELE_CNT_PA) >= 3U || (r32(TIMER_READ_PA) - budget_start) >= 700000U) {
                break;
            }
            uint32_t slot = k & 3U;
            uint32_t dst_pa = base_pa + slot_base_off + slot * slot_stride;
            w32(0xf3002000U, 0x0000f000U);
            stage0_program_2d(dst_pa, line_bytes, 0U, loop0, 2U);

            uint32_t f_arm = r32(TIMER_READ_PA);
            uint32_t f_busy = f_arm;
            uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
            int done = 0;
            while ((r32(TIMER_READ_PA) - budget_start) < 700000U) {
                if (r32(SELE_CNT_PA) >= 3U) {
                    break;
                }
                if (r32(0xf3000478U) != 0x00000001U) {
                    w32(0xf3000478U, 0x00000001U);
                    ++rw478;
                }
                uint32_t c_mif_busy = (r32(0xf3120410U) >> 16) & 1U;
                if (p_mif_busy && !c_mif_busy) {
                    ++mif_zero_cnt;
                }
                p_mif_busy = c_mif_busy;

                uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
                uint32_t c_run = (st >> 31) & 1U;
                uint32_t irq = r32(0xf3002000U) & 0x00001000U;
                uint32_t now = r32(TIMER_READ_PA);
                if (!p_run && c_run) {
                    f_busy = now;
                }
                if ((p_run && !c_run) || irq != 0U) {
                    rec[cnt].dt_us = (now - f_arm) / 2U;
                    rec[cnt].xfer_us = (now - f_busy) / 2U;
                    rec[cnt].slot = slot;
                    rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                    rec[cnt].rw478 = rw478;
                    ++cnt;
                    done = 1;
                    break;
                }
                p_run = c_run;
            }
            if (!done) {
                break;
            }
        }

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        uint32_t l3_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        for (uint32_t i = 0U; i < cnt; ++i) {
            prints("S1L_L3_F"); print_dec(i);
            prints(" dt_us="); print_dec(rec[i].dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" rw="); print_dec(rec[i].rw478);
            prints("\n");
        }
        prints("S1L_L3_SUM lines="); print_dec(exact_lines);
        prints(" frames="); print_dec(cnt);
        prints(" mif_zero_cnt="); print_dec(mif_zero_cnt);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(l3_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
        l3_frames = cnt;
    }

    w32(0xf3000478U, orig_0478);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_LINES_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" exact_lines="); print_dec(exact_lines);
    prints(" l2_frames="); print_dec(l2_frames);
    prints(" l3_frames="); print_dec(l3_frames);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static void s1t_dump_top(const char *tag) {
    static const uint16_t offs[] = {
        0x0010U, 0x0014U, 0x0018U, 0x001cU, 0x0020U, 0x0024U, 0x0038U,
        0x0040U, 0x0044U, 0x0048U, 0x004cU, 0x0050U, 0x0054U,
    };
    prints(tag);
    for (uint32_t i = 0U; i < sizeof(offs) / sizeof(offs[0]); ++i) {
        prints(" ");
        print_hex8(offs[i]);
        prints("=");
        print_hex8(r32(0xf3000000U + offs[i]));
    }
    prints("\n");
}

/* Firmware 63d0c15e zero-seed images. Use tagged R/G/B high and low
 * levels to distinguish the two banks at the DMA observation point. */
static const uint32_t s1t_profiles[][8] = {
    /* 3300, 3304, 3308, 330c, 3310, 3320, 3324, 3328 */
    {0xf1, 0, 0, 0x40000, 0, 0, 0, 0},
    {0x1000f1, 0, 0, 32, 0, 32, 0, 0},
    {0x2000f1, 0x10000, 0x200010, 0x200010, 0x600060, 0, 0, 0},
    {0x3000f1, 0, 0x2580096, 0x3200170, 0x3200258, 16, 0, 0},
    {0x4000f1, 0, 0, 0, 0, 0, 0, 0},
    {0x5000f1, 2, 0, 0, 0x800000, 0, 0x200, 0x400000},
    {0x100f1, 0, 0x10000, 0, 0, 0, 0, 0},
    {0x1100f1, 0, 32, 0, 0, 32, 0, 0},
    {0x2000f1, 0, 0x200010, 0x200010, 0x600060, 0, 0, 0},
    {0x5100f1, 2, 0, 0, 0x800000, 0, 0x200, 0x40},
};
static const uint32_t s1t_extra[] = {0x3308, 0x330c, 0x3310, 0x3320, 0x3324, 0x3328};

/* Zero-seed write order from 63d0c15e. Caller checks that the bank starts clear. */
static void s1t_ordered(unsigned mode, const uint32_t *p, const uint32_t *inputs) {
    w32(0xf3000100U, 1U);
    w32(0xf3003300U, 0xf1U);
    w32(0xf3003304U, 0);
    for (unsigned k = 0; k < 3; ++k) {
        w32(0xf3003314U + 4U*k, inputs[k] & 0xfffU);
        w32(0xf3003314U + 4U*k, inputs[k]);
    }
    w32(0xf3003300U, p[0] & ~0x10000U);
    if (mode == 2 || mode == 8) w32(0xf3003304U, p[1]);
    else w32(0xf3003300U, p[0]);
    w32(0xf3003310U, p[4] & 0xffff0000U);
    if (mode < 4 || mode == 8) {
        w32(0xf300330cU, p[3] & 0xffffU);
        w32(0xf300330cU, p[3]);
    }
    if (mode == 2 || mode == 3 || mode == 4 || mode == 8) w32(0xf3003310U, p[4]);
    if (mode == 2 || mode == 3 || mode == 6 || mode == 7 || mode == 8) {
        w32(0xf3003308U, p[2] & 0xffffU);
        w32(0xf3003308U, p[2]);
    }
    if (mode == 1 || mode == 3 || mode == 7) w32(0xf3003320U, p[5]);
    if (mode == 5 || mode == 9) {
        w32(0xf3003324U, 0);
        w32(0xf3003328U, p[7]);
        w32(0xf3003324U, p[6]);
    }
    if (mode != 0 && mode != 2 && mode != 6 && mode != 8) w32(0xf3003304U, p[1]);
}

/* Timestamp initial preview activity without changing the ISP configuration. */
static int s1_preview_count(void) {
    uint32_t begin = r32(TIMER_READ_PA);
    if (r32(0xf3000000U) & 16U) return 4;
    while (r32(TIMER_READ_PA) - begin < 6000000U) {
        if (!(r32(0xf3000000U) & 16U)) {
            (void)sleep_us(500U);
            continue;
        }
        uint32_t gate = r32(TIMER_READ_PA), prior = gate, gap = 0;
        uint32_t armed = 0, start_id = 0;
        while (r32(TIMER_READ_PA) - gate < 300000U) {
            uint32_t now = r32(TIMER_READ_PA);
            if (now - prior > gap) gap = now - prior;
            prior = now;
            if (!armed && (r32(0xf3002400U) & 1U)) {
                armed = now;
                start_id = dfe_ifmt_read_frame_count();
            }
            if (armed && (r32(0xf3002404U) >> 31)) {
                uint32_t first = dfe_ifmt_read_frame_count();
                prints("S1T_FIRST "); print_dec(first); prints(" "); print_dec(start_id);
                prints(" "); print_dec(armed-gate); prints(" "); print_dec(now-armed);
                prints(" "); print_dec(gap); prints("\n");
                prints("S1T_GATE_TICK "); print_dec(gate); prints("\n");
                return 0;
            }
        }
        return 4;
    }
    return 4;
}

/* Command, IFMT mode, pattern geometry, levels, IIF probe, window displacement. */
enum pg_shape { PG_NATIVE, PG_BARS, PG_HALF, PG_ROWS, PG_GRID, PG_HOLDOUT };
enum pg_levels { PG_DEFAULT, PG_TAGGED, PG_RB, PG_GREEN, PG_GRAY, PG_RED, PG_BLUE, PG_WHITE };
struct pg_case {
    const char *name;
    unsigned mode, shape, levels, probe, displacement;
};
static const struct pg_case pg_cases[] = {
    {"s2-pg0", 0, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-pg1", 1, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-pg2", 2, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-pg3", 3, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-pg4", 4, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-pg5", 5, PG_NATIVE, PG_DEFAULT, 0, 0},
    {"s2-cg0", 2, PG_NATIVE, PG_RB, 0, 0},
    {"s2-cg1", 2, PG_NATIVE, PG_GREEN, 0, 0},
    {"s2-cg2", 2, PG_NATIVE, PG_GRAY, 0, 0},
    {"s2-cg3", 2, PG_NATIVE, PG_RED, 0, 0},
    {"s2-cg4", 2, PG_NATIVE, PG_BLUE, 0, 0},
    {"s2-cg5", 2, PG_NATIVE, PG_WHITE, 0, 0},
    {"s2-tag", 2, PG_NATIVE, PG_TAGGED, 0, 0},
    {"s2-tagx", 2, PG_NATIVE, PG_TAGGED, 0, 0x10000},
    {"s2-tagy", 2, PG_NATIVE, PG_TAGGED, 0, 4},
    {"s2-tagoff", 2, PG_NATIVE, PG_TAGGED, 17, 0},
    {"s2-bars", 2, PG_BARS, PG_DEFAULT, 0, 0},
    {"s2-barsx", 2, PG_BARS, PG_DEFAULT, 0, 0x10000},
    {"s2-barsy", 2, PG_BARS, PG_DEFAULT, 0, 4},
    {"s2-barsmid", 2, PG_BARS, PG_DEFAULT, 19, 0},
    {"s2-black", 2, PG_BARS, PG_DEFAULT, 21, 0},
    {"s2-white", 2, PG_BARS, PG_DEFAULT, 22, 0},
    {"s2-short", 2, PG_BARS, PG_DEFAULT, 23, 0},
    {"s2-barsoff", 2, PG_BARS, PG_DEFAULT, 17, 0},
    {"s2-half", 2, PG_HALF, PG_DEFAULT, 0, 0},
    {"s2-insert", 2, PG_HALF, PG_DEFAULT, 24, 0},
    {"s2-small", 2, PG_HALF, PG_DEFAULT, 25, 0},
    {"s2-rows", 2, PG_ROWS, PG_DEFAULT, 0, 0},
    {"s2-rowsy", 2, PG_ROWS, PG_DEFAULT, 0, 4},
    {"s2-grid", 2, PG_GRID, PG_DEFAULT, 0, 0},
    {"s2-grid2", 2, PG_GRID, PG_DEFAULT, 0, 2},
    {"s2-grid4", 2, PG_GRID, PG_DEFAULT, 0, 4},
    {"s2-grid8", 2, PG_GRID, PG_DEFAULT, 0, 8},
    {"s2-grid16", 2, PG_GRID, PG_DEFAULT, 0, 16},
    {"s2-check", 2, PG_HOLDOUT, PG_DEFAULT, 24, 0}
};
enum { PG_FIRST = 52, PG_COUNT = sizeof(pg_cases)/sizeof(pg_cases[0]) };

static int run_stage1_tpg(unsigned vector) {
    /* Six 3400..3414 coefficients, three 12-bit levels, phase mask. */
    static const uint16_t gain_cases[][10] = {
        {64,96,128,160,192,224, 1152,1152,1152,15},
        {128,128,128,128,128,128, 0,127,129,15},
        {128,128,128,128,128,128, 1,130,4095,15},
        {257,257,257,257,257,257, 255,256,257,15},
        {512,512,512,512,512,512, 0,2048,4095,15},
        {0,0,0,0,0,0, 0,129,4095,15},
        {128,128,128,128,128,128, 0x123,0x456,0x789,10},
        {255,255,255,255,255,255, 0,1,127,15},
        {511,511,511,511,511,511, 2050,2115,2116,15},
        {129,129,129,129,129,129, 127,128,129,15}
    };
    static const uint32_t probes[][3] = {
        {0, 0, 0}, {0x3010, 0x400, 0x200}, {0x3400, 0x100, 0x80},
        {0x01c0, 0x68b4, 0x7fbc}, {0x3000, 0, 0x40}, {0x3024, 0x3ff, 0x200},
        {0x01c0, 0x68b4, 0x68bc}, {0x01c0, 0x68b4, 0x69b4},
        {0x01c0, 0x68b4, 0x6ab4}, {0x01c0, 0x68b4, 0x6cb4},
        {0x01c0, 0x68b4, 0x78b4}, {0x3418, 0, 1},
        {0x3010, 0x400, 0},
        {0x046c, 0x01f801f5, 0x01f801f1},
        {0x0484, 0x000001f5, 0x000001f1},
        {0x046c, 0x01f801f5, 0x01f801f7},
        {0x046c, 0x01f801f5, 0x01f801ed},
        {0x0468, 0x00000001, 0x00000000},
        {0x046c, 0x01f801f5, 0x01f801f6},
        {0x046c, 0x01f801f5, 0x01f80101},
        {0x046c, 0x01f801f5, 0x01f80009},
        {0x046c, 0x01f801f5, 0x01f800fc},
        {0x046c, 0x01f801f5, 0x01f800fb},
        {0x046c, 0x01f801f5, 0x01f600fc},
        {0x046c, 0x01f801f5, 0x012c00fc},
        {0x046c, 0x01f801f5, 0x010100fc}
    };
    unsigned probe = vector >> 16;
    unsigned extra_edges = probe >> 8;
    probe &= 255U;
    if (extra_edges > 2U || (extra_edges && probe != 11U)) return 4;
    if (probe >= sizeof(probes)/sizeof(probes[0])) return 4;
    unsigned step = (vector >> 8) & 255U;
    const struct pg_case *ifmt_pg = 0;
    uint32_t pg_control = 0;
    if (step >= PG_FIRST && step < PG_FIRST + PG_COUNT) {
        ifmt_pg = &pg_cases[step-PG_FIRST];
        pg_control = 0xf1U | (ifmt_pg->mode << 20);
        step = 28U; /* CamHead unity gain */
    }
    static const uint32_t window_offsets[] = {0x430, 0x438, 0x440, 0x448, 0x458};
    unsigned iif_window = step == 50U || step == 51U;
    uint32_t iif_shift = step == 50U ? 0x10000U : 4U;
    if (ifmt_pg && ifmt_pg->displacement) {
        iif_window = 1;
        iif_shift = ifmt_pg->displacement;
    }
    unsigned live_vertical = step == 48U || step == 49U;
    unsigned live_shift = (step >= 40U && step <= 44U) || live_vertical;
    unsigned horizontal = step == 12U || (live_shift && !live_vertical);
    if (live_vertical) step = step == 48U ? 11U : 8U;
    else if (live_shift) step -= 33U;
    else if (horizontal) step = 8U;
    uint32_t displacement = horizontal ? 0x10000U : live_vertical ? (step == 11U ? 16U : 4U) : 2U;
    unsigned shift_window = step >= 7U && step <= 11U;
    uint32_t win = shift_window ? 0xf3000000U + window_offsets[step-7U] : 0;
    uint32_t win_start = 0x0001001cU;
    uint32_t win_end = step < 9U ? 0x01f80489U : step == 11U ? 0x01f50489U : 0x01f60489U;
    unsigned ordered = step == 3U;
    unsigned variant = live_shift ? 34U : step >= 3U ? step : 0;
    if (iif_window) {
        win = 0xf3120438U;
        win_end = 0x01f80489U;
        displacement = iif_shift;
        variant = 28U; /* Live path at unity gain. */
    }
    if (variant) step = 0;
    vector &= 255U;
    const uint16_t *gain = vector >= 26U && vector < 36U ? gain_cases[vector - 26U] : 0;
    static const uint16_t sweep_gain[10] = {129,255,257,511,256,256,0,0,0,15};
    static const uint16_t quarter_gain[10] = {64,64,64,64,256,256,0,0,0,15};
    if (variant == 22U && vector == 10U) gain = quarter_gain;
    /* Keep both TPG switches off during one-frame live gain measurements. */
    static const uint16_t live_gain[][10] = {
        {0,0,0,0,256,256}, {0,512,512,0,256,256},
        {512,0,0,512,256,256}, {256,256,256,256,0,0},
        {0,0,0,0,256,256}, {256,256,256,256,256,256}
    };
    static const uint16_t front_cases[][12] = {
        {0,0,0,0,1024,1024,1024,1024,0,1023,1023,1023},
        {17,34,51,68,1024,1024,1024,1024,0,1023,1023,1023},
        {0,0,0,0,512,768,1280,1536,0,1023,1023,1023},
        {65,98,131,164,512,768,1280,1536,0,1023,1023,1023},
        {0,0,0,0,1024,1024,1024,1024,64,1023,1023,1023},
        {0,0,0,0,1024,1024,1024,1024,0,0,0,0},
        {0,0,0,0,0,0,0,0,0,1023,1023,1023},
        {37,66,115,139,513,985,1201,1777,27,1023,1023,1023},
        {0,0,0,0,1024,1024,1024,1024,0,17,33,65},
        {0,0,0,0,0,0,0,0,127,1023,1023,1023},
        {640,700,730,800,1024,1024,1024,1024,128,1023,1023,1023},
        {0,0,0,0,0,0,0,0,300,17,33,65},
        {37,66,115,139,513,985,1201,1777,128,1023,1023,1023},
        {0,0,0,0,0,0,0,0,300,17,33,65},
        {700,701,702,703,513,985,1201,1777,0,1023,1023,1023}
    };
    unsigned live = vector == 9U && variant >= 23U && variant <= 47U;
    unsigned front = live && variant >= 45U ? variant - 33U :
                     live && variant > 28U ? variant - 28U : 0U;
    if (live) gain = live_gain[front ? 5U : variant-23U];
    if (front == 11U) gain = sweep_gain;
    if (front == 12U || front == 13U) gain = gain_cases[4];
    if (variant >= 15U && variant <= 21U && vector == 10U) gain = sweep_gain;
    static const uint32_t levels[][3] = {
        {0x08000000U, 0x04000000U, 0x02000000U},
        {0x0123089aU, 0x04560bcdU, 0x07890ef0U},
        {0x0edc0765U, 0x0ba90432U, 0x0876010fU},
        {0x00010fffU, 0x08000000U, 0x0fff0001U},
    };
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1T DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0100 = r32(0xf3000100U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);
    const uint32_t *profile = vector >= 9U && vector < 19U ? s1t_profiles[vector - 9U] : 0;
    uint32_t alternate[8];
    if (gain == sweep_gain || gain == quarter_gain) {
        for (unsigned k = 0; k < 8U; ++k) alternate[k] = profile[k];
        alternate[3] = (2048U << 16) | (variant == 21U ? 8U : 4U);
        alternate[4] = 2044U << 16;
        alternate[5] = 1U;
        profile = alternate;
    } else if ((variant == 13U || variant == 14U) && profile) {
        for (unsigned k = 0; k < 8U; ++k) alternate[k] = profile[k];
        switch (vector - 9U) {
        case 0: alternate[3] = 8U << 16; break;
        case 6: alternate[2] = 4U << 16; break;
        case 5: case 9: {
            unsigned axis = vector == 14U ? 16U : 0U;
            alternate[1] = variant == 13U ? 1U : 2U;
            alternate[4] = (variant == 13U ? 64U : 96U) << axis;
            alternate[6] = 256U;
            alternate[7] = (variant == 13U ? 32U : 16U) << axis;
            break;
        }
        case 1: case 7:
            alternate[4] = 0x600060U;
            if (variant == 14U) alternate[vector == 10U ? 3 : 2] |= 48U << 16;
            break;
        case 2: case 3:
            alternate[2] = (24U << 16) | 8U;
            alternate[3] = (48U << 16) | 12U;
            alternate[4] = (128U << 16) | 64U;
            if (vector == 12U) alternate[5] = 32U;
            break;
        }
        profile = alternate;
    }
    uint32_t coded[3] = {0U};
    if (variant) {
        for (unsigned k = 0; k < 3U; ++k) coded[k] = levels[1][k] & 0xffff0000U;
        if (vector == 12U) coded[1] |= 0x50U;
        if (gain == sweep_gain || gain == quarter_gain) {
            unsigned index = variant >= 21U ? 0U : variant - 15U;
            for (unsigned k = 0; k < 3U; ++k)
                coded[k] = 0x0fff0000U | ((index >> 1) * 2016U + (index & 1U));
        } else if (variant == 4U || ((variant == 13U || variant == 14U) && (vector == 14U || vector == 18U))) {
            for (unsigned k = 0; k < 3U; ++k) coded[k] = 0x0fff0000U;
        } else if (variant == 5U) {
            for (unsigned k = 0; k < 3U; ++k)
                coded[k] = (coded[k] & 0xffff0000U) | (17U + 64U*k);
        }
    } else if (gain) {
        for (unsigned k = 0; k < 3U; ++k) coded[k] = (uint32_t)gain[k+6] << 16;
    } else if (vector >= 19U) {
        /* Give each of the 72 input bits a unique nonzero seven-frame signature.
         * The odd multiplier permutes 7-bit codes without requiring division. */
        for (unsigned k = 0; k < 3U; ++k) {
            for (unsigned b = 0; b < 24U; ++b) {
                unsigned code = (1U + 24U * k + b) * 53U;
                unsigned shift = b < 12U ? b : b + 4U;
                coded[k] |= ((code >> (vector - 19U)) & 1U) << shift;
            }
        }
    }
    uint32_t saved_extra[6];
    if (profile) {
        for (unsigned k = 0; k < 6U; ++k)
            saved_extra[k] = r32(0xf3000000U + s1t_extra[k]);
    }
    uint32_t orig_3300 = r32(0xf3003300U);
    uint32_t orig_3304 = r32(0xf3003304U);
    uint32_t orig_3314 = r32(0xf3003314U);
    uint32_t orig_3318 = r32(0xf3003318U);
    uint32_t orig_331c = r32(0xf300331cU);

    /* P0: Baseline ISP0 0x0010..0x0054 & 0x3300..0x332c */
    s1t_dump_top("S1T_TOP_BASE");
    log_nonzero_range("S1T_TPG_BASE", 0xf3003300U, 0x2cU);

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    /* P1: Post-F0 live-input stall ISP0 0x0010..0x0054 diff */
    uint32_t p1_rec = 0U;
    if (vector) {
        uint32_t dt, xfer;
        p1_rec = s2a_measure_aif4(3U + extra_edges, 180000U, &dt, &xfer);
    } else {
        uint32_t dst_pa = base_pa + slot_base_off;
        stage0_fill_canary(slot_base_off, 256U, pat);
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(dst_pa, line_bytes, 0U, loop0, 2U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        uint32_t t0 = r32(TIMER_READ_PA);
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t f0_ok = 0U, rw478 = 0U, t_f0 = 0U;
        while ((r32(TIMER_READ_PA) - t0) < 320000U) {
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
                ++rw478;
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t irq = r32(0xf3002000U) & 0x00001000U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!f0_ok && ((p_run && !c_run) || irq != 0U)) {
                f0_ok = 1U;
                t_f0 = now;
            }
            p_run = c_run;
            if (f0_ok && (now - t_f0) >= 100000U) {
                break;
            }
        }
        s1t_dump_top("S1T_TOP_STALL");
        prints("S1T_P1 f0="); print_dec(f0_ok);
        prints(" rw478="); print_dec(rw478);
        prints(" mif410="); print_hex8(r32(0xf3120410U));
        prints(" cam410="); print_hex8(r32(0xf3000410U));
        prints("\n");

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        p1_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);
        prints("S1T_P1_REC aif4_rec="); print_dec(p1_rec);
        prints(" dt_us="); print_dec(rec_dt);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* P2: CamHead TPG data observed through ISP0_AIF3. */
    uint32_t p2_frames = 0U;
    uint32_t target = (probe >= 13U ? 0xf3120000U : 0xf3000000U) + probes[probe][0];
    /* Ifmt_Pg, FW 2.03 63d2422a. Skip reserved +4 and preserve unrelated bits. */
    const uint32_t pg = 0xfc0a3300U;
    uint32_t pg_fields[] = {0x10000, 0x40000, 0x1c001c, 0xfff0000, 0xfff0000, 0xfff0000};
    if (ifmt_pg && ifmt_pg->levels == PG_TAGGED) {
        pg_fields[3] = 0x01280123;
        pg_fields[4] = 0x045b0456;
        pg_fields[5] = 0x078e0789;
    }
    if (ifmt_pg && ifmt_pg->levels >= PG_RB) {
        static const uint16_t levels_by_color[][3] = {
            {4095,0,4095}, {0,4095,0}, {128,128,128},
            {4095,0,0}, {0,0,4095}, {4095,4095,4095}
        };
        for (unsigned k = 0; k < 3U; ++k)
            pg_fields[3+k] = levels_by_color[ifmt_pg->levels-PG_RB][k] * 0x10001U;
    }
    if (ifmt_pg && ifmt_pg->shape != PG_NATIVE) {
        static const uint32_t geometry[][3] = {
            [PG_BARS] = {0, 1024U << 16, 0x04000400},
            [PG_HALF] = {0, 512U << 16, 0x04000400},
            [PG_ROWS] = {256U << 16, 0, 0x01000100},
            [PG_GRID] = {16U << 16, 0, 0x00100010},
            [PG_HOLDOUT] = {0, 768U << 16, 0x04000400}
        };
        for (unsigned k = 0; k < 3U; ++k)
            pg_fields[k] = geometry[ifmt_pg->shape][k];
    }
    uint32_t pg_saved[6], pg_active = 0, pg_diff = 0, pg_end = 0, pg_restore = 0;
    int gain_ready = 1;
    if (ifmt_pg && r32(pg)) gain_ready = 0;
    if (win && (r32(win) != win_start || r32(win+4U) != win_end ||
                r32(0xf3000428U) != 0 || r32(0xf300042cU) != 0x01f80489U))
        gain_ready = 0;
    if (live && ((orig_0100 & 1U) || orig_3300 || (r32(0xf3000100U) & 1U) ||
                 r32(0xf3003300U))) gain_ready = 0;
    if (front) {
        for (unsigned k = 0; k < 12U; ++k)
            if (r32(0xf3003000U + k*4U) != front_cases[0][k]) gain_ready = 0;
    }
    if (ordered) {
        for (unsigned k = 0; k < 11U; ++k)
            if (r32(0xf3003300U + 4U*k)) gain_ready = 0;
    }
    if (gain) {
        for (unsigned k = 0; k < 6U; ++k)
            if (r32(0xf3003400U + 4U*k) != 256U) gain_ready = 0;
        if (r32(0xf3003418U) != 0 || r32(0xf30001c0U) != 0x68b4U) gain_ready = 0;
    }
    if (gain_ready && stop_ok && r32(SELE_CNT_PA) < 2U && p1_rec >= 2U &&
        (!probe || r32(target) == probes[probe][1])) {
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        const uint32_t *inputs = (variant || vector >= 19U) ? coded : levels[vector >= 4U ? 1U : vector];
        if (probe >= 13U) {
            volatile uint32_t *dest = (volatile uint32_t *)(regions[5].va + slot_base_off);
            for (uint32_t y = 0U; y <= loop0; ++y)
                for (uint32_t w = 1000U; w < 1008U; ++w)
                    dest[y * 1008U + w] = 0xd9000000U | (y << 8) | (w - 1000U);
            dsb();
            prints("IIF0_EDGE_PREFILL\n");
        }
        if (win) {
            w32(win+4U, win_end-displacement);
            w32(win, win_start-displacement);
        }
        if (probe) w32(target, probes[probe][2]);
        if (ifmt_pg) {
            for (unsigned k = 0; k < 6U; ++k) {
                uint32_t addr = pg + 8U + k*4U;
                uint32_t mask = k < 3U ? 0x1fff1fffU : 0x0fff0fffU;
                pg_saved[k] = r32(addr);
                w32(addr, (pg_saved[k] & ~mask) | pg_fields[k]);
            }
            dsb();
            w32(pg, pg_control);
            dsb();
        }
        uint32_t front_retry[12] = {0}, front_end[12] = {0};
        if (front) {
            for (unsigned k = 0; k < 12U; ++k)
                if (front_cases[front][k] != front_cases[0][k])
                    w32(0xf3003000U + k*4U, front_cases[front][k]);
        }
        uint32_t first_value = probe ? r32(target) : 0U;
        uint32_t retries = 0, window_retry = 0;
        if (!ordered && !live) {
            w32(0xf3003314U, inputs[0]);
            w32(0xf3003318U, inputs[1]);
            w32(0xf300331cU, inputs[2]);
        }
        uint32_t control = 0xf1U;
        if (gain) {
            control = 1U | ((uint32_t)gain[9] << 4);
            for (unsigned k = 0; k < 6U; ++k) w32(0xf3003400U + 4U*k, gain[k]);
        }
        if (vector >= 4U && vector <= 7U) control &= ~(1U << vector);
        if (vector == 8U) control = 0xa1U;
        if (ordered) {
            s1t_ordered(vector - 9U, profile, inputs);
        } else if (profile && !live) {
            control = profile[0];
            w32(0xf3003304U, profile[1]);
            for (unsigned k = 0; k < 6U; ++k)
                w32(0xf3000000U + s1t_extra[k], profile[2U + k]);
        }
        if (!ordered && !live) {
            w32(0xf3003300U, control);
            w32(0xf3000100U, 1U);
        }
        dsb();
        uint32_t readback[3] = {r32(0xf3003314U), r32(0xf3003318U), r32(0xf300331cU)};
        uint32_t ctrl = r32(0xf3003300U);

        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t cam410;
            uint32_t mif410;
            uint32_t rw478;
        } rec[12];
        uint32_t cnt = 0U, rw478 = 0U, rw100 = 0U;
        uint32_t active[11] = {0U};
        uint32_t windows[14] = {0U}; /* 0428..045c, including zero endpoints */
        uint32_t iif_start = 0U, iif_end = 0U;
        uint32_t iif_probe_active = 0U;
        uint32_t step_before = 0, step_after = 0, step_regs[4] = {0};
        uint32_t processing[21] = {0};
        uint32_t frame_size = 0, frame_index = 0;
        uint32_t gain_retry[6] = {0}, gain_end[6] = {0};
        int sampled = 0;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;
        uint32_t last_probe_write = t_arm, busy_on_retry = 0;

        while ((r32(TIMER_READ_PA) - t_arm) < 500000U) {
            if (r32(SELE_CNT_PA) >= 3U) {
                break;
            }
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
                ++rw478;
            }
            if (!live && (r32(0xf3000100U) & 1U) == 0U) {
                w32(0xf3000100U, 1U);
                ++rw100;
            }
            if (probe && !sampled && retries < 2U && first_value == probes[probe][2]) {
                uint32_t current = r32(target);
                if (current == probes[probe][1] || (target == 0xf30001c0U && current == 0x6fbcU)) {
                    busy_on_retry |= r32(ISP0_AIF3_BASE + 0x04U) >> 31;
                    w32(target, probes[probe][2]);
                    last_probe_write = r32(TIMER_READ_PA);
                    ++retries;
                }
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t irq = r32(0xf3002000U) & 0x00001000U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!p_run && c_run) {
                t_busy = now;
            }
            if (win && !sampled && !c_run && !window_retry &&
                ((live_shift || iif_window) ? rw478 : rw100) &&
                r32(win) == win_start && r32(win+4U) == win_end) {
                w32(win+4U, win_end-displacement);
                w32(win, win_start-displacement);
                ++window_retry;
            }
            if (gain && !sampled && !c_run) {
                if (front) {
                    for (unsigned k = 0; k < 12U; ++k) {
                        if (front_cases[front][k] != front_cases[0][k] && front_retry[k] < 2U &&
                            r32(0xf3003000U + k*4U) == front_cases[0][k]) {
                            w32(0xf3003000U + k*4U, front_cases[front][k]);
                            ++front_retry[k];
                        }
                    }
                }
                for (unsigned k = 0; k < 6U; ++k) {
                    if (gain_retry[k] < 2U && gain[k] != 256U && r32(0xf3003400U + 4U*k) == 256U) {
                        w32(0xf3003400U + 4U*k, gain[k]);
                        ++gain_retry[k];
                    }
                }
            }
            if ((profile || gain) && c_run && !sampled) {
                for (unsigned k = 0; k < 11U; ++k)
                    active[k] = r32(0xf3003300U + k * 4U);
                for (unsigned k = 0; k < 14U; ++k)
                    windows[k] = r32(0xf3000428U + k * 4U);
                if (iif_window) {
                    iif_start = r32(win);
                    iif_end = r32(win+4U);
                }
                if (probe >= 13U) iif_probe_active = r32(target);
                if (ifmt_pg) {
                    pg_active = r32(pg);
                    for (unsigned k = 0; k < 6U; ++k)
                        pg_diff |= r32(pg + 8U + k*4U) ^ pg_fields[k];
                }
                processing[0] = r32(0xf3000100U);
                processing[1] = r32(0xf30001c0U);
                for (unsigned k = 0; k < 12U; ++k)
                    processing[2+k] = r32(0xf3003000U + k * 4U);
                for (unsigned k = 0; k < 7U; ++k)
                    processing[14+k] = r32(0xf3003400U + k * 4U);
                if (probe == 11U) {
                    frame_size = r32(0xf3000420U);
                    frame_index = dfe_ifmt_read_frame_count();
                }
                sampled = 1;
            }
            if (step && sampled && c_run && !irq && !step_before) {
                uint32_t dst = base_pa + slot_base_off;
                uint32_t off = r32(ISP0_AIF3_BASE + 0x10U) - dst;
                if (off >= 561U * line_bytes && off < 1100U * line_bytes) {
                    step_before = off;
                    if (step == 1U) {
                        for (unsigned k = 0; k < 3U; ++k)
                            w32(0xf3003314U + 4U*k, levels[2][k]);
                    } else {
                        w32(0xf3003300U, control & ~0x50U);
                    }
                    dsb();
                    step_after = r32(ISP0_AIF3_BASE + 0x10U) - dst;
                    step_regs[0] = r32(0xf3003300U);
                    for (unsigned k = 0; k < 3U; ++k)
                        step_regs[1+k] = r32(0xf3003314U + 4U*k);
                }
            }
            if ((p_run && !c_run) || irq != 0U) {
                uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
                uint32_t cam410 = r32(0xf3000410U);
                uint32_t mif410 = r32(0xf3120410U);
                w32(0xf3002000U, 0x00001000U);
                dsb();
                if (cnt < 12U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].cur = cur;
                    rec[cnt].cam410 = cam410;
                    rec[cnt].mif410 = mif410;
                    rec[cnt].rw478 = rw478;
                    ++cnt;
                }
                if (vector || cnt >= 12U) {
                    break;
                }
            }
            p_run = c_run;
        }
        if (!vector) s1t_dump_top("S1T_TOP_TPG");
        uint32_t observed_start = win ? r32(win) : 0;
        uint32_t observed_end = win ? r32(win+4U) : 0;
        if (win) {
            w32(win, win_start);
            w32(win+4U, win_end);
        }
        uint32_t end_value = probe ? r32(target) : 0;
        if (ifmt_pg) {
            pg_end = r32(pg);
            w32(pg, 0);
            dsb();
            for (unsigned k = 0; k < 6U; ++k)
                w32(pg + 8U + k*4U, pg_saved[k]);
            dsb();
            pg_restore = r32(pg);
            for (unsigned k = 0; k < 6U; ++k)
                pg_restore |= r32(pg + 8U + k*4U) ^ pg_saved[k];
        }
        if (probe) w32(target, probes[probe][1]);
        if (front) {
            for (unsigned k = 0; k < 12U; ++k) {
                front_end[k] = r32(0xf3003000U + k*4U);
                if (front_cases[front][k] != front_cases[0][k])
                    w32(0xf3003000U + k*4U, front_cases[0][k]);
            }
        }
        if (gain) {
            for (unsigned k = 0; k < 6U; ++k) {
                gain_end[k] = r32(0xf3003400U + 4U*k);
                w32(0xf3003400U + 4U*k, 256U);
            }
        }

        if (profile) {
            w32(0xf3003300U, 0U);
            for (unsigned k = 0; k < 6U; ++k)
                w32(0xf3000000U + s1t_extra[k], saved_extra[k]);
        }
        w32(0xf3003300U, orig_3300);
        w32(0xf3003304U, orig_3304);
        w32(0xf3003314U, orig_3314);
        w32(0xf3003318U, orig_3318);
        w32(0xf300331cU, orig_331c);
        if (!(orig_0100 & 1U)) {
            w32(0xf3000104U, 1U);
        }
        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        uint32_t p2_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        if (ifmt_pg) {
            prints("IFMT_PG "); print_hex8(pg_control); prints(" "); print_hex8(pg_active);
            prints(" "); print_hex8(pg_end); prints(" "); print_hex8(pg_restore); prints("\n");
            prints("IFMT_FIELDS "); print_hex8(pg_diff);
            for (unsigned k = 0; k < 6U; ++k) {
                prints(" "); print_hex8(pg_fields[k]);
            }
            prints("\n");
            if (pg_restore || pg_diff || pg_active != pg_control || pg_end != pg_control)
                stop_ok = 0;
        }
        if (iif_window && sampled) {
            prints("IIF0_IN_TRANSFER "); print_hex8(iif_start); prints(" ");
            print_hex8(iif_end); prints("\n");
        }
        if (win) {
            prints("S1T_SHIFT "); print_hex8(win);
            prints(" "); print_hex8(observed_start); prints(" "); print_hex8(observed_end);
            prints(" "); print_hex8(r32(win)); prints(" "); print_hex8(r32(win+4U)); prints("\n");
        }
        if (probe) {
            if (probe >= 13U && sampled) {
                prints("IIF0_PROBE "); print_hex8(target); prints(" ");
                print_hex8(iif_probe_active); prints("\n");
            }
            if (probe == 11U) {
                prints("S1T_GEOMETRY "); print_dec(p1_rec); prints(" "); print_hex8(frame_size); prints("\n");
                prints("S1T_CURRENT "); print_dec(frame_index); prints("\n");
                prints("S1T_BUSY_TICK "); print_dec(t_busy); prints("\n");
                prints("S1T_LEAD "); print_dec(t_busy - last_probe_write);
                prints(" "); print_dec(busy_on_retry); prints("\n");
            }
            prints("S1T_PROBE "); print_hex8(probes[probe][0]);
            prints(" "); print_hex8(probes[probe][1]);
            prints(" "); print_hex8(probes[probe][2]);
            prints(" "); print_hex8(end_value);
            prints(" "); print_hex8(r32(target)); prints("\n");
            prints("S1T_IMMEDIATE "); print_hex8(first_value);
            prints(" retries="); print_dec(retries); prints("\n");
        }
        if (front) {
            prints("S1T_FRONT");
            for (unsigned k = 0; k < 12U; ++k) {
                prints(" "); print_dec(front_end[k]); prints("/");
                print_dec(r32(0xf3003000U + k*4U));
            }
            prints("\n");
        }
        if (gain) {
            prints("S1T_GAIN");
            for (unsigned k = 0; k < 6U; ++k) {
                prints(" "); print_dec(gain[k]); prints("/"); print_dec(processing[14+k]);
                prints("/"); print_dec(gain_end[k]); prints("/"); print_dec(r32(0xf3003400U + 4U*k));
            }
            prints(" flags="); print_hex8(processing[1]); prints("/"); print_hex8(processing[20]);
            prints("\n");
        }
        if (profile) {
            if (sampled) {
                prints("S1T_ACTIVE");
                for (unsigned k = 0; k < 11U; ++k) {
                    prints(" "); print_hex8(active[k]);
                }
                prints("\n");
                prints("S1T_WINDOWS");
                for (unsigned k = 0; k < 14U; ++k) {
                    prints(" "); print_hex8(windows[k]);
                }
                prints("\n");
                prints("S1T_PROCESS");
                for (unsigned k = 0; k < 21U; ++k) {
                    prints(" "); print_hex8(processing[k]);
                }
                prints("\n");
                if (step) {
                    prints("S1T_STEP "); print_dec(step_before);
                    prints(" "); print_dec(step_after);
                    for (unsigned k = 0; k < 4U; ++k) {
                        prints(" "); print_hex8(step_regs[k]);
                    }
                    prints("\n");
                }
            }
            prints("S1T_PROFILE ctrl="); print_hex8(ctrl);
            prints(" levels=");
            for (unsigned k = 0; k < 3U; ++k) print_hex8(readback[k]);
            prints("\n");
        } else if (vector && stop_ok && cnt) {
            const volatile uint32_t *src = (const volatile uint32_t *)(regions[5].va + slot_base_off);
            uint32_t tile[2] = {src[0], src[1008]};
            uint32_t mismatch = 0U, bad_pixels = 0U;
            for (uint32_t y = 0; y < 1122U; ++y) {
                for (uint32_t x = 0; x < 1008U; ++x) {
                    uint32_t word = src[y * 1008U + x];
                    mismatch += word != tile[y & 1U];
                    for (uint32_t lane = 0; lane < 2U; ++lane) {
                        uint32_t phase = 2U * (x & 1U) + lane;
                        uint32_t level = (inputs[(y & 1U) + lane] >> 16) & 0xfffU;
                        uint32_t expected = (control & (0x80U >> phase)) ? level << 2 : 0U;
                        bad_pixels += ((word >> (16U * lane)) & 0xffffU) != expected;
                    }
                }
            }
            prints("S1T_TILE vector="); print_dec(vector);
            prints(" ctrl="); print_hex8(ctrl);
            prints(" readback=");
            for (uint32_t k = 0; k < 3U; ++k) {
                if (k) prints(",");
                print_hex8(readback[k]);
            }
            prints(" even="); print_hex8(tile[0]); prints(" odd="); print_hex8(tile[1]);
            prints(" mismatch_words="); print_dec(mismatch);
            prints(" bad_pixels="); print_dec(bad_pixels); prints("\n");
        }
        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("S1T_P2_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" cam="); print_hex8(rec[i].cam410);
            prints(" mif="); print_hex8(rec[i].mif410);
            prints(" rw="); print_dec(rec[i].rw478);
            prints("\n");
        }
        const volatile uint32_t *w = (const volatile uint32_t *)(regions[5].va + slot_base_off);
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1T_P2_SUM frames="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" rw478="); print_dec(rw478);
        prints(" rw100="); print_dec(rw100);
        prints(" w0="); print_hex8(w[0]); prints(":"); print_hex8(w[1]);
        prints(" aif4_rec="); print_dec(p2_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
        p2_frames = cnt;
        /* AIF3 reports the last 256-byte block at the end of this geometry. */
        uint32_t last_block = (line_bytes * (loop0 + 1U) - 1U) & ~255U;
        if (vector && (!cnt || rec[0].slot != 0U || p2_rec < 2U ||
                       rec[0].cur != base_pa + slot_base_off + last_block)) p2_frames = 0U;
    }

    w32(0xf3003300U, orig_3300);
    w32(0xf3003304U, orig_3304);
    w32(0xf3003314U, orig_3314);
    w32(0xf3003318U, orig_3318);
    w32(0xf300331cU, orig_331c);
    if (!(orig_0100 & 1U)) {
        w32(0xf3000104U, 1U);
    }
    w32(0xf3000478U, orig_0478);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_TPG_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" p2_frames="); print_dec(p2_frames);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    if (vector && (!stop_ok || !p2_frames)) return 4;
    if (profile && !stage1_stream_slot(slot_base_off, line_bytes * (loop0 + 1U))) return 4;
    return stop_ok ? 0 : 4;
}

struct s1tc_saved_regs {
    uint32_t reg_0000;
    uint32_t reg_0008;
    uint32_t reg_0100;
    uint32_t reg_0408;
    uint32_t reg_040c;
    uint32_t reg_0478;
    uint32_t reg_524;
    uint32_t reg_3300;
    uint32_t reg_3304;
    uint32_t reg_3314;
    uint32_t reg_3318;
    uint32_t reg_331c;
};

static void s1tc_dump_sync(const char *tag) {
    static const uint32_t addrs[] = {
        0xf3000038U, 0xf3000400U, 0xf3000408U, 0xf300040cU, 0xf3000410U,
        0xf3120038U, 0xf3120200U, 0xf3120208U, 0xf312020cU, 0xf3120210U,
        0xf3120300U, 0xf3120310U, 0xf3120400U, 0xf3120410U,
    };
    prints(tag);
    for (uint32_t i = 0U; i < sizeof(addrs) / sizeof(addrs[0]); ++i) {
        prints(" ");
        print_hex8(addrs[i]);
        prints("=");
        print_hex8(r32(addrs[i]));
    }
    prints("\n");
}

static void s1tc_start(uint32_t value, int cam_first) {
    if (cam_first) w32(0xf3000410U, value);
    w32(0xf3120410U, value);
    w32(0xf3120310U, value);
    if (!cam_first) w32(0xf3000410U, value);
    dsb();
}

static uint32_t s1tc_run_phase(const char *tag, int use_tpg, int trig_mode, int cam_first,
                               uint32_t base_pa, uint32_t slot_base_off, uint32_t slot_stride,
                               const struct s1tc_saved_regs *orig, int *io_stop_ok,
                               uint32_t *out_aif4_rec) {
    /* trig_mode: 0 = one 0x101 write per register (310/410/cam410),
     *            1 = single-shot 1 at start + per-frame kick on p_run && !c_run */
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;
    const uint32_t pat = 0xdeadbeefU;
    const uint32_t trig_val = (trig_mode == 0) ? 0x00000101U : 0x00000001U;

    for (uint32_t s = 0U; s < 4U; ++s) {
        stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
    }

    w32(SELE_SUPPRESS_PA, orig->reg_524 | 0x00020000U);
    if (use_tpg) {
        w32(0xf3003314U, 0x08000000U);
        w32(0xf3003318U, 0x04000000U);
        w32(0xf300331cU, 0x02000000U);
        w32(0xf3003300U, 0x000000f1U);
        w32(0xf3000100U, 1U);
    } else {
        w32(0xf3003300U, orig->reg_3300);
        if (!(orig->reg_0100 & 1U)) {
            w32(0xf3000104U, 1U);
        }
    }
    w32(0xf300040cU, orig->reg_040c);
    w32(0xf3000408U, orig->reg_0408);
    dsb();

    s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                          base_pa + slot_base_off + 1U * slot_stride,
                          base_pa + slot_base_off + 2U * slot_stride,
                          base_pa + slot_base_off + 3U * slot_stride,
                          line_bytes, loop0);
    w32(0xf3000478U, 0x00000001U);
    s1tc_start(trig_val, cam_first);

    struct {
        uint32_t done_ticks;
        uint32_t xfer_us;
        uint32_t slot;
        uint32_t cur;
        uint32_t s310;
        uint32_t s410;
        uint32_t cam410;
        uint32_t rw478;
    } rec[10];
    uint32_t cnt = 0U, rw478 = 0U, rw100 = 0U;
    /* Stock MIF 637768cc and CamHead 63d0bfc8 issue one command each.
     * A low bit 8 on status readback does not establish a need to retrigger. */
    uint32_t start310 = r32(0xf3120310U);
    uint32_t start410 = r32(0xf3120410U);
    uint32_t start_cam = r32(0xf3000410U);
    uint32_t kicks = 0U, irq_cnt = 0U;
    uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
    uint32_t t_arm = r32(TIMER_READ_PA);
    uint32_t t_busy = t_arm;

    while ((r32(TIMER_READ_PA) - t_arm) < 700000U) { /* 350 ms @ 2 MHz */
        if (r32(SELE_CNT_PA) >= 3U) {
            break;
        }
        if (r32(0xf3000478U) != 0x00000001U) {
            w32(0xf3000478U, 0x00000001U);
            ++rw478;
        }
        if (use_tpg && (r32(0xf3000100U) & 1U) == 0U) {
            w32(0xf3000100U, 1U);
            ++rw100;
        }
        if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
            w32(0xf3002000U, 0x00001000U);
            dsb();
            ++irq_cnt;
        }
        uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t c_run = (st >> 31) & 1U;
        uint32_t now = r32(TIMER_READ_PA);
        if (!p_run && c_run) {
            t_busy = now;
        }
        if (p_run && !c_run) {
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            uint32_t s310 = r32(0xf3120310U);
            uint32_t s410 = r32(0xf3120410U);
            uint32_t cam410 = r32(0xf3000410U);
            if (cnt < 10U) {
                rec[cnt].done_ticks = now;
                rec[cnt].xfer_us = (now - t_busy) / 2U;
                rec[cnt].slot = (st >> 8) & 3U;
                rec[cnt].cur = cur;
                rec[cnt].s310 = s310;
                rec[cnt].s410 = s410;
                rec[cnt].cam410 = cam410;
                rec[cnt].rw478 = rw478;
                ++cnt;
            }
            if (cnt >= 10U) {
                break;
            }
            if (trig_mode == 1) {
                s1tc_start(0x00000001U, cam_first);
                ++kicks;
            }
        }
        p_run = c_run;
    }

    prints(tag); prints("_PRE_STOP aif3_ctl="); print_hex8(r32(ISP0_AIF3_BASE + 0x00U));
    prints(" aif3_st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
    prints(" aif3_fifo="); print_hex8(r32(ISP0_AIF3_BASE + 0x08U));
    prints(" aif3_cur="); print_hex8(r32(ISP0_AIF3_BASE + 0x10U));
    prints(" s310="); print_hex8(r32(0xf3120310U));
    prints(" s410="); print_hex8(r32(0xf3120410U));
    prints(" cam410="); print_hex8(r32(0xf3000410U));
    prints("\n");

    /* Clear paired triggers before restoring the route */
    w32(0xf3000410U, 0U);
    w32(0xf3120310U, 0U);
    w32(0xf3120410U, 0U);
    w32(0xf3003300U, orig->reg_3300);
    w32(0xf3003304U, orig->reg_3304);
    w32(0xf3003314U, orig->reg_3314);
    w32(0xf3003318U, orig->reg_3318);
    w32(0xf300331cU, orig->reg_331c);
    if (!(orig->reg_0100 & 1U)) {
        w32(0xf3000104U, 1U);
    }
    w32(0xf3000478U, orig->reg_0478);
    dsb();
    *io_stop_ok = stage0_stop_aif3() && *io_stop_ok;
    w32(SELE_SUPPRESS_PA, orig->reg_524);
    dsb();
    (void)sleep_us(200000U);
    uint32_t rec_dt = 0U, rec_xfer = 0U;
    uint32_t aif4_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);
    *out_aif4_rec = aif4_rec;

    uint32_t sum_dt = 0U;
    for (uint32_t i = 0U; i < cnt; ++i) {
        uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                   : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
        if (i > 0U) sum_dt += dt_us;
        prints(tag); prints("_F"); print_dec(i);
        prints(" dt_us="); print_dec(dt_us);
        prints(" xfer_us="); print_dec(rec[i].xfer_us);
        prints(" slot="); print_dec(rec[i].slot);
        prints(" cur="); print_hex8(rec[i].cur);
        prints(" s310="); print_hex8(rec[i].s310);
        prints(" s410="); print_hex8(rec[i].s410);
        prints(" cam410="); print_hex8(rec[i].cam410);
        prints(" rw="); print_dec(rec[i].rw478);
        prints("\n");
    }
    uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
    uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
    uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
    prints(tag); prints("_SUM frames="); print_dec(cnt);
    prints(" avg_dt_us="); print_dec(avg_dt);
    prints(" fps_x100="); print_dec(fps_x100);
    prints(" irqs="); print_dec(irq_cnt);
    prints(" rw478="); print_dec(rw478);
    prints(" rw100="); print_dec(rw100);
    prints(" start310_410_cam="); print_hex8(start310); prints(":"); print_hex8(start410);
    prints(":"); print_hex8(start_cam);
    prints(" kicks="); print_dec(kicks);
    prints(" aif4_rec="); print_dec(aif4_rec);
    prints(" rec_dt="); print_dec(rec_dt);
    prints(" sele="); print_dec(r32(SELE_CNT_PA));
    prints(" slots_w0=");
    for (uint32_t s = 0U; s < 4U; ++s) {
        const volatile uint32_t *sw = (const volatile uint32_t *)(regions[5].va + slot_base_off + s * slot_stride);
        if (s) prints(",");
        print_hex8(sw[0]); prints(":"); print_hex8(sw[1]);
    }
    prints("\n");
    return cnt;
}

static int run_stage1_tpg_cont(int cam_first) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1TC DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    struct s1tc_saved_regs orig;
    orig.reg_0000 = r32(0xf3000000U);
    orig.reg_0008 = r32(0xf3000008U);
    orig.reg_0100 = r32(0xf3000100U);
    orig.reg_0408 = r32(0xf3000408U);
    orig.reg_040c = r32(0xf300040cU);
    orig.reg_0478 = r32(0xf3000478U);
    orig.reg_524 = r32(SELE_SUPPRESS_PA);
    orig.reg_3300 = r32(0xf3003300U);
    orig.reg_3304 = r32(0xf3003304U);
    orig.reg_3314 = r32(0xf3003314U);
    orig.reg_3318 = r32(0xf3003318U);
    orig.reg_331c = r32(0xf300331cU);

    s1tc_dump_sync("S1TC_P0_BASE");

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    uint32_t p1_frames = 0U, p2_frames = 0U, p3_frames = 0U;
    uint32_t p1_rec = 0U, p2_rec = 0U, p3_rec = 0U;

    /* P1: Stage 1 TPG + 0xf3120310 / 0xf3120410 / 0xf3000410 = 0x101 */
    if (stop_ok && r32(SELE_CNT_PA) < 3U) {
        p1_frames = s1tc_run_phase("S1TC_P1_TPG_3X101", 1, 0, cam_first, base_pa, slot_base_off, slot_stride,
                                   &orig, &stop_ok, &p1_rec);
    }
    /* P2: Live Bayer (TPG OFF) + 0xf3120310 / 0xf3120410 / 0xf3000410 = 0x101 */
    if (stop_ok && p1_rec >= 2U && r32(SELE_CNT_PA) < 3U) {
        p2_frames = s1tc_run_phase("S1TC_P2_LIVE_3X101", 0, 0, cam_first, base_pa, slot_base_off, slot_stride,
                                   &orig, &stop_ok, &p2_rec);
    }
    /* P3: Live Bayer (TPG OFF) + single-shot 1 kick on every AIF3 EOF */
    if (stop_ok && p2_rec >= 2U && p2_frames < 3U && r32(SELE_CNT_PA) < 3U) {
        p3_frames = s1tc_run_phase("S1TC_P3_LIVE_3XKICK", 0, 1, cam_first, base_pa, slot_base_off, slot_stride,
                                   &orig, &stop_ok, &p3_rec);
    }

    w32(0xf3003300U, orig.reg_3300);
    w32(0xf3003304U, orig.reg_3304);
    w32(0xf3003314U, orig.reg_3314);
    w32(0xf3003318U, orig.reg_3318);
    w32(0xf300331cU, orig.reg_331c);
    if (!(orig.reg_0100 & 1U)) {
        w32(0xf3000104U, 1U);
    }
    w32(0xf3000408U, orig.reg_0408);
    w32(0xf300040cU, orig.reg_040c);
    /* Do not replay a sampled 0410 status word as a start command. */
    w32(0xf3000478U, orig.reg_0478);
    w32(SELE_SUPPRESS_PA, orig.reg_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig.reg_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig.reg_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_TPG_CONT_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" p1="); print_dec(p1_frames); prints("("); print_dec(p1_rec); prints(")");
    prints(" p2="); print_dec(p2_frames); prints("("); print_dec(p2_rec); prints(")");
    prints(" p3="); print_dec(p3_frames); prints("("); print_dec(p3_rec); prints(")");
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

struct s1d_range {
    uint32_t base;
    uint32_t words;
};

struct s1d_ev {
    uint32_t t_us;
    uint32_t addr;
    uint32_t old_val;
    uint32_t new_val;
};

static const struct s1d_range s1d_ranges[] = {
    { 0xf3000000U, 320U },
    { 0xf3000800U, 512U },
    { 0xf3002000U, 320U },
    { 0xf3120000U, 320U },
    { 0xf3122000U, 128U },
    { 0xf3123000U, 128U },
    { 0xfc0a0000U, 384U },
    { 0xfc0a1100U, 256U },
    { 0xfc0a7000U, 64U },
};

static const uint32_t s1d_watch_addrs[] = {
    0xf3002404U, 0xf3000410U, 0xf3000478U, 0xf3000910U, 0xf3000c10U,
    0xf3000e10U, 0xf3120310U, 0xf3120410U, 0xf3000038U, 0xfc0a1310U,
    0xf312047cU, 0xf3120064U, 0xf3000068U, 0xf3000810U, 0xf3002384U,
};

static uint32_t s1d_base[2560];
static uint32_t s1d_stall[2560];

static uint32_t s1d_trace_watch(uint32_t duration_us, int keep_0478,
                                struct s1d_ev *evs, uint32_t max_evs,
                                uint32_t *out_rw478) {
    enum { watch_count = sizeof(s1d_watch_addrs) / sizeof(s1d_watch_addrs[0]) };
    uint32_t prev[watch_count];
    for (uint32_t i = 0U; i < watch_count; ++i) {
        prev[i] = r32(s1d_watch_addrs[i]);
    }
    uint32_t cnt = 0U, rw478 = 0U;
    uint32_t t0 = r32(TIMER_READ_PA);
    while ((r32(TIMER_READ_PA) - t0) < (duration_us * 2U)) {
        if (keep_0478) {
            if (r32(0x043d6c7cU) >= 4U) break;
            if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
                w32(0xf3002000U, 0x00001000U);
                dsb();
            }
        }
        uint32_t t_us = (r32(TIMER_READ_PA) - t0) / 2U;
        for (uint32_t i = 0U; i < watch_count; ++i) {
            uint32_t cur = r32(s1d_watch_addrs[i]);
            if (cur != prev[i]) {
                if (cnt < max_evs) {
                    evs[cnt].t_us = t_us;
                    evs[cnt].addr = s1d_watch_addrs[i];
                    evs[cnt].old_val = prev[i];
                    evs[cnt].new_val = cur;
                    ++cnt;
                }
                prev[i] = cur;
            }
            /* Preserve the observed route transition before reasserting W0. */
            if (keep_0478 && s1d_watch_addrs[i] == 0xf3000478U && cur != 1U) {
                w32(0xf3000478U, 1U);
                ++rw478;
                prev[i] = 1U;
            }
        }
    }
    if (out_rw478) {
        *out_rw478 = rw478;
    }
    return cnt;
}

static void s1d_print_evs(const char *tag, const struct s1d_ev *evs, uint32_t cnt) {
    for (uint32_t i = 0U; i < cnt; ++i) {
        prints(tag); prints(" t_us="); print_dec(evs[i].t_us);
        prints(" "); print_hex8(evs[i].addr);
        prints("="); print_hex8(evs[i].old_val);
        prints("->"); print_hex8(evs[i].new_val);
        prints("\n");
    }
}

static void s1d_read_ranges(uint32_t *dst) {
    uint32_t idx = 0U;
    for (uint32_t r = 0U; r < sizeof(s1d_ranges) / sizeof(s1d_ranges[0]); ++r) {
        uint32_t base = s1d_ranges[r].base;
        uint32_t n = s1d_ranges[r].words;
        for (uint32_t w = 0U; w < n; ++w) {
            dst[idx++] = r32(base + w * 4U);
        }
    }
}

static int run_stage1_diff(int clear_mif47c) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t loop0 = 1121U;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1D DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    /* Part A: 70 ms read-only trace of healthy 30 fps LiveView before any writes */
    struct s1d_ev live_evs[96];
    uint32_t live_cnt = s1d_trace_watch(70000U, 0, live_evs, 96U, 0);

    /* Part B1: Snapshot baseline right at ISP0_AIF4 falling edge (1 -> 0) */
    uint32_t w0 = r32(TIMER_READ_PA);
    uint32_t p_aif4 = (r32(0xf3002404U) >> 31) & 1U;
    int base_eof = 0;
    while ((r32(TIMER_READ_PA) - w0) < 200000U) {
        uint32_t c_aif4 = (r32(0xf3002404U) >> 31) & 1U;
        if (p_aif4 && !c_aif4) {
            base_eof = 1;
            break;
        }
        p_aif4 = c_aif4;
    }
    uint32_t sele_start = r32(SELE_CNT_PA);
    if (!base_eof || sele_start >= 4U) {
        prints("S1D_SKIP base_eof="); print_dec((uint32_t)base_eof);
        prints(" sele="); print_dec(sele_start); prints("\n");
        return 4;
    }
    s1d_read_ranges(s1d_base);

    /* Part B2: Trigger F0 -> capture post-F0 stall trace + snapshot */
    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();
    w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
    dsb();
    s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                          base_pa + slot_base_off + 1U * slot_stride,
                          base_pa + slot_base_off + 2U * slot_stride,
                          base_pa + slot_base_off + 3U * slot_stride,
                          line_bytes, loop0);
    w32(0xf3000478U, 0x00000001U);
    dsb();

    uint32_t t0 = r32(TIMER_READ_PA);
    uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
    uint32_t f0_done = 0U, rw478_f0 = 0U, rw478_tr = 0U;
    while ((r32(TIMER_READ_PA) - t0) < 600000U) {
        if (r32(SELE_CNT_PA) >= 4U) break;
        if (r32(0xf3000478U) != 0x00000001U) {
            w32(0xf3000478U, 0x00000001U);
            ++rw478_f0;
        }
        if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
            w32(0xf3002000U, 0x00001000U);
            dsb();
        }
        uint32_t c_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        if (p_run && !c_run) {
            f0_done = 1U;
            break;
        }
        p_run = c_run;
    }

    const uint32_t eof47c = r32(0xf312047cU);
    const uint32_t eof64 = r32(0xf3120064U);
    const uint32_t eof68 = r32(0xf3000068U);
    /* Sony 63d07ea6..63d07eb8 tests bit 0 and writes zero via 63d0f58a. */
    uint32_t wait_start = r32(TIMER_READ_PA);
    if (clear_mif47c == 2 && f0_done) {
        while ((r32(0xf3120310U) & 0x10000U) && r32(TIMER_READ_PA) - wait_start < 4000U) {}
    }
    uint32_t wait_us = (r32(TIMER_READ_PA) - wait_start) / 2U;
    int cleared = clear_mif47c && f0_done && r32(SELE_CNT_PA) < 4U &&
                  (clear_mif47c != 2 || !(r32(0xf3120310U) & 0x10000U)) &&
                  (r32(0xf312047cU) & 1U);
    if (cleared) {
        w32(0xf312047cU, 0U);
        dsb();
    }
    uint32_t after47c = r32(0xf312047cU);
    struct s1d_ev stall_evs[64];
    uint32_t stall_cnt = s1d_trace_watch(70000U, 1, stall_evs, 64U, &rw478_tr);
    uint32_t end47c = r32(0xf312047cU);
    uint32_t end_st = r32(ISP0_AIF3_BASE + 4U);
    uint32_t end_cur = r32(ISP0_AIF3_BASE + 0x10U);
    s1d_read_ranges(s1d_stall);

    /* Immediately restore all hardware & firmware state before printing */
    w32(0xf3000478U, orig_0478);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    w32(SELE_SUPPRESS_PA, orig_524);
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;

    (void)sleep_us(200000U);
    uint32_t rec_dt = 0U, rec_xfer = 0U;
    uint32_t aif4_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

    prints("S1D_META base_eof="); print_dec((uint32_t)base_eof);
    prints(" sele_start="); print_dec(sele_start);
    prints(" clear_write="); print_dec((uint32_t)cleared);
    prints(" wait_us="); print_dec(wait_us);
    prints(" after47c="); print_hex8(after47c);
    prints(" end47c="); print_hex8(end47c);
    prints(" end_st="); print_hex8(end_st);
    prints(" end_cur="); print_hex8(end_cur);
    prints(" eof47c_64_68="); print_hex8(eof47c); prints(":"); print_hex8(eof64);
    prints(":"); print_hex8(eof68);
    prints(" live_cnt="); print_dec(live_cnt);
    prints(" f0="); print_dec(f0_done);
    prints(" stall_cnt="); print_dec(stall_cnt);
    prints(" rw478="); print_dec(rw478_f0); prints(":"); print_dec(rw478_tr);
    prints("\n");
    s1d_print_evs("S1D_LIVE_EV", live_evs, live_cnt);
    s1d_print_evs("S1D_STALL_EV", stall_evs, stall_cnt);

    uint32_t idx = 0U, diffs = 0U;
    for (uint32_t r = 0U; r < sizeof(s1d_ranges) / sizeof(s1d_ranges[0]); ++r) {
        uint32_t base = s1d_ranges[r].base;
        uint32_t n = s1d_ranges[r].words;
        for (uint32_t w = 0U; w < n; ++w) {
            uint32_t bval = s1d_base[idx];
            uint32_t sval = s1d_stall[idx];
            ++idx;
            if (bval != sval) {
                ++diffs;
                prints("S1D_DIFF "); print_hex8(base + w * 4U);
                prints(" "); print_hex8(bval);
                prints("->"); print_hex8(sval);
                prints("\n");
            }
        }
    }

    prints("STAGE1_DIFF_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" f0="); print_dec(f0_done);
    prints(" diffs="); print_dec(diffs);
    prints(" aif4_rec="); print_dec(aif4_rec);
    prints(" rec_dt="); print_dec(rec_dt);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_w0_drain(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1W DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_01c4 = r32(0xf30001c4U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    uint32_t w1_lines = 0U, w1_rec = 0U;
    uint32_t w2_frames = 0U, w2_rec = 0U;

    /* W1: Drain probe with 0xf30001c4 = 0x1f, 0xf30001c0 = 0x7fbc, LOOP0 = 1200 */
    if (r32(SELE_CNT_PA) < 3U) {
        uint32_t dst_pa = base_pa + slot_base_off;
        stage0_fill_canary(slot_base_off, 256U, pat);
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf30001c4U, 0x0000001fU);
        w32(0xf30001c0U, 0x00007fbcU);
        dsb();
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(dst_pa, line_bytes, 0U, 1200U, 2U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        uint32_t max_off = 0U, zero_seen = 0U;
        uint32_t t0 = r32(TIMER_READ_PA);
        while ((r32(TIMER_READ_PA) - t0) < 140000U) { /* 70 ms */
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
            }
            if (r32(0xf30001c4U) != 0x0000001fU) {
                w32(0xf30001c4U, 0x0000001fU);
            }
            if (r32(0xf30001c0U) != 0x00007fbcU) {
                w32(0xf30001c0U, 0x00007fbcU);
            }
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            if (cur >= dst_pa && (cur - dst_pa) <= (1202U * line_bytes)) {
                uint32_t off = cur - dst_pa;
                if (off > max_off) {
                    max_off = off;
                }
            }
            if (max_off > 4096U) {
                if (r32(0xf3000810U) == 0U) zero_seen |= 1U;
                if (r32(0xf3000410U) == 0U) zero_seen |= 2U;
                if (r32(0xf3120410U) == 0U) zero_seen |= 4U;
            }
        }
        uint32_t r0068 = r32(0xf3000068U);
        uint32_t r0410 = r32(0xf3000410U);
        uint32_t r0810 = r32(0xf3000810U);
        uint32_t r312_064 = r32(0xf3120064U);
        uint32_t r312_410 = r32(0xf3120410U);
        uint32_t r312_47c = r32(0xf312047cU);
        uint32_t aif3_st = r32(ISP0_AIF3_BASE + 0x04U);
        uint32_t aif3_fifo = r32(ISP0_AIF3_BASE + 0x08U);

        w32(0xf3000478U, orig_0478);
        w32(0xf30001c4U, orig_01c4);
        w32(0xf30001c0U, orig_01c0);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        w1_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t exact_bytes = max_off + 128U;
        w1_lines = udiv64_32((uint64_t)exact_bytes, line_bytes);
        uint32_t rem = exact_bytes - w1_lines * line_bytes;

        prints("S1W_W1 max_off="); print_dec(max_off);
        prints(" exact_bytes="); print_dec(exact_bytes);
        prints(" lines="); print_dec(w1_lines);
        prints(" rem="); print_dec(rem);
        prints(" r0068="); print_hex8(r0068);
        prints(" r0410="); print_hex8(r0410);
        prints(" r0810="); print_hex8(r0810);
        prints(" r312_064="); print_hex8(r312_064);
        prints(" r312_410="); print_hex8(r312_410);
        prints(" r312_47c="); print_hex8(r312_47c);
        prints(" aif3_st="); print_hex8(aif3_st);
        prints(" aif3_fifo="); print_hex8(aif3_fifo);
        prints(" zero_seen="); print_hex8(zero_seen);
        prints(" aif4_rec="); print_dec(w1_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints("\n");
    }

    /* W2: 350 ms REPEAT=3 continuous test at LOOP0 = exact_lines - 1 (or 1133) */
    uint32_t loop0 = (w1_lines >= 1120U && w1_lines <= 1160U) ? (w1_lines - 1U) : 1133U;
    if (r32(SELE_CNT_PA) < 3U && w1_rec >= 2U) {
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        w32(0xf30001c4U, 0x0000001fU);
        w32(0xf30001c0U, 0x00007fbcU);
        dsb();
        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, loop0);
        w32(0xf3000478U, 0x00000001U);
        w32(0xf3000810U, 0x00000001U);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t r0410;
            uint32_t r0810;
            uint32_t r312_410;
        } rec[10];
        uint32_t cnt = 0U;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;

        while ((r32(TIMER_READ_PA) - t_arm) < 700000U) { /* 350 ms */
            if (r32(SELE_CNT_PA) >= 3U) {
                break;
            }
            if (r32(0xf3000478U) != 0x00000001U) {
                w32(0xf3000478U, 0x00000001U);
            }
            if (r32(0xf30001c4U) != 0x0000001fU) {
                w32(0xf30001c4U, 0x0000001fU);
            }
            if (r32(0xf30001c0U) != 0x00007fbcU) {
                w32(0xf30001c0U, 0x00007fbcU);
            }
            if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
                w32(0xf3002000U, 0x00001000U);
                dsb();
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!p_run && c_run) {
                t_busy = now;
            }
            if (p_run && !c_run) {
                if (cnt < 10U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                    rec[cnt].r0410 = r32(0xf3000410U);
                    rec[cnt].r0810 = r32(0xf3000810U);
                    rec[cnt].r312_410 = r32(0xf3120410U);
                    ++cnt;
                }
                if (cnt >= 10U) {
                    break;
                }
            }
            p_run = c_run;
        }

        w32(0xf3000478U, orig_0478);
        w32(0xf30001c4U, orig_01c4);
        w32(0xf30001c0U, orig_01c0);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        w2_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t sum_dt = 0U;
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            if (i > 0U) sum_dt += dt_us;
            prints("S1W_W2_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" r0410="); print_hex8(rec[i].r0410);
            prints(" r0810="); print_hex8(rec[i].r0810);
            prints(" r312_410="); print_hex8(rec[i].r312_410);
            prints("\n");
        }
        uint32_t avg_dt = (cnt > 1U) ? udiv64_32((uint64_t)sum_dt, cnt - 1U) : 0U;
        uint32_t span_us = (cnt > 1U) ? ((rec[cnt - 1U].done_ticks - rec[0].done_ticks) / 2U) : 0U;
        uint32_t fps_x100 = span_us ? udiv64_32((uint64_t)(cnt - 1U) * 100000000ULL, span_us) : 0U;
        prints("S1W_W2_SUM loop0="); print_dec(loop0);
        prints(" frames="); print_dec(cnt);
        prints(" avg_dt_us="); print_dec(avg_dt);
        prints(" fps_x100="); print_dec(fps_x100);
        prints(" aif4_rec="); print_dec(w2_rec);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints(" slots_w0=");
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *sw = (const volatile uint32_t *)(regions[5].va + slot_base_off + s * slot_stride);
            if (s) prints(",");
            print_hex8(sw[0]); prints(":"); print_hex8(sw[1]);
        }
        prints("\n");
        w2_frames = cnt;
    }

    w32(0xf3000478U, orig_0478);
    w32(0xf30001c4U, orig_01c4);
    w32(0xf30001c0U, orig_01c0);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
        prints("STAGE1_W0_DRAIN_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" w1_lines="); print_dec(w1_lines);
    prints(" w2_frames="); print_dec(w2_frames);
    prints(" w2_rec="); print_dec(w2_rec);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static void s1i_latch_and_dump_sgc(const char *tag) {
    static const uint32_t latch_addrs[] = {
        0xf3120214U, 0xf3120314U, 0xf3120414U,
        0xf3000414U, 0xf3000814U, 0xf3000914U, 0xf3000c14U, 0xf3000e14U,
    };
    static const struct { const char *name; uint32_t base; } blks[] = {
        { "IIF1", 0xf3120200U }, { "IIF2", 0xf3120300U }, { "IIF3", 0xf3120400U },
        { "HEAD0", 0xf3000400U }, { "ARC0", 0xf3000800U },
        { "CAS0", 0xf3000900U }, { "DEV0", 0xf3000c00U }, { "E00", 0xf3000e00U },
    };
    for (uint32_t i = 0U; i < sizeof(latch_addrs) / sizeof(latch_addrs[0]); ++i) {
        w32(latch_addrs[i], 1U);
    }
    dsb();
    prints(tag);
    prints(" r0068="); print_hex8(r32(0xf3000068U));
    prints(" r312_064="); print_hex8(r32(0xf3120064U));
    prints(" bof="); print_hex8(r32(0xf312047cU));
    prints(" aif3_st="); print_hex8(r32(ISP0_AIF3_BASE + 0x04U));
    prints(" aif3_fifo="); print_hex8(r32(ISP0_AIF3_BASE + 0x08U));
    prints("\n");
    for (uint32_t i = 0U; i < sizeof(blks) / sizeof(blks[0]); ++i) {
        uint32_t b = blks[i].base;
        prints(tag); prints("_"); prints(blks[i].name);
        prints(" c="); print_hex8(r32(b));
        prints(" s="); print_hex8(r32(b + 0x10U));
        prints(" hqvq="); print_hex8(r32(b + 0x18U));
        prints(" hv="); print_hex8(r32(b + 0x20U));
        prints("\n");
    }
}

/* Observe stock preview without altering descriptor candidates or latches.
 * Each record is a sample, never a claim of frame completion. */
static int run_mif_buffer_probe(void) {
    static const uint32_t regs[] = {
        0xf3120310U, 0xf3120410U, 0xf3122134U, 0xf3123134U,
        0xf3122164U, 0xf3123164U, ISP0_AIF3_BASE+4U, ISP0_AIF3_BASE+16U
    };
    enum { NR = sizeof(regs)/sizeof(regs[0]), CAP = 64 };
    uint32_t rec[CAP][NR+1], n=0, transitions=0;
    uint32_t start=r32(TIMER_READ_PA), last=0;
    while(n<CAP) {
        uint32_t dt=r32(TIMER_READ_PA)-start;
        if(dt>=1000000U) break;
        uint32_t a=r32(regs[0]), b=r32(regs[1]);
        int changed=n && (a!=rec[n-1][1] || b!=rec[n-1][2]);
        if(n && !changed && dt-last<20000U) continue;
        if(changed) transitions++;
        last=dt;
        rec[n][0]=dt; rec[n][1]=a; rec[n][2]=b;
        for(unsigned j=2;j<NR;j++) rec[n][j+1]=r32(regs[j]);
        n++;
    }
    prints("MIFBUF samples="); print_dec(n);
    prints(" gate_transitions="); print_dec(transitions); prints("\n");
    prints("MIFBUF ticks 0310 0410 2134 3134 2164 3164 AIF3_STATUS AIF3_CUR\n");
    for(unsigned i=0;i<n;i++) {
        prints("MIFBUF "); print_dec(rec[i][0]);
        for(unsigned j=1;j<=NR;j++) {prints(" "); print_hex8(rec[i][j]);}
        prints("\n");
    }
    return n ? 0 : 4;
}

static int run_stage1_inspect(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1I DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_01c0 = r32(0xf30001c0U);
    uint32_t orig_01c4 = r32(0xf30001c4U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);

    /* Part 1: Passive baseline dump right after LiveView AIF4 EOF (0xf3002404 falls) */
    {
        uint32_t w0 = r32(TIMER_READ_PA);
        uint32_t prev = (r32(0xf3002404U) >> 31) & 1U;
        while ((r32(TIMER_READ_PA) - w0) < 200000U) {
            uint32_t cur = (r32(0xf3002404U) >> 31) & 1U;
            if (prev && !cur) {
                break;
            }
            prev = cur;
        }
        s1i_latch_and_dump_sgc("S1I_LIVE");
        log_nonzero_range("S1I_TOP0", 0xf3000000U, 0x0200U);
        log_nonzero_range("S1I_HEAD0", 0xf3000400U, 0x0090U);
        log_nonzero_range("S1I_ARC0", 0xf3000800U, 0x0090U);
        log_nonzero_range("S1I_CAS0", 0xf3000900U, 0x0044U);
        log_nonzero_range("S1I_DEV0", 0xf3000c00U, 0x0044U);
        log_nonzero_range("S1I_E00", 0xf3000e00U, 0x0044U);
        log_nonzero_range("S1I_H3000", 0xf3003000U, 0x0040U);
        log_nonzero_range("S1I_H3180", 0xf3003180U, 0x0020U);
        log_nonzero_range("S1I_H3300", 0xf3003300U, 0x00a0U);
        log_nonzero_range("S1I_H3400", 0xf3003400U, 0x00a0U);
        log_nonzero_range("S1I_H3500", 0xf3003500U, 0x0020U);
        log_nonzero_range("S1I_H3900", 0xf3003900U, 0x0020U);
        log_nonzero_range("S1I_H3C00", 0xf3003c00U, 0x00b0U);
        log_nonzero_range("S1I_H3E00", 0xf3003e00U, 0x0020U);
        log_nonzero_range("S1I_A11200", 0xf3011200U, 0x0040U);
        log_nonzero_range("S1I_A11400", 0xf3011400U, 0x0040U);
        log_nonzero_range("S1I_A11800", 0xf3011800U, 0x0040U);
        log_nonzero_range("S1I_IIF", 0xf3120000U, 0x0490U);
        log_nonzero_range("S1I_MIF2", 0xf3122000U, 0x0200U);
        log_nonzero_range("S1I_MIF3", 0xf3123000U, 0x0200U);
    }

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    uint32_t i1_frames = 0U, i1_rec = 0U, i2_lines = 0U, i2_rec = 0U, i3_lines = 0U, i3_rec = 0U;

    /* I1: Keep byte1 & byte2 enabled (0478 = orig_0478 | 1U) with 4-slot repeat */
    if (r32(SELE_CNT_PA) < 3U) {
        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        dsb();
        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, 1121U);
        uint32_t target478 = orig_0478 | 1U;
        w32(0xf3000478U, target478);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t r0410;
            uint32_t r0810;
            uint32_t r312_410;
        } rec[10];
        uint32_t cnt = 0U, rw478 = 0U;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;

        while ((r32(TIMER_READ_PA) - t_arm) < 700000U) {
            if (r32(SELE_CNT_PA) >= 3U) break;
            if (r32(0xf3000478U) != target478) {
                w32(0xf3000478U, target478);
                ++rw478;
            }
            if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
                w32(0xf3002000U, 0x00001000U);
                dsb();
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            uint32_t now = r32(TIMER_READ_PA);
            if (!p_run && c_run) t_busy = now;
            if (p_run && !c_run) {
                if (cnt < 10U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                    rec[cnt].r0410 = r32(0xf3000410U);
                    rec[cnt].r0810 = r32(0xf3000810U);
                    rec[cnt].r312_410 = r32(0xf3120410U);
                    ++cnt;
                }
                if (cnt >= 10U) break;
            }
            p_run = c_run;
        }
        s1i_latch_and_dump_sgc("S1I_I1");

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        i1_rec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);
        i1_frames = cnt;
        prints("S1I_I1_SUM target478="); print_hex8(target478);
        prints(" frames="); print_dec(cnt);
        prints(" rw478="); print_dec(rw478);
        prints(" aif4_rec="); print_dec(i1_rec);
        prints(" rec_dt="); print_dec(rec_dt);
        prints(" slots_w0=");
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *sw = (const volatile uint32_t *)(regions[5].va + slot_base_off + s * slot_stride);
            if (s) prints(",");
            print_hex8(sw[0]); prints(":"); print_hex8(sw[1]);
        }
        prints("\n");
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            prints("S1I_I1_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" r0410="); print_hex8(rec[i].r0410);
            prints(" r0810="); print_hex8(rec[i].r0810);
            prints(" r312_410="); print_hex8(rec[i].r312_410);
            prints("\n");
        }
    }

    /* I2 & I3: Drain probes at LOOP0=1200 with 0478=1, isolating ARC0 orig_01c4 vs 0x1f (orig_01c0 unchanged) */
    for (int pass = 0; pass < 2; ++pass) {
        uint32_t cur_rec = (pass == 0) ? i1_rec : i2_rec;
        if (r32(SELE_CNT_PA) >= 3U || cur_rec < 2U) break;
        const char *ptag = (pass == 0) ? "S1I_I2" : "S1I_I3";
        uint32_t dst_pa = base_pa + slot_base_off;
        stage0_fill_canary(slot_base_off, 256U, pat);
        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        if (pass == 1) {
            w32(0xf30001c4U, 0x0000001fU);
        }
        dsb();
        w32(0xf3002000U, 0x0000f000U);
        stage0_program_2d(dst_pa, line_bytes, 0U, 1200U, 2U);
        w32(0xf3000478U, 0x00000001U);
        dsb();

        uint32_t max_off = 0U;
        uint32_t t0 = r32(TIMER_READ_PA);
        while ((r32(TIMER_READ_PA) - t0) < 140000U) {
            if (r32(0xf3000478U) != 0x00000001U) w32(0xf3000478U, 0x00000001U);
            if (pass == 1 && r32(0xf30001c4U) != 0x0000001fU) w32(0xf30001c4U, 0x0000001fU);
            uint32_t cur = r32(ISP0_AIF3_BASE + 0x10U);
            if (cur >= dst_pa && (cur - dst_pa) <= (1202U * line_bytes)) {
                uint32_t off = cur - dst_pa;
                if (off > max_off) max_off = off;
            }
        }
        s1i_latch_and_dump_sgc(ptag);

        w32(0xf3000478U, orig_0478);
        w32(0xf30001c4U, orig_01c4);
        w32(0xf30001c0U, orig_01c0);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        uint32_t nrec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        uint32_t exact_bytes = max_off + 128U;
        uint32_t lines = udiv64_32((uint64_t)exact_bytes, line_bytes);
        uint32_t rem = exact_bytes - lines * line_bytes;
        prints(ptag);
        prints("_SUM max_off="); print_dec(max_off);
        prints(" exact_bytes="); print_dec(exact_bytes);
        prints(" lines="); print_dec(lines);
        prints(" rem="); print_dec(rem);
        prints(" aif4_rec="); print_dec(nrec);
        prints("\n");
        if (pass == 0) { i2_lines = lines; i2_rec = nrec; }
        else { i3_lines = lines; i3_rec = nrec; }
    }

    w32(0xf3000478U, orig_0478);
    w32(0xf30001c4U, orig_01c4);
    w32(0xf30001c0U, orig_01c0);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) {
        w32(0xf3000004U, 0x08U);
    }
    if (!(orig_0008 & 0x08U)) {
        w32(0xf300000cU, 0x08U);
    }
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_INSPECT_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" i1_frames="); print_dec(i1_frames);
    prints(" i1_rec="); print_dec(i1_rec);
    prints(" i2_lines="); print_dec(i2_lines);
    prints(" i2_rec="); print_dec(i2_rec);
    prints(" i3_lines="); print_dec(i3_lines);
    prints(" i3_rec="); print_dec(i3_rec);
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

static int run_stage1_probe(void) {
    const uint32_t SELE_CNT_PA = 0x043d6c7cU;
    const uint32_t CAMOUT_STICKY_PA = 0x0451f964U;
    const uint32_t SELE_SUPPRESS_PA = 0x043bf524U;
    const uint32_t line_bytes = 4032U;
    const uint32_t pat = 0xdeadbeefU;

    uint32_t slot_base_off = 0U;
    uint32_t slot_stride = 0U;
    if (!s1r_open_capture_with_fallback(&slot_base_off, &slot_stride)) {
        prints("S1P DMM allocation failed\n");
        return 1;
    }

    uint32_t base_pa = mode1_dma_pa;
    uint32_t orig_0000 = r32(0xf3000000U);
    uint32_t orig_0008 = r32(0xf3000008U);
    uint32_t orig_0478 = r32(0xf3000478U);
    uint32_t orig_524 = r32(SELE_SUPPRESS_PA);
    uint32_t orig_qos0 = r32(0xf2804114U);
    uint32_t orig_qos1 = r32(0xf2807064U);
    uint32_t orig_2008 = r32(0xf3002008U);

    /* Passive baseline dump BEFORE enabling/modifying AIF3 or QoS */
    prints("S1Q_QOS_BASE 4004..4018=");
    for (uint32_t i = 0U; i < 6U; ++i) {
        if (i) prints(",");
        print_hex8(r32(0xf2804004U + i * 4U));
    }
    prints(" 4114..4128=");
    for (uint32_t i = 0U; i < 6U; ++i) {
        if (i) prints(",");
        print_hex8(r32(0xf2804114U + i * 4U));
    }
    prints(" 7004..7070=");
    static const uint32_t q7_addrs[6] = {
        0xf2807004U, 0xf2807008U, 0xf2807064U, 0xf2807068U, 0xf280706cU, 0xf2807070U
    };
    for (uint32_t i = 0U; i < 6U; ++i) {
        if (i) prints(",");
        print_hex8(r32(q7_addrs[i]));
    }
    prints("\n");

    prints("S1Q_AIF_TOP 2000..2024=");
    for (uint32_t i = 0U; i < 10U; ++i) {
        if (i) prints(",");
        print_hex8(r32(0xf3002000U + i * 4U));
    }
    prints("\n");
    static const char *const aif_names[3] = { "AIF3", "AIF4", "AIF5" };
    static const uint32_t aif_bases[3] = { 0xf3002380U, 0xf3002400U, 0xf3002480U };
    for (uint32_t a = 0U; a < 3U; ++a) {
        prints("S1Q_"); prints(aif_names[a]); prints("=");
        for (uint32_t off = 0U; off <= 0x20U; off += 4U) {
            if (off) prints(",");
            print_hex8(r32(aif_bases[a] + off));
        }
        prints("\n");
    }

    w32(0xf3000008U, 0x08U);
    dsb();
    w32(0xf3000000U, 0x08U);
    dsb();
    int stop_ok = stage0_stop_aif3();

    /* Program ISP0_AIF3 QoS + 0xf3002008 nibble [15:12] */
    const uint32_t qos_val = 0x40000470U;
    w32(0xf2804114U, qos_val);
    w32(0xf2807064U, qos_val);
    if (((orig_2008 >> 12) & 0xfU) == 0U) {
        uint32_t nib4 = (orig_2008 >> 16) & 0xfU;
        uint32_t nib3 = (nib4 != 0U) ? nib4 : 1U;
        w32(0xf3002008U, (orig_2008 & ~0x0000f000U) | (nib3 << 12));
    }
    dsb();
    prints("S1Q_QOS_SET orig0="); print_hex8(orig_qos0);
    prints(" orig1="); print_hex8(orig_qos1);
    prints(" orig2008="); print_hex8(orig_2008);
    prints(" new0="); print_hex8(r32(0xf2804114U));
    prints(" new1="); print_hex8(r32(0xf2807064U));
    prints(" new2008="); print_hex8(r32(0xf3002008U));
    prints("\n");

    static const uint32_t watch_addrs[11] = {
        0xf3000410U, 0xf3000810U, 0xf3000910U, 0xf3000c10U,
        0xf3120310U, 0xf3120410U, 0xf3002384U, 0xf3002404U,
        0xf3000068U, 0xf3120064U, 0xf312047cU,
    };
    static const char *const tags[3] = { "S1Q_A", "S1Q_B", "S1Q_C" };
    static const uint32_t targets[3] = { 0x00010101U, 0x00000101U, 0x00000001U };

    uint32_t case_frames[3] = { 0U, 0U, 0U };
    uint32_t case_rec[3] = { 0U, 0U, 0U };
    uint32_t prev_rec = 2U;

    for (int c = 0; c < 3; ++c) {
        if (r32(SELE_CNT_PA) >= 6U || prev_rec < 2U) {
            break;
        }
        const char *tag = tags[c];
        uint32_t target478 = targets[c];

        for (uint32_t s = 0U; s < 4U; ++s) {
            stage0_fill_canary(slot_base_off + s * slot_stride, 256U, pat);
        }

        w32(SELE_SUPPRESS_PA, orig_524 | 0x00020000U);
        dsb();

        s1r_arm_repeat4_addrs(base_pa + slot_base_off,
                              base_pa + slot_base_off + 1U * slot_stride,
                              base_pa + slot_base_off + 2U * slot_stride,
                              base_pa + slot_base_off + 3U * slot_stride,
                              line_bytes, 1133U);
        w32(0xf3000478U, target478);
        dsb();

        struct {
            uint32_t done_ticks;
            uint32_t xfer_us;
            uint32_t slot;
            uint32_t cur;
            uint32_t r0410;
            uint32_t r0810;
            uint32_t r312_410;
        } rec[10];
        struct s1d_ev evs[24];
        uint32_t prev_w[11];
        for (uint32_t i = 0U; i < 11U; ++i) {
            prev_w[i] = r32(watch_addrs[i]);
        }

        uint32_t cnt = 0U, irqs = 0U, rw478 = 0U, ev_cnt = 0U;
        uint32_t p_run = (r32(ISP0_AIF3_BASE + 0x04U) >> 31) & 1U;
        uint32_t t_arm = r32(TIMER_READ_PA);
        uint32_t t_busy = t_arm;

        while ((r32(TIMER_READ_PA) - t_arm) < 700000U) {
            if (r32(SELE_CNT_PA) >= 6U) {
                break;
            }
            if (r32(0xf3000478U) != target478) {
                w32(0xf3000478U, target478);
                ++rw478;
            }
            uint32_t now = r32(TIMER_READ_PA);
            uint32_t t_us = (now - t_arm) / 2U;
            for (uint32_t i = 0U; i < 11U; ++i) {
                uint32_t cur_v = r32(watch_addrs[i]);
                if (cur_v != prev_w[i]) {
                    if (ev_cnt < 24U) {
                        evs[ev_cnt].t_us = t_us;
                        evs[ev_cnt].addr = watch_addrs[i];
                        evs[ev_cnt].old_val = prev_w[i];
                        evs[ev_cnt].new_val = cur_v;
                        ++ev_cnt;
                    }
                    prev_w[i] = cur_v;
                }
            }
            if ((r32(0xf3002000U) & 0x00001000U) != 0U) {
                w32(0xf3002000U, 0x00001000U);
                dsb();
                ++irqs;
            }
            uint32_t st = r32(ISP0_AIF3_BASE + 0x04U);
            uint32_t c_run = (st >> 31) & 1U;
            if (!p_run && c_run) {
                t_busy = now;
            }
            if (p_run && !c_run) {
                if (cnt < 10U) {
                    rec[cnt].done_ticks = now;
                    rec[cnt].xfer_us = (now - t_busy) / 2U;
                    rec[cnt].slot = (st >> 8) & 3U;
                    rec[cnt].cur = r32(ISP0_AIF3_BASE + 0x10U);
                    rec[cnt].r0410 = r32(0xf3000410U);
                    rec[cnt].r0810 = r32(0xf3000810U);
                    rec[cnt].r312_410 = r32(0xf3120410U);
                    ++cnt;
                }
                if (cnt >= 10U) {
                    break;
                }
            }
            p_run = c_run;
        }
        s1i_latch_and_dump_sgc(tag);
        uint32_t end_0000 = r32(0xf3000000U);
        uint32_t end_aif3_ctl = r32(ISP0_AIF3_BASE + 0x00U);

        w32(0xf3000478U, orig_0478);
        dsb();
        stop_ok = stage0_stop_aif3() && stop_ok;
        w32(SELE_SUPPRESS_PA, orig_524);
        dsb();
        (void)sleep_us(200000U);
        uint32_t rec_dt = 0U, rec_xfer = 0U;
        uint32_t nrec = s2a_measure_aif4(3U, 180000U, &rec_dt, &rec_xfer);

        prints(tag);
        prints("_SUM target478="); print_hex8(target478);
        prints(" frames="); print_dec(cnt);
        prints(" irqs="); print_dec(irqs);
        prints(" rw478="); print_dec(rw478);
        prints(" r0000="); print_hex8(end_0000);
        prints(" aif3_ctl="); print_hex8(end_aif3_ctl);
        prints(" aif4_rec="); print_dec(nrec);
        prints(" rec_dt="); print_dec(rec_dt);
        prints(" sele="); print_dec(r32(SELE_CNT_PA));
        prints(" slots_w0=");
        for (uint32_t s = 0U; s < 4U; ++s) {
            const volatile uint32_t *sw = (const volatile uint32_t *)(regions[5].va + slot_base_off + s * slot_stride);
            if (s) prints(",");
            print_hex8(sw[0]); prints(":"); print_hex8(sw[1]);
        }
        prints("\n");
        for (uint32_t i = 0U; i < cnt; ++i) {
            uint32_t dt_us = (i == 0U) ? ((rec[i].done_ticks - t_arm) / 2U)
                                       : ((rec[i].done_ticks - rec[i - 1U].done_ticks) / 2U);
            prints(tag); prints("_F"); print_dec(i);
            prints(" dt_us="); print_dec(dt_us);
            prints(" xfer_us="); print_dec(rec[i].xfer_us);
            prints(" slot="); print_dec(rec[i].slot);
            prints(" cur="); print_hex8(rec[i].cur);
            prints(" r0410="); print_hex8(rec[i].r0410);
            prints(" r0810="); print_hex8(rec[i].r0810);
            prints(" r312_410="); print_hex8(rec[i].r312_410);
            prints("\n");
        }
        {
            char ev_tag[16];
            uint32_t k = 0U;
            while (tag[k] != '\0' && k < 10U) { ev_tag[k] = tag[k]; ++k; }
            ev_tag[k++] = '_'; ev_tag[k++] = 'E'; ev_tag[k++] = 'V'; ev_tag[k] = '\0';
            s1d_print_evs(ev_tag, evs, ev_cnt);
        }
        case_frames[c] = cnt;
        case_rec[c] = nrec;
        prev_rec = nrec;
    }

    w32(0xf3000478U, orig_0478);
    w32(0xf2804114U, orig_qos0);
    w32(0xf2807064U, orig_qos1);
    w32(0xf3002008U, orig_2008);
    w32(SELE_SUPPRESS_PA, orig_524);
    dsb();
    stop_ok = stage0_stop_aif3() && stop_ok;
    if (!(orig_0000 & 0x08U)) w32(0xf3000004U, 0x08U);
    if (!(orig_0008 & 0x08U)) w32(0xf300000cU, 0x08U);
    dsb();
    mode1_writer_may_be_active = !stop_ok;
    prints("STAGE1_PROBE_DONE stop_ok="); print_dec((uint32_t)stop_ok);
    prints(" a="); print_dec(case_frames[0]); prints("("); print_dec(case_rec[0]); prints(")");
    prints(" b="); print_dec(case_frames[1]); prints("("); print_dec(case_rec[1]); prints(")");
    prints(" c="); print_dec(case_frames[2]); prints("("); print_dec(case_rec[2]); prints(")");
    prints(" sele_final="); print_dec(r32(SELE_CNT_PA));
    prints(" f964_final="); print_hex8(r32(CAMOUT_STICKY_PA));
    prints("\n");
    return stop_ok ? 0 : 4;
}

/* Passive FOPD (OPD/PDAF) tap: read-only, no MMIO writes, no DMM. */
static uint8_t fopd_copy[1048576];

static uint32_t fopd_wait_fall(uint32_t ch, uint32_t timeout_ticks) {
    uint32_t t0 = r32(TIMER_READ_PA);
    uint32_t prev = (r32(ch + 0x04U) >> 31) & 1U;
    while ((r32(TIMER_READ_PA) - t0) < timeout_ticks) {
        uint32_t cur = (r32(ch + 0x04U) >> 31) & 1U;
        if (prev && !cur) {
            return 1U;
        }
        prev = cur;
    }
    return 0U;
}

static uint32_t fopd_grab(const char *path, uint32_t ch, int wait_edge) {
    if (wait_edge) {
        (void)fopd_wait_fall(ch, 200000U);
    }
    uint32_t pa = r32(ch + 0x20U);
    uint32_t size = r32(ch + 0x24U);
    uint32_t loop0 = r32(ch + 0x2cU);
    uint32_t ofs0 = r32(ch + 0x28U);
    uint32_t total = size * (loop0 + 1U);
    prints("FOPD_GRAB "); prints(path);
    prints(" pa="); print_hex8(pa);
    prints(" size="); print_hex8(size);
    prints(" loop0="); print_hex8(loop0);
    prints(" ofs0="); print_hex8(ofs0);
    prints(" total="); print_dec(total);
    prints("\n");
    if (total == 0U || total > sizeof(fopd_copy) || ofs0 != 0U ||
        !((pa >= 0xfe000000U && pa < 0xff000000U) || pa < 0x40000000U)) {
        prints("FOPD_SKIP geometry\n");
        return 0U;
    }
    int32_t fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)"/dev/mem", 0x101000U);
    if (fd < 0) {
        prints("FOPD_SKIP open /dev/mem\n");
        return 0U;
    }
    uint32_t page = pa & ~4095U;
    uint32_t span = ((pa - page) + total + 4095U) & ~4095U;
    int32_t va = sys_call6(SYS_mmap2, 0U, span, 1U, MAP_SHARED, (uint32_t)fd, page >> 12);
    if (va < 0 && va >= -4095) {
        prints("FOPD_SKIP mmap rc="); print_hex8((uint32_t)va); prints("\n");
        sys_call1(SYS_close, (uint32_t)fd);
        return 0U;
    }
    const volatile uint32_t *src = (const volatile uint32_t *)(uintptr_t)((uint32_t)va + (pa - page));
    uint32_t *dst = (uint32_t *)(void *)fopd_copy;
    for (uint32_t i = 0U; i < (total >> 2); ++i) {
        dst[i] = src[i];
    }
    sys_call2(SYS_munmap, (uint32_t)va, span);
    sys_call1(SYS_close, (uint32_t)fd);
    return dump_file(path, fopd_copy, total & ~3U) ? total : 0U;
}

static int run_fopd_tap(void) {
    log_nonzero_range("FOPD_TOP", 0xf3020000U, 0x0200U);
    log_nonzero_range("FOPD_RTE", 0xf3020500U, 0x0300U);
    uint32_t edges[6] = {0}, minc[6], maxc[6], prev[6];
    for (uint32_t i = 0U; i < 6U; ++i) {
        uint32_t ch = 0xf3020200U + i * 0x80U;
        prints("FOPD_CH"); print_dec(i);
        prints(" ctl="); print_hex8(r32(ch));
        prints(" st="); print_hex8(r32(ch + 4U));
        prints(" c0c="); print_hex8(r32(ch + 0x0cU));
        prints(" cur="); print_hex8(r32(ch + 0x10U));
        prints(" start="); print_hex8(r32(ch + 0x20U));
        prints(" size="); print_hex8(r32(ch + 0x24U));
        prints(" ofs0="); print_hex8(r32(ch + 0x28U));
        prints(" loop0="); print_hex8(r32(ch + 0x2cU));
        prints(" rpt="); print_hex8(r32(ch + 0x50U));
        prints("\n");
        minc[i] = 0xffffffffU; maxc[i] = 0U;
        prev[i] = (r32(ch + 4U) >> 31) & 1U;
    }
    uint32_t t0 = r32(TIMER_READ_PA);
    while ((r32(TIMER_READ_PA) - t0) < 240000U) {
        for (uint32_t i = 0U; i < 6U; ++i) {
            uint32_t ch = 0xf3020200U + i * 0x80U;
            uint32_t run = (r32(ch + 4U) >> 31) & 1U;
            uint32_t cur = r32(ch + 0x10U);
            if (prev[i] && !run) ++edges[i];
            prev[i] = run;
            if (cur) {
                if (cur < minc[i]) minc[i] = cur;
                if (cur > maxc[i]) maxc[i] = cur;
            }
        }
    }
    for (uint32_t i = 0U; i < 6U; ++i) {
        prints("FOPD_OBS ch="); print_dec(i);
        prints(" edges_120ms="); print_dec(edges[i]);
        prints(" cur_min="); print_hex8(minc[i] == 0xffffffffU ? 0U : minc[i]);
        prints(" cur_max="); print_hex8(maxc[i]);
        prints("\n");
    }
    static const char *names[5] = {
        "/tmp/f/fopd_w0.bin", "/tmp/f/fopd_w1.bin", "/tmp/f/fopd_w2.bin",
        "/tmp/f/fopd_w3.bin", "/tmp/f/fopd_w4.bin",
    };
    uint32_t got = 0U;
    for (uint32_t i = 0U; i < 5U; ++i) {
        uint32_t ch = 0xf3020280U + i * 0x80U;
        if (edges[i + 1U] == 0U) continue;
        if (fopd_grab(names[i], ch, 1)) ++got;
    }
    if (edges[1] != 0U) {
        (void)sleep_us(50000U);
        if (fopd_grab("/tmp/f/fopd_w0_b.bin", 0xf3020280U, 1)) ++got;
    }
    prints("FOPD_TAP_DONE files="); print_dec(got); prints("\n");
    return 0;
}

/* Passive native-still recorder. These reads follow the original DFE/AIF,
 * ISP, FOPD and XDMAC getter layouts. The timer is the 2 MHz board counter. */
#define STOCK_TRACE_MAX_WORDS 512U
#define STOCK_TRACE_MAX_EVENTS 32768U

struct stock_word {
    volatile const uint32_t *reg;
    uint32_t address, previous;
};

struct stock_event {
    uint32_t tick, address, value;
};

static struct stock_word stock_words[STOCK_TRACE_MAX_WORDS];
static struct stock_event stock_events[STOCK_TRACE_MAX_EVENTS];
static uint32_t stock_word_count;
static int32_t stock_mem_fd;
static uint32_t page_address;
static volatile const uint8_t *page_pointer;

static void stock_trace_word(uint32_t address) {
    uint32_t page = address & ~4095U;
    if (stock_word_count == STOCK_TRACE_MAX_WORDS) {
        die("trace register list", -1);
    }
    if (!page_pointer || page_address != page) {
        int32_t result = sys_call6(SYS_mmap2, 0U, 4096U, 1U, MAP_SHARED,
                                   (uint32_t)stock_mem_fd, page >> 12);
        if (result < 0 && result >= -4095) {
            die("read-only trace mmap", result);
        }
        page_address = page;
        page_pointer = (volatile const uint8_t *)(uintptr_t)(uint32_t)result;
    }
    stock_words[stock_word_count++] = (struct stock_word){
        (volatile const uint32_t *)(page_pointer + (address & 4095U)), address, 0U
    };
}

static void stock_trace_ports(uint32_t first, uint32_t count) {
    /* Programmed destination and cursor are distinct registers. */
    static const uint8_t offsets[] = {0, 4, 0x0c, 0x10, 0x20};
    for (uint32_t i = 0; i < count; ++i) {
        for (uint32_t j = 0; j < sizeof(offsets); ++j) {
            stock_trace_word(first + i * 0x80U + offsets[j]);
        }
    }
}

static void stock_trace_setup_still(void) {
    static const uint16_t imager_offsets[] = {
        0x11c, 0x120, 0x124, 0x128, 0x134, 0x138, 0x13c, 0x258, 0x25c,
        0x260, 0x264, 0x268, 0x26c, 0x270, 0x274, 0x278, 0x424,
    };
    for (uint32_t i = 0; i < sizeof(imager_offsets) / sizeof(imager_offsets[0]); ++i) {
        stock_trace_word(0x0426b384U + imager_offsets[i]);
    }
    stock_trace_word(0x043d7320U); /* retained DMM handle */
    stock_trace_word(0x043bbc80U); /* published DMM handle */
    stock_trace_word(0x043bbc8cU); /* published buffer address */
    stock_trace_word(0x043bbc90U); /* published buffer length */
    stock_trace_word(SEQ_PORT);
    stock_trace_word(SEQ_PORT + 4U);
    stock_trace_word(SEQ_PORT + 8U);
    stock_trace_word(SEQ_PORT + 12U);
    stock_trace_word(SEQ_RUN);
    stock_trace_word(SEQ_RUN + 8U);
    stock_trace_word(SEQ_IRQ + 4U);
    stock_trace_word(SEQ_IRQ + 8U);
    stock_trace_word(0xfc0a0000U); /* DFE core control */
    stock_trace_word(0xfc0a0010U); /* DFE event status, getter */
    stock_trace_word(0xfc0a0028U);
    for (uint32_t i = 0; i < 4U; ++i) {
        uint32_t sgc = 0xfc0a1100U + i * 0x100U;
        stock_trace_word(sgc);
        stock_trace_word(sgc + 0x10U);
        stock_trace_word(sgc + 0x2cU);
        stock_trace_word(sgc + 0x54U);
        stock_trace_word(sgc + 0xd0U);
    }
    stock_trace_word(0xfc0f00acU); /* SLVS-EC monitor */
    stock_trace_word(0xfc0f00b0U);
    stock_trace_ports(0xfc0a9200U, 2);
    stock_trace_ports(0xfc0ac200U, 8);
    for (uint32_t bank = 0xf3002000U; bank <= 0xf3102000U; bank += 0x100000U) {
        stock_trace_word(bank);
        stock_trace_word(bank + 8U);
    }
    stock_trace_ports(0xf3002200U, 6);
    stock_trace_ports(0xf3102200U, 6);
    stock_trace_ports(0xf3020200U, 6);
    stock_trace_ports(0xf3041200U, 2);
    stock_trace_ports(0xf3881200U, 4);
    /* Geometry and format of the two ISP AIF ports observed in stock still capture. */
    for (uint32_t offset = 0x24U; offset <= 0x40U; offset += 4U) {
        stock_trace_word(0xf3002380U + offset);
        stock_trace_word(0xf3102200U + offset);
    }
    for (uint32_t channel = 0; channel < 8; ++channel) {
        uint32_t port = 0xf0000010U + (channel / 4U) * 0x10000U + (channel % 4U) * 0x30U;
        stock_trace_word(port + 4U);
        stock_trace_word(port + 8U);
        stock_trace_word(port + 0x20U);
    }
    static const uint32_t extra_trace_addrs[] = {
        0x0426b384U + 0x430U, 0x0449ace8U, 0x0449ad0cU,
        0xf2403b00U, 0xf2403b08U, 0xf2403a08U, 0xf2403800U, 0xf2403600U,
        0xf290e004U, 0xf290e008U,
        0xf2a30030U, 0xf2a30060U, 0xf2a300a0U, 0xf2a300b0U,
        0xf3000000U, 0xf3000004U, 0xf3000008U, 0xf300000cU,
        0xf3000010U, 0xf3000014U, 0xf3000038U, 0xf3000050U,
        0xf3120000U, 0xf3120004U, 0xf3120008U, 0xf312000cU,
        0xf3120010U, 0xf3120014U, 0xf3120038U, 0xf3122000U, 0xf3123000U,
        0xfc01e010U, 0xfc01f010U, 0xfc01f144U, 0xfc01f168U,
        0xfc020028U, 0xfc021024U,
        0xfc029000U, 0xfc029004U, 0xfc029008U, 0xfc029028U,
        0xfc02a008U, 0xfc02a040U, 0xfc02a048U, 0xfc02a04cU, 0xfc02a050U, 0xfc02a058U, 0xfc02a05cU,
        0xfc02a080U, 0xfc02d00cU, 0xfc02d010U,
        0xfc080014U, 0xfc080020U, 0xfc080024U, 0xfc080028U, 0xfc080030U, 0xfc08003cU, 0xfc080040U,
        0xfc0800f4U, 0xfc080104U, 0xfc080108U, 0xfc08010cU, 0xfc080114U,
        0xfc088300U, 0xfc088308U, 0xfc088340U, 0xfc088344U, 0xfc088348U, 0xfc08834cU, 0xfc088350U, 0xfc0883ecU,
        0xfc098000U, 0xfc098004U, 0xfc098280U, 0xfc098800U, 0xfc098808U, 0xfc09880cU, 0xfc098908U,
        0xfc099100U, 0xfc099110U,
        0xfc0a0004U, 0xfc0a0008U, 0xfc0a0014U, 0xfc0a0018U, 0xfc0a0020U, 0xfc0a0024U, 0xfc0a002cU,
        0xfc0a0150U, 0xfc0a0154U, 0xfc0a0178U, 0xfc0a0180U,
        0xfc0a0200U, 0xfc0a0204U, 0xfc0a0560U, 0xfc0a0564U,
        0xfc0a1108U, 0xfc0a110cU, 0xfc0a1120U, 0xfc0a1124U, 0xfc0a1130U,
        0xfc0a1140U, 0xfc0a114cU, 0xfc0a1150U, 0xfc0a1194U, 0xfc0a1198U, 0xfc0a11a8U, 0xfc0a11acU,
        0xfc0ad600U, 0xfc0ad608U, 0xfc0ad610U,
        0xfc0f0000U, 0xfc0f0004U, 0xfc0f0050U, 0xfc0f0080U,
        0xfc0f0098U, 0xfc0f009cU, 0xfc0f00a0U, 0xfc0f00a8U,
        0xfc0f00b4U, 0xfc0f00b8U, 0xfc0f00c4U, 0xfc0f0150U, 0xfc0f0180U, 0xfc0f01acU,
    };
    for (uint32_t i = 0; i < (uint32_t)(sizeof(extra_trace_addrs) / sizeof(extra_trace_addrs[0])); ++i) {
        stock_trace_word(extra_trace_addrs[i]);
    }
    /* MIF selectors, IIF timing, and the DFE output used by native still capture. */
    static const uint16_t mif_offsets[] = {0x130, 0x138, 0x144, 0x148, 0x160};
    for (uint32_t mif = 0xf3122000U; mif <= 0xf3123000U; mif += 0x1000U) {
        for (uint32_t i = 0; i < sizeof(mif_offsets) / sizeof(mif_offsets[0]); ++i) {
            stock_trace_word(mif + mif_offsets[i]);
        }
    }
    static const uint32_t route_words[] = {
        0xf3120074U, 0xf3120200U, 0xf3120210U, 0xf3120300U, 0xf3120310U,
        0xf3120400U, 0xf3120410U,
        DFE_LNKSGC_BOF, 0xfc0a7000U, 0xfc0a7044U, 0xfc0a7054U,
        0xfc0a7064U, 0xfc0a7068U, 0xfc0a706cU, 0xfc02d000U,
    };
    for (uint32_t i = 0; i < sizeof(route_words) / sizeof(route_words[0]); ++i) {
        stock_trace_word(route_words[i]);
    }
}

static void stock_trace_setup_sysv(void) {
    static const uint32_t addresses[] = {
        0xf3400040U, 0xf3400044U, SYSV_MODE, 0xf3402014U, 0xf3402018U,
        0xf340201cU, 0xf3402020U, 0xf3402028U, SYSV_PHASE_DELAY, SYSV_COUNTER_H, SYSV_COUNTER_V,
        0xf3402100U, 0xf3402124U, 0xf3402128U, 0xf34021d4U, 0xf34021dcU,
        SYNCSEQ_BASE, SYNCSEQ_ARB_CTRL, SYNCSEQ_AUX_EN,
        0xfc080028U, 0xfc080030U, 0xfc080038U, 0xfc0800f4U, 0xfc08010cU,
        0xfc0a0000U, 0xfc0a0108U, 0xfc0a1108U, 0xfc0a1110U, 0xfc0a1130U,
        DFE_DRVSGC0_RUN_FLAG, DFE_PORT0_EN, DFE_PORT0_RUN,
        CAMCORE_SYNC_ROUTE(ISP0_SYNC_BASE), CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE),
        SEQ_RUN, SEQ_RUN + 8U, SEQ_IRQ, SEQ_IRQ + 4U, SEQ_IRQ + 8U,
        0xfc088340U, 0xfc088344U, 0xfc088348U, 0xfc08834cU, 0xfc088350U,
        SLVSEC_PORT_LOCK(0U), SLVSEC_PORT_ERROR(0U), SYNCSEQ_ARB_MASK,
        0xfc016fd0U, 0xfc016fd4U, 0xfc016fd8U, 0xfc016fdcU,
        0xfc016fe0U, 0xfc016fe4U, 0xfc016fe8U, 0xfc016fecU,
        0xfc016ff0U, 0xfc016ff4U,
        0xfc0f00acU, 0xfc0a3210U, 0xfc0a1210U, 0xfc0a1218U, 0xfc0a1310U,
        DFE_SIF0_EN, DFE_SIF2_CTRL, DFE_SIF2_CFG, DFE_SIF2_LANE_MAP, DFE_SIF2_TRIG,
        DFE_PLL_RST_CTRL, DFE_PLL_SIF_CLK_EN, SLVSEC_TOP_CTRL, SLVSEC_PORT_START(0U),
    };
    for (uint32_t i = 0; i < sizeof(addresses) / sizeof(addresses[0]); ++i) {
        stock_trace_word(addresses[i]);
    }
}

static int run_stock_trace(const char *path, int sysv) {
    stock_mem_fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)"/dev/mem", 0x101000U);
    if (stock_mem_fd < 0) {
        die("trace open /dev/mem", stock_mem_fd);
    }
    stock_trace_word(TIMER_READ_PA);
    if (sysv) {
        stock_trace_setup_sysv();
    } else {
        stock_trace_setup_still();
    }
    sys_call1(SYS_close, (uint32_t)stock_mem_fd);

    int32_t fd = sys_call3(SYS_open, (uint32_t)(uintptr_t)path,
                           O_WR_CREATE_TRUNC | 0x80U, 0600U); /* O_EXCL */
    if (fd < 0) {
        die("trace open output", fd);
    }
    uint32_t start = *stock_words[0].reg;
    uint32_t captured = 0U, polls = 0U;
    uint32_t ticks;
    do {
        ticks = *stock_words[0].reg - start;
        for (uint32_t i = 1; i < stock_word_count; ++i) {
            uint32_t current = *stock_words[i].reg;
            if (!polls || current != stock_words[i].previous) {
                if (captured == STOCK_TRACE_MAX_EVENTS) {
                    break;
                }
                stock_events[captured++] = (struct stock_event){ticks, stock_words[i].address, current};
                stock_words[i].previous = current;
            }
        }
        ++polls;
        delay_us(600U);
    } while (ticks < 12000000U && polls < 10000U && captured < STOCK_TRACE_MAX_EVENTS);

    const uint32_t header[] = {0x31545342U, captured, polls, ticks};
    write_all(fd, header, sizeof(header));
    write_all(fd, stock_events, captured * sizeof(stock_events[0]));
    sys_call1(SYS_close, (uint32_t)fd);
    return captured == STOCK_TRACE_MAX_EVENTS ? 4 : 0;
}

int c_main(int argc, char **argv) {
    if (argc < 2) {
        prints("usage: bayer_test check|lease|full|full-rdcw0|full-rdcw0-packed|full-frame-sync|full-phase-delay|full-ifmt-probe|full-ifmt-frame|full-ifmt-iif|ifmt-monitor|still|rdcw0|stock-trace|sysv-trace PATH\n");
        return 1;
    }
    if (str_eq(argv[1], "stock-trace")) {
        return argc == 3 ? run_stock_trace(argv[2], 0) : 1;
    }
    if (str_eq(argv[1], "sysv-trace")) {
        return argc == 3 ? run_stock_trace(argv[2], 1) : 1;
    }
    if (str_eq(argv[1], "lease-multi")) {
        /* Probe: can the 0x347 DmmConfig rule be allocated several times at once? */
        int allocated = open_capture_destination(0, 1);
        uint16_t extra[3] = {0};
        int (*alloc_new)(void *, struct dmm_completion *, uint32_t, uint16_t, uint32_t) =
            allocated ? dlsym(dmm_library, "_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj") : 0;
        for (unsigned i = 0; alloc_new && i < 3U; ++i) {
            struct dmm_completion r = {0};
            int rc = alloc_new(&dmm_channel, &r, 0x347U, 1U, 0U);
            prints("MULTI alloc#"); print_dec(i + 2U);
            prints(" rc="); print_hex8((uint32_t)rc);
            prints(" status="); print_hex8((uint32_t)(int32_t)r.status);
            prints(" handle="); print_hex8(r.handle);
            prints(" extents="); print_hex8(r.extent_count);
            prints(" pa="); print_hex8(r.address);
            prints(" bytes="); print_hex8(r.size); prints("\n");
            if (!rc && r.status == 0 && r.handle && r.handle != UINT16_MAX) extra[i] = r.handle;
            else break;
        }
        for (unsigned i = 3U; i--;) {
            if (!extra[i]) continue;
            struct dmm_completion r = {0};
            int rc = dmm_free(&dmm_channel, &r, extra[i], 2U);
            prints("MULTI free handle="); print_hex8(extra[i]);
            prints(" rc="); print_hex8((uint32_t)rc);
            prints(" status="); print_hex8((uint32_t)(int32_t)r.status); prints("\n");
        }
        int result = close_capture_destination();
        return allocated ? result : 3;
    }
    if (str_eq(argv[1], "lease") || str_eq(argv[1], "lease-still")) {
        int allocated = open_capture_destination(0, str_eq(argv[1], "lease-still"));
        int result = close_capture_destination();
        return allocated ? result : 3;
    }
    int test_phase_delay = str_eq(argv[1], "full-phase-delay");
    int frame_sync = test_phase_delay || str_eq(argv[1], "full-frame-sync");
    enum ifmt_probe_mode ifmt_probe = IFMT_MONITOR;
    if (str_eq(argv[1], "full-ifmt-probe")) {
        ifmt_probe = IFMT_START_NOW;
    } else if (str_eq(argv[1], "full-ifmt-frame")) {
        ifmt_probe = IFMT_START_AT_FRAME;
    } else if (str_eq(argv[1], "full-ifmt-iif")) {
        ifmt_probe = IFMT_START_WITH_IIF;
    }
    int ifmt_monitor = str_eq(argv[1], "ifmt-monitor");
    int rdcw0_live = str_eq(argv[1], "rdcw0-live") || str_eq(argv[1], "rdcw0-live-packed");
    int rdcw0_live_packed = str_eq(argv[1], "rdcw0-live-packed");
    int isp0_live = str_eq(argv[1], "isp0-live");
    int stage0_aif3 = str_eq(argv[1], "stage0-aif3");
    int stage1_camhead = str_eq(argv[1], "stage1-camhead");
    int stage1_pic = str_eq(argv[1], "stage1-pic");
    int stage1_stream = str_eq(argv[1], "s1-stream");
    int stage1_bits = str_eq(argv[1], "s1-bits");
    int stage1_clean = str_eq(argv[1], "s1-clean");
    int stage1_iso = str_eq(argv[1], "s1-iso");
    int stage1_eof = str_eq(argv[1], "s1-eof");
    int stage1_camout = str_eq(argv[1], "s1-camout");
    int stage2_30fps = str_eq(argv[1], "s2-30fps");
    int stage1_remap = str_eq(argv[1], "s1-remap");
    int stage1_r2_cont = str_eq(argv[1], "s1-r2-cont");
    int stage1_lines = str_eq(argv[1], "s1-lines");
    unsigned vector = str_eq(argv[1], "s1-tpg-tags") ? 1U :
                      str_eq(argv[1], "s1-tpg-inverse") ? 2U :
                      str_eq(argv[1], "s1-tpg-edges") ? 3U :
                      str_eq(argv[1], "s1-tpg-no4") ? 4U :
                      str_eq(argv[1], "s1-tpg-no5") ? 5U :
                      str_eq(argv[1], "s1-tpg-no6") ? 6U :
                      str_eq(argv[1], "s1-tpg-no7") ? 7U :
                      str_eq(argv[1], "s1-tpg-alt") ? 8U : 0U;
    for (unsigned k = 0; k < sizeof(s1t_profiles) / sizeof(s1t_profiles[0]); ++k) {
        char name[] = "s1-map-0";
        name[7] = (char)('0' + k);
        if (str_eq(argv[1], name)) vector = 9U + k;
        char geometry_name[] = "s1-g0";
        geometry_name[4] = name[7];
        if (str_eq(argv[1], geometry_name)) vector = (13U << 8) | (9U+k);
        geometry_name[3] = 'p';
        if (str_eq(argv[1], geometry_name)) vector = (14U << 8) | (9U+k);
        geometry_name[3] = 'r';
        if (k < 7U && str_eq(argv[1], geometry_name)) vector = ((15U+k) << 8) | 10U;
        geometry_name[3] = 'v';
        if (k < 5U && str_eq(argv[1], geometry_name))
            vector = (k == 4U ? 11U << 16 : 0U) | ((23U+k) << 8) | 9U;
        if (k >= 5U && k <= 8U && str_eq(argv[1], geometry_name)) {
            static const unsigned live_probes[] = {0, 12, 4, 5};
            vector = (live_probes[k-5U] << 16) | (28U << 8) | 9U;
        }
        geometry_name[3] = 'a';
        if (str_eq(argv[1], geometry_name)) vector = ((29U+k) << 8) | 9U;
        geometry_name[3] = 'b';
        if (k < 8U && str_eq(argv[1], geometry_name)) {
            static const unsigned bypass_cases[] = {0,3,6,7,8,9,10,11};
            vector = (bypass_cases[k] << 16) | (39U << 8) | 9U;
        }
        geometry_name[3] = 'u';
        if (k < 5U && str_eq(argv[1], geometry_name)) vector = ((40U+k) << 8) | 9U;
        char variant_name[] = "s1-o0";
        variant_name[4] = name[7];
        for (unsigned j = 0; j < 4; ++j) {
            variant_name[3] = "owfn"[j];
            if (str_eq(argv[1], variant_name)) vector = ((3U+j) << 8) | (9U+k);
        }
        char levels_name[] = "s1-l0", mask_name[] = "s1-m0";
        levels_name[4] = mask_name[4] = name[7];
        if (str_eq(argv[1], levels_name)) vector = 0x100U + 9U + k;
        if (str_eq(argv[1], mask_name)) vector = 0x200U + 9U + k;
    }
    for (unsigned k = 0; k < 7U; ++k) {
        char name[] = "s1-tpg-bit0";
        name[10] = (char)('0' + k);
        if (str_eq(argv[1], name)) vector = 19U + k;
    }
    static const char *const probe_names[] = {"s1-3010", "s1-3400", "s1-01c0", "s1-3000", "s1-3024"};
    if (str_eq(argv[1], "s1-3418")) vector = (11U << 16) | 9U;
    if (str_eq(argv[1], "s1-dx")) vector = (11U << 16) | (12U << 8) | 9U;
    if (str_eq(argv[1], "s1-dy")) vector = (11U << 16) | (8U << 8) | 9U;
    if (str_eq(argv[1], "s1-d1")) vector = (11U << 16) | (15U << 8) | 10U;
    if (str_eq(argv[1], "s1-q1")) vector = (11U << 16) | (22U << 8) | 10U;
    if (str_eq(argv[1], "s1-q2")) vector = (267U << 16) | (22U << 8) | 10U;
    if (str_eq(argv[1], "s1-q3")) vector = (523U << 16) | (22U << 8) | 10U;
    if (str_eq(argv[1], "s1-h1")) vector = (11U << 16) | (17U << 8) | 10U;
    if (str_eq(argv[1], "s1-j0")) vector = (45U << 8) | 9U;
    if (str_eq(argv[1], "s1-j1")) vector = (46U << 8) | 9U;
    if (str_eq(argv[1], "s1-j2")) vector = (47U << 8) | 9U;
    if (str_eq(argv[1], "s1-j3")) vector = (48U << 8) | 9U;
    if (str_eq(argv[1], "s1-j4")) vector = (49U << 8) | 9U;
    if (str_eq(argv[1], "s2-x")) vector = (50U << 8) | 9U;
    if (str_eq(argv[1], "s2-y")) vector = (51U << 8) | 9U;
    if (str_eq(argv[1], "s2-46c")) vector = (13U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-484")) vector = (14U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-edge-plus")) vector = (15U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-edge-minus")) vector = (16U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-off")) vector = (17U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-tail")) vector = (18U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-mid")) vector = (19U << 16) | (28U << 8) | 9U;
    if (str_eq(argv[1], "s2-wide")) vector = (20U << 16) | (28U << 8) | 9U;
    for (unsigned k = 0; k < PG_COUNT; ++k)
        if (str_eq(argv[1], pg_cases[k].name))
            vector = (pg_cases[k].probe << 16) | ((PG_FIRST+k) << 8) | 9U;
    if (str_eq(argv[1], "s2-bh")) vector = (16U << 16) | (29U << 8) | 9U;
    static const char *const shifted[] = {"s1-y430", "s1-y438", "s1-y440", "s1-y448", "s1-y458"};
    if (str_eq(argv[1], "s1-x438")) vector = (12U << 8) | 11U;
    for (unsigned k = 0; k < 5; ++k)
        if (str_eq(argv[1], shifted[k])) vector = ((7U+k) << 8) | 11U;
    for (unsigned k = 0; k < 10U; ++k) {
        char name[] = "s1-tpg-gain0";
        name[11] = (char)('0' + k);
        if (str_eq(argv[1], name)) vector = 26U + k;
    }
    for (unsigned k = 0; k < 6U; ++k) {
        char name[] = "s1-tpg-gainA";
        name[11] = (char)('A' + k);
        if (str_eq(argv[1], name)) vector = ((6U + k) << 16) | 26U;
    }
    for (unsigned k = 0; k < sizeof(probe_names)/sizeof(probe_names[0]); ++k)
        if (str_eq(argv[1], probe_names[k])) vector = ((k + 1U) << 16) | 9U;
    int count_preview = str_eq(argv[1], "s1-count");
    int stage1_tpg = vector || str_eq(argv[1], "s1-tpg") || count_preview;
    int cam_first = str_eq(argv[1], "s1-tpg-first");
    int stage1_tpg_cont = cam_first || str_eq(argv[1], "s1-tpg-cont");
    int clear_mif47c = str_eq(argv[1], "s1-diff-late") ? 2 : str_eq(argv[1], "s1-diff-clear");
    int stage1_diff = clear_mif47c || str_eq(argv[1], "s1-diff");
    int fopd_tap = str_eq(argv[1], "fopd-tap");
    int stage1_w0_drain = str_eq(argv[1], "s1-w0-drain");
    int stage1_inspect = str_eq(argv[1], "s1-inspect");
    int mif_buffer_probe = str_eq(argv[1], "mifbuf");
    int stage1_probe = str_eq(argv[1], "s1-probe");
    int isp0_stock_snap = str_eq(argv[1], "isp0-stock-snap");
    int iif0_latch = str_eq(argv[1], "iif0-latch");
    int iif0_monitor = str_eq(argv[1], "iif0-monitor") || iif0_latch;
    enum mode1_dma_route route = MODE1_ISP0;
#ifdef MOVIE_LINK
    b5_overlap = str_eq(argv[1], "b5-overlap");
    int usb_movie = b5_overlap || str_eq(argv[1], "b5-usb");
    b5_burst = usb_movie || str_eq(argv[1], "b5-burst");
    b5_frame_requested = b5_burst || str_eq(argv[1], "b5-frame");
    if (str_eq(argv[1], "b5-link") || b5_frame_requested) { route = SA_LIVE; sim_timer_delays = 1; }
    else if (!str_eq(argv[1], "lease")) return 3;
#endif
    if (str_eq(argv[1], "sa-tpg")) route = SA_TPG;
    else if (str_eq(argv[1], "sa-live")) route = SA_LIVE;
    else if (str_eq(argv[1], "sa-usb3")) {
        route = SA_USB3;
        if (argc >= 3) {
            uint32_t v = 0U;
            const char *p = argv[2];
            while (*p >= '0' && *p <= '9') {
                v = v * 10U + (uint32_t)(*p - '0');
                ++p;
            }
            if (*p == '\0') sa_usb3_max_frames = v;
        }
    }
    else if (str_eq(argv[1], "full-rdcw0")) {
        route = MODE1_RDCW0;
    } else if (str_eq(argv[1], "full-rdcw0-packed")) {
        route = MODE1_RDCW0_PACKED;
    }
    int sim40 = str_eq(argv[1], "zvos-i40");
    int sim = sim40 || str_eq(argv[1], "zvos-sim");
    int mode1 = sim || route != MODE1_ISP0 || frame_sync || ifmt_probe ||
                str_eq(argv[1], "full") || str_eq(argv[1], "full-sgc3");
    int still_only = str_eq(argv[1], "still");
    int32_t fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)"/dev/mem", O_RDWR_SYNC);
    if (fd < 0) {
        die("open /dev/mem", fd);
    }
    init_regions(fd, !mode1 && !ifmt_monitor && !still_only && !rdcw0_live && !isp0_live && !stage0_aif3 && !stage1_camhead && !stage1_pic && !stage1_stream && !stage1_bits && !stage1_clean && !stage1_iso && !stage1_eof && !stage1_camout && !stage2_30fps && !stage1_remap && !stage1_r2_cont && !stage1_lines && !stage1_tpg && !stage1_tpg_cont && !stage1_diff && !stage1_w0_drain && !stage1_inspect && !stage1_probe && !fopd_tap && !isp0_stock_snap && !mif_buffer_probe && !iif0_monitor);
    sys_call1(SYS_close, (uint32_t)fd);

    if (sim) {
#ifdef SENSER_DMM
        return run_zvos_sim(sim40);
#else
        return 3;
#endif
    }
    if (count_preview) return s1_preview_count();
    if (mif_buffer_probe) return run_mif_buffer_probe();
    if (iif0_monitor) return run_iif0_monitor(iif0_latch);
    if (str_eq(argv[1], "check")) {
        return run_check();
    }
    if (ifmt_monitor) {
        observe_ifmt_timing(IFMT_MONITOR);
        return 0;
    }
    if (isp0_stock_snap) {
        return run_isp0_stock_snap();
    }
    if (mode1 || still_only) {
        if (route == SA_USB3 && !sa_usb3_max_frames) sim_timer_delays = 1;
#ifdef MOVIE_LINK
        if (usb_movie && !b5_wait_usb()) return 4;
#endif
        int result = run_full(still_only, frame_sync, test_phase_delay, ifmt_probe, route);
#ifdef MOVIE_LINK
        if (usb_movie) sys_call1(SYS_close,b5_usb);
        if (!result && b5_frame_requested && !b5_burst && !stage1_stream_slot(0,B5_BYTES)) result=4;
#else
        if (!result && (route == SA_TPG || route == SA_LIVE)) {
            volatile uint32_t *guard = (volatile uint32_t *)(regions[5].va + 4*SA_FRAME);
            for (unsigned i=0;i<1024;i++) if (guard[i]!=UINT32_MAX) result=4;
            if (!result && !stage1_stream_slot(0,4*SA_FRAME)) result=4;
        }
#endif
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (rdcw0_live) {
        int result = run_rdcw0_live(rdcw0_live_packed);
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (isp0_live) {
        int result = run_isp0_live();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage0_aif3) {
        int result = run_stage0_aif3();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_camhead) {
        int result = run_stage1_camhead();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_pic) {
        int result = run_stage1_pic();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_stream) {
        int result = run_stage1_stream();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_bits) {
        int result = run_stage1_bits();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_clean) {
        int result = run_stage1_clean();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_iso) {
        int result = run_stage1_iso();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_eof) {
        int result = run_stage1_eof();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_camout) {
        int result = run_stage1_camout();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage2_30fps) {
        int result = run_stage2_30fps();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_remap) {
        int result = run_stage1_remap();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_r2_cont) {
        int result = run_stage1_r2_cont();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_lines) {
        int result = run_stage1_lines();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_tpg) {
        int result = run_stage1_tpg(vector);
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_tpg_cont) {
        int result = run_stage1_tpg_cont(cam_first);
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_diff) {
        int result = run_stage1_diff(clear_mif47c);
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (fopd_tap) {
        return run_fopd_tap();
    }
    if (stage1_w0_drain) {
        int result = run_stage1_w0_drain();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_inspect) {
        int result = run_stage1_inspect();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (stage1_probe) {
        int result = run_stage1_probe();
        int release_result = close_capture_destination();
        return result ? result : release_result;
    }
    if (str_eq(argv[1], "rdcw0")) {
        return run_rdcw0();
    }
    if (str_eq(argv[1], "dump") && argc >= 3) {
        dump_regs_bin(argv[2]);
        return 0;
    }
    prints("unknown mode\n");
    return 1;
}

#ifdef SENSER_DMM
int main(int argc, char **argv) {
    return c_main(argc, argv);
}
#else
__attribute__((naked)) void _start(void) {
    __asm__ volatile(
        "ldr r0, [sp]\n"
        "add r1, sp, #4\n"
        "bic sp, sp, #7\n"
        "bl c_main\n"
        "mov r7, #1\n"
        "svc #0\n"
    );
}

#endif
