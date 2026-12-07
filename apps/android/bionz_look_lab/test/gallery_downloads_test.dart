// The gallery's Downloads sheet: one file at a time, in French too, and
// where the sheets sit on every screen size, inside the system bars.
import 'package:bionz_look_lab/main.dart';
import 'package:bionz_look_lab/ui/camera_status.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/modes_fakes.dart';

Future<void> _pump(
  WidgetTester tester,
  ModesSyncBridge bridge, {
  String language = 'en',
}) async {
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      const FakeAccessibilityFeatures(disableAnimations: true);
  addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
  tester.view.physicalSize = const Size(393, 852) * 2;
  tester.view.devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    BionzLookLabApp(bridge: bridge, initialLanguage: language),
  );
  await tester.pumpAndSettle();
}

/// A window of [size] with system bars of [top] and [bottom] dp.
void _window(
  WidgetTester tester,
  Size size, {
  double top = 0,
  double bottom = 0,
}) {
  tester.view.physicalSize = size * 2;
  tester.view.devicePixelRatio = 2;
  tester.view.padding = FakeViewPadding(top: top * 2, bottom: bottom * 2);
  tester.view.viewPadding = FakeViewPadding(top: top * 2, bottom: bottom * 2);
  addTearDown(tester.view.reset);
}

Future<void> _openDownloads(WidgetTester tester, String gallery) async {
  await tester.tap(find.byTooltip(gallery));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('downloadsButton')));
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(() => labClock = () => DateTime(2025, 11, 29, 18));
  tearDownAll(() => labClock = DateTime.now);

  testWidgets('one file at a time: the file in progress, then the others, '
      'and Pause lets it finish', (tester) async {
    final bridge = ModesSyncBridge(
      snapshot: arriving(paused: true),
      card: downloadingCard(),
    );
    await _pump(tester, bridge);
    await _openDownloads(tester, 'Gallery');
    expect(find.text('DOWNLOADING · 1'), findsOneWidget);
    expect(find.text('Finishes, then pauses'), findsOneWidget);
    expect(find.text('The file in progress finishes first.'), findsOneWidget);
    expect(find.text('WAITING · 6'), findsOneWidget);
    // No setting for several files at once: the camera sends one at a time.
    expect(find.textContaining('at once'), findsNothing);
  });

  testWidgets('the gallery in French', (tester) async {
    await _pump(tester, ModesSyncBridge(), language: 'fr');
    await tester.tap(find.byTooltip('Galerie'));
    await tester.pumpAndSettle();
    expect(find.text('9 photos · 3 sur le téléphone'), findsOneWidget);
    expect(find.text("Connecté à l'a6400 · aperçus en cours"), findsOneWidget);
    expect(find.text('5 pas encore sur le téléphone'), findsOneWidget);
    expect(find.text('Tout télécharger'), findsOneWidget);
    expect(find.text('Pas sur le téléphone'), findsOneWidget);
    expect(find.text('En attente'), findsOneWidget, reason: 'the legend');
    expect(find.text("AUJOURD'HUI · 4"), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('downloadsButton')));
    await tester.pumpAndSettle();
    expect(find.text('Téléchargements'), findsWidgets);
    expect(
      find.text('Rien en cours. Les nouvelles photos arrivent en aperçu.'),
      findsNothing,
      reason: 'DSC01849 waits',
    );
    expect(find.text('EN ATTENTE · 1'), findsOneWidget);
  });

  testWidgets('the photo sheet in French', (tester) async {
    await _pump(tester, ModesSyncBridge(), language: 'fr');
    await tester.tap(find.byTooltip('Galerie'));
    await tester.pumpAndSettle();
    await tester.longPress(
      find.byKey(const ValueKey('card:100MSDCF/DSC01850')),
    );
    await tester.pumpAndSettle();
    expect(
      find.descendant(
        of: find.byKey(const ValueKey('cardPhotoSheet')),
        matching: find.text('Aperçu'),
      ),
      findsOneWidget,
    );
    expect(
      find.text("Le fichier complet est encore sur l'appareil."),
      findsOneWidget,
    );
    expect(find.text('Fichier à télécharger'), findsOneWidget);
    expect(find.text('Les deux · 33 Mo'), findsOneWidget);
    expect(
      find.text("Moins d'une minute. Passe avant les fichiers en attente."),
      findsOneWidget,
    );
    expect(find.text('Retoucher'), findsOneWidget);
    expect(find.text('Télécharger'), findsOneWidget);
  });

  group('every screen size, inside the system bars', () {
    Future<void> pumpIn(
      WidgetTester tester,
      Size size, {
      double top = 0,
      double bottom = 0,
    }) async {
      tester.platformDispatcher.accessibilityFeaturesTestValue =
          const FakeAccessibilityFeatures(disableAnimations: true);
      addTearDown(
        tester.platformDispatcher.clearAccessibilityFeaturesTestValue,
      );
      _window(tester, size, top: top, bottom: bottom);
      final bridge = ModesSyncBridge(
        snapshot: arriving(),
        card: downloadingCard(),
      );
      await tester.pumpWidget(
        BionzLookLabApp(bridge: bridge, initialLanguage: 'en'),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Gallery'));
      await tester.pumpAndSettle();
    }

    testWidgets('unfolded: the Downloads list is a side sheet on the right, '
        'the whole height between the system bars', (tester) async {
      await pumpIn(tester, const Size(932, 704), top: 24, bottom: 16);
      await tester.tap(find.byKey(const ValueKey('downloadsButton')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('downloadsClose')), findsOneWidget);
      final sheet = tester.getRect(
        find.ancestor(
          of: find.byKey(const ValueKey('downloadsSheet')),
          matching: find.byType(SingleChildScrollView),
        ),
      );
      expect(sheet.right, closeTo(932 - 8, 1));
      expect(sheet.width, lessThanOrEqualTo(440));
      expect(sheet.top, greaterThanOrEqualTo(24));
      expect(sheet.bottom, lessThanOrEqualTo(704 - 16));
      await tester.tap(find.byKey(const ValueKey('downloadsClose')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('downloadsSheet')), findsNothing);
    });

    testWidgets('unfolded upright: the floating sheet, 560 wide at most', (
      tester,
    ) async {
      await pumpIn(tester, const Size(704, 932), top: 24, bottom: 16);
      await tester.tap(find.byKey(const ValueKey('downloadsButton')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('downloadsClose')), findsNothing);
      final sheet = tester.getRect(
        find.byKey(const ValueKey('downloadsSheet')),
      );
      expect(sheet.width, lessThanOrEqualTo(560));
      expect(sheet.top, greaterThanOrEqualTo(24));
    });

    testWidgets('phone: a tall sheet stays below the status bar', (
      tester,
    ) async {
      // Short and tall: the list fills the height.
      await pumpIn(tester, const Size(393, 640), top: 36, bottom: 18);
      await tester.tap(find.byKey(const ValueKey('downloadsButton')));
      await tester.pumpAndSettle();
      final sheet = tester.getRect(
        find.ancestor(
          of: find.byKey(const ValueKey('downloadsSheet')),
          matching: find.byType(SingleChildScrollView),
        ),
      );
      expect(sheet.top, greaterThanOrEqualTo(36));
      expect(sheet.bottom, lessThanOrEqualTo(640 - 18));
    });

    testWidgets('unfolded: the photo sheet shows its preview beside the '
        'details', (tester) async {
      await pumpIn(tester, const Size(932, 704), top: 24, bottom: 16);
      await tester.longPress(
        find.byKey(const ValueKey('card:100MSDCF/DSC01847')),
      );
      await tester.pumpAndSettle();
      final sheet = find.byKey(const ValueKey('cardPhotoSheet'));
      expect(tester.widget(sheet), isA<Row>());
      expect(tester.getRect(sheet).top, greaterThanOrEqualTo(24));
      expect(find.byKey(const ValueKey('sheetDownload')), findsOneWidget);
    });
  });
}
