#ifndef MWF_POOL_H
#define MWF_POOL_H
#include "still_writer.h"
struct mwf_pool;
struct mlv2_frame_slot;
/* All three objects require zeroed word-aligned storage on the same worker.
 * Use the registered media port and UID. Do not call on the service thread.
 * Negative detach means the objects must remain live. Never replay an
 * uncertain release. No SD or recorder completion is sent by this observer. */
uint32_t mwf_pool_bytes(void);
int mwf_pool_attach(struct mwf_pool *, uint32_t port, struct raw_writer *,
                    struct mlv2_frame_slot *);
int mwf_pool_detach(struct mwf_pool *, struct raw_writer *, struct mlv2_frame_slot *);
/* One call per successful primary registration on the observer worker.
 * The producer must keep the ObjMsg and registered image valid through
 * acquisition. Returns MLV2_FRAME_IDLE for unrelated registrations.
 * The caller owns the message and must poll the slot on WRITER_PENDING. */
int mwf_pool_registered(struct mwf_pool *, uint32_t primary_port,
                        int registration_status, const void *message);
#endif
