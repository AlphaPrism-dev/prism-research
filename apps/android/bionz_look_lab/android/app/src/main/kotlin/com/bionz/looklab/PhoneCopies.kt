package com.bionz.looklab

import android.content.Context
import android.database.ContentObserver
import android.net.Uri
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.DocumentsContract
import android.provider.MediaStore
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Whether the photos the app saved are still on the phone. A photo deleted
 * in the phone's gallery (or moved to its trash) is marked gone in the
 * synced list: it leaves the phone's grid, and its card file shows "on the
 * camera" again, so a tap fetches it again. One that comes back (restored
 * from the trash) is marked present again. When the phone cannot tell (a
 * folder it can no longer read), nothing changes.
 */
object PhoneCopies {
    /** One saved photo: [location] is "DCIM/BionzLookLab/DSC00001.ARW" (the gallery) or a document URI (a chosen folder). */
    data class Copy(
        val rowId: Long,
        val cameraId: String,
        val folder: String,
        val name: String,
        val sizeBytes: Long,
        val location: String,
        val gone: Boolean
    )

    /**
     * The copies whose presence changed, each with its new presence. [present]
     * says true or false for a copy, or null when the phone cannot tell.
     */
    fun changed(copies: List<Copy>, present: (Copy) -> Boolean?): List<Pair<Copy, Boolean>> =
        copies.mapNotNull { c ->
            val here = present(c) ?: return@mapNotNull null
            if (here == !c.gone) null else c to here
        }

    /** The gallery folder and file name of a MediaStore location; null for a document URI or a path. */
    internal fun galleryPlace(location: String): Pair<String, String>? {
        if (location.startsWith("content:") || location.startsWith("/")) return null
        val slash = location.lastIndexOf('/')
        if (slash <= 0 || slash == location.length - 1) return null
        return location.substring(0, slash) to location.substring(slash + 1)
    }

    /**
     * Checks every saved photo and writes what changed (the synced list and
     * the card's ledger). Returns how many changed. Reads the phone's media
     * once per folder, not once per photo.
     */
    fun check(context: Context): Int {
        val app = context.applicationContext
        return SyncStore.open(app) { store ->
            val copies = store.copies()
            val galleryNames = HashMap<String, Set<String>?>()
            val folderDocs = HashMap<String, Set<String>?>()
            val changes = changed(copies) { c ->
                val place = galleryPlace(c.location)
                when {
                    place != null -> galleryNames.getOrPut(place.first) { namesIn(app, place.first) }
                        ?.contains(place.second)
                    c.location.startsWith("content:") -> {
                        val doc = Uri.parse(c.location)
                        val tree = treeOf(doc) ?: return@changed null
                        folderDocs.getOrPut(tree.toString()) { documentsIn(app, tree) }
                            ?.let { ids -> documentId(doc)?.let { it in ids } }
                    }
                    else -> null
                }
            }
            if (changes.isEmpty()) return@open 0
            CardLedger.open(app) { ledger ->
                for ((c, here) in changes) {
                    store.setGone(c.rowId, gone = !here)
                    ledger.setOnPhone(c.cameraId, c.folder, c.name, c.sizeBytes, onPhone = here)
                }
            }
            changes.size
        }
    }

    /** File names the phone's gallery lists in [relPath] ("DCIM/BionzLookLab"); null when it cannot be read. */
    private fun namesIn(context: Context, relPath: String): Set<String>? = try {
        val collection = if (relPath.startsWith(Environment.DIRECTORY_DOWNLOADS)) {
            MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        } else {
            MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        }
        // Items in the trash are left out of the answer (Android 11 and later).
        context.contentResolver.query(
            collection,
            arrayOf(MediaStore.MediaColumns.DISPLAY_NAME),
            "${MediaStore.MediaColumns.RELATIVE_PATH} IN (?, ?)",
            arrayOf("$relPath/", relPath),
            null
        )?.use { c ->
            val names = HashSet<String>()
            while (c.moveToNext()) c.getString(0)?.let(names::add)
            names
        }
    } catch (_: Exception) {
        null
    }

    /** The chosen folder (tree) a document URI was saved in; null when it has none. */
    private fun treeOf(doc: Uri): Uri? = try {
        DocumentsContract.buildTreeDocumentUri(doc.authority, DocumentsContract.getTreeDocumentId(doc))
    } catch (_: Exception) {
        null
    }

    private fun documentId(doc: Uri): String? = try {
        DocumentsContract.getDocumentId(doc)
    } catch (_: Exception) {
        null
    }

    /** Document ids directly in the chosen folder [tree]; null when it cannot be read (permission gone). */
    private fun documentsIn(context: Context, tree: Uri): Set<String>? = try {
        val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        context.contentResolver.query(
            children,
            arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID),
            null,
            null,
            null
        )?.use { c ->
            val ids = HashSet<String>()
            while (c.moveToNext()) c.getString(0)?.let(ids::add)
            ids
        }
    } catch (_: Exception) {
        null
    }

    // ---- When to check: the app comes to the front, and the gallery changes ----

    private val executor = Executors.newSingleThreadExecutor { r -> Thread(r, "PhoneCopies").apply { isDaemon = true } }
    private val main by lazy { Handler(Looper.getMainLooper()) }
    private val queued = AtomicBoolean(false)
    private var observer: ContentObserver? = null

    /** A check soon, on its own thread (several asks close together make one). */
    fun checkSoon(context: Context) {
        val app = context.applicationContext
        if (!queued.compareAndSet(false, true)) return
        main.postDelayed({
            executor.execute {
                queued.set(false)
                val n = try {
                    check(app)
                } catch (_: Exception) {
                    0
                }
                if (n > 0) {
                    WifiSyncForegroundService.refreshFromStore(app)
                    WifiSyncForegroundService.refreshCard(app)
                }
            }
        }, CHECK_DELAY_MS)
    }

    /** Checks again whenever the phone's media change (a photo deleted in the gallery). Once per process. */
    @Synchronized
    fun watch(context: Context) {
        if (observer != null) return
        val app = context.applicationContext
        val o = object : ContentObserver(main) {
            override fun onChange(selfChange: Boolean) = checkSoon(app)
        }
        try {
            for (uri in listOf(
                MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),
                MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            )) {
                app.contentResolver.registerContentObserver(uri, true, o)
            }
            observer = o
        } catch (_: Exception) {
            // No observer: the check at each return to the app still runs.
        }
    }

    /** Several gallery changes close together (a download, a batch delete) make one check. */
    private const val CHECK_DELAY_MS = 1_500L
}
