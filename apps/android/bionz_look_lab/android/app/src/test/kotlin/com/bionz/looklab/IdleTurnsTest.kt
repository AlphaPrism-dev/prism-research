package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The sync loop's guard: a turn that starts again at once without moving
 * anything waits first, so a pass that keeps giving way cannot ask the
 * camera again and again (20 /manifest a second in the owner's test).
 */
class IdleTurnsTest {
    @Test
    fun aTurnThatMovedNothingWaitsBeforeTheNext() {
        val turns = IdleTurns(pauseMs = 1_000L, logAfter = 3)
        assertEquals(1_000L, turns.again(moved = false))
        assertEquals(1_000L, turns.again(moved = false))
        assertFalse(turns.shouldLog())
        assertEquals(1_000L, turns.again(moved = false))
        assertTrue("said once, at the third", turns.shouldLog())
        turns.again(moved = false)
        assertFalse(turns.shouldLog())
    }

    @Test
    fun aTurnThatMovedSomethingGoesOnAtOnce() {
        val turns = IdleTurns()
        turns.again(moved = false)
        assertEquals(0L, turns.again(moved = true))
        assertEquals(0, turns.count)
    }

    @Test
    fun waitingForTheCameraStartsTheCountOver() {
        val turns = IdleTurns(logAfter = 2)
        turns.again(moved = false)
        turns.reset()
        turns.again(moved = false)
        assertFalse(turns.shouldLog())
    }

    @Test
    fun aLoopThatKeepsGivingWayAsksAtMostOncePerPause() {
        // 30 s of a pass that gives way at once, as in the owner's test.
        val turns = IdleTurns(pauseMs = 1_000L)
        var clockMs = 0L
        var requests = 0
        while (clockMs < 30_000L) {
            requests += 5 // /status and 4 manifest pages per turn
            clockMs += 5 + turns.again(moved = false)
        }
        assertTrue("$requests requests in 30 s", requests <= 5 * 30)
    }
}
