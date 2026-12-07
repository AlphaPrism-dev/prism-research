import 'package:flutter/services.dart';

import '../models/card_models.dart';
import '../models/look_models.dart';
import '../models/sync_models.dart';
import 'camera_wifi.dart';
import 'connection_test.dart';

abstract class SyncBridge {
  Stream<SyncSnapshot> get events;
  Future<SyncSnapshot> getSnapshot();
  Future<SyncConfig> getConfig();
  Future<SyncConfig> saveConfig(SyncConfig config);
  Future<void> startService();
  Future<void> stopService();
  Future<void> syncNow();

  /// "Get it now" on a camera tile: that photo goes first. [fileKey] is
  /// the tile's [CameraQueueItem.key] (folder and name).
  Future<void> getItNow(String fileKey);

  Future<bool> isIgnoringBatteryOptimizations();
  Future<void> requestBatteryOptimizationExemption();
  Future<void> openWifiSettings();
  Future<void> clearLogs();

  Future<LookCatalog> getLookCatalog();
  Future<LookCatalog> saveLookPreset(LookPreset preset);
  Future<LookCatalog> deleteLookPreset(String id);
  Future<LookCatalog> setAutoApplyPreset(String? id);
  Future<Uint8List?> loadPhotoThumbnail(String dcfName);
  Future<Uint8List?> renderPhotoPreview(String dcfName, LookPreset preset);
  Future<PreviewRenderResult?> renderPhotoPreviewWithHistogram(
    String dcfName,
    LookPreset preset,
  );
  Future<RawEditorSession?> loadRawEditorSession(String dcfName);
  Future<Set<String>> getGradedPhotos();
  Future<LookExportResult> exportGradedPhoto(String dcfName, LookPreset preset);

  /// Cameras the app keeps photos for, most recent first.
  Future<List<CameraHistory>> getCameraHistory();

  /// The newest listed photos of one camera, or of every camera when
  /// [cameraId] is null. Null when the platform cannot answer.
  Future<List<SyncedFile>?> getRecentFiles({String? cameraId, int limit = 50});

  /// Hides one camera's photos from the app's lists. The app still knows
  /// they were received; files stay in the gallery.
  Future<List<CameraHistory>> forgetCamera(String cameraId);

  /// Hides every camera's photos from the app's lists.
  Future<List<CameraHistory>> clearSyncHistory();
}

/// The camera's card through its catalog: the phone's record of its files,
/// full files asked for, Pause and Cancel of "Download all files", and the
/// kept previews. A bridge without it (tests, older hosts) shows the sync
/// before catalogs.
abstract class CardSyncing {
  /// Every file the phone knows of [cameraId]'s card; null when the
  /// platform cannot answer.
  Future<List<CardFile>?> getCardFiles(String cameraId);

  /// Asks for the full files of these card files ([CardFile.key]); the sync
  /// starts if it is off. [urgent]: one photo (first, never paused);
  /// otherwise "Download all files". Returns how many are now asked for.
  Future<int> requestCardFiles(
    String cameraId,
    List<String> keys, {
    bool urgent = true,
  });

  /// Cancel: drops every file still asked for; what came stays.
  Future<int> cancelCardRequests(String cameraId);

  /// Pause (true) or Resume (false) "Download all files"; returns the state.
  Future<bool> setSyncPaused(bool paused);

  /// A card file's kept preview, at most [maxDim] on its long side; null
  /// when the phone does not keep one.
  Future<Uint8List?> loadCardPreview(
    String cameraId,
    CardFile file, {
    int maxDim = 360,
  });
}

class BleCameraCandidate {
  const BleCameraCandidate({
    required this.name,
    required this.address,
    required this.rssi,
    required this.bonded,
    required this.hasService,
  });

  final String name;
  final String address;
  final int rssi;
  final bool bonded;
  final bool hasService;

  factory BleCameraCandidate.fromMap(Map<dynamic, dynamic> map) {
    return BleCameraCandidate(
      name: (map['name'] as String?) ?? '',
      address: (map['address'] as String?) ?? '',
      rssi: (map['rssi'] as num?)?.toInt() ?? 0,
      bonded: (map['bonded'] as bool?) ?? false,
      hasService: (map['hasService'] as bool?) ?? false,
    );
  }
}

class BleProvisionResult {
  const BleProvisionResult({
    required this.ok,
    required this.mode,
    required this.ip,
    required this.port,
    required this.ssid,
    required this.state,
    this.error = '',
  });

  final bool ok;
  final String mode;
  final String ip;
  final int port;
  final String ssid;
  final String state;
  final String error;

  factory BleProvisionResult.fromMap(Map<dynamic, dynamic> map) {
    return BleProvisionResult(
      ok: (map['ok'] as bool?) ?? false,
      mode: (map['mode'] as String?) ?? 'ap',
      ip: (map['ip'] as String?) ?? '',
      port: (map['port'] as num?)?.toInt() ?? 8765,
      ssid: (map['ssid'] as String?) ?? '',
      state: (map['state'] as String?) ?? '',
      error: (map['error'] as String?) ?? '',
    );
  }
}

class DiscoveredCamera {
  const DiscoveredCamera({
    required this.ip,
    required this.port,
    required this.mode,
    required this.ssid,
    required this.cameraId,
  });

  final String ip;
  final int port;
  final String mode;
  final String ssid;
  final String cameraId;

  factory DiscoveredCamera.fromMap(Map<dynamic, dynamic> map) {
    return DiscoveredCamera(
      ip: (map['ip'] as String?) ?? '',
      port: (map['port'] as num?)?.toInt() ?? 8765,
      mode: (map['mode'] as String?) ?? 'sta',
      ssid: (map['ssid'] as String?) ?? '',
      cameraId: (map['cameraId'] as String?) ?? '',
    );
  }
}

abstract interface class BleProvisioning {
  Future<List<BleCameraCandidate>> bleScanCameras();
  Future<BleProvisionResult> bleSendWifiCredentials({
    required String address,
    required String mode,
    required String ssid,
    required String psk,
  });
  Future<List<DiscoveredCamera>> discoverCameraOnLan();
  Future<Map<String, String>> getCurrentWifiInfo();
  Future<void> saveWifiCredential(String ssid, String psk);
}

class PlatformSyncBridge
    implements
        SyncBridge,
        CameraWifiJoining,
        ConnectionTesting,
        CardSyncing,
        BleProvisioning {
  static const MethodChannel _method = MethodChannel('com.bionz.looklab/sync');
  static const EventChannel _event = EventChannel('com.bionz.looklab/events');

  // Each EventChannel.receiveBroadcastStream() call installs its own native
  // stream handler, replacing the one installed by the previous call, and
  // cancelling a stream clears the native sink. Several consumers (home screen,
  // details sheet, editor) therefore must share this single cached stream, whose
  // underlying broadcast controller listens natively once and cancels only when
  // the last listener leaves.
  late final Stream<SyncSnapshot> _events = _event
      .receiveBroadcastStream()
      .map((dynamic raw) {
        if (raw is Map) {
          return SyncSnapshot.fromMap(raw);
        }
        return const SyncSnapshot();
      })
      .handleError((Object _) {
        // Ignored in headless test environments.
      });

  @override
  Stream<SyncSnapshot> get events => _events;

  @override
  Future<SyncSnapshot> getSnapshot() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('getSnapshot');
      if (raw is Map) return SyncSnapshot.fromMap(raw);
    } on MissingPluginException {
      // Host widget tests do not attach the Android service.
    }
    return const SyncSnapshot();
  }

  @override
  Future<SyncConfig> getConfig() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('getConfig');
      if (raw is Map) return SyncConfig.fromMap(raw);
    } on MissingPluginException {
      // Fallback defaults for widget tests.
    }
    return const SyncConfig();
  }

  @override
  Future<SyncConfig> saveConfig(SyncConfig config) async {
    try {
      final raw = await _method.invokeMethod<dynamic>(
        'saveConfig',
        config.toMap(),
      );
      if (raw is Map) return SyncConfig.fromMap(raw);
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return config;
  }

  Future<void> _invokeVoid(String method) async {
    try {
      await _method.invokeMethod<void>(method);
    } on MissingPluginException {
      // No-op in headless widget tests without Android host bindings.
    }
  }

  @override
  Future<void> startService() => _invokeVoid('startService');

  @override
  Future<List<BleCameraCandidate>> bleScanCameras() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('bleScanCameras');
      if (raw is List) {
        return raw
            .whereType<Map<dynamic, dynamic>>()
            .map(BleCameraCandidate.fromMap)
            .toList(growable: false);
      }
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return const [];
  }

  @override
  Future<BleProvisionResult> bleSendWifiCredentials({
    required String address,
    required String mode,
    required String ssid,
    required String psk,
  }) async {
    try {
      final raw = await _method.invokeMethod<dynamic>('bleSendWifiCredentials', {
        'address': address,
        'mode': mode,
        'ssid': ssid,
        'psk': psk,
      });
      if (raw is Map) return BleProvisionResult.fromMap(raw);
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return const BleProvisionResult(
      ok: false,
      mode: 'sta',
      ip: '',
      port: 8765,
      ssid: '',
      state: 'UNSUPPORTED',
      error: 'BLE provisioning unavailable',
    );
  }

  @override
  Future<List<DiscoveredCamera>> discoverCameraOnLan() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('discoverCameraOnLan');
      if (raw is List) {
        return raw
            .whereType<Map<dynamic, dynamic>>()
            .map(DiscoveredCamera.fromMap)
            .toList(growable: false);
      }
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return const [];
  }

  @override
  Future<void> stopService() => _invokeVoid('stopService');

  @override
  Future<void> syncNow() => _invokeVoid('syncNow');

  @override
  Future<void> getItNow(String fileKey) async {
    try {
      await _method.invokeMethod<void>('getItNow', {'dcfName': fileKey});
    } on MissingPluginException {
      // No-op in headless widget tests without Android host bindings.
    }
  }

  @override
  Future<bool> isIgnoringBatteryOptimizations() async {
    try {
      return await _method.invokeMethod<bool>(
            'isIgnoringBatteryOptimizations',
          ) ??
          true;
    } on MissingPluginException {
      return true;
    }
  }

  @override
  Future<void> requestBatteryOptimizationExemption() =>
      _invokeVoid('requestBatteryOptimizationExemption');

  @override
  Future<void> openWifiSettings() => _invokeVoid('openWifiSettings');

  @override
  Future<void> joinCameraWifi() => _invokeVoid('joinCameraWifi');

  @override
  Future<void> openWifiPanel() => _invokeVoid('openWifiPanel');

  @override
  Future<void> clearLogs() => _invokeVoid('clearLogs');

  @override
  Future<LookCatalog> getLookCatalog() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('getLookCatalog');
      if (raw is Map) return LookCatalog.fromMap(raw);
    } on MissingPluginException {
      // Fallback catalog for headless widget tests.
    }
    return LookCatalog.fallbackDefaults();
  }

  @override
  Future<LookCatalog> saveLookPreset(LookPreset preset) async {
    try {
      final raw = await _method.invokeMethod<dynamic>(
        'saveLookPreset',
        preset.toMap(),
      );
      if (raw is Map) return LookCatalog.fromMap(raw);
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return LookCatalog.fallbackDefaults();
  }

  @override
  Future<LookCatalog> deleteLookPreset(String id) async {
    try {
      final raw = await _method.invokeMethod<dynamic>('deleteLookPreset', {
        'id': id,
      });
      if (raw is Map) return LookCatalog.fromMap(raw);
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return LookCatalog.fallbackDefaults();
  }

  @override
  Future<LookCatalog> setAutoApplyPreset(String? id) async {
    try {
      final raw = await _method.invokeMethod<dynamic>('setAutoApplyPreset', {
        'id': id,
      });
      if (raw is Map) return LookCatalog.fromMap(raw);
    } on MissingPluginException {
      // No-op in headless widget tests.
    }
    return LookCatalog.fallbackDefaults();
  }

  @override
  Future<Uint8List?> loadPhotoThumbnail(String dcfName) async {
    try {
      return await _method.invokeMethod<Uint8List>('loadPhotoThumbnail', {
        'dcfName': dcfName,
      });
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<Uint8List?> renderPhotoPreview(
    String dcfName,
    LookPreset preset,
  ) async {
    try {
      return await _method.invokeMethod<Uint8List>('renderPhotoPreview', {
        'dcfName': dcfName,
        'preset': preset.toMap(),
      });
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<PreviewRenderResult?> renderPhotoPreviewWithHistogram(
    String dcfName,
    LookPreset preset,
  ) async {
    try {
      final raw = await _method.invokeMethod<dynamic>(
        'renderPhotoPreviewWithHistogram',
        {'dcfName': dcfName, 'preset': preset.toMap()},
      );
      if (raw is Map) {
        final jpeg = raw['jpeg'];
        if (jpeg is Uint8List) {
          return PreviewRenderResult(
            jpegBytes: jpeg,
            histogram: HistogramData.fromMap(raw),
          );
        }
      }
    } on MissingPluginException {
      return null;
    }
    return null;
  }

  @override
  Future<RawEditorSession?> loadRawEditorSession(String dcfName) async {
    try {
      final raw = await _method.invokeMethod<dynamic>('loadRawEditorSession', {
        'dcfName': dcfName,
      });
      if (raw is Map) {
        return RawEditorSession.fromMap(raw);
      }
    } on MissingPluginException {
      return null;
    }
    return null;
  }

  @override
  Future<Set<String>> getGradedPhotos() async {
    try {
      final raw = await _method.invokeMethod<dynamic>('getGradedPhotos');
      if (raw is List) {
        return raw.map((e) => e.toString()).toSet();
      }
    } on MissingPluginException {
      return const {};
    }
    return const {};
  }

  @override
  Future<LookExportResult> exportGradedPhoto(
    String dcfName,
    LookPreset preset,
  ) async {
    try {
      final raw = await _method.invokeMethod<dynamic>('exportGradedPhoto', {
        'dcfName': dcfName,
        'preset': preset.toMap(),
      });
      if (raw is Map) return LookExportResult.fromMap(raw);
    } on MissingPluginException {
      return const LookExportResult(localPath: '', elapsedMs: 0);
    }
    return const LookExportResult(localPath: '', elapsedMs: 0);
  }

  @override
  Future<List<CameraHistory>> getCameraHistory() async {
    try {
      return CameraHistory.listFrom(
        await _method.invokeMethod<dynamic>('getCameraHistory'),
      );
    } on MissingPluginException {
      return const [];
    }
  }

  @override
  Future<List<SyncedFile>?> getRecentFiles({
    String? cameraId,
    int limit = 50,
  }) async {
    try {
      final raw = await _method.invokeMethod<List<dynamic>>('getRecentFiles', {
        'cameraId': cameraId,
        'limit': limit,
      });
      return (raw ?? const [])
          .whereType<Map<dynamic, dynamic>>()
          .map(SyncedFile.fromMap)
          .toList(growable: false);
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<List<CameraHistory>> forgetCamera(String cameraId) async {
    try {
      return CameraHistory.listFrom(
        await _method.invokeMethod<dynamic>('forgetCamera', {
          'cameraId': cameraId,
        }),
      );
    } on MissingPluginException {
      return const [];
    }
  }

  @override
  Future<List<CameraHistory>> clearSyncHistory() async {
    try {
      return CameraHistory.listFrom(
        await _method.invokeMethod<dynamic>('clearSyncHistory'),
      );
    } on MissingPluginException {
      return const [];
    }
  }

  @override
  Future<List<CardFile>?> getCardFiles(String cameraId) async {
    try {
      return CardFile.listFrom(
        await _method.invokeMethod<dynamic>('getCardFiles', {
          'cameraId': cameraId,
        }),
      );
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<int> requestCardFiles(
    String cameraId,
    List<String> keys, {
    bool urgent = true,
  }) async {
    try {
      return await _method.invokeMethod<int>('requestCardFiles', {
            'cameraId': cameraId,
            'keys': keys,
            'urgent': urgent,
          }) ??
          0;
    } on MissingPluginException {
      return 0;
    }
  }

  @override
  Future<int> cancelCardRequests(String cameraId) async {
    try {
      return await _method.invokeMethod<int>('cancelCardRequests', {
            'cameraId': cameraId,
          }) ??
          0;
    } on MissingPluginException {
      return 0;
    }
  }

  @override
  Future<bool> setSyncPaused(bool paused) async {
    try {
      return await _method.invokeMethod<bool>('setSyncPaused', {
            'paused': paused,
          }) ??
          paused;
    } on MissingPluginException {
      return paused;
    }
  }

  @override
  Future<Uint8List?> loadCardPreview(
    String cameraId,
    CardFile file, {
    int maxDim = 360,
  }) async {
    try {
      return await _method.invokeMethod<Uint8List>('loadCardPreview', {
        'cameraId': cameraId,
        'folder': file.folder,
        'name': file.name,
        'maxDim': maxDim,
      });
    } on MissingPluginException {
      return null;
    }
  }

  @override
  Future<ConnectionTestResult> testConnection({
    required String host,
    required int port,
  }) async {
    try {
      final raw = await _method.invokeMethod<Map<dynamic, dynamic>>(
        'testConnection',
        {'host': host, 'port': port},
      );
      return raw == null
          ? const ConnectionTestResult.failure(ConnectionProblem.unknown)
          : ConnectionTestResult.fromMap(raw);
    } on MissingPluginException {
      return const ConnectionTestResult.failure(ConnectionProblem.unknown);
    } on PlatformException {
      return const ConnectionTestResult.failure(ConnectionProblem.unknown);
    }
  }

  @override
  Future<Map<String, String>> getCurrentWifiInfo() async {
    try {
      final raw = await _method.invokeMethod<Map<dynamic, dynamic>>(
        'getCurrentWifiInfo',
      );
      if (raw == null) return const {'ssid': '', 'psk': ''};
      return {
        'ssid': (raw['ssid'] as String?) ?? '',
        'psk': (raw['psk'] as String?) ?? '',
      };
    } on MissingPluginException {
      return const {'ssid': '', 'psk': ''};
    } on PlatformException {
      return const {'ssid': '', 'psk': ''};
    }
  }

  @override
  Future<void> saveWifiCredential(String ssid, String psk) async {
    try {
      await _method.invokeMethod<void>('saveWifiCredential', {
        'ssid': ssid,
        'psk': psk,
      });
    } on MissingPluginException {
      // Ignored in headless test environments.
    } on PlatformException {
      // Best-effort local credential cache.
    }
  }
}
