package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * The bar of the full files asked for ("Downloading files: 3 of 9", Pause,
 * Cancel): the same counts whichever way the files come, the camera's
 * queue or its card.
 */
class RequestTallyTest {
    private val tally = RequestTally()
    private val cam = "a6400test"

    private fun shown() = tally.applyTo(CardSyncView(previewsLeft = 4, filesDone = 99, filesLeft = 99))

    @Test
    fun whatIsLeftComesFromTheLedgerWhatCameFromTheFilesThatLanded() {
        tally.update(cam, files = 3, bytes = 300L)
        assertEquals(0, shown().filesDone)
        assertEquals(3, shown().filesLeft)
        assertEquals("the pass's other counts stay", 4, shown().previewsLeft)

        // Half of the first file in: still left, its bytes moving.
        tally.inflight(50L)
        assertEquals(50L, shown().bytesDone)
        assertEquals(250L, shown().bytesLeft)

        tally.update(cam, files = 2, bytes = 200L, landedBytes = 100L)
        assertEquals(1, shown().filesDone)
        assertEquals(2, shown().filesLeft)
        assertEquals(100L, shown().bytesDone)
        assertEquals(200L, shown().bytesLeft)

        // More asked for meanwhile: the same batch.
        tally.update(cam, files = 5, bytes = 500L)
        assertEquals(1 to 5, shown().filesDone to shown().filesLeft)
    }

    @Test
    fun aBatchEndsWhenNothingIsLeftAndTheNextCountsFromZero() {
        tally.update(cam, files = 1, bytes = 100L)
        tally.update(cam, files = 0, bytes = 0L, landedBytes = 100L)
        assertEquals(0 to 0, shown().filesDone to shown().filesLeft)

        tally.update(cam, files = 2, bytes = 200L)
        tally.update(cam, files = 1, bytes = 100L, landedBytes = 100L)
        // Cancel: the ledger has nothing asked for.
        tally.update(cam, files = 0, bytes = 0L)
        assertEquals(0 to 0, shown().filesDone to shown().filesLeft)
        tally.update(cam, files = 4, bytes = 400L)
        assertEquals(0 to 4, shown().filesDone to shown().filesLeft)
    }

    @Test
    fun anotherCameraCountsFromZero() {
        tally.update(cam, files = 2, bytes = 200L)
        tally.update(cam, files = 1, bytes = 100L, landedBytes = 100L)
        tally.update("other", files = 3, bytes = 300L)
        assertEquals(0 to 3, shown().filesDone to shown().filesLeft)
    }

    @Test
    fun aFileInFlightNeverShowsMoreThanWhatIsLeft() {
        tally.update(cam, files = 1, bytes = 100L)
        tally.inflight(150L)
        assertEquals(100L, shown().bytesDone)
        assertEquals(0L, shown().bytesLeft)
        tally.inflight(0L)
        assertEquals(0L, shown().bytesDone)
    }
}
