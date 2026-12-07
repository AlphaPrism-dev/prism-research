# E0824 — ILCE-7RM4A 1.13 in QEMU: the rare IRQ-36 Oops at the second shutter press fits a firmware race, a delegate copied under lock 0x13 and called after its object was torn down, which `-icount` round-robin scheduling can widen

Date: 2026-12-03. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera was involved.
Follows [E0823](0823-ilce-7rm4a-second-press-cold-card-playback-and-movie.md) sec. 2.2 and
updates C8865.

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **[C] The method that faulted serves two objects.** `0x63d0ef0c` is the target of IRQ 36
   delegates bound to `0x642b6bb8` and `0x642b7878`. On every call it dereferences
   `this->+0x48`.
2. **[C] The dispatcher calls delegates outside its lock.** The IRQ 36 dispatcher `0x6377b020`
   takes lock `0x13`, copies every matching delegate into a stack array, releases the lock, and
   only then calls the copies.
3. **[C] Teardown clears the field under the same lock.** The object teardown code
   (`0x637772c0..0x6377734e`) takes lock `0x13` and releases the object's members; `+0x48` is
   set to 0 at `0x63777346`. The object is then zeroed again (`0x6377678a`) and re-initialised,
   which sets `+0x48` anew at `0x63d0d776`, `0x63d0ced0` or `0x63d0f2fc`.
4. **[C] Measured in 8 instrumented double-press runs.**
   - Each run does about 10,000 IRQ 36 dispatches and 17 teardowns: 10 of `0x642b6bb8` and 7
     of `0x642b7878`.
   - No delegate was ever called on an object between its teardown and its re-initialisation
     (0 of 136 teardowns), so dispatches after a teardown no longer reach it.
   - Every teardown came right after an IRQ 36 dispatch ended: in 104 of 136 on the other CPU,
     in 32 on the same CPU.
   - No teardown fell inside another CPU's copy-to-call window.
   - All 8 runs wrote both JPGs without an Oops.
5. **[I] Explanation of E0823's db1 Oops** (build `84c59738`; the av-cam code involved is
   the same on every build, since only QEMU models differ). A dispatch copied `0x642b7878`'s delegate. Before
   the dispatch called it, another CPU tore the object down. The call then read `+0x48 = 0`.
   This matches the Oops (`this = 0x642b7878`, fault on `ldr r3, [r6]` with `r6 = +0x48 = 0`).
   - It is a race in the firmware's own locking.
   - [I] On the camera the window is the few instructions between the unlock and the call.
   - [C] Under `-icount`, QEMU runs all vCPUs on one thread in turn, and a turn can last up to
     100 ms of virtual time.
   - [I] So a vCPU paused between the unlock and the call gives another vCPU time to run the
     whole teardown. This would explain why the Oops shows up in emulation at all, and why
     rarely: 1 in 31 double-press runs so far.
6. **No emulator change is made.** The race is in av-cam. Changing interrupt timing in a model
   to hide it would be a workaround without a hardware basis.

## 1. Inputs and tools

| item | value |
| --- | --- |
| build | `98269e3d…` (`main` `d2eadce5` + E0822), the E0823 final build |
| recipe | E0823 still recipe; plan: E0823 double press |
| av-cam | ILCE-7RM4A 1.13 `av-cam.bin` from the run directory, loaded at `0x635c6000` (found by matching a live `memsave` dump of `0x63d0d000`) |
| disassembly | capstone (Thumb) on that file |
| plugin | new `emulators/qemu-a6400/tools/avcam_irq36_delegate_watch.c`: passive, reads registers and memory and writes nothing |
| analysis | new `emulators/qemu-a6400/tools/avcam_irq36_racecheck.py` |

## 2. Code [C]

**IRQ 36 handler `0x63d160ca`.** It reads two words from the CamPig block at `0xF3000000`:
- `T = 0x63d15ae8(base)`;
- `S = 0x63d15af0(base)`.

If `S` is non-zero, the handler acknowledges it and passes `S | 0x20000000` to `0x6377b1e0`.
If `T` is non-zero, it acknowledges it, calls `0x6377b3cc(base, 0, T)` and tail-calls the
dispatcher `0x6377b020(T | 0x20000000)`. This is the shape E1963 decoded for the ILCE-6400
(`0x6375af1c`).

**Dispatcher `0x6377b020`:**

```
6377b040 movs r0, #0x13 ; bl 0x635e27e8       ; lock 0x13
6377b04c ... 6377b084                         ; for each table entry (stride 0x18):
                                              ;   if (mask & entry.mask) == entry.mask,
                                              ;   copy the 20-byte function object to sp
6377b086 movs r0, #0x13 ; bl 0x635e2804       ; unlock 0x13
6377b090 ... 6377b0a0                         ; call each copy (0x63d15a50 -> 0x63d15a32)
```

The copies are called after the unlock. A copy of a pointer-to-member delegate goes through the
thunk `0x63d0ddba` to `0x63d0ef0c`, which loads `this->+0x48` and calls virtual slot 3 on it
(E0823 sec. 2.2).

**Teardown.** Inside lock `0x13` (`0x637772c4`):

- it zeroes `+0x80`, `+0x84` and `+0x88`;
- it calls `0x63d0e67c(this, 1)`;
- it releases and zeroes `+0x04` through `+0x20` and `+0x48`; the `+0x48` store is at
  `0x63777346`;
- it unlocks at `0x6377734a`.

Afterwards `0x63776770..0x6377679c` zero the fields from `+0x14` to `+0x48`, `+0x80..+0x88`,
`+0x90` and `+0x97`, and an initialiser stores the new
`+0x48`. With `any=1` the plugin's write watch on `0x642b78c0` (`0x642b7878 + 0x48`) shows
the pairs of clears and the store, sometimes on different CPUs. One example from dwa1:

| event | CPU | store | value |
| --- | --- | --- | --- |
| 6383 | 2 | `0x63777346` | 0 |
| 6384 | 3 | `0x6377678a` | 0 |
| 6385 | 3 | `0x63d0d776` | `0x641862b4` |

## 3. Measurements [C]

| runs | plugin | Oops | files |
| --- | --- | --- | --- |
| dw1–dw6 | delegate, store and IRQ hooks | 0 | 2 JPGs each |
| dwa1, dwa2 | the same, plus `any=1` (every kernel/av-cam store checked against the watch address) | 0 | 2 each |
| dx1–dx8 | the same as dw, plus dispatcher copy/done and teardown hooks | 0 | 2 each |

In dx1–dx8:

- 9,791 to 10,444 dispatches per run. 3,575 dispatches in dx1 copied 1 delegate and 6,532
  copied 2.
- All 52,606 entries to `0x63d0ef0c` fall between a DCOPY and the following DDONE on the same
  CPU, so the method is reached only through this dispatcher.
- 17 teardowns per run: 10 of `0x642b6bb8` and 7 of `0x642b7878`.
- `avcam_irq36_racecheck.py`: no teardown inside another CPU's DCOPY–DDONE window, and 0 calls
  that used a copy taken before a teardown.
- 136 teardowns in total; after none of them was the method called on the torn-down object
  before its `+0x48` was set again.
- The plugin event just before each of the 136 teardowns is a dispatch end (DDONE): on the
  other CPU in 104 (teardown on CPU 3 after a dispatch on CPU 2), on the same CPU in 32 (both on
  CPU 2). [I] The teardown is triggered by an IRQ 36 callback.
- Every IRQ 36 in dx1 read `T = 0x0c000000` (6,487 events).

The plugin observes only, but its callbacks slow the guest. The 16 instrumented runs are
therefore not a clean measurement of the Oops rate. With them, the E0823 double-press tally
is 1 Oops in 31 runs.

## 4. QEMU scheduling under `-icount` [C]

- `accel/tcg/tcg-all.c:198` (QEMU 11.1.3) rejects MTTCG with `icount` ("No MTTCG when icount
  is enabled"), so every vCPU runs on one host thread in round-robin.
- The round-robin kick timer forces a switch every `TCG_KICK_PERIOD` =
  `NANOSECONDS_PER_SECOND / 10` of virtual time (`accel/tcg/tcg-accel-ops-rr.h:13`); vCPUs
  also switch when they halt or exit.

[I] A switch between the dispatcher's unlock and its first call leaves the IRQ vCPU stopped
while the others run. A teardown waiting on lock `0x13` can then run to completion. On the
camera both CPUs run at once, the window is a few instructions, and the teardown must first
get through its earlier steps before it reaches `+0x48`.

## 5. Limits

- The Oops was not reproduced with the plugin attached (0 of 16). The race is inferred from
  the code, from the one Oops, and from the absence of any other path that calls the method
  with `+0x48 = 0` (0 calls between teardown and re-initialisation in 136 teardowns).
- That a vCPU switch fell inside the window in db1 is not observed. The plugin has no
  virtual-clock timestamps.
- Whether the camera can hit the same race was not examined.
- `0x63d0e67c(this, 1)` is assumed to be what stops later dispatches from reaching the object
  [A]. Only its effect (no later calls) is measured.
