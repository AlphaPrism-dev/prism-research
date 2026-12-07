import 'mods_models.dart';
import 'phone_mods.dart';

/// How a mod was tried on one camera body and build.
enum ModTrial {
  /// Run on a real camera of this body.
  camera,

  /// Run in the emulators only (QEMU, Unicorn).
  simulation,
}

/// How each mod was tried, by (target id, build, mod id); the build is ''
/// for a target with a single build (ILCE-6400A).
///
/// Nothing here is new: each line restates fields already committed.
/// - assets/mods/catalog.json, `runtime_mods[]`: `status` ("verified"),
///   `target_note` ("QEMU/Unicorn Verified", "Unicorn Verified",
///   "QEMU Only", or "Tried on a real ILCE-6400 (8.2.5.7)" for a camera
///   line on that build) and `warning` ("Emulator-verified ...").
/// - assets/mods/phone_mods.json, `targets[].mods[].files[]`: `version`
///   ("8.2.5.7 port, emulator only") and `note` ("Not run from the phone
///   on an 8.2.6.0 camera yet": run from the computer, so still a real
///   camera).
/// A mod missing here falls back to those same fields ([modTrialFor]), and
/// never reads as tried on a camera without a line here.
const Map<(String, String, String), ModTrial> modTrials = {
  // MTF2 release for 8.2.5.7; catalog "verified", no emulator word.
  ('ilce_6400', '8.2.5.7', 'menu_touch_full'): ModTrial.camera,
  // The Mod Manager's file; catalog "verified", note: not from the phone yet.
  ('ilce_6400', '8.2.6.0', 'menu_touch_full'): ModTrial.camera,
  // Rear LCD 60fps: 8.2.5.7 catalog target_note "Tried on a real ILCE-6400
  // (8.2.5.7)", phone note "Ran on one ILCE-6400 8.2.5.7". 8.2.6.0: phone
  // note "checked offline in Unicorn".
  ('ilce_6400', '8.2.5.7', 'rear_lcd_60fps'): ModTrial.camera,
  ('ilce_6400', '8.2.6.0', 'rear_lcd_60fps'): ModTrial.simulation,
  // Phone file "8.2.5.7 port, emulator only"; catalog "Emulator-verified".
  ('ilce_6400', '8.2.5.7', 'open_gate_sensor'): ModTrial.simulation,
  ('ilce_6400', '8.2.5.7', 'open_gate_32'): ModTrial.simulation,
  // Catalog target_note "QEMU/Unicorn Verified", warning "Emulator-verified".
  ('ilce_6400', '8.2.6.0', 'open_gate_sensor'): ModTrial.simulation,
  ('ilce_6400', '8.2.6.0', 'open_gate_32'): ModTrial.simulation,
  // WiFiSync, one file for every body. 8.2.5.7: catalog target_note "Tried
  // on a real ILCE-6400 (8.2.5.7)", phone note: this file's
  // camera test is still to be filled in (the package before it ran on one
  // ILCE-6400 8.2.5.7). 8.2.6.0: phone note "checked offline in Unicorn".
  ('ilce_6400', '8.2.5.7', 'wifisync'): ModTrial.camera,
  ('ilce_6400', '8.2.6.0', 'wifisync'): ModTrial.simulation,
  // ILCE-6400A: catalog target_note "QEMU/Unicorn Verified",
  // "Unicorn Verified" or "QEMU Only".
  ('ilce_6400a', '', 'menu_touch_full'): ModTrial.simulation,
  ('ilce_6400a', '', 'mods_tab_look'): ModTrial.simulation,
  ('ilce_6400a', '', 'rear_lcd_60fps'): ModTrial.simulation,
  ('ilce_6400a', '', 'open_gate_sensor'): ModTrial.simulation,
  ('ilce_6400a', '', 'open_gate_32'): ModTrial.simulation,
  ('ilce_6400a', '', 'photon_bin_6mp'): ModTrial.simulation,
  ('ilce_6400a', '', 'usb_streaming_test'): ModTrial.simulation,
  ('ilce_6400a', '', 'wifisync'): ModTrial.simulation,
};

/// How [mod] was tried on [targetId] at [build]: the table first, else
/// "simulation" when the catalog or the phone's file says so; null when
/// nothing says.
ModTrial? modTrialFor(
  String targetId,
  String build,
  CatalogMod mod, {
  PhoneModPin? pin,
}) =>
    modTrials[(targetId, build, mod.id)] ??
    (testedInSimulationOnly(mod, pin: pin) ? ModTrial.simulation : null);

/// "Tested in simulation only" is never invented: the catalog says it
/// (QEMU, Unicorn, "Emulator-verified" in its compatibility or warning) or
/// the phone's own file does ("emulator only").
bool testedInSimulationOnly(CatalogMod mod, {PhoneModPin? pin}) {
  final emulator = RegExp('qemu|unicorn|emulator', caseSensitive: false);
  bool says(String? text) => text != null && emulator.hasMatch(text);
  return says(mod.targetNote) ||
      says(mod.warning) ||
      says(pin?.version) ||
      says(pin?.note);
}
