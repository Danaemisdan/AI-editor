package com.slumart.fleetagent

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.util.Log

object WhatsAppHelper {
    private const val TAG = "WhatsAppHelper"

    val KNOWN_WHATSAPP_PACKAGES = listOf(
        "com.whatsapp",          // Standard WhatsApp
        "com.whatsapp.w4b",      // WhatsApp Business
        "com.gbwhatsapp",        // GB WhatsApp
        "com.whatsapp.plus",     // WhatsApp Plus
        "com.yowhatsapp"         // Yo WhatsApp
    )

    /**
     * Finds the active, installed WhatsApp package on the device.
     * Evaluates standard WhatsApp first, then WhatsApp Business, then modded variants.
     */
    fun getInstalledWhatsAppPackage(context: Context): String? {
        val pm = context.packageManager

        // 1. Check known packages via getLaunchIntentForPackage
        for (pkg in KNOWN_WHATSAPP_PACKAGES) {
            try {
                if (pm.getLaunchIntentForPackage(pkg) != null) {
                    Log.i(TAG, "Found WhatsApp package via getLaunchIntentForPackage: $pkg")
                    return pkg
                }
            } catch (e: Exception) {}
        }

        // 2. Check known packages via getPackageInfo
        for (pkg in KNOWN_WHATSAPP_PACKAGES) {
            try {
                pm.getPackageInfo(pkg, 0)
                Log.i(TAG, "Found WhatsApp package via getPackageInfo: $pkg")
                return pkg
            } catch (e: Exception) {}
        }

        // 3. Query activities matching whatsapp:// scheme
        try {
            val schemeIntent = Intent(Intent.ACTION_VIEW, Uri.parse("whatsapp://send"))
            val list = pm.queryIntentActivities(schemeIntent, PackageManager.MATCH_DEFAULT_ONLY)
            for (resolveInfo in list) {
                val pkg = resolveInfo.activityInfo?.packageName
                if (pkg != null && pkg.contains("whatsapp", ignoreCase = true)) {
                    Log.i(TAG, "Found WhatsApp package via whatsapp:// query: $pkg")
                    return pkg
                }
            }
        } catch (e: Exception) {}

        // 4. Query activities matching https://api.whatsapp.com
        try {
            val webIntent = Intent(Intent.ACTION_VIEW, Uri.parse("https://api.whatsapp.com/send"))
            val list = pm.queryIntentActivities(webIntent, PackageManager.MATCH_DEFAULT_ONLY)
            for (resolveInfo in list) {
                val pkg = resolveInfo.activityInfo?.packageName
                if (pkg != null && pkg.contains("whatsapp", ignoreCase = true)) {
                    Log.i(TAG, "Found WhatsApp package via api.whatsapp.com query: $pkg")
                    return pkg
                }
            }
        } catch (e: Exception) {}

        return null
    }

    /**
     * Builds a reliable launch Intent to open WhatsApp directly on the device.
     */
    fun getLaunchIntent(context: Context): Intent? {
        val pm = context.packageManager
        val detectedPkg = getInstalledWhatsAppPackage(context)

        // Tier 1: Standard launch intent for detected package
        if (detectedPkg != null) {
            try {
                val launchIntent = pm.getLaunchIntentForPackage(detectedPkg)
                if (launchIntent != null) {
                    launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    return launchIntent
                }
            } catch (e: Exception) {}
        }

        // Tier 2: Check each package directly
        for (pkg in KNOWN_WHATSAPP_PACKAGES) {
            try {
                val intent = pm.getLaunchIntentForPackage(pkg)
                if (intent != null) {
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    return intent
                }
            } catch (e: Exception) {}
        }

        // Tier 3: Direct launcher Component
        for (pkg in listOf(detectedPkg, "com.whatsapp", "com.whatsapp.w4b").filterNotNull()) {
            val candidateComponents = listOf(
                ComponentName(pkg, "$pkg.Main"),
                ComponentName(pkg, "$pkg.HomeActivity"),
                ComponentName(pkg, "$pkg.Conversation")
            )
            for (comp in candidateComponents) {
                try {
                    val directIntent = Intent(Intent.ACTION_MAIN).apply {
                        addCategory(Intent.CATEGORY_LAUNCHER)
                        component = comp
                        flags = Intent.FLAG_ACTIVITY_NEW_TASK
                    }
                    if (directIntent.resolveActivity(pm) != null) {
                        return directIntent
                    }
                } catch (e: Exception) {}
            }
        }

        // Tier 4: Direct launcher intent with setPackage
        for (pkg in listOf(detectedPkg, "com.whatsapp", "com.whatsapp.w4b").filterNotNull()) {
            try {
                val intent = Intent(Intent.ACTION_MAIN).apply {
                    addCategory(Intent.CATEGORY_LAUNCHER)
                    setPackage(pkg)
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
                if (intent.resolveActivity(pm) != null) {
                    return intent
                }
            } catch (e: Exception) {}
        }

        // Tier 5: Generic whatsapp:// deep link intent
        try {
            val uriIntent = Intent(Intent.ACTION_VIEW, Uri.parse("whatsapp://send")).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK
            }
            if (uriIntent.resolveActivity(pm) != null) {
                return uriIntent
            }
        } catch (e: Exception) {}

        // Tier 6: Universal https://api.whatsapp.com intent
        val apiIntent = Intent(Intent.ACTION_VIEW, Uri.parse("https://api.whatsapp.com/send")).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK
        }
        if (detectedPkg != null) {
            apiIntent.setPackage(detectedPkg)
        }
        return apiIntent
    }
}
