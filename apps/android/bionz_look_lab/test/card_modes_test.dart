import 'package:bionz_look_lab/models/card_models.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:flutter_test/flutter_test.dart';

const _mb = 1024 * 1024;

/// A file as the phone's ledger sends it (getCardFiles).
Map<String, Object> _file(
  int n,
  String ext, {
  bool baseline = true,
  bool preview = false,
  bool downloaded = false,
  bool requested = false,
  int? size,
  int date = 0,
  bool? protected,
}) => {
  'folder': '100MSDCF',
  'name': 'DSC${n.toString().padLeft(5, '0')}.$ext',
  'ext': ext,
  'sizeBytes': size ?? (ext == 'ARW' ? 24 * _mb : 9 * _mb),
  'date': date,
  'baseline': baseline,
  'onCard': true,
  'preview': preview,
  'downloaded': downloaded,
  'requested': requested,
  'protected': ?protected,
};

List<CardPhoto> _photos(List<Map<String, Object>> raw) =>
    CardPhoto.group(CardFile.listFrom(raw));

void main() {
  group('settings', () {
    test('no choice to make: the config carries no sync mode', () {
      final map = const SyncConfig().toMap();
      expect(map.keys, isNot(contains('fetchMode')));
      expect(map.keys, isNot(contains('cardScope')));
      expect(map.keys, isNot(contains('previewCacheMb')));
    });
  });

  group('snapshot', () {
    test('says whether the camera has a catalog, the pause and the counts', () {
      final s = SyncSnapshot.fromMap({
        'cameraCatalog': 1,
        'downloadsPaused': true,
        'cardVersion': 7,
        'measuredRate': 4.5e6,
        'cardSync': {
          'filesLeft': 3,
          'bytesLeft': 60 * _mb,
          'previewsLeft': 2,
          'paused': true,
          'current': 'DSC00004.ARW',
        },
      });
      expect(s.catalog, isTrue);
      expect(s.downloadsPaused, isTrue);
      expect(s.cardVersion, 7);
      expect(s.measuredRate, 4.5e6);
      expect(s.cardSync.filesLeft, 3);
      expect(s.cardSync.downloading, isTrue);
      expect(s.cardSync.active, isTrue);
      expect(s.cardSync.current, 'DSC00004.ARW');
    });

    test('files that could not be downloaded are named', () {
      final s = SyncSnapshot.fromMap({
        'cardFailed': ['_DSC0620.ARW'],
      });
      expect(s.cardFailed, ['_DSC0620.ARW']);
      expect(const SyncSnapshot().cardFailed, isEmpty);
    });

    test('syncing only while something moved in the last 10 s', () {
      final now = DateTime.fromMillisecondsSinceEpoch(1000000);
      SyncSnapshot at(int? moved, {String file = ''}) =>
          SyncSnapshot.fromMap({'movedAtMs': moved, 'activeFile': file});
      expect(at(1000000 - 3000).movingAt(now), isTrue);
      expect(at(1000000 - 12000).movingAt(now), isFalse);
      expect(at(0).movingAt(now), isFalse, reason: 'nothing moved yet');
      expect(
        at(1000000 - 60000, file: 'DSC00001.ARW').movingAt(now),
        isTrue,
        reason: 'a file in flight',
      );
      expect(
        const SyncSnapshot().movingAt(now),
        isTrue,
        reason: 'an older service does not say',
      );
    });

    test('a WiFiSync without a catalog, and no camera yet', () {
      expect(SyncSnapshot.fromMap({'cameraCatalog': 0}).catalog, isFalse);
      SyncSnapshot connected(int catalog) => SyncSnapshot.fromMap({
        'cameraCatalog': catalog,
        'serviceRunning': true,
        'connectionState': 'Connected',
      });
      expect(connected(0).queueOnly, isTrue);
      expect(connected(1).queueOnly, isFalse);
      expect(
        SyncSnapshot.fromMap({'cameraCatalog': 0}).queueOnly,
        isFalse,
        reason: 'camera off: a request waits for it',
      );
      expect(SyncSnapshot.fromMap({'cameraCatalog': -1}).catalog, isNull);
      expect(const SyncSnapshot().catalog, isNull);
      expect(const SyncSnapshot().downloadsPaused, isFalse);
    });
  });

  group('the card', () {
    test('a RAW+JPG pair is one photo, newest photo first', () {
      final photos = _photos([
        _file(1, 'JPG'),
        _file(1, 'ARW'),
        _file(2, 'JPG'),
        _file(3, 'ARW', baseline: false),
      ]);
      expect(photos.map((p) => p.key), [
        '100MSDCF/DSC00003',
        '100MSDCF/DSC00002',
        '100MSDCF/DSC00001',
      ]);
      final pair = photos.last;
      expect(pair.isPair, isTrue);
      expect(pair.files.first.isRaw, isTrue);
      expect(pair.stem, 'DSC00001');
      expect(pair.bytesFor(CardPick.jpeg), 9 * _mb);
      expect(pair.bytesFor(CardPick.raw), 24 * _mb);
      expect(pair.bytesFor(CardPick.both), 33 * _mb);
      // One file: whatever the pick, that file.
      expect(photos[1].filesFor(CardPick.raw).single.name, 'DSC00002.JPG');
    });

    test('without a catalog, only the files the queue lists can come', () {
      final photos = _photos([
        {..._file(1, 'ARW'), 'queued': true},
        _file(1, 'JPG'),
        _file(2, 'ARW'),
        _file(3, 'ARW', downloaded: true),
      ]);
      final pair = photos.firstWhere((p) => p.stem == 'DSC00001');
      expect(pair.files.first.queued, isTrue);
      expect(pair.files.last.queued, isFalse, reason: 'not said: not listed');
      expect(pair.outOfQueue, isFalse);
      expect(pair.inQueue.filesFor(CardPick.both).map((f) => f.name), [
        'DSC00001.ARW',
      ]);
      expect(photos.firstWhere((p) => p.stem == 'DSC00002').outOfQueue, isTrue);
      expect(
        photos.firstWhere((p) => p.stem == 'DSC00003').outOfQueue,
        isFalse,
        reason: 'on the phone: nothing to download',
      );
    });

    test('a file already on the phone is never asked for again', () {
      final pair = _photos([_file(1, 'ARW', downloaded: true), _file(1, 'JPG')])
          .single;
      expect(pair.onPhone, isTrue);
      expect(pair.allOnPhone, isFalse);
      expect(pair.filesFor(CardPick.both).map((f) => f.name), ['DSC00001.JPG']);
    });
  });

  group('the card, as the gallery shows it', () {
    test('previews of the whole card, nothing on the phone by itself', () {
      final photos = _photos([
        _file(1, 'ARW', preview: true),
        _file(1, 'JPG'),
        _file(2, 'JPG', preview: true),
        _file(3, 'ARW', baseline: false, preview: true),
      ]);
      expect(photos.every((p) => p.previewFile != null), isTrue);
      expect(photos.any((p) => p.onPhone), isFalse);
      expect(photos.last.previewFile!.isRaw, isTrue);
    });

    test('one photo: the JPG, the RAW or both of a pair', () {
      final pair = _photos([_file(1, 'ARW'), _file(1, 'JPG')]).single;
      expect(pair.filesFor(CardPick.both).map((f) => f.key), [
        '100MSDCF/DSC00001.ARW',
        '100MSDCF/DSC00001.JPG',
      ]);
      expect(pair.filesFor(CardPick.raw).single.isRaw, isTrue);
    });

    test('"Download all files": what is left, paused or not', () {
      final s = SyncSnapshot.fromMap({
        'cameraCatalog': 1,
        'downloadsPaused': true,
        'cardSync': {
          'filesDone': 3,
          'filesLeft': 12,
          'bytesLeft': 290 * _mb,
          'paused': true,
        },
      });
      expect(s.downloadsPaused, isTrue);
      expect(s.cardSync.downloading, isTrue);
      expect(s.cardSync.filesDone, 3);
      // Cancelled or done: nothing left, what came stays on the phone.
      final done = SyncSnapshot.fromMap({
        'cameraCatalog': 1,
        'cardSync': {'filesDone': 3, 'filesLeft': 0},
      });
      expect(done.cardSync.downloading, isFalse);
    });

    test('a photo asked for on its own is marked so', () {
      final f = CardFile.listFrom([
        {..._file(1, 'ARW'), 'requested': true, 'urgent': true},
      ]).single;
      expect(f.requested, isTrue);
      expect(f.urgent, isTrue);
      expect(CardPhoto.group([f]).single.requested, isTrue);
    });
  });

  group('filters', () {
    // The camera's clock time, counted as UTC (CardEntry.date).
    final day1 =
        DateTime.utc(2026, 11, 28, 23, 30).millisecondsSinceEpoch ~/ 1000;
    final day2 =
        DateTime.utc(2026, 11, 30, 0, 15).millisecondsSinceEpoch ~/ 1000;
    final photos = _photos([
      _file(1, 'ARW', date: day1, protected: true),
      _file(1, 'JPG', date: day1, protected: false),
      _file(2, 'JPG', date: day2, protected: false, downloaded: true),
      _file(3, 'ARW', date: day2, protected: false),
    ]);

    test('RAW or JPG', () {
      expect(
        const CardFilter(kind: CardKind.raw).apply(photos).map((p) => p.stem),
        ['DSC00003', 'DSC00001'],
      );
      expect(
        const CardFilter(kind: CardKind.jpeg).apply(photos).map((p) => p.stem),
        ['DSC00002', 'DSC00001'],
      );
    });

    test('by day, newest day first', () {
      final days = CardFilter.daysOf(photos);
      expect(days, [DateTime(2026, 11, 30), DateTime(2026, 11, 28)]);
      expect(CardFilter(day: days.last).apply(photos).map((p) => p.stem), [
        'DSC00001',
      ]);
    });

    test('protected, only when the camera says', () {
      expect(CardFilter.protectionKnown(photos), isTrue);
      expect(
        const CardFilter(protectedOnly: true).apply(photos).map((p) => p.stem),
        ['DSC00001'],
      );
      expect(CardFilter.protectionKnown(_photos([_file(1, 'ARW')])), isFalse);
    });

    test('not on the phone yet, combined', () {
      final f = const CardFilter(notOnPhone: true, kind: CardKind.jpeg);
      expect(f.apply(photos).map((p) => p.stem), ['DSC00001']);
      expect(f.isEmpty, isFalse);
      expect(const CardFilter().isEmpty, isTrue);
    });
  });

  group('estimates', () {
    test('size and time at the measured speed', () {
      final files = CardFile.listFrom([_file(1, 'ARW'), _file(2, 'ARW')]);
      final e = TransferEstimate.of(files, 4 * _mb.toDouble());
      expect(e.files, 2);
      expect(e.bytes, 48 * _mb);
      expect(e.seconds, 12);
      expect(e.duration, const Duration(seconds: 12));
    });

    test('no time before the phone has measured its speed', () {
      final e = TransferEstimate.of(CardFile.listFrom([_file(1, 'JPG')]), 0);
      expect(e.bytes, 9 * _mb);
      expect(e.seconds, isNull);
    });
  });

  test('a camera date is the camera clock, whatever the phone zone', () {
    final late =
        DateTime.utc(2026, 11, 28, 23, 30).millisecondsSinceEpoch ~/ 1000;
    final t = CardFile.listFrom([_file(1, 'ARW', date: late)]).single.time!;
    expect([t.year, t.month, t.day, t.hour, t.minute], [2026, 11, 28, 23, 30]);
    expect(t.isUtc, isFalse);
  });

  test('a JPG preview is small, a RAW one is not', () {
    expect(
      _photos([_file(1, 'JPG', preview: true)]).single.smallPreview,
      isTrue,
    );
    expect(
      _photos([_file(1, 'ARW', preview: true), _file(1, 'JPG', preview: true)])
          .single
          .smallPreview,
      isFalse,
    );
    expect(_photos([_file(1, 'ARW')]).single.smallPreview, isFalse);
  });

  test('a date in milliseconds or seconds is the same day', () {
    final ms = DateTime(2026, 11, 30, 10).millisecondsSinceEpoch;
    final a = CardFile.listFrom([_file(1, 'ARW', date: ms)]).single.time!;
    final b = CardFile.listFrom([_file(1, 'ARW', date: ms ~/ 1000)])
        .single
        .time!;
    expect(a, b);
    expect(CardFile.listFrom([_file(1, 'ARW')]).single.time, isNull);
  });
}
