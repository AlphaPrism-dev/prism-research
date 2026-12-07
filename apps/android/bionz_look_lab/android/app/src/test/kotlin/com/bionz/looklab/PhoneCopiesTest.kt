package com.bionz.looklab

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.provider.MediaStore
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * A photo deleted from the phone's gallery is no longer "on the phone": it
 * leaves the phone's list, and its card file is "on the camera" again so a
 * tap fetches it again. One restored from the trash comes back.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class PhoneCopiesTest {

    /** The phone's gallery as the check reads it: names per folder ("RELATIVE_PATH IN (?, ?)"). */
    class FakeGallery : ContentProvider() {
        /** relative path with its last slash -> names; a path in [unreadable] throws. */
        val names = HashMap<String, MutableSet<String>>()
        val unreadable = HashSet<String>()
        var queries = 0

        override fun onCreate() = true

        override fun query(
            uri: Uri,
            projection: Array<String>?,
            selection: String?,
            args: Array<String>?,
            sortOrder: String?
        ): Cursor {
            queries++
            val path = args!![0]
            if (path in unreadable) throw IllegalStateException("volume not mounted")
            val cursor = MatrixCursor(arrayOf(MediaStore.MediaColumns.DISPLAY_NAME))
            names[path]?.forEach { cursor.addRow(arrayOf(it)) }
            return cursor
        }

        override fun insert(uri: Uri, values: ContentValues?): Uri? = null
        override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<String>?) = 0
        override fun delete(uri: Uri, selection: String?, args: Array<String>?) = 0
        override fun getType(uri: Uri): String? = null
    }

    private lateinit var context: Context
    private lateinit var gallery: FakeGallery
    private val cam = "a6400test"

    @Before
    fun setUp() {
        context = RuntimeEnvironment.getApplication()
        context.deleteDatabase("bionz_wifisync.db")
        context.deleteDatabase("bionz_card_ledger.db")
        gallery = Robolectric.setupContentProvider(FakeGallery::class.java, MediaStore.AUTHORITY)
    }

    @After
    fun tearDown() {
        context.deleteDatabase("bionz_wifisync.db")
        context.deleteDatabase("bionz_card_ledger.db")
    }

    private fun save(name: String, folder: String = "100MSDCF", size: Long = 1000L, at: Long = 1L) {
        SyncStore.open(context) {
            it.recordSynced(
                SyncedFileRecord(
                    cameraId = cam,
                    dcfName = name,
                    seqId = 1,
                    sizeBytes = size,
                    crc32Hex = "0badf00d",
                    localPath = "DCIM/BionzLookLab/$name",
                    syncedAtMs = at,
                    folder = folder,
                    shownName = name
                )
            )
        }
        gallery.names.getOrPut("DCIM/BionzLookLab/") { HashSet() }.add(name)
    }

    private fun entry(name: String, folder: String = "100MSDCF", size: Long = 1000L) =
        ManifestEntry(0, name, name.substringAfterLast('.'), size, 0L, "", folder)

    private fun card(vararg names: String) = CardLedger.open(context) { ledger ->
        val entries = names.map { CardEntry("100MSDCF", it, it.substringAfterLast('.'), 1000L, date = 1L) }
        ledger.noteContact(cam, 1L)
        ledger.merge(cam, entries, 1L) { e ->
            SyncStore.open(context) { it.isSynced(cam, entry(e.name), includeGone = false) }
        }
    }

    private fun onPhone(name: String) = CardLedger.open(context) { l -> l.rows(cam).single { it.name == name }.downloaded }

    private fun listed() = SyncStore.open(context) { s -> s.recentFiles().map { it.dcfName }.toSet() }

    @Test
    fun aPhotoDeletedFromTheGalleryIsOnTheCameraAgain() {
        save("DSC00001.ARW", at = 1L)
        save("DSC00002.JPG", at = 2L)
        card("DSC00001.ARW", "DSC00002.JPG")
        assertTrue(onPhone("DSC00001.ARW"))

        gallery.names.getValue("DCIM/BionzLookLab/").remove("DSC00001.ARW")
        assertEquals(1, PhoneCopies.check(context))

        assertFalse("its card file is on the camera again", onPhone("DSC00001.ARW"))
        assertTrue("the other one stays on the phone", onPhone("DSC00002.JPG"))
        assertEquals("the phone's list leaves it out", setOf("DSC00002.JPG"), listed())
        assertEquals(1, SyncStore.open(context) { it.totalCount() })
        SyncStore.open(context) {
            // The card offers it again; the queue before catalogs never sends it again on its own.
            assertFalse(it.isSynced(cam, entry("DSC00001.ARW"), includeGone = false))
            assertTrue(it.isSynced(cam, entry("DSC00001.ARW")))
        }
        assertEquals("nothing changed since", 0, PhoneCopies.check(context))
    }

    @Test
    fun aPhotoRestoredFromTheTrashIsOnThePhoneAgain() {
        save("DSC00001.ARW")
        card("DSC00001.ARW")
        gallery.names.getValue("DCIM/BionzLookLab/").clear()
        PhoneCopies.check(context)
        assertFalse(onPhone("DSC00001.ARW"))

        gallery.names.getValue("DCIM/BionzLookLab/").add("DSC00001.ARW")
        assertEquals(1, PhoneCopies.check(context))
        assertTrue(onPhone("DSC00001.ARW"))
        assertEquals(setOf("DSC00001.ARW"), listed())
    }

    @Test
    fun aGalleryThePhoneCannotReadChangesNothing() {
        save("DSC00001.ARW")
        card("DSC00001.ARW")
        gallery.names.getValue("DCIM/BionzLookLab/").clear()
        gallery.unreadable.add("DCIM/BionzLookLab/")

        assertEquals(0, PhoneCopies.check(context))
        assertTrue(onPhone("DSC00001.ARW"))
        assertEquals(setOf("DSC00001.ARW"), listed())
    }

    @Test
    fun theGalleryIsReadOncePerFolderNotOncePerPhoto() {
        for (n in 1..30) save("DSC%05d.ARW".format(n))
        PhoneCopies.check(context)
        assertEquals(1, gallery.queries)
    }

    @Test
    fun aCopyAskedForAgainAndSavedIsOnThePhoneOnceMore() {
        save("DSC00001.ARW")
        gallery.names.getValue("DCIM/BionzLookLab/").clear()
        PhoneCopies.check(context)
        // Downloaded again: its new record replaces the gone one.
        save("DSC00001.ARW", at = 5L)
        assertEquals(setOf("DSC00001.ARW"), listed())
        assertEquals(0, PhoneCopies.check(context))
    }

    @Test
    fun onlyGalleryPlacesAreReadAsFolderAndName() {
        assertEquals("DCIM/BionzLookLab" to "DSC00001.ARW", PhoneCopies.galleryPlace("DCIM/BionzLookLab/DSC00001.ARW"))
        assertEquals("Download/BionzLookLab" to "A.ARW", PhoneCopies.galleryPlace("Download/BionzLookLab/A.ARW"))
        assertNull(PhoneCopies.galleryPlace("content://com.android.externalstorage.documents/tree/x/document/y"))
        assertNull(PhoneCopies.galleryPlace("/storage/emulated/0/DCIM/a.jpg"))
        assertNull(PhoneCopies.galleryPlace("DSC00001.ARW"))
    }

    @Test
    fun onlyChangesAreReturnedAndUnknownIsLeftAlone() {
        fun copy(id: Long, gone: Boolean) = PhoneCopies.Copy(id, cam, "100MSDCF", "N$id", 1L, "DCIM/X/N$id", gone)
        val all = listOf(copy(1, false), copy(2, false), copy(3, true), copy(4, true))
        val present = mapOf(1L to true, 2L to false, 3L to true, 4L to null)
        val changes = PhoneCopies.changed(all) { present[it.rowId] }
        assertEquals(listOf(2L to false, 3L to true), changes.map { it.first.rowId to it.second })
    }
}
