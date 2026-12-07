import 'sync_models.dart';

/// One file of the camera's card, as the phone's ledger knows it
/// (CardLedger.kt): seen in the camera's catalog, its preview kept on the
/// phone or not, its full file on the phone or not.
class CardFile {
  const CardFile({
    required this.folder,
    required this.name,
    required this.sizeBytes,
    String? ext,
    this.date = 0,
    this.protected,
    this.baseline = false,
    this.onCard = true,
    this.preview = false,
    this.downloaded = false,
    this.requested = false,
    this.urgent = false,
    this.queued = false,
    this.phoneName,
  }) : ext = ext ?? '';

  final String folder;
  final String name;
  final String ext;
  final int sizeBytes;

  /// The file's date: the camera's clock time (it has no zone) counted as
  /// UTC, in seconds (milliseconds when that large); 0 when it does not say.
  final int date;

  /// null when the camera does not say.
  final bool? protected;

  /// On the card when the phone first met the camera: not a new photo.
  final bool baseline;

  /// Still on the card at the last look.
  final bool onCard;

  /// Its preview is on the phone (shown with the camera off).
  final bool preview;

  /// The full file is on the phone.
  final bool downloaded;

  /// Its full file is asked for, not on the phone yet.
  final bool requested;

  /// Asked for on its own (a download from its sheet, an export): first,
  /// never held by Pause. false within "Download all files".
  final bool urgent;

  /// The camera's queue lists it now. A camera without a catalog can send
  /// only those (by their place in its queue); with a catalog, any file.
  final bool queued;

  /// The name its copy on the phone was saved under ("DSC00001.ARW", or
  /// "DSC00001 (102).ARW"); null when the phone has none.
  final String? phoneName;

  /// The camera file it is (see [cameraFileKey]).
  String get key => cameraFileKey(folder, name);

  /// The photo it belongs to: a RAW+JPG pair shares one.
  String get photoKey => cameraFileKey(folder, _stem(name));

  bool get isRaw => name.toUpperCase().endsWith('.ARW');

  bool get isJpeg {
    final n = name.toUpperCase();
    return n.endsWith('.JPG') || n.endsWith('.JPEG');
  }

  /// [date] as the camera's clock showed it (its day is the camera's day,
  /// wherever the phone is); null when unknown.
  DateTime? get time {
    if (date <= 0) return null;
    final ms = date > 100000000000 ? date : date * 1000;
    final t = DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true);
    return DateTime(t.year, t.month, t.day, t.hour, t.minute, t.second);
  }

  factory CardFile.fromMap(Map<dynamic, dynamic> map) => CardFile(
    folder: (map['folder'] as String?) ?? '',
    name: (map['name'] as String?) ?? '',
    ext: map['ext'] as String?,
    sizeBytes: (map['sizeBytes'] as num?)?.toInt() ?? 0,
    date: (map['date'] as num?)?.toInt() ?? 0,
    protected: map['protected'] as bool?,
    baseline: (map['baseline'] as bool?) ?? false,
    onCard: (map['onCard'] as bool?) ?? true,
    preview: (map['preview'] as bool?) ?? false,
    downloaded: (map['downloaded'] as bool?) ?? false,
    requested: (map['requested'] as bool?) ?? false,
    urgent: (map['urgent'] as bool?) ?? false,
    queued: (map['queued'] as bool?) ?? false,
    phoneName: map['phoneName'] as String?,
  );

  static List<CardFile> listFrom(dynamic raw) {
    if (raw is! List) return const [];
    return raw
        .whereType<Map<dynamic, dynamic>>()
        .map(CardFile.fromMap)
        .where((f) => f.name.isNotEmpty)
        .toList(growable: false);
  }

  static String _stem(String name) {
    final dot = name.lastIndexOf('.');
    return dot <= 0 ? name : name.substring(0, dot);
  }
}

/// Which files of a photo to download: the JPG, the RAW, or both of a pair.
enum CardPick { jpeg, raw, both }

/// One photo of the card: a single file, or a RAW+JPG pair shown once.
class CardPhoto {
  CardPhoto(this.key, List<CardFile> files)
    : files = List.unmodifiable(
        [...files]..sort((a, b) => (b.isRaw ? 1 : 0) - (a.isRaw ? 1 : 0)),
      );

  /// "100MSDCF/DSC00001": the folder and the name without its extension.
  final String key;

  /// The RAW first.
  final List<CardFile> files;

  CardFile? get raw => _first((f) => f.isRaw);
  CardFile? get jpeg => _first((f) => f.isJpeg);

  CardFile? _first(bool Function(CardFile) test) {
    for (final f in files) {
      if (test(f)) return f;
    }
    return null;
  }

  bool get isPair => raw != null && jpeg != null;

  /// A file of it is on the phone.
  bool get onPhone => files.any((f) => f.downloaded);

  /// Every file of it is on the phone.
  bool get allOnPhone => files.every((f) => f.downloaded);

  /// Still on the card.
  bool get onCamera => files.any((f) => f.onCard);

  /// A file of it is asked for and still to come.
  bool get requested => files.any((f) => f.requested && !f.downloaded);

  /// Its file whose copy is on the phone (the RAW first); null when none.
  CardFile? get phoneCopy =>
      _first((f) => f.downloaded && (f.phoneName?.isNotEmpty ?? false));

  /// What a camera without a catalog can send of it: the files its queue
  /// lists, with those already on the phone (a pair stays a pair).
  CardPhoto get inQueue => CardPhoto(key, [
    for (final f in files)
      if (f.queued || f.downloaded) f,
  ]);

  /// What can be downloaded of it now: with a camera without a catalog
  /// ([queueOnly]), [inQueue]; otherwise all of it.
  CardPhoto sendable({required bool queueOnly}) => queueOnly ? inQueue : this;

  /// Something of it is still to download, and none of that is in the
  /// camera's queue: a camera without a catalog cannot send it.
  bool get outOfQueue =>
      filesFor(CardPick.both).isNotEmpty &&
      inQueue.filesFor(CardPick.both).isEmpty;

  /// The file whose preview the phone keeps (the RAW's first); null when none.
  CardFile? get previewFile => _first((f) => f.preview);

  /// Its only preview is a JPG's: the camera has just the EXIF thumbnail
  /// of a JPG (about 160x120), shown as small, never blown up.
  bool get smallPreview => previewFile?.isJpeg ?? false;

  /// The camera says it is protected; null when the camera does not say.
  bool? get protected {
    if (files.any((f) => f.protected == true)) return true;
    if (files.every((f) => f.protected == null)) return null;
    return false;
  }

  /// The newest date of its files; null when unknown.
  DateTime? get time {
    DateTime? best;
    for (final f in files) {
      final t = f.time;
      if (t != null && (best == null || t.isAfter(best))) best = t;
    }
    return best;
  }

  /// Its name to show: "DSC00001".
  String get stem => key.substring(key.lastIndexOf('/') + 1);

  /// The files [pick] stands for, those not on the phone yet. A photo with
  /// one file gives it whatever the pick.
  List<CardFile> filesFor(CardPick pick) {
    final List<CardFile> chosen;
    if (!isPair) {
      chosen = files;
    } else {
      chosen = switch (pick) {
        CardPick.jpeg => [jpeg!],
        CardPick.raw => [raw!],
        CardPick.both => files,
      };
    }
    return chosen.where((f) => !f.downloaded && f.onCard).toList();
  }

  int bytesFor(CardPick pick) =>
      filesFor(pick).fold(0, (n, f) => n + f.sizeBytes);

  /// The card's photos, newest first (by folder and number).
  static List<CardPhoto> group(Iterable<CardFile> files) {
    final byKey = <String, List<CardFile>>{};
    for (final f in files) {
      byKey.putIfAbsent(f.photoKey, () => []).add(f);
    }
    final keys = byKey.keys.toList()..sort((a, b) => b.compareTo(a));
    return [for (final k in keys) CardPhoto(k, byKey[k]!)];
  }
}

/// RAW or JPG in the gallery's filter.
enum CardKind { all, raw, jpeg }

/// The gallery's filters for the card's photos: "not on the phone yet",
/// RAW or JPG, one day, protected (only when the camera says).
class CardFilter {
  const CardFilter({
    this.notOnPhone = false,
    this.kind = CardKind.all,
    this.day,
    this.protectedOnly = false,
  });

  final bool notOnPhone;
  final CardKind kind;

  /// A day (its date at midnight); null for every day.
  final DateTime? day;
  final bool protectedOnly;

  bool get isEmpty =>
      !notOnPhone && kind == CardKind.all && day == null && !protectedOnly;

  CardFilter copyWith({
    bool? notOnPhone,
    CardKind? kind,
    DateTime? day,
    bool clearDay = false,
    bool? protectedOnly,
  }) => CardFilter(
    notOnPhone: notOnPhone ?? this.notOnPhone,
    kind: kind ?? this.kind,
    day: clearDay ? null : (day ?? this.day),
    protectedOnly: protectedOnly ?? this.protectedOnly,
  );

  bool accepts(CardPhoto p) {
    if (notOnPhone && p.onPhone) return false;
    if (kind == CardKind.raw && p.raw == null) return false;
    if (kind == CardKind.jpeg && p.jpeg == null) return false;
    if (protectedOnly && p.protected != true) return false;
    final d = day;
    if (d != null) {
      final t = p.time;
      if (t == null || !_sameDay(t, d)) return false;
    }
    return true;
  }

  List<CardPhoto> apply(Iterable<CardPhoto> photos) =>
      photos.where(accepts).toList(growable: false);

  static bool _sameDay(DateTime a, DateTime b) =>
      a.year == b.year && a.month == b.month && a.day == b.day;

  /// The days the photos were taken on, newest first.
  static List<DateTime> daysOf(Iterable<CardPhoto> photos) {
    final days = <DateTime>{};
    for (final p in photos) {
      final t = p.time;
      if (t != null) days.add(DateTime(t.year, t.month, t.day));
    }
    return days.toList()..sort((a, b) => b.compareTo(a));
  }

  /// The camera says which photos are protected.
  static bool protectionKnown(Iterable<CardPhoto> photos) =>
      photos.any((p) => p.protected != null);
}

/// Size and time of a download before it starts. [seconds] is null while
/// the phone has not measured its speed yet.
class TransferEstimate {
  const TransferEstimate(this.files, this.bytes, this.seconds);

  final int files;
  final int bytes;
  final int? seconds;

  /// [files] at the phone's measured speed ([bytesPerSec], 0 when unknown).
  factory TransferEstimate.of(List<CardFile> files, double bytesPerSec) {
    final bytes = files.fold<int>(0, (n, f) => n + f.sizeBytes);
    return TransferEstimate(
      files.length,
      bytes,
      bytesPerSec > 0 ? (bytes / bytesPerSec).ceil() : null,
    );
  }

  Duration? get duration =>
      seconds == null ? null : Duration(seconds: seconds!);
}

/// What the camera's card pass is doing (snapshot "cardSync"): the card's
/// previews still to come, and the full files asked for.
class CardSyncProgress {
  const CardSyncProgress({
    this.previewsDone = 0,
    this.previewsLeft = 0,
    this.filesDone = 0,
    this.filesLeft = 0,
    this.bytesDone = 0,
    this.bytesLeft = 0,
    this.rateBytesPerSec = 0,
    this.paused = false,
    this.current = '',
    this.previewsTotal = 0,
    this.reading = false,
    this.found = 0,
  });

  final int previewsDone;
  final int previewsLeft;

  /// The card's photos (a RAW+JPG pair is one); 0 when the service does
  /// not say. Previews done: [previewsTotal] - [previewsLeft].
  final int previewsTotal;

  /// The card's list of photos is being read from the camera, page by
  /// page: the gallery still grows.
  final bool reading;

  /// Photos the read in progress has found so far.
  final int found;

  /// Full files of this sync already on the phone, and those still asked for.
  final int filesDone;
  final int filesLeft;
  final int bytesDone;
  final int bytesLeft;
  final double rateBytesPerSec;

  /// The full-file downloads are paused.
  final bool paused;

  /// The card file arriving now; "" when none.
  final String current;

  /// Full files are on their way (or paused).
  bool get downloading => filesLeft > 0;

  /// Something of the card is on its way, or waits (paused).
  bool get active => filesLeft > 0 || previewsLeft > 0 || reading;

  factory CardSyncProgress.fromMap(Map<dynamic, dynamic> map) {
    int i(String k) => (map[k] as num?)?.toInt() ?? 0;
    return CardSyncProgress(
      previewsDone: i('previewsDone'),
      previewsLeft: i('previewsLeft'),
      filesDone: i('filesDone'),
      filesLeft: i('filesLeft'),
      bytesDone: i('bytesDone'),
      bytesLeft: i('bytesLeft'),
      rateBytesPerSec: (map['rateBytesPerSec'] as num?)?.toDouble() ?? 0,
      paused: (map['paused'] as bool?) ?? false,
      current: (map['current'] as String?) ?? '',
      previewsTotal: i('previewsTotal'),
      reading: (map['reading'] as bool?) ?? false,
      found: i('found'),
    );
  }
}
