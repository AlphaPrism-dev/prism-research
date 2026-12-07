package com.bionz.looklab

import java.io.BufferedInputStream
import java.io.Closeable
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.util.Collections
import java.util.concurrent.ConcurrentSkipListMap
import java.util.zip.CRC32
import org.json.JSONArray
import org.json.JSONObject

/**
 * A WiFiSync camera with a catalog, on a loopback port, for the real
 * CameraHttpClient, answering as mods/wifisync does (feat/wifisync-catalog):
 * GET /status ("catalog":1), /catalog?after=&limit= (pages that may be cut
 * after a folder, 503 "busy"), /cpreview/<folder>/<name>, /cfile/<folder>/
 * <name> (Range, X-File-Size, X-CRC32 "pending" until a stream read the
 * whole file, X-File-Name), /cinfo/<folder>/<name>[?crc=1]. One connection
 * at a time, like the camera. Every request line is kept in [requests].
 */
class FakeCatalogCamera(
    /** "folder/name" -> the file's bytes, in card order. */
    val files: LinkedHashMap<String, ByteArray>,
    private val pageLimit: Int = 3,
    private val catalog: Boolean = true
) : Closeable {
    private val server = ServerSocket(0, 8, InetAddress.getLoopbackAddress())
    val port: Int get() = server.localPort
    val requests: MutableList<String> = Collections.synchronizedList(ArrayList())

    /** Files whose embedded preview exists (others answer 404). */
    val previews = HashMap<String, ByteArray>()

    /** Protected files ("protected": true). */
    val protectedKeys = HashSet<String>()

    /** The next /cfile of these keys closes the connection after this many body bytes (a lost link). */
    val dropAfter = HashMap<String, Int>()

    /** /cfile of these keys answers this HTTP code. */
    val refuse = HashMap<String, Int>()

    /** CRC-32 the camera keeps: a /cfile stream that reached the end of the file. */
    val crcKnown = HashSet<String>()

    /** The next /cfile of these keys sends this byte changed at this offset (a bad copy). */
    val corruptAt = HashMap<String, Int>()

    /** The camera keeps a file's CRC after a whole stream (false: /cinfo must ask ?crc=1). */
    @Volatile
    var keepCrc = true

    /** The next /catalog requests answer 503 "busy" this many times. */
    @Volatile
    var busy = 0

    /** A page that reaches this folder is cut after the folder before it: next is that bare folder. */
    var cutBefore: String? = null

    /** The camera refuses its card for now: the card routes answer 403 (an older catalog build did with its published passphrase). */
    @Volatile
    var refuseCard = false

    /** The next /cinfo?crc=1 answers 409 "file_changed" this many times (the file changed during the read). */
    @Volatile
    var cinfoChanged = 0

    /** The next request whose path starts with this is cut: OFF closes the connection without an answer. */
    @Volatile
    var hangUpOn: String? = null

    /** The next /catalog answer is cut after its headers and half its body. */
    @Volatile
    var cutCatalogBody = false

    /** The next /catalog page comes back empty and done although entries were walked. */
    @Volatile
    var emptyDone = false

    @Volatile
    var queueHead = 0

    /**
     * The camera's queue as WiFiSync before the card catalog lists it (the
     * phone's pinned e88c78fd): no "folder" in /manifest, and after a camera
     * restart no CRC-32 yet ([manifestCrc] false).
     */
    @Volatile
    var manifestFolders = true

    @Volatile
    var manifestCrc = true

    /** /status "dcim_dir": the folder WiFiSync watches; null: not said. */
    @Volatile
    var dcimDir: String? = null

    /** /status "discovering": the camera's first look over its card since ON. */
    @Volatile
    var discovering = false

    /**
     * Files deleted on the card ("folder/name"). A WiFiSync without a catalog
     * keeps them in its queue: /file and /preview answer 503 "open_failed"
     * (Fsys_Open fails), /manifest still lists them. Every probe is counted
     * in [requests].
     */
    val deleted: MutableSet<String> = Collections.synchronizedSet(HashSet())

    /**
     * The camera's queue, seq -> "folder/name" of [files], not acked yet:
     * GET /manifest?since= (pages of [manifestPage]), /file/<seq> (Range),
     * /preview/<seq> (RAWs), POST /ack/<seq> (per-file acks). Empty: the
     * queue routes list nothing, as before.
     */
    val queue = ConcurrentSkipListMap<Int, String>()

    /** Entries per /manifest page (the camera stops a page at about 3.8 kB). */
    var manifestPage = 3

    /** How long GET /file/<seq> takes before it sends its file (a RAW over the camera's Wi-Fi). */
    @Volatile
    var fileDelayMs = 0L

    /** How long GET /events holds before it answers "nothing new" (the camera's is 20 s). */
    @Volatile
    var eventsHoldMs = 200L

    private val thread = Thread({ serve() }, "FakeCatalogCamera").apply {
        isDaemon = true
        start()
    }

    private fun serve() {
        while (!server.isClosed) {
            val sock = try {
                server.accept()
            } catch (_: Exception) {
                return
            }
            try {
                sock.use { handle(it) }
            } catch (_: Exception) {
                // The client went away: next connection.
            }
        }
    }

    private fun handle(sock: Socket) {
        val input = BufferedInputStream(sock.getInputStream())
        val head = StringBuilder()
        while (!head.endsWith("\r\n\r\n")) {
            val b = input.read()
            if (b < 0) return
            head.append(b.toChar())
        }
        val lines = head.split("\r\n")
        val (method, target) = lines[0].split(" ").let { it[0] to it[1] }
        val rangeSpec = lines.firstOrNull { it.lowercase().startsWith("range:") }?.substringAfter("bytes=")
        // A look at one byte of a queued file is no download: "PROBE /file/<seq>".
        requests.add(if (rangeSpec?.trim() == "0-0" && target.startsWith("/file/")) "PROBE $target" else "$method $target")
        val range = rangeSpec?.substringBefore('-')?.trim()?.toLongOrNull()
        val rangeEnd = rangeSpec?.substringAfter('-', "")?.trim()?.toLongOrNull()
        val out = sock.getOutputStream()
        val path = target.substringBefore('?')
        val query = target.substringAfter('?', "").split('&').filter { it.contains('=') }
            .associate { it.substringBefore('=') to it.substringAfter('=') }
        hangUpOn?.let {
            if (path.startsWith(it)) {
                hangUpOn = null
                return
            }
        }
        when {
            path == "/catalog" && catalog && cutCatalogBody -> {
                cutCatalogBody = false
                val body = page("", 100).toString().toByteArray(StandardCharsets.UTF_8)
                writeHead(out, 200, body.size.toLong(), mapOf("Content-Type" to "application/json"))
                out.write(body, 0, body.size / 2)
            }
            path == "/status" -> json(out, status())
            path == "/manifest" -> json(out, manifest(query["since"]?.toIntOrNull() ?: 0))
            path.startsWith("/file/") -> queueFile(out, path.removePrefix("/file/").toIntOrNull() ?: 0, range, rangeEnd)
            path.startsWith("/preview/") -> queuePreview(out, path.removePrefix("/preview/").toIntOrNull() ?: 0)
            path.startsWith("/ack/") && method == "POST" -> {
                queue.remove(path.removePrefix("/ack/").toIntOrNull() ?: 0)
                json(out, JSONObject().put("ack", cumulativeAck()))
            }
            path == "/events" -> {
                Thread.sleep(eventsHoldMs)
                json(out, JSONObject().put("woke", false))
            }
            refuseCard && catalog && CARD_ROUTES.any { path.startsWith(it) } -> error(out, 403, "weak_passphrase")
            path == "/catalog" && catalog && busy > 0 -> {
                busy--
                error(out, 503, "busy")
            }
            path == "/catalog" && catalog && emptyDone -> {
                emptyDone = false
                json(out, JSONObject("""{"after":"","limit":200,"files":[],"count":0,"next":"","done":true,"seen":40,"ms":6000}"""))
            }
            path == "/catalog" && catalog -> json(out, page(query["after"].orEmpty(), query["limit"]?.toIntOrNull() ?: 100))
            path.startsWith("/cinfo/") && catalog -> cinfo(out, path.removePrefix("/cinfo/"), query["crc"] == "1")
            path.startsWith("/cpreview/") && catalog -> {
                val key = path.removePrefix("/cpreview/")
                val jpeg = previews[key]
                if (jpeg == null) error(out, 404, "no_preview") else bytes(out, 200, jpeg, emptyMap())
            }
            path.startsWith("/cfile/") && catalog -> cfile(out, path.removePrefix("/cfile/"), range)
            else -> error(out, 404, "no_route")
        }
        out.flush()
    }

    private fun head() = maxOf(queueHead, queue.lastEntry()?.key ?: 0)

    /** The highest seq below which everything was acked. */
    private fun cumulativeAck() = queue.firstEntry()?.key?.minus(1) ?: head()

    private fun status() = JSONObject().apply {
        put("camera_id", "a6400test")
        put("queue_head", head())
        put("queue_len", queue.size)
        put("queue_ready", queue.size)
        put("ack", cumulativeAck())
        put("power_state", 2)
        put("ack_mode", "per_file")
        if (catalog) put("catalog", 1)
        dcimDir?.let { put("dcim_dir", it) }
        put("discovering", if (discovering) 1 else 0)
    }

    /** The camera's page: everything strictly after [after] (a key, or a bare folder). */
    private fun page(after: String, limit: Int): JSONObject {
        val keys = files.keys.toList()
        val rest = keys.filter {
            when {
                after.isEmpty() -> true
                after.contains('/') -> it > after
                else -> it.substringBefore('/') > after
            }
        }
        var slice = rest.take(minOf(limit, pageLimit))
        var next: String? = slice.lastOrNull()
        val cut = cutBefore
        val wasCut = cut != null && slice.any { it.startsWith("$cut/") }
        if (wasCut) {
            // The time limit ran out at this folder: the page ends with the
            // folder before it, or, empty, says that bare folder.
            cutBefore = null
            slice = slice.filter { it.substringBefore('/') < cut!! }
            next = slice.lastOrNull() ?: keys.map { it.substringBefore('/') }.last { it < cut!! }
        }
        val arr = JSONArray()
        for ((i, k) in slice.withIndex()) {
            arr.put(
                JSONObject().apply {
                    put("folder", k.substringBefore('/'))
                    put("name", k.substringAfter('/'))
                    put("ext", k.substringAfterLast('.'))
                    put("size", files.getValue(k).size)
                    // Camera clock time, no zone; one file without a date.
                    put("date", if (k.endsWith("00004.ARW")) JSONObject.NULL else "2026-11-02T12:01:%02d".format(i * 2))
                    put("protected", k in protectedKeys)
                }
            )
        }
        val done = !wasCut && rest.size == slice.size
        return JSONObject().apply {
            put("after", after.uppercase())
            put("limit", limit)
            put("files", arr)
            put("count", slice.size)
            put("next", next ?: after)
            put("done", done)
            put("seen", keys.size)
            put("ms", 3)
        }
    }

    private fun manifest(since: Int): JSONObject {
        val arr = JSONArray()
        val page = queue.tailMap(since, false).entries.take(manifestPage)
        for ((seq, key) in page) {
            val data = files.getValue(key)
            arr.put(
                JSONObject().apply {
                    put("seq_id", seq)
                    put("name", key.substringAfter('/'))
                    put("ext", key.substringAfterLast('.'))
                    put("size", data.size)
                    put("mtime", mtimeOf(key))
                    put("crc32", if (manifestCrc) crcOf(data) else JSONObject.NULL)
                    if (manifestFolders) put("folder", key.substringBefore('/'))
                }
            )
        }
        return JSONObject().put("since", since).put("head", head()).put("files", arr)
    }

    private fun queueFile(out: OutputStream, seq: Int, range: Long?, rangeEnd: Long? = null) {
        val key = queue[seq] ?: return error(out, 404, "unknown_seq")
        if (key in deleted) return error(out, 503, "open_failed")
        val data = files.getValue(key)
        if (fileDelayMs > 0L) Thread.sleep(fileDelayMs)
        val from = range ?: 0L
        val to = if (rangeEnd != null && rangeEnd < data.size - 1) rangeEnd + 1 else data.size.toLong()
        bytes(
            out,
            if (range != null) 206 else 200,
            data.copyOfRange(from.toInt(), to.toInt()),
            mapOf("X-File-Size" to data.size.toString(), "X-CRC32" to crcOf(data), "X-File-Name" to key.substringAfter('/'))
        )
    }

    private fun queuePreview(out: OutputStream, seq: Int) {
        val key = queue[seq] ?: return error(out, 404, "unknown_seq")
        if (!key.endsWith(".ARW")) return error(out, 404, "not_arw")
        if (key in deleted) return error(out, 503, "open_failed")
        bytes(out, 200, previews[key] ?: TINY_JPEG, emptyMap())
    }

    private fun crcOf(data: ByteArray) = "%08x".format(CRC32().apply { update(data) }.value)

    /** The file's date as Fsys_Stat gives it: the same in every camera session. */
    fun mtimeOf(key: String) = 1_700_000_000L + files.keys.indexOf(key)

    private fun cinfo(out: OutputStream, key: String, compute: Boolean) {
        val data = files[key] ?: return error(out, 404, "not_found")
        if (compute && cinfoChanged > 0) {
            cinfoChanged--
            return error(out, 409, "file_changed")
        }
        if (compute) crcKnown.add(key)
        json(
            out,
            JSONObject().apply {
                put("folder", key.substringBefore('/'))
                put("name", key.substringAfter('/'))
                put("ext", key.substringAfterLast('.'))
                put("size", data.size)
                put("crc32", if (key in crcKnown) crcOf(data) else JSONObject.NULL)
            }
        )
    }

    private fun cfile(out: OutputStream, key: String, range: Long?) {
        if (key.contains("..")) return error(out, 400, "bad_path")
        refuse[key]?.let { return error(out, it, "refused") }
        val data = files[key] ?: return error(out, 404, "not_found")
        val from = range ?: 0L
        val body = data.copyOfRange(from.toInt(), data.size)
        corruptAt.remove(key)?.let { at -> body[at - from.toInt()] = (body[at - from.toInt()] + 1).toByte() }
        val headers = mapOf(
            "X-File-Size" to data.size.toString(),
            "X-CRC32" to if (key in crcKnown) crcOf(data) else "pending",
            "X-File-Name" to key.substringAfter('/')
        )
        val drop = dropAfter.remove(key)
        if (drop != null) {
            // Announce the whole body, send part of it, and close: a lost link.
            writeHead(out, if (range != null) 206 else 200, body.size.toLong(), headers)
            out.write(body, 0, minOf(drop, body.size))
            return
        }
        bytes(out, if (range != null) 206 else 200, body, headers)
        // A stream that reached the end of the file: the camera keeps its CRC.
        if (keepCrc) crcKnown.add(key)
    }

    private fun json(out: OutputStream, j: JSONObject) =
        bytes(out, 200, j.toString().toByteArray(StandardCharsets.UTF_8), mapOf("Content-Type" to "application/json"))

    private fun error(out: OutputStream, code: Int, err: String) =
        bytes(out, code, "{\"error\":\"$err\"}".toByteArray(StandardCharsets.UTF_8), emptyMap())

    private fun bytes(out: OutputStream, code: Int, body: ByteArray, headers: Map<String, String>) {
        writeHead(out, code, body.size.toLong(), headers)
        out.write(body)
    }

    private fun writeHead(out: OutputStream, code: Int, length: Long, headers: Map<String, String>) {
        val sb = StringBuilder("HTTP/1.1 $code X\r\n")
        for ((k, v) in headers) sb.append(k).append(": ").append(v).append("\r\n")
        sb.append("Content-Length: ").append(length).append("\r\nConnection: close\r\n\r\n")
        out.write(sb.toString().toByteArray(StandardCharsets.US_ASCII))
    }

    fun client() = CameraHttpClient("127.0.0.1", port, requireBoundNetwork = false) { null }

    private companion object {
        val CARD_ROUTES = listOf("/catalog", "/cpreview/", "/cfile/", "/cinfo/")
        val TINY_JPEG = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xD9.toByte())
    }

    override fun close() {
        server.close()
        thread.join(1_000)
    }
}
