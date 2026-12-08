"""Publish every file of a folder as one pre-release of this repository on Forgejo (or Gitea).

Used by .forgejo/workflows/package.yml after all package jobs have finished:

    python3 installer/publish_release.py --dir release

Reads the standard Actions variables (GITHUB_SERVER_URL, GITHUB_REPOSITORY, GITHUB_SHA,
GITHUB_REF_NAME, GITHUB_EVENT_NAME, GITHUB_RUN_NUMBER), the token from TOKEN, and the versions
that installer/package_versions.sh wrote to the environment. A tag push publishes under that tag; a manual
run creates packages-<commit date>-<commit>-r<run number> on the built commit. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DESCRIPTIONS = {
    "BionzX-Mod-Manager-linux-x86_64.AppImage": "Mod Manager, Linux x86_64 AppImage (chmod +x, run)",
    "BionzX-Mod-Manager-macos-x64.dmg": "Mod Manager, macOS Intel",
    "BionzX-Mod-Manager-macos-arm64.dmg": "Mod Manager, macOS Apple silicon",
    "BionzX-Mod-Manager-Setup.exe": "Mod Manager, Windows x64 installer (admin; sets up the camera USB driver)",
    "BionzX-Mod-Manager-win64-portable.zip": "Mod Manager, Windows x64 portable",
    "BIONZ-Look-Lab-linux-x86_64.AppImage": "Look Lab, Linux x86_64 AppImage",
    "BIONZ-Look-Lab-macos-universal.dmg": "Look Lab, macOS universal (Intel + Apple silicon)",
    "BIONZ-Look-Lab-Setup.exe": "Look Lab, Windows x64 installer (no admin needed)",
    "BIONZ-Look-Lab-win64-portable.zip": "Look Lab, Windows x64 portable",
    "BIONZ-Look-Lab-Android-arm64.apk": "Look Lab Android app (64-bit ARM phones, Android 10+)",
    "SHA256SUMS.txt": "SHA-256 of every file: sha256sum -c SHA256SUMS.txt",
}


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        sys.exit(f"error: environment variable {name} is not set")
    return value


def describe(name: str) -> str:
    if name.startswith("bionzx-mod-manager_") and name.endswith(".deb"):
        return "Mod Manager, Debian/Ubuntu package (adds the Sony camera udev rule)"
    if name.startswith("bionz-look-lab_") and name.endswith(".deb"):
        return "Look Lab, Debian/Ubuntu package"
    return DESCRIPTIONS.get(name, "")


def request(method: str, url: str, token: str, body: bytes | None = None,
            content_type: str = "application/json") -> dict:
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", f"token {token}")
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            text = resp.read().decode("utf-8") or "{}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        sys.exit(f"error: {method} {url} -> HTTP {exc.code}: {detail}")
    return json.loads(text)


def multipart(field: str, path: Path) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    return head + path.read_bytes() + tail, f"multipart/form-data; boundary={boundary}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, required=True, help="folder whose files become release assets")
    args = parser.parse_args()

    files = sorted(p for p in args.dir.iterdir() if p.is_file())
    if not files:
        sys.exit(f"error: {args.dir} has no files")

    server = env("GITHUB_SERVER_URL").rstrip("/")
    repo = env("GITHUB_REPOSITORY")
    sha = env("GITHUB_SHA")
    token = env("TOKEN")
    build_id = env("BUILD_ID")
    if env("GITHUB_EVENT_NAME", "") == "push":
        tag = env("GITHUB_REF_NAME")
    else:
        stamp = build_id.removeprefix("git").replace(".", "-")
        tag = f"packages-{stamp}-r{env('GITHUB_RUN_NUMBER', '0')}"

    rows = "\n".join(
        f"| `{p.name}` | {describe(p.name)} | {p.stat().st_size / 1048576:.1f} MB |" for p in files
    )
    body = f"""Packages built by the local Forgejo runners from commit `{sha}` ({build_id}).

| App | Version |
| :--- | :--- |
| BIONZ X Mod Manager | {os.environ.get('MOD_MANAGER_VERSION', '?')} (.deb {os.environ.get('MOD_MANAGER_DEB_VERSION', '?')}) |
| BIONZ Look Lab | {os.environ.get('LOOK_LAB_VERSION', '?')} (.deb {os.environ.get('LOOK_LAB_DEB_VERSION', '?')}) |
| BIONZ Look Lab Android | {os.environ.get('ANDROID_VERSION', '?')} |

| File | What it is | Size |
| :--- | :--- | ---: |
{rows}

Notes
- Nothing is signed by a publisher. Windows SmartScreen may ask (More info, Run anyway); on macOS
  right-click the app and choose Open the first time (see READ ME FIRST.txt in each DMG).
- Linux Mod Manager: the .deb installs a udev rule so the signed-in user can reach Sony cameras
  over USB. With the AppImage, copy `usr/share/bionzx-mod-manager/60-bionzx-sony-camera.rules`
  (run the AppImage with `--appimage-extract` to get it) to `/etc/udev/rules.d/`.
- Android: unless the repository has the BIONZ_APK_KEYSTORE_* secrets, the APK carries a debug
  signature that changes on every build; uninstall the previous build before installing.
"""
    api = f"{server}/api/v1/repos/{repo}"
    payload = {
        "tag_name": tag,
        "target_commitish": sha,
        "name": f"Packages {tag}",
        "body": body,
        "draft": False,
        "prerelease": True,
    }
    release = request("POST", f"{api}/releases", token, json.dumps(payload).encode("utf-8"))
    print(f"Created release {release.get('id')} for tag {tag}")
    for path in files:
        data, ctype = multipart("attachment", path)
        query = urllib.parse.urlencode({"name": path.name})
        request("POST", f"{api}/releases/{release['id']}/assets?{query}", token, data, ctype)
        print(f"  uploaded {path.name} ({path.stat().st_size / 1048576:.1f} MB)")
    print(release.get("html_url", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
