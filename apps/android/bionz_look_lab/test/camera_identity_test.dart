// What the app tells from what a camera reports: WiFiSync's camera_id (and
// its own model/firmware/build/target fields when the mod sends them), and
// the USB scan's model, firmware and libInfraFsys.so fingerprint.
import 'dart:convert';
import 'dart:io';

import 'package:bionz_look_lab/l10n/l10n.dart';
import 'package:bionz_look_lab/onboarding/camera_catalog.dart';
import 'package:bionz_look_lab/onboarding/camera_detection.dart';
import 'package:bionz_look_lab/onboarding/camera_identity.dart';
import 'package:bionz_look_lab/onboarding/setup_store.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

final en = lookupAppLocalizations(const Locale('en'));
final fr = lookupAppLocalizations(const Locale('fr'));

CameraIdentity wifi(String id, {int at = 0}) =>
    CameraIdentities.fromWifi(id, seenAtMs: at)!;

/// Every camera_id a WiFiSync package reports, and what the phone must read
/// from it: model, firmware ('' where the camera profile says "unknown"),
/// build, package target, and the setup's body (null: not in the list).
const everyCameraId = [
  ('a6e41f02', 'ILCE-6400', '2.00', '8.2.5.7', 'ilce_6400_8257', 'ilce_6400'),
  ('a6c5b626', 'ILCE-6400', '2.00', '8.2.6.0', 'ilce_6400', 'ilce_6400'),
  ('a67af9ef', 'ILCE-6400A', '1.01', '8.2.7.6', 'ilce_6400a', 'ilce_6400a'),
  // ILCE-6400A test builds from before camera profiles.
  ('a6fb59f6', 'ILCE-6400A', '1.01', '8.2.7.6', 'ilce_6400a', 'ilce_6400a'),
  ('a6442ad5', 'ILCE-6100', '', '8.2.6.0', 'ilce_6100', 'ilce_6100'),
  ('a6e7a869', 'ILCE-7RM3A', '', '8.2.6.0', 'ilce_7rm3a', null),
  ('a6442d46', 'ILCE-6600', '1.10', '8.2.6.0', 'ilce_6600', 'ilce_6600'),
  ('a6e50571', 'ILCE-7M3', '4.04', '8.2.7.6', 'ilce_7m3', 'ilce_7m3'),
  ('a6c9765c', 'ILCE-7C', '2.00', '8.2.6.0', 'ilce_7c', 'ilce_7c'),
  ('a6f88b94', 'ILCE-7C', '2.03', '8.2.7.6', 'ilce_7c_203', 'ilce_7c'),
  ('a6ead6ce', 'ZV-E10', '2.02', '8.2.7.6', 'zv_e10', 'zv_e10'),
];

void main() {
  group('the package table', () {
    test('holds every body and build of the WiFiSync packages', () {
      final byTarget = {for (final p in CameraIdentities.packages) p.target: p};
      // In any order: read from camera profiles, it is file name order.
      expect(
        byTarget.keys,
        unorderedEquals([
          'ilce_6400',
          'ilce_6400_8257',
          'ilce_6400a',
          'ilce_6100',
          'ilce_7rm3a',
          'ilce_6600',
          'ilce_7m3',
          'ilce_7c',
          'ilce_7c_203',
          'zv_e10',
        ]),
      );
      expect(byTarget, hasLength(CameraIdentities.packages.length));
      expect(byTarget['ilce_6400']!.build, '8.2.6.0');
      expect(byTarget['ilce_6400']!.cameraId, 'a6c5b626');
      expect(byTarget['ilce_6400_8257']!.build, '8.2.5.7');
      expect(byTarget['ilce_6400_8257']!.cameraId, 'a6e41f02');
      expect(byTarget['ilce_6400a']!.cameraId, 'a67af9ef');
      expect(byTarget['ilce_6400a']!.formerCameraIds, ['a6fb59f6']);
      expect(byTarget['ilce_6100']!.cameraId, 'a6442ad5');
      expect(byTarget['ilce_7rm3a']!.cameraId, 'a6e7a869');
      expect(byTarget['ilce_6600']!.cameraId, 'a6442d46');
      expect(byTarget['ilce_7m3']!.cameraId, 'a6e50571');
      expect(byTarget['ilce_7c']!.cameraId, 'a6c9765c');
      expect(byTarget['ilce_7c_203']!.build, '8.2.7.6');
      expect(byTarget['ilce_7c_203']!.cameraId, 'a6f88b94');
      expect(byTarget['zv_e10']!.cameraId, 'a6ead6ce');
      String legacyId(String fnv) =>
          (0xA6400000 | (int.parse(fnv, radix: 16) & 0x00FFFFFF))
              .toRadixString(16)
              .padLeft(8, '0');
      for (final p in CameraIdentities.packages) {
        // The ILCE-6400 keeps camera_id = 0xA6400000 | (LIBFSYS_FNV4096 &
        // 0x00FFFFFF); the ILCE-6400A reported that before camera profiles.
        if (p.modelCode == 'ILCE-6400') {
          expect(p.cameraId, legacyId(p.libFsysFnv4096));
        }
        if (p.modelCode == 'ILCE-6400A') {
          expect(p.formerCameraIds, [legacyId(p.libFsysFnv4096)]);
        }
      }
    });

    test('never gives one camera_id to two packages', () {
      final ids = [
        for (final p in CameraIdentities.packages) ...[
          p.cameraId,
          ...p.formerCameraIds,
        ],
      ];
      expect(ids.toSet(), hasLength(ids.length));
      expect(ids.toSet(), {for (final c in everyCameraId) c.$1});
    });

    test('agrees with the Mods tab\'s own fingerprint table', () {
      // assets/mods/phone_mods.json build_probe (tool/fetch_mods.py) and
      // this table both come from wifisync_mod.c's LIBFSYS_FNV4096: one
      // fingerprint, one build, in both.
      final manifest = jsonDecode(
        File('assets/mods/phone_mods.json').readAsStringSync(),
      ) as Map<String, dynamic>;
      var checked = 0;
      for (final t in (manifest['targets'] as List).cast<Map>()) {
        final probe = t['build_probe'];
        if (probe is! Map) continue;
        final table = (probe['fnv1a32'] as Map).cast<String, String>();
        final ours = {
          for (final p in CameraIdentities.packages)
            if (p.modelCode == t['model']) p.libFsysFnv4096: p.build,
        };
        expect(table, ours, reason: '${t['model']}');
        checked++;
      }
      expect(checked, greaterThan(0));
    });

    test('matches every package the mod in this tree builds', () {
      // The generator (tool/gen_wifisync_builds.py --check) reads every
      // target; this tree may carry an older mod with fewer of them. With
      // camera profiles, each one names its camera_id, target and build.
      final source = File('../../../mods/wifisync/wifisync_mod.c');
      if (!source.existsSync()) return;
      final pinned = RegExp(r'#define\s+LIBFSYS_FNV4096\s+0x([0-9A-Fa-f]+)u')
          .allMatches(source.readAsStringSync())
          .map((m) => m.group(1)!.toLowerCase());
      final profileDir = Directory('../../../mods/wifisync/camera_profiles');
      final profiles = profileDir.existsSync()
          ? [
              for (final f in profileDir.listSync().whereType<File>())
                if (f.path.endsWith('.json'))
                  jsonDecode(f.readAsStringSync()) as Map<String, dynamic>,
            ]
          : <Map<String, dynamic>>[];
      expect([...pinned, ...profiles], isNotEmpty);
      final known = CameraIdentities.packages.map((p) => p.libFsysFnv4096);
      for (final fnv in pinned) {
        expect(known, contains(fnv));
      }
      for (final prof in profiles) {
        final ident = prof['identity'] as Map<String, dynamic>;
        final p = CameraIdentities.packageOf(
          (prof['camera_id'] as String).replaceFirst('0x', ''),
        );
        expect(p?.target, ident['target'], reason: '${prof['id']}');
        expect(p?.modelCode, ident['body'], reason: '${prof['id']}');
        expect(p?.build, ident['build'], reason: '${prof['id']}');
      }
      expect(
        File('lib/onboarding/wifisync_packages.g.dart').readAsStringSync(),
        startsWith('// GENERATED by tool/gen_wifisync_builds.py'),
      );
    });
  });

  group('over Wi-Fi', () {
    test('camera_id names the model, firmware, build and package', () {
      final b8257 = wifi('a6e41f02');
      expect(b8257.modelCode, 'ILCE-6400');
      expect(b8257.firmware, '2.00');
      expect(b8257.build, '8.2.5.7');
      expect(b8257.target, 'ilce_6400_8257');
      expect(b8257.model, CameraCatalog.defaultModel);
      final b8260 = wifi(' A6C5B626 ');
      expect(b8260.cameraId, 'a6c5b626');
      expect(b8260.build, '8.2.6.0');
      expect(b8260.target, 'ilce_6400');
    });

    for (final (id, model, firmware, build, target, body) in everyCameraId) {
      test('camera_id $id is the $model $build', () {
        final read = wifi(id);
        expect(read.cameraId, id);
        expect(read.modelCode, model);
        expect(read.firmware, firmware);
        expect(read.build, build);
        expect(read.target, target);
        expect(read.model?.id, body);
        expect(wifi(' ${id.toUpperCase()} ').sameFactsAs(read), isTrue);
        // The mod's own /status fields (camera profiles send them, with
        // firmware "unknown" for a body read from a camera dump) say the
        // same as the table.
        final own = CameraIdentities.fromWifi(
          id,
          model: model,
          firmware: firmware.isEmpty ? 'unknown' : firmware,
          build: build,
          target: target,
        )!;
        expect(own.sameFactsAs(read), isTrue);
      });
    }

    test('each body and build reads as such', () {
      expect(
        describeIdentity(en, wifi('a67af9ef')),
        'ILCE-6400A · FW 1.01 (build 8.2.7.6)',
      );
      expect(
        describeIdentity(en, wifi('a6fb59f6')),
        'ILCE-6400A · FW 1.01 (build 8.2.7.6)',
      );
      expect(
        describeIdentity(en, wifi('a6442ad5')),
        'ILCE-6100 (build 8.2.6.0)',
      );
      expect(
        describeIdentity(en, wifi('a6e7a869')),
        "ILCE-7RM3A, not in the project's camera list (build 8.2.6.0)",
      );
    });

    test('an unknown package is a WiFiSync camera of unknown build', () {
      for (final id in ['a6400001', 'a6c5b627', 'ffffffff']) {
        final unknown = wifi(id); // a6400001: the host test server's default
        expect(CameraIdentities.packageOf(id), isNull);
        expect(unknown.knowsModel, isFalse);
        expect(unknown.build, '');
        expect(unknown.target, '');
        expect(unknown.model, isNull);
        expect(
          describeIdentity(en, unknown),
          'WiFiSync, build unknown to this app',
        );
      }
      expect(CameraIdentities.fromWifi(''), isNull);
      expect(CameraIdentities.fromWifi('unknown'), isNull);
    });

    test("the mod's own fields come first, the table fills the rest", () {
      final own = CameraIdentities.fromWifi(
        'a6c5b626',
        model: 'ilce-6400',
        firmware: '2.00',
        build: '8.2.6.0',
        target: 'ilce_6400',
      )!;
      expect(own.modelCode, 'ILCE-6400');
      expect(own.build, '8.2.6.0');
      // A target alone names its package, whatever the id.
      final byTarget = CameraIdentities.fromWifi(
        'a6ffffff',
        target: 'ilce_6400_8257',
      )!;
      expect(byTarget.build, '8.2.5.7');
      // A build the table does not know is shown as the mod says it.
      final newer = CameraIdentities.fromWifi(
        'a6123456',
        model: 'ILCE-6400',
        firmware: '2.01',
        build: '8.2.9.9',
        target: 'ilce_6400_8299',
      )!;
      expect(
        describeIdentity(en, newer),
        'ILCE-6400 · FW 2.01 (build 8.2.9.9)',
      );
    });
  });

  group('over USB', () {
    test('model and firmware, and the build from the fingerprint', () {
      final read = CameraIdentities.fromUsb(
        model: 'ILCE-6400',
        firmware: '2.00',
        fingerprint: '0x61E41F02',
      )!;
      expect(read.source, DetectionSource.usb);
      expect(read.build, '8.2.5.7');
      expect(read.target, 'ilce_6400_8257');
      expect(describeIdentity(en, read), 'ILCE-6400 · FW 2.00 (build 8.2.5.7)');
      expect(
        describeIdentity(fr, read),
        'ILCE-6400 · FW 2.00 (version interne 8.2.5.7)',
      );
    });

    test('without a fingerprint the build stays unknown, never guessed', () {
      final read = CameraIdentities.fromUsb(
        model: 'ILCE-6400',
        firmware: '2.00',
      )!;
      expect(read.build, '');
      expect(read.target, '');
      expect(describeIdentity(en, read), 'ILCE-6400 · FW 2.00');
      // The 6400A: the scan does not ask its updater (no firmware).
      final a = CameraIdentities.fromUsb(model: 'ILCE-6400A')!;
      expect(a.model!.id, 'ilce_6400a');
      expect(describeIdentity(en, a), 'ILCE-6400A');
      // A fingerprint of another body's package is not this body's build.
      expect(
        CameraIdentities.fromUsb(
          model: 'ZV-E10',
          fingerprint: '61e41f02',
        )!.build,
        '',
      );
      expect(
        CameraIdentities.fromUsb(
          model: 'ILCE-6100',
          fingerprint: '61e41f02',
        )!.build,
        '',
      );
      // A build the scan names itself is kept, with no package for it.
      final named = CameraIdentities.fromUsb(
        model: 'ILCE-6400',
        build: '8.2.9.9',
      )!;
      expect(named.build, '8.2.9.9');
      expect(named.target, '');
    });

    test('one library, three bodies: the model picks the package', () {
      // The ILCE-6100, ILCE-6400 and ILCE-7RM3A 8.2.6.0 share the
      // libInfraFsys.so fingerprint e1c5b626.
      for (final (model, target) in [
        ('ILCE-6400', 'ilce_6400'),
        ('ILCE-6100', 'ilce_6100'),
        ('ILCE-7RM3A', 'ilce_7rm3a'),
      ]) {
        final read = CameraIdentities.fromUsb(
          model: model,
          fingerprint: '0xE1C5B626',
        )!;
        expect(read.build, '8.2.6.0', reason: model);
        expect(read.target, target, reason: model);
      }
    });

    test('a scan that did not name the camera is no reading', () {
      expect(CameraIdentities.fromUsb(model: null), isNull);
      expect(CameraIdentities.fromUsb(model: ' '), isNull);
      expect(CameraIdentities.fromUsb(model: 'Unknown Sony Camera'), isNull);
    });

    test('a body the project does not list is said so', () {
      final other = CameraIdentities.fromUsb(
        model: 'ILCE-7M4',
        firmware: '3.00',
      )!;
      expect(other.model, isNull);
      expect(
        describeIdentity(en, other),
        "ILCE-7M4, not in the project's camera list · FW 3.00",
      );
    });
  });

  group('both readings', () {
    final usb8257 = CameraIdentities.fromUsb(
      model: 'ILCE-6400',
      firmware: '2.00',
      fingerprint: '61e41f02',
      seenAtMs: 20,
    )!;

    test('the latest reading, completed by the other when they agree', () {
      final usbNoBuild = CameraIdentities.fromUsb(
        model: 'ILCE-6400',
        firmware: '2.00',
        seenAtMs: 20,
      )!;
      final r = CameraReadings(wifi: wifi('a6e41f02', at: 10), usb: usbNoBuild);
      expect(r.latest!.source, DetectionSource.usb);
      expect(r.latest!.build, '8.2.5.7');
      expect(r.mismatch, isNull);
    });

    test('a newer USB build WiFiSync has a profile for is no mismatch', () {
      // One WiFiSync.mod serves 8.2.6.0 and 8.2.5.7.
      final r = CameraReadings(wifi: wifi('a6c5b626', at: 10), usb: usb8257);
      expect(r.mismatch, isNull);
      // The latest reading is the USB one, not mixed with the old one.
      expect(r.latest!.build, '8.2.5.7');
    });

    test('a WiFiSync that answered after the USB read proves its build', () {
      final r = CameraReadings(wifi: wifi('a6c5b626', at: 30), usb: usb8257);
      expect(r.mismatch, isNull);
      expect(r.latest!.build, '8.2.6.0');
    });

    test('Wi-Fi and USB agree on the bodies that share a library', () {
      for (final (id, model) in [
        ('a6442ad5', 'ILCE-6100'),
        ('a6e7a869', 'ILCE-7RM3A'),
        ('a6c5b626', 'ILCE-6400'),
      ]) {
        final usb = CameraIdentities.fromUsb(
          model: model,
          fingerprint: 'e1c5b626',
          seenAtMs: 20,
        )!;
        final r = CameraReadings(wifi: wifi(id, at: 10), usb: usb);
        expect(usb.agreesWith(wifi(id)), isTrue, reason: model);
        expect(r.mismatch, isNull, reason: model);
        expect(r.latest!.cameraId, id, reason: model);
        expect(r.latest!.build, '8.2.6.0', reason: model);
      }
      // The ILCE-6400A scan reads no firmware: the Wi-Fi reading gives it.
      final r = CameraReadings(
        wifi: wifi('a67af9ef', at: 10),
        usb: CameraIdentities.fromUsb(model: 'ILCE-6400A', seenAtMs: 20),
      );
      expect(r.latest!.firmware, '1.01');
      expect(r.latest!.build, '8.2.7.6');
    });

    test('a camera build with no WiFiSync profile is a mismatch', () {
      final r = CameraReadings(
        wifi: wifi('a6e41f02', at: 10),
        usb: CameraIdentities.fromUsb(
          model: 'ILCE-6400',
          build: '8.2.9.9',
          seenAtMs: 20,
        ),
      );
      final m = r.mismatch!;
      expect(m.cameraBuild, '8.2.9.9');
      expect(m.packageBuild, '8.2.5.7');
      expect(
        mismatchWarning(en, m),
        'The camera is on build 8.2.9.9 (WiFiSync: 8.2.5.7): WiFiSync won\'t switch on.',
      );
    });

    test('are saved and read back; anything else reads as none', () {
      final r = CameraReadings(wifi: wifi('a6e41f02', at: 10), usb: usb8257);
      final back = CameraReadings.decode(r.encode());
      expect(back.wifi!.sameFactsAs(r.wifi), isTrue);
      expect(back.usb!.sameFactsAs(r.usb), isTrue);
      expect(back.usb!.seenAtMs, 20);
      expect(CameraReadings.decode(null).isEmpty, isTrue);
      expect(CameraReadings.decode('not json').isEmpty, isTrue);
      expect(CameraReadings.decode('[1]').isEmpty, isTrue);
      expect(
        CameraReadings.decode('{"wifi":{"source":"radio"}}').isEmpty,
        isTrue,
      );
    });
  });

  group('the setup controller', () {
    test('a detected body replaces the chosen one, saved once', () async {
      final store = MemorySetupStore(
        const SetupState(completed: true, cameraModel: 'zv_e10'),
      );
      final setup = SetupController(store: store, initial: await store.load());
      var notified = 0;
      setup.addListener(() => notified++);

      expect(setup.noteDetected(wifi('a6e41f02', at: 1)), isTrue);
      expect(setup.camera.id, 'ilce_6400');
      expect(store.cameraModel, 'ilce_6400');
      expect(store.readings.wifi!.build, '8.2.5.7');
      expect(notified, 1);

      // The same answer again (every sync): nothing changes, nothing saved.
      store.readings = CameraReadings.none;
      expect(setup.noteDetected(wifi('a6e41f02', at: 2)), isFalse);
      expect(store.readings.isEmpty, isTrue);
      expect(notified, 1);
    });

    test('each listed body it names becomes the chosen camera', () async {
      for (final (id, _, _, _, _, body) in everyCameraId) {
        final store = MemorySetupStore(
          // A listed body no WiFiSync package names.
          const SetupState(completed: true, cameraModel: 'ilce_6000'),
        );
        final setup = SetupController(
          store: store,
          initial: await store.load(),
        );
        expect(setup.noteDetected(wifi(id, at: 1)), body != null, reason: id);
        expect(setup.camera.id, body ?? 'ilce_6000', reason: id);
        expect(setup.detected!.cameraId, id);
      }
    });

    test('an unknown package or an unlisted body keeps the choice', () async {
      final store = MemorySetupStore(
        const SetupState(completed: true, cameraModel: 'ilce_6400a'),
      );
      final setup = SetupController(store: store, initial: await store.load());
      expect(setup.noteDetected(wifi('a6400001', at: 1)), isFalse);
      expect(
        setup.noteDetected(
          CameraIdentities.fromUsb(model: 'ILCE-7M4', seenAtMs: 2)!,
        ),
        isFalse,
      );
      expect(setup.camera.id, 'ilce_6400a');
      expect(setup.detected!.modelCode, 'ILCE-7M4');
    });

    test('readings saved before come back with the setup', () async {
      final saved = CameraReadings(wifi: wifi('a6c5b626', at: 5));
      final setup = SetupController(
        store: MemorySetupStore(),
        initial: SetupState(completed: true, readings: saved),
      );
      expect(setup.detected!.build, '8.2.6.0');
      expect(setup.buildMismatch, isNull);
    });
  });
}
