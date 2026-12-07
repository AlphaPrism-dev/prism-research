// Golden screenshots of the camera's card in the app, for design review:
// the gallery as one library by day (at rest, downloading, paused, empty,
// camera away), the Downloads sheet (one file at a time, nothing on its
// way, a file that did not arrive), on the phone and the unfolded screen,
// the photo sheet, "Download all", the editor on a preview. Synthetic
// photos only (test/assets/sample_photos, TEST ASSET). macOS only, like the
// others.
//
// Regenerate:  flutter test --update-goldens test/sync_modes_golden_test.dart
@Tags(['golden'])
library;

import 'dart:convert';
import 'dart:io';

import 'package:bionz_look_lab/main.dart';
import 'package:bionz_look_lab/models/card_models.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/ui/camera_status.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/local_images_guard.dart';
import 'support/modes_fakes.dart';

final _skip = !Platform.isMacOS;

class _Window {
  const _Window(this.name, this.size, this.dpr, this.top, this.bottom);

  final String name;
  final Size size;
  final double dpr;
  final double top;
  final double bottom;
}

const _phone = _Window('phone', Size(393, 852), 2.0, 28, 18);
// The unfolded phone, both ways (its system bars: 24 dp on top, 16 below).
const _landscape = _Window('landscape', Size(932, 704), 1.25, 24, 16);
const _portrait = _Window('portrait', Size(704, 932), 1.25, 24, 16);

Future<void> _loadFonts() async {
  final manifest = json.decode(
    await rootBundle.loadString('FontManifest.json'),
  ) as List<dynamic>;
  for (final entry in manifest.cast<Map<String, dynamic>>()) {
    final loader = FontLoader(entry['family'] as String);
    for (final font in (entry['fonts'] as List).cast<Map<String, dynamic>>()) {
      loader.addFont(rootBundle.load(font['asset'] as String));
    }
    await loader.load();
  }
}

Future<void> _settleImages(WidgetTester tester) async {
  for (var pass = 0; pass < 3; pass++) {
    await tester.runAsync(() async {
      for (final e in find.byType(Image).evaluate()) {
        await precacheImage((e.widget as Image).image, e, onError: (_, _) {});
      }
      await Future<void>.delayed(const Duration(milliseconds: 60));
    });
    await tester.pumpAndSettle();
  }
}

void _window(WidgetTester tester, _Window w) {
  // The searching dot breathes forever; capture it still.
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      const FakeAccessibilityFeatures(disableAnimations: true);
  addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
  tester.view.physicalSize = w.size * w.dpr;
  tester.view.devicePixelRatio = w.dpr;
  tester.view.padding = FakeViewPadding(
    top: w.top * w.dpr,
    bottom: w.bottom * w.dpr,
  );
  tester.view.viewPadding = FakeViewPadding(
    top: w.top * w.dpr,
    bottom: w.bottom * w.dpr,
  );
  addTearDown(tester.view.reset);
}

Future<void> _pumpApp(
  WidgetTester tester,
  _Window w,
  ModesSyncBridge bridge, {
  String language = 'en',
}) async {
  _window(tester, w);
  await tester.pumpWidget(
    BionzLookLabApp(bridge: bridge, initialLanguage: language),
  );
  await tester.pumpAndSettle();
  await _settleImages(tester);
}

Future<void> _tab(WidgetTester tester, String tooltip) async {
  await tester.tap(find.byTooltip(tooltip));
  await tester.pumpAndSettle();
  await _settleImages(tester);
}

Future<void> _holdPhoto(WidgetTester tester, int n) async {
  final tile = find.byKey(ValueKey('card:100MSDCF/DSC0$n'));
  await tester.ensureVisible(tile);
  await tester.pumpAndSettle();
  await tester.longPress(tile);
  await tester.pumpAndSettle();
  await _settleImages(tester);
}

Future<void> _expect(_Window w, String name) => expectLater(
  find.byType(BionzLookLabApp),
  matchesGoldenFile('goldens/${w.name}/$name.png'),
);

typedef _Scene = Future<void> Function(WidgetTester tester, String lang);

/// Tooltips in each language.
const _words = {
  'en': {'gallery': 'Gallery'},
  'fr': {'gallery': 'Galerie'},
};

Future<void> _galleryOf(WidgetTester t, String lang) =>
    _tab(t, _words[lang]!['gallery']!);

Future<void> _downloadsOf(WidgetTester t, String lang) async {
  await _galleryOf(t, lang);
  await t.tap(find.byKey(const ValueKey('downloadsButton')));
  await t.pumpAndSettle();
  await _settleImages(t);
}

/// "Download all" on its way: DSC01849 arriving, DSC01850 asked for alone.
ModesSyncBridge _downloading({bool paused = false}) => ModesSyncBridge(
  snapshot: arriving(paused: paused),
  card: downloadingCard(),
);

final _scenes = <String, (ModesSyncBridge Function(), _Scene)>{
  // At rest: one library by day, one mark per photo, what is not on the
  // phone yet with "Download all".
  'modes_gallery': (ModesSyncBridge.new, _galleryOf),
  // "Download all" on its way: the card is the progress, the button's ring.
  'modes_gallery_downloading': (_downloading, _galleryOf),
  'modes_gallery_paused': (() => _downloading(paused: true), _galleryOf),
  // A file that did not arrive: said plainly, never the HTTP error.
  'modes_gallery_error': (
    () => ModesSyncBridge(
      snapshot: modesSnapshot(
        lastError: '/cfile/100MSDCF/DSC01845.ARW HTTP 404',
        failed: ['DSC01845.ARW'],
      ),
    ),
    _galleryOf,
  ),
  // The card's list still being read.
  'modes_gallery_reading': (
    () => ModesSyncBridge(
      snapshot: modesSnapshot(
        queueLen: 329,
        cardSync: const CardSyncProgress(reading: true, found: 140),
      ),
    ),
    _galleryOf,
  ),
  // The camera away: what is not on the phone yet still says so.
  'modes_gallery_camera_away': (
    () => ModesSyncBridge(snapshot: modesSnapshot(connected: false)),
    _galleryOf,
  ),
  // Nothing on the phone, nothing on the card yet.
  'modes_gallery_empty': (
    () => ModesSyncBridge(
      snapshot: const SyncSnapshot(
        serviceRunning: true,
        connectionState: 'Connected',
        cameraId: 'a6c5b626',
        catalog: true,
      ),
      card: const [],
    ),
    _galleryOf,
  ),
  // Files asked for that come through the camera's queue (the owner's
  // test of 01/12): the same progress, with Pause.
  'modes_gallery_queue_downloads': (
    () => ModesSyncBridge(snapshot: _queueDownloads()),
    _galleryOf,
  ),
  // Home's camera card: what moves, never the camera's queue (329 here).
  'modes_home_queue_downloads': (
    () => ModesSyncBridge(snapshot: _queueDownloads()),
    (t, lang) async {},
  ),
  // The Downloads sheet over the gallery: one file at a time.
  'modes_downloads_sheet': (_downloading, _downloadsOf),
  'modes_downloads_sheet_paused': (
    () => _downloading(paused: true),
    _downloadsOf,
  ),
  // Nothing on its way.
  'modes_downloads_sheet_empty': (
    () => ModesSyncBridge(
      snapshot: modesSnapshot(cardSync: const CardSyncProgress()),
      card: [
        for (final f in sampleCard())
          if (!f.requested) f,
      ],
    ),
    _downloadsOf,
  ),
  // A file that did not arrive, with Try again.
  'modes_downloads_sheet_failed': (
    () => ModesSyncBridge(snapshot: modesSnapshot(failed: ['DSC01845.ARW'])),
    _downloadsOf,
  ),
  // A RAW+JPEG pair held: where it is, the file to download, Edit and
  // Download side by side.
  'modes_photo_sheet': (
    ModesSyncBridge.new,
    (t, lang) async {
      await _galleryOf(t, lang);
      await _holdPhoto(t, 1850);
    },
  ),
  // A JPEG: the camera has only its small EXIF thumbnail, shown as it is.
  'modes_photo_sheet_small': (
    ModesSyncBridge.new,
    (t, lang) async {
      await _galleryOf(t, lang);
      await _holdPhoto(t, 1848);
    },
  ),
  // A photo on the phone: Edit only.
  'modes_photo_sheet_on_phone': (
    ModesSyncBridge.new,
    (t, lang) async {
      await _galleryOf(t, lang);
      await _holdPhoto(t, 1844);
    },
  ),
  // The camera is off: the kept preview, and the line to turn it back on.
  'modes_photo_sheet_camera_off': (
    () => ModesSyncBridge(snapshot: modesSnapshot(connected: false)),
    (t, lang) async {
      await _galleryOf(t, lang);
      await _holdPhoto(t, 1847);
    },
  ),
  // "Download all": how many, how big, how long, RAW or JPEG.
  'modes_batch_sheet': (
    ModesSyncBridge.new,
    (t, lang) async {
      await _galleryOf(t, lang);
      await t.tap(find.byKey(const ValueKey('cardDownloadAll')));
      await t.pumpAndSettle();
    },
  ),
  // A tap: the editor opens at once on the camera's preview.
  'modes_editor_preview': (
    ModesSyncBridge.new,
    (t, lang) async {
      await _galleryOf(t, lang);
      await t.tap(find.byKey(const ValueKey('card:100MSDCF/DSC01850')));
      await t.pumpAndSettle();
      await _settleImages(t);
    },
  ),
};

/// 91 files asked for, served by the camera's queue, the 62nd arriving.
SyncSnapshot _queueDownloads() => modesSnapshot(
  live: const LiveSession(filesDone: 62, filesTotal: 91),
  activeFile: '_DSC0579.ARW',
  progress: 0.61,
  queueLen: 329,
  cardSync: const CardSyncProgress(
    filesDone: 62,
    filesLeft: 29,
    bytesDone: 62 * 24 * mb,
    bytesLeft: 29 * 24 * mb,
    previewsLeft: 4,
    previewsTotal: 9,
  ),
);

const _french = {
  'modes_gallery',
  'modes_gallery_reading',
  'modes_gallery_queue_downloads',
  'modes_home_queue_downloads',
  'modes_gallery_downloading',
  'modes_gallery_paused',
  'modes_gallery_camera_away',
  'modes_gallery_error',
  'modes_downloads_sheet',
  'modes_downloads_sheet_empty',
  'modes_photo_sheet',
  'modes_photo_sheet_camera_off',
  'modes_batch_sheet',
};

void main() {
  if (!committedGoldensMayRun()) return;
  setUpAll(_loadFonts);
  // The sample card's days (28 and 29 Nov 2025) read "Yesterday" and
  // "Today", whatever the day the goldens run.
  setUpAll(() => labClock = () => DateTime(2025, 11, 29, 18));

  for (final MapEntry(key: name, value: (bridge, scene)) in _scenes.entries) {
    testWidgets('phone $name', skip: _skip, (tester) async {
      await _pumpApp(tester, _phone, bridge());
      await scene(tester, 'en');
      await _expect(_phone, name);
    });
    if (_french.contains(name)) {
      testWidgets('phone fr_$name', skip: _skip, (tester) async {
        await _pumpApp(tester, _phone, bridge(), language: 'fr');
        await scene(tester, 'fr');
        await _expect(_phone, 'fr_$name');
      });
    }
  }

  testWidgets('landscape modes_gallery', skip: _skip, (tester) async {
    await _pumpApp(tester, _landscape, ModesSyncBridge());
    await _tab(tester, 'Gallery');
    await _expect(_landscape, 'modes_gallery');
  });
  // Wide windows: the Downloads list as a side sheet (landscape) or the
  // floating sheet (upright), the photo sheet with its preview beside the
  // details (landscape); always inside the system bars.
  for (final w in [_landscape, _portrait]) {
    testWidgets('${w.name} modes_downloads_sheet', skip: _skip, (tester) async {
      await _pumpApp(tester, w, _downloading());
      await _downloadsOf(tester, 'en');
      await _expect(w, 'modes_downloads_sheet');
    });
    testWidgets('${w.name} modes_photo_sheet', skip: _skip, (tester) async {
      await _pumpApp(tester, w, ModesSyncBridge());
      await _galleryOf(tester, 'en');
      await _holdPhoto(tester, 1850);
      await _expect(w, 'modes_photo_sheet');
    });
  }
  testWidgets('landscape fr_modes_downloads_sheet', skip: _skip, (
    tester,
  ) async {
    await _pumpApp(tester, _landscape, _downloading(), language: 'fr');
    await _downloadsOf(tester, 'fr');
    await _expect(_landscape, 'fr_modes_downloads_sheet');
  });
}
