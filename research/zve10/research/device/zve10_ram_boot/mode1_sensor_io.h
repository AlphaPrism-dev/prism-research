// SPDX-License-Identifier: GPL-2.0
static void seq_ack(void) {
    w32(SEQ_IRQ + 4U, 1U);
    dsb();
}

static void seq_irq_enable(uint32_t enable) {
    seq_ack();
    uint32_t mask = r32(SEQ_IRQ + 8U);
    w32(SEQ_IRQ + 8U, enable ? (mask | 1U) : (mask & ~1U));
    dsb();
}

static void seq_run(uint32_t mode) {
    w32(SEQ_RUN, mode);
    dsb();
    if (mode == 2U) {
        /* FUN_637a8ccc pulses the software trigger with spaced stores. */
        delay_us(10U);
        w32(SEQ_RUN + 8U, 1U);
        dsb();
        delay_us(10U);
        w32(SEQ_RUN + 8U, 0U);
        dsb();
        delay_us(10U);
        w32(SEQ_RUN + 8U, 1U);
        dsb();
    }
}

struct phase_delay_check {
    uint32_t expected;
    uint32_t observed;
    uint32_t elapsed_ticks;
};

static void seq_wait_irq(uint32_t timeout_us, struct phase_delay_check *phase) {
    uint32_t t0 = r32(TIMER_READ_PA);
    uint32_t limit_ticks = timeout_us * 2U;
    for (uint32_t spin = 0U; spin < 20000000U; ++spin) {
        uint32_t elapsed = r32(TIMER_READ_PA) - t0;
        if (phase) {
            phase->observed = r32(SYSV_PHASE_DELAY);
            phase->elapsed_ticks = elapsed;
            if (phase->observed != phase->expected) {
                return;
            }
        }
        if ((r32(SEQ_IRQ) | r32(SEQ_IRQ + 4U)) & 1U) {
            seq_ack();
            w32(SEQ_RUN, 2U);
            dsb();
            seq_irqs++;
            return;
        }
        if (elapsed >= limit_ticks) {
            break;
        }
    }
    seq_timeouts++;
}

static int run_seq_burst(const uint8_t *bytes, uint32_t count, uint32_t run_mode, int wait_irq) {
    uint32_t prev = seq_irqs;
    w32(SEQ_PORT + 4U, r32(SEQ_PORT + 4U) & ~1U);
    w32(SEQ_PORT + 8U, (r32(SEQ_PORT + 8U) & ~7U) | 3U);
    w32(SEQ_RUN, 2U);
    w32(SEQ_PORT, r32(SEQ_PORT) | 1U);
    dsb();

    w32(SEQ_PORT + 12U, r32(SEQ_PORT + 12U) & ~255U);
    for (uint32_t i = 0U; i < count; ++i) {
        w32(SEQ_PORT + 0x40U + i * 4U, bytes[i]);
    }
    dsb();

    seq_run(run_mode);
    if (wait_irq) {
        seq_wait_irq(100000U, 0);
        if (run_mode == 2U && seq_irqs == prev) {
            seq_run(0U);
            seq_wait_irq(100000U, 0);
        }
    }
    return !wait_irq || seq_irqs != prev;
}

#include "imx284_sensor.h"
#include "cxd90057_pipeline.h"

static int wait_mode1_frame_count_change(void) {
    uint32_t first_frame = dfe_sgc0_read_counters().frames;
    uint32_t start = r32(TIMER_READ_PA);
    while (dfe_sgc0_read_counters().frames == first_frame) {
#ifdef MOVIE_LINK
        if (r32(TIMER_READ_PA) - start >= 120000U) {
#else
        if (r32(TIMER_READ_PA) - start >= 80000U) {
#endif
            return 0;
        }
    }
    return 1;
}

static int commit_mode1_on_internal_frame(const struct sgc_timing_cfg *timing) {
    if (!wait_mode1_frame_count_change()) {
        return 0;
    }
    uint32_t delay_ticks = udiv64_32(2U * r32(SYNCSEQ_EXT_TRIG_TIMER), timing->freq_mhz);
    uint32_t start = r32(TIMER_READ_PA);
    while (r32(TIMER_READ_PA) - start < delay_ticks) {
    }
    return imx284_commit_mode1_stream(&imx284_live_mode1_profile, 1);
}
