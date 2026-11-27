Red team X-0007. Read-only except your report file. Do not boot QEMU, compile, or run the oracle.
Repo: /home/alex/Bionz-x-research-QEMU. Evidence: loop/scratch/X-0007/ (report.md, panel.out, panel-serial.log,
panel-serial.serial.log, moddev-final.json, *.png, *tap-response.json, out/build.log, task.md,
LEAD-RESULT.json) and loop/tools/mods/.

CLAIM: with the relocatable MenuTouchFull v2 switched ON in the emulator, a tap on the Playback tab changes the menu
tab; with the same mod OFF the identical tap changes nothing. 2 OFF and 2 ON observations.

Known weak points to test: frames were chosen from many trials (list every tap attempt from panel.out and the saved
frames: how many ON taps did NOT change the tab, including on1-C==on1-D and any globe-* attempts); the OFF pair and
ON pair must start from the same frame with the mod state confirmed by the guest log around the same time
(mod_on/mod_off lines in panel-serial.serial.log, order); is "touch reached the guest" shown for the OFF side too (if
touch never arrived while OFF, "ignored" proves nothing); the report says "first tap after mod_on was dropped" - is
there evidence for that cause; does loop/tools/mods/build_mods.sh write only into its output folder.

Verdict (upheld / upheld with correction / refuted) with numbers, at most 20 lines, to
loop/scratch/X-0007/redteam-report.md in the main checkout.
