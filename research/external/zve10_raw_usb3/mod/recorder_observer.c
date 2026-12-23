#include "mwf_pool.h"
#include "../mlv2/mlv2_sys.h"
#include "../mlv2/registered_frame.h"
#include "recorder_build.h"

extern int recorder_pthread_create(uint32_t *, const void *, void *(*)(void *), void *);
extern int recorder_pthread_detach(uint32_t);
extern int arw_ready_for_file(void);
extern const uint32_t recorder_imports[] __attribute__((visibility("hidden")));

/* The linker appends zeroed storage to the SMOD image. The first five
 * words belong to transport.c. One session can own at most one pool ref. */
extern uint32_t __smod_bss[] __attribute__((visibility("hidden")));
struct recorder_state {
    uint32_t enabled, lock, worker, attached, port, fault;
#ifdef RECORDER_USB_ONLY
    uint32_t retirement_frame;
    uint32_t trace_count;
#endif
    struct mlv2_frame_slot slot;
    uint32_t pool[24], writer[32];
};
static struct recorder_state *state(void) {
    return (struct recorder_state *)(__smod_bss + 5);
}
#ifdef RECORDER_USB_ONLY
/* Keep the on-camera trace bounded even when testing continuous shooting. */
static void usb_trace(struct recorder_state *s, const char *stage, uint32_t value) {
    uint32_t count=__atomic_load_n(&s->trace_count,__ATOMIC_RELAXED);
    if (count>=16 || !__atomic_compare_exchange_n(&s->trace_count,&count,count+1,0,
                                                  __ATOMIC_RELAXED,__ATOMIC_RELAXED))
        return;
    ml_log_to("/tmp_bt/mods/raw_usb_only.log",ML_O_WR_CREAT_APP,stage,value);
}
void recorder_usb_trace(const char *stage,uint32_t value) {
    usb_trace(state(),stage,value);
}
#else
#define usb_trace(s, stage, value) ((void)0)
#endif
static struct mwf_pool *pool(struct recorder_state *s) {
    return (struct mwf_pool *)s->pool;
}
static struct raw_writer *writer(struct recorder_state *s) {
    return (struct raw_writer *)s->writer;
}
static int try_lock(struct recorder_state *s) {
    return !__atomic_exchange_n(&s->lock,1,__ATOMIC_ACQUIRE);
}
static void unlock(struct recorder_state *s) {
    __atomic_store_n(&s->lock,0,__ATOMIC_RELEASE);
}
static void *drain(void *arg) {
    struct recorder_state *s=arg;
    for (;;) {
        if (try_lock(s)) {
            if (s->slot.pending) {
                int rc=mlv2_frame_poll(&s->slot);
                if (rc!=MLV2_FRAME_PENDING && rc!=MLV2_FRAME_BUSY) {
                    if (rc==WRITER_STOPPED) s->fault=1;
                    else if (rc && !mwf_pool_detach(pool(s),writer(s),&s->slot))
                        s->attached=0;
                }
            }
            if (!__atomic_load_n(&s->enabled,__ATOMIC_ACQUIRE) && !s->slot.pending) {
                if (s->attached && !s->fault &&
                    !mwf_pool_detach(pool(s),writer(s),&s->slot)) s->attached=0;
                __atomic_store_n(&s->worker,0,__ATOMIC_RELEASE);
                unlock(s);
                return 0;
            }
            unlock(s);
        }
        uint32_t delay[2]={0,2000000};
        ml_sc3(162,(int)delay,0,0);
    }
}

#ifndef RECORDER_USB_ONLY
void recorder_observe(const void *message, uint32_t port) {
    struct recorder_state *s=state();
    if (!port || !__atomic_load_n(&s->enabled,__ATOMIC_ACQUIRE) || !try_lock(s)) return;
    if (!__atomic_load_n(&s->enabled,__ATOMIC_ACQUIRE) || s->fault || s->slot.pending)
        goto done;
    if (s->attached && port!=s->port) {
        if (mwf_pool_detach(pool(s),writer(s),&s->slot)) goto done;
        s->attached=0;
    }
    if (!s->attached) {
        if (mwf_pool_attach(pool(s),port,writer(s),&s->slot)) goto done;
        s->port=port;
        s->attached=1;
    }
    if (!arw_ready_for_file()) goto done;
    int rc=mwf_pool_registered(pool(s),port,0,message);
    if (rc==WRITER_STOPPED) s->fault=1;
    else if (rc==WRITER_FAILED && !mwf_pool_detach(pool(s),writer(s),&s->slot))
        s->attached=0;
done:
    unlock(s);
}

#else
/* Mirrors the single-destination path in the stock GetImage. It has
 * already taken a recorder reference before reaching this point. */
static uint32_t frame_word(const void *base, uint32_t offset) {
    return *(const uint32_t *)((const uint8_t *)base+offset);
}
static const void *frame_ptr(const void *base, uint32_t offset) {
    return (const void *)frame_word(base,offset);
}

int recorder_usb_take_retirement(const void *frame) {
    struct recorder_state *s=state();
    uint32_t expected=(uint32_t)frame;
    return __atomic_compare_exchange_n(&s->retirement_frame,&expected,0,0,
                                       __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}

/* Return 0 to run stock, 1 for completed USB, or the stock invalid-write
 * error code. Selected RAW captures never fall back to an SD write. */
int recorder_usb_write(const void *recorder,const void *frame) {
    struct recorder_state *s=state();
    uint32_t format=frame_word(frame,0xd60); /* StillInfo + 0xd44 */
    usb_trace(s,"write_format",format);
    if (!__atomic_load_n(&s->enabled,__ATOMIC_ACQUIRE) || format!=1) return 0;
    const uint32_t write_error=0x12810001;
    const void *descriptor=(const uint8_t *)frame+0x2a34;
    uint32_t destinations=frame_word(frame,0x2b60);
    if (destinations!=1) {
        usb_trace(s,"destinations",destinations);
        return write_error;
    }
    uint32_t kind=frame_word(descriptor,0);
    uint32_t index=frame_word(descriptor,0xc);
    if ((kind!=0 && kind!=6 && kind!=7) || index>2) {
        usb_trace(s,"destination_kind",kind);
        usb_trace(s,"destination_index",index);
        return write_error;
    }
    uint32_t uid=frame_word(frame,0x2b04+4*index);
    if (!uid || uid==UINT32_MAX) {
        usb_trace(s,"invalid_uid",uid);
        return write_error;
    }

    const void *manager=frame_ptr(recorder,0xf0);
    const void *media=manager ? frame_ptr(manager,4+4*index) : 0;
    const void *endpoint=media ? frame_ptr(media,0xc) : 0;
    uint32_t port=endpoint ? frame_word(endpoint,0x10) : 0;
    if (!port || !try_lock(s)) {
        usb_trace(s,"pool_unavailable",port);
        return write_error;
    }

    int result=write_error;
    if (!__atomic_load_n(&s->enabled,__ATOMIC_ACQUIRE)) {
        result=0;
        goto done;
    }
    uint32_t empty=0;
    if (!__atomic_compare_exchange_n(&s->retirement_frame,&empty,(uint32_t)frame,0,
                                     __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) goto done;
    if (s->fault || s->slot.pending) goto done;
    if (s->attached && port!=s->port) {
        if (mwf_pool_detach(pool(s),writer(s),&s->slot)) goto done;
        s->attached=0;
    }
    if (!s->attached) {
        int rc=mwf_pool_attach(pool(s),port,writer(s),&s->slot);
        if (rc) {
            usb_trace(s,"pool_attach",rc);
            goto done;
        }
        s->port=port;
        s->attached=1;
    }
    if (!arw_ready_for_file()) {
        usb_trace(s,"usb_unavailable",uid);
        goto done;
    }

    /* Match the stock WriteStillCmp capture ID. Acquire an extra pool
     * reference so late DMA can outlive the recorder's own reference. */
    int rc=mlv2_frame_registered(&s->slot,frame_word(frame,8),uid);
    if (rc==WRITER_PENDING) rc=mlv2_frame_poll(&s->slot);
    usb_trace(s,"writer_result",rc);
    if (rc==WRITER_OK) result=1;
    else if (rc==WRITER_STOPPED) s->fault=1;
    else if (rc==WRITER_FAILED && !mwf_pool_detach(pool(s),writer(s),&s->slot))
        s->attached=0;
done:
    unlock(s);
    return result;
}
#endif

void recorder_life(int on) {
    struct recorder_state *s=state();
    if (!on) {
        __atomic_store_n(&s->enabled,0,__ATOMIC_RELEASE);
        return;
    }
    if (!try_lock(s)) return;
#ifdef RECORDER_USB_ONLY
    __atomic_store_n(&s->trace_count,0,__ATOMIC_RELAXED);
#endif
    if (s->fault || mwf_pool_bytes()>sizeof(s->pool) ||
        raw_writer_bytes()>sizeof(s->writer)) {
        usb_trace(s,"state_unavailable",s->fault);
        goto done;
    }
    for (uint32_t i=0;i<RECORDER_IMPORT_COUNT;i++) {
        uint32_t entry=recorder_imports[i*3+1];
        if (ml_fnv1a((const uint8_t *)(entry&~1u),8)!=recorder_imports[i*3+2]) {
            usb_trace(s,"import_mismatch",i);
            goto done;
        }
    }
    if (!__atomic_load_n(&s->worker,__ATOMIC_ACQUIRE)) {
        uint32_t thread;
        int rc=recorder_pthread_create(&thread,0,drain,s);
        if (rc) {
            usb_trace(s,"worker_start",rc);
            goto done;
        }
        __atomic_store_n(&s->worker,1,__ATOMIC_RELEASE);
        recorder_pthread_detach(thread);
    }
    __atomic_store_n(&s->enabled,1,__ATOMIC_RELEASE);
    usb_trace(s,"enabled",1);
done:
    unlock(s);
}
