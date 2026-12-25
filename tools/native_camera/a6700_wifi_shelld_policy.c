/* Pure policy and crypto helpers of the ILCE-6700 Wi-Fi diagnostic daemon (see the header).
 *
 * The exec grammar mirrors validate_exec_command in tools/research/a6700_jiritsu_dump.py, minus
 * the `dd ... | sha1sum` form and minus every /dev path (stricter, never looser). The host test
 * tests/test_a6700_wifi_shell.py compiles this file with -DWSHD_HOST_TEST and compares its verdicts
 * with the Python validator on a fixed vector list.
 */
#include "a6700_wifi_shelld_policy.h"

/* ---------- small string helpers (no libc) ---------- */

u64 wshd_strlen(const char *s)
{
    u64 n = 0;
    while (s[n])
        n++;
    return n;
}

int wshd_streq(const char *a, const char *b)
{
    while (*a && *a == *b) {
        a++;
        b++;
    }
    return *a == *b;
}

int wshd_startswith(const char *s, const char *prefix)
{
    while (*prefix) {
        if (*s++ != *prefix++)
            return 0;
    }
    return 1;
}

int wshd_contains(const char *s, const char *needle)
{
    u64 n = wshd_strlen(needle);
    if (n == 0)
        return 1;
    for (; *s; s++) {
        u64 i = 0;
        while (i < n && s[i] == needle[i])
            i++;
        if (i == n)
            return 1;
    }
    return 0;
}

static int is_digit(char c) { return c >= '0' && c <= '9'; }
static int is_alnum(char c)
{
    return is_digit(c) || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

void wshd_hex(const u8 *in, u64 n, char *out)
{
    static const char digits[] = "0123456789abcdef";
    for (u64 i = 0; i < n; i++) {
        out[2 * i] = digits[in[i] >> 4];
        out[2 * i + 1] = digits[in[i] & 15];
    }
    out[2 * n] = 0;
}

static int hexval(char c)
{
    if (c >= '0' && c <= '9')
        return c - '0';
    if (c >= 'a' && c <= 'f')
        return c - 'a' + 10;
    if (c >= 'A' && c <= 'F')
        return c - 'A' + 10;
    return -1;
}

int wshd_unhex(const char *in, u8 *out, u64 n)
{
    for (u64 i = 0; i < n; i++) {
        int hi = hexval(in[2 * i]), lo = hi < 0 ? -1 : hexval(in[2 * i + 1]);
        if (hi < 0 || lo < 0)
            return -1;
        out[i] = (u8)(hi << 4 | lo);
    }
    return in[2 * n] == 0 ? 0 : -1;
}

int wshd_ct_equal(const u8 *a, const u8 *b, u64 n)
{
    u8 diff = 0;
    for (u64 i = 0; i < n; i++)
        diff |= (u8)(a[i] ^ b[i]);
    return diff == 0;
}

int wshd_parse_uint(const char *s, u64 *out)
{
    u64 v = 0, n = 0;
    if (!is_digit(*s))
        return -1;
    while (is_digit(*s)) {
        if (++n > 10)
            return -1;
        v = v * 10 + (u64)(*s++ - '0');
    }
    if (*s)
        return -1;
    *out = v;
    return 0;
}

/* ---------- SHA-256 (FIPS 180-4) ---------- */

static const u32 K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static u32 ror(u32 x, int n) { return (x >> n) | (x << (32 - n)); }

static void sha256_block(wshd_sha256 *s, const u8 *p)
{
    u32 w[64], a, b, c, d, e, f, g, h;
    for (int i = 0; i < 16; i++)
        w[i] = (u32)p[4 * i] << 24 | (u32)p[4 * i + 1] << 16 | (u32)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        u32 s0 = ror(w[i - 15], 7) ^ ror(w[i - 15], 18) ^ (w[i - 15] >> 3);
        u32 s1 = ror(w[i - 2], 17) ^ ror(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = s->h[0]; b = s->h[1]; c = s->h[2]; d = s->h[3];
    e = s->h[4]; f = s->h[5]; g = s->h[6]; h = s->h[7];
    for (int i = 0; i < 64; i++) {
        u32 t1 = h + (ror(e, 6) ^ ror(e, 11) ^ ror(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        u32 t2 = (ror(a, 2) ^ ror(a, 13) ^ ror(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d;
    s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}

void wshd_sha256_init(wshd_sha256 *s)
{
    static const u32 iv[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                              0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    for (int i = 0; i < 8; i++)
        s->h[i] = iv[i];
    s->len = 0;
    s->used = 0;
}

void wshd_sha256_update(wshd_sha256 *s, const u8 *data, u64 n)
{
    s->len += n;
    while (n--) {
        s->buf[s->used++] = *data++;
        if (s->used == 64) {
            sha256_block(s, s->buf);
            s->used = 0;
        }
    }
}

void wshd_sha256_final(wshd_sha256 *s, u8 out[32])
{
    u64 bits = s->len * 8;
    u8 pad = 0x80;
    u8 zero = 0;
    wshd_sha256_update(s, &pad, 1);
    while (s->used != 56)
        wshd_sha256_update(s, &zero, 1);
    u8 lenbuf[8];
    for (int i = 0; i < 8; i++)
        lenbuf[i] = (u8)(bits >> (56 - 8 * i));
    wshd_sha256_update(s, lenbuf, 8);
    for (int i = 0; i < 8; i++) {
        out[4 * i] = (u8)(s->h[i] >> 24);
        out[4 * i + 1] = (u8)(s->h[i] >> 16);
        out[4 * i + 2] = (u8)(s->h[i] >> 8);
        out[4 * i + 3] = (u8)s->h[i];
    }
}

void wshd_hmac_sha256(const u8 *key, u64 key_len, const u8 *msg, u64 msg_len, u8 out[32])
{
    u8 k[64], pad[64], inner[32];
    wshd_sha256 s;
    for (int i = 0; i < 64; i++)
        k[i] = 0;
    if (key_len > 64) {
        wshd_sha256_init(&s);
        wshd_sha256_update(&s, key, key_len);
        wshd_sha256_final(&s, k);
    } else {
        for (u64 i = 0; i < key_len; i++)
            k[i] = key[i];
    }
    for (int i = 0; i < 64; i++)
        pad[i] = (u8)(k[i] ^ 0x36);
    wshd_sha256_init(&s);
    wshd_sha256_update(&s, pad, 64);
    wshd_sha256_update(&s, msg, msg_len);
    wshd_sha256_final(&s, inner);
    for (int i = 0; i < 64; i++)
        pad[i] = (u8)(k[i] ^ 0x5c);
    wshd_sha256_init(&s);
    wshd_sha256_update(&s, pad, 64);
    wshd_sha256_update(&s, inner, 32);
    wshd_sha256_final(&s, out);
}

/* ---------- exec allowlist ---------- */

/* Same word charset as _EXEC_PLAIN: [A-Za-z0-9_./:,+@=-] */
static int word_char(char c)
{
    return is_alnum(c) || c == '_' || c == '.' || c == '/' || c == ':' || c == ',' || c == '+' ||
           c == '@' || c == '=' || c == '-';
}

static int in_list(const char *s, const char *const *list)
{
    for (; *list; list++)
        if (wshd_streq(s, *list))
            return 1;
    return 0;
}

static const char *const PROC_FIXED[] = {
    "version", "cmdline", "uptime", "meminfo", "partitions", "mounts", "modules", "devices",
    "misc", "filesystems", "interrupts", "softirqs", "iomem", "ioports", "cpuinfo", "stat",
    "loadavg", "diskstats", "vmstat", "zoneinfo", "buddyinfo", "swaps", "locks", "kallsyms",
    "consoles", "execdomains", "udm/gpio", "udm/input", "bus/input/devices", 0};
static const char *const PROC_PID_LEAF[] = {
    "cmdline", "comm", "status", "stat", "statm", "maps", "limits", "wchan", "sched",
    "mountinfo", "mounts", 0};

/* Reads one run of digits; returns the pointer after it or 0 when there is none. */
static const char *digits(const char *p)
{
    if (!is_digit(*p))
        return 0;
    while (is_digit(*p))
        p++;
    return p;
}

static int proc_ok(const char *path)
{
    const char *rest = path + 6; /* after "/proc/" */
    if (in_list(rest, PROC_FIXED))
        return 1;
    if (wshd_startswith(rest, "sys/")) {
        const char *p = rest + 4;
        if (!*p)
            return 0;
        for (; *p; p++)
            if (!(is_alnum(*p) || *p == '_' || *p == '.' || *p == '/' || *p == '-'))
                return 0;
        return 1;
    }
    const char *p = wshd_startswith(rest, "self") ? rest + 4 : digits(rest);
    if (!p)
        return 0;
    if (wshd_startswith(p, "/task/")) {
        p = digits(p + 6);
        if (!p)
            return 0;
    }
    if (*p != '/')
        return 0;
    return in_list(p + 1, PROC_PID_LEAF);
}

static int prefix_dir(const char *path, const char *dir)
{
    u64 n = wshd_strlen(dir);
    return wshd_startswith(path, dir) && (path[n] == 0 || path[n] == '/');
}

static int sys_ok(const char *path)
{
    if (prefix_dir(path, "/sys/kernel/debug") || prefix_dir(path, "/sys/firmware") ||
        prefix_dir(path, "/sys/power"))
        return 0;
    const char *leaf = path;
    for (const char *p = path; *p; p++)
        if (*p == '/')
            leaf = p + 1;
    static const char *const banned[] = {"rom", "config", "eeprom", "nvmem", "mem", 0};
    if (in_list(leaf, banned))
        return 0;
    if (wshd_startswith(leaf, "resource")) {
        const char *p = leaf + 8;
        while (is_digit(*p))
            p++;
        if (*p == 0 || wshd_streq(p, "_wc"))
            return 0;
    }
    return 1;
}

static int path_shape_ok(const char *path)
{
    return path[0] == '/' && !wshd_contains(path, "//") && !wshd_contains(path, "/.") &&
           !wshd_contains(path, "nflasha23");
}

/* cat, sha1sum, md5sum: /proc allowlist or /sys minus the forbidden nodes; never /dev. */
static int read_path_ok(const char *path)
{
    if (!path_shape_ok(path))
        return 0;
    if (wshd_startswith(path, "/proc/"))
        return proc_ok(path);
    return wshd_startswith(path, "/sys/") && sys_ok(path);
}

struct applet {
    const char *name;
    const char *const *options;
    int takes_paths; /* 0: no operand allowed; 1: at least one path required */
};

static const char *const NO_OPTIONS[] = {0};
static const char *const LS_OPTIONS[] = {"-l", "-a", "-la", "-al", "-n", "-ln", "-d", "-ld", 0};
static const char *const UNAME_OPTIONS[] = {"-a", "-r", "-v", "-m", 0};
static const struct applet APPLETS[] = {
    {"cat", NO_OPTIONS, 1},     {"ls", LS_OPTIONS, 1},       {"sha1sum", NO_OPTIONS, 1},
    {"md5sum", NO_OPTIONS, 1},  {"dmesg", NO_OPTIONS, 0},    {"uname", UNAME_OPTIONS, 0},
    {"id", NO_OPTIONS, 0},      {0, 0, 0},
};

int wshd_validate_exec(const char *line, char *work, char *argv[WSHD_MAX_ARGS + 1])
{
    u64 n = wshd_strlen(line);
    if (n == 0 || n >= WSHD_MAX_LINE)
        return -1;
    for (u64 i = 0; i < n; i++) {
        char c = line[i];
        if (c == ' ') {
            if (i == 0 || i == n - 1 || line[i + 1] == ' ')
                return -1; /* empty word */
        } else if (!word_char(c)) {
            return -1;
        }
    }
    int argc = 0;
    for (u64 i = 0; i <= n; i++)
        work[i] = line[i];
    char *p = work;
    while (*p) {
        if (argc >= WSHD_MAX_ARGS)
            return -1;
        argv[argc++] = p;
        while (*p && *p != ' ')
            p++;
        if (*p == ' ')
            *p++ = 0;
    }
    argv[argc] = 0;
    if (argc < 2 || !wshd_streq(argv[0], "busybox"))
        return -1;
    const struct applet *a = APPLETS;
    while (a->name && !wshd_streq(a->name, argv[1]))
        a++;
    if (!a->name)
        return -1;
    int paths = 0;
    for (int i = 2; i < argc; i++) {
        if (argv[i][0] == '-') {
            if (!in_list(argv[i], a->options))
                return -1;
            continue;
        }
        paths++;
        if (!a->takes_paths)
            return -1;
        if (wshd_streq(a->name, "ls")) {
            if (!path_shape_ok(argv[i]))
                return -1;
        } else if (!read_path_ok(argv[i])) {
            return -1;
        }
    }
    if (a->takes_paths && paths == 0)
        return -1;
    return argc;
}

/* ---------- input modes and watch ---------- */

const char *const wshd_input_modes[5] = {"table", "get", "adc", "gpio", "front"};

int wshd_input_mode(const char *name, u64 len)
{
    for (int i = 0; i < 5; i++) {
        const char *m = wshd_input_modes[i];
        u64 ml = wshd_strlen(m), j = 0;
        if (ml != len)
            continue;
        while (j < len && name[j] == m[j])
            j++;
        if (j == len)
            return i;
    }
    return -1;
}

int wshd_parse_watch(const char *args, u64 *seconds, u64 *interval_ms, u32 *mode_mask)
{
    char buf[64];
    u64 n = wshd_strlen(args);
    if (n == 0 || n >= sizeof buf)
        return -1;
    for (u64 i = 0; i <= n; i++)
        buf[i] = args[i];
    char *fields[3];
    int count = 0;
    char *p = buf;
    while (*p) {
        if (count == 3)
            return -1;
        fields[count++] = p;
        while (*p && *p != ' ')
            p++;
        if (*p == ' ') {
            *p++ = 0;
            if (*p == ' ' || *p == 0)
                return -1;
        }
    }
    if (count != 3)
        return -1;
    if (wshd_parse_uint(fields[0], seconds) || wshd_parse_uint(fields[1], interval_ms))
        return -1;
    if (*seconds < 1 || *seconds > WSHD_WATCH_MAX_SECONDS)
        return -1;
    if (*interval_ms < WSHD_WATCH_MIN_INTERVAL_MS || *interval_ms > WSHD_WATCH_MAX_INTERVAL_MS)
        return -1;
    u32 mask = 0;
    const char *m = fields[2];
    while (1) {
        const char *e = m;
        while (*e && *e != ',')
            e++;
        int idx = wshd_input_mode(m, (u64)(e - m));
        if (idx < 0 || (mask & (1u << idx)))
            return -1;
        mask |= 1u << idx;
        if (!*e)
            break;
        m = e + 1;
    }
    *mode_mask = mask;
    return 0;
}

int wshd_dir_ok(const char *dir)
{
    static const char prefix[] = "/tmp_wbshd/a6700-wshd-";
    if (!wshd_startswith(dir, prefix))
        return 0;
    const char *p = dir + sizeof prefix - 1;
    for (int i = 0; i < 32; i++)
        if (!(is_digit(p[i]) || (p[i] >= 'a' && p[i] <= 'f')))
            return 0;
    return p[32] == 0;
}

#ifdef WSHD_HOST_TEST
/* Host test driver: one request per stdin line, one verdict per stdout line. */
#include <stdio.h>
#include <string.h>

int main(void)
{
    char line[4096], work[WSHD_MAX_LINE];
    char *argv[WSHD_MAX_ARGS + 1];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\n")] = 0;
        if (!strncmp(line, "exec ", 5)) {
            int argc = wshd_validate_exec(line + 5, work, argv);
            if (argc < 0) {
                puts("NO");
            } else {
                printf("OK %d", argc);
                for (int i = 0; i < argc; i++)
                    printf(" %s", argv[i]);
                putchar('\n');
            }
        } else if (!strncmp(line, "watch ", 6)) {
            u64 s, ms;
            u32 mask;
            if (wshd_parse_watch(line + 6, &s, &ms, &mask))
                puts("NO");
            else
                printf("OK %lu %lu %u\n", (unsigned long)s, (unsigned long)ms, mask);
        } else if (!strncmp(line, "dir ", 4)) {
            puts(wshd_dir_ok(line + 4) ? "OK" : "NO");
        } else if (!strncmp(line, "hmac ", 5)) {
            /* hmac <key text> <message hex> */
            char *key = line + 5, *sp = strchr(key, ' ');
            u8 msg[256], mac[32];
            char hex[65];
            if (!sp) {
                puts("NO");
                continue;
            }
            *sp = 0;
            u64 mlen = strlen(sp + 1) / 2;
            if (mlen > sizeof msg || wshd_unhex(sp + 1, msg, mlen)) {
                puts("NO");
                continue;
            }
            wshd_hmac_sha256((const u8 *)key, strlen(key), msg, mlen, mac);
            wshd_hex(mac, 32, hex);
            puts(hex);
        } else {
            puts("NO");
        }
        fflush(stdout);
    }
    return 0;
}
#endif
