package com.bionz.looklab

// Photos deleted on the camera, with a WiFiSync without a catalog. Its queue
// keeps a file deleted on the card: /manifest still lists it, and its /file
// and /preview answer 503 "open_failed" once the camera cannot open it. The
// phone looks at each queued file now and then (one byte of it), and a file
// the camera twice fails to open is no longer "on the camera" in the app.
// Nothing is deleted on the phone, and nothing is acknowledged. Plain
// Kotlin, no Android types (QueuePresenceTest).

/** What GET /file/<seq> for its first byte said of a queued file. */
enum class FilePresence {
    /** The camera opened it. */
    PRESENT,

    /** The camera could not open it (503 "open_failed"): deleted on the card, or a passing refusal. */
    OPEN_FAILED,

    /** No longer in the queue (404 "unknown_seq": acknowledged, or replaced by its RAW). */
    NOT_QUEUED,

    /** Anything else: it says nothing of the file. */
    UNKNOWN;

    companion object {
        fun of(statusCode: Int, errorCode: String?): FilePresence = when {
            statusCode == 200 || statusCode == 206 -> PRESENT
            statusCode == 503 && errorCode == "open_failed" -> OPEN_FAILED
            statusCode == 404 && errorCode == "unknown_seq" -> NOT_QUEUED
            else -> UNKNOWN
        }
    }
}

/** A look at queued files: those still on the card, those gone, and whether every one was looked at. */
data class PresenceResult(
    val present: List<ManifestEntry>,
    val gone: List<ManifestEntry>,
    val complete: Boolean
)

/**
 * Looks at [entries] with [probe], one at a time ([pace] between two), and
 * again at those the camera could not open, after [confirmPause]: a file
 * the camera fails to open twice is gone, one that opens is present.
 * [keepGoing] false stops the look (Stop, a tap in the app, a new photo):
 * what was seen so far is kept, and the result is not complete. Network
 * failures of [probe] throw.
 */
fun lookAtQueue(
    entries: List<ManifestEntry>,
    probe: (ManifestEntry) -> FilePresence,
    pace: () -> Unit = {},
    confirmPause: () -> Unit = {},
    keepGoing: () -> Boolean = { true }
): PresenceResult {
    val present = ArrayList<ManifestEntry>()
    val failedOnce = ArrayList<ManifestEntry>()
    var first = true
    fun look(e: ManifestEntry): FilePresence? {
        if (!keepGoing()) return null
        if (!first) pace()
        first = false
        return probe(e)
    }
    for (e in entries) {
        when (look(e) ?: return PresenceResult(present, emptyList(), false)) {
            FilePresence.PRESENT -> present.add(e)
            FilePresence.OPEN_FAILED -> failedOnce.add(e)
            FilePresence.NOT_QUEUED, FilePresence.UNKNOWN -> {}
        }
    }
    val gone = ArrayList<ManifestEntry>()
    if (failedOnce.isNotEmpty()) {
        if (!keepGoing()) return PresenceResult(present, gone, false)
        confirmPause()
        for (e in failedOnce) {
            when (look(e) ?: return PresenceResult(present, gone, false)) {
                FilePresence.PRESENT -> present.add(e)
                FilePresence.OPEN_FAILED -> gone.add(e)
                FilePresence.NOT_QUEUED, FilePresence.UNKNOWN -> {}
            }
        }
    }
    return PresenceResult(present, gone, true)
}

/**
 * When the queue of a camera without a catalog is looked at, and which of
 * its files. On its own every [intervalMs], a round of [newest] newest
 * files (deleted on the camera most often: a shot reviewed and thrown
 * away) and [rotating] others, taken in turn from the newest down so the
 * whole queue is seen over a few rounds; every file when the user asks
 * (pull to refresh). Worker thread only.
 */
class QueuePresenceSchedule(
    private val intervalMs: Long = INTERVAL_MS,
    private val newest: Int = NEWEST,
    private val rotating: Int = ROTATING
) {
    private var lastRoundMs: Long? = null
    private var askedAll = false

    /** The next rotating file is the newest one below this seq. */
    private var below = Int.MAX_VALUE

    /** The user asked to look at the camera again: every file, at the next turn. */
    fun askAll() {
        askedAll = true
    }

    val allAsked: Boolean get() = askedAll

    fun due(nowMs: Long): Boolean = askedAll || lastRoundMs.let { it == null || nowMs - it >= intervalMs }

    /** The files to look at in this round, newest first. */
    fun pick(entries: List<ManifestEntry>): List<ManifestEntry> {
        val newestFirst = entries.sortedByDescending { it.seqId }
        if (askedAll) return newestFirst
        val head = newestFirst.take(newest)
        val rest = newestFirst.drop(newest)
        if (rest.isEmpty()) return head
        // Going on below the last round's, then from the top again.
        val turn = rest.filter { it.seqId < below } + rest.filter { it.seqId >= below }
        val taken = turn.take(rotating)
        below = taken.lastOrNull()?.seqId ?: Int.MAX_VALUE
        return head + taken
    }

    /** A round ended at [nowMs]; [complete]: every file it picked was looked at. */
    fun done(nowMs: Long, complete: Boolean) {
        lastRoundMs = nowMs
        if (complete) askedAll = false
    }

    companion object {
        /** Two minutes: a deleted photo leaves the gallery within about that. */
        const val INTERVAL_MS = 120_000L
        const val NEWEST = 8
        const val ROTATING = 16
    }
}
