#ifndef MLV2_REGISTERED_FRAME_H
#define MLV2_REGISTERED_FRAME_H
#include <stdint.h>

/* One zero-initialized slot per serialized capture worker. The producer
 * guarantees that the registered image is acquirable until submit returns.
 * The listener must acquire its own reference before asynchronous use.
 * Do not run on the UI thread. Drain and detach before freeing either side. */
enum mlv2_frame_status {
    MLV2_FRAME_IDLE = 1, MLV2_FRAME_PENDING = -2, MLV2_FRAME_BUSY = -3
};
struct mlv2_frame_listener {
    void *ctx;
    int (*submit)(void *, uint32_t shot, uint32_t pool_uid);
    int (*poll)(void *);
    int (*stop)(void *);
};
struct mlv2_frame_slot {
    struct mlv2_frame_listener listener;
    uint32_t active, pending;
};
int mlv2_frame_attach(struct mlv2_frame_slot *, const struct mlv2_frame_listener *);
int mlv2_frame_registered(struct mlv2_frame_slot *, uint32_t shot, uint32_t pool_uid);
int mlv2_frame_poll(struct mlv2_frame_slot *);
int mlv2_frame_detach(struct mlv2_frame_slot *, void *owner);
#endif
