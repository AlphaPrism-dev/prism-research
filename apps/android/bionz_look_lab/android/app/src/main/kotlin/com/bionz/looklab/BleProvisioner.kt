package com.bionz.looklab

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

data class BleCameraCandidate(
    val name: String,
    val address: String,
    val rssi: Int,
    val bonded: Boolean,
    val hasService: Boolean
) {
    fun toMap(): Map<String, Any> = mapOf(
        "name" to name,
        "address" to address,
        "rssi" to rssi,
        "bonded" to bonded,
        "hasService" to hasService
    )
}

data class BleProvisionResult(
    val ok: Boolean,
    val mode: String,
    val ip: String,
    val port: Int,
    val ssid: String,
    val state: String,
    val error: String? = null
) {
    fun toMap(): Map<String, Any> = mapOf(
        "ok" to ok,
        "mode" to mode,
        "ip" to ip,
        "port" to port,
        "ssid" to ssid,
        "state" to state,
        "error" to (error ?: "")
    )
}

@SuppressLint("MissingPermission")
object BleProvisioner {
    private const val TAG = "WiFiSyncBLE"
    val SERVICE_UUID: UUID = UUID.fromString("b10c0001-6400-4a53-8f12-576946695379")
    val PROV_WRITE_UUID: UUID = UUID.fromString("b10c0002-6400-4a53-8f12-576946695379")
    val STATUS_UUID: UUID = UUID.fromString("b10c0003-6400-4a53-8f12-576946695379")
    val CCCD_UUID: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

    private fun adapter(context: Context): BluetoothAdapter? {
        val bm = context.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
        return bm?.adapter
    }

    fun scanCameras(context: Context, durationMs: Long = 3500L): List<BleCameraCandidate> {
        val bt = adapter(context) ?: return emptyList()
        if (!bt.isEnabled) return emptyList()
        val found = LinkedHashMap<String, BleCameraCandidate>()

        try {
            for (dev in bt.bondedDevices.orEmpty()) {
                val n = dev.name ?: ""
                if (n.contains("ILCE", ignoreCase = true) ||
                    n.contains("Sony", ignoreCase = true) ||
                    n.contains("ZV-", ignoreCase = true) ||
                    n.contains("A6400", ignoreCase = true)
                ) {
                    found[dev.address] = BleCameraCandidate(
                        name = n.ifEmpty { dev.address },
                        address = dev.address,
                        rssi = 0,
                        bonded = true,
                        hasService = false
                    )
                }
            }
        } catch (_: Throwable) {
        }

        val scanner = bt.bluetoothLeScanner ?: return found.values.toList()
        val latch = CountDownLatch(1)
        val cb = object : ScanCallback() {
            override fun onScanResult(callbackType: Int, result: ScanResult) {
                val dev = result.device ?: return
                val name = dev.name ?: result.scanRecord?.deviceName ?: ""
                val uuids = result.scanRecord?.serviceUuids.orEmpty()
                val hasSvc = uuids.any { it.uuid == SERVICE_UUID }
                val isSony = hasSvc ||
                    name.contains("ILCE", ignoreCase = true) ||
                    name.contains("Sony", ignoreCase = true) ||
                    name.contains("ZV-", ignoreCase = true) ||
                    name.contains("A6400", ignoreCase = true)
                if (isSony || name.isNotEmpty()) {
                    val prev = found[dev.address]
                    found[dev.address] = BleCameraCandidate(
                        name = name.ifEmpty { prev?.name ?: dev.address },
                        address = dev.address,
                        rssi = result.rssi,
                        bonded = prev?.bonded ?: false,
                        hasService = hasSvc || (prev?.hasService ?: false)
                    )
                }
            }
        }
        val settings = ScanSettings.Builder()
            .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
            .build()
        try {
            scanner.startScan(null, settings, cb)
            Handler(Looper.getMainLooper()).postDelayed({ latch.countDown() }, durationMs)
            latch.await(durationMs + 500L, TimeUnit.MILLISECONDS)
        } catch (_: Throwable) {
        } finally {
            try {
                scanner.stopScan(cb)
            } catch (_: Throwable) {
            }
        }

        Log.d(TAG, "scanCameras found=${found.size} hasSvc=${found.values.count { it.hasService }}")
        return found.values.sortedWith(
            compareByDescending<BleCameraCandidate> { it.hasService }
                .thenByDescending { it.bonded }
                .thenByDescending { it.rssi }
        )
    }

    private fun refreshGattCache(gatt: BluetoothGatt): Boolean {
        return try {
            val m = gatt.javaClass.getMethod("refresh")
            (m.invoke(gatt) as? Boolean) ?: false
        } catch (_: Throwable) {
            false
        }
    }

    fun sendWifiCredentials(
        context: Context,
        address: String,
        mode: String,
        ssid: String,
        psk: String
    ): BleProvisionResult {
        val bt = adapter(context)
            ?: return BleProvisionResult(false, mode, "", 8765, ssid, "NO_BT", "Bluetooth unavailable")
        if (!bt.isEnabled) {
            return BleProvisionResult(false, mode, "", 8765, ssid, "BT_OFF", "Bluetooth is turned off")
        }
        val device: BluetoothDevice = try {
            bt.getRemoteDevice(address)
        } catch (t: Throwable) {
            return BleProvisionResult(false, mode, "", 8765, ssid, "BAD_ADDR", t.message)
        }
        Log.d(TAG, "sendWifiCredentials addr=$address mode=$mode ssid=$ssid")

        val payloadJson = JSONObject().apply {
            put("m", mode)
            if (mode == SyncConfig.MODE_STA) {
                put("s", ssid)
                put("p", psk)
            }
        }.toString().toByteArray(Charsets.UTF_8)

        val readyLatch = CountDownLatch(1)
        val writeLatch = AtomicReference(CountDownLatch(1))
        val notifyLatch = CountDownLatch(1)
        val errorRef = AtomicReference<String?>(null)
        val provCharRef = AtomicReference<BluetoothGattCharacteristic?>(null)
        val statCharRef = AtomicReference<BluetoothGattCharacteristic?>(null)
        val statusTextRef = AtomicReference<String?>(null)

        val gattCallback = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(gatt: BluetoothGatt, status: Int, newState: Int) {
                Log.d(TAG, "onConnectionStateChange status=$status newState=$newState")
                if (status != BluetoothGatt.GATT_SUCCESS) {
                    errorRef.compareAndSet(null, "GATT connection error ($status)")
                    readyLatch.countDown()
                    notifyLatch.countDown()
                    return
                }
                if (newState == BluetoothProfile.STATE_CONNECTED) {
                    val refreshed = refreshGattCache(gatt)
                    Log.d(TAG, "refreshGattCache=$refreshed; scheduling MTU/discoverServices")
                    Handler(Looper.getMainLooper()).postDelayed({
                        try {
                            if (!gatt.requestMtu(128)) {
                                gatt.discoverServices()
                            }
                        } catch (_: Throwable) {
                            try {
                                gatt.discoverServices()
                            } catch (_: Throwable) {
                            }
                        }
                    }, 250L)
                } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                    errorRef.compareAndSet(null, "Disconnected from camera")
                    readyLatch.countDown()
                    notifyLatch.countDown()
                }
            }

            override fun onMtuChanged(gatt: BluetoothGatt, mtu: Int, status: Int) {
                Log.d(TAG, "onMtuChanged mtu=$mtu status=$status")
                try {
                    gatt.discoverServices()
                } catch (_: Throwable) {
                }
            }

            override fun onServicesDiscovered(gatt: BluetoothGatt, status: Int) {
                val seen = gatt.services.joinToString(",") { it.uuid.toString().take(8) }
                Log.d(TAG, "onServicesDiscovered status=$status count=${gatt.services.size} uuids=[$seen]")
                if (status != BluetoothGatt.GATT_SUCCESS) {
                    errorRef.compareAndSet(null, "Service discovery failed ($status)")
                    readyLatch.countDown()
                    return
                }
                val svc = gatt.getService(SERVICE_UUID)
                if (svc == null) {
                    errorRef.compareAndSet(
                        null,
                        "WiFiSync BLE service not found (seen ${gatt.services.size}: $seen)"
                    )
                    readyLatch.countDown()
                    return
                }
                val prov = svc.getCharacteristic(PROV_WRITE_UUID)
                val stat = svc.getCharacteristic(STATUS_UUID)
                if (prov == null || stat == null) {
                    errorRef.compareAndSet(null, "WiFiSync BLE characteristics missing")
                    readyLatch.countDown()
                    return
                }
                provCharRef.set(prov)
                statCharRef.set(stat)
                gatt.setCharacteristicNotification(stat, true)
                val cccd = stat.getDescriptor(CCCD_UUID)
                if (cccd != null) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                        gatt.writeDescriptor(cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                    } else {
                        @Suppress("DEPRECATION")
                        cccd.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                        @Suppress("DEPRECATION")
                        gatt.writeDescriptor(cccd)
                    }
                } else {
                    readyLatch.countDown()
                }
            }

            override fun onDescriptorWrite(
                gatt: BluetoothGatt,
                descriptor: BluetoothGattDescriptor,
                status: Int
            ) {
                readyLatch.countDown()
            }

            override fun onCharacteristicWrite(
                gatt: BluetoothGatt,
                characteristic: BluetoothGattCharacteristic,
                status: Int
            ) {
                if (status != BluetoothGatt.GATT_SUCCESS) {
                    errorRef.compareAndSet(null, "BLE write failed ($status)")
                }
                writeLatch.get().countDown()
            }

            @Deprecated("Deprecated in API 33")
            override fun onCharacteristicChanged(
                gatt: BluetoothGatt,
                characteristic: BluetoothGattCharacteristic
            ) {
                if (characteristic.uuid == STATUS_UUID) {
                    @Suppress("DEPRECATION")
                    val txt = characteristic.value?.toString(Charsets.UTF_8) ?: ""
                    Log.d(TAG, "onCharacteristicChanged(legacy) txt=$txt")
                    if (txt.isNotEmpty()) {
                        statusTextRef.set(txt)
                        notifyLatch.countDown()
                    }
                }
            }

            override fun onCharacteristicChanged(
                gatt: BluetoothGatt,
                characteristic: BluetoothGattCharacteristic,
                value: ByteArray
            ) {
                if (characteristic.uuid == STATUS_UUID) {
                    val txt = value.toString(Charsets.UTF_8)
                    Log.d(TAG, "onCharacteristicChanged txt=$txt")
                    if (txt.isNotEmpty()) {
                        statusTextRef.set(txt)
                        notifyLatch.countDown()
                    }
                }
            }
        }

        val gatt = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            device.connectGatt(context, false, gattCallback, BluetoothDevice.TRANSPORT_LE)
        } else {
            device.connectGatt(context, false, gattCallback)
        } ?: return BleProvisionResult(false, mode, "", 8765, ssid, "GATT_NULL", "connectGatt returned null")

        try {
            if (!readyLatch.await(12, TimeUnit.SECONDS)) {
                return BleProvisionResult(false, mode, "", 8765, ssid, "TIMEOUT", "Timed out connecting to camera BLE")
            }
            errorRef.get()?.let {
                return BleProvisionResult(false, mode, "", 8765, ssid, "ERROR", it)
            }
            val prov = provCharRef.get()
                ?: return BleProvisionResult(false, mode, "", 8765, ssid, "ERROR", "Missing provision characteristic")

            // Chunk into [flags:1][seq:1][data:1..18] so default 23-byte ATT MTU always works.
            var offset = 0
            var seq = 0
            while (offset < payloadJson.size) {
                val end = minOf(offset + 18, payloadJson.size)
                var flags = 0
                if (offset == 0) flags = flags or 1
                if (end == payloadJson.size) flags = flags or 2
                val chunk = ByteArray(2 + (end - offset))
                chunk[0] = flags.toByte()
                chunk[1] = (seq and 0xFF).toByte()
                System.arraycopy(payloadJson, offset, chunk, 2, end - offset)

                val wl = CountDownLatch(1)
                writeLatch.set(wl)
                val ok = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    gatt.writeCharacteristic(
                        prov,
                        chunk,
                        BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
                    ) == BluetoothGatt.GATT_SUCCESS || true
                } else {
                    @Suppress("DEPRECATION")
                    prov.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
                    @Suppress("DEPRECATION")
                    prov.value = chunk
                    @Suppress("DEPRECATION")
                    gatt.writeCharacteristic(prov)
                }
                if (!ok) {
                    return BleProvisionResult(false, mode, "", 8765, ssid, "WRITE_FAIL", "Failed to start BLE write")
                }
                if (!wl.await(5, TimeUnit.SECONDS)) {
                    return BleProvisionResult(false, mode, "", 8765, ssid, "WRITE_TIMEOUT", "BLE write timed out")
                }
                errorRef.get()?.let {
                    return BleProvisionResult(false, mode, "", 8765, ssid, "ERROR", it)
                }
                offset = end
                seq++
            }
            Log.d(TAG, "wrote $seq chunks (${payloadJson.size} B); awaiting notify")

            // Wait up to 22s for camera to associate in STA mode and notify its new IP.
            notifyLatch.await(22, TimeUnit.SECONDS)
            val rawStatus = statusTextRef.get()
            Log.d(TAG, "notify rawStatus=$rawStatus")
            if (rawStatus == null) {
                return BleProvisionResult(
                    ok = true,
                    mode = mode,
                    ip = if (mode == SyncConfig.MODE_AP) SyncConfig.DEFAULT_HOST else "",
                    port = SyncConfig.DEFAULT_PORT,
                    ssid = ssid,
                    state = "SENT",
                    error = null
                )
            }
            val parts = rawStatus.split("|")
            val rMode = parts.getOrNull(0)?.ifEmpty { mode } ?: mode
            val rIp = parts.getOrNull(1) ?: ""
            val parsedPort = parts.getOrNull(2)?.toIntOrNull() ?: SyncConfig.DEFAULT_PORT
            val rPort = if (parsedPort >= 1024) parsedPort else SyncConfig.DEFAULT_PORT
            val rSsid = parts.getOrNull(3)?.ifEmpty { ssid } ?: ssid
            val rState = parts.getOrNull(4) ?: "ACTIVE"
            val isOk = rMode != "err" && rState != "CONFIG_FAILED"
            return BleProvisionResult(
                ok = isOk,
                mode = rMode,
                ip = rIp,
                port = rPort,
                ssid = rSsid,
                state = rState,
                error = if (isOk) null else "Camera rejected configuration ($rState)"
            )
        } finally {
            try {
                gatt.disconnect()
                gatt.close()
            } catch (_: Throwable) {
            }
        }
    }
}
