package com.bionz.looklab

import android.content.ContentValues
import android.content.Context
import android.net.Network
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.util.Locale
import java.util.zip.CRC32

/** [errorCode]: the camera's {"error":"<code>"}, when its answer had one. */
class CameraHttpException(message: String, val httpCode: Int = 0, val errorCode: String? = null) : IOException(message)

data class DownloadResult(
    val sizeBytes: Long,
    val crc32Hex: String,
    val resumedFromBytes: Long,
    /** The camera gave the file's CRC-32 and it matched; false when it said "pending". */
    val crcChecked: Boolean = true
)

/** GET /cinfo/<folder>/<name>: the file's size now, and its CRC-32 when the camera knows it. */
data class CardFileInfo(val sizeBytes: Long, val crc32Hex: String?)

class CameraHttpClient(
    private val host: String,
    private val port: Int,
    private val requireBoundNetwork: Boolean = true,
    private val connectTimeoutMs: Int = CONNECT_TIMEOUT_MS,
    private val networkProvider: () -> Network?
) {
    private data class HttpResponse(
        val statusCode: Int,
        val headers: Map<String, String>,
        val bodyBytes: ByteArray
    )

    /**
     * True once a TCP connection to [host] went through: the camera and its
     * listener are there, even if the answer then does not come in time.
     */
    @Volatile
    var connected = false
        private set

    private fun openBoundSocket(readTimeoutMs: Int): Socket {
        val net = networkProvider()
        if (requireBoundNetwork && net == null) {
            throw CameraHttpException("Camera Wi-Fi network not bound")
        }
        val sock = net?.socketFactory?.createSocket() ?: Socket()
        try {
            sock.soTimeout = readTimeoutMs
            sock.tcpNoDelay = true
            sock.receiveBufferSize = 1024 * 1024
            sock.connect(InetSocketAddress(host, port), connectTimeoutMs)
        } catch (t: Throwable) {
            try {
                sock.close()
            } catch (_: Throwable) {
            }
            throw t
        }
        connected = true
        return sock
    }

    private fun readHeaderBlock(input: InputStream): Pair<Int, Map<String, String>> {
        val headerBuf = ByteArrayOutputStream(512)
        var state = 0
        while (headerBuf.size() < MAX_HEADER_BYTES) {
            val b = input.read()
            if (b < 0) throw CameraHttpException("Unexpected EOF while reading headers")
            headerBuf.write(b)
            state = when {
                state == 0 && b == '\r'.code -> 1
                state == 1 && b == '\n'.code -> 2
                state == 2 && b == '\r'.code -> 3
                state == 3 && b == '\n'.code -> 4
                b == '\r'.code -> 1
                else -> 0
            }
            if (state == 4) break
        }
        if (state != 4) throw CameraHttpException("HTTP response header too large")
        val text = headerBuf.toString(StandardCharsets.US_ASCII.name())
        val lines = text.split("\r\n")
        if (lines.isEmpty()) throw CameraHttpException("Empty HTTP status line")
        val parts = lines[0].split(" ", limit = 3)
        if (parts.size < 2) throw CameraHttpException("Malformed HTTP status line: ${lines[0]}")
        val code = parts[1].toIntOrNull()
            ?: throw CameraHttpException("Invalid HTTP status code: ${lines[0]}")
        val map = LinkedHashMap<String, String>()
        for (i in 1 until lines.size) {
            val line = lines[i]
            if (line.isEmpty()) continue
            val colon = line.indexOf(':')
            if (colon > 0) {
                val key = line.substring(0, colon).trim().lowercase(Locale.US)
                val value = line.substring(colon + 1).trim()
                map[key] = value
            }
        }
        return Pair(code, map)
    }

    /**
     * Reads a body of [contentLength] bytes, or up to the end of the stream
     * when the length is not given. Refuses more than [maxBytes], before
     * reading when the length says so: [target] names the answer in the error.
     */
    private fun readFixedBody(
        input: InputStream,
        contentLength: Long?,
        maxBytes: Int,
        target: String,
        whole: Boolean = false
    ): ByteArray {
        if (contentLength != null && contentLength > maxBytes) {
            throw CameraHttpException("$target: answer of $contentLength bytes, over the $maxBytes-byte limit")
        }
        val out = ByteArrayOutputStream(contentLength?.toInt()?.coerceIn(64, 65536) ?: 1024)
        val buf = ByteArray(8192)
        var total = 0L
        while (contentLength == null || total < contentLength) {
            val want = if (contentLength == null) buf.size else minOf(buf.size.toLong(), contentLength - total).toInt()
            val n = input.read(buf, 0, want)
            if (n <= 0) break
            if (total + n > maxBytes) {
                throw CameraHttpException("$target: answer over the $maxBytes-byte limit")
            }
            out.write(buf, 0, n)
            total += n
        }
        // A JSON answer cut short (the camera switched off mid-answer) is a
        // dropped link, never an answer to read.
        if (whole && contentLength != null && total < contentLength) {
            throw CameraHttpException("$target: answer cut after $total of $contentLength bytes")
        }
        return out.toByteArray()
    }

    /** The long poll's socket while it waits, so [abortWait] can end it. */
    @Volatile
    private var waitSocket: Socket? = null

    /**
     * Ends a long poll in progress ("Sync now"): its read fails at once and the
     * camera, which serves one connection at a time, is free again.
     */
    fun abortWait() {
        try {
            waitSocket?.close()
        } catch (_: Throwable) {
        }
    }

    private fun requestText(
        method: String,
        target: String,
        body: ByteArray? = null,
        readTimeoutMs: Int = DEFAULT_READ_TIMEOUT_MS,
        abortable: Boolean = false,
        maxBodyBytes: Int = MAX_JSON_BYTES,
        /** The whole body or a failure (JSON answers of the card routes). */
        whole: Boolean = false,
        /** One more request header ("Range: bytes=0-0"); none when null. */
        header: String? = null
    ): HttpResponse {
        openBoundSocket(readTimeoutMs).use { sock ->
            if (abortable) waitSocket = sock
            val req = StringBuilder()
            req.append(method).append(' ').append(target).append(" HTTP/1.1\r\n")
            req.append("Host: ").append(host).append(':').append(port).append("\r\n")
            req.append("Connection: close\r\n")
            if (header != null) req.append(header).append("\r\n")
            if (body != null) {
                req.append("Content-Type: application/json\r\n")
                req.append("Content-Length: ").append(body.size).append("\r\n")
            }
            req.append("\r\n")
            val os = sock.getOutputStream()
            os.write(req.toString().toByteArray(StandardCharsets.US_ASCII))
            if (body != null && body.isNotEmpty()) {
                os.write(body)
            }
            os.flush()

            val input = BufferedInputStream(sock.getInputStream(), 16384)
            val (code, headers) = readHeaderBlock(input)
            val len = headers["content-length"]?.toLongOrNull()
            val bytes = readFixedBody(input, len, maxBodyBytes, target.substringBefore('?'), whole)
            if (abortable) waitSocket = null
            return HttpResponse(code, headers, bytes)
        }
    }

    fun fetchStatus(readTimeoutMs: Int = DEFAULT_READ_TIMEOUT_MS): CameraStatus {
        val resp = requestText("GET", "/status", readTimeoutMs = readTimeoutMs)
        if (resp.statusCode != 200) {
            throw CameraHttpException("/status failed with HTTP ${resp.statusCode}", resp.statusCode)
        }
        val j = JSONObject(String(resp.bodyBytes, StandardCharsets.UTF_8))
        return CameraStatus(
            cameraId = j.optString("camera_id", "unknown"),
            fw = j.optString("fw", ""),
            queueHead = j.optInt("queue_head", 0),
            queueLen = j.optInt("queue_len", 0),
            ack = j.optInt("ack", 0),
            powerState = j.optInt("power_state", 0),
            apChanspec = j.optInt("ap_chanspec", 0),
            apWidth = j.optInt("ap_width", 0),
            uptimeMs = j.optLong("uptime_ms", 0L),
            // Newer cameras only; -1 when absent.
            queueReady = if (j.has("queue_ready")) j.optInt("queue_ready", -1) else -1,
            bytesPending = if (j.has("bytes_pending")) j.optLong("bytes_pending", -1L) else -1L,
            perFileAcks = j.optString("ack_mode", "") == "per_file",
            ringFree = if (j.has("ring_free")) j.optInt("ring_free", -1) else -1,
            xferPrecrcMs = if (j.has("xfer_precrc_ms")) j.optLong("xfer_precrc_ms", -1L) else -1L,
            model = j.optString("model", ""),
            firmware = j.optString("firmware", ""),
            build = j.optString("build", ""),
            target = j.optString("target", ""),
            dcimDir = j.optString("dcim_dir", ""),
            allFolders = j.optInt("all_folders", 0) != 0,
            suspendProtection = when {
                j.has("suspend_protection") -> j.optString("suspend_protection", "")
                j.has("suspend_hook") -> if (j.optInt("suspend_hook", 0) == 1) "hook" else "none"
                else -> ""
            },
            catalog = catalogFlag(j),
            discovering = j.optInt("discovering", 0) != 0
        )
    }

    /**
     * One page of the card's catalog (GET /catalog?after=<key>&limit=<n>):
     * the files after [after] (a "folder/name" key or a bare folder, as the
     * previous page's "next" said; the first page when null). Only on a
     * camera whose /status says "catalog":1. 503 "busy": the camera could
     * not list a folder in time; ask again after a pause.
     */
    fun fetchCatalogPage(after: String?, limit: Int = CATALOG_PAGE): CatalogPage {
        val query = StringBuilder("/catalog?limit=").append(limit)
        if (!after.isNullOrEmpty()) {
            require(CATALOG_KEY.matches(after)) { "Not a card file key: $after" }
            query.append("&after=").append(after)
        }
        val resp = requestText("GET", query.toString(), whole = true)
        if (resp.statusCode != 200) {
            throw CameraHttpException(
                "/catalog failed with HTTP ${resp.statusCode}",
                resp.statusCode,
                errorCodeOf(resp.bodyBytes)
            )
        }
        return CatalogFormat.page(String(resp.bodyBytes, StandardCharsets.UTF_8))
    }

    /**
     * GET /cinfo/<folder>/<name>: the file's size now and its CRC-32 when
     * the camera keeps it (after a /cfile stream that read the whole file).
     * [computeCrc] (?crc=1) makes the camera read the file once when it
     * does not: the answer then takes as long as that read.
     */
    fun fetchCardInfo(folder: String, name: String, computeCrc: Boolean = false): CardFileInfo {
        val resp = requestText(
            "GET",
            "/cinfo/${cardPath(folder, name)}" + if (computeCrc) "?crc=1" else "",
            readTimeoutMs = if (computeCrc) CRC_READ_TIMEOUT_MS else DEFAULT_READ_TIMEOUT_MS,
            whole = true
        )
        if (resp.statusCode != 200) {
            throw CameraHttpException(
                "/cinfo failed with HTTP ${resp.statusCode}",
                resp.statusCode,
                errorCodeOf(resp.bodyBytes)
            )
        }
        val j = JSONObject(String(resp.bodyBytes, StandardCharsets.UTF_8))
        return CardFileInfo(
            sizeBytes = j.optLong("size", -1L),
            crc32Hex = if (j.isNull("crc32")) null else j.optString("crc32", "").lowercase(Locale.US).ifEmpty { null }
        )
    }

    /**
     * The JPEG embedded in a card file (GET /cpreview/<folder>/<name>). An
     * HTTP error is an answer (none for this file, or busy), not an exception;
     * only network failures throw, and an answer over [MAX_PREVIEW_BYTES].
     */
    fun fetchCardPreview(folder: String, name: String): PreviewFetch {
        val resp = requestText(
            "GET",
            "/cpreview/${cardPath(folder, name)}",
            readTimeoutMs = DEFAULT_READ_TIMEOUT_MS,
            maxBodyBytes = MAX_PREVIEW_BYTES
        )
        return when (resp.statusCode) {
            // The camera does not serve its card right now: asked again later.
            403 -> throw CameraHttpException("/cpreview refused (HTTP 403)", 403, errorCodeOf(resp.bodyBytes))
            // The route exists (catalog): a 404 is "no preview in this file".
            404, 422 -> PreviewFetch.NotAvailable
            else -> PreviewFetch.classify(
                resp.statusCode,
                resp.bodyBytes,
                resp.headers["content-length"]?.toLongOrNull()
            )
        }
    }

    /** The camera's last log lines (GET /log, text); null when it has no such route. */
    fun fetchLog(): String? {
        val resp = requestText("GET", "/log", maxBodyBytes = MAX_LOG_BYTES)
        if (resp.statusCode == 404) return null
        if (resp.statusCode != 200) {
            throw CameraHttpException("/log failed with HTTP ${resp.statusCode}", resp.statusCode)
        }
        return String(resp.bodyBytes, StandardCharsets.US_ASCII)
    }

    fun fetchManifestAll(since: Int): List<ManifestEntry> {
        val entries = ArrayList<ManifestEntry>()
        var cur = since
        for (pageIdx in 0 until 64) {
            val resp = requestText("GET", "/manifest?since=$cur")
            if (resp.statusCode != 200) {
                throw CameraHttpException("/manifest failed with HTTP ${resp.statusCode}", resp.statusCode)
            }
            val j = JSONObject(String(resp.bodyBytes, StandardCharsets.UTF_8))
            val files = j.optJSONArray("files") ?: break
            if (files.length() == 0) break
            var lastSeq = cur
            for (i in 0 until files.length()) {
                val entry = manifestEntryOf(files.getJSONObject(i))
                entries.add(entry)
                lastSeq = entry.seqId
            }
            if (lastSeq <= cur) break
            cur = lastSeq
        }
        return entries
    }

    fun waitEvent(since: Int): Boolean {
        val resp = try {
            requestText("GET", "/events?since=$since", readTimeoutMs = EVENT_READ_TIMEOUT_MS, abortable = true)
        } finally {
            waitSocket = null
        }
        if (resp.statusCode == 503) {
            throw CameraHttpException("Camera sync shutting down", 503)
        }
        if (resp.statusCode != 200) {
            throw CameraHttpException("/events failed with HTTP ${resp.statusCode}", resp.statusCode)
        }
        val j = JSONObject(String(resp.bodyBytes, StandardCharsets.UTF_8))
        return j.optBoolean("woke", false)
    }

    /**
     * Downloads [entry] into [partFile], resuming with a Range request from what
     * the file already holds (a paused download, or one cut by a lost link).
     * [shouldPause] is asked after every chunk written but the last: true stops
     * at that chunk boundary with the partial file flushed to disk, and the call
     * returns null; a later call resumes it.
     */
    fun downloadWithResume(
        entry: ManifestEntry,
        partFile: File,
        onProgress: (bytesReceived: Long, totalBytes: Long) -> Unit,
        shouldPause: () -> Boolean = { false }
    ): DownloadResult? = download("/file/${entry.seqId}", entry, partFile, onProgress, shouldPause)

    /**
     * Downloads a card file by name (GET /cfile/<folder>/<name>, a camera
     * with a catalog) into [partFile], resuming with a Range request from
     * what it holds; the same checks as [downloadWithResume]. [entry] carries
     * its folder, name and listed size (seq 0).
     */
    fun downloadCardFile(
        entry: ManifestEntry,
        partFile: File,
        onProgress: (bytesReceived: Long, totalBytes: Long) -> Unit,
        shouldPause: () -> Boolean = { false }
    ): DownloadResult? {
        // A whole copy kept from an attempt whose check was put off (the file
        // changed on the camera while it computed the CRC): checked again,
        // downloaded again only when the size or the CRC differs.
        if (entry.sizeBytes > 0L && partFile.isFile && partFile.length() == entry.sizeBytes) {
            val crc = computeFileCrc32Hex(partFile)
            if (cameraHasCopy(entry, partFile.length(), crc, partFile)) {
                return DownloadResult(partFile.length(), crc, partFile.length(), crcChecked = true)
            }
        }
        val dl = download("/cfile/${cardPath(entry.folder, entry.name)}", entry, partFile, onProgress, shouldPause)
            ?: return null
        if (dl.crcChecked) return dl
        // The camera said "pending": it learns the CRC as it streams the whole
        // file, so /cinfo has it now (else it reads the file once for it).
        if (!cameraHasCopy(entry, dl.sizeBytes, dl.crc32Hex, partFile)) {
            throw CameraHttpException(
                "CRC-32 mismatch: local=${dl.crc32Hex} (${dl.sizeBytes} B) on ${entry.key}"
            )
        }
        return dl.copy(crcChecked = true)
    }

    /**
     * The camera's /cinfo says [partFile] ([sizeBytes], [crc32Hex]) is its
     * file. false: another size or CRC, and the copy is deleted (it comes
     * again). A "file_changed" (409) while the camera computes the CRC
     * throws and keeps the copy: it is checked again later, not taken for a
     * bad copy.
     */
    private fun cameraHasCopy(entry: ManifestEntry, sizeBytes: Long, crc32Hex: String, partFile: File): Boolean {
        val info = fetchCardInfo(entry.folder, entry.name).let {
            if (it.crc32Hex == null) fetchCardInfo(entry.folder, entry.name, computeCrc = true) else it
        }
        if (info.sizeBytes == sizeBytes && info.crc32Hex == crc32Hex) return true
        partFile.delete()
        return false
    }

    private fun download(
        path: String,
        entry: ManifestEntry,
        partFile: File,
        onProgress: (bytesReceived: Long, totalBytes: Long) -> Unit,
        shouldPause: () -> Boolean
    ): DownloadResult? {
        partFile.parentFile?.mkdirs()
        var offset = if (partFile.isFile) partFile.length() else 0L
        openBoundSocket(STREAM_READ_TIMEOUT_MS).use { sock ->
            val req = StringBuilder()
            req.append("GET ").append(path).append(" HTTP/1.1\r\n")
            req.append("Host: ").append(host).append(':').append(port).append("\r\n")
            if (offset > 0L) {
                req.append("Range: bytes=").append(offset).append("-\r\n")
            }
            req.append("Connection: close\r\n\r\n")
            val os = sock.getOutputStream()
            os.write(req.toString().toByteArray(StandardCharsets.US_ASCII))
            os.flush()

            val input = BufferedInputStream(sock.getInputStream(), IO_CHUNK)
            val (code, headers) = readHeaderBlock(input)
            if (code == 416) {
                partFile.delete()
                throw CameraHttpException("Range not satisfiable; cleared .part", 416)
            }
            if (code != 200 && code != 206) {
                // A refusal says why in a small JSON body ({"error":"..."}).
                val why = if (code == 403) {
                    val len = headers["content-length"]?.toLongOrNull()
                    errorCodeOf(readFixedBody(input, len, MAX_ERROR_BYTES, path))
                } else {
                    null
                }
                throw CameraHttpException("$path HTTP $code", code, why)
            }
            // The seq must still mean the listed photo: the camera numbers its
            // queue again from 1 after an OFF/ON, and says which file it sends.
            // Checked before a byte is written; a partial file is kept as it is.
            val servedName = headers["x-file-name"]
            if (!servedName.isNullOrEmpty() && servedName != entry.name) {
                throw CameraHttpException("$path is now $servedName, not ${entry.name}")
            }
            // The same name can sit in two card folders: the folder must match
            // too, when both the listing and the answer say it.
            val servedFolder = headers["x-file-folder"]
            if (!servedFolder.isNullOrEmpty() && entry.folder.isNotEmpty() && servedFolder != entry.folder) {
                throw CameraHttpException(
                    "$path is now $servedFolder/${servedName ?: entry.name}, not ${entry.key}"
                )
            }
            if (code == 200 && offset > 0L) {
                offset = 0L
            }
            val serverSize = headers["x-file-size"]?.toLongOrNull() ?: entry.sizeBytes
            val serverCrc = (headers["x-crc32"] ?: entry.crc32Hex).lowercase(Locale.US)
            val contentLength = headers["content-length"]?.toLongOrNull()
                ?: throw CameraHttpException("Missing Content-Length on $path")

            var written = 0L
            var paused = false
            val buf = ByteArray(IO_CHUNK)
            val inlineCrc = if (offset == 0L) CRC32() else null
            FileOutputStream(partFile, offset > 0L).use { fos ->
                val bos = BufferedOutputStream(fos, IO_CHUNK)
                while (written < contentLength) {
                    val want = minOf(buf.size.toLong(), contentLength - written).toInt()
                    val n = input.read(buf, 0, want)
                    if (n <= 0) break
                    inlineCrc?.update(buf, 0, n)
                    bos.write(buf, 0, n)
                    written += n
                    onProgress(offset + written, if (serverSize > 0L) serverSize else offset + contentLength)
                    if (written < contentLength && shouldPause()) {
                        paused = true
                        break
                    }
                }
                bos.flush()
                fos.fd.sync()
            }
            if (paused) return null

            if (written != contentLength) {
                throw CameraHttpException("Short transfer: got $written of $contentLength bytes")
            }
            val total = partFile.length()
            if (serverSize > 0L && total != serverSize) {
                throw CameraHttpException("Size mismatch: local=$total server=$serverSize")
            }
            val localCrc = if (inlineCrc != null) {
                String.format(Locale.US, "%08x", inlineCrc.value and 0xFFFFFFFFL)
            } else {
                computeFileCrc32Hex(partFile)
            }
            if (serverCrc.isNotEmpty() && serverCrc != "pending" && localCrc != serverCrc) {
                partFile.delete()
                throw CameraHttpException("CRC-32 mismatch: local=$localCrc server=$serverCrc")
            }
            return DownloadResult(
                sizeBytes = total,
                crc32Hex = localCrc,
                resumedFromBytes = offset,
                crcChecked = serverCrc.isNotEmpty() && serverCrc != "pending"
            )
        }
    }

    /**
     * Fetches the JPEG embedded in a queued .ARW via GET /preview/<seqId>. An HTTP
     * error is an answer (no preview, busy, or no such route), not an exception;
     * only network failures throw, and an answer over [MAX_PREVIEW_BYTES].
     */
    fun fetchPreview(seqId: Int): PreviewFetch {
        val resp = requestText(
            "GET",
            "/preview/$seqId",
            readTimeoutMs = DEFAULT_READ_TIMEOUT_MS,
            maxBodyBytes = MAX_PREVIEW_BYTES
        )
        return PreviewFetch.classify(
            resp.statusCode,
            resp.bodyBytes,
            resp.headers["content-length"]?.toLongOrNull()
        )
    }

    /**
     * Whether the camera can still open the file of queue entry [seqId]:
     * GET /file/<seq> for its first byte only (the camera opens the file
     * and reads one byte; no CRC). A file deleted on the card stays in the
     * queue of a WiFiSync without a catalog, and its /file answers 503
     * "open_failed". Network failures throw.
     */
    fun probeFile(seqId: Int): FilePresence {
        val resp = requestText("GET", "/file/$seqId", maxBodyBytes = MAX_ERROR_BYTES, header = "Range: bytes=0-0")
        return FilePresence.of(resp.statusCode, errorCodeOf(resp.bodyBytes))
    }

    fun postAck(seqId: Int, sizeBytes: Long, crc32Hex: String): Int {
        val payload = JSONObject().apply {
            put("size", sizeBytes)
            if (crc32Hex.isNotEmpty()) put("crc32", crc32Hex)
        }.toString().toByteArray(StandardCharsets.UTF_8)
        val resp = requestText("POST", "/ack/$seqId", body = payload)
        if (resp.statusCode != 200) {
            throw CameraHttpException("/ack/$seqId failed with HTTP ${resp.statusCode}", resp.statusCode)
        }
        val j = JSONObject(String(resp.bodyBytes, StandardCharsets.UTF_8))
        return j.optInt("ack", seqId)
    }

    companion object {
        /** Files per /catalog page asked for (the camera may send fewer). */
        const val CATALOG_PAGE = 200

        /**
         * A /catalog cursor: "folder/name", or a bare folder (a page the
         * camera cut on its time limit). Nothing else is sent.
         */
        private val CATALOG_KEY = Regex("[1-9][0-9]{2}[A-Za-z0-9_]{5}(/[A-Za-z0-9_]{4}[0-9]{4}\\.[A-Za-z0-9]{3})?")

        /** The longest refusal body read (an {"error":"..."} JSON). */
        private const val MAX_ERROR_BYTES = 4096

        private val ERROR_CODE = Regex("\"error\"\\s*:\\s*\"([A-Za-z0-9_]+)\"")

        /** The camera's {"error":"<code>"}; null when the body has none. */
        internal fun errorCodeOf(body: ByteArray): String? =
            ERROR_CODE.find(String(body, StandardCharsets.UTF_8))?.groupValues?.get(1)

        /**
         * A card route (/catalog, /cpreview, /cfile, /cinfo) answered 403: the
         * camera does not serve its card right now. Not the file's fault and
         * not a lost link: the card waits and is asked again later, while the
         * camera's queue still works.
         */
        fun isCardRefused(t: Throwable) = t is CameraHttpException && t.httpCode == 403

        /** /cinfo?crc=1 reads a whole file on the camera before it answers. */
        private const val CRC_READ_TIMEOUT_MS = 120_000

        /** "folder/name" for a card route, refused unless both are DCF names (no "..", no other root). */
        internal fun cardPath(folder: String, name: String): String {
            require(CatalogFormat.isDcfFolder(folder)) { "Not a DCF folder: $folder" }
            require(CatalogFormat.isDcfName(name)) { "Not a DCF file name: $name" }
            return "$folder/$name"
        }

        /** /status "catalog": 1 (or true) when the camera serves its card by name. */
        internal fun catalogFlag(j: JSONObject): Boolean = when (val v = j.opt("catalog")) {
            is Boolean -> v
            is Number -> v.toInt() != 0
            is String -> v == "1" || v.equals("true", ignoreCase = true)
            else -> false
        }

        private const val IO_CHUNK = 256 * 1024
        private const val CONNECT_TIMEOUT_MS = 4000
        private const val DEFAULT_READ_TIMEOUT_MS = 10000
        private const val STREAM_READ_TIMEOUT_MS = 15000
        private const val EVENT_READ_TIMEOUT_MS = 28000
        private const val MAX_HEADER_BYTES = 8192

        /**
         * Largest answers kept in memory (only /file goes to disk), far above
         * what WiFiSync sends: a /manifest page is at most 4 KiB
         * (send_manifest in mods/wifisync/wifisync_core.c).
         */
        internal const val MAX_JSON_BYTES = 256 * 1024
        internal const val MAX_LOG_BYTES = 1024 * 1024
        internal const val MAX_PREVIEW_BYTES = 8 * 1024 * 1024

        /** One /manifest file; "folder" is absent on cameras before folder=auto. */
        fun manifestEntryOf(item: JSONObject) = ManifestEntry(
            seqId = item.getInt("seq_id"),
            name = item.getString("name"),
            ext = item.optString("ext", ""),
            sizeBytes = item.optLong("size", 0L),
            mtime = item.optLong("mtime", 0L),
            // null until the camera has read the file; optString would give "null".
            crc32Hex = if (item.isNull("crc32")) "" else item.getString("crc32").lowercase(Locale.US),
            folder = if (item.isNull("folder")) "" else item.getString("folder")
        )

        fun computeFileCrc32Hex(file: File): String {
            val crc = CRC32()
            val buf = ByteArray(IO_CHUNK)
            FileInputStream(file).use { fis ->
                while (true) {
                    val n = fis.read(buf)
                    if (n <= 0) break
                    crc.update(buf, 0, n)
                }
            }
            return String.format(Locale.US, "%08x", crc.value and 0xFFFFFFFFL)
        }

        private fun insertPendingMediaStoreEntry(
            context: Context,
            dcfName: String,
            dcimSubdir: String = "BionzLookLab"
        ): Pair<Uri, String> {
            val lower = dcfName.lowercase(Locale.US)
            val isJpg = lower.endsWith(".jpg") || lower.endsWith(".jpeg")
            val mimeType = if (isJpg) "image/jpeg" else "image/x-sony-arw"
            val resolver = context.contentResolver
            var relPath = "${Environment.DIRECTORY_DCIM}/$dcimSubdir"
            val uri = try {
                val values = ContentValues().apply {
                    put(MediaStore.MediaColumns.DISPLAY_NAME, dcfName)
                    put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                    put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
                    put(MediaStore.MediaColumns.IS_PENDING, 1)
                }
                resolver.insert(
                    MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),
                    values
                )
            } catch (e: IllegalArgumentException) {
                if (isJpg || android.os.Build.VERSION.SDK_INT < android.os.Build.VERSION_CODES.Q) {
                    throw e
                }
                relPath = "${Environment.DIRECTORY_DOWNLOADS}/$dcimSubdir"
                val dlValues = ContentValues().apply {
                    put(MediaStore.MediaColumns.DISPLAY_NAME, dcfName)
                    put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                    put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
                    put(MediaStore.MediaColumns.IS_PENDING, 1)
                }
                resolver.insert(
                    MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),
                    dlValues
                )
            } ?: throw IOException("MediaStore insert returned null for $dcfName")
            return Pair(uri, relPath)
        }

        private fun publishStreamToMediaStore(
            context: Context,
            fileName: String,
            dcimSubdir: String,
            writer: (java.io.OutputStream) -> Unit
        ): String {
            val resolver = context.contentResolver
            val (uri, relPath) = insertPendingMediaStoreEntry(context, fileName, dcimSubdir)

            var ok = false
            try {
                resolver.openOutputStream(uri, "w")?.use { out ->
                    writer(out)
                    out.flush()
                } ?: throw IOException("Failed to open MediaStore OutputStream for $fileName")

                val publishValues = ContentValues().apply {
                    put(MediaStore.MediaColumns.IS_PENDING, 0)
                }
                resolver.update(uri, publishValues, null, null)
                ok = true
                // MediaStore never replaces a file: a name already taken in the
                // folder is saved as "DSC00001 (1).JPG". The location is the one
                // recorded, and the one deleted if the camera refuses this copy.
                return "$relPath/${savedNameOf(context, uri) ?: fileName}"
            } finally {
                if (!ok) {
                    resolver.delete(uri, null, null)
                }
            }
        }

        /** The name MediaStore gave the item at [uri]; null when it does not say. */
        private fun savedNameOf(context: Context, uri: Uri): String? = try {
            context.contentResolver
                .query(uri, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), null, null, null)
                ?.use { c -> if (c.moveToFirst()) c.getString(0)?.takeIf { it.isNotEmpty() } else null }
        } catch (_: Exception) {
            null
        }

        /** Deletes the gallery item saved at [location] ("DCIM/BionzLookLab/DSC00001.ARW"). */
        fun deleteFromMediaStore(context: Context, location: String) {
            val slash = location.lastIndexOf('/')
            if (slash <= 0) return
            val args = arrayOf(location.substring(0, slash + 1), location.substring(slash + 1))
            for (col in listOf(
                MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),
                MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            )) {
                context.contentResolver.delete(
                    col,
                    "${MediaStore.MediaColumns.RELATIVE_PATH} = ? AND ${MediaStore.MediaColumns.DISPLAY_NAME} = ?",
                    args
                )
            }
        }

        fun publishToMediaStore(context: Context, verifiedFile: File, dcfName: String): String {
            return publishStreamToMediaStore(context, dcfName, "BionzLookLab") { out ->
                val buf = ByteArray(IO_CHUNK)
                FileInputStream(verifiedFile).use { fis ->
                    while (true) {
                        val n = fis.read(buf)
                        if (n <= 0) break
                        out.write(buf, 0, n)
                    }
                }
            }
        }
    }
}
