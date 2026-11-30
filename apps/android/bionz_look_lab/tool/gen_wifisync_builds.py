#!/usr/bin/env python3
"""Write the app's table of WiFiSync packages (lib/onboarding/wifisync_packages.g.dart).

The app tells the camera's model, firmware and build from what WiFiSync reports.
WiFiSync's GET /status camera_id is a constant of each package:

    cfg.camera_id = 0xA6400000u | (uint32_t)(LIBFSYS_FNV4096 & 0x00FFFFFFu);

(mods/wifisync/wifisync_mod.c), where LIBFSYS_FNV4096 is the FNV-1a of the
first 4096 bytes of the camera's /usr/lib/libInfraFsys.so that the package
pins, one value per build target (``#ifdef TARGET_...`` blocks, chosen by
``build_wsl.sh --target``). The same FNV, read over USB, names the build of a
camera that does not run WiFiSync yet.

This script reads those constants from the mod's sources, so the table cannot
drift from them. The model, firmware and build of each target are the facts the
mod's README states; the script checks that the README and build_wsl.sh still
name each target and build, and that the camera_id formula is unchanged.

The Mods tab reads the same fingerprint over USB to choose a mod file per build:
``assets/mods/phone_mods.json`` carries its own copy (``build_probe``, written
by ``tool/fetch_mods.py`` from the same ``LIBFSYS_FNV4096`` constants). Both are
derived from ``wifisync_mod.c``; this script fails, when it writes and with
``--check``, if they name a fingerprint's build differently or if one lacks a
fingerprint the other has, so the two tables cannot drift apart.

The multi-body WiFiSync package (camera profiles: one JSON per body and build
in ``mods/wifisync/camera_profiles/``) reports one camera_id per body and build:
the ILCE-6400 keeps the two ids above, other bodies mix their body code into
the low 24 bits, because the ILCE-6100 and the ILCE-7RM3A share the ILCE-6400
8.2.6.0 libInfraFsys.so. When the sources carry that folder, the table is read
from its profiles (``identity``, ``camera_id``, the libInfraFsys.so FNV).
``PROFILE_PACKAGES`` lists the bodies that package adds: a row the sources do
not have yet is added as written, a row they have must be the same, so the
phone names these bodies before and after the profiles reach the sources
without a second table to keep. ``FORMER_CAMERA_IDS`` keeps ids a package
reported before, so a camera running an older build of it is still named.
Two packages never share a camera_id, and one body never maps a fingerprint to
two builds.

The sources come from the working tree, or from a git ref (``--ref``): this
app branch may carry an older mods/ folder than the mod's own branch. The ref
is written in the generated file, and ``--check`` reads it from there.

Usage, from anywhere:
    python3 apps/android/bionz_look_lab/tool/gen_wifisync_builds.py --ref upstream/main
    python3 apps/android/bionz_look_lab/tool/gen_wifisync_builds.py --check   # fail if stale
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = APP_DIR.parents[2]
MOD_DIR = "mods/wifisync"
OUTPUT = APP_DIR / "lib" / "onboarding" / "wifisync_packages.g.dart"
PHONE_MODS = APP_DIR / "assets" / "mods" / "phone_mods.json"

# target (build_wsl.sh --target), its -D define (None: the default package),
# model, firmware shown in the menu, Sony CE Linux build (mods/wifisync/README.md).
TARGETS = (
    ("ilce_6400", None, "ILCE-6400", "2.00", "8.2.6.0"),
    ("ilce_6400_8257", "TARGET_ILCE6400_8257", "ILCE-6400", "2.00", "8.2.5.7"),
)

# Bodies the multi-body WiFiSync package adds, as their camera profiles state
# them (mods/wifisync/camera_profiles/<file>, upstream WiFiSync PRs): target,
# model, firmware in the menu ("" where the profile says "unknown"), Sony CE
# Linux build, libInfraFsys.so FNV-1a of 4 KiB, /status camera_id.
PROFILE_PACKAGES = (
    # ilce6400a-fw101-8276.json
    ("ilce_6400a", "ILCE-6400A", "1.01", "8.2.7.6", 0x70BB59F6, 0xA67AF9EF),
    # ilce6100-fwunk-8260.json
    ("ilce_6100", "ILCE-6100", "", "8.2.6.0", 0xE1C5B626, 0xA6442AD5),
    # ilce7rm3a-fwunk-8260.json
    ("ilce_7rm3a", "ILCE-7RM3A", "", "8.2.6.0", 0xE1C5B626, 0xA6E7A869),
)

# camera_ids a package reported before, still mapped to it. Test builds of the
# ILCE-6400A package from before camera profiles took camera_id from
# libInfraFsys.so alone: 0xA6400000 | (0x70BB59F6 & 0x00FFFFFF).
FORMER_CAMERA_IDS = {"ilce_6400a": (0xA6FB59F6,)}

PROFILE_DIR = f"{MOD_DIR}/camera_profiles"
PROFILE_SCHEMA = "wifisync-camera-profile/1"

CAMERA_ID_FORMULA = re.compile(
    r"camera_id\s*=\s*0xA6400000u\s*\|\s*\(uint32_t\)\(LIBFSYS_FNV4096\s*&\s*0x00FFFFFFu\)"
)
SOURCE_LINE = re.compile(r"^// Source: (\S+)$", re.MULTILINE)


class Stale(Exception):
    pass


def read_source(name: str, ref: str | None) -> str:
    path = f"{MOD_DIR}/{name}"
    if ref is None:
        return (REPO_ROOT / path).read_text(encoding="utf-8")
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "show", f"{ref}:{path}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def profile_names(ref: str | None) -> list[str]:
    """The camera profile files of the sources, in name order; [] without the folder."""
    if ref is None:
        folder = REPO_ROOT / PROFILE_DIR
        return sorted(f.name for f in folder.glob("*.json")) if folder.is_dir() else []
    listing = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-tree", "--name-only", ref, f"{PROFILE_DIR}/"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted(Path(line).name for line in listing.splitlines() if line.endswith(".json"))


def defines_for(source: str, defined: set[str]) -> dict[str, str]:
    """#define NAME VALUE lines active with [defined], through #ifdef/#ifndef/#else/#endif."""
    out: dict[str, str] = {}
    stack: list[tuple[bool, bool]] = []  # (this branch active, parent active)
    active = True
    for raw in source.splitlines():
        line = raw.strip()
        if m := re.match(r"#\s*if(n?)def\s+(\w+)", line):
            taken = (m.group(2) in defined) != (m.group(1) == "n")
            stack.append((taken, active))
            active = active and taken
        elif re.match(r"#\s*if\b", line):
            raise Stale(f"unsupported conditional in wifisync_mod.c: {line}")
        elif re.match(r"#\s*else\b", line):
            taken, parent = stack[-1]
            stack[-1] = (not taken, parent)
            active = parent and not taken
        elif re.match(r"#\s*endif\b", line):
            _, parent = stack.pop()
            active = parent
        elif active and (m := re.match(r"#\s*define\s+(\w+)\s+(\S+)", line)):
            out[m.group(1)] = m.group(2)
    return out


def package(
    target: str, model: str, firmware: str, build: str, fnv: int, camera_id: int
) -> dict[str, object]:
    return {
        "target": target,
        "model": model,
        "firmware": firmware,
        "build": build,
        "fnv": fnv,
        "camera_id": camera_id,
    }


def profile_packages(ref: str | None, names: list[str]) -> list[dict[str, object]]:
    """One package per camera profile, as the profile states it."""
    out = []
    for name in names:
        try:
            prof = json.loads(read_source(f"camera_profiles/{name}", ref))
            if prof.get("schema") != PROFILE_SCHEMA:
                raise Stale(f"camera_profiles/{name}: schema is not {PROFILE_SCHEMA}")
            ident = prof["identity"]
            firmware = str(ident["firmware"])
            out.append(
                package(
                    str(ident["target"]),
                    str(ident["body"]),
                    "" if firmware.lower() == "unknown" else firmware,
                    str(ident["build"]),
                    int(prof["files"]["libInfraFsys.so"]["fnv1a32_first_4096"], 16),
                    int(prof["camera_id"], 16),
                )
            )
        except (KeyError, TypeError, ValueError) as e:
            raise Stale(f"camera_profiles/{name}: unreadable ({e!r})") from e
    return out


def packages(ref: str | None) -> list[dict[str, object]]:
    """Every package: from the camera profiles when the sources carry them,
    else from wifisync_mod.c's targets and PROFILE_PACKAGES."""
    names = profile_names(ref)
    out = profile_packages(ref, names) if names else mod_packages(ref)
    by_target = {p["target"]: p for p in out}
    for row in PROFILE_PACKAGES:
        p = package(*row)
        known = by_target.get(p["target"])
        if known is None:
            out.append(p)
        elif known != p:
            raise Stale(
                f"PROFILE_PACKAGES row {p['target']} differs from the sources ({known}): update it"
            )
    seen: dict[int, str] = {}
    for p in out:
        p["former_ids"] = FORMER_CAMERA_IDS.get(str(p["target"]), ())
        for cid in (p["camera_id"], *p["former_ids"]):
            if cid in seen:
                raise Stale(f"camera_id {cid:08x} names both {seen[cid]} and {p['target']}")
            seen[cid] = str(p["target"])
    builds: dict[tuple[object, object], object] = {}
    for p in out:
        key = (p["model"], p["fnv"])
        if builds.setdefault(key, p["build"]) != p["build"]:
            raise Stale(f"{p['model']} fingerprint {p['fnv']:08x} names two builds")
    return out


def mod_packages(ref: str | None) -> list[dict[str, object]]:
    """The packages of wifisync_mod.c's #ifdef targets (before camera profiles)."""
    mod = read_source("wifisync_mod.c", ref)
    build_sh = read_source("build_wsl.sh", ref)
    readme = read_source("README.md", ref)
    if not CAMERA_ID_FORMULA.search(mod):
        raise Stale("wifisync_mod.c no longer sets camera_id from LIBFSYS_FNV4096 as this table assumes")
    out = []
    for target, define, model, firmware, build in TARGETS:
        if define is not None and not re.search(
            rf'"\$TARGET"\s*==\s*"{target}".*?-D{define}=1', build_sh, re.DOTALL
        ):
            raise Stale(f"build_wsl.sh does not build --target {target} with -D{define}")
        if target not in readme or build not in readme:
            raise Stale(f"README.md does not name target {target} and build {build}")
        value = defines_for(mod, {define} if define else set()).get("LIBFSYS_FNV4096")
        if value is None:
            raise Stale(f"no LIBFSYS_FNV4096 for target {target}")
        fnv = int(value.rstrip("uUlL"), 16)
        out.append(package(target, model, firmware, build, fnv, 0xA6400000 | (fnv & 0x00FFFFFF)))
    return out


def check_build_probe(pkgs: list[dict[str, object]]) -> None:
    """The Mods tab's fingerprint table (phone_mods.json build_probe) must
    name every package's fingerprint with the same build, and nothing more."""
    import json

    manifest = json.loads(PHONE_MODS.read_text(encoding="utf-8"))
    for target in manifest.get("targets", []):
        probe = target.get("build_probe")
        if not isinstance(probe, dict):
            continue
        model = target.get("model")
        table = {k.lower(): v for k, v in probe.get("fnv1a32", {}).items()}
        ours = {f"{p['fnv']:08x}": p["build"] for p in pkgs if p["model"] == model}
        if table != ours:
            raise Stale(
                f"{PHONE_MODS.relative_to(REPO_ROOT)} build_probe for {model} {table} "
                f"differs from the WiFiSync packages {ours}: run tool/fetch_mods.py"
            )


def render(ref: str | None) -> str:
    source = ref or "working-tree"
    rows = []
    pkgs = packages(ref)
    check_build_probe(pkgs)
    for p in pkgs:
        former = ", ".join(f"'{cid:08x}'" for cid in p["former_ids"])
        rows.append(
            "  WifiSyncPackage(\n"
            f"    cameraId: '{p['camera_id']:08x}',\n"
            + (f"    formerCameraIds: [{former}],\n" if former else "")
            + f"    libFsysFnv4096: '{p['fnv']:08x}',\n"
            f"    target: '{p['target']}',\n"
            f"    modelCode: '{p['model']}',\n"
            f"    firmware: '{p['firmware']}',\n"
            f"    build: '{p['build']}',\n"
            "  ),\n"
        )
    return (
        "// GENERATED by tool/gen_wifisync_builds.py from mods/wifisync\n"
        "// (camera_profiles/, or wifisync_mod.c, build_wsl.sh, README.md and the\n"
        "// tool's PROFILE_PACKAGES). Do not edit: run the tool.\n"
        f"// Source: {source}\n"
        "\n"
        "import 'camera_identity.dart' show WifiSyncPackage;\n"
        "\n"
        "/// Every WiFiSync package, one per body and build, with the camera_id its\n"
        "/// /status reports and the libInfraFsys.so fingerprint it pins.\n"
        "const wifiSyncPackages = <WifiSyncPackage>[\n" + "".join(rows) + "];\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ref", help="git ref to read mods/wifisync from (default: the working tree)")
    parser.add_argument("--check", action="store_true", help="fail if the generated file is stale")
    args = parser.parse_args()
    ref = args.ref
    if args.check and ref is None and OUTPUT.is_file():
        m = SOURCE_LINE.search(OUTPUT.read_text(encoding="utf-8"))
        if m and m.group(1) != "working-tree":
            ref = m.group(1)
    try:
        text = render(ref)
    except (Stale, subprocess.CalledProcessError, OSError) as e:
        print(f"gen_wifisync_builds: {e}", file=sys.stderr)
        return 1
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.relative_to(REPO_ROOT)} is stale: run tool/gen_wifisync_builds.py", file=sys.stderr)
            return 1
        print(f"{OUTPUT.relative_to(REPO_ROOT)} is up to date ({ref or 'working tree'}).")
        return 0
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO_ROOT)} from {ref or 'the working tree'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
