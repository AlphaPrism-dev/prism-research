// SPDX-License-Identifier: GPL-2.0
/* Standalone mode 1. Native b:1 b:0 stream order, see stage2_iif0.py.
 * Issue paired requests per frame. No LiveView or watchdog changes. */
#define SA_FRAMES (SA_WARMUP + 300U)
#include "mode1_aif3.h"
_Static_assert(4U * SA_FRAME + 4096U <= BAYER_M37_BYTES, "ring exceeds lease");


static void stage0_fill_canary(uint32_t, uint32_t, uint32_t);
static int stage1_stream_slot(uint32_t, uint32_t);


static int sa_capture(int tpg) {
    enum { N = sizeof(sa_config)/sizeof(sa_config[0]) };
    uint32_t saved[N], times[SA_FRAMES], ends[SA_FRAMES], counts[SA_FRAMES], sensor[SA_FRAMES], hashes[SA_FRAMES], maxima[SA_FRAMES];
    uint32_t base = mode1_dma_pa, gates = r32(0xf3000100U);
    if (r32(0xf3000400U) || r32(0xf3000410U) || r32(0xf3003300U) ||
        r32(0xfc0a3300U) || r32(ISP0_AIF3_BASE) & 1U ||
        r32(ISP0_AIF3_BASE+4U) & 0xc0000000U || r32(0x043d6c7cU) >= 3U) {
        prints("SA preflight active\n");
        return 4;
    }
    uint32_t old_func=r32(0xf3000000U), old_clk=r32(0xf3000008U);
    w32(0xf3000008U,8U);
    dsb();
    w32(0xf3000000U,8U);
    dsb();
    for (unsigned i=0; i<N; i++) {
        saved[i] = r32(sa_config[i].addr);
        w32(sa_config[i].addr, sa_config[i].value);
    }
    w32(0xf3000100U,0x1d4U|tpg);
    if (!tpg) w32(0xf3000104U, 1U);
    w32(0xf3003300U, tpg ? 0xf1U : 0U);
    dsb();
    uint32_t n=0, errors=0, busy=0, peak=0, activity=0, irqs=0;
    if (r32(0xf3000478U)!=1U || r32(0xf300043cU)!=0x01f80259U ||
        r32(0xf312043cU)!=0x01f80259U || (r32(0xf3000100U)&0x1d5U)!=(0x1d4U|tpg) ||
        r32(0xf3003300U)!=(tpg ? 0xf1U : 0U)) {
        prints("SA config mismatch\n");
        errors |= BIT(20);
    } else {
        mode1_writer_may_be_active = 1;
        (void)wait_mode1_frame_count_change();
        s1r_arm_repeat4_addrs(base,base+SA_FRAME,base+2*SA_FRAME,base+3*SA_FRAME,4032,573);
        w32(0xf3000400U,1U);
        camcore_iif0_set_aux_sgc_enable(1);
        uint32_t pre[SA_PRE_COUNT];
        sa_read_preflight(pre);
        w32(0xf3000410U,1U);
        w32(0xf3120410U,1U);
        w32(0xf3120310U,1U);
        dsb();
        dfe_ifmt_start_mode1(0);
        uint32_t start=r32(TIMER_READ_PA), last_arm=start, attempts=1;
        uint32_t first_count=dfe_ifmt_read_frame_count(), trace[32][4], nt=0;

        while (n<SA_FRAMES && r32(TIMER_READ_PA)-start<SA_FRAMES*90000U) {
            uint32_t running=r32(ISP0_AIF3_BASE+4U)>>31;
            uint32_t off=r32(ISP0_AIF3_BASE+0x10U)-base;
            if (running && off<=4*SA_FRAME && off>peak) peak=off;
            uint32_t now=r32(TIMER_READ_PA);
            uint32_t state=(r32(0xfc0a1210U)&0x10001U) | ((r32(0xfc0a1310U)&0x10001U)<<1) |
                ((r32(0xfc0ad610U)&0x10001U)<<2) | ((r32(0xf3120310U)&0x10001U)<<3) |
                ((r32(0xf3120410U)&0x10001U)<<4) | ((r32(0xf3000410U)&0x10001U)<<5) |
                (running<<6);
            if (nt<32 && (!nt || state!=trace[nt-1][1])) {
                trace[nt][0]=now-start;
                trace[nt][1]=state;
                trace[nt][2]=off;
                trace[nt++][3]=r32(0xfc0a7044U);
            }
            if (!(state&0x3f0047U) && !busy && n<SA_FRAMES && now-last_arm>1000U &&
                (!n || now-start-times[n-1] > (maxima[n-1]<=4U ? 62000U : 28000U)) &&
                attempts<SA_FRAMES*3U) {
                if (!(state&32U)) w32(0xf3000410U,1U);
                if (!(state&16U)) w32(0xf3120410U,1U);
                if (!(state&8U)) w32(0xf3120310U,1U);
                dsb();
                dfe_ifmt_start_mode1(0);
                last_arm=now;
                attempts++;
            }
            activity |= ((r32(0xf3120310U)>>16)&1U) |
                        ((r32(0xf3120410U)>>15)&2U) | ((r32(0xf3000410U)>>14)&4U);
            errors |= r32(0xf3002000U)&0xe000U;
            if (r32(0xf3002000U)&0x1000U) {
                w32(0xf3002000U,0x1000U);
                dsb();
                irqs++;
            }
            if (r32(0x043d6c7cU)>=3U || r32(0xf3000478U)!=1U ||
                r32(0xfc0a3300U) || r32(0xf3003300U)!=(tpg ? 0xf1U : 0U))
                errors |= BIT(21);
            if (errors) break;
            if (busy && !running) {
                times[n]=r32(TIMER_READ_PA)-start;
                ends[n]=off;
                counts[n]=dfe_ifmt_read_frame_count();
                sensor[n]=dfe_sgc0_read_counters().frames;
                uint32_t slot=n&3U;
                volatile uint32_t *p=(volatile uint32_t *)(regions[5].va+slot*SA_FRAME);
                dsb();
                if ((slot+1)*SA_FRAME-off>128U || p[0]==UINT32_MAX || p[SA_FRAME/4-1]==UINT32_MAX)
                    errors |= BIT(22);
                uint32_t hash=2166136261U, max=0;
                for (unsigned y=0;y<574;y+=19) {
                    for (unsigned x=24;x<1008;x+=127) {
                        uint32_t pair=p[y*1008+x];
                        hash=(hash^pair)*16777619U;
                        if ((pair&65535U)>max) max=pair&65535U;
                    }
                }
                /* Mode 1 sometimes begins on a blank field (0 and 4 only).
                 * Change parity only during pre-roll. Never hide a missing frame. */
                if (n>=SA_WARMUP && !tpg) {
                    if (max<=4U || (n>SA_WARMUP && (hash==hashes[n-1] ||
                        ((sensor[n]-sensor[n-1])&255U)!=2U ||
                        ((counts[n]-counts[n-1])&255U)!=1U))) errors |= BIT(23);
                }
                hashes[n]=hash;
                maxima[n]=max;
                if (!errors && n<SA_FRAMES-4) {
                    p[0]=p[SA_FRAME/4-1]=UINT32_MAX;
                    dsb();
                }
                n++;

            }
            busy=running;
        }
        /* Let the final formatter transaction drain before shutting down. */
        uint32_t drain=r32(TIMER_READ_PA);
        while (r32(TIMER_READ_PA)-drain<40000U &&
               ((r32(0xfc0a1210U)|r32(0xfc0a1310U)|r32(0xfc0ad610U)|
                 r32(0xf3120310U)|r32(0xf3120410U)|r32(0xf3000410U))&0x10001U)) {}
        w32(0xf3120314U,1U);
        w32(0xf3120414U,1U);
        w32(0xf3000414U,1U);
        dsb();
        static const uint32_t diag[] = {
            0xf3120318,0xf3120418,0xf3000418,0xf3002388,
            0xf2a01140,0xf30001c0,0xf30001c4,0xf3000090,
            0xf3003400,0xf3003404,0xf3003408,0xf300340c,
            0xf3003300,0xf3003314,0xf3003318,0xf300331c,
            0xf3000074,0xf3000120,0xf3000124,0xf3003c80,
            0xf3120000,0xf3120008,0xf3120038,0xf3120200,0xf3120210,0xf3120300,
            0xf3120310,0xf3120400,0xf3120410,0xf3120478,0xf3000000,0xf3000008,
            0xf3000038,0xf3000100,0xf3000400,0xf3000408,0xf300040c,0xf3000410,
            0xf3000478,0xf3002380,0xf3002384,0xf3002390,0xfc0a1210,0xfc0a1310,
            0xfc0a13dc,0xfc0a7004,0xfc0a7044,0xfc0ad610,
            0xf3120010,0xf3120014,0xf3000010,0xf3000014,
            0xf3120040,0xf3120044,0xf3120050,0xf3120070,
            0xf3120088,0xf312008c,0xf3120090,0xf3120100,
            0xf3120110,0xf3120120,0xf3120240,0xf312028c,
            0xf3122000,0xf3122134,0xf3123000,0xf3123134,
            0xf3000040,0xf3000044,0xf3000050,0xf3000070,
            0xf3000080,0xf3000088,0xf3002008,0xf312047c
        };
        uint32_t values[sizeof(diag)/4];
        for (unsigned i=0;i<sizeof(diag)/4;i++) values[i]=r32(diag[i]);
        mode1_writer_may_be_active = !stage0_stop_aif3();
        w32(0xf3000410U,0U);
        w32(0xf3120410U,0U);
        w32(0xf3120310U,0U);
        w32(0xf3000400U,0U);
        camcore_iif0_set_aux_sgc_enable(0);
        for (unsigned i=0; i<SA_PRE_COUNT; ++i) {
            if (!(i&3)) prints("SA_PRE");
            prints(" "); print_hex8(sa_preflight_regs[i]); prints("="); print_hex8(pre[i]);
            if ((i&3)==3) prints("\n");
        }
        prints("SA timing "); print_dec(attempts); prints(" "); print_dec(first_count);
        prints(" "); print_dec(dfe_ifmt_read_frame_count()); prints("\n");
        for (unsigned i=0;i<nt;i++) {
            prints("EDGE "); print_dec(trace[i][0]); prints(" "); print_hex8(trace[i][1]);
            prints(" "); print_hex8(trace[i][2]); prints(" "); print_hex8(trace[i][3]); prints("\n");
        }
        for (unsigned i=0;i<sizeof(diag)/4;i++) {
            if (!(i&3)) prints("SA_REG");
            prints(" "); print_hex8(diag[i]); prints("="); print_hex8(values[i]);
            if ((i&3)==3) prints("\n");
        }
    }
    prints("SA frames="); print_dec(n); prints(" irq="); print_dec(irqs);
    prints(" peak="); print_dec(peak); prints(" active="); print_hex8(activity);
    prints(" errors="); print_hex8(errors); prints(" stop="); print_dec(!mode1_writer_may_be_active);
    prints("\n");
    for (unsigned i=0;i<n;i++) {
        prints("SA_SAMPLE "); print_dec(i); prints(" "); print_dec(maxima[i]);
        prints(" "); print_hex8(hashes[i]); prints("\n");
        prints("SA_EOF "); print_dec(i); prints(" "); print_dec(times[i]);
        prints(" "); print_dec(ends[i]); prints(" "); print_dec(counts[i]); prints(" "); print_dec(sensor[i]); prints("\n");
    }
    w32(0xf3003300U,0);
    w32(0xf3000104U,0x1d5U & ~gates);
    w32(0xf3000100U,0x1d5U & gates);
    for (unsigned i=N;i>0;i--) w32(sa_config[i-1].addr,saved[i-1]);
    dsb();
    if (!mode1_writer_may_be_active) {
        if (!(old_func&8U)) w32(0xf3000004U,8U);
        dsb();
        if (!(old_clk&8U)) w32(0xf300000cU,8U);
        dsb();
    }
    return errors || n!=SA_FRAMES || mode1_writer_may_be_active ? 4 : 0;
}

#define RAW_MAX_EXTENTS       26U
#define RAW_FORMAT_BAYER12_W0 5U
#define RAW_IOC_MAGIC         'R'
#define RAW_IOW(nr, sz)       ((1U << 30) | (((uint32_t)(sz) & 0x3fffU) << 16) | ((uint32_t)RAW_IOC_MAGIC << 8) | ((nr) & 0xffU))
#define RAW_IOWR(nr, sz)      ((3U << 30) | (((uint32_t)(sz) & 0x3fffU) << 16) | ((uint32_t)RAW_IOC_MAGIC << 8) | ((nr) & 0xffU))
#define RAW_IOR(nr, sz)       ((2U << 30) | (((uint32_t)(sz) & 0x3fffU) << 16) | ((uint32_t)RAW_IOC_MAGIC << 8) | ((nr) & 0xffU))

struct raw_usb3_extent {
    uint32_t phys_addr;
    uint32_t length;
};

struct raw_usb3_frame_desc {
    uint64_t uid;
    uint32_t frame_id;
    uint32_t payload_len;
    uint16_t width;
    uint16_t height;
    uint16_t format;
    uint16_t n_extents;
    uint32_t flags;
    uint32_t reserved;
    struct raw_usb3_extent ext[RAW_MAX_EXTENTS];
};
_Static_assert(sizeof(struct raw_usb3_frame_desc) == 240, "unexpected frame ABI");

struct raw_usb3_done {
    uint64_t uid;
    uint32_t frame_id;
    uint32_t bytes_sent;
    int32_t status;
    uint32_t completed_count;
};

struct raw_usb3_wait_req {
    uint32_t timeout_ms;
    uint32_t got_one;
    struct raw_usb3_done done;
};

struct raw_usb3_stats {
    uint32_t mode;
    uint32_t configured;
    uint32_t streaming;
    uint32_t hw_mask;
    uint32_t active_trbs;
    uint32_t sw_pending;
    uint32_t done_pending;
    uint32_t completed_urbs;
};

#define RAW_IOC_SET_MODE    RAW_IOW(1U, sizeof(uint32_t))
#define RAW_IOC_QUEUE_FRAME RAW_IOW(2U, sizeof(struct raw_usb3_frame_desc))
#define RAW_IOC_WAIT_DONE   RAW_IOWR(3U, sizeof(struct raw_usb3_wait_req))
#define RAW_IOC_GET_STATS   RAW_IOR(4U, sizeof(struct raw_usb3_stats))

static int sa_usb3_drain(int32_t usb_fd, uint32_t *slot_busy, uint32_t *inflight,
                         uint32_t timeout_ms, uint32_t max_wait_rounds) {
    for (uint32_t r = 0U; r < max_wait_rounds; ++r) {
        struct raw_usb3_wait_req wreq;
        memset(&wreq, 0, sizeof(wreq));
        wreq.timeout_ms = timeout_ms;
        int32_t irc = sys_call3(SYS_ioctl, (uint32_t)usb_fd, RAW_IOC_WAIT_DONE,
                                (uint32_t)(uintptr_t)&wreq);
        if (irc < 0) return irc;
        if (!wreq.got_one) {
            if (timeout_ms == 0U) return 0;
            continue;
        }
        uint32_t done_slot = wreq.done.frame_id & 3U;
        if (slot_busy[done_slot]) {
            volatile uint32_t *dp = (volatile uint32_t *)(regions[5].va + done_slot * SA_FRAME);
            dp[0] = dp[SA_FRAME / 4U - 1U] = UINT32_MAX;
            dsb();
            slot_busy[done_slot] = 0U;
            if (*inflight) (*inflight)--;
        }
        if (timeout_ms == 0U) {
            /* Drain all immediately available completions */
            continue;
        }
        return 1;
    }
    return 0;
}

static int sa_capture_usb3(uint32_t max_frames) {
    enum { N = sizeof(sa_config) / sizeof(sa_config[0]) };
    int32_t usb_fd = sys_call2(SYS_open, (uint32_t)(uintptr_t)"/tmp_bt/raw_usb3", O_RDWR);
    if (usb_fd < 0) {
        prints("SA_USB3 open /tmp_bt/raw_usb3 failed rc=");
        print_dec((uint32_t)(-usb_fd));
        prints("\n");
        return 4;
    }
    /* The capture-only gadget starts in SG mode after USB re-enumeration. */
    int host_ready = 0;
    for (uint32_t i = 0U; i < 600U; ++i) {
        struct raw_usb3_stats st;
        memset(&st, 0, sizeof(st));
        if (sys_call3(SYS_ioctl, (uint32_t)usb_fd, RAW_IOC_GET_STATS, (uint32_t)(uintptr_t)&st) == 0 &&
            st.configured && st.streaming && st.mode == 1U) {
            host_ready = 1;
            break;
        }
        sleep_us(50000U);
    }
    if (!host_ready) {
        prints("SA_USB3 host wait timeout\n");
        sys_call1(SYS_close, (uint32_t)usb_fd);
        return 4;
    }
    prints("SA_USB3 host configured, starting AIF3 stream\n");

    uint32_t saved[N];
    uint32_t base = mode1_dma_pa, gates = r32(0xf3000100U);
    if (r32(0xf3000400U) || r32(0xf3000410U) || r32(0xf3003300U) ||
        r32(0xfc0a3300U) || (r32(ISP0_AIF3_BASE) & 1U) ||
        (r32(ISP0_AIF3_BASE + 4U) & 0xc0000000U) || r32(0x043d6c7cU) >= 3U) {
        prints("SA_USB3 preflight active\n");
        sys_call1(SYS_close, (uint32_t)usb_fd);
        return 4;
    }

    uint32_t old_func = r32(0xf3000000U), old_clk = r32(0xf3000008U);
    w32(0xf3000008U, 8U);
    dsb();
    w32(0xf3000000U, 8U);
    dsb();
    for (unsigned i = 0; i < N; i++) {
        saved[i] = r32(sa_config[i].addr);
        w32(sa_config[i].addr, sa_config[i].value);
    }
    w32(0xf3000100U, 0x1d4U);
    w32(0xf3000104U, 1U);
    w32(0xf3003300U, 0U);
    dsb();

    uint32_t n = 0U, sent = 0U, errors = 0U, busy = 0U, irqs = 0U, inflight = 0U;
    uint32_t slot_busy[4] = {0U, 0U, 0U, 0U};
    uint32_t skipped = 0;
    uint32_t blanks = 0, repeats = 0;
    uint32_t hold_ticks = 28000U, blank_streak = 0, good_run = 0;
    uint32_t prev_eof = 0U, prev_max = 0U, prev_hash = 0U, prev_count = 0U, prev_sensor = 0U;

    if (r32(0xf3000478U) != 1U || r32(0xf300043cU) != 0x01f80259U ||
        r32(0xf312043cU) != 0x01f80259U || (r32(0xf3000100U) & 0x1d5U) != 0x1d4U ||
        r32(0xf3003300U) != 0U) {
        prints("SA_USB3 config mismatch\n");
        errors |= BIT(20);
    } else {
        mode1_writer_may_be_active = 1;
        (void)wait_mode1_frame_count_change();
        s1r_arm_repeat4_addrs(base, base + SA_FRAME, base + 2U * SA_FRAME, base + 3U * SA_FRAME, 4032U, 573U);
        w32(0xf3000400U, 1U);
        camcore_iif0_set_aux_sgc_enable(1U);
        w32(0xf3000410U, 1U);
        w32(0xf3120410U, 1U);
        w32(0xf3120310U, 1U);
        dsb();
        dfe_ifmt_start_mode1(0U);
        uint32_t start = r32(TIMER_READ_PA), last_arm = start;
        prev_eof = start;

        for (;;) {
            uint32_t running = r32(ISP0_AIF3_BASE + 4U) >> 31;
            uint32_t off = r32(ISP0_AIF3_BASE + 0x10U) - base;
            uint32_t now = r32(TIMER_READ_PA);
            if ((uint32_t)(now - prev_eof) > 400000U) {
                errors |= BIT(24);
                break;
            }
            uint32_t state = (r32(0xfc0a1210U) & 0x10001U) | ((r32(0xfc0a1310U) & 0x10001U) << 1) |
                ((r32(0xfc0ad610U) & 0x10001U) << 2) | ((r32(0xf3120310U) & 0x10001U) << 3) |
                ((r32(0xf3120410U) & 0x10001U) << 4) | ((r32(0xf3000410U) & 0x10001U) << 5) |
                (running << 6);
            /* Reclaim slots during the hold, before the rearm deadline. */
            if (!max_frames && !running && !busy && inflight && slot_busy[n & 3U]) {
                if (sa_usb3_drain(usb_fd, slot_busy, &inflight, 0U, 4U) < 0) break;
            }
            if (!(state & 0x3f0047U) && !busy &&
                (uint32_t)(now - last_arm) > 1000U &&
                (!n || (uint32_t)(now - prev_eof) > (prev_max <= 4U ? 62000U : hold_ticks))) {
                if (slot_busy[n & 3U]) {
                    int rc = sa_usb3_drain(usb_fd, slot_busy, &inflight, 20U, 5U);
                    if (rc < 0) break;
                    if (slot_busy[n & 3U]) continue;
                }
                if (!(state & 32U)) w32(0xf3000410U, 1U);
                if (!(state & 16U)) w32(0xf3120410U, 1U);
                if (!(state & 8U))  w32(0xf3120310U, 1U);
                dsb();
                dfe_ifmt_start_mode1(0U);
                last_arm = now;
            }
            errors |= r32(0xf3002000U) & 0xe000U;
            if (r32(0xf3002000U) & 0x1000U) {
                w32(0xf3002000U, 0x1000U);
                dsb();
                irqs++;
            }
            if (r32(0x043d6c7cU) >= 3U || r32(0xf3000478U) != 1U ||
                r32(0xfc0a3300U) || r32(0xf3003300U) != 0U) {
                errors |= BIT(21);
            }
            if (errors) break;

            if (busy && !running) {
                uint32_t slot = n & 3U;
                uint32_t cnt_cur = dfe_ifmt_read_frame_count();
                uint32_t sen_cur = dfe_sgc0_read_counters().frames;
                volatile uint32_t *p = (volatile uint32_t *)(regions[5].va + slot * SA_FRAME);
                dsb();
                if ((slot + 1U) * SA_FRAME - off > 128U ||
                    p[0] == UINT32_MAX || p[SA_FRAME / 4U - 1U] == UINT32_MAX) {
                    errors |= BIT(22);
                    break;
                }
                uint32_t hash = 2166136261U, max = 0U;
                for (unsigned y = 0; y < 574; y += 19) {
                    for (unsigned x = 24; x < 1008; x += 127) {
                        uint32_t pair = p[y * 1008 + x];
                        hash = (hash ^ pair) * 16777619U;
                        if ((pair & 65535U) > max) max = pair & 65535U;
                    }
                }
                prev_eof = r32(TIMER_READ_PA);
                prev_max = max;

                if (!max_frames && n >= SA_WARMUP) {
                    /* Alternating valid and blank fields can persist at 10 fps.
                     * Try an earlier rearm after three closely spaced blanks.
                     * Keep the existing parity change after each blank. */
                    if (max <= 4U) {
                        ++blanks;
                        good_run = 0;
                        if (++blank_streak >= 3U) {
                            hold_ticks = hold_ticks == 28000U ? 22000U : 28000U;
                            blank_streak = 0;
                        }
                    } else {
                        if (++good_run >= 8U) blank_streak = 0;
                        if (sent && hash == prev_hash) ++repeats;
                    }
                }
                if (n < SA_WARMUP || (!max_frames && max <= 4U)) {
                    if (n >= SA_WARMUP && ++skipped > 60U) break;
                    p[0] = p[SA_FRAME / 4U - 1U] = UINT32_MAX;
                    dsb();
                } else {
                    skipped = 0;
                    if (max <= 4U || (max_frames && sent > 0U && (hash == prev_hash ||
                        ((sen_cur - prev_sensor) & 255U) != 2U ||
                        ((cnt_cur - prev_count) & 255U) != 1U))) {
                        errors |= BIT(23);
                        break;
                    }
                    prev_hash = hash;
                    prev_count = cnt_cur;
                    prev_sensor = sen_cur;

                    (void)sa_usb3_drain(usb_fd, slot_busy, &inflight, 0U, 4U);
                    if (slot_busy[slot] || inflight >= 2U) {
                        int drc = sa_usb3_drain(usb_fd, slot_busy, &inflight, 20U, 50U);
                        if (drc <= 0 || slot_busy[slot]) {
                            prints("SA_USB3 drain stopped\n");
                            break;
                        }
                    }

                    struct raw_usb3_frame_desc fdesc;
                    memset(&fdesc, 0, sizeof(fdesc));
                    fdesc.uid = (uint64_t)(sent + 1U);
                    /* WAIT_DONE uses the low two bits to release the DMA slot. */
                    fdesc.frame_id = n - SA_WARMUP;
                    /* Flags bit zero belongs to the transport. A repeated
                     * sample grid alone cannot prove a whole frame is stale. */
                    if (!max_frames) fdesc.flags = ((blanks & 127U) << 1) | ((repeats & 255U) << 8);
                    blanks = repeats = 0;
                    fdesc.payload_len = SA_FRAME;
                    fdesc.width = 2016U;
                    fdesc.height = 574U;
                    fdesc.format = RAW_FORMAT_BAYER12_W0;
                    fdesc.n_extents = 1U;
                    fdesc.ext[0].phys_addr = base + slot * SA_FRAME;
                    fdesc.ext[0].length = SA_FRAME;

                    int32_t qrc = sys_call3(SYS_ioctl, (uint32_t)usb_fd, RAW_IOC_QUEUE_FRAME,
                                            (uint32_t)(uintptr_t)&fdesc);
                    if (qrc == -11) {
                        (void)sa_usb3_drain(usb_fd, slot_busy, &inflight, 50U, 2U);
                        qrc = sys_call3(SYS_ioctl, (uint32_t)usb_fd, RAW_IOC_QUEUE_FRAME,
                                        (uint32_t)(uintptr_t)&fdesc);
                    }
                    if (qrc < 0) {
                        prints("SA_USB3 queue ended rc=");
                        print_dec((uint32_t)(-qrc));
                        prints("\n");
                        break;
                    }
                    slot_busy[slot] = 1U;
                    inflight++;
                    sent++;
                    if (max_frames && sent >= max_frames) {
                        break;
                    }
                }
                n++;
            }
            busy = running;
        }

        uint32_t wait_t0 = r32(TIMER_READ_PA);
        while (inflight && (uint32_t)(r32(TIMER_READ_PA) - wait_t0) < 1000000U) {
            int drc = sa_usb3_drain(usb_fd, slot_busy, &inflight, 20U, 1U);
            if (drc < 0) break;
        }

        uint32_t drain = r32(TIMER_READ_PA);
        while ((uint32_t)(r32(TIMER_READ_PA) - drain) < 40000U &&
               ((r32(0xfc0a1210U) | r32(0xfc0a1310U) | r32(0xfc0ad610U) |
                 r32(0xf3120310U) | r32(0xf3120410U) | r32(0xf3000410U)) & 0x10001U)) {}

        mode1_writer_may_be_active = !stage0_stop_aif3();
        if (inflight) mode1_writer_may_be_active = 1;
        w32(0xf3000410U, 0U);
        w32(0xf3120410U, 0U);
        w32(0xf3120310U, 0U);
        w32(0xf3000400U, 0U);
        camcore_iif0_set_aux_sgc_enable(0U);
    }

    prints("SA_USB3 sent="); print_dec(sent);
    prints(" frames="); print_dec(n);
    prints(" irq="); print_dec(irqs);
    prints(" errors="); print_hex8(errors);
    prints(" stop="); print_dec((uint32_t)!mode1_writer_may_be_active);
    prints("\n");

    w32(0xf3003300U, 0U);
    w32(0xf3000104U, 0x1d5U & ~gates);
    w32(0xf3000100U, 0x1d5U & gates);
    for (unsigned i = N; i > 0; i--) w32(sa_config[i - 1].addr, saved[i - 1]);
    dsb();
    if (!mode1_writer_may_be_active) {
        if (!(old_func & 8U)) w32(0xf3000004U, 8U);
        dsb();
        if (!(old_clk & 8U)) w32(0xf300000cU, 8U);
        dsb();
    }
    sys_call1(SYS_close, (uint32_t)usb_fd);
    return errors || mode1_writer_may_be_active ? 4 : 0;
}
