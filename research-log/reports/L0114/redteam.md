VERDICT: UPHELD WITH CORRECTION: the five-offset ZERO window returns the same value as the catch-all for every access size, so guest-visible reads are unchanged by code; the final-state equality is still unmeasured and needs the oracle score. Correction: the header comment still describes +0x0/+0x4/+0x11008 as RF and the rule comments say "dropped" (writes are stored in regs, unobservable). Evidence (rt_check.txt):
1. main maps cxd90045.unmodelled at 0xF0000000 size 0x08000000, priority -1000 (create_unimplemented_device); unimp_read returns 0 for any size (loop/builds/qemu-v11.1.3-pristine/hw/misc/unimp.c).
2. f292_read returns regs only for RF rows; ZERO and unlisted offsets fall through to v=0 with the same size mask, so every size yields 0 (sony_a6400.c f292_read).
3. f022 table has 5 rows (0x0, 0x4, 0x11008, 0x11080, 0x11084), all CXD90045_F292_ZERO, no RF row.
4. Unruled offsets in the window still call cxd90045_f292_log_unlisted for read and write (no blanket default); the lead's negative control logs 0xF0225000.
5. No other mapping starts inside 0xF0220000..0xF023FFFF; DWC3 (0xF020C000+0x4000) and XDMAC0/1 (0xF0000000/0xF0010000, size 0x10000) end below it.
6. f292_create maps the window at -600, above the catch-all (-1000), so the window answers.
7. Comment check: "(RF, the last value written reads back)" in the block header is stale against the ZERO rows (flagged, not corrected).
8. Comment check: "write-only, dropped" for +0x11080/+0x11084 is observational; f292_write still stores the value (flagged).
9. Comment check: "non-deterministic in L0112 (F-0112)" matches loop/findings/F-0112.md.
10. Substance caveat: F-0106 records +0/+4/+0x11008 as read-modify-write (driver reads back 0x40C and 0x300); ZERO returns 0 there, the same as the certified baseline, so this is "no change", not a model of those registers. Logged pairs disappear from -d unimp, which is a coverage-accounting change, not a behaviour change.
Rerun request: none. Final-state equality needs the oracle score of loop/scratch/L0114/request.json.
