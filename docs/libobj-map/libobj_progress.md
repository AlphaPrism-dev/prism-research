# libObj.so research progress

- image `libObj.so` (`20,860,436` B)
- sha256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`

**Overall maturity: 97.11 %**

| Metric | Weight | Maturity | Denominator |
| --- | ---: | ---: | ---: |
| ELF ABI & Init | 15% | 100.00 % | 10 |
| Exported C++ API | 20% | 96.80 % | 1,853 |
| `[TAG]` Subsystems | 15% | 99.07 % | 1,548 |
| `.ARM.exidx` Functions | 30% | 92.98 % | 60,213 |
| External `UND` Imports | 20% | 99.98 % | 1,919 |

## Domains

| Domain | Phase | Functions | Exports | Imports | Tags | ABI | Maturity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| O1A ELF ABI, .init_array, OSAL/UIPC & DefRootView | 1 | 22 | 22 | 95 | 10 | 5 | 98.96 % |
| O1B ux, ViewBase, InputService & Layout core | 1 | 407 | 409 | 0 | 13 | 1 | 97.52 % |
| O1C GEN_* widgets & CmnViewMenuData | 1 | 472 | 472 | 0 | 36 | 1 | 99.22 % |
| O2A ModelCamera, M_MEDIA, M_REPAIR & InfBase | 2 | 188 | 188 | 0 | 19 | 1 | 99.14 % |
| O2B InfMovieEncoder, MprAcsr & Movie/Open Gate | 2 | 14 | 14 | 442 | 9 | 1 | 99.83 % |
| O2C ObjEffect, InfAVEFCT, InfDecoder & Still | 2 | 21 | 21 | 0 | 61 | 0 | 97.67 % |
| O2D ObjRenderer, ObjDisplay & HighlightManager | 2 | 35 | 35 | 59 | 7 | 1 | 97.66 % |
| O2E ObjSpeaker, AudioProcessor & ObjMixer | 2 | 14 | 14 | 2 | 12 | 0 | 94.29 % |
| O2F USB, PTP, Network & External Interfaces | 2 | 48 | 48 | 74 | 18 | 0 | 99.15 % |
| O9R Residue: unclassified tags, exports, imports & functions | 2 | 58,992 | 630 | 1,247 | 1,363 | 0 | 93.16 % |
