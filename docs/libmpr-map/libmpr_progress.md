# libmpr.so research progress

- image `libmpr.so` (`12,740,352` B)
- sha256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`

**Raw overall maturity: 86.09 %**
**Curated active-denominator maturity (E9659): 90.52 %** (excluded 289 dead imports, 88 CLI/non-subsystem tags; preserved 18 E2752 imports; +0 Unicorn-verified SPEC_READY tags)

| Metric | Weight | Raw Maturity | Raw Denom | Excluded | Active Denom | Curated Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 90.00 % | 12 | 0 | 12 | 90.00 % |
| Exported C++ API | 20% | 92.45 % | 3,020 | 0 | 3,020 | 92.45 % |
| `[TAG]` Subsystems | 15% | 88.06 % | 998 | 88 | 910 | 94.15 % |
| `.ARM.exidx` Functions | 30% | 84.40 % | 37,576 | 0 | 37,576 | 84.40 % |
| External `UND` Imports | 20% | 77.85 % | 586 | 289 | 297 | 95.45 % |

## Domains

| Domain | Phase | Functions | Exports | Imports | Tags | ABI | Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M1A ELF ABI, .init_array, OSAL/UIPC & logging | 1 | 168 | 171 | 61 | 4 | 5 | 83.08 % |
| M1B MprIf, MprIfMcmd, FeaIf & FeaCore API | 1 | 1,616 | 1,618 | 0 | 2 | 2 | 78.33 % |
| M1C Storage, WFS file access & DFB/CPR buffers | 1 | 120 | 124 | 178 | 3 | 1 | 78.87 % |
| M2A Sequence control, AviMMgr & MMgr state | 2 | 396 | 396 | 0 | 4 | 0 | 84.33 % |
| M2B XAVC S, MP4 muxer, tkhd/stsd & Open Gate | 2 | 10 | 11 | 3 | 13 | 2 | 91.79 % |
| M2C AVCHD, M2PS & MPEG-2 recording | 2 | 36 | 36 | 1 | 4 | 0 | 74.03 % |
| M2D MprLib, MprLibCore & encoder parameters | 2 | 45 | 45 | 11 | 27 | 1 | 85.43 % |
| M2E IFO metadata, METAMGR, chapters & XML | 2 | 170 | 170 | 5 | 4 | 1 | 75.20 % |
| M2F Playback, MON, dubbing & HDMI output | 2 | 167 | 169 | 0 | 3 | 0 | 79.71 % |
| M9R Residue: unclassified tags, exports, imports & functions | 2 | 34,848 | 280 | 327 | 934 | 0 | 85.82 % |
