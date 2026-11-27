Red team X-0006. Read-only except your report file. Do not boot QEMU, do not run the oracle.
Repo: /home/alex/Bionz-x-research-QEMU. Evidence folder: loop/scratch/X-0006/ (report.md, moddev.log, panel.out,
serial.log, build.log, mtf_build.log, lcd*.png, build_wsl_nopie.sh, mtf-v2/, loader/, task.md).

CLAIMS
1. Mod Loader v2, built with the substitute gnueabihf toolchain, installs inside the guest on build
   loop/builds/sync-merged with inputs artifacts/qemu-a6400/inputs-a, and a relocatable SMOD v2 build of
   MenuTouchFull switches ON ("mod_on 0406c000").
2. The shipped prebuilt mods/menu_touch_full/MenuTouchFull.mod (SMOD v1) fails ("tgl_err 00000002") because its fixed
   addresses do not match this guest.
3. No repository file was modified and nothing was written outside the repo.

Try to falsify each. Check at least: does serial.log/panel.out show these events from the guest (not host-side
printing); is the mod that turned ON really the rebuilt v2 file (hash, source, build command in mtf_build.log: which
source and which target?); do build_wsl_nopie.sh differences against tools/native_camera/mlv2/build_wsl.sh stay limited
to the listed workarounds (diff them); is claim 2's stated CAUSE proven or only the error code; does "ON" prove the
mod's touch behaviour works (say what was not exercised).

Verdict per claim (upheld / upheld with correction / refuted), at most 20 lines, to
loop/scratch/X-0006/redteam-report.md in the main checkout.
