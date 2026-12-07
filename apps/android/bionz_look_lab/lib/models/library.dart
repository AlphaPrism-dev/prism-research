import 'card_models.dart';
import 'sync_models.dart';

/// The one mark a photo of the gallery carries: where its full file is.
enum TileMark {
  /// Only its preview is on the phone; the full file is on the camera.
  preview,

  /// Its full file is asked for and waits its turn.
  waiting,

  /// Asked for on its own: it goes before the files waiting ("Up next").
  upNext,

  /// Its full file is arriving now.
  downloading,

  /// Its full file is on the phone.
  onPhone,

  /// Its full file did not arrive (the camera could not send it).
  failed,
}

/// What moves now, read from the snapshot: the file arriving (the camera
/// sends one at a time; by camera file key or name, with its share
/// received) and the files that did not arrive (by name).
class DownloadState {
  const DownloadState({this.inflight = const {}, this.failed = const {}});

  /// File key ("100MSDCF/DSC00001.ARW", or the name alone) to share, 0..1.
  final Map<String, double> inflight;

  /// Names of the files that did not come.
  final Set<String> failed;

  /// The file arriving: the camera queue's tile, else the snapshot's file
  /// in flight (a card file, by its name).
  factory DownloadState.of(SyncSnapshot s) {
    final inflight = <String, double>{};
    if (s.serviceRunning) {
      for (final t in s.cameraQueue) {
        if (t.state == CameraItemState.receiving) inflight[t.key] = t.progress;
      }
      if (inflight.isEmpty && s.activeFile.isNotEmpty) {
        inflight[s.activeFile] = s.progress.clamp(0.0, 1.0);
      }
    }
    return DownloadState(inflight: inflight, failed: {...s.cardFailed});
  }

  /// The share of [f] received when it is arriving, else null. A file the
  /// snapshot names without its folder matches by name.
  double? progressOf(CardFile f) => inflight[f.key] ?? inflight[f.name];

  bool hasFailed(CardFile f) =>
      failed.contains(f.key) || failed.contains(f.name);

  /// How many files arrive now.
  int get arriving => inflight.length;
}

/// A file of [photo] asked for on its own, still to come.
bool _urgent(CardPhoto photo) =>
    photo.files.any((f) => f.requested && f.urgent && !f.downloaded);

/// The mark of a card photo, and the share received when it is arriving.
(TileMark, double) markOf(CardPhoto photo, DownloadState d) {
  double? moving;
  for (final f in photo.files) {
    final p = d.progressOf(f);
    if (p != null && (moving == null || p > moving)) moving = p;
  }
  if (moving != null) return (TileMark.downloading, moving);
  if (photo.requested) {
    return (_urgent(photo) ? TileMark.upNext : TileMark.waiting, 0);
  }
  if (photo.onPhone) return (TileMark.onPhone, 1);
  if (photo.files.any(d.hasFailed)) return (TileMark.failed, 0);
  return (TileMark.preview, 0);
}

/// One frame of the gallery.
sealed class LibraryItem {
  const LibraryItem();

  /// When it was taken (a card photo, the camera's clock) or reached the
  /// phone (a photo only the phone keeps); null when unknown.
  DateTime? get time;
}

/// A photo of the camera's card: its preview, or the phone's copy.
class CardItem extends LibraryItem {
  const CardItem(this.photo, this.mark, this.progress);

  final CardPhoto photo;
  final TileMark mark;
  final double progress;

  @override
  DateTime? get time => photo.time;
}

/// A photo the phone keeps that the card does not list (any more).
class PhoneItem extends LibraryItem {
  const PhoneItem(this.file);

  final SyncedFile file;

  @override
  DateTime? get time => file.syncedAtMs > 0
      ? DateTime.fromMillisecondsSinceEpoch(file.syncedAtMs)
      : null;
}

/// A file of the camera's queue the card does not list (a WiFiSync that
/// does not say the folder): shown until its full file arrives.
class QueueItem extends LibraryItem {
  const QueueItem(this.item);

  final CameraQueueItem item;

  @override
  DateTime? get time => null;
}

/// The photos of one day, newest first.
class LibraryDay {
  const LibraryDay(this.day, this.items);

  /// The day at midnight; null for photos whose day is unknown.
  final DateTime? day;
  final List<LibraryItem> items;
}

/// The gallery's library: the card's photos, the phone's photos the card
/// does not list, and the camera's queue files the card does not know,
/// each once.
class Library {
  Library._(this.items, this.queue, this.cardPhotos, this.phoneOnly);

  /// Card and phone photos, by day.
  final List<LibraryItem> items;

  /// Queue files without a card photo (no day: shown on top).
  final List<QueueItem> queue;

  /// How many card photos, and how many of them are on the phone.
  final int cardPhotos;
  final int phoneOnly;

  /// Builds it. [cameraId] is the camera whose card [card] is; a phone
  /// photo of that camera whose card file is listed shows as that card
  /// photo, never twice. [filter] applies to everything shown.
  factory Library.build({
    required List<CardPhoto> card,
    required String? cameraId,
    required List<SyncedFile> files,
    required List<CameraQueueItem> queue,
    required DownloadState downloads,
    CardFilter filter = const CardFilter(),
  }) {
    // The card's files by name, with their folders: a phone photo saved
    // before folders (folder "") matches by name.
    final cardNames = <String, Set<String>>{};
    for (final p in card) {
      for (final f in p.files) {
        cardNames.putIfAbsent(f.name, () => {}).add(f.folder);
      }
    }
    bool onCard(String name, String folder) {
      final folders = cardNames[name];
      if (folders == null) return false;
      return folder.isEmpty || folders.contains(folder);
    }

    final items = <LibraryItem>[
      for (final p in filter.apply(card))
        if (markOf(p, downloads) case (final mark, final progress))
          CardItem(p, mark, progress),
    ];
    var phoneOnly = 0;
    for (final f in files) {
      if (f.cameraId == cameraId && onCard(f.cardName, f.folder)) continue;
      phoneOnly++;
      if (_phoneAccepted(f, filter)) items.add(PhoneItem(f));
    }
    final queued = <QueueItem>[
      for (final t in queue)
        if (t.state != CameraItemState.landed &&
            !onCard(t.dcfName, t.folder) &&
            !files.any((f) => f.isFileOf(t)) &&
            _otherAccepted(t.isRaw, filter))
          QueueItem(t),
    ];
    return Library._(items, queued, card.length, phoneOnly);
  }

  /// A photo the phone keeps: never "not on the phone", nor known protected.
  static bool _phoneAccepted(SyncedFile f, CardFilter filter) =>
      !filter.notOnPhone && _otherAccepted(f.isRaw, filter);

  /// A file without a card photo: its kind only (no day, no protection).
  static bool _otherAccepted(bool isRaw, CardFilter filter) {
    if (filter.protectedOnly || filter.day != null) return false;
    return switch (filter.kind) {
      CardKind.all => true,
      CardKind.raw => isRaw,
      CardKind.jpeg => !isRaw,
    };
  }

  bool get isEmpty => items.isEmpty && queue.isEmpty;

  /// [items] by day, newest day first; photos of an unknown day last.
  /// Within a day, newest first (card photos of the same second by name).
  List<LibraryDay> byDay() {
    final byDay = <DateTime?, List<(int, LibraryItem)>>{};
    for (final (i, item) in items.indexed) {
      final t = item.time;
      final day = t == null ? null : DateTime(t.year, t.month, t.day);
      byDay.putIfAbsent(day, () => []).add((i, item));
    }
    final days = byDay.keys.toList()
      ..sort((a, b) {
        if (a == null) return b == null ? 0 : 1;
        if (b == null) return -1;
        return b.compareTo(a);
      });
    return [
      for (final d in days)
        LibraryDay(d, [
          for (final (_, item) in byDay[d]!..sort(_newestFirst)) item,
        ]),
    ];
  }

  /// Newer first; the same time keeps the card's order (newest name first).
  static int _newestFirst((int, LibraryItem) a, (int, LibraryItem) b) {
    final ta = a.$2.time, tb = b.$2.time;
    if (ta != null && tb != null && ta != tb) return tb.compareTo(ta);
    return a.$1.compareTo(b.$1);
  }
}

/// A file in the Downloads sheet: arriving, waiting, or not arrived.
class DownloadRow {
  const DownloadRow({
    required this.key,
    required this.name,
    required this.sizeBytes,
    this.progress = 0,
    this.upNext = false,
    this.photo,
  });

  /// Its camera file key (or name), and its name on the card.
  final String key;
  final String name;
  final int sizeBytes;
  final double progress;

  /// Asked for on its own: it goes before the others.
  final bool upNext;

  /// The card photo it belongs to (its thumbnail), when the card lists it.
  final CardPhoto? photo;

  bool get isRaw => name.toUpperCase().endsWith('.ARW');
}

/// The Downloads sheet's lists, from the snapshot and the card.
class DownloadLists {
  const DownloadLists({
    this.inProgress = const [],
    this.waiting = const [],
    this.failed = const [],
  });

  final List<DownloadRow> inProgress;

  /// In the order they come: photos asked for on their own first, then
  /// the others by folder and name (the camera's catalog pass's order).
  final List<DownloadRow> waiting;
  final List<DownloadRow> failed;

  bool get isEmpty => inProgress.isEmpty && waiting.isEmpty && failed.isEmpty;

  factory DownloadLists.of(SyncSnapshot s, List<CardPhoto> card) {
    final byKey = <String, (CardFile, CardPhoto)>{};
    final byName = <String, (CardFile, CardPhoto)>{};
    for (final p in card) {
      for (final f in p.files) {
        byKey[f.key] = (f, p);
        byName.putIfAbsent(f.name, () => (f, p));
      }
    }
    (CardFile, CardPhoto)? find(String keyOrName) =>
        byKey[keyOrName] ?? byName[keyOrName];
    String nameOf(String key) => key.substring(key.lastIndexOf('/') + 1);

    // One file at a time: the snapshot's file in flight.
    final inProgress = <DownloadRow>[];
    final moving = <String>{};
    if (s.serviceRunning && s.activeFile.isNotEmpty) {
      final found = find(s.activeFile);
      moving.add(found?.$1.key ?? s.activeFile);
      inProgress.add(
        DownloadRow(
          key: found?.$1.key ?? s.activeFile,
          name: s.activeFile,
          sizeBytes: found?.$1.sizeBytes ?? 0,
          progress: s.progress.clamp(0.0, 1.0),
          photo: found?.$2,
        ),
      );
    }
    final waitingFiles =
        [
          for (final p in card)
            for (final f in p.files)
              if (f.requested &&
                  !f.downloaded &&
                  f.onCard &&
                  !moving.contains(f.key))
                (f, p),
        ]..sort((a, b) {
          if (a.$1.urgent != b.$1.urgent) return a.$1.urgent ? -1 : 1;
          return a.$1.key.compareTo(b.$1.key);
        });
    final failed = <DownloadRow>[];
    for (final k in s.cardFailed) {
      final found = find(k);
      if (found == null) {
        failed.add(DownloadRow(key: k, name: nameOf(k), sizeBytes: 0));
        continue;
      }
      final (f, p) = found;
      // Asked for again, or on the phone after all: no longer "not arrived".
      if (f.downloaded || f.requested) continue;
      failed.add(
        DownloadRow(key: f.key, name: f.name, sizeBytes: f.sizeBytes, photo: p),
      );
    }
    return DownloadLists(
      inProgress: inProgress,
      waiting: [
        for (final (f, p) in waitingFiles)
          DownloadRow(
            key: f.key,
            name: f.name,
            sizeBytes: f.sizeBytes,
            upNext: f.urgent,
            photo: p,
          ),
      ],
      failed: failed,
    );
  }
}

/// The full files on their way, one batch: those asked for on the card
/// ("Download all", photos asked for alone), whichever way they come; or,
/// with a service that keeps no card, the camera queue's session.
class BatchProgress {
  const BatchProgress({
    required this.done,
    required this.total,
    required this.bytesDone,
    required this.bytesLeft,
    required this.bytesPerSec,
    this.paused = false,
    this.canPause = true,
  });

  final int done;
  final int total;
  final int bytesDone;
  final int bytesLeft;

  /// Measured speed (the batch's, else the phone's kept one); 0 unknown.
  final double bytesPerSec;

  /// Paused: the files in flight finish, nothing more starts.
  final bool paused;

  /// Pause and Cancel act on it (the card's files asked for).
  final bool canPause;

  int get left => total - done;

  double get fraction {
    final all = bytesDone + bytesLeft;
    if (all > 0) return (bytesDone / all).clamp(0.0, 1.0);
    return total > 0 ? (done / total).clamp(0.0, 1.0) : 0.0;
  }

  /// Time left at the measured speed; null while unknown or paused.
  Duration? get eta => bytesPerSec > 0 && bytesLeft > 0 && !paused
      ? Duration(seconds: (bytesLeft / bytesPerSec).ceil())
      : null;

  /// The batch now, or null when nothing is on its way.
  static BatchProgress? of(SyncSnapshot s) {
    final c = s.cardSync;
    if (c.downloading) {
      return BatchProgress(
        done: c.filesDone,
        total: c.filesDone + c.filesLeft,
        bytesDone: c.bytesDone,
        bytesLeft: c.bytesLeft,
        bytesPerSec: c.rateBytesPerSec > 0 ? c.rateBytesPerSec : s.measuredRate,
        paused: s.downloadsPaused,
      );
    }
    final live = s.live;
    if (s.serviceRunning && s.catalog == null && live.active) {
      return BatchProgress(
        done: live.filesDone,
        total: live.filesTotal,
        bytesDone: live.bytesDone,
        bytesLeft: live.bytesRemaining,
        bytesPerSec: live.rateBytesPerSec,
        canPause: false,
      );
    }
    return null;
  }
}
