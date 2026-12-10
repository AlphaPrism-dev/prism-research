"""Publish every file of a folder as one pre-release of this repository on GitHub or Forgejo/Gitea.

Used by .github/workflows/release-packages.yml after all package jobs have finished:

    python3 installer/publish_release.py --dir release [--draft]

The workflow runs unchanged on GitHub Actions and on Forgejo Actions runners; GITHUB_API_URL says
which release API to use (GitHub REST, or Forgejo/Gitea /api/v1). Reads the standard Actions
variables (GITHUB_SERVER_URL, GITHUB_API_URL, GITHUB_REPOSITORY, GITHUB_SHA, GITHUB_REF,
GITHUB_RUN_NUMBER), the token from TOKEN, and the versions that installer/package_versions.sh wrote
to the environment. A tag build publishes under that tag; any other run creates
packages-<commit date>-<commit>-r<run number> on the built commit. Running it again for the same tag
reuses the release and uploads only the missing files. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DESCRIPTIONS = {
    "BionzX-Mod-Manager-linux-x86_64.AppImage": "Mod Manager, Linux x86_64 AppImage (chmod +x, run)",
    "BionzX-Mod-Manager-macos-universal.dmg": "Mod Manager, macOS universal (Intel + Apple silicon)",
    "BionzX-Mod-Manager-Setup.exe": "Mod Manager, Windows x64 installer (admin; sets up the camera USB driver)",
    "BionzX-Mod-Manager-win64-portable.zip": "Mod Manager, Windows x64 portable",
    "BIONZ-Look-Lab-linux-x86_64.AppImage": "Look Lab, Linux x86_64 AppImage",
    "BIONZ-Look-Lab-macos-universal.dmg": "Look Lab, macOS universal (Intel + Apple silicon)",
    "BIONZ-Look-Lab-Setup.exe": "Look Lab, Windows x64 installer (no admin needed)",
    "BIONZ-Look-Lab-win64-portable.zip": "Look Lab, Windows x64 portable",
    "BIONZ-Look-Lab-Android-arm64.apk": "Look Lab Android app (64-bit ARM phones, Android 10+)",
    "SHA256SUMS.txt": "SHA-256 of every file: sha256sum -c SHA256SUMS.txt",
}
# GitHub renames release assets whose names have other characters (a "+" becomes "."), which
# would break SHA256SUMS.txt; the workflow renames the files before it writes the checksums.
SAFE_NAME = re.compile(r"[A-Za-z0-9._-]+")


class ApiError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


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
            content_type: str = "application/json") -> dict | list:
    req = urllib.request.Request(url, data=body, method=method)
    # "token <token>" works for GitHub and for Forgejo/Gitea.
    req.add_header("Authorization", f"token {token}")
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            text = resp.read().decode("utf-8") or "{}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise ApiError(exc.code, f"{method} {url} -> HTTP {exc.code}: {detail}") from None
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


def release_notes(files: list[Path], sha: str, build_id: str) -> str:
    rows = "\n".join(
        f"| `{p.name}` | {describe(p.name)} | {p.stat().st_size / 1048576:.1f} MB |" for p in files
    )
    return f"""Packages built from commit `{sha}` ({build_id}).

| App | Version |
| :--- | :--- |
| BIONZ X Mod Manager | {os.environ.get('MOD_MANAGER_VERSION', '?')} (.deb {os.environ.get('MOD_MANAGER_DEB_VERSION', '?')}) |
| BIONZ Look Lab | {os.environ.get('LOOK_LAB_VERSION', '?')} (.deb {os.environ.get('LOOK_LAB_DEB_VERSION', '?')}) |
| BIONZ Look Lab Android | {os.environ.get('ANDROID_VERSION', '?')} |

| File | What it is | Size |
| :--- | :--- | ---: |
{rows}

Notes
- Windows files are signed only when the repository has a signing certificate; otherwise SmartScreen
  may ask (More info, Run anyway). On macOS right-click the app and choose Open the first time (see
  READ ME FIRST.txt in each DMG); the apps are not notarized.
- Linux Mod Manager: the .deb installs a udev rule so the signed-in user can reach Sony cameras
  over USB. With the AppImage, copy `usr/share/bionzx-mod-manager/60-bionzx-sony-camera.rules`
  (run the AppImage with `--appimage-extract` to get it) to `/etc/udev/rules.d/`.
- Android: unless the repository has the BIONZ_APK_KEYSTORE_* secrets, the APK carries a debug
  signature that changes on every build; uninstall the previous build before installing.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, required=True, help="folder whose files become release assets")
    parser.add_argument("--draft", action="store_true", help="create the release as a draft (not public yet)")
    args = parser.parse_args()

    files = sorted(p for p in args.dir.iterdir() if p.is_file())
    if not files:
        sys.exit(f"error: {args.dir} has no files")

    server = env("GITHUB_SERVER_URL").rstrip("/")
    api_root = (os.environ.get("GITHUB_API_URL") or f"{server}/api/v1").rstrip("/")
    # Forgejo and Gitea serve /api/v1; GitHub serves api.github.com (or /api/v3 on GitHub Enterprise).
    github = not api_root.endswith("/api/v1")
    repo = env("GITHUB_REPOSITORY")
    sha = env("GITHUB_SHA")
    token = env("TOKEN")
    build_id = env("BUILD_ID")
    ref = os.environ.get("GITHUB_REF", "")
    if ref.startswith("refs/tags/"):
        tag = ref.removeprefix("refs/tags/")
    else:
        stamp = build_id.removeprefix("git").replace(".", "-")
        tag = f"packages-{stamp}-r{env('GITHUB_RUN_NUMBER', '0')}"
    if github:
        unsafe = [p.name for p in files if not SAFE_NAME.fullmatch(p.name)]
        if unsafe:
            sys.exit(f"error: GitHub would rename these assets (use only A-Z a-z 0-9 . _ -): {', '.join(unsafe)}")

    api = f"{api_root}/repos/{repo}"
    payload = {
        "tag_name": tag,
        "target_commitish": sha,
        "name": f"Packages {tag}",
        "body": release_notes(files, sha, build_id),
        "draft": args.draft,
        "prerelease": True,
    }
    try:
        release = request("POST", f"{api}/releases", token, json.dumps(payload).encode("utf-8"))
        print(f"Created {'draft ' if args.draft else ''}release {release.get('id')} for tag {tag}")
    except ApiError as exc:
        # 422 (GitHub) or 409 (Forgejo/Gitea): this tag already has a release, from an earlier attempt.
        if exc.code not in (409, 422):
            sys.exit(f"error: {exc}")
        try:
            release = request("GET", f"{api}/releases/tags/{urllib.parse.quote(tag)}", token)
        except ApiError:
            sys.exit(f"error: {exc}")
        print(f"Reusing release {release.get('id')} for tag {tag}")

    existing = {asset["name"] for asset in release.get("assets", [])}
    for path in files:
        if path.name in existing:
            print(f"  {path.name} is already attached")
            continue
        try:
            if github:
                upload = release["upload_url"].split("{", 1)[0]
                query = urllib.parse.urlencode({"name": path.name, "label": describe(path.name) or path.name})
                request("POST", f"{upload}?{query}", token, path.read_bytes(), "application/octet-stream")
            else:
                data, ctype = multipart("attachment", path)
                query = urllib.parse.urlencode({"name": path.name})
                request("POST", f"{api}/releases/{release['id']}/assets?{query}", token, data, ctype)
        except ApiError as exc:
            sys.exit(f"error: {exc}")
        print(f"  uploaded {path.name} ({path.stat().st_size / 1048576:.1f} MB)")
    print(release.get("html_url", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
