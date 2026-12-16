.syntax unified
.thumb
.text
.balign 4
.global dcf_write_raw
.thumb_func
dcf_write_raw:
.Linner:
    /* Replay 0x480d60..0x480d67 before changing the outgoing stack. */
    mov r0, r4
    str r3, [sp, #24]
    mov r3, r2
    ldr r1, [r6]
    push.w {r0-r3,r12,lr}
    add r0, sp, #24
    bl dcf_submit
    cmp r0, #1
    bne selected
    pop.w {r0-r3,r12,lr}
    ldr.w lr, resume
    ldr.w pc, original
selected:
    add sp, #24
    ldr.w pc, resume
.balign 4
original: .word DCF_ORIGINAL
resume: .word DCF_RESUME

#ifndef DCF_STOCK_PROBE
/* Require the loaded SMOD destination, not just a valid firmware build. */
.global dcf_destination_ready
.thumb_func
dcf_destination_ready:
    ldr.w r1, resume
    subs r1, #13
    ldr r2, [r1]
    movw r3, #0xf8df
    movt r3, #0xf004
    movs r0, #0
    cmp r2, r3
    bne 1f
    ldr r2, [r1, #8]
    adr.w r3, .Linner
    adds r3, #1
    cmp r2, r3
    it eq
    moveq r0, #1
1:  bx lr

/* Decide before Seq opens a content transaction. */
.macro route name, id
.global \name
.thumb_func
\name:
    push.w {r0-r3,r12,lr}
    movs r3, #\id
    bl dcf_route
    cmp r0, #1
    beq 1f
    add sp, #20
    pop {pc}
1:  pop.w {r0-r3,r12,lr}
.endm
route dcf_seq, 1
    push.w {r4-r10,lr}
    sub.w sp, sp, #512
    movs r5, #0
    add r7, sp, #32
    ldr.w pc, seq_next
route dcf_alt, 2
    push.w {r4-r8,lr}
    sub sp, #160
    mov r6, r0
    add r7, sp, #8
    mov r4, r1
    ldr.w pc, alt_next
.global dcf_format
.thumb_func
dcf_format:
    ldr.w pc, formatter
.balign 4
seq_next: .word SEQ_NEXT
alt_next: .word ALT_NEXT
formatter: .word RAW_FORMAT
#endif
