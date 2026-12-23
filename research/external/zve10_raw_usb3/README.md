# ZV-E10 USB 3 RAW capture research code

Contributor: `qn06142`. Target: ZV-E10 firmware 2.03. This directory
preserves source files from the contributor's separate `zv-e10-re` workspace
for review alongside the [research receipt](../../../docs/evidence/external-zve10-raw-usb3/README.md).

## Contents

- `dwc3/` contains the out-of-tree DWC3 USB 3 module source, USB and UVC
  throughput clients, the framed ARW receiver, replay helper, and receiver
  tests.
- `mod/` contains ModLoaderV2 recorder-hook experiments, the RAW USB
  transport, and offline verification scripts. `PcRawTraceV2.mod` is the
  PC Only handoff used for the recovery-free live capture. The DCF routing
  candidate remains unverified on the camera.

Generated `.ko`, `.mod`, `.elf`, object files, firmware images, camera
dumps, ARW captures, and local runtime logs are intentionally excluded.

## Reproduction boundary

Build the PC Only mod from the Prism Research root with an ARM EABI toolchain
on `PATH` and a matching, locally extracted `libObj.so`:

```sh
python research/external/zve10_raw_usb3/mod/build_zve10.py --pc-remote-only --libobj /path/to/libObj.so
```

The build uses this repository's ModLoaderV2 headers, linker script and
SMOD packer, and checks the firmware library hash before packaging. It writes
`PcRawTraceV2.mod` under `artifacts/zve10-raw-usb3/`. `--pc-remote-timing`
produces the per-frame timing variant. `--pc-remote-recorder-timing` adds
recorder phase probes and is verified offline. The original hardware runs
used the contributor's build; the Prism build was replayed in Unicorn.

Use the [capture-only composite driver and pipelined receiver](dwc3/README.md#pc-only-raw-capture)
with the camera set to PC Only. Older DCF, MWF and recorder scripts preserve
the original workspace paths and may require its firmware fixtures and build
tools. Firmware libraries and private captures are not bundled.

The source includes experimental code that can replace the camera's USB gadget
driver or redirect still-image writes. Do not infer physical readiness from
the included offline tests. The captured test history and limitations are
summarized in the linked receipt.

## Snapshot

The initial snapshot was taken on 2026-12-13. It now includes the PC Only
runtime and pipelined receiver used in the later captures. See the linked
receipt for the live measurements and their limits.
