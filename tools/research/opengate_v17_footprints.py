"""Memory footprints of the ILCE-7M3 4.04 mods that can share a Mod Loader v2 session with Open Gate 7M3 and
LiveView Desqueeze 7M3, and an overlap check.

Two address spaces are kept apart:
  * "imelf": code hooks in im.elf, as ILCE-7M3 reference-layout addresses
    (tools/native_camera/mlv2/reference_layout_ilce7m3.txt). Every hook moves with its own library, so two hooks
    can only collide when they hit the same library offset; comparing reference addresses is exact for that.
  * "pa": camera-core (av-cam) physical addresses written through /dev/mem by the other mods
    (PA = av-cam VA - 0x60000000).
Sources are cited per entry (file and constant). Lengths marked "bound" are upper bounds chosen for the check, not
measured sizes.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Range:
    owner: str
    space: str      # "imelf" or "pa"
    start: int
    length: int
    what: str
    source: str

    @property
    def end(self) -> int:
        return self.start + self.length

    def overlaps(self, other: "Range") -> bool:
        return self.space == other.space and self.start < other.end and other.start < self.end


def _rows(owner: str, base: int, stride: int, idx: range, what: str, source: str) -> list[Range]:
    return [Range(owner, "pa", base + stride * i, stride, f"{what} {i}", source) for i in idx]


CINE422_HD1080_SITES = (  # mods/cine422/cine422.c TARGET_ILCE7M3 HD1080_SITES (PA, length)
    (0x0433A3AC, 4), (0x0433A3B0, 4), (0x0433A3F4, 4), (0x0433A3F8, 4), (0x0433A418, 4), (0x0433A41C, 4),
    (0x03958FA6, 6), (0x039590C0, 6), (0x03957C5E, 4), (0x03957CD6, 4), (0x039313FA, 2), (0x03931422, 8),
    (0x0393145E, 8), (0x0393149A, 8), (0x039314D6, 8), (0x03931512, 8), (0x03689922, 2), (0x039F1360, 26),
    (0x03934E00, 8),
)

OTHER_MODS: list[Range] = [
    # im.elf hooks (reference layout)
    Range("ModsTabLook", "imelf", 0x06AD59FE, 12, "libObj +0x8159FE OSD resource lookup",
          "mods/mods_tab_look/build_mtl_v2_macos.sh HOOK_ADDR"),
    Range("MenuTouchFull", "imelf", 0x068A6DD8, 12, "libObj +0x5E6DD8 release", "build_mtf_v2_macos.sh HOOK_REL"),
    Range("MenuTouchFull", "imelf", 0x068A6EE4, 12, "libObj +0x5E6EE4 press", "build_mtf_v2_macos.sh HOOK_PRS"),
    Range("FilmSims3D", "imelf", 0x06B23F9C, 12, "libObj EventManager::push+0x14", "build_film_sims_3d.py"),
    Range("RecipeLab", "imelf", 0x06B23F88, 12, "libObj EventManager::push+0", "build_recipe_lab.py HOOK_ADDR"),
    Range("RearLcd60fps", "imelf", 0x040B5204, 12, "libbackup Backup_read +0x1204",
          "A3 report coexistence table (not in pack v4)"),
    Range("ModLoaderV2", "imelf", 0x1436C000 + 0x5828CA, 12, "viewUnified2 set_root", "ilce7m3_layout.py / A3"),
    Range("ModLoaderV2", "imelf", 0x1436C000 + 0x582A20, 12, "viewUnified2 refresh", "ilce7m3_layout.py / A3"),
    Range("ModLoaderV2", "imelf", 0x1436C000 + 0x582FD0, 12, "viewUnified2 open_item", "ilce7m3_layout.py / A3"),
    # av-cam physical writes through /dev/mem
    *_rows("Cine422", 0x03E34054, 0x64, range(0, 15), "config_start_param_avc row",
           "cine422.c CINE_ROW_BASE_PA (rows 0..14)"),
    *_rows("Cine422", 0x03E389F4, 0x28, range(0, 6), "create_ch 4K record", "cine422.c CINE_CH_4K_BASE_PA"),
    *_rows("Cine422", 0x03E38B84, 0x28, range(0, 5), "create_ch HD record (row 10+)", "cine422.c CINE_CH_HD_BASE_PA"),
    *[Range("Cine422", "pa", pa, n, "HD 1080 comp0 site", "cine422.c HD1080_SITES") for pa, n in CINE422_HD1080_SITES],
    Range("Arrivederci", "pa", 0x03E7D90C, 0x4000, "EC record 31 gamma (length: bound)",
          "arrivederci.c TARGET_ILCE7M3 GAMMA_PA"),
    Range("FilmSims3D", "pa", 0x04860000, 0x8000, "LIRO tail SHM + hook code", "zvp_color_shm.h"),
    Range("FilmSims3D", "pa", 0x04725618, 0x40, "CC_Cap / CC_MonLV vtables (length: bound)", "zvp_color_shm.h"),
    Range("FilmSims3D", "pa", 0x22A80000, 0x96000, "OSD plane A 640x480x2", "film_sims_3d.c OSD_A_PA"),
    Range("FilmSims3D", "pa", 0x22B16000, 0x96000, "OSD plane B 640x480x2", "film_sims_3d.c OSD_B_PA"),
]

DESQUEEZE: list[Range] = [
    Range("LiveViewDesqueeze", "imelf", 0x055CF464, 14, "libBizFw +0x39464 VdfCh::setYUVLayout entry",
          "mods/liveview_desqueeze_7m3/build_macos.sh"),
    Range("LiveViewDesqueeze", "imelf", 0x065140FA, 14, "libObj +0x2540FA ExecCommandSetYuvLayout send",
          "mods/liveview_desqueeze_7m3/build_macos.sh"),
]


def opengate_ranges(plan_mode: dict) -> list[Range]:
    """av-cam PA ranges of one plan mode (tools/research/opengate_7m3_plan.build_plan()["modes"][X])."""
    out = []
    for s in plan_mode["sites"]:
        if s["region"] == "avcam":
            out.append(Range("OpenGate7M3", "pa", int(s["pa"], 16), s["length"], s["block"], "kit design header"))
    return out


def collisions(mine: list[Range], others: list[Range] = OTHER_MODS) -> list[tuple[Range, Range]]:
    return [(a, b) for a in mine for b in others if a.overlaps(b)]
