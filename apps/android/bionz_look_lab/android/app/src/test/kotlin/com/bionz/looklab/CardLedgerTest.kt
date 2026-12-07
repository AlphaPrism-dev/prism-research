package com.bionz.looklab

import android.content.Context
import java.io.File
import java.nio.file.Files
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class CardLedgerTest {
    private lateinit var context: Context
    private lateinit var ledger: CardLedger
    private val cam = "a6400test"

    @Before
    fun setUp() {
        context = RuntimeEnvironment.getApplication()
        context.deleteDatabase("bionz_card_ledger.db")
        ledger = CardLedger(context)
    }

    @After
    fun tearDown() {
        ledger.close()
        context.deleteDatabase("bionz_card_ledger.db")
    }

    private fun e(n: Int, ext: String = "ARW", size: Long = 1000L) =
        CardEntry("100MSDCF", "DSC%05d.$ext".format(n), ext, size, date = 100L + n)

    private fun readCard(vararg entries: CardEntry, onPhone: (CardEntry) -> Boolean = { false }) {
        ledger.noteContact(cam, 1L)
        ledger.merge(cam, entries.toList(), 1L, onPhone)
        ledger.finishScan(cam, entries.mapTo(HashSet()) { CardLedger.rowKey(it.folder, it.name, it.sizeBytes) })
    }

    @Test
    fun theFirstReadOfTheCardIsTheBaselineAndLaterPhotosAreNew() {
        assertFalse(ledger.baselineDone(cam))
        readCard(e(1), e(2))
        assertTrue(ledger.baselineDone(cam))

        // A shot taken since: listed by the queue, then by the next read.
        val shot = ledger.noteQueued(cam, ManifestEntry(9, "DSC00003.ARW", "ARW", 1000L, 0L, "", "100MSDCF"), 2L) { false }!!
        readCard(e(1), e(2), e(3))

        val rows = ledger.rows(cam).associateBy { it.name }
        assertTrue(rows.getValue("DSC00001.ARW").baseline)
        assertTrue(rows.getValue("DSC00002.ARW").baseline)
        assertFalse("new", shot.baseline)
        assertFalse("still new after the next read", rows.getValue("DSC00003.ARW").baseline)
        assertEquals(103L, rows.getValue("DSC00003.ARW").date)
    }

    @Test
    fun aFormattedCardStartingAgainAtTheSameNameIsAnotherFile() {
        readCard(e(1, size = 1000L))
        // Same folder and name, another size: another photo, and a new one.
        readCard(e(1, size = 2222L))
        val rows = ledger.rows(cam)
        assertEquals(2, rows.size)
        val old = rows.first { it.sizeBytes == 1000L }
        val fresh = rows.first { it.sizeBytes == 2222L }
        assertFalse("no longer on the card", old.onCard)
        assertTrue(fresh.onCard)
        assertFalse(fresh.baseline)
    }

    @Test
    fun aReadThatMetASuspiciousPageMarksNothingGone() {
        readCard(e(1), e(2))
        ledger.noteContact(cam, 1L)
        ledger.finishScan(cam, setOf(CardLedger.rowKey("100MSDCF", "DSC00001.ARW", 1000L)), markGone = false)
        assertTrue(ledger.rows(cam).all { it.onCard })
    }

    @Test
    fun aPhotoAlreadyOnThePhoneIsNeverFetchedAgain() {
        readCard(e(1), e(2)) { it.name == "DSC00002.ARW" }
        val rows = ledger.rows(cam).associateBy { it.name }
        assertFalse(rows.getValue("DSC00001.ARW").downloaded)
        assertTrue(rows.getValue("DSC00002.ARW").downloaded)
    }

    @Test
    fun downloadAllIsNotUrgentAPhotoAskedOnItsOwnIsAndCancelDropsBoth() {
        readCard(e(1), e(2), e(3))
        ledger.request(cam, listOf("100MSDCF/DSC00001.ARW", "100MSDCF/DSC00002.ARW"), 10L, urgent = false)
        ledger.request(cam, listOf("100MSDCF/DSC00002.ARW"), 20L, urgent = true)
        val rows = ledger.rows(cam).associateBy { it.name }
        assertFalse(rows.getValue("DSC00001.ARW").urgent)
        assertTrue(rows.getValue("DSC00002.ARW").urgent)
        // Asked again within "Download all files": still urgent.
        ledger.request(cam, listOf("100MSDCF/DSC00002.ARW"), 30L, urgent = false)
        assertTrue(ledger.rows(cam).first { it.name == "DSC00002.ARW" }.urgent)

        ledger.setDownloaded(cam, rows.getValue("DSC00001.ARW"))
        assertEquals(1, ledger.cancelRequests(cam))
        val after = ledger.rows(cam).associateBy { it.name }
        assertTrue("what came stays", after.getValue("DSC00001.ARW").downloaded)
        assertEquals(0L, after.getValue("DSC00002.ARW").requestedMs)
        assertFalse(after.getValue("DSC00002.ARW").urgent)
    }

    @Test
    fun aLedgerOfTheFirstVersionGetsTheUrgentColumn() {
        ledger.close()
        context.deleteDatabase("bionz_card_ledger.db")
        val path = context.getDatabasePath("bionz_card_ledger.db")
        path.parentFile?.mkdirs()
        android.database.sqlite.SQLiteDatabase.openOrCreateDatabase(path, null).use { db ->
            db.execSQL(
                "CREATE TABLE card_files (camera_id TEXT NOT NULL, folder TEXT NOT NULL, name TEXT NOT NULL, " +
                    "size_bytes INTEGER NOT NULL, ext TEXT NOT NULL DEFAULT '', date INTEGER NOT NULL DEFAULT 0, " +
                    "protected INTEGER NOT NULL DEFAULT -1, first_seen_ms INTEGER NOT NULL, " +
                    "baseline INTEGER NOT NULL DEFAULT 0, on_card INTEGER NOT NULL DEFAULT 1, " +
                    "preview INTEGER NOT NULL DEFAULT 0, downloaded INTEGER NOT NULL DEFAULT 0, " +
                    "acked INTEGER NOT NULL DEFAULT 0, requested_ms INTEGER NOT NULL DEFAULT 0, " +
                    "PRIMARY KEY (camera_id, folder, name, size_bytes))"
            )
            db.execSQL(
                "CREATE TABLE card_cameras (camera_id TEXT PRIMARY KEY, first_contact_ms INTEGER NOT NULL, " +
                    "baseline_done INTEGER NOT NULL DEFAULT 0)"
            )
            db.execSQL(
                "INSERT INTO card_files (camera_id, folder, name, size_bytes, first_seen_ms, requested_ms) " +
                    "VALUES ('$cam', '100MSDCF', 'DSC00001.ARW', 1000, 1, 5)"
            )
            // A queue entry stored without its folder by the first version.
            db.execSQL(
                "INSERT INTO card_files (camera_id, folder, name, size_bytes, first_seen_ms, requested_ms) " +
                    "VALUES ('$cam', '', '_DSC0620.ARW', 24832768, 1, 5)"
            )
            db.version = 1
        }
        ledger = CardLedger(context)
        val row = ledger.rows(cam).single()
        assertEquals("the folder-less row is gone", "100MSDCF", row.folder)
        assertEquals("old requests are not resumed", 0L, row.requestedMs)
        assertFalse(row.urgent)
    }

    @Test
    fun aFileWithoutItsFolderIsNeverStoredNorAskedFor() {
        readCard(e(1))
        ledger.merge(cam, listOf(CardEntry("", "_DSC0620.ARW", "ARW", 1000L)), 2L) { false }
        assertNull(ledger.noteQueued(cam, ManifestEntry(9, "_DSC0620.ARW", "ARW", 1000L, 0L, ""), 2L) { false })
        assertEquals(listOf("DSC00001.ARW"), ledger.rows(cam).map { it.name })
        assertEquals(0, ledger.request(cam, listOf("_DSC0620.ARW", "DSC00001.ARW"), 5L))
        assertEquals(1, ledger.request(cam, listOf("100MSDCF/DSC00001.ARW"), 5L))
        ledger.dropRequest(cam, ledger.rows(cam).single())
        assertEquals(0L, ledger.rows(cam).single().requestedMs)
    }

    @Test
    fun thePauseOfAnEarlierVersionIsNotCarriedOver() {
        SyncConfig.setPaused(context, true)
        SyncConfig.preferences(context).edit().remove("cardRevision").commit()
        SyncConfig.migrateCardState(context)
        assertFalse(SyncConfig.isPaused(context))
        // Once only: a Pause of this version stays.
        SyncConfig.setPaused(context, true)
        SyncConfig.migrateCardState(context)
        assertTrue(SyncConfig.isPaused(context))
        SyncConfig.setPaused(context, false)
    }

    /**
     * The owner's test of 01/12: "Download all files" taken by a build that
     * looped and downloaded nothing came back hours later through the next
     * build, which kept the app's data. A request never outlives its install.
     */
    @Test
    fun theFilesAskedForByAnEarlierInstallAreDroppedOnceAndWhatCameStays() {
        readCard(e(1), e(2), e(3))
        ledger.request(cam, listOf("100MSDCF/DSC00001.ARW"), 10L, urgent = true)
        ledger.request(cam, listOf("100MSDCF/DSC00002.ARW", "100MSDCF/DSC00003.ARW"), 10L, urgent = false)
        ledger.setDownloaded(cam, ledger.rows(cam).first { it.name == "DSC00003.ARW" })
        ledger.merge("other", listOf(e(1)), 1L) { false }
        assertEquals(1, ledger.request("other", listOf("100MSDCF/DSC00001.ARW"), 10L))
        SyncConfig.setPaused(context, true)

        // The build before this one kept no install stamp: its requests go.
        SyncConfig.migrateCardState(context, install = "1:1000")
        val rows = ledger.rows(cam).associateBy { it.name }
        assertTrue("nothing asked for", rows.values.all { it.requestedMs == 0L && !it.urgent })
        assertEquals("on every camera's card", 0L, ledger.rows("other").single().requestedMs)
        assertTrue("the file that came stays", rows.getValue("DSC00003.ARW").downloaded)
        assertFalse("Pause goes with them", SyncConfig.isPaused(context))

        // A restart of the same install keeps what was asked since, and Pause.
        ledger.request(cam, listOf("100MSDCF/DSC00001.ARW", "100MSDCF/DSC00002.ARW"), 20L, urgent = false)
        SyncConfig.setPaused(context, true)
        SyncConfig.migrateCardState(context, install = "1:1000")
        assertEquals(2, ledger.rows(cam).count { it.requestedMs > 0L })
        assertTrue(SyncConfig.isPaused(context))

        // Another APK over it (the same version code): dropped once.
        SyncConfig.migrateCardState(context, install = "1:2000")
        assertEquals(0, ledger.rows(cam).count { it.requestedMs > 0L })
        assertFalse(SyncConfig.isPaused(context))
        ledger.request(cam, listOf("100MSDCF/DSC00002.ARW"), 30L, urgent = false)
        SyncConfig.migrateCardState(context, install = "1:2000")
        assertEquals(1, ledger.rows(cam).count { it.requestedMs > 0L })
    }

    @Test
    fun theFilesStillAskedForAreCountedFromTheLedger() {
        readCard(e(1, size = 100L), e(2, size = 200L), e(3, size = 400L), e(4, size = 800L))
        assertEquals(0 to 0L, ledger.requestedTotals(cam))
        ledger.request(cam, listOf("100MSDCF/DSC00001.ARW", "100MSDCF/DSC00002.ARW", "100MSDCF/DSC00003.ARW"), 5L, urgent = false)
        ledger.request(cam, listOf("100MSDCF/DSC00004.ARW"), 6L, urgent = true)
        assertEquals(4 to 1500L, ledger.requestedTotals(cam))
        // Came, gone from the card, or set aside: no longer counted.
        val rows = ledger.rows(cam).associateBy { it.name }
        ledger.setDownloaded(cam, rows.getValue("DSC00001.ARW"))
        ledger.dropRequest(cam, rows.getValue("DSC00004.ARW"))
        ledger.finishScan(cam, setOf(CardLedger.rowKey("100MSDCF", "DSC00002.ARW", 200L)))
        assertEquals(1 to 200L, ledger.requestedTotals(cam))
        assertEquals(0 to 0L, ledger.requestedTotals("other"))
    }

    @Test
    fun theInstallStampIsTheLastInstallTimeWithTheVersionCode() {
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        assertEquals("${info.longVersionCode}:${info.lastUpdateTime}", SyncConfig.installStamp(context))
    }

    @Test
    fun requestsAreKeptUntilTheFileIsOnThePhone() {
        readCard(e(1), e(1, "JPG"), e(2))
        assertEquals(2, ledger.request(cam, listOf("100MSDCF/DSC00001.ARW", "100MSDCF/DSC00001.JPG"), 50L))

        // Read again after a restart: still asked for.
        ledger.close()
        ledger = CardLedger(context)
        val asked = ledger.rows(cam).filter { it.requestedMs > 0L }.map { it.name }
        assertEquals(listOf("DSC00001.ARW", "DSC00001.JPG"), asked)

        ledger.setDownloaded(cam, ledger.rows(cam).first { it.name == "DSC00001.ARW" })
        val raw = ledger.rows(cam).first { it.name == "DSC00001.ARW" }
        assertTrue(raw.downloaded)
        assertEquals(0L, raw.requestedMs)
        assertEquals(0, ledger.request(cam, listOf("100MSDCF/DSC00001.ARW"), 60L))
        assertEquals(1, ledger.cancelRequests(cam))
    }

    @Test
    fun previewAckAndVersionAreKept() {
        readCard(e(1))
        val v = CardLedger.version()
        val row = ledger.rows(cam).single()
        ledger.setPreview(cam, row, CardRow.PREVIEW_FETCHED)
        ledger.setAcked(cam, row)
        val after = ledger.rows(cam).single()
        assertEquals(CardRow.PREVIEW_FETCHED, after.preview)
        assertTrue(after.acked)
        assertTrue(CardLedger.version() > v)
        assertNull(ledger.find(cam, "100MSDCF", "DSC00001.ARW", 1L))
        assertEquals(row.key, ledger.find(cam, "", "DSC00001.ARW", 1000L)?.key)
    }

    /** Photos deleted on the camera: a read of the card again says how many left it. */
    @Test
    fun aReadAgainCountsThePhotosThatLeftTheCard() {
        readCard(e(1), e(1, "JPG"), e(2), e(3))
        ledger.noteContact(cam, 1L)
        ledger.merge(cam, listOf(e(3)), 2L) { false }
        val gone = ledger.finishScan(cam, setOf(CardLedger.rowKey("100MSDCF", "DSC00003.ARW", 1000L)))
        assertEquals("a RAW+JPG pair is one photo", 2, gone)
        assertEquals(listOf("DSC00003.ARW"), ledger.rows(cam).filter { it.onCard }.map { it.name })
        assertEquals("nothing more left", 0, ledger.finishScan(cam, setOf(CardLedger.rowKey("100MSDCF", "DSC00003.ARW", 1000L))))
    }

    /** Without a catalog: a queued file the camera can no longer open leaves the card, and is no longer asked for. */
    @Test
    fun aFileOffTheCardIsNoLongerAskedForAndComesBack() {
        readCard(e(1), e(2))
        ledger.request(cam, listOf("100MSDCF/DSC00001.ARW"), 5L)
        val row = ledger.rows(cam).first { it.name == "DSC00001.ARW" }
        ledger.setOnCard(cam, row, false)
        val off = ledger.rows(cam).first { it.name == "DSC00001.ARW" }
        assertFalse(off.onCard)
        assertEquals(0L, off.requestedMs)
        assertEquals(0 to 0L, ledger.requestedTotals(cam))
        assertEquals("not asked for while off the card", 0, ledger.request(cam, listOf("100MSDCF/DSC00001.ARW"), 6L))
        ledger.setOnCard(cam, off, true)
        assertTrue(ledger.rows(cam).first { it.name == "DSC00001.ARW" }.onCard)
    }

    @Test
    fun theCardsOfTwoCamerasStayApart() {
        readCard(e(1))
        ledger.noteContact("other", 1L)
        ledger.merge("other", listOf(e(1)), 1L) { false }
        assertTrue(ledger.rows("other").single().baseline)
        ledger.request("other", listOf("100MSDCF/DSC00001.ARW"), 5L)
        assertEquals(0L, ledger.rows(cam).single().requestedMs)
    }
}

class CardPreviewCacheTest {
    private fun dir(): File = Files.createTempDirectory("previews").toFile()

    @Test
    fun previewsAreKeptWithoutACapAndFoundByTheirKey() {
        val root = dir()
        val cache = CardPreviewCache(root)
        for (n in 1..5) cache.put("cam", "100MSDCF", "DSC0000$n.ARW", ByteArray(1_000_000))
        assertTrue((1..5).all { cache.has("cam", "100MSDCF", "DSC0000$it.ARW") })
        // The editor opens a card photo by "folder/name".
        assertEquals(
            cache.fileFor("cam", "100MSDCF", "DSC00003.ARW"),
            cache.find("100MSDCF/DSC00003.ARW")
        )
        assertNull(cache.find("100MSDCF/DSC00009.ARW"))
        assertNull(cache.find("DSC00003.ARW"))
    }

    @Test
    fun aPreviewThatCannotBeWrittenIsAnErrorTheSyncSays() {
        val root = dir()
        val cache = CardPreviewCache(root)
        // A folder where the file should be: the write fails like a full phone.
        cache.fileFor("cam", "100MSDCF", "DSC00001.ARW").let {
            it.parentFile!!.mkdirs()
            File(it.parentFile, ".${it.name}.partial").mkdirs()
        }
        try {
            cache.put("cam", "100MSDCF", "DSC00001.ARW", ByteArray(10))
            fail("the write failed: the error reaches the sync, which says the phone is full")
        } catch (_: java.io.IOException) {
        }
        assertFalse(cache.has("cam", "100MSDCF", "DSC00001.ARW"))
    }

    @Test
    fun namesFromTheCameraCannotLeaveTheCache() {
        val root = dir()
        val cache = CardPreviewCache(root)
        val f = cache.fileFor("../x", "..", "../../y")
        assertTrue(f.canonicalPath.startsWith(root.canonicalPath))
    }

    @Test
    fun theMeasuredSpeedFollowsRecentDownloads() {
        var kept = 0.0
        val meter = ThroughputMeter({ kept }, { kept = it })
        meter.note(10_000_000L, 1_000_000_000L)
        assertEquals(10_000_000.0, meter.bytesPerSec, 1.0)
        meter.note(20_000_000L, 1_000_000_000L)
        assertEquals(13_000_000.0, meter.bytesPerSec, 1.0)
        meter.note(1L, 1L) // too short to tell
        assertEquals(13_000_000.0, meter.bytesPerSec, 1.0)
        assertEquals(8L, ThroughputMeter.seconds(100_000_000L, 13_000_000.0))
        assertNull(ThroughputMeter.seconds(100L, 0.0))
    }
}
