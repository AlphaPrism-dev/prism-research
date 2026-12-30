// SPDX-License-Identifier: GPL-2.0
/* Experimental B5 transport envelope. Repeat descriptors only for the gated overlap experiment. */
static int b5_frame_requested, b5_burst;
#ifdef B5_ISP_CROP
#define B5_BYTES (3840U*2162U*2U)
#else
#define B5_BYTES (6080U*2162U*2U)
#endif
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
#ifndef B5_W
#define B5_W 3840U
#endif
#ifndef B5_H
#define B5_H 2160U
#endif
#define B5_XOFF ((3840U-B5_W)/2U)
#define B5_YOFF ((2160U-B5_H)/2U)
#ifndef B5_ROWS
#define B5_ROWS 15U
#endif
#ifdef B5_CADENCE
/* Diagnostic only: run full DMA, return the first strip during DMA. */
enum { B5_PARTS=1, B5_LINE=(B5_W*2U) };
#else
enum { B5_PARTS=(B5_H+B5_ROWS-1U)/B5_ROWS, B5_LINE=(B5_W*2U) };
#endif
_Static_assert(B5_W<=3840U && B5_H<=2160U && !(B5_W&1U) && !(B5_H&1U) && !(B5_XOFF&1U) && !(B5_YOFF&1U), "B5 crop geometry");
_Static_assert(B5_ROWS<=RAW_MAX_EXTENTS || (B5_H%B5_ROWS)==0U, "B5 geometry");
#ifdef B5_ISP_CROP
#define B5_DMA_STRIDE 7680U
#define B5_ISP_W0 0x011c0164U
#define B5_ISP_W1 0x04db09d5U
#define B5_CROP_X0 0U
#define B5_ROW_OFF 0U
#else
#define B5_DMA_STRIDE 12160U
#define B5_ISP_W0 0x00000164U
#define B5_ISP_W1 0x05ef09d5U
#define B5_CROP_X0 1136U
#define B5_ROW_OFF 1U
#endif
_Static_assert((B5_ROW_OFF+B5_YOFF+B5_H)*B5_DMA_STRIDE+(B5_CROP_X0+B5_XOFF)*2U<=B5_BYTES+B5_DMA_STRIDE, "B5 crop bounds");
#ifndef B5_HS3
struct b5_tx { unsigned queued, completed; uint32_t trigger, busy_start, eof; uint32_t tick_prev, tick_cur; };
static int b5_queue_strip(uint32_t id, uint32_t dma_pa, const struct b5_tx *hdr_tx, struct b5_tx *tx) {
    unsigned queued=tx->queued;
    struct raw_usb3_frame_desc d={0};
    d.uid=(uint64_t)B5_PARTS*id+queued+1;
    d.frame_id=id;
#ifdef B5_CADENCE
#ifdef B5_TICKSCAN
    d.reserved=hdr_tx->tick_cur | (hdr_tx->tick_prev<<16);
#else
    d.reserved=hdr_tx->eof;
#endif
#else
    /* Last strip always follows EOF. Pack wait and busy in us. */
    if(b5_overlap && hdr_tx->eof && queued==B5_PARTS-1)
        d.reserved=(((hdr_tx->busy_start-hdr_tx->trigger)/4U)<<16) |
                   (((hdr_tx->eof-hdr_tx->busy_start)/4U)&65535U);
#endif
    d.width=B5_W;
    d.height=B5_ROWS;
    d.payload_len=B5_ROWS*B5_LINE;
#ifdef B5_CADENCE
    d.flags=((dfe_sgc0_read_counters().frames&255U)<<8) |
            ((dfe_ifmt_read_frame_count()&127U)<<1);
#else
    d.flags=queued<<1;
#endif
    d.format=RAW_FORMAT_BAYER12_W0;
    if(B5_ROWS>RAW_MAX_EXTENTS) {
        d.n_extents=1U;
        d.ext[0].phys_addr=dma_pa+(B5_ROW_OFF+B5_YOFF)*B5_DMA_STRIDE+queued*B5_ROWS*B5_LINE;
        d.ext[0].length=B5_ROWS*B5_LINE;
    } else {
        d.n_extents=B5_ROWS;
        for(unsigned j=0;j<B5_ROWS;j++) {
            /* Pad the final transfer with the last owned line. */
            unsigned row=B5_YOFF+queued*B5_ROWS+j;
            if(row>=B5_YOFF+B5_H) row=B5_YOFF+B5_H-1U;
            d.ext[j].phys_addr=dma_pa+(B5_ROW_OFF+row)*B5_DMA_STRIDE+(B5_CROP_X0+B5_XOFF)*2;
            d.ext[j].length=B5_LINE;
        }
    }
    if(sys_call3(SYS_ioctl,b5_usb,RAW_IOC_QUEUE_FRAME,(uint32_t)(uintptr_t)&d)<0) return 0;
    tx->queued++;
    return 1;
}

static int b5_pump(struct b5_tx *tx, uint32_t id, unsigned limit, int drain) {
    uint32_t progress=drain?r32(TIMER_READ_PA):0;
    while(tx->completed<limit) {
        while(tx->queued<limit && tx->queued<tx->completed+8) {
            if(!b5_queue_strip(id,mode1_dma_pa,tx,tx)) return 0;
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
    }
    return 1;
}

#ifndef B5_CADENCE
static uint16_t b5_slot2_handle;
static uint32_t b5_slot2_pa, b5_slot2_map, b5_slot2_size;
static volatile uint32_t *b5_slot2_words;

static int b5_slot2_open(void) {
    int (*alloc)(void *,struct dmm_completion *,uint32_t,uint16_t,uint32_t)=
        dlsym(dmm_library,"_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj");
    if(!alloc || !dmm_handle) return 0;
    struct dmm_completion c={0};
    int rc=alloc(&dmm_channel,&c,0x347,1,0);
    prints("B5 slot2 status=");print_hex8(c.status);prints(" size=");print_hex8(c.size);
    prints(" addr=");print_hex8(c.address);prints("\n");
    if(rc || c.command!=0x8001 || c.type!=0x347 || c.queue!=(uint16_t)dmm_channel.reply_queue ||
       c.status || !c.handle || c.handle==UINT16_MAX || c.handle==dmm_handle) return 0;
    b5_slot2_handle=c.handle;
    b5_slot2_pa=c.address;
    if(c.extent_count!=1 || b5_slot2_pa<4096 || b5_slot2_pa>=0x40000000 || (b5_slot2_pa&7) ||
       c.size<B5_BYTES+4096 || c.size>0x40000000-b5_slot2_pa ||
       (b5_slot2_pa<mode1_dma_pa+BAYER_M37_BYTES && mode1_dma_pa<b5_slot2_pa+c.size)) return 0;
    int fd=sys_call2(SYS_open,(uint32_t)(uintptr_t)"/dev/mem",O_RDWR_SYNC);
    if(fd<0) return 0;
    uint32_t size=((b5_slot2_pa&4095)+B5_BYTES+8191)&~4095U;
    int32_t m=sys_call6(SYS_mmap2,0,size,PROT_RW,MAP_SHARED,fd,b5_slot2_pa>>12);
    sys_call1(SYS_close,fd);
    if(m<0 && m>=-4095) return 0;
    b5_slot2_map=m; b5_slot2_size=size;
    b5_slot2_words=(volatile uint32_t *)(uintptr_t)(b5_slot2_map+(b5_slot2_pa&4095));
    for(unsigned j=0;j<B5_BYTES/4+1024;j++) b5_slot2_words[j]=UINT32_MAX;
    dsb();
    return 1;
}

static int b5_slot2_close(void) {
    int bad=0;
    if(b5_slot2_size && sys_call2(SYS_munmap,b5_slot2_map,b5_slot2_size)<0) bad=1;
    b5_slot2_size=0; b5_slot2_map=0; b5_slot2_words=0;
    if(b5_slot2_handle && !mode1_writer_may_be_active) {
        struct dmm_completion c={0};
        if(dmm_free(&dmm_channel,&c,b5_slot2_handle,2) || c.command!=0x8004 || c.status ||
           c.handle!=b5_slot2_handle || c.queue!=(uint16_t)dmm_channel.reply_queue) bad=1;
        b5_slot2_handle=0;
        prints("B5 slot2 free bad="); print_dec(bad); prints("\n");
    }
    return bad || mode1_writer_may_be_active;
}

#define B5_PACK_OFF  0x01920000U
#define B5_UCODE_OFF 0x02f00000U
static volatile uint32_t *b5_pl_regs;
static uint32_t b5_pl_maps[3], b5_pl_ch;

static void b5_pl330_emit(volatile uint8_t *p, uint32_t src_pa, uint32_t dst_pa) {
    const uint32_t ccr=0x009dc277U;
    uint32_t i=0;
    p[i++]=0xbc; p[i++]=0x00;
    p[i++]=(uint8_t)(src_pa&0xffU); p[i++]=(uint8_t)((src_pa>>8)&0xffU);
    p[i++]=(uint8_t)((src_pa>>16)&0xffU); p[i++]=(uint8_t)((src_pa>>24)&0xffU);
    p[i++]=0xbc; p[i++]=0x02;
    p[i++]=(uint8_t)(dst_pa&0xffU); p[i++]=(uint8_t)((dst_pa>>8)&0xffU);
    p[i++]=(uint8_t)((dst_pa>>16)&0xffU); p[i++]=(uint8_t)((dst_pa>>24)&0xffU);
    p[i++]=0xbc; p[i++]=0x01;
    p[i++]=(uint8_t)(ccr&0xffU); p[i++]=(uint8_t)((ccr>>8)&0xffU);
    p[i++]=(uint8_t)((ccr>>16)&0xffU); p[i++]=(uint8_t)((ccr>>24)&0xffU);
#ifndef B5_PL330_BLOCKS
#define B5_PL330_BLOCKS 9
#endif
    for(int b=0;b<B5_PL330_BLOCKS;b++) {
        p[i++]=0x20; p[i++]=239;
        p[i++]=0x22; p[i++]=119;
        p[i++]=0x04;
        p[i++]=0x08;
        p[i++]=0x3c; p[i++]=2;
        p[i++]=0x54; p[i++]=0x80; p[i++]=0x11;
        p[i++]=0x38; p[i++]=9;
        p[i++]=0x13;
    }
    p[i++]=0x00;
    dsb();
}

static int b5_pl330_open(uint32_t s0_pa, uint32_t s1_pa) {
    int fd=sys_call2(SYS_open,(uint32_t)(uintptr_t)"/dev/mem",O_RDWR_SYNC);
    if(fd<0) return 0;
    int32_t m0=sys_call6(SYS_mmap2,0,0x1000U,PROT_RW,MAP_SHARED,fd,0xf0030U);
    int32_t m1=sys_call6(SYS_mmap2,0,0x1000U,PROT_RW,MAP_SHARED,fd,(s0_pa+B5_UCODE_OFF)>>12);
    int32_t m2=sys_call6(SYS_mmap2,0,0x1000U,PROT_RW,MAP_SHARED,fd,(s1_pa+B5_UCODE_OFF)>>12);
    sys_call1(SYS_close,fd);
    if(m0<0 && m0>=-4095) return 0;
    if(m1<0 && m1>=-4095) return 0;
    if(m2<0 && m2>=-4095) return 0;
    b5_pl_maps[0]=(uint32_t)m0; b5_pl_maps[1]=(uint32_t)m1; b5_pl_maps[2]=(uint32_t)m2;
    b5_pl_regs=(volatile uint32_t *)(uintptr_t)m0;
    if(b5_pl_regs[0xd00/4]&1U) return 0;
    b5_pl_ch=4U;
    for(uint32_t c=4U;c-->0;) {
        if((b5_pl_regs[(0x100U+c*8U)/4]&0xfU)==0U) { b5_pl_ch=c; break; }
    }
    if(b5_pl_ch>=4U) return 0;
    b5_pl330_emit((volatile uint8_t *)(uintptr_t)(m1+((s0_pa+B5_UCODE_OFF)&4095U)),
                  s0_pa+12160U+1136U*2U, s0_pa+B5_PACK_OFF);
    b5_pl330_emit((volatile uint8_t *)(uintptr_t)(m2+((s1_pa+B5_UCODE_OFF)&4095U)),
                  s1_pa+12160U+1136U*2U, s1_pa+B5_PACK_OFF);
    return 1;
}

static void b5_pl330_start(uint32_t ucode_pa) {
    b5_pl_regs[0xd08/4]=(0xa2U<<16)|(b5_pl_ch<<24)|(b5_pl_ch<<8);
    b5_pl_regs[0xd0c/4]=ucode_pa;
    dsb();
    b5_pl_regs[0xd04/4]=0U;
    dsb();
}

static int b5_pl330_wait(void) {
    uint32_t t0=r32(TIMER_READ_PA);
    while((b5_pl_regs[(0x100U+b5_pl_ch*8U)/4]&0xfU)!=0U) {
        if(r32(TIMER_READ_PA)-t0>1000000U) return 0;
    }
    return (b5_pl_regs[0x034/4]==0U);
}

static void b5_pl330_close(void) {
    for(unsigned i=0;i<3U;i++) {
        if(b5_pl_maps[i]) sys_call2(SYS_munmap,b5_pl_maps[i],0x1000U);
        b5_pl_maps[i]=0;
    }
    b5_pl_regs=0;
}

static int b5_pump_dual(struct b5_tx *prev, uint32_t prev_id, uint32_t prev_pa, int *has_prev,
                        struct b5_tx *cur, uint32_t cur_id, uint32_t cur_pa, unsigned cur_limit,
                        int drain_prev, int drain_cur) {
    uint32_t progress=(drain_prev || drain_cur)?r32(TIMER_READ_PA):0;
    for(;;) {
        unsigned inflight=(*has_prev?(prev->queued-prev->completed):0U)+
                          (cur?(cur->queued-cur->completed):0U);
        while(*has_prev && prev->queued<B5_PARTS && inflight<8U) {
            if(!b5_queue_strip(prev_id,prev_pa,prev,prev)) return 0;
            inflight++;
        }
        while((!*has_prev || prev->queued==B5_PARTS) && cur && cur->queued<cur_limit && inflight<8U) {
            if(!b5_queue_strip(cur_id,cur_pa,cur,cur)) return 0;
            inflight++;
        }
        int blocking=(drain_prev && *has_prev) || (drain_cur && cur && cur->completed<cur_limit);
        if(!blocking && !inflight) return 1;
        struct raw_usb3_wait_req w={0};
        w.timeout_ms=blocking?50U:0U;
        if(sys_call3(SYS_ioctl,b5_usb,RAW_IOC_WAIT_DONE,(uint32_t)(uintptr_t)&w)<0) return 0;
        if(!w.got_one) {
            if(!blocking) return 1;
            if(r32(TIMER_READ_PA)-progress>=4000000U) return 0;
            continue;
        }
        struct b5_tx *dst=*has_prev?prev:cur;
        uint32_t dst_id=*has_prev?prev_id:cur_id;
        if(!dst || w.done.uid!=(uint64_t)B5_PARTS*dst_id+dst->completed+1 ||
           w.done.frame_id!=dst_id || w.done.status || w.done.bytes_sent!=64+B5_ROWS*B5_LINE)
            return 0;
        dst->completed++;
        if(*has_prev && dst==prev && prev->completed==B5_PARTS) *has_prev=0;
        if(blocking) progress=r32(TIMER_READ_PA);
    }
}
#endif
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
#ifdef B5_SHORT_V
    const uint32_t sv = (uint32_t)B5_SHORT_V;
#else
    const uint32_t sv = 2825U;
#endif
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
    if (addr==0xf3120364) return (sv<<16)|1U;
#endif
    /* Preserve all 1520 groups and two extra rows for phase alignment. */
    switch (addr) {
#ifndef B5_PIPE_IIF0
    case 0xf3120320: return (0x05f7U<<16)|(sv+1U);
    case 0xf312032c: case 0xf3120334: return (0x05efU<<16)|sv;
    case 0xf3120338: return 0;
    case 0xf312033c: return 0x00070008;
    case 0xf312034c: return 8;
    case 0xf3120358: return 0;
    case 0xf312035c: return 0x5f7;
    case 0xf3120420: return (0x05ffU<<16)|(sv+1U);
    case 0xf312042c: case 0xf312043c: case 0xf3120444: return (0x05efU<<16)|sv;
    case 0xf3120450: return (0x05fbU<<16)|(sv+1U);
    case 0xf3120484: return 0x5ef;
#endif
#ifndef B5_PIPE_ISP0
    case 0xf3000420: return (0x05ffU<<16)|(sv+4U);
    case 0xf300042c: return (0x05efU<<16)|sv;
    case 0xf3000430: case 0xf3000438: case 0xf3000440:
    case 0xf3000448: case 0xf3000458: return B5_ISP_W0;
    case 0xf3000434: case 0xf300043c: case 0xf3000444:
    case 0xf300044c: case 0xf300045c: return B5_ISP_W1;
    case 0xf3000454: return (0x05f8U<<16)|(sv+4U);
    case 0xf3000450: return (0x05baU<<16)|(sv+2U);
#ifdef B5_SHORT_V
    case 0xf3000490: return (0x02edU<<16)|(sv+4U);
    case 0xf300048c: return sv+4U;
#endif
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
    uint32_t extra_bits=BIT(3)
#ifdef B5_STOCK_AIF4
        |0x3080U
#endif
        ;
    uint32_t extra=extra_bits&~r32(DFE_TOP_CORE_EN_SET);
    w32(DFE_TOP_CORE_EN_SET, BIT(3)); dsb();
#ifdef B5_STOCK_AIF4
    for (unsigned i=0;i<sizeof b5_aif4_writes/sizeof b5_aif4_writes[0];i++)
        w32(b5_aif4_writes[i][0],b5_aif4_writes[i][1]);
    dsb();
#endif
#ifdef B5_STOCK_ZPD
    for (unsigned i=0;i<sizeof b5_zpd_writes/sizeof b5_zpd_writes[0];i++)
        w32(b5_zpd_writes[i][0],b5_zpd_writes[i][1]);
    dsb();
#endif
#ifdef B5_STOCK_LUT
    for (unsigned i=0;i<sizeof b5_lut_writes/sizeof b5_lut_writes[0];i++)
        w32(b5_lut_writes[i][0],b5_lut_writes[i][1]);
    dsb();
#endif
    w32(0xfc0a1400,1);
    uint32_t sif=r32(0xfc0a3214);
    w32(0xfc0a3214,0x200000);
    w32(0xfc0a3008,0x100); dsb(); w32(0xfc0a3008,0); dsb();
    for (unsigned i=0;i<sizeof b5_windows/sizeof b5_windows[0];i++)
        w32(0xfc0a0000+b5_windows[i][0],b5_windows[i][1]);
#ifdef B5_SHORT_DFE
    {
        const uint32_t dv = (uint32_t)B5_SHORT_DFE;
        w32(0xfc0a1224U, dv+16U);
        w32(0xfc0a1320U, (0x064fU<<16)|(dv+10U));
        w32(0xfc0a1420U, (0x064eU<<16)|(dv+10U));
        w32(0xfc0a1434U, (0x05efU<<16)|(dv+10U));
        w32(0xfc0a143cU, (0x05efU<<16)|(dv+5U));
        w32(0xfc0ad620U, (0x05f0U<<16)|(dv+5U));
        w32(0xfc0ad62cU, (0x05efU<<16)|(dv+5U));
        w32(0xfc0ad63cU, (0x3ffeU<<16)|(dv+3U));
        w32(0xfc0a7018U, 760U*(dv+3U));
    }
#endif
    dsb();
    w32(0xf3000008,8); dsb(); w32(0xf3000000,8); dsb();
    enum { ND=sizeof b5_dec/sizeof b5_dec[0] };
    uint32_t dec_old[ND];
    for(unsigned i=0;i<ND;i++) dec_old[i]=r32(b5_dec[i][0]);
    for(unsigned i=0;i<ND;i++) w32(b5_dec[i][0],b5_dec[i][1]);
#ifdef B5_SHORT_V
    w32(0xf3122418U, (0x05efU<<16)|(uint32_t)B5_SHORT_V);
#endif
#ifdef B5_DEC2404_1
    /* Decoder vtable slot 8 writes +2404=1 for modes other than 2/5. */
    w32(0xf3122404U,1);
#endif
    dsb();
    prints("B5 dec=");print_hex8(r32(0xf3122004));prints(" hv=");
    print_hex8(r32(0xf3122418));prints(" old_bypass=");print_hex8(dec_old[2]);
    prints(" crg=");print_hex8(r32(0xf2a01140));prints(":");print_hex8(r32(0xf2a01180));
    prints(":");print_hex8(r32(0xf2a32190));prints(" arb=");print_hex8(r32(0xf2804114));
    prints(" sgc26c=");print_hex8(r32(0xf312026c));prints("\n");
    for (unsigned i=0;i<N;i++) {
        uint32_t addr=sa_config[i].addr;
        saved[i]=r32(addr);
        w32(addr,b5_window(addr,sa_config[i].value));
    }
    uint32_t sgc1_sync_old=r32(CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE));
    w32(CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE), 0x00000100U); dsb();
/* Register-restore probes: set IIF0/CamCore/ARB fields and restore on exit. */
    uint32_t reg_old[5]={0};
    (void)reg_old;
#ifdef B5_IIF0_REG0_ADDR
    reg_old[0]=r32(B5_IIF0_REG0_ADDR); w32(B5_IIF0_REG0_ADDR, B5_IIF0_REG0_VAL); dsb();
#endif
#ifdef B5_IIF0_REG1_ADDR
    reg_old[1]=r32(B5_IIF0_REG1_ADDR); w32(B5_IIF0_REG1_ADDR, B5_IIF0_REG1_VAL); dsb();
#endif
#ifdef B5_IIF0_REG2_ADDR
    reg_old[2]=r32(B5_IIF0_REG2_ADDR); w32(B5_IIF0_REG2_ADDR, B5_IIF0_REG2_VAL); dsb();
#endif
#ifdef B5_IIF0_REG3_ADDR
    reg_old[3]=r32(B5_IIF0_REG3_ADDR); w32(B5_IIF0_REG3_ADDR, B5_IIF0_REG3_VAL); dsb();
#endif
#ifdef B5_IIF0_REG4_ADDR
    reg_old[4]=r32(B5_IIF0_REG4_ADDR); w32(B5_IIF0_REG4_ADDR, B5_IIF0_REG4_VAL); dsb();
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
#if !defined(B5_HS3) && !defined(B5_CADENCE)
    int slot2_open=0, use_pl330=0;
    if(b5_overlap && b5_usb>=0) {
        if(!b5_slot2_open()) { b5_slot2_close(); return 4; }
        slot2_open=1;
#ifndef B5_ISP_CROP
        if(B5_ROWS>RAW_MAX_EXTENTS) {
            if(!b5_pl330_open(mode1_dma_pa, b5_slot2_pa)) {
                b5_pl330_close(); b5_slot2_close(); return 4;
            }
            use_pl330=1;
        }
#endif
    }
    uint32_t slot_pa[2]={mode1_dma_pa, slot2_open?b5_slot2_pa:mode1_dma_pa};
    uint32_t packed_pa[2]={slot_pa[0]+B5_PACK_OFF, slot_pa[1]+B5_PACK_OFF};
    volatile uint32_t *slot_va[2]={p, slot2_open?b5_slot2_words:p};
    struct b5_tx prev_tx={0}, pack_tx={0};
    uint32_t prev_id=0, pack_id=0;
    int has_prev=0, has_pack=0, pack_pending=0;
#endif
    struct b5_tx tx={0};
    uint32_t fail_stage=0;
    for(unsigned trial=0,misses=0;misses<4U;trial++) {
        tx=(struct b5_tx){0};
        int keep_gates=0;
        unsigned extra_cycles=0;
#if !defined(B5_HS3) && !defined(B5_CADENCE)
        unsigned cur_slot=slot2_open?(captured&1U):0U;
        uint32_t cur_pa=slot_pa[cur_slot];
        volatile uint32_t *cur_p=slot_va[cur_slot];
#else
        uint32_t cur_pa=mode1_dma_pa;
        volatile uint32_t *cur_p=p;
#endif
        misses++;
        busy=done=peak=seen=0;
        cur_p[0]=cur_p[B5_BYTES/4-1]=UINT32_MAX; dsb();
        if (r32(0xf3000478)==1 && r32(0xf312043c)==0x05ef0b09 &&
            r32(0xf300043c)==B5_ISP_W1 && (((b5_overlap || use_pl330) && captured && misses==1) || wait_mode1_frame_count_change())) {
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
                if(b5_overlap || use_pl330) {
#if !defined(B5_HS3) && !defined(B5_CADENCE)
                    s1r_arm_repeat4_addrs(slot_pa[0],slot_pa[1],slot_pa[0],slot_pa[1],B5_DMA_STRIDE,2161);
#else
                    uint32_t base=mode1_dma_pa;
                    s1r_arm_repeat4_addrs(base,base,base,base,B5_DMA_STRIDE,2161);
#endif
                    armed=1;
                } else {
                    w32(a,2); w32(a+12,0); w32(a+20,0);
                    w32(a+32,mode1_dma_pa); w32(a+36,B5_DMA_STRIDE); w32(a+40,0); w32(a+44,2161);
                    for(uint32_t off=0x30;off<=0x44;off+=4) w32(a+off,0);
                    w32(0xf3002000,0xf000); dsb();
                    mode1_writer_may_be_active=1;
                    w32(a,3); dsb();
                }
                w32(0xf3000400,1); camcore_iif0_set_aux_sgc_enable(1);
            } else {
                if(r32(a+4)&0xc0000000U || (r32(0xf3002000)&0xe000U)) {fail_stage=1;err=1;break;}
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
                uint32_t running=r32(a+4)>>31, off=r32(a+16)-cur_pa;
                if (running && off<=B5_BYTES && off>peak) peak=off;
                if(running && !busy) {
                    tx.busy_start=r32(TIMER_READ_PA);
                    if(use_pl330 && pack_pending) {
                        b5_pl330_start(slot_pa[pack_id&1U]+B5_UCODE_OFF);
                        pack_pending=0;
                    }
#if defined(B4_MOVIE) && !defined(B5_CADENCE)
                    last_start=tx.busy_start;
#endif
#ifdef B5_CADENCE
                    tx.eof=phase|(((tx.busy_start-previous_busy)/16U)&65535U);
                    previous_busy=tx.busy_start;
#endif
                }
                busy|=running;
                if(b5_overlap) {
                    unsigned limit=0;
                    if(B5_ROWS<=RAW_MAX_EXTENTS && running && off<=B5_BYTES && off>(34U+B5_YOFF)*B5_DMA_STRIDE) {
                        limit=(off-(34U+B5_YOFF)*B5_DMA_STRIDE)/(B5_ROWS*B5_DMA_STRIDE);
#ifdef B5_CADENCE
                        if(limit>B5_PARTS) limit=B5_PARTS;
#ifdef B5_TICKSCAN
                        limit=0;
#endif
#else
                        if(limit>=B5_PARTS) limit=B5_PARTS-1;
#endif
                    }
#ifdef B5_CADENCE
                    if(limit>tx.completed && !b5_pump(&tx,captured,limit,0)) {err=1;break;}
#else
                    if(use_pl330) {
                        unsigned plim=0;
                        if(has_pack && !pack_pending) {
                            if((b5_pl_regs[(0x100U+b5_pl_ch*8U)/4]&0xfU)==0U) {
                                plim=B5_PARTS;
                            } else {
                                uint32_t dar=b5_pl_regs[(0x404U+b5_pl_ch*0x20U)/4];
                                uint32_t p0=packed_pa[pack_id&1U];
                                if(dar>=p0 && dar<=p0+2160U*B5_LINE) {
                                    plim=(dar-p0)/(B5_ROWS*B5_LINE);
                                    if(plim>=B5_PARTS) plim=B5_PARTS-1U;
                                }
                            }
                        }
                        if(has_prev || (has_pack && plim>pack_tx.completed)) {
                            if(!b5_pump_dual(&prev_tx,prev_id,packed_pa[prev_id&1U],&has_prev,
                                             has_pack?&pack_tx:0,pack_id,packed_pa[pack_id&1U],
                                             plim,0,0)) {fail_stage=2;err=1;break;}
                        }
                    } else if(has_prev || limit>tx.completed) {
                        if(!b5_pump_dual(&prev_tx,prev_id,slot_pa[prev_id&1U],&has_prev,
                                         &tx,captured,cur_pa,limit,0,0)) {err=1;break;}
                    }
#endif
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
                if (err || r32(0x043d6c7c)>=3U) {fail_stage=3;break;}
                if (busy && !running) {tx.eof=r32(TIMER_READ_PA);done=1;break;}
            }
            if(done && (b5_overlap || use_pl330)) {
                uint32_t start=r32(TIMER_READ_PA);
#ifndef B5_CADENCE
                int is_last=(b5_usb<0 && captured+1U>=(b5_burst?6U:1U));
#ifdef B5_BOUNDED
                if(b5_usb>=0 && captured+1U==101U) is_last=1;
#endif
                if(slot2_open && !is_last) {
                    keep_gates=1;
                } else if(!slot2_open) {
                    uint32_t drain_ticks=24000U;
                    while(r32(TIMER_READ_PA)-start<drain_ticks) {
                        if(!b5_pump(&tx,captured,B5_PARTS-1,0)) {err=1;break;}
                    }
                }
#else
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
                while(r32(TIMER_READ_PA)-start<drain_ticks) {
                    if(!b5_pump(&tx,captured,B5_PARTS-1,0)) {err=1;break;}
                }
#endif
            } else if(done) delay_us(12000U);
            if(!armed) mode1_writer_may_be_active=!stage0_stop_aif3();
            if(!done && (r32(ISP0_AIF3_BASE+4)&(1U<<31))) {
                uint32_t wt=r32(TIMER_READ_PA);
                while((r32(ISP0_AIF3_BASE+4)&(1U<<31)) && r32(TIMER_READ_PA)-wt<100000U) {}
            }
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
        if(
#if !defined(B5_HS3) && !defined(B5_CADENCE)
           !slot2_open &&
#endif
           tx.queued!=tx.completed) mode1_writer_may_be_active=1;
        if(aif_active || err) { if(!fail_stage) fail_stage=6; break; }
        if(tx.queued && (!done || cur_p[0]==UINT32_MAX || cur_p[B5_BYTES/4-1]==UINT32_MAX)) {fail_stage=7;err=1;break;}
        if(done && cur_p[0]!=UINT32_MAX && cur_p[B5_BYTES/4-1]!=UINT32_MAX) {
            uint32_t hash=2166136261U;
            if(b5_usb<0) for(unsigned j=0;j<B5_BYTES/4;j+=9973) hash=(hash^cur_p[j])*16777619U;
            if(b5_usb<0 && use_pl330) {
                if(has_pack) {
                    if(pack_pending) { b5_pl330_start(slot_pa[pack_id&1U]+B5_UCODE_OFF); pack_pending=0; }
                    if(!b5_pl330_wait()) { fail_stage=4; err=1; break; }
                    prints("PL330 done id="); print_dec(pack_id);
                    prints(" fsrc="); print_hex8(b5_pl_regs[0x034/4]); prints("\n");
                }
                pack_id=captured; has_pack=1; pack_pending=1;
            }
            if(b5_usb<0) {
                prints("B5 sample trial=");print_dec(trial);prints(" ticks=");print_dec(r32(TIMER_READ_PA)-initial);
                prints(" start=");print_dec(tx.busy_start-initial);
                prints(" eof=");print_dec(tx.eof-initial);
                prints(" hash=");print_hex8(hash);prints(" r2000=");print_hex8(r32(0xf3002000));prints("\n");
            }
            if(b5_usb<0 && captured && hash==prev_hash) {err=1; break;}
#ifndef B5_CADENCE
            for(unsigned i=0;i<1024;i+=(slot2_open?16U:1U)) if(cur_p[B5_BYTES/4+i]!=UINT32_MAX) err=1;
#endif
            if(err) break;
            prev_hash=hash;
            if(b5_usb>=0) {
#if !defined(B5_HS3) && !defined(B5_CADENCE)
                if(use_pl330) {
                    if(has_pack) {
                        if(pack_pending) { b5_pl330_start(slot_pa[pack_id&1U]+B5_UCODE_OFF); pack_pending=0; }
                        if(!b5_pl330_wait()) {fail_stage=4;err=1;break;}
                    }
                    if(has_prev && !b5_pump_dual(&prev_tx,prev_id,packed_pa[prev_id&1U],&has_prev,
                                                 has_pack?&pack_tx:0,pack_id,packed_pa[pack_id&1U],
                                                 B5_PARTS,1,0)) {fail_stage=5;err=1;break;}
                    if(has_pack) {
                        if(pack_tx.completed<B5_PARTS) {
                            prev_tx=pack_tx; prev_id=pack_id; has_prev=1;
                        }
                        pack_tx=(struct b5_tx){0};
                    }
                    pack_id=captured; has_pack=1; pack_pending=1;
                    pack_tx.trigger=tx.trigger; pack_tx.busy_start=tx.busy_start; pack_tx.eof=tx.eof;
                    tx=(struct b5_tx){0};
                    if(has_prev && !b5_pump_dual(&prev_tx,prev_id,packed_pa[prev_id&1U],&has_prev,
                                                 0,0,0,0,0,0)) {err=1;break;}
                } else if(slot2_open) {
                    if(has_prev && !b5_pump_dual(&prev_tx,prev_id,slot_pa[prev_id&1U],&has_prev,
                                                 &tx,captured,cur_pa,B5_PARTS,1,0)) {err=1;break;}
                    prev_tx=tx; prev_id=captured; has_prev=1;
                    tx=(struct b5_tx){0};
                    if(!b5_pump_dual(&prev_tx,prev_id,slot_pa[prev_id&1U],&has_prev,
                                     0,0,0,0,0,0)) {err=1;break;}
                } else
#endif
                {
                    mode1_writer_may_be_active=1;
                    if(!b5_pump(&tx,captured,B5_PARTS,1)) {err=1;break;}
                    mode1_writer_may_be_active=0;
                }
            }
            captured++;
#if defined(B5_CADENCE) || defined(B5_BOUNDED)
            if(captured==101U) break;
#endif
            misses=0;
            if(b5_usb<0 && captured>=(b5_burst?6U:1U)) break;
        }
    }
#if !defined(B5_HS3) && !defined(B5_CADENCE)
    if(use_pl330 && (has_prev || has_pack)) {
        if(has_pack) {
            if(b5_usb>=0 && pack_pending) { b5_pl330_start(slot_pa[pack_id&1U]+B5_UCODE_OFF); pack_pending=0; }
            if(!pack_pending && !b5_pl330_wait()) err=1;
        }
        if(b5_usb>=0 && done && !err) {
            if(!b5_pump_dual(&prev_tx,prev_id,packed_pa[prev_id&1U],&has_prev,
                             has_pack?&pack_tx:0,pack_id,packed_pa[pack_id&1U],
                             B5_PARTS,has_prev,has_pack)) err=1;
            if(has_prev || (has_pack && pack_tx.completed!=B5_PARTS)) mode1_writer_may_be_active=1;
        }
    } else if(b5_usb>=0 && slot2_open && (has_prev || tx.queued!=tx.completed)) {
        uint32_t cur_pa=slot_pa[captured&1U];
        if(!b5_pump_dual(&prev_tx,prev_id,slot_pa[prev_id&1U],&has_prev,
                         tx.queued!=tx.completed?&tx:0,captured,cur_pa,tx.queued,
                         has_prev,tx.queued!=tx.completed)) err=1;
        if(has_prev || tx.queued!=tx.completed) mode1_writer_may_be_active=1;
    }
#endif
#endif
    if(armed) {
        w32(0xfc0a1210,0); w32(0xfc0a1310,0); w32(0xfc0a1410,0); w32(0xfc0ad610,0);
        w32(0xf3000410,0); w32(0xf3120410,0); w32(0xf3120310,0); dsb();
        if(!stage0_stop_aif3()) mode1_writer_may_be_active=1;
        w32(0xf3000400,0); camcore_iif0_set_aux_sgc_enable(0); dsb();
    }
    if(captured<(b5_burst?6U:1U)) err=1;
    w32(0xfc0a1400,0); dsb();
#ifdef B5_STOCK_ZPD
    w32(0xfc099110,0); w32(0xfc098280,0); w32(0xfc099100,0); w32(0xfc098008,0); dsb();
#endif
    w32(0xfc0a3214,sif);
    for(unsigned i=ND;i;i--) w32(b5_dec[i-1][0],dec_old[i-1]);
    if (extra) w32(DFE_TOP_CORE_EN_CLR,extra);
    w32(0xf3000100,gates&0x1d5);
#ifdef B5_IIF0_REG4_ADDR
    w32(B5_IIF0_REG4_ADDR, reg_old[4]);
#endif
#ifdef B5_IIF0_REG3_ADDR
    w32(B5_IIF0_REG3_ADDR, reg_old[3]);
#endif
#ifdef B5_IIF0_REG2_ADDR
    w32(B5_IIF0_REG2_ADDR, reg_old[2]);
#endif
#ifdef B5_IIF0_REG1_ADDR
    w32(B5_IIF0_REG1_ADDR, reg_old[1]);
#endif
#ifdef B5_IIF0_REG0_ADDR
    w32(B5_IIF0_REG0_ADDR, reg_old[0]);
#endif
    for(unsigned i=N;i;i--) w32(sa_config[i-1].addr,saved[i-1]);
    w32(CAMCORE_SYNC_ROUTE(SGC1_TOP_BASE), sgc1_sync_old);
    dsb();
    prints("B5 tcnt=");print_hex8(r32(0xfc0a7044));prints("\n");
    prints("B5 busy=");print_dec(busy);prints(" done=");print_dec(done);
    prints(" peak=");print_dec(peak);prints(" err=");print_hex8(err);
    prints(" zpd=");print_hex8(seen);prints(" bof=");print_hex8(r32(DFE_LNKSGC_BOF));
    prints(" ifmt=");print_hex8(dfe_ifmt_read_frame_count());prints("\n");
    if (mode1_writer_may_be_active) {
#if !defined(B5_HS3) && !defined(B5_CADENCE)
        if (use_pl330) b5_pl330_close();
        if (slot2_open) b5_slot2_close();
#endif
        return 4;
    }
    if (!(func&8)) w32(0xf3000004,8);
    if (!(clk&8)) w32(0xf300000c,8);
    dsb();
    for(unsigned i=0;i<1024;i++) if(p[B5_BYTES/4+i]!=UINT32_MAX) {
#if !defined(B5_HS3) && !defined(B5_CADENCE)
        if (use_pl330) b5_pl330_close();
        if (slot2_open) b5_slot2_close();
#endif
        return 4;
    }
#if !defined(B5_HS3) && !defined(B5_CADENCE)
    if (use_pl330) b5_pl330_close();
    if (slot2_open) {
        for(unsigned i=0;i<1024;i++) if(b5_slot2_words[B5_BYTES/4+i]!=UINT32_MAX) err=1;
        if(b5_slot2_close()) return 4;
    }
#endif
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
