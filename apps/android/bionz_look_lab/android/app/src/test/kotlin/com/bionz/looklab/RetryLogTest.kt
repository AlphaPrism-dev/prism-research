package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** One retry line per reason in the transfer log, not one per try. */
class RetryLogTest {

    @Test
    fun theSameFailureWithOtherPortsAndTimingsIsOneReason() {
        val first = "failed to connect to /192.168.122.1 (port 8765) from /192.0.2.34 " +
            "(port 41234) after 3007ms: isConnected failed: EHOSTUNREACH (No route to host)"
        val next = "failed to connect to /192.168.122.1 (port 8765) from /192.0.2.34 " +
            "(port 52811) after 4012ms: isConnected failed: EHOSTUNREACH (No route to host)"
        assertEquals(
            WifiSyncForegroundService.retryReason(first),
            WifiSyncForegroundService.retryReason(next)
        )
    }

    @Test
    fun aLateOrBusyCameraIsLeftItsTimeBeforeTheNextTry() {
        // A read that timed out: the camera may still be on it (one worker).
        assertEquals(8_000L, WifiSyncForegroundService.retryWaitMs(java.net.SocketTimeoutException("Read timed out"), 1_000L))
        // 503 "busy" (a catalog listing cut): at least 3 s.
        assertEquals(3_000L, WifiSyncForegroundService.retryWaitMs(CameraHttpException("/catalog failed with HTTP 503", 503, "busy"), 1_000L))
        // The backoff, when it is longer already.
        assertEquals(10_000L, WifiSyncForegroundService.retryWaitMs(CameraHttpException("busy", 503), 10_000L))
        // Anything else: the backoff as before.
        assertEquals(1_000L, WifiSyncForegroundService.retryWaitMs(java.io.IOException("Wi-Fi dropped"), 1_000L))
    }

    @Test
    fun aCameraThatAnsweredIsStillConnectedNotWaitingForItsWiFi() {
        // The essai of 01/12: "Paused: waiting for the camera Wi-Fi" while connected.
        assertTrue(WifiSyncForegroundService.cameraAnswered(CameraHttpException("/catalog failed with HTTP 503", 503, "busy")))
        assertTrue(WifiSyncForegroundService.cameraAnswered(IllegalArgumentException("Not a DCF folder: ")))
        assertTrue(WifiSyncForegroundService.cameraAnswered(org.json.JSONException("bad answer")))
        assertFalse(WifiSyncForegroundService.cameraAnswered(java.net.SocketTimeoutException("Read timed out")))
        assertFalse(WifiSyncForegroundService.cameraAnswered(java.io.IOException("write failed: ENOSPC (No space left on device)")))
        assertFalse(WifiSyncForegroundService.cameraAnswered(CameraHttpException("CRC-32 mismatch")))
    }

    @Test
    fun anotherFailureIsAnotherReason() {
        assertNotEquals(
            WifiSyncForegroundService.retryReason("Camera Wi-Fi network not bound"),
            WifiSyncForegroundService.retryReason("connect timed out")
        )
    }
}
