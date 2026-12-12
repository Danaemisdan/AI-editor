package com.slumart.fleetagent

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.Vibrator
import android.os.VibrationEffect
import android.provider.Settings
import android.util.Log
import androidx.core.app.NotificationCompat

class FleetBackgroundService : Service() {

    companion object {
        private const val TAG = "FleetBgService"
        const val CHANNEL_PERSISTENT = "fleet_agent_channel"
        const val CHANNEL_ALERT = "fleet_task_alert_channel"
        const val NOTIFICATION_ID_PERSISTENT = 1001
        const val NOTIFICATION_ID_ALERT = 2002

        var instance: FleetBackgroundService? = null
            private set

        data class PrerequisiteInfo(
            val task: org.json.JSONObject,
            val platform: String,
            val errorType: String, // "NOT_INSTALLED", "LOGIN_REQUIRED", "APP_LOCKED", "UPDATE_REQUIRED"
            val errorMsg: String,
            var actionTaken: Boolean = false,
            val timestamp: Long = System.currentTimeMillis()
        )

        @Volatile
        private var activePrerequisite: PrerequisiteInfo? = null

        fun setPendingPrerequisite(
            context: Context,
            task: org.json.JSONObject,
            platform: String,
            errorType: String,
            errorMsg: String
        ) {
            val info = PrerequisiteInfo(task, platform, errorType, errorMsg, actionTaken = false)
            activePrerequisite = info
            try {
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                prefs.edit()
                    .putString("prereq_task_json", task.toString())
                    .putString("prereq_platform", platform)
                    .putString("prereq_type", errorType)
                    .putString("prereq_msg", errorMsg)
                    .putBoolean("prereq_action_taken", false)
                    .apply()
            } catch (e: Exception) {}
        }

        fun markPrerequisiteActionTaken(context: Context) {
            activePrerequisite?.actionTaken = true
            try {
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                prefs.edit().putBoolean("prereq_action_taken", true).apply()
            } catch (e: Exception) {}
        }

        fun getPendingPrerequisite(context: Context): PrerequisiteInfo? {
            if (activePrerequisite != null) return activePrerequisite
            try {
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                val taskStr = prefs.getString("prereq_task_json", null)
                val platform = prefs.getString("prereq_platform", null)
                val errorType = prefs.getString("prereq_type", null)
                val errorMsg = prefs.getString("prereq_msg", null)
                val actionTaken = prefs.getBoolean("prereq_action_taken", false)
                if (taskStr != null && platform != null && errorType != null && errorMsg != null) {
                    val info = PrerequisiteInfo(org.json.JSONObject(taskStr), platform, errorType, errorMsg, actionTaken)
                    activePrerequisite = info
                    return info
                }
            } catch (e: Exception) {}
            return null
        }

        fun clearPendingPrerequisite(context: Context) {
            activePrerequisite = null
            try {
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                prefs.edit()
                    .remove("prereq_task_json")
                    .remove("prereq_platform")
                    .remove("prereq_type")
                    .remove("prereq_msg")
                    .remove("prereq_action_taken")
                    .apply()
            } catch (e: Exception) {}
        }

        /**
         * Notifies volunteer that an app install or login is required for a queued task.
         */
        fun notifyPrerequisiteRequired(
            context: Context,
            platform: String,
            errorType: String,
            errorMsg: String
        ) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return

            try {
                val vib = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    vib?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 250, 150, 250), -1))
                } else {
                    vib?.vibrate(longArrayOf(0, 250, 150, 250), -1)
                }
            } catch (e: Exception) {}

            val intent = Intent(context, MainActivity::class.java).apply {
                action = "ACTION_SHOW_PREREQUISITE"
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val pendingIntent = PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            )

            val actionLabel = when (errorType) {
                "NOT_INSTALLED" -> "Install $platform Now"
                "UPDATE_REQUIRED" -> "Update $platform on Play Store"
                "APP_LOCKED" -> "Unlock $platform"
                "A11Y_OFF" -> "Turn ON Auto-Touch"
                else -> "Open $platform"
            }

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_sys_warning)
                .setContentTitle("Action Required: $platform Task Queued")
                .setContentText(errorMsg)
                .setStyle(NotificationCompat.BigTextStyle().bigText("$errorMsg Tap here to take action and resume your queued dispatch."))
                .setPriority(NotificationCompat.PRIORITY_MAX)
                .setDefaults(Notification.DEFAULT_ALL)
                .setContentIntent(pendingIntent)
                .addAction(android.R.drawable.ic_dialog_alert, actionLabel, pendingIntent)
                .setAutoCancel(true)
                .build()

            nm.notify(NOTIFICATION_ID_ALERT, notification)
        }

        @Volatile
        var autoContinueQueue: Boolean = false

        private val queueLock = Any()
        private const val KEY_QUEUED_LIST = "queued_tasks_json_array"

        private fun loadQueueLocked(context: Context): MutableList<org.json.JSONObject> {
            val out = mutableListOf<org.json.JSONObject>()
            try {
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                val rawArr = prefs.getString(KEY_QUEUED_LIST, null)
                if (!rawArr.isNullOrEmpty()) {
                    val arr = org.json.JSONArray(rawArr)
                    for (i in 0 until arr.length()) {
                        out.add(arr.getJSONObject(i))
                    }
                }
                // Migrate legacy single task key if present
                val legacy = prefs.getString("queued_task_json", null)
                if (!legacy.isNullOrEmpty()) {
                    val obj = org.json.JSONObject(legacy)
                    val id = obj.optString("task_id")
                    if (id.isEmpty() || out.none { it.optString("task_id") == id }) {
                        out.add(obj)
                    }
                    prefs.edit().remove("queued_task_json").apply()
                    saveQueueLocked(context, out)
                }
            } catch (e: Exception) {
                Log.w(TAG, "Error loading task queue: ${e.message}")
            }
            return out
        }

        private fun saveQueueLocked(context: Context, list: List<org.json.JSONObject>) {
            try {
                val arr = org.json.JSONArray()
                for (item in list) arr.put(item)
                val prefs = context.getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
                prefs.edit().putString(KEY_QUEUED_LIST, arr.toString()).apply()
            } catch (e: Exception) {
                Log.w(TAG, "Error saving task queue: ${e.message}")
            }
        }

        fun enqueueTask(context: Context, task: org.json.JSONObject): Int {
            synchronized(queueLock) {
                val list = loadQueueLocked(context)
                val taskId = task.optString("task_id")
                if (taskId.isEmpty() || list.none { it.optString("task_id") == taskId }) {
                    list.add(task)
                    saveQueueLocked(context, list)
                }
                return list.size
            }
        }

        fun peekQueuedTasks(context: Context): List<org.json.JSONObject> {
            synchronized(queueLock) {
                return loadQueueLocked(context)
            }
        }

        fun getQueuedTaskCount(context: Context): Int {
            synchronized(queueLock) {
                return loadQueueLocked(context).size
            }
        }

        fun popQueuedTask(context: Context, taskId: String? = null): org.json.JSONObject? {
            synchronized(queueLock) {
                val list = loadQueueLocked(context)
                if (list.isEmpty()) return null
                val targetIdx = if (!taskId.isNullOrEmpty()) {
                    list.indexOfFirst { it.optString("task_id") == taskId }
                } else {
                    0
                }
                if (targetIdx < 0) return null
                val removed = list.removeAt(targetIdx)
                saveQueueLocked(context, list)
                return removed
            }
        }

        fun attachCachedMediaToTask(context: Context, taskId: String, cachedPath: String) {
            synchronized(queueLock) {
                val list = loadQueueLocked(context)
                var changed = false
                for (item in list) {
                    if (item.optString("task_id") == taskId) {
                        item.put("cached_media_path", cachedPath)
                        changed = true
                    }
                }
                if (changed) {
                    saveQueueLocked(context, list)
                }
            }
        }

        fun clearAllQueuedTasks(context: Context) {
            synchronized(queueLock) {
                saveQueueLocked(context, emptyList())
                autoContinueQueue = false
            }
            clearActiveNotification(context)
        }

        fun setQueuedTask(context: Context, task: org.json.JSONObject) {
            enqueueTask(context, task)
        }

        fun getAndClearQueuedTask(context: Context): org.json.JSONObject? {
            return popQueuedTask(context, null)
        }

        fun hasQueuedTask(context: Context): Boolean {
            return getQueuedTaskCount(context) > 0
        }

        fun clearActiveNotification(context: Context) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            nm?.cancel(NOTIFICATION_ID_ALERT)
        }

        /**
         * Posts a high-priority Heads-Up Notification when phone is in the background or locked.
         * Tapping the notification opens MainActivity and starts the queued automations.
         */
        fun notifyTaskQueued(context: Context, platform: String, actionName: String, taskJson: org.json.JSONObject) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            val count = getQueuedTaskCount(context).coerceAtLeast(1)

            // Wake screen briefly so user sees the notification
            try {
                val pm = context.getSystemService(Context.POWER_SERVICE) as? PowerManager
                @Suppress("DEPRECATION")
                val screenWake = pm?.newWakeLock(
                    PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP or PowerManager.ON_AFTER_RELEASE,
                    "SlumArtFleet:ScreenWakeTaskQueued"
                )
                screenWake?.acquire(6000L)
            } catch (e: Exception) {}

            // Vibrate phone cleanly
            try {
                val vib = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    vib?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 200, 100, 300), -1))
                } else {
                    @Suppress("DEPRECATION")
                    vib?.vibrate(longArrayOf(0, 200, 100, 300), -1)
                }
            } catch (e: Exception) {}

            val intent = Intent(context, MainActivity::class.java).apply {
                action = "ACTION_EXECUTE_QUEUED_TASK"
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val pendingIntent = PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            )

            val title = if (count == 1) "SlumArt: $platform Automation Queued" else "SlumArt: $count Automations Queued"
            val alertText = if (count == 1) {
                "Tap to run $platform automation and leave phone to work."
            } else {
                "$platform + ${count - 1} more queued. Tap to start hands-free execution."
            }

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_notify_chat)
                .setContentTitle(title)
                .setContentText(alertText)
                .setStyle(NotificationCompat.BigTextStyle().bigText(alertText))
                .setPriority(NotificationCompat.PRIORITY_MAX)
                .setDefaults(Notification.DEFAULT_ALL)
                .setContentIntent(pendingIntent)
                .addAction(android.R.drawable.ic_media_play, "Run Automation", pendingIntent)
                .setAutoCancel(true)
                .build()

            nm.notify(NOTIFICATION_ID_ALERT, notification)
        }

        /**
         * Fires a high-priority heads-up notification and vibrates the phone
         * so the owner knows an automated dispatch is active.
         */
        fun notifyTaskActive(context: Context, platform: String, actionName: String) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return

            // Vibrate phone briefly
            try {
                val vib = context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    vib?.vibrate(VibrationEffect.createOneShot(250, VibrationEffect.DEFAULT_AMPLITUDE))
                } else {
                    vib?.vibrate(250)
                }
            } catch (e: Exception) {}

            val intent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val pendingIntent = PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            )

            val alertText = when {
                actionName.contains("dm", ignoreCase = true) -> "Opening chat with preloaded message."
                actionName.contains("reel", ignoreCase = true) || actionName.contains("short", ignoreCase = true) -> "Publishing video on $platform autonomously."
                else -> "Dispatching $actionName on $platform."
            }

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_notify_chat)
                .setContentTitle("SlumArt: $platform Dispatch Active")
                .setContentText(alertText)
                .setStyle(NotificationCompat.BigTextStyle().bigText("$alertText Tap to open SlumArt."))
                .setContentIntent(pendingIntent)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setDefaults(Notification.DEFAULT_ALL)
                .setAutoCancel(true)
                .build()

            nm.notify(NOTIFICATION_ID_ALERT, notification)
        }

        /**
         * Clears active warning and notifies task completion.
         */
        fun notifyTaskCompleted(context: Context, platform: String, message: String) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return

            val intent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val pendingIntent = PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            )

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_sys_upload_done)
                .setContentTitle("SlumArt: $platform Dispatch Complete")
                .setContentText(message)
                .setStyle(NotificationCompat.BigTextStyle().bigText("$platform: $message. Tap to open SlumArt."))
                .setContentIntent(pendingIntent)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                .setAutoCancel(true)
                .build()

            nm.notify(NOTIFICATION_ID_ALERT, notification)
        }
    }

    private var wsClient: FleetWebSocketClient? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        createNotificationChannels()
        val notification = buildForegroundNotification("Connected to Central Fleet Master (Listening)")
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIFICATION_ID_PERSISTENT, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            } else {
                startForeground(NOTIFICATION_ID_PERSISTENT, notification)
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error starting foreground service with type: ${e.message}")
            try {
                startForeground(NOTIFICATION_ID_PERSISTENT, notification)
            } catch (e2: Exception) {
                Log.e(TAG, "Fallback startForeground failed: ${e2.message}")
            }
        }

        // Acquire partial WakeLock to keep network and CPU active across screen lock / WiFi roaming
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as? PowerManager
            wakeLock = pm?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SlumArtFleet:PersistentConnection")?.apply {
                setReferenceCounted(false)
                acquire(24 * 60 * 60 * 1000L) // 24 hours max per acquire
            }
            Log.i(TAG, "Acquired partial WakeLock for 24/7 background persistence.")
        } catch (e: Exception) {
            Log.w(TAG, "Could not acquire WakeLock: ${e.message}")
        }
    }

    fun executeQueuedTask(task: org.json.JSONObject) {
        if (wsClient != null) {
            wsClient?.executeTask(task)
        } else {
            val prefs = getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
            val defaultUrl = MainActivity.DEFAULT_SERVER_URL
            val serverUrl = prefs.getString(MainActivity.KEY_SERVER_URL, defaultUrl) ?: defaultUrl
            val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"
            wsClient = FleetWebSocketClient(this, serverUrl, androidId)
            wsClient?.connect()
            android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
                wsClient?.executeTask(task)
            }, 800)
        }
    }

    fun executeNextFromQueue(): Boolean {
        val next = popQueuedTask(this, null) ?: run {
            autoContinueQueue = false
            return false
        }
        MainActivity.instance?.runOnUiThread {
            MainActivity.instance?.refreshQueuedAutomationsUI()
        }
        executeQueuedTask(next)
        return true
    }

    fun showAlertNotification(title: String, message: String) {
        try {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            val intent = Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val pendingIntent = PendingIntent.getActivity(
                this,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            )

            val notification = NotificationCompat.Builder(this, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_notify_chat)
                .setContentTitle(title)
                .setContentText(message)
                .setStyle(NotificationCompat.BigTextStyle().bigText(message))
                .setContentIntent(pendingIntent)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .build()
            nm.notify(NOTIFICATION_ID_ALERT, notification)
        } catch (e: Exception) {
            Log.w(TAG, "Error showing alert notification: ${e.message}")
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val prefs = getSharedPreferences(MainActivity.PREFS_NAME, Context.MODE_PRIVATE)
        val defaultUrl = MainActivity.DEFAULT_SERVER_URL
        val serverUrl = intent?.getStringExtra("SERVER_URL")
            ?: prefs.getString(MainActivity.KEY_SERVER_URL, defaultUrl)
            ?: defaultUrl
        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"

        if (wsClient == null || wsClient?.serverBaseUrl != serverUrl) {
            try {
                wsClient?.disconnect()
            } catch (e: Exception) {}
            wsClient = FleetWebSocketClient(this, serverUrl, androidId)
            wsClient?.connect()
        }

        return START_STICKY
    }

    override fun onDestroy() {
        super.onDestroy()
        instance = null
        try {
            if (wakeLock?.isHeld == true) {
                wakeLock?.release()
                Log.i(TAG, "Released WakeLock.")
            }
        } catch (e: Exception) {}
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun buildForegroundNotification(status: String): Notification {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        )

        return NotificationCompat.Builder(this, CHANNEL_PERSISTENT)
            .setContentTitle("SlumArt Fleet Agent Running")
            .setContentText(status)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentIntent(pendingIntent)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java) ?: return

            // 1. Silent persistent background service channel
            val chPersistent = NotificationChannel(
                CHANNEL_PERSISTENT,
                "SlumArt Background Service",
                NotificationManager.IMPORTANCE_LOW
            )
            nm.createNotificationChannel(chPersistent)

            // 2. High-priority Heads-Up Alert Channel for active tasks
            val chAlert = NotificationChannel(
                CHANNEL_ALERT,
                "SlumArt Remote Control Alerts",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "Notifies when remote PC sends an automated dispatch"
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 200, 100, 200)
            }
            nm.createNotificationChannel(chAlert)
        }
    }
}
