package com.bionz.looklab

import java.util.Locale

/**
 * What Android says about the phone's Wi-Fi link to the camera, for the log:
 * the transfer speed depends first on it (band, channel, the rates the radios
 * agreed on, the signal), and the camera cannot see it.
 *
 * Plain values, so the wording is tested on the JVM; the service reads them
 * from the camera network's WifiInfo (see [WifiSyncForegroundService]).
 */
data class WifiLinkFacts(
    /** Centre of the primary 20 MHz channel, MHz; 0 when unknown. */
    val frequencyMhz: Int,
    /** Camera to phone (the photos), Mbps; negative when unknown. */
    val rxMbps: Int,
    /** Phone to camera (requests, TCP acks), Mbps; negative when unknown. */
    val txMbps: Int,
    /** dBm; below -126 when unknown (WifiInfo.INVALID_RSSI is -127). */
    val rssiDbm: Int,
    /** ScanResult.WIFI_STANDARD_*: 4 = 11n, 5 = 11ac, 6 = 11ax; 0 when unknown. */
    val standard: Int = 0,
    /** Primary-channel frequencies of the phone's other Wi-Fi links (home Wi-Fi kept beside). */
    val otherWifiMhz: List<Int> = emptyList()
)

object WifiLinkReport {
    fun band(mhz: Int): String = when (mhz) {
        in 2400..2500 -> "2.4 GHz"
        in 4900..5899 -> "5 GHz"
        in 5925..7125 -> "6 GHz"
        else -> "?"
    }

    /** 802.11 channel number of a primary channel's centre; 0 when unknown. */
    fun channel(mhz: Int): Int = when (mhz) {
        2484 -> 14
        in 2412..2472 -> (mhz - 2407) / 5
        in 4900..5899 -> (mhz - 5000) / 5
        in 5955..7115 -> (mhz - 5950) / 5
        else -> 0
    }

    private fun standardName(s: Int): String? = when (s) {
        1 -> "802.11a/b/g"
        4 -> "Wi-Fi 4 (11n)"
        5 -> "Wi-Fi 5 (11ac)"
        6 -> "Wi-Fi 6 (11ax)"
        8 -> "Wi-Fi 7 (11be)"
        else -> null
    }

    /**
     * The narrowest channel width that can carry [mbps] on one spatial stream
     * (the camera's BCM4339 has one antenna chain): above 200 Mbps only
     * 80 MHz; above 86.7 Mbps 40 MHz at least; slower rates say nothing,
     * since a weak signal lowers the rate at any width.
     */
    fun widthAtLeast(mbps: Int): Int = when {
        mbps > 200 -> 80
        mbps > 87 -> 40
        else -> 0
    }

    /**
     * One log line, e.g. "Wi-Fi link: 5 GHz ch 36 (5180 MHz), camera to phone
     * 433 Mbps, phone to camera 390 Mbps, signal -48 dBm, Wi-Fi 5 (11ac),
     * 80 MHz in use".
     */
    fun describe(f: WifiLinkFacts): String {
        val parts = ArrayList<String>()
        if (f.frequencyMhz > 0) {
            val ch = channel(f.frequencyMhz)
            parts.add("${band(f.frequencyMhz)}${if (ch > 0) " ch $ch" else ""} (${f.frequencyMhz} MHz)")
        }
        if (f.rxMbps >= 0) parts.add("camera to phone ${f.rxMbps} Mbps")
        if (f.txMbps >= 0) parts.add("phone to camera ${f.txMbps} Mbps")
        if (f.rssiDbm > -127) parts.add("signal ${f.rssiDbm} dBm")
        standardName(f.standard)?.let { parts.add(it) }
        when (widthAtLeast(maxOf(f.rxMbps, f.txMbps))) {
            80 -> parts.add("80 MHz in use")
            40 -> parts.add("40 MHz or more in use")
        }
        sharedRadio(f)?.let { parts.add(it) }
        return "Wi-Fi link: " + if (parts.isEmpty()) "no details from Android" else parts.joinToString(", ")
    }

    /**
     * The phone also keeps another Wi-Fi link (Android 12 and later can keep
     * the home Wi-Fi beside a local-only one). On the same band and another
     * channel, one radio takes turns between the two: the camera gets part of
     * the airtime. Null when there is no other link or it shares the channel.
     */
    fun sharedRadio(f: WifiLinkFacts): String? {
        val mine = f.frequencyMhz
        val other = f.otherWifiMhz.firstOrNull { it > 0 && it != mine } ?: return null
        val sameBand = mine > 0 && band(other) == band(mine)
        val where = "${band(other)}${channel(other).let { if (it > 0) " ch $it" else "" }}"
        return if (sameBand) {
            "phone also on another Wi-Fi ($where): its radio takes turns between the two channels"
        } else {
            "phone also on another Wi-Fi ($where, other band)"
        }
    }

    /** Short form for the per-file line, e.g. "link 433/390 Mbps -48 dBm". */
    fun short(f: WifiLinkFacts): String {
        val rates = if (f.rxMbps >= 0 || f.txMbps >= 0) {
            "link ${if (f.rxMbps >= 0) f.rxMbps else "?"}/${if (f.txMbps >= 0) f.txMbps else "?"} Mbps"
        } else {
            "link ?"
        }
        return if (f.rssiDbm > -127) String.format(Locale.US, "%s %d dBm", rates, f.rssiDbm) else rates
    }
}
