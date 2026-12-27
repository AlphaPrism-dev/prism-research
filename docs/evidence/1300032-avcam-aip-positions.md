# E1300032 — Trace AIP position queries and Zoom NR startup on the ILCE-6400

2026-12-27. ILCE-6400 v2.00. Two instrumented cold boots, six
recordings and independent original ARM windows. The measurement
uses a virtual audio device.

**The driver remembers an input position independently of the
ring allocation.** A first-use flag selects the base of the
ring. An active AIP query obtains the last written word and advances
by four bytes. When Zoom NR starts, it copies the current driver
position to all four initial cursors. This distinguishes the origin
of the active data from the address supplied when the ring was set up.

| Run | Format | ARM queries | Inactive | First use | Active | Starts | Matched ARM windows |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| m74-hd | HD 60p | 659 | 16 | 6 | 637 | 6 | 1,957 |
| m74-30 | 4K 30p | 630 | 21 | 6 | 603 | 6 | 1,860 |
| Total | Six movies | 1,289 | 37 | 12 | 1,240 | 12 | 3,817 |

[The ledger](manifests/1300032-aip-position-runs.tsv) pins the two
traces, the register comparisons, the separate input-order controls
and the replay reports. There were 44,350 trace records. The verifier
checked both the 28-byte driver window and all 56 bytes of the share
tail on every query. All twelve captured starts used the ring base.

## Original AIP provider

The singleton constructor at `0x639eb368` publishes
`0x6438ae34` with table `0x644ff268`. Slot +0x24 selects
`0x63d65016`. A second constructor at `0x639ed280` initializes
the diagnostic object. The replay ends both constructor windows
before destructor registration. The captured table and function
pointer agree with the resulting bindings.

`0x63d65e7a` requests operation 0x12c. The table branch at
`0x63d65036` selects `0x63d652b0`, which transfers control to
`0x63d6440c`. That function first checks the mode at +0x58.

| Conditions | AIP reply | Driver result |
| --- | --- | --- |
| Mode other than 2 in these captures | 0x1004 | No cursor store |
| Mode 2 and byte +0xa9 equal to 1 | 0x1003 with second word 150 | Save the ring base and publish a corrected first producer |
| Mode 2, flag clear and channel 0 ready | 0 with last byte and 150 | Save the exclusive position and publish the next producer |

The mode commit at `0x63d64f62` writes +0x58 and sets +0xa9.
The update entry at `0x63d64fda` clears a one there before
calling the remainder of the update code. Those two windows are
used in the separate controls below. The traces directly sample
the input byte of the query.

The first-use path makes two more requests. Operation 0x11e
at `0x63d64486` returns base `0x3e842400` and capacity
`0x10e000` from +0x610/+0x614. Operation 0x111 at
`0x63d64174` returns 1 from +0x7c. The width selection at
`0x63d65e60` turns that into two bytes. The step in the observed
timing class is `0x640 × 2 = 3200` bytes. The first producer
subtracts `2 × 2 × 150 = 600` bytes, so it starts at
`0x3e842e28`. The store at `0x639ef286` saves the unadjusted
base to driver +0x34.

## Active input

The read helper at `0x639e467c` uses channel stride 0x400 from
`0xf3421000`. Each live query read +0x14 on three channels, +0x3c
on channels 1 and 2, then +0x1c on all three. The 9,920 device
read operands are checked independently of the returned pointers.
Only the values already read by the original guest are offered
to the Unicorn replay. The register file is read-only there.

The first +0x14 value identifies the last 32-bit word. With
the first ready byte equal to 1, `0x63d64448` adds 3 and the
caller at `0x639ef23e` adds 1. The store at `0x639ef242`
keeps that address in driver +0x34. The original code adds
the measured step before using the producer bank at +0x1cc.
Only the producer is wrapped by the capacity check at
`0x63d66328`. The other producer is unchanged on that query.

The eight source reads use the original access order. The
diagnostic pointer and index match `0x644952af` and `0x2c8`.
In every active call the selected level was 4, which implies
a zero selector byte. The independent replay uses that inferred
byte and checks the corresponding branch before the diagnostic
allocator. The two timing guards are external calls. The windows
end before the calls and resume at the following instructions,
which do not consume their return values. The timing input uses
the captured caller operands and the fixed fields of the paused
16-byte timing record. In 27 queries the caller's frame value
was one ahead of the preceding VD probe. The comparison retains
those pairs.

## Four initial positions and one retained producer

At `0x639eedba` ARM copies the selected producer to its peer.
`0x639eedd4` reads driver +0x34. Stores at `0x639eedd6`,
`0x639eedda`, `0x639eedde` and `0x639eede2` publish it at
share offsets +0x1dc, +0x1d8, +0x1f4 and +0x1f0. The independent
0x11e call then supplies both base and capacity pairs. The
window ends before the state notification at `0x639eee10`.

In the captured order, the twelve first-use queries preceded
the twelve starts. Their first subsequent active positions, in
bytes relative to the ring base, were as follows.

| Run | First active offsets, in order |
| --- | --- |
| m74-hd | 6400, 6376, 6348, 6392, 6312, 6388 |
| m74-30 | 6472, 6352, 6504, 6440, 6300, 6424 |

For a separate control, give the original query the measured
pre-start driver, the later device operands and the active
first-use flag transition. Then give the resulting driver and
share to the independent start window. In all twelve controls
the four positions took that later value and the paired producers
were one 3,200-byte step ahead. These 84 additional CPU windows
test the effect of input order. They do not establish which
scheduler path occurred in an earlier [rejected recording](3600032-sa-interior-start.md).

One constructed last-word input makes the saved position equal
the exclusive ring end while the producer wraps. That position
is outside the DSP's accepted interval. A second control with
the ready bit clear ends before the missing-position diagnostic.
No external notification or sample data is fabricated.

## Inputs and setup

Use the [E1300027 inputs](1300027-avcam-sa1-handoff.md#inputs-and-setup)
and [combined recording build](https://github.com/AlphaPrism-dev/prism-research/blob/5723ddd22695eb641e9a11a3c34576a333231f11/docs/evidence/6400012-cold-channel-series.md#inputs-and-setup).
The system SHA-256 was
`0191d5df86059b9d7377c27f59551c08f56a613dd33d792cfecfa5aa56465d74`.
Keep the SA1 release enabled. Use a fresh three-recording
boot with the cold allocator off for HD and on for 4K30.
Select the static luma input and CCNR stripes. The host holds
were 23 and 20 seconds, with a four-second gap and an eight-second
tail. These settings describe the measurements. The counts
can vary with scheduling.

Select the [45 P74 sites](manifests/1300032-aip-position-probes.tsv)
with ring zero and a 95,000-event cap. Keep the P55 trace and
manifest conventions, with `args.profile` set to `p74`. Record
`ccnr_stripes`, `imola_static_luma` and `cold_channel` as the
read-back QOM Booleans. Keep the P55 program, preset and kernel
service checks. At each `cNrecord` pause add these QEMU windows.

| Physical address | Bytes | Contents |
| --- | ---: | --- |
| `0x0438ae2c` | 1,608 | AIP singleton and bounds |
| `0x0438c608` | 8 | Diagnostic singleton |
| `0x043893e4` | 36 | Diagnostic base and index |
| `0x041b08f4` | 16 | Timing fields |

```sh
python -m tools.research.avcam_sa_handoff --positions --dev "$dev"
python -m tools.research.avcam_sa_handoff --positions --dev "$dev" \
    --capture "$work/m74-hd/capture.json" \
    --capture-sha256 f0dc7e8ed3e94d96e96e9dbc7f4419969747f7e54904ecf04222e195d396a80a
PRISM_ZOOM_DEV="$dev" PRISM_ZOOM_P74="$work" PRISM_ZOOM_P55="$work" \
    python -m unittest -v tests.test_avcam_sa_handoff
```

Updater-only control report SHA-256
`a01d31b9dfb67b2fc45a131b54aacb1b2d183d3f23aec09ddf29f5af9cef676c`.
The two extracted firmware trees, both shadow-memory fills,
the observation control and the opposite replay order gave the
same results. The earlier P55 receipts retain their original
identities.
