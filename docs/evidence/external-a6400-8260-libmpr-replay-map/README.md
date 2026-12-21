# External receipt: libmpr.so replays ported to the ILCE-6400 2.00 camera build (`8.2.6.0`)

Date: 2026-12-15. Contributor: GitHub user `markwhat1`, in [issue #1405](https://github.com/AlphaPrism-dev/prism-research/issues/1405#issuecomment-7747685154). The contributor said the work was prepared with AI assistance. Recorded by the issue author, with offline checks on the updater build only. This record is **not an upstream a6400 milestone**. It changes no shard grade, the a6400 status snapshot or its test count.

## In short

- The contributor ported the original-code Unicorn replays of 46 libmpr evidence records to the `libmpr.so` captured from their own camera. That library is 12,665,872 bytes with SHA-256 `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af`; the updater library is `40a86215...`. The records are E2902, E2919 to E2942 and E2944 to E2964.
- E2958 to E2964 are now E2300014 to E2300020 on `main`, in the same order. The map keeps the old numbers.
- The contributor reports that all 46 finish with no failed assertion on that library and print the same results as their earlier notes. **That camera-build result is the contributor's own and has not been reproduced here**, because the captured library is not in the repository or on the recorder's machine.
- The port is [`address-map.tsv`](address-map.tsv) plus the script `apply_map.py` below. The map has 496 rows of (record, updater address, camera-build address); it holds addresses and digests only, no firmware bytes.
- Besides the mapped addresses, the script changes the `libmpr.so` digest, the libc digest (`bceb5cfb...` to `2b294f4c...`), the firmware lookup, and E2902's page list. E2902's three entries fall on two pages in this build, so four pages are mapped instead of three. No assertion is removed or loosened; assertions change only where they name a mapped address.
- Not covered: E2300021 (formerly E2965), E2300012, E2300013 and every record from E2300022 on.

## What was checked here (updater build only)

1. **Map against the records.** All 496 updater addresses appear literally in the record each row names (records E2958 to E2964 read from their new files E2300014 to E2300020).
2. **Script against the records, on the updater build.** `check_identity.py` runs `apply_map.py` unchanged except for three overrides: an identity map (each address mapped to itself), identity digests, and E2902's original page list. On `40a86215...` and libc `bceb5cfb...`, all 46 replays passed. `apply_map.py`'s own assertion also held for every record: every address the map lists for that record occurs in the record's replay code. This shows the script locates and runs each replay block and changes nothing else. It does not show that the camera-build addresses are right.
3. **Digests and libc entries.** The updater digests the script expects match the pinned files. The two libc addresses in the map are `memset` (`0x5fa10`) and `memcpy` (`0x601c0`) of updater libc at base `0x02000000`. Both shift by `0xe0` in the camera build.
4. **Shift pattern.** The camera-minus-updater difference is constant within regions of the library:

   | Updater range | Shift |
   | --- | --- |
   | `0x3xxxxx`–`0x4xxxxx` | `0x1428` |
   | `0x5xxxxx`–`0x9xxxxx` | `0xf478` or `0xf480` |
   | `0xaxxxxx`–`0xbxxxxx` | `0x11b38` to `0x11b58` |
   | `0xcxxxxx` | `0x122c0` to `0x122cc` |

   The exceptions are one row at `0x1xxxxx` (shift `0x1448`) and region-boundary changes. That pattern fits a rebuilt library with inserted code. It is not a proof of any single row.

Results on the updater build (2026-12-15, Windows, Python 3.14, Unicorn 2.1.4; each line is the replay's last output line):

| Record (map ID) | File on `main` | Last output line |
| --- | --- | --- |
| E2902 | `2902-monitor-quality-color-still-aspect` | 0xb2a854 0xad01c4 4 [] |
| E2919 | `2919-encoder-slot-seven-headers` | 64 packet copies passed |
| E2920 | `2920-media-status-repair-routing` | 29 media dispatch cases passed |
| E2921 | `2921-monitor-encoder-aspect-crosscheck` | 259 selectors and 13 resolution comparisons passed |
| E2922 | `2922-proxy-substream-cache` | 114 proxy, substream and cache cases passed |
| E2923 | `2923-encstart-media-aspect-override` | 192 aspect selection cases passed |
| E2924 | `2924-mxf-geometry-format-conversions` | 1295 MXF conversions passed |
| E2925 | `2925-content-aspect-clip-round-trips` | 259 aspect checks and 16 metadata round trips passed |
| E2926 | `2926-mxf-frame-rate-selector-domains` | 1036 metadata conversions passed |
| E2927 | `2927-mxf-clip-status-shotmark` | 1036 clip metadata calls passed |
| E2928 | `2928-flashlib-type-length-padding` | 38 38 259 6 (1, 645120, 903168) |
| E2929 | `2929-media-timecode-salvage-dispatch` | 72 media routing cases passed |
| E2930 | `2930-resume-entry-playback-request` | 16 cases passed 0x4000001e |
| E2931 | `2931-mxf-resolution-color-branch` | 1440 content/color calls and 518 flag calls passed |
| E2932 | `2932-mixed-target-recording-setters` | 3645 mixed target cases passed |
| E2933 | `2933-clip-media-status-translation` | 128 media manager status cases passed |
| E2934 | `2934-playback-speed-clip-pairs` | 182 playback cases passed |
| E2935 | `2935-recording-monitor-bounds` | 1554 monitor lookups passed |
| E2936 | `2936-division-registration-arguments` | 64 division and registration cases passed |
| E2937 | `2937-mxf-action-essence-mark-copy` | 16 essence mark copies passed |
| E2938 | `2938-encoder-lifecycle-status-routing` | 60 lifecycle paths passed |
| E2939 | `2939-gamma-primaries-selector-domains` | 262156 color metadata calls passed |
| E2940 | `2940-codec-still-monitor-selectors` | 1295 monitor cases passed |
| E2941 | `2941-clip-mark-protection-rating` | 128 clip metadata paths passed |
| E2942 | `2942-still-recording-capacity-media-handles` | 90 still recording capacity cases passed |
| E2944 | `2944-chapter-recovery-child-recording` | 26 chapter setup, recovery and child dispatch cases passed |
| E2945 | `2945-flash-initial-value-status` | 188 initial-value scans and 12 wrapper results passed |
| E2946 | `2946-mp4-xavc-gps-date-validity` | 8 GPS requests and 72 date cases passed |
| E2947 | `2947-proxy-table-content-codec` | 45 table selections, 10 stop parameter calls, 140 codec selection cases passed |
| E2948 | `2948-still-playback-metadata-outputs` | 786 still metadata cases passed |
| E2949 | `2949-folder-query-entry-id-layout` | 60 folder query cases passed |
| E2950 | `2950-audio-decoder-lifecycle-notifications` | 60 audio decoder lifecycle cases passed |
| E2951 | `2951-avchd-m2ps-folder-date-inputs` | 8 GPS requests and 72 date cases passed |
| E2952 | `2952-chapter-dubbing-end-position-flags` | 486 chapter end-position paths passed |
| E2953 | `2953-capacity-query-dispatch-slots` | 36 capacity dispatch cases passed |
| E2954 | `2954-movie-capacity-geometry-forwarding` | 75 capacity routing cases passed |
| E2955 | `2955-dual-record-cache-capacity-slots` | Dual-record cache round trips, null guards and six capacity slots passed |
| E2956 | `2956-dubbing-callback-status-payload` | 45 dubbing callback cases passed |
| E2957 | `2957-folder-creation-date-lookups` | 81 creation date cases passed |
| E2958 | `2300014-clip-name-construction-number-decoding` | 10 numeric suffix cases passed |
| E2959 | `2300015-dpof-media-dispatch-entry-id` | 42 DPOF routing cases passed |
| E2960 | `2300016-still-image-request-layouts` | 12 still-image request layout cases passed |
| E2961 | `2300017-internal-output-and-predicate-contracts` | 18 output-range cases and 12 adapter/predicate cases passed |
| E2962 | `2300018-chapter-division-entry-ids` | 60 chapter division cases passed |
| E2963 | `2300019-movie-capacity-overload-defaults` | 60 movie capacity overload cases passed |
| E2964 | `2300020-next-clip-name-return-handling` | 12 clip name dispatch paths passed |

## How to confirm the camera-build result

Anyone with the captured `8.2.6.0` `libmpr.so` (`bb31351c...`) and its libc (`2b294f4c...`) can rerun the contributor's command from the repository root:

~~~
python apply_map.py docs/evidence/2939-gamma-primaries-selector-domains.md address-map.tsv E2939 path/to/libmpr.so [path/to/libc-2.11.2.so]
~~~

For E2958 to E2964, pass the new file (E2300014 to E2300020) with the old ID. Read the library from a captured dump or file copy; per AGENTS.md, routine work never accesses a camera.

## apply_map.py (as posted by the contributor)

```python
"""Run a record's original-code replay on the 8.2.6.0 build, using only the address map.

Usage: python apply_map.py RECORD.md MAP.tsv E-ID LIBMPR [LIBC]
Changes only the hex literals listed for E-ID (including inside assertions), the two
input digests, the firmware lookup and E2902's page list. No assertion is removed
or loosened.
"""

import re
import sys
from pathlib import Path

record, table, eid, libmpr = sys.argv[1:5]
libc = sys.argv[5] if len(sys.argv) > 5 else ""
DIGESTS = {
    "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12": "bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af",
    "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb": "2b294f4c256aebb2746cacddefc39c33c448a0d7f18c2813daa54109c445b910",
}
moves = {}
for line in Path(table).read_text().splitlines():
    cols = line.split("\t")
    if cols[0] == eid:
        moves[int(cols[1], 16)] = int(cols[2], 16)
text = Path(record).read_text(encoding="utf-8")
text = text[text.index("## Original-code replay") :]
code = re.search(r"```python\n(.*?)```", text, re.S).group(1)
# E2902 maps single pages; its entries straddle two pages in this build.
code = code.replace("[0x875000,0xb2a000,0xb2e000]", "[0x865000,0x866000,0xb18000,0xb1c000]")
used = set()


def move(match):
    value = int(match.group(0), 16)
    if value not in moves:
        return match.group(0)
    used.add(value)
    return hex(moves[value])


code = re.sub(r"\b0[xX][0-9a-fA-F]+\b", move, code)
for old, new in DIGESTS.items():
    code = code.replace(old, new)
code, lookups = re.subn(
    r'next\(Path\("firmware"\)\.rglob\(([^()]+)\)\)', r"_find(\1)", code
)
assert lookups and used == set(moves), (lookups, [hex(x) for x in set(moves) - used])
exec(
    compile(code, eid, "exec"),
    {
        "__name__": "__main__",
        "_find": lambda suffix: Path(libmpr if suffix.endswith("libmpr.so") else libc),
    },
)
```

## check_identity.py (this record's updater-build check)

Save next to `apply_map.py` and `address-map.tsv`, then run `python check_identity.py RECORD.md E-ID LIBMPR LIBC` from the repository root with the updater files.

```python
"""Dry run of apply_map.py on the updater build: identity map, identity digests, original E2902 pages.
Usage: python dryrun.py RECORD.md E-ID LIBMPR LIBC"""
import sys, tempfile
from pathlib import Path
here = Path(__file__).parent
src = (here / "apply_map.py").read_text(encoding="utf-8")
# 1) identity digests
src = src.replace('"bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af"', '"40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"')
src = src.replace('"2b294f4c256aebb2746cacddefc39c33c448a0d7f18c2813daa54109c445b910"', '"bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb"')
# 2) keep E2902's original page list
src = src.replace('"[0x865000,0x866000,0xb18000,0xb1c000]"', '"[0x875000,0xb2a000,0xb2e000]"')
assert src.count("40a86215") == 2 and src.count("bceb5cfb") == 2 and src.count("[0x875000,0xb2a000,0xb2e000]") == 2
# 3) identity map written to a temporary table
record, eid, libmpr, libc = sys.argv[1:5]
rows = [l.split("\t") for l in (here / "address-map.tsv").read_text().splitlines() if l.startswith("E")]
tmp = Path(tempfile.mkdtemp()) / "identity.tsv"
tmp.write_text("".join(f"{r[0]}\t{r[1]}\t{r[1]}\n" for r in rows))
sys.argv = ["apply_map.py", record, str(tmp), eid, libmpr, libc]
exec(compile(src, "apply_map.py", "exec"), {"__name__": "__main__"})
```

## Limits

- Offline, with each record's own synthetic inputs; no camera was run.
- The map holds only the addresses these replays use. It is not a general map between the two builds.
- Only the updater-build checks above were run here.
