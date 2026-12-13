# libmpr.so research progress

- image `libmpr.so` (`12,740,352` B)
- sha256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`

**Raw overall maturity: 98.68 %**
**Curated active-denominator maturity (E9659): 98.68 %** (excluded 289 dead imports, 88 CLI/non-subsystem tags; preserved 18 E2752 imports; +0 Unicorn-verified SPEC_READY tags)

| Metric | Weight | Raw Maturity | Raw Denom | Excluded | Active Denom | Curated Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 100.00 % | 12 | 0 | 12 | 100.00 % |
| Exported C++ API | 20% | 98.24 % | 3,020 | 0 | 3,020 | 98.24 % |
| `[TAG]` Subsystems | 15% | 100.00 % | 998 | 88 | 910 | 100.00 % |
| `.ARM.exidx` Functions | 30% | 96.79 % | 37,576 | 0 | 37,576 | 96.79 % |
| External `UND` Imports | 20% | 100.00 % | 586 | 289 | 297 | 100.00 % |

## Domains

| Domain | Phase | Functions | Exports | Imports | Tags | ABI | Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M1A ELF ABI, .init_array, OSAL/UIPC & logging | 1 | 168 | 171 | 61 | 4 | 5 | 99.22 % |
| M1B MprIf, MprIfMcmd, FeaIf & FeaCore API | 1 | 1,616 | 1,618 | 0 | 2 | 2 | 98.79 % |
| M1C Storage, WFS file access & DFB/CPR buffers | 1 | 120 | 124 | 178 | 3 | 1 | 99.81 % |
| M2A Sequence control, AviMMgr & MMgr state | 2 | 396 | 396 | 0 | 4 | 0 | 98.59 % |
| M2B XAVC S, MP4 muxer, tkhd/stsd & Open Gate | 2 | 10 | 11 | 3 | 13 | 2 | 100.00 % |
| M2C AVCHD, M2PS & MPEG-2 recording | 2 | 36 | 36 | 1 | 4 | 0 | 93.77 % |
| M2D MprLib, MprLibCore & encoder parameters | 2 | 45 | 45 | 11 | 27 | 1 | 95.04 % |
| M2E IFO metadata, METAMGR, chapters & XML | 2 | 170 | 170 | 5 | 4 | 1 | 93.60 % |
| M2F Playback, MON, dubbing & HDMI output | 2 | 167 | 169 | 0 | 3 | 0 | 97.17 % |
| M9R Residue: unclassified tags, exports, imports & functions | 2 | 34,848 | 280 | 327 | 934 | 0 | 96.80 % |
