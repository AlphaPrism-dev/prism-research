import 'package:flutter/foundation.dart';

import '../ui/local_assets.dart';

/// Camera bodies the setup lists, and whether WiFiSync runs on them.
///
/// Only repository facts, nothing guessed:
/// - The bodies and their order come from `src/a6400/targets/catalog.py`
///   (DEFAULT_REGISTRY, then the ILCE-6000 of CXD90014_REGISTRY); the short
///   names come from each profile's `model_name` in
///   `src/a6400/targets/bodies/`.
/// - A body is "supported" (WiFiSync is built for it, so the setup asks
///   for the camera Wi-Fi and the sync's permissions) when both hold:
///   the merged WiFiSync package has a camera profile for it
///   (`mods/wifisync/camera_profiles/`, the "Camera profiles" table of
///   `mods/wifisync/README.md`), and the computer Mod Manager's catalog
///   offers WiFiSync for it (a `wifisync` runtime mod of its target in
///   `src/a6400/mod_manager/catalog.py`), since that is how WiFiSync gets
///   on the camera. Today that is the ILCE-6400 (firmware 2.00, builds
///   8.2.6.0 and 8.2.5.7, the latter from Sony's public updater) and the
///   ILCE-6400A (firmware 1.01, build 8.2.7.6). Their firmware and builds
///   are those of the profiles, as `wifisync_packages.g.dart` lists them.
///   One WiFiSync.mod serves every body and build: at ON it picks the
///   profile that matches the camera.
/// - Every other body is "not supported yet". The ILCE-6100, ILCE-6600,
///   ILCE-7C, ILCE-7M3 and ZV-E10 have a WiFiSync profile, but the Mod
///   Manager's catalog does not offer WiFiSync for them (it has no target
///   for most of them; the ILCE-6100 target has other mods only), and the
///   README's table backs each of them with offline checks only: WiFiSync
///   has not run on them, not even in an emulator. The other bodies have
///   no profile.
/// - Mods: the app's mod catalog (`assets/mods/catalog.json`, made from
///   `src/a6400/mod_manager/catalog.py` by `tool/gen_mods_catalog.py`) has
///   two targets, ilce_6400 and ilce_6400a, at firmware 2.00 and 1.01
///   (build_catalog(): "firmware_version"). Every other body has none here.
@immutable
class CameraModel {
  const CameraModel({
    required this.id,
    required this.code,
    this.nickname,
    this.wifiSyncFirmware,
    this.wifiSyncBuilds = const [],
    this.wifiSyncOnPhone = false,
    this.modsFirmware,
    this.prism = false,
    this.photo,
  });

  /// Target id in `src/a6400/targets/` (ilce_6400, zv_e10, ...).
  final String id;

  /// Sony's model code, as printed under the camera (ILCE-6400).
  final String code;

  /// Short name from the profile's `model_name` (a6400), when it has one.
  final String? nickname;

  /// Firmware WiFiSync is built for on this body, as the camera's menu
  /// shows it ("2.00"), or null when WiFiSync is not built for it.
  final String? wifiSyncFirmware;

  /// Sony's internal builds of [wifiSyncFirmware] that have a WiFiSync
  /// camera profile, in the order the setup names them (["8.2.6.0",
  /// "8.2.5.7"]).
  /// Empty when WiFiSync is not built for this body.
  final List<String> wifiSyncBuilds;

  /// The phone's Mods tab can install WiFiSync on this body:
  /// `assets/mods/phone_mods.json` publishes a Mod Loader for it and pins
  /// the WiFiSync file. Otherwise WiFiSync goes on from a computer.
  final bool wifiSyncOnPhone;

  /// Firmware the computer Mod Manager has mods for ("2.00"), or null when
  /// it has none for this body.
  final String? modsFirmware;

  /// Viewfinder hump over the mount (a7-style bodies), for the painted
  /// camera's proportions.
  final bool prism;

  /// Photo of this body bundled with the app, or null when there is none.
  final String? photo;

  /// WiFiSync is built for it: photos reach the app (the rule: see
  /// [CameraModel]).
  bool get supported => wifiSyncFirmware != null;

  /// The computer Mod Manager has mods for it.
  bool get hasMods => modsFirmware != null;

  /// Name used in sentences and headlines: "Connected to a6400".
  String get shortName => nickname ?? code;

  /// The photo shown for this body: the bundled [photo] when it has one,
  /// else an optional local-only slot, never committed (see
  /// assets/local/README.md), named after the code in lower case with
  /// "ILCE-" written "a" (ZV-E10: `zv-e10.png`). When neither is bundled,
  /// the painted camera shows.
  String get localAsset =>
      photo ??
      'assets/local/${code.toLowerCase().replaceFirst('ilce-', 'a')}.png';
}

abstract final class CameraCatalog {
  static const defaultModel = CameraModel(
    id: 'ilce_6400',
    code: 'ILCE-6400',
    nickname: 'a6400',
    // Both builds show 2.00 in the menu.
    wifiSyncFirmware: '2.00',
    wifiSyncBuilds: ['8.2.6.0', '8.2.5.7'],
    wifiSyncOnPhone: true,
    modsFirmware: '2.00',
    photo: kCameraPhotoAsset,
  );

  /// The repository's link for WiFiSync: what it is and how to install it.
  static const installGuideUrl =
      'https://github.com/ivica00/bionz-x-research/blob/main/mods/wifisync/README.md';

  static const models = <CameraModel>[
    defaultModel,
    CameraModel(
      id: 'ilce_6400a',
      code: 'ILCE-6400A',
      nickname: 'a6400A',
      wifiSyncFirmware: '1.01',
      wifiSyncBuilds: ['8.2.7.6'],
      modsFirmware: '1.01',
    ),
    CameraModel(id: 'zv_e10', code: 'ZV-E10'),
    CameraModel(id: 'ilce_6100', code: 'ILCE-6100', nickname: 'a6100'),
    CameraModel(id: 'ilce_6600', code: 'ILCE-6600', nickname: 'a6600'),
    CameraModel(id: 'ilce_7c', code: 'ILCE-7C'),
    CameraModel(
      id: 'ilce_7m3',
      code: 'ILCE-7M3',
      nickname: 'a7 III',
      prism: true,
    ),
    CameraModel(
      id: 'ilce_7rm4a',
      code: 'ILCE-7RM4A',
      nickname: 'a7R IVA',
      prism: true,
    ),
    CameraModel(id: 'ilce_6000', code: 'ILCE-6000', nickname: 'a6000'),
  ];

  static CameraModel? byId(String? id) {
    if (id == null) return null;
    for (final m in models) {
      if (m.id == id) return m;
    }
    return null;
  }

  /// The body whose Sony model code is [code] ("ILCE-6400", as the camera
  /// names itself over USB and in the Mod Manager), ignoring case and
  /// spaces; null for a body the project does not list.
  static CameraModel? byCode(String? code) {
    final wanted = code?.trim().toUpperCase() ?? '';
    if (wanted.isEmpty) return null;
    for (final m in models) {
      if (m.code == wanted) return m;
    }
    return null;
  }
}
