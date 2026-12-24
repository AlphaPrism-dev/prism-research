.syntax unified
.thumb
.text
.balign 4
.global recorder_usb_before_write
.hidden recorder_usb_before_write
.thumb_func
recorder_usb_before_write:
    cmp r6, #0
    bne 2f
    push.w {r0-r3, r12, lr}
    mov r0, r5
    mov r1, r7
    bl recorder_usb_write
    cmp r0, #0
    beq 1f
    cmp r0, #1
    it ne
    movne r6, r0
    pop.w {r0-r3, r12, lr}
    b 2f
1:
    pop.w {r0-r3, r12, lr}
    cmp r6, #0
    add.w r1, r7, #0x2b00
    ldr.w r0, [r5, #0x94]
    ldr.w pc, write_stock
2:
    ldr.w pc, write_cleanup

.balign 4
.global recorder_usb_retire
.hidden recorder_usb_retire
.thumb_func
recorder_usb_retire:
    push.w {r0-r3, r12, lr}
    mov r0, r7
    bl recorder_usb_take_retirement
    cmp r0, #0
    pop.w {r0-r3, r12, lr}
    bne 3f
    cmp r0, #1
    bls 3f
    add.w r1, r7, #0x2b00
    add.w r3, r7, #0x2a00
    ldr.w pc, retire_deferred
3:
    ldr.w pc, retire_immediate

.balign 4
write_stock: .word USB_WRITE_STOCK
write_cleanup: .word USB_WRITE_CLEANUP
retire_deferred: .word USB_RETIRE_DEFERRED
retire_immediate: .word USB_RETIRE_IMMEDIATE
