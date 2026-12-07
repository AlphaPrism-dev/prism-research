import 'dart:convert';
import 'dart:io';

import 'package:bionz_look_lab/l10n/l10n.dart';
import 'package:bionz_look_lab/models/card_models.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/ui/camera_status.dart';
import 'package:bionz_look_lab/ui/mods_labels.dart' show vowelOf;
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';

class _BrokenStore implements LanguageStore {
  @override
  Future<String?> load() async => throw const FormatException('bad prefs');

  @override
  Future<void> save(String? code) async {}
}

/// Every language file must carry every key of the English template, so a
/// screen never falls back to English in the middle of a translated UI.
void main() {
  test('every ARB file has all the keys of app_en.arb', () {
    Set<String> keysOf(File f) => (json.decode(f.readAsStringSync()) as Map)
        .keys
        .cast<String>()
        .where((k) => !k.startsWith('@'))
        .toSet();

    final dir = Directory('lib/l10n');
    final template = keysOf(File('lib/l10n/app_en.arb'));
    final others = dir
        .listSync()
        .whereType<File>()
        .where((f) => f.path.endsWith('.arb') && !f.path.endsWith('app_en.arb'))
        .toList();
    expect(others, isNotEmpty);
    for (final f in others) {
      final keys = keysOf(f);
      expect(
        template.difference(keys),
        isEmpty,
        reason: '${f.path} is missing keys',
      );
      expect(
        keys.difference(template),
        isEmpty,
        reason: '${f.path} has keys the template does not know',
      );
    }
  });

  final en = lookupAppLocalizations(const Locale('en'));
  final fr = lookupAppLocalizations(const Locale('fr'));

  test('sync states read as words, never as retry timings', () {
    SyncSnapshot running(String state, {String error = '', String file = ''}) =>
        SyncSnapshot(
          serviceRunning: true,
          connectionState: state,
          lastError: error,
          activeFile: file,
          queueLen: 3,
        );
    expect(
      en.cameraState(const SyncSnapshot(connectionState: 'Connected')),
      'Not connected · sync is off',
    );
    // Retry timings, a starting service and network errors: searching.
    for (final s in [
      running('Waiting (10000 ms)'),
      running('Connecting'),
      running('Waiting (2000 ms)', error: 'connect timed out'),
      running('Waiting (4000 ms)', error: 'Camera Wi-Fi network not bound'),
    ]) {
      expect(s.phase, CameraPhase.searching);
      expect(fr.cameraState(s), 'Recherche de votre appareil…');
    }
    // Connected with a stale queue is not "receiving"; a file in flight is.
    expect(running('Connected').phase, CameraPhase.connected);
    expect(
      en.cameraState(running('Connected', file: 'DSC01844.ARW')),
      'Connected · receiving 3 photos',
    );
    expect(fr.powerState('STANDBY'), 'en veille');
    expect(fr.powerState('UNKNOWN(7)'), 'UNKNOWN(7)');
  });

  test('with a card catalog, the state says what moves, never the camera '
      'queue', () {
    // The owner's test of 01/12: "Connected · receiving 329 photos" (the
    // camera's queue), when only previews were coming.
    SyncSnapshot card({
      String file = '',
      bool paused = false,
      CardSyncProgress sync = const CardSyncProgress(),
    }) => SyncSnapshot(
      serviceRunning: true,
      connectionState: 'Connected',
      catalog: true,
      queueLen: 329,
      activeFile: file,
      downloadsPaused: paused,
      cardSync: sync,
    );
    const asked = CardSyncProgress(filesDone: 62, filesLeft: 29);
    expect(
      en.cameraState(card(file: '_DSC0579.ARW', sync: asked)),
      'Connected · downloading 29 files',
    );
    expect(
      fr.cameraState(card(file: '_DSC0579.ARW', sync: asked)),
      'Connecté · 29 fichiers arrivent',
    );
    // Between two files of the batch: still downloading.
    expect(
      en.cameraState(card(sync: asked)),
      'Connected · downloading 29 files',
    );
    expect(
      en.cameraState(
        card(sync: const CardSyncProgress(filesLeft: 1, previewsLeft: 4)),
      ),
      'Connected · downloading 1 file',
    );
    expect(
      en.cameraState(card(sync: const CardSyncProgress(previewsLeft: 120))),
      'Connected · getting previews',
    );
    expect(
      fr.cameraState(card(sync: const CardSyncProgress(previewsLeft: 120))),
      'Connecté · aperçus en cours',
    );
    expect(
      en.cameraState(card(paused: true, sync: asked)),
      'Connected · downloads paused',
    );
    expect(
      fr.cameraState(card(paused: true, sync: asked)),
      'Connecté · fichiers en pause',
    );
    expect(en.cameraState(card()), 'Connected');
    expect(
      fr.cameraState(card(sync: const CardSyncProgress(reading: true))),
      'Connecté · lecture de la carte',
    );
    expect(
      fr.cardReading(140),
      'Lecture de la carte de l\'appareil\u00a0: 140 photos trouvées',
    );
    expect(
      fr.cardReading(1),
      'Lecture de la carte de l\'appareil\u00a0: 1 photo trouvée',
    );
    expect(fr.livePreviews(60, 140), 'Chargement des aperçus · 60 sur 140');
    expect(card().filesWaiting, 0, reason: 'the queue is not what comes');
    expect(card(sync: asked).filesWaiting, 29);
  });

  test('without a card catalog, the state says what moves too', () {
    // The owner's test of 04/12: a WiFiSync without a catalog, 259 photos
    // in its queue after a restart, only previews coming.
    SyncSnapshot queue({CardSyncProgress sync = const CardSyncProgress()}) =>
        SyncSnapshot(
          serviceRunning: true,
          connectionState: 'Connected',
          catalog: false,
          queueLen: 259,
          cardSync: sync,
        );
    expect(
      en.cameraState(queue(sync: const CardSyncProgress(previewsLeft: 120))),
      'Connected · getting previews',
    );
    expect(
      en.cameraState(queue(sync: const CardSyncProgress(filesLeft: 2))),
      'Connected · downloading 2 files',
    );
    expect(en.cameraState(queue()), 'Connected');
    expect(queue().filesWaiting, 0, reason: 'previews are not files coming');
    expect(
      en.cardNoCatalog,
      'This WiFiSync has no catalog: previews first, full files on request.',
    );
    expect(
      fr.cardNeedsCatalog,
      'Ces photos demandent la version de WiFiSync avec catalogue.',
    );
  });

  test('a real failure once the camera is reached is said plainly', () {
    final cases = {
      'write failed: ENOSPC (No space left on device)': (
        SyncTrouble.storageFull,
        'Phone storage is full',
      ),
      'MediaStore insert returned null for DSC00012.ARW': (
        SyncTrouble.saveRefused,
        'Photos cannot be saved on the phone',
      ),
      'CRC-32 mismatch: local=1 server=2': (
        SyncTrouble.damaged,
        'A photo arrived damaged',
      ),
      '/file/12 HTTP 500': (
        SyncTrouble.cameraError,
        'The camera refused a photo',
      ),
      'Something odd': (SyncTrouble.other, 'Photos are not coming through'),
    };
    for (final MapEntry(key: error, value: (trouble, title)) in cases.entries) {
      final s = SyncSnapshot(
        serviceRunning: true,
        connectionState: 'Waiting (1000 ms)',
        lastError: error,
      );
      expect(s.phase, CameraPhase.failing, reason: error);
      expect(s.trouble, trouble, reason: error);
      expect(en.cameraState(s), title, reason: error);
      expect(en.troubleHint(trouble), isNotEmpty);
    }
    // Plain network trouble is not a failure.
    for (final error in [
      'failed to connect to /192.168.122.1 (port 8765) after 4000ms: '
          'isConnected failed: EHOSTUNREACH (No route to host)',
      'Unexpected EOF while reading headers',
      'Short transfer: got 1 of 2 bytes',
      'Camera sync shutting down',
    ]) {
      expect(syncTroubleOf(error), isNull, reason: error);
    }
  });

  test('French counts 0 and 1 as singular', () {
    expect(fr.photoCount(0), '0 photo');
    expect(fr.photoCount(1), '1 photo');
    expect(fr.photoCount(2), '2 photos');
    expect(en.photoCount(0), '0 photos');
    expect(en.photoCount(1), '1 photo');
  });

  test(
    'a saved language is used only when it can be read and is known',
    () async {
      expect(await loadSavedLanguage(MemoryLanguageStore('fr')), 'fr');
      expect(await loadSavedLanguage(MemoryLanguageStore('xx')), isNull);
      expect(await loadSavedLanguage(MemoryLanguageStore()), isNull);
      expect(await loadSavedLanguage(_BrokenStore()), isNull);
    },
  );

  test('the Home hint names the chosen camera, with French elision', () {
    String enHint(String camera) => en.emptyHintHome(camera, vowelOf(camera));
    String frHint(String camera) => fr.emptyHintHome(camera, vowelOf(camera));
    // The ILCE-6400's words, as before.
    expect(enHint('a6400'), 'Tap the card to join the a6400 Wi-Fi.');
    expect(frHint('a6400'), "Touchez la carte pour rejoindre le Wi-Fi de l'a6400.");
    expect(enHint('a6400A'), 'Tap the card to join the a6400A Wi-Fi.');
    expect(frHint('ZV-E10'), 'Touchez la carte pour rejoindre le Wi-Fi du ZV-E10.');
  });

  test('the language is saved through the app channel', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    const channel = MethodChannel('com.bionz.looklab/sync');
    String? saved;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
          switch (call.method) {
            case 'setAppLanguage':
              saved = (call.arguments as Map)['code'] as String?;
              return null;
            case 'getAppLanguage':
              return saved;
          }
          return null;
        });
    addTearDown(
      () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, null),
    );
    final store = ChannelLanguageStore();
    await store.save('fr');
    expect(await store.load(), 'fr');
    await store.save(null);
    expect(await store.load(), isNull);
  });
}
