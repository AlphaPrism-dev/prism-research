# E2781 · DMM handle release after ILCE-7C and ILCE-7M3 still capture

2026-12-09. Both targets recorded a JPEG. Across the four original post-capture traces, five of 2,147 successful target allocations lacked an observed final release. ILCE-7M3 4.04 saved a 6000 × 4000 JPEG and two restores paired 699 and 684 target allocations to their final extent releases. On QEMU `sony-a7c`, stock ILCE-7C 2.03 saved a new JPEG. After the file was already present on the saved SD, two independent restores traced 380 and 379 allocations of unit `0xE0B00` through release of the same handle and its extent. All 255 and 254 observed `sds_face_mem` returns, respectively, belong to those complete lifetimes. These are post-capture frame-processing buffers. The experiment does not identify the JPEG encoder's storage.

The [paired-handle table](../idtdmm-map/f02-post-capture-releases.tsv) lists all 2,142 matched lifetimes. Columns after the handle are one-based lines in the corresponding original JSONL. A blank face-return column denotes another caller. Table SHA-256 `f9be33094397cdf230e439881de7d3f604dc5ef9adeddbe69ec543cbc7eb0afb`.

## Establishing the capture boundary

The parallel `qemu-a7c:F2` record E0892 (commit `9b3c3c530b509505102a822b9ebb2165fbd9f169`) reports closed-card JPEG, ARW and XAVC S output. That investigation found that enabling the existing DFS clock-switch model from boot, selecting the two-second self-timer, and reinserting a blank card after restore allowed the recorder to complete. Its independently reopened idle card contained the private media database and no DCIM. We repeated the shutter arm with the launcher at `280ce3016`, the existing QEMU binary and synthetic bars. The earlier [E2780 shutter attempt](2780-dmm-package-matrices-and-a7c-shutter-control.md) used a different snapshot and ended with event `0x206` pending.

1. Boot the 7C package with `RECIPE=ilce_7c DFS_CONTROL=1 EXTRA=norandmaps` and `-icount shift=0,sleep=on`. From the shooting screen choose Fn → Drive Mode → Self-timer(Single): 2 Sec. Start from private eMMC and SD copies of the paired `verified-two` snapshot at 46.172 guest seconds. Keep the recipe's still-capture, CAIF, lens and codec models.
2. Use QMP to eject `pcie-sd0` and insert a new qcow2 overlay of the blank 4 GiB MBR/FAT32 card 14 host seconds later. Wait 37 seconds, send Return and wait 12 seconds. Press S1 (qcode `s`), add S2 (`spc`) after eight seconds, release S2 after ten seconds and release S1 two seconds later. Wait 148 seconds, run guest `sync` over UART and verify the completion marker. This entire run used no GDB, stepping or TCG plugin.
3. Save both devices together with HMP `savevm post-still`. The first monitor connection timed out waiting for the reply. A fresh connection's `info snapshots` listed the snapshot on **all disks** at 118.718 guest seconds with 207 MiB of VM state. Quit QEMU. Check both overlays with `qemu-img snapshot -l`.
4. Independently export the closed card head and the saved SD state with `qemu-img convert -O raw CARD HEAD.img` and `qemu-img convert -l post-still -O raw CARD SNAP.img`. Use `mdir -/ -b` and `mcopy -s` at FAT offset 4,194,304. The blank backing had no DCIM. For the two exports, `tools.research.qemu_media.verify_photo` verified the new JPEG and its reopened digest. Pillow fully decoded the snapshot export and read the EXIF.

Both exports contained `DCIM/100MSDCF/DSC00001.JPG`, 799,297 bytes, 6000 × 4000, make `SONY`, model `ILCE-7C`, SHA-256 `337478c77e744f0f24fedad28e9e9312a22069042974cb2f7055291f29cf4be9`. All allocator observations below start from this saved VM and SD state.

## Matching the original allocator and release paths

Restore `LOADVM=post-still` with a private copy of the saved SD and eMMC per arm. Use the same machine and `-icount`, query the module base over UART, wait 24 host seconds, attempt a second uptime/sync query and quit. The first query returned the expected base. The second UART query yielded no parsed reply. The repeat and observer-free control also saved the original ULOG ring with HMP `pmemsave 0x03085000 0x478000 LOG` before quit. Neither image production nor the proof of full release depends on the second UART query.

The original module's ELF symbols, ARM instructions and relocations were checked against the package hash. Guest sysfs reported `dmm.ko .text = 0x5f0c9000`. Guest kallsyms on the preparatory restore independently located `dmm_unit_ctrl_Alloc` at `0x5f0d2b08` and `dmm_unit_ctrl_Free` at `0x5f0d1cbc`. The table gives TCG virtual instruction probes and the sampled values, in execution order for one complete face allocation. Module offsets are relative to that text base. Multi-byte data reads are little-endian.

| Probe | What was checked | Trace A line and observation |
| --- | --- | --- |
| av-cam `0x6396ff2a` | Face caller, requested unit in r1 | 1 · `0xE0B00` |
| module `+0x658c` | Return from Alloc, r0 = 0, unit at [r4+0x10], 16-bit output at [r5+4] | 4 · handle `0x9417` |
| av-cam `0x6396ff2e` | Zero return and object at [sp+0x224], including handle and unit | 6 · bytes `17940101000b0e00` |
| module `+0x8cbc`, `+0x8d0c` | Free entry r0, then generation-checked handle r5 and original record type at [r3+0xb18] | 18–19 · `0x9417`, unit `0xE0B00` |
| module `+0x8d4c`, `+0x8d9c` | Record halfword at [r2+4] cleared and original FreeExtent returned zero | 20–21 · state 0, result 0 |
| module `+0x8e94`, `+0x5c00` | Actual Free return and FreeUnitHdlr's return from that call, request handle at [r6+0xe] | 22–23 · both zero, `0x9417` |

The TCG arguments below give the exact address and memory reads on the measured 7C load. Set `TRACE_SO` to the pinned plugin and `OUT` to a new run directory. Append the final argument to the launcher for the two instrumented restores.

```sh
opts='probe=face:0x6396ff2a,probe=face_ret:0x6396ff2e,deref=face_ret:r13+0x224:8'
opts="$opts,probe=wrap:0x63987502,deref=wrap:r4+0:8"
opts="$opts,probe=alloc_reply:0x5f0cf58c,deref=alloc_reply:r4+0x10:4,deref=alloc_reply:r5+4:2"
opts="$opts,probe=free_reply:0x5f0cec00,deref=free_reply:r6+0xe:2"
opts="$opts,probe=matched:0x5f0d1d0c,deref=matched:r3+0xb18:4"
opts="$opts,probe=cleared:0x5f0d1d4c,deref=cleared:r2+4:2,probe=extent:0x5f0d1d9c"
opts="$opts,probe=alloc:0x5f0d2b08,probe=alloc_out:0x5f0d2dc4,deref=alloc_out:r3+0:2"
opts="$opts,probe=free:0x5f0d1cbc,probe=free_out:0x5f0d1e94"
QEMU_EXTRA="$QEMU_EXTRA -plugin $TRACE_SO,$opts,out=$OUT/events.jsonl,max_events=200000"
```

Pair each successful allocation with the subsequent final release of the full 16-bit handle. Verify the original unit, record index and state address, the same Free stack frame through FreeExtent, the outer frame on return, and the caller's request handle. The callbacks may cross CPUs. Consume each allocation once and check for reuse while outstanding. A zero return on a reference drop can precede the final extent release, so counting successful Free calls alone overstates the result.

| Post-still observation | Trace A | Independent restore B |
| --- | ---: | ---: |
| Probe events, cap 200,000 | 6,614 | 6,609 |
| Successful `0xE0B00` allocation replies | 381 | 380 |
| Same-handle final extent releases paired to those allocations | 380 | 379 |
| Face returns with final release / all observed face returns | 255 / 255 | 254 / 254 |
| Final releases whose allocation precedes the observation | 2 | 2 |
| Allocations without an observed final extent release | 1 | 1 |

In each replay the last unmatched handle was `0x18ed` from another caller. Free returned zero for that handle without taking the extent-release path in the observation window. No process-wide leak or universal release guarantee follows. Each of the captured, repeated and plugin-free ULOG samples began with `ULOG`, contained `DSC00001.JPG` and had zero case-insensitive matches for `ERR_DMM`, `0xe0b00` and `Can't get sds face mem`.

## Replay identities

| Input or local receipt | SHA-256 |
| --- | --- |
| 7C package manifest | `b9642312fe4e95931eae04ce89b19ace8cf1dd04b04f2757fcb3028b8c994af6` |
| QEMU 11.1.3 / v7 TCG plugin | `8479d08c1a0674ad0fbcf905a1120f09ed3faffaa35539432839b9e2b17b3463` / `625ee97b9eb23b4e423f11a1c7004790070d099cb9a27fa46c2d32e730cb35c6` |
| dmm.ko / av-cam.bin | `9c32df85c8f5d5fe56fd7c4b930f1f8ee27085d1a3c2b313668765d846ab04ba` / `0c77df5708ce672306a431ec26f4bce41765598b487402fe32eb887f3169c3b9` |
| Blank SD | `8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2` |
| Source verified-two eMMC / SD | `ad86f8b1912ca40f6541430826751c993f665fdaa5ff7f7fe3a4ddf9c71d1fde` / `954aace8930b89f2c108f38df95e0829af695a4a05b78d8c8263d893d479be95` |
| Recorded post-still eMMC / SD | `8614657259bb1ab8a9eb860f60e2c172cfde4eb95c430fc71c481bc971979848` / `6331532990e7af6c2e1faa829d4591eb1f3eb6b2bd4b9325d8126d3979a15626` |
| Uncompressed JSONL A / B | `85536779c9745afad79d512e05e980e4c8cbfecfb4eaa79572656d8c1c97558a` / `a687815b9af0f0c2a21844c5b6be7856a06e517527e88f2ebe9f55dcbae1d4a4` |
| Paired TSV A / B | `5029544de4476d7e241f07ace54bfe1f8038c386dd2ba8da2b8cce704e40cce4` / `f8ba4401b13a56b7ae1bd0b63a5257e49ea2f71d13151f6b68d8579bb650b890` |
| Final ULOG B / plugin-free | `a83520af76d67568576c90a60ddcd1c99876200df8ca82b3d3c169a6c4dade67` / `faadb0aec0ffdbfee1d3fb0914e69a8f9c9fa5df82421dc9bb8d801c339a3e5c` |

## ILCE-7M3 4.04 capture controls

The Sony Windows 4.04 updater matched E0477 SHA-256 `8c356688a70946a855191e99fd4d9096a5c3d4263f3f11065605eaea45639d57`. We used the offline cabinet and DAT extraction described in E2780 and built the inputs with `python -m tools.research.qemu_packaged_inputs --body ilce_7m3 UNPACKED INPUTS`. The manifest SHA-256 was `f3fb538813ef23b40f4939fe798cfa24c1b96f7a789c6647326256554ebdbde7`. The original av-cam, kernel and DMM module matched E0830 and E0864. These experiments used the same QEMU binary and blank SD backing as the 7C runs.

Two observer-free boots with `RECIPE=ilce_7m3`, PCI media at `pcie-sd0`, and the FE50F18 or no-lens option reached the shooting screen. After SD reinsertion, shutter and sync, both closed fresh cards had no visible or hidden files. The next boot used the E0805 native MMC0 slot. We omitted the empty `pcie-sd0` drive from the run-local launch arguments so that only `a6400-sd` claimed its card-detect bit. In the private launcher copy, change the 7M3 recipe loop from `for slot in 0 1; do` to `for slot in 1; do` and keep the emulator resource directory pointing at the original launcher directory. Supply `-drive if=none,id=a6400-sd,file=$CARD,format=qcow2` for the native slot when restoring the file-bearing card. We inserted a private qcow2 over QMP. The firmware created its AVF_INFO, AVCHD and M4ROOT databases. With recording priority still set to Slot 1, the HUD showed an orange slot icon and dashes. Selecting **Setup 6 → Rec. Media Settings → Prioritize Rec. Media → Slot 2** produced a white Slot 2 icon and **440** remaining stills on this card. E0866's physical observation also associates MMC0 with slot 2.

For the first native-card capture arm, start the 7M3 recipe with the E2781 7C capture options plus `DFE_SENSOR=1 DFE_PATH_END=1`, the native card and FE50F18. On the shooting screen, Left opens Drive Mode. Down twice and Left select **Self-timer: 2 Sec**. Confirm with Return, save the paired VM and card, and use the same S1/S2 holds as on the 7C. Three observations establish the boundary in this configuration.

- The observer-free arm displayed **Processing...**. An observer-free extension remained on that screen at 181.26 seconds guest uptime. The initial saved card and the closed extended card both showed only the media databases. Recursive listings including hidden entries had SHA-256 `46abd076f9dcb656c55b053f6669777da8a4340af7bdea11f736ecbeed5de972`.
- An instrumented restore from the 106.941-second ready snapshot saw the original event manager receive S1 press `0x15010022`, S2 press `0x15010032` and S2 release `0x15010031`. Neither original libmpr EncodeStill nor WriteStill executed within the window. Guest mappings in that run were libObj `0x05e6e000` and libmpr `0x07295000`. The probe offsets were `+0x863f88`, `+0x85ecbc` and `+0x85ed3a`. The trace included 1,641 final releases paired to 1,643 successful target-unit allocations during the attempt. These counts do not establish a completed still.
- A separate restore probed the original av-cam logger at `0x6396abc0` and WaitCallback at `0x63918608`. It observed the 500 ms mechanical-open notification timeout and `WaitCallback Timeout Error by waiting flg pattern %x` with r1 = `0x440`. The caller for that flag was `0x6390eb57` (Thumb LR). E0801 identifies the 0x440 path as the IDT/RCRAW compressor and FOPD read. The board selects the separate DFE model when `dfe-sensor` is enabled, ahead of the still front-end model in the machine setup.

## ILCE-7M3 file-producing capture and final releases

Cold boot the same 7M3 inputs with the native MMC0 slot and the existing still front end. Use `STILL_CAPTURE=1 FE_DMAC_POLL=1 CAIF_CAPTURE_SYNC=1`, `ZMA1_STARTUP=1 ZMA1_JPEG_FILL=1 ZMA1_JPEG_DECODE=1`, the clock/reset model and `-global cxd90045-campig.iif1-model=on` as above. Leave `DFE_SENSOR` and `DFE_PATH_END` unset. Retain the recipe's IDT readback. Select Slot 2 and the two-second timer again. HMP saved the paired ready state at 30.625 guest seconds. The initial shutter attempt on this boot returned to the shooting HUD and its closed card contained only databases.

On a fresh restore of this ready state, the instrumented shutter arm waited two host seconds, pressed S1 for eight seconds before S2, held both for ten seconds, released S2 and released S1 two seconds later. After 95 more host seconds it synced and saved `end-replay` at guest clock 70.057 s. The logger trace reached original `MprIf::WriteStill` once, and the stock recorder wrote **DCIM/100MSDCF/DSC00001.JPG**. Independent FAT exports of the closed head and named snapshot gave the same SHA-256, `4b95ade7e00138aaa7e3bdba30dae50f38aa7fe411e6c469d420f271f75b0ec0`. Both the 6000 × 4000 main image and the 1616 × 1080 secondary image decoded. EXIF was `SONY / ILCE-7M3`. The 819,200-byte file includes trailing padding after the final JPEG end marker. A separate plugin-free restore with the same nominal shutter holds produced only the databases by 72.976 guest seconds. Two more restores without a debugger or plugin independently produced a JPEG. In the first, wait 6 host seconds after restore, hold S1 for 12 seconds before adding S2, hold both for 16 seconds, then release S1 three seconds after S2. In the other, use 3, 6, 12 and 2 seconds respectively. The first shutter attempt in each run wrote the file. SHA-256 after two FAT exports per arm was `b8c25746a05e7c6f803f1a313ffda767c89166cda99c2791f3ecd2a9a5e8ca47` and `37352b5bed8467d5f88fdf7af66644d396a521df8866eb35c4d649e3d543f2bb`. Both had the same model, dimensions and decoded secondary image as the traced capture. Exporting the ready card directly with `qemu-img convert -l slot2-ready` confirmed it contained only databases. Shutter admission varied between replays.

Two restores from the **file-bearing** VM and SD checked `/sys/module/dmm/sections/.text = 0x5f0c7000`, sampled the allocator for a further 26 host seconds before a UART query, and saved ULOG. The 7M3 module has different offsets and register assignments from the 7C. Use the same TCG option syntax with the following probes.

| Probe | 7M3 PC or module offset | Registers or memory |
| --- | --- | --- |
| Face call / return | `0x6395751e` / `0x63957522` | r1 requested unit, r0 return, [sp+0x224:8] object |
| Alloc reply | `+0x63ec` | r0 status, [r4+0x10:4] unit, [r5+4:2] handle |
| Free entry / matched generation | `+0x8b1c` / `+0x8b6c` | r0 entry handle, r4 matched handle, r5 index, [r3+0xb18:4] unit |
| Cleared state / FreeExtent return | `+0x8ba8` / `+0x8be0` | [r2+4:2] state, r5 index, r0 extent result |
| Free return / caller reply | `+0x8cc8` / `+0x5a64` | r0 at both PCs and [r6+0xe:2] request handle |

| Post-still observation | Trace A | Independent restore B |
| --- | ---: | ---: |
| Probe events, cap 200,000 | 6,999 | 6,850 |
| Successful target-unit allocation replies | 700 | 686 |
| Paired final extent releases | 699 | 684 |
| Face returns with final release / all observed face returns | 467 / 467 | 457 / 457 |
| Final releases whose allocation precedes the observation | 1 | 1 |
| Allocations without an observed final extent release | 1 | 2 |

For example, lines 1–9 of trace A show `0x8c47` allocated, returned in the face object (`478c0101000b0e00`), passed to Free, matched to record `0x447` of type `0xE0B00`, and cleared at `0x5f1c466c`. FreeExtent, Free and the caller's reply for `0x8c47` all returned zero. Both post-capture ULOG samples contained the JPEG filename and zero matches for the three DMM error strings used on the 7C.

| 7M3 receipt | SHA-256 |
| --- | --- |
| Source eMMC / SD containing the 30.625 s ready snapshot | `2c0f0a2ef00afd2c724cf9eb0178f2d9a14b3a445f4c6707767604c30fbc1f6d` / `f38180e358aa129b2b44f9184a97d32d25766fce6da8c3958d1db894716dfe15` |
| File-producing shutter trace / closed FAT listing | `41554262833c8000e77a9e6c7324e91349a9d81627a88371a3f5f74b6fcd3e32` / `9fed7c6d26140f2241181d3fe870d5f1865dc01e5e6742a886569f05d46ef9ad` |
| Post-still eMMC / SD used for both restores | `3d0e3b639dbdf3dfc421e343aaff655068a74566e0beb48b7e09d4b42c275e50` / `963c49cbd55ee9479d045b4756a5602d790e1523adcdcdd030f067b5f0dd83ce` |
| Post-still JSONL A / B | `ea3388bfae233cd34c735535cac86cb82fe7f51c41a0f4a27e7899f9bdafeabb` / `d94b05aaeb7591337d787825f248989a4920dd6d0b0c608e8ba8e929317eb955` |
| Paired TSV A / B | `f316cef1deabeaa8966dcb05c25535ec7dd1088e308a1d570112d6d854edc931` / `88152b30e02aa9989c00f2dbb5f6f19880fc503d0549286ec190969fcba8ee58` |
| Post-still ULOG A / B | `0f234c7f32854b28562da451606bb9852f469407aa1221d0799c364c27dacfd8` / `dc1506f27706559ee8be95ce419fb0a459217ef6487734647f02c6deb4c07d9c` |

E0796 and E0864 establish the earlier failing and healthy live-view contracts. The original traces leave five lifetimes open at their endpoints. The earlier completion verdict is withdrawn. Physical capture, global pool leak freedom and deterministic shutter admission are outside this measurement.

## Following the five open allocations

The original four traces ended after 2,142 of 2,147 successful allocations had reached a final same-handle release. All five outstanding allocations came from callers other than the observed face returns. Endpoint censoring leaves their disposition unknown. The original table above retains those boundaries.

### 7M3 snapshot continuations

Each original 7M3 trace saved its own paired VM and SD snapshot named `end-replay` shortly before QEMU quit. Restore each arm's **own** eMMC and card, with the original 7M3 launcher and probe list above. From the restored monitor issue `query-status`, allow 34 host seconds and quit. Snapshot A was saved at guest time 85.602 s and B at 85.291 s. Compare the new trace prefix with the original suffix using (probe ID, instruction address, SP, r0, ordered list of dereferenced addresses and bytes). Count the matching suffix once. The entire continuation prefix aligned in exactly one place up to the original endpoint, despite differences in CPU scheduling.

| Arm | Original lines overlapping the continuation | Original allocation and handle | Continuation Free through caller reply |
| --- | --- | --- | --- |
| A | 6964–6999 (36 events) | 6970, `0x12be` | 46–51 |
| B | 6821–6850 (30 events) | 6820, `0x12ae` | 39–44 |
| B | 6821–6850 (30 events) | 6850, `0x12ac` | 69–74 |

Each sequence contains Free entry, a generation/type match, a cleared record, successful FreeExtent, Free and caller returns. No intervening allocation reused the handle. The original 7M3 cohorts therefore reached final release for **700/700 and 686/686** allocations when followed across their snapshots. Later allocations first seen in the continuations form a different cohort. The original 7C arms saved only their starting state. Neither arm captured a final release of its `0x18ed` allocation (line 6165; reference drop at 6171–6174).

| Input or continuation receipt | SHA-256 |
| --- | --- |
| A eMMC / card | `b0225c98092626e35683fceb6321f964f39bc933bf9ce07cc6634fbf29780f84` / `47f05d09e89b268d1707ad179639becb6f7148ef7756986c3e8c3ef2e914e978` |
| B eMMC / card | `0ee7ee31e4825c51aee41396c2ffb2d276a485c79de03a00b6bccba2ca8b3368` / `705937e3dd7699d5e7a9b4b6b0986ae8f98bef9f8298e6820d9aa4fbb7b9ce75` |
| A / B continuation JSONL | `347b272a03bd25012873dcec56a946965fefac4c90bad18d5cb169807b1b4cb0` / `d76d1eab86ce1dfae7044ee2ee841f0e110f3a80668d9317f51b49d8ddb91ea8` |

### 7C retained record at automatic power-off

Two fresh restores of the JPEG-bearing `post-still` snapshot reproduced the same allocation at event 6165 and its reference drop at 6171–6174. In each run, wait 60 host seconds, QMP `stop`, record the trace line count and HMP `savevm at-idle`. The save reply timed out, but independent `info snapshots` showed the paired snapshot on all disks. While paused, HMP `x /8wx 0x5f182290` read the record address sampled by the matching Free probe. Issue `cont`. Hold the shutter half-press (arm S) or the power key (arm P) for two seconds, wait 30 seconds, hold the shutter half-press for two seconds in both arms, wait a further 30 seconds, read the record again and quit. All runs used private QEMU disks.

| Observation | Arm S | Arm P |
| --- | ---: | ---: |
| Events at pause and at quit | 6614 / 6614 | 6605 / 6605 |
| Successful allocations / final releases | 381 / 380 | 381 / 380 |
| Outstanding handle / allocation line | `0x18ed` / 6165 | `0x18ed` / 6165 |

At pause and after the wake inputs, both records began with the same four 32-bit words: `000e0b00 00001a93 06000101 00010002`. The record still had unit type `0xE0B00`, generation 6, and a nonzero state halfword of 2 at offset 12. The handle resolves to the same index (`0xed`) and generation. The identity-matched 7C module checks the count byte at type +8 on the Free path. When it exceeds one, the module decrements it and returns zero without entering FreeExtent. At both endpoints this byte was 1. No second Free for the handle appeared after the inputs. An independent 120-second idle arm also ended at 6165/6174 for this handle, with `OFF_BY_APO1` in its ULOG. These observations establish retention in the measured interval. The lifetime of the remaining reference beyond that interval is unknown.

Other controls also failed the complete-release criterion. After a playback request, each of two restores per model retained one target allocation. The final 7C control query hit a QMP deadline in both playback runs. Separate power-switch trials on both models also retained one each. A 7C playback–shooting–power cycle observed a distinct handle (`0x1841`) whose extent operation returned zero but whose Free and caller returned 3. It does not qualify as a fully successful release under the original criterion. These trials have separate allocation populations.

| Receipt | SHA-256 |
| --- | --- |
| S / P JSONL | `a597f8f8ee24826926ab0aef03c83844339eddf3ebea6eb7e529e630f308adb9` / `38d4d710ca1cb1b903b070ec47472f2efa4ef09207f5f8acc3479a00a51c2be9` |
| S / P QMP record readbacks | `2b43091578cf0905d72cd0b848abd9d0de8b6bb0ce73abd15a3bd911f7014f66` / `2c2b175308bc2a690879d50d7a18faa086c47aadce6fd887943b52a6b98b9b78` |
| Extended idle JSONL / ULOG | `5142f0d50e680ed3d9dd0b47e251f61921699739e711430c13d35e7d94f01fec` / `652efc05f5a2a6abac8cf73bbfcb0f1519bc59f89d831ef91b3aa767a22e84d5` |
| Playback–shooting–power JSONL | `a9f1e256dc117396a7de09174bb391019b7ccfe94e591cc351e06c17517a6901` |

Across the four **original** allocation cohorts, matching the 7M3 continuations gives **2,145/2,147**. The 7C work remains open pending an observed final release by the remaining holder across a verified firmware transition.
