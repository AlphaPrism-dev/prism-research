package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * The camera's queue kept between turns: a turn soon after reads nothing
 * again, and the list is read whole as soon as it may have changed.
 */
class QueueListingTest {
    private var clock = 0L
    private val camera = (1..6).associateWith { ManifestEntry(it, "DSC%05d.ARW".format(it), "ARW", 1000L, 0L, "", "102MSDCF") }
        .toMutableMap()
    private var fetches = 0

    private fun fetch(after: Int): List<ManifestEntry> {
        fetches++
        return camera.values.filter { it.seqId > after }.sortedBy { it.seqId }
    }

    private val listing = QueueListing(maxAgeNanos = 30_000_000_000L, nanoTime = { clock })

    private fun read(watermark: Int = 0, head: Int = 6, id: String = "cam") =
        listing.entries(id, watermark, head, ::fetch).map { it.seqId }

    @Test
    fun aTurnSoonAfterReadsNothingAgain() {
        assertEquals((1..6).toList(), read())
        clock += 5_000_000_000L
        assertEquals((1..6).toList(), read())
        assertEquals(1, fetches)
    }

    @Test
    fun filesAckedLeaveTheListAtOnce() {
        read()
        listing.acked(4)
        assertEquals(listOf(1, 2, 3, 5, 6), read())
        // The watermark passed 2: everything up to it was acked.
        assertEquals(listOf(3, 5, 6), read(watermark = 2))
        assertEquals(1, fetches)
    }

    @Test
    fun aNewPhotoAnOldListOrAQueueStartedOverReadItAgain() {
        read()
        camera[7] = ManifestEntry(7, "DSC00007.ARW", "ARW", 1000L, 0L, "", "102MSDCF")
        assertEquals((1..7).toList(), read(head = 7))
        assertEquals(2, fetches)

        clock += 31_000_000_000L
        read(head = 7)
        assertEquals("30 s old: a file may have grown", 3, fetches)

        read(watermark = 3, head = 7)
        read(watermark = 0, head = 7)
        assertEquals("the watermark went back", 4, fetches)
    }

    @Test
    fun anotherCameraOrSessionReadsItAgain() {
        read()
        read(id = "other")
        assertEquals(2, fetches)
        listing.forget()
        read(id = "other")
        assertEquals(3, fetches)
        assertEquals(3, listing.reads)
    }
}
