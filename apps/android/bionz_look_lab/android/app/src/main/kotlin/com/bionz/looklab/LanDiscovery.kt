package com.bionz.looklab

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.wifi.WifiManager
import android.util.Log
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException

data class DiscoveredCamera(
    val ip: String,
    val port: Int,
    val mode: String,
    val ssid: String,
    val cameraId: String
) {
    fun toMap(): Map<String, Any> = mapOf(
        "ip" to ip,
        "port" to port,
        "mode" to mode,
        "ssid" to ssid,
        "cameraId" to cameraId
    )
}

object LanDiscovery {
    private const val TAG = "WiFiSyncBLE"
    private const val DISCOVERY_PORT = 8766
    private const val PROBE_MSG = "WIFISYNC_DISCOVER"
    private const val REPLY_PREFIX = "WIFISYNC_HERE "

    fun discover(
        context: Context,
        network: Network? = null,
        timeoutMs: Int = 1500
    ): List<DiscoveredCamera> {
        val found = LinkedHashMap<String, DiscoveredCamera>()
        val sock = DatagramSocket()
        try {
            network?.bindSocket(sock)
            sock.broadcast = true
            sock.soTimeout = 350

            val payload = PROBE_MSG.toByteArray(Charsets.UTF_8)
            val targets = LinkedHashSet<InetAddress>()
            wifiBroadcastAddress(context)?.let { targets.add(it) }
            targets.add(InetAddress.getByName("255.255.255.255"))

            for (addr in targets) {
                try {
                    Log.d(TAG, "LAN discover probe -> ${addr.hostAddress}:$DISCOVERY_PORT")
                    sock.send(DatagramPacket(payload, payload.size, addr, DISCOVERY_PORT))
                } catch (_: Throwable) {
                }
            }

            val deadline = System.currentTimeMillis() + timeoutMs
            val buf = ByteArray(512)
            while (System.currentTimeMillis() < deadline) {
                val pkt = DatagramPacket(buf, buf.size)
                try {
                    sock.receive(pkt)
                    val msg = String(pkt.data, pkt.offset, pkt.length, Charsets.UTF_8).trim()
                    if (msg.startsWith(REPLY_PREFIX)) {
                        val json = JSONObject(msg.substring(REPLY_PREFIX.length))
                        val ip = json.optString("ip", "").ifEmpty {
                            pkt.address?.hostAddress ?: ""
                        }
                        if (ip.isNotEmpty() && ip != "none") {
                            val cam = DiscoveredCamera(
                                ip = ip,
                                port = json.optInt("port", SyncConfig.DEFAULT_PORT),
                                mode = json.optString("mode", "sta"),
                                ssid = json.optString("ssid", ""),
                                cameraId = json.optString("camera_id", "")
                            )
                            Log.d(TAG, "LAN discover hit ip=$ip mode=${cam.mode} ssid=${cam.ssid}")
                            found[ip] = cam
                        }
                    }
                } catch (_: SocketTimeoutException) {
                } catch (_: Throwable) {
                }
            }
        } catch (_: Throwable) {
        } finally {
            try {
                sock.close()
            } catch (_: Throwable) {
            }
        }
        return found.values.toList()
    }

    @Suppress("DEPRECATION")
    private fun wifiBroadcastAddress(context: Context): InetAddress? {
        return try {
            val wm = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
                ?: return null
            val dhcp = wm.dhcpInfo ?: return null
            if (dhcp.netmask == 0) return null
            val broadcast = (dhcp.ipAddress and dhcp.netmask) or dhcp.netmask.inv()
            val quads = byteArrayOf(
                (broadcast and 0xFF).toByte(),
                ((broadcast ushr 8) and 0xFF).toByte(),
                ((broadcast ushr 16) and 0xFF).toByte(),
                ((broadcast ushr 24) and 0xFF).toByte()
            )
            InetAddress.getByAddress(quads)
        } catch (_: Throwable) {
            null
        }
    }
}
