# Session 28, phase C: OpenGate7M3 (Kit 2 v19 pack) in QEMU sony-a7m3 [E]

Pack: build/opengate-v19 (MLV2.TAR 671c8da5..., libJit 76dfbbb7...); QEMU card drops MovieNR/MenuTouchFull only
(menu page 2 does not redraw in QEMU). RAM install via console: INSTALLED, PERSISTENT_UNCHANGED.
XAVC S 4K 24p 60M, Slot 2, Guard On, DFE log Every start. One cold boot per mode: the QEMU UI stops answering
after a REC stop. No clip file is written (MOVIE_CODEC_HLE); sizes come from TCG probes.

| mode | bytes | DFE 1520 / 1524 | APL 1354 low half | SGC0 tail | OPEN / fmtd / AVC | crash |
|---|---|---|---|---|---|---|
| stock | 0 | 03430D6C / 27B | 0DB1 | 344/6B6 | 3840x2160 | yes, S-Ele NULL 0x639357b0 (no guard) |
| Probe | 0 (73 RO maps) | - | - | - | - | no |
| C | 629 | 03430D6C / 27B | 0DB1 (1354 hi 2FB->27A, 2354 hi 332->291) | = stock | 3840x2160 | no |
| A3 | 253 | 03360E00 / 27B | 0E45 (+148) | 337/700 | 3840x2160 | no |
| A1 | 404 | 02C20FDC / 27B | 1021 (+624) | +0x24=0x20 | 3840x2160; encoder input H/V 0F00/0870 | no |
| B | 521 + libmpr | 02C20FDC / 27B | 1021 (+624) | as A1 | **3456x2304** (OPEN, fmtd, AVC, is4k) | no |

Run dirs: ~/a7m3-runs/p28d-* (stock, Probe), p28e-* (C), p28a3-*, p28a1-*, p28b-* (marks.txt, an.txt, oglog-*.txt).
Scripts: qemu/runmode.sh, an28.py, rec28.sh, oglog.sh, feed28.sh, setup4k.sh, wiz28.sh.

## Item 6: dev tbb[0] patch (packs/a7m3-fw404-opengate-test-pack-alex, OpenGate.mod) [E]
Run p28dev: `OG7M3_ON r=w seen=00001b14 ok=1`. 4K 24p REC: DFE 1520/1524, APL rows, SGC0, OPEN/fmtd/AVC are all
identical to stock (3840x2160); the S-Ele NULL crash follows as in stock (the mod sets no guard). The camera-measured
X x1.185 crop is not visible at these probe points: it acts later in the YC/resize path, which these probes do not
cover, and the QEMU live view is a test pattern. Not reproduced in QEMU.
