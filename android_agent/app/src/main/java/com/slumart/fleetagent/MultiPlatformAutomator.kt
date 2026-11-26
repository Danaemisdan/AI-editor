package com.slumart.fleetagent

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.widget.Toast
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
    // WHATSAPP (AUTONOMOUS 0-HUMAN TOUCH)
    // ==========================================

    fun whatsappSendMessage(phone: String, message: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                var cleanDigits = phone.replace("+", "").replace("-", "").replace(" ", "").replace("(", "").replace(")", "").trim()

                // If user entered 11 digits starting with 0, drop leading 0
                if (cleanDigits.startsWith("0") && cleanDigits.length == 11) {
                    cleanDigits = cleanDigits.substring(1)
                }

                // If it is 10 digits (Indian standard), prepend 91
                val cleanPhone = if (cleanDigits.length == 10 && (cleanDigits.startsWith("6") || cleanDigits.startsWith("7") || cleanDigits.startsWith("8") || cleanDigits.startsWith("9"))) {
                    "91$cleanDigits"
                } else {
                    cleanDigits
                }

                val encodedMsg = URLEncoder.encode(message, "UTF-8")
                val uri = Uri.parse("https://api.whatsapp.com/send?phone=$cleanPhone&text=$encodedMsg")

                val intent = Intent(Intent.ACTION_VIEW, uri).apply {
                    setPackage("com.whatsapp")
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)
                Log.i(TAG, "Opened WhatsApp for +$cleanPhone. Waiting to execute auto-send click...")

                // Multi-stage autonomous send click (attempts at 1800ms, 2800ms, and 3800ms)
                fun attemptSendClick(attempt: Int) {
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        val dm = context.resources.displayMetrics
                        val clicked = service.clickById("com.whatsapp:id/send")
                            || service.clickById("com.whatsapp.w4b:id/send")
                            || service.clickByDescription("Send")
                            || service.clickByText("Send", exact = true)

                        if (!clicked) {
                            service.tap(dm.widthPixels * 0.92f, dm.heightPixels * 0.94f)
                        }

                        if (attempt < 3) {
                            handler.postDelayed({ attemptSendClick(attempt + 1) }, 1000)
                        } else {
                            Log.i(TAG, "WhatsApp Send click sequence completed autonomously!")
                            onDone(true, "WhatsApp message sent autonomously to +$cleanPhone")
                        }
                    } else {
                        onDone(true, "WhatsApp opened with text pre-filled. Enable Accessibility for zero-click auto-send.")
                    }
                }

                handler.postDelayed({ attemptSendClick(1) }, 1800)

            } catch (e: Exception) {
                onDone(false, "WhatsApp launch error: ${e.message}")
            }
        }
    }

    fun whatsappPostStatus(mediaFile: File, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                val fileUri = getShareableUri(mediaFile)
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = if (mediaFile.name.endsWith(".mp4")) "video/mp4" else "image/*"
                    putExtra(Intent.EXTRA_STREAM, fileUri)
                    setPackage("com.whatsapp")
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)

                handler.postDelayed({
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        service.clickByText("My status")
                        handler.postDelayed({
                            val dm = context.resources.displayMetrics
                            service.tap(dm.widthPixels * 0.90f, dm.heightPixels * 0.94f)
                            onDone(true, "WhatsApp Status updated autonomously")
                        }, 1800)
                    } else {
                        onDone(true, "WhatsApp Status opened with media")
                    }
                }, 2000)

            } catch (e: Exception) {
                onDone(false, "WhatsApp Status error: ${e.message}")
            }
        }
    }

    // ==========================================
    // INSTAGRAM (AUTONOMOUS REELS & DMS)
    // ==========================================

    fun instagramSendDM(recipientUsername: String, text: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                copyToClipboard("DM Message", text)
                val cleanUser = recipientUsername.replace("@", "").trim()
                val dmUri = Uri.parse("https://ig.me/m/$cleanUser")

                val intent = Intent(Intent.ACTION_VIEW, dmUri).apply {
                    setPackage("com.instagram.android")
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }

                context.startActivity(intent)
                Log.i(TAG, "Opened Instagram DM for @$cleanUser. Executing automated typing and send...")

                handler.postDelayed({
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        // Focus message composer and type/paste text
                        val dm = context.resources.displayMetrics
                        service.tap(dm.widthPixels * 0.40f, dm.heightPixels * 0.95f)

                        handler.postDelayed({
                            val typed = service.setText("com.instagram.android:id/row_thread_composer_edittext", text)
                            if (!typed) {
                                service.pasteText()
                            }

                            handler.postDelayed({
                                // Click Send button across all Instagram UI versions
                                val sent = service.clickById("com.instagram.android:id/row_thread_composer_send_button_background")
                                    || service.clickById("com.instagram.android:id/row_thread_composer_send_button")
                                    || service.clickById("com.instagram.android:id/direct_composer_send_button")
                                    || service.clickByDescription("Send")
                                    || service.clickByText("Send", exact = true)
                                if (!sent) {
                                    service.tap(dm.widthPixels * 0.92f, dm.heightPixels * 0.95f)
                                }
                                Log.i(TAG, "Instagram DM sent autonomously!")
                                onDone(true, "Instagram DM sent autonomously to @$cleanUser")
                            }, 800)
                        }, 800)
                    } else {
                        onDone(true, "Instagram chat opened with @$cleanUser. Message in clipboard.")
                    }
                }, 2200)

            } catch (e: Exception) {
                onDone(false, "Instagram DM launch error: ${e.message}")
            }
        }
    }

    fun instagramPostStory(mediaFile: File, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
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
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        val shared = service.clickByText("Your story") || service.clickByText("Share")
                        if (!shared) {
                            val dm = context.resources.displayMetrics
                            service.tap(dm.widthPixels * 0.20f, dm.heightPixels * 0.94f)
                        }
                        onDone(true, "Instagram Story published autonomously")
                    } else {
                        onDone(true, "Instagram Story opened")
                    }
                }, 2500)
            } catch (e: Exception) {
                onDone(false, "Instagram Story error: ${e.message}")
            }
        }
    }

    fun instagramPostReel(videoFile: File, caption: String, onDone: (Boolean, String) -> Unit) {
        runOnMainThread {
            try {
                copyToClipboard("Reel Caption", caption)
                val fileUri = getShareableUri(videoFile)

                val reelIntent = Intent("com.instagram.share.ADD_TO_REEL").apply {
                    setDataAndType(fileUri, "video/mp4")
                    putExtra("interactive_asset_uri", fileUri)
                    flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                }

                if (reelIntent.resolveActivity(context.packageManager) != null) {
                    context.startActivity(reelIntent)
                } else {
                    val sendIntent = Intent(Intent.ACTION_SEND).apply {
                        type = "video/*"
                        putExtra(Intent.EXTRA_STREAM, fileUri)
                        setPackage("com.instagram.android")
                        flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
                    }
                    context.startActivity(sendIntent)
                }

                // Execute autonomous sequence: Next -> Caption -> Share
                handler.postDelayed({
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        val dm = context.resources.displayMetrics
                        // 1. Tap Next
                        val next1 = service.clickByText("Next") || service.clickById("com.instagram.android:id/next_button_text")
                        if (!next1) service.tap(dm.widthPixels * 0.88f, dm.heightPixels * 0.06f)

                        handler.postDelayed({
                            // 2. Tap Next on audio/trim screen
                            val next2 = service.clickByText("Next") || service.clickById("com.instagram.android:id/next_button_text")
                            if (!next2) service.tap(dm.widthPixels * 0.88f, dm.heightPixels * 0.94f)

                            handler.postDelayed({
                                // 3. Focus caption field and paste
                                service.clickByText("Write a caption")
                                service.pasteText()

                                handler.postDelayed({
                                    // 4. Tap Share
                                    val shared = service.clickByText("Share") || service.clickById("com.instagram.android:id/share_button")
                                    if (!shared) service.tap(dm.widthPixels * 0.50f, dm.heightPixels * 0.94f)
                                    Log.i(TAG, "Instagram Reel shared autonomously!")
                                    onDone(true, "Instagram Reel published autonomously")
                                }, 2500)
                            }, 2500)
                        }, 2500)
                    } else {
                        onDone(true, "Instagram editor opened with video pre-loaded. Caption on clipboard.")
                    }
                }, 3000)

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
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        val dm = context.resources.displayMetrics
                        // Tap Next
                        val next = service.clickByText("Next")
                        if (!next) service.tap(dm.widthPixels * 0.88f, dm.heightPixels * 0.06f)

                        handler.postDelayed({
                            // Tap Upload Short
                            val uploaded = service.clickByText("Upload Short") || service.clickByText("Upload")
                            if (!uploaded) service.tap(dm.widthPixels * 0.88f, dm.heightPixels * 0.94f)
                            Log.i(TAG, "YouTube Short uploaded autonomously!")
                            onDone(true, "YouTube Short uploaded autonomously")
                        }, 2500)
                    } else {
                        onDone(true, "YouTube Shorts upload opened with video and title pre-filled")
                    }
                }, 2500)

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
                    val service = FleetAccessibilityService.instance
                    if (service != null) {
                        val dm = context.resources.displayMetrics
                        val posted = service.clickByText("Post") || service.clickByText("Tweet")
                        if (!posted) service.tap(dm.widthPixels * 0.90f, dm.heightPixels * 0.06f)
                        onDone(true, "Tweet posted autonomously to X / Twitter")
                    } else {
                        onDone(true, "X / Twitter composer opened with video and caption")
                    }
                }, 2500)

            } catch (e: Exception) {
                onDone(false, "Twitter launch error: ${e.message}")
            }
        }
    }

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
