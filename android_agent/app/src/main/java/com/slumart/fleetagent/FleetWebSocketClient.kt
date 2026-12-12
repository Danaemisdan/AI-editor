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
    val serverBaseUrl: String,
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
    fun disconnect() {
        try {
            webSocket?.close(1000, "Service restart / URL change")
            webSocket?.cancel()
        } catch (e: Exception) {}
        webSocket = null
        isConnected = false
        isConnecting = false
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
                        put("accessibility_active", FleetAccessibilityService.isServiceRunning)
                        put("has_whatsapp", WhatsAppHelper.getInstalledWhatsAppPackage(context) != null)
                        put("has_instagram", isInstagramInstalled())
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

    private fun isInstagramInstalled(): Boolean {
        return try {
            context.packageManager.getPackageInfo("com.instagram.android", 0)
            true
        } catch (e: Exception) {
            try {
                context.packageManager.getLaunchIntentForPackage("com.instagram.android") != null
            } catch (e2: Exception) {
                false
            }
        }
    }

    private fun sendHandshake() {
        val contactsArr = getTopContacts(20)
        val waPkg = WhatsAppHelper.getInstalledWhatsAppPackage(context)
        val json = JSONObject().apply {
            put("type", "handshake")
            put("device_id", deviceId)
            put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
            put("android_version", Build.VERSION.RELEASE)
            put("battery", getBatteryLevel())
            put("accessibility_active", FleetAccessibilityService.isServiceRunning)
            put("has_whatsapp", waPkg != null)
            put("whatsapp_pkg", waPkg ?: "none")
            put("has_instagram", isInstagramInstalled())
            put("contacts", contactsArr)
        }
        webSocket?.send(json.toString())
    }

    private fun isPhoneLocked(): Boolean {
        return try {
            val km = context.getSystemService(Context.KEYGUARD_SERVICE) as? android.app.KeyguardManager
            val pm = context.getSystemService(Context.POWER_SERVICE) as? android.os.PowerManager
            val isScreenInteractive = pm?.isInteractive ?: true
            val isKeyguardLocked = km?.isKeyguardLocked ?: false
            !isScreenInteractive || isKeyguardLocked
        } catch (e: Exception) {
            false
        }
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

            if (type == "volunteer_video_ready") {
                val msg = json.optString("message", "Your raw video has been transformed into a viral Slum Art Short and queued for dispatch!")
                FleetBackgroundService.instance?.showAlertNotification(
                    "SlumArt Influencer Studio",
                    msg
                )
                return
            }

            if (type == "execute_task") {
                val taskId = json.getString("task_id")
                val platform = json.optString("platform", "instagram")
                val action = json.getString("action")

                val phoneLocked = isPhoneLocked()
                val inForeground = MainActivity.isActivityInForeground
                Log.i(TAG, "Task $taskId received for $platform ($action). Phone locked: $phoneLocked, In foreground: $inForeground")

                if (!phoneLocked && inForeground) {
                    // Phone is unlocked and user is in the app: execute immediately
                    sendTaskUpdate(taskId, "EXECUTING", "Phone unlocked and app active. Executing automation immediately...")
                    executeTask(json)
                } else {
                    // Phone is locked or user is on another app: queue task, post notification, and pre-cache media
                    val queueSize = FleetBackgroundService.enqueueTask(context, json)
                    val statusMsg = if (phoneLocked) {
                        "Phone screen off/locked. Queued (#$queueSize) with notification awaiting user tap."
                    } else {
                        "User on another app. Queued (#$queueSize) with notification awaiting user tap."
                    }
                    sendTaskUpdate(taskId, "QUEUED", statusMsg)
                    FleetBackgroundService.notifyTaskQueued(context, platform.uppercase(), action.replace("_", " "), json)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.refreshQueuedAutomationsUI()
                    }
                    val mediaUrlRel = json.optString("media_url")
                    if (mediaUrlRel.isNotEmpty() && mediaUrlRel != "null") {
                        val httpBase = serverBaseUrl.replace("ws://", "http://").replace("wss://", "https://")
                        val fullUrl = "$httpBase$mediaUrlRel"
                        val ext = if (fullUrl.endsWith(".jpg") || fullUrl.endsWith(".png")) ".jpg" else ".mp4"
                        val cacheName = "precache_${taskId.take(12)}$ext"
                        downloadManager.downloadAndScan(fullUrl, cacheName) { cachedFile ->
                            if (cachedFile != null && cachedFile.exists()) {
                                FleetBackgroundService.attachCachedMediaToTask(context, taskId, cachedFile.absolutePath)
                                Log.i(TAG, "Pre-cached media for queued task $taskId -> ${cachedFile.absolutePath}")
                            }
                        }
                    }
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error handling server message: ${e.message}")
        }
    }

    /**
     * Executes the task immediately on device (uses pre-cached media if available, downloads otherwise).
     */
    fun executeTask(json: JSONObject) {
        try {
            val taskId = json.getString("task_id")
            val platform = json.optString("platform", "instagram")
            val action = json.getString("action")
            val text = json.optString("text", "")
            val recipient = json.optString("recipient", "")
            val mediaUrlRelative = json.optString("media_url")
            val cachedPath = json.optString("cached_media_path", "")

            FleetBackgroundService.clearActiveNotification(context)
            FleetBackgroundService.notifyTaskActive(context, platform.uppercase(), action.replace("_", " "))

            if (cachedPath.isNotEmpty()) {
                val cachedFile = File(cachedPath)
                if (cachedFile.exists() && cachedFile.length() > 0L) {
                    Log.i(TAG, "Using pre-cached media for task $taskId (${cachedFile.length()} bytes)")
                    sendTaskUpdate(taskId, "EXECUTING", "Using pre-cached video asset...")
                    dispatchToPlatform(taskId, platform, action, text, recipient, cachedFile, json)
                    return
                }
            }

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
                    dispatchToPlatform(taskId, platform, action, text, recipient, file, json)
                }
            } else {
                dispatchToPlatform(taskId, platform, action, text, recipient, null, json)
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error executing task: ${e.message}")
        }
    }

    private fun dispatchToPlatform(
        taskId: String,
        platform: String,
        action: String,
        text: String,
        recipient: String,
        mediaFile: File?,
        taskJson: JSONObject
    ) {
        // Pre-check platform availability before launching
        if (platform.equals("instagram", ignoreCase = true) && !automator.isInstagramInstalled()) {
            val err = "Instagram is not installed on this device. Install from Google Play to send this queued post."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "Instagram", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "Instagram is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "Instagram", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        if (platform.equals("whatsapp", ignoreCase = true) && WhatsAppHelper.getInstalledWhatsAppPackage(context) == null) {
            val err = "WhatsApp is not installed on this device. Install WhatsApp to send this queued message."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "WhatsApp", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "WhatsApp is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "WhatsApp", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        if (platform.equals("youtube", ignoreCase = true) && !automator.isYouTubeInstalled()) {
            val err = "YouTube is not installed on this device. Install YouTube from Google Play to upload queued Short."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "YouTube", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "YouTube is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "YouTube", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        if ((platform.equals("twitter", ignoreCase = true) || platform.equals("x", ignoreCase = true)) && !automator.isTwitterInstalled()) {
            val err = "X / Twitter is not installed on this device. Install from Google Play to send this queued post."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "Twitter", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "X / Twitter is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "Twitter", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        if (platform.equals("tiktok", ignoreCase = true) && !automator.isTikTokInstalled()) {
            val err = "TikTok is not installed on this device. Install from Google Play to publish queued video."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "TikTok", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "TikTok is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "TikTok", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        if (platform.equals("linkedin", ignoreCase = true) && !automator.isLinkedInInstalled()) {
            val err = "LinkedIn is not installed on this device. Install from Google Play to publish queued post."
            FleetBackgroundService.setPendingPrerequisite(context, taskJson, "LinkedIn", "NOT_INSTALLED", err)
            sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "LinkedIn is not installed. Volunteer prompted with 1-click install popup.")
            FleetBackgroundService.notifyPrerequisiteRequired(context, "LinkedIn", "NOT_INSTALLED", err)
            MainActivity.instance?.runOnUiThread {
                MainActivity.instance?.promptPrerequisiteIfPending()
            }
            return
        }

        sendTaskUpdate(taskId, "DISPATCHING", "Launching $platform with video and preloaded content...")

        when (platform) {
            "instagram" -> {
                when (action) {
                    "post_reel" -> {
                        if (mediaFile != null) {
                            automator.instagramPostReel(mediaFile, text) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Reel requires a video file", taskJson)
                        }
                    }
                    "post_story" -> {
                        if (mediaFile != null) {
                            automator.instagramPostStory(mediaFile) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Story requires media", taskJson)
                        }
                    }
                    "send_dm" -> {
                        automator.instagramSendDM(recipient, text) { ok, msg ->
                            completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                        }
                    }
                    else -> {
                        if (mediaFile != null) {
                            automator.instagramPostReel(mediaFile, text) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "Unknown Instagram action: $action", taskJson)
                        }
                    }
                }
            }

            "youtube" -> {
                if (mediaFile != null) {
                    automator.youtubePost(mediaFile, text.take(60), text) { ok, msg ->
                        completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                    }
                } else {
                    completeTaskWithAlert(taskId, platform, false, "YouTube upload requires video", taskJson)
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
                        val targetName = taskJson.optString("recipient_name", taskJson.optString("name", ""))
                        val targetUsername = taskJson.optString("recipient_username", taskJson.optString("username", ""))
                        if (targetRecipient.isNotEmpty()) {
                            automator.whatsappSendMessage(
                                phone = targetRecipient,
                                message = text,
                                mediaFile = mediaFile,
                                providedName = targetName,
                                username = targetUsername,
                                onProgress = { progressMsg ->
                                    sendTaskUpdate(taskId, "PROGRESS", progressMsg)
                                },
                                onDone = { ok, msg ->
                                    completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                                }
                            )
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "No valid recipient phone number provided", taskJson)
                        }
                    }
                    "whatsapp_sequence" -> {
                        val contactsArr = taskJson.optJSONArray("contacts")
                        val contactList = mutableListOf<Pair<String, String>>()
                        if (contactsArr != null && contactsArr.length() > 0) {
                            for (i in 0 until contactsArr.length()) {
                                val cObj = contactsArr.getJSONObject(i)
                                val name = cObj.optString("name", "Friend")
                                val phone = cObj.optString("phone", "")
                                if (phone.isNotEmpty()) {
                                    contactList.add(Pair(name, phone))
                                }
                            }
                        }

                        val seqCount = taskJson.optInt("sequence_count", 5)
                        val delaySec = taskJson.optInt("delay_sec", 8)

                        // If no contacts array sent from server, harvest locally
                        if (contactList.isEmpty()) {
                            val localArr = getTopContacts(seqCount)
                            for (i in 0 until localArr.length()) {
                                val cObj = localArr.getJSONObject(i)
                                val name = cObj.optString("name", "Friend")
                                val phone = cObj.optString("phone", "")
                                if (phone.isNotEmpty()) {
                                    contactList.add(Pair(name, phone))
                                }
                            }
                        }

                        if (contactList.isEmpty()) {
                            completeTaskWithAlert(taskId, platform, false, "No contacts found for sequence", taskJson)
                            return
                        }

                        sendTaskUpdate(taskId, "IN_PROGRESS", "Starting sequence: ${contactList.size} contacts, ${delaySec}s delay...")

                        automator.whatsappSendSequence(
                            contacts = contactList,
                            messageTemplate = text,
                            mediaFile = mediaFile,
                            delaySec = delaySec,
                            onProgress = { current, total, name ->
                                sendTaskUpdate(taskId, "PROGRESS", "Sent $current/$total to $name")
                            },
                            onDone = { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                            }
                        )
                    }
                    "whatsapp_status" -> {
                        if (mediaFile != null) {
                            automator.whatsappPostStatus(mediaFile) { ok, msg ->
                                completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                            }
                        } else {
                            completeTaskWithAlert(taskId, platform, false, "WhatsApp status requires media", taskJson)
                        }
                    }
                    else -> completeTaskWithAlert(taskId, platform, false, "Unknown WhatsApp action: $action", taskJson)
                }
            }

            "twitter" -> {
                automator.twitterPost(text, mediaFile) { ok, msg ->
                    completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                }
            }

            "tiktok" -> {
                if (mediaFile != null) {
                    automator.tiktokPost(mediaFile, text) { ok, msg ->
                        completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                    }
                } else {
                    completeTaskWithAlert(taskId, platform, false, "TikTok requires video file", taskJson)
                }
            }

            "linkedin" -> {
                automator.linkedinPost(text, mediaFile) { ok, msg ->
                    completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                }
            }

            else -> {
                automator.genericShare(mediaFile, text) { ok, msg ->
                    completeTaskWithAlert(taskId, platform, ok, msg, taskJson)
                }
            }
        }
    }

    private fun completeTaskWithAlert(
        taskId: String,
        platform: String,
        success: Boolean,
        message: String,
        taskJson: JSONObject? = null
    ) {
        if (!success && taskJson != null) {
            val cleanPlatform = platform.replaceFirstChar { it.uppercase() }
            when {
                message.contains("NOT_INSTALLED", ignoreCase = true) -> {
                    val err = "$cleanPlatform is not installed on this device. Install from Google Play to complete this queued dispatch."
                    FleetBackgroundService.setPendingPrerequisite(context, taskJson, cleanPlatform, "NOT_INSTALLED", err)
                    sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "$cleanPlatform is not installed. Volunteer prompted with 1-click install popup.")
                    FleetBackgroundService.notifyPrerequisiteRequired(context, cleanPlatform, "NOT_INSTALLED", err)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.promptPrerequisiteIfPending()
                    }
                    return
                }
                message.contains("LOGIN_REQUIRED", ignoreCase = true) || message.contains("NOT_LOGGED_IN", ignoreCase = true) -> {
                    val err = "$cleanPlatform is on the login/sign-in screen. Please log into an active account to complete this queued dispatch."
                    FleetBackgroundService.setPendingPrerequisite(context, taskJson, cleanPlatform, "LOGIN_REQUIRED", err)
                    sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "$cleanPlatform login required. Volunteer prompted to log in.")
                    FleetBackgroundService.notifyPrerequisiteRequired(context, cleanPlatform, "LOGIN_REQUIRED", err)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.promptPrerequisiteIfPending()
                    }
                    return
                }
                message.contains("APP_LOCKED", ignoreCase = true) || message.contains("WHATSAPP_APP_LOCKED", ignoreCase = true) -> {
                    val err = "$cleanPlatform app lock or biometric security is active. Please unlock $cleanPlatform to complete this queued dispatch."
                    FleetBackgroundService.setPendingPrerequisite(context, taskJson, cleanPlatform, "APP_LOCKED", err)
                    sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "$cleanPlatform is locked. Volunteer prompted to unlock.")
                    FleetBackgroundService.notifyPrerequisiteRequired(context, cleanPlatform, "APP_LOCKED", err)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.promptPrerequisiteIfPending()
                    }
                    return
                }
                message.contains("APP_UPDATE_REQUIRED", ignoreCase = true) || message.contains("UPDATE_REQUIRED", ignoreCase = true) -> {
                    val err = "$cleanPlatform requires an update or is currently updating from Google Play. Please finish the update to complete this queued post."
                    FleetBackgroundService.setPendingPrerequisite(context, taskJson, cleanPlatform, "UPDATE_REQUIRED", err)
                    sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "$cleanPlatform is updating or requires update. Volunteer prompted with 1-click update popup.")
                    FleetBackgroundService.notifyPrerequisiteRequired(context, cleanPlatform, "UPDATE_REQUIRED", err)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.promptPrerequisiteIfPending()
                    }
                    return
                }
                message.contains("AUTO_TOUCH_OFF", ignoreCase = true) -> {
                    val err = "Auto-Touch accessibility is OFF. Tap here to turn ON SlumArt Fleet Agent in Accessibility Settings."
                    FleetBackgroundService.setPendingPrerequisite(context, taskJson, cleanPlatform, "A11Y_OFF", err)
                    sendTaskUpdate(taskId, "WAITING_PREREQUISITE", "Auto-Touch is OFF. Volunteer prompted to enable Accessibility.")
                    FleetBackgroundService.notifyPrerequisiteRequired(context, cleanPlatform, "A11Y_OFF", err)
                    MainActivity.instance?.runOnUiThread {
                        MainActivity.instance?.promptPrerequisiteIfPending()
                    }
                    return
                }
            }
        }

        sendTaskComplete(taskId, success, message)
        FleetBackgroundService.notifyTaskCompleted(
            context,
            platform.uppercase(),
            if (success) "Dispatch opened! Content ready to send" else "Failed: $message"
        )
        MainActivity.instance?.runOnUiThread {
            MainActivity.instance?.refreshQueuedAutomationsUI()
        }
        if (FleetBackgroundService.autoContinueQueue && FleetBackgroundService.getQueuedTaskCount(context) > 0) {
            android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
                FleetBackgroundService.instance?.executeNextFromQueue()
            }, 2500)
        } else {
            FleetBackgroundService.autoContinueQueue = false
        }
    }

    fun sendTaskUpdate(taskId: String, status: String, progress: String) {
        val json = JSONObject().apply {
            put("type", "task_update")
            put("task_id", taskId)
            put("device_id", deviceId)
            put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
            put("status", status)
            put("progress", progress)
            put("timestamp", System.currentTimeMillis())
        }
        webSocket?.send(json.toString())
    }

    fun sendTaskComplete(taskId: String, success: Boolean, message: String) {
        val json = JSONObject().apply {
            put("type", "task_complete")
            put("task_id", taskId)
            put("device_id", deviceId)
            put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
            put("success", success)
            put("message", message)
            put("timestamp", System.currentTimeMillis())
        }
        webSocket?.send(json.toString())
    }
}
