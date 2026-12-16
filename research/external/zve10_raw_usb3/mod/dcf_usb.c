#include "../mlv2/mlv2_sys.h"
#include "../mlv2/mlv2_raw_destination.h"
#include "recorder_trace.h"

extern uint32_t __smod_bss[] __attribute__((visibility("hidden")));
extern int arw_ready_for_file(void);

struct dcf_state {
    uint32_t enabled, busy, sequence, trace_next, tracing;
    struct still_sink sink;
    uint32_t routing, retry, sent;
};
_Static_assert(sizeof(struct dcf_state)+20 <= 128, "SMOD BSS overflow");

static struct dcf_state *state(void) {
    /* transport.c owns the first five words. */
    return (struct dcf_state *)(__smod_bss + 5);
}

/* One serialized writer. Keep earlier runs across reboot and never
 * truncate a crash record when Mod Manager loads the package again. */
static void trace(const char *stage, uint32_t value) {
    char line[64];
    unsigned n = 0;
    while (*stage && n < sizeof(line)-10) line[n++] = *stage++;
    line[n++] = ' ';
    for (int shift=28; shift>=0; shift-=4) {
        unsigned digit = (value >> shift) & 15;
        line[n++] = digit < 10 ? '0'+digit : 'a'+digit-10;
    }
    line[n++] = '\n';
    int fd = ml_open("/log/RawUSBOnly.trace", ML_O_WR_CREAT_APP);
    if (fd < 0) return;
    int end = ml_sc3(19, fd, 0, 2); /* lseek(fd, 0, SEEK_END) */
    if (end >= 0 && (unsigned)end <= 8192-n) {
        int written = ml_write(fd, line, n);
        int synced = ml_sc3(118, fd, 0, 0); /* ARM Linux fsync */
        if (written != (int)n || synced) ml_log("dcf_trace_error", synced ? synced : written);
    }
    ml_close(fd);
}

void recorder_usb_trace(const char *stage, uint32_t value) {
    if (state()->tracing) trace(stage, value);
}

void dcf_life(int on) {
    /* The active call owns its sink until it returns, even during OFF. */
    if (on) __atomic_store_n(&state()->trace_next, 1, __ATOMIC_RELEASE);
    __atomic_store_n(&state()->enabled, on != 0, __ATOMIC_RELEASE);
    trace("dcf_enabled", on);
}

static void finish(void *lease, int status) {
    *(int *)lease = status;
}

#ifndef DCF_STOCK_PROBE
extern int dcf_destination_ready(void);
extern int dcf_format(uint32_t ctx, unsigned direct, const uint32_t *in,
                      uint32_t *out, uint32_t *retry, unsigned flags);

/* Both Seq implementations pass (seq, input, output). Mode 1 is RAW
 * alone. Enter the formatter before RecStartDcfContent, directory
 * selection, backup packs and the later AVI registration. */
int dcf_route(uint32_t *seq, const uint32_t *in, uint32_t *out, unsigned route) {
    struct dcf_state *s = state();
    const int failed = 0x12810001;
    if (!__atomic_load_n(&s->enabled, __ATOMIC_ACQUIRE)) return KEEP_STOCK;
    if (!in || !in[1]) return failed;
    uint32_t mode = ((const uint32_t *)in[1])[3396/4];
    if (mode != 1) return mode == 2 ? failed : KEEP_STOCK;
    if (!dcf_destination_ready()) return failed;
    if (!seq || !seq[2] || !out || !out[2] || !out[3] || !out[4] || !out[5])
        return failed;
    if (__atomic_exchange_n(&s->routing, 1, __ATOMIC_ACQUIRE)) return failed;
    unsigned log = __atomic_load_n(&s->trace_next, __ATOMIC_ACQUIRE);
    if (log) trace("memory_route", route);
    *(uint8_t *)out[2] = 0;
    *(uint32_t *)out[3] = 0;
    *(uint32_t *)out[4] = 0;
    *(uint32_t *)out[5] = 0;
    uint32_t local[5] = {(uint32_t)"OnMemory", in[1], in[2], in[3], in[4]};
    s->sent = 0;
    s->retry = 1;
    /* direct=1 requests Sony's physical list. The inner hook owns only
     * this private retry pointer. Never fall back to SD on a USB error. */
    int rc = dcf_format(seq[2], 1, local, out, &s->retry, 0);
    if (rc == KEEP_STOCK || (!rc && (!s->sent || s->retry != 2))) rc = failed;
    if (log) trace("memory_return", rc);
    __atomic_store_n(&s->routing, 0, __ATOMIC_RELEASE);
    return rc;
}
#endif

int dcf_submit(const uint32_t *args) {
    struct dcf_state *s = state();
#ifdef DCF_STOCK_PROBE
    const int error = KEEP_STOCK;
    if (!__atomic_load_n(&s->enabled, __ATOMIC_ACQUIRE)) return KEEP_STOCK;
#else
    const int error = 0x12810001;
    if (args[7] != (uint32_t)&s->retry ||
        !__atomic_load_n(&s->routing, __ATOMIC_ACQUIRE)) return KEEP_STOCK;
    if (s->sent) return error;
#endif
    if (__atomic_exchange_n(&s->busy, 1, __ATOMIC_ACQUIRE)) return error;
    s->tracing = __atomic_exchange_n(&s->trace_next, 0, __ATOMIC_ACQUIRE);
    recorder_usb_trace("dcf_enter",s->sequence+1);

    int result = error;
    int completion = RETRY_LATER;
    struct still_file file = {
        .uid = ++s->sequence,
        .spans = (const struct extent *)args[4],
        .count = args[5],
        .bytes = args[3],
        /* Full-size ZV-E10 stock RAW pilot. Wire metadata only. */
        .width = 6048, .height = 4024,
        .is_arw = 1, .complete = 1,
        .lease = &completion, .finish = finish
    };
    recorder_usb_trace("dcf_bytes", file.bytes);
    recorder_usb_trace("dcf_extents", file.count);
#ifdef DCF_STOCK_PROBE
    extern int dcf_check_spans(const struct still_file *);
    if (s->tracing && file.spans && !(args[4]&3) && file.count<=64) {
        for (uint32_t i=0;i<file.count && i<8;i++) {
            trace("span_addr",file.spans[i].address);
            trace("span_bytes",file.spans[i].length);
        }
    }
    recorder_usb_trace("stock_probe_used",dcf_check_spans(&file));
#else
    int start = mlv2_raw_start(&s->sink);
    recorder_usb_trace("usb_start", start);
    if (start != USB_SENT) goto done;
    int ready = arw_ready_for_file();
    recorder_usb_trace("usb_ready", ready);
    if (!ready) goto stop;

    int rc = mlv2_raw_submit(&s->sink, &file);
    /* The native caller owns the DMM reference. Returning early would
       permit reuse while the controller can still read the image. */
    recorder_usb_trace("submit_return", rc);
    while (rc == DMA_PENDING) {
        uint32_t delay[2] = {0, 2000000};
        ml_sc3(162, (int)delay, 0, 0);
        rc = mlv2_raw_poll(&s->sink);
    }
    if (rc == USB_SENT && completion == USB_SENT) {
        s->sent = 1;
        result = 0;
    }
stop:
    mlv2_raw_stop(&s->sink);
done:
#endif
    recorder_usb_trace("dcf_result", result);
    s->tracing = 0;
    __atomic_store_n(&s->busy, 0, __ATOMIC_RELEASE);
    return result;
}
