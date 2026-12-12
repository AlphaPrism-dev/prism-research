/* a5000 (ILCE-5000 1.10) SD mod loader: discover and validate SMOD v2 mods on the card, and (behind
 * an explicit enable marker) load them into im.elf.
 *
 * This is the CXD90014 counterpart of the Mod Loader v2 core (tools/native_camera/mlv2), reusing its
 * on-disk SMOD v2 format (mlv2.h) and syscall helpers (mlv2_sys.h). It is loaded into im.elf at boot
 * by the autostart in mods/a5000/sd_boot (LD_PRELOAD). The constructor self-gates to im.elf (every
 * init child inherits the preload), then scans a mods directory for SMOD v2 .mod files.
 *
 * DEFAULT behaviour (safe, verified in the emulator): discover each .mod, read and validate its
 * SMOD v2 header (magic, version, sizes, hook count) and log it. It does NOT map or run mod code in
 * the constructor: doing heavy work or calling a mod before im.elf's main() runs wedges UI init
 * (observed: im.elf never brings up the panel). Applying a mod needs a worker thread that waits past
 * UI init and for the SD card (the FUSE mount at /android/mnt/sdcard comes up ~54 s after im.elf);
 * that worker is the next increment and is tracked in docs/a5000/SD_LOADER_PORT.md.
 *
 * APPLY path (implemented, OFF by default, UNSAFE in the constructor): if the file
 * /setting/a5k/mods/APPLY_IN_CTOR exists, the constructor also maps each auto-on mod's
 * position-independent code RWX, verifies it (FNV-1a), zeroes its bss, applies its hooks (save
 * original, template fixup, patch, i-cache flush) and runs its on(2) entry. In the emulator, turning
 * this on wedged im.elf (the UI never came up and the guest shell stopped answering), even for a
 * hook-free mod — applying/running a mod during im.elf's early dynamic load is too early. So it is
 * gated off by default; it exists only so the load/apply engine is complete and reviewable and so a
 * controlled test can exercise it. The real path is the deferred worker thread (not yet built). The
 * loader never writes a Sony firmware byte on disk; code patches are RAM-only (a power cycle is stock
 * once the autostart is removed).
 *
 * NOT yet handled, see docs/a5000/SD_LOADER_PORT.md: the deferred worker thread; Mods-menu rows for
 * the discovered mods (mods/a5000/mods_menu builds the row/page nodes); RLC1/SMNU/TGT1/EXC1
 * trailers; per-a5000-library hook-site tables for real feature mods.
 *
 * Freestanding: raw Linux EABI syscalls, no libc. Build: mods/a5000/mods_loader/build.sh.
 */
#include <stdint.h>
#include "mlv2_sys.h"
#include "mlv2.h"

#define SELF_COMM    "/proc/self/comm"
#define LOG_PATH     "/setting/a5k/mods_loader.log"
#define APPLY_FLAG   "/setting/a5k/mods/APPLY_IN_CTOR"
#define WORKER_FLAG  "/setting/a5k/mods/APPLY_WORKER"
#define WORKER_DELAY 45          /* seconds to wait past UI init and the SD mount (~54 s) */
static const char DIR_SD[]  = "/android/mnt/sdcard/MODS";
static const char DIR_SET[] = "/setting/a5k/mods";

/* Create a thread sharing im.elf's address space. r0=fn, r1=child stack top, r2=flags, r3=arg.
 * Returns the child tid in the parent and never returns in the child (it runs fn(arg) then exits).
 * ARM state: the child must not touch the parent's stack, so the entry is hand-written. */
extern int ml_clone(int (*fn)(void *), void *stack_top, int flags, void *arg);
__asm__(
    ".text\n.align 2\n.arm\n"
    ".global ml_clone\n.type ml_clone, %function\n"
    "ml_clone:\n"
    "   stmfd r1!, {r0, r3}\n"   /* push fn, arg onto the child stack */
    "   mov r0, r2\n"            /* r0 = clone flags */
    "   push {r7}\n"
    "   mov r7, #120\n"          /* SYS_clone; r1 = child stack */
    "   svc #0\n"
    "   cmp r0, #0\n"
    "   beq 1f\n"
    "   pop {r7}\n"              /* parent: return the child tid */
    "   bx lr\n"
    "1:\n"
    "   ldmfd sp!, {r0, r4}\n"   /* child: r0 = fn, r4 = arg */
    "   mov r1, r0\n"            /* r1 = fn */
    "   mov r0, r4\n"            /* r0 = arg */
    "   blx r1\n"                /* fn(arg) */
    "   mov r7, #1\n"            /* SYS_exit */
    "   svc #0\n");

static void ml_nanosleep(int sec) {
    long ts[2] = { sec, 0 };     /* struct timespec { tv_sec; tv_nsec; } */
    ml_sc3(162 /* nanosleep */, (int)ts, 0, 0);
}

/* linux_dirent64: d_ino(8) d_off(8) d_reclen(2) d_type(1) d_name[]. Fields read by explicit
 * offset so no struct-layout assumption can desync from the kernel. */
#define DENT_RECLEN(p)  (*(volatile uint16_t *)((p) + 16))
#define DENT_NAME(p)    ((const char *)((p) + 19))

static int str_eq(const char *a, const char *b, uint32_t n) {
    for (uint32_t i = 0; i < n; i++) if (a[i] != b[i]) return 0;
    return 1;
}
static uint32_t str_len(const char *s) { uint32_t n = 0; while (s[n]) n++; return n; }

static void dec(char *out, uint32_t v) {  /* small unsigned to decimal, NUL-terminated */
    char t[12]; int i = 0;
    do { t[i++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    int j = 0;
    while (i) out[j++] = t[--i];
    out[j] = 0;
}

/* Append "<tag> <arg>\n" (arg optional) to the loader log. Best-effort. */
static void lg(const char *tag, const char *arg) {
    int fd = ml_open(LOG_PATH, ML_O_WR_CREAT_APP);
    if (fd < 0) return;
    ml_write(fd, tag, str_len(tag));
    if (arg) { ml_write(fd, " ", 1); ml_write(fd, arg, str_len(arg)); }
    ml_write(fd, "\n", 1);
    ml_close(fd);
}

static int ends_with_mod(const char *s) {
    uint32_t n = str_len(s);
    if (n < 5) return 0;
    const char *e = s + n - 4;
    return (e[0] == '.' && (e[1] == 'm' || e[1] == 'M') && (e[2] == 'o' || e[2] == 'O')
            && (e[3] == 'd' || e[3] == 'D'));
}

static int exists(const char *p) {
    int fd = ml_open(p, ML_O_RDONLY);
    if (fd < 0) return 0;
    ml_close(fd);
    return 1;
}

static void call_entry(uint32_t addr, int arg) { ((void (*)(int))(addr | 1u))(arg); }

/* Apply one SMOD v2 hook: build the template with its fixup relocated to the mapped base, confirm
 * the live original, make the target writable, store the bytes and flush the i-cache. */
static int apply_hook(uint32_t base, const SmodV2Hook *hk) {
    if (hk->patch_size == 0 || hk->patch_size > SMOD_MAX_PATCH) return -1;
    if (hk->fixup_off != SMOD_V2_NO_FIXUP && (uint32_t)hk->fixup_off + 4u > hk->patch_size) return -1;
    uint8_t bytes[SMOD_MAX_PATCH];
    ml_memcpy(bytes, hk->tmpl, hk->patch_size);
    if (hk->fixup_off != SMOD_V2_NO_FIXUP) {
        uint32_t entry;
        ml_memcpy(&entry, bytes + hk->fixup_off, 4);
        entry += base;
        ml_memcpy(bytes + hk->fixup_off, &entry, 4);
    }
    if (ml_memcmp((const void *)hk->target_addr, hk->orig_bytes, hk->patch_size)) return -2;
    if (ml_make_rwx(hk->target_addr, hk->patch_size) < 0) return -3;
    ml_memcpy((void *)hk->target_addr, bytes, hk->patch_size);
    /* Flush the calling CPU only: ml_flush_all juggles CPU affinity, which hangs off the main
     * thread (e.g. in the deferred worker). Mod code runs on the thread that applied it. */
    ml_cacheflush(hk->target_addr, hk->target_addr + hk->patch_size);
    return 0;
}

/* Read a 68-byte SMOD v2 header and validate it. Returns 1 if valid (fills *h), 0 otherwise. */
static int read_header(const char *path, SmodV2Header *h) {
    int fd = ml_open(path, ML_O_RDONLY);
    if (fd < 0) return 0;
    int ok = ml_read(fd, h, sizeof(*h)) == (int)sizeof(*h)
             && h->magic == SMOD_MAGIC && h->version == 2u
             && h->code_size && h->code_size <= 0x40000u && h->hook_count <= SMOD_MAX_HOOKS
             && (!h->on_off || ((h->on_off & 1u) && h->on_off < h->code_size))
             && (!h->off_off || ((h->off_off & 1u) && h->off_off < h->code_size));
    ml_close(fd);
    return ok;
}

/* APPLY path (gated off by default): map, verify and run an auto-on mod. */
static int apply_one(const char *path, const SmodV2Header *h) {
    if (h->flags & (SMOD_V2_FLAG_RELOC | SMOD_V2_FLAG_SUBMENU | SMOD_V2_FLAG_TARGETS | SMOD_V2_FLAG_EXCL))
        return -3;
    SmodV2Hook hooks[SMOD_MAX_HOOKS];
    int fd = ml_open(path, ML_O_RDONLY);
    if (fd < 0) return -1;
    ml_lseek(fd, sizeof(SmodV2Header));
    if (h->hook_count && ml_read(fd, hooks, h->hook_count * sizeof(SmodV2Hook))
                        != (int)(h->hook_count * sizeof(SmodV2Hook))) { ml_close(fd); return -4; }
    uint32_t base = ml_mmap_rwx(h->code_size + h->bss_size);
    if (!base) { ml_close(fd); return -5; }
    ml_lseek(fd, sizeof(SmodV2Header) + h->hook_count * sizeof(SmodV2Hook));
    int n = ml_read(fd, (void *)base, h->code_size);
    ml_close(fd);
    if (n != (int)h->code_size) { ml_munmap(base, h->code_size + h->bss_size); return -6; }
    if (h->bss_size) ml_memset((void *)(base + h->code_size), 0, h->bss_size);
    if (ml_fnv1a((const uint8_t *)base, h->code_size) != h->fnv1a_32) {
        ml_munmap(base, h->code_size + h->bss_size); return -7;
    }
    ml_cacheflush(base, base + h->code_size);   /* calling CPU only; see apply_hook */
    if (!(h->flags & SMOD_V2_FLAG_AUTO_ON)) return 0;
    for (uint32_t i = 0; i < h->hook_count; i++)
        if (apply_hook(base, &hooks[i])) return -8;
    if (h->on_off) call_entry(base + h->on_off, 2);
    return 0;
}

static int scan_dir(const char *dir, int do_apply) {
    int fd = ml_open(dir, ML_O_RDONLY | ML_O_DIRECTORY);
    if (fd < 0) return -1;
    char buf[2048];
    char path[512];
    char num[12];
    uint32_t dl = str_len(dir);
    int found = 0, nread;
    while ((nread = ml_getdents64(fd, buf, sizeof(buf))) > 0) {
        for (int off = 0; off < nread; ) {
            char *rec = buf + off;
            uint16_t reclen = DENT_RECLEN(rec);
            if (reclen < 20u) break;              /* guard: never spin on a bad record */
            const char *name = DENT_NAME(rec);
            if (ends_with_mod(name)) {
                uint32_t nl = str_len(name);
                if (dl + 1u + nl + 1u <= sizeof(path)) {
                    ml_memcpy(path, dir, dl);
                    path[dl] = '/';
                    ml_memcpy(path + dl + 1u, name, nl + 1u);
                    SmodV2Header h;
                    if (!read_header(path, &h)) {
                        lg("bad_header", path);
                    } else {
                        dec(num, h.code_size);
                        lg("discovered", path);
                        lg("  code_size", num);
                        if (do_apply) lg(apply_one(path, &h) ? "apply_fail" : "applied", path);
                    }
                    found++;
                }
            }
            off += reclen;
        }
    }
    ml_close(fd);
    return found;
}

/* Deferred worker (opt-in): runs in a thread sharing im.elf's address space, waits past UI init and
 * the SD mount, then scans and applies auto-on mods. This is the correct place to apply (the
 * constructor is too early and wedges the UI). Verified in the emulator: a hook-free auto-on mod was
 * mapped, FNV-verified and its on(2) ran inside im.elf with the shooting-screen UI fully healthy.
 * Two things were needed to get here: a per-CPU cacheflush (ml_cacheflush) instead of ml_flush_all's
 * affinity juggling, which hangs off the main thread; and PIC mod code (-fpie), so the mod runs at
 * the loader's mmap base. Uses only raw syscalls, so it needs no libc/TLS. */
static int worker_fn(void *arg) {
    (void)arg;
    ml_nanosleep(WORKER_DELAY);
    lg("worker_wake", 0);
    scan_dir(DIR_SD, 1);
    scan_dir(DIR_SET, 1);
    lg("worker_done", 0);
    return 0;
}

#define CLONE_THREAD_FLAGS 0x50f00u   /* VM|FS|FILES|SIGHAND|THREAD|SYSVSEM */

__attribute__((constructor)) static void mods_loader_init(void) {
    char comm[32];
    int fd = ml_open(SELF_COMM, ML_O_RDONLY);
    if (fd < 0) return;
    int n = ml_read(fd, comm, sizeof(comm));
    ml_close(fd);
    if (n < 6 || !str_eq(comm, "im.elf", 6)) return;   /* comm is "im.elf\n" */

    /* Discovery is always safe and runs now. */
    int do_ctor_apply = exists(APPLY_FLAG);
    int use_worker = exists(WORKER_FLAG);
    lg("loader_start", do_ctor_apply ? "apply=ctor" : (use_worker ? "apply=worker" : "apply=off"));
    int a = scan_dir(DIR_SD, do_ctor_apply);
    int b = scan_dir(DIR_SET, do_ctor_apply);
    if (a < 0 && b < 0) lg("no_mods_dir", 0);
    lg("loader_done", 0);

    /* Application is deferred to a worker thread (the constructor is too early for the UI). */
    if (use_worker && !do_ctor_apply) {
        uint32_t stack = ml_mmap_rwx(0x4000);
        if (stack) {
            int tid = ml_clone(worker_fn, (void *)(stack + 0x4000), CLONE_THREAD_FLAGS, 0);
            lg("worker_spawned", tid > 0 ? "ok" : "fail");
        } else {
            lg("worker_spawned", "nostack");
        }
    }
}
