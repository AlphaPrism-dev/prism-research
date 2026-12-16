# `dmm.ko` Kernel Module Research Map (Phase 0)

![dmm.ko progress](https://raw.githubusercontent.com/AlphaPrism-dev/prism-research/status-assets/dmmko-status.svg)

This page is the **Phase 0 map** of the static mass-research project covering the BIONZ X Dynamic Memory Manager Linux kernel module (`kmod/dmm.ko`, 84,896 B, ELF32 ARM `ET_REL`) on `ILCE-6400` FW 2.00.

**Why:** `dmm.ko` owns the physical DRAM extent allocator (`dmm_ext_tbl_Init`), pipeline unit table (`dmm_unit_tbl_Init`), `/setting/DmmConfig.bin` & `/setting/DmmConfigExtra.bin` configuration loader, reservation/share/access FSM (`dmm_ctrl_*`), and `av-cam.bin` UIPC/Senser IPC bridge. Mapping every function and contract unlocks safe 3:2 Open Gate buffer sizing and full QEMU/Unicorn memory-manager parity.

| Item | Value |
| --- | --- |
| Input (FW 2.00 updater) | `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko` |
| SHA-256 | `c5cb62579f4719bed9248b8e3dabe4d95c6fa57481e07908f10b68098e54a74f` (`84,896` B, ELF32 ARM `ET_REL`) |
| Generated data | `artifacts/analysis/dmmko-map/` (`dmmko_map.sqlite`, `dmmko_index_report.json`) |
| Tracked shards | [`docs/dmmko-map/`](dmmko-map/README.md) |
| Status SVG | [`docs/images/dmmko-status.svg`](images/dmmko-status.svg) |

## Reproduce

```powershell
py -3.15 -m tools.research.dmmko_indexer build `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha15_unpacked\kmod\dmm.ko `
    --out artifacts\analysis\dmmko-map --map-out docs\dmmko-map
py -3.15 -m tools.research.dmmko_dashboard --check --out docs/dmmko-map
py -3.15 -m tools.research.render_dmmko_status --write
```

## Measured Phase 0 Profile

| Metric | Weight | Denominator | Notes |
| --- | ---: | ---: | --- |
| Research contracts | 25% | **18** | Module/config/extra overlay, `dmm_ext_tbl_Init`, `dmm_unit_tbl_Init`, `dmm_ctrl_*` FSM, UIPC/Senser IPC, memplug, `/proc/dmm/*` |
| Named `.symtab` functions | 35% | **195** | All `STT_FUNC` symbols in `dmm.ko` (153 global + 42 local) |
| Globals & `__ksymtab` exports | 10% | **17** | 14 `STT_OBJECT` globals + 3 `__ksymtab` exports (`udif_dmm`, `dmm_pre_suspend`, `dmm_direct_call`) |
| Kernel / OSAL `UND` imports | 15% | **56** | External Linux kernel, OSAL, and UDIF imports |
| `.rodata` diagnostic strings | 15% | **145** | Classified strings in `.rodata` and `.rodata.str1.1` (offset + keyword only in shards) |
