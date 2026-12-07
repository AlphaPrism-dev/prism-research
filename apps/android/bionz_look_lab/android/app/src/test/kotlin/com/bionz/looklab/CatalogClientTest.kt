package com.bionz.looklab

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.util.zip.CRC32
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** The camera's catalog routes through the real CameraHttpClient, against FakeCatalogCamera. */
class CatalogClientTest {

    private fun card(n: Int, size: Int = 3000, folder: String = "100MSDCF"): LinkedHashMap<String, ByteArray> {
        val out = LinkedHashMap<String, ByteArray>()
        for (i in 1..n) {
            out["$folder/DSC%05d.ARW".format(i)] = ByteArray(size) { (it * 7 + i).toByte() }
        }
        return out
    }

    private fun entry(name: String = "DSC00001.ARW", size: Long, folder: String = "100MSDCF") =
        ManifestEntry(0, name, "ARW", size, 0L, "", folder)

    private fun read(cam: FakeCatalogCamera, scan: CatalogScan, between: () -> Boolean = { true }): Boolean {
        val client = cam.client()
        return readCatalogPages({ client.fetchCatalogPage(it) }, scan, {}, between)
    }

    @Test
    fun statusSaysWhetherTheCameraHasACatalog() {
        FakeCatalogCamera(card(1)).use { cam ->
            assertTrue(cam.client().fetchStatus().catalog)
        }
        FakeCatalogCamera(card(1), catalog = false).use { cam ->
            assertFalse("an older WiFiSync: no catalog", cam.client().fetchStatus().catalog)
            assertFalse(cam.client().fetchStatus().discovering)
            cam.discovering = true
            assertTrue("its first look over the card", cam.client().fetchStatus().discovering)
        }
    }

    @Test
    fun aRefusedCardIsToldApartFromTheFileAndTheLink() {
        FakeCatalogCamera(card(1)).use { cam ->
            cam.refuseCard = true
            val client = cam.client()
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            for (call in listOf<() -> Unit>(
                { client.fetchCatalogPage(null) },
                { client.fetchCardPreview("100MSDCF", "DSC00001.ARW") },
                { client.downloadCardFile(entry(size = 3000L), part, { _, _ -> }) },
                { client.fetchCardInfo("100MSDCF", "DSC00001.ARW") }
            )) {
                try {
                    call()
                    fail("a refused card answers no card route")
                } catch (e: CameraHttpException) {
                    assertTrue(e.message, CameraHttpClient.isCardRefused(e))
                    // Not the file's own error: the loop asks the card again later.
                    assertEquals(FileError.LINK, FileError.of(e))
                }
            }
            assertFalse("nothing written", part.exists() && part.length() > 0)
            assertFalse(CameraHttpClient.isCardRefused(CameraHttpException("/cfile HTTP 404", 404)))
        }
    }

    /** "Reading the card: N photos found": a RAW+JPG pair is one photo, counted as the pages come. */
    @Test
    fun theReadCountsThePhotosItFoundPageByPage() {
        val files = LinkedHashMap<String, ByteArray>()
        for (n in 1..4) {
            files["100MSDCF/DSC%05d.ARW".format(n)] = ByteArray(3000)
            files["100MSDCF/DSC%05d.JPG".format(n)] = ByteArray(3000)
        }
        FakeCatalogCamera(files, pageLimit = 3).use { cam ->
            val client = cam.client()
            val scan = CatalogScan("a6400test")
            val found = ArrayList<Int>()
            assertTrue(
                readCatalogPages({ client.fetchCatalogPage(it) }, scan, {}, { true }, onListed = { found.add(scan.photos.size) })
            )
            assertEquals(listOf(2, 3, 4), found)
            assertEquals(8, scan.listed.size)
        }
    }

    @Test
    fun theWholeCatalogIsReadPageAfterPage() {
        FakeCatalogCamera(card(8), pageLimit = 3).use { cam ->
            cam.protectedKeys.add("100MSDCF/DSC00002.ARW")
            val all = ArrayList<CardEntry>()
            val client = cam.client()
            val scan = CatalogScan("a6400test")
            assertTrue(readCatalogPages({ client.fetchCatalogPage(it) }, scan, { all.addAll(it) }, { true }))

            assertEquals((1..8).map { "100MSDCF/DSC%05d.ARW".format(it) }, all.map { it.key })
            assertEquals(8, scan.listed.size)
            assertEquals(8, scan.photos.size)
            assertEquals(3000L, all[0].sizeBytes)
            assertEquals("ARW", all[0].ext)
            // The camera's clock time, counted as UTC: its day stays the camera's.
            assertEquals(LocalDateTime.of(2026, 11, 2, 12, 1, 0).toEpochSecond(ZoneOffset.UTC), all[0].date)
            assertEquals("no date from the camera", 0L, all[3].date)
            assertEquals(true, all[1].protected)
            assertEquals(false, all[0].protected)
            val pages = cam.requests.filter { it.startsWith("GET /catalog") }
            assertEquals(3, pages.size)
            assertEquals("GET /catalog?limit=200", pages[0])
            assertEquals("GET /catalog?limit=200&after=100MSDCF/DSC00003.ARW", pages[1])
        }
    }

    @Test
    fun anEmptyCutPageStopsTheReadWhichGoesOnLaterAndMarksNothingGone() {
        val files = card(3, folder = "100MSDCF").apply { putAll(card(2, folder = "101MSDCF")) }
        FakeCatalogCamera(files, pageLimit = 3).use { cam ->
            cam.cutBefore = "101MSDCF"
            val scan = CatalogScan("a6400test")
            val logs = ArrayList<String>()
            val client = cam.client()
            try {
                readCatalogPages({ client.fetchCatalogPage(it) }, scan, {}, { true }, logs::add)
                fail("an empty page with entries walked is not \"nothing there\"")
            } catch (e: CameraHttpException) {
                assertEquals("tried again later, like busy", 503, e.httpCode)
            }
            assertTrue(scan.suspicious)
            assertEquals(1, logs.size)
            // The bare folder the camera gave: the read goes on after it.
            assertEquals("100MSDCF", scan.cursor)

            assertTrue(read(cam, scan))
            assertEquals(
                listOf(
                    "GET /catalog?limit=200",
                    "GET /catalog?limit=200&after=100MSDCF/DSC00003.ARW",
                    "GET /catalog?limit=200&after=100MSDCF"
                ),
                cam.requests.filter { it.startsWith("GET /catalog") }
            )
            assertEquals(5, scan.listed.size)
            assertTrue("this read marks nothing gone", scan.suspicious)
        }
    }

    @Test
    fun anEmptyLastPageWithEntriesWalkedIsNotAnEmptyCard() {
        FakeCatalogCamera(card(4), pageLimit = 3).use { cam ->
            val scan = CatalogScan("a6400test")
            cam.emptyDone = true
            try {
                read(cam, scan)
                fail("a short done page from a cut listing is not \"all listed\"")
            } catch (e: CameraHttpException) {
                assertEquals(503, e.httpCode)
            }
            assertTrue(scan.suspicious)
            assertTrue(scan.listed.isEmpty())
        }
        // A card with no photo at all: an empty page with nothing walked.
        FakeCatalogCamera(LinkedHashMap()).use { cam ->
            val scan = CatalogScan("a6400test")
            assertTrue(read(cam, scan))
            assertFalse(scan.suspicious)
        }
    }

    @Test
    fun aBusyCameraIsAskedAgainFromWhereTheReadStopped() {
        FakeCatalogCamera(card(8), pageLimit = 3).use { cam ->
            val scan = CatalogScan("a6400test")
            try {
                read(cam, scan) { cam.busy = 1; true }
                fail("503 busy reaches the sync loop, which waits")
            } catch (e: CameraHttpException) {
                assertEquals(503, e.httpCode)
            }
            assertEquals("100MSDCF/DSC00003.ARW", scan.cursor)

            cam.requests.clear()
            assertTrue(read(cam, scan))
            assertEquals("GET /catalog?limit=200&after=100MSDCF/DSC00003.ARW", cam.requests.first())
            assertEquals(8, scan.listed.size)
        }
    }

    @Test
    fun theReadGivesWayToNewPhotosAndGoesOnLater() {
        FakeCatalogCamera(card(8), pageLimit = 3).use { cam ->
            val scan = CatalogScan("a6400test")
            assertFalse(read(cam, scan) { false })
            assertEquals(3, scan.listed.size)
            assertTrue(read(cam, scan))
            assertEquals(8, scan.listed.size)
            assertEquals(3, cam.requests.count { it.startsWith("GET /catalog") })
        }
    }

    @Test
    fun aCardPreviewIsAnAnswerNotAnError() {
        FakeCatalogCamera(card(2)).use { cam ->
            val jpeg = byteArrayOf(-1, -40, 1, 2, 3)
            cam.previews["100MSDCF/DSC00001.ARW"] = jpeg
            val client = cam.client()
            val got = client.fetchCardPreview("100MSDCF", "DSC00001.ARW")
            assertArrayEquals(jpeg, (got as PreviewFetch.Jpeg).bytes)
            assertEquals(PreviewFetch.NotAvailable, client.fetchCardPreview("100MSDCF", "DSC00002.ARW"))
        }
    }

    @Test
    fun aCardFileWhoseCrcWasPendingIsCheckedThroughCinfo() {
        FakeCatalogCamera(card(1, size = 600_000)).use { cam ->
            val dir = Files.createTempDirectory("cfile").toFile()
            val part = File(dir, "DSC00001.ARW.part")
            val dl = cam.client().downloadCardFile(entry(size = 600_000L), part, { _, _ -> })!!

            val bytes = cam.files.getValue("100MSDCF/DSC00001.ARW")
            assertArrayEquals(bytes, part.readBytes())
            assertEquals("%08x".format(CRC32().apply { update(bytes) }.value), dl.crc32Hex)
            assertTrue(dl.crcChecked)
            assertEquals(
                listOf("GET /cfile/100MSDCF/DSC00001.ARW", "GET /cinfo/100MSDCF/DSC00001.ARW"),
                cam.requests
            )

            // The camera knows the CRC now: the next download checks it at once.
            cam.requests.clear()
            part.delete()
            cam.client().downloadCardFile(entry(size = 600_000L), part, { _, _ -> })!!
            assertEquals(listOf("GET /cfile/100MSDCF/DSC00001.ARW"), cam.requests)
        }
    }

    @Test
    fun withoutAKeptCrcTheCameraIsAskedToReadTheFile() {
        FakeCatalogCamera(card(1, size = 10_000)).use { cam ->
            cam.keepCrc = false
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            assertTrue(cam.client().downloadCardFile(entry(size = 10_000L), part, { _, _ -> })!!.crcChecked)
            assertEquals("GET /cinfo/100MSDCF/DSC00001.ARW?crc=1", cam.requests.last())
        }
    }

    @Test
    fun aFileThatChangedDuringTheCameraCrcIsCheckedAgainNotDownloadedAgain() {
        FakeCatalogCamera(card(1, size = 10_000)).use { cam ->
            cam.keepCrc = false
            cam.cinfoChanged = 1
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            val client = cam.client()
            try {
                client.downloadCardFile(entry(size = 10_000L), part, { _, _ -> })
                fail("checked later")
            } catch (e: CameraHttpException) {
                assertEquals(409, e.httpCode)
                assertEquals("file_changed", e.errorCode)
                assertEquals("tried again later, never a bad-copy loop", FileError.RETRY, FileError.of(e))
            }
            assertEquals("the copy is kept", 10_000L, part.length())

            cam.requests.clear()
            val dl = client.downloadCardFile(entry(size = 10_000L), part, { _, _ -> })!!
            assertTrue(dl.crcChecked)
            assertEquals(
                "checked again, not downloaded again",
                listOf("GET /cinfo/100MSDCF/DSC00001.ARW", "GET /cinfo/100MSDCF/DSC00001.ARW?crc=1"),
                cam.requests
            )
            assertArrayEquals(cam.files.getValue("100MSDCF/DSC00001.ARW"), part.readBytes())
        }
    }

    @Test
    fun aKeptCopyOfAFileThatChangedForRealIsDownloadedAgain() {
        FakeCatalogCamera(card(1, size = 10_000)).use { cam ->
            val key = "100MSDCF/DSC00001.ARW"
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            // A whole copy kept from before; the camera's file is now another one.
            part.writeBytes(ByteArray(10_000) { 9 })
            val dl = cam.client().downloadCardFile(entry(size = 10_000L), part, { _, _ -> })!!
            assertTrue(cam.requests.contains("GET /cfile/$key"))
            assertEquals(0L, dl.resumedFromBytes)
            assertArrayEquals(cam.files.getValue(key), part.readBytes())
        }
    }

    @Test
    fun theCameraSwitchedOffMidRequestIsADroppedLink() {
        FakeCatalogCamera(card(4), pageLimit = 3).use { cam ->
            val scan = CatalogScan("a6400test")
            // OFF: the connection closes without an answer.
            cam.hangUpOn = "/catalog"
            try {
                read(cam, scan)
                fail("a dropped link")
            } catch (e: java.io.IOException) {
                assertFalse("not an answer from the camera", WifiSyncForegroundService.cameraAnswered(e))
                assertEquals(FileError.LINK, FileError.of(e))
            }
            // OFF in the middle of an answer: the same, never a half page read.
            cam.cutCatalogBody = true
            try {
                read(cam, scan)
                fail("a dropped link")
            } catch (e: java.io.IOException) {
                assertFalse(WifiSyncForegroundService.cameraAnswered(e))
            }
            assertTrue("nothing taken from a cut answer", scan.listed.isEmpty())
            // Back on: the read goes on.
            assertTrue(read(cam, scan))
            assertEquals(4, scan.listed.size)
        }
        FakeCatalogCamera(card(1, size = 10_000)).use { cam ->
            cam.hangUpOn = "/cfile/"
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            try {
                cam.client().downloadCardFile(entry(size = 10_000L), part, { _, _ -> })
                fail("a dropped link")
            } catch (e: java.io.IOException) {
                assertEquals(FileError.LINK, FileError.of(e))
            }
        }
    }

    @Test
    fun aManifestEntrySaysItsFolderOrNone() {
        val withFolder = CameraHttpClient.manifestEntryOf(
            org.json.JSONObject("""{"seq_id":7,"name":"DSC00007.ARW","ext":"ARW","size":5,"mtime":1,"crc32":null,"folder":"100MSDCF"}""")
        )
        assertEquals("100MSDCF/DSC00007.ARW", withFolder.key)
        // The watched folder is not a DCF folder: null, and the app's own rule applies.
        val noFolder = CameraHttpClient.manifestEntryOf(
            org.json.JSONObject("""{"seq_id":8,"name":"DSC00008.ARW","ext":"ARW","size":5,"mtime":1,"crc32":null,"folder":null}""")
        )
        assertEquals("", noFolder.folder)
        assertEquals(
            listOf("100MSDCF", "102MSDCF"),
            withQueueFolder(listOf(withFolder, noFolder), "102MSDCF").map { it.folder }
        )
        assertEquals("", withQueueFolder(listOf(noFolder), queueFolderOf("A:/DCIM/MISC", false)).single().folder)
    }

    @Test
    fun aBadCopyIsCaughtByTheCameraCrcAndNotKept() {
        FakeCatalogCamera(card(1, size = 10_000)).use { cam ->
            cam.corruptAt["100MSDCF/DSC00001.ARW"] = 4_000
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            try {
                cam.client().downloadCardFile(entry(size = 10_000L), part, { _, _ -> })
                fail("the copy is not the camera's file")
            } catch (e: CameraHttpException) {
                assertTrue(e.message!!, e.message!!.startsWith("CRC-32 mismatch"))
            }
            assertFalse("downloaded again from its start", part.exists())
        }
    }

    @Test
    fun aDroppedCardFileResumesWhereItStopped() {
        FakeCatalogCamera(card(1, size = 600_000)).use { cam ->
            val key = "100MSDCF/DSC00001.ARW"
            cam.dropAfter[key] = 250_000
            val part = File(Files.createTempDirectory("cfile").toFile(), "DSC00001.ARW.part")
            val client = cam.client()
            try {
                client.downloadCardFile(entry(size = 600_000L), part, { _, _ -> })
                fail("the link dropped")
            } catch (_: IOException) {
            }
            val kept = part.length()
            assertTrue("bytes kept: $kept", kept in 1..250_000)

            val dl = client.downloadCardFile(entry(size = 600_000L), part, { _, _ -> })!!
            assertEquals(kept, dl.resumedFromBytes)
            assertTrue(dl.crcChecked)
            assertArrayEquals(cam.files.getValue(key), part.readBytes())
            assertTrue(cam.requests.any { it == "GET /cfile/$key" })
        }
    }

    @Test
    fun onlyDcfFoldersAndNamesAreEverSent() {
        val client = CameraHttpClient("127.0.0.1", 9, requireBoundNetwork = false) { null }
        for ((folder, name) in listOf(
            ".." to "DSC00001.ARW",
            "100MSDCF" to "../../etc",
            "100MSDCF/.." to "DSC00001.ARW",
            "" to "DSC00001.ARW",
            "100MSDCF" to "DSC00001.ARW/..",
            "100MSDCF" to "A%2F.ARW",
            "000MSDCF" to "DSC00001.ARW"
        )) {
            for (call in listOf<() -> Unit>(
                { client.fetchCardPreview(folder, name) },
                { client.fetchCardInfo(folder, name) }
            )) {
                try {
                    call()
                    fail("refused before any request: $folder/$name")
                } catch (_: IllegalArgumentException) {
                }
            }
        }
        for (after in listOf("../DSC00001.ARW", "100MSDCF/", "100MSDCF/../x", "/DCIM")) {
            try {
                client.fetchCatalogPage(after)
                fail("a catalog cursor is a card key or a folder: $after")
            } catch (_: IllegalArgumentException) {
            }
        }
    }

    @Test
    fun thePageOfTheCameraReportIsRead() {
        val page = CatalogFormat.page(
            """{"after":"","limit":100,"files":[{"folder":"100MSDCF","name":"DSC00001.JPG","ext":"JPG",""" +
                """"size":3746,"date":"2026-11-02T12:01:02","protected":false},{"folder":"100MSDCF",""" +
                """"name":"_DSC0002.ARW","ext":"ARW","size":200000,"date":null,"protected":null}],""" +
                """"count":2,"next":"100MSDCF/_DSC0002.ARW","done":false,"seen":3006,"ms":45}"""
        )
        assertEquals(listOf("100MSDCF/DSC00001.JPG", "100MSDCF/_DSC0002.ARW"), page.entries.map { it.key })
        assertEquals(3746L, page.entries[0].sizeBytes)
        assertEquals(LocalDateTime.of(2026, 11, 2, 12, 1, 2).toEpochSecond(ZoneOffset.UTC), page.entries[0].date)
        assertEquals(false, page.entries[0].protected)
        assertEquals(0L, page.entries[1].date)
        assertNull(page.entries[1].protected)
        assertEquals("100MSDCF/_DSC0002.ARW", page.next)
        assertFalse(page.done)

        // The last page; a bare folder as next; a name that is not a DCF name.
        val last = CatalogFormat.page("""{"files":[],"count":0,"next":"101MSDCF","done":true}""")
        assertTrue(last.done)
        assertEquals("101MSDCF", last.next)
        val odd = CatalogFormat.page(
            """{"files":[{"folder":"100MSDCF","name":"../x","size":5}],"next":"","done":false}"""
        )
        assertTrue(odd.entries.isEmpty())
        assertNull(odd.next)
    }
}
