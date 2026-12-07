package com.bionz.looklab

import android.content.Context
import android.content.SharedPreferences
import java.io.File

data class SyncConfig(
    val ssid: String = DEFAULT_SSID,
    val psk: String = DEFAULT_PSK,
    val host: String = DEFAULT_HOST,
    val port: Int = DEFAULT_PORT,
    val autoSuggestWifi: Boolean = true,
    val arwInstantPreview: Boolean = DEFAULT_ARW_INSTANT_PREVIEW,
    val connectionMode: String = MODE_AP
) {
    fun toMap(): Map<String, Any> = mapOf(
        "ssid" to ssid,
        "psk" to psk,
        "host" to host,
        "port" to port,
        "autoSuggestWifi" to autoSuggestWifi,
        "arwInstantPreview" to arwInstantPreview,
        "connectionMode" to connectionMode
    )

    companion object {
        const val MODE_AP = "ap"
        const val MODE_STA = "sta"
        const val DEFAULT_SSID = "A6400-5G-SYNC"
        const val DEFAULT_PSK = "a6400-wifisync"
        const val DEFAULT_HOST = "192.168.122.1"
        const val DEFAULT_PORT = 8765

        // On by default: the live gallery shows the camera's photos as previews
        // before their RAW files (GET /preview/<seq>). A saved choice is kept.
        const val DEFAULT_ARW_INSTANT_PREVIEW = true
        private const val PREFS_NAME = "bionz_wifisync_prefs"

        fun preferences(context: Context): SharedPreferences =
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

        fun load(context: Context): SyncConfig {
            val prefs = preferences(context)
            return SyncConfig(
                ssid = prefs.getString("ssid", DEFAULT_SSID) ?: DEFAULT_SSID,
                psk = prefs.getString("psk", DEFAULT_PSK) ?: DEFAULT_PSK,
                host = prefs.getString("host", DEFAULT_HOST) ?: DEFAULT_HOST,
                port = prefs.getInt("port", DEFAULT_PORT).coerceIn(1, 65535),
                autoSuggestWifi = prefs.getBoolean("autoSuggestWifi", true),
                arwInstantPreview = prefs.getBoolean("arwInstantPreview", DEFAULT_ARW_INSTANT_PREVIEW),
                connectionMode = if (prefs.getString("connectionMode", MODE_AP) == MODE_STA) MODE_STA else MODE_AP
            )
        }

        fun save(context: Context, cfg: SyncConfig) {
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit()
                .putString("ssid", cfg.ssid.trim().ifEmpty { DEFAULT_SSID })
                .putString("psk", cfg.psk)
                .putString("host", cfg.host.trim().ifEmpty { DEFAULT_HOST })
                .putInt("port", cfg.port.coerceIn(1, 65535))
                .putBoolean("autoSuggestWifi", cfg.autoSuggestWifi)
                .putBoolean("arwInstantPreview", cfg.arwInstantPreview)
                .putString("connectionMode", if (cfg.connectionMode == MODE_STA) MODE_STA else MODE_AP)
                .apply()
        }

        /**
         * The card state of an earlier version is not carried over. Its
         * Pause meant something else (revision 2). And a request for full
         * files never outlives the app that took it: at the first start of
         * another install ([install] changed: any APK put over this one),
         * every file still asked for is dropped once, and Pause with them;
         * the files that came stay. Called when the app or the sync starts
         * (both on the main thread, so one of them does it).
         */
        fun migrateCardState(context: Context, install: String = installStamp(context)) {
            val prefs = preferences(context)
            val edit = prefs.edit()
            var changed = false
            if (prefs.getInt(KEY_CARD_REVISION, 0) < CARD_REVISION) {
                edit.remove(KEY_PAUSED).putInt(KEY_CARD_REVISION, CARD_REVISION)
                changed = true
            }
            if (prefs.getString(KEY_INSTALL, null) != install) {
                val dropped = CardLedger.open(context) { it.dropAllRequests() }
                if (dropped > 0) {
                    android.util.Log.i("BionzSync", "New install ($install): $dropped files asked for by the earlier one dropped")
                }
                edit.remove(KEY_PAUSED).putString(KEY_INSTALL, install)
                changed = true
            }
            // On disk before the sync reads the ledger.
            if (changed) edit.commit()
        }

        /**
         * What changes with every APK installed, the same build again
         * included: when Android last installed or updated the app, with its
         * version code (1 for every build of this app, so never enough
         * alone). "" when Android does not say (requests are then dropped
         * at the first start only).
         */
        fun installStamp(context: Context): String = try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            "${info.longVersionCode}:${info.lastUpdateTime}"
        } catch (_: Exception) {
            ""
        }

        private const val KEY_CARD_REVISION = "cardRevision"
        private const val CARD_REVISION = 2
        private const val KEY_INSTALL = "cardInstall"

        /** The full-file downloads are paused (Pause): kept across restarts until Resume or Cancel. */
        fun isPaused(context: Context) = preferences(context).getBoolean(KEY_PAUSED, false)

        fun setPaused(context: Context, paused: Boolean) {
            preferences(context).edit().putBoolean(KEY_PAUSED, paused).apply()
        }

        /** The phone's measured download speed, kept between syncs (ThroughputMeter). */
        fun throughput(context: Context): ThroughputMeter {
            val prefs = preferences(context)
            return ThroughputMeter(
                load = { prefs.getFloat(KEY_RATE, 0f).toDouble() },
                save = { prefs.edit().putFloat(KEY_RATE, it.toFloat()).apply() }
            )
        }

        const val KEY_PAUSED = "backlogPaused"
        private const val KEY_RATE = "measuredBytesPerSec"
    }
}

data class CameraStatus(
    val cameraId: String,
    val fw: String,
    val queueHead: Int,
    val queueLen: Int,
    val ack: Int,
    val powerState: Int,
    val apChanspec: Int,
    val apWidth: Int,
    val uptimeMs: Long,
    /** Files still to fetch (a JPG superseded by its ARW not counted); -1 when absent. */
    val queueReady: Int = -1,
    /** Total size of those files; -1 when absent. */
    val bytesPending: Long = -1L,
    /**
     * "ack_mode":"per_file": the camera acks each file on its own, in any order;
     * otherwise an ack also passes every lower seq.
     */
    val perFileAcks: Boolean = false,
    /**
     * Queue slots the camera has left for new shots ("ring_free", per-file
     * acks); -1 when absent. Records above the oldest pending one hold slots.
     */
    val ringFree: Int = -1,
    /** What the last Range resume cost the camera in CRC pre-read ("xfer_precrc_ms"); -1 when absent. */
    val xferPrecrcMs: Long = -1L,
    /**
     * The camera as WiFiSync names it ("model", "firmware", "build", "target"),
     * when the mod sends them; "" otherwise (the app then tells them from
     * [cameraId], which names the WiFiSync package).
     */
    val model: String = "",
    val firmware: String = "",
    val build: String = "",
    val target: String = "",
    /** The DCF folder WiFiSync watches ("dcim_dir"); "" when it does not say. */
    val dcimDir: String = "",
    /** WiFiSync follows every DCF folder of the card ("all_folders"). */
    val allFolders: Boolean = false,
    /**
     * How WiFiSync survives a camera sleep: "hook" when its pre-suspend hook
     * is in place ("suspend_protection", or "suspend_hook" 1 from an older
     * mod), otherwise what it says ("unavailable for this firmware build",
     * "none"); "" when the mod does not say.
     */
    val suspendProtection: String = "",
    /**
     * The camera serves its card's catalog ("catalog":1): GET /catalog,
     * /cpreview/<folder>/<name>, /cfile/<folder>/<name>. Without it the same
     * rules go through the camera's queue alone: previews (/preview/<seq>),
     * a full file only when asked for (/file/<seq>), see CatalogQueuePolicy.
     */
    val catalog: Boolean = false,
    /**
     * The camera's first look over the card since ON is still going
     * ("discovering"): photos already on the card may still join the queue.
     */
    val discovering: Boolean = false
) {
    /** What the app shows of the camera besides its id, by its snapshot keys. */
    fun factsMap(): Map<String, Any> = mapOf(
        "cameraModel" to model,
        "cameraFirmware" to firmware,
        "cameraBuild" to build,
        "cameraTarget" to target,
        "cardFolder" to dcimDir,
        "allFolders" to allFolders,
        "suspendProtection" to suspendProtection
    )

    /** What the app shows as waiting on the camera. */
    val waitingCount: Int get() = if (queueReady >= 0) queueReady else queueLen

    fun powerStateLabel(): String = when (powerState) {
        0 -> "OFF"
        1 -> "STANDBY"
        2 -> "ACTIVE"
        else -> "UNKNOWN($powerState)"
    }
}

/**
 * Seq to read the camera's manifest from. Within one camera session the stored
 * watermark is an ack the camera returned, so it never passes the camera's ack;
 * above it means another camera session (WiFiSync restarts seq at 1 after an
 * OFF/ON while camera_id stays the same), and reading from it would skip the
 * first seqs of the new session.
 */
fun manifestStart(storedWatermark: Int, status: CameraStatus): Int =
    if (storedWatermark > status.ack) status.ack else storedWatermark

data class ManifestEntry(
    val seqId: Int,
    val name: String,
    val ext: String,
    val sizeBytes: Long,
    val mtime: Long,
    val crc32Hex: String,
    /** DCF folder ("102MSDCF"); "" when the camera does not say (before folder=auto). */
    val folder: String = ""
) {
    /**
     * Which file of the card this is: "102MSDCF/DSC00001.JPG", or the name
     * alone when the camera does not say the folder. Two folders can hold the
     * same name (numbering past DSC09999, File Number: Reset), so the live
     * gallery keys its tiles, previews and requests by this, never by the name
     * alone. The app builds the same key (cameraFileKey in sync_models.dart).
     */
    val key: String get() = cameraFileKey(folder, name)
}

/** See [ManifestEntry.key]. */
fun cameraFileKey(folder: String, name: String) = if (folder.isEmpty()) name else "$folder/$name"

/**
 * [name] with the number of its DCF [folder] before the extension:
 * "DSC00001 (102).JPG" for "102MSDCF". The whole folder name when it does not
 * start with a 3-digit number.
 */
fun folderTaggedName(name: String, folder: String): String {
    val tag = folder.take(3).takeIf { it.length == 3 && it.all { c -> c in '0'..'9' } } ?: folder
    val dot = name.lastIndexOf('.')
    return if (dot <= 0) "$name ($tag)" else "${name.substring(0, dot)} ($tag)${name.substring(dot)}"
}

/**
 * The date to record for a saved photo of [savedBytes] bytes: the manifest's,
 * unless the file's size changed between its listing and its download. The
 * camera lists a file that may still be written and corrects its size and date
 * later (ws_queue_push), so a date listed with another size is not the file's.
 * 0 means unknown.
 */
fun recordedMtime(entry: ManifestEntry, savedBytes: Long): Long =
    if (entry.sizeBytes == savedBytes) entry.mtime else 0L

data class SyncedFileRecord(
    val cameraId: String,
    val dcfName: String,
    val seqId: Int,
    val sizeBytes: Long,
    val crc32Hex: String,
    val localPath: String,
    val syncedAtMs: Long,
    /** DCF folder; "" when unknown (rows saved before folders, older cameras). */
    val folder: String = "",
    /**
     * The name the photo was saved under on the phone: [dcfName], or
     * "DSC00001 (102).JPG" when another folder's photo has that name. The app
     * lists, opens, grades and exports the photo by this name.
     */
    val shownName: String = dcfName,
    /** The file's date on the card as the manifest gives it; 0 when unknown. */
    val mtime: Long = 0L
) {
    /** For the app: its name there is the saved one. */
    fun toMap(): Map<String, Any> = mapOf(
        "cameraId" to cameraId,
        "dcfName" to shownName,
        "folder" to folder,
        "cardName" to dcfName,
        "seqId" to seqId,
        "sizeBytes" to sizeBytes,
        "crc32" to crc32Hex,
        "localPath" to localPath,
        "syncedAtMs" to syncedAtMs
    )
}

/**
 * Extension point for automatic mobile BIONZ Look Lab processing once a verified
 * .JPG or .ARW photo is saved locally.
 */
interface PostTransferHook {
    val name: String
    fun onFileVerified(record: SyncedFileRecord, verifiedFile: File? = null)
}

class NoOpPostTransferHook : PostTransferHook {
    override val name: String = "NoOpPostTransferHook (Transfer-only v1)"
    override fun onFileVerified(record: SyncedFileRecord, verifiedFile: File?) {
        // Transfer-only fallback hook.
    }
}
