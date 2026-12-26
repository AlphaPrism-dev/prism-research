// SPDX-License-Identifier: GPL-2.0
#include <stddef.h>
/* ZVOS owns the capture loop from launch until DELETE. The normal 50 Hz
 * display loop can miss the 5 ms AIF3 RUN pulse, so draw again only after
 * the pipeline stops. The recorder can consume the cacheable history. */
#ifndef ZVOS_SENSER
#include "mode1_div.h"

#define ISP0_AIF3_BASE BAYER_ISP0_WRITE
#define TIMER_READ_PA 0xf240310cU
static uint32_t seq_irqs, seq_timeouts;
static inline uint32_t r32(uint32_t a) { return *zvrt_reg(a); }
static inline void w32(uint32_t a, uint32_t v) { *zvrt_reg(a) = v; }
static inline void dsb(void) { zvrt_dsb(); }
static inline void delay_us(uint32_t us) { zvrt_delay_ticks(us * 2U); }
static inline int sleep_us(uint32_t us) { delay_us(us); return 1; }
static inline void prints(const char *s) { (void)s; }
static inline void print_hex8(uint32_t v) { (void)v; }
static inline void print_dec(uint32_t v) { (void)v; }

#include "mode1_sensor_io.h"
#include "mode1_aif3.h"
#else
static inline uint32_t zvrt_timer_ticks(void) { return r32(TIMER_READ_PA); }
static inline uint32_t zvrt_ddr0_pa(const void *p) { (void)p; return mode1_dma_pa; }
static inline void zvrt_led_set(unsigned state) { (void)state; }
#endif

#ifdef ZVOS_SENSER
/* Linux has a much smaller general-purpose heap than the ZVOS arena. */
#define RAW_HISTORY 2U
#else
#define RAW_HISTORY 16U
#endif
#define RAW_DMA_BYTES (4U * SA_FRAME + 4096U)
#ifndef ZVOS_SENSER
_Static_assert(RAW_DMA_BYTES <= ZVRT_DMA_NC_SIZE, "DMA arena too small");
_Static_assert(RAW_HISTORY * SA_FRAME <= ZVRT_MODE_HEAP_SIZE, "history too large");
#else
_Static_assert(RAW_DMA_BYTES <= BAYER_M37_BYTES, "DMM lease too small");
#endif

struct raw_diag {
    uint32_t seq_irqs, seq_timeouts;
    uint32_t seq_port, seq_run, seq_trig;
    uint32_t seq_irq_raw, seq_irq_st, seq_irq_en;
    uint32_t dfe_top, dfe_crg, dfe_rst;
    uint32_t soc_clk0, soc_clk1;
    uint32_t mbox_st, timer_gate, arb_ctrl;
};

struct raw_path {
    uint32_t sgc0, en2, req2, en3, req3, ctrl, status;
    uint32_t cam_en, cam_req, isp_route, dfe_route;
};

struct raw_session {
    volatile uint32_t *dma;
    uint32_t *history;
    uint32_t count, copy_ticks, last_sensor, last_rx, last_hash;
    uint32_t aux, gate, req0, req1;
    const char *error;
    int started, finished;
    struct raw_diag diag;
    struct raw_path path;
    int show_path;
    struct {
        uint32_t arms, done, seen, state, irq, cursor, ctrl, status, fifo, wrap;
        uint32_t sensor, rx, first, last, lock, errors;
    } stream;
    uint32_t old_sgc1, sgc1, start1, iif_clk, isp_clk, iif_route, isp_route, divider;
    uint32_t peak, bof, core, bridge, mif2, mif3, mismatch, diff_addr, diff_value;
    uint32_t iif_before, isp_before, iif_after, isp_after;
    int pair_failed;
    uint32_t pre[SA_PRE_COUNT], cursor_before, iif40_end;
    unsigned diff_count, page;
    uint8_t diff_index[SA_PRE_COUNT];
    uint32_t i40_initial, i40_trace;
#ifdef ZVOS_SENSER
    uint32_t first_eof, last_eof, boundaries[RAW_HISTORY][2];
#endif
};
static struct raw_session raw;

static void raw_capture_diag(void) {
    raw.diag.seq_irqs = seq_irqs;
    raw.diag.seq_timeouts = seq_timeouts;
    raw.diag.seq_port = r32(SEQ_PORT);
    raw.diag.seq_run = r32(SEQ_RUN);
    raw.diag.seq_trig = r32(SEQ_RUN + 8U);
    raw.diag.seq_irq_raw = r32(SEQ_IRQ);
    raw.diag.seq_irq_st = r32(SEQ_IRQ + 4U);
    raw.diag.seq_irq_en = r32(SEQ_IRQ + 8U);
    raw.diag.dfe_top = r32(DFE_TOP_CORE_EN_SET);
    raw.diag.dfe_crg = r32(DFE_CRG_TOP_EN);
    raw.diag.dfe_rst = r32(DFE_PLL_RST_CTRL);
    raw.diag.soc_clk0 = r32(SOC_CRG1_CLK0_STAT);
    raw.diag.soc_clk1 = r32(SOC_CRG1_CLK1_STAT);
    raw.diag.mbox_st = r32(DFE_MBOX_STATUS);
    raw.diag.timer_gate = r32(DFE_TIMER_GATE_SET);
    raw.diag.arb_ctrl = r32(SYNCSEQ_ARB_CTRL);
}

#ifndef ZVOS_SENSER
static void raw_draw_diag_pair(uint16_t *fb, uint32_t y, const char *label,
                               uint32_t a, uint32_t b) {
    char line[32];
    uint32_t pos = 0U;
    while (label[pos] && pos < 10U) {
        line[pos] = label[pos];
        ++pos;
    }
    line[pos++] = ' ';
    fmt_hex8(line + pos, a);
    pos += 8U;
    line[pos++] = ' ';
    fmt_hex8(line + pos, b);
    zvrt_draw_text(fb, 16U, y, line, 0xffffU, 0x002fU, 2U);
}
#endif

static const char *raw_sensor_start(void) {
    static const struct sgc_timing_cfg timing = {
        72U, IMX284_MODE1_H_TOTAL, IMX284_MODE1_V_TOTAL,
        IMX284_MODE1_NLR_DELTA, IMX284_MODE1_NLR_NUM, IMX284_MODE1_NLR_DEN,
        IMX284_MODE1_LEAD_US
    };
    seq_irqs = seq_timeouts = 0;
    raw.req0 = r32(PMU_PWR_REQ0);
    raw.req1 = r32(PMU_PWR_REQ1);
#ifdef ZVOS_SENSER
    psave_imager_wake();
#else
    bayer_psave_imager_wake();
#endif
    imx284_power_on();
    soc_crg_enable(SOC_CLK_SLVS_IMAGER);
    dfe_irq_enable_channel(DFE_IRQ_CH_DFE_EVENT, 9U, 1);
    dfe_irq_enable_channel(DFE_IRQ_CH_SYNCSEQ_AUX, 0x0eU, 0);
    dfe_irq_set_cpu_masks();
    raw.aux = r32(SYNCSEQ_AUX_EN);
    w32(SYNCSEQ_AUX_CLR, 1U & ~raw.aux);
    w32(SYNCSEQ_AUX_EN, raw.aux | 1U);
    dsb();
    raw.started = 1;
    if (!dfe_coproc_start()) return "DFE MAILBOX";
    if ((r32(DFE_TIMER_GATE_SET) & 0x003c0006U) != 0x003c0006U) {
        w32(DFE_TIMER_GATE_SET, 0x003c0006U & ~r32(DFE_TIMER_GATE_SET));
        w32(DFE_TIMER_AUX_GATE, r32(DFE_TIMER_AUX_GATE) | BIT(17));
    }
    dfe_crg_and_pll_init(timing.freq_mhz);
    dfe_drv_sgc0_and_syncseq_init();
    camcore_sgc1_init(timing.freq_mhz);
    dfe_sif0_init();
    combophy_afe_and_slvsec_init();
    raw.started = 2;
    imx284_pin_enable(IMX284_PIN_WAKE_A0);
    imx284_pin_enable(IMX284_PIN_WAKE_A1);
    imx284_pin_enable(IMX284_PIN_WAKE_A2);
    dsb();
    delay_us(1000);
    /* Poll the local completion latch without dispatching an ISR on ZVOS. */
#ifdef ZVOS_SENSER
    /* Linux owns the GIC. Keep the resident ISR from consuming our completion. */
    seq_irq_enable(0);
#else
    zvrt_irq_disable(BAYER_SEQ_GIC_IRQ);
    seq_irq_enable(1);
#endif
    if (!imx284_wake_sequence()) return "SENSOR WAKE";
    soc_crg_enable(SOC_CLK_SLVS_IMAGER);
    dsb();
    if (!imx284_prepare_mode1()) return "SENSOR MODE";
    delay_us(1000);
    syncseq_configure_timing(&timing);
    if ((r32(DFE_DRVSGC0_START_STAT) & 0x10001U) == 1U) dfe_sgc0_set_start_request(0);
    dfe_drv_sgc0_configure_and_start(&timing, 0, 1);
    if (!commit_mode1_on_internal_frame(&timing)) return "SENSOR COMMIT";
    delay_us(15000);
    /* Give the link a full extra frame, as in the Senser counter probe. */
    delay_us(20000);
    if (!wait_mode1_frame_count_change()) return "SENSOR CLOCK";
    if (!(r32(DFE_DRVSGC0_START_STAT) & BIT(16)) ||
        (r32(SLVSEC_PORT_LOCK(0)) & SLVSEC_PORT_LANE_MASK) != SLVSEC_PORT_LANE_MASK)
        return "SLVS LOCK";
    dfe_top_enable_and_route_mode1(&raw.gate, 0, 1);
    /* Both stock Mode 1 and sa-live-05 have +200 and +20c set.
     * The shared init only programs +20c. Preserve the handoff state. */
    raw.old_sgc1 = r32(SGC1_CORE_BASE);
    if (!(raw.old_sgc1 & 1U)) {
        w32(SGC1_CORE_BASE, raw.old_sgc1 | 1U);
        dsb();
    }
    camcore_sgc1_start_mode1(&timing);
    raw.started = 3;
    delay_us(10000);
    return NULL;
}

static void raw_sensor_stop(void) {
    if (raw.started == 3) dfe_top_disable(raw.gate, 1);
    if (raw.started >= 2) {
        dfe_sgc0_set_start_request(0);
        slvsec_rx_stop();
        camcore_sgc1_stop();
        if (raw.started == 3 && !(raw.old_sgc1 & 1U)) {
            w32(SGC1_CORE_BASE, raw.old_sgc1);
            dsb();
        }
        w32(SEQ_PORT, r32(SEQ_PORT) & ~1U);
        seq_irq_enable(0);
    }
    dfe_coproc_stop();
    if (raw.started == 1) imx284_pmic_spi_enable();
    if (raw.started >= 2) {
        dfe_irq_disable_channel(DFE_IRQ_CH_SYNCSEQ_SPI);
        dfe_irq_disable_channel(DFE_IRQ_CH_SGC0_VD0);
        dfe_irq_disable_channel(DFE_IRQ_CH_SGC0_VD1);
    }
    w32(SYNCSEQ_AUX_EN, raw.aux);
    dfe_irq_disable_channel(DFE_IRQ_CH_DFE_EVENT);
    dfe_irq_disable_channel(DFE_IRQ_CH_SYNCSEQ_AUX);
    soc_crg_disable(SOC_CLK_SLVS_IMAGER);
    imx284_power_off();
    if (raw.req0) w32(PMU_PWR_REQ0, raw.req0);
    if (raw.req1) w32(PMU_PWR_REQ1, raw.req1);
    dsb();
    raw.started = 0;
}

/* The producer only receives another request when this function returns.
 * No cache maintenance is required for the CPU-only history. */
static const char *raw_accept(uint32_t n, uint32_t off, uint32_t sensor,
                              uint32_t rx, uint32_t *hold) {
    const uint32_t slot = n & 3U;
    volatile uint32_t *src = raw.dma + slot * (SA_FRAME / 4);
    dsb();
    if ((slot + 1U) * SA_FRAME - off > 128U ||
        src[0] == UINT32_MAX || src[SA_FRAME/4-1] == UINT32_MAX) return "SHORT DMA";
    uint32_t max = 0, hash = 2166136261U;
    for (unsigned y = 0; y < 574; y += 19) {
        for (unsigned x = 24; x < 1008; x += 127) {
            uint32_t pair = src[y*1008+x];
            hash = (hash ^ pair) * 16777619U;
            if ((pair & 65535U) > max) max = pair & 65535U;
        }
    }
    *hold = max <= 4 ? 62000U : 28000U;
    /* Allow up to four additional parity changes only before the first
     * accepted frame. Never drop a blank or discontinuity mid-stream. */
    if (n >= SA_WARMUP && (max > 4 || raw.count || n >= SA_WARMUP+4U)) {
        if (max <= 4) return "BLANK FIELD";
        if (raw.count && (((sensor - raw.last_sensor) & 255U) != 2 ||
                          ((rx - raw.last_rx) & 255U) != 1)) return "FRAME GAP";
        if (raw.count && hash == raw.last_hash) return "REPEATED GRID";
        uint32_t *dst = raw.history + (raw.count % RAW_HISTORY) * (SA_FRAME / 4);
#ifdef ZVOS_SENSER
        raw.boundaries[raw.count % RAW_HISTORY][0] = src[0];
        raw.boundaries[raw.count % RAW_HISTORY][1] = src[SA_FRAME/4-1];
#endif
        uint32_t begin = zvrt_timer_ticks();
        /* Aligned DDR only. Keep the original src for the slot canaries. */
        volatile uint32_t *from = src;
        uint32_t blocks = SA_FRAME/32U;
        _Static_assert(SA_FRAME % 32U == 0, "whole ARM bursts");
        __asm__ volatile(
            "1: ldmia %0!, {r2-r8,r10}\n"
            "stmia %1!, {r2-r8,r10}\n"
            "subs %2, %2, #1\n"
            "bne 1b"
            : "+&r"(from), "+&r"(dst), "+&r"(blocks)
            : : "r2","r3","r4","r5","r6","r7","r8","r10","cc","memory");
        dsb();
        uint32_t elapsed = zvrt_timer_ticks() - begin;
        if (elapsed > raw.copy_ticks) raw.copy_ticks = elapsed;
        raw.last_sensor = sensor;
        raw.last_rx = rx;
        raw.last_hash = hash;
        ++raw.count;
    }
    src[0] = src[SA_FRAME/4-1] = UINT32_MAX;
    dsb();
    return NULL;
}

static void raw_stream_snapshot(uint32_t n, uint32_t state, uint32_t stat,
                                uint32_t initial_sensor, uint32_t initial_rx) {
    volatile uint32_t *src = raw.dma + (n & 3U)*(SA_FRAME/4);
    raw.stream.state = state;
    raw.stream.ctrl = r32(ISP0_AIF3_BASE);
    raw.stream.status = stat;
    raw.stream.cursor = r32(ISP0_AIF3_BASE+16);
    raw.stream.fifo = r32(ISP0_AIF3_BASE+8);
    raw.stream.wrap = r32(0xfc0a7044U);
    raw.stream.sensor = (initial_sensor<<16) | dfe_sgc0_read_counters().frames;
    raw.stream.rx = (initial_rx<<16) | dfe_ifmt_read_frame_count();
    raw.stream.lock = r32(SLVSEC_PORT_LOCK(0));
    raw.stream.errors = r32(SLVSEC_PORT_ERROR(0));
    raw.stream.first = src[0];
    raw.stream.last = src[SA_FRAME/4-1];
    raw.sgc1 = r32(SGC1_CORE_BASE);
    raw.start1 = r32(SGC1_START_CTRL);
    raw.iif_clk = r32(SGC1_TOP_BASE+8);
    raw.isp_clk = r32(ISP0_SYNC_BASE+8);
    raw.iif_route = r32(CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE));
    raw.isp_route = r32(CAMCORE_SYNC_ROUTE(ISP0_SYNC_BASE));
    raw.divider = r32(SOC_CRG0_SGC1_DIV);
    raw.core = r32(DFE_TOP_CORE_EN_SET);
    raw.bridge = r32(DFE_TOP_BRIDGE_SET);
    raw.mif2 = r32(0xf3122000U);
    raw.mif3 = r32(0xf3123000U);
    /* Compare static controls only. Never replay status or counter words. */
    static const struct sa_setting expected[] = {
        {0xf3120000U,7}, {0xf3120010U,0}, {0xf3120050U,1},
        {0xf3120074U,0xff000300}, {0xf3120110U,15}, {0xf3120120U,31},
        {0xf312020cU,1}, {0xf3120220U,0x026a0793}, {0xf3120240U,0x30000},
        {0xf312028cU,0x100000}, {0xf3120300U,1}, {0xf3120400U,1},
        {0xf3122134U,1}, {0xf3123134U,1}, {0xf3000000U,0x3fc8},
        {0xf3000074U,63}, {0xf3000120U,3}, {0xf3000400U,1},
        {DFE_TOP_XBAR_IN(0),0x02000000}, {DFE_TOP_XBAR_OUT(2),0x20000},
        {0xfc0ad600U,1}, {0xfc0a7000U,1}, {0xfc0a7018U,508*602},
        {0xf3000010U,0}, {0xf3120040U,0x02000006}, {0xf3120044U,7},
        {0xf3120088U,0x10000}, {0xf3000040U,0x1e7}, {0xf3000044U,0xfff},
        {0xf3000050U,0xc000000}, {0xf3002008U,0x111111}, {0xf312047cU,0},
    };
    for (unsigned i = 0; i < sizeof(expected)/sizeof(expected[0]); ++i) {
        uint32_t v = r32(expected[i].addr);
        if (v == expected[i].value) continue;
        if (!raw.mismatch) {
            raw.diff_addr = expected[i].addr;
            raw.diff_value = v;
        }
        raw.mismatch |= BIT(i);
    }
}

/* sa-zvos-ref03 SA_PRE rows in sa_preflight_regs order. Compare only. */
static const uint32_t raw_reference[] = {
    0x02000006U, 0x00000007U, 0x00000001U, 0x00000000U, /* f3120040 */
    0x00010000U, 0x00001fffU, 0x00001fffU, 0x00000002U, /* f3120088 */
    0x00000000U, 0x00000000U, 0x00000000U, 0x00000000U, /* f3120010 */
    0x00000001U, 0x76543210U, 0x00000002U, 0x00000000U, /* f3122000 */
    0x00000001U, 0x00000000U, 0x00000000U, 0x00000000U, /* f3122134 */
    0x00001fffU, 0x2d2c2b2aU, 0x32313020U, 0x36353433U, /* f312214c */
    0x00000037U, 0x00000000U, 0x00000001U, 0x76543210U, /* f312215c */
    0x00000002U, 0x00000000U, 0x00000001U, 0x00000000U, /* f312310c */
    0x00000000U, 0x00000000U, 0x00001fffU, 0x2d2c2b2aU, /* f3123144 */
    0x32313020U, 0x36353433U, 0x00000037U, 0x00000000U, /* f3123154 */
    0x00000001U, 0x00000000U, 0x00000001U, 0x00010101U, /* f3120200 */
    0x026a0793U, 0x00000206U, 0x00030005U, 0x00000003U, /* f3120220 */
    0x00030000U, 0x3ffe3ffeU, 0x3ffe3ffeU, 0x00000000U, /* f3120240 */
    0x026b0001U, 0x00110061U, 0x00100000U, 0x00000001U, /* f3120264 */
    0x00000001U, 0x00000000U, 0x00000000U, 0x00000000U, /* fc0a7000 */
    0x00000003U, 0x0004aa98U, 0x000001fcU, 0x0000002cU, /* fc0a7014 */
    0x000007f0U, 0x00000000U, 0x00000001U, 0x00000000U, /* fc0a7068 */
    0x00000001U, 0x0012007cU, 0x00000001U, 0x00000001U, /* fc02a070 */
    0x00001111U, 0x00000000U, 0x00000003U, 0x00000011U, /* fc02a064 */
    0x00000001U, 0x000000bbU, 0x0005a783U, 0x00000001U, /* fc02d010 */
    0x000001e7U, 0x00000fffU, 0x0c000000U, 0x00000000U, /* f3000040 */
    0x00000001U, 0x00000001U, 0x00111111U, 0x00000001U, /* f3000080 */
    0x00000000U, 0x90110111U, 0x00000001U, 0x00000008U, /* f2a00000 */
    0x147fffffU, 0x91071111U, 0x66c3def8U, 0xfffffffeU, /* f2a30030 */
    /* Additional pre-request reads from zvos-i40-02. */
    6,0,0,0, 0,0,0,0x101,
    0,0,0,0, 0,0x161,0x3298f,0x10101,
    0x71031fff,0x0f0ee7bf,0x91070000,0x11010e17,
    0,0,0,0x10100, 0,0x10000,3,0,
    0x111,0,1,1, 0x1101,0,1,15,
    15,1,15,0x7e, 7,0x3f,0x3fc8,0x7fcd,
    0x4e810000,0x24606800,0x11,0x172,
};
_Static_assert(sizeof(raw_reference) == sizeof(sa_preflight_regs), "update Senser reference");

static void raw_compare_preflight(void) {
    for (unsigned i=0; i<SA_PRE_COUNT; ++i) {
        /* IIF3 BOF varied between ref02 and ref03 before the request. */
        if (sa_preflight_regs[i] == 0xf312047cU || raw.pre[i] == raw_reference[i]) continue;
        raw.diff_index[raw.diff_count++] = (uint8_t)i;
    }
}

static const char *raw_stream(uint32_t base) {
    uint32_t n = 0, busy = 0, hold = 0;
    /* Match sa_capture's first paired request before inspecting stale latches. */
    w32(0xf3000410U, 1);
    w32(0xf3120410U, 1);
    w32(0xf3120310U, 1);
    dsb();
    dfe_ifmt_start_mode1(0);
    raw.stream.arms = 1;
    uint32_t eof = zvrt_timer_ticks(), armed = eof;
    uint32_t initial_rx = dfe_ifmt_read_frame_count();
    uint32_t initial_sensor = dfe_sgc0_read_counters().frames;
    for (;;) {
        uint32_t now = zvrt_timer_ticks();
        uint32_t stat = r32(ISP0_AIF3_BASE + 4), run = stat >> 31;
        uint32_t state = (r32(0xfc0a1210U)&0x10001U) | ((r32(0xfc0a1310U)&0x10001U)<<1) |
            ((r32(0xfc0ad610U)&0x10001U)<<2) | ((r32(0xf3120310U)&0x10001U)<<3) |
            ((r32(0xf3120410U)&0x10001U)<<4) | ((r32(0xf3000410U)&0x10001U)<<5) |
            (run<<6);
        raw.stream.seen |= state;
        uint32_t mw = r32(0xfc0a7044U);
        /* One nibble per first observation: 1=clear, 2=set. */
        if (!n) {
            uint32_t sample = 1U + (r32(0xf3120040U) & 1U);
            if (!(raw.i40_trace & 15U)) raw.i40_trace |= sample;
            if (mw && !(raw.i40_trace & 0xf0U)) raw.i40_trace |= sample << 4;
            if ((state & 0x180000U) && !(raw.i40_trace & 0xf00U)) raw.i40_trace |= sample << 8;
            if (run && !(raw.i40_trace & 0xf000U)) raw.i40_trace |= sample << 12;
        }
        if (mw > raw.peak) raw.peak = mw;
        raw.bof |= r32(DFE_LNKSGC_BOF);
        uint32_t status = r32(0xf3002000U);
        raw.stream.irq |= status;
        if ((status & 0xe000U) || now - eof > 400000U) {
            raw_stream_snapshot(n, state, stat, initial_sensor, initial_rx);
            return status & 0xe000U ? "AIF3 IRQ ERROR" : "FRAME TIMEOUT";
        }
        if (status & 0x1000U) {
            w32(0xf3002000U, 0x1000U);
            dsb();
        }
        if (busy && !run) {
            /* As in sa_capture, validate the falling RUN edge with the DMA
             * cursor and both slot canaries. IRQ delivery is diagnostic. */
            ++raw.stream.done;
            eof = now;
            uint32_t off = r32(ISP0_AIF3_BASE + 0x10) - base;
            uint32_t rx = dfe_ifmt_read_frame_count();
            uint32_t sensor = dfe_sgc0_read_counters().frames;
            const char *err = raw_accept(n++, off, sensor, rx, &hold);
            if (err) {
                raw_stream_snapshot(n-1, state, stat, initial_sensor, initial_rx);
                return err;
            }
#ifdef ZVOS_SENSER
            if (raw.count == 1) raw.first_eof = now;
            if (raw.count) raw.last_eof = now;
            raw.stream.cursor = base + off;
            if (raw.count == 32U) return NULL;
#else
            struct zvrt_keys keys;
            zvrt_poll_keys(&keys);
            if (keys.held & ZVRT_KEY_DELETE) return NULL;
            if (!(n & 15U)) zvrt_led_set((n >> 4) & 1U);
#endif
        } else if (!(state & 0x3f0047U) && now - eof >= hold && now - armed > 1000U) {
            if (!(state & 32U)) w32(0xf3000410U, 1);
            if (!(state & 16U)) w32(0xf3120410U, 1);
            if (!(state & 8U)) w32(0xf3120310U, 1);
            dsb();
            dfe_ifmt_start_mode1(0);
            ++raw.stream.arms;
            armed = now;
        }
        busy = run;
    }
}

static int raw_path_idle(int writer) {
    struct raw_path *p = &raw.path;
    uint32_t start = zvrt_timer_ticks();
    do {
        p->sgc0 = r32(DFE_DRVSGC0_START_STAT);
        p->en2 = r32(IIF0_SGC2_ENABLE);
        p->req2 = r32(IIF0_SGC2_REQUEST);
        p->en3 = r32(IIF0_SGC3_ENABLE);
        p->req3 = r32(IIF0_SGC3_REQUEST);
        p->ctrl = r32(ISP0_AIF3_BASE);
        p->status = r32(ISP0_AIF3_BASE+4U);
        if (writer) {
            p->cam_en = r32(0xf3000400U);
            p->cam_req = r32(0xf3000410U);
            p->isp_route = r32(0xf3003300U);
            p->dfe_route = r32(0xfc0a3300U);
        }
        uint32_t busy = writer ? (p->cam_en | p->cam_req | p->isp_route | p->dfe_route)
                               : (p->sgc0 & 0x10001U);
        if (!(busy | p->en2 | p->req2 | p->en3 | p->req3 |
              (p->ctrl & 1U) | (p->status & 0xc0000000U))) return 1;
        delay_us(250);
    } while (zvrt_timer_ticks() - start < 100000U);
    raw.show_path = writer ? 2 : 1;
    return 0;
}

/* sa-zvos-ref01, 300 verified frames: both +10/+14 pairs read zero.
 * Retry the shared init's clear only for known bits after clocks settle. */
static uint32_t raw_gate_pair(uint32_t base) {
    uint32_t a = r32(base+0x10U);
    return (a << 16) | (r32(base+0x14U) & 0xffffU);
}

static int raw_prepare_gates(void) {
    uint32_t i = raw.iif_before = raw_gate_pair(SGC1_TOP_BASE);
    uint32_t p = raw.isp_before = raw_gate_pair(ISP0_SYNC_BASE);
    if ((i >> 16) == (i & 3U) && !(i & ~0x30003U) &&
        (p >> 16) == (p & 15U) && !(p & ~0xf000fU)) {
        if (i) w32(CAMCORE_RST_CLR(SGC1_TOP_BASE), i & 3U);
        dsb();
        if (p) w32(CAMCORE_RST_CLR(ISP0_SYNC_BASE), p & 15U);
        dsb();
        delay_us(10);
    }
    raw.iif_after = raw_gate_pair(SGC1_TOP_BASE);
    raw.isp_after = raw_gate_pair(ISP0_SYNC_BASE);
    raw.pair_failed = raw.iif_after || raw.isp_after;
    return !raw.pair_failed;
}

static const char *raw_writer(void) {
    enum { N = sizeof(sa_config)/sizeof(sa_config[0]) };
    uint32_t saved[N], base = zvrt_ddr0_pa((const void *)raw.dma);
    if (!raw_path_idle(1)) return "ISP0 BUSY";
    if (!raw_prepare_gates()) return "SYNC GATE CHECK";
    int changed40 = 0;
#ifdef ZVOS_SENSER
    if (sim_iif40 && r32(0xf3120040U) != 0x02000006U) return "I40 BASELINE";
#endif
    uint32_t gates = r32(0xf3000100U);
    uint32_t func = r32(0xf3000000U), clk = r32(0xf3000008U);
    w32(0xf3000008U, 8);
    dsb();
    w32(0xf3000000U, 8);
    dsb();
    for (unsigned i = 0; i < N; i++) {
        saved[i] = r32(sa_config[i].addr);
        w32(sa_config[i].addr, sa_config[i].value);
    }
    w32(0xf3000100U, 0x1d4U);
    w32(0xf3000104U, 1);
    w32(0xf3003300U, 0);
    dsb();
    const char *error = "WINDOW SETUP";
    if (r32(0xf3000478U) == 1 && r32(0xf300043cU) == 0x01f80259U &&
        r32(0xf312043cU) == 0x01f80259U && (r32(0xf3000100U) & 0x1d5U) == 0x1d4U &&
        !r32(0xf3003300U) && wait_mode1_frame_count_change()) {
#ifdef ZVOS_SENSER
        mode1_writer_may_be_active = 1;
#endif
        s1r_arm_repeat4_addrs(base, base+SA_FRAME, base+2*SA_FRAME, base+3*SA_FRAME, 4032, 573);
        w32(0xf3000400U, 1);
        camcore_iif0_set_aux_sgc_enable(1);
        raw.cursor_before = r32(ISP0_AIF3_BASE+16);
        sa_read_preflight(raw.pre);
        raw.i40_initial = raw.pre[0];
#ifdef ZVOS_SENSER
        if (sim_iif40 && raw.pre[0] == 0x02000006U) {
            w32(0xf3120040U, 0x02000007U);
            dsb();
            changed40 = 1;
            raw.pre[0] = r32(0xf3120040U);
        }
#else
        if (raw.pre[0] == 0x02000007U) {
            w32(0xf3120040U, 0x02000006U);
            dsb();
            changed40 = 1;
            raw.pre[0] = r32(0xf3120040U);
        }
#endif
        error = raw_stream(base);
        raw.iif40_end = r32(0xf3120040U);
        uint32_t start = zvrt_timer_ticks();
        while (zvrt_timer_ticks()-start < 40000U &&
               ((r32(0xfc0a1210U)|r32(0xfc0a1310U)|r32(0xfc0ad610U)|
                 r32(0xf3120310U)|r32(0xf3120410U)|r32(0xf3000410U)) & 0x10001U)) {}
        int idle = stage0_stop_aif3();
        w32(0xf3000410U, 0);
        w32(0xf3120410U, 0);
        w32(0xf3120310U, 0);
        w32(0xf3000400U, 0);
        camcore_iif0_set_aux_sgc_enable(0);
        /* Never return a potentially active destination to the allocator. */
        if (!idle && !stage0_stop_aif3()) {
#ifdef ZVOS_SENSER
            return "AIF3 STOP FAILED";
#else
            raw_sensor_stop();
            zvrt_report_error(10);
#endif
        }
#ifdef ZVOS_SENSER
        mode1_writer_may_be_active = 0;
#endif
    }
    w32(0xf3000104U, 0x1d5U & ~gates);
    w32(0xf3000100U, 0x1d5U & gates);
    for (unsigned i = N; i; i--) w32(sa_config[i-1].addr, saved[i-1]);
    dsb();
    if (!(func & 8)) w32(0xf3000004U, 8);
    dsb();
    if (!(clk & 8)) w32(0xf300000cU, 8);
    dsb();
    if (changed40 && r32(0xf3120040U) == (raw.i40_initial ^ 1U)) {
        w32(0xf3120040U, raw.i40_initial);
        dsb();
    }
    for (unsigned i = 4*SA_FRAME/4; i < RAW_DMA_BYTES/4; i++)
        if (raw.dma[i] != UINT32_MAX) return "DMA GUARD";
    return error;
}

#ifndef ZVOS_SENSER
static int raw_enter(const struct zvrt_handoff *handoff) {
    (void)handoff;
    raw = (struct raw_session){0};
    raw.dma = zvrt_dma_alloc(RAW_DMA_BYTES, 4096);
    raw.history = zvrt_mode_alloc(RAW_HISTORY * SA_FRAME, 64);
    if (!raw.dma || !raw.history) raw.error = "NO FRAME MEMORY";
    return 0;
}

#endif
static const char *raw_run(void) {
    if (!raw_path_idle(0)) return "PIPELINE BUSY";
    for (unsigned i = 0; i < RAW_DMA_BYTES / 4; i++) raw.dma[i] = UINT32_MAX;
    dsb();
    const char *err = raw_sensor_start();
    if (!err) err = raw_writer();
    if (raw.stream.arms) raw_compare_preflight();
    if (err) raw_capture_diag();
    raw_sensor_stop();
    zvrt_led_set(0);
    return err;
}

#ifndef ZVOS_SENSER
static enum os_tick_result raw_tick(uint32_t pressed, uint16_t *fb) {
    if (pressed & ZVRT_KEY_DELETE) return OS_TICK_EXIT;
    if (!raw.finished && !raw.error && (pressed & ZVRT_KEY_OK)) {
        raw.error = raw_run();
        raw.finished = 1;
    }
    if (raw.count) {
        const uint32_t *last = raw.history + ((raw.count-1) % RAW_HISTORY)*(SA_FRAME/4);
        struct bayer_frame frame = {(const uint16_t *)last, 2016, 574, 2016};
        bayer_resize_lcd(fb, &frame);
    } else {
        zvrt_fill_rect(fb, 0, 0, 640, 480, 0x002f);
    }
    zvrt_draw_text(fb, 16, 16, "AIF3 RAW  2016 x 574", 0xffff, 0x002f, 2);
    if (!raw.finished && !raw.error) {
        zvrt_draw_text(fb, 16, 80, "OK starts capture to RAM", 0xffff, 0x002f, 2);
        zvrt_draw_text(fb, 16, 112, "LED blinks during capture", 0xffff, 0x002f, 2);
        zvrt_draw_text(fb, 16, 144, "DELETE stops and shows last frame", 0xffff, 0x002f, 2);
    } else {
        if (raw.show_path) {
            const struct raw_path *p = &raw.path;
            raw_draw_diag_pair(fb, 64, "SGC0 ACT", p->sgc0, p->sgc0 & 0x10001U);
            raw_draw_diag_pair(fb, 100, "SGC2 E/R", p->en2, p->req2);
            raw_draw_diag_pair(fb, 136, "SGC3 E/R", p->en3, p->req3);
            raw_draw_diag_pair(fb, 172, "AIF3 C/S", p->ctrl, p->status);
            if (raw.show_path == 2) {
                raw_draw_diag_pair(fb, 208, "CAM  E/R", p->cam_en, p->cam_req);
                raw_draw_diag_pair(fb, 244, "ISP/DFE ", p->isp_route, p->dfe_route);
            }
        } else if (raw.pair_failed) {
            raw_draw_diag_pair(fb, 102, "I/P PRE ", raw.iif_before, raw.isp_before);
            raw_draw_diag_pair(fb, 128, "I/P POST", raw.iif_after, raw.isp_after);
        } else if (raw.error && raw.stream.arms) {
            raw_draw_diag_pair(fb, 76, "ARM/DONE", raw.stream.arms, raw.stream.done);
            raw_draw_diag_pair(fb, 102, "SEEN/NOW", raw.stream.seen, raw.stream.state);
            raw_draw_diag_pair(fb, 128, "PEAK/BOF", raw.peak, raw.bof);
            raw_draw_diag_pair(fb, 154, "I40/EDGE", raw.i40_initial, raw.i40_trace);
            raw_draw_diag_pair(fb, 180, "I40 A/B ", raw.pre[0], raw.iif40_end);
            unsigned pages = (raw.diff_count + 5U) / 6U;
            if (pages && (pressed & ZVRT_KEY_RIGHT) && ++raw.page >= pages) raw.page = 0;
            raw_draw_diag_pair(fb, 206, "DIFF/PG ", raw.diff_count, raw.page+1U);
            for (unsigned row=0; row<6 && raw.page*6+row<raw.diff_count; ++row) {
                unsigned i = raw.diff_index[raw.page*6+row];
                char line[32];
                fmt_hud_regs(line, 'R', 'G', sa_preflight_regs[i], raw_reference[i], raw.pre[i]);
                zvrt_draw_text(fb, 16, 232+row*26, line, 0xffff, 0x002f, 2);
            }
        } else if (raw.error && !raw.count) {
            raw_draw_diag_pair(fb, 64U,  "SEQ I/T ", raw.diag.seq_irqs, raw.diag.seq_timeouts);
            raw_draw_diag_pair(fb, 100U, "PORT/RUN", raw.diag.seq_port, raw.diag.seq_run);
            raw_draw_diag_pair(fb, 136U, "TRG/RAW ", raw.diag.seq_trig, raw.diag.seq_irq_raw);
            raw_draw_diag_pair(fb, 172U, "IRQ/MSK ", raw.diag.seq_irq_st, raw.diag.seq_irq_en);
            raw_draw_diag_pair(fb, 208U, "TOP/CRG ", raw.diag.dfe_top, raw.diag.dfe_crg);
            raw_draw_diag_pair(fb, 244U, "RST/ARB ", raw.diag.dfe_rst, raw.diag.arb_ctrl);
            raw_draw_diag_pair(fb, 280U, "CK0/CK1 ", raw.diag.soc_clk0, raw.diag.soc_clk1);
            raw_draw_diag_pair(fb, 316U, "MBX/TMR ", raw.diag.mbox_st, raw.diag.timer_gate);
        }
        char line[] = "Frames 00000000  Max ticks 00000000";
        fmt_hex8(line+7, raw.count);
        line[15] = ' ';
        fmt_hex8(line+27, raw.copy_ticks);
        zvrt_draw_text(fb, 16, 400, line, 0xffff, 0x002f, 2);
        zvrt_draw_text(fb, 16, 432, raw.error ? raw.error : "STOPPED   DELETE TO EXIT",
                       raw.error ? 0xf44f : 0xffff, 0x002f, 2);
    }
    return OS_TICK_DRAW;
}

static void raw_exit(void) {
    raw.history = NULL;
    raw.dma = NULL;
}
static const struct os_mode mode_raw = {"AIF3 RAW", raw_enter, raw_tick, raw_exit};
#endif
