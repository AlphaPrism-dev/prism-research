"""E1300017 data-only input adapter for the ILCE-6400 EC writer replay.

Python supplies the pinned inputs and private page sets for the Unicorn harness.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from project_paths import PROJECT_ROOT, long_path
from tools.research.avcam_image import ORIL_BASE as BASE
from tools.research.dfeout_call_context import IMAGE_SHA256


PINS = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}
BSS, BSS_END = 0x64046000, 0x644C6000

# E8146 BSS inputs (address, byte count), the union across the control matrix.
# Excludes the three queries, histories, mirror, eight records and five work tables.
FIELDS = (
    (0x64170028, 2), (0x64177A12, 1), (0x64177A8B, 1), (0x64177AC8, 4), (0x64177AE5, 1),
    (0x64177AF8, 1), (0x64177AFB, 2), (0x64177AFE, 1), (0x64177B14, 1), (0x64177B28, 1),
    (0x64177B3F, 1), (0x641F3B2C, 4), (0x641F3EC3, 1), (0x641F4692, 2), (0x642A8475, 2),
    (0x642A849E, 1), (0x642FDB9C, 4), (0x642FE7EC, 4), (0x642FF3B0, 4), (0x64331B3A, 2),
    (0x64331D30, 1), (0x64334384, 2), (0x6433C07C, 4), (0x6433C0DD, 1), (0x6433C169, 1),
    (0x64350F90, 1), (0x64350FF8, 4), (0x64351010, 4), (0x64351084, 4), (0x6435110D, 1),
    (0x6435131C, 1), (0x64351388, 4), (0x6435140C, 4), (0x6435142C, 1), (0x64351438, 4),
    (0x6435150E, 2), (0x64355120, 12), (0x64355418, 1), (0x6435541C, 4), (0x64358EF8, 8),
    (0x64358F5C, 15), (0x64358F6C, 24), (0x64358F85, 2), (0x64358F88, 4), (0x64358F90, 4),
    (0x64358F9C, 9), (0x64358FAC, 2), (0x643D3050, 72), (0x643E8A2C, 2), (0x643E8A38, 1),
    (0x643E8A4C, 2), (0x643E8A52, 2), (0x643E8B1E, 2), (0x643E8B26, 4), (0x643E8B3A, 2),
    (0x643E8C16, 2), (0x643E8C2A, 2), (0x643E8D96, 4), (0x643E8D9C, 2), (0x643E8E42, 1),
    (0x643E9ABC, 4), (0x643ECA69, 1), (0x643ECA74, 1), (0x643ECAA9, 2), (0x643F05C1, 1),
    (0x643F07CF, 1), (0x643F07D2, 1), (0x643F08AE, 2), (0x643F08F0, 2), (0x643F08F3, 1),
    (0x643F08F5, 1), (0x643F0918, 4), (0x643F0944, 2), (0x643F0A6C, 4), (0x643F0A96, 6),
    (0x643F0AB8, 2), (0x643F0AC4, 4), (0x643F0F38, 2), (0x643F0F40, 1), (0x643F0F57, 1),
    (0x643F0F60, 4), (0x643F0F68, 4), (0x643F0F94, 1), (0x643F0F9D, 2), (0x643F0FA0, 2),
    (0x643F103E, 2), (0x643F10B8, 4), (0x643F10C0, 11), (0x643F113B, 2), (0x643F1140, 4),
    (0x643F114D, 1), (0x643F1150, 2), (0x643F1154, 8), (0x643F1164, 4), (0x643F1170, 1),
    (0x643F117E, 1), (0x643F1180, 1), (0x643F1190, 4), (0x643F11E4, 8), (0x643F121C, 1),
    (0x643F1224, 4), (0x643F123A, 2), (0x643F1244, 2), (0x643F1248, 4), (0x643F1250, 8),
    (0x643F1274, 4), (0x643F1280, 12), (0x643F12A0, 8), (0x643F12AC, 4), (0x643F12B4, 4),
    (0x643F12ED, 1), (0x643F1364, 2), (0x643F1368, 1), (0x643F1374, 1), (0x643F138C, 4),
    (0x643F13A8, 4), (0x643F13B0, 4), (0x643F13C0, 4), (0x643F13D0, 1), (0x643F13DC, 2),
    (0x643F13E4, 4), (0x643F1420, 4), (0x643F1434, 4), (0x643F144C, 8), (0x643F15B0, 4),
    (0x643F1620, 18), (0x643F1634, 4), (0x643F1644, 4), (0x643F165C, 4), (0x643F16D8, 3),
    (0x643F16DC, 1), (0x643F16DE, 1), (0x643F16E4, 2), (0x643F16E7, 2), (0x643F16EA, 1),
    (0x643F16F4, 16), (0x643F1730, 1), (0x643F173C, 1), (0x643F1744, 4), (0x643F1768, 4),
    (0x643F1770, 4), (0x643F17A7, 3), (0x643F17B4, 2), (0x643F17C0, 4), (0x643F17E0, 6),
    (0x643F17F0, 1), (0x643F1A4A, 1), (0x643F1AB6, 2), (0x643F1AC0, 2), (0x643F1AE4, 14),
    (0x643F1B01, 1), (0x643F1B03, 1), (0x643F1B05, 2), (0x643F1B08, 1), (0x643F1B18, 1),
    (0x643F1B20, 4), (0x643F1B2E, 1), (0x643F1B44, 4), (0x643F1B62, 1), (0x643F1B65, 1),
    (0x643F1C60, 4), (0x643F1C70, 3), (0x643F1CAC, 2), (0x643F1CB0, 3), (0x643F1CB8, 2),
    (0x643F1D34, 4), (0x643F1D78, 2), (0x643F1E74, 1), (0x6441CA6E, 1), (0x6441CAD0, 1),
    (0x6441CB07, 1), (0x64423E10, 1), (0x64423E14, 4), (0x64425CAC, 2), (0x64425D10, 1),
    (0x64425D26, 1), (0x64425D58, 2), (0x64425D60, 2), (0x64425D84, 2), (0x64425DAA, 1),
    (0x64425EE0, 1), (0x644289B0, 2), (0x644289B8, 8), (0x64429E4A, 1), (0x64429E8A, 1),
    (0x6442A194, 3), (0x6442A1C8, 1), (0x6442EADB, 1), (0x6442F748, 3), (0x6442F752, 1),
    (0x6442F758, 1), (0x6442F75A, 2), (0x6442F7A2, 2), (0x6442F7AF, 1), (0x6442F7B2, 1),
    (0x6442F7EB, 1), (0x6442F7EE, 1), (0x6442F7F2, 1), (0x6442F807, 1), (0x6442FB1F, 1),
    (0x6442FEC2, 2), (0x6442FEC6, 1), (0x6442FECA, 2), (0x6442FECE, 2), (0x6443E11A, 2),
    (0x6443E44A, 2), (0x6443F9E2, 2), (0x6443F9E6, 4), (0x644870C2, 1), (0x6448712D, 1),
    (0x644871A2, 1), (0x6448B9EF, 1), (0x6448F9A6, 1), (0x6448F9A8, 1), (0x6449AA1E, 3),
    (0x6449AA57, 1), (0x6449AAAE, 1), (0x6449AABA, 1), (0x6449AAC8, 1), (0x6449AAF9, 1),
    (0x6449AB2B, 1), (0x6449AB31, 1), (0x6449AB49, 1), (0x6449AB4E, 1), (0x6449AB65, 1),
    (0x6449AB97, 1), (0x6449ABAA, 1), (0x6449ABAC, 2), (0x6449ABB6, 1), (0x6449ABDE, 1),
    (0x6449ABE0, 1), (0x6449B48B, 1), (0x6449B48E, 1), (0x6449C787, 1), (0x6449C78A, 1),
    (0x6449DEF3, 1), (0x6449DF08, 1), (0x6449DF12, 2), (0x6449E157, 1),
)
# Page numbers relative to the ORIL base. Execute only the updater copy.
TEXT_PAGES = (
    0x013, 0x014, 0x1B5, 0x1D7, 0x1F5, 0x1F6, 0x202, 0x251, 0x253, 0x264, 0x27E, 0x27F, 0x280,
    0x290, 0x29A, 0x29D, 0x29E, 0x2DF, 0x4F2, 0x57B, 0x57F, 0x580, 0x584, 0x587, 0x58E, 0x58F,
    0x590, 0x591, 0x592, 0x593, 0x594, 0x595, 0x596, 0x597, 0x598, 0x599, 0x59A, 0x59D, 0x5AD,
    0x5C5, 0x5C6, 0x5CB, 0x5CC, 0x5CF, 0x5D0, 0x5D6, 0x5EB, 0x5EC, 0x5ED, 0x5EF, 0x5F9, 0x5FA,
    0x5FB, 0x71F, 0x721, 0x723, 0x73F, 0x747, 0x74B, 0x776, 0x777, 0x7C9, 0x7CB, 0x7CC, 0x7EF,
    0x7F0, 0x7F1, 0x7F2, 0x7F4, 0x7F5, 0x7F7, 0x7F8,
)
# Guest BSS destinations plus three initialized data pages. Never executable.
OUTPUT_PAGES = (
    0x6416E000, 0x6416F000, 0x64170000, 0x64177000, 0x641F3000, 0x642FD000, 0x643E7000, 0x643E8000,
    0x643EC000, 0x643ED000, 0x643F0000, 0x643F1000, 0x6443E000, 0x6443F000, 0x64483000, 0x64487000,
    0x6449A000, 0x6449B000, 0x6449F000, 0x644A0000, 0x64563000, 0x64565000, 0x64590000,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def checked(path: Path, size: int, digest: str, setup: str) -> bytes:
    path = long_path(path)
    require(path.is_file(), f"Missing {path}. {setup}")
    require(path.stat().st_size == size, f"Wrong size for {path}, expected {size} bytes")
    data = path.read_bytes()
    require(len(data) == size and sha256(data).hexdigest() == digest,
            f"Wrong identity for {path}, expected SHA-256 {digest}")
    return data


def ensure_ready(image_path: Path, run60: Path) -> tuple[bytes, dict[str, bytes]]:
    meta = json.loads((PROJECT_ROOT / "docs/avcam-map/denominators.json").read_text("utf-8"))["meta"]
    require((meta["image_sha256"], int(meta["image_size"]), int(meta["oril_base"], 0),
             int(meta["oril_version"])) == (IMAGE_SHA256, 16_674_456, BASE, 4),
            "Wrong av-cam map identity")
    image = checked(image_path, 16_674_456, IMAGE_SHA256,
                    "Use python -m tools.research.unpack_firmware firmware/Update_ILCE6400V200.exe "
                    "and supply nflasha3_unpacked/av-cam.bin.")
    states = {}
    for name, digest in PINS.items():
        state = checked(run60 / f"{name}.bin", 24 << 20, digest,
                        "Restore the original archived E8146 run60 files. A new run cannot replace them.")
        for page in TEXT_PAGES:
            offset = page << 12
            require(state[offset:offset + 4096] == image[offset:offset + 4096],
                    f"{name} code mismatch at {BASE + offset:#x}")
        states[name] = state
    return image, states
