/* Source-level destination callback for a serialized still writer.
 * Compile transport.c with ARW_SINK_ONLY. This interface is local to this
 * project and requires a producer with ownership of a complete file. */
#include <stdint.h>
#include "still_writer.h"
#include "recorder_trace.h"
#ifdef DCF_MIXED_BANKS
#include "../dwc3/dcf_extent.h"
#endif
#include "registered_frame.h"
#include "mlv2_sys.h"
#include "mlv2_raw_destination.h"
extern int arw_submit(uint64_t, const struct extent *, uint32_t, uint32_t,
                      uint32_t, uint32_t);
extern int arw_poll_late(void);
static int finish_file(struct still_sink *s, int rc) {
    s->pending_finish(s->pending_lease,rc);
    s->pending_finish=0;
    s->pending_lease=0;
    s->busy=0;
    return rc;
}

/* Use on the same serialized worker. A late completion retires the lease
 * as failed. The host may already have abandoned the partial file. */
int still_poll(struct still_sink *s) {
    if (!s || !s->busy) return RETRY_LATER;
    if (arw_poll_late()!=1) return DMA_PENDING;
    return finish_file(s,IO_FAILED);
}

/* KEEP_STOCK and RETRY_LATER leave ownership with the caller.
 * DMA_PENDING retains the lease until explicit driver quiescence. */
int still_route(struct still_sink *s, const struct still_file *f) {
    if (!s || !f) return RETRY_LATER;
    if (!s->usb_only || !f->is_arw) return KEEP_STOCK;
    if (s->busy || !f->complete || !f->lease || !f->finish) return RETRY_LATER;
    s->busy=1;
    s->pending_lease=f->lease;
    s->pending_finish=f->finish;
    int rc=arw_submit(f->uid,f->spans,f->count,f->bytes,f->width,f->height);
    if (rc==DMA_PENDING) return DMA_PENDING;
    return finish_file(s,rc);
}

/* Borrow the already serialized 0x5007 and 0x5008 parameter values for
 * the duration of this synchronous call. No Sony object layout assumed.
 * The producer must retain the backing image through finish(). */
struct file_extents {
    uint32_t mapped, mapped_size, count;
    struct extent spans[];
};
struct file_header {
    uint32_t size, format;
};
int still_serialized(struct still_sink *s, const struct still_file *owner,
                     const struct file_extents *file, uint32_t file_bytes,
                     const struct file_header *meta, uint32_t meta_bytes) {
    if (!s || !owner) return RETRY_LATER;
    if (!s->usb_only || !owner->is_arw) return KEEP_STOCK;
    if (!file || !meta || file_bytes<sizeof(*file) || meta_bytes<sizeof(*meta) ||
        meta->format!=4 || meta->size<8 || !file->count || file->count>8192 ||
        file_bytes!=sizeof(*file)+file->count*sizeof(struct extent) ||
        (file->mapped ? file->mapped_size!=meta->size : file->mapped_size!=0))
        return RETRY_LATER;
    struct still_file frame=*owner;
    frame.spans=file->spans;
    frame.count=file->count;
    frame.bytes=meta->size;
    return still_route(s,&frame);
}

/* A dedicated RAW worker transfers ownership of one acquired reference.
 * Even a successful acquisition can return no file. Always return that
 * reference through finish, without claiming the image was saved.
 * Preconditions: a unique, live owner per acquisition and serialized calls.
 * Invalid ownership, duplicate submission and disabled routing leave the
 * reference with the caller. */
int still_consume_acquired(struct still_sink *s, const struct still_file *owner,
                           const struct file_extents *file, uint32_t file_bytes,
                           const struct file_header *meta, uint32_t meta_bytes) {
    if (!s || !owner || !owner->lease || !owner->finish || s->busy)
        return RETRY_LATER;
    int rc=still_serialized(s,owner,file,file_bytes,meta,meta_bytes);
    if (rc!=RETRY_LATER) return rc;
    recorder_usb_trace("extent_param_bytes",file_bytes);
    recorder_usb_trace("metadata_param_bytes",meta_bytes);
    if (file && file_bytes>=sizeof(*file)) {
        recorder_usb_trace("extent_count",file->count);
        recorder_usb_trace("mapped_bytes",file->mapped_size);
    }
    if (meta && meta_bytes>=sizeof(*meta)) {
        recorder_usb_trace("file_bytes",meta->size);
        recorder_usb_trace("file_format",meta->format);
    }
    s->busy=1;
    owner->finish(owner->lease,IO_FAILED);
    s->busy=0;
    return IO_FAILED;
}

extern void arw_life(int);
extern int arw_is_armed(void);
/* Push interface for a producer that already holds the local DCF file. */
int mlv2_raw_start(struct still_sink *s) {
    if (!s || s->busy || s->usb_only) return RETRY_LATER;
    arw_life(1);
    if (!arw_is_armed()) return IO_FAILED;
    s->usb_only=1;
    return USB_SENT;
}

int mlv2_raw_stop(struct still_sink *s) {
    if (!s || s->busy) return RETRY_LATER;
    if (s->usb_only) arw_life(0);
    s->usb_only=0;
    return USB_SENT;
}

int mlv2_raw_poll(struct still_sink *s) {
    return still_poll(s);
}

static int normalize_spans(const struct still_file *f, struct extent *spans) {
#define REJECT(reason, value) do { recorder_usb_trace(reason,value); return 0; } while (0)
    if (!f->complete || !f->lease || !f->finish) REJECT("reject_owner",f->complete);
    if (!f->spans || ((uintptr_t)f->spans & 3u)) REJECT("reject_table",(uintptr_t)f->spans);
    if (!f->count || f->count>64) REJECT("reject_count",f->count);
    if (f->bytes<8 || f->bytes>(64u<<20)) REJECT("reject_bytes",f->bytes);
    if (!f->width || !f->height || f->width>65535 || f->height>65535)
        REJECT("reject_dimensions",f->width);

    /* The DCF writer can include up to one extra page at the tail.
     * Never change the producer's list or send the excess bytes. */
    uint32_t left=f->bytes, used=0, padding=0;
    for (uint32_t i=0;i<f->count;i++) {
        struct extent e=f->spans[i];
        if (!e.length) REJECT("reject_empty_index",i);
        int prefix=0;
#ifdef DCF_MIXED_BANKS
        prefix=dcf_prefix_extent(i,f->count,e.address,e.length) && e.length<left;
#endif
        if (!prefix && (e.address<0x80000000u || e.address>=0xc0000000u))
            REJECT("reject_address",e.address);
        if (e.length>0xc0000000u-e.address) REJECT("reject_end_index",i);
        uint32_t n=e.length<left?e.length:left;
        if (e.length-n>4096u-padding) REJECT("reject_padding",padding+e.length-n);
        padding+=e.length-n;
        if (n) {
            spans[used++]=(struct extent){e.address,n};
            left-=n;
        }
    }
    if (left) REJECT("reject_missing",left);
    return used;
#undef REJECT
}

#ifdef DCF_STOCK_PROBE
int dcf_check_spans(const struct still_file *f) {
    struct extent spans[64];
    return normalize_spans(f,spans);
}
#endif

int mlv2_raw_submit(struct still_sink *s, const struct still_file *f) {
    if (!s || !f) return RETRY_LATER;
    if (!s->usb_only || !f->is_arw) {
        recorder_usb_trace("reject_route",s->usb_only);
        return KEEP_STOCK;
    }
    if (s->busy) return RETRY_LATER;
    if (!arw_is_armed()) {
        recorder_usb_trace("reject_unarmed",0);
        return KEEP_STOCK;
    }
    struct extent spans[64];
    int used=normalize_spans(f,spans);
    if (!used) return KEEP_STOCK;
    struct still_file file=*f;
    file.spans=spans;
    file.count=used;
    return still_route(s,&file);
}

extern int arw_ready_for_file(void);
int mlv2_raw_dispatch(struct still_sink *s, const struct still_file *f,
                      struct mlv2_stock_writer *stock) {
    if (!stock || !stock->write) return RETRY_LATER;
    if (s && s->busy) return RETRY_LATER;
    if (s && s->usb_only && f && f->is_arw && f->complete &&
        arw_ready_for_file()) {
        int rc=mlv2_raw_submit(s,f);
        /* Even IO_FAILED may have consumed a partial file and released
         * its lease. Only KEEP_STOCK guarantees the caller still owns it. */
        if (rc!=KEEP_STOCK) return rc;
    }
    if (s) s->busy=1;
    stock->result=stock->write(stock->ctx);
    if (s) s->busy=0;
    return KEEP_STOCK;
}

enum phase { OFF, READY, ACTIVE, ACQUIRED, WAIT_DMA, FAULT };
struct raw_writer {
    struct still_sink sink;
    struct raw_provider ops;
    struct raw_view view;
    enum phase phase;
    uint32_t shot, pool_uid;
    int result;
};

uint32_t raw_writer_bytes(void) { return sizeof(struct raw_writer); }

/* The caller supplies zero-initialized, word-aligned storage. */
int raw_writer_start(struct raw_writer *w, const struct raw_provider *ops) {
    if (!w || !ops || !ops->acquire ||
        !ops->release || !ops->complete) return WRITER_FAILED;
    if (w->phase!=OFF) return WRITER_BUSY;
    w->ops=*ops;
    w->sink.usb_only=1;
    arw_life(1);
    if (!arw_is_armed()) return WRITER_FAILED;
    w->phase=READY;
    return WRITER_OK;
}

static void writer_finish(void *ctx, int status) {
    struct raw_writer *w=ctx;
    struct raw_provider *op=&w->ops;
    w->phase=ACTIVE;
    if (!status && op->commit && op->commit(op->ctx,w->pool_uid)) status=WRITER_FAILED;
    if (op->release(op->ctx,w->pool_uid)) status=WRITER_FAILED;
    if (op->complete(op->ctx,w->shot,status)) status=WRITER_STOPPED;
    w->result=status;
}

static int writer_result(struct raw_writer *w, int rc) {
    if (rc==DMA_PENDING) {
        w->phase=WAIT_DMA;
        return WRITER_PENDING;
    }
    w->phase=w->result==WRITER_OK ? READY : FAULT;
    return w->result;
}

static int writer_acquire(struct raw_writer *w, uint32_t shot, uint32_t pool_uid) {
    if (!w || w->phase==OFF || w->phase==FAULT) return WRITER_STOPPED;
    if (w->phase!=READY) return WRITER_BUSY;
    w->phase=ACTIVE;
    w->shot=shot;
    w->pool_uid=pool_uid;
    w->result=WRITER_FAILED;
    ml_memset(&w->view,0,sizeof(w->view));
    if (w->ops.acquire(w->ops.ctx,pool_uid,&w->view)) {
        if (w->ops.complete(w->ops.ctx,shot,WRITER_FAILED))
            w->result=WRITER_STOPPED;
        w->phase=FAULT;
        return w->result;
    }
    w->phase=ACQUIRED;
    return WRITER_PENDING;
}

/* Only the acquired provider reply survives. The original registration
 * message may already have been destroyed by the producer. */
static int writer_transfer(struct raw_writer *w) {
    w->phase=ACTIVE;
    struct raw_view view=w->view;
    ml_memset(&w->view,0,sizeof(w->view));
    const uint32_t *words=view.metadata;
    int valid=words && view.metadata_bytes>=16 &&
        !((uintptr_t)words&3u) && !((uintptr_t)view.extents&3u);
    struct still_file frame;
    ml_memset(&frame,0,sizeof(frame));
    frame.uid=w->shot;
    frame.width=valid?words[2]:0;
    frame.height=valid?words[3]:0;
    frame.is_arw=1;
    frame.complete=valid;
    frame.lease=w;
    frame.finish=writer_finish;
    int rc=still_consume_acquired(&w->sink,&frame,valid?view.extents:0,
                view.extent_bytes,view.metadata,view.metadata_bytes);
    return writer_result(w,rc);
}

int raw_writer_submit(struct raw_writer *w, uint32_t shot, uint32_t pool_uid) {
    int rc=writer_acquire(w,shot,pool_uid);
    return rc==WRITER_PENDING ? writer_transfer(w) : rc;
}

int raw_writer_poll(struct raw_writer *w) {
    if (w && w->phase==ACQUIRED) return writer_transfer(w);
    if (!w || w->phase!=WAIT_DMA) return WRITER_BUSY;
    return writer_result(w,still_poll(&w->sink));
}

int raw_writer_stop(struct raw_writer *w) {
    if (!w || w->phase==ACTIVE || w->phase==ACQUIRED || w->phase==WAIT_DMA) return WRITER_BUSY;
    arw_life(0);
    w->phase=OFF;
    return WRITER_OK;
}

_Static_assert((int)WRITER_PENDING == (int)MLV2_FRAME_PENDING &&
               (int)WRITER_BUSY == (int)MLV2_FRAME_BUSY, "frame status mismatch");

static int registered_submit(void *ctx, uint32_t shot, uint32_t pool_uid) {
    return raw_writer_submit(ctx, shot, pool_uid);
}
static int registered_poll(void *ctx) { return raw_writer_poll(ctx); }
static int registered_stop(void *ctx) { return raw_writer_stop(ctx); }

int raw_writer_listener(struct raw_writer *w, struct mlv2_frame_listener *out) {
    if (!w || !out || w->phase != READY) return WRITER_STOPPED;
    out->ctx = w;
    out->submit = registered_submit;
    out->poll = registered_poll;
    out->stop = registered_stop;
    return WRITER_OK;
}

static int defer_usb(void *ctx, uint32_t shot, uint32_t uid) {
    return writer_acquire(ctx,shot,uid);
}

int raw_writer_deferred_listener(struct raw_writer *w, struct mlv2_frame_listener *out) {
    int rc=raw_writer_listener(w,out);
    if (!rc) out->submit=defer_usb;
    return rc;
}
