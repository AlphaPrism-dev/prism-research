#ifndef STILL_WRITER_H
#define STILL_WRITER_H
#include <stdint.h>

/* All methods run on one serialized worker. Context and writer storage
 * remain valid through any deferred completion. Only one active writer. */
struct raw_view {
    const void *extents;
    uint32_t extent_bytes;
    const void *metadata;
    uint32_t metadata_bytes;
};
struct raw_provider {
    void *ctx;
    /* Zero transfers one image reference, even if the view is empty. */
    int (*acquire)(void *, uint32_t pool_uid, struct raw_view *);
    /* Optional for a secondary consumer. Only the destination owner may
     * commit delivery. An observer leaves Sony's written state untouched. */
    int (*commit)(void *, uint32_t pool_uid);
    int (*release)(void *, uint32_t pool_uid);
    /* Receives the capture ID, never the pool UID. For an observer this
     * acknowledges only its own work, never the stock writer's work. */
    int (*complete)(void *, uint32_t shot, int result);
};
enum writer_result {
    WRITER_OK=0, WRITER_FAILED=-1, WRITER_PENDING=-2,
    WRITER_BUSY=-3, WRITER_STOPPED=-4
};
struct raw_writer;
uint32_t raw_writer_bytes(void);
int raw_writer_start(struct raw_writer *, const struct raw_provider *);
int raw_writer_submit(struct raw_writer *, uint32_t shot, uint32_t pool_uid);
int raw_writer_poll(struct raw_writer *);
int raw_writer_stop(struct raw_writer *);
struct mlv2_frame_listener;
int raw_writer_listener(struct raw_writer *, struct mlv2_frame_listener *);
/* Requires reply-backed view storage valid until release. Poll after
 * successful acquisition to start transfer, then until terminal status. */
int raw_writer_deferred_listener(struct raw_writer *, struct mlv2_frame_listener *);
#endif
