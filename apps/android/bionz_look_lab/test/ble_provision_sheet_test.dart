import 'dart:async';

import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/services/sync_bridge.dart';
import 'package:bionz_look_lab/ui/ble_provision_sheet.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class _StubSyncBridge extends PlatformSyncBridge {
  final StreamController<SyncSnapshot> _ctrl =
      StreamController<SyncSnapshot>.broadcast();
  SyncConfig savedConfig = const SyncConfig();
  bool started = false;

  @override
  Stream<SyncSnapshot> get events => _ctrl.stream;

  @override
  Future<SyncConfig> getConfig() async => savedConfig;

  @override
  Future<SyncSnapshot> getSnapshot() async => const SyncSnapshot();

  @override
  Future<SyncConfig> saveConfig(SyncConfig config) async {
    savedConfig = config;
    return config;
  }

  @override
  Future<void> startService() async {
    started = true;
  }
}

class _StubBleProvisioning implements BleProvisioning {
  String? sentAddress;
  String? sentMode;
  String? sentSsid;
  String? sentPsk;
  String? savedCredSsid;
  String? savedCredPsk;

  @override
  Future<List<BleCameraCandidate>> bleScanCameras() async => const [
        BleCameraCandidate(
          name: 'ILCE-6400',
          address: 'DC:FE:23:F3:B6:1C',
          rssi: -45,
          bonded: true,
          hasService: true,
        ),
      ];

  @override
  Future<BleProvisionResult> bleSendWifiCredentials({
    required String address,
    required String mode,
    required String ssid,
    required String psk,
  }) async {
    sentAddress = address;
    sentMode = mode;
    sentSsid = ssid;
    sentPsk = psk;
    return BleProvisionResult(
      ok: true,
      mode: mode,
      ip: '192.168.100.42',
      port: 8765,
      ssid: ssid,
      state: 'ACTIVE',
    );
  }

  @override
  Future<List<DiscoveredCamera>> discoverCameraOnLan() async => const [];

  @override
  Future<Map<String, String>> getCurrentWifiInfo() async => const {
        'ssid': 'HUAWEI-g9XR',
        'psk': 'DVEYwPn3',
      };

  @override
  Future<void> saveWifiCredential(String ssid, String psk) async {
    savedCredSsid = ssid;
    savedCredPsk = psk;
  }
}

void main() {
  testWidgets(
      'BleProvisionSheet renders without overflow on 360px and sends STA creds',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final bridge = _StubSyncBridge();
    final ble = _StubBleProvisioning();
    SyncConfig? popped;

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (ctx) => Center(
              child: ElevatedButton(
                onPressed: () async {
                  popped = await showBleProvisionSheet(
                    ctx,
                    bridge: bridge,
                    ble: ble,
                    currentConfig: const SyncConfig(),
                  );
                },
                child: const Text('Open'),
              ),
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('Open'));
    await tester.pumpAndSettle();

    expect(find.text('HUAWEI-g9XR'), findsOneWidget);
    expect(find.text('DVEYwPn3'), findsOneWidget);

    await tester.tap(find.text('Send Wi-Fi Credentials'));
    await tester.pumpAndSettle();

    expect(ble.sentAddress, 'DC:FE:23:F3:B6:1C');
    expect(ble.sentMode, 'sta');
    expect(ble.sentSsid, 'HUAWEI-g9XR');
    expect(ble.sentPsk, 'DVEYwPn3');
    expect(ble.savedCredSsid, 'HUAWEI-g9XR');
    expect(ble.savedCredPsk, 'DVEYwPn3');
    expect(bridge.started, isTrue);
    expect(popped?.connectionMode, 'sta');
    expect(popped?.host, '192.168.100.42');
  });
}
