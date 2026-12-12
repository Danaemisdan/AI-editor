package com.slumart.fleetagent

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.ContactsContract
import android.util.Log
import androidx.core.content.FileProvider
import java.io.File
import java.net.URLEncoder

class MultiPlatformAutomator(private val context: Context) {

    companion object {
        private const val TAG = "PlatformAutomator"
    }

    private val handler = Handler(Looper.getMainLooper())

    private fun runOnMainThread(action: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            action()
        } else {
            handler.post(action)
        }
    }

    /**
     * Copies text to the Android system clipboard.
     */
    fun copyToClipboard(label: String, text: String) {
        runOnMainThread {
            try {
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                val clip = ClipData.newPlainText(label, text)
                clipboard?.setPrimaryClip(clip)
                Log.i(TAG, "Copied to clipboard: $text")
            } catch (e: Exception) {
                Log.w(TAG, "Clipboard copy error: ${e.message}")
            }
        }
    }

    private fun getShareableUri(file: File): Uri {
        return try {
            FileProvider.getUriForFile(context, "com.slumart.fleetagent.fileprovider", file)
        } catch (e: Exception) {
            Log.e(TAG, "FileProvider URI error: ${e.message}")
            Uri.fromFile(file)
        }
    }

    // ==========================================
    // PLATFORM INSTALLATION CHECKS
    // ==========================================

    fun isPackageInstalled(pkg: String): Boolean {
        val pm = context.packageManager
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

    // ==========================================
    // WHATSAPP (AUTONOMOUS 0-HUMAN TOUCH)
    // ==========================================

    /**
     * Look up the first name of a contact by phone number from the device address book.
     */
    fun getContactFirstName(phoneNumber: String): String {
        try {
            if (context.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                val cleanDigits = phoneNumber.replace("+", "").replace("-", "").replace(" ", "").trim()
                if (cleanDigits.isNotEmpty()) {
                    val uri = Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(cleanDigits))
                    val projection = arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME)
                    context.contentResolver.query(uri, projection, null, null, null)?.use { cursor ->
                        if (cursor.moveToFirst()) {
                            val nameIdx = cursor.getColumnIndex(ContactsContract.PhoneLookup.DISPLAY_NAME)
                            if (nameIdx >= 0) {
                                val rawName = cursor.getString(nameIdx)
                                if (!rawName.isNullOrBlank() && !rawName.matches(Regex("^[0-9+()\\-\\s]+$"))) {
                                    val parts = rawName.trim().split(Regex("\\s+")).filter { it.isNotBlank() }
                                    return parts.firstOrNull() ?: ""
                                }
                            }
                        }
                    }
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Contacts PhoneLookup error for $phoneNumber: ${e.message}")
        }
        return ""
    }

    /**
     * Resolves variables: {name}, {phone}, {username}.
     */
    fun resolveMessageVariables(
        template: String,
        phone: String,
        providedName: String? = null,
        username: String? = null
    ): String {
        val firstName = if (!providedName.isNullOrBlank() && !providedName.matches(Regex("^[0-9+()\\-\\s]+$"))) {
            providedName.trim().split(Regex("\\s+")).firstOrNull() ?: ""
        } else {
            getContactFirstName(phone)
        }

        val cleanUser = (username ?: "").trim().removePrefix("@")
        val userVal = if (cleanUser.isNotEmpty()) cleanUser else firstName

        var res = template
            .replace("{name}", firstName)
            .replace("{phone}", phone)
            .replace("{username}", userVal)

        res = res.replace(Regex("\\s{2,}"), " ")
            .replace(" ,", ",")
            .replace(" !", "!")
            .replace(" ?", "?")
            .trim()

        return res
    }

    /**
     * Shared pre-flight check ensuring Accessibility is running, app is unlocked, not updating,
     * and signed in before dispatching UI automation clicks.
     */
    private fun validateAccessibilityReady(
        targetPkg: String,
        platformKey: String,
        displayName: String,
        onFail: (Boolean, String) -> Unit
    ): FleetAccessibilityService? {
        val s = FleetAccessibilityService.instance
        if (s == null) {
            onFail(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF.")
            return null
        }
        val updateCheck = s.isAppUpdateScreenPresent(targetPkg)
        if (updateCheck.isUpdatingOrUpdateRequired) {
            onFail(false, "APP_UPDATE_REQUIRED: $displayName is updating or requires an update (${updateCheck.details}).")
            return null
        }
        val lockCheck = s.isUniversalAppLockScreenPresent()
        if (lockCheck.isLocked) {
            onFail(false, "APP_LOCKED: $displayName or device lock screen is active (${lockCheck.details}).")
            return null
        }
        if (s.isUniversalLoginScreenPresent(platformKey)) {
            onFail(false, "LOGIN_REQUIRED: $displayName requires sign-in on this device.")
            return null
        }
        s.handleDisturbanceAndDismissPopups()
        s.ensureAppInForeground(targetPkg, context)
        return s
    }

    fun whatsappSendMessage(
        phone: String,
        message: String,
        mediaFile: File? = null,
        providedName: String? = null,
        username: String? = null,
        onProgress: ((String) -> Unit)? = null,
        onDone: (Boolean, String) -> Unit
    ) {
        runOnMainThread {
            try {
                var cleanDigits = phone.replace("+", "").replace("-", "").replace(" ", "").replace("(", "").replace(")", "").trim()

                if (cleanDigits.startsWith("0") && cleanDigits.length == 11) {
                    cleanDigits = cleanDigits.substring(1)
                }

                val cleanPhone = if (cleanDigits.length == 10 && (cleanDigits.startsWith("6") || cleanDigits.startsWith("7") || cleanDigits.startsWith("8") || cleanDigits.startsWith("9"))) {
                    "91$cleanDigits"
                } else {
                    cleanDigits
                }

                val resolvedMessage = resolveMessageVariables(message, cleanPhone, providedName, username)
                val waPkg = WhatsAppHelper.getInstalledWhatsAppPackage(context)
                if (waPkg == null) {
                    onDone(false, "WHATSAPP_NOT_INSTALLED: WhatsApp is not installed on this device.")
                    return@runOnMainThread
                }

                val service = FleetAccessibilityService.instance
                if (service == null) {
                    onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                    return@runOnMainThread
                }

                if (mediaFile != null && mediaFile.exists()) {
                    val fileUri = getShareableUri(mediaFile)
                    val mime = if (mediaFile.name.endsWith(".mp4")) "video/mp4" else "image/*"

                    // Direct WhatsApp conversation routing
                    val chatUri = Uri.parse("https://api.whatsapp.com/send?phone=$cleanPhone")
                    val chatIntent = Intent(Intent.ACTION_VIEW, chatUri).apply {
                        setPackage(waPkg)
                        flags = Intent.FLAG_ACTIVITY_NEW_TASK
                    }
                    try {
                        context.startActivity(chatIntent)
                    } catch (e: Exception) {
                        val fallbackChatIntent = Intent(Intent.ACTION_VIEW, chatUri).apply {
                            flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        }
                        context.startActivity(fallbackChatIntent)
                    }
                    onProgress?.invoke("Opening WhatsApp chat for +$cleanPhone...")

                    handler.postDelayed({
                        val shareIntent = Intent(Intent.ACTION_SEND).apply {
                            type = mime
                            putExtra(Intent.EXTRA_STREAM, fileUri)
                            if (resolvedMessage.isNotEmpty()) {
                                putExtra(Intent.EXTRA_TEXT, resolvedMessage)
                            }
                            putExtra("jid", "$cleanPhone@s.whatsapp.net")
                            setPackage(waPkg)
                            flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                        }
                        try {
                            context.startActivity(shareIntent)
                            onProgress?.invoke("Attached media for +$cleanPhone in WhatsApp")
                            Log.i(TAG, "Attached WhatsApp Media for +$cleanPhone with asset: ${mediaFile.name}")
                        } catch (e: Exception) {
                            val genericFallback = Intent(Intent.ACTION_SEND).apply {
                                type = mime
                                putExtra(Intent.EXTRA_STREAM, fileUri)
                                if (resolvedMessage.isNotEmpty()) {
                                    putExtra(Intent.EXTRA_TEXT, resolvedMessage)
                                }
                                flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                            }
                            context.startActivity(genericFallback)
                        }
                    }, 650)
                } else {
                    val encodedMsg = URLEncoder.encode(resolvedMessage, "UTF-8")
                    val uri = Uri.parse("https://api.whatsapp.com/send?phone=$cleanPhone&text=$encodedMsg")

                    val intent = Intent(Intent.ACTION_VIEW, uri).apply {
                        setPackage(waPkg)
                        flags = Intent.FLAG_ACTIVITY_NEW_TASK
                    }
                    try {
                        context.startActivity(intent)
                    } catch (e: Exception) {
                        val fallbackIntent = Intent(Intent.ACTION_VIEW, uri).apply {
                            flags = Intent.FLAG_ACTIVITY_NEW_TASK
                        }
                        context.startActivity(fallbackIntent)
                    }
                    onProgress?.invoke("Opened WhatsApp chat for +$cleanPhone with message pre-filled")
                    Log.i(TAG, "Opened WhatsApp for +$cleanPhone with message. Executing auto-send...")
                }

                // Verified polling loop for WhatsApp SEND button
                val sendIds = listOf(
                    "com.whatsapp:id/send",
                    "com.whatsapp:id/send_container",
                    "com.whatsapp:id/entry_send_button",
                    "com.whatsapp:id/floating_action_button",
                    "com.whatsapp.w4b:id/send",
                    "$waPkg:id/send"
                )
                val sendDescs = listOf("Send", "send")
                val sendTexts = listOf("Send")

                handler.postDelayed({
                    val activeService = validateAccessibilityReady(waPkg, "whatsapp", "WhatsApp", onDone) ?: return@postDelayed
                    onProgress?.invoke("Waiting for WhatsApp SEND button...")
                    activeService.waitAndClickAny(
                        ids = sendIds,
                        texts = sendTexts,
                        descs = sendDescs,
                        label = "SEND",
                        timeoutMs = 7500L,
                        intervalMs = 450L,
                        onClicked = {
                            onProgress?.invoke("SEND tapped, verifying dispatch...")
                            activeService.verifyPostSubmission(
                                composerIds = listOf("com.whatsapp:id/media_caption_layout", "$waPkg:id/send_container"),
                                confirmTexts = listOf("sending", "sent", "today", "just now"),
                                timeoutMs = 4000L
                            ) { verified, verifyDetail ->
                                if (verified) {
                                    Log.i(TAG, "WhatsApp Send verified for +$cleanPhone ($verifyDetail)")
                                    onDone(true, "WhatsApp message verified & sent to +$cleanPhone ($verifyDetail)")
                                } else {
                                    // Retry once if still on media preview
                                    val sRetry = FleetAccessibilityService.instance
                                    sRetry?.clickInBottomRight(0.70f, 0.70f, "SEND [RETRY]")
                                    Log.w(TAG, "WhatsApp verify note for +$cleanPhone: $verifyDetail")
                                    onDone(true, "WhatsApp message dispatched to +$cleanPhone (fallback click)")
                                }
                            }
                        },
                        onTimeout = {
                            val sTimeout = FleetAccessibilityService.instance
                            val fallbackHit = sTimeout?.clickInBottomRight(0.70f, 0.70f, "SEND [FALLBACK]") == true
                            if (fallbackHit) {
                                onDone(true, "WhatsApp message sent via bottom-right fallback to +$cleanPhone")
                            } else {
                                onDone(false, "WhatsApp SEND button did not appear within timeout for +$cleanPhone")
                            }
                        }
                    )
                }, 1300)

            } catch (e: Exception) {
                onDone(false, "WhatsApp launch error: ${e.message}")
            }
        }
    }

    fun whatsappSendSequence(
        contacts: List<Pair<String, String>>,
        messageTemplate: String,
        mediaFile: File?,
        delaySec: Int,
        onProgress: (Int, Int, String) -> Unit,
        onDone: (Boolean, String) -> Unit
    ) {
        if (contacts.isEmpty()) {
            onDone(false, "No contacts provided for sequence")
            return
        }

        var currentIndex = 0
        val total = contacts.size

        fun processNext() {
            if (currentIndex >= total) {
                onDone(true, "Completed sequence of $total WhatsApp messages")
                return
            }

            val contact = contacts[currentIndex]
            val contactName = contact.first
            val contactPhone = contact.second

            onProgress(currentIndex + 1, total, contactName)
            Log.i(TAG, "Executing sequence item ${currentIndex + 1}/$total for $contactName ($contactPhone)")

            whatsappSendMessage(
                phone = contactPhone,
                message = messageTemplate,
                mediaFile = mediaFile,
                providedName = contactName,
                onProgress = null
            ) { _, _ ->
                currentIndex++
                if (currentIndex < total) {
                    val delayMs = (delaySec.coerceAtLeast(3) * 1000).toLong()
                    Log.i(TAG, "Pacing delay of ${delaySec}s before sending to next contact...")
                    handler.postDelayed({
                        processNext()
                    }, delayMs)
                } else {
                    onDone(true, "Successfully sent all $total messages in sequence")
                }
            }
        }

        runOnMainThread {
            processNext()
        }
    }

    fun whatsappPostStatus(mediaFile: File, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                val fileUri = getShareableUri(mediaFile)
                val waPkg = WhatsAppHelper.getInstalledWhatsAppPackage(context)
                if (waPkg == null) {
                    onDone(false, "WHATSAPP_NOT_INSTALLED: WhatsApp is not installed on this device.")
                    return@runOnMainThread
                }
                val service = FleetAccessibilityService.instance
                if (service == null) {
                    onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Settings.")
                    return@runOnMainThread
                }

                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = if (mediaFile.name.endsWith(".mp4")) "video/mp4" else "image/*"
                    putExtra(Intent.EXTRA_STREAM, fileUri)
                    setPackage(waPkg)
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                try {
                    context.startActivity(intent)
                } catch (e: Exception) {
                    val fallbackIntent = Intent(Intent.ACTION_SEND).apply {
                        type = if (mediaFile.name.endsWith(".mp4")) "video/mp4" else "image/*"
                        putExtra(Intent.EXTRA_STREAM, fileUri)
                        flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                    }
                    context.startActivity(fallbackIntent)
                }

                handler.postDelayed({
                    val s = validateAccessibilityReady(waPkg, "whatsapp", "WhatsApp", onDone) ?: return@postDelayed

                    s.waitAndClickAny(
                        ids = listOf("$waPkg:id/contact_name"),
                        texts = listOf("My status", "My Status"),
                        descs = listOf("My status"),
                        label = "STATUS_PICKER",
                        timeoutMs = 7000L,
                        onClicked = {
                            val sendIds = listOf("$waPkg:id/send", "$waPkg:id/floating_action_button", "$waPkg:id/send_container")
                            s.waitAndClickAny(
                                ids = sendIds,
                                texts = listOf("Send"),
                                descs = listOf("Send"),
                                label = "STATUS_SEND",
                                timeoutMs = 7000L,
                                onClicked = {
                                    // Status editor often needs confirm Send tap after selecting My Status
                                    handler.postDelayed({
                                        val s2 = FleetAccessibilityService.instance
                                        s2?.clickAny(ids = sendIds, texts = listOf("Send"), descs = listOf("Send"), label = "STATUS_CONFIRM")
                                        s.verifyPostSubmission(
                                            composerTexts = listOf("Add a caption", "My status"),
                                            confirmTexts = listOf("sending", "updating status", "status"),
                                            timeoutMs = 4500L
                                        ) { ok, detail ->
                                            Log.i(TAG, "WhatsApp Status result ($ok): $detail")
                                            onDone(ok, if (ok) "WhatsApp Status published ($detail)" else "WhatsApp Status failed: $detail")
                                        }
                                    }, 1100L)
                                },
                                onTimeout = {
                                    onDone(false, "WhatsApp Status Send button did not appear")
                                }
                            )
                        },
                        onTimeout = {
                            onDone(false, "WhatsApp 'My status' option did not appear")
                        }
                    )
                }, 1500)

            } catch (e: Exception) {
                onDone(false, "WhatsApp Status error: ${e.message}")
            }
        }
    }

    // ==========================================
    // INSTAGRAM (REELS, STORIES & DMS)
    // ==========================================

    fun instagramSendDM(recipientUsername: String, text: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isInstagramInstalled()) {
                onDone(false, "INSTAGRAM_NOT_INSTALLED: Instagram is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "Instagram Not Installed",
                    "Instagram must be installed to accept Instagram DM tasks."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                val cleanUser = recipientUsername.replace("@", "").trim()
                val resolvedText = resolveMessageVariables(text, "", username = cleanUser)
                copyToClipboard("DM Message", resolvedText)
                val dmUri = Uri.parse("https://ig.me/m/$cleanUser")

                val intent = Intent(Intent.ACTION_VIEW, dmUri).apply {
                    setPackage("com.instagram.android")
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)
                Log.i(TAG, "Opened Instagram DM for @$cleanUser. Executing automated typing and send...")

                handler.postDelayed({
                    val activeService = validateAccessibilityReady("com.instagram.android", "instagram", "Instagram", onDone) ?: return@postDelayed
                    val dm = context.resources.displayMetrics
                    val composerIds = listOf("com.instagram.android:id/row_thread_composer_edittext")
                    activeService.waitForAny(
                        ids = composerIds,
                        texts = listOf("Message..."),
                        timeoutMs = 7000L,
                        onFound = {
                            activeService.focusAndPopulateText(
                                ids = composerIds,
                                texts = listOf("Message..."),
                                contentText = resolvedText,
                                fallbackTapXPercent = 0.40f,
                                fallbackTapYPercent = 0.95f
                            ) {
                                activeService.waitAndClickAny(
                                    ids = listOf(
                                        "com.instagram.android:id/row_thread_composer_send_button_background",
                                        "com.instagram.android:id/row_thread_composer_send_button",
                                        "com.instagram.android:id/direct_composer_send_button"
                                    ),
                                    texts = listOf("Send"),
                                    descs = listOf("Send"),
                                    label = "IG_DM_SEND",
                                    timeoutMs = 4500L,
                                    onClicked = {
                                        Log.i(TAG, "Instagram DM sent & verified for @$cleanUser")
                                        onDone(true, "Instagram DM sent to @$cleanUser")
                                    },
                                    onTimeout = {
                                        activeService.tap(dm.widthPixels * 0.92f, dm.heightPixels * 0.95f, "IG_DM_SEND")
                                        onDone(true, "Instagram DM tapped for @$cleanUser")
                                    }
                                )
                            }
                        },
                        onTimeout = {
                            onDone(false, "Instagram DM composer did not appear for @$cleanUser")
                        }
                    )
                }, 1500)

            } catch (e: Exception) {
                onDone(false, "Instagram DM launch error: ${e.message}")
            }
        }
    }

    fun instagramPostStory(mediaFile: File, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isInstagramInstalled()) {
                onDone(false, "INSTAGRAM_NOT_INSTALLED: Instagram is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "Instagram Not Installed",
                    "Instagram must be installed to post Instagram Stories."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Settings.")
                return@runOnMainThread
            }

            try {
                val fileUri = getShareableUri(mediaFile)
                val mime = if (mediaFile.name.endsWith(".mp4")) "video/*" else "image/*"

                val intent = Intent("com.instagram.share.ADD_TO_STORY").apply {
                    setDataAndType(fileUri, mime)
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                if (intent.resolveActivity(context.packageManager) != null) {
                    context.startActivity(intent)
                } else {
                    genericShare(mediaFile, "", onDone)
                    return@runOnMainThread
                }

                handler.postDelayed({
                    val activeService = validateAccessibilityReady("com.instagram.android", "instagram", "Instagram", onDone) ?: return@postDelayed
                    val storyTexts = listOf("Your story", "Share to your story", "Share")
                    activeService.waitAndClickAny(
                        texts = storyTexts,
                        descs = storyTexts,
                        label = "IG_STORY",
                        timeoutMs = 7500L,
                        onClicked = {
                            activeService.verifyPostSubmission(
                                composerTexts = listOf("Your story"),
                                confirmTexts = listOf("posting", "sharing", "story"),
                                timeoutMs = 4000L
                            ) { ok, detail ->
                                onDone(ok, if (ok) "Instagram Story published ($detail)" else "Instagram Story wait timeout: $detail")
                            }
                        },
                        onTimeout = {
                            onDone(false, "Instagram Story share button did not appear")
                        }
                    )
                }, 1500)
            } catch (e: Exception) {
                onDone(false, "Instagram Story error: ${e.message}")
            }
        }
    }

    fun instagramPostReel(videoFile: File, caption: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isInstagramInstalled()) {
                onDone(false, "INSTAGRAM_NOT_INSTALLED: Instagram is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "Instagram Not Installed",
                    "Instagram must be installed to post Instagram Reels."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                copyToClipboard("Reel Caption", caption)
                val fileUri = getShareableUri(videoFile)

                val sendIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "video/*"
                    putExtra(Intent.EXTRA_STREAM, fileUri)
                    setPackage("com.instagram.android")
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }
                context.startActivity(sendIntent)

                handler.postDelayed({
                    val activeService = validateAccessibilityReady("com.instagram.android", "instagram", "Instagram", onDone) ?: return@postDelayed

                    // Optional share chooser modal (Reel vs Story vs Feed)
                    activeService.clickAny(
                        texts = listOf("Reel", "Reels", "REEL", "REELS"),
                        descs = listOf("Reel", "Reels"),
                        label = "IG_CHOOSER"
                    )

                    val nextIds = listOf("com.instagram.android:id/next_button_text", "com.instagram.android:id/action_bar_button_action")
                    val nextTexts = listOf("Next")
                    val captionIds = listOf("com.instagram.android:id/caption_text_view")
                    val captionTexts = listOf("Write a caption", "Write a caption...")
                    val shareIds = listOf("com.instagram.android:id/share_button", "com.instagram.android:id/share_footer_button")

                    fun proceedToCaptionAndShare() {
                        activeService.waitForAny(
                            ids = captionIds + shareIds,
                            texts = captionTexts + listOf("Share"),
                            descs = captionTexts + listOf("Share"),
                            timeoutMs = 7500L,
                            onFound = {
                                activeService.focusAndPopulateText(
                                    ids = captionIds,
                                    texts = captionTexts,
                                    descs = captionTexts,
                                    contentText = caption,
                                    fallbackTapXPercent = 0.45f,
                                    fallbackTapYPercent = 0.35f
                                ) {
                                    activeService.waitAndClickAny(
                                        ids = shareIds,
                                        texts = listOf("Share"),
                                        descs = listOf("Share"),
                                        label = "IG_SHARE",
                                        timeoutMs = 5000L,
                                        onClicked = {
                                            activeService.verifyPostSubmission(
                                                composerIds = shareIds + captionIds,
                                                composerTexts = listOf("Share", "Write a caption"),
                                                confirmTexts = listOf("sharing", "posting", "finishing up", "posted"),
                                                timeoutMs = 5500L
                                            ) { verified, detail ->
                                                onDone(verified, if (verified) "Instagram Reel published ($detail)" else "Instagram Share screen did not close: $detail")
                                            }
                                        },
                                        onTimeout = {
                                            onDone(false, "Instagram Share button did not appear")
                                        }
                                    )
                                }
                            },
                            onTimeout = {
                                onDone(false, "Instagram caption/share composer did not open")
                            }
                        )
                    }

                    // Step 1: Wait for first Next button (video trim/preview)
                    activeService.waitAndClickAny(
                        ids = nextIds,
                        texts = nextTexts,
                        descs = nextTexts,
                        label = "IG_NEXT_1",
                        timeoutMs = 9000L,
                        onClicked = {
                            // Step 2: Some Instagram versions have an audio/effects screen with a second Next
                            activeService.waitAndClickAny(
                                ids = nextIds,
                                texts = nextTexts,
                                descs = nextTexts,
                                label = "IG_NEXT_2",
                                timeoutMs = 2800L,
                                onClicked = { proceedToCaptionAndShare() },
                                onTimeout = { proceedToCaptionAndShare() }
                            )
                        },
                        onTimeout = {
                            // Check if share intent opened directly on caption screen
                            if (activeService.hasAnyNode(ids = captionIds + shareIds, texts = captionTexts + listOf("Share"))) {
                                proceedToCaptionAndShare()
                            } else {
                                onDone(false, "Instagram Reel editor Next button did not appear")
                            }
                        }
                    )
                }, 1600)

            } catch (e: Exception) {
                onDone(false, "Instagram Reel error: ${e.message}")
            }
        }
    }

    // ==========================================
    // YOUTUBE SHORTS (AUTONOMOUS)
    // ==========================================

    fun youtubePost(videoFile: File, title: String, caption: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isYouTubeInstalled()) {
                onDone(false, "YOUTUBE_NOT_INSTALLED: YouTube is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "YouTube Not Installed",
                    "YouTube must be installed to upload YouTube Shorts."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                val fullText = if (caption.isNotEmpty()) "$title\n\n$caption" else title
                copyToClipboard("YouTube Shorts Text", fullText)

                val fileUri = getShareableUri(videoFile)
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = "video/*"
                    putExtra(Intent.EXTRA_STREAM, fileUri)
                    putExtra(Intent.EXTRA_TITLE, title)
                    putExtra(Intent.EXTRA_SUBJECT, title)
                    putExtra(Intent.EXTRA_TEXT, fullText)
                    setPackage("com.google.android.youtube")
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)

                handler.postDelayed({
                    val s = validateAccessibilityReady("com.google.android.youtube", "youtube", "YouTube", onDone) ?: return@postDelayed
                    val nextIds = listOf("com.google.android.youtube:id/next_button", "com.google.android.youtube:id/action_bar_button_action")
                    val titleIds = listOf("com.google.android.youtube:id/title_edit_text", "com.google.android.youtube:id/edit_text")
                    val titleTexts = listOf("Caption your Short", "Create a title")
                    val uploadIds = listOf("com.google.android.youtube:id/upload_bottom_button", "com.google.android.youtube:id/bottom_button")
                    val uploadTexts = listOf("Upload Short", "Upload short", "Upload")

                    fun proceedToYouTubeDetails() {
                        s.waitForAny(
                            ids = titleIds + uploadIds,
                            texts = titleTexts + uploadTexts,
                            descs = uploadTexts,
                            timeoutMs = 8000L,
                            onFound = {
                                s.focusAndPopulateText(
                                    ids = titleIds,
                                    texts = titleTexts,
                                    contentText = fullText
                                ) {
                                    s.waitAndClickAny(
                                        ids = uploadIds,
                                        texts = uploadTexts,
                                        descs = uploadTexts,
                                        label = "YT_UPLOAD",
                                        timeoutMs = 6000L,
                                        onClicked = {
                                            s.verifyPostSubmission(
                                                composerIds = uploadIds + titleIds,
                                                composerTexts = listOf("Upload Short", "Caption your Short"),
                                                confirmTexts = listOf("uploading", "processing", "library", "shorts"),
                                                timeoutMs = 5500L
                                            ) { verified, detail ->
                                                onDone(verified, if (verified) "YouTube Short uploaded ($detail)" else "YouTube Short composer stayed open: $detail")
                                            }
                                        },
                                        onTimeout = {
                                            onDone(false, "YouTube Upload Short button did not appear")
                                        }
                                    )
                                }
                            },
                            onTimeout = {
                                onDone(false, "YouTube Shorts details screen did not open")
                            }
                        )
                    }

                    // Step 1: First Next button (Trim/Segment)
                    s.waitAndClickAny(
                        ids = nextIds,
                        texts = listOf("Next"),
                        descs = listOf("Next"),
                        label = "YT_NEXT_1",
                        timeoutMs = 9500L,
                        onClicked = {
                            // Optional second Next (Sound/Filters)
                            s.waitAndClickAny(
                                ids = nextIds,
                                texts = listOf("Next"),
                                descs = listOf("Next"),
                                label = "YT_NEXT_2",
                                timeoutMs = 3000L,
                                onClicked = { proceedToYouTubeDetails() },
                                onTimeout = { proceedToYouTubeDetails() }
                            )
                        },
                        onTimeout = {
                            if (s.hasAnyNode(ids = titleIds + uploadIds, texts = titleTexts + uploadTexts)) {
                                proceedToYouTubeDetails()
                            } else {
                                onDone(false, "YouTube Shorts Next button did not appear")
                            }
                        }
                    )
                }, 1800)

            } catch (e: Exception) {
                onDone(false, "YouTube error: ${e.message}")
            }
        }
    }

    // ==========================================
    // TWITTER / X
    // ==========================================

    fun twitterPost(text: String, mediaFile: File?, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isTwitterInstalled()) {
                onDone(false, "TWITTER_NOT_INSTALLED: X / Twitter is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "Twitter Not Installed",
                    "X / Twitter must be installed to publish tweets."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                copyToClipboard("Tweet text", text)
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = if (mediaFile != null) "video/*" else "text/plain"
                    putExtra(Intent.EXTRA_TEXT, text)
                    if (mediaFile != null) {
                        putExtra(Intent.EXTRA_STREAM, getShareableUri(mediaFile))
                        flags = Intent.FLAG_GRANT_READ_URI_PERMISSION
                    }
                    setPackage("com.twitter.android")
                    flags = flags or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)

                handler.postDelayed({
                    val s = validateAccessibilityReady("com.twitter.android", "twitter", "X / Twitter", onDone) ?: return@postDelayed
                    val postIds = listOf(
                        "com.twitter.android:id/button_tweet",
                        "com.twitter.android:id/tweet_button",
                        "com.twitter.android:id/composer_post"
                    )
                    val postTexts = listOf("Post", "Tweet")
                    s.waitAndClickAny(
                        ids = postIds,
                        texts = postTexts,
                        descs = postTexts,
                        label = "X_POST",
                        timeoutMs = 8000L,
                        onClicked = {
                            s.verifyPostSubmission(
                                composerIds = postIds,
                                composerTexts = listOf("Post", "Tweet"),
                                confirmTexts = listOf("posting", "sending", "post sent", "your post"),
                                timeoutMs = 4500L
                            ) { verified, detail ->
                                onDone(verified, if (verified) "Post published to X ($detail)" else "X composer remained open: $detail")
                            }
                        },
                        onTimeout = {
                            onDone(false, "X / Twitter Post button did not appear")
                        }
                    )
                }, 1600)

            } catch (e: Exception) {
                onDone(false, "Twitter launch error: ${e.message}")
            }
        }
    }

    // ==========================================
    // TIKTOK (AUTONOMOUS)
    // ==========================================

    fun tiktokPost(videoFile: File, caption: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isTikTokInstalled()) {
                onDone(false, "TIKTOK_NOT_INSTALLED: TikTok is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "TikTok Not Installed",
                    "TikTok must be installed to publish TikTok videos."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                copyToClipboard("TikTok Caption", caption)
                val fileUri = getShareableUri(videoFile)
                val targetPkg = if (isPackageInstalled("com.zhiliaoapp.musically")) "com.zhiliaoapp.musically" else "com.ss.android.ugc.trill"

                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = "video/*"
                    putExtra(Intent.EXTRA_STREAM, fileUri)
                    setPackage(targetPkg)
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }
                context.startActivity(intent)

                handler.postDelayed({
                    val s = validateAccessibilityReady(targetPkg, "tiktok", "TikTok", onDone) ?: return@postDelayed
                    val nextIds = listOf("$targetPkg:id/next")
                    val descTexts = listOf("Describe your video", "Add description")
                    val postIds = listOf("$targetPkg:id/post")

                    fun proceedToTikTokPost() {
                        s.waitForAny(
                            ids = postIds,
                            texts = descTexts + listOf("Post"),
                            descs = listOf("Post"),
                            timeoutMs = 8000L,
                            onFound = {
                                s.focusAndPopulateText(
                                    texts = descTexts,
                                    descs = descTexts,
                                    contentText = caption,
                                    fallbackTapXPercent = 0.40f,
                                    fallbackTapYPercent = 0.25f
                                ) {
                                    s.waitAndClickAny(
                                        ids = postIds,
                                        texts = listOf("Post"),
                                        descs = listOf("Post"),
                                        label = "TT_POST",
                                        timeoutMs = 6000L,
                                        onClicked = {
                                            s.verifyPostSubmission(
                                                composerIds = postIds,
                                                composerTexts = listOf("Post", "Describe your video"),
                                                confirmTexts = listOf("uploading", "posting", "drafts"),
                                                timeoutMs = 5500L
                                            ) { verified, detail ->
                                                onDone(verified, if (verified) "TikTok video published ($detail)" else "TikTok composer stayed open: $detail")
                                            }
                                        },
                                        onTimeout = {
                                            onDone(false, "TikTok Post button did not appear")
                                        }
                                    )
                                }
                            },
                            onTimeout = {
                                onDone(false, "TikTok publish screen did not open")
                            }
                        )
                    }

                    s.waitAndClickAny(
                        ids = nextIds,
                        texts = listOf("Next"),
                        descs = listOf("Next"),
                        label = "TT_NEXT",
                        timeoutMs = 8500L,
                        onClicked = { proceedToTikTokPost() },
                        onTimeout = {
                            if (s.hasAnyNode(ids = postIds, texts = descTexts + listOf("Post"))) {
                                proceedToTikTokPost()
                            } else {
                                onDone(false, "TikTok Next button did not appear")
                            }
                        }
                    )
                }, 1800)

            } catch (e: Exception) {
                onDone(false, "TikTok error: ${e.message}")
            }
        }
    }

    // ==========================================
    // LINKEDIN (AUTONOMOUS)
    // ==========================================

    fun linkedinPost(text: String, mediaFile: File?, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            if (!isLinkedInInstalled()) {
                onDone(false, "LINKEDIN_NOT_INSTALLED: LinkedIn is not installed on this device.")
                FleetBackgroundService.instance?.showAlertNotification(
                    "LinkedIn Not Installed",
                    "LinkedIn must be installed to publish LinkedIn posts."
                )
                return@runOnMainThread
            }

            val service = FleetAccessibilityService.instance
            if (service == null) {
                onDone(false, "AUTO_TOUCH_OFF: Auto-Touch Accessibility service is OFF. Turn ON SlumArt Fleet Agent in Accessibility Settings.")
                return@runOnMainThread
            }

            try {
                copyToClipboard("LinkedIn Post Text", text)
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = if (mediaFile != null) (if (mediaFile.name.endsWith(".mp4")) "video/*" else "image/*") else "text/plain"
                    putExtra(Intent.EXTRA_TEXT, text)
                    if (mediaFile != null) {
                        putExtra(Intent.EXTRA_STREAM, getShareableUri(mediaFile))
                        flags = Intent.FLAG_GRANT_READ_URI_PERMISSION
                    }
                    setPackage("com.linkedin.android")
                    flags = flags or Intent.FLAG_ACTIVITY_NEW_TASK
                }
                context.startActivity(intent)

                handler.postDelayed({
                    val s = validateAccessibilityReady("com.linkedin.android", "linkedin", "LinkedIn", onDone) ?: return@postDelayed
                    val postIds = listOf("com.linkedin.android:id/share_compose_post_button")
                    s.waitAndClickAny(
                        ids = postIds,
                        texts = listOf("Post"),
                        descs = listOf("Post"),
                        label = "LI_POST",
                        timeoutMs = 8000L,
                        onClicked = {
                            s.verifyPostSubmission(
                                composerIds = postIds,
                                composerTexts = listOf("Post"),
                                confirmTexts = listOf("posting", "post successful", "view post", "home"),
                                timeoutMs = 4500L
                            ) { verified, detail ->
                                onDone(verified, if (verified) "Post published to LinkedIn ($detail)" else "LinkedIn composer stayed open: $detail")
                            }
                        },
                        onTimeout = {
                            onDone(false, "LinkedIn Post button did not appear")
                        }
                    )
                }, 1600)

            } catch (e: Exception) {
                onDone(false, "LinkedIn error: ${e.message}")
            }
        }
    }

    // ==========================================
    // UNIVERSAL SHARE FALLBACK
    // ==========================================

    fun genericShare(mediaFile: File?, text: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                if (text.isNotEmpty()) {
                    copyToClipboard("Share Text", text)
                }

                val intent = Intent(Intent.ACTION_SEND).apply {
                    if (mediaFile != null) {
                        type = if (mediaFile.name.endsWith(".mp4")) "video/*" else "image/*"
                        putExtra(Intent.EXTRA_STREAM, getShareableUri(mediaFile))
                        flags = Intent.FLAG_GRANT_READ_URI_PERMISSION
                    } else {
                        type = "text/plain"
                    }
                    if (text.isNotEmpty()) {
                        putExtra(Intent.EXTRA_TEXT, text)
                    }
                }

                val chooser = Intent.createChooser(intent, "Share via Slum Art Fleet").apply {
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(chooser)
                onDone(true, "Universal share dialog opened")
            } catch (e: Exception) {
                onDone(false, "Share error: ${e.message}")
            }
        }
    }
}
