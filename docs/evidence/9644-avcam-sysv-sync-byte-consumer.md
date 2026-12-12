# E9644 — SYSV sync-byte consumer contract: what breaks when the latched byte is set

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (same image as E9631–E9643).
- **Method:** Capstone Thumb-2 disassembly (writer scan over the `0x63a1a000`–`0x63a1dfff` cluster, `artifacts/analysis/spica/scan_obj44.py`, `dis_sysv*.py`) + Unicorn 2.1.4 replays of original code (`artifacts/analysis/spica/replay_sysv_consumer.py`): consumer `0x63a1bbae` in 4 preset cases and setter `0x63a1be04` in 2 cases. Stubs recorded: notify `0x63a1c428`, helper `0x63d7092e`, log tail `0x63a1c1e4`. Read-only; no camera contact.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Byte lifecycle (inner SpicaHwAccess object, base passed in r0):** constructor `0x63a1b9ae` zeroes bytes `+0x44..+0x48` and sets `+0x34=0x1e` / `+0x38=0x27` ids; program path `0x63a1ba50` clears `+0x44/+0x45/+0x46`, sets `+0x47=1`, stores the mode into `+0x3c`, and runs the SYSV acquire with struct `{param,2,0}` (E9632). Setter `0x63a1be04(inner, val)` calls helper `0x63d7092e(inner+4, val)`, stores `val` to byte `+0x44`, and logs only on the first transition (old `+0x47==0`). Its only indexed callers, `0x63a1a26e`/`0x63a1a4ce`, pass `val=[cfg+0x68]` and call only when `[cfg+0x68]==1` and the outer latch `[outer+0x94]` is still 0 (they set it to 1); the reverse transition (`[cfg+0x68]==0` with latch set) returns error 6 via the log path — the latch is sticky one-way in those callers.
- **Consumer replay `0x63a1bbae(inner, cfg, val, page)`** (val `0xABCD1234` → `page+0x34` written in every case; return 0 in all):
  - `+0x44=1`: `page+0xb8=0`, `page+0xbc=0`, `page+0x24` bits 8/9 cleared (`0xFFFFFFFF→0xFFFFFCFF`); cfg block writes skipped (`+0x204/+0x208/+0x244/+0x248` untouched); no notify calls.
  - `+0x44=0`, `inner+0x3c=1`, `cfg+0x6c=cfg+0x70=1`: 32-word copy `cfg+0x74..` → `page+0x200..` (last word `0x1111001f` at `+0x27c` for the fake array), then `+0x204=1`, `+0x244=1`, `+0x208=0`, `+0x248=0`; no notifies.
  - `+0x44=0`, `inner+0x3c=0`, `+0x46=1`, `+0x45=0`: `+0x46` cleared, `page+0xbc=0`, two notifies `(id=+0x48 byte, …, 1)`, `page+0x28=1`.
  - `+0x44=0`, `inner+0x3c=0`, `+0x46=0`, `+0x45=1`: `+0x46` set to 1, `page+0x28=0`, one notify `(id, …, 0)`.
- **Setter replay `0x63a1be04`:** helper call `(inner+4, 1)` recorded in both cases; byte `+0x44=1` stored; log tail taken only with old `+0x47=0`, absent with `+0x47=1`.

## Answer

[I] What breaks when the latched sync byte disagrees (is set): nothing faults — the consumer returns 0 but silently suppresses its tail programming. It still writes the passed value to `page+0x34`, zeroes `page+0xb8/+0xbc`, and clears `page+0x24` bits 8/9, while skipping the cfg block copy/`+0x204`-group writes and both notify handshake calls. With the byte clear, behaviour instead branches on the programmed mode word `inner+0x3c` (cfg block writes when nonzero; `+0x46/+0x45` notify handshake writing `page+0x28` when zero). The vendor-level name of the `cfg+0x68` field that feeds the latch was not resolved (no firmware string text read); the contract above is name-free.

## Not answered here (unchanged blockers)

- **ENC_WAIT_ENCODE paired correspondence (F03):** needs a full-system QEMU run; no snapshot/inputs exist in this worktree (`emulators/qemu-a6400/inputs.local.json` absent). Not attempted.
- **Chroma location (F04):** E9636 replayed the leaves that store caller-descriptor values (frame0/frame1/sram/luma_plane slots); identifying input vs reference frames and the chroma plane layout needs descriptor-producer/frame-allocator tracing plus DMA evidence beyond those leaves. Not attempted.

## Shard update

Evidence appended (E9644) to P1A anchors `spica.unit0.pbl_clkctl`, `spica.unit0.sysv_slot`, `spica.unit1.pbl_clkctl`, `spica.unit1.sysv_slot`. No state changes; E9643's SYSV frame-clock disagreement part is answered by this record, while pbl/SYSV acquire-struct semantics beyond ids/params and the other still-open bullets stand.
