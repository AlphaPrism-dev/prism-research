// The gallery's library, without widgets: one mark per photo, each photo
// once, by day, and the Downloads sheet's lists in the order files come.
import 'package:bionz_look_lab/models/card_models.dart';
import 'package:bionz_look_lab/models/library.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/modes_fakes.dart';

CardPhoto _photo(int n, List<CardFile> card) =>
    CardPhoto.group(card).firstWhere((p) => p.stem == 'DSC0$n');

void main() {
  group('one mark per photo', () {
    final card = downloadingCard();
    final moving = DownloadState(
      inflight: {'DSC01849.ARW': 0.62},
      failed: {'DSC01846.JPG'},
    );

    test('arriving, up next, waiting, on the phone, preview', () {
      expect(markOf(_photo(1849, card), moving), (TileMark.downloading, 0.62));
      expect(markOf(_photo(1850, card), moving).$1, TileMark.upNext);
      expect(markOf(_photo(1847, card), moving).$1, TileMark.waiting);
      expect(markOf(_photo(1844, card), moving).$1, TileMark.onPhone);
      expect(
        markOf(_photo(1850, sampleCard()), const DownloadState()).$1,
        TileMark.preview,
      );
    });

    test('a file that did not arrive, not asked for again', () {
      final card = [cardFile(1846, 'JPG')];
      expect(markOf(_photo(1846, card), moving).$1, TileMark.failed);
      // Asked for again (Try again): it waits.
      final again = [cardFile(1846, 'JPG', requested: true)];
      expect(markOf(_photo(1846, again), moving).$1, TileMark.waiting);
    });

    test('what moves, from the snapshot: the queue\'s tile, else the file '
        'in flight; the files that did not come by name', () {
      final d = DownloadState.of(arriving());
      expect(d.inflight, {'DSC01849.ARW': 0.62});
      expect(d.progressOf(cardFile(1849, 'ARW')), 0.62);
      expect(d.arriving, 1);
      // A file the camera's queue sends: its tile says its folder too.
      final queue = DownloadState.of(
        const SyncSnapshot(
          serviceRunning: true,
          connectionState: 'Connected',
          activeFile: 'DSC01849.ARW',
          progress: 0.3,
          cameraQueue: [
            CameraQueueItem(
              seqId: 3,
              dcfName: 'DSC01849.ARW',
              folder: '100MSDCF',
              sizeBytes: 100,
              receivedBytes: 40,
              state: CameraItemState.receiving,
            ),
          ],
        ),
      );
      expect(queue.inflight, {'100MSDCF/DSC01849.ARW': 0.4});
      expect(DownloadState.of(modesSnapshot(failed: ['X.ARW'])).failed, {
        'X.ARW',
      });
    });

    test('nothing moves once the sync is off', () {
      final off = SyncSnapshot(activeFile: 'DSC01849.ARW', progress: 0.5);
      expect(DownloadState.of(off).inflight, isEmpty);
    });
  });

  group('the library', () {
    Library build({
      List<CardFile>? card,
      List<SyncedFile> files = const [],
      List<CameraQueueItem> queue = const [],
      CardFilter filter = const CardFilter(),
    }) => Library.build(
      card: CardPhoto.group(card ?? sampleCard()),
      cameraId: 'a6c5b626',
      files: files,
      queue: queue,
      downloads: const DownloadState(),
      filter: filter,
    );

    test('a photo on the phone shows once, as the card photo', () {
      final lib = build(files: sampleOnPhone());
      expect(lib.items, hasLength(9));
      expect(lib.items.whereType<PhoneItem>(), isEmpty);
      expect(lib.phoneOnly, 0);
    });

    test('a phone photo the card does not list stays, by the day it came', () {
      final other = SyncedFile(
        cameraId: 'a6c5b626',
        dcfName: 'DSC00007.JPG',
        seqId: 7,
        sizeBytes: 9 * mb,
        crc32Hex: '1',
        localPath: '',
        syncedAtMs: DateTime(2025, 11, 30, 10).millisecondsSinceEpoch,
        folder: '100MSDCF',
      );
      final lib = build(files: [...sampleOnPhone(), other]);
      expect(lib.phoneOnly, 1);
      final days = lib.byDay();
      expect(days.first.day, DateTime(2025, 11, 30));
      expect((days.first.items.single as PhoneItem).file, other);
    });

    test('by day, newest day first, newest photo first', () {
      final days = build().byDay();
      expect(days.map((d) => d.day), [
        DateTime(2025, 11, 29),
        DateTime(2025, 11, 28),
      ]);
      expect(days.first.items.map((i) => (i as CardItem).photo.stem), [
        'DSC01850',
        'DSC01849',
        'DSC01848',
        'DSC01847',
      ]);
      expect(days.last.items, hasLength(5));
    });

    test('a photo without a date goes last', () {
      final days = build(
        card: [...sampleCard(), cardFile(1801, 'ARW', date: 0)],
      ).byDay();
      expect(days.last.day, isNull);
    });

    test('the filters apply to every photo shown', () {
      final notOnPhone = build(
        files: [
          ...sampleOnPhone(),
          SyncedFile(
            cameraId: 'other',
            dcfName: 'DSC00001.JPG',
            seqId: 1,
            sizeBytes: 1,
            crc32Hex: '',
            localPath: '',
            syncedAtMs: 1,
          ),
        ],
        filter: const CardFilter(notOnPhone: true),
      );
      expect(notOnPhone.items, hasLength(6));
      expect(notOnPhone.items.whereType<PhoneItem>(), isEmpty);
      final raw = build(filter: const CardFilter(kind: CardKind.raw));
      expect(raw.items, hasLength(7));
    });

    test(
      'a queue file the card does not know shows on top, until it lands',
      () {
        const loose = CameraQueueItem(
          seqId: 3,
          dcfName: '_DSC0620.ARW',
          sizeBytes: 24,
        );
        const known = CameraQueueItem(
          seqId: 4,
          dcfName: 'DSC01850.ARW',
          folder: '100MSDCF',
          sizeBytes: 24,
        );
        final lib = build(queue: [loose, known]);
        expect(lib.queue.map((q) => q.item), [loose]);
        final landed = build(
          queue: const [
            CameraQueueItem(
              seqId: 3,
              dcfName: '_DSC0620.ARW',
              sizeBytes: 24,
              state: CameraItemState.landed,
            ),
          ],
        );
        expect(landed.queue, isEmpty);
      },
    );
  });

  group('the Downloads sheet lists', () {
    test('in progress, then waiting: the photo asked for alone first, then '
        'by folder and name', () {
      final lists = DownloadLists.of(
        arriving(),
        CardPhoto.group(downloadingCard()),
      );
      expect(lists.inProgress.single.name, 'DSC01849.ARW');
      expect(lists.inProgress.single.progress, closeTo(0.62, 0.001));
      expect(lists.waiting.map((r) => r.name), [
        'DSC01850.ARW',
        'DSC01845.ARW',
        'DSC01846.JPG',
        'DSC01847.ARW',
        'DSC01847.JPG',
        'DSC01848.JPG',
      ]);
      expect(lists.waiting.first.upNext, isTrue);
      expect(lists.waiting.skip(1).any((r) => r.upNext), isFalse);
    });

    test('files that did not arrive, until asked for again', () {
      // The service names them; the card says their folder (Try again).
      final failed = ['DSC01845.ARW', '_DSC0620.ARW'];
      final lists = DownloadLists.of(
        modesSnapshot(failed: failed),
        CardPhoto.group(sampleCard()),
      );
      expect(lists.failed.map((r) => r.key), [
        '100MSDCF/DSC01845.ARW',
        '_DSC0620.ARW',
      ]);
      expect(lists.failed.first.photo?.stem, 'DSC01845');
      final again = DownloadLists.of(
        modesSnapshot(failed: failed),
        CardPhoto.group([cardFile(1845, 'ARW', requested: true)]),
      );
      expect(again.failed.map((r) => r.key), ['_DSC0620.ARW']);
    });

    test('nothing on its way', () {
      expect(
        DownloadLists.of(
          modesSnapshot(cardSync: const CardSyncProgress()),
          CardPhoto.group(sampleCard()),
        ).waiting.single.name,
        'DSC01849.ARW',
      );
      expect(
        DownloadLists.of(
          modesSnapshot(cardSync: const CardSyncProgress()),
          const [],
        ).isEmpty,
        isTrue,
      );
    });
  });

  group('the batch', () {
    test('the card files asked for, paused or not', () {
      final p = BatchProgress.of(
        modesSnapshot(downloading: true, paused: true),
      )!;
      expect((p.done, p.total, p.left), (3, 9, 6));
      expect(p.paused, isTrue);
      expect(p.eta, isNull, reason: 'paused: no time left said');
      expect(p.fraction, closeTo(72 / 177, 0.001));
    });

    test('a service without a card: the queue session, no Pause', () {
      final p = BatchProgress.of(
        const SyncSnapshot(
          serviceRunning: true,
          connectionState: 'Connected',
          live: LiveSession(filesDone: 2, filesTotal: 5, bytesRemaining: 10),
        ),
      )!;
      expect((p.done, p.total), (2, 5));
      expect(p.canPause, isFalse);
    });

    test('nothing on its way', () {
      expect(BatchProgress.of(modesSnapshot()), isNull);
    });
  });
}
