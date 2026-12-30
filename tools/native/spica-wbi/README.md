# spica-wbi

Check a bounded stock ILCE-6400 v2.00 WBI session from
[E3000003](../../../docs/evidence/3000003-spica-scheduled-movie-taps.md) or
[E3000004](../../../docs/evidence/3000004-spica-stripe-geometry.md).
This program opens a receipt and its trace. It never launches a VM.

## Inputs and setup

Use stable Rust 1.88 or later from the research root.

```sh
cargo build --release --locked --manifest-path tools/native/spica-wbi/Cargo.toml
cargo test --locked --manifest-path tools/native/spica-wbi/Cargo.toml
```

Generate each private run with
[`python -m tools.research.spica_qemu_capture`](../../research/spica_qemu_capture.py).
See E3000003 for the exact updater, board and logger identities. Set
`ALPHAPRISM_EMULATORS` to the research root containing the pinned launcher.
Use a fresh output directory for each invocation.

```sh
export ALPHAPRISM_EMULATORS="$PWD"
python -m tools.research.spica_qemu_capture --updater "$UPDATER" --qemu-dir "$QEMU" \
  --data-dir "$DATA" --mode 4k24 --profile flow --zoom sweep --out artifacts/analysis/spica-24
tools/native/spica-wbi/target/release/spica-wbi artifacts/analysis/spica-24
```

The reader accepts one or more run directories. Each contains `capture.json`
(schema `A6SPW003`), guest-rendered PNGs and, for observed profiles, the
unmodified v7 `trace.jsonl`. A successful check prints one JSON object per
directory. A failed check exits nonzero. Inspect the guest screens separately.
Run counts vary with timing. A failed check warrants inspection of that run.
The recorder waits for the expected menu pages before continuing. On a
mismatch, keep the failed directory and use a new `--out` for another
boot. The checker rejects capped traces, changes to the recorded JSONL
and an incomplete final dispatch.

Run one recorder per checkout. A second process exits before opening
an output directory. With memory probes, each ordinary key edge must
reach its requested frame count within 15 seconds. A timeout or reversed
counter stops the capture.

| Capture flag | Effect |
| --- | --- |
| `--updater` | Extracted package root containing `0700_part_image` |
| `--data-dir` | Pinned output of `tools.research.qemu_packaged_inputs` |
| `--qemu-dir` | QEMU 11.1.3 source tree with the built board and image tools under `build/` |
| `--out` | New private directory under `artifacts/analysis/` |
| `--mode hd`, `4k24`, `4k30` | Cancel 4K, confirm 24p 60M or additionally choose 30p 100M |
| `--profile plain` | Menu, paused RAM, cache and payload checks without a plugin |
| `--profile flow` | Loader, history, selector operands, channel stores and guest readbacks |
| `--profile tasks` | Queue dispatch, resource admission, DMM, RC and movie return |
| `--profile ram` | Descriptor update and CPU accesses to fixed RAM windows |
| `--profile files` | Loader responses, owner words, kernel file reads and boundary copies |
| `--profile late` | Tap address, second selector, table operands and SPICA core stores |
| `--profile origin` | Source of both task parameter words, task assignment and dispatch through DMM and RC |
| `--profile refresh` | Conditional parameter updates and the frame fields written by the guest |
| `--profile stripe` | Three DMM shares, RC windows, both SPICA image channels and the subsequent APL addresses and dimensions |
| `--zoom off` (default), `2x`, `sweep` | Leave zoom unchanged, set ×2 before MOVIE or move in and out during REC |
| `--plugin` | Optional exact recorded v7 build. Omit to compile the pinned source with the QEMU headers, GLib and pkg-config. |

The probe table columns are ID, instruction address and profiles
([`f` flow, `t` tasks, `m` RAM](sites.tsv), [`l` files](files.tsv),
[`r` late](late.tsv), [`o` origin](origin.tsv), [`g` refresh](refresh.tsv),
[`s` stripe](stripe.tsv)).
The two kernel probes in the file profile are ARM. The av-cam probes
are Thumb. The reader checks the profile digest, input
identities, key sequence, menu receipt, descriptor, recording geometry and
both original Y+C fingerprints. It uses the instruction callback address
and follows stack operands and return sites. It makes no vCPU ownership
claim. The QEMU memory callback observes CPU accesses only.

The `sweep` sequence uses the stills Custom Key menu to put Zoom on
Center. During REC the recorder releases Right when the current
numerator reaches at least 26 over 16, then releases Left at 22 or below.
Both holds have deadlines. Only the guest selects and writes the ratio.
Use the [recorded matrix](../../../docs/evidence/3000003-spica-scheduled-movie-taps.md#reproduction)
for the tested combinations of profiles and zoom settings.

`channels_34_37` counts accepted submissions by tap channel. `selected_pairs`
counts indices 0 and 1 at the first selector. `ratios_by_call` counts each
ratio separately at the first and later sites. In `flow` and `ram`, each
`crossings` row holds
the frame key, current and retained numerators over 16, first and later
indices, and the programmed address (or the address at submission in the
RAM profile). `bypassed_frame_and_tag` lists the calls taking the explicit
bypass. The two numbers in a row are independent fields. No count is a
count of encoded pictures or completed transfers.

The `tasks` profile counts job-4 attempts, resource comparisons,
rejections and admitted DMM and RC paths. `parameter_crossings` gives
the frame key, current and prior integer input, and both selected
indices. When an intervening task returns 1 or 5, the reader compares
its input with the previous admitted one. `opposite_intervening_rows`
gives three staging lines, their integer inputs in order and the early
return code when those first two inputs straddle the HD threshold.
The map `parameter_counts_by_return_0_1_5` retains raw numerator and
denominator pairs, separately counting attempts by return value.
The `origin` profile adds the branch and both parameter writers.
Its count keys contain the input byte, five-bit field, initializer,
number of later updates before the first copy or use, number of copies
and raw ratio. Example line numbers locate the input byte, initial
stores, original assignment, copies in reverse order and staging
store of the first matching admission. Each copy is resolved against
the last two writes **before its own loads**.

The `refresh` profile counts the writes of the frame-input words
independently. It pairs the worker's reads with stores to a task
parameter and the primary subobject. For jobs between MOVIE presses
it follows admitted inputs back to a checked update or to the
initializer. `initializer_at_admission` records the key, original
write lines and copy lines in reverse order.
`admissions_per_used_update` counts distinct pairs of source writes
by their number of admitted uses, independent of the two stripes.

The `files` profile prints the line numbers of four pairs
of kernel call and return probes, the first nonzero publication
and the first tap submissions. All trace line numbers are one-based.

For `late`, each crossing contains the frame key, core number, two
numerators over 16, two indices, tap start and the three values written
to core offsets `+0x38`, `+0x208` and `+0x248`. The reader compares the
second selector's table operands and ten packed halfwords with the
guest's 32-word programming loop. `varying_block_offsets` compares
only complete blocks. `index_208_248_by_retained_q` groups the later
index and last two values by retained integer input.
`retained_q_halfword_index_208_248` records the counts after also
distinguishing the halfword at retained row offset 8.

For `stripe`, use `--zoom off` and repeat in `hd`, `4k24` and `4k30`.
The separate zoom control uses `--mode 4k24 --profile stripe --zoom 2x`.
The reader checks complete jobs from the first share through APL,
including the second output record in 4K. Each `first_job` names the
line interval, task parameter, key and three DMM handles and bases in
share order `+0x10c`, `+0x94`, `+0x1c`. Its `first_stripes` rows show
the observed RC x and width, links, APL addresses and the four size
words in write order (width, height for each bank). Each
`side_input_output_rc_height` row contains the side, input link, output
link and RC height from `+0x32`. `rc_widths_cdc_14a` gives the nonzero
width pairs from parameter `+0xcdc` and `+0x14a` on the checked arithmetic
branch. `zero_multiplier_jobs` separately records each key, parameter,
operands and handoff lines where the first word is zero. A missing
divisor, mismatched sides or a run without a positive pair fails.
The step repair is checked separately in Unicorn.
`rc_36_3e_42` records three raw halfwords by their
offsets from `0x6434bfcc`. The two sets of bases are the observed
left or single ME and MBL address operands. The check compares the
right additions and reference subtraction within the same recording.
See E3000004 for the separate Unicorn controls and the limits on
inferring pixel transfers from the programmed values.
