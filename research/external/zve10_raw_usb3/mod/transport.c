/* SMOD v2 transport. The producer owns and pins the complete ARW until
 * arw_submit returns. A HOLD result requires separate DMA quiescence proof.
 * Single producer, exclusive use of the device completion queue. */
#include "mlv2_sys.h"
#include "recorder_trace.h"
#ifdef DCF_MIXED_BANKS
#include "../dwc3/dcf_extent.h"
#endif

typedef uint32_t u32;
typedef uint16_t u16;
struct extent { u32 address, length; };
struct request {
    uint64_t uid;
    u32 index, bytes;
    u16 width, height, format, count;
    u32 flags, total;
    struct extent spans[26];
};
struct wait {
    u32 timeout, ready;
    uint64_t uid;
    u32 index, bytes;
    int status;
    u32 completed;
};
_Static_assert(sizeof(struct request)==240 && sizeof(struct wait)==32, "SG ABI");
extern __attribute__((visibility("hidden"))) volatile u32 __smod_bss[];
#define armed __smod_bss[0]
#define held __smod_bss[1]
#ifdef PC_REMOTE_ONLY
void recorder_usb_trace(const char *stage, uint32_t value) {
    ml_log(stage, value);
}
#endif
#ifdef ARW_SINK_ONLY
int arw_is_armed(void) { return armed && !held; }
static int open_transport(void);
static int control(int fd, u32 command, void *arg);
#endif
#if defined(ARW_SINK_ONLY) || defined(PC_REMOTE_TIMING)
/* WAIT_DONE can pop an already queued result without consuming its
 * wakeup. Later waits can therefore return immediately with ready=0. */
static int monotonic_ms(u32 *ms) {
    u32 ts[2];
    if (ml_sc3(263,1,(int)ts,0)) return -1;
    *ms=ts[0]*1000u + ts[1]/1000000u;
    return 0;
}
#endif
#ifdef PC_REMOTE_PHASES
__attribute__((visibility("hidden")))
void pc_trace_phase(const char *name) {
    u32 now;
    if (armed && monotonic_ms(&now)==0)
        recorder_usb_trace(name,now);
}
#endif
#ifdef ARW_SINK_ONLY
/* The single outstanding request can complete after a wait timed out. */
int arw_poll_late(void) {
    if (!held) return -1;
    int fd=open_transport();
    if (fd<0) return 0;
    struct wait reply;
    ml_memset(&reply,0,sizeof(reply));
    int rc=control(fd,0xc0205203u,&reply);
    ml_close(fd);
    if (rc || !reply.ready || (u32)reply.uid!=__smod_bss[2] ||
        (u32)(reply.uid>>32)!=__smod_bss[3] || reply.index!=__smod_bss[4])
        return 0;
    held=0;
    /* Keep streaming disabled. The frame may only be partially sent. */
    return 1;
}
#endif
#define MAX_SPLIT (8u << 20)
enum { SENT=0, FAILED=-1, HOLD=-2 };

static int control(int fd, u32 command, void *arg) {
    return ml_sc3(54, fd, (int)command, (int)arg);
}

static int open_transport(void) {
    int fd=ml_open("/dev/raw_usb3",2);
    return fd == -2 ? ml_open("/tmp_bt/raw_usb3",2) : fd;
}

static int idle(int fd) {
    u32 stats[8];
    return control(fd, 0x80205204u, stats)==0 && stats[0]==1 &&
           stats[1] && stats[2] && !(stats[3]|stats[4]|stats[5]|stats[6]);
}

#ifdef ARW_SINK_ONLY
/* No submission or ownership transfer. A subsequent queue can still fail. */
int arw_ready_for_file(void) {
    if (!arw_is_armed()) return 0;
    int fd=open_transport();
    if (fd<0) return 0;
    int ready=idle(fd);
    ml_close(fd);
    return ready;
}
#endif

__attribute__((section(".text.arri_life"),used))
void arw_life(int on) {
#ifdef PC_REMOTE_ONLY
    armed=on != 0;
    recorder_usb_trace("remote_enabled",armed);
    if (on) recorder_usb_trace("remote_trace_version",2);
#ifdef PC_REMOTE_PHASES
    if (on) recorder_usb_trace("pc_recorder_timing",1);
#endif
#else
    armed=0;
    if (!on || held) return;
    int fd=open_transport();
    if (fd<0) return;
    u32 mode=1;
    if (control(fd,0x40045201u,&mode)==0) armed=1;
    ml_close(fd);
#endif
}

/* Called by a frame provider on its own worker. Input is in file order.
 * Split large spans first so 26 data entries + header + ZLP always fit. */
__attribute__((used))
int arw_submit(uint64_t uid, const struct extent *spans, u32 count,
               u32 bytes, u32 width, u32 height) {
    if (!armed || held || !spans || !count || count>8192 || bytes<8 ||
        bytes>(64u<<20) || !width || !height || width>65535 || height>65535) {
        recorder_usb_trace("arw_dimensions",(width<<16)|height);
        return FAILED;
    }
    u32 remaining=bytes, pieces=0;
    for (u32 i=0;i<count;i++) {
        u32 n=spans[i].length, addr=spans[i].address;
        int prefix=0;
#ifdef DCF_MIXED_BANKS
        prefix=dcf_prefix_extent(i,count,addr,n) && n<remaining;
#endif
        if (!n || n>remaining || (!prefix && addr<0x80000000u) || addr>=0xc0000000u ||
            n>0xc0000000u-addr) {
            recorder_usb_trace("invalid_extent_index",i);
            recorder_usb_trace("invalid_extent_len",n);
            recorder_usb_trace("invalid_extent_addr",addr);
            return FAILED;
        }
        remaining-=n;
        pieces+=1+((n-1)>>23);
    }
    if (remaining) {
        recorder_usb_trace("missing_bytes",remaining);
        return FAILED;
    }
    u32 parts=1;
    while (pieces>26) { parts++; pieces-=26; }
    int fd=open_transport();
    if (fd<0) {
        recorder_usb_trace("usb_open",fd);
        return FAILED;
    }
    int result=FAILED;
    u32 i=0, offset=0;
    for (u32 part=0;part<parts;part++) {
        if (!armed || !idle(fd)) {
            recorder_usb_trace("usb_busy_chunk",part);
            goto done;
        }
        struct request req;
        ml_memset(&req,0,sizeof(req));
        req.uid=uid;
        req.index=part;
        req.width=width;
        req.height=height;
        req.format=4;
        req.flags=parts<<16;
        req.total=bytes;
        while (i<count && req.count<26) {
            u32 n=spans[i].length-offset;
            if (n>MAX_SPLIT) n=MAX_SPLIT;
            req.spans[req.count].address=spans[i].address+offset;
            req.spans[req.count++].length=n;
            req.bytes+=n;
            offset+=n;
            if (offset==spans[i].length) { i++; offset=0; }
        }
#ifdef ARW_SINK_ONLY
        u32 start;
        if (monotonic_ms(&start)) {
            recorder_usb_trace("usb_clock_failed",part);
            goto done;
        }
#endif
#ifdef DCF_TRACE
        recorder_usb_trace("queue_chunk",part);
        recorder_usb_trace("queue_bytes",req.bytes);
#endif
        int rc=control(fd,0x40f05202u,&req);
        if (rc) {
            recorder_usb_trace("queue_ioctl",rc);
            goto done;
        }
#ifdef ARW_SINK_ONLY
        __smod_bss[2]=(u32)uid;
        __smod_bss[3]=(u32)(uid>>32);
        __smod_bss[4]=part;
#endif
        result=HOLD;
#ifdef DCF_TRACE
        recorder_usb_trace("queue_accepted",part);
#endif
        struct wait reply;
#ifdef ARW_SINK_ONLY
        for (;;) {
            u32 now;
            if (monotonic_ms(&now) || now-start>=2000u) goto done;
            u32 left=2000u-(now-start);
            reply.timeout=left<100u?left:100u;
#else
        for (unsigned attempt=0;attempt<20;attempt++) {
            reply.timeout=100;
#endif
            reply.ready=0;
            if (control(fd,0xc0205203u,&reply)!=0) {
#ifdef PC_REMOTE_ONLY
                reply.ready=0;
                break;
#else
                goto done;
#endif
            }
            if (reply.ready) break;
        }
#ifdef PC_REMOTE_ONLY
        /* The Sony call owns the reference. Drain this request before
         * returning even if the host outlives the initial wait window. */
        if (!reply.ready || reply.uid!=uid || reply.index!=part) {
            recorder_usb_trace("remote_wait_dma",part);
            do {
                u32 delay[2]={0, 2000000};
                ml_sc3(162,(int)delay,0,0);
                reply.ready=0;
            } while (control(fd,0xc0205203u,&reply) || !reply.ready ||
                     reply.uid!=uid || reply.index!=part);
            result=FAILED;
            goto done;
        }
#else
        if (!reply.ready || reply.uid!=uid || reply.index!=part) goto done;
#endif
#ifdef DCF_TRACE
        recorder_usb_trace("dma_status",reply.status);
        recorder_usb_trace("dma_bytes",reply.bytes);
#endif
        result=FAILED;
        if (reply.status || reply.bytes!=req.bytes+64) goto done;
    }
    result=SENT;
done:
    if (result==HOLD) { held=1; armed=0; }
    ml_close(fd);
    return result;
}

#ifndef ARW_SINK_ONLY
/* PreWriteStill passes the export message at frame + 0x2980. Its nested
 * RAW metadata remains live through SendDeliverToConverter. */
typedef void *(*get_param_fn)(void *,u32,u32);
typedef void *(*value_fn)(void *);
typedef u32 (*number_fn)(void *);
typedef void (*free_fn)(void *,void *,u32);
#define busy __smod_bss[2]
#define sequence __smod_bss[3]
enum { STOCK=1 };

__attribute__((used,noinline))
static int deliver_arw(void *self, void *msg, u32 caller, const u32 *route) {
    if (!armed || held || !self || !msg || !route) return STOCK;
    recorder_usb_trace("remote_enter",route[7]);
#ifdef PC_REMOTE_TIMING
    u32 entered_ms;
    if (monotonic_ms(&entered_ms)==0)
        recorder_usb_trace("remote_enter_ms",entered_ms);
#endif
    const u32 base=caller-0xa1d8efu;
    get_param_fn param=(get_param_fn)(base+0x10b630);
    value_fn array=(value_fn)(base+0x10c148);
    number_fn size=(number_fn)(base+0x10ecfc);
    number_fn scalar=(number_fn)(base+0x1096e8);
    value_fn structure=(value_fn)(base+0x108604);
    free_fn release=(free_fn)(base+0xa00d61);
    const uint8_t *m=msg;
    if ((base & 4095) || !m[0x2e] || m[0x2d] ||
        route[7]==0x4100 || route[7]==0x4400) {
        recorder_usb_trace("remote_stock_route",((u32)m[0x2e]<<8)|m[0x2d]);
        return STOCK;
    }
    recorder_usb_trace("remote_raw_selected",route[12]);
    if (param(msg,0x1019,38)) return STOCK;
    void *addresses=param(msg,0x3001,38);
    void *lengths=param(msg,0x3002,38);
    void *handles=param(msg,0x3000,38);
    void *length=param(msg,0x3003,8);
    void *file=param(msg,0x3005,35);
    if (!addresses || !lengths || !handles || !length || !file) return STOCK;
    const char *name=((value_fn)(base+0x108f98))(file);
    if (!name || ml_memcmp(name+8,".ARW",5)) return STOCK;
    u32 n=size(addresses);
    if (!n || n>8192 || size(lengths)!=n || !size(handles)) return STOCK;
    const u32 *a=array(addresses), *l=array(lengths);
    void *raw=*(void *const *)(m-0x2980+0x10);
    void *info=raw ? param(raw,0x5008,40) : 0;
    const u32 *meta=info ? structure(info) : 0;
    if (!a || !l || !meta || meta[1]!=4 || meta[0]!=scalar(length)) return STOCK;
    uint8_t *sync=*(uint8_t **)((uint8_t *)self+0x9c);
    int waits=route[12]==2 || route[12]==3;
    if (waits && !sync) return STOCK;
    if (__atomic_exchange_n(&busy,1,__ATOMIC_ACQUIRE)) return STOCK;
    struct extent *ext=(struct extent *)&__smod_bss[4];
#ifdef PC_REMOTE_ONLY
    u32 left=meta[0], used=0, padding=0, i=0;
    for (;i<n;i++) {
        u32 size=l[i]<left ? l[i] : left;
        if (!l[i] || l[i]-size>4096u-padding) break;
        padding+=l[i]-size;
        if (size) ext[used++]=(struct extent){a[i],size};
        left-=size;
    }
    int spans_valid=i==n && !left;
    n=used;
#else
    for (u32 i=0;i<n;i++) {
        ext[i].address=a[i];
        ext[i].length=l[i];
    }
#endif
    uint64_t uid=((uint64_t)(++sequence)<<32) | *(const u32 *)(m-0x2980+12);
#ifdef PC_REMOTE_PHASES
    recorder_usb_trace("pc_shot_id",(u32)uid);
#endif
#ifdef PC_REMOTE_ONLY
    recorder_usb_trace("remote_bytes",meta[0]);
    recorder_usb_trace("remote_extents",n);
#ifdef PC_REMOTE_TIMING
    u32 started_ms, completed_ms;
    int have_start=monotonic_ms(&started_ms)==0;
#endif
    int rc=spans_valid ? arw_submit(uid,ext,n,meta[0],meta[2],meta[3]) : FAILED;
#ifdef PC_REMOTE_TIMING
    if (have_start && monotonic_ms(&completed_ms)==0) {
#ifdef PC_REMOTE_PHASES
        if (rc==SENT) recorder_usb_trace("pc_usb_complete_ms",completed_ms);
#endif
        recorder_usb_trace("remote_usb_ms",completed_ms-started_ms);
    }
#endif
    recorder_usb_trace("remote_usb_result",rc);
#else
    int rc=arw_submit(uid,ext,n,meta[0],meta[2],meta[3]);
#endif
    if (rc!=HOLD) release(self,msg,0x3000);
#ifdef PC_REMOTE_PHASES
    if (rc==SENT) pc_trace_phase("pc_dmm_released_ms");
#endif
    if (rc==SENT && waits) {
        *(volatile u32 *)(sync+0x204c)=0;
        __atomic_store_n(sync+0x2044,1,__ATOMIC_RELEASE);
    }
    __atomic_store_n(&busy,0,__ATOMIC_RELEASE);
    return rc==SENT ? 0 : -1;
}

/* The SMOD v2 hook replaces the first 12 bytes. For stock delivery replay
 * the saved prologue with its original PC-relative constant. */
__attribute__((naked,used)) int arw_delivery(void *self, void *msg) {
    __asm__ volatile(
        "push {r0,r1,r4,lr}\n"
        "mov r2,lr\n"
        "mov r3,r5\n"
        "bl deliver_arw\n"
        "cmp r0,#1\n"
        "beq 1f\n"
        "add sp,#8\n"
        "pop {r4,pc}\n"
        "1: pop {r0,r1,r4,lr}\n"
        "push {r4,r5,r6,r7,lr}\n"
        "sub sp,#28\n"
        "ldr r6,=0x9bf56c\n"
        "mov r4,r0\n"
        "mov r5,r1\n"
        "mov r0,r1\n"
        "ldr r3,=0x5286\n"
        "sub.w r3,lr,r3\n"
        "bx r3\n");
}
#endif
