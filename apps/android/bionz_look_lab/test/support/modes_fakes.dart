// A sync bridge that knows the camera's card (sync modes): its files as the
// phone's ledger keeps them, the downloads asked for, Pause, and previews
// drawn from the synthetic sample photos (TEST ASSET).
import 'dart:io';
import 'dart:typed_data';

import 'package:bionz_look_lab/models/card_models.dart';
import 'package:bionz_look_lab/models/look_models.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/services/sync_bridge.dart';

import 'setup_fakes.dart';

const mb = 1024 * 1024;

const _samples = [
  'night_street',
  'dusk_sea',
  'fog_forest',
  'facade',
  'dune',
  'window_plant',
  'ridges',
  'snow_tree',
];

/// A synthetic sample photo for frame [n].
Uint8List samplePhoto(int n) => File(
  'test/assets/sample_photos/test_asset_${_samples[n % _samples.length]}.jpg',
).readAsBytesSync();

// 28 and 29 Nov 2025 at noon UTC: the same days from UTC-11 to UTC+11.
const _day1 = 1764331200;
const _day2 = 1764417600;

CardFile cardFile(
  int n,
  String ext, {
  bool baseline = true,
  bool preview = true,
  bool downloaded = false,
  bool requested = false,
  bool urgent = false,
  bool? protected = false,
  int? date,
  bool queued = false,
  String? phoneName,
}) => CardFile(
  folder: '100MSDCF',
  name: 'DSC0$n.$ext',
  ext: ext,
  sizeBytes: ext == 'ARW' ? 24 * mb : 9 * mb,
  date: date ?? (n >= 1847 ? _day2 : _day1),
  baseline: baseline,
  preview: preview,
  downloaded: downloaded,
  requested: requested,
  urgent: urgent,
  protected: protected,
  queued: queued,
  phoneName: phoneName,
);

/// The card of the sample camera: new shots on the camera, a RAW+JPG pair,
/// one asked for, a protected JPG, older photos already on the phone.
List<CardFile> sampleCard() => [
  cardFile(1850, 'ARW', baseline: false),
  cardFile(1850, 'JPG', baseline: false),
  cardFile(1849, 'ARW', baseline: false, requested: true),
  cardFile(1848, 'JPG', protected: true),
  cardFile(1847, 'ARW'),
  cardFile(1847, 'JPG'),
  cardFile(1846, 'JPG', preview: false),
  cardFile(1845, 'ARW'),
  cardFile(1844, 'ARW', downloaded: true),
  cardFile(1843, 'ARW', downloaded: true, preview: false),
  cardFile(1842, 'ARW', downloaded: true),
];

/// The sample card during "Download all": DSC01849's RAW arriving (one
/// file at a time: [arriving]), the RAW of DSC01850 asked for alone (up
/// next), the others waiting.
List<CardFile> downloadingCard() => [
  cardFile(1850, 'ARW', baseline: false, requested: true, urgent: true),
  cardFile(1850, 'JPG', baseline: false),
  cardFile(1849, 'ARW', baseline: false, requested: true),
  cardFile(1848, 'JPG', protected: true, requested: true),
  cardFile(1847, 'ARW', requested: true),
  cardFile(1847, 'JPG', requested: true),
  cardFile(1846, 'JPG', preview: false, requested: true),
  cardFile(1845, 'ARW', requested: true),
  cardFile(1844, 'ARW', downloaded: true),
  cardFile(1843, 'ARW', downloaded: true, preview: false),
  cardFile(1842, 'ARW', downloaded: true),
];

/// The sample camera's own photos on the phone, with their card folder.
List<SyncedFile> sampleOnPhone() => [
  for (final (i, n) in [1844, 1843, 1842].indexed)
    SyncedFile(
      cameraId: 'a6c5b626',
      dcfName: 'DSC0$n.ARW',
      seqId: n,
      sizeBytes: 24 * mb,
      crc32Hex: '9f3a61c$i',
      localPath: 'DCIM/BionzLookLab/DSC0$n.ARW',
      syncedAtMs: 1764417600000 - i * 26000,
      folder: '100MSDCF',
    ),
];

/// Connected, with a catalog: the card's previews coming; with
/// [downloading], "Download all files" on its way (3 of 9 done).
SyncSnapshot modesSnapshot({
  bool connected = true,
  bool paused = false,
  bool catalog = true,
  bool downloading = false,
  String lastError = '',
  List<String> failed = const [],
  int? movedAtMs,
  LiveSession live = const LiveSession(),
  String activeFile = '',
  double progress = 0,
  int queueLen = 0,
  CardSyncProgress? cardSync,
  int cardCheckedAtMs = 0,
  int cardGone = 0,
}) => SyncSnapshot(
  serviceRunning: true,
  connectionState: connected ? 'Connected' : 'Waiting (4000 ms)',
  cameraId: 'a6c5b626',
  powerState: 'ACTIVE',
  chanspec: 'Ch 36 (80 MHz)',
  syncedCount: 3,
  recentFiles: sampleOnPhone(),
  catalog: catalog,
  downloadsPaused: paused,
  measuredRate: 2.7 * mb,
  lastError: lastError,
  cardFailed: failed,
  movedAtMs: movedAtMs,
  live: live,
  activeFile: activeFile,
  progress: progress,
  queueLen: queueLen,
  cardCheckedAtMs: cardCheckedAtMs,
  cardGone: cardGone,
  cardSync:
      cardSync ??
      CardSyncProgress(
        previewsLeft: downloading ? 0 : 3,
        filesLeft: downloading ? 6 : 0,
        bytesLeft: downloading ? 105 * mb : 0,
        filesDone: downloading ? 3 : 0,
        bytesDone: downloading ? 72 * mb : 0,
        paused: paused,
      ),
);

class ModesSyncBridge extends SetupSyncBridge implements CardSyncing {
  ModesSyncBridge({SyncSnapshot? snapshot, List<CardFile>? card})
    : snapshot = snapshot ?? modesSnapshot(),
      card = card ?? sampleCard();

  SyncSnapshot snapshot;
  List<CardFile> card;

  /// Each request: its keys, and whether it was one photo (urgent).
  final List<(List<String>, bool)> asked = [];
  final List<bool> pauses = [];
  int cancels = 0;

  @override
  Future<SyncSnapshot> getSnapshot() async => snapshot;

  @override
  Future<List<SyncedFile>?> getRecentFiles({
    String? cameraId,
    int limit = 50,
  }) async => snapshot.recentFiles;

  @override
  Future<Uint8List?> loadPhotoThumbnail(String dcfName) async =>
      samplePhoto(int.tryParse(dcfName.substring(3, 8)) ?? 0);

  @override
  Future<List<CardFile>?> getCardFiles(String cameraId) async =>
      cameraId == snapshot.cameraId ? card : const [];

  @override
  Future<int> requestCardFiles(
    String cameraId,
    List<String> keys, {
    bool urgent = true,
  }) async {
    asked.add((keys, urgent));
    return keys.length;
  }

  @override
  Future<int> cancelCardRequests(String cameraId) async {
    cancels++;
    return 0;
  }

  @override
  Future<bool> setSyncPaused(bool paused) async {
    pauses.add(paused);
    return paused;
  }

  /// The editor on a card photo's preview ("100MSDCF/DSC01850.ARW"): the
  /// sample photo of that frame, as the native preview would decode it.
  static int _frame(String key) =>
      int.tryParse(key.substring(key.lastIndexOf('/') + 4).substring(0, 5)) ??
      0;

  @override
  Future<Uint8List?> renderPhotoPreview(String d, LookPreset p) async =>
      samplePhoto(_frame(d));

  @override
  Future<PreviewRenderResult?> renderPhotoPreviewWithHistogram(
    String d,
    LookPreset p,
  ) async => PreviewRenderResult(
    jpegBytes: samplePhoto(_frame(d)),
    histogram: HistogramData(
      r: List.generate(64, (i) => (i * 3) % 200),
      g: List.generate(64, (i) => (i * 5) % 220),
      b: List.generate(64, (i) => (i * 2) % 180),
      l: List.generate(64, (i) => (i * 4) % 210),
    ),
  );

  @override
  Future<Uint8List?> loadCardPreview(
    String cameraId,
    CardFile file, {
    int maxDim = 360,
  }) async =>
      file.preview ? samplePhoto(int.parse(file.name.substring(3, 8))) : null;
}

/// DSC01849's RAW arriving, 62 % of it on the phone: the snapshot's file
/// in flight (the camera sends one file at a time).
SyncSnapshot arriving({bool paused = false}) => modesSnapshot(
  downloading: true,
  paused: paused,
  activeFile: 'DSC01849.ARW',
  progress: 0.62,
);
