.syntax unified
.thumb
.text

/* Preserve the stock register state, replay the displaced code, and resume
 * inside the original stack frame. All four sites displace 12 bytes. */
.macro phase name, label
.balign 4
.global \name
.thumb_func
\name:
    push.w {r0-r3, r12, lr}
    mrs r2, APSR
    push {r2, r3}
    adr.w r0, \label
    bl pc_trace_phase
    pop {r2, r3}
    msr APSR_nzcvqg, r2
    pop.w {r0-r3, r12, lr}
.endm

phase pc_dispatch_enter, dispatch_label
    push.w {r4-r8, lr}
    sub sp, #272
    mov r4, r0
    mov r5, r1
    add r7, sp, #24
    ldr.w pc, dispatch_resume

phase pc_prewrite_enter, prewrite_label
    push.w {r4-r11, lr}
    sub.w sp, sp, #10752
    sub sp, #60
    mov r5, r2
    ldr.w pc, prewrite_resume

phase pc_transfer_cmp, completion_label
    push {r4-r7, lr}
    sub sp, #116
    mov r5, r0
    mov r6, r1
    mov r0, r1
    add r7, sp, #8
    ldr.w pc, completion_resume

phase pc_prewrite_leave, leave_label
    mov r0, r6
    add.w r7, r7, #436
    add.w r7, r7, #10240
    mov sp, r7
    ldr.w pc, leave_resume

.balign 4
dispatch_resume:   .word DISPATCH_RESUME
prewrite_resume:   .word PREWRITE_RESUME
completion_resume: .word TRANSFER_CMP_RESUME
leave_resume:      .word PREWRITE_LEAVE_RESUME
dispatch_label:    .asciz "pc_dispatch_ms"
prewrite_label:    .asciz "pc_prewrite_ms"
completion_label:  .asciz "pc_transfer_cmp_ms"
leave_label:       .asciz "pc_prewrite_leave_ms"
.balign 4
