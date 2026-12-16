/* ZV-E10 2.03, in-process MWF client. The STLP envelope contains
 * process-local ObjMsg pointers. Never send it across a process boundary.
 * Only use from a serialized worker independent of the pool service. */
#include "mwf_pool.h"
#include "recorder_trace.h"
#include "../mlv2/registered_frame.h"

typedef uint32_t U;
/* Dedicated writer build has its own transport state. */
#ifndef MWF_SMOD
__attribute__((visibility("hidden"))) volatile U __smod_bss[5];
#endif
typedef struct { U words[2]; } Msg;
typedef struct { U words[2]; } Param;
typedef struct { U words[6]; } Sender;
struct request { U tag; Msg *in, *out; };
_Static_assert(sizeof(struct request)==12, "ARM32 STLP envelope");

#define EVENT "_ZN3MWF12EventWrapper"
#define MSG "_ZN3MWF6ObjMsg"
#define SCALAR "3MWF17ParamStd_Template"
extern void sender_init(Sender *) __asm__(EVENT "C1Ev");
extern void sender_id(Sender *, U) __asm__(EVENT "9SetSendIdEj");
extern void sender_destroy(Sender *) __asm__(EVENT "D1Ev");
extern int exchange(Sender *,struct request *,int,void *,int)
    __asm__(EVENT "11SendAndRecvEPviS1_i");
extern void msg_init(Msg *,U,U) __asm__(MSG "C1Ejj");
extern void msg_empty(Msg *) __asm__(MSG "C1Ev");
extern void msg_destroy(Msg *) __asm__(MSG "D1Ev");
extern void add(Msg *,U,const Param *) __asm__(MSG "8AddParamEjRKNS_5ParamE");
extern const void *get(const void *,U,U)
    __asm__("_ZNK3MWF6ObjMsg8GetParamEjNS_5Param4TypeE");
extern int integer(const void *) __asm__("_ZNK" SCALAR "IiLNS_5Param4TypeE7EE8GetValueEv");
extern const void *value(const void *) __asm__("_ZNK3MWF6Struct8GetValueEv");
extern U bytes(const void *) __asm__("_ZNK3MWF6Struct7GetSizeEv");

#define FIELD(name,ctype,letter,id) \
extern void name##_init(Param *,ctype) __asm__("_ZN" SCALAR "I" letter "LNS_5Param4TypeE" #id "EEC1E" letter); \
extern void name##_end(Param *) __asm__("_ZN" SCALAR "I" letter "LNS_5Param4TypeE" #id "EED1Ev"); \
static int name(Msg *m,U key,ctype v) { \
    Param p; name##_init(&p,v); add(m,key,&p); name##_end(&p); \
    return get(m,key,id) != 0; \
}
FIELD(put_u32,U,"j",8)
FIELD(put_int,int,"i",7)
FIELD(put_bool,_Bool,"b",1)

enum state { CLOSED, OPEN, HELD, UNCERTAIN };
struct mwf_pool {
    Sender sender;
    Msg reply;
    U port, uid;
    struct raw_writer *writer;
    struct mlv2_frame_slot *slot;
    enum state state;
};
U mwf_pool_bytes(void) { return sizeof(struct mwf_pool); }

static int request(struct mwf_pool *p,U cmd,U uid,Msg *reply) {
    Msg m;
    msg_init(&m,0x6108,cmd);
    int ok=put_u32(&m,0x1002,p->port) && put_u32(&m,0x1003,uid);
    if (cmd==0x1009 && ok)
        ok=put_int(&m,0x3001,2) && put_bool(&m,0x5002,0) && put_bool(&m,0x1007,1);
    int result=-1;
    if (ok) {
        struct request envelope={0x504c5453,&m,reply};
        int rc=exchange(&p->sender,&envelope,sizeof envelope,0,0);
        const void *status=rc ? 0 : get(reply,0x1001,7);
        if (status) result=integer(status);
        else p->state=UNCERTAIN; /* No blind retries on an ambiguous RPC. */
    }
    msg_destroy(&m);
    return result;
}

static int acquire(void *ctx,U uid,struct raw_view *v) {
    struct mwf_pool *p=ctx;
    if (p->state!=OPEN) return -1;
    v->extents=0;
    v->metadata=0;
    v->extent_bytes=v->metadata_bytes=0;
    msg_empty(&p->reply);
    int rc=request(p,0x1009,uid,&p->reply);
    if (rc) {
        recorder_usb_trace("get_image",rc);
        msg_destroy(&p->reply);
        return -1;
    }
    p->uid=uid;
    p->state=HELD;
    /* A successful GetImage owns a reference even with missing RAW. */
    const void *raw=get(&p->reply,0x3010,41);
    if (!raw) {
        recorder_usb_trace("missing_raw",uid);
        return 0;
    }
    const void *list=get(raw,0x5007,40), *meta=get(raw,0x5008,40);
    if (list && meta) {
        v->extent_bytes=bytes(list);
        v->extents=value(list);
        v->metadata_bytes=bytes(meta);
        v->metadata=value(meta);
    } else recorder_usb_trace("missing_raw_params", (!!list<<1)|!!meta);
    return 0;
}
static int release(void *ctx,U uid) {
    struct mwf_pool *p=ctx;
    if (p->state!=HELD || uid!=p->uid) return -1;
    Msg reply;
    msg_empty(&reply);
    int rc=request(p,0x100b,uid,&reply);
    msg_destroy(&reply);
    msg_destroy(&p->reply);
    p->state=rc ? UNCERTAIN : OPEN;
    return rc;
}
static int complete(void *ctx,U shot,int result) {
    (void)shot; (void)result;
    return ((struct mwf_pool *)ctx)->state==OPEN ? 0 : -1;
}

int mwf_pool_attach(struct mwf_pool *p,U port,struct raw_writer *writer,
                    struct mlv2_frame_slot *slot) {
    if (!p || !writer || !slot || p->state!=CLOSED || slot->listener.ctx ||
        slot->active || slot->pending) return -1;
    sender_init(&p->sender);
    sender_id(&p->sender,0x013583cf);
    p->port=port;
    p->writer=writer;
    p->slot=slot;
    p->state=OPEN;
    struct raw_provider ops={p,acquire,0,release,complete};
    struct mlv2_frame_listener listener;
    int rc=raw_writer_start(writer,&ops);
    if (!rc) {
        rc=raw_writer_deferred_listener(writer,&listener);
        if (!rc) rc=mlv2_frame_attach(slot,&listener);
        if (!rc) return 0;
        raw_writer_stop(writer);
    }
    sender_destroy(&p->sender);
    p->state=CLOSED;
    return rc;
}
int mwf_pool_detach(struct mwf_pool *p,struct raw_writer *writer,
                    struct mlv2_frame_slot *slot) {
    if (!p || p->state!=OPEN || p->writer!=writer || p->slot!=slot) return -1;
    int rc=mlv2_frame_detach(slot,writer);
    if (!rc) {
        sender_destroy(&p->sender);
        p->state=CLOSED;
    }
    return rc;
}


/* Borrowed recorder ObjMsg, after successful registration. The primary port
 * must be the one used at attach. Do not infer an identity from progress. */
extern U unsigned_value(const void *)
    __asm__("_ZNK" SCALAR "IjLNS_5Param4TypeE8EE8GetValueEv");

int mwf_pool_registered(struct mwf_pool *p, U primary_port,
                        int registration_status, const void *message) {
    if (!p || !message || p->state==CLOSED || p->state==UNCERTAIN)
        return WRITER_STOPPED;
    if (registration_status || primary_port!=p->port) return MLV2_FRAME_IDLE;
    if (p->state==HELD || p->slot->pending || p->slot->active) return WRITER_BUSY;
    if (p->slot->listener.ctx!=p->writer) return WRITER_STOPPED;
    /* Multi-destination records need a verified per-port mapping. */
    if (get(message,0x10000019,8) || get(message,0x1000001a,8))
        return MLV2_FRAME_IDLE;
    const void *id=get(message,0x10000018,8);
    if (!id) return MLV2_FRAME_IDLE;
    U uid=unsigned_value(id);
    if (!uid) return MLV2_FRAME_IDLE;
    const void *info=get(message,0x10000003,41);
    const void *shot=info ? get(info,0x1000,8) : 0;
    if (!shot) return MLV2_FRAME_IDLE;
    return mlv2_frame_registered(p->slot,unsigned_value(shot),uid);
}
