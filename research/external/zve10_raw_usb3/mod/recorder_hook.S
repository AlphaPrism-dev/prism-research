.syntax unified
.thumb
.text
.balign 4
.global recorder_after_register
.hidden recorder_after_register
.thumb_func
recorder_after_register:
    /* No inbound flags survive the overwritten CMP in stock code. */
    push.w {r0-r3, r12, lr}
    cbnz r0, 1f
    mov r0, r4
    ldr r1, [r7, #8]
    bl recorder_observe
1:
    pop.w {r0-r3, r12, lr}
    mov r6, r0
    cmp r0, #0
    bne 2f
    ldr r2, [r7, #8]
    cmp.w r2, #0x4000
    ldr.w pc, resume_success
2:
    ldr.w pc, resume_error
.balign 4
resume_success: .word RECORDER_SUCCESS
resume_error: .word RECORDER_ERROR
