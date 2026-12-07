package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private fun queued(seq: Int) = ManifestEntry(seq, "DSC%05d.ARW".format(seq), "ARW", 24_000_000L, 0L, "", "100MSDCF")

/**
 * Photos deleted on a camera without a catalog (QueuePresence.kt): its
 * queue keeps them, /file answers 503 "open_failed"; the phone looks at one
 * byte of each queued file, twice for one the camera cannot open.
 */
class QueuePresenceTest {
    @Test
    fun theCamerasAnswersAreReadAsWiFiSyncGivesThem() {
        assertEquals(FilePresence.PRESENT, FilePresence.of(206, null))
        assertEquals(FilePresence.PRESENT, FilePresence.of(200, null))
        assertEquals(FilePresence.OPEN_FAILED, FilePresence.of(503, "open_failed"))
        assertEquals(FilePresence.NOT_QUEUED, FilePresence.of(404, "unknown_seq"))
        assertEquals("busy is not a deletion", FilePresence.UNKNOWN, FilePresence.of(503, "busy"))
        assertEquals(FilePresence.UNKNOWN, FilePresence.of(404, "no_route"))
    }

    @Test
    fun aFileTheCameraTwiceCannotOpenIsGoneOnceIsNot() {
        val answers = mapOf(
            1 to ArrayDeque(listOf(FilePresence.PRESENT)),
            2 to ArrayDeque(listOf(FilePresence.OPEN_FAILED, FilePresence.OPEN_FAILED)),
            // A passing refusal: it opens at the second look.
            3 to ArrayDeque(listOf(FilePresence.OPEN_FAILED, FilePresence.PRESENT)),
            4 to ArrayDeque(listOf(FilePresence.NOT_QUEUED))
        )
        val asked = ArrayList<Int>()
        var paces = 0
        var confirms = 0
        val result = lookAtQueue(
            (1..4).map(::queued),
            probe = { asked.add(it.seqId); answers.getValue(it.seqId).removeFirst() },
            pace = { paces++ },
            confirmPause = { confirms++ }
        )
        assertEquals(listOf(1, 3), result.present.map { it.seqId }.sorted())
        assertEquals(listOf(2), result.gone.map { it.seqId })
        assertTrue(result.complete)
        assertEquals("each once, then the two that failed again", listOf(1, 2, 3, 4, 2, 3), asked)
        assertEquals("paced between two looks", 5, paces)
        assertEquals(1, confirms)
    }

    @Test
    fun nothingFailedNoSecondLook() {
        var confirms = 0
        val result = lookAtQueue(listOf(queued(1)), probe = { FilePresence.PRESENT }, confirmPause = { confirms++ })
        assertEquals(0, confirms)
        assertEquals(1, result.present.size)
    }

    @Test
    fun aLookThatGivesWayKeepsWhatItSawAndSaysSo() {
        var left = 2
        val result = lookAtQueue(
            (1..4).map(::queued),
            probe = { if (it.seqId == 2) FilePresence.OPEN_FAILED else FilePresence.PRESENT },
            keepGoing = { left-- > 0 }
        )
        assertFalse(result.complete)
        assertEquals(listOf(1), result.present.map { it.seqId })
        assertTrue("one failure is never a deletion", result.gone.isEmpty())
    }

    @Test
    fun onItsOwnEveryTwoMinutesTheNewestAndSomeOthersInTurn() {
        val s = QueuePresenceSchedule(intervalMs = 120_000L, newest = 2, rotating = 3)
        val queue = (1..10).map(::queued)
        assertTrue("first contact: at once", s.due(0L))
        assertEquals(listOf(10, 9, 8, 7, 6), s.pick(queue).map { it.seqId })
        s.done(1_000L, complete = true)
        assertFalse(s.due(60_000L))
        assertTrue(s.due(121_000L))
        assertEquals(listOf(10, 9, 5, 4, 3), s.pick(queue).map { it.seqId })
        assertEquals("then from the top of the others again", listOf(10, 9, 2, 1, 8), s.pick(queue).map { it.seqId })
    }

    @Test
    fun aPullLooksAtEveryFileUntilALookEndsWhole() {
        val s = QueuePresenceSchedule(intervalMs = 120_000L, newest = 2, rotating = 3)
        val queue = (1..10).map(::queued)
        s.done(0L, complete = true)
        s.askAll()
        assertTrue(s.due(1_000L))
        assertEquals((10 downTo 1).toList(), s.pick(queue).map { it.seqId })
        s.done(2_000L, complete = false)
        assertTrue("cut short: again at the next turn", s.due(3_000L))
        assertTrue(s.allAsked)
        s.done(4_000L, complete = true)
        assertFalse(s.allAsked)
        assertFalse(s.due(5_000L))
    }
}
