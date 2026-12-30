/* Capture-only. No USB consumers own either slot. SGC0 is a proxy for CamV. */
static uint16_t hs_handle;
static uint32_t hs_pa, hs_map, hs_size;
static volatile uint32_t *hs_words;

static int hs_open(void) {
    int (*alloc)(void *,struct dmm_completion *,uint32_t,uint16_t,uint32_t)=
        dlsym(dmm_library,"_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj");
    if(!alloc || !dmm_handle) return 0;
    struct dmm_completion c={0};
    int rc=alloc(&dmm_channel,&c,0x347,1,0);
    prints("HS second status=");print_hex8(c.status);prints(" size=");print_hex8(c.size);
    prints(" addr=");print_hex8(c.address);prints("\n");
    if(rc || c.command!=0x8001 || c.type!=0x347 || c.queue!=(uint16_t)dmm_channel.reply_queue ||
       c.status || !c.handle || c.handle==UINT16_MAX || c.handle==dmm_handle) return 0;
    hs_handle=c.handle;
    hs_pa=c.address;
    if(c.extent_count!=1 || hs_pa<4096 || hs_pa>=0x40000000 || (hs_pa&7) ||
       c.size<B5_BYTES+4096 || c.size>0x40000000-hs_pa ||
       (hs_pa<mode1_dma_pa+BAYER_M37_BYTES && mode1_dma_pa<hs_pa+c.size)) return 0;
    int fd=sys_call2(SYS_open,(uint32_t)(uintptr_t)"/dev/mem",O_RDWR_SYNC);
    if(fd<0) return 0;
    uint32_t size=((hs_pa&4095)+B5_BYTES+8191)&~4095U;
    int32_t m=sys_call6(SYS_mmap2,0,size,PROT_RW,MAP_SHARED,fd,hs_pa>>12);
    sys_call1(SYS_close,fd);
    if(m<0 && m>=-4095) return 0;
    hs_map=m; hs_size=size;
    hs_words=(volatile uint32_t *)(uintptr_t)(hs_map+(hs_pa&4095));
    for(unsigned j=0;j<B5_BYTES/4+1024;j++) hs_words[j]=UINT32_MAX;
    dsb();
    return 1;
}

static int hs_close(void) {
    int bad=0;
    if(hs_size && sys_call2(SYS_munmap,hs_map,hs_size)<0) bad=1;
    if(hs_handle && !mode1_writer_may_be_active) {
        struct dmm_completion c={0};
        if(dmm_free(&dmm_channel,&c,hs_handle,2) || c.command!=0x8004 || c.status ||
           c.handle!=hs_handle || c.queue!=(uint16_t)dmm_channel.reply_queue) bad=1;
        prints("HS second free bad="); print_dec(bad); prints("\n");
    }
    return bad || mode1_writer_may_be_active;
}

static unsigned hs_capture(volatile uint32_t *p, uint32_t *err) {
    enum { COUNT=48 };
    struct sample {uint32_t issue,state,dt,slot,hash,busy,late,d318,d31c,m7040,m7044;};
    struct sample log[COUNT]={0};
#ifdef B5_HS3_PROBE
    static const uint32_t probe_addrs[12] = {
        0xf3122134U, 0xf3123134U, 0xf3122164U, 0xf3123164U,
        0xf3122004U, 0xf3123004U, 0xfc0a0020U, 0xfc01e008U,
        0xfc0a7004U, 0xfc0a7040U, 0xf312047cU, 0xf3122420U,
    };
    uint32_t probe_log[COUNT][12] = {0};
    int probe_write_idx = -1;
    uint32_t probe_old_301c = 0;
#endif
    uint32_t a=ISP0_AIF3_BASE, last=0, start=0, next=0, prev=0, slot=0, n=0, requests=0;
    volatile uint32_t *buf[2]={p,hs_words};
    if(!wait_mode1_frame_count_change()) { *err=1; return 0; }
    uint32_t edge=r32(TIMER_READ_PA), origin=edge;
    uint32_t frame=dfe_sgc0_read_counters().frames;
    static const uint32_t dranges[][2] = {
        {0xfc0a0220U, 0x03e0U},
        {0xfc0a1500U, 0x0080U},
        {0xfc0a1b80U, 0x0100U},
        {0xfc0a1c00U, 0x0300U},
        {0xfc0a2500U, 0x0080U},
        {0xfc0a8000U, 0x0200U},
        {0xfc0a9000U, 0x0200U},
        {0xfc0a9200U, 0x0100U},
        {0xfc0ab500U, 0x0080U},
        {0xfc0ad000U, 0x0100U},
        {0xfc0ad300U, 0x0040U},
        {0xfc01e000U, 0x0040U},
        {0xfc01e100U, 0x0080U},
        {0xfc080000U, 0x0140U},
        {0xfc098200U, 0x0100U},
        {0xfc099100U, 0x0060U},
        {0xf3100000U, 0x0100U},
        {0xf3002000U, 0x0100U},
        {0xf2a01000U, 0x01a0U},
        {0xf2931000U, 0x0180U},
    };
    enum { DR = sizeof(dranges)/sizeof(dranges[0]), DMAX = 1600 };
    static uint32_t dsnap[4][DMAX];
    unsigned dcount = 0;
    for(unsigned r=0;r<DR;r++) dcount += dranges[r][1]/4U;
    if(dcount > DMAX) { *err=9; return 0; }
    unsigned wdone=0;
    uint32_t snap_regs[8]={
        r32(0xf3120320),r32(0xf3120364),r32(0xf3120420),r32(0xf3122418),
        r32(0xf3000420),r32(0xf300043c),r32(0xfc0a7018),r32(0xfc0ad620)
    };
    mode1_writer_may_be_active=1;
    s1r_arm_repeat4_addrs(mode1_dma_pa,hs_pa,mode1_dma_pa,hs_pa,12160,2161);
    w32(0xf3000400,1); camcore_iif0_set_aux_sgc_enable(1); dsb();
    next=edge+
#ifdef B5_HS3_STAGGER
        72986U;
#else
        31278U;
#endif
    unsigned issued=0;
#ifdef B5_HS3_STAGGER
    unsigned fed=0;
#endif
    while(r32(TIMER_READ_PA)-origin<4600000U) {
        uint32_t now=r32(TIMER_READ_PA);
        if((r32(0xf3002000)&0xe000) || r32(0x043d6c7c)>=3) {*err=2;break;}
        unsigned run=r32(a+4)>>31;
        if(run && !prev) { start=now; slot=2; }
        if(run && slot==2) {
            uint32_t pos=r32(a+16);
            if(pos-mode1_dma_pa<B5_BYTES) slot=0;
            if(pos-hs_pa<B5_BYTES) slot=1;
        }
        if(!run && prev) {
            if(slot>1 || !requests) {*err=3;break;}
            volatile uint32_t *b=buf[slot];
            if(b[0]==UINT32_MAX || b[B5_BYTES/4-1]==UINT32_MAX) {*err=4;break;}
            struct sample *s=&log[requests-1];
            s->slot=slot+1; s->dt=last?start-last:0; s->busy=now-start;
            last=start;
            for(unsigned j=0;j<B5_BYTES/4;j+=9973) s->hash=(s->hash^b[j])*16777619U;
            w32(0xf3002000,0x1000); dsb();
#if defined(B5_HS3_POSTFALL) || defined(B5_HS3_RESETSGC) || defined(B5_HS3_RESETIIF) || defined(B5_HS3_RESETMWRAP)
            /* Wait for SGC2/SGC3/HEAD0 to fall (up to 4 ms) then reset while idle. */
            uint32_t wt=r32(TIMER_READ_PA);
            uint32_t mask_busy =
#ifdef B5_HS3_RESETMWRAP
                r32(0xfc0a1210)|r32(0xfc0ad610)|
#endif
                r32(0xf3120310)|r32(0xf3120410)|r32(0xf3000410);
            while((mask_busy&0x10000U) && (r32(TIMER_READ_PA)-wt)<12000U) {
                mask_busy =
#ifdef B5_HS3_RESETMWRAP
                    r32(0xfc0a1210)|r32(0xfc0ad610)|
#endif
                    r32(0xf3120310)|r32(0xf3120410)|r32(0xf3000410);
            }
            if(!(mask_busy&0x10000U)) {
#ifdef B5_HS3_RESETSGC
                w32(0xf3000410,0); w32(0xf3120410,0); w32(0xf3120310,0);
                w32(0xf3000400,0); w32(0xf3120400,0); w32(0xf3120300,0); dsb();
                w32(0xf3120300,1); w32(0xf3120400,1); w32(0xf3000400,1); dsb();
#endif
#ifdef B5_HS3_RESETIIF
                w32(0xf312048c,0); w32(0xf3122004,0);
                w32(0xf3122000,0); w32(0xf3123000,0); dsb();
                w32(0xf3122000,1); w32(0xf3123000,1);
                w32(0xf3122004,1); w32(0xf312048c,1); dsb();
#endif
#ifdef B5_HS3_RESETMWRAP
                w32(0xfc0a7000,0); w32(0xfc0ad600,0); dsb();
                w32(0xfc0ad600,1); w32(0xfc0a7000,1); dsb();
                b5_submit_upstream();
#endif
                w32(0xf3000410,1); w32(0xf3120410,1); w32(0xf3120310,1); dsb();
            }
#endif
            n++;
        }
        prev=run;
#ifdef B5_HS3_STAGGER
        /* Keep downstream HS3 fixed and advance only the upstream trigger. */
        if(!fed && now-edge >= (requests<COUNT/2 ? 1200U : 31278U)) {
            b5_submit_upstream(); fed=1;
        }
#endif
        if(!issued && (int32_t)(now-next)>=0) {
            struct sample *s=&log[requests++];
            if(wdone<4) {
                unsigned idx=0;
                for(unsigned r=0;r<DR;r++) {
                    uint32_t base=dranges[r][0], len=dranges[r][1]/4U;
                    for(unsigned j=0;j<len;j++) dsnap[wdone][idx++]=r32(base+j*4U);
                }
                wdone++;
            }
            s->d318=r32(0xfc0ad318U); s->d31c=r32(0xfc0ad31cU);
            s->m7040=r32(0xfc0a7040U); s->m7044=r32(0xfc0a7044U);
            s->issue=now-edge; s->late=now-next;
            uint32_t v=r32(0xf3120410);
            s->state=((r32(0xf312047c)&1)<<30)|((r32(0xfc0a1210)&0x10001)<<3)|(run<<31)|(v&0x10001)|((r32(0xf3000410)&0x10001)<<1)|
                ((r32(0xf3120310)&0x10001)<<2);
            if(s->late<2000
#if defined(B5_HS3_POSTFALL) || defined(B5_HS3_RESETSGC) || defined(B5_HS3_RESETIIF) || defined(B5_HS3_RESETMWRAP)
               && !run && !(s->state&7)
#elif !defined(B5_HS3_REISSUE)
               && !(s->state&7)
#endif
            ) {
                w32(0xf3000410,1); w32(0xf3120410,1); w32(0xf3120310,1); dsb();
                s->state|=0x100;
            }
#ifdef B5_HS3_PROBE
            {
                unsigned pidx = requests - 1U;
                for(unsigned j=0;j<12;j++) probe_log[pidx][j] = r32(probe_addrs[j]);
                if(probe_write_idx < 0 && (s->state & 7U) == 7U) {
                    probe_old_301c = r32(0xfc0a301cU);
                    w32(0xfc0a301cU, 1U); dsb();
                    probe_write_idx = (int)pidx;
                }
            }
#endif

#ifndef B5_HS3_STAGGER
            if(s->late<2000) b5_submit_upstream();
#endif
            issued=1;
        }
        if(now-edge>80000U) {
            uint32_t f=dfe_sgc0_read_counters().frames;
            if(f!=frame) {
                if(!issued || now-edge>88000U) {*err=5;break;}
                if(requests==COUNT) break;
                edge=now; frame=f; issued=0;
#ifdef B5_HS3_STAGGER
                fed=0;
                next=edge+72986U;
#else
                next=edge+(requests<COUNT/2?31278U:72986U);
#endif
            } else if(now-edge>90000U) {*err=6;break;}
        }
    }
    if(requests!=COUNT && !*err) *err=7;
    uint32_t drain=r32(TIMER_READ_PA);
    while((r32(a+4)>>31) && r32(TIMER_READ_PA)-drain<100000U) {}
    w32(0xfc0a1210,0); w32(0xfc0a1310,0); w32(0xfc0a1410,0); w32(0xfc0ad610,0);
    w32(0xf3000410,0); w32(0xf3120410,0); w32(0xf3120310,0); dsb();
    mode1_writer_may_be_active=!stage0_stop_aif3();
    w32(0xf3000400,0); camcore_iif0_set_aux_sgc_enable(0); dsb();
    for(unsigned i=0;i<requests;i++) {
        struct sample *s=&log[i];
        prints("HS "); print_dec(i); prints(" ");print_dec(s->issue);prints(" ");print_hex8(s->state);
        prints(" ");print_dec(s->dt);prints(" ");print_dec(s->busy);prints(" ");print_dec(s->slot);
        prints(" ");print_hex8(s->hash);
        prints(" ");print_hex8(s->d318);prints(" ");print_hex8(s->d31c);
        prints(" ");print_hex8(s->m7040);prints(" ");print_hex8(s->m7044);prints("\n");
#ifdef B5_HS3_PROBE
        prints("P "); print_dec(i);
        for(unsigned j=0;j<12;j++) { prints(" "); print_hex8(probe_log[i][j]); }
        if((int)i == probe_write_idx) {
            prints(" W301c_old="); print_hex8(probe_old_301c);
        }
        prints("\n");
#endif
    }
    if(!mode1_writer_may_be_active)
        for(unsigned j=0;j<1024;j++) if(hs_words[B5_BYTES/4+j]!=UINT32_MAX) *err=8;
    prints("HS regs 320=");print_hex8(snap_regs[0]);
    prints(" 364=");print_hex8(snap_regs[1]);
    prints(" 420=");print_hex8(snap_regs[2]);
    prints(" 2418=");print_hex8(snap_regs[3]);
    prints(" i0_420=");print_hex8(snap_regs[4]);
    prints(" i0_43c=");print_hex8(snap_regs[5]);
    prints(" mwrap_7018=");print_hex8(snap_regs[6]);
    prints(" dfe_d620=");print_hex8(snap_regs[7]);prints("\n");
    {
        unsigned idx=0, printed=0;
        for(unsigned r=0;r<DR;r++) {
            uint32_t base=dranges[r][0], len=dranges[r][1]/4U;
            for(unsigned j=0;j<len;j++,idx++) {
                uint32_t a=dsnap[0][idx], b=dsnap[1][idx], c=dsnap[2][idx], d=dsnap[3][idx];
                if(a!=b || b!=c || c!=d) {
                    if(printed<200) {
                        prints("D ");print_hex8(base+j*4U);
                        prints(" ");print_hex8(a);prints(" ");print_hex8(b);
                        prints(" ");print_hex8(c);prints(" ");print_hex8(d);prints("\n");
                    }
                    printed++;
                }
            }
        }
        prints("D total=");print_dec(printed);prints(" scanned=");print_dec(dcount);prints("\n");
    }
    prints("HS completed=");print_dec(n);prints(" err=");print_dec(*err);prints("\n");
    return n;
}
