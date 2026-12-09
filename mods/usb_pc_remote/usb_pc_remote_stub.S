/* Pure PIC Thumb-2 stub for ILCE-7C FW 2.03 RAM-only PC Remote switching (A1 + A2).
 *
 * Placed into im.elf libtestcmd.so+0x2d00 RX cave via ptrace by usb_pc_remote_a7c_203.
 * Header at +0x00 is patched by the installer with live resolved addresses before poking.
 */
.syntax unified
.thumb

.global _start
_start:
hdr_orig_bkup_read:     .word 0   /* +0x00: viewUnified2 GOT[0xb84de8] original Bkup_Read */
hdr_start_remote_usb:   .word 0   /* +0x04: view_base + 0x474ac1 (CmnViewNetworkUtil::startRemoteUSB) */
hdr_orig_ev_push_cont:  .word 0   /* +0x08: libobj_base + 0x8a18a5 (EventManager::push + 0x10 | 1) */
hdr_usbctrl_get_inst:   .word 0   /* +0x0c: usb_base + 0x11c21 (UsbControl::GetInstance) */
hdr_usbctrl_send_jack:  .word 0   /* +0x10: usb_base + 0x12f09 (UsbControl::sendJackStatusToInput) */
hdr_bkup_read_off:      .word (bkup_read_wrapper - _start) + 1  /* +0x14 */
hdr_ev_push_off:        .word (ev_push_wrapper - _start) + 1    /* +0x18 */
hdr_mlv2_auto_boot:     .word 0   /* +0x1c: optional testcmd_base + ml_before_set_root | 1 */

/* int bkup_read_wrapper(int key, void *out) */
.thumb_func
bkup_read_wrapper:
    ldr     ip, lit_key_usb_conn    /* 0x0107001F */
    cmp     r0, ip
    beq     1f
    ldr     ip, lit_key_pc_func     /* 0x01071C92 */
    cmp     r0, ip
    beq     1f
    add     ip, ip, #1              /* 0x01071C93 */
    cmp     r0, ip
    beq     1f
0:
    ldr     ip, hdr_orig_bkup_read
    bx      ip
1:
    push    {r0, r1, r7, lr}
    adr     r0, str_pc_remote
    movs    r1, #0                  /* F_OK */
    movs    r7, #33                 /* __NR_access */
    svc     #0
    cmp     r0, #0
    pop     {r0, r1, r7, lr}
    bne     0b
    ldr     r2, lit_key_usb_conn
    cmp     r0, r2
    bne     2f
    movs    r3, #4                  /* 0x0107001F -> 4 (USBREMOTEPC) */
    b       3f
2:
    ldr     r2, lit_key_pc_func
    cmp     r0, r2
    ite     eq
    moveq   r3, #1                  /* 0x01071C92 -> 1 (PC Remote Func = On) */
    movne   r3, #0                  /* 0x01071C93 -> 0 (Method = USB) */
3:
    cbz     r1, 9f
    strb    r3, [r1]
    movs    r0, #0
    bx      lr
9:
    movs    r0, #1
    rsbs    r0, r0, #0
    bx      lr

/* int ev_push_wrapper(void *mgr, void *ev, int flag) */
.thumb_func
ev_push_wrapper:
    push    {r4, r5, r7, lr}
    bl      call_orig_ev_push
    mov     r4, r0
    /* Step 1: synthetic USB disconnect (closes viewUsbMassStorage cleanly) */
    adr     r0, str_pc_remote_discon
    movs    r7, #10                 /* __NR_unlink */
    svc     #0
    cmp     r0, #0
    bne     4f
    ldr     r3, hdr_usbctrl_get_inst
    cbz     r3, 4f
    blx     r3
    cbz     r0, 4f
    movs    r1, #1                  /* jack = 1 (USB VBUS) */
    movs    r2, #0                  /* status = 0 (DISCONNECT) */
    ldr     r3, hdr_usbctrl_send_jack
    cbz     r3, 4f
    blx     r3
    b       6f
4:
    /* Step 2: start PC Remote over USB (after viewUsbMassStorage has closed) */
    adr     r0, str_pc_remote_go
    movs    r7, #10                 /* __NR_unlink */
    svc     #0
    cmp     r0, #0
    bne     5f
    ldr     r3, hdr_start_remote_usb
    cbz     r3, 5f
    blx     r3
    b       6f
5:
    /* Step 3: synthetic USB reconnect (enumerates 054C:0D2B PC Remote hands-off) */
    adr     r0, str_pc_remote_reconn
    movs    r7, #10                 /* __NR_unlink */
    svc     #0
    cmp     r0, #0
    bne     7f
    ldr     r3, hdr_usbctrl_get_inst
    cbz     r3, 6f
    blx     r3
    cbz     r0, 6f
    movs    r1, #1                  /* jack = 1 (USB VBUS) */
    movs    r2, #1                  /* status = 1 (CONNECT) */
    ldr     r3, hdr_usbctrl_send_jack
    cbz     r3, 6f
    blx     r3
    b       6f
7:
    /* Step 4: optional silent mlv2 auto_boot (runs on UI event thread).
     * Restore EventManager::push to stock 16-byte prologue first so
     * FilmSimulations.mod sees stock EventManager::push and hooks it cleanly. */
    ldr     r3, hdr_mlv2_auto_boot
    cbz     r3, 6f
    adr     r0, str_mlv2_auto_boot
    movs    r7, #10                 /* __NR_unlink */
    svc     #0
    cmp     r0, #0
    bne     6f
    ldr     r5, hdr_orig_ev_push_cont
    subs    r5, r5, #0x11           /* r5 = ev_va (even) */
    bic     r0, r5, #0xff
    bic     r0, r0, #0xf00          /* r0 = ev_va & ~0xfff */
    mov.w   r1, #0x2000             /* 2 pages in case of page straddle */
    movs    r2, #7                  /* PROT_READ|PROT_WRITE|PROT_EXEC */
    movs    r7, #125                /* __NR_mprotect */
    svc     #0
    adr     r1, orig_ev_push_bytes
    ldmia   r1, {r0, r2, r3, ip}
    stmia   r5, {r0, r2, r3, ip}
    mov     r0, r5
    adds    r1, r5, #16
    movs    r2, #0
    ldr     r7, lit_nr_cacheflush
    svc     #0
    movs    r0, #0
    movs    r1, #0
    ldr     r3, hdr_mlv2_auto_boot
    blx     r3
6:
    mov     r0, r4
    pop     {r4, r5, r7, pc}

.align 2
orig_ev_push_bytes:
.thumb_func
call_orig_ev_push:
    /* Exact 16-byte EventManager::push prologue from a7c_203 libObj.so+0x8a1894: */
    push.w  {r4, r5, r6, r7, r8, lr}
    sub     sp, #0x10
    mov     r4, r0
    add     r7, sp, #8
    mov     r0, r1
    mov     r5, r1
    mov     r6, r2
    ldr     pc, hdr_orig_ev_push_cont

.align 2
lit_nr_cacheflush:
    .word   0x000f0002
lit_key_usb_conn:
    .word   0x0107001F
lit_key_pc_func:
    .word   0x01071C92
str_pc_remote:
    .asciz  "/tmp_bt/mlv2/usb_pc_remote"
.align 2
str_pc_remote_discon:
    .asciz  "/tmp_bt/mlv2/usb_pc_remote_discon"
.align 2
str_pc_remote_go:
    .asciz  "/tmp_bt/mlv2/usb_pc_remote_go"
.align 2
str_pc_remote_reconn:
    .asciz  "/tmp_bt/mlv2/usb_pc_remote_reconn"
.align 2
str_mlv2_auto_boot:
    .asciz  "/tmp_bt/mlv2/auto_boot"
.align 2
