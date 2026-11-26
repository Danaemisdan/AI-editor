package com.slumart.fleetagent

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast

class MainActivity : Activity() {

    private lateinit var editServerUrl: EditText
    private lateinit var btnEnableAccessibility: Button
    private lateinit var btnStartAgent: Button
    private lateinit var txtStatus: TextView
    private lateinit var txtDeviceId: TextView
    private lateinit var txtModelInfo: TextView

    companion object {
        const val PREFS_NAME = "SlumArtFleetPrefs"
        const val KEY_SERVER_URL = "server_url"
        const val DEFAULT_SERVER_URL = "wss://communication-implies-bumper-mapping.trycloudflare.com"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        editServerUrl = findViewById(R.id.editServerUrl)
        btnEnableAccessibility = findViewById(R.id.btnEnableAccessibility)
        btnStartAgent = findViewById(R.id.btnStartAgent)
        txtStatus = findViewById(R.id.txtStatus)
        txtDeviceId = findViewById(R.id.txtDeviceId)
        txtModelInfo = findViewById(R.id.txtModelInfo)

        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val savedUrl = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        editServerUrl.setText(savedUrl)

        val androidId = Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: "phone_${System.currentTimeMillis()}"
        txtDeviceId.text = "Device ID: $androidId"
        txtModelInfo.text = "Hardware: ${Build.MANUFACTURER} ${Build.MODEL} (Android ${Build.VERSION.RELEASE})"

        btnEnableAccessibility.setOnClickListener {
            val intent = Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
            startActivity(intent)
            Toast.makeText(this, "Turn ON 'SlumArt Fleet Agent' under Installed Services", Toast.LENGTH_LONG).show()
        }

        btnStartAgent.setOnClickListener {
            startAgentService()
        }

        // Request contacts & notifications permissions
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

        // Auto-connect on startup
        startAgentService()
    }

    private fun startAgentService() {
        var url = editServerUrl.text.toString().trim()
        if (url.isEmpty()) {
            url = DEFAULT_SERVER_URL
            editServerUrl.setText(url)
        }

        if (!url.startsWith("ws://") && !url.startsWith("wss://")) {
            url = "ws://$url"
            editServerUrl.setText(url)
        }

        getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_SERVER_URL, url)
            .apply()

        val serviceIntent = Intent(this, FleetBackgroundService::class.java).apply {
            putExtra("SERVER_URL", url)
        }

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(serviceIntent)
            } else {
                startService(serviceIntent)
            }
            updateStatusText()
        } catch (e: Exception) {
            txtStatus.text = "Status: Error starting service: ${e.message}"
            txtStatus.setTextColor(0xFFEF4444.toInt())
        }
    }

    private fun updateStatusText() {
        val a11yActive = FleetAccessibilityService.isServiceRunning
        if (a11yActive) {
            txtStatus.text = "Status: 100% Autonomous Zero-Human Mode Active"
            txtStatus.setTextColor(0xFF34D399.toInt())
            btnEnableAccessibility.text = "Auto-Touch Engine: Active"
            btnEnableAccessibility.setBackgroundColor(0xFF10B981.toInt())
        } else {
            txtStatus.text = "Status: Connected / Enable Auto-Touch for Zero-Click Send"
            txtStatus.setTextColor(0xFFFBBF24.toInt())
            btnEnableAccessibility.text = "1. Enable Auto-Clicker in Settings"
            btnEnableAccessibility.setBackgroundColor(0xFF2563EB.toInt())
        }
    }

    override fun onResume() {
        super.onResume()
        updateStatusText()
    }
}
