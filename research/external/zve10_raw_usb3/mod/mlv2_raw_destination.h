#ifndef MLV2_RAW_DESTINATION_H
#define MLV2_RAW_DESTINATION_H
#include <stdint.h>

/* Source-linked, one serialized producer, zero-initialized sink, exclusive
 * transport. Do not mix with the pull-based raw_writer on the same device.
 * The producer owns the completed ARW, including its logical byte count.
 * Only trailing allocation padding is allowed. Keep the image pinned until
 * finish. Descriptor storage may be reclaimed when submit returns. */
struct extent { uint32_t address, length; };
enum disposition { USB_SENT=0, KEEP_STOCK=1, IO_FAILED=-1, DMA_PENDING=-2,
                   RETRY_LATER=-3 };
struct still_file {
    uint64_t uid;
    const struct extent *spans;
    uint32_t count, bytes, width, height;
    uint32_t is_arw, complete;
    void *lease;
    /* The owner releases the file upon this notification. USB_SENT means
     * device transfer completion only. IO_FAILED must be surfaced as loss. */
    void (*finish)(void *lease, int result);
};
struct still_sink {
    uint32_t usb_only;
    uint32_t busy;
    void *pending_lease;
    void (*pending_finish)(void *, int);
};


/* KEEP_STOCK or RETRY_LATER leaves ownership with the caller.
 * DMA_PENDING requires polling and prohibits stop/unload. Other submit
 * results deliver exactly one synchronous finish notification. */
int mlv2_raw_start(struct still_sink *);
int mlv2_raw_submit(struct still_sink *, const struct still_file *);
int mlv2_raw_poll(struct still_sink *);
int mlv2_raw_stop(struct still_sink *);

/* Producer-owned stock operation. ctx retains the full original request.
 * KEEP_STOCK from dispatch means write was already called once and result
 * is its unmodified return value. Never resubmit this request on that path.
 * All other outcomes leave result untouched. Single serialized worker. */
struct mlv2_stock_writer {
    int (*write)(void *ctx);
    void *ctx;
    int result;
};
int mlv2_raw_dispatch(struct still_sink *, const struct still_file *,
                      struct mlv2_stock_writer *);
#endif
