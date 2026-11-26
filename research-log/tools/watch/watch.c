/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * watch.c - one reusable read-only TCG plugin for the sony-a6400 emulator.
 *
 * Replaces the per-lead plugins (L0155 pchit.c, L0158 rep.c,
 * L0164 e1.c/rt_watch.c, L0165 e1b.c/rt_caller.c).
 *
 * Plugin arguments (comma separated, as QEMU splits -plugin file,args):
 *   pc=0xADDR            log every execution of this guest PC
 *   at=0xADDR            log every memory access made by this instruction PC
 *   w=0xADDR:len         log stores whose bytes overlap [ADDR, ADDR+len)
 *   r=0xADDR:len         log loads whose bytes overlap [ADDR, ADDR+len)
 *   peek=0xPC:0xADDR:len on execution of PC, dump len bytes at ADDR with
 *                        qemu_plugin_read_memory_vaddr()
 *
 * Ranges may be repeated; len defaults to 1 and accepts 0x or decimal.
 *
 * Behaviour:
 *   - pc= and peek= only add exec callbacks on the named instructions.
 *   - at= only adds a memory callback on the named instructions (all reads
 *     and writes of that instruction).
 *   - w=/r= ranges are watched globally; this is the one case where the
 *     translator instruments every instruction for memory (required: QEMU
 *     plugins have no address watchpoint API).  An at= PC is instrumented
 *     once (its own callback), never twice.
 *   - No pc=/at= filter ever forces global memory instrumentation.
 *
 * Never writes guest memory.  QEMU_PLUGIN_CB_NO_REGS only (the R_REGS path
 * of this QEMU segfaults; L0155/L0164).  One line per event on stderr with an
 * fflush, so plugin lines interleave with the model's CAMPIG t=... lines in
 * the same order as the events.
 */
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

#define MAX_PC    64
#define MAX_RANGE 64
#define MAX_PEEK  32

typedef struct {
    uint64_t lo;                /* inclusive */
    uint64_t hi;                /* inclusive */
} Range;

typedef struct {
    uint64_t pc;
    uint64_t addr;
    unsigned int len;
} PeekSpec;

static uint64_t pcs[MAX_PC];
static size_t n_pcs;

static uint64_t at_pcs[MAX_PC];
static size_t n_at;

static Range wranges[MAX_RANGE];
static size_t n_w;
static Range rranges[MAX_RANGE];
static size_t n_r;

static PeekSpec peeks[MAX_PEEK];
static size_t n_peek;

static bool parse_u64(const char *s, uint64_t *out)
{
    char *end = NULL;
    unsigned long long v;

    if (!s || !*s)
        return false;
    v = strtoull(s, &end, 0);
    if (end == s || *end != '\0')
        return false;
    *out = (uint64_t)v;
    return true;
}

static bool split_first(char *s, char sep, char **head, char **tail)
{
    char *p = strchr(s, sep);

    if (!p)
        return false;
    *p = '\0';
    *head = s;
    *tail = p + 1;
    return true;
}

static bool parse_range(const char *value, Range *r)
{
    char *buf = g_strdup(value);
    char *addr_s = buf, *len_s = NULL;
    uint64_t addr, len = 1;
    bool ok = false;

    if (split_first(buf, ':', &addr_s, &len_s)) {
        if (!parse_u64(len_s, &len))
            goto out;
    }
    if (!parse_u64(addr_s, &addr) || len == 0)
        goto out;
    r->lo = addr;
    r->hi = addr + len - 1;
    if (r->hi < r->lo)
        goto out;
    ok = true;
out:
    g_free(buf);
    return ok;
}

static bool parse_peek(const char *value, PeekSpec *p)
{
    char *buf = g_strdup(value);
    char *a = buf, *b = NULL, *c = NULL;
    uint64_t pc, addr, len64;
    bool ok = false;

    if (!split_first(buf, ':', &a, &b) || !split_first(b, ':', &b, &c))
        goto out;
    if (!parse_u64(a, &pc) || !parse_u64(b, &addr) || !parse_u64(c, &len64))
        goto out;
    if (len64 == 0 || len64 > 4096)
        goto out;
    p->pc = pc;
    p->addr = addr;
    p->len = (unsigned int)len64;
    ok = true;
out:
    g_free(buf);
    return ok;
}

static bool contains_u64(const uint64_t *arr, size_t n, uint64_t v)
{
    for (size_t i = 0; i < n; i++)
        if (arr[i] == v)
            return true;
    return false;
}

static bool overlaps(const Range *ranges, size_t n, uint64_t addr, uint64_t size)
{
    uint64_t last = addr + size - 1;

    for (size_t i = 0; i < n; i++)
        if (addr <= ranges[i].hi && last >= ranges[i].lo)
            return true;
    return false;
}

static uint64_t mem_value(qemu_plugin_meminfo_t info, bool *have,
                          uint64_t *high, bool *has_high)
{
    qemu_plugin_mem_value val = qemu_plugin_mem_get_value(info);

    *have = true;
    *has_high = false;
    *high = 0;
    switch (val.type) {
    case QEMU_PLUGIN_MEM_VALUE_U8:  return val.data.u8;
    case QEMU_PLUGIN_MEM_VALUE_U16: return val.data.u16;
    case QEMU_PLUGIN_MEM_VALUE_U32: return val.data.u32;
    case QEMU_PLUGIN_MEM_VALUE_U64: return val.data.u64;
    case QEMU_PLUGIN_MEM_VALUE_U128:
        *has_high = true;
        *high = val.data.u128.high;
        return val.data.u128.low;
    default:
        *have = false;
        return 0;
    }
}

static void on_exec(unsigned int cpu, void *userdata)
{
    uint64_t pc = (uint64_t)(uintptr_t)userdata;

    fprintf(stderr, "WATCH exec pc=%08x cpu=%u\n", (unsigned)pc, cpu);
    fflush(stderr);
}

static void on_peek(unsigned int cpu, void *userdata)
{
    PeekSpec *p = (PeekSpec *)userdata;
    GByteArray *data = g_byte_array_new();
    bool ok = qemu_plugin_read_memory_vaddr(p->addr, data, p->len);

    fprintf(stderr, "WATCH peek pc=%08x cpu=%u addr=%08x len=%u ok=%u bytes=",
            (unsigned)p->pc, cpu, (unsigned)p->addr, p->len, ok ? 1u : 0u);
    for (guint i = 0; i < data->len; i++)
        fprintf(stderr, "%02x", data->data[i]);
    fprintf(stderr, "\n");
    fflush(stderr);
    g_byte_array_free(data, TRUE);
}

static void print_mem(unsigned int cpu, uint64_t pc,
                      qemu_plugin_meminfo_t info, uint64_t vaddr,
                      const char *src)
{
    unsigned int shift = qemu_plugin_mem_size_shift(info);
    uint64_t size = 1ULL << shift;
    bool have, has_high;
    uint64_t high, value = mem_value(info, &have, &high, &has_high);

    if (!have) {
        fprintf(stderr,
                "WATCH mem pc=%08x cpu=%u vaddr=%08x size=%u store=%u "
                "value=unhandled src=%s\n",
                (unsigned)pc, cpu, (unsigned)vaddr, (unsigned)size,
                qemu_plugin_mem_is_store(info) ? 1u : 0u, src);
    } else if (has_high) {
        fprintf(stderr,
                "WATCH mem pc=%08x cpu=%u vaddr=%08x size=%u store=%u "
                "value=0x%" PRIx64 ":0x%" PRIx64 " src=%s\n",
                (unsigned)pc, cpu, (unsigned)vaddr, (unsigned)size,
                qemu_plugin_mem_is_store(info) ? 1u : 0u, high, value, src);
    } else {
        fprintf(stderr,
                "WATCH mem pc=%08x cpu=%u vaddr=%08x size=%u store=%u "
                "value=0x%" PRIx64 " src=%s\n",
                (unsigned)pc, cpu, (unsigned)vaddr, (unsigned)size,
                qemu_plugin_mem_is_store(info) ? 1u : 0u, value, src);
    }
    fflush(stderr);
}

static void on_mem_at(unsigned int cpu, qemu_plugin_meminfo_t info,
                      uint64_t vaddr, void *userdata)
{
    print_mem(cpu, (uint64_t)(uintptr_t)userdata, info, vaddr, "at");
}

static void on_mem_range_pc(unsigned int cpu, qemu_plugin_meminfo_t info,
                            uint64_t vaddr, void *userdata)
{
    unsigned int shift = qemu_plugin_mem_size_shift(info);
    uint64_t size = 1ULL << shift;
    bool store = qemu_plugin_mem_is_store(info);

    if (store) {
        if (n_w == 0 || !overlaps(wranges, n_w, vaddr, size))
            return;
        print_mem(cpu, (uint64_t)(uintptr_t)userdata, info, vaddr, "w");
    } else {
        if (n_r == 0 || !overlaps(rranges, n_r, vaddr, size))
            return;
        print_mem(cpu, (uint64_t)(uintptr_t)userdata, info, vaddr, "r");
    }
}

static bool parse_args(int argc, char **argv)
{
    for (int i = 0; i < argc; i++) {
        const char *a = argv[i];
        const char *eq = strchr(a, '=');
        char key[16];
        size_t klen;

        if (!eq) {
            fprintf(stderr, "WATCH bad-arg '%s' (want key=value)\n", a);
            return false;
        }
        klen = (size_t)(eq - a);
        if (klen == 0 || klen >= sizeof(key)) {
            fprintf(stderr, "WATCH bad-arg '%s'\n", a);
            return false;
        }
        memcpy(key, a, klen);
        key[klen] = '\0';

        if (strcmp(key, "pc") == 0) {
            uint64_t v;
            if (!parse_u64(eq + 1, &v) || n_pcs == MAX_PC) {
                fprintf(stderr, "WATCH bad-arg '%s'\n", a);
                return false;
            }
            pcs[n_pcs++] = v;
        } else if (strcmp(key, "at") == 0) {
            uint64_t v;
            if (!parse_u64(eq + 1, &v) || n_at == MAX_PC) {
                fprintf(stderr, "WATCH bad-arg '%s'\n", a);
                return false;
            }
            at_pcs[n_at++] = v;
        } else if (strcmp(key, "w") == 0) {
            if (n_w == MAX_RANGE || !parse_range(eq + 1, &wranges[n_w])) {
                fprintf(stderr, "WATCH bad-arg '%s'\n", a);
                return false;
            }
            n_w++;
        } else if (strcmp(key, "r") == 0) {
            if (n_r == MAX_RANGE || !parse_range(eq + 1, &rranges[n_r])) {
                fprintf(stderr, "WATCH bad-arg '%s'\n", a);
                return false;
            }
            n_r++;
        } else if (strcmp(key, "peek") == 0) {
            if (n_peek == MAX_PEEK || !parse_peek(eq + 1, &peeks[n_peek])) {
                fprintf(stderr, "WATCH bad-arg '%s'\n", a);
                return false;
            }
            n_peek++;
        } else {
            fprintf(stderr, "WATCH bad-arg '%s' (unknown key)\n", a);
            return false;
        }
    }
    return true;
}

static enum qemu_plugin_mem_rw range_rw(void)
{
    if (n_w && n_r)
        return QEMU_PLUGIN_MEM_RW;
    if (n_w)
        return QEMU_PLUGIN_MEM_W;
    return QEMU_PLUGIN_MEM_R;
}

#if QEMU_PLUGIN_VERSION >= 7
static void on_tb_trans(struct qemu_plugin_tb *tb, void *userdata)
#else
static void on_tb_trans(qemu_plugin_id_t id, struct qemu_plugin_tb *tb)
#endif
{
    size_t n = qemu_plugin_tb_n_insns(tb);
    bool global_mem = (n_w > 0 || n_r > 0);
    enum qemu_plugin_mem_rw rw = range_rw();

    (void)userdata;
    for (size_t i = 0; i < n; i++) {
        struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
        uint64_t pc = qemu_plugin_insn_vaddr(insn);
        bool is_at = contains_u64(at_pcs, n_at, pc);

        if (contains_u64(pcs, n_pcs, pc)) {
            qemu_plugin_register_vcpu_insn_exec_cb(
                insn, on_exec, QEMU_PLUGIN_CB_NO_REGS,
                (void *)(uintptr_t)pc);
        }
        for (size_t k = 0; k < n_peek; k++) {
            if (peeks[k].pc == pc) {
                qemu_plugin_register_vcpu_insn_exec_cb(
                    insn, on_peek, QEMU_PLUGIN_CB_NO_REGS, &peeks[k]);
            }
        }
        if (is_at) {
            qemu_plugin_register_vcpu_mem_cb(
                insn, on_mem_at, QEMU_PLUGIN_CB_NO_REGS,
                QEMU_PLUGIN_MEM_RW, (void *)(uintptr_t)pc);
        } else if (global_mem) {
            qemu_plugin_register_vcpu_mem_cb(
                insn, on_mem_range_pc, QEMU_PLUGIN_CB_NO_REGS, rw,
                (void *)(uintptr_t)pc);
        }
    }
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,
                                           const qemu_info_t *info,
                                           int argc, char **argv)
{
    if (!info->system_emulation) {
        fprintf(stderr, "WATCH refusing: not system emulation\n");
        return -1;
    }
    if (!parse_args(argc, argv))
        return -1;
#if QEMU_PLUGIN_VERSION >= 7
    qemu_plugin_register_vcpu_tb_trans_cb(id, on_tb_trans, NULL);
#else
    qemu_plugin_register_vcpu_tb_trans_cb(id, on_tb_trans);
#endif
    fprintf(stderr,
            "WATCH init installed version=%d pc=%zu at=%zu w=%zu r=%zu "
            "peek=%zu\n",
            QEMU_PLUGIN_VERSION, n_pcs, n_at, n_w, n_r, n_peek);
    fflush(stderr);
    return 0;
}
