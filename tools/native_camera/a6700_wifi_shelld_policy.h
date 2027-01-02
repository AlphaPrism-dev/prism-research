/* Pure policy and crypto helpers of the ILCE-6700 Wi-Fi diagnostic daemon.
 *
 * No system calls and no libc: the same unit is linked into the freestanding AArch64 daemon and
 * into a host test driver (WSHD_HOST_TEST) that cross-checks the allowlist against the Python
 * validator in tools/research/a6700_jiritsu_dump.py.
 */
#ifndef A6700_WIFI_SHELLD_POLICY_H
#define A6700_WIFI_SHELLD_POLICY_H

typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long u64;

#define WSHD_MAX_LINE 1024
#define WSHD_MAX_ARGS 16

/* SHA-256 / HMAC-SHA256 */
typedef struct {
    u32 h[8];
    u8 buf[64];
    u64 len;
    u32 used;
} wshd_sha256;

void wshd_sha256_init(wshd_sha256 *s);
void wshd_sha256_update(wshd_sha256 *s, const u8 *data, u64 n);
void wshd_sha256_final(wshd_sha256 *s, u8 out[32]);
void wshd_hmac_sha256(const u8 *key, u64 key_len, const u8 *msg, u64 msg_len, u8 out[32]);

/* Helpers */
u64 wshd_strlen(const char *s);
int wshd_streq(const char *a, const char *b);
int wshd_startswith(const char *s, const char *prefix);
int wshd_contains(const char *s, const char *needle);
void wshd_hex(const u8 *in, u64 n, char *out); /* writes 2n chars plus NUL */
int wshd_unhex(const char *in, u8 *out, u64 n); /* exactly 2n lowercase/uppercase hex chars */
int wshd_ct_equal(const u8 *a, const u8 *b, u64 n);
int wshd_parse_uint(const char *s, u64 *out); /* decimal, 1..10 digits */

/* Exec allowlist: stricter than validate_exec_command (no dd form, no /dev path).
 * On success fills argv (pointers into `work`, which receives a copy of `line`) and returns
 * argc; returns -1 when the command is refused. */
int wshd_validate_exec(const char *line, char *work, char *argv[WSHD_MAX_ARGS + 1]);

/* /proc/udm/input print modes the daemon may select. Returns the index (0..4) or -1. */
int wshd_input_mode(const char *name, u64 len);
extern const char *const wshd_input_modes[5];

/* watch arguments: "<seconds> <interval_ms> <mode[,mode...]>". Returns 0 and a bit mask of
 * modes (bit i = wshd_input_modes[i]) or -1 when refused. */
#define WSHD_WATCH_MAX_SECONDS 300
#define WSHD_WATCH_MIN_INTERVAL_MS 200
#define WSHD_WATCH_MAX_INTERVAL_MS 60000
int wshd_parse_watch(const char *args, u64 *seconds, u64 *interval_ms, u32 *mode_mask);

/* The daemon's own directory: /tmp_wbshd/a6700-wshd-<32 lowercase hex>. */
int wshd_dir_ok(const char *dir);

#endif
