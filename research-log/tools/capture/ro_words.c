/*
 * ro_words - word-targeted physical register reader.
 *
 * Reads only the physical addresses named on the command line, one volatile
 * access of exactly the requested width per address, through a single 4096-byte
 * read-only mapping of the memory file.  A hard-coded table of approved
 * (address, width) pairs, the page allowlist and per-page --go authorisation
 * are all mandatory.  SIGBUS/SIGSEGV are caught only while a load is in
 * progress, so a precise external abort is reported instead of killing the
 * process; a fault outside that window restores the default action.
 *
 * Build (camera): gcc -std=c99 -D_GNU_SOURCE -Wall -Wextra -Werror -O2 -o ro_words ro_words.c
 * Build (host test): add -DRO_HOST_TEST; it accepts --mem and prints
 *   "HOST TEST BUILD" to stderr.
 * Build (ARMv7, untested here): arm-linux-gnueabihf-gcc ... -static -march=armv7-a
 */
#ifndef _FILE_OFFSET_BITS
#define _FILE_OFFSET_BITS 64
#endif

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define PAGE_SIZE 4096UL

/* Exactly the eight pages the capture handover allows. */
static const uint64_t ALLOWED_PAGES[] = {
    0xF0304000ULL, 0xF2400000ULL, 0xF2401000ULL, 0xF2404000ULL,
    0xF2900000ULL, 0xF2932000ULL, 0xF3428000ULL, 0xF6000000ULL,
};
#define NALLOWED (sizeof(ALLOWED_PAGES) / sizeof(ALLOWED_PAGES[0]))

typedef struct {
    uint64_t addr;
    int width;
} Entry;

/*
 * Exactly the (address, width) pairs used by the README "Capture commands"
 * for groups B, C and D, plus the group A bytes 0xF6000000..0xF6000010 and the
 * group A words at +0x00, +0x04, +0x08 and +0x0C.  Anything else is refused.
 */
typedef struct {
    uint64_t addr;
    int width;
} Approved;

static const Approved APPROVED[] = {
    /* A. Lens window: the 17 bytes the firmware itself reads. */
    {0xF6000000ULL, 1}, {0xF6000001ULL, 1}, {0xF6000002ULL, 1},
    {0xF6000003ULL, 1}, {0xF6000004ULL, 1}, {0xF6000005ULL, 1},
    {0xF6000006ULL, 1}, {0xF6000007ULL, 1}, {0xF6000008ULL, 1},
    {0xF6000009ULL, 1}, {0xF600000AULL, 1}, {0xF600000BULL, 1},
    {0xF600000CULL, 1}, {0xF600000DULL, 1}, {0xF600000EULL, 1},
    {0xF600000FULL, 1}, {0xF6000010ULL, 1},
    /* A. Lens window: the four words. */
    {0xF6000000ULL, 4}, {0xF6000004ULL, 4}, {0xF6000008ULL, 4},
    {0xF600000CULL, 4},
    /* B. Status reads. */
    {0xF2404010ULL, 2}, {0xF2404110ULL, 2}, {0xF2404210ULL, 2},
    {0xF2900030ULL, 4},
    {0xF29320C0ULL, 4},
    {0xF2401000ULL, 2}, {0xF2401010ULL, 2}, {0xF2401014ULL, 2},
    {0xF2401020ULL, 2},
    /* C. eMMC0 vendor registers. */
    {0xF0304100ULL, 4}, {0xF0304108ULL, 4}, {0xF030410CULL, 4},
    {0xF0304124ULL, 4}, {0xF0304158ULL, 4}, {0xF0304204ULL, 4},
    {0xF0304208ULL, 4}, {0xF0304244ULL, 4}, {0xF03044FCULL, 4},
    /* D. AudioIp and SIRCS. */
    {0xF3428000ULL, 4}, {0xF2400000ULL, 4},
};
#define NAPPROVED (sizeof(APPROVED) / sizeof(APPROVED[0]))

/* Optional lens bytes +0x11..+0xFF, width 1 only, and only with --lens-extended. */
#define LENS_EXT_FIRST 0xF6000011ULL
#define LENS_EXT_LAST 0xF60000FFULL

static sigjmp_buf g_jmp;
static volatile sig_atomic_t g_load_active = 0;

static void fault_handler(int sig)
{
    /*
     * Only a fault raised by the volatile load inside read_word may jump back.
     * A fault at any other time restores the default action and lets the
     * process die instead of jumping into a stale frame.
     */
    if (g_load_active) {
        siglongjmp(g_jmp, 1);
    }
    signal(sig, SIG_DFL);
    raise(sig);
}

static void usage(FILE *f)
{
    fputs("usage: ro_words --go <page> [--go <page> ...] [--samples N] "
          "[--interval-ms M] [--state TEXT] [--lens-extended] "
#ifdef RO_HOST_TEST
          "[--mem <file>] "
#endif
          "<addr>:<width> [<addr>:<width> ...]\n", f);
}

static int parse_hex(const char *s, uint64_t *out)
{
    char *end = NULL;
    unsigned long long v;

    if (s == NULL || *s == '\0')
        return -1;
    if (!isxdigit((unsigned char)s[0]))
        return -1;
    errno = 0;
    v = strtoull(s, &end, 16);
    if (errno != 0 || end == s || *end != '\0')
        return -1;
    *out = (uint64_t)v;
    return 0;
}

static int parse_dec(const char *s, long *out)
{
    char *end = NULL;
    long v;
    const char *p;

    if (s == NULL || *s == '\0')
        return -1;
    for (p = s; *p != '\0'; p++) {
        if (*p < '0' || *p > '9')
            return -1;
    }
    errno = 0;
    v = strtol(s, &end, 10);
    if (errno != 0 || end == s || *end != '\0')
        return -1;
    *out = v;
    return 0;
}

static int is_allowed_page(uint64_t page)
{
    size_t i;

    for (i = 0; i < NALLOWED; i++) {
        if (ALLOWED_PAGES[i] == page)
            return 1;
    }
    return 0;
}

static int in_go(const uint64_t *go, size_t ngo, uint64_t page)
{
    size_t i;

    for (i = 0; i < ngo; i++) {
        if (go[i] == page)
            return 1;
    }
    return 0;
}

static int is_approved(uint64_t addr, int width, int lens_extended)
{
    size_t i;

    for (i = 0; i < NAPPROVED; i++) {
        if (APPROVED[i].addr == addr && APPROVED[i].width == width)
            return 1;
    }
    if (lens_extended && width == 1 &&
        addr >= LENS_EXT_FIRST && addr <= LENS_EXT_LAST)
        return 1;
    return 0;
}

static int push_u64(uint64_t **arr, size_t *n, uint64_t v)
{
    uint64_t *p = realloc(*arr, (*n + 1) * sizeof(**arr));

    if (p == NULL)
        return -1;
    p[*n] = v;
    *arr = p;
    (*n)++;
    return 0;
}

static int push_entry(Entry **arr, size_t *n, Entry e)
{
    Entry *p = realloc(*arr, (*n + 1) * sizeof(**arr));

    if (p == NULL)
        return -1;
    p[*n] = e;
    *arr = p;
    (*n)++;
    return 0;
}

static int parse_entry(const char *s, Entry *e)
{
    const char *colon = strrchr(s, ':');
    size_t alen;
    char tmp[32];
    uint64_t addr;
    int width;

    if (colon == NULL || colon == s)
        return -1;
    alen = (size_t)(colon - s);
    if (alen >= sizeof(tmp))
        return -1;
    memcpy(tmp, s, alen);
    tmp[alen] = '\0';
    if (parse_hex(tmp, &addr) != 0)
        return -1;

    if (strcmp(colon + 1, "1") == 0)
        width = 1;
    else if (strcmp(colon + 1, "2") == 0)
        width = 2;
    else if (strcmp(colon + 1, "4") == 0)
        width = 4;
    else
        return -1;

    if (addr > 0xFFFFFFFFULL)
        return -1;
    if (addr % (uint64_t)width != 0)
        return -1;
    if ((addr & ((uint64_t)PAGE_SIZE - 1)) + (uint64_t)width > PAGE_SIZE)
        return -1;

    e->addr = addr;
    e->width = width;
    return 0;
}

static double read_uptime(void)
{
    FILE *f;
    double v = 0.0;

    f = fopen("/proc/uptime", "r");
    if (f == NULL)
        return 0.0;
    if (fscanf(f, "%lf", &v) != 1)
        v = 0.0;
    fclose(f);
    return v;
}

static void json_escape(const char *s, FILE *out)
{
    const unsigned char *p = (const unsigned char *)s;

    for (; *p != '\0'; p++) {
        switch (*p) {
        case '"':
            fputs("\\\"", out);
            break;
        case '\\':
            fputs("\\\\", out);
            break;
        case '\b':
            fputs("\\b", out);
            break;
        case '\f':
            fputs("\\f", out);
            break;
        case '\n':
            fputs("\\n", out);
            break;
        case '\r':
            fputs("\\r", out);
            break;
        case '\t':
            fputs("\\t", out);
            break;
        default:
            if (*p < 0x20)
                fprintf(out, "\\u%04x", (unsigned int)*p);
            else
                fputc((int)*p, out);
            break;
        }
    }
}

/*
 * Map exactly one page, perform exactly one volatile load of the requested
 * width, then unmap.  Returns 0 on success, 1 on caught SIGBUS/SIGSEGV, 2 on
 * mmap failure.
 */
static int read_word(int fd, uint64_t addr, int width, uint64_t *out)
{
    uint64_t page = addr & ~((uint64_t)PAGE_SIZE - 1);
    size_t off = (size_t)(addr - page);
    void *map;
    int fault = 0;

    map = mmap(NULL, PAGE_SIZE, PROT_READ, MAP_SHARED, fd, (off_t)page);
    if (map == MAP_FAILED)
        return 2;

    if (sigsetjmp(g_jmp, 1) == 0) {
        volatile unsigned char *p = (volatile unsigned char *)map + off;

        g_load_active = 1;
        if (width == 1)
            *out = (uint64_t)(*(volatile uint8_t *)p);
        else if (width == 2)
            *out = (uint64_t)(*(volatile uint16_t *)p);
        else
            *out = (uint64_t)(*(volatile uint32_t *)p);
        g_load_active = 0;
    } else {
        g_load_active = 0;
        fault = 1;
    }

    munmap(map, PAGE_SIZE);
    return fault ? 1 : 0;
}

static void print_value(uint64_t addr, int width, uint64_t value, int sample,
                        double uptime, const char *state)
{
    printf("{\"pa\":\"0x%08" PRIX64 "\",\"width\":%d,", addr, width);
    printf("\"value\":\"0x%0*" PRIX64 "\",", width * 2, value);
    printf("\"sample\":%d,\"uptime_s\":%.2f,\"state\":\"", sample, uptime);
    json_escape(state, stdout);
    fputs("\"}\n", stdout);
}

static void print_error(uint64_t addr, int width, const char *what, int sample,
                        double uptime, const char *state)
{
    printf("{\"pa\":\"0x%08" PRIX64 "\",\"width\":%d,", addr, width);
    printf("\"error\":\"%s\",", what);
    printf("\"sample\":%d,\"uptime_s\":%.2f,\"state\":\"", sample, uptime);
    json_escape(state, stdout);
    fputs("\"}\n", stdout);
}

int main(int argc, char **argv)
{
    int samples = 1;
    long interval_ms = 0;
    int lens_extended = 0;
    const char *state = "";
    const char *mempath = "/dev/mem";
    uint64_t *go = NULL;
    size_t ngo = 0;
    Entry *entries = NULL;
    size_t nent = 0;
    int fd;
    int any_bus = 0;
    int any_err = 0;
    int sample;
    size_t i;
    struct sigaction sa;

    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);

#ifdef RO_HOST_TEST
    fputs("HOST TEST BUILD\n", stderr);
#endif

    for (i = 1; i < (size_t)argc; i++) {
        const char *arg = argv[i];

        if (strcmp(arg, "--go") == 0) {
            uint64_t page;

            if (i + 1 >= (size_t)argc) {
                fputs("--go needs a page\n", stderr);
                goto invalid;
            }
            i++;
            if (parse_hex(argv[i], &page) != 0 ||
                !is_allowed_page(page)) {
                fprintf(stderr, "invalid --go page: %s\n", argv[i]);
                goto invalid;
            }
            if (push_u64(&go, &ngo, page) != 0) {
                fputs("out of memory\n", stderr);
                return 1;
            }
        } else if (strcmp(arg, "--samples") == 0) {
            long v;

            if (i + 1 >= (size_t)argc) {
                fputs("--samples needs a value\n", stderr);
                goto invalid;
            }
            i++;
            if (parse_dec(argv[i], &v) != 0 || v < 1 || v > 1000) {
                fprintf(stderr, "invalid --samples: %s\n", argv[i]);
                goto invalid;
            }
            samples = (int)v;
        } else if (strcmp(arg, "--interval-ms") == 0) {
            long v;

            if (i + 1 >= (size_t)argc) {
                fputs("--interval-ms needs a value\n", stderr);
                goto invalid;
            }
            i++;
            if (parse_dec(argv[i], &v) != 0 || v < 0 || v > 86400000L) {
                fprintf(stderr, "invalid --interval-ms: %s\n", argv[i]);
                goto invalid;
            }
            interval_ms = v;
        } else if (strcmp(arg, "--state") == 0) {
            if (i + 1 >= (size_t)argc) {
                fputs("--state needs a value\n", stderr);
                goto invalid;
            }
            i++;
            state = argv[i];
        } else if (strcmp(arg, "--lens-extended") == 0) {
            lens_extended = 1;
        } else if (strcmp(arg, "--mem") == 0) {
#ifdef RO_HOST_TEST
            if (i + 1 >= (size_t)argc) {
                fputs("--mem needs a path\n", stderr);
                goto invalid;
            }
            i++;
            mempath = argv[i];
#else
            fprintf(stderr, "unknown option: %s\n", arg);
            goto invalid;
#endif
        } else if (arg[0] == '-' && arg[1] != '\0') {
            fprintf(stderr, "unknown option: %s\n", arg);
            goto invalid;
        } else {
            Entry e;

            if (parse_entry(arg, &e) != 0) {
                fprintf(stderr, "invalid address spec: %s\n", arg);
                goto invalid;
            }
            if (push_entry(&entries, &nent, e) != 0) {
                fputs("out of memory\n", stderr);
                return 1;
            }
        }
    }

    if (nent == 0) {
        fputs("no addresses given\n", stderr);
        goto invalid;
    }
    if (nent > 64) {
        fprintf(stderr, "too many addresses: %zu > 64\n", nent);
        goto invalid;
    }
    for (i = 0; i < nent; i++) {
        uint64_t page = entries[i].addr & ~((uint64_t)PAGE_SIZE - 1);

        if (!is_approved(entries[i].addr, entries[i].width, lens_extended)) {
            fprintf(stderr,
                    "address 0x%08" PRIX64 ":%d is not in the approved list\n",
                    entries[i].addr, entries[i].width);
            goto invalid;
        }
        if (!is_allowed_page(page)) {
            fprintf(stderr, "page 0x%08" PRIX64 " is not in the allowlist\n",
                    page);
            goto invalid;
        }
        if (!in_go(go, ngo, page)) {
            fprintf(stderr,
                    "page 0x%08" PRIX64 " was not authorised with --go\n",
                    page);
            goto invalid;
        }
    }

    fd = open(mempath, O_RDONLY | O_SYNC);
    if (fd < 0) {
        perror("open");
        return 1;
    }

    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = fault_handler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGSEGV, &sa, NULL);

    for (sample = 0; sample < samples; sample++) {
        if (sample > 0 && interval_ms > 0) {
            struct timespec ts;

            ts.tv_sec = (time_t)(interval_ms / 1000);
            ts.tv_nsec = (long)(interval_ms % 1000) * 1000000L;
            while (nanosleep(&ts, &ts) == -1 && errno == EINTR)
                ;
        }
        for (i = 0; i < nent; i++) {
            uint64_t addr = entries[i].addr;
            int width = entries[i].width;
            uint64_t value = 0;
            double uptime;
            int r;

            fprintf(stderr, "attempting 0x%08" PRIX64 "\n", addr);
            r = read_word(fd, addr, width, &value);
            uptime = read_uptime();
            if (r == 0) {
                print_value(addr, width, value, sample, uptime, state);
            } else if (r == 1) {
                any_bus = 1;
                print_error(addr, width, "bus error", sample, uptime, state);
            } else {
                any_err = 1;
                print_error(addr, width, "mmap failed", sample, uptime, state);
            }
        }
    }

    close(fd);
    if (any_bus)
        return 3;
    if (any_err)
        return 1;
    return 0;

invalid:
    usage(stderr);
    return 2;
}
