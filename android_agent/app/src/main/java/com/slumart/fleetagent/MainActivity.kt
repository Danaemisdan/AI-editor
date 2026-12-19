package com.slumart.fleetagent

import android.app.Activity
import android.app.AlertDialog
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.OpenableColumns
import android.provider.Settings
import android.util.Log
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/**
 * MainActivity for SlumArt Fleet Agent.
 */
class MainActivity : Activity() {

    private val TAG = "SlumArtMainActivity"

    // Header Controls
    private lateinit var badgeConnState: TextView
    private lateinit var btnToggleSettings: LinearLayout

    // Collapsible Settings Sheet
    private lateinit var layoutSettingsDrawer: LinearLayout
    private lateinit var txtActiveHubUrl: TextView
    private lateinit var btnToggleHubEditor: Button
    private lateinit var layoutHubEditor: LinearLayout
    private lateinit var editDashboardServerUrl: EditText
    private lateinit var btnPasteHubUrl: Button
    private lateinit var btnTestHubUrl: Button
    private lateinit var btnResetDefaultHub: Button
    private lateinit var txtHubTestStatus: TextView
    private lateinit var btnSaveReconnectHub: Button

    // Dynamic Pending Task Card
    private lateinit var cardPendingTask: LinearLayout
    private lateinit var txtPendingTitle: TextView
    private lateinit var txtPendingMessage: TextView
    private lateinit var btnPendingAction: Button

    // Guided 3-Step Setup Views
    private lateinit var layoutSetupWizard: LinearLayout
    private lateinit var barStep1: View
    private lateinit var barStep2: View
    private lateinit var barStep3: View
    private lateinit var txtWizardStepCaption: TextView
    private lateinit var cardStep1: LinearLayout
    private lateinit var badgeStep1State: TextView
    private lateinit var btnStep1A11y: Button
    private lateinit var btnStep1HelpToggle: TextView
    private lateinit var layoutRestrictedHelp: LinearLayout
    private lateinit var btnStep1Restricted: Button
    private lateinit var btnStep1Next: Button

    private lateinit var cardStep2: LinearLayout
    private lateinit var badgeStep2State: TextView
    private lateinit var btnStep2Battery: Button
    private lateinit var btnStep2Alerts: Button
    private lateinit var btnStep2Next: Button

    private lateinit var cardStep3: LinearLayout
    private lateinit var badgeStep3State: TextView
    private lateinit var btnToggleWizardHub: TextView
    private lateinit var layoutWizardCustomHub: LinearLayout
    private lateinit var editServerUrl: EditText
    private lateinit var btnStep3Paste: Button
    private lateinit var btnStep3Test: Button
    private lateinit var txtStep3TestStatus: TextView
    private lateinit var btnStep3Connect: Button

    // Active Dashboard Views
    private lateinit var layoutActiveDashboard: LinearLayout
    private lateinit var cardQueuedAutomations: LinearLayout
    private lateinit var badgeQueuedCount: TextView
    private lateinit var layoutQueuedList: LinearLayout
    private lateinit var btnExecuteAllQueued: Button
    private lateinit var txtStatus: TextView
    private lateinit var txtDeviceId: TextView
    private lateinit var txtModelInfo: TextView
    private lateinit var btnTestTouchMarker: Button
    private lateinit var btnRevisitSetup: Button

    // Minimal Mobile Video Uploader Views
    private lateinit var cardCreatorStudio: LinearLayout
    private lateinit var btnPickVideo: LinearLayout
    private lateinit var txtDropzoneTitle: TextView
    private lateinit var txtDropzoneSubtitle: TextView
    private lateinit var layoutSelectedFiles: LinearLayout
    private lateinit var txtPickedCount: TextView
    private lateinit var btnClearSelected: TextView
    private lateinit var txtPickedFileInfo: TextView
    private lateinit var btnUploadAndTransform: Button
    private lateinit var layoutTransformProgress: LinearLayout
    private lateinit var progressBarTransform: ProgressBar
    private lateinit var txtTransformStatus: TextView
    private lateinit var cardTransformResult: LinearLayout
    private lateinit var txtResultTitle: TextView
    private lateinit var txtTransformSummary: TextView
    private lateinit var btnUploadMore: Button

    private data class PickedClip(val uri: Uri, val name: String, val sizeBytes: Long)
    private val selectedClips = mutableListOf<PickedClip>()
    private var activePrerequisiteDialog: AlertDialog? = null

    companion object {
        const val PREFS_NAME = "SlumArtFleetPrefs"
        const val KEY_SERVER_URL = "server_url"
        const val KEY_CUSTOM_URL_PINNED = "custom_url_pinned"
        const val KEY_SETUP_STEP = "volunteer_setup_step"
        const val KEY_SETUP_COMPLETED = "volunteer_setup_completed"
        const val DEFAULT_SERVER_URL = "wss://recorder-eddie-usually-pittsburgh.trycloudflare.com"
        const val REQUEST_CODE_PICK_VIDEO = 202

        @Volatile
        var isActivityInForeground: Boolean = false
            private set

        @Volatile
        var instance: MainActivity? = null
            private set
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        instance = this
        setContentView(R.layout.activity_main)

        badgeConnState = findViewById(R.id.badgeConnState)
        btnToggleSettings = findViewById(R.id.btnToggleSettings)

        // Collapsible Settings Sheet
        layoutSettingsDrawer = findViewById(R.id.layoutSettingsDrawer)
        txtActiveHubUrl = findViewById(R.id.txtActiveHubUrl)
        btnToggleHubEditor = findViewById(R.id.btnToggleHubEditor)
        layoutHubEditor = findViewById(R.id.layoutHubEditor)
        editDashboardServerUrl = findViewById(R.id.editDashboardServerUrl)
        btnPasteHubUrl = findViewById(R.id.btnPasteHubUrl)
        btnTestHubUrl = findViewById(R.id.btnTestHubUrl)
        btnResetDefaultHub = findViewById(R.id.btnResetDefaultHub)
        txtHubTestStatus = findViewById(R.id.txtHubTestStatus)
        btnSaveReconnectHub = findViewById(R.id.btnSaveReconnectHub)

        btnToggleHubEditor.setOnClickListener {
            val open = layoutHubEditor.visibility == View.VISIBLE
            layoutHubEditor.visibility = if (open) View.GONE else View.VISIBLE
            btnToggleHubEditor.text = if (open) "Edit" else "Close"
        }

        // Dynamic Pending Task Card
        cardPendingTask = findViewById(R.id.cardPendingTask)
        txtPendingTitle = findViewById(R.id.txtPendingTitle)
        txtPendingMessage = findViewById(R.id.txtPendingMessage)
        btnPendingAction = findViewById(R.id.btnPendingAction)

        // Guided Setup Views
        layoutSetupWizard = findViewById(R.id.layoutSetupWizard)
        barStep1 = findViewById(R.id.barStep1)
        barStep2 = findViewById(R.id.barStep2)
        barStep3 = findViewById(R.id.barStep3)
        txtWizardStepCaption = findViewById(R.id.txtWizardStepCaption)

        cardStep1 = findViewById(R.id.cardStep1)
        badgeStep1State = findViewById(R.id.badgeStep1State)
        btnStep1A11y = findViewById(R.id.btnStep1A11y)
        btnStep1HelpToggle = findViewById(R.id.btnStep1HelpToggle)
        layoutRestrictedHelp = findViewById(R.id.layoutRestrictedHelp)
        btnStep1Restricted = findViewById(R.id.btnStep1Restricted)
        btnStep1Next = findViewById(R.id.btnStep1Next)

        btnStep1HelpToggle.setOnClickListener {
            val showing = layoutRestrictedHelp.visibility == View.VISIBLE
            layoutRestrictedHelp.visibility = if (showing) View.GONE else View.VISIBLE
        }

        cardStep2 = findViewById(R.id.cardStep2)
        badgeStep2State = findViewById(R.id.badgeStep2State)
        btnStep2Battery = findViewById(R.id.btnStep2Battery)
        btnStep2Alerts = findViewById(R.id.btnStep2Alerts)
        btnStep2Next = findViewById(R.id.btnStep2Next)

        cardStep3 = findViewById(R.id.cardStep3)
        badgeStep3State = findViewById(R.id.badgeStep3State)
        btnToggleWizardHub = findViewById(R.id.btnToggleWizardHub)
        layoutWizardCustomHub = findViewById(R.id.layoutWizardCustomHub)
        editServerUrl = findViewById(R.id.editServerUrl)
        btnStep3Paste = findViewById(R.id.btnStep3Paste)
        btnStep3Test = findViewById(R.id.btnStep3Test)
        txtStep3TestStatus = findViewById(R.id.txtStep3TestStatus)
        btnStep3Connect = findViewById(R.id.btnStep3Connect)

        btnToggleWizardHub.setOnClickListener {
            val open = layoutWizardCustomHub.visibility == View.VISIBLE
            layoutWizardCustomHub.visibility = if (open) View.GONE else View.VISIBLE
            btnToggleWizardHub.text = if (open) "Use a custom Hub URL or LAN IP" else "Hide custom link"
        }

        // Active Uploader Dashboard Views
        layoutActiveDashboard = findViewById(R.id.layoutActiveDashboard)
        cardQueuedAutomations = findViewById(R.id.cardQueuedAutomations)
        badgeQueuedCount = findViewById(R.id.badgeQueuedCount)
        layoutQueuedList = findViewById(R.id.layoutQueuedList)
        btnExecuteAllQueued = findViewById(R.id.btnExecuteAllQueued)
        btnExecuteAllQueued.setOnClickListener {
            executeAllQueuedAutomations()
        }
        txtStatus = findViewById(R.id.txtStatus)
        txtDeviceId = findViewById(R.id.txtDeviceId)
        txtModelInfo = findViewById(R.id.txtModelInfo)
        btnTestTouchMarker = findViewById(R.id.btnTestTouchMarker)
        btnRevisitSetup = findViewById(R.id.btnRevisitSetup)

        // Upload Dropzone Views
        cardCreatorStudio = findViewById(R.id.cardCreatorStudio)
        btnPickVideo = findViewById(R.id.btnPickVideo)
        txtDropzoneTitle = findViewById(R.id.txtDropzoneTitle)
        txtDropzoneSubtitle = findViewById(R.id.txtDropzoneSubtitle)
        layoutSelectedFiles = findViewById(R.id.layoutSelectedFiles)
        txtPickedCount = findViewById(R.id.txtPickedCount)
        btnClearSelected = findViewById(R.id.btnClearSelected)
        txtPickedFileInfo = findViewById(R.id.txtPickedFileInfo)
        btnUploadAndTransform = findViewById(R.id.btnUploadAndTransform)
        layoutTransformProgress = findViewById(R.id.layoutTransformProgress)
        progressBarTransform = findViewById(R.id.progressBarTransform)
        txtTransformStatus = findViewById(R.id.txtTransformStatus)
        cardTransformResult = findViewById(R.id.cardTransformResult)
        txtResultTitle = findViewById(R.id.txtResultTitle)
        txtTransformSummary = findViewById(R.id.txtTransformSummary)
        btnUploadMore = findViewById(R.id.btnUploadMore)

        // Toggle Settings Drawer
        btnToggleSettings.setOnClickListener {
            val open = layoutSettingsDrawer.visibility == View.VISIBLE
            layoutSettingsDrawer.visibility = if (open) View.GONE else View.VISIBLE
            if (!open) {
                val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                val currentWs = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
                editDashboardServerUrl.setText(currentWs)
                txtHubTestStatus.visibility = View.GONE
            }
        }

        btnPasteHubUrl.setOnClickListener {
            pasteFromClipboard(editDashboardServerUrl)
        }

        btnTestHubUrl.setOnClickListener {
            testHubUrl(editDashboardServerUrl.text.toString(), txtHubTestStatus)
        }

        btnResetDefaultHub.setOnClickListener {
            editDashboardServerUrl.setText(DEFAULT_SERVER_URL)
            applyServerUrlAndReconnect(DEFAULT_SERVER_URL, customPinned = false)
            layoutSettingsDrawer.visibility = View.GONE
            Toast.makeText(this, "Restored built-in Studio link.", Toast.LENGTH_SHORT).show()
        }

        btnSaveReconnectHub.setOnClickListener {
            val raw = editDashboardServerUrl.text.toString().trim()
            if (raw.isEmpty()) {
                Toast.makeText(this, "Enter a Hub link or IP:8001 first.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val (wsUrl, _) = normalizeServerUrls(raw)
            applyServerUrlAndReconnect(wsUrl, customPinned = wsUrl != DEFAULT_SERVER_URL)
            layoutSettingsDrawer.visibility = View.GONE
            Toast.makeText(this, "Hub updated.", Toast.LENGTH_SHORT).show()
        }

        btnPickVideo.setOnClickListener {
            val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                type = "video/*"
                putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                addCategory(Intent.CATEGORY_OPENABLE)
            }
            @Suppress("DEPRECATION")
            startActivityForResult(Intent.createChooser(intent, "Select Videos for Studio"), REQUEST_CODE_PICK_VIDEO)
        }

        btnClearSelected.setOnClickListener {
            clearSelectedClips()
        }

        btnUploadMore.setOnClickListener {
            cardTransformResult.visibility = View.GONE
            clearSelectedClips()
        }

        btnUploadAndTransform.setOnClickListener {
            uploadSelectedVideos()
        }

        // Onboarding Actions
        btnStep1A11y.setOnClickListener {
            try {
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                Toast.makeText(this, "Turn ON 'SlumArt Fleet Agent' under Installed Services", Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                Toast.makeText(this, "Could not open Accessibility: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }

        btnStep1Restricted.setOnClickListener {
            try {
                val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                    data = Uri.fromParts("package", packageName, null)
                }
                startActivity(intent)
                Toast.makeText(this, "Tap 3 dots -> Allow restricted settings", Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                Toast.makeText(this, "Could not open App Info: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }

        btnStep1Next.setOnClickListener {
            saveWizardStep(2)
            updateWizardUI()
        }

        btnStep2Battery.setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                try {
                    val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                        data = Uri.parse("package:$packageName")
                    }
                    startActivity(intent)
                } catch (e: Exception) {
                    try {
                        startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                    } catch (e2: Exception) {
                        Toast.makeText(this, "Set Battery to Unrestricted in App Info.", Toast.LENGTH_LONG).show()
                    }
                }
            }
        }

        btnStep2Alerts.setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED
            ) {
                requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 102)
            } else {
                try {
                    val intent = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                            putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
                        }
                    } else {
                        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                            data = Uri.fromParts("package", packageName, null)
                        }
                    }
                    startActivity(intent)
                } catch (e: Exception) {
                    Toast.makeText(this, "Notifications are active.", Toast.LENGTH_SHORT).show()
                }
            }
        }

        btnStep2Next.setOnClickListener {
            saveWizardStep(3)
            updateWizardUI()
        }

        btnStep3Paste.setOnClickListener {
            pasteFromClipboard(editServerUrl)
        }

        btnStep3Test.setOnClickListener {
            testHubUrl(editServerUrl.text.toString(), txtStep3TestStatus)
        }

        btnStep3Connect.setOnClickListener {
            val raw = editServerUrl.text.toString().trim()
            if (raw.isNotEmpty()) {
                val (wsUrl, _) = normalizeServerUrls(raw)
                val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                prefs.edit()
                    .putString(KEY_SERVER_URL, wsUrl)
                    .putBoolean(KEY_CUSTOM_URL_PINNED, wsUrl != DEFAULT_SERVER_URL)
                    .putBoolean(KEY_SETUP_COMPLETED, true)
                    .putInt(KEY_SETUP_STEP, 3)
                    .apply()
                editServerUrl.setText(wsUrl)
                editDashboardServerUrl.setText(wsUrl)
                startAgentService()
                updateWizardUI()
            }
        }

        btnRevisitSetup.setOnClickListener {
            layoutSettingsDrawer.visibility = View.GONE
            val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            prefs.edit().putBoolean(KEY_SETUP_COMPLETED, false).putInt(KEY_SETUP_STEP, 1).apply()
            updateWizardUI()
        }

        btnTestTouchMarker.setOnClickListener {
            val service = FleetAccessibilityService.instance
            if (service != null) {
                val dm = resources.displayMetrics
                service.showTouchMarker(dm.widthPixels * 0.5f, dm.heightPixels * 0.5f, "AUTO-TOUCH TEST")
                Toast.makeText(this, "Auto-Touch Engine ACTIVE.", Toast.LENGTH_SHORT).show()
            } else {
                Toast.makeText(this, "Auto-Touch is OFF. Enable Accessibility in Permissions Wizard.", Toast.LENGTH_LONG).show()
            }
        }

        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val savedUrl = prefs.getString(KEY_SERVER_URL, "")
        val customPinned = prefs.getBoolean(KEY_CUSTOM_URL_PINNED, false)
        val activeRaw = if (savedUrl.isNullOrEmpty() || (!customPinned && savedUrl.contains("trycloudflare.com") && savedUrl != DEFAULT_SERVER_URL)) {
            DEFAULT_SERVER_URL
        } else {
            savedUrl
        }
        val (activeWs, _) = normalizeServerUrls(activeRaw)
        editServerUrl.setText(activeWs)
        editDashboardServerUrl.setText(activeWs)
        // Show clean Quick Phone Setup checklist on fresh install (with 1-tap skip for video uploaders)
        if (!prefs.contains(KEY_SETUP_COMPLETED)) {
            prefs.edit().putBoolean(KEY_SETUP_COMPLETED, false).putString(KEY_SERVER_URL, activeWs).apply()
        } else {
            prefs.edit().putString(KEY_SERVER_URL, activeWs).apply()
        }

        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"
        txtDeviceId.text = "Node ID: $androidId"
        txtModelInfo.text = "Device: ${Build.MANUFACTURER} ${Build.MODEL} (Android ${Build.VERSION.RELEASE})"

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            val perms = mutableListOf<String>()
            if (checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                perms.add(android.Manifest.permission.READ_CONTACTS)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                perms.add(android.Manifest.permission.POST_NOTIFICATIONS)
            }
            if (perms.isNotEmpty()) {
                requestPermissions(perms.toTypedArray(), 101)
            }
        }

        startAgentService()
        updateWizardUI()
        refreshQueuedAutomationsUI()
        if (intent?.action == "ACTION_EXECUTE_QUEUED_TASK") {
            executeAllQueuedAutomations()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        if (instance == this) {
            instance = null
        }
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        setIntent(intent)
        promptPrerequisiteIfPending()
        refreshQueuedAutomationsUI()
        if (intent?.action == "ACTION_EXECUTE_QUEUED_TASK") {
            executeAllQueuedAutomations()
        }
    }

    private fun normalizeServerUrls(rawInput: String): Pair<String, String> {
        var cleaned = rawInput.trim()
        if (cleaned.isEmpty()) cleaned = DEFAULT_SERVER_URL
        cleaned = cleaned.replace(Regex("/ws/device/.*$"), "")
        cleaned = cleaned.replace(Regex("/api/.*$"), "")
        cleaned = cleaned.trimEnd('/')

        val isLocal = cleaned.contains("192.168.") ||
            cleaned.contains("10.") ||
            cleaned.contains("127.0.0.1") ||
            cleaned.contains("localhost") ||
            cleaned.startsWith("http://") ||
            cleaned.startsWith("ws://")

        val wsUrl = when {
            cleaned.startsWith("wss://") -> cleaned
            cleaned.startsWith("ws://") -> cleaned
            cleaned.startsWith("https://") -> "wss://" + cleaned.removePrefix("https://")
            cleaned.startsWith("http://") -> "ws://" + cleaned.removePrefix("http://")
            isLocal -> "ws://$cleaned"
            else -> "wss://$cleaned"
        }
        val httpUrl = wsUrl.replaceFirst("wss://", "https://").replaceFirst("ws://", "http://")
        return Pair(wsUrl, httpUrl)
    }

    private fun pasteFromClipboard(target: EditText) {
        try {
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
            val clipText = cm?.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString()?.trim() ?: ""
            if (clipText.isNotEmpty()) {
                target.setText(clipText)
                Toast.makeText(this, "Pasted link.", Toast.LENGTH_SHORT).show()
            } else {
                Toast.makeText(this, "Clipboard is empty.", Toast.LENGTH_SHORT).show()
            }
        } catch (e: Exception) {
            Toast.makeText(this, "Clipboard read failed: ${e.message}", Toast.LENGTH_SHORT).show()
        }
    }

    private fun testHubUrl(rawInput: String, statusView: TextView) {
        val (_, httpBase) = normalizeServerUrls(rawInput)
        statusView.visibility = View.VISIBLE
        statusView.setTextColor(0xFFFBBF24.toInt())
        statusView.text = "Testing $httpBase ..."

        Thread {
            val t0 = System.currentTimeMillis()
            try {
                val client = OkHttpClient.Builder()
                    .connectTimeout(8, TimeUnit.SECONDS)
                    .readTimeout(8, TimeUnit.SECONDS)
                    .build()
                val req = Request.Builder().url("$httpBase/api/editor/watermarks").get().build()
                client.newCall(req).execute().use { resp ->
                    val ms = System.currentTimeMillis() - t0
                    runOnUiThread {
                        if (resp.isSuccessful) {
                            statusView.setTextColor(0xFF34D399.toInt())
                            statusView.text = "Connected (HTTP ${resp.code}, ${ms} ms)"
                        } else {
                            statusView.setTextColor(0xFFFCA5A5.toInt())
                            statusView.text = "Server responded HTTP ${resp.code} (${ms} ms)"
                        }
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    statusView.setTextColor(0xFFFCA5A5.toInt())
                    statusView.text = "Unreachable: ${e.message ?: "Network error"}"
                }
            }
        }.start()
    }

    private fun applyServerUrlAndReconnect(rawInput: String, customPinned: Boolean) {
        val (wsUrl, _) = normalizeServerUrls(rawInput)
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit()
            .putString(KEY_SERVER_URL, wsUrl)
            .putBoolean(KEY_CUSTOM_URL_PINNED, customPinned)
            .apply()
        editServerUrl.setText(wsUrl)
        editDashboardServerUrl.setText(wsUrl)
        startAgentService()
        updateWizardUI()
    }

    private fun resolveClipMeta(uri: Uri): PickedClip {
        var displayName = "clip_${System.currentTimeMillis()}.mp4"
        var sizeBytes = 0L
        try {
            contentResolver.query(uri, null, null, null, null)?.use { cursor ->
                val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                if (cursor.moveToFirst()) {
                    if (nameIdx != -1) displayName = cursor.getString(nameIdx) ?: displayName
                    if (sizeIdx != -1) sizeBytes = cursor.getLong(sizeIdx)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Could not resolve video metadata: ${e.message}")
        }
        return PickedClip(uri, displayName, sizeBytes)
    }

    private fun clearSelectedClips() {
        selectedClips.clear()
        layoutSelectedFiles.visibility = View.GONE
        txtPickedFileInfo.text = ""
        btnPickVideo.setBackgroundResource(R.drawable.bg_dropzone_obsidian)
        txtDropzoneTitle.text = "Tap to Select Videos"
        txtDropzoneSubtitle.text = "MP4, MOV, or multiple clips from your gallery"
        btnUploadAndTransform.text = "Upload to Studio"
        btnUploadAndTransform.isEnabled = true
    }

    private fun refreshSelectedClipsUi() {
        if (selectedClips.isEmpty()) {
            clearSelectedClips()
            return
        }
        cardTransformResult.visibility = View.GONE
        btnPickVideo.setBackgroundResource(R.drawable.bg_dropzone_selected)
        txtDropzoneTitle.text = "Add or Change Videos"
        val totalMb = selectedClips.sumOf { it.sizeBytes } / (1024.0 * 1024.0)
        txtDropzoneSubtitle.text = "${selectedClips.size} clip(s) queued  |  ${String.format("%.1f", totalMb)} MB total"
        layoutSelectedFiles.visibility = View.VISIBLE
        txtPickedCount.text = if (selectedClips.size == 1) "1 CLIP SELECTED" else "${selectedClips.size} CLIPS SELECTED"
        txtPickedFileInfo.text = selectedClips.joinToString("\n") { clip ->
            val mb = String.format("%.1f", clip.sizeBytes / (1024.0 * 1024.0))
            "${clip.name} (${mb} MB)"
        }
        btnUploadAndTransform.isEnabled = true
        btnUploadAndTransform.text = if (selectedClips.size == 1) "Upload to Studio" else "Upload ${selectedClips.size} Clips to Studio"
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQUEST_CODE_PICK_VIDEO && resultCode == Activity.RESULT_OK && data != null) {
            selectedClips.clear()
            val clipData = data.clipData
            if (clipData != null && clipData.itemCount > 0) {
                for (i in 0 until clipData.itemCount) {
                    val uri = clipData.getItemAt(i).uri
                    selectedClips.add(resolveClipMeta(uri))
                }
            } else {
                val uri = data.data
                if (uri != null) {
                    selectedClips.add(resolveClipMeta(uri))
                }
            }
            refreshSelectedClipsUi()
        }
    }

    private class CountingRequestBody(
        private val file: File,
        private val contentType: MediaType?,
        private val onProgress: (Long, Long) -> Unit
    ) : RequestBody() {
        override fun contentType(): MediaType? = contentType
        override fun contentLength(): Long = file.length()
        override fun writeTo(sink: BufferedSink) {
            val total = file.length().coerceAtLeast(1L)
            val buffer = ByteArray(16 * 1024)
            var uploaded = 0L
            var lastUiMs = 0L
            FileInputStream(file).use { input ->
                var read = input.read(buffer)
                while (read != -1) {
                    sink.write(buffer, 0, read)
                    uploaded += read
                    val now = System.currentTimeMillis()
                    if (now - lastUiMs > 100L || uploaded == total) {
                        lastUiMs = now
                        onProgress(uploaded, total)
                    }
                    read = input.read(buffer)
                }
            }
        }
    }

    private fun uploadSelectedVideos() {
        if (selectedClips.isEmpty()) {
            Toast.makeText(this, "Select at least one video first.", Toast.LENGTH_SHORT).show()
            return
        }

        val clipsSnapshot = selectedClips.toList()
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val activeWs = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        val (_, httpBase) = normalizeServerUrls(activeWs)
        val uploadUrl = "$httpBase/api/volunteer/upload-and-transform"

        layoutTransformProgress.visibility = View.VISIBLE
        cardTransformResult.visibility = View.GONE
        btnUploadAndTransform.isEnabled = false
        progressBarTransform.progress = 3
        txtTransformStatus.text = "Preparing transfer (${clipsSnapshot.size} clip(s))..."

        Thread {
            val tempFiles = mutableListOf<File>()
            try {
                val client = OkHttpClient.Builder()
                    .connectTimeout(60, TimeUnit.SECONDS)
                    .writeTimeout(300, TimeUnit.SECONDS)
                    .readTimeout(120, TimeUnit.SECONDS)
                    .build()

                val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"
                val totalClips = clipsSnapshot.size

                for ((index, clip) in clipsSnapshot.withIndex()) {
                    val safeExt = if (clip.name.contains(".")) "." + clip.name.substringAfterLast(".").take(6) else ".mp4"
                    val inputStream = contentResolver.openInputStream(clip.uri) ?: throw Exception("Cannot read ${clip.name}")
                    val tempFile = File(cacheDir, "studio_upload_${System.currentTimeMillis()}_${index}$safeExt")
                    tempFiles.add(tempFile)
                    FileOutputStream(tempFile).use { out -> inputStream.copyTo(out) }

                    val totalMb = String.format("%.1f", tempFile.length() / (1024.0 * 1024.0))
                    val fileBody = CountingRequestBody(tempFile, "video/*".toMediaTypeOrNull()) { sent, total ->
                        val fileFrac = sent.toDouble() / total.toDouble().coerceAtLeast(1.0)
                        val overallPct = (((index + fileFrac) / totalClips.toDouble()) * 96.0).toInt().coerceIn(3, 98)
                        val filePct = (fileFrac * 100).toInt().coerceIn(0, 100)
                        val sentMb = String.format("%.1f", sent / (1024.0 * 1024.0))
                        runOnUiThread {
                            progressBarTransform.progress = overallPct
                            txtTransformStatus.text = "Uploading ${index + 1} of $totalClips (${clip.name}): $filePct% ($sentMb / $totalMb MB)"
                        }
                    }

                    val requestBody = MultipartBody.Builder()
                        .setType(MultipartBody.FORM)
                        .addFormDataPart("file", clip.name, fileBody)
                        .addFormDataPart("device_id", androidId)
                        .addFormDataPart("mode", "studio_only")
                        .addFormDataPart("async_job", "true")
                        .build()

                    val request = Request.Builder().url(uploadUrl).post(requestBody).build()
                    client.newCall(request).execute().use { response ->
                        val respBody = response.body?.string() ?: ""
                        if (!response.isSuccessful) {
                            throw Exception("Server returned HTTP ${response.code}: $respBody")
                        }
                    }
                    try { tempFile.delete() } catch (_: Exception) {}
                }

                runOnUiThread {
                    progressBarTransform.progress = 100
                    layoutTransformProgress.visibility = View.GONE
                    cardTransformResult.visibility = View.VISIBLE
                    btnUploadAndTransform.isEnabled = true
                    txtResultTitle.text = "SENT TO STUDIO"
                    txtTransformSummary.text = if (totalClips == 1) {
                        "Uploaded ${clipsSnapshot[0].name} to the Laptop Studio Phone Uploads folder."
                    } else {
                        "Uploaded $totalClips videos cleanly to the Laptop Studio Phone Uploads folder."
                    }
                    Toast.makeText(this, "Upload complete.", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                Log.e(TAG, "Video upload failed: ${e.message}", e)
                runOnUiThread {
                    layoutTransformProgress.visibility = View.GONE
                    btnUploadAndTransform.isEnabled = true
                    Toast.makeText(this, "Upload failed: ${e.message}", Toast.LENGTH_LONG).show()
                }
            } finally {
                for (f in tempFiles) {
                    try { f.delete() } catch (_: Exception) {}
                }
            }
        }.start()
    }

    fun isPackageInstalled(pkg: String): Boolean {
        val pm = packageManager
        return try {
            pm.getPackageInfo(pkg, 0)
            true
        } catch (e: Exception) {
            try {
                pm.getLaunchIntentForPackage(pkg) != null
            } catch (e2: Exception) {
                false
            }
        }
    }

    fun isInstagramInstalled(): Boolean = isPackageInstalled("com.instagram.android")
    fun isYouTubeInstalled(): Boolean = isPackageInstalled("com.google.android.youtube")
    fun isTwitterInstalled(): Boolean = isPackageInstalled("com.twitter.android")
    fun isTikTokInstalled(): Boolean = isPackageInstalled("com.zhiliaoapp.musically") || isPackageInstalled("com.ss.android.ugc.trill")
    fun isLinkedInInstalled(): Boolean = isPackageInstalled("com.linkedin.android")

    fun isPlatformInstalled(platform: String): Boolean {
        return when (platform.lowercase()) {
            "instagram" -> isInstagramInstalled()
            "whatsapp" -> WhatsAppHelper.getInstalledWhatsAppPackage(this) != null
            "youtube" -> isYouTubeInstalled()
            "twitter", "x" -> isTwitterInstalled()
            "tiktok" -> isTikTokInstalled()
            "linkedin" -> isLinkedInInstalled()
            else -> true
        }
    }

    fun openPlayStoreForPlatform(platform: String) {
        val pkg = when (platform.lowercase()) {
            "instagram" -> "com.instagram.android"
            "whatsapp" -> "com.whatsapp"
            "youtube" -> "com.google.android.youtube"
            "twitter", "x" -> "com.twitter.android"
            "tiktok" -> if (isPackageInstalled("com.zhiliaoapp.musically")) "com.zhiliaoapp.musically" else "com.ss.android.ugc.trill"
            "linkedin" -> "com.linkedin.android"
            else -> "com.instagram.android"
        }
        try {
            val marketIntent = Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$pkg")).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK
            }
            startActivity(marketIntent)
        } catch (e: Exception) {
            val webIntent = Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=$pkg")).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK
            }
            startActivity(webIntent)
        }
    }

    fun openAppForPlatform(platform: String) {
        try {
            when (platform.lowercase()) {
                "whatsapp" -> {
                    val launchIntent = WhatsAppHelper.getLaunchIntent(this)
                    if (launchIntent != null) {
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("whatsapp")
                    }
                }
                "instagram" -> {
                    val launchIntent = packageManager.getLaunchIntentForPackage("com.instagram.android")
                    if (launchIntent != null) {
                        launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("instagram")
                    }
                }
                "youtube" -> {
                    val launchIntent = packageManager.getLaunchIntentForPackage("com.google.android.youtube")
                    if (launchIntent != null) {
                        launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("youtube")
                    }
                }
                "twitter", "x" -> {
                    val launchIntent = packageManager.getLaunchIntentForPackage("com.twitter.android")
                    if (launchIntent != null) {
                        launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("twitter")
                    }
                }
                "tiktok" -> {
                    val pkg = if (isPackageInstalled("com.zhiliaoapp.musically")) "com.zhiliaoapp.musically" else "com.ss.android.ugc.trill"
                    val launchIntent = packageManager.getLaunchIntentForPackage(pkg)
                    if (launchIntent != null) {
                        launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("tiktok")
                    }
                }
                "linkedin" -> {
                    val launchIntent = packageManager.getLaunchIntentForPackage("com.linkedin.android")
                    if (launchIntent != null) {
                        launchIntent.flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform("linkedin")
                    }
                }
                else -> {
                    val launchIntent = packageManager.getLaunchIntentForPackage("com.instagram.android")
                    if (launchIntent != null) {
                        startActivity(launchIntent)
                    } else {
                        openPlayStoreForPlatform(platform)
                    }
                }
            }
        } catch (e: Exception) {
            Toast.makeText(this, "Could not open $platform: ${e.message}", Toast.LENGTH_SHORT).show()
        }
    }

    /**
     * Inspects if any queued task is paused awaiting volunteer prerequisite satisfaction.
     * Evaluates resolution dynamically upon return to foreground.
     */
    fun promptPrerequisiteIfPending() {
        val prereq = FleetBackgroundService.getPendingPrerequisite(this)
        if (prereq == null) {
            cardPendingTask.visibility = View.GONE
            activePrerequisiteDialog?.dismiss()
            activePrerequisiteDialog = null
            return
        }

        val platform = prereq.platform
        val errorType = prereq.errorType
        val task = prereq.task

        // Check if prerequisite has now been resolved
        val isResolved = when (errorType) {
            "NOT_INSTALLED" -> isPlatformInstalled(platform)
            "UPDATE_REQUIRED" -> prereq.actionTaken
            "LOGIN_REQUIRED" -> prereq.actionTaken
            "APP_LOCKED" -> prereq.actionTaken
            "A11Y_OFF" -> FleetAccessibilityService.isServiceRunning
            else -> prereq.actionTaken
        }

        if (isResolved) {
            // Prerequisite is satisfied. Clear banner and resume queued task immediately.
            FleetBackgroundService.clearPendingPrerequisite(this)
            cardPendingTask.visibility = View.GONE
            activePrerequisiteDialog?.dismiss()
            activePrerequisiteDialog = null
            Toast.makeText(this, "$platform is ready! Resuming queued dispatch...", Toast.LENGTH_LONG).show()
            FleetBackgroundService.instance?.executeQueuedTask(task)
            return
        }

        // Not resolved yet: update dynamic banner
        cardPendingTask.visibility = View.VISIBLE
        txtPendingTitle.text = when (errorType) {
            "UPDATE_REQUIRED" -> "ACTION REQUIRED: $platform UPDATE REQUIRED"
            "LOGIN_REQUIRED" -> "ACTION REQUIRED: $platform LOGIN REQUIRED"
            "APP_LOCKED" -> "ACTION REQUIRED: $platform LOCKED"
            "NOT_INSTALLED" -> "ACTION REQUIRED: $platform NOT INSTALLED"
            else -> "ACTION REQUIRED: $platform DISPATCH QUEUED"
        }
        txtPendingMessage.text = prereq.errorMsg

        val actionBtnText = when (errorType) {
            "NOT_INSTALLED" -> "Install $platform from Play Store"
            "UPDATE_REQUIRED" -> "Update $platform on Play Store"
            "LOGIN_REQUIRED" -> "Open $platform to Log In"
            "APP_LOCKED" -> "Open $platform to Unlock"
            "A11Y_OFF" -> "Turn ON Accessibility"
            else -> "Open $platform"
        }
        btnPendingAction.text = actionBtnText
        btnPendingAction.setOnClickListener {
            FleetBackgroundService.markPrerequisiteActionTaken(this)
            when (errorType) {
                "NOT_INSTALLED", "UPDATE_REQUIRED" -> openPlayStoreForPlatform(platform)
                "A11Y_OFF" -> {
                    try {
                        startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                    } catch (e: Exception) {}
                }
                else -> openAppForPlatform(platform)
            }
        }

        // Pop up AlertDialog if not already visible
        if (activePrerequisiteDialog?.isShowing == true) return

        val builder = AlertDialog.Builder(this)
            .setTitle(if (errorType == "UPDATE_REQUIRED") "Update Required: $platform" else "Action Required: $platform")
            .setMessage("${prereq.errorMsg}\n\nA marketing dispatch is waiting in your queue. Please complete setup to dispatch.")
            .setPositiveButton(actionBtnText) { d, _ ->
                d.dismiss()
                FleetBackgroundService.markPrerequisiteActionTaken(this)
                when (errorType) {
                    "NOT_INSTALLED", "UPDATE_REQUIRED" -> openPlayStoreForPlatform(platform)
                    "A11Y_OFF" -> {
                        try {
                            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                        } catch (e: Exception) {}
                    }
                    else -> openAppForPlatform(platform)
                }
            }
            .setNegativeButton("Dismiss / Do Later") { d, _ ->
                d.dismiss()
            }
            .setCancelable(true)

        try {
            activePrerequisiteDialog = builder.create()
            activePrerequisiteDialog?.show()
        } catch (e: Exception) {
            Log.w(TAG, "Could not show prerequisite dialog: ${e.message}")
        }
    }

    private fun saveWizardStep(step: Int) {
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit().putInt(KEY_SETUP_STEP, step).apply()
    }

    private fun updateWizardUI() {
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val isSetupCompleted = prefs.getBoolean(KEY_SETUP_COMPLETED, false)
        var step = prefs.getInt(KEY_SETUP_STEP, 1)

        val currentWs = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        txtActiveHubUrl.text = when {
            currentWs.contains("trycloudflare.com") -> "Cloudflare Studio Tunnel"
            else -> currentWs.replaceFirst("wss://", "").replaceFirst("ws://", "")
        }

        val a11yActive = FleetAccessibilityService.isServiceRunning
        if (a11yActive) {
            badgeStep1State.text = "ACTIVE"
            badgeStep1State.setBackgroundResource(R.drawable.bg_pill_emerald)
            badgeStep1State.setTextColor(0xFF34D399.toInt())
            btnStep1A11y.text = "Accessibility Active"
            btnStep1A11y.setBackgroundResource(R.drawable.bg_btn_emerald)
            btnStep1Next.setBackgroundResource(R.drawable.bg_btn_amber_gradient)
            btnStep1Next.setTextColor(0xFFFFFFFF.toInt())
            if (step == 1 && !isSetupCompleted) {
                step = 2
                saveWizardStep(2)
            }
        } else {
            badgeStep1State.text = "REQUIRED"
            badgeStep1State.setBackgroundResource(R.drawable.bg_pill_amber)
            badgeStep1State.setTextColor(0xFFFBBF24.toInt())
            btnStep1A11y.text = "Turn On Accessibility"
            btnStep1A11y.setBackgroundResource(R.drawable.bg_btn_amber_gradient)
            btnStep1Next.setBackgroundResource(R.drawable.bg_btn_dark_outline)
            btnStep1Next.setTextColor(0xFFF8FAFC.toInt())
        }

        val pm = getSystemService(Context.POWER_SERVICE) as? PowerManager
        val isIgnoringBattery = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            pm?.isIgnoringBatteryOptimizations(packageName) == true
        } else {
            true
        }
        if (isIgnoringBattery) {
            badgeStep2State.text = "ACTIVE"
            badgeStep2State.setBackgroundResource(R.drawable.bg_pill_emerald)
            badgeStep2State.setTextColor(0xFF34D399.toInt())
            btnStep2Battery.text = "Battery Unrestricted"
            btnStep2Battery.setBackgroundResource(R.drawable.bg_btn_emerald)
        } else {
            badgeStep2State.text = "RECOMMENDED"
            badgeStep2State.setBackgroundResource(R.drawable.bg_pill_amber)
            badgeStep2State.setTextColor(0xFFFBBF24.toInt())
            btnStep2Battery.text = "Allow Unrestricted Battery"
            btnStep2Battery.setBackgroundResource(R.drawable.bg_btn_amber_gradient)
        }

        badgeStep3State.text = "PRE-CONFIGURED"
        badgeStep3State.setBackgroundResource(R.drawable.bg_pill_emerald)
        badgeStep3State.setTextColor(0xFF34D399.toInt())

        if (isSetupCompleted) {
            layoutSetupWizard.visibility = View.GONE
            layoutActiveDashboard.visibility = View.VISIBLE
        } else {
            layoutSetupWizard.visibility = View.VISIBLE
            layoutActiveDashboard.visibility = View.GONE

            barStep1.setBackgroundResource(R.drawable.bg_step_bar_active)
            barStep2.setBackgroundResource(if (step >= 2) R.drawable.bg_step_bar_active else R.drawable.bg_step_bar_inactive)
            barStep3.setBackgroundResource(if (step >= 3) R.drawable.bg_step_bar_active else R.drawable.bg_step_bar_inactive)
            txtWizardStepCaption.text = when (step) {
                1 -> "STEP 1 OF 3  |  AUTO-POST ENGINE"
                2 -> "STEP 2 OF 3  |  BACKGROUND SYNC"
                else -> "STEP 3 OF 3  |  READY TO PAIR"
            }

            cardStep1.visibility = if (step == 1) View.VISIBLE else View.GONE
            cardStep2.visibility = if (step == 2) View.VISIBLE else View.GONE
            cardStep3.visibility = if (step == 3) View.VISIBLE else View.GONE
        }

        if (a11yActive) {
            txtStatus.text = "Auto-Post Engine Active"
            txtStatus.setTextColor(0xFF34D399.toInt())
            badgeConnState.text = "STUDIO READY"
            badgeConnState.setBackgroundResource(R.drawable.bg_pill_emerald)
            badgeConnState.setTextColor(0xFF34D399.toInt())
        } else if (isSetupCompleted) {
            txtStatus.text = "Setup Needed (Tap Setup Guide)"
            txtStatus.setTextColor(0xFFFBBF24.toInt())
            badgeConnState.text = "SETUP NEEDED"
            badgeConnState.setBackgroundResource(R.drawable.bg_pill_amber)
            badgeConnState.setTextColor(0xFFFBBF24.toInt())
        } else {
            txtStatus.text = "Step $step of 3"
            txtStatus.setTextColor(0xFFFBBF24.toInt())
            badgeConnState.text = "SETUP $step/3"
            badgeConnState.setBackgroundResource(R.drawable.bg_pill_amber)
            badgeConnState.setTextColor(0xFFFBBF24.toInt())
        }
    }

    private fun startAgentService() {
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val raw = editServerUrl.text.toString().trim().ifEmpty {
            prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        }
        val (url, _) = normalizeServerUrls(raw)
        val serviceIntent = Intent(this, FleetBackgroundService::class.java).apply {
            action = "START_AGENT"
            putExtra("SERVER_URL", url)
        }

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(serviceIntent)
            } else {
                startService(serviceIntent)
            }
            updateWizardUI()
        } catch (e: Exception) {
            txtStatus.text = "Status: Error starting service: ${e.message}"
            txtStatus.setTextColor(0xFFEF4444.toInt())
        }
    }

    override fun onResume() {
        super.onResume()
        isActivityInForeground = true
        updateWizardUI()
        refreshQueuedAutomationsUI()
        promptPrerequisiteIfPending()
        if (intent?.action == "ACTION_EXECUTE_QUEUED_TASK") {
            intent?.action = null
            executeAllQueuedAutomations()
        }
    }

    override fun onPause() {
        super.onPause()
        isActivityInForeground = false
    }

    fun refreshQueuedAutomationsUI() {
        try {
            val queued = FleetBackgroundService.peekQueuedTasks(this)
            layoutQueuedList.removeAllViews()
            if (queued.isEmpty()) {
                cardQueuedAutomations.visibility = View.GONE
                return
            }

            cardQueuedAutomations.visibility = View.VISIBLE
            badgeQueuedCount.text = "${queued.size} READY"
            btnExecuteAllQueued.text = if (queued.size == 1) {
                "Start Automation Now"
            } else {
                "Run All ${queued.size} Automations"
            }

            val dp = resources.displayMetrics.density
            for (task in queued) {
                val taskId = task.optString("task_id", "")
                val platform = task.optString("platform", "social").replaceFirstChar { it.uppercase() }
                val action = task.optString("action", "post").replace("_", " ").replaceFirstChar { it.uppercase() }
                val text = task.optString("text", "").trim()
                val preview = if (text.length > 52) text.take(49) + "..." else text

                val row = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = android.view.Gravity.CENTER_VERTICAL
                    setBackgroundResource(R.drawable.bg_input_obsidian)
                    val p = (12 * dp).toInt()
                    setPadding(p, p, p, p)
                    val lp = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    lp.bottomMargin = (8 * dp).toInt()
                    layoutParams = lp
                }

                val textCol = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                        marginEnd = (8 * dp).toInt()
                    }
                }

                val titleTv = TextView(this).apply {
                    setText("$platform  -  $action")
                    setTextColor(0xFFF8FAFC.toInt())
                    textSize = 13f
                    setTypeface(null, android.graphics.Typeface.BOLD)
                }
                textCol.addView(titleTv)

                if (preview.isNotEmpty()) {
                    val subTv = TextView(this).apply {
                        setText(preview)
                        setTextColor(0xFF94A3B8.toInt())
                        textSize = 11f
                        maxLines = 1
                    }
                    textCol.addView(subTv)
                }

                val runBtn = Button(this).apply {
                    setText("Run")
                    setTextColor(0xFFFFFFFF.toInt())
                    textSize = 11f
                    isAllCaps = false
                    setTypeface(null, android.graphics.Typeface.BOLD)
                    setBackgroundResource(R.drawable.bg_btn_amber_gradient)
                    layoutParams = LinearLayout.LayoutParams((62 * dp).toInt(), (34 * dp).toInt())
                    setOnClickListener {
                        executeSingleQueuedTask(taskId)
                    }
                }

                row.addView(textCol)
                row.addView(runBtn)
                layoutQueuedList.addView(row)
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error rendering queued UI: ${e.message}")
        }
    }

    private fun executeSingleQueuedTask(taskId: String) {
        if (FleetBackgroundService.getPendingPrerequisite(this) != null) {
            promptPrerequisiteIfPending()
            return
        }
        FleetBackgroundService.autoContinueQueue = false
        val task = FleetBackgroundService.popQueuedTask(this, taskId) ?: return
        refreshQueuedAutomationsUI()
        launchServiceExecution(task)
    }

    private fun executeAllQueuedAutomations() {
        if (FleetBackgroundService.getPendingPrerequisite(this) != null) {
            promptPrerequisiteIfPending()
            return
        }
        val first = FleetBackgroundService.popQueuedTask(this, null) ?: return
        FleetBackgroundService.autoContinueQueue = FleetBackgroundService.getQueuedTaskCount(this) > 0
        refreshQueuedAutomationsUI()
        Toast.makeText(this, "Running queued automation. Leave phone unlocked to complete.", Toast.LENGTH_LONG).show()
        launchServiceExecution(first)
    }

    private fun launchServiceExecution(task: org.json.JSONObject) {
        val service = FleetBackgroundService.instance
        if (service != null) {
            service.executeQueuedTask(task)
        } else {
            startAgentService()
            android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
                FleetBackgroundService.instance?.executeQueuedTask(task)
            }, 1000)
        }
    }

    private fun checkAndExecuteQueuedTask() {
        refreshQueuedAutomationsUI()
    }
}