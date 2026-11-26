# Apply the Q3 patch to the real scorer

**Short way (tested on an exact copy, apply and undo):** `sh loop/scratch/q3-gate/apply.sh` (undo: add `undo`).
The first version of these steps forgot that the folder itself is read-only; corrected 2026-11-26.

Run every command from the repository root `/home/alex/Bionz-x-research-QEMU`. The real `loop/oracle/` tree is
read-only and checksum-locked; the patch touches only `loop/oracle/oracle.py`, then `relock()` rewrites
`LOCK.sha256`. No QEMU is involved.

Rehearsal evidence: `rehearsal/check.txt` (PASS lines), `rehearsal/out/compare.json`, and a copy that already
verifies with `sha256sum -c` in `rehearsal/loop/oracle/`.

## Version decision: do NOT bump `ladder.json` (it stays `"version": 3`)

From the code: `compare()` only reads each score's stored `oracle_version`; its progress/speed/coverage key never
reads `centre_bar_plateaus`. On the two requested existing scores the patched `compare` is byte-identical to the old
one, with and without a bump (`rehearsal/check.txt`). Bumping to 4 would instead reject every existing score in
`promotion_problems` ("lead score is from another oracle version: rescore it") and make `compare` return "oracle
versions differ" against `BASELINE.json`, forcing a QEMU re-certification and a rescore of everything. That is not
justified by a gate that only adds a derived field.

**Re-certification is NOT needed.** `BASELINE.json` (index 42, 0 mismatches, `centre_nonblack_frac` 0.0314, so Q3
false before and after) is unchanged by the patch. The only Q3 difference is historical: the three saved scores with
stored `Q3=true` (`L0143b`, `L0145`, `L0149-pal`) predate the new field, so re-gating their saved JSON yields false;
a real rescore recomputes the plateaus (the PAL bars frame measures 4, see `q3-gate/check.txt`). No `compare`
verdict changes.

## Commands

1. Make the two files writable:
   ```
   chmod u+w loop/oracle loop/oracle/oracle.py loop/oracle/LOCK.sha256
   ```
   Expected: no output.

2. Apply the patch to the explicit target (the header's `+++` path is ignored when a target is named, even though
   `loop/scratch/q3-gate/oracle.py.new` also exists):
   ```
   patch loop/oracle/oracle.py < loop/scratch/q3-gate/q3.patch
   ```
   Expected:
   ```
   patching file loop/oracle/oracle.py
   ```

3. Refresh the manifest exactly as the code does (`relock()` recomputes every file in `loop/oracle/`, skips `LOCK`
   and `LOCK.sha256`, writes the manifest, then makes the tree read-only again):
   ```
   PYTHONDONTWRITEBYTECODE=1 python3 -c 'import importlib.util as u; s=u.spec_from_file_location("oracle","loop/oracle/oracle.py"); m=u.module_from_spec(s); s.loader.exec_module(m); m.relock()'
   ```
   Expected: no output (rewrites `loop/oracle/LOCK.sha256`, 1633 entries, then re-locks).

4. Verify the refreshed manifest in the tree it describes:
   ```
   (cd loop/oracle && sha256sum -c LOCK.sha256 --quiet) && echo CHECKSUMS-OK
   ```
   Expected:
   ```
   CHECKSUMS-OK
   ```

5. Confirm the patched code is in place (two hits: the new `vph` field and the Q3 gate):
   ```
   grep -n 'centre_bar_plateaus' loop/oracle/oracle.py
   ```
   Expected (line numbers as of this rehearsal):
   ```
   188:            "centre_bar_plateaus": len(plateaus),
   232:              and m.get("vph", {}).get("centre_bar_plateaus", 0) >= 3,
   ```

6. Run the oracle unit tests (pure, no QEMU; they also pass on the patched rehearsal copy):
   ```
   PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s loop/oracle/tests
   ```
   Expected: `Ran 21 tests in ...` followed by `OK`. (No existing test exercises the new plateau branch.)

7. Optional sanity check that the current baseline is unaffected by the new gate:
   ```
   PYTHONDONTWRITEBYTECODE=1 python3 -c 'import json,importlib.util as u; s=u.spec_from_file_location("o","loop/oracle/oracle.py"); m=u.module_from_spec(s); s.loader.exec_module(m); b=json.load(open("loop/oracle/BASELINE.json")); print("baseline Q3:", m.gates(b,b,m.LADDER)["Q3"])'
   ```
   Expected:
   ```
   baseline Q3: False
   ```

8. Undo (one command). Reverses the patch, calls `relock()` again, and re-verifies. Run from the repository root:
```
chmod u+w loop/oracle loop/oracle/oracle.py loop/oracle/LOCK.sha256 && patch -R loop/oracle/oracle.py < loop/scratch/q3-gate/q3.patch && PYTHONDONTWRITEBYTECODE=1 python3 -c 'import importlib.util as u; s=u.spec_from_file_location("oracle","loop/oracle/oracle.py"); m=u.module_from_spec(s); s.loader.exec_module(m); m.relock()' && (cd loop/oracle && sha256sum -c LOCK.sha256 --quiet) && echo UNDONE-OK
```
Expected:
```
patching file loop/oracle/oracle.py
UNDONE-OK
```
