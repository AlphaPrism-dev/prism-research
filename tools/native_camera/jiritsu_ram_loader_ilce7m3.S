/* ILCE-7M3 variant of jiritsu_ram_loader.S: freestanding ARM Thumb DT_INIT/constructor that starts
 * "/bin/sh MLV2_RAM_SCRIPT" (tools/native_camera/mlv2/ram_launch_ilce7m3.sh staged in a RAM kit
 * directory) in a vfork()ed child, in its own session (setsid), with fds 3..255 closed and a fixed
 * environment, then returns at once so the loading process (im.elf's Jiritsu thread on a camera, any
 * process in QEMU) continues. It makes no other system call and does not write /setting or
 * /etc/ld.so.preload.
 *
 * MLV2_RAM_SCRIPT defaults to /tmp/jiritsu/ramdsk, but that tmpfs exists only inside the 4.04
 * SET_FIRM handler (ramdisk_mount 0x4988 has that single caller, which unmounts it on every exit;
 * E0808 section 2), so the default does not exist on a camera. QEMU builds pass
 * -DMLV2_RAM_SCRIPT='"/tmp_bt/kit/mlv2_ram_launch.sh"'. Superseded for camera use by
 * tools/native_camera/mlv2/ram_kit_ilce7m3.c, which carries the kit itself. Not qualified on a
 * camera: the 4.04 SET_FILE2 handler writes libJit.so to /dev/nflasha6 before dlopen() (E0808).
 */
#ifndef MLV2_RAM_SCRIPT
#define MLV2_RAM_SCRIPT "/tmp/jiritsu/ramdsk/mlv2_ram_launch.sh"
#endif
.syntax unified
.thumb
.arch armv7-a
.text
.global launch
.type launch, %function
.thumb_func
launch:
    push {r4, r5, r7, lr}
    movs r7, #190          /* vfork */
    svc #0
    cmp r0, #0
    bne done
    movs r7, #66           /* setsid */
    svc #0
    movs r5, #3
1:
    movs r7, #6            /* close */
    mov r0, r5
    svc #0
    adds r5, #1
    cmp r5, #255
    bls 1b
    sub sp, #32
    adr r0, shell
    str r0, [sp]
    adr r0, script
    str r0, [sp, #4]
    movs r0, #0
    str r0, [sp, #8]
    adr r0, env_path
    str r0, [sp, #16]
    movs r0, #0
    str r0, [sp, #20]
    adr r0, shell
    mov r1, sp
    add r2, sp, #16
    movs r7, #11           /* execve */
    svc #0
    movs r7, #1            /* exit(127) if execve failed */
    movs r0, #127
    svc #0
done:
    pop {r4, r5, r7, pc}
    .balign 4
shell:
    .asciz "/bin/sh"
    .balign 4
script:
    .asciz MLV2_RAM_SCRIPT
    .balign 4
env_path:
    .asciz "PATH=/bin:/sbin:/usr/bin:/usr/sbin"
    .balign 4
