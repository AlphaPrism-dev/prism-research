/* ILCE-6700 (CXD90057, AArch64 Linux 4.9) RAM-only Wi-Fi diagnostic daemon.
 *
 * Freestanding static ELF: no libc, raw AArch64 system calls only. Started once per power cycle by
 * the Jiritsu launcher (python -m tools.camera_wifi_debugger a6700 start), never installed.
 *
 *   a6700_wifi_shelld --dir /tmp_wbshd/a6700-wshd-<32 hex> --port N [--iface wlan0] [--idle S]
 *                   [--lifetime S]
 *
 * Boundaries (enforced here, not only by the host):
 *  - Files: only inside --dir (the tmpfs directory the launcher created): reads `key` once and
 *    unlinks it, writes `status` and a log of at most 64 KiB, removes its own files on exit.
 *    The only other write is the print-mode word of /proc/udm/input; `table` is restored after
 *    every sample and on every exit path the daemon controls.
 *  - Never opens anything under /dev (no /dev/mem, no nflasha*).
 *  - Listens on the IPv4 address of --iface only, one client at a time.
 *  - Authentication: HMAC-SHA256(token, 32-byte getrandom nonce); the token never crosses the
 *    network. Three failed attempts in one daemon lifetime make it exit.
 *  - Commands: `exec` through `busybox sh -c` (owner decision 2026-12-13: temporary open root
 *    shell, no camera-side allowlist; the host client keeps the deny guard), 60 s, 1 MiB;
 *    `input`, `watch` (<= 300 s, >= 200 ms, <= 4 MiB), `uptime`, `status`, `quit`, `shutdown`.
 *  - Exits after --idle seconds (default 900; 60..86400) without an authenticated command, and at
 *    the --lifetime deadline (default 7200 s; 300..86400) measured from startup. `--idle 0` and
 *    `--lifetime 0` mean no limit (the launcher passes 0 for both: a camera restart ends the shell).
 *  - Keeps fds 0..2 occupied by the --dir directory after the detach, so no later socket, pipe or
 *    file lands on a standard descriptor; the listen socket is always >= 3.
 *
 * Wire format: server greets `A6700-WSHD 1 CHALLENGE <64 hex>`; the client answers
 * `AUTH <64 hex>`; then one command line per request. Every reply is a sequence of
 * `D <len>\n<len bytes>` frames followed by `E <rc> <word>\n`.
 */
#include "a6700_wifi_shelld_policy.h"

typedef long i64;

/* ---------- system calls (AArch64 Linux generic numbers) ---------- */

#define NR_ioctl 29
#define NR_dup3 24
#define NR_fcntl 25
#define NR_unlinkat 35
#define NR_renameat 38
#define NR_chdir 49
#define NR_openat 56
#define NR_close 57
#define NR_pipe2 59
#define NR_read 63
#define NR_write 64
#define NR_ppoll 73
#define NR_exit 93
#define NR_exit_group 94
#define NR_nanosleep 101
#define NR_clock_gettime 113
#define NR_kill 129
#define NR_rt_sigaction 134
#define NR_setsid 157
#define NR_getpid 172
#define NR_socket 198
#define NR_bind 200
#define NR_listen 201
#define NR_sendto 206
#define NR_setsockopt 208
#define NR_clone 220
#define NR_execve 221
#define NR_accept4 242
#define NR_wait4 260
#define NR_getrandom 278

static inline i64 sc6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    register i64 x8 __asm__("x8") = n;
    register i64 x0 __asm__("x0") = a;
    register i64 x1 __asm__("x1") = b;
    register i64 x2 __asm__("x2") = c;
    register i64 x3 __asm__("x3") = d;
    register i64 x4 __asm__("x4") = e;
    register i64 x5 __asm__("x5") = f;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory", "cc");
    return x0;
}
#define SC0(n) sc6(n, 0, 0, 0, 0, 0, 0)
#define SC1(n, a) sc6(n, (i64)(a), 0, 0, 0, 0, 0)
#define SC2(n, a, b) sc6(n, (i64)(a), (i64)(b), 0, 0, 0, 0)
#define SC3(n, a, b, c) sc6(n, (i64)(a), (i64)(b), (i64)(c), 0, 0, 0)
#define SC4(n, a, b, c, d) sc6(n, (i64)(a), (i64)(b), (i64)(c), (i64)(d), 0, 0)
#define SC5(n, a, b, c, d, e) sc6(n, (i64)(a), (i64)(b), (i64)(c), (i64)(d), (i64)(e), 0)
#define SC6(n, a, b, c, d, e, f) sc6(n, (i64)(a), (i64)(b), (i64)(c), (i64)(d), (i64)(e), (i64)(f))

#define AT_FDCWD (-100)
#define O_RDONLY 0
#define O_WRONLY 1
#define O_CREAT 0100
#define O_TRUNC 01000
#define O_APPEND 02000
#define O_NOFOLLOW 0100000 /* arm64 value */
#define O_DIRECTORY 040000 /* arm64 value */
#define O_CLOEXEC 02000000
#define F_DUPFD_CLOEXEC 1030
#define AF_INET 2
#define SOCK_STREAM 1
#define SOCK_DGRAM 2
#define SOCK_CLOEXEC 02000000
#define SOL_SOCKET 1
#define SO_REUSEADDR 2
#define MSG_NOSIGNAL 0x4000
#define SIOCGIFADDR 0x8915
#define POLLIN 1
#define POLLERR 8
#define POLLNVAL 0x20
#define SIGKILL 9
#define SIGPIPE 13
#define SIGCHLD 17
#define WNOHANG 1
#define CLOCK_MONOTONIC 1
#define ETIMEDOUT 110
#define EINTR 4

struct timespec_k {
    i64 sec;
    i64 nsec;
};
struct pollfd_k {
    int fd;
    short events;
    short revents;
};
struct sockaddr_in_k {
    unsigned short family;
    unsigned short port; /* network order */
    u32 addr;            /* network order */
    u8 zero[8];
};
struct ifreq_k {
    char name[16];
    struct sockaddr_in_k addr;
    u8 pad[8];
};
struct sigaction_k {
    void *handler;
    u64 flags;
    void *restorer;
    u64 mask;
};

/* The compiler may emit calls to these even with -ffreestanding. */
void *memset(void *d, int c, u64 n)
{
    u8 *p = d;
    while (n--)
        *p++ = (u8)c;
    return d;
}
void *memcpy(void *d, const void *s, u64 n)
{
    u8 *p = d;
    const u8 *q = s;
    while (n--)
        *p++ = *q++;
    return d;
}
void *memmove(void *d, const void *s, u64 n)
{
    u8 *p = d;
    const u8 *q = s;
    if (p < q) {
        while (n--)
            *p++ = *q++;
    } else {
        while (n--)
            p[n] = q[n];
    }
    return d;
}
int memcmp(const void *a, const void *b, u64 n)
{
    const u8 *p = a, *q = b;
    for (u64 i = 0; i < n; i++)
        if (p[i] != q[i])
            return p[i] - q[i];
    return 0;
}

/* ---------- state ---------- */

#define LOG_CAP (64 * 1024)
#define EXEC_TIMEOUT_MS 60000
#define EXEC_OUTPUT_CAP (1024 * 1024)
#define PROC_TIMEOUT_MS 2000
#define WATCH_OUTPUT_CAP (4 * 1024 * 1024)
#define AUTH_TIMEOUT_MS 10000
#define MAX_AUTH_FAILURES 3
#define VERSION "1"
#define NOLIMIT_MS ((i64)1 << 40)

static const char *g_dir;
static u8 g_key[128];
static u64 g_key_len;
static i64 g_idle_ms = 900 * 1000; /* 0: no idle limit */
static i64 g_lifetime_ms, g_start_ms; /* g_lifetime_ms 0: no lifetime limit */
static i64 g_last_activity;
static u32 g_addr; /* network order */
static unsigned g_port;
static int g_input_dirty;    /* print mode may not be `table` */
static int g_input_disabled; /* a proc read timed out: no further mode writes */
static u64 g_log_bytes;
static int g_auth_failures;
static char g_io[64 * 1024];

static i64 now_ms(void)
{
    struct timespec_k ts;
    SC2(NR_clock_gettime, CLOCK_MONOTONIC, &ts);
    return ts.sec * 1000 + ts.nsec / 1000000;
}

/* Milliseconds left before the idle limit / the lifetime limit; NOLIMIT_MS when that limit is 0. */
static i64 idle_left_ms(void)
{
    return g_idle_ms ? g_idle_ms - (now_ms() - g_last_activity) : NOLIMIT_MS;
}

static i64 life_left_ms(void)
{
    return g_lifetime_ms ? g_lifetime_ms - (now_ms() - g_start_ms) : NOLIMIT_MS;
}

/* Opens the --dir directory until the lowest free descriptor is >= 3 (fds 0..2 stay occupied). */
static void fill_std_fds(void)
{
    for (int i = 0; i < 4; i++) {
        int fd = (int)SC4(NR_openat, AT_FDCWD, ".", O_RDONLY | O_DIRECTORY, 0);
        if (fd < 0)
            return;
        if (fd >= 3) {
            SC1(NR_close, fd);
            return;
        }
    }
}

static void sleep_ms(i64 ms)
{
    struct timespec_k ts = {ms / 1000, (ms % 1000) * 1000000};
    while (SC2(NR_nanosleep, &ts, &ts) == -EINTR) {
    }
}

static i64 write_all(int fd, const void *buf, u64 n)
{
    const u8 *p = buf;
    while (n) {
        i64 r = SC6(NR_sendto, fd, p, n, MSG_NOSIGNAL, 0, 0);
        if (r == -88) /* ENOTSOCK: a plain file */
            r = SC3(NR_write, fd, p, n);
        if (r == -EINTR)
            continue;
        if (r <= 0)
            return -1;
        p += r;
        n -= (u64)r;
    }
    return 0;
}

static u64 fmt_u(char *out, u64 v)
{
    char tmp[24];
    u64 n = 0, i = 0;
    do {
        tmp[n++] = (char)('0' + v % 10);
        v /= 10;
    } while (v);
    while (n)
        out[i++] = tmp[--n];
    out[i] = 0;
    return i;
}

/* Appends up to the cap; `s` must not hold the token. */
static void log_line(const char *a, const char *b)
{
    if (g_log_bytes >= LOG_CAP)
        return;
    int fd = (int)SC4(NR_openat, AT_FDCWD, "log", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return;
    char head[32];
    u64 n = fmt_u(head, (u64)now_ms());
    head[n++] = ' ';
    u64 la = wshd_strlen(a), lb = b ? wshd_strlen(b) : 0;
    if (lb > 256)
        lb = 256;
    write_all(fd, head, n);
    write_all(fd, a, la);
    if (b) {
        write_all(fd, " ", 1);
        write_all(fd, b, lb);
    }
    write_all(fd, "\n", 1);
    g_log_bytes += n + la + lb + 2;
    SC1(NR_close, fd);
}

static void write_status(const char *text)
{
    int fd = (int)SC4(NR_openat, AT_FDCWD, "status.tmp", O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return;
    write_all(fd, text, wshd_strlen(text));
    SC1(NR_close, fd);
    SC4(NR_renameat, AT_FDCWD, "status.tmp", AT_FDCWD, "status");
}

static u64 read_small(const char *path, char *buf, u64 cap)
{
    int fd = (int)SC4(NR_openat, AT_FDCWD, path, O_RDONLY | O_CLOEXEC, 0);
    u64 n = 0;
    if (fd < 0)
        return 0;
    while (n + 1 < cap) {
        i64 r = SC3(NR_read, fd, buf + n, cap - 1 - n);
        if (r == -EINTR)
            continue;
        if (r <= 0)
            break;
        n += (u64)r;
    }
    buf[n] = 0;
    SC1(NR_close, fd);
    return n;
}

/* "12345.67" from /proc/uptime (first field). */
static void uptime_text(char out[32])
{
    char buf[64];
    u64 n = read_small("/proc/uptime", buf, sizeof buf), i = 0;
    while (i < n && i < 31 && buf[i] != ' ' && buf[i] != '\n') {
        out[i] = buf[i];
        i++;
    }
    out[i] = 0;
}

/* ---------- framing ---------- */

static int send_data(int fd, const void *buf, u64 n)
{
    char head[32] = "D ";
    u64 h = 2 + fmt_u(head + 2, n);
    head[h++] = '\n';
    if (write_all(fd, head, h))
        return -1;
    return n ? (int)write_all(fd, buf, n) : 0;
}

static int send_end(int fd, i64 rc, const char *word)
{
    char line[96] = "E ";
    u64 n = 2;
    if (rc < 0) {
        line[n++] = '-';
        rc = -rc;
    }
    n += fmt_u(line + n, (u64)rc);
    line[n++] = ' ';
    for (u64 i = 0; word[i] && n < sizeof line - 2; i++)
        line[n++] = word[i];
    line[n++] = '\n';
    return (int)write_all(fd, line, n);
}

/* ---------- child processes with a deadline ---------- */

static void reap(void)
{
    int st;
    while (SC4(NR_wait4, -1, &st, WNOHANG, 0) > 0) {
    }
}

/* Runs the child body in a fork with stdout/stderr on a pipe; streams up to `cap` bytes into
 * `sink` (or buffers into g_io when sink < 0). Returns bytes, or -ETIMEDOUT / -2 (cap) / -1. */
static i64 run_child(const char *exec_path, char *const argv[], const char *read_path, int sink,
                     u64 cap, i64 timeout_ms, int *exit_status)
{
    int fds[2];
    if (SC2(NR_pipe2, fds, O_CLOEXEC) < 0)
        return -1;
    i64 pid = SC5(NR_clone, SIGCHLD, 0, 0, 0, 0);
    if (pid < 0) {
        SC1(NR_close, fds[0]);
        SC1(NR_close, fds[1]);
        return -1;
    }
    if (pid == 0) {
        int wfd = fds[1];
        if (wfd <= 2) { /* dup3 onto itself would fail with EINVAL */
            wfd = (int)SC3(NR_fcntl, wfd, F_DUPFD_CLOEXEC, 3);
            if (wfd < 3)
                SC1(NR_exit_group, 126);
        }
        int in0 = (int)SC4(NR_openat, AT_FDCWD, ".", O_RDONLY | O_DIRECTORY, 0);
        if (in0 > 0) { /* defined stdin: the --dir directory */
            SC3(NR_dup3, in0, 0, 0);
            SC1(NR_close, in0);
        }
        if (SC3(NR_dup3, wfd, 1, 0) != 1 || SC3(NR_dup3, wfd, 2, 0) != 2)
            SC1(NR_exit_group, 126);
        if (exec_path) {
            static char *const envp[] = {"PATH=/sbin:/bin:/usr/sbin:/usr/bin", 0};
            SC3(NR_execve, exec_path, argv, envp);
            SC1(NR_exit_group, 127);
        }
        int in = (int)SC4(NR_openat, AT_FDCWD, read_path, O_RDONLY | O_CLOEXEC, 0);
        if (in < 0)
            SC1(NR_exit_group, 2);
        char buf[4096];
        for (;;) {
            i64 r = SC3(NR_read, in, buf, sizeof buf);
            if (r == -EINTR)
                continue;
            if (r <= 0)
                break;
            if (write_all(1, buf, (u64)r))
                break;
        }
        SC1(NR_exit_group, 0);
    }
    SC1(NR_close, fds[1]);
    i64 total = 0, result = 0;
    i64 deadline = now_ms() + timeout_ms;
    for (;;) {
        i64 left = deadline - now_ms();
        if (left <= 0) {
            result = -ETIMEDOUT;
            break;
        }
        struct pollfd_k p = {fds[0], POLLIN, 0};
        struct timespec_k ts = {left / 1000, (left % 1000) * 1000000};
        i64 r = SC5(NR_ppoll, &p, 1, &ts, 0, 8);
        if (r == -EINTR)
            continue;
        if (r <= 0)
            continue; /* timeout is handled at the top */
        char *buf = sink < 0 ? g_io + total : g_io;
        u64 room = sink < 0 ? sizeof g_io - 1 - (u64)total : sizeof g_io;
        if (room == 0) {
            result = -2;
            break;
        }
        r = SC3(NR_read, fds[0], buf, room);
        if (r == -EINTR)
            continue;
        if (r <= 0)
            break; /* EOF */
        if ((u64)(total + r) > cap) {
            result = -2;
            break;
        }
        if (sink >= 0 && send_data(sink, buf, (u64)r)) {
            result = -1;
            break;
        }
        total += r;
    }
    SC1(NR_close, fds[0]);
    if (result < 0)
        SC2(NR_kill, pid, SIGKILL);
    int st = 0;
    i64 w = SC4(NR_wait4, pid, &st, result < 0 ? WNOHANG : 0, 0);
    *exit_status = w == pid ? ((st & 0x7f) ? 128 + (st & 0x7f) : (st >> 8) & 0xff) : -1;
    reap();
    if (sink < 0 && total >= 0)
        g_io[total] = 0;
    return result < 0 ? result : total;
}

/* ---------- /proc/udm/input ---------- */

static int input_write_mode(int idx)
{
    char buf[16];
    const char *m = wshd_input_modes[idx];
    u64 n = wshd_strlen(m);
    memcpy(buf, m, n);
    buf[n++] = '\n';
    int fd = (int)SC4(NR_openat, AT_FDCWD, "/proc/udm/input", O_WRONLY | O_CLOEXEC, 0);
    if (fd < 0)
        return -1;
    i64 r = SC3(NR_write, fd, buf, n);
    SC1(NR_close, fd);
    if (r != (i64)n)
        return -1;
    g_input_dirty = idx != 0;
    return 0;
}

static void input_restore(void)
{
    if (g_input_dirty)
        input_write_mode(0);
}

/* Selects the mode, reads once into g_io through a child with a deadline. */
static i64 input_sample(int idx)
{
    int st;
    if (g_input_disabled)
        return -1;
    if (input_write_mode(idx))
        return -1;
    i64 n = run_child(0, 0, "/proc/udm/input", -1, sizeof g_io - 1, PROC_TIMEOUT_MS, &st);
    if (n == -ETIMEDOUT) {
        g_input_disabled = 1;
        log_line("input read timed out; input commands disabled", wshd_input_modes[idx]);
    }
    return n;
}

/* ---------- commands ---------- */

static void cmd_status(int fd)
{
    char out[512], up[32], num[24];
    u64 n = 0;
#define PUT(s)                                                   \
    do {                                                         \
        const char *s_ = (s);                                    \
        u64 l_ = wshd_strlen(s_);                                \
        if (n + l_ < sizeof out) {                               \
            memcpy(out + n, s_, l_);                             \
            n += l_;                                             \
        }                                                        \
    } while (0)
    uptime_text(up);
    PUT("version=" VERSION "\npid=");
    fmt_u(num, (u64)SC0(NR_getpid));
    PUT(num);
    PUT("\nuptime=");
    PUT(up);
    PUT("\nport=");
    fmt_u(num, g_port);
    PUT(num);
    PUT("\naddr=");
    for (int i = 0; i < 4; i++) {
        fmt_u(num, (g_addr >> (8 * i)) & 0xff);
        PUT(num);
        if (i < 3)
            PUT(".");
    }
    PUT("\nidle_left_s=");
    if (g_idle_ms) {
        i64 left = idle_left_ms();
        fmt_u(num, left > 0 ? (u64)left / 1000 : 0);
        PUT(num);
    } else
        PUT("unlimited");
    PUT("\ninput_disabled=");
    PUT(g_input_disabled ? "1" : "0");
    PUT("\ndir=");
    PUT(g_dir);
    PUT("\n");
#undef PUT
    send_data(fd, out, n);
    send_end(fd, 0, "ok");
}

static void cmd_uptime(int fd)
{
    char buf[64];
    u64 n = read_small("/proc/uptime", buf, sizeof buf);
    send_data(fd, buf, n);
    send_end(fd, n ? 0 : 1, n ? "ok" : "read-failed");
}

static void cmd_exec(int fd, const char *line)
{
    /* Owner decision 2026-12-13: temporary open root shell, no camera-side allowlist. The host client
     * keeps the prism-research AGENTS.md section 2 deny guard. */
    static char work[WSHD_MAX_LINE];
    u64 l = wshd_strlen(line);
    if (l == 0 || l >= sizeof work) {
        send_end(fd, 2, "refused");
        return;
    }
    memcpy(work, line, l + 1);
    char *argv[] = {"busybox", "sh", "-c", work, 0};
    log_line("exec", line);
    int st = -1;
    i64 r = run_child("/bin/busybox", argv, 0, fd, EXEC_OUTPUT_CAP, EXEC_TIMEOUT_MS, &st);
    if (r == -ETIMEDOUT)
        send_end(fd, 124, "timeout");
    else if (r == -2)
        send_end(fd, 125, "output-cap");
    else if (r < 0)
        send_end(fd, 126, "failed");
    else
        send_end(fd, st, "ok");
}

static void cmd_input(int fd, const char *arg)
{
    int idx = wshd_input_mode(arg, wshd_strlen(arg));
    if (idx < 0) {
        send_end(fd, 2, "refused");
        return;
    }
    if (g_input_disabled) {
        send_end(fd, 3, "input-disabled");
        return;
    }
    log_line("input", arg);
    char up[32];
    uptime_text(up);
    i64 n = input_sample(idx);
    input_restore();
    if (n < 0) {
        send_end(fd, n == -ETIMEDOUT ? 124 : 1, n == -ETIMEDOUT ? "timeout" : "failed");
        return;
    }
    char head[64] = "@";
    u64 h = 1, l = wshd_strlen(up);
    memcpy(head + h, up, l);
    h += l;
    head[h++] = ' ';
    l = wshd_strlen(arg);
    memcpy(head + h, arg, l);
    h += l;
    head[h++] = '\n';
    send_data(fd, head, h);
    send_data(fd, g_io, (u64)n);
    send_end(fd, 0, "ok");
}

static void cmd_watch(int fd, const char *args)
{
    u64 seconds, interval;
    u32 mask;
    if (wshd_parse_watch(args, &seconds, &interval, &mask)) {
        send_end(fd, 2, "refused");
        return;
    }
    if (g_input_disabled) {
        send_end(fd, 3, "input-disabled");
        return;
    }
    log_line("watch", args);
    i64 start = now_ms(), end = start + (i64)seconds * 1000;
    u64 sent = 0;
    i64 rc = 0;
    const char *word = "ok";
    for (u64 tick = 0;; tick++) {
        i64 due = start + (i64)(tick * interval);
        if (due >= end)
            break;
        i64 wait = due - now_ms();
        if (wait > 0)
            sleep_ms(wait);
        for (int idx = 0; idx < 5 && rc == 0; idx++) {
            if (!(mask & (1u << idx)))
                continue;
            char up[32];
            uptime_text(up);
            i64 n = input_sample(idx);
            if (n < 0) {
                rc = n == -ETIMEDOUT ? 124 : 1;
                word = n == -ETIMEDOUT ? "timeout" : "failed";
                break;
            }
            char head[64] = "@";
            u64 h = 1, l = wshd_strlen(up);
            memcpy(head + h, up, l);
            h += l;
            head[h++] = ' ';
            l = wshd_strlen(wshd_input_modes[idx]);
            memcpy(head + h, wshd_input_modes[idx], l);
            h += l;
            head[h++] = '\n';
            if (sent + h + (u64)n > WATCH_OUTPUT_CAP) {
                rc = 0;
                word = "output-cap";
                break;
            }
            if (send_data(fd, head, h) || send_data(fd, g_io, (u64)n)) {
                rc = -1; /* client gone */
                break;
            }
            sent += h + (u64)n;
        }
        input_restore();
        if (rc != 0 || word[0] != 'o' || word[1] != 'k')
            break;
    }
    input_restore();
    if (rc >= 0)
        send_end(fd, rc, word);
}

/* ---------- session ---------- */

/* Reads one line (without the newline) before the deadline; returns its length or -1. */
static i64 read_line(int fd, char *line, u64 cap, i64 deadline)
{
    u64 n = 0;
    for (;;) {
        i64 left = deadline - now_ms();
        if (left <= 0)
            return -1;
        struct pollfd_k p = {fd, POLLIN, 0};
        struct timespec_k ts = {left / 1000, (left % 1000) * 1000000};
        i64 r = SC5(NR_ppoll, &p, 1, &ts, 0, 8);
        if (r == -EINTR || r == 0)
            continue;
        if (r < 0)
            return -1;
        char c;
        r = SC3(NR_read, fd, &c, 1);
        if (r == -EINTR)
            continue;
        if (r <= 0)
            return -1;
        if (c == '\n') {
            if (n && line[n - 1] == '\r')
                n--;
            line[n] = 0;
            return (i64)n;
        }
        if (n + 1 >= cap || (u8)c < 0x20 || (u8)c > 0x7e)
            return -1;
        line[n++] = c;
    }
}

/* Returns 1 to keep serving, 0 to shut down. */
static int session(int fd)
{
    u8 nonce[32], mac[32], got[32];
    char hex[65], line[WSHD_MAX_LINE + 16];
    if (SC3(NR_getrandom, nonce, sizeof nonce, 0) != (i64)sizeof nonce)
        return 1;
    wshd_hex(nonce, 32, hex);
    char greet[128] = "A6700-WSHD " VERSION " CHALLENGE ";
    u64 g = wshd_strlen(greet);
    memcpy(greet + g, hex, 64);
    g += 64;
    greet[g++] = '\n';
    if (write_all(fd, greet, g))
        return 1;
    i64 n = read_line(fd, line, sizeof line, now_ms() + AUTH_TIMEOUT_MS);
    wshd_hmac_sha256(g_key, g_key_len, nonce, 32, mac);
    if (n != 69 || !wshd_startswith(line, "AUTH ") || wshd_unhex(line + 5, got, 32) ||
        !wshd_ct_equal(mac, got, 32)) {
        g_auth_failures++;
        log_line("auth failed", 0);
        sleep_ms(1000);
        write_all(fd, "DENIED\n", 7);
        return g_auth_failures < MAX_AUTH_FAILURES;
    }
    write_all(fd, "OK\n", 3);
    log_line("auth ok", 0);
    g_last_activity = now_ms();
    for (;;) {
        i64 il = idle_left_ms(), ll = life_left_ms();
        n = read_line(fd, line, sizeof line, now_ms() + (il < ll ? il : ll));
        if (n < 0)
            return 1;
        g_last_activity = now_ms();
        if (wshd_streq(line, "status"))
            cmd_status(fd);
        else if (wshd_streq(line, "uptime"))
            cmd_uptime(fd);
        else if (wshd_startswith(line, "exec "))
            cmd_exec(fd, line + 5);
        else if (wshd_startswith(line, "input "))
            cmd_input(fd, line + 6);
        else if (wshd_startswith(line, "watch "))
            cmd_watch(fd, line + 6);
        else if (wshd_streq(line, "quit")) {
            send_end(fd, 0, "bye");
            return 1;
        } else if (wshd_streq(line, "shutdown")) {
            log_line("shutdown", 0);
            send_end(fd, 0, "bye");
            return 0;
        } else {
            send_end(fd, 2, "unknown-command");
        }
        g_last_activity = now_ms();
    }
}

static void cleanup_and_exit(int code)
{
    input_restore();
    log_line("exit", 0);
    SC3(NR_unlinkat, AT_FDCWD, "key", 0);
    SC3(NR_unlinkat, AT_FDCWD, "status", 0);
    SC3(NR_unlinkat, AT_FDCWD, "status.tmp", 0);
    SC3(NR_unlinkat, AT_FDCWD, "log", 0);
    SC3(NR_unlinkat, AT_FDCWD, "a6700_wifi_shelld", 0);
    SC3(NR_unlinkat, AT_FDCWD, g_dir, 0x200 /* AT_REMOVEDIR */);
    SC1(NR_exit_group, code);
}

static void fail(const char *why)
{
    char text[128] = "FAIL ";
    u64 n = 5, l = wshd_strlen(why);
    if (l > 100)
        l = 100;
    memcpy(text + n, why, l);
    n += l;
    text[n++] = '\n';
    text[n] = 0;
    write_status(text);
    log_line("fail", why);
    SC3(NR_unlinkat, AT_FDCWD, "key", 0);
    SC1(NR_exit_group, 1);
}

static int iface_addr(const char *iface, u32 *addr)
{
    struct ifreq_k req;
    memset(&req, 0, sizeof req);
    u64 l = wshd_strlen(iface);
    if (l == 0 || l > 15)
        return -1;
    memcpy(req.name, iface, l);
    int s = (int)SC3(NR_socket, AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (s < 0)
        return -1;
    i64 r = SC3(NR_ioctl, s, SIOCGIFADDR, &req);
    SC1(NR_close, s);
    if (r < 0 || req.addr.family != AF_INET)
        return -1;
    u32 a = req.addr.addr;
    if (a == 0 || (a & 0xff) == 127)
        return -1;
    *addr = a;
    return 0;
}

static int real_main(int argc, char **argv)
{
    const char *iface = "wlan0";
    u64 port = 4641, idle = 900, lifetime = 7200;
    for (int i = 1; i < argc; i++) {
        if (i + 1 >= argc)
            return 2;
        if (wshd_streq(argv[i], "--dir"))
            g_dir = argv[++i];
        else if (wshd_streq(argv[i], "--port")) {
            if (wshd_parse_uint(argv[++i], &port) || port < 1024 || port > 65535)
                return 2;
        } else if (wshd_streq(argv[i], "--iface"))
            iface = argv[++i];
        else if (wshd_streq(argv[i], "--idle")) {
            if (wshd_parse_uint(argv[++i], &idle) || (idle != 0 && (idle < 60 || idle > 86400)))
                return 2;
        } else if (wshd_streq(argv[i], "--lifetime")) {
            if (wshd_parse_uint(argv[++i], &lifetime) || (lifetime != 0 && (lifetime < 300 || lifetime > 86400)))
                return 2;
        } else
            return 2;
    }
    if (!g_dir || !wshd_dir_ok(g_dir) || SC1(NR_chdir, g_dir) < 0)
        return 3;
    fill_std_fds();
    g_port = (unsigned)port;
    g_idle_ms = (i64)idle * 1000;
    g_lifetime_ms = (i64)lifetime * 1000;

    struct sigaction_k ign = {(void *)1 /* SIG_IGN */, 0, 0, 0};
    SC4(NR_rt_sigaction, SIGPIPE, &ign, 0, 8);

    char keytext[256];
    u64 kl = read_small("key", keytext, sizeof keytext);
    SC3(NR_unlinkat, AT_FDCWD, "key", 0);
    while (kl && (keytext[kl - 1] == '\n' || keytext[kl - 1] == '\r'))
        kl--;
    if (kl < 32 || kl > sizeof g_key)
        fail("key-missing-or-short");
    memcpy(g_key, keytext, kl);
    memset(keytext, 0, sizeof keytext);
    g_key_len = kl;

    int tries = 0;
    while (iface_addr(iface, &g_addr)) {
        if (++tries > 30)
            fail("no-ipv4-on-iface");
        sleep_ms(1000);
    }
    int ls = (int)SC3(NR_socket, AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (ls < 0)
        fail("socket");
    if (ls < 3) { /* never a standard descriptor, whatever the start context */
        int hi = (int)SC3(NR_fcntl, ls, F_DUPFD_CLOEXEC, 3);
        if (hi < 3)
            fail("socket-fd");
        SC1(NR_close, ls);
        ls = hi;
    }
    int one = 1;
    SC5(NR_setsockopt, ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in_k sa;
    memset(&sa, 0, sizeof sa);
    sa.family = AF_INET;
    sa.port = (unsigned short)((port >> 8) | ((port & 0xff) << 8));
    sa.addr = g_addr;
    if (SC3(NR_bind, ls, &sa, sizeof sa) < 0)
        fail("bind");
    if (SC2(NR_listen, ls, 1) < 0)
        fail("listen");

    /* Detach: fork, setsid, fork again; the launcher's shell sees the first parent exit. */
    i64 pid = SC5(NR_clone, SIGCHLD, 0, 0, 0, 0);
    if (pid < 0)
        fail("fork");
    if (pid > 0) {
        int st;
        SC4(NR_wait4, pid, &st, 0, 0);
        SC1(NR_exit_group, 0);
    }
    SC0(NR_setsid);
    pid = SC5(NR_clone, SIGCHLD, 0, 0, 0, 0);
    if (pid != 0)
        SC1(NR_exit_group, pid < 0 ? 1 : 0);
    for (int fd = 0; fd < 3; fd++)
        SC1(NR_close, fd);
    /* Keep fds 0..2 occupied (never /dev): later sockets, pipes and files must land on >= 3. */
    for (int i = 0; i < 3; i++)
        SC4(NR_openat, AT_FDCWD, ".", O_RDONLY | O_DIRECTORY, 0);

    char status[128] = "READY ";
    u64 n = 6;
    char num[24];
    for (int i = 0; i < 4; i++) {
        u64 l = fmt_u(num, (g_addr >> (8 * i)) & 0xff);
        memcpy(status + n, num, l);
        n += l;
        status[n++] = i < 3 ? '.' : ' ';
    }
    n += fmt_u(status + n, port);
    status[n++] = ' ';
    n += fmt_u(status + n, (u64)SC0(NR_getpid));
    status[n++] = ' ';
    char up[32];
    uptime_text(up);
    u64 l = wshd_strlen(up);
    memcpy(status + n, up, l);
    n += l;
    status[n++] = '\n';
    status[n] = 0;
    write_status(status);
    log_line("ready", status);

    g_start_ms = now_ms();
    g_last_activity = now_ms();
    for (;;) {
        i64 left = idle_left_ms();
        i64 life = life_left_ms();
        if (life <= 0) {
            log_line("lifetime exit", 0);
            break;
        }
        if (life < left)
            left = life;
        if (left <= 0) {
            log_line("idle exit", 0);
            break;
        }
        struct pollfd_k p = {ls, POLLIN, 0};
        struct timespec_k ts = {left / 1000, (left % 1000) * 1000000};
        i64 r = SC5(NR_ppoll, &p, 1, &ts, 0, 8);
        if (r <= 0)
            continue;
        if (p.revents & (POLLERR | POLLNVAL)) {
            log_line("listen socket error; exiting", 0);
            break;
        }
        struct sockaddr_in_k peer;
        u32 plen = sizeof peer;
        int c = (int)SC4(NR_accept4, ls, &peer, &plen, SOCK_CLOEXEC);
        if (c < 0)
            continue;
        int keep = session(c);
        SC1(NR_close, c);
        input_restore();
        reap();
        if (!keep)
            break;
    }
    SC1(NR_close, ls);
    cleanup_and_exit(0);
    return 0;
}

__attribute__((used)) void start_c(long *sp)
{
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    SC1(NR_exit_group, real_main(argc, argv));
}

__asm__(".text\n"
        ".global _start\n"
        ".type _start, %function\n"
        "_start:\n"
        "    mov x29, #0\n"
        "    mov x30, #0\n"
        "    mov x0, sp\n"
        "    and sp, x0, #-16\n"
        "    bl start_c\n"
        "    brk #0\n");
