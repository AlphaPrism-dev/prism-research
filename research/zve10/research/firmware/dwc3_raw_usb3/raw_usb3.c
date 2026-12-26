#include <stdint.h>
#include <stddef.h>
#include "dcf_extent.h"

typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef u32      dma_addr_t;
typedef u32      gfp_t;

#define GFP_ATOMIC  0x20u
#define GFP_KERNEL  0xd0u
#define USB_SPEED_SUPER 5

struct list_head {
    struct list_head *next, *prev;
};

struct usb_ctrlrequest {
    u8  bRequestType;
    u8  bRequest;
    u16 wValue;
    u16 wIndex;
    u16 wLength;
} __attribute__((packed));

struct usb_ep;
struct usb_request;
struct usb_gadget;
struct usb_gadget_driver;

struct usb_ep_ops {
    int  (*enable)(struct usb_ep *ep, const void *desc);
    int  (*disable)(struct usb_ep *ep);
    struct usb_request *(*alloc_request)(struct usb_ep *ep, gfp_t gfp_flags);
    void (*free_request)(struct usb_ep *ep, struct usb_request *req);
    int  (*queue)(struct usb_ep *ep, struct usb_request *req, gfp_t gfp_flags);
    int  (*dequeue)(struct usb_ep *ep, struct usb_request *req);
    int  (*set_halt)(struct usb_ep *ep, int value);
    int  (*set_wedge)(struct usb_ep *ep);
    int  (*fifo_status)(struct usb_ep *ep);
    void (*fifo_flush)(struct usb_ep *ep);
};

/* Offsets verified directly against libcomposite.ko and vmlinux.bin */
struct usb_ep {
    void *driver_data;              /* +0x00 */
    const char *name;               /* +0x04 */
    const struct usb_ep_ops *ops;   /* +0x08 */
    struct list_head ep_list;       /* +0x0c */
    u16 maxpacket;                  /* +0x14 */
    u16 max_streams;                /* +0x16 */
    u16 reserved;                   /* +0x18 */
    u8  mult_maxburst;              /* +0x1a: bits 6:2 = maxburst (dwc3 subtracts 1) */
    u8  address;                    /* +0x1b */
    const void *desc;               /* +0x1c */
    const void *comp_desc;          /* +0x20 */
};

struct usb_request {
    void *buf;                      /* +0x00 */
    unsigned length;                /* +0x04 */
    dma_addr_t dma;                 /* +0x08 */
    void *sg;                       /* +0x0c */
    unsigned num_sgs;               /* +0x10 */
    unsigned num_mapped_sgs;        /* +0x14 */
    u16 stream_id;                  /* +0x18 */
    u8  flags;                      /* +0x1a: bit1 = zero */
    u8  pad;                        /* +0x1b */
    void (*complete)(struct usb_ep *ep, struct usb_request *req); /* +0x1c */
    void *context;                  /* +0x20 */
    struct list_head list;          /* +0x24 */
    int status;                     /* +0x2c */
    unsigned actual;                /* +0x30 */
};

struct usb_gadget {
    struct work_struct_pad { u32 w[4]; } work; /* +0x00..0x0f */
    const void *ops;                /* +0x10 */
    struct usb_ep *ep0;             /* +0x14 */
    struct list_head ep_list;       /* +0x18 */
    int speed;                      /* +0x20 */
    int max_speed;                  /* +0x24 */
    int state;                      /* +0x28 */
    const char *name;               /* +0x2c */
    u8  dev_and_rest[128];          /* +0x30: struct device dev */
};

/* 88 bytes (0x58) verified against usb_composite_probe */
struct usb_gadget_driver {
    const char *function;           /* +0x00 */
    int max_speed;                  /* +0x04 */
    int (*bind)(struct usb_gadget *, struct usb_gadget_driver *); /* +0x08 */
    void (*unbind)(struct usb_gadget *);                          /* +0x0c */
    int (*setup)(struct usb_gadget *, const struct usb_ctrlrequest *); /* +0x10 */
    void (*disconnect)(struct usb_gadget *);                      /* +0x14 */
    void (*suspend)(struct usb_gadget *);                         /* +0x18 */
    void (*resume)(struct usb_gadget *);                          /* +0x1c */
    struct {
        const char *name;           /* +0x20 */
        void *bus;                  /* +0x24 */
        void *owner;                /* +0x28 */
        u8 rest[44];                /* +0x2c..0x57 */
    } driver;
};

/* Kernel exports */
extern int  usb_gadget_probe_driver(struct usb_gadget_driver *driver);
extern int  usb_gadget_unregister_driver(struct usb_gadget_driver *driver);
extern int  printk(const char *fmt, ...);
extern void *__kmalloc(size_t size, gfp_t flags);
extern void kfree(const void *objp);
extern void *__arm_ioremap(unsigned long phys_addr, size_t size, unsigned int mtype);
extern void __iounmap(volatile void *addr);
extern void ___dma_single_cpu_to_dev(const void *kaddr, u32 size, int dir);
extern long probe_kernel_write(void *dst, const void *src, unsigned long size);
extern void msleep(unsigned int msecs);
extern void *kthread_create_on_node(int (*threadfn)(void *data), void *data, int node, const char *namefmt, ...);
extern int  wake_up_process(void *p);
extern void __migrate_disable(void);
extern void __migrate_enable(void);
extern void rt_spin_lock(void *lock);
extern void rt_spin_unlock(void *lock);
extern void *memcpy(void *dst, const void *src, size_t n);
extern void *memset(void *s, int c, size_t n);
extern int  misc_register(void *misc);
extern int  misc_deregister(void *misc);
extern unsigned long __copy_from_user(void *to, const void *from, unsigned long n);
extern unsigned long __copy_to_user(void *to, const void *from, unsigned long n);
extern void __init_waitqueue_head(void *q);
extern void complete(void *x);
extern long wait_for_completion_interruptible_timeout(void *x, unsigned long timeout);
extern unsigned long long sched_clock(void);

struct scatterlist {
    u32 page_link;
    u32 offset;
    u32 length;
    u32 dma_address;
};

struct raw_completion {
    u32 done;
    u8  wait[60];
};

struct raw_miscdevice {
    int minor;
    const char *name;
    const void *fops;
    struct list_head list;
    void *parent;
    void *this_device;
    u32 pad[4];
};

#define RAW_MAX_EXTENTS    26u
#define RAW_SG_MAX_TRBS    30u
#define RAW_SG_BUDGET      28u /* includes wire header and optional ZLP */
#define RAW_FORMAT_ARW     4u
#define RAW_FORMAT_BAYER12_W0 5u
#define RAW_MAX_ARW_BYTES  (64u * 1024u * 1024u)
#define RAW_SG_HW_SLOTS    4u
#define RAW_SG_SW_SLOTS    16u  /* power of 2 */
#define RAW_SG_DONE_SLOTS  16u  /* power of 2 */
#define RAW_SG_SPLIT_MAX   (8u * 1024u * 1024u)
#define RAW_WIRE_MAGIC     0x33425355u /* 'USB3' */
#define RAW_FLAG_ZLP       0x0001u
#define RAW_FLAG_STRIDED   0x8000u

enum {
    MODE_BENCH = 0,
    MODE_SG_FRAMES = 1
};

struct raw_usb3_extent {
    u32 phys_addr;
    u32 length;
};

struct raw_usb3_frame_desc {
    uint64_t uid;
    u32 frame_id;
    u32 payload_len;
    u16 width;
    u16 height;
    u16 format;
    u16 n_extents;
    u32 flags;     /* ARW high 16 bits = chunk count, frame_id = zero-based index */
    u32 reserved;  /* ARW total file bytes, zero with count zero for one record */
    struct raw_usb3_extent ext[RAW_MAX_EXTENTS];
};

#define RAW_LEGACY_BYTES offsetof(struct raw_usb3_frame_desc, ext[12])
_Static_assert(RAW_LEGACY_BYTES == 128 && sizeof(struct raw_usb3_frame_desc) == 240,
               "unexpected frame ABI");
_Static_assert(RAW_SG_BUDGET <= RAW_SG_MAX_TRBS, "SG storage too small");

struct raw_usb3_wire_hdr {
    u32 magic;
    u32 header_bytes;
    uint64_t uid;
    uint64_t timestamp_ns;
    u32 frame_id;
    u32 payload_len;
    u16 width;
    u16 height;
    u16 format;
    u16 flags;
    u32 n_extents;
    u32 first_phys;
    u32 reserved[4];
};

struct raw_usb3_done {
    uint64_t uid;
    u32 frame_id;
    u32 bytes_sent;
    int32_t status;
    u32 completed_count;
};

struct raw_usb3_wait_req {
    u32 timeout_ms;
    u32 got_one;
    struct raw_usb3_done done;
};

struct raw_usb3_stats {
    u32 mode;
    u32 configured;
    u32 streaming;
    u32 hw_mask;
    u32 active_trbs;
    u32 sw_pending;
    u32 done_pending;
    u32 completed_urbs;
};

typedef char raw_hdr_size_chk[sizeof(struct raw_usb3_wire_hdr) == 64 ? 1 : -1];

#define RAW_IOC_MAGIC       'R'
#define RAW_IOW(nr, sz)     ((1u << 30) | (((u32)(sz) & 0x3fffu) << 16) | ((u32)RAW_IOC_MAGIC << 8) | ((nr) & 0xffu))
#define RAW_IOWR(nr, sz)    ((3u << 30) | (((u32)(sz) & 0x3fffu) << 16) | ((u32)RAW_IOC_MAGIC << 8) | ((nr) & 0xffu))
#define RAW_IOR(nr, sz)     ((2u << 30) | (((u32)(sz) & 0x3fffu) << 16) | ((u32)RAW_IOC_MAGIC << 8) | ((nr) & 0xffu))

#define RAW_IOC_SET_MODE    RAW_IOW(1u, sizeof(u32))
#define RAW_IOC_QUEUE_FRAME RAW_IOW(2u, sizeof(struct raw_usb3_frame_desc))
#define RAW_IOC_QUEUE_LEGACY RAW_IOW(2u, RAW_LEGACY_BYTES)
#define RAW_IOC_WAIT_DONE   RAW_IOWR(3u, sizeof(struct raw_usb3_wait_req))
#define RAW_IOC_GET_STATS   RAW_IOR(4u, sizeof(struct raw_usb3_stats))

int init_module(void);
void cleanup_module(void);

/* 316 bytes (0x13c) matching g_mass_storage.ko */
struct raw_module_layout {
    u32 pad0[3];
    char name[60];
    u8 pad1[116];   /* 0x48..0xbb */
    int (*init)(void);  /* 0xbc */
    u8 pad2[116];   /* 0xc0..0x133 */
    void (*exit)(void); /* 0x134 */
    u32 pad3;       /* 0x138 */
} __this_module __attribute__((section(".gnu.linkonce.this_module"), aligned(4))) = {
    .name = "raw_usb3",
    .init = init_module,
    .exit = cleanup_module,
};

static const char __modinfo_license[] __attribute__((section(".modinfo"), used)) = "license=GPL";
static const char __modinfo_vermagic[] __attribute__((section(".modinfo"), used)) =
    "vermagic=3.0.27_nl-rt106+ SMP preempt mod_unload ARMv7 ";

#define MAX_REQS  16
#define BUF_SIZE  (1024 * 1024)

static struct usb_gadget *g_gadget;
static struct usb_ep *g_ep_in;
static struct usb_request *g_ep0_req;
static u8 *g_ep0_buf;

static struct usb_request *g_reqs[MAX_REQS];
static u8 *g_bufs[MAX_REQS];
static dma_addr_t g_saved_dma[MAX_REQS];
static u32 g_n_reqs = 0;
static u32 g_buf_size = BUF_SIZE;
static volatile int g_use_fast_queue = 0;
static volatile int g_streaming = 0;
static volatile int g_configured = 0;
static volatile u32 g_completed_urbs = 0;
static volatile u8 *g_dwc3_regs = NULL;

/* Physical SG zero-copy frame state */
#ifdef RAW_CAPTURE_ONLY
static volatile u32 g_mode = MODE_SG_FRAMES;
#else
static volatile u32 g_mode = MODE_BENCH;
#endif
static struct usb_request *g_sg_reqs[RAW_SG_HW_SLOTS];
static struct scatterlist g_sg_lists[RAW_SG_HW_SLOTS][RAW_SG_MAX_TRBS];
static u8 *g_sg_hdr_virt = NULL;
static dma_addr_t g_sg_hdr_dma = 0;
static struct {
    uint64_t uid;
    u32 frame_id;
    u32 bytes;
    u32 done_bytes;
    u32 trbs;
    u32 is_last;
} g_sg_slot_meta[RAW_SG_HW_SLOTS];
static u32 g_sg_hw_mask = 0;
static u32 g_sg_active_trbs = 0;
static struct raw_usb3_frame_desc g_sg_sw[RAW_SG_SW_SLOTS];
static u32 g_sg_sw_head = 0;
static u32 g_sg_sw_tail = 0;
static u32 g_sg_sw_off = 0;
static struct raw_usb3_done g_sg_done[RAW_SG_DONE_SLOTS];
static u32 g_sg_done_head = 0;
static u32 g_sg_done_tail = 0;
static struct raw_completion g_sg_done_comp;
static u32 g_sg_last_uid_lo = 0;
static u32 g_sg_last_bytes = 0;
static int32_t g_sg_last_status = 0;
#ifndef RAW_CAPTURE_ONLY
static u32 g_sg_test_seq = 1;
#endif
static int g_misc_registered = 0;
static int g_unmap_hook_installed = 0;
static u32 g_saved_unmap[2];

/* Descriptors */
#ifndef RAW_COMPOSITE
static u8 dev_desc[18] = {
    18,         /* bLength */
    0x01,       /* bDescriptorType: DEVICE */
    0x00, 0x03, /* bcdUSB: 3.00 */
    0x00,       /* bDeviceClass */
    0x00,       /* bDeviceSubClass */
    0x00,       /* bDeviceProtocol */
    9,          /* bMaxPacketSize0: 512 (2^9) for SS */
    0x09, 0x12, /* idVendor: 0x1209 (pid.codes test) */
    0x30, 0x5A, /* idProduct: 0x5A30 */
    0x00, 0x01, /* bcdDevice: 1.00 */
    1,          /* iManufacturer */
    2,          /* iProduct */
    3,          /* iSerialNumber */
    1           /* bNumConfigurations */
};

static const u8 bos_desc[22] = {
    /* BOS */
    5, 0x0F, 22, 0, 2,
    /* USB 2.0 Extension */
    7, 0x10, 0x02, 0x02, 0x00, 0x00, 0x00,
    /* SuperSpeed Device Capability */
    10, 0x10, 0x03, 0x00, 0x0E, 0x00, 0x03, 0x0A, 0xFF, 0x07
};
#endif

static u8 ss_cfg_desc[31] = {
    /* Configuration */
    9, 0x02, 31, 0, 1, 1, 0, 0x80, 50,
    /* Interface */
    9, 0x04, 0, 0, 1, 0xFF, 0x00, 0x00, 0,
    /* Endpoint IN */
    7, 0x05, 0x81, 0x02, 0x00, 0x04, 0x00,
    /* SS Endpoint Companion: bMaxBurst = 15 (16 packets/burst) */
    6, 0x30, 15, 0, 0, 0
};

static u8 hs_cfg_desc[25] = {
    /* Configuration */
    9, 0x02, 25, 0, 1, 1, 0, 0x80, 50,
    /* Interface */
    9, 0x04, 0, 0, 1, 0xFF, 0x00, 0x00, 0,
    /* Endpoint IN */
    7, 0x05, 0x81, 0x02, 0x00, 0x02, 0x00
};

#ifndef RAW_COMPOSITE
static const u8 str_lang[4] = { 4, 0x03, 0x09, 0x04 };
static const u8 str_mfg[10] = { 10, 0x03, 'S',0,'o',0,'n',0,'y',0 };
static const u8 str_prod[18] = { 18, 0x03, 'R',0,'a',0,'w',0,'U',0,'S',0,'B',0,'3',0,'0',0 };
static const u8 str_ser[10] = { 10, 0x03, '0',0,'0',0,'0',0,'1',0 };
#endif

/* MS OS 1.0 String Descriptor (index 0xEE) + Extended Compat ID */
static const u8 str_msft[18] = {
    18, 0x03, 'M',0,'S',0,'F',0,'T',0,'1',0,'0',0,'0',0, 0x20, 0x00
};
#ifndef RAW_COMPOSITE
static const u8 ms_compat_id[40] = {
    40, 0, 0, 0,        /* dwLength */
    0x00, 0x01,         /* bcdVersion = 1.00 */
    0x04, 0x00,         /* wIndex = 4 (Extended Compat ID) */
    1, 0,0,0,0,0,0,0,   /* bCount = 1 */
    0, 1,               /* bFirstInterfaceNumber = 0, reserved = 1 */
    'W','I','N','U','S','B',0,0, /* compatibleID */
    0,0,0,0,0,0,0,0,    /* subCompatibleID */
    0,0,0,0,0,0         /* reserved */
};
#endif

#ifdef RAW_COMPOSITE
static volatile int g_composite_is_pc_remote = 0;
static u8 g_raw_intf_num = 1u;
static u8 g_raw_ep_addr = 0x84u;
static u8 g_fake_ep_drv_data[8] = { 0 };
static u32 g_stock_txfifo_ram_end = 0u;
static volatile u8 g_ep0_hook_dtype = 0u;
static volatile u16 g_ep0_hook_wlen = 0u;
static const struct usb_ep_ops *g_saved_ep0_ops = NULL;
static struct usb_ep_ops g_proxy_ep0_ops;

static u8 ms_compat_id_comp[40] = {
    40, 0, 0, 0,        /* dwLength */
    0x00, 0x01,         /* bcdVersion = 1.00 */
    0x04, 0x00,         /* wIndex = 4 (Extended Compat ID) */
    1, 0,0,0,0,0,0,0,   /* bCount = 1 */
    1, 1,               /* bFirstInterfaceNumber (patched dynamically), reserved = 1 */
    'W','I','N','U','S','B',0,0, /* compatibleID */
    0,0,0,0,0,0,0,0,    /* subCompatibleID */
    0,0,0,0,0,0         /* reserved */
};

/* MS OS 1.0 Extended Properties: DeviceInterfaceGUIDs = {18e9442e-d021-4a61-ad87-3ca61ee77509} */
static const u8 ms_ext_prop_guid[146] = {
    146, 0, 0, 0,       /* dwLength = 146 */
    0x00, 0x01,         /* bcdVersion = 1.00 */
    0x05, 0x00,         /* wIndex = 5 (Extended Properties) */
    0x01, 0x00,         /* wCount = 1 */
    136, 0, 0, 0,       /* dwSize = 136 */
    0x07, 0, 0, 0,      /* dwPropertyDataType = REG_MULTI_SZ (7) */
    42, 0,              /* wPropertyNameLength = 42 */
    'D',0,'e',0,'v',0,'i',0,'c',0,'e',0,'I',0,'n',0,
    't',0,'e',0,'r',0,'f',0,'a',0,'c',0,'e',0,'G',0,
    'U',0,'I',0,'D',0,'s',0, 0,0,
    80, 0, 0, 0,        /* dwPropertyDataLength = 80 */
    '{',0,'1',0,'8',0,'e',0,'9',0,'4',0,'4',0,'2',0,
    'e',0,'-',0,'d',0,'0',0,'2',0,'1',0,'-',0,'4',0,
    'a',0,'6',0,'1',0,'-',0,'a',0,'d',0,'8',0,'7',0,
    '-',0,'3',0,'c',0,'a',0,'6',0,'1',0,'e',0,'e',0,
    '7',0,'7',0,'5',0,'0',0,'9',0,'}',0, 0,0, 0,0
};
_Static_assert(sizeof(ms_ext_prop_guid) == 146, "MS OS Extended Property size");
#endif

static void tune_dwc3_regs(void) {
    if (!g_dwc3_regs) return;
    *(volatile u32 *)(g_dwc3_regs + 0xc100) = 0x0000000f; /* GSBUSCFG0: INCR4/8/16 */
    *(volatile u32 *)(g_dwc3_regs + 0xc104) = 0x00000f00; /* GSBUSCFG1: PIPETRANSLIMIT=15 */
    *(volatile u32 *)(g_dwc3_regs + 0xc108) = 0x24100000; /* GTXTHRCFG: TX thr enable */
#ifdef RAW_COMPOSITE
    {
        u8 *dep = (u8 *)g_ep_in;
        u8 *dwc = dep ? *(u8 **)(dep + 0x48) : NULL;
        u32 my_fifo = dep ? (u32)(*(u8 *)(dep + 0x54) >> 1) : 4u;
        u32 n_in = dwc ? (u32)(*(u8 *)(dwc + 0x2f2)) : 5u;
        u32 max_idx = (n_in > my_fifo) ? (n_in - 1u) : my_fifo;
        u32 fifo0 = *(volatile u32 *)(g_dwc3_regs + 0xc300u);
        u32 next_addr = (fifo0 >> 16) + (fifo0 & 0xffffu);
        u32 ram_end = g_stock_txfifo_ram_end ? g_stock_txfifo_ram_end : 0x11ecu;
        u32 k, depth;
        if (max_idx > 8u) max_idx = 8u;
        if (next_addr == 0u || next_addr >= ram_end) next_addr = 0x0042u;
        for (k = 1u; k <= max_idx; k++) {
            if (k == my_fifo) continue;
            /* Sony Bulk IN 0x81 uses FIFO 1 (1024 B SS MPS -> >= 2 KiB); small/unused FIFOs get 528 B */
            depth = (k == 1u) ? 0x0110u : 0x0042u;
            if (next_addr + depth >= ram_end) depth = 0x0042u;
            *(volatile u32 *)(g_dwc3_regs + 0xc300u + k * 4u) = (next_addr << 16) | depth;
            next_addr += depth;
        }
        depth = (ram_end > next_addr) ? (ram_end - next_addr) : 0x0200u;
        *(volatile u32 *)(g_dwc3_regs + 0xc300u + my_fifo * 4u) = (next_addr << 16) | depth;
    }
#else
    *(volatile u32 *)(g_dwc3_regs + 0xc304) = 0x00420700; /* GTXFIFOSIZ(1): 14336 B */
    *(volatile u32 *)(g_dwc3_regs + 0xc308) = 0x07420042;
    *(volatile u32 *)(g_dwc3_regs + 0xc30c) = 0x07840042;
#endif
}

static void ep0_complete(struct usb_ep *ep, struct usb_request *req) {
    (void)ep; (void)req;
}

#define UNMAP_REQ_ADDR   0x602b961cul
#define V7_COHERENT_ADDR 0x60119f84ul

static void bulk_in_complete(struct usb_ep *ep, struct usb_request *req);

static int is_sg_req(struct usb_request *req) {
    u32 i;
    for (i = 0; i < RAW_SG_HW_SLOTS; i++) {
        if (req == g_sg_reqs[i]) return 1;
    }
    return 0;
}

static void __attribute__((naked, noinline)) orig_unmap_tramp(
        void *g, struct usb_request *req, int is_in) {
    (void)g; (void)req; (void)is_in;
    __asm__ volatile(
        ".word 0xe1a0c00d\n" /* mov ip, sp */
        ".word 0xe92dd818\n" /* push {r3, r4, fp, ip, lr, pc} */
        "ldr pc, [pc, #-4]\n"
        ".word 0x602b9624\n"
    );
}

static void safe_unmap_request(void *g, struct usb_request *req, int is_in) {
    if (is_sg_req(req) ||
        (req->complete == bulk_in_complete &&
         (req->num_mapped_sgs > 0 || req->dma >= 0x90000000u))) {
        req->num_mapped_sgs = 0;
        return;
    }
    orig_unmap_tramp(g, req, is_in);
}

static inline void cpu_dsb(void) {
    __asm__ volatile(".word 0xf57ff04f" ::: "memory");
}

static inline void cpu_isb(void) {
    __asm__ volatile(".word 0xf57ff06f" ::: "memory");
}

static int install_unmap_hook(void) {
    volatile u32 *p = (volatile u32 *)UNMAP_REQ_ADDR;
    void (*flush_icache)(unsigned long start, unsigned long end) =
        (void (*)(unsigned long, unsigned long))V7_COHERENT_ADDR;
    u32 patch[2];
    long prc;
    if (g_unmap_hook_installed) return 0;
    g_saved_unmap[0] = p[0];
    g_saved_unmap[1] = p[1];
    if (g_saved_unmap[0] != 0xe1a0c00du || g_saved_unmap[1] != 0xe92dd818u) {
        printk("raw_usb3: unexpected unmap prologue 0x%08x 0x%08x\n",
               g_saved_unmap[0], g_saved_unmap[1]);
        return 0; /* keep MODE_BENCH working cleanly */
    }
    patch[0] = 0xe51ff004u; /* ldr pc, [pc, #-4] */
    patch[1] = (u32)(uintptr_t)&safe_unmap_request;
    prc = probe_kernel_write((void *)UNMAP_REQ_ADDR, patch, sizeof(patch));
    if (prc != 0) {
        printk("raw_usb3: probe_kernel_write unmap failed %ld (SG disabled)\n", prc);
        return 0;
    }
    cpu_dsb();
    flush_icache((unsigned long)UNMAP_REQ_ADDR, (unsigned long)(UNMAP_REQ_ADDR + 8u));
    cpu_isb();
    g_unmap_hook_installed = 1;
    printk("raw_usb3: installed safe_unmap_request hook at 0x%08lx\n",
           (unsigned long)UNMAP_REQ_ADDR);
    return 0;
}

static void remove_unmap_hook(void) {
    void (*flush_icache)(unsigned long start, unsigned long end) =
        (void (*)(unsigned long, unsigned long))V7_COHERENT_ADDR;
    if (!g_unmap_hook_installed) return;
    probe_kernel_write((void *)UNMAP_REQ_ADDR, g_saved_unmap, sizeof(g_saved_unmap));
    cpu_dsb();
    flush_icache((unsigned long)UNMAP_REQ_ADDR, (unsigned long)(UNMAP_REQ_ADDR + 8u));
    cpu_isb();
    g_unmap_hook_installed = 0;
}

static int fast_ep_queue_locked(struct usb_ep *ep, struct usb_request *req, int allow_update) {
    u8 *dep = (u8 *)ep;
    u8 *dreq = (u8 *)req;
    u8 *dwc = *(u8 **)(dep + 0x48);
    struct list_head *req_list = (struct list_head *)(dep + 0x24);
    struct list_head *r_node = (struct list_head *)(dreq + 0x34);
    struct list_head *tail;
    u32 flags;
    int rc = 0;
    int (*kick)(void *dep, u16 frame, int start_new) = (int (*)(void *, u16, int))0x602b4cc8ul;

    if (!*(void **)(dep + 0x1c)) return -108;
    if (!*(u32 *)(dwc + 0x170)) return -108;

    *(u32 *)(dreq + 0x30) = 0;     /* actual = 0 */
    *(int *)(dreq + 0x2c) = -115;  /* status = -EINPROGRESS */
    {
        u8 dir = (*(u8 *)(dep + 0x70)) & 1u;
        *(u8 *)(dreq + 0x50) = (*(u8 *)(dreq + 0x50) & ~1u) | dir;
    }
    *(u8 *)(dreq + 0x44) = *(u8 *)(dep + 0x54); /* epnum */

    /* list_add_tail(&dreq->list, &dep->request_list) */
    tail = req_list->prev;
    req_list->prev = r_node;
    r_node->next = req_list;
    r_node->prev = tail;
    tail->next = r_node;

    flags = *(u32 *)(dep + 0x4c);
    if (!(flags & 0x10u)) {
        rc = kick(dep, 0, 1);
    } else if (flags & 0x20u) {
        rc = kick(dep, 0, 1);
        if (rc == 0) {
            *(u32 *)(dep + 0x4c) &= ~0x20u;
        }
    } else if (allow_update && ((flags & 0x50u) == 0x10u)) {
        rc = kick(dep, 0, 0);
    }
    if (rc == -16) rc = 0;
    return rc;
}

static int fast_ep_queue(struct usb_ep *ep, struct usb_request *req) {
    u8 *dep = (u8 *)ep;
    u8 *dwc = *(u8 **)(dep + 0x48);
    void *lock;
    int rc;

    if (!*(void **)(dep + 0x1c)) return -108;
    if (!*(u32 *)(dwc + 0x170)) return -108;

    lock = dwc + 0x70;
    __migrate_disable();
    rt_spin_lock(lock);
    rc = fast_ep_queue_locked(ep, req, 0);
    rt_spin_unlock(lock);
    __migrate_enable();
    return rc;
}

static u32 sg_count_chunks(const struct raw_usb3_frame_desc *desc) {
    u32 n_sgs = 1u;
    u32 e;
    for (e = 0; e < desc->n_extents; e++) {
        u32 len = desc->ext[e].length;
        while (len > 0) {
            u32 chunk = (len > RAW_SG_SPLIT_MAX) ? RAW_SG_SPLIT_MAX : len;
            n_sgs++;
            len -= chunk;
        }
    }
    return n_sgs;
}

static void sg_push_done_locked(uint64_t uid, u32 frame_id, u32 bytes_sent, int32_t status) {
    u32 next_tail = (g_sg_done_tail + 1u) & (RAW_SG_DONE_SLOTS - 1u);
    if (next_tail == g_sg_done_head) {
        g_sg_done_head = (g_sg_done_head + 1u) & (RAW_SG_DONE_SLOTS - 1u);
    }
    g_completed_urbs++;
    g_sg_last_uid_lo = (u32)uid;
    g_sg_last_bytes = bytes_sent;
    g_sg_last_status = status;
    g_sg_done[g_sg_done_tail].uid = uid;
    g_sg_done[g_sg_done_tail].frame_id = frame_id;
    g_sg_done[g_sg_done_tail].bytes_sent = bytes_sent;
    g_sg_done[g_sg_done_tail].status = status;
    g_sg_done[g_sg_done_tail].completed_count = g_completed_urbs;
    g_sg_done_tail = next_tail;
}

static int sg_kick_locked(void) {
    int kicked = 0;
    u8 *dep;
    u32 mps;

    if (!g_ep_in || !g_gadget || !g_configured || !g_streaming || g_mode != MODE_SG_FRAMES) {
        return 0;
    }
    if (!g_sg_hdr_virt) return -12;

    dep = (u8 *)g_ep_in;
    (void)dep;
    mps = (g_gadget->speed >= USB_SPEED_SUPER) ? 1024u : 512u;

    while (g_sg_sw_head != g_sg_sw_tail) {
        struct raw_usb3_frame_desc *desc = &g_sg_sw[g_sg_sw_head];
        u32 total_wire = 64u + desc->payload_len;
        int strided = (desc->flags & RAW_FLAG_STRIDED) != 0u;
        u32 sub_off = strided ? g_sg_sw_off : 0u;
        u32 sub_bytes = 0u, sub_needs_zlp = 0u, is_last = 1u;
        u32 need_trbs, slot, k = 0u, e;
        u32 free_slot, busy_slot, ep_flags, rem_wrap;
        struct raw_usb3_wire_hdr *hdr;
        struct scatterlist *sg;
        struct usb_request *req;
        int rc;

        for (slot = 0; slot < RAW_SG_HW_SLOTS; slot++) {
            if (!(g_sg_hw_mask & (1u << slot))) break;
        }
        if (slot >= RAW_SG_HW_SLOTS) break;

        sg = g_sg_lists[slot];
        if (!strided) {
            u32 n_sgs = sg_count_chunks(desc);
            sub_needs_zlp = ((total_wire & (mps - 1u)) == 0u) ? 1u : 0u;
            need_trbs = n_sgs + sub_needs_zlp;
            sub_bytes = total_wire;
        } else {
            u32 row_len = desc->ext[0].length;
            u32 stride = desc->ext[1].phys_addr;
            u32 n_rows = desc->ext[1].length;
            u32 payload_off, row, in_row;

            if (sub_off == 0u) {
                sg[0].page_link = 0u;
                sg[0].offset = 0u;
                sg[0].length = 64u;
                sg[0].dma_address = g_sg_hdr_dma + slot * 64u;
                k = 1u;
                sub_bytes = 64u;
                payload_off = 0u;
            } else {
                k = 0u;
                sub_bytes = 0u;
                payload_off = sub_off - 64u;
            }
            row = payload_off / row_len;
            in_row = payload_off % row_len;
            while (k < 15u && row < n_rows) {
                u32 chunk_len = row_len - in_row;
                if (chunk_len > RAW_SG_SPLIT_MAX) chunk_len = RAW_SG_SPLIT_MAX;
                sg[k].page_link = 0u;
                sg[k].offset = 0u;
                sg[k].length = chunk_len;
                sg[k].dma_address = desc->ext[0].phys_addr + row * stride + in_row;
                k++;
                sub_bytes += chunk_len;
                if (in_row + chunk_len >= row_len) {
                    row++;
                    in_row = 0u;
                } else {
                    in_row += chunk_len;
                }
            }
            is_last = (sub_off + sub_bytes >= total_wire) ? 1u : 0u;
            if (!is_last) {
                u32 rem = sub_bytes & (mps - 1u);
                if (rem >= sg[k - 1u].length && k > 1u) {
                    sub_bytes -= sg[k - 1u].length;
                    k--;
                    rem = sub_bytes & (mps - 1u);
                }
                if (rem > 0u && rem < sg[k - 1u].length) {
                    sg[k - 1u].length -= rem;
                    sub_bytes -= rem;
                }
                sub_needs_zlp = 0u;
            } else {
                sub_needs_zlp = ((total_wire & (mps - 1u)) == 0u) ? 1u : 0u;
            }
            need_trbs = k + sub_needs_zlp;
        }
        if (g_sg_active_trbs + need_trbs > RAW_SG_BUDGET) break;

        free_slot = *(u32 *)(dep + 0x3c);
        busy_slot = *(u32 *)(dep + 0x40);
        ep_flags  = *(u32 *)(dep + 0x4c);
        rem_wrap  = 32u - (free_slot & 31u);
        if (need_trbs > rem_wrap) {
            if (g_sg_hw_mask == 0u && !(ep_flags & 0x10u) && ((free_slot - busy_slot) & 31u) == 0u) {
                *(u32 *)(dep + 0x3c) = 0u;
                *(u32 *)(dep + 0x40) = 0u;
            } else {
                break;
            }
        }

        if (sub_off == 0u) {
            hdr = (struct raw_usb3_wire_hdr *)(g_sg_hdr_virt + slot * 64u);
            hdr->magic = RAW_WIRE_MAGIC;
            hdr->header_bytes = 64u;
            hdr->uid = desc->uid;
            hdr->timestamp_ns = sched_clock();
            hdr->frame_id = desc->frame_id;
            hdr->payload_len = desc->payload_len;
            hdr->width = desc->width;
            hdr->height = desc->height;
            hdr->format = desc->format;
            hdr->flags = (u16)((desc->flags & 0x7FFEu) |
                               ((!strided && sub_needs_zlp) || (strided && ((total_wire & (mps - 1u)) == 0u)) ? RAW_FLAG_ZLP : 0u));
            hdr->n_extents = strided ? desc->height : desc->n_extents;
            hdr->first_phys = desc->ext[0].phys_addr;
            hdr->reserved[0] = desc->format == RAW_FORMAT_ARW ? desc->flags >> 16 : 0u;
            hdr->reserved[1] = desc->format == RAW_FORMAT_ARW ? desc->reserved : 0u;
            hdr->reserved[2] = desc->format == RAW_FORMAT_BAYER12_W0 ? desc->reserved : 0u;
            hdr->reserved[3] = 0u;
            ___dma_single_cpu_to_dev(hdr, 64u, 1);
            cpu_dsb();
        }

        if (!strided) {
            sg[0].page_link = 0u;
            sg[0].offset = 0u;
            sg[0].length = 64u;
            sg[0].dma_address = g_sg_hdr_dma + slot * 64u;
            k = 1u;
            for (e = 0; e < desc->n_extents; e++) {
                u32 addr = desc->ext[e].phys_addr;
                u32 left = desc->ext[e].length;
                while (left > 0u) {
                    u32 chunk = (left > RAW_SG_SPLIT_MAX) ? RAW_SG_SPLIT_MAX : left;
                    sg[k].page_link = 0u;
                    sg[k].offset = 0u;
                    sg[k].length = chunk;
                    sg[k].dma_address = addr;
                    addr += chunk;
                    left -= chunk;
                    k++;
                }
            }
        }
        sg[k - 1u].page_link = 0x02u; /* SG_END */

        req = g_sg_reqs[slot];
        req->buf = NULL;
        req->dma = 0u;
        req->sg = sg;
        req->num_sgs = k;
        req->num_mapped_sgs = k;
        req->length = sub_bytes;
        req->flags = sub_needs_zlp ? 0x02u : 0x00u;
        req->complete = bulk_in_complete;
        req->context = (void *)(uintptr_t)slot;

        g_sg_slot_meta[slot].uid = desc->uid;
        g_sg_slot_meta[slot].frame_id = desc->frame_id;
        g_sg_slot_meta[slot].bytes = sub_bytes;
        g_sg_slot_meta[slot].done_bytes = total_wire;
        g_sg_slot_meta[slot].trbs = need_trbs;
        g_sg_slot_meta[slot].is_last = is_last;
        g_sg_hw_mask |= (1u << slot);
        g_sg_active_trbs += need_trbs;
        if (is_last) {
            g_sg_sw_off = 0u;
            g_sg_sw_head = (g_sg_sw_head + 1u) & (RAW_SG_SW_SLOTS - 1u);
        } else {
            g_sg_sw_off = sub_off + sub_bytes;
        }

        rc = fast_ep_queue_locked(g_ep_in, req, 1);
        if (rc < 0) {
            g_sg_hw_mask &= ~(1u << slot);
            if (g_sg_active_trbs >= need_trbs) g_sg_active_trbs -= need_trbs;
            else g_sg_active_trbs = 0u;
            g_sg_sw_off = 0u;
            if (!is_last) {
                g_sg_sw_head = (g_sg_sw_head + 1u) & (RAW_SG_SW_SLOTS - 1u);
            }
            sg_push_done_locked(g_sg_slot_meta[slot].uid, g_sg_slot_meta[slot].frame_id, 0u, (int32_t)rc);
            kicked = 1;
            break;
        }
        kicked++;
    }
    return kicked;
}

/* Pure check kept separate for offline tests of the compiled module. */
static __attribute__((noinline)) int sg_validate_desc(const struct raw_usb3_frame_desc *desc) {
    u32 e, total_ext = 0u;
    if (desc->n_extents == 0u || desc->n_extents > RAW_MAX_EXTENTS || desc->payload_len == 0u) {
        return -22; /* -EINVAL */
    }
    if (desc->format == RAW_FORMAT_ARW) {
        u32 parts = desc->flags >> 16;
        u32 bytes = desc->reserved;
        if (!desc->width || !desc->height || desc->payload_len > RAW_MAX_ARW_BYTES)
            return -22;
        if (parts || bytes) {
            if (desc->frame_id >= parts || bytes > RAW_MAX_ARW_BYTES ||
                bytes < desc->payload_len + parts - 1u ||
                (parts == 1u && bytes != desc->payload_len))
                return -22;
        }
    }
    if (desc->flags & RAW_FLAG_STRIDED) {
        u32 base_pa, row_len, stride, n_rows, end_off;
        if (desc->format != RAW_FORMAT_BAYER12_W0 || desc->n_extents != 2u) return -22;
        base_pa = desc->ext[0].phys_addr;
        row_len = desc->ext[0].length;
        stride = desc->ext[1].phys_addr;
        n_rows = desc->ext[1].length;
        if (row_len == 0u || n_rows == 0u || n_rows > 2160u || stride < row_len) return -22;
        if (n_rows > 0xffffffffu / row_len || desc->payload_len != row_len * n_rows) return -22;
        if (n_rows - 1u > 0xffffffffu / stride) return -22;
        end_off = (n_rows - 1u) * stride + row_len;
        if (base_pa < 0x0a915000u || base_pa >= 0x15800000u || end_off > 0x15800000u - base_pa) {
            return -22;
        }
        return 0;
    }
    for (e = 0; e < desc->n_extents; e++) {
        u32 a = desc->ext[e].phys_addr;
        u32 l = desc->ext[e].length;
        int prefix = desc->format == RAW_FORMAT_ARW && desc->frame_id == 0u &&
                     (desc->flags >> 16) && dcf_prefix_extent(e,desc->n_extents,a,l);
        int bayer_dmm = desc->format == RAW_FORMAT_BAYER12_W0 &&
                        a >= 0x0a915000u && a < 0x15800000u && l <= 0x15800000u - a;
        if (l == 0u || (!prefix && !bayer_dmm && a < 0x80000000u) || a + l < a || a + l > 0xc0000000u) {
            return -22;
        }
        if (l > desc->payload_len - total_ext) return -22;
        total_ext += l;
    }
    if (total_ext != desc->payload_len) return -22;
    return 0;
}

static int sg_queue_frame(const struct raw_usb3_frame_desc *desc) {
    u32 mps, total_wire, needs_zlp;
    u8 *dep, *dwc;
    void *lock;
    u32 next_tail;
    int need_wake = 0;

    if (!g_unmap_hook_installed) return -14;
    if (!g_configured || !g_streaming || g_mode != MODE_SG_FRAMES || !g_ep_in || !g_gadget) {
        return -19; /* -ENODEV */
    }
    if (!g_sg_reqs[0] || !g_sg_hdr_virt) return -12;
    if (sg_validate_desc(desc)) return -22;
    mps = (g_gadget->speed >= USB_SPEED_SUPER) ? 1024u : 512u;
    total_wire = 64u + desc->payload_len;
    needs_zlp = ((total_wire & (mps - 1u)) == 0u) ? 1u : 0u;
    if (!(desc->flags & RAW_FLAG_STRIDED) && sg_count_chunks(desc) + needs_zlp > RAW_SG_BUDGET) return -22;

    dep = (u8 *)g_ep_in;
    dwc = *(u8 **)(dep + 0x48);
    lock = dwc + 0x70;
    __migrate_disable();
    rt_spin_lock(lock);
    if (!g_configured || !g_streaming || g_mode != MODE_SG_FRAMES) {
        rt_spin_unlock(lock);
        __migrate_enable();
        return -19;
    }
    next_tail = (g_sg_sw_tail + 1u) & (RAW_SG_SW_SLOTS - 1u);
    if (next_tail == g_sg_sw_head) {
        rt_spin_unlock(lock);
        __migrate_enable();
        return -11; /* -EAGAIN */
    }
    memcpy(&g_sg_sw[g_sg_sw_tail], desc, sizeof(*desc));
    g_sg_sw_tail = next_tail;
    if (sg_kick_locked() > 0 && g_sg_done_head != g_sg_done_tail) {
        need_wake = 1;
    }
    rt_spin_unlock(lock);
    __migrate_enable();
    if (need_wake) complete(&g_sg_done_comp);
    return 0;
}

static int sg_pop_done(struct raw_usb3_done *out) {
    int got = 0;
    if (!g_ep_in) return 0;
    {
        u8 *dep = (u8 *)g_ep_in;
        u8 *dwc = *(u8 **)(dep + 0x48);
        void *lock = dwc + 0x70;
        __migrate_disable();
        rt_spin_lock(lock);
        if (g_sg_done_head != g_sg_done_tail) {
            memcpy(out, &g_sg_done[g_sg_done_head], sizeof(*out));
            g_sg_done_head = (g_sg_done_head + 1u) & (RAW_SG_DONE_SLOTS - 1u);
            got = 1;
        }
        rt_spin_unlock(lock);
        __migrate_enable();
    }
    return got;
}

static void sg_kick_if_idle(void) {
    u8 *dep = (u8 *)g_ep_in;
    u8 *dwc;
    void *lock;
    if (!dep || g_sg_hw_mask != 0u || g_sg_sw_head == g_sg_sw_tail) return;
    dwc = *(u8 **)(dep + 0x48);
    if (!dwc) return;
    lock = dwc + 0x70;
    __migrate_disable();
    rt_spin_lock(lock);
    if (g_sg_hw_mask == 0u && g_sg_sw_head != g_sg_sw_tail) {
        sg_kick_locked();
    }
    rt_spin_unlock(lock);
    __migrate_enable();
}

static void bulk_in_complete(struct usb_ep *ep, struct usb_request *req) {
    u32 idx = (u32)(uintptr_t)req->context;
    if (is_sg_req(req)) {
        u8 *dep = (u8 *)ep;
        u8 *dwc = *(u8 **)(dep + 0x48);
        void *lock = dwc + 0x70;
        uint64_t uid = 0;
        u32 fid = 0, trbs = 0, done_bytes = 0, is_last = 1u;
        int need_complete = 0;

        __migrate_disable();
        rt_spin_lock(lock);
        if (idx < RAW_SG_HW_SLOTS) {
            uid = g_sg_slot_meta[idx].uid;
            fid = g_sg_slot_meta[idx].frame_id;
            trbs = g_sg_slot_meta[idx].trbs;
            done_bytes = g_sg_slot_meta[idx].done_bytes;
            is_last = g_sg_slot_meta[idx].is_last;
            g_sg_hw_mask &= ~(1u << idx);
            if (g_sg_active_trbs >= trbs) g_sg_active_trbs -= trbs;
            else g_sg_active_trbs = 0u;
        }
        if (req->status != 0 || is_last) {
            sg_push_done_locked(uid, fid, (req->status == 0) ? done_bytes : 0u, (int32_t)req->status);
            need_complete = 1;
        }
        if (req->status == 0 && g_streaming && g_mode == MODE_SG_FRAMES) {
            sg_kick_locked();
        }
        rt_spin_unlock(lock);
        __migrate_enable();
        if (need_complete) complete(&g_sg_done_comp);
        return;
    }

    if (req->status != 0 || !g_streaming || g_mode != MODE_BENCH) {
        return;
    }
    g_completed_urbs++;
    req->length = g_buf_size;
    if (g_use_fast_queue && g_saved_dma[idx]) {
        req->dma = g_saved_dma[idx];
        fast_ep_queue(ep, req);
    } else {
        req->dma = 0;
        ep->ops->queue(ep, req, GFP_ATOMIC);
    }
}

static void stop_streaming(void) {
    g_streaming = 0;
    if (g_configured && g_ep_in) {
        g_ep_in->ops->disable(g_ep_in);
        g_configured = 0;
    }
    if (g_ep_in) {
        u8 *dep = (u8 *)g_ep_in;
        u8 *dwc = *(u8 **)(dep + 0x48);
        void *lock = dwc + 0x70;
        __migrate_disable();
        rt_spin_lock(lock);
        g_sg_hw_mask = 0u;
        g_sg_active_trbs = 0u;
        g_sg_sw_head = 0u;
        g_sg_sw_tail = 0u;
        g_sg_sw_off = 0u;
        rt_spin_unlock(lock);
        __migrate_enable();
    }
}

static int start_streaming(void) {
    u32 i;
    int rc;
    int is_ss = (g_gadget->speed >= USB_SPEED_SUPER);
    const u8 *ep_desc = is_ss ? &ss_cfg_desc[18] : &hs_cfg_desc[18];

    if (g_configured) {
        stop_streaming();
    }

    /* CRITICAL: force ep->maxburst = 16 -> dwc3 DEPCFG0.BurstSize = 15 */
    g_ep_in->maxpacket = is_ss ? 1024 : 512;
    g_ep_in->mult_maxburst = (16u << 2);
    g_ep_in->desc = ep_desc;
    g_ep_in->comp_desc = is_ss ? &ss_cfg_desc[25] : NULL;

    rc = g_ep_in->ops->enable(g_ep_in, ep_desc);
    if (rc < 0) {
        printk("raw_usb3: ep enable failed %d\n", rc);
        return rc;
    }

    tune_dwc3_regs();
    g_configured = 1;
    g_streaming = 1;
    g_completed_urbs = 0;

    if (g_mode == MODE_SG_FRAMES) {
        printk("raw_usb3: sg frame mode armed speed=%d hdr_dma=0x%08x\n",
               g_gadget->speed, (u32)g_sg_hdr_dma);
        return 0;
    }

    for (i = 0; i < g_n_reqs; i++) {
        g_reqs[i]->buf = g_bufs[i];
        g_reqs[i]->dma = 0;
        g_reqs[i]->length = g_buf_size;
        g_reqs[i]->complete = bulk_in_complete;
        g_reqs[i]->context = (void *)(uintptr_t)i;
        g_reqs[i]->flags = 0;
        rc = g_ep_in->ops->queue(g_ep_in, g_reqs[i], GFP_ATOMIC);
        if (rc < 0) {
            printk("raw_usb3: queue[%u] failed %d\n", i, rc);
            break;
        }
        g_saved_dma[i] = g_reqs[i]->dma;
    }
    printk("raw_usb3: streaming started speed=%d n_reqs=%u buf=%u dma0=0x%08x\n",
           g_gadget->speed, g_n_reqs, g_buf_size, g_saved_dma[0]);
    return 0;
}

static int switch_mode(u32 new_mode) {
#ifdef RAW_CAPTURE_ONLY
    if (new_mode != MODE_SG_FRAMES) return -22;
#endif
    if (new_mode > MODE_SG_FRAMES) return -22;
    if (new_mode == MODE_SG_FRAMES && !g_unmap_hook_installed) return -14;
    if (new_mode == g_mode) return 0;
    g_mode = new_mode;
    if (g_configured) {
        return start_streaming();
    }
    return 0;
}

static int handle_raw_vendor_ctrl(struct usb_gadget *gadget, const struct usb_ctrlrequest *ctrl,
                                  const void **src_out, u32 *len_out) {
    u16 wValue = ctrl->wValue;
    u16 wIndex = ctrl->wIndex;
    u8 rtype = ctrl->bRequestType;
    int is_h2d = (rtype == 0x40u) || (rtype == 0x41u);
    int is_d2h = (rtype == 0xC0u) || (rtype == 0xC1u);

    if (is_d2h && ctrl->bRequest == 0x20u && wIndex == 0x0004u) {
#ifdef RAW_COMPOSITE
        ms_compat_id_comp[16] = g_raw_intf_num;
        *src_out = ms_compat_id_comp;
        *len_out = sizeof(ms_compat_id_comp);
#else
        *src_out = ms_compat_id;
        *len_out = sizeof(ms_compat_id);
#endif
        return 1;
    }
#ifdef RAW_COMPOSITE
    if (is_d2h && ctrl->bRequest == 0x20u && wIndex == 0x0005u) {
        *src_out = ms_ext_prop_guid;
        *len_out = sizeof(ms_ext_prop_guid);
        return 1;
    }
#endif
    if (is_h2d && ctrl->bRequest == 0x22u && g_dwc3_regs &&
        (rtype == 0x40u)) {
        /* Set GTXTHRCFG (0xc108) = ((u32)wValue << 16) | wIndex */
        u32 val = ((u32)wValue << 16) | (u32)wIndex;
        *(volatile u32 *)(g_dwc3_regs + 0xc108) = val;
        g_ep0_req->buf = g_ep0_buf;
        g_ep0_req->dma = 0;
        g_ep0_req->length = 0;
        g_ep0_req->flags = 0;
        return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
    }
    if (is_h2d && ctrl->bRequest == 0x23u) {
        /* Toggle fast_queue (wValue & 1) */
        g_use_fast_queue = (wValue & 1) ? 1 : 0;
        g_ep0_req->buf = g_ep0_buf;
        g_ep0_req->dma = 0;
        g_ep0_req->length = 0;
        g_ep0_req->flags = 0;
        return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
    }
    if (is_d2h && ctrl->bRequest == 0x24u && g_dwc3_regs) {
        /* Return 32 bytes telemetry + DWC3 registers */
        static u32 info[8];
        u32 fifo_reg = 0xc304u;
#ifdef RAW_COMPOSITE
        if (g_ep_in) {
            u32 fifo_idx = (u32)(*(u8 *)((u8 *)g_ep_in + 0x54) >> 1);
            if (fifo_idx <= 7u) fifo_reg = 0xc300u + fifo_idx * 4u;
        }
#endif
        info[0] = g_completed_urbs;
        info[1] = g_buf_size;
        info[2] = g_n_reqs;
        info[3] = *(volatile u32 *)(g_dwc3_regs + 0xc100);
        info[4] = *(volatile u32 *)(g_dwc3_regs + 0xc104);
        info[5] = *(volatile u32 *)(g_dwc3_regs + 0xc108);
        info[6] = *(volatile u32 *)(g_dwc3_regs + 0xc2c0);
        info[7] = *(volatile u32 *)(g_dwc3_regs + fifo_reg);
        *src_out = info;
        *len_out = sizeof(info);
        return 1;
    }
    if (is_h2d && ctrl->bRequest == 0x25u) {
        /* Switch streaming mode: wValue 0=bench, 1=sg_frames */
        int mrc = switch_mode((u32)wValue);
        if (mrc < 0) return mrc;
        g_ep0_req->buf = g_ep0_buf;
        g_ep0_req->dma = 0;
        g_ep0_req->length = 0;
        g_ep0_req->flags = 0;
        return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
    }
    if (rtype == 0x40u && ctrl->bRequest == 0x26u) {
#ifdef RAW_CAPTURE_ONLY
        return -95;
#else
        /* Smoke-test physical SG DMA frame: wValue=phys>>16 (0=>0x9600),
         * wIndex: 0=>13,512,960 B, 0xFFFF=>24,337,152 B, 0xFFFE=>1,048,512 B (ZLP), else wIndex<<16 */
        struct raw_usb3_frame_desc fdesc;
        u32 phys = wValue ? ((u32)wValue << 16) : 0x96000000u;
        u32 plen;
        int qrc;
        if (wIndex == 0u) plen = 13512960u;
        else if (wIndex == 0xFFFFu) plen = 24337152u;
        else if (wIndex == 0xFFFEu) plen = 1048512u;
        else plen = (u32)wIndex << 16;

        memset(&fdesc, 0, sizeof(fdesc));
        fdesc.uid = (uint64_t)g_sg_test_seq;
        fdesc.frame_id = g_sg_test_seq++;
        fdesc.payload_len = plen;
        fdesc.width = 4896u;
        fdesc.height = 2760u;
        fdesc.format = 2u;
        fdesc.n_extents = 1u;
        fdesc.ext[0].phys_addr = phys;
        fdesc.ext[0].length = plen;
        qrc = sg_queue_frame(&fdesc);
        if (qrc < 0) return qrc;
        g_ep0_req->buf = g_ep0_buf;
        g_ep0_req->dma = 0;
        g_ep0_req->length = 0;
        g_ep0_req->flags = 0;
        return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
#endif
    }
    if (is_d2h && ctrl->bRequest == 0x27u) {
        /* Return 32 bytes SG telemetry */
        static u32 sg_info[8];
        sg_info[0] = g_mode;
        sg_info[1] = g_sg_hw_mask;
        sg_info[2] = g_sg_active_trbs;
        sg_info[3] = (g_sg_sw_tail - g_sg_sw_head) & (RAW_SG_SW_SLOTS - 1u);
        sg_info[4] = (g_sg_done_tail - g_sg_done_head) & (RAW_SG_DONE_SLOTS - 1u);
        sg_info[5] = g_sg_last_uid_lo;
        sg_info[6] = g_sg_last_bytes;
        sg_info[7] = (u32)g_sg_last_status;
        *src_out = sg_info;
        *len_out = sizeof(sg_info);
        return 1;
    }
    return -95;
}

#ifndef RAW_COMPOSITE
static int raw_setup(struct usb_gadget *gadget, const struct usb_ctrlrequest *ctrl) {
    const void *src = NULL;
    u32 len = 0;
    u16 wValue = ctrl->wValue;
    u16 wLength = ctrl->wLength;

    if ((ctrl->bRequestType & 0x60) == 0x00) {
        /* Standard request */
        switch (ctrl->bRequest) {
        case 0x06: { /* GET_DESCRIPTOR */
            u8 dtype = (u8)(wValue >> 8);
            u8 didx  = (u8)(wValue & 0xFF);
            if (dtype == 0x01) { /* DEVICE */
                if (gadget->speed >= USB_SPEED_SUPER) {
                    dev_desc[2] = 0x00; dev_desc[3] = 0x03; dev_desc[7] = 9;
                } else {
                    dev_desc[2] = 0x00; dev_desc[3] = 0x02; dev_desc[7] = 64;
                }
                src = dev_desc; len = sizeof(dev_desc);
            } else if (dtype == 0x02) { /* CONFIG */
                if (gadget->speed >= USB_SPEED_SUPER) {
                    src = ss_cfg_desc; len = sizeof(ss_cfg_desc);
                } else {
                    src = hs_cfg_desc; len = sizeof(hs_cfg_desc);
                }
            } else if (dtype == 0x0F) { /* BOS */
                src = bos_desc; len = sizeof(bos_desc);
            } else if (dtype == 0x03) { /* STRING */
                if (didx == 0)      { src = str_lang; len = sizeof(str_lang); }
                else if (didx == 1) { src = str_mfg;  len = sizeof(str_mfg); }
                else if (didx == 2) { src = str_prod; len = sizeof(str_prod); }
                else if (didx == 3) { src = str_ser;  len = sizeof(str_ser); }
                else if (didx == 0xEE) { src = str_msft; len = sizeof(str_msft); }
            }
            break;
        }
        case 0x09: /* SET_CONFIGURATION */
            if (wValue == 0) {
                stop_streaming();
            } else {
                start_streaming();
            }
            g_ep0_req->buf = g_ep0_buf;
            g_ep0_req->dma = 0;
            g_ep0_req->length = 0;
            g_ep0_req->flags = 0;
            return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
        case 0x0B: /* SET_INTERFACE */
            g_ep0_req->buf = g_ep0_buf;
            g_ep0_req->dma = 0;
            g_ep0_req->length = 0;
            g_ep0_req->flags = 0;
            return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
        default:
            break;
        }
    } else if ((ctrl->bRequestType & 0x60) == 0x40) {
        int vrc = handle_raw_vendor_ctrl(gadget, ctrl, &src, &len);
        if (vrc <= 0) return vrc;
    }

    if (!src) {
        return -95; /* -EOPNOTSUPP */
    }
    if (len > wLength) len = wLength;
    memcpy(g_ep0_buf, src, len);
    g_ep0_req->buf = g_ep0_buf;
    g_ep0_req->dma = 0;
    g_ep0_req->length = len;
    g_ep0_req->flags = (len < wLength) ? 0x02 : 0x00; /* zero bit */
    return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
}

static void raw_disconnect(struct usb_gadget *gadget) {
    (void)gadget;
    stop_streaming();
}
#endif

static int str_has_in(const char *s) {
    /* match ep1in / ep2in etc, skip ep0 */
    if (!s || (s[0] == 'e' && s[1] == 'p' && s[2] == '0')) return 0;
    while (*s) {
        if (s[0] == 'i' && s[1] == 'n' && s[2] == '\0') return 1;
        s++;
    }
    return 0;
}

static int alloc_pool_buffers(void) {
    if (!g_ep0_buf) {
        g_ep0_buf = (u8 *)__kmalloc(4096, GFP_KERNEL);
        if (!g_ep0_buf) return -12;
    }
#ifdef RAW_CAPTURE_ONLY
    g_n_reqs = 0;
    g_buf_size = 0;
    return 0;
#else
    static const u32 cfg_reqs[8]  = { 4, 2, 8, 4, 8, 4, 16, 16 };
    static const u32 cfg_sizes[8] = {
        1024*1024, 1024*1024, 512*1024, 512*1024,
        256*1024, 256*1024, 128*1024, 64*1024
    };
    int c, ok = 0;
    u32 idx;
    if (g_bufs[0]) return 0;
    for (c = 0; c < 8; c++) {
        g_n_reqs = cfg_reqs[c];
        g_buf_size = cfg_sizes[c];
        ok = 1;
        for (idx = 0; idx < g_n_reqs; idx++) {
            g_bufs[idx] = (u8 *)__kmalloc(g_buf_size, GFP_KERNEL);
            if (!g_bufs[idx]) {
                ok = 0;
                break;
            }
        }
        if (ok) break;
        for (idx = 0; idx < g_n_reqs; idx++) {
            if (g_bufs[idx]) {
                kfree(g_bufs[idx]);
                g_bufs[idx] = NULL;
            }
        }
    }
    if (!ok) return -12;
    for (idx = 0; idx < g_n_reqs; idx++) {
        memset(g_bufs[idx], 0x5A, g_buf_size);
    }
#endif
    return 0;
}

static u8 parse_ep_in_num(struct usb_ep *ep) {
    u8 ep_num = ep->address & 0x0f;
    if (ep_num == 0 && ep->name && ep->name[2] >= '1' && ep->name[2] <= '9') {
        ep_num = (u8)(ep->name[2] - '0');
    }
    return ep_num;
}

static int raw_bind(struct usb_gadget *gadget, struct usb_gadget_driver *driver) {
    struct list_head *pos;
    u32 idx;
    (void)driver;

    g_gadget = gadget;
    if (!g_dwc3_regs) {
        g_dwc3_regs = (volatile u8 *)__arm_ioremap(0xf0200000ul, 0x10000, 0);
    }
#ifdef RAW_COMPOSITE
    if (g_dwc3_regs) {
        u32 k;
        for (k = 0; k < 9u; k++) {
            u32 val = *(volatile u32 *)(g_dwc3_regs + 0xc300u + k * 4u);
            u32 depth = val & 0xffffu;
            u32 end = (val >> 16) + depth;
            printk("raw_usb3: stock GTXFIFOSIZ(%u)=0x%08x\n", k, val);
            if (depth && end > g_stock_txfifo_ram_end && end <= 0x4000u) {
                g_stock_txfifo_ram_end = end;
            }
        }
        printk("raw_usb3: stock txfifo ram_end=0x%x\n", g_stock_txfifo_ram_end);
    }
#endif

    if (alloc_pool_buffers() < 0) {
        printk("raw_usb3: kmalloc failed\n");
        return -12;
    }
    g_ep0_req = gadget->ep0->ops->alloc_request(gadget->ep0, GFP_KERNEL);
    if (!g_ep0_req) return -12;
    g_ep0_req->complete = ep0_complete;

#ifdef RAW_COMPOSITE
    for (pos = gadget->ep_list.next; pos != &gadget->ep_list; pos = pos->next) {
        struct usb_ep *ep = (struct usb_ep *)((u8 *)pos - offsetof(struct usb_ep, ep_list));
        unsigned long dp = (unsigned long)ep->driver_data;
        int valid_dp = (dp >= 0x60000000ul && dp < 0xf0000000ul);
        u32 dd0 = (valid_dp && ((dp & 3u) == 0u)) ? *(u32 *)ep->driver_data : (u32)dp;
        printk("raw_usb3: ep name=%s addr=0x%02x desc=%p dd=%p dd0=0x%08x\n",
               ep->name ? ep->name : "?", ep->address, ep->desc, ep->driver_data, dd0);
    }
    /* Pick first free IN endpoint >= ep4in (e.g. ep4in=0x84, guaranteed valid GTXFIFOSIZ), else ep2in. */
    g_ep_in = NULL;
    for (pos = gadget->ep_list.next; pos != &gadget->ep_list; pos = pos->next) {
        struct usb_ep *ep = (struct usb_ep *)((u8 *)pos - offsetof(struct usb_ep, ep_list));
        unsigned long dp = (unsigned long)ep->driver_data;
        int unused_dd = (!ep->driver_data) ||
                        (dp >= 0x60000000ul && dp < 0xf0000000ul && *(u8 *)ep->driver_data == 0u);
        if (str_has_in(ep->name) && !ep->desc && unused_dd && parse_ep_in_num(ep) >= 4u) {
            g_ep_in = ep;
            break;
        }
    }
    if (!g_ep_in) {
        for (pos = gadget->ep_list.prev; pos != &gadget->ep_list; pos = pos->prev) {
            struct usb_ep *ep = (struct usb_ep *)((u8 *)pos - offsetof(struct usb_ep, ep_list));
            unsigned long dp = (unsigned long)ep->driver_data;
            int unused_dd = (!ep->driver_data) ||
                            (dp >= 0x60000000ul && dp < 0xf0000000ul && *(u8 *)ep->driver_data == 0u);
            if (str_has_in(ep->name) && !ep->desc && unused_dd) {
                g_ep_in = ep;
                break;
            }
        }
    }
#else
    for (pos = gadget->ep_list.next; pos != &gadget->ep_list; pos = pos->next) {
        struct usb_ep *ep = (struct usb_ep *)((u8 *)pos - offsetof(struct usb_ep, ep_list));
        if (str_has_in(ep->name)) {
            g_ep_in = ep;
            break;
        }
    }
#endif
    if (!g_ep_in) {
        printk("raw_usb3: no bulk IN ep found\n");
        return -19;
    }

    /* Patch endpoint address in descriptors (parse from ep->name if address==0) */
    {
        u8 ep_num = parse_ep_in_num(g_ep_in);
        if (ep_num == 0) ep_num = 1;
        g_ep_in->address = ep_num | 0x80;
#ifdef RAW_COMPOSITE
        g_raw_ep_addr = ep_num | 0x80;
        /* Keep Sony's existing kmalloc'd driver_data if non-NULL ([0]==0), avoiding kfree mismatches. */
        if (!g_ep_in->driver_data) g_ep_in->driver_data = g_fake_ep_drv_data;
#else
        g_ep_in->driver_data = g_ep_in;
#endif
        ss_cfg_desc[20] = ep_num | 0x80;
        hs_cfg_desc[20] = ep_num | 0x80;
    }

    for (idx = 0; idx < g_n_reqs; idx++) {
        g_reqs[idx] = g_ep_in->ops->alloc_request(g_ep_in, GFP_KERNEL);
        if (!g_reqs[idx]) return -12;
    }
    if (!g_sg_hdr_virt) {
        int (*map_req)(void *g, void *r, int is_in) = (int (*)(void *, void *, int))0x602b96c4ul;
        g_sg_hdr_virt = (u8 *)__kmalloc(4096u, GFP_KERNEL);
        if (!g_sg_hdr_virt) return -12;
        memset(g_sg_hdr_virt, 0, 4096u);
        g_ep0_req->buf = g_sg_hdr_virt;
        g_ep0_req->dma = 0u;
        g_ep0_req->length = 4096u;
        g_ep0_req->num_sgs = 0u;
        g_ep0_req->num_mapped_sgs = 0u;
        if (map_req(g_gadget, g_ep0_req, 1) == 0 && g_ep0_req->dma != 0u) {
            g_sg_hdr_dma = g_ep0_req->dma;
            orig_unmap_tramp(g_gadget, g_ep0_req, 1);
        } else {
            g_sg_hdr_dma = (dma_addr_t)((u32)(uintptr_t)g_sg_hdr_virt - 0x20000000u);
        }
        g_ep0_req->buf = g_ep0_buf;
        g_ep0_req->dma = 0u;
        g_ep0_req->length = 0u;
    }
    for (idx = 0; idx < RAW_SG_HW_SLOTS; idx++) {
        g_sg_reqs[idx] = g_ep_in->ops->alloc_request(g_ep_in, GFP_KERNEL);
        if (!g_sg_reqs[idx]) return -12;
    }

    /* DWC3 tuning deferred until SET_CONFIGURATION (start_streaming) */
    printk("raw_usb3: bound ep=%s addr=0x%02x n_reqs=%u buf_size=%u hdr_dma=0x%08x\n",
           g_ep_in->name, g_ep_in->address | 0x80, g_n_reqs, g_buf_size, (u32)g_sg_hdr_dma);
    return 0;
}

static void raw_unbind(struct usb_gadget *gadget) {
    u32 i;
    (void)gadget;
    stop_streaming();
    for (i = 0; i < RAW_SG_HW_SLOTS; i++) {
        if (g_sg_reqs[i] && g_ep_in) g_ep_in->ops->free_request(g_ep_in, g_sg_reqs[i]);
        g_sg_reqs[i] = NULL;
    }
    if (g_sg_hdr_virt) {
        kfree(g_sg_hdr_virt);
        g_sg_hdr_virt = NULL;
        g_sg_hdr_dma = 0;
    }
    for (i = 0; i < MAX_REQS; i++) {
        if (g_reqs[i] && g_ep_in) g_ep_in->ops->free_request(g_ep_in, g_reqs[i]);
        if (g_bufs[i]) kfree(g_bufs[i]);
        g_reqs[i] = NULL;
        g_bufs[i] = NULL;
        g_saved_dma[i] = 0;
    }
    if (g_ep0_req && g_gadget) g_gadget->ep0->ops->free_request(g_gadget->ep0, g_ep0_req);
    if (g_ep0_buf) kfree(g_ep0_buf);
    g_ep0_buf = NULL;
    if (g_dwc3_regs) __iounmap(g_dwc3_regs);
    g_dwc3_regs = NULL;
}

static int32_t raw_dev_read(void *filp, char *buf, u32 count, int64_t *ppos) {
    struct raw_usb3_done done;
    (void)filp; (void)ppos;
    if (count < sizeof(done)) return -22;
    while (!sg_pop_done(&done)) {
        long wrc = wait_for_completion_interruptible_timeout(&g_sg_done_comp, 100u);
        if (wrc < 0) return -512; /* -ERESTARTSYS */
    }
    if (__copy_to_user(buf, &done, sizeof(done)) != 0u) return -14;
    return (int32_t)sizeof(done);
}

static int32_t raw_dev_write(void *filp, const char *buf, u32 count, int64_t *ppos) {
    struct raw_usb3_frame_desc desc;
    int rc;
    (void)filp; (void)ppos;
    if (count != RAW_LEGACY_BYTES && count < sizeof(desc)) return -22;
    if (count > sizeof(desc)) count = sizeof(desc);
    memset(&desc, 0, sizeof(desc));
    if (__copy_from_user(&desc, buf, count) != 0u) return -14;
    if (count == RAW_LEGACY_BYTES && desc.n_extents > 12u) return -22;
    rc = sg_queue_frame(&desc);
    return (rc < 0) ? rc : (int32_t)count;
}

static long raw_dev_ioctl(void *filp, unsigned int cmd, unsigned long arg) {
    (void)filp;
    if (arg >= 0x5f000000ul) return -14;
    if (cmd == RAW_IOC_SET_MODE) {
        u32 m = 0;
        if (__copy_from_user(&m, (const void *)arg, sizeof(m)) != 0u) return -14;
        return switch_mode(m);
    } else if (cmd == RAW_IOC_QUEUE_FRAME || cmd == RAW_IOC_QUEUE_LEGACY) {
        u32 size = cmd == RAW_IOC_QUEUE_LEGACY ? RAW_LEGACY_BYTES :
                   sizeof(struct raw_usb3_frame_desc);
        int rc = raw_dev_write(filp, (const char *)arg, size, NULL);
        return rc < 0 ? rc : 0;
    } else if (cmd == RAW_IOC_WAIT_DONE) {
        struct raw_usb3_wait_req wr;
        unsigned long jiff;
        long wrc;
        if (__copy_from_user(&wr, (const void *)arg, sizeof(wr)) != 0u) return -14;
        wr.got_one = 0u;
        sg_kick_if_idle();
        if (!sg_pop_done(&wr.done)) {
            if (wr.timeout_ms > 0u) {
                jiff = ((unsigned long)wr.timeout_ms * 103ul) >> 10;
                if (jiff == 0ul) jiff = 1ul;
                wrc = wait_for_completion_interruptible_timeout(&g_sg_done_comp, jiff);
                if (wrc < 0) return -512;
                sg_kick_if_idle();
                if (sg_pop_done(&wr.done)) wr.got_one = 1u;
            }
        } else {
            wr.got_one = 1u;
            sg_kick_if_idle();
        }
        if (__copy_to_user((void *)arg, &wr, sizeof(wr)) != 0u) return -14;
        return 0;
    } else if (cmd == RAW_IOC_GET_STATS) {
        struct raw_usb3_stats st;
        st.mode = g_mode;
        st.configured = (u32)g_configured;
        st.streaming = (u32)g_streaming;
        st.hw_mask = g_sg_hw_mask;
        st.active_trbs = g_sg_active_trbs;
        st.sw_pending = (g_sg_sw_tail - g_sg_sw_head) & (RAW_SG_SW_SLOTS - 1u);
        st.done_pending = (g_sg_done_tail - g_sg_done_head) & (RAW_SG_DONE_SLOTS - 1u);
        st.completed_urbs = g_completed_urbs;
        if (__copy_to_user((void *)arg, &st, sizeof(st)) != 0u) return -14;
        return 0;
    }
    return -25; /* -ENOTTY */
}

static void * const raw_dev_fops[16] = {
    [0] = &__this_module,
    [2] = (void *)raw_dev_read,
    [3] = (void *)raw_dev_write,
    [8] = (void *)raw_dev_ioctl,
};

static struct raw_miscdevice raw_miscdev = {
    .minor = 255,
    .name = "raw_usb3",
    .fops = raw_dev_fops,
};

static int raw_bind(struct usb_gadget *gadget, struct usb_gadget_driver *driver);
static void raw_unbind(struct usb_gadget *gadget);
#ifdef RAW_COMPOSITE
static int raw_proxy_setup(struct usb_gadget *gadget, const struct usb_ctrlrequest *ctrl);
static void raw_proxy_disconnect(struct usb_gadget *gadget);
#endif

static struct usb_gadget_driver raw_driver = {
    .function   = "raw_usb3",
    .max_speed  = USB_SPEED_SUPER,
    .bind       = raw_bind,
    .unbind     = raw_unbind,
#ifdef RAW_COMPOSITE
    .setup      = raw_proxy_setup,
    .disconnect = raw_proxy_disconnect,
#else
    .setup      = raw_setup,
    .disconnect = raw_disconnect,
#endif
    .driver     = {
        .name  = "raw_usb3",
        .owner = &__this_module,
    },
};

#define GADGETCORE_DRV_ADDR 0x60522facul
#define UDC_LIST_ADDR       0x604ed244ul

static struct usb_gadget_driver g_saved_gc_drv;
static int g_hooked_gc = 0;

static int dwc3_run_stop(void *dwc, int is_on) {
    int (*fn)(void *dwc, int is_on) = (int (*)(void *, int))0x602b2df4ul;
    return fn(dwc, is_on);
}

/* FW 2.03 gadget ops has ten 32-bit entries, pullup at index 5. */
struct raw_gadget_ops {
    u32 before[5];
    int (*pullup)(struct usb_gadget *, int);
    u32 after[4];
};
_Static_assert(sizeof(struct raw_gadget_ops) == 40, "gadget ops ABI");
static const struct raw_gadget_ops *saved_ops;
static struct raw_gadget_ops reconnect_ops;
static int reconnect_pending;

static int dwc3_rearm_ep0_and_run(u8 *dwc, int is_on, int initial) {
    int rc;
    if (!is_on) return dwc3_run_stop(dwc, 0);
    if (!*(u8 **)(dwc + 0xd0)) return -19;
    /* 5. Reset USB address (SS conndone does NOT fire USBRST!), state, and EP0 state */
    if (g_dwc3_regs) {
        u32 dcfg = *(volatile u32 *)(g_dwc3_regs + 0xc700);
        dcfg &= ~0x3f8u; /* clear DCFG.DEVADDR[9:3] so DWC3 listens on Address 0 */
        *(volatile u32 *)(g_dwc3_regs + 0xc700) = dcfg;
    }
    *(u32 *)(dwc + 0x178) = 5; /* gadget->state = USB_STATE_DEFAULT (not CONFIGURED=7) */
    *(u32 *)(dwc + 0x2e0) = 1; /* dwc->ep0state = EP0_SETUP_PHASE */
    *(u8 *)(dwc + 0x2d8) &= ~((1u << 2) | (1u << 4) | (1u << 5)); /* clear three_stage/bounced/delayed */
    {
        u8 *ep0out = *(u8 **)(dwc + 0xd0);
        u32 e0f = ep0out ? *(u32 *)(ep0out + 0x4c) : 0;
        u32 dcfg_now = g_dwc3_regs ? *(volatile u32 *)(g_dwc3_regs + 0xc700) : 0;
        printk("raw_usb3: pre-run dcfg=0x%08x ep0out_flags=0x%08x st=%u ep0st=%u\n",
               dcfg_now, e0f, *(u32 *)(dwc + 0x178), *(u32 *)(dwc + 0x2e0));
        if (ep0out && !(e0f & 0x10u)) {
            void (*ep0_start)(void *dwc) = (void (*)(void *))0x602b6eb4ul;
            ep0_start(dwc);
        }
    }
    cpu_dsb();
    /* Initial attach runs on the switch thread. Pullup runs under the DWC lock. */
    if (initial) msleep(50);
    rc = dwc3_run_stop(dwc, 1);
    return rc;
}

static int raw_pullup(struct usb_gadget *gadget, int on) {
    u8 *dwc = (u8 *)gadget - 0x150;
    int rc;
    /* Keep both EP0 directions enabled across a menu-driven soft detach. */
    if (!on) {
        if (g_configured) stop_streaming();
#ifdef RAW_COMPOSITE
        g_composite_is_pc_remote = 0;
#endif
        __migrate_disable();
        rt_spin_lock(dwc + 0x70);
        rc = dwc3_rearm_ep0_and_run(dwc, 0, 0);
        if (!rc) reconnect_pending = 1;
        rt_spin_unlock(dwc + 0x70);
        __migrate_enable();
        return rc;
    }
    if (!reconnect_pending) return saved_ops->pullup(gadget, 1);
    __migrate_disable();
    rt_spin_lock(dwc + 0x70);
    rc = dwc3_rearm_ep0_and_run(dwc, 1, 0);
    if (!rc) reconnect_pending = 0;
    rt_spin_unlock(dwc + 0x70);
    __migrate_enable();
    return rc;
}

#ifdef RAW_COMPOSITE
static int raw_proxy_ep0_queue(struct usb_ep *ep, struct usb_request *req, gfp_t gfp) {
    u8 dtype = g_ep0_hook_dtype;
    u16 wlen = g_ep0_hook_wlen;
    g_ep0_hook_dtype = 0u;

    if (dtype == 0x01u && req && req->buf && req->length >= 18u) {
        u8 *b = (u8 *)req->buf;
        u16 vid = (u16)b[8] | ((u16)b[9] << 8);
        u16 pid = (u16)b[10] | ((u16)b[11] << 8);
        g_composite_is_pc_remote = (vid == 0x054cu && pid == 0x0d97u) ? 1 : 0;
        if (g_composite_is_pc_remote) {
            /* Bump bcdDevice to invalidate Windows cached usbflags/ExtPropDescSemaphore for 054C:0D97. */
            b[12] = 0x31u;
            b[13] = 0x03u;
        }
    } else if (dtype == 0x02u && g_composite_is_pc_remote && req && req->buf && req->length >= 9u) {
        u8 *b = (u8 *)req->buf;
        if (b[1] == 0x02u) {
            int is_ss = (g_gadget && g_gadget->speed >= USB_SPEED_SUPER) ? 1 : 0;
            u16 extra = is_ss ? 22u : 16u;
            u16 orig_total = (u16)b[2] | ((u16)b[3] << 8);
            u16 new_total = orig_total + extra;
            g_raw_intf_num = b[4];
            b[2] = (u8)(new_total & 0xFFu);
            b[3] = (u8)((new_total >> 8) & 0xFFu);
            b[4] = (u8)(g_raw_intf_num + 1u);
            if (req->length >= orig_total && new_total <= 512u) {
                const u8 *tmpl = is_ss ? &ss_cfg_desc[9] : &hs_cfg_desc[9];
                u32 out_len = (new_total < wlen) ? new_total : (u32)wlen;
                memcpy(b + orig_total, tmpl, extra);
                b[orig_total + 2u] = g_raw_intf_num;
                req->length = out_len;
                req->flags = (u8)((req->flags & ~2u) |
                    ((out_len < wlen && ep->maxpacket &&
                      ((ep->maxpacket & (ep->maxpacket - 1u)) == 0u) &&
                      (out_len & (ep->maxpacket - 1u)) == 0u) ? 2u : 0u));
            }
        }
    }
    return g_saved_ep0_ops->queue(ep, req, gfp);
}

static int raw_proxy_queue_ep0_reply(struct usb_gadget *gadget, const void *src, u32 len, u16 wLength) {
    u32 maxp = gadget->ep0->maxpacket;
    if (len > wLength) len = wLength;
    if (len > 0u) memcpy(g_ep0_buf, src, len);
    g_ep0_req->buf = g_ep0_buf;
    g_ep0_req->dma = 0;
    g_ep0_req->length = len;
    g_ep0_req->flags = (len < wLength && maxp &&
                        ((maxp & (maxp - 1u)) == 0u) &&
                        (len & (maxp - 1u)) == 0u) ? 0x02u : 0x00u;
    return gadget->ep0->ops->queue(gadget->ep0, g_ep0_req, GFP_ATOMIC);
}

static int raw_proxy_setup(struct usb_gadget *gadget, const struct usb_ctrlrequest *ctrl) {
    u16 wValue = ctrl->wValue;
    u16 wIndex = ctrl->wIndex;
    u16 wLength = ctrl->wLength;
    const void *src = NULL;
    u32 len = 0u;

    if ((ctrl->bRequestType & 0x60u) == 0x40u) {
        if (g_composite_is_pc_remote &&
            ((ctrl->bRequestType == 0xC0u) ||
             (ctrl->bRequestType == 0xC1u && ctrl->bRequest == 0x20u &&
              (wIndex == 0x0004u || wIndex == 0x0005u)) ||
             (ctrl->bRequestType == 0xC1u && (wIndex & 0xFFu) == g_raw_intf_num) ||
             (ctrl->bRequestType == 0x41u && (wIndex & 0xFFu) == g_raw_intf_num))) {
            int vrc = handle_raw_vendor_ctrl(gadget, ctrl, &src, &len);
            if (vrc <= 0) return vrc;
            return raw_proxy_queue_ep0_reply(gadget, src, len, wLength);
        }
        return g_saved_gc_drv.setup ? g_saved_gc_drv.setup(gadget, ctrl) : -95;
    }

    if ((ctrl->bRequestType & 0x60u) == 0x00u) {
        if (g_composite_is_pc_remote && ctrl->bRequest == 0x06u && wValue == 0x03EEu) {
            return raw_proxy_queue_ep0_reply(gadget, str_msft, sizeof(str_msft), wLength);
        }
        if (ctrl->bRequest == 0x06u && ((wValue >> 8) == 0x01u || (wValue >> 8) == 0x02u)) {
            int rc;
            g_ep0_hook_dtype = (u8)(wValue >> 8);
            g_ep0_hook_wlen = wLength;
            rc = g_saved_gc_drv.setup ? g_saved_gc_drv.setup(gadget, ctrl) : -95;
            g_ep0_hook_dtype = 0u;
            return rc;
        }
        if (ctrl->bRequest == 0x09u) {
            if (wValue == 0u) {
                stop_streaming();
                return g_saved_gc_drv.setup ? g_saved_gc_drv.setup(gadget, ctrl) : 0;
            } else {
                int rc = g_saved_gc_drv.setup ? g_saved_gc_drv.setup(gadget, ctrl) : 0;
                if (rc >= 0 && g_composite_is_pc_remote) {
                    int src_rc = start_streaming();
                    if (src_rc < 0) printk("raw_usb3: composite start_streaming failed %d\n", src_rc);
                }
                return rc;
            }
        }
        if (g_composite_is_pc_remote) {
            if (ctrl->bRequestType == 0x01u && ctrl->bRequest == 0x0Bu && wIndex == g_raw_intf_num) {
                if (wValue != 0u) return -22;
                return raw_proxy_queue_ep0_reply(gadget, NULL, 0u, 0u);
            }
            if (ctrl->bRequestType == 0x81u && ctrl->bRequest == 0x0Au && wIndex == g_raw_intf_num) {
                u8 alt = 0u;
                return raw_proxy_queue_ep0_reply(gadget, &alt, 1u, wLength);
            }
            if (ctrl->bRequest == 0x00u &&
                ((ctrl->bRequestType == 0x81u && wIndex == g_raw_intf_num) ||
                 (ctrl->bRequestType == 0x82u && wIndex == g_raw_ep_addr))) {
                static const u8 z2[2] = { 0u, 0u };
                return raw_proxy_queue_ep0_reply(gadget, z2, 2u, wLength);
            }
            if (ctrl->bRequestType == 0x02u && ctrl->bRequest == 0x01u &&
                wValue == 0u && wIndex == g_raw_ep_addr) {
                if (g_ep_in && g_ep_in->ops && g_ep_in->ops->set_halt) {
                    g_ep_in->ops->set_halt(g_ep_in, 0);
                }
                return raw_proxy_queue_ep0_reply(gadget, NULL, 0u, 0u);
            }
        }
    }

    return g_saved_gc_drv.setup ? g_saved_gc_drv.setup(gadget, ctrl) : -95;
}

static void raw_proxy_disconnect(struct usb_gadget *gadget) {
    g_composite_is_pc_remote = 0;
    stop_streaming();
    if (g_saved_gc_drv.disconnect) g_saved_gc_drv.disconnect(gadget);
}
#endif

static int raw_switch_thread(void *unused) {
    struct list_head *udc_list = (struct list_head *)UDC_LIST_ADDR;
#ifndef RAW_COMPOSITE
    struct list_head *pos;
#endif
    struct usb_gadget *gadget = NULL;
    struct usb_gadget_driver *gc = (struct usb_gadget_driver *)GADGETCORE_DRV_ADDR;
    u8 *dwc;
    int rc;
    (void)unused;

#ifdef RAW_COMPOSITE
    msleep(4000);
#else
    msleep(3000);
#endif

    if (udc_list->next == udc_list) {
        printk("raw_usb3: udc_list empty\n");
        return -19;
    }
    {
        u8 *udc = (u8 *)udc_list->next - 0x128;
        gadget = *(struct usb_gadget **)(udc + 0x04);
    }
    if (!gadget || !gadget->ops || !gadget->ep0) {
        printk("raw_usb3: invalid gadget %p\n", gadget);
        return -19;
    }
    saved_ops = gadget->ops;
    if ((uintptr_t)saved_ops != 0x603e8b68u ||
        (uintptr_t)saved_ops->pullup != 0x602b6030u) {
        printk("raw_usb3: unexpected gadget ops, aborting switch\n");
        return -19;
    }
    memcpy(&reconnect_ops, saved_ops, sizeof(reconnect_ops));
    reconnect_ops.pullup = raw_pullup;
    dwc = (u8 *)gadget - 0x150;

    printk("raw_usb3: taking over gadget %p (%s) speed=%d\n",
           gadget, gadget->name ? gadget->name : "?", gadget->speed);

    /* 1. Pre-allocate RAM buffers before disconnecting USB (without touching live ep->driver_data!) */
    rc = alloc_pool_buffers();
    if (rc < 0) {
        printk("raw_usb3: alloc_pool_buffers failed %d\n", rc);
        return rc;
    }

    /* 2. Stop DCTL.RUN_STOP without disabling EP0; wait 900ms for clean xHCI disconnect */
    rc = dwc3_rearm_ep0_and_run(dwc, 0, 1);
    printk("raw_usb3: run_stop(0) rc=%d\n", rc);
    msleep(900);

#ifndef RAW_COMPOSITE
    /* 3. Disable any bulk endpoints left enabled by previous gadget */
    for (pos = gadget->ep_list.next; pos != &gadget->ep_list; pos = pos->next) {
        struct usb_ep *ep = (struct usb_ep *)((u8 *)pos - offsetof(struct usb_ep, ep_list));
        if (ep->desc && ep->ops && ep->ops->disable) {
            ep->ops->disable(ep);
            ep->desc = NULL;
            ep->comp_desc = NULL;
        }
    }
#endif

    /* 4. Install safe unmap hook, then bind our bulk IN ep and requests */
    rc = install_unmap_hook();
    if (rc < 0) {
        dwc3_run_stop(dwc, 1);
        return rc;
    }
    rc = raw_bind(gadget, &raw_driver);
    if (rc < 0) {
        printk("raw_usb3: raw_bind failed %d\n", rc);
        remove_unmap_hook();
        dwc3_run_stop(dwc, 1);
        return rc;
    }

    /* 5. Hook usb_gadgetcore dispatcher table at 0x60522fac */
    memcpy(&g_saved_gc_drv, gc, sizeof(g_saved_gc_drv));
#ifdef RAW_COMPOSITE
    g_saved_ep0_ops = gadget->ep0->ops;
    memcpy(&g_proxy_ep0_ops, g_saved_ep0_ops, sizeof(g_proxy_ep0_ops));
    g_proxy_ep0_ops.queue = raw_proxy_ep0_queue;
    cpu_dsb();
    gadget->ep0->ops = &g_proxy_ep0_ops;
    gc->setup = raw_proxy_setup;
    gc->disconnect = raw_proxy_disconnect;
#else
    gc->bind = raw_bind;
    gc->unbind = raw_unbind;
    gc->setup = raw_setup;
    gc->disconnect = raw_disconnect;
    gc->suspend = NULL;
    gc->resume = NULL;
#endif
    g_hooked_gc = 1;

    rc = dwc3_rearm_ep0_and_run(dwc, 1, 1);
#ifndef RAW_COMPOSITE
    if (!rc) {
        cpu_dsb();
        gadget->ops = &reconnect_ops;
    }
#endif
    printk("raw_usb3: run_stop(1) rc=%d\n", rc);
    return rc;
}

int init_module(void) {
    void *t;
    int mrc;

    g_sg_done_comp.done = 0u;
    __init_waitqueue_head(g_sg_done_comp.wait);
    mrc = misc_register(&raw_miscdev);
    if (mrc == 0) {
        g_misc_registered = 1;
        printk("raw_usb3: registered /dev/raw_usb3 (minor=%d)\n", raw_miscdev.minor);
    } else {
        printk("raw_usb3: misc_register failed %d\n", mrc);
        return mrc;
    }

    t = kthread_create_on_node(raw_switch_thread, NULL, -1, "raw_usb3_sw");
    if ((unsigned long)t >= (unsigned long)-4095L) {
        if (g_misc_registered) {
            misc_deregister(&raw_miscdev);
            g_misc_registered = 0;
        }
        return (int)(long)t;
    }
    wake_up_process(t);
    printk("raw_usb3: scheduled switch in 3s\n");
    return 0;
}

void cleanup_module(void) {
    if (g_misc_registered) {
        misc_deregister(&raw_miscdev);
        g_misc_registered = 0;
    }
    if (g_hooked_gc && g_gadget) {
        struct usb_gadget_driver *gc = (struct usb_gadget_driver *)GADGETCORE_DRV_ADDR;
        u8 *dwc = (u8 *)g_gadget - 0x150;
#ifdef RAW_COMPOSITE
        if (g_saved_ep0_ops && g_gadget->ep0) g_gadget->ep0->ops = g_saved_ep0_ops;
        g_saved_ep0_ops = NULL;
        g_composite_is_pc_remote = 0;
#endif
        if (g_gadget->ops == &reconnect_ops) g_gadget->ops = saved_ops;
        cpu_dsb();
        dwc3_run_stop(dwc, 0);
        raw_unbind(g_gadget);
#ifdef RAW_COMPOSITE
        if (g_ep_in && g_ep_in->driver_data == g_fake_ep_drv_data) g_ep_in->driver_data = NULL;
#endif
        remove_unmap_hook();
        memcpy(gc, &g_saved_gc_drv, sizeof(g_saved_gc_drv));
        g_hooked_gc = 0;
        dwc3_run_stop(dwc, 1);
    } else {
        remove_unmap_hook();
        if (g_gadget) raw_unbind(g_gadget);
    }
    printk("raw_usb3: exit urbs=%u\n", g_completed_urbs);
}
