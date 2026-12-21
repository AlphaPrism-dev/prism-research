.syntax unified
.thumb
.text

/* Replace exactly the original BL at each site. Restore the incoming LR
 * after the stock call. The stock calls only take register arguments. */
.macro wait_event event
    push.w {r0-r3, r12, lr}
    mrs r3, APSR
    push {r3, r4}
    mov r1, sp
    mov r2, r0
    movs r0, #\event
    bl record_event
    pop {r3, r4}
    msr APSR_nzcvqg, r3
    pop.w {r0-r3, r12, lr}
.endm

.global trace_interval_check
.thumb_func
trace_interval_check:
    push {r4, lr}
    wait_event 5
    ldr lr, =0x638dd7dd
    blx lr
    wait_event 6
    pop.w {r4, lr}
    bx lr

.global trace_interval_wait
.thumb_func
trace_interval_wait:
    push {r4, lr}
    wait_event 1
    ldr lr, =0x635df5f9
    blx lr
    wait_event 2
    pop.w {r4, lr}
    bx lr

.global trace_still_publish
.thumb_func
trace_still_publish:
    push {r4-r6, lr}
    ldr r4, [r0, #4]
    ldr r5, [r0, #12]
    ldr lr, =0x63d8c09f
    blx lr
    push.w {r0-r3, r12, lr}
    mrs r3, APSR
    push {r3, r6}
    /* Report both success (3) and failure (4). */
    cbz r0, 1f
    movs r0, #4
    b 2f
1:  movs r0, #3
2:  mov r1, r4
    mov r2, r5
    bl record_event
    pop {r3, r6}
    msr APSR_nzcvqg, r3
    pop.w {r0-r3, r12, lr}
    pop.w {r4-r6, lr}
    bx lr

.thumb_func
record_event:
    push {r4, r5}
    ldr r3, =0xf240310c
    ldr r4, [r3]
    ldr r3, =TRACE_BUFFER
    /* Bounded append-only buffer. Reserve slots atomically and commit the
     * event type after its payload. A reader can detect incomplete records. */
1:  ldrex r5, [r3]
    cmp.w r5, #1024
    bhs 2f
    add.w r12, r5, #1
    strex r5, r12, [r3]
    cbnz r5, 3f
    subs.w r12, r12, #1
    add.w r3, r3, r12, lsl #4
    str r4, [r3, #4]
    str r1, [r3, #8]
    str r2, [r3, #12]
    dmb sy
    str r0, [r3, #16]
    pop {r4, r5}
    bx lr
2:  clrex
    pop {r4, r5}
    bx lr
3:  b 1b
.ltorg
.balign 4
