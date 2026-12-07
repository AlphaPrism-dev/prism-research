import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../models/sync_models.dart';
import '../services/sync_bridge.dart';

/// Bottom sheet to send Wi-Fi STA (or AP) credentials to the camera over BLE
/// and apply the resulting camera IP to [SyncConfig].
Future<SyncConfig?> showBleProvisionSheet(
  BuildContext context, {
  required SyncBridge bridge,
  required BleProvisioning ble,
  required SyncConfig currentConfig,
}) {
  return showModalBottomSheet<SyncConfig>(
    context: context,
    isScrollControlled: true,
    builder: (ctx) => _BleProvisionSheet(
      bridge: bridge,
      ble: ble,
      currentConfig: currentConfig,
    ),
  );
}

class _BleProvisionSheet extends StatefulWidget {
  const _BleProvisionSheet({
    required this.bridge,
    required this.ble,
    required this.currentConfig,
  });

  final SyncBridge bridge;
  final BleProvisioning ble;
  final SyncConfig currentConfig;

  @override
  State<_BleProvisionSheet> createState() => _BleProvisionSheetState();
}

class _BleProvisionSheetState extends State<_BleProvisionSheet> {
  final _ssidCtrl = TextEditingController();
  final _pskCtrl = TextEditingController();
  List<BleCameraCandidate> _cameras = const [];
  String? _selectedAddress;
  String _mode = 'sta';
  bool _scanning = false;
  bool _sending = false;
  bool _obscure = true;
  String _status = '';
  String _error = '';

  @override
  void initState() {
    super.initState();
    _loadCurrentWifi();
    _scan();
  }

  Future<void> _loadCurrentWifi() async {
    final info = await widget.ble.getCurrentWifiInfo();
    if (!mounted) return;
    final ssid = info['ssid'] ?? '';
    final psk = info['psk'] ?? '';
    if (ssid.isNotEmpty && _ssidCtrl.text.isEmpty) {
      _ssidCtrl.text = ssid;
    }
    if (psk.isNotEmpty && _pskCtrl.text.isEmpty) {
      _pskCtrl.text = psk;
    }
  }

  @override
  void dispose() {
    _ssidCtrl.dispose();
    _pskCtrl.dispose();
    super.dispose();
  }

  Future<void> _scan() async {
    setState(() {
      _scanning = true;
      _error = '';
      _status = 'Scanning for camera BLE...';
    });
    try {
      final list = await widget.ble.bleScanCameras();
      if (!mounted) return;
      setState(() {
        _cameras = list;
        _scanning = false;
        if (list.isNotEmpty) {
          _selectedAddress ??= list.first.address;
          _status = 'Found ${list.length} device(s).';
        } else {
          _status = 'No BLE devices found. Make sure WiFiSync and Bluetooth are ON.';
        }
      });
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() {
        _scanning = false;
        _error = e.message ?? 'Bluetooth permission or adapter error';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _scanning = false;
        _error = '$e';
      });
    }
  }

  Future<void> _send() async {
    final addr = _selectedAddress;
    if (addr == null || addr.isEmpty) {
      setState(() => _error = 'Select a camera first.');
      return;
    }
    final ssid = _ssidCtrl.text.trim();
    final psk = _pskCtrl.text;
    if (_mode == 'sta' && ssid.isEmpty) {
      setState(() => _error = 'Enter the Wi-Fi network SSID.');
      return;
    }
    if (_mode == 'sta' && psk.isNotEmpty && (psk.length < 8 || psk.length > 63)) {
      setState(() => _error = 'WPA2 password must be 8-63 characters (or empty for open).');
      return;
    }

    setState(() {
      _sending = true;
      _error = '';
      _status = 'Sending credentials over BLE...';
    });

    try {
      final res = await widget.ble.bleSendWifiCredentials(
        address: addr,
        mode: _mode,
        ssid: ssid,
        psk: psk,
      );
      if (!mounted) return;
      if (!res.ok) {
        setState(() {
          _sending = false;
          _error = res.error.isNotEmpty ? res.error : 'Provisioning failed (${res.state})';
        });
        return;
      }
      if (_mode == 'sta' && ssid.isNotEmpty) {
        await widget.ble.saveWifiCredential(ssid, psk);
      }
      final nextHost = res.ip.isNotEmpty
          ? res.ip
          : (_mode == 'ap' ? '192.168.122.1' : widget.currentConfig.host);
      final updated = widget.currentConfig.copyWith(
        connectionMode: _mode,
        host: nextHost,
        port: res.port,
      );
      final saved = await widget.bridge.saveConfig(updated);
      await widget.bridge.startService();
      if (!mounted) return;
      Navigator.of(context).pop(saved);
    } on PlatformException catch (e) {
      if (!mounted) return;
      setState(() {
        _sending = false;
        _error = e.message ?? 'BLE error';
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _sending = false;
        _error = '$e';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 16, 20, 20 + bottomInset),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Configure Camera Wi-Fi via BLE',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
                  ),
                ),
                IconButton(
                  onPressed: _scanning || _sending ? null : _scan,
                  icon: const Icon(Icons.refresh),
                  tooltip: 'Rescan BLE',
                ),
              ],
            ),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'sta', label: Text('Wi-Fi STA (Router/Hotspot)')),
                ButtonSegment(value: 'ap', label: Text('Camera AP')),
              ],
              selected: {_mode},
              onSelectionChanged: _sending
                  ? null
                  : (v) => setState(() => _mode = v.first),
            ),
            const SizedBox(height: 12),
            if (_cameras.isNotEmpty)
              DropdownButtonFormField<String>(
                isExpanded: true,
                initialValue: _selectedAddress,
                decoration: const InputDecoration(
                  labelText: 'Camera (BLE)',
                  border: OutlineInputBorder(),
                ),
                items: _cameras
                    .map(
                      (c) => DropdownMenuItem(
                        value: c.address,
                        child: Text(
                          '${c.name.isEmpty ? c.address : c.name}'
                          '${c.hasService ? " [WiFiSync]" : ""}'
                          ' (${c.address})',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    )
                    .toList(),
                onChanged: _sending
                    ? null
                    : (v) => setState(() => _selectedAddress = v),
              ),
            if (_mode == 'sta') ...[
              const SizedBox(height: 12),
              TextField(
                controller: _ssidCtrl,
                enabled: !_sending,
                decoration: const InputDecoration(
                  labelText: 'Wi-Fi SSID',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _pskCtrl,
                enabled: !_sending,
                obscureText: _obscure,
                decoration: InputDecoration(
                  labelText: 'Wi-Fi Password',
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    onPressed: () => setState(() => _obscure = !_obscure),
                    icon: Icon(_obscure ? Icons.visibility : Icons.visibility_off),
                  ),
                ),
              ),
              const SizedBox(height: 6),
              const Text(
                'Android does not expose system Wi-Fi passwords to apps; enter it once per network and it is saved automatically for future sends.',
                style: TextStyle(fontSize: 11),
              ),
            ],
            const SizedBox(height: 12),
            if (_status.isNotEmpty)
              Text(_status, style: const TextStyle(fontSize: 12)),
            if (_error.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(
                _error,
                style: TextStyle(
                  fontSize: 12,
                  color: Theme.of(context).colorScheme.error,
                ),
              ),
            ],
            const SizedBox(height: 14),
            FilledButton(
              onPressed: (_scanning || _sending) ? null : _send,
              child: Text(
                _sending
                    ? 'Sending...'
                    : (_mode == 'sta' ? 'Send Wi-Fi Credentials' : 'Switch Camera to AP Mode'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
