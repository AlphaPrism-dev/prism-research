# E1600028 — `#idtdmm` `D2B`: what the 101 units without a proven owner are, and what has been tried

- **Date:** 2026-12-30
- **Status:** Full-system QEMU runs and offline replay. No camera or physical USB. **No unit changes state.**
- **Test:** `tests/test_idtdmm_d2b_open_unit_census.py` (6 tests).
- **Receipt:** `docs/idtdmm-map/e1600028-open-unit-census.json`.
- **Inputs:** ILCE-6400 2.00 updater files, as in E1600020 and E2793.
- **Follows:** E1600011 (the owner audit), E1600020 to E1600027 (the live runs) and E2793 (allocation rules).

## Result

101 of D2B's 592 units have no proven owner. The original `dmm.ko` sorts them into three groups. Each unit was
requested in mode 1 on a fresh VM under rule 0 and under the six other rules av-cam can set (1, 2, 4, 5, 0xc, 0xd).

| Group | Units | Meaning |
| --- | ---: | --- |
| Refused under every rule (error −3) | 25 | A mode 1 request can never get memory on this camera. |
| Granted under rule 0 only | 28 | Memory exists in the default setup, not while av-cam has set another rule. |
| Granted under every rule | 48 | Memory exists, and nothing was found that asks for it. |

The receipt lists the units and the sizes granted.

**Live check.** 56 sessions of full-system QEMU requested 206 different units between them. All 206 are
`SPEC_READY`. None of the 101 was requested.

## What has been tried

- **Constants in code.** Every build of these numbers in `av-cam.bin`, the libraries and the USB and codec kernel
  modules was listed. Those stored outside the stack were read. They are sizes, event codes, table data or source
  line numbers for log calls.
- **Numbers stored for later use.** This pattern had hidden the owners in E1600026 and E1600027. A search for it in
  `av-cam.bin` and all libraries gave no further owner.
- **Tables.** Runs of unit numbers that contain an open unit are gamma, timing or Wi-Fi data.
- **Names.** Sony's log strings that name a DMM unit all lead to units that are already proven.
- **Camera features.** The receipt lists the features driven in QEMU and how far each got.

## Where owners could still be

- **Wi-Fi.** The emulator has no radio, so phone transfer and phone control stop at the standby screen.
- **Features that did not finish** in the emulator: panorama stitching, Multi Frame NR, movie playback,
  and MTP or Mass Storage file transfer.
- **Service and factory tools**, which these runs did not start.
- **Other cameras.** `DmmConfig.bin` is close to identical on related bodies, so some units may be left over from
  them. This is an inference.

## Assumptions and limits

- **Absence of a request is not proof that a unit is unused.** The state of each unit is unchanged for that reason.
- **Mode 1 only.** A unit can also be requested in mode 0 and opened later, as `0x14b` is (E1600027).
- **The grant test uses E2793's method**, including its declared, opt-in receive loop (E2788).
- **Emulator, not a camera**, with the opt-in stand-ins described in E1600020.
