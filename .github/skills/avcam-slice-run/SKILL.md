---
name: avcam-slice-run
description: End-to-end run of one av-cam.bin research slice — unpack the local Sony a6400 v2.00 installer, build the avcam map, reverse one small unmapped shard slice, update only that shard JSON, and ship it as a PR. Use when asked to pick and map an unmapped av-cam slice from docs/avcam-map/shards/.
---

# av-cam slice run

Repository-authored workflow skill. The installer path below is the local
download of the official Sony a6400 firmware updater (00016147); the file is
git-ignored (`*.exe`) and must never be committed.

Installer path (quote it — the path contains spaces):

```
/home/hiro/code/Personal Work/bionz-x-research/Update_ILCE6400V200.exe
```

SHA-256 check after download, before unpacking:

```sh
sha256sum "/home/hiro/code/Personal Work/bionz-x-research/Update_ILCE6400V200.exe"
```

If the file is missing, re-download it:

```sh
curl -fL -o "/home/hiro/code/Personal Work/bionz-x-research/Update_ILCE6400V200.exe" \
  "https://di.update.sony.net/IMT/Update_ILCE6400V200.exe"
```

## Procedure

1. **Read the rules first.** Read `AGENTS.MD` and `docs/AVCAM_RESEARCH_MAP.md`
   and follow all repo rules: English only, never commit firmware binaries or
   anything in `artifacts/` or `firmware/`, never guess.

2. **Unpack the installer.** The unpacker takes exactly one positional
   argument (the installer path, or nothing — then it auto-detects a
   `.exe`/`.dat`/`.dmg` under `firmware/`); there is no `--out` flag. It needs
   the `fwtool.py` checkout at `fwtool.py/fwtool.py` (see `docs/TOOLCHAIN.md`)
   and `project_paths` on `PYTHONPATH`. Unpack locally under `firmware/` to
   extract `av-cam.bin`:

   ```sh
   PYTHONPATH=. python3 -m tools.research.unpack_firmware \
     "/home/hiro/code/Personal Work/bionz-x-research/Update_ILCE6400V200.exe"
   ```

   Output lands in `firmware/extracted_Update_ILCE6400V200/` (derived from the
   installer filename); `av-cam.bin` is expected at
   `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin`
   per the path convention used across `tools/research/` (confirm with
   `find firmware/ -name av-cam.bin` before indexing). Record its SHA-256.

3. **Build the index:**

   ```sh
   PYTHONPATH=. python3 -m tools.research.avcam_indexer build <path-to-av-cam.bin> --out artifacts/analysis/avcam-map
   ```

4. **Pick one small unmapped slice** from a **single shard** in
   `docs/avcam-map/shards/` (e.g. 3–10 UNMAPPED commands, tags, MMIO pages, or
   ABI items). Reverse-engineer that slice with disassembly/Ghidra/xrefs.
   Note exact addresses and the `av-cam.bin` SHA-256. Update **only** those
   items in that shard JSON; keep `docs/avcam-map/denominators.json` untouched.

5. **Verify everything passes:**

   ```sh
   PYTHONPATH=. python3 -m tools.research.avcam_dashboard --check --out docs/avcam-map
   PYTHONPATH=. python3 -m tools.research.render_avcam_status --write
   PYTHONPATH=. python3 -m unittest tests.test_avcam_status_svg -q
   PYTHONPATH=. python3 -m tools.research.ci_check --summary
   ```

6. **Ship it.** Commit on a new branch and open a Pull Request to
   `ivica00/bionz-x-research` `main` summarizing what was mapped and how it
   was verified.
