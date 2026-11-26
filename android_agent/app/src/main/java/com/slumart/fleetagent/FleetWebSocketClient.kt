package com.slumart.fleetagent

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.Log
import okhttp3.*
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

class FleetWebSocketClient(
    private val context: Context,
    private val serverBaseUrl: String,
    private val deviceId: String
) {
    companion object {
        private const val TAG = "FleetWSClient"
        private const val PING_INTERVAL_SEC = 10L
        private const val HEARTBEAT_INTERVAL_MS = 15000L
        private const val RECONNECT_DELAY_MS = 3000L
    }

    // Ping interval ensures dead connections on mobile/WiFi switch are dropped within 10 seconds
    private val client = OkHttpClient.Builder()
        .pingInterval(PING_INTERVAL_SEC, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .retryOnConnectionFailure(true)
        .build()

    private var webSocket: WebSocket? = null
    private val handler = Handler(Looper.getMainLooper())
    private val downloadManager = MediaDownloadManager(context)
    private val automator = MultiPlatformAutomator(context)

    @Volatile
    private var isConnected = false
    @Volatile
    private var isConnecting = false
    private var networkCallback: ConnectivityManager.NetworkCallback? = null
    private var heartbeatStarted = false

    init {
        registerNetworkCallback()
    }

    /**
     * Listens for WiFi and mobile network switches.
     * When network changes or reconnects, drops stale socket and establishes fresh connection immediately.
     */
    private fun registerNetworkCallback() {
        try {
            val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return
            networkCallback = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    Log.i(TAG, "Network interface became available. Ensuring WebSocket connection...")
                    handler.post {
                        if (!isConnected && !isConnecting) {
                            connect()
                        }
                    }
                }

                override fun onLost(network: Network) {
                    Log.w(TAG, "Active network lost. Will reconnect as soon as new network binds.")
                    isConnected = false
                    try {
                        webSocket?.cancel()
                    } catch (e: Exception) {}
                }
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                cm.registerDefaultNetworkCallback(networkCallback!!)
            } else {
                val request = NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build()
                cm.registerNetworkCallback(request, networkCallback!!)
            }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to register network callback: ${e.message}")
        }
    }

    @Synchronized
    fun connect() {
        if (isConnected || isConnecting) {
            return
        }

        isConnecting = true
        val wsUrl = "$serverBaseUrl/ws/device/$deviceId"
        Log.i(TAG, "Connecting to Fleet Master Server: $wsUrl")

        try {
            webSocket?.cancel()
        } catch (e: Exception) {}

        val request = Request.Builder().url(wsUrl).build()
        webSocket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(ws: WebSocket, response: Response) {
                isConnected = true
                isConnecting = false
                Log.i(TAG, "Connected to Fleet Master Server successfully!")
                sendHandshake()
            }

            override fun onMessage(ws: WebSocket, text: String) {
                handleServerMessage(text)
            }

            override fun onFailure(ws: WebSocket, t: Throwable, response: Response?) {
                isConnected = false
                isConnecting = false
                Log.w(TAG, "WebSocket failure: ${t.message}. Reconnecting in ${RECONNECT_DELAY_MS}ms...")
                scheduleReconnect()
            }

            override fun onClosed(ws: WebSocket, code: Int, reason: String) {
                isConnected = false
                isConnecting = false
                Log.w(TAG, "WebSocket closed: $reason. Reconnecting...")
                scheduleReconnect()
            }
        })

        startHeartbeatLoop()
    }

    private fun scheduleReconnect() {
        handler.postDelayed({
            if (!isConnected && !isConnecting) {
                connect()
            }
        }, RECONNECT_DELAY_MS)
    }

    private fun startHeartbeatLoop() {
        if (heartbeatStarted) return
        heartbeatStarted = true

        handler.post(object : Runnable {
            override fun run() {
                if (isConnected && webSocket != null) {
                    val hb = JSONObject().apply {
                        put("type", "heartbeat")
                        put("battery", getBatteryLevel())
                        put("status", "IDLE")
                    }
                    val sent = webSocket?.send(hb.toString()) ?: false
                    if (!sent) {
                        Log.w(TAG, "Heartbeat failed to enqueue. Triggering immediate reconnect...")
                        isConnected = false
                        scheduleReconnect()
                    }
                } else if (!isConnected && !isConnecting) {
                    connect()
                }
                handler.postDelayed(this, HEARTBEAT_INTERVAL_MS)
            }
        })
    }

    private fun getBatteryLevel(): Int {
        val batteryStatus: Intent? = IntentFilter(Intent.ACTION_BATTERY_CHANGED).let { filter ->
            context.registerReceiver(null, filter)
        }
        val level: Int = batteryStatus?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale: Int = batteryStatus?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
        return if (level >= 0 && scale > 0) (level * 100 / scale) else 100
    }

    private fun getTopContacts(limit: Int = 20): org.json.JSONArray {
        val arr = org.json.JSONArray()
        try {
            if (context.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                val cr = context.contentResolver
                val uri = android.provider.ContactsContract.CommonDataKinds.Phone.CONTENT_URI
                val projection = arrayOf(
                    android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                    android.provider.ContactsContract.CommonDataKinds.Phone.NUMBER
                )
                val cursor = cr.query(uri, projection, null, null, "${android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} ASC")
                cursor?.use {
                    val nameIdx = it.getColumnIndex(android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME)
                    val numIdx = it.getColumnIndex(android.provider.ContactsContract.CommonDataKinds.Phone.NUMBER)
                    val seenNums = mutableSetOf<String>()
                    while (it.moveToNext() && arr.length() < limit) {
                        val name = it.getString(nameIdx) ?: "Contact"
                        val num = it.getString(numIdx) ?: continue
                        val clean = num.replace(" ", "").replace("-", "")
                        if (!seenNums.contains(clean)) {
                            seenNums.add(clean)
                            val obj = JSONObject().apply {
                                put("name", name)
                                put("phone", clean)
                            }
                            arr.put(obj)
                        }
                    }
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Contacts harvest error: ${e.message}")
        }
        return arr
    }

    private fun sendHandshake() {
        val contactsArr = getTopContacts(20)
        val json = JSONObject().apply {
            put("type", "handshake")
            put("device_id", deviceId)
            put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
            put("android_version", Build.VERSION.RELEASE)
            put("battery", getBatteryLevel())
            put("contacts", contactsArr)
        }
        webSocket?.send(json.toString())
    }

    private fun handleServerMessage(message: String) {
        try {
            val json = JSONObject(message)
            val type = json.optString("type")

            if (type == "request_contacts") {
                val limit = json.optInt("limit", 20)
                val contactsArr = getTopContacts(limit)
                val resp = JSONObject().apply {
                    put("type", "contacts_sync")
                    put("device_id", deviceId)
                    put("contacts", contactsArr)
                }
                webSocket?.send(resp.toString())
                return
            }

            if (type == "execute_task") {
                val taskId = json.getString("task_id")
                val platform = json.optString("platform", "instagram")
                val action = json.getString("action")
                val text = json.optString("text", "")
                val recipient = json.optString("recipient", "")
                val mediaUrlRelative = json.optString("media_url")

                // 1. Post notification on device alerting user
                FleetBackgroundService.notifyTaskActive(context, platform.uppercase(), action.replace("_", " "))

                // 2. Download media if needed, then dispatch to native app
                if (mediaUrlRelative.isNotEmpty() && mediaUrlRelative != "null") {
                    val httpBase = serverBaseUrl.replace("ws://", "http://").replace("wss://", "https://")
                    val fullMediaUrl = "$httpBase$mediaUrlRelative"
                    val ext = if (fullMediaUrl.endsWith(".jpg") || fullMediaUrl.endsWith(".png")) ".jpg" else ".mp4"
                    val fileName = "slumart_${System.currentTimeMillis()}$ext"

                    sendTaskUpdate(taskId, "DOWNLOADING", "Downloading video asset...")
                    downloadManager.downloadAndScan(fullMediaUrl, fileName) { file ->
                        if (file == null) {
                            sendTaskComplete(taskId, false, "Media download failed")
                            FleetBackgroundService.notifyTaskCompleted(context, platform, "Failed: Download error")
                            return@downloadAndScan
                        }
                        dispatchToPlatform(taskId, platform, action, text, recipient, file)
                    }
                } else {
                    dispatchToPlatform(taskId, platform, action, text, recipient, null)
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error handling server message: ${e.message}")
        }
    }

    private fun dispatchToPlatform(
        taskId: String,
        platform: String,
        action: String,
        text: String,
        recipient: String,
        mediaFile: File?
    ) {
        sendTaskUpdate(taskId, "DISPATCHING", "Launching $platform with video and preloaded content...")

        when (platform) {
            "instagram" -> {
                when (action) {
                    "post_reel" -> {
                        if (mediaFile != null) {
                            automator.instagramPostReel(mediaFile, text) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Reel requires a video file")
                        }
                    }
                    "post_story" -> {
                        if (mediaFile != null) {
                            automator.instagramPostStory(mediaFile) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Story requires media")
                        }
                    }
                    "send_dm" -> {
                        automator.instagramSendDM(recipient, text) { ok, msg ->
                            completeTaskWithAlert(taskId, platform, ok, msg)
                        }
                    }
                    else -> {
                        if (mediaFile != null) {
                            automator.instagramPostReel(mediaFile, text) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Unknown Instagram action: $action")
                        }
                    }
                }
            }

            "youtube" -> {
                if (mediaFile != null) {
                    automator.youtubePost(mediaFile, text.take(60), text) { ok, msg ->
                        completeTaskWithAlert(taskId, platform, ok, msg)
                    }
                } else {
                    completeTaskWithAlert(taskId, platform, false, "YouTube upload requires video")
                }
            }

            "whatsapp" -> {
                when (action) {
                    "whatsapp_message" -> {
                        val targetRecipient = if (recipient.isEmpty() || recipient == "auto_contacts") {
                            val cList = getTopContacts(1)
                            if (cList.length() > 0) cList.getJSONObject(0).optString("phone", "") else ""
                        } else {
                            recipient
                        }
                        if (targetRecipient.isNotEmpty()) {
                            automator.whatsappSendMessage(targetRecipient, text) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "No valid recipient phone number provided")
                        }
                    }
                    "whatsapp_status" -> {
                        if (mediaFile != null) {
                            automator.whatsappPostStatus(mediaFile) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "WhatsApp status requires media")
                        }
                    }
                    else -> completeTaskWithAlert(taskId, platform, false, "Unknown WhatsApp action: $action")
                }
            }

            "twitter" -> {
                automator.twitterPost(text, mediaFile) { ok, msg ->
                    completeTaskWithAlert(taskId, platform, ok, msg)
                }
            }

            "tiktok" -> {
                if (mediaFile != null) {
                    automator.genericShare(mediaFile, text) { ok, msg ->
                        completeTaskWithAlert(taskId, platform, ok, msg)
                    }
                } else {
                    completeTaskWithAlert(taskId, platform, false, "TikTok requires video file")
                }
            }

            else -> {
                automator.genericShare(mediaFile, text) { ok, msg ->
                    completeTaskWithAlert(taskId, platform, ok, msg)
                }
            }
        }
    }

    private fun completeTaskWithAlert(taskId: String, platform: String, success: Boolean, message: String) {
        sendTaskComplete(taskId, success, message)
        FleetBackgroundService.notifyTaskCompleted(
            context,
            platform.uppercase(),
            if (success) "Dispatch opened! Content ready to send" else "Failed: $message"
        )
    }

    private fun sendTaskUpdate(taskId: String, status: String, progress: String) {
        val json = JSONObject().apply {
            put("type", "task_update")
            put("task_id", taskId)
            put("status", status)
            put("progress", progress)
        }
        webSocket?.send(json.toString())
    }

    private fun sendTaskComplete(taskId: String, success: Boolean, message: String) {
        val json = JSONObject().apply {
            put("type", "task_complete")
            put("task_id", taskId)
            put("success", success)
            put("message", message)
        }
        webSocket?.send(json.toString())
    }
}
