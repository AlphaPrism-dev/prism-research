package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WifiLinkReportTest {
    @Test
    fun channelsAndBands() {
        assertEquals(36, WifiLinkReport.channel(5180))
        assertEquals(48, WifiLinkReport.channel(5240))
        assertEquals(1, WifiLinkReport.channel(2412))
        assertEquals(13, WifiLinkReport.channel(2472))
        assertEquals(14, WifiLinkReport.channel(2484))
        assertEquals(5, WifiLinkReport.channel(5975))
        assertEquals(0, WifiLinkReport.channel(0))
        assertEquals("5 GHz", WifiLinkReport.band(5180))
        assertEquals("2.4 GHz", WifiLinkReport.band(2437))
        assertEquals("6 GHz", WifiLinkReport.band(5975))
        assertEquals("?", WifiLinkReport.band(-1))
    }

    @Test
    fun widthOnlyWhenTheRateProvesIt() {
        // One spatial stream: VHT40 MCS9 SGI is 200 Mbps, VHT20 MCS8 SGI 86.7.
        assertEquals(80, WifiLinkReport.widthAtLeast(433))
        assertEquals(80, WifiLinkReport.widthAtLeast(234))
        assertEquals(40, WifiLinkReport.widthAtLeast(200))
        assertEquals(40, WifiLinkReport.widthAtLeast(150))
        assertEquals(0, WifiLinkReport.widthAtLeast(86))
        assertEquals(0, WifiLinkReport.widthAtLeast(54))
        assertEquals(0, WifiLinkReport.widthAtLeast(-1))
    }

    @Test
    fun aCameraLinkAt80MHz() {
        val f = WifiLinkFacts(frequencyMhz = 5180, rxMbps = 433, txMbps = 390, rssiDbm = -48, standard = 5)
        assertEquals(
            "Wi-Fi link: 5 GHz ch 36 (5180 MHz), camera to phone 433 Mbps, phone to camera 390 Mbps, " +
                "signal -48 dBm, Wi-Fi 5 (11ac), 80 MHz in use",
            WifiLinkReport.describe(f)
        )
        assertEquals("link 433/390 Mbps -48 dBm", WifiLinkReport.short(f))
    }

    @Test
    fun aSlowLinkSaysNothingAboutWidth() {
        val f = WifiLinkFacts(frequencyMhz = 5200, rxMbps = 54, txMbps = 24, rssiDbm = -79)
        assertEquals(
            "Wi-Fi link: 5 GHz ch 40 (5200 MHz), camera to phone 54 Mbps, phone to camera 24 Mbps, signal -79 dBm",
            WifiLinkReport.describe(f)
        )
    }

    @Test
    fun unknownValuesAreLeftOut() {
        val f = WifiLinkFacts(frequencyMhz = 0, rxMbps = -1, txMbps = -1, rssiDbm = -127)
        assertEquals("Wi-Fi link: no details from Android", WifiLinkReport.describe(f))
        assertEquals("link ?", WifiLinkReport.short(f))
        assertEquals("link ?/72 Mbps", WifiLinkReport.short(f.copy(txMbps = 72)))
    }

    @Test
    fun homeWifiOnTheSameBandSharesTheRadio() {
        val f = WifiLinkFacts(5180, 433, 433, -50, otherWifiMhz = listOf(5500))
        assertEquals(
            "phone also on another Wi-Fi (5 GHz ch 100): its radio takes turns between the two channels",
            WifiLinkReport.sharedRadio(f)
        )
        assertTrue(WifiLinkReport.describe(f).endsWith("takes turns between the two channels"))
    }

    @Test
    fun homeWifiOnTheOtherBandOrTheSameChannel() {
        assertEquals(
            "phone also on another Wi-Fi (2.4 GHz ch 6, other band)",
            WifiLinkReport.sharedRadio(WifiLinkFacts(5180, 433, 433, -50, otherWifiMhz = listOf(2437)))
        )
        assertNull(WifiLinkReport.sharedRadio(WifiLinkFacts(5180, 433, 433, -50, otherWifiMhz = listOf(5180))))
        assertNull(WifiLinkReport.sharedRadio(WifiLinkFacts(5180, 433, 433, -50)))
        assertNull(WifiLinkReport.sharedRadio(WifiLinkFacts(5180, 433, 433, -50, otherWifiMhz = listOf(0))))
    }
}
