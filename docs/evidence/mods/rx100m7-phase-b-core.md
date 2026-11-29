# Select the DSC-RX100M7 Phase B menu core

`--target rx100m7` selects the **original DSC-RX100M7, firmware 1.00, build
`29110_03.2021050601`**. It supplies the model's released menu core to users
of its existing Phase B platform. The build runs on the host using Bash and
Python 3. The desktop Mod Manager installation profiles have separate hardware
qualification.

## Build

Obtain `card.ustar` from YoungTeurus/sony-rx100-mods at commit
`77880bfe1d92b3c4a32e33ba3a474f324503b423`. The required file is under
`prototype-stage7-persist/out-phaseb-persist/`. [Published archive](https://github.com/YoungTeurus/sony-rx100-mods/blob/77880bfe1d92b3c4a32e33ba3a474f324503b423/prototype-stage7-persist/out-phaseb-persist/card.ustar) · [Release manifest](https://github.com/YoungTeurus/sony-rx100-mods/blob/77880bfe1d92b3c4a32e33ba3a474f324503b423/prototype-stage7-persist/out-phaseb-persist/build-phaseb-persist.json)

From this repository's root, supply the archive path and a new output directory
under an existing parent.

```sh
bash tools/native_camera/mlv2/build_wsl.sh rx100m7-build \
    --target rx100m7 --phase-b-archive /path/to/card.ustar
```

The command checks the SHA-256 of the entire archive before reading its
`core.bin` member, verifies the member digest, and writes
`rx100m7-build/core.bin`. The output is a host-side artifact. The original
Phase B platform supplies startup, settings storage and the matching runtime.
The camera's model and firmware are prerequisites for that platform. The CLI
checks the release input offline and performs no device detection.

| File | Bytes | SHA-256 |
|---|---:|---|
| Input `card.ustar` | 204,800 | `ccd01c1f175351fc8e85bef3fea536917d48e8e969395df97db0874522ac1697` |
| Output `core.bin` | 18,424 | `4cd97a78720c356cfeaf0051d4e906c2f52384e147b0ea254b5735aed3db8ef3` |

## Evidence

**Offline in this integration.** The command above produced a single file
matching the Phase B core byte for byte. An unrelated archive of the same
size was refused before output creation. Repeating a valid build into an
existing directory preserved its contents.

Default CI leaves `RX100M7_PHASE_B_TEST_ARCHIVE` unset. On POSIX hosts it
runs the rejection tests and skips the positive test against the real release.
A separate local run used the published archive and confirmed that both its
SHA-256 and the extracted core's SHA-256 matched the pins above. To reproduce
that check, run the suite on a POSIX host with the same archive.

```sh
RX100M7_PHASE_B_TEST_ARCHIVE=/path/to/card.ustar \
    python3 -m unittest discover -s tests -p test_mlv2_rx100m7_core.py -v
```

**Owner observations on the original software.** In the earlier Phase A trial
the owner captured 8 pre- and 8 post-shutter frames before opening MENU. A
live change produced 10+1, and edits while OFF retained the selected count for
the next enable. On the persistent Phase B release the owner reported capture
after a power-switch cycle, settings recovery after battery removal, the
stock six-tab menu on a no-card boot and recovery after card reinsertion.
The new CLI was qualified offline. An independent camera run of its output
is outstanding. [Phase A observations](https://github.com/YoungTeurus/sony-rx100-mods/blob/77880bfe1d92b3c4a32e33ba3a474f324503b423/work/stage7-persist/REPORT-stage7-3a-hw.md) · [Phase B observations](https://github.com/YoungTeurus/sony-rx100-mods/blob/77880bfe1d92b3c4a32e33ba3a474f324503b423/work/stage7-persist/REPORT-stage7-3b-persist.md#L9-L15)
