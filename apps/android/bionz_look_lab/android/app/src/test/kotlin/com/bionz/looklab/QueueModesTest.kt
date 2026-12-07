package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private const val MB = 1024L * 1024L

private fun entry(seq: Int, n: Int, ext: String = "ARW", size: Long = 24 * MB) =
    ManifestEntry(seq, "DSC%05d.$ext".format(n), ext, size, 0L, "", "100MSDCF")

/**
 * The camera's queue (LiveSyncPass with CatalogQueuePolicy): every photo
 * gets its preview, new photos first, and a full file only when asked for,
 * with a catalog or without one (its queue alone).
 */
private class QueueIo(private val onPreviewed: (ManifestEntry) -> Unit = {}) : LiveSyncIo {
    val calls = ArrayList<String>()
    val synced = HashSet<String>()
    val polls = ArrayDeque<List<ManifestEntry>?>()
    val views = ArrayList<LiveSyncView>()
    var running = true

    override fun isSynced(entry: ManifestEntry) = entry.name in synced
    override fun hasCachedPreview(entry: ManifestEntry) = false

    override fun fetchPreview(entry: ManifestEntry): PreviewFetch {
        calls.add("preview ${entry.seqId}")
        return PreviewFetch.Jpeg(byteArrayOf(-1, -40, 1))
    }

    override fun onPreview(entry: ManifestEntry, jpeg: ByteArray) = onPreviewed(entry)

    override fun transfer(entry: ManifestEntry, control: TransferControl): TransferEnd {
        calls.add("full ${entry.seqId}")
        control.progress(entry.sizeBytes)
        calls.add("ack ${entry.seqId}")
        synced.add(entry.name)
        return TransferEnd.Done(DownloadResult(entry.sizeBytes, "00000000", 0L))
    }

    override fun ack(entry: ManifestEntry, sizeBytes: Long, crc32Hex: String, watermarkCap: Int) {
        calls.add("ack ${entry.seqId}")
    }

    override fun skip(entry: ManifestEntry, watermarkCap: Int) {
        calls.add("skip ${entry.seqId}")
    }

    override fun pollNew(afterSeq: Int): List<ManifestEntry>? = if (polls.isEmpty()) emptyList() else polls.removeFirst()
    override fun cameraBytesPending() = -1L
    override fun hasLanded(entry: ManifestEntry) = false
    override fun keepGoing() = running
    override fun publish(view: LiveSyncView) {
        views.add(view)
    }

    override fun log(message: String) {}
}

class QueueModesTest {
    private var now = 0L
    private val clock: () -> Long = { now += 1_000_000L; now }
    private var paused = false
    private var asked = false

    /** The ledger's rows: photos 1 and 2 were on the card at first contact, 5 and up are new. */
    private val rows = HashMap<String, CardRow>()
    private val withPreview = HashSet<String>()

    private fun rowOf(e: ManifestEntry): CardRow = rows.getOrPut(e.key) {
        val n = e.name.substring(3, 8).toInt()
        CardRow(e.folder, e.name, e.sizeBytes, ext = e.ext, baseline = n < 5)
    }

    private fun ask(e: ManifestEntry, urgent: Boolean) {
        rows[e.key] = rowOf(e).copy(requestedMs = 3L, urgent = urgent)
    }

    /** As the service: a preview fetched counts for its whole photo (RAW+JPG pair). */
    private fun io() = QueueIo { withPreview.add(rowOf(it).photoKey) }

    private fun policy(queueOnly: Boolean = false) = CatalogQueuePolicy(
        rowOf = ::rowOf,
        photoHasPreview = { it.photoKey in withPreview },
        paused = { paused },
        rowsChanged = { asked },
        queueOnly = queueOnly
    )

    private fun pass(
        io: QueueIo,
        entries: List<ManifestEntry>,
        policy: QueuePolicy,
        perFileAcks: Boolean = true,
        pollEveryStep: Boolean = false
    ) = LiveSyncPass(
        io, entries, LiveSyncSession(),
        PreviewPolicy().apply { anyFile = policy is CatalogQueuePolicy && !policy.leavesUnwanted() },
        Int.MAX_VALUE, clock,
        pollIntervalNanos = if (pollEveryStep) 0L else Long.MAX_VALUE,
        perFileAcks = perFileAcks,
        policy = policy
    )

    /** The queue after the camera's ON: the card's older pair, then a new pair. */
    private fun queue() = listOf(entry(1, 1), entry(2, 1, "JPG", 9 * MB), entry(3, 5), entry(4, 5, "JPG", 9 * MB))

    @Test
    fun aNewShotGetsItsPreviewAndIsNeverDownloadedUnasked() {
        val io = io().apply { polls.add(listOf(entry(5, 6))) }
        val outcome = pass(io, queue(), policy(), pollEveryStep = true).run()

        assertEquals(LiveSyncPass.Outcome.DONE, outcome)
        assertFalse("no full file nobody asked for", io.calls.any { it.startsWith("full") })
        // One preview per photo, new photos first (the one shot during the
        // pass too), then the card's older ones; each entry then acked
        // without a download so the queue frees its slot.
        assertEquals(
            listOf("preview 5", "preview 4", "skip 3", "skip 4", "skip 5", "preview 2", "skip 1", "skip 2"),
            io.calls
        )
        val v = io.views.last()
        assertEquals("nothing counts as coming", 0, v.filesTotal)
        assertTrue("no tile: the card's photos show from the ledger", v.items.isEmpty())
    }

    @Test
    fun aPairWithAPreviewAlreadyIsNotAskedAgain() {
        withPreview.add("100MSDCF/DSC00005")
        withPreview.add("100MSDCF/DSC00001")
        val io = io()
        pass(io, queue(), policy()).run()
        assertFalse(io.calls.any { it.startsWith("preview") })
    }

    @Test
    fun aPhotoAskedForComesThroughTheQueueWhenItIsThere() {
        ask(entry(1, 1), urgent = true)
        val io = io()
        pass(io, queue(), policy()).run()
        assertTrue(io.calls.containsAll(listOf("full 1", "ack 1")))
        assertFalse(io.calls.contains("skip 1"))
        assertFalse("only that one", io.calls.contains("full 3"))
    }

    @Test
    fun downloadAllWhilePausedLeavesTheQueuedFileForLater() {
        ask(entry(3, 5), urgent = false)
        paused = true
        val io = io()
        pass(io, queue(), policy()).run()
        // Acked without a download: the card serves it by name once resumed.
        assertTrue(io.calls.contains("skip 3"))
        assertFalse(io.calls.contains("full 3"))

        paused = false
        rows.clear()
        withPreview.clear()
        ask(entry(3, 5), urgent = false)
        val io2 = io()
        pass(io2, queue(), policy()).run()
        assertTrue(io2.calls.contains("full 3"))
    }

    @Test
    fun pauseHoldsEvenAPhotoAskedOnItsOwn() {
        ask(entry(3, 5), urgent = true)
        paused = true
        val io = io()
        pass(io, queue(), policy()).run()
        assertFalse(io.calls.contains("full 3"))
        assertTrue("its slot freed; the card serves it after Resume", io.calls.contains("skip 3"))
    }

    @Test
    fun anEntryWithoutItsFolderGetsNoCardPreviewAndIsOnlyAcked() {
        val noFolder = ManifestEntry(1, "_DSC0620.ARW", "ARW", 24 * MB, 0L, "")
        rows[noFolder.key] = CardRow("", "_DSC0620.ARW", 24 * MB)
        val io = io()
        pass(io, listOf(noFolder), policy()).run()
        assertEquals(listOf("skip 1"), io.calls)
    }

    @Test
    fun aChangeOfTheRowsEndsTheQueuePassBetweenSteps() {
        asked = true
        val io = io()
        assertEquals(LiveSyncPass.Outcome.YIELDED, pass(io, queue(), policy()).run())
        assertTrue(io.calls.isEmpty())
    }

    @Test
    fun cardRoutesOffPreviewsOfRawsOnlyAndNothingAckedUnasked() {
        // The camera refuses its card for now: /catalog, /cpreview, /cfile answer 403.
        val io = io()
        val outcome = pass(io, queue(), policy(queueOnly = true)).run()
        assertEquals(LiveSyncPass.Outcome.DONE, outcome)
        // The RAWs' previews (/preview/<seq>), new photo first; no JPEG
        // preview, no full file, no ack: each file stays in the camera's
        // queue, the only way to ask for it later.
        assertEquals(listOf("preview 3", "preview 1"), io.calls)
    }

    @Test
    fun cardRoutesOffAFileAskedForComesThroughTheQueue() {
        ask(entry(4, 5, "JPG", 9 * MB), urgent = true)
        ask(entry(1, 1), urgent = false)
        withPreview.add("100MSDCF/DSC00005")
        withPreview.add("100MSDCF/DSC00001")
        val io = io()
        pass(io, queue(), policy(queueOnly = true)).run()
        assertEquals(listOf("full 4", "ack 4", "full 1", "ack 1"), io.calls)

        // Paused: what is asked for waits in the queue, neither downloaded nor acked.
        rows.clear()
        ask(entry(1, 1), urgent = false)
        paused = true
        val io2 = io()
        pass(io2, queue(), policy(queueOnly = true)).run()
        assertFalse(io2.calls.any { it.startsWith("full") || it.startsWith("skip") || it.startsWith("ack") })
    }

    /**
     * The owner's test of 04/12: a WiFiSync without a catalog (the one the
     * phone pins) queued the card again after a restart, and the app
     * downloaded the RAWs on its own. Its queue now follows the same rules:
     * previews, nothing downloaded unasked, and nothing acked that the phone
     * did not get (the queue is its only way to the file). The photo the
     * phone keeps is acked, as always.
     */
    @Test
    fun withoutACatalogTheQueueBringsPreviewsAndAcksOnlyWhatThePhoneKeeps() {
        val io = io().apply { synced.add("DSC00001.ARW") }
        assertEquals(LiveSyncPass.Outcome.DONE, pass(io, queue(), policy(queueOnly = true)).run())
        // The new RAW's preview (no JPEG preview without a catalog), then
        // the copy the phone keeps acked; the rest waits in the queue.
        assertEquals(listOf("preview 3", "ack 1"), io.calls)
        val v = io.views.last()
        assertEquals("nothing counts as coming", 0, v.filesTotal)
        assertEquals("one preview wanted, done", 1 to 1, v.previewsDone to v.previewsTotal)
    }

    /** The owner's rule: a new shot first (as a preview), a photo asked for next, then the rest. */
    @Test
    fun withoutACatalogAPhotoAskedOnItsOwnComesBeforeTheOlderPreviews() {
        val backlog = listOf(entry(1, 1), entry(2, 2), entry(3, 3))
        ask(entry(1, 1), urgent = true)
        val io = io().apply { polls.add(listOf(entry(4, 6))) }
        pass(io, backlog, policy(queueOnly = true), pollEveryStep = true).run()
        assertEquals(
            listOf("preview 1", "preview 4", "full 1", "ack 1", "preview 3", "preview 2"),
            io.calls
        )
    }

    @Test
    fun withoutACatalogDownloadAllComesAfterThePreviewsAndPauseHoldsIt() {
        val backlog = listOf(entry(1, 1), entry(2, 2))
        ask(entry(1, 1), urgent = false)
        val io = io()
        pass(io, backlog, policy(queueOnly = true)).run()
        assertEquals(listOf("preview 2", "preview 1", "full 1", "ack 1"), io.calls)

        rows.clear()
        withPreview.clear()
        ask(entry(1, 1), urgent = false)
        paused = true
        val io2 = io()
        pass(io2, backlog, policy(queueOnly = true)).run()
        assertEquals("previews only, nothing acked", listOf("preview 2", "preview 1"), io2.calls)
    }

    /**
     * The owner's test of 04/12: Download on a photo of a card list kept
     * from a WiFiSync with a catalog showed "downloading one file" for ever.
     * Without a catalog, a file the queue does not list cannot come.
     */
    @Test
    fun aFileAskedForThatTheQueueDoesNotListCannotCome() {
        val inQueue = CardRow("100MSDCF", "DSC00001.ARW", 24 * MB, requestedMs = 5L)
        val oldList = CardRow("100MSDCF", "DSC00009.ARW", 24 * MB, requestedMs = 5L, urgent = true)
        val otherSize = CardRow("100MSDCF", "DSC00002.ARW", 25 * MB, requestedMs = 5L)
        val onPhone = CardRow("100MSDCF", "DSC00003.ARW", 24 * MB, requestedMs = 5L, downloaded = true)
        val queue = listOf(entry(1, 1), entry(2, 2), entry(3, 3))
        assertEquals(
            listOf(oldList, otherSize),
            unservableRequests(listOf(inQueue, oldList, otherSize, onPhone), queue)
        )
    }

    @Test
    fun withoutACatalogThePreviewsCountLikeTheCards() {
        val view = LiveSyncView(emptyList(), 0, 0, 0L, 0L, 0.0, previewsDone = 3, previewsTotal = 10, previewsSupported = true)
        val card = queuePreviewsView(view)
        assertEquals(3, card.previewsDone)
        assertEquals(7, card.previewsLeft)
        assertEquals(10, card.previewsTotal)
        assertEquals("no file counted", 0, card.filesLeft)
    }

    @Test
    fun theDefaultPolicyOfTheFirstVersionsStillDownloadsEverything() {
        // Tests only: the service always uses CatalogQueuePolicy.
        paused = true
        val io = io()
        pass(io, queue(), QueuePolicy.DEFAULT, perFileAcks = false).run()
        assertEquals(
            listOf("preview 3", "preview 1", "full 1", "ack 1", "full 2", "ack 2", "full 3", "ack 3", "full 4", "ack 4"),
            io.calls
        )
    }
}
