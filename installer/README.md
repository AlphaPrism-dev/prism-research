# Packaging

Installable packages for the two desktop apps and the Android app. The apps themselves are built
by the existing scripts in [`scripts/`](../scripts); the files here wrap the results.

| App | Linux | macOS | Windows | Android |
| :--- | :--- | :--- | :--- | :--- |
| BIONZ X Mod Manager | `BionzX-Mod-Manager-linux-x86_64.AppImage`, `bionzx-mod-manager_<ver>_amd64.deb` | `BionzX-Mod-Manager-macos-universal.dmg` | `BionzX-Mod-Manager-Setup.exe`, `BionzX-Mod-Manager-win64-portable.zip` | |
| BIONZ Look Lab | `BIONZ-Look-Lab-linux-x86_64.AppImage`, `bionz-look-lab_<ver>_amd64.deb` | `BIONZ-Look-Lab-macos-universal.dmg` | `BIONZ-Look-Lab-Setup.exe`, `BIONZ-Look-Lab-win64-portable.zip` | `BIONZ-Look-Lab-Android-arm64.apk` |

## Files

| Path | What it does |
| :--- | :--- |
| [`linux/package_linux.sh`](linux/package_linux.sh) | AppImage (appimagetool) and .deb (dpkg-deb; `Depends` from dpkg-shlibdeps) from a built app |
| [`linux/bionzx-mod-manager.sh`](linux/bionzx-mod-manager.sh) | Mod Manager launcher: AppImage `AppRun` and `/usr/bin/bionzx-mod-manager` |
| [`linux/60-bionzx-sony-camera.rules`](linux/60-bionzx-sony-camera.rules) | udev rule: the signed-in user may open Sony (`054c`) USB devices; installed by the Mod Manager .deb |
| [`linux/*.desktop`](linux) | Menu entries (the Mod Manager one has a "practice mode" action) |
| [`macos/package_dmg.sh`](macos/package_dmg.sh) | DMG with the `.app` (Mod Manager: PyInstaller's bundle; Look Lab: built here, universal when given two binaries). Refuses a universal app with a single-slice Mach-O file |
| [`macos/universal_python.sh`](macos/universal_python.sh) | Universal2 CPython for the universal Mod Manager: the x86_64 and arm64 python-build-standalone builds merged with `lipo` (no sudo), cached |
| [`macos/universal2_wheels.py`](macos/universal2_wheels.py) | Makes the packaging venv universal2: the universal2 wheel where a project publishes one, else the x86_64 and arm64 wheels fused with `lipo` |
| [`icons/`](icons) | PNG/ICO/ICNS icons; `make_icons.py` regenerates them |
| [`package_versions.sh`](package_versions.sh) | Versions: Mod Manager from the newest `mod-manager-v*` tag, Look Lab from `apps/isp-studio/Cargo.toml` |
| [`publish_release.py`](publish_release.py) | Creates one pre-release with every package (CI); talks to GitHub or to Forgejo/Gitea |
| [`../installer/BIONZ-Look-Lab.iss`](../installer/BIONZ-Look-Lab.iss) | Look Lab Windows installer (per-user, no admin) |
| [`../.github/workflows/release-packages.yml`](../.github/workflows/release-packages.yml) | Builds and tests everything, then publishes (CI) |

## Build locally

Each package is built on its own platform. Run from the repository root.

**Mod Manager, Linux** (Ubuntu 22.04 or newer; see the workflow for the apt packages):

```bash
eval "$(bash installer/package_versions.sh | sed 's/^/export /')"
bash scripts/build_mod_manager_exe.sh --include-debugger-binaries --version "$MOD_MANAGER_VERSION"
bash installer/linux/package_linux.sh --app mod-manager --version "$MOD_MANAGER_VERSION" --deb-version "$MOD_MANAGER_DEB_VERSION"
```

**Mod Manager, macOS** (one universal app for Intel and Apple silicon, built on either kind of Mac;
no sudo, the universal2 Python lands in `~/Library/Caches/bionz-universal-python`):

```bash
bash scripts/build_mod_manager_exe.sh --include-debugger-binaries --universal2 --version 0.1.0
bash installer/macos/package_dmg.sh --app mod-manager --version 0.1.0   # BionzX-Mod-Manager-macos-universal.dmg
```

Without `--universal2` the build uses the first `python3` on PATH and makes an app for this Mac's
CPU only (`-macos-x64.dmg` or `-macos-arm64.dmg`).

**Mod Manager, Windows**: as in upstream's `release-mod-manager.yml`: `installer\build_wdi_simple.ps1`,
`scripts\build_mod_manager_exe.ps1 -WdiSimpleDir build\libwdi\out -Version 0.1.0`, then
`ISCC installer\BionzX-Mod-Manager.iss`. libwdi needs Visual Studio 2022 with the MSVC x64 **and
ARM64** build tools (it embeds driver installers for x86, x64 and ARM64), 7-Zip on PATH, git and curl.

**Look Lab, Linux / macOS**:

```bash
bash scripts/build_look_lab_release.sh --skip-tests
bash installer/linux/package_linux.sh --app look-lab --version 0.1.0          # Linux
# macOS universal: also build the other slice, then give both binaries
(cd apps/isp-studio && cargo build --release -p bionz-app --target aarch64-apple-darwin)
bash installer/macos/package_dmg.sh --app look-lab --version 0.1.0 \
  --binary dist/BIONZ-Look-Lab-macos-x64/bionz-look-lab \
  --binary apps/isp-studio/target/aarch64-apple-darwin/release/bionz-look-lab
```

**Look Lab, Windows**: `scripts\build_look_lab_release.ps1 -SkipTests`, then
`ISCC /DAppVersion=0.1.0 installer\BIONZ-Look-Lab.iss`.

**Android**: see the `android-apk` job (Flutter 3.50.1, JDK 21, NDK 28.2.13676358), or upstream's
`release-look-lab-android.yml`.

## CI

`.github/workflows/release-packages.yml` runs on GitHub-hosted runners, and unchanged on self-hosted
Forgejo Actions runners with the same labels (`publish_release.py` picks the release API from
`GITHUB_API_URL`). It runs for a `packages-v*` tag, which publishes a pre-release under that tag, or
from Actions > Run workflow with two inputs:

- `publish` (default off): publish a pre-release `packages-<date>-<commit>-r<run>` with every package.
- `apple_silicon_test` (default off): run the Apple silicon job on self-hosted runners too.
  GitHub-hosted runs always run it; publish waits for it there and accepts it as skipped elsewhere.

| Job | Runner label | Tests run on the package |
| :--- | :--- | :--- |
| Mod Manager Linux | `ubuntu-22.04` | `--self-test` of the bundle, `--smoke-ui` under Xvfb, AppImage self-test, `apt install` of the .deb + self-test |
| Mod Manager macOS | `macos-15-intel` (builds both slices) | `--self-test`, `--smoke-ui`, every Mach-O file universal, self-test from the mounted DMG |
| Mod Manager Windows | `windows-2022` | upstream's dependency audit, size gate, offline `--self-test`, `--smoke-ui`; signing as in `release-mod-manager.yml` |
| Look Lab Linux | `ubuntu-22.04` | `verify_look_lab_export.sh`, export from the AppImage and from the installed .deb |
| Look Lab macOS | `macos-15-intel` (builds both slices) | `verify_look_lab_export.sh`, export from the app in the DMG |
| Look Lab Windows | `windows-2022` | `verify_look_lab_export.ps1`, silent per-user install + export + uninstall |
| Apple silicon | `macos-15` | both universal DMGs on arm64: Mod Manager `--self-test` + `--smoke-ui`, a Look Lab export |
| Android | `ubuntu-24.04` | `flutter test`, the APK content checks |

Optional secrets:
- `SIGN_PFX_BASE64` and `SIGN_PFX_PASSWORD` sign the Windows Mod Manager files, as in `release-mod-manager.yml`.
- `BIONZ_APK_KEYSTORE_B64`, `BIONZ_APK_KEYSTORE_PASS` and `BIONZ_APK_KEY_ALIAS` sign the APK with a fixed key.
  Otherwise every build has a new debug key and must be uninstalled before the next one is installed.
- `RELEASE_TOKEN`, if the job token may not create releases.

## Notes for users

- **Linux Mod Manager window**: Qt WebEngine. Where unprivileged user namespaces are blocked
  (Ubuntu 23.10+ AppArmor policy) or when run as root, the launcher turns Chromium's sandbox off,
  because the window would otherwise stay blank; it shows only the app's own bundled pages.
- **Linux USB**: the .deb installs `60-bionzx-sony-camera.rules`. AppImage users copy it from
  `usr/share/bionzx-mod-manager/` (`--appimage-extract`) to `/etc/udev/rules.d/`.
- **macOS**: ad-hoc signed, not notarized; right-click > Open on first start (READ ME FIRST.txt in the DMG).
- User data is never written inside the AppImage, `/opt` or the `.app`: the Mod Manager keeps it in
  `~/.local/share` (Linux) or `~/Library/Application Support/BionzXModManager` (macOS).
