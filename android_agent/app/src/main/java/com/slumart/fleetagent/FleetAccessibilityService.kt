package com.slumart.fleetagent

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.FrameLayout
import android.widget.TextView

class FleetAccessibilityService : AccessibilityService() {

    companion object {
        private const val TAG = "FleetA11y"
        var instance: FleetAccessibilityService? = null
            private set

        val isServiceRunning: Boolean
            get() = instance != null
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        Log.i(TAG, "SlumArt Fleet Accessibility Touch Engine connected and ready.")

        // Ensure background persistent WebSocket connection is active
        try {
            val serviceIntent = Intent(this, FleetBackgroundService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(serviceIntent)
            } else {
                startService(serviceIntent)
            }
        } catch (e: Exception) {
            Log.w(TAG, "Could not start FleetBackgroundService from accessibility: ${e.message}")
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        instance = null
        Log.w(TAG, "SlumArt Fleet Accessibility Service destroyed.")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Can monitor window changes if needed
    }

    override fun onInterrupt() {
        Log.w(TAG, "Accessibility service interrupted.")
    }

    /**
     * Renders a glowing on-screen touch marker at (x, y) with tactile vibration.
     * Uses TYPE_ACCESSIBILITY_OVERLAY which does NOT require SYSTEM_ALERT_WINDOW permission.
     */
    fun showTouchMarker(x: Float, y: Float, label: String = "AUTO-TOUCH") {
        Handler(Looper.getMainLooper()).post {
            try {
                val wm = getSystemService(Context.WINDOW_SERVICE) as? WindowManager ?: return@post
                val dm = resources.displayMetrics
                val markerSize = (56 * dm.density).toInt()
                val textHeight = (20 * dm.density).toInt()

                val markerView = FrameLayout(this).apply {
                    val circle = View(this@FleetAccessibilityService).apply {
                        background = GradientDrawable().apply {
                            shape = GradientDrawable.OVAL
                            setColor(Color.parseColor("#4010B981")) // Emerald glow
                            setStroke((3 * dm.density).toInt(), Color.parseColor("#34D399")) // Bright green border
                        }
                    }
                    val dot = View(this@FleetAccessibilityService).apply {
                        background = GradientDrawable().apply {
                            shape = GradientDrawable.OVAL
                            setColor(Color.parseColor("#FFFFFF"))
                        }
                    }
                    val dotSize = (10 * dm.density).toInt()
                    val dotParams = FrameLayout.LayoutParams(dotSize, dotSize, Gravity.CENTER)

                    val text = TextView(this@FleetAccessibilityService).apply {
                        this.text = label
                        textSize = 8f
                        setTextColor(Color.WHITE)
                        background = GradientDrawable().apply {
                            shape = GradientDrawable.RECTANGLE
                            cornerRadius = 4 * dm.density
                            setColor(Color.parseColor("#E618181B"))
                        }
                        setPadding(8, 2, 8, 2)
                        gravity = Gravity.CENTER
                    }
                    val textParams = FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL or Gravity.BOTTOM)

                    addView(circle, FrameLayout.LayoutParams(markerSize, markerSize, Gravity.CENTER))
                    addView(dot, dotParams)
                    addView(text, textParams)
                }

                val overlayType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                    WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY
                else
                    @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE

                val params = WindowManager.LayoutParams(
                    markerSize,
                    markerSize + textHeight,
                    overlayType,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                            WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                            WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                    PixelFormat.TRANSLUCENT
                ).apply {
                    gravity = Gravity.TOP or Gravity.START
                    this.x = (x - markerSize / 2).toInt()
                    this.y = (y - markerSize / 2).toInt()
                }

                wm.addView(markerView, params)

                // Brief haptic vibration confirmation
                try {
                    val vibrator = getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        vibrator?.vibrate(VibrationEffect.createOneShot(40, VibrationEffect.DEFAULT_AMPLITUDE))
                    } else {
                        @Suppress("DEPRECATION") vibrator?.vibrate(40)
                    }
                } catch (e: Exception) {}

                // Remove after 1000ms
                Handler(Looper.getMainLooper()).postDelayed({
                    try {
                        wm.removeView(markerView)
                    } catch (e: Exception) {}
                }, 1000)

            } catch (e: Exception) {
                Log.w(TAG, "Touch marker overlay error: ${e.message}")
            }
        }
    }

    /**
     * Taps at specific screen coordinates (x, y) with on-screen visual touch marker.
     */
    fun tap(x: Float, y: Float, label: String = "TOUCH", callback: ((Boolean) -> Unit)? = null) {
        showTouchMarker(x, y, label)

        val path = Path().apply {
            moveTo(x, y)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0, 80)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()

        dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                Log.d(TAG, "Tap completed at ($x, $y) [$label]")
                callback?.invoke(true)
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                Log.w(TAG, "Tap cancelled at ($x, $y) [$label]")
                callback?.invoke(false)
            }
        }, null)
    }

    /**
     * Swipes between two points on the screen.
     */
    fun swipe(startX: Float, startY: Float, endX: Float, endY: Float, durationMs: Long = 300, callback: ((Boolean) -> Unit)? = null) {
        val path = Path().apply {
            moveTo(startX, startY)
            lineTo(endX, endY)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0, durationMs)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()

        dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                callback?.invoke(true)
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                callback?.invoke(false)
            }
        }, null)
    }

    /**
     * Finds and clicks an element by its view ID (e.g. 'com.whatsapp:id/send').
     */
    fun clickById(viewId: String, label: String = "CLICK"): Boolean {
        val root = rootInActiveWindow ?: return false
        val nodes = root.findAccessibilityNodeInfosByViewId(viewId)
        for (node in nodes) {
            if (performClickOnNodeOrParent(node, label)) {
                Log.i(TAG, "Clicked node by ID: $viewId")
                return true
            }
        }
        return false
    }

    /**
     * Finds and clicks an element containing or matching specific text.
     */
    fun clickByText(text: String, exact: Boolean = false, label: String = "CLICK"): Boolean {
        val root = rootInActiveWindow ?: return false
        val nodes = root.findAccessibilityNodeInfosByText(text)
        for (node in nodes) {
            val nodeText = node.text?.toString() ?: ""
            if (!exact || nodeText.equals(text, ignoreCase = true)) {
                if (performClickOnNodeOrParent(node, label)) {
                    Log.i(TAG, "Clicked node by text: '$text'")
                    return true
                }
            }
        }
        return false
    }

    /**
     * Finds and clicks an element by its contentDescription (e.g. 'Send', 'Next', 'Share').
     */
    fun clickByDescription(desc: String, label: String = "CLICK"): Boolean {
        val root = rootInActiveWindow ?: return false
        return searchAndClickByDesc(root, desc, label)
    }

    private fun searchAndClickByDesc(node: AccessibilityNodeInfo, desc: String, label: String): Boolean {
        val nodeDesc = node.contentDescription?.toString() ?: ""
        if (nodeDesc.contains(desc, ignoreCase = true)) {
            if (performClickOnNodeOrParent(node, label)) {
                Log.i(TAG, "Clicked node by description: '$desc'")
                return true
            }
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (searchAndClickByDesc(child, desc, label)) return true
        }
        return false
    }

    /**
     * Scans the bottom-right quadrant of the screen for the target send / action button.
     */
    fun clickInBottomRight(minXPercent: Float = 0.70f, minYPercent: Float = 0.70f, label: String = "SEND"): Boolean {
        val root = rootInActiveWindow ?: return false
        val dm = resources.displayMetrics
        val minX = dm.widthPixels * minXPercent
        val minY = dm.heightPixels * minYPercent

        var bestNode: AccessibilityNodeInfo? = null
        var bestRight = 0

        fun traverse(n: AccessibilityNodeInfo) {
            val r = Rect()
            n.getBoundsInScreen(r)
            if (r.centerX() >= minX && r.centerY() >= minY) {
                val desc = n.contentDescription?.toString()?.lowercase() ?: ""
                val text = n.text?.toString()?.lowercase() ?: ""
                val cls = n.className?.toString()?.lowercase() ?: ""
                if (desc.contains("send") || text.contains("send") || cls.contains("button") || cls.contains("image") || n.isClickable) {
                    if (r.right > bestRight) {
                        bestRight = r.right
                        bestNode = n
                    }
                }
            }
            for (i in 0 until n.childCount) {
                val c = n.getChild(i) ?: continue
                traverse(c)
            }
        }
        traverse(root)

        if (bestNode != null) {
            return performClickOnNodeOrParent(bestNode!!, label)
        }
        return false
    }

    /**
     * Traverses up to find a clickable ancestor or dispatches a physical touch at node coordinates.
     */
    private fun performClickOnNodeOrParent(node: AccessibilityNodeInfo, label: String = "CLICK"): Boolean {
        // 1. Retrieve exact screen bounding rectangle
        val rect = Rect()
        node.getBoundsInScreen(rect)
        if (!rect.isEmpty && rect.width() > 0 && rect.height() > 0) {
            // Dispatch real physical touch gesture with glowing visual marker
            Log.i(TAG, "Dispatching physical tap at node center: (${rect.centerX()}, ${rect.centerY()})")
            tap(rect.centerX().toFloat(), rect.centerY().toFloat(), label)
        }

        // 2. Also execute ACTION_CLICK on node or clickable parent as redundant trigger
        var current: AccessibilityNodeInfo? = node
        var actionClicked = false
        while (current != null) {
            if (current.isClickable) {
                actionClicked = current.performAction(AccessibilityNodeInfo.ACTION_CLICK)
                break
            }
            current = current.parent
        }

        return !rect.isEmpty || actionClicked
    }

    /**
     * Sets text into a view ID or the currently focused input field.
     */
    fun setText(viewId: String?, text: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val targetNode: AccessibilityNodeInfo? = if (viewId != null) {
            val nodes = root.findAccessibilityNodeInfosByViewId(viewId)
            nodes.firstOrNull()
        } else {
            root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        }

        if (targetNode != null) {
            val args = Bundle().apply {
                putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
            }
            val res = targetNode.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
            Log.i(TAG, "Set text on node: result=$res")
            return res
        }
        return false
    }

    /**
     * Performs a paste action on the currently focused input.
     */
    fun pasteText(): Boolean {
        val root = rootInActiveWindow ?: return false
        val focused = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
        if (focused != null) {
            return focused.performAction(AccessibilityNodeInfo.ACTION_PASTE)
        }
        return false
    }

    data class AppLockCheckResult(
        val isLocked: Boolean,
        val details: String = ""
    )

    /**
     * Universally detects if an unauthenticated Login, Registration, or Sign-In screen
     * is covering the target app across all supported social platforms.
     */
    fun isUniversalLoginScreenPresent(platform: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val cleanPlatform = platform.lowercase()
        return checkNodeForUniversalLogin(root, cleanPlatform)
    }

    private fun checkNodeForUniversalLogin(node: AccessibilityNodeInfo, platform: String): Boolean {
        val text = node.text?.toString()?.lowercase() ?: ""
        val desc = node.contentDescription?.toString()?.lowercase() ?: ""
        val viewId = node.viewIdResourceName?.lowercase() ?: ""

        // Common ID patterns for login screens
        if (viewId.contains("login_button") || viewId.contains("log_in_button") ||
            viewId.contains("sign_in_button") || viewId.contains("signup_button") ||
            viewId.contains("auth_button") || viewId.contains("btn_login")) {
            return true
        }

        // Platform-specific signature phrases
        when {
            platform.contains("instagram") -> {
                if (text == "log in" || text == "sign up" || text == "log in to existing account" ||
                    text == "create new account" || text.contains("phone number, username") ||
                    text.contains("enter your password") || text.contains("forgot password") ||
                    text.contains("log in with facebook") || desc == "log in" || desc == "sign up") {
                    return true
                }
            }
            platform.contains("whatsapp") -> {
                if (text.contains("welcome to whatsapp") || text.contains("agree and continue") ||
                    text.contains("enter your phone number") || text.contains("verify phone number") ||
                    text.contains("verifying your number")) {
                    return true
                }
            }
            platform.contains("youtube") -> {
                if (text.contains("sign in to upload") || text.contains("sign in to youtube") ||
                    text.contains("choose an account") || text.contains("use your google account")) {
                    return true
                }
            }
            platform.contains("twitter") || platform == "x" -> {
                if (text.contains("sign in to x") || text.contains("log in to twitter") ||
                    text.contains("sign in with google") || text.contains("create your account") ||
                    text.contains("phone, email, or username") || text == "log in" || text == "sign in") {
                    return true
                }
            }
            platform.contains("tiktok") -> {
                if (text.contains("log in to tiktok") || text.contains("sign up for tiktok") ||
                    text.contains("use phone / email / username") || text.contains("continue with google") ||
                    text.contains("continue with facebook") || text == "log in") {
                    return true
                }
            }
            platform.contains("linkedin") -> {
                if (text.contains("sign in to linkedin") || text.contains("join now") ||
                    text.contains("welcome to your professional community") ||
                    text.contains("email or phone") || (text == "sign in" && viewId.contains("button"))) {
                    return true
                }
            }
        }

        // Generic fallback check for any social platform
        if ((text == "log in" || text == "sign in" || text == "sign up" || text == "create account") &&
            (viewId.contains("button") || viewId.contains("btn") || node.isClickable)) {
            return true
        }

        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (checkNodeForUniversalLogin(child, platform)) return true
        }
        return false
    }

    /**
     * Backward-compatible alias for Instagram login check.
     */
    fun isInstagramLoginScreenPresent(): Boolean {
        return isUniversalLoginScreenPresent("instagram")
    }

    /**
     * Universally detects if an app lock (WhatsApp fingerprint/PIN, Samsung Secure Folder,
     * Xiaomi MIUI App Lock, ColorOS Privacy Password, etc.) is active.
     */
    fun isUniversalAppLockScreenPresent(): AppLockCheckResult {
        val root = rootInActiveWindow ?: return AppLockCheckResult(false)
        val currentPkg = root.packageName?.toString()?.lowercase() ?: ""

        // Check if a dedicated App Lock or Security overlay package is active
        if (currentPkg.contains("applock") || currentPkg.contains("safecenter") ||
            currentPkg.contains("privacypassword") || currentPkg.contains("secfolder") ||
            currentPkg.contains("biometric")) {
            return AppLockCheckResult(true, "System App Lock security overlay is active ($currentPkg)")
        }

        return checkNodeForUniversalAppLock(root)
    }

    private fun checkNodeForUniversalAppLock(node: AccessibilityNodeInfo): AppLockCheckResult {
        val text = node.text?.toString()?.lowercase() ?: ""
        val desc = node.contentDescription?.toString()?.lowercase() ?: ""
        val viewId = node.viewIdResourceName?.lowercase() ?: ""

        val lockPhrases = listOf(
            "whatsapp locked",
            "touch the fingerprint sensor",
            "unlock whatsapp",
            "confirm fingerprint",
            "enter pin",
            "draw pattern",
            "draw unlock pattern",
            "app is locked",
            "app locked",
            "verify identity",
            "privacy protection password",
            "verify password"
        )

        for (phrase in lockPhrases) {
            if (text.contains(phrase) || desc.contains(phrase)) {
                return AppLockCheckResult(true, "App security lock screen active ('$phrase')")
            }
        }

        if (viewId.contains("fingerprint") && (text.contains("locked") || desc.contains("locked"))) {
            return AppLockCheckResult(true, "Biometric lock screen active")
        }

        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            val childResult = checkNodeForUniversalAppLock(child)
            if (childResult.isLocked) return childResult
        }
        return AppLockCheckResult(false)
    }

    /**
     * Backward-compatible alias for WhatsApp biometric lock check.
     */
    fun isWhatsAppLocked(): Boolean {
        return isUniversalAppLockScreenPresent().isLocked
    }

    /**
     * Smart Disturbance Dismissal: Autonomously clears random popups, rating dialogs,
     * "save login info" prompts, or system alerts that disrupt the automation flow.
     */
    fun handleDisturbanceAndDismissPopups(): Boolean {
        val dismissPhrases = listOf(
            "not now",
            "maybe later",
            "no thanks",
            "cancel",
            "dismiss",
            "close",
            "skip",
            "got it",
            "remind me later",
            "don't ask again"
        )
        for (phrase in dismissPhrases) {
            if (clickByText(phrase, exact = false, label = "DISMISS DISTURBANCE")) {
                Log.i(TAG, "Autonomously dismissed disturbance popup: '$phrase'")
                return true
            }
        }
        return false
    }

    /**
     * Smart Foreground Recovery: Verifies that the target social app is currently in foreground.
     * If user touched the home screen or switched apps, brings target app back to the front.
     */
    fun ensureAppInForeground(targetPkg: String, context: Context): Boolean {
        val root = rootInActiveWindow ?: return false
        val currentPkg = root.packageName?.toString() ?: ""
        if (currentPkg.isNotEmpty() && currentPkg != targetPkg && currentPkg != "com.android.vending") {
            Log.w(TAG, "App foreground disturbance detected! Current: $currentPkg, Target: $targetPkg. Retracing back to target app...")
            try {
                val launchIntent = context.packageManager.getLaunchIntentForPackage(targetPkg)?.apply {
                    flags = Intent.FLAG_ACTIVITY_REORDER_TO_FRONT or Intent.FLAG_ACTIVITY_NEW_TASK
                }
                if (launchIntent != null) {
                    context.startActivity(launchIntent)
                    return true
                }
            } catch (e: Exception) {
                Log.w(TAG, "Failed to retrace target app to foreground: ${e.message}")
            }
        }
        return false
    }

    data class AppUpdateCheckResult(
        val isUpdatingOrUpdateRequired: Boolean,
        val details: String = ""
    )

    /**
     * Universally detects if an app is currently updating, pending update, or displaying
     * an update-required screen or Google Play Store redirect across any social media platform.
     */
    fun isAppUpdateScreenPresent(expectedPackage: String? = null): AppUpdateCheckResult {
        val root = rootInActiveWindow ?: return AppUpdateCheckResult(false)
        val currentPkg = root.packageName?.toString() ?: ""

        // Case 1: Google Play Store is foreground
        if (currentPkg == "com.android.vending") {
            val hasUpdate = checkNodeForText(root, "update", exact = false)
            val isInstalling = checkNodeForText(root, "installing", exact = false)
                || checkNodeForText(root, "updating", exact = false)
                || checkNodeForText(root, "downloading", exact = false)
                || checkNodeForText(root, "pending", exact = false)
            val details = when {
                isInstalling -> "Google Play is currently downloading or installing an update"
                hasUpdate -> "Google Play Store opened with update available"
                else -> "Google Play Store opened instead of target app"
            }
            return AppUpdateCheckResult(true, details)
        }

        // Case 2: In-app update required dialog, bottom sheet, or expiration screen
        val updatePhrases = listOf(
            "update required",
            "update available",
            "update to continue",
            "version has expired",
            "version became obsolete",
            "this version of whatsapp",
            "please update",
            "download the latest version",
            "update your app",
            "update instagram",
            "update whatsapp",
            "update youtube",
            "update twitter",
            "update tiktok",
            "update linkedin",
            "new version available",
            "a newer version is available"
        )

        for (phrase in updatePhrases) {
            if (checkNodeForText(root, phrase, exact = false)) {
                return AppUpdateCheckResult(true, "App displayed update required screen: '$phrase'")
            }
        }

        return AppUpdateCheckResult(false)
    }

    private fun checkNodeForText(node: AccessibilityNodeInfo, target: String, exact: Boolean = false): Boolean {
        val text = node.text?.toString()?.lowercase() ?: ""
        val desc = node.contentDescription?.toString()?.lowercase() ?: ""
        val targetLower = target.lowercase()

        if (exact) {
            if (text == targetLower || desc == targetLower) return true
        } else {
            if (text.contains(targetLower) || desc.contains(targetLower)) return true
        }

        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (checkNodeForText(child, target, exact)) return true
        }
        return false
    }

    private fun findNodeByDesc(node: AccessibilityNodeInfo, desc: String): AccessibilityNodeInfo? {
        val nodeDesc = node.contentDescription?.toString() ?: ""
        if (nodeDesc.contains(desc, ignoreCase = true)) {
            return node
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            val found = findNodeByDesc(child, desc)
            if (found != null) return found
        }
        return null
    }

    private fun findNodeByIdOrText(
        root: AccessibilityNodeInfo,
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList()
    ): AccessibilityNodeInfo? {
        for (id in ids) {
            val matches = root.findAccessibilityNodeInfosByViewId(id)
            if (!matches.isNullOrEmpty()) return matches.first()
        }
        for (t in texts) {
            val matches = root.findAccessibilityNodeInfosByText(t)
            if (!matches.isNullOrEmpty()) return matches.first()
        }
        for (d in descs) {
            val found = findNodeByDesc(root, d)
            if (found != null) return found
        }
        return null
    }

    fun hasAnyNode(
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList()
    ): Boolean {
        val root = rootInActiveWindow ?: return false
        return findNodeByIdOrText(root, ids, texts, descs) != null
    }

    fun clickAny(
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList(),
        label: String = "CLICK"
    ): Boolean {
        for (id in ids) {
            if (clickById(id, label)) return true
        }
        for (t in texts) {
            if (clickByText(t, exact = true, label = label)) return true
        }
        for (t in texts) {
            if (clickByText(t, exact = false, label = label)) return true
        }
        for (d in descs) {
            if (clickByDescription(d, label)) return true
        }
        return false
    }

    fun waitForAny(
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList(),
        timeoutMs: Long = 8000L,
        intervalMs: Long = 450L,
        dismissPopups: Boolean = true,
        onFound: () -> Unit,
        onTimeout: () -> Unit
    ) {
        val handler = Handler(Looper.getMainLooper())
        val deadline = System.currentTimeMillis() + timeoutMs

        fun poll() {
            if (dismissPopups) {
                handleDisturbanceAndDismissPopups()
            }
            if (hasAnyNode(ids, texts, descs)) {
                onFound()
                return
            }
            if (System.currentTimeMillis() >= deadline) {
                onTimeout()
                return
            }
            handler.postDelayed({ poll() }, intervalMs)
        }
        poll()
    }

    fun waitAndClickAny(
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList(),
        label: String = "CLICK",
        timeoutMs: Long = 8000L,
        intervalMs: Long = 450L,
        dismissPopups: Boolean = true,
        onClicked: () -> Unit,
        onTimeout: () -> Unit
    ) {
        val handler = Handler(Looper.getMainLooper())
        val deadline = System.currentTimeMillis() + timeoutMs

        fun poll() {
            if (dismissPopups) {
                handleDisturbanceAndDismissPopups()
            }
            if (clickAny(ids, texts, descs, label)) {
                onClicked()
                return
            }
            if (System.currentTimeMillis() >= deadline) {
                onTimeout()
                return
            }
            handler.postDelayed({ poll() }, intervalMs)
        }
        poll()
    }

    /**
     * Clicks caption/text field, attempts clipboard paste, and falls back to ACTION_SET_TEXT
     * if clipboard paste is blocked or returns false on Android 12+.
     */
    fun focusAndPopulateText(
        ids: List<String> = emptyList(),
        texts: List<String> = emptyList(),
        descs: List<String> = emptyList(),
        contentText: String,
        fallbackTapXPercent: Float? = null,
        fallbackTapYPercent: Float? = null,
        onDone: (Boolean) -> Unit
    ) {
        if (contentText.isEmpty()) {
            onDone(true)
            return
        }
        val handler = Handler(Looper.getMainLooper())
        val clicked = clickAny(ids, texts, descs, "CAPTION_FIELD")
        if (!clicked && fallbackTapXPercent != null && fallbackTapYPercent != null) {
            val dm = resources.displayMetrics
            tap(dm.widthPixels * fallbackTapXPercent, dm.heightPixels * fallbackTapYPercent, "CAPTION_FIELD")
        }

        handler.postDelayed({
            var populated = pasteText()
            if (!populated) {
                for (id in ids) {
                    if (setText(id, contentText)) {
                        populated = true
                        break
                    }
                }
            }
            if (!populated) {
                populated = setText(null, contentText)
            }
            Log.i(TAG, "focusAndPopulateText result=$populated (len=${contentText.length})")
            onDone(populated)
        }, 350L)
    }

    /**
     * Polls after tapping Submit/Share/Post/Send to verify UI actually transitioned away from
     * the composer or displayed an upload/sending state instead of failing silently.
     */
    fun verifyPostSubmission(
        composerIds: List<String> = emptyList(),
        composerTexts: List<String> = emptyList(),
        confirmTexts: List<String> = listOf("uploading", "posting", "sending", "posted", "shared", "processing", "finishing up"),
        timeoutMs: Long = 5000L,
        onResult: (Boolean, String) -> Unit
    ) {
        val handler = Handler(Looper.getMainLooper())
        val deadline = System.currentTimeMillis() + timeoutMs

        fun pollVerify() {
            val root = rootInActiveWindow
            if (root != null) {
                for (phrase in confirmTexts) {
                    if (checkNodeForText(root, phrase, exact = false)) {
                        onResult(true, "Verified transition ($phrase detected on screen)")
                        return
                    }
                }
                val stillInComposer = findNodeByIdOrText(root, composerIds, composerTexts) != null
                if (!stillInComposer && (composerIds.isNotEmpty() || composerTexts.isNotEmpty())) {
                    onResult(true, "Verified composer closed after submit")
                    return
                }
            }
            if (System.currentTimeMillis() >= deadline) {
                onResult(false, "Composer still active after submit timeout (${timeoutMs}ms)")
                return
            }
            handler.postDelayed({ pollVerify() }, 450L)
        }
        handler.postDelayed({ pollVerify() }, 700L)
    }
}
