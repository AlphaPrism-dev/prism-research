package com.bionz.looklab

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.util.concurrent.atomic.AtomicLong

/**
 * What the phone knows of each camera's card, file by file: seen in the
 * camera's catalog or queue, preview fetched, full file on the phone, queue
 * entry acknowledged, asked for by the user. Kept across runs, restarts and
 * camera sessions, so a sync picks up where it was and never fetches a file
 * twice. A file is its camera, DCF folder, name and size: a formatted card
 * that starts again at DSC00001 is other files.
 *
 * The baseline: everything listed before the first full read of a camera's
 * catalog was on the card at first contact. With "new photos only" those are
 * never fetched unless asked for; anything listed later is new.
 *
 * A separate database from SyncStore (synced_files), which it never changes.
 */
class CardLedger(context: Context) :
    SQLiteOpenHelper(context.applicationContext, DB_NAME, null, DB_VERSION) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS card_files (
                camera_id TEXT NOT NULL,
                folder TEXT NOT NULL,
                name TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                ext TEXT NOT NULL DEFAULT '',
                date INTEGER NOT NULL DEFAULT 0,
                protected INTEGER NOT NULL DEFAULT -1,
                first_seen_ms INTEGER NOT NULL,
                baseline INTEGER NOT NULL DEFAULT 0,
                on_card INTEGER NOT NULL DEFAULT 1,
                preview INTEGER NOT NULL DEFAULT 0,
                downloaded INTEGER NOT NULL DEFAULT 0,
                acked INTEGER NOT NULL DEFAULT 0,
                requested_ms INTEGER NOT NULL DEFAULT 0,
                urgent INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (camera_id, folder, name, size_bytes)
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS card_cameras (
                camera_id TEXT PRIMARY KEY,
                first_contact_ms INTEGER NOT NULL,
                baseline_done INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent()
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            // Version 2: a photo asked for on its own (urgent) apart from
            // "Download all files", which Pause holds.
            db.execSQL("ALTER TABLE card_files ADD COLUMN urgent INTEGER NOT NULL DEFAULT 0")
            // Rows of a queue entry without its folder: the camera cannot
            // serve them by name (the card's read lists them with it).
            db.execSQL("DELETE FROM card_files WHERE folder = ''")
            // Requests of the first version (a stuck one, an old batch):
            // nothing downloads again unless asked for again.
            db.execSQL("UPDATE card_files SET requested_ms = 0, urgent = 0")
        }
    }

    /** First contact with [cameraId]: noted once, its baseline still to read. */
    @Synchronized
    fun noteContact(cameraId: String, nowMs: Long) {
        writableDatabase.execSQL(
            "INSERT OR IGNORE INTO card_cameras (camera_id, first_contact_ms, baseline_done) VALUES (?, ?, 0)",
            arrayOf<Any>(cameraId, nowMs)
        )
    }

    /** The first full read of [cameraId]'s catalog is done: anything listed from now on is new. */
    @Synchronized
    fun baselineDone(cameraId: String): Boolean =
        readableDatabase.rawQuery(
            "SELECT baseline_done FROM card_cameras WHERE camera_id = ?",
            arrayOf(cameraId)
        ).use { it.moveToFirst() && it.getInt(0) != 0 }

    /**
     * Adds or refreshes [entries] of one catalog page. A file first seen
     * before the baseline is done belongs to it. [onPhone] tells a file the
     * phone already keeps (SyncStore), so it is never fetched again. Returns
     * how many files were new to the ledger.
     */
    @Synchronized
    fun merge(cameraId: String, entries: List<CardEntry>, nowMs: Long, onPhone: (CardEntry) -> Boolean): Int {
        // Only files the camera can serve by name: never a row without its folder.
        val servable = entries.filter { CatalogFormat.isDcfFolder(it.folder) && CatalogFormat.isDcfName(it.name) }
        if (servable.isEmpty()) return 0
        val baseline = if (baselineDone(cameraId)) 0 else 1
        var added = 0
        val db = writableDatabase
        db.beginTransaction()
        try {
            for (e in servable) {
                val args = arrayOf(cameraId, e.folder, e.name, e.sizeBytes.toString())
                val exists = db.rawQuery(
                    "SELECT 1 FROM card_files WHERE $ROW_WHERE",
                    args
                ).use { it.moveToFirst() }
                if (exists) {
                    val cv = ContentValues().apply {
                        put("on_card", 1)
                        if (e.ext.isNotEmpty()) put("ext", e.ext)
                        if (e.date != 0L) put("date", e.date)
                        e.protected?.let { put("protected", if (it) 1 else 0) }
                    }
                    db.update("card_files", cv, ROW_WHERE, args)
                } else {
                    val cv = ContentValues().apply {
                        put("camera_id", cameraId)
                        put("folder", e.folder)
                        put("name", e.name)
                        put("size_bytes", e.sizeBytes)
                        put("ext", e.ext)
                        put("date", e.date)
                        put("protected", e.protected?.let { if (it) 1 else 0 } ?: -1)
                        put("first_seen_ms", nowMs)
                        put("baseline", baseline)
                        put("on_card", 1)
                        put("downloaded", if (onPhone(e)) 1 else 0)
                    }
                    db.insertWithOnConflict("card_files", null, cv, SQLiteDatabase.CONFLICT_IGNORE)
                    added++
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        bump()
        return added
    }

    /**
     * A full catalog read of [cameraId] ended: files it did not list are no
     * longer on the card, and the baseline is done. With [markGone] false (a
     * read that saw a page it could not trust), nothing is marked gone.
     * Returns the photos (a RAW+JPG pair is one) marked gone now.
     */
    @Synchronized
    fun finishScan(cameraId: String, listed: Set<String>, markGone: Boolean = true): Int {
        var photosGone = 0
        val db = writableDatabase
        db.beginTransaction()
        try {
            val gone = ArrayList<Array<String>>()
            db.rawQuery(
                "SELECT folder, name, size_bytes FROM card_files WHERE camera_id = ? AND on_card = 1",
                arrayOf(cameraId)
            ).use { c ->
                while (c.moveToNext()) {
                    val k = rowKey(c.getString(0), c.getString(1), c.getLong(2))
                    if (k !in listed) gone.add(arrayOf(cameraId, c.getString(0), c.getString(1), c.getLong(2).toString()))
                }
            }
            val off = ContentValues().apply { put("on_card", 0) }
            if (markGone) for (args in gone) db.update("card_files", off, ROW_WHERE, args)
            db.execSQL("UPDATE card_cameras SET baseline_done = 1 WHERE camera_id = ?", arrayOf(cameraId))
            db.setTransactionSuccessful()
            photosGone = if (markGone) gone.mapTo(HashSet()) { cameraFileKey(it[1], it[2].substringBeforeLast('.')) }.size else 0
        } finally {
            db.endTransaction()
        }
        bump()
        return photosGone
    }

    /**
     * The row of a file the camera's queue lists, added when the catalog has
     * not listed it yet (a new shot): new unless the baseline is still being
     * read. null for an entry without a DCF folder: never stored.
     */
    @Synchronized
    fun noteQueued(cameraId: String, entry: ManifestEntry, nowMs: Long, onPhone: (CardEntry) -> Boolean): CardRow? {
        find(cameraId, entry.folder, entry.name, entry.sizeBytes)?.let { return it }
        val card = CardEntry(entry.folder, entry.name, entry.ext, entry.sizeBytes)
        if (merge(cameraId, listOf(card), nowMs, onPhone) == 0) return null
        return find(cameraId, entry.folder, entry.name, entry.sizeBytes)
    }

    /**
     * The row of [folder]/[name] of [sizeBytes] bytes. A queue entry without a
     * folder (a camera that does not say it) matches the name and size in any folder.
     */
    @Synchronized
    fun find(cameraId: String, folder: String, name: String, sizeBytes: Long): CardRow? {
        val (where, args) = if (folder.isEmpty()) {
            "camera_id = ? AND name = ? AND size_bytes = ?" to arrayOf(cameraId, name, sizeBytes.toString())
        } else {
            ROW_WHERE to arrayOf(cameraId, folder, name, sizeBytes.toString())
        }
        return readableDatabase.rawQuery("SELECT $COLUMNS FROM card_files WHERE $where LIMIT 1", args).use {
            if (it.moveToFirst()) rowOf(it) else null
        }
    }

    /** Every file of [cameraId]'s card the ledger knows, in card order. */
    @Synchronized
    fun rows(cameraId: String): List<CardRow> {
        val out = ArrayList<CardRow>()
        readableDatabase.rawQuery(
            "SELECT $COLUMNS FROM card_files WHERE camera_id = ? ORDER BY folder, name, size_bytes",
            arrayOf(cameraId)
        ).use { c -> while (c.moveToNext()) out.add(rowOf(c)) }
        return out
    }

    @Synchronized
    fun setPreview(cameraId: String, row: CardRow, state: Int) = set(cameraId, row, "preview", state)

    @Synchronized
    fun setAcked(cameraId: String, row: CardRow) = set(cameraId, row, "acked", 1)

    /**
     * [row] is on the camera's card or no longer is (deleted on the camera).
     * Gone, it is no longer asked for either. The phone's copy, if any, stays.
     */
    @Synchronized
    fun setOnCard(cameraId: String, row: CardRow, onCard: Boolean) {
        val cv = ContentValues().apply {
            put("on_card", if (onCard) 1 else 0)
            if (!onCard) {
                put("requested_ms", 0)
                put("urgent", 0)
            }
        }
        writableDatabase.update("card_files", cv, ROW_WHERE, argsOf(cameraId, row))
        bump()
    }

    /** On the phone: never fetched again, and no longer asked for. */
    @Synchronized
    fun setDownloaded(cameraId: String, row: CardRow) {
        val cv = ContentValues().apply {
            put("downloaded", 1)
            put("requested_ms", 0)
            put("urgent", 0)
        }
        writableDatabase.update("card_files", cv, ROW_WHERE, argsOf(cameraId, row))
        bump()
    }

    /**
     * The saved copy of a file came back to the phone ([onPhone]) or left it
     * (deleted in the gallery): the card's mark follows. [folder] "" (a copy
     * saved before folders) matches the name and size in any folder.
     */
    @Synchronized
    fun setOnPhone(cameraId: String, folder: String, name: String, sizeBytes: Long, onPhone: Boolean): Int {
        val cv = ContentValues().apply { put("downloaded", if (onPhone) 1 else 0) }
        val where = "camera_id = ? AND name = ? AND size_bytes = ? AND downloaded = ?" +
            if (folder.isEmpty()) "" else " AND folder = ?"
        val args = listOfNotNull(cameraId, name, sizeBytes.toString(), if (onPhone) "0" else "1", folder.ifEmpty { null })
        val n = writableDatabase.update("card_files", cv, where, args.toTypedArray())
        if (n > 0) bump()
        return n
    }

    /**
     * The user asks for these files ("folder/name" keys) of [cameraId]'s card.
     * [urgent]: one photo (its sheet, an export), first and never held by
     * Pause; otherwise "Download all files". A file asked for one by one
     * stays urgent. Returns how many files are now asked for.
     */
    @Synchronized
    fun request(cameraId: String, keys: Collection<String>, nowMs: Long, urgent: Boolean = true): Int {
        var n = 0
        val db = writableDatabase
        db.beginTransaction()
        try {
            for (key in keys) {
                val slash = key.lastIndexOf('/')
                val folder = if (slash < 0) "" else key.substring(0, slash)
                val name = key.substring(slash + 1)
                // Never asked of the camera without its folder.
                if (!CatalogFormat.isDcfFolder(folder) || !CatalogFormat.isDcfName(name)) continue
                val cv = ContentValues().apply {
                    put("requested_ms", nowMs)
                    if (urgent) put("urgent", 1)
                }
                n += db.update(
                    "card_files",
                    cv,
                    "camera_id = ? AND folder = ? AND name = ? AND on_card = 1 AND downloaded = 0",
                    arrayOf(cameraId, folder, name)
                )
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        bump()
        return n
    }

    /**
     * The files of [cameraId]'s card still asked for and not on the phone
     * yet, and their bytes: what the bar with Pause and Cancel counts,
     * whichever way they come (the camera's queue or its card). The rows
     * the catalog pass asks for (CatalogPlanner.asked): every stored row is
     * one the camera can serve by name.
     */
    @Synchronized
    fun requestedTotals(cameraId: String): Pair<Int, Long> =
        readableDatabase.rawQuery(
            "SELECT COUNT(*), COALESCE(SUM(size_bytes), 0) FROM card_files " +
                "WHERE camera_id = ? AND requested_ms > 0 AND downloaded = 0 AND on_card = 1",
            arrayOf(cameraId)
        ).use { if (it.moveToFirst()) it.getInt(0) to it.getLong(1) else 0 to 0L }

    /** The files of [cameraId]'s card asked for and not on the phone yet (the rows [requestedTotals] counts). */
    @Synchronized
    fun requestedRows(cameraId: String): List<CardRow> {
        val out = ArrayList<CardRow>()
        readableDatabase.rawQuery(
            "SELECT $COLUMNS FROM card_files WHERE camera_id = ? AND requested_ms > 0 AND downloaded = 0 AND on_card = 1",
            arrayOf(cameraId)
        ).use { c -> while (c.moveToNext()) out.add(rowOf(c)) }
        return out
    }

    /** A file that cannot be downloaded: no longer asked for (the app says so). */
    @Synchronized
    fun dropRequest(cameraId: String, row: CardRow) {
        val cv = ContentValues().apply {
            put("requested_ms", 0)
            put("urgent", 0)
        }
        writableDatabase.update("card_files", cv, ROW_WHERE, argsOf(cameraId, row))
        bump()
    }

    /** Cancel: every file still asked for on [cameraId]'s card is dropped; what came stays. */
    @Synchronized
    fun cancelRequests(cameraId: String): Int {
        val cv = ContentValues().apply {
            put("requested_ms", 0)
            put("urgent", 0)
        }
        val n = writableDatabase.update("card_files", cv, "camera_id = ? AND requested_ms > 0", arrayOf(cameraId))
        bump()
        return n
    }

    /**
     * A new install of the app: every file still asked for, on every
     * camera's card, is dropped (see SyncConfig.migrateCardState); the files
     * that came stay. Returns how many were asked for.
     */
    @Synchronized
    fun dropAllRequests(): Int {
        val cv = ContentValues().apply {
            put("requested_ms", 0)
            put("urgent", 0)
        }
        val n = writableDatabase.update("card_files", cv, "requested_ms > 0 OR urgent != 0", null)
        bump()
        return n
    }

    private fun set(cameraId: String, row: CardRow, column: String, value: Int) {
        val cv = ContentValues().apply { put(column, value) }
        writableDatabase.update("card_files", cv, ROW_WHERE, argsOf(cameraId, row))
        bump()
    }

    private fun argsOf(cameraId: String, row: CardRow) =
        arrayOf(cameraId, row.folder, row.name, row.sizeBytes.toString())

    private fun rowOf(c: Cursor) = CardRow(
        folder = c.getString(0),
        name = c.getString(1),
        sizeBytes = c.getLong(2),
        ext = c.getString(3),
        date = c.getLong(4),
        protected = when (c.getInt(5)) {
            0 -> false
            1 -> true
            else -> null
        },
        firstSeenMs = c.getLong(6),
        baseline = c.getInt(7) != 0,
        onCard = c.getInt(8) != 0,
        preview = c.getInt(9),
        downloaded = c.getInt(10) != 0,
        acked = c.getInt(11) != 0,
        requestedMs = c.getLong(12),
        urgent = c.getInt(13) != 0
    )

    companion object {
        private const val DB_NAME = "bionz_card_ledger.db"
        private const val DB_VERSION = 2
        private const val ROW_WHERE = "camera_id = ? AND folder = ? AND name = ? AND size_bytes = ?"
        private const val COLUMNS =
            "folder, name, size_bytes, ext, date, protected, first_seen_ms, baseline, on_card, " +
                "preview, downloaded, acked, requested_ms, urgent"

        /** Bumped by every write, in any process-wide instance: the app re-reads the card when it moves. */
        private val version = AtomicLong(0L)

        fun version(): Long = version.get()

        /** Something the app shows of the card beside the ledger changed (which files the camera's queue lists). */
        fun touch() = bump()

        private fun bump() {
            version.incrementAndGet()
        }

        /** "folder/name:size", the identity of a row. */
        fun rowKey(folder: String, name: String, sizeBytes: Long) = "${cameraFileKey(folder, name)}:$sizeBytes"

        /** Opens the ledger for [block] and closes it after (calls from the app, outside the service). */
        fun <T> open(context: Context, block: (CardLedger) -> T): T {
            val ledger = CardLedger(context)
            try {
                return block(ledger)
            } finally {
                ledger.close()
            }
        }
    }
}
