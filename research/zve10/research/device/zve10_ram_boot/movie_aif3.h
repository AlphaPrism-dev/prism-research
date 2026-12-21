// SPDX-License-Identifier: GPL-2.0
/* Experimental B5 transport envelope. Repeat descriptors only for the gated overlap experiment. */
static int b5_frame_requested, b5_burst;
#define B5_BYTES (6080U*2162U*2U)
static int b5_usb=-1, b5_overlap;
static int b5_wait_usb(void) {
    b5_usb=sys_call2(SYS_open,(uint32_t)(uintptr_t)"/tmp_bt/raw_usb3",O_RDWR);
    if(b5_usb<0) return 0;
    for(unsigned i=0;i<500;i++) {
        struct raw_usb3_stats st={0};
        if(!sys_call3(SYS_ioctl,b5_usb,RAW_IOC_GET_STATS,(uint32_t)(uintptr_t)&st)
                && st.configured && st.streaming && st.mode==1) return 1;
        sleep_us(50000);
    }
    sys_call1(SYS_close,b5_usb);
    return 0;
}

/* Each active row crosses the transport line boundary in contiguous RAM.
 * Keep the slot pinned until all scatter-gather requests complete. */
#ifndef B5_ROWS
#define B5_ROWS 15U
#endif
#ifdef B5_CADENCE
/* Diagnostic only: run full DMA, return the first strip during DMA. */
enum { B5_PARTS=1, B5_LINE=7680 };
#else
enum { B5_PARTS=(2160+B5_ROWS-1)/B5_ROWS, B5_LINE=7680 };
#endif
_Static_assert(B5_ROWS<=RAW_MAX_EXTENTS, "B5 geometry");
_Static_assert(2160*12160+4160*2+B5_LINE<=B5_BYTES, "B5 crop bounds");
#ifndef B5_HS3
struct b5_tx { unsigned queued, completed; uint32_t trigger, busy_start, eof; uint32_t tick_prev, tick_cur; };
/* Never wait on USB inside the AIF3 busy poll. Leave 32 lines of margin
 * and reserve the final strip until EOF, guard and tail checks succeed. */
static int b5_pump(struct b5_tx *tx, uint32_t id, unsigned limit, int drain) {
    /* Successful polls leave completion tokens behind. Count elapsed
     * ticks instead of treating empty wakeups as 50 ms sleeps. */
    uint32_t progress=drain?r32(TIMER_READ_PA):0;
    while(tx->completed<limit) {
        while(tx->queued<limit && tx->queued<tx->completed+8) {
            unsigned queued=tx->queued;
            struct raw_usb3_frame_desc d={0};
            d.uid=(uint64_t)B5_PARTS*id+queued+1;
            d.frame_id=id;
#ifdef B5_CADENCE
#ifdef B5_TICKSCAN
            d.reserved=tx->tick_cur | (tx->tick_prev<<16);
#else
            d.reserved=tx->eof;
#endif
#else
            /* Last strip always follows EOF. Pack wait and busy in us. */
            if(b5_overlap && tx->eof && queued==B5_PARTS-1)
                d.reserved=(((tx->busy_start-tx->trigger)/4U)<<16) |
                           (((tx->eof-tx->busy_start)/4U)&65535U);
#endif
            d.width=3840;
            d.height=B5_ROWS;
            d.payload_len=B5_ROWS*B5_LINE;
#ifdef B5_CADENCE
            d.flags=((dfe_sgc0_read_counters().frames&255U)<<8) |
                    ((dfe_ifmt_read_frame_count()&127U)<<1);
#else
            d.flags=queued<<1;
#endif
            d.format=RAW_FORMAT_BAYER12_W0;
            d.n_extents=B5_ROWS;
            for(unsigned j=0;j<B5_ROWS;j++) {
                /* Pad the final transfer with the last owned line. */
                unsigned row=queued*B5_ROWS+j;
                if(row>=2160) row=2159;
                d.ext[j].phys_addr=mode1_dma_pa+(1+row)*12160+4160*2;
                d.ext[j].length=B5_LINE;
            }
            if(sys_call3(SYS_ioctl,b5_usb,RAW_IOC_QUEUE_FRAME,(uint32_t)(uintptr_t)&d)<0) return 0;
            tx->queued++;
        }
        struct raw_usb3_wait_req w={0};
        w.timeout_ms=drain?50:0;
        if(sys_call3(SYS_ioctl,b5_usb,RAW_IOC_WAIT_DONE,(uint32_t)(uintptr_t)&w)<0) return 0;
        if(!w.got_one) {
            if(!drain) return 1;
            if(r32(TIMER_READ_PA)-progress>=4000000U) return 0;
            continue;
        }
        if(w.done.uid!=(uint64_t)B5_PARTS*id+tx->completed+1 ||
           w.done.frame_id!=id || w.done.status || w.done.bytes_sent!=64+B5_ROWS*B5_LINE) return 0;
        tx->completed++;
        if(drain) progress=r32(TIMER_READ_PA);
        if(!drain) return 1;
    }
    return 1;
}
#endif
_Static_assert(B5_BYTES+4096U <= BAYER_M37_BYTES, "B5 exceeds lease");

/* Stock resource-0x39 start sequence. The ZPDCTL tail registers are the
 * per-frame aux-timer trigger writes our manual pulses omitted. */
static void b5_submit_upstream(void) {
    w32(DFE_LNKSGC_BOF,0); w32(0xfc0ad610,1); w32(0xfc0a1410,1);
    w32(0xfc0a1310,1); w32(0xfc0a1210,1);
#ifdef B5_ZPDCTL_TRIG
    w32(0xfc0982a0U,0); w32(0xfc098280U,3); w32(0xfc099110U,1);
#endif
    dsb();
}

static uint32_t b5_window(uint32_t addr, uint32_t original) {
    /* 63776ed6..63776f2a: 192*H/72 and SGC2 +32c low field. */
#ifndef B5_PIPE_IIF0
#ifdef B4_MOVIE
    if (addr==0xf3120360) return 2240U<<16;
#elif defined(B5_H525)
    /* 192*H/72 with H=525. */
    if (addr==0xf3120360) return 1400U<<16;
#else
    if (addr==0xf3120360) return 2800U<<16;
#endif
#endif
#ifndef B5_PIPE_IIF0
    if (addr==0xf3120364) return (2825U<<16)|1U;
#endif
    /* Preserve all 1520 groups and two extra rows for phase alignment. */
    switch (addr) {
#ifndef B5_PIPE_IIF0
    case 0xf3120320: return 0x05f70b0a;
    case 0xf312032c: case 0xf3120334: return 0x05ef0b09;
    case 0xf3120338: return 0;
    case 0xf312033c: return 0x00070008;
    case 0xf312034c: return 8;
    case 0xf3120358: return 0;
    case 0xf312035c: return 0x5f7;
    case 0xf3120420: return 0x05ff0b0a;
    case 0xf312042c: case 0xf312043c: case 0xf3120444: return 0x05ef0b09;
    case 0xf3120450: return 0x05fb0b0a;
    case 0xf3120484: return 0x5ef;
#endif
#ifndef B5_PIPE_ISP0
    case 0xf3000420: return 0x05ff0b0d;
    case 0xf300042c: return 0x05ef0b09;
    case 0xf3000430: case 0xf3000438: case 0xf3000440:
    case 0xf3000448: case 0xf3000458: return 0x00000164;
    case 0xf3000434: case 0xf300043c: case 0xf3000444:
    case 0xf300044c: case 0xf300045c: return 0x05ef09d5;
    case 0xf3000454: return 0x05f80b0d;
#endif
    default: break;
    }
    for(unsigned i=0;i<sizeof b5_pipe/sizeof b5_pipe[0];i++)
        if (addr==b5_pipe[i][0]) return b5_pipe[i][1];
    return original;
}

#ifdef B5_HS3
#include "movie_hs3.h"
#endif
static int b5_single(void) {
    enum { N = sizeof(sa_config)/sizeof(sa_config[0]) };
    uint32_t saved[N], gates=r32(0xf3000100), func=r32(0xf3000000), clk=r32(0xf3000008);
    if (r32(0xf3000400)||r32(0xf3000410)||r32(0xf3003300)||r32(0xfc0a3300)||
        (r32(ISP0_AIF3_BASE)&1U)||(r32(ISP0_AIF3_BASE+4)&0xc0000000U)||
        r32(0x043d6c7c)>=3U||r32(0xfc0a1410)) return 4;
#ifdef B5_SYNCSEQ_STOCK
    /* Stock movie SyncSeq ext-trig timer from the emulator extract, in
     * place of the runner's mode-1 frame-minus-lead value. */
    w32(0xfc0800f4U, 0x2dd266U); dsb();
#endif
#ifdef B5_HS3
    if(!b5_burst || b5_usb>=0) return 4;
    if(!hs_open()) {hs_close(); return 4;}
#endif
    stage0_fill_canary(0,B5_BYTES+4096U,UINT32_MAX);
    volatile uint32_t *p=(volatile uint32_t *)regions[5].va;
    uint32_t extra=BIT(3)&~r32(DFE_TOP_CORE_EN_SET);
    w32(DFE_TOP_CORE_EN_SET, BIT(3)); dsb();
    w32(0xfc0a1400,1);
    uint32_t sif=r32(0xfc0a3214);
    w32(0xfc0a3214,0x200000);
    w32(0xfc0a3008,0x100); dsb(); w32(0xfc0a3008,0); dsb();
    for (unsigned i=0;i<sizeof b5_windows/sizeof b5_windows[0];i++)
        w32(0xfc0a0000+b5_windows[i][0],b5_windows[i][1]);
    dsb();
    w32(0xf3000008,8); dsb(); w32(0xf3000000,8); dsb();
    enum { ND=sizeof b5_dec/sizeof b5_dec[0] };
    uint32_t dec_old[ND];
    for(unsigned i=0;i<ND;i++) dec_old[i]=r32(b5_dec[i][0]);
    for(unsigned i=0;i<ND;i++) w32(b5_dec[i][0],b5_dec[i][1]);
#ifdef B5_DEC2404_1
    /* Decoder vtable slot 8 writes +2404=1 for modes other than 2/5. */
    w32(0xf3122404U,1);
#endif
    dsb();
    prints("B5 dec=");print_hex8(r32(0xf3122004));prints(" hv=");
    print_hex8(r32(0xf3122418));prints(" old_bypass=");print_hex8(dec_old[2]);prints("\n");
    for (unsigned i=0;i<N;i++) {
        uint32_t addr=sa_config[i].addr;
        saved[i]=r32(addr);
        w32(addr,b5_window(addr,sa_config[i].value));
    }
/* Register-restore probes: set IIF0 fields to stock pipe values after the
 * sa_config/window writes. */
#ifdef B5_IIF0_REG0_ADDR
    w32(B5_IIF0_REG0_ADDR, B5_IIF0_REG0_VAL); dsb();
#endif
#ifdef B5_IIF0_REG1_ADDR
    w32(B5_IIF0_REG1_ADDR, B5_IIF0_REG1_VAL); dsb();
#endif
#ifdef B5_IIF0_REG2_ADDR
    w32(B5_IIF0_REG2_ADDR, B5_IIF0_REG2_VAL); dsb();
#endif
#ifdef B5_IIF0_REG3_ADDR
    w32(B5_IIF0_REG3_ADDR, B5_IIF0_REG3_VAL); dsb();
#endif
#ifdef B5_IIF0_REG4_ADDR
    w32(B5_IIF0_REG4_ADDR, B5_IIF0_REG4_VAL); dsb();
#endif
#if defined(B5_IIF0_START6) || defined(B5_IIF0_START38)
    /* IIF0 object start (stock 0x637767c0 via stage2 model): top enables
     * our route otherwise leaves at boot state. */
#ifdef B5_IIF0_START38
    w32(0xf3120008U,0x38); w32(0xf3120000U,0x38); w32(0xf3120200U,1);
#else
    w32(0xf3120008U,6); w32(0xf3120000U,6);
#endif
    dsb();
#endif
    w32(0xf3000100,0x1d4); w32(0xf3000104,1); dsb();
    uint32_t busy=0, done=0, peak=0, err=0, seen=0;
    uint32_t captured=0;
#ifndef B5_HS3
    uint32_t initial=r32(TIMER_READ_PA), prev_hash=0;
#endif
    int armed=0;
#if defined(B4_MOVIE) && !defined(B5_CADENCE)
    uint32_t last_start=0;
#endif
#ifdef B5_CADENCE
    uint32_t phase=0, deadline_base=0;
    uint32_t previous_busy=0;

#endif
#ifdef B5_HS3
    captured=hs_capture(p,&err);
    done=captured!=0;
    if(hs_close()) err|=0x100;
    if(!done) err|=1;
#else
    for(unsigned trial=0,misses=0;misses<4U;trial++) {
        struct b5_tx tx={0};
        int keep_gates=0;
        unsigned extra_cycles=0;
        misses++;
        busy=done=peak=seen=0;
        p[0]=p[B5_BYTES/4-1]=UINT32_MAX; dsb();
        if (r32(0xf3000478)==1 && r32(0xf312043c)==0x05ef0b09 &&
            r32(0xf300043c)==0x05ef09d5 && ((b5_overlap && captured && misses==1) || wait_mode1_frame_count_change())) {
#if defined(B4_MOVIE) && !defined(B5_CADENCE)
            if(b5_overlap && captured && misses==1) {
                /* Align the next full-stream request about 4.7 ms before
                 * the second 29.97 Hz edge. Skip a period if USB ran late. */
                uint32_t age=r32(TIMER_READ_PA)-last_start;
                uint32_t target=124000U;
                while(age>target+3000U && target<800000U) target+=66733U;
                while(r32(TIMER_READ_PA)-last_start<target) {}
            }
#endif
            uint32_t a=ISP0_AIF3_BASE;
            if(!armed) {
                if(b5_overlap) {
                    /* One gated upstream trigger per USB-owned slot. */
                    uint32_t base=mode1_dma_pa;
                    s1r_arm_repeat4_addrs(base,base,base,base,12160,2161);
                    armed=1;
                } else {
                    w32(a,2); w32(a+12,0); w32(a+20,0);
                    w32(a+32,mode1_dma_pa); w32(a+36,12160); w32(a+40,0); w32(a+44,2161);
                    for(uint32_t off=0x30;off<=0x44;off+=4) w32(a+off,0);
                    w32(0xf3002000,0xf000); dsb();
                    mode1_writer_may_be_active=1;
                    w32(a,3); dsb();
                }
                w32(0xf3000400,1); camcore_iif0_set_aux_sgc_enable(1);
            } else {
                if(r32(a+4)&0xc0000000U || (r32(0xf3002000)&0xe000U)) {err=1;break;}
                w32(0xf3002000,0x1000); dsb();
            }
#ifdef B5_CADENCE
            if(captured && misses==1) {
#ifdef B4_MOVIE
                unsigned delay=7200U;
#else
                unsigned delay=9000U;
#endif
                while(r32(TIMER_READ_PA)-deadline_base<delay) {}
#ifdef B5_RXCONTROL
                phase=0;
                unsigned skip=(captured-1U)/25U;
                for(unsigned k=0;k<skip;k++) {
                    if((r32(0xf3120310)|r32(0xf3120410)|r32(0xf3000410))&0x10001U) break;
                    b5_submit_upstream();
                    uint32_t start=r32(TIMER_READ_PA);
                    while(!(r32(0xfc0a1210)&0x10000U) && r32(TIMER_READ_PA)-start<92000U) {}
                    if(!(r32(0xfc0a1210)&0x10000U)) break;
                    while((r32(0xfc0a1210)&0x10000U) && r32(TIMER_READ_PA)-start<180000U) {}
                    if(r32(0xfc0a1210)&0x10000U) break;
                    phase+=1U<<16;
                }
#else
                phase=(((r32(TIMER_READ_PA)-deadline_base)/2U)&65535U)<<16;
#endif
            }
#endif
            {
                if(!(r32(0xf3000410)&1)) w32(0xf3000410,1);
                if(!(r32(0xf3120410)&1)) w32(0xf3120410,1);
                if(!(r32(0xf3120310)&1)) w32(0xf3120310,1);
                dsb();
                b5_submit_upstream();
            }
            uint32_t t=r32(TIMER_READ_PA);
            tx.trigger=t;
#ifdef B5_CADENCE
            tx.eof=0;
#endif
#ifdef B5_TICKSCAN
            /* Sample both periods at equal offsets. Bit 14 marks a real
             * sample, bit 15 is decoder active, bits 0..13 are the line. */
#ifdef B4_MOVIE
            const uint32_t tick_period=66733U;
#else
            const uint32_t tick_period=83416U;
#endif
#ifdef B5_MIFSCAN
            /* Alternate full-width observations on successive captures.
             * No address writes. 0xffffffff denotes a missed deadline. */
            const uint16_t offsets[]={0x2134,0x3134,0x2164,0x3164,0x2004,0x3004,0x2410,0x2420};
            unsigned index=(captured-1U)&15U;
            uint32_t ts_off=tick_period/2U+(index&1U)*tick_period;
            int sampled=0;
            tx.tick_cur=tx.tick_prev=0xffffU;
#else
            uint32_t ts_off=tick_period/32U+(captured&7U)*(tick_period/9U);
            tx.tick_prev=tx.tick_cur=0;
#endif
#endif
            while (r32(TIMER_READ_PA)-t<300000U) {
#ifdef B5_TICKSCAN
                uint32_t elapsed=r32(TIMER_READ_PA)-t;
#ifdef B5_MIFSCAN
                if(!sampled && elapsed>=ts_off && elapsed-ts_off<1000U) {
                    uint32_t v=r32(0xf3120000U+offsets[index/2U]);
                    tx.tick_cur=v&65535U;
                    tx.tick_prev=v>>16;
                    sampled=1;
                }
#else
                if(!tx.tick_cur && elapsed>=ts_off && elapsed-ts_off<1000U)
                    tx.tick_cur=0x4000U|((r32(0xf3122410U)&8U)<<12)|(r32(0xf3122420U)&0x3fffU);
                if(!tx.tick_prev && elapsed>=tick_period+ts_off && elapsed-tick_period-ts_off<1000U)
                    tx.tick_prev=0x4000U|((r32(0xf3122410U)&8U)<<12)|(r32(0xf3122420U)&0x3fffU);
#endif
#endif
                uint32_t running=r32(a+4)>>31, off=r32(a+16)-mode1_dma_pa;
                if (running && off<=B5_BYTES && off>peak) peak=off;
                if(running && !busy) {
                    tx.busy_start=r32(TIMER_READ_PA);
#if defined(B4_MOVIE) && !defined(B5_CADENCE)
                    last_start=tx.busy_start;
#endif
#ifdef B5_CADENCE
                    tx.eof=phase|(((tx.busy_start-previous_busy)/16U)&65535U);
                    previous_busy=tx.busy_start;
#endif
                }
                busy|=running;
                if(b5_overlap && running && off<=B5_BYTES && off>34U*12160U) {
                    unsigned limit=(off-34U*12160U)/(B5_ROWS*12160U);
#ifdef B5_CADENCE
                    if(limit>B5_PARTS) limit=B5_PARTS;
#ifdef B5_TICKSCAN
                    /* b5_pump snapshots the header on submission. Defer
                     * until EOF, including when the second sample was missed. */
                    limit=0;
#endif
#else
                    if(limit>=B5_PARTS) limit=B5_PARTS-1;
#endif
                    if(limit>tx.completed && !b5_pump(&tx,captured,limit,0)) {err=1;break;}
                }
#ifdef B4_MOVIE
                const unsigned period=66733U;
#else
                const unsigned period=83416U;
#endif
#if defined(B5_CADENCE) || defined(B4_MOVIE)
                const unsigned retry_after=period/2U;
#else
                /* Normal B5 trigger wait is about 22 ms. */
                const unsigned retry_after=64000U;
#endif
                /* Preserve downstream requests and feed a third sensor cycle
                 * if the second passed IFMT without starting AIF3. */
                if(b5_overlap && !busy && misses==1 && captured && extra_cycles<2 &&
                   r32(TIMER_READ_PA)-t>retry_after+period*extra_cycles &&
                   (r32(0xfc0a1210)&0x10001U)==0x10000U &&
                   (r32(0xf3120410)&0x10001U)==1U &&
                   (r32(0xf3000410)&0x10001U)==1U) {
                    if(!(r32(0xf3120310)&1U)) {w32(0xf3120310,1); dsb();}
                    b5_submit_upstream();
                    extra_cycles++;
                }
                err|=r32(0xf3002000)&0xe000;
                seen|=r32(0xfc0a1410);
                if (err || r32(0x043d6c7c)>=3U) break;
                if (busy && !running) {tx.eof=r32(TIMER_READ_PA);done=1;break;}
            }
            if(done && b5_overlap) {
                uint32_t start=r32(TIMER_READ_PA);
#ifdef B5_CADENCE
                for(unsigned i=0;i<1024;i++) if(p[B5_BYTES/4+i]!=UINT32_MAX) err=1;
                /* Leave pending requests intact during the active-to-idle transition.
                 * The next arm still requires USB completion and both guard checks. */
                deadline_base=tx.eof;
#ifdef B5_IRQ_ACK
                /* Mirror the stock ISP0/IIF0 IRQ handlers: read and write
                 * back both status banks to acknowledge them. */
                w32(0xf3000048U,r32(0xf3000048U)); w32(0xf300004cU,r32(0xf300004cU));
                w32(0xf3120048U,r32(0xf3120048U)); dsb();
#endif
#ifdef B5_IIF0_TOGGLE
                w32(0xf3120410U,0); w32(0xf3120310U,0); dsb();
#endif
#ifndef B5_DFE_TOGGLE
                keep_gates=1;
#endif
                uint32_t drain_ticks=0;
#else
                uint32_t drain_ticks=24000U;
#endif
                while(r32(TIMER_READ_PA)-start<drain_ticks) {
                    if(!b5_pump(&tx,captured,B5_PARTS-1,0)) {err=1;break;}
                }
            } else if(done) delay_us(12000U);
            if(!armed) mode1_writer_may_be_active=!stage0_stop_aif3();
            if(!keep_gates || err)
            {w32(0xf3000410,0); w32(0xf3120410,0); w32(0xf3120310,0);}
            if(!armed) {w32(0xf3000400,0); camcore_iif0_set_aux_sgc_enable(0);}
        }
        if(!done && trial<3) {
            prints("B5 idle tcnt="); print_hex8(r32(0xfc0a7044));
            prints(" status=");print_hex8(r32(0xfc0ad610)); prints("\n");
        }
        if(!keep_gates || err)
        {w32(0xfc0a1210,0); w32(0xfc0a1310,0); w32(0xfc0a1410,0); w32(0xfc0ad610,0); dsb();}
        int aif_active=mode1_writer_may_be_active;
        if(tx.queued!=tx.completed) mode1_writer_may_be_active=1;
        if(aif_active || err) break;
        if(tx.queued && (!done || p[0]==UINT32_MAX || p[B5_BYTES/4-1]==UINT32_MAX)) {err=1;break;}
        if(done && p[0]!=UINT32_MAX && p[B5_BYTES/4-1]!=UINT32_MAX) {
            uint32_t hash=2166136261U;
            if(b5_usb<0) for(unsigned j=0;j<B5_BYTES/4;j+=9973) hash=(hash^p[j])*16777619U;
            if(b5_usb<0) {
                prints("B5 sample trial=");print_dec(trial);prints(" ticks=");print_dec(r32(TIMER_READ_PA)-initial);
                prints(" hash=");print_hex8(hash);prints("\n");
            }
            if(b5_usb<0 && captured && hash==prev_hash) {err=1; break;}
#ifndef B5_CADENCE
            for(unsigned i=0;i<1024;i++) if(p[B5_BYTES/4+i]!=UINT32_MAX) err=1;
#endif
            if(err) break;
            prev_hash=hash;
            if(b5_usb>=0) {
                mode1_writer_may_be_active=1;
                if(!b5_pump(&tx,captured,B5_PARTS,1)) {err=1;break;}
                mode1_writer_may_be_active=0;
            }
            captured++;
#if defined(B5_CADENCE) || defined(B5_BOUNDED)
            if(captured==101U) break;
#endif
            misses=0;
            if(b5_usb<0 && captured>=(b5_burst?6U:1U)) break;
        }
    }
#endif
    if(armed) {
        w32(0xfc0a1210,0); w32(0xfc0a1310,0); w32(0xfc0a1410,0); w32(0xfc0ad610,0);
        w32(0xf3000410,0); w32(0xf3120410,0); w32(0xf3120310,0); dsb();
        if(!stage0_stop_aif3()) mode1_writer_may_be_active=1;
        w32(0xf3000400,0); camcore_iif0_set_aux_sgc_enable(0); dsb();
    }
    if(captured<(b5_burst?6U:1U)) err=1;
    w32(0xfc0a1400,0); dsb();
    w32(0xfc0a3214,sif);
    for(unsigned i=ND;i;i--) w32(b5_dec[i-1][0],dec_old[i-1]);
    if (extra) w32(DFE_TOP_CORE_EN_CLR,extra);
    w32(0xf3000100,gates&0x1d5);
    for(unsigned i=N;i;i--) w32(sa_config[i-1].addr,saved[i-1]);
    dsb();
    prints("B5 tcnt=");print_hex8(r32(0xfc0a7044));prints("\n");
    prints("B5 busy=");print_dec(busy);prints(" done=");print_dec(done);
    prints(" peak=");print_dec(peak);prints(" err=");print_hex8(err);
    prints(" zpd=");print_hex8(seen);prints(" bof=");print_hex8(r32(DFE_LNKSGC_BOF));
    prints(" ifmt=");print_hex8(dfe_ifmt_read_frame_count());prints("\n");
    if (mode1_writer_may_be_active) return 4;
    if (!(func&8)) w32(0xf3000004,8);
    if (!(clk&8)) w32(0xf300000c,8);
    dsb();
    for(unsigned i=0;i<1024;i++) if(p[B5_BYTES/4+i]!=UINT32_MAX) return 4;
    prints("B5 head=");print_hex8(p[0]);prints(" mid=");print_hex8(p[B5_BYTES/8]);
    prints(" end=");print_hex8(p[B5_BYTES/4-1]);prints("\n");
    if (!done || err || p[0]==UINT32_MAX || p[B5_BYTES/4-1]==UINT32_MAX) return 4;
    uint32_t max=0;
    for(unsigned i=0;i<B5_BYTES/4;i+=509) {
        uint32_t v=p[i]&65535U;
        if(v>max) max=v;
    }
    prints("B5 stats max="); print_dec(max); prints("\n");
    return 0;
}
