#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "bionz_cc_install.h"
#if defined(TARGET_A7C_203)
#include "targets/a7c_203.h"
#define TGT_NAME         "a7c_203"
#define TGT_SHM_PA       A7C_203_SHM_PA
#define TGT_CODE_PA      A7C_203_CODE_PA
#define TGT_VTABLE_A_PA  A7C_203_CC_VTABLE_A_PA
#define TGT_VTABLE_B_PA  A7C_203_CC_VTABLE_B_PA
#define TGT_EC_DIR_VA    A7C_203_EC_DIR_VA
#define TGT_ORIG_CAP0    A7C_203_ORIG_CAP0
#define TGT_ORIG_LIVE0   A7C_203_ORIG_LIVE0
#define TGT_ORIG_EC0     A7C_203_ORIG_EC0
#define TGT_CC_DESC()    a7c_203_cc_desc()
#elif defined(TARGET_A7M3_404)
#include "targets/a7m3_404.h"
#define TGT_NAME         "a7m3_404"
#define TGT_SHM_PA       A7M3_404_SHM_PA
#define TGT_CODE_PA      A7M3_404_CODE_PA
#define TGT_VTABLE_A_PA  A7M3_404_CC_VTABLE_A_PA
#define TGT_VTABLE_B_PA  A7M3_404_CC_VTABLE_B_PA
#define TGT_EC_DIR_VA    A7M3_404_EC_DIR_VA
#define TGT_ORIG_CAP0    A7M3_404_ORIG_CAP0
#define TGT_ORIG_LIVE0   A7M3_404_ORIG_LIVE0
#define TGT_ORIG_EC0     A7M3_404_ORIG_EC0
#define TGT_CC_DESC()    a7m3_404_cc_desc()
#else
#include "targets/a6400_8257.h"
#define TGT_NAME         "a6400_8257"
#define TGT_SHM_PA       A6400_8257_SHM_PA
#define TGT_CODE_PA      A6400_8257_CODE_PA
#define TGT_VTABLE_A_PA  A6400_8257_CC_VTABLE_A_PA
#define TGT_VTABLE_B_PA  A6400_8257_CC_VTABLE_B_PA
#define TGT_EC_DIR_VA    A6400_8257_EC_DIR_VA
#define TGT_ORIG_CAP0    A6400_8257_ORIG_CAP0
#define TGT_ORIG_LIVE0   A6400_8257_ORIG_LIVE0
#define TGT_ORIG_EC0     A6400_8257_ORIG_EC0
#define TGT_CC_DESC()    a6400_8257_cc_desc()
#endif
#include "bionz_cc_blob.h"

static int phys_rw(int fd, uint32_t pa, void *buf, uint32_t len, int is_write) {
    uint8_t *p = (uint8_t *)buf;
    uint32_t done = 0u;
    while (done < len) {
        uint32_t cur = pa + done;
        uint32_t page = cur & ~0xfffu;
        uint32_t off = cur - page;
        uint32_t chunk = 4096u - off;
        if (chunk > len - done) chunk = len - done;
        int prot = is_write ? (PROT_READ | PROT_WRITE) : PROT_READ;
        void *m = mmap(NULL, 4096u, prot, MAP_SHARED, fd, (off_t)page);
        if (m == MAP_FAILED) return -1;
        volatile uint8_t *v = (volatile uint8_t *)m + off;
        for (uint32_t i = 0u; i < chunk; i++) {
            if (is_write) v[i] = p[done + i];
            else p[done + i] = v[i];
        }
        munmap(m, 4096u);
        done += chunk;
    }
    return 0;
}

static int check_free_window(int fd) {
    uint32_t start = TGT_SHM_PA - BIONZ_CC_GUARD_BYTES;
    uint32_t end = TGT_CODE_PA + 0x4000u + BIONZ_CC_GUARD_BYTES;
    uint32_t buf[64];
    for (uint32_t pa = start; pa < end; pa += sizeof(buf)) {
        if (phys_rw(fd, pa, buf, sizeof(buf), 0) != 0) return -1;
        for (uint32_t i = 0u; i < 64u; i++) {
            if (!bionz_cc_word_is_fill(buf[i])) {
                printf("BUSY pa=0x%08x val=0x%08x\n", pa + i * 4u, buf[i]);
                return 0;
            }
        }
    }
    return 1;
}

static int do_install(int fd) {
    uint32_t vt_a[8], vt_b[24], ec_dir[72];
    if (phys_rw(fd, TGT_VTABLE_A_PA, vt_a, sizeof(vt_a), 0) != 0) return -2;
    if (phys_rw(fd, TGT_VTABLE_B_PA, vt_b, sizeof(vt_b), 0) != 0) return -3;
    if (phys_rw(fd, TGT_EC_DIR_VA - 0x60000000u, ec_dir, sizeof(ec_dir), 0) != 0) return -4;

    if (vt_a[0] != TGT_ORIG_CAP0 || vt_b[2] != TGT_ORIG_LIVE0 || ec_dir[0] != TGT_ORIG_EC0) {
        printf("SIG_FAIL vt_a0=%08x vt_b2=%08x ec0=%08x\n", vt_a[0], vt_b[2], ec_dir[0]);
        return -5;
    }
    int free_ok = check_free_window(fd);
    if (free_ok != 1) return -6;

    /* Zero 16 KiB SHM */
    uint32_t zeros[64];
    memset(zeros, 0, sizeof(zeros));
    for (uint32_t off = 0u; off < 0x4000u; off += sizeof(zeros)) {
        if (phys_rw(fd, TGT_SHM_PA + off, zeros, sizeof(zeros), 1) != 0) return -7;
    }

    /* Patch hdr_code_vma (+0x08) and hdr_shm_vma (+0x0c) in blob and write to CODE_PA */
    uint8_t blob[BIONZ_CC_BLOB_SIZE];
    memcpy(blob, BIONZ_CC_BLOB, sizeof(blob));
    uint32_t code_vma = 0x60000000u + TGT_CODE_PA;
    uint32_t shm_vma = 0x60000000u + TGT_SHM_PA;
    memcpy(blob + 8u, &code_vma, 4u);
    memcpy(blob + 12u, &shm_vma, 4u);
    if (phys_rw(fd, TGT_CODE_PA, blob, sizeof(blob), 1) != 0) return -8;

    /* Populate SHM descriptor + orig tables + header (BYPASS mode) */
    bionz_cc_desc_t desc = TGT_CC_DESC();
    uint32_t orig_cap[7] = { vt_a[0], vt_a[1], vt_a[2], vt_a[3], vt_a[5], vt_a[6], vt_a[7] };
    uint32_t orig_live[11] = { vt_b[2], vt_b[3], vt_b[4], vt_b[6], vt_b[8], vt_b[10], vt_b[11], vt_b[16], vt_b[17], vt_b[22], vt_b[1] };
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, desc), &desc, sizeof(desc), 1);
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, orig_cap_fn), orig_cap, sizeof(orig_cap), 1);
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, orig_live_fn), orig_live, sizeof(orig_live), 1);
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, orig_ec_dir), ec_dir, sizeof(ec_dir), 1);
    uint32_t hdr[5] = { BIONZ_CC_SHM_MAGIC, BIONZ_CC_PROTO_VER, BIONZ_CC_MODE_BYPASS, 0u, 0u };
    phys_rw(fd, TGT_SHM_PA, hdr, sizeof(hdr), 1);

    /* Mandatory readback before touching VTables */
    uint8_t back[BIONZ_CC_BLOB_SIZE];
    if (phys_rw(fd, TGT_CODE_PA, back, sizeof(back), 0) != 0 || memcmp(back, blob, sizeof(blob)) != 0) {
        printf("READBACK_FAIL\n");
        return -9;
    }

    /* Patch VTable A & VTable B */
    uint32_t cap0 = code_vma + BIONZ_CC_CAP_THUNK0_OFF + 1u;
    uint32_t live0 = code_vma + BIONZ_CC_LIVE_THUNK0_OFF + 1u;
    vt_a[0] = cap0 + 0u * 8u; vt_a[1] = cap0 + 1u * 8u; vt_a[2] = cap0 + 2u * 8u; vt_a[3] = cap0 + 3u * 8u;
    vt_a[5] = cap0 + 4u * 8u; vt_a[6] = cap0 + 5u * 8u; vt_a[7] = cap0 + 6u * 8u;

    vt_b[1]  = live0 + 10u * 8u; vt_b[2]  = live0 + 0u * 8u; vt_b[3]  = live0 + 1u * 8u;
    vt_b[4]  = live0 + 2u * 8u;  vt_b[5]  = live0 + 2u * 8u; vt_b[6]  = live0 + 3u * 8u;
    vt_b[7]  = live0 + 2u * 8u;  vt_b[8]  = live0 + 4u * 8u; vt_b[9]  = live0 + 4u * 8u;
    vt_b[10] = live0 + 5u * 8u;  vt_b[11] = live0 + 6u * 8u; vt_b[16] = live0 + 7u * 8u;
    vt_b[17] = live0 + 8u * 8u;  vt_b[18] = live0 + 5u * 8u; vt_b[19] = live0 + 1u * 8u;
    vt_b[21] = live0 + 2u * 8u;  vt_b[22] = live0 + 9u * 8u;

    if (phys_rw(fd, TGT_VTABLE_A_PA, vt_a, sizeof(vt_a), 1) != 0) return -10;
    if (phys_rw(fd, TGT_VTABLE_B_PA, vt_b, sizeof(vt_b), 1) != 0) return -11;
    printf("INSTALLED target=%s shm=0x%08x code=0x%08x size=%u\n", TGT_NAME, TGT_SHM_PA, TGT_CODE_PA, BIONZ_CC_BLOB_SIZE);
    return 0;
}

static int do_status(int fd) {
    uint32_t hdr[5], cnt[8];
    if (phys_rw(fd, TGT_SHM_PA, hdr, sizeof(hdr), 0) != 0) return -1;
    if (phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, ec_dir_redirected), cnt, sizeof(cnt), 0) != 0) return -2;
    printf("SHM magic=%08x ver=%u mode=%u bank=%u gen=%u\n", hdr[0], hdr[1], hdr[2], hdr[3], hdr[4]);
    printf("HITS cap=%u live=%u bypass=%u captures=%u restores=%u matmul=%u null=%u\n",
           cnt[1], cnt[2], cnt[3], cnt[4], cnt[5], cnt[6], cnt[7]);
    return 0;
}

static int do_acros(int fd) {
    bionz_cc_bank_t bank;
    memset(&bank, 0, sizeof(bank));
    bank.generation = 1u;
    bank.ch_mask = BIONZ_CC_CH_MATRIX;
    bank.flags = 0u;
    const int16_t mono[9] = { 306, 601, 117, 306, 601, 117, 306, 601, 117 };
    memcpy(bank.photo_mat3x3, mono, sizeof(mono));
    memcpy(bank.live_mat3x3, mono, sizeof(mono));
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, banks), &bank, sizeof(bank), 1);
    uint32_t ctrl[3] = { BIONZ_CC_MODE_ACTIVE, 0u, 1u };
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, mode), ctrl, sizeof(ctrl), 1);
    printf("ACROS_ACTIVE\n");
    return 0;
}

static int do_bypass(int fd) {
    uint32_t mode = BIONZ_CC_MODE_BYPASS;
    phys_rw(fd, TGT_SHM_PA + __builtin_offsetof(bionz_cc_shm_t, mode), &mode, 4u, 1);
    printf("BYPASS_SET\n");
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2) { printf("usage: liro_cc_ctl install|status|acros|bypass\n"); return 2; }
    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) { printf("OPEN_MEM_FAIL\n"); return 1; }
    int rc = 2;
    if (!strcmp(argv[1], "install")) rc = do_install(fd);
    else if (!strcmp(argv[1], "status")) rc = do_status(fd);
    else if (!strcmp(argv[1], "acros")) rc = do_acros(fd);
    else if (!strcmp(argv[1], "bypass")) rc = do_bypass(fd);
    else if (!strcmp(argv[1], "install-a1")) { rc = do_install(fd); if (rc == 0) rc = do_acros(fd); }
    close(fd);
    return rc;
}
