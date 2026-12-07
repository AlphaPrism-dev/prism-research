package com.bionz.looklab

import java.io.IOException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

private const val MB = 1024L * 1024L

private fun cardRow(n: Int, ext: String = "ARW", baseline: Boolean = true, size: Long = 24 * MB) =
    CardRow("100MSDCF", "DSC%05d.$ext".format(n), size, ext = ext, baseline = baseline)

private fun key(n: Int, ext: String = "ARW") = "100MSDCF/DSC%05d.$ext".format(n)

/**
 * The card as the ledger keeps it, and a camera that serves it, in memory. A
 * transfer writes into a partial file kept between attempts (a resumed one is
 * "full K from X") and records the file once it is whole.
 */
private class MemoryCatalogIo(rows: List<CardRow>) : CatalogIo {
    val rows = LinkedHashMap<String, CardRow>().apply { for (r in rows) put(r.rowKey, r) }
    val calls = ArrayList<String>()
    val views = ArrayList<CardSyncView>()
    val logs = ArrayList<String>()
    val previewAnswers = HashMap<String, PreviewFetch>()

    /** /cpreview of these keys fails on the phone or the link with this error. */
    val previewErrors = HashMap<String, Throwable>()

    /** /cfile of these keys fails with this error (a bad copy, a name the camera cannot take). */
    val fileErrors = HashMap<String, Throwable>()

    /** Files set aside for good, with why: no longer asked for. */
    val failed = ArrayList<String>()
    val parts = HashMap<String, Long>()

    /** Times each file was saved to the phone: once, never twice. */
    val saved = HashMap<String, Int>()

    /** Answers of the /status checks between steps, in order; false once they run out. */
    val arrivals = ArrayDeque<Boolean?>()

    /** The link drops during these files' first attempt, after their first chunk. */
    val dropOnce = HashSet<String>()

    /** /cfile of these keys answers this HTTP code. */
    val refused = HashMap<String, Int>()
    var asked = false
    var running = true

    /** Runs after each chunk of a download (key, bytes on the phone). */
    var afterChunk: (String, Long) -> Unit = { _, _ -> }

    fun row(key: String) = rows.values.first { it.key == key }

    /** A photo asked for on its own ([urgent]), or "Download all files". */
    fun ask(vararg keys: String, at: Long = 1L, urgent: Boolean = true) {
        for (k in keys) {
            val r = row(k)
            rows[r.rowKey] = r.copy(requestedMs = at, urgent = urgent)
        }
        asked = true
    }

    /** "Download all files": every file not on the phone, held by Pause. */
    fun downloadAll() = ask(*rows.values.filter { !it.downloaded }.map { it.key }.toTypedArray(), urgent = false)

    /** Cancel: what is still asked for is dropped. */
    fun cancel() {
        for ((k, r) in rows.toList()) rows[k] = r.copy(requestedMs = 0L, urgent = false)
        asked = true
    }

    fun previewsFetched() {
        for ((k, r) in rows.toList()) rows[k] = r.copy(preview = CardRow.PREVIEW_FETCHED)
    }

    override fun loadRows() = rows.values.toList()

    override fun fetchPreview(row: CardRow): PreviewFetch {
        calls.add("preview ${row.key}")
        previewErrors[row.key]?.let { throw it }
        return previewAnswers[row.key] ?: PreviewFetch.Jpeg(byteArrayOf(-1, -40, 1))
    }

    override fun fileFailed(row: CardRow, reason: String) {
        failed.add(row.key)
        rows[row.rowKey] = rows.getValue(row.rowKey).copy(requestedMs = 0L, urgent = false)
    }

    override fun onPreview(row: CardRow, jpeg: ByteArray) {
        rows[row.rowKey] = rows.getValue(row.rowKey).copy(preview = CardRow.PREVIEW_FETCHED)
    }

    override fun noPreview(row: CardRow) {
        rows[row.rowKey] = rows.getValue(row.rowKey).copy(preview = CardRow.PREVIEW_UNAVAILABLE)
    }

    override fun keptBytes(row: CardRow) = parts[row.key] ?: 0L

    override fun transfer(row: CardRow, control: TransferControl): TransferEnd {
        refused[row.key]?.let {
            calls.add("refused ${row.key}")
            throw CameraHttpException("/cfile/${row.key} HTTP $it", it)
        }
        fileErrors[row.key]?.let {
            calls.add("failed ${row.key}")
            throw it
        }
        if (!control.mayResume) parts.remove(row.key)
        val from = parts[row.key] ?: 0L
        calls.add(if (from > 0L) "full ${row.key} from $from" else "full ${row.key}")
        var at = from
        while (at < row.sizeBytes) {
            at = minOf(row.sizeBytes, at + row.sizeBytes / 2)
            parts[row.key] = at
            control.progress(at)
            if (dropOnce.remove(row.key)) throw IOException("Wi-Fi dropped")
            afterChunk(row.key, at)
        }
        parts.remove(row.key)
        saved[row.key] = (saved[row.key] ?: 0) + 1
        rows[row.rowKey] = rows.getValue(row.rowKey).copy(downloaded = true, requestedMs = 0L, urgent = false)
        return TransferEnd.Done(DownloadResult(row.sizeBytes, "00000000", from))
    }

    override fun newArrivals(): Boolean? {
        calls.add("status")
        return if (arrivals.isEmpty()) false else arrivals.removeFirst()
    }

    override fun requestsChanged() = asked.also { asked = false }

    override fun keepGoing() = running

    override fun publish(view: CardSyncView) {
        views.add(view)
    }

    override fun log(message: String) {
        logs.add(message)
    }

    fun steps() = calls.filter { it != "status" }
}

class CatalogPassTest {
    private var now = 0L
    private val clock: () -> Long = { now += 1_000_000L; now }
    private var paused = false

    private fun pass(
        io: MemoryCatalogIo,
        queueDrained: Boolean = true,
        pollEveryStep: Boolean = false,
        unreadable: UnreadableFiles = UnreadableFiles()
    ) = CatalogPass(
        io = io,
        planner = CatalogPlanner({ paused }) { unreadable.isWaiting(it.key, now) },
        queueDrained = queueDrained,
        paused = { paused },
        nanoTime = clock,
        pollIntervalNanos = if (pollEveryStep) 0L else Long.MAX_VALUE,
        unreadable = unreadable
    )

    /** A RAW+JPG pair and a JPG on the card at first contact, one RAW shot since. */
    private fun card() = listOf(
        cardRow(1), cardRow(1, "JPG", size = 9 * MB), cardRow(2, "JPG", size = 9 * MB),
        cardRow(3, baseline = false)
    )

    @Test
    fun theWholeCardsPreviewsComeByThemselvesAndNoFullFile() {
        val io = MemoryCatalogIo(card())

        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())

        // Newest photo first, one per photo (the RAW's for a pair), old or new.
        assertEquals(listOf("preview ${key(3)}", "preview ${key(2, "JPG")}", "preview ${key(1)}"), io.steps())
        assertTrue("never a full file nobody asked for", io.saved.isEmpty())
        // A preview fetched once is not fetched again.
        io.calls.clear()
        pass(io).run()
        assertTrue(io.steps().isEmpty())
    }

    @Test
    fun aRawWithoutAPreviewGivesWayToItsJpg() {
        val io = MemoryCatalogIo(card()).apply { previewAnswers[key(1)] = PreviewFetch.NotAvailable }
        pass(io).run()
        assertEquals(
            listOf("preview ${key(3)}", "preview ${key(2, "JPG")}", "preview ${key(1)}", "preview ${key(1, "JPG")}"),
            io.steps()
        )
        assertEquals(CardRow.PREVIEW_UNAVAILABLE, io.row(key(1)).preview)
    }

    @Test
    fun aPhotoAskedForOnItsOwnComesFirstThenThePreviews() {
        val io = MemoryCatalogIo(card())
        io.ask(key(1), key(1, "JPG"))
        pass(io).run()
        assertEquals(
            listOf("full ${key(1)}", "full ${key(1, "JPG")}", "preview ${key(3)}", "preview ${key(2, "JPG")}"),
            io.steps()
        )
    }

    @Test
    fun downloadAllFilesBringsEveryFileAfterThePreviewsAndThenStops() {
        val io = MemoryCatalogIo(card())
        io.downloadAll()
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals(
            listOf(
                "preview ${key(3)}", "preview ${key(2, "JPG")}", "preview ${key(1)}",
                "full ${key(1)}", "full ${key(1, "JPG")}", "full ${key(2, "JPG")}", "full ${key(3)}"
            ),
            io.steps()
        )
        assertTrue(io.saved.values.all { it == 1 })
        assertEquals(0, io.views.last().filesLeft)
        assertEquals(4, io.views.last().filesDone)
    }

    @Test
    fun pauseHoldsEveryFullFileAfterTheFileInFlight() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            downloadAll()
            // Pause pressed while the first file arrives.
            afterChunk = { k, _ -> if (k == key(1)) paused = true }
        }

        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals("the file in flight ends, nothing after it", listOf("full ${key(1)}"), io.steps())
        assertEquals(1, io.saved[key(1)])
        assertTrue(io.views.last().paused)
        assertEquals("what waits is still counted", 3, io.views.last().filesLeft)

        // Paused: a photo asked for on its own waits too.
        io.calls.clear()
        io.ask(key(3), at = 9L)
        pass(io).run()
        assertTrue(io.steps().isEmpty())

        // Resume: that photo first, then the rest where it was.
        paused = false
        io.calls.clear()
        pass(io).run()
        assertEquals(listOf("full ${key(3)}", "full ${key(1, "JPG")}", "full ${key(2, "JPG")}"), io.steps())
        assertTrue(io.saved.values.all { it == 1 })
    }

    @Test
    fun pauseLeavesThePreviewsComing() {
        paused = true
        val io = MemoryCatalogIo(card()).apply { downloadAll() }
        pass(io).run()
        assertEquals(listOf("preview ${key(3)}", "preview ${key(2, "JPG")}", "preview ${key(1)}"), io.steps())
    }

    @Test
    fun cancelStopsWhatIsLeftAndKeepsWhatCame() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            downloadAll()
            afterChunk = { k, at -> if (k == key(1) && at == 24 * MB) cancel() }
        }
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals(listOf("full ${key(1)}"), io.steps())
        assertTrue("kept", io.row(key(1)).downloaded)
        assertFalse(io.row(key(1, "JPG")).downloaded)
        assertEquals(0, io.views.last().filesLeft)
    }

    @Test
    fun theQueuesNewPhotosGoFirst() {
        val io = MemoryCatalogIo(card()).apply {
            arrivals.addAll(listOf(false, true))
        }
        val outcome = pass(io, pollEveryStep = true).run()
        assertEquals(CatalogPass.Outcome.NEW_ARRIVALS, outcome)
        assertEquals(listOf("status", "preview ${key(3)}", "status"), io.calls)
    }

    @Test
    fun whileTheQueueStillHasNewPhotosOnlyPhotosAskedOnTheirOwnGo() {
        val io = MemoryCatalogIo(card()).apply { downloadAll() }
        io.ask(key(2, "JPG"))
        assertEquals(CatalogPass.Outcome.DONE, pass(io, queueDrained = false).run())
        assertEquals(listOf("full ${key(2, "JPG")}"), io.steps())
    }

    @Test
    fun aDroppedLinkResumesTheFileWithoutADuplicate() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            dropOnce.add(key(3))
            ask(key(3))
        }
        try {
            pass(io).run()
            fail("the link dropped")
        } catch (_: IOException) {
        }
        assertEquals(12 * MB, io.parts[key(3)])

        // The sync loop connects again; a new pass resumes the file.
        io.calls.clear()
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals(listOf("full ${key(3)} from ${12 * MB}"), io.steps())
        assertEquals(1, io.saved[key(3)])
        assertTrue(io.row(key(3)).downloaded)
    }

    @Test
    fun aRestartPicksUpTheFilesAskedFor() {
        // The phone restarted: the requests were kept in the ledger.
        val rows = card().map {
            when (it.key) {
                key(2, "JPG") -> it.copy(requestedMs = 5L, urgent = true)
                key(1) -> it.copy(requestedMs = 4L)
                else -> it
            }
        }
        val io = MemoryCatalogIo(rows).apply { previewsFetched() }
        pass(io).run()
        assertEquals(listOf("full ${key(2, "JPG")}", "full ${key(1)}"), io.steps())
    }

    @Test
    fun filesAskedForDuringThePassComeNext() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            downloadAll()
            afterChunk = { k, at -> if (k == key(1) && at == 24 * MB) ask(key(3), at = 9L) }
        }
        pass(io).run()
        assertEquals(
            listOf("full ${key(1)}", "full ${key(3)}", "full ${key(1, "JPG")}", "full ${key(2, "JPG")}"),
            io.steps()
        )
    }

    @Test
    fun aFileTheCameraRefusesIsSetAsideWhileTheOthersCome() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            refused[key(1)] = 503
            downloadAll()
        }
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals(
            listOf("refused ${key(1)}", "full ${key(1, "JPG")}", "full ${key(2, "JPG")}", "full ${key(3)}"),
            io.steps()
        )
        assertFalse(io.row(key(1)).downloaded)
    }

    @Test
    fun aRowWithoutItsFolderIsNeverAskedOfTheCamera() {
        // A queue entry seen without its folder (the essai of 01/12: asked
        // for, then "Not a DCF folder" once a second for ever).
        val noFolder = CardRow("", "_DSC0620.ARW", 24 * MB, requestedMs = 5L, urgent = true)
        val io = MemoryCatalogIo(card() + noFolder)
        pass(io).run()
        assertFalse(io.steps().any { it.contains("_DSC0620") })
    }

    @Test
    fun aNameTheCameraCannotBeAskedForIsSetAsideNotRetriedForEver() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            ask(key(1), key(3))
        }
        val failing = object : CatalogIo by io {
            override fun transfer(row: CardRow, control: TransferControl): TransferEnd {
                if (row.key == key(1)) {
                    io.calls.add("bad name ${row.key}")
                    throw IllegalArgumentException("Not a DCF folder")
                }
                return io.transfer(row, control)
            }
        }
        val unreadable = UnreadableFiles()
        val p = CatalogPass(
            io = failing,
            planner = CatalogPlanner({ paused }) { unreadable.isWaiting(it.key, now) },
            queueDrained = true,
            paused = { paused },
            nanoTime = clock,
            pollIntervalNanos = Long.MAX_VALUE,
            unreadable = unreadable
        )
        assertEquals(CatalogPass.Outcome.DONE, p.run())
        assertEquals(listOf("bad name ${key(1)}", "full ${key(3)}"), io.steps())
        assertEquals("set aside for good, and said", listOf(key(1)), io.failed)
        assertEquals(0L, io.row(key(1)).requestedMs)
    }

    @Test
    fun aFileThatKeepsFailingIsSetAsideAfterThreeTriesAndTheOthersCome() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            fileErrors[key(1)] = CameraHttpException("CRC-32 mismatch: local=1 camera=2")
            downloadAll()
        }
        // No wait between tries here: the third failure gives up.
        val unreadable = UnreadableFiles(firstWaitNanos = 0L, maxWaitNanos = 0L)
        assertEquals(CatalogPass.Outcome.DONE, pass(io, unreadable = unreadable).run())
        assertEquals(3, io.steps().count { it == "failed ${key(1)}" })
        assertEquals(listOf(key(1)), io.failed)
        assertTrue(io.row(key(1, "JPG")).downloaded)
        assertTrue(io.row(key(3)).downloaded)
    }

    @Test
    fun aLinkFailureIsTheLoopsNotTheFiles() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            fileErrors[key(1)] = java.net.SocketException("Connection reset")
            ask(key(1))
        }
        try {
            pass(io).run()
            fail("the sync loop retries the connection")
        } catch (_: java.net.SocketException) {
        }
        assertTrue(io.failed.isEmpty())
        assertTrue(io.row(key(1)).requestedMs > 0L)
    }

    @Test
    fun aPreviewThatCannotBeAskedForIsLeftOutAndThePassGoesOn() {
        val io = MemoryCatalogIo(card()).apply {
            previewErrors[key(3)] = IllegalArgumentException("Not a DCF folder")
        }
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        assertEquals(
            listOf("preview ${key(3)}", "preview ${key(2, "JPG")}", "preview ${key(1)}"),
            io.steps()
        )
        assertEquals(CardRow.PREVIEW_UNAVAILABLE, io.row(key(3)).preview)
    }

    @Test
    fun aQueueWithoutFoldersIsTheWatchedFolders() {
        assertEquals("102MSDCF", queueFolderOf("A:/DCIM/102MSDCF", allFolders = false))
        assertEquals("102MSDCF", queueFolderOf("A:/DCIM/102MSDCF/", allFolders = false))
        assertNull("every folder: cannot be told", queueFolderOf("A:/DCIM/102MSDCF", allFolders = true))
        assertNull(queueFolderOf("", allFolders = false))
        assertNull(queueFolderOf("A:/DCIM", allFolders = false))
        val filled = withQueueFolder(
            listOf(
                ManifestEntry(1, "_DSC0620.ARW", "ARW", 10L, 0L, ""),
                ManifestEntry(2, "DSC00002.ARW", "ARW", 10L, 0L, "", "101MSDCF")
            ),
            "102MSDCF"
        )
        assertEquals(listOf("102MSDCF", "101MSDCF"), filled.map { it.folder })
    }

    @Test
    fun aNewCameraSessionEndsThePass() {
        val io = MemoryCatalogIo(card()).apply { arrivals.add(null) }
        assertEquals(CatalogPass.Outcome.CAMERA_RESTARTED, pass(io, pollEveryStep = true).run())
        assertTrue(io.steps().isEmpty())
    }

    @Test
    fun stopEndsThePassBetweenFiles() {
        val io = MemoryCatalogIo(card()).apply {
            previewsFetched()
            downloadAll()
            afterChunk = { k, _ -> if (k == key(1)) running = false }
        }
        assertEquals(CatalogPass.Outcome.STOPPED, pass(io).run())
        assertEquals(listOf("full ${key(1)}"), io.steps())
        assertEquals(1, io.saved[key(1)])
    }

    @Test
    fun theViewCountsThePreviewsAndTheFilesAskedFor() {
        val io = MemoryCatalogIo(card())
        io.ask(key(2, "JPG"))
        val p = pass(io)
        io.running = false
        p.run()
        val v = io.views.last()
        assertEquals(1, v.filesLeft)
        assertEquals(9 * MB, v.bytesLeft)
        assertEquals(3, v.previewsLeft)
        assertEquals("three photos, the RAW+JPG pair one of them", 3, v.previewsTotal)
    }

    @Test
    fun thePreviewsAreCountedOutOfTheCardsPhotos() {
        val io = MemoryCatalogIo(card())
        assertEquals(CatalogPass.Outcome.DONE, pass(io).run())
        val v = io.views.last()
        // "Loading previews · 3 of 3": every photo has its preview now.
        assertEquals(3, v.previewsTotal)
        assertEquals(0, v.previewsLeft)
    }
}
