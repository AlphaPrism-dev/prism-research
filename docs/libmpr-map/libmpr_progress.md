# libmpr.so research progress

- image `libmpr.so` (`12,740,352` B)
- sha256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`

**Raw overall maturity: 71.83 %**
**Curated active-denominator maturity (E9659): 76.05 %** (excluded 289 dead imports, 88 CLI/non-subsystem tags; preserved 18 E2752 imports; +0 Unicorn-verified SPEC_READY tags)

| Metric | Weight | Raw Maturity | Raw Denom | Excluded | Active Denom | Curated Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 80.00 % | 12 | 0 | 12 | 80.00 % |
| Exported C++ API | 20% | 77.97 % | 3,020 | 0 | 3,020 | 77.97 % |
| `[TAG]` Subsystems | 15% | 73.39 % | 998 | 88 | 910 | 78.07 % |
| `.ARM.exidx` Functions | 30% | 58.85 % | 37,576 | 0 | 37,576 | 58.85 % |
| External `UND` Imports | 20% | 77.85 % | 586 | 289 | 297 | 95.45 % |

## Domains

| Domain | Phase | Functions | Exports | Imports | Tags | ABI | Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M1A ELF ABI, .init_array, OSAL/UIPC & logging | 1 | 168 | 171 | 61 | 4 | 5 | 77.02 % |
| M1B MprIf, MprIfMcmd, FeaIf & FeaCore API | 1 | 1,616 | 1,618 | 0 | 2 | 2 | 70.54 % |
| M1C Storage, WFS file access & DFB/CPR buffers | 1 | 120 | 124 | 178 | 3 | 1 | 77.46 % |
| M2A Sequence control, AviMMgr & MMgr state | 2 | 396 | 396 | 0 | 4 | 0 | 74.28 % |
| M2B XAVC S, MP4 muxer, tkhd/stsd & Open Gate | 2 | 10 | 11 | 3 | 13 | 2 | 86.67 % |
| M2C AVCHD, M2PS & MPEG-2 recording | 2 | 36 | 36 | 1 | 4 | 0 | 70.91 % |
| M2D MprLib, MprLibCore & encoder parameters | 2 | 45 | 45 | 11 | 27 | 1 | 77.36 % |
| M2E IFO metadata, METAMGR, chapters & XML | 2 | 170 | 170 | 5 | 4 | 1 | 71.20 % |
| M2F Playback, MON, dubbing & HDMI output | 2 | 167 | 169 | 0 | 3 | 0 | 73.45 % |
| M9R Residue: unclassified tags, exports, imports & functions | 2 | 34,848 | 280 | 327 | 934 | 0 | 58.98 % |
