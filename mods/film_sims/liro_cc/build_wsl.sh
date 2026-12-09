#!/usr/bin/env bash
set -euo pipefail
OUT="artifacts/tests/liro_cc"
mkdir -p "$OUT"
arm-linux-gnueabi-gcc -mthumb -mcpu=cortex-a5 -Os -ffreestanding -fno-builtin -nostdlib \
    -Wall -Wextra -Werror -fpie -c mods/film_sims/liro_cc/bionz_cc_hook.c -o "$OUT/bionz_cc_hook.o"
arm-linux-gnueabi-gcc -mthumb -mcpu=cortex-a5 -Os -ffreestanding -fno-builtin -nostdlib \
    -c mods/film_sims/liro_cc/bionz_cc_trampoline.S -o "$OUT/bionz_cc_trampoline.o"
arm-linux-gnueabi-ld -Ttext=0x0 -e _start "$OUT/bionz_cc_trampoline.o" "$OUT/bionz_cc_hook.o" -o "$OUT/bionz_cc_hook.elf"
arm-linux-gnueabi-objcopy -O binary "$OUT/bionz_cc_hook.elf" "$OUT/bionz_cc_hook.bin"
arm-linux-gnueabi-nm "$OUT/bionz_cc_hook.elf" | grep -E "bionz_cc_pre|bionz_cc_post|cap_thunk_0|live_thunk_0" > "$OUT/syms.txt"
ls -la "$OUT/bionz_cc_hook.bin"
cat "$OUT/syms.txt"
