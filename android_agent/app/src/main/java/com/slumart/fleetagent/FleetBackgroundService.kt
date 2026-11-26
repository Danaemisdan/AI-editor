package com.slumart.fleetagent

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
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

        /**
         * Fires a high-priority heads-up notification and vibrates the phone
         * so the owner knows an automated dispatch is ready.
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

            val alertText = when {
                actionName.contains("dm", ignoreCase = true) -> "Opening chat with preloaded message. Tap to send."
                actionName.contains("reel", ignoreCase = true) || actionName.contains("short", ignoreCase = true) -> "New video ready to publish on $platform. Caption copied."
                else -> "Dispatching $actionName on $platform."
            }

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_notify_chat)
                .setContentTitle("SlumArt: New $platform Dispatch")
                .setContentText(alertText)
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

            val notification = NotificationCompat.Builder(context, CHANNEL_ALERT)
                .setSmallIcon(android.R.drawable.stat_sys_upload_done)
                .setContentTitle("SlumArt Dispatch Ready")
                .setContentText("$platform: $message")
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
        createNotificationChannels()
        val notification = buildForegroundNotification("Connected to Central Fleet Master (Listening)")
        startForeground(NOTIFICATION_ID_PERSISTENT, notification)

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

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val serverUrl = intent?.getStringExtra("SERVER_URL") ?: "wss://quiet-hydrocodone-abc-creativity.trycloudflare.com"
        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"

        if (wsClient == null) {
            wsClient = FleetWebSocketClient(this, serverUrl, androidId)
            wsClient?.connect()
        }

        return START_STICKY
    }

    override fun onDestroy() {
        super.onDestroy()
        try {
            if (wakeLock?.isHeld == true) {
                wakeLock?.release()
                Log.i(TAG, "Released WakeLock.")
            }
        } catch (e: Exception) {}
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun buildForegroundNotification(status: String): Notification {
        return NotificationCompat.Builder(this, CHANNEL_PERSISTENT)
            .setContentTitle("SlumArt Fleet Agent Running")
            .setContentText(status)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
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
