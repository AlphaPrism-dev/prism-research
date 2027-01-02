# E2800006 — ILCE-7RM4 (a7R IV) gains a sourced reference profile

> Provisional evidence id `9891` — renumber to the next free slot on merge.

Date: 2026-12-18. Offline packaged firmware only: no camera, no USB, no updater executed.
This record registers an `ilce_7rm4` target profile as `docs/ADDING_A_BIONZX_CAMERA.md`
describes, using only the original a7R IV's own packaged updater (firmware 1.20). This body is
the original **ILCE-7RM4**, not the **ILCE-7RM4A** already registered in E0570; they are
different kernel builds and no value is shared between them.

## 0. What changes, in one paragraph

`ilce_7rm4` becomes a registered `STATUS_REFERENCE` profile in `src/a6400/targets/`. It gains
seven kernel symbol addresses decoded from its own `vmlinux.bin`, a `CXD90045` identity from
the package's own `config.yaml` (`crypterName: CXD90045`), and its full 17-pair stock USB id
set. Nothing is copied from the a6400, the a7 III, or the a7R IVA. Every address below is
decoded from this body's own kernel image named in section 1.

## 1. Inputs (each hash is the file that was read)

| input | SHA-256 |
| --- | --- |
| `Update_ILCE7RM4V120.exe` (updater executable, read-only) | `0eccb51bf15e8c58c8a06eac51e3ab2c88a2d4f679888d81dc3acec570e0044e` |
| `nflasha3/vmlinux.bin` (main kernel) | `a2cf963b25e69a083d97324c381dec22f920ce6438ac3cdd189725f536304ca0` |
| `config.yaml` (fwtool unpack) | `9c56e2ccce97413166a94aae8c7205df7b05ff8d1fb7066a1a38f0e3eace62e6` |
| `nflasha3/av-cam.bin` | `3bef948899700830fb9da4dce716e3197e50f990395ab6a4f42e28d1fa70827c` |

The package was unpacked with the project's documented procedure:
`tools.research.sony_updater_payload` reports the container shape, and the
`FirmwareData_ILCE7RM4V120` payload was unpacked with `fwtool.py unpack` into a fresh output
directory. Nothing was decrypted by hand, executed, or written back.

Build identity, from the banner inside `vmlinux.bin`:

```
Linux version 3.0.27_nl-rt106+ (jp10239@dic-build-scm-353)
(gcc version 4.5.1 (20181205 (Sony CE Linux 8.2.6.0)) ) #1 SMP PREEMPT RT Wed Jul 15 03:05:00 JST 2020
```

Note the toolchain: **Sony CE Linux 8.2.6.0** (2020-07-15). That is the same build generation
as the a6400 / a6100 / a6600, and older than the a7R IVA 1.13 (`8.2.7.6`, 2026-01-31, E0570).
For address work, the 8.2.6.0 bodies are the closer reference, not the a7R IVA.

Package identity, from `config.yaml`:

- `crypterName: CXD90045`
- `fdat.model: 0x91030010`, `fdat.version: '1.20'` (the a7R IVA is `0x91030003` / `1.13`)

## 2. Kernel symbols (decoded from this body's own `vmlinux.bin`)

`tools.research.decode_kernel_kallsyms` on the kernel image above (24466 symbols decoded):

| symbol | address |
| --- | --- |
| `usb_gadgetcore_ioctl` | `0x602BB810` |
| `usb_gadgetcore_register_driver` | `0x602BB5DC` |
| `usb_gadgetcore_unregister_driver` | `0x602BB52C` |
| `usb_gcw_start` | `0x602C07C4` |
| `usb_gcw_stop` | `0x602C0800` |
| `setup_req` | `0x602BC470` |
| `make_config_desc` | `0x602BEC20` |

These are exact for the `a2cf963b…` image only, not for an arbitrary boot. A resolved symbol
is presence evidence, not loadability or callability proof.

## 3. USB identity (stock, from `config.yaml` `normalUsbDescriptors`)

17 pairs, all VID `0x054C`:
`0448, 047D, 0BFE, 0BFF, 0CA7, 0CA8, 0BEE, 0BEF, 0CC9, 0CCA, 0C13, 0C14, 0D0D, 0D0E, 0D11, 0D12, 03E2`.

The a7R IVA's 18-pair set additionally carries `0D9C / 0D9D` (E0570); this body does not. No
mass-storage or PC-remote PID is claimed as observed here, because no physical USB capture of
this body exists yet — those stay unknown until a read-only probe is contributed.

## 4. Install-route scaffolding present (not exercised)

`libJiritsu.so` is present in this image and carries the literal path `/tmp/jiritsu/libJit.so`
and the `dlopen` import — the same `SET_FILE2` → `dlopen` scaffolding the a7R IVA RAM-only
install route uses (E0895 / E0901). This is a static presence observation only; nothing was
run, and the AdjustControl command map was not re-derived for 1.20.

## 5. Boundaries

- Offline packaged firmware only. No camera, USB, `/proc`, module, or memory read was
  performed. The addresses are exact for the packaged 1.20 image named above.
- `soc_verified` rests on the package's own `crypterName: CXD90045`, stronger than a model
  name and weaker than reading `/proc/cpuinfo` on the body.
- `product_code` is **unknown**: it requires a physical GetModelInfo read (as E0646 did for the
  a7R IVA), which has not been done.
- `uipc_queues` is empty: those handles are per-boot and need a live `/proc/osal/uipc` read.
- No modules are claimed; the module set was not inventoried against a live load.
- The hook addresses in `av-cam.bin` / `libmpr.so` / `libObj.so` are **not** yet mapped; those
  binaries differ from every other body and must be re-derived from this 1.20 image before any
  mod can target it.

## 6. Reproduce

```
python -m tools.research.sony_updater_payload Update_ILCE7RM4V120.exe out/payload
python tools/research/decode_kernel_kallsyms.py --input out/.../vmlinux.bin \
  --sha256 a2cf963b25e69a083d97324c381dec22f920ce6438ac3cdd189725f536304ca0 --output out/kallsyms.json
```
