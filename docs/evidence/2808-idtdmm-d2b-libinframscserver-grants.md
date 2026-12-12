# E2808 - libInfraMscServer.so's own AllocUnitNew builder and unit 0x190800 (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0876 cites `0x190800` with three call sites to
`MassStorageServer::UsbSyncAllocPhysBuffer` in `libInfraMscServer.so`.
[E2771](2771-idtdmm-d2b-further-userspace-dmm-builders.md) did not list that
function as a builder. It is one.

## Inputs

As in E2800 and E2805: ILCE-6400 2.00 `libInfraMscServer.so` (read with
`tools.research.dmm_userspace_consumers.load_elf`) and the seven-binary VM.
Neither is committed.

## The builder `UsbSyncAllocPhysBuffer(id, unit, ...)` (`0x76e8`, exported; checked by the test)

It takes an `osal_valloc_msg_wait` buffer of 0x18 bytes. It reaches the stores
below only when that call returned 0 (`mov sb, r0; cmp r0, #0; bne`), so `sb`
is 0 there. It then fills the buffer:

| Offset | Value | Instruction |
| --- | --- | --- |
| `+0` | opcode 1 | `movs r3, #1; strh r3, [r0]` |
| `+4` | the unit (`r1`, kept in `r8`) | `str.w r8, [r0, #4]` |
| `+8` | 0 | `str.w sb, [r0, #8]` |
| `+0xc` | -1 | `str.w fp, [r0, #0xc]` |
| `+0x14` | 0 | `strh.w sb, [r0, #0x14]` |
| `+0x16` | mode 1 | `strh r3, [r0, #0x16]` |

It sends the message with `osal_snd_msg` and waits in `osal_rcv_msg_tmo`. Both
the allocation and the send take their queue from the word at `0x77f8`, which
holds `0x0061003c`, `dmm.ko`'s queue.

## Call sites

The test found two call sites through the PLT entry `0x3cec`. Both load
`0x190800` into `r1` from a literal (`0x6c10` → `0x6c14`; `0x6c8a` → `0x6c92`).
Nothing writes `r1` between the load and the call. E0876 counted three sites;
the test checks the two whose unit is this one.

## Tools

- **Replay:** E2800's `_send`. av-cam `0x63a7d834` sends the unit, once as av-cam builds the message and once with the library's fields written into it just before the send. The library's code is not executed.
- **Test:** `tests/test_idtdmm_d2b_libinframscserver_grants.py` (new, 3 tests, about 1 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_libinframscserver_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

Both runs give status `0x8001` and one extent: PA `0x1A000000`, `0x80000` B.
There are no ORIL slot stub hits.

## Contract (1 unit, `SPEC_READY`)

When `UsbSyncAllocPhysBuffer` is called with `0x190800`, the original `dmm.ko`
grants one extent of `0x80000` B. That size is the unit's allocation budget.
As in E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Message-equivalent replay.** The library is not executed. The test shows that its fields do not change the grant.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`0x190800` goes from `DECOMPILED` to `SPEC_READY`. D2B goes from 76.56% to
76.63%. The overall maturity goes from 77.52% to 77.58% (624 items: 82
LOCATED, 196 DECOMPILED, 346 SPEC_READY). That figure assumes E2783–E2807 are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

Other exported user-space functions that build AllocUnitNew and that E2771's
rule missed.
