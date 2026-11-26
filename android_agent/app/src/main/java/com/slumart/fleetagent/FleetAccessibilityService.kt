package com.slumart.fleetagent

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Bundle
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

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
     * Taps at specific screen coordinates (x, y) without root.
     */
    fun tap(x: Float, y: Float, callback: ((Boolean) -> Unit)? = null) {
        val path = Path().apply {
            moveTo(x, y)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0, 80)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()

        dispatchGesture(gesture, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                Log.d(TAG, "Tap completed at ($x, $y)")
                callback?.invoke(true)
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                Log.w(TAG, "Tap cancelled at ($x, $y)")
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
    fun clickById(viewId: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val nodes = root.findAccessibilityNodeInfosByViewId(viewId)
        for (node in nodes) {
            if (performClickOnNodeOrParent(node)) {
                Log.i(TAG, "Clicked node by ID: $viewId")
                return true
            }
        }
        return false
    }

    /**
     * Finds and clicks an element containing or matching specific text.
     */
    fun clickByText(text: String, exact: Boolean = false): Boolean {
        val root = rootInActiveWindow ?: return false
        val nodes = root.findAccessibilityNodeInfosByText(text)
        for (node in nodes) {
            val nodeText = node.text?.toString() ?: ""
            if (!exact || nodeText.equals(text, ignoreCase = true)) {
                if (performClickOnNodeOrParent(node)) {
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
    fun clickByDescription(desc: String): Boolean {
        val root = rootInActiveWindow ?: return false
        return searchAndClickByDesc(root, desc)
    }

    private fun searchAndClickByDesc(node: AccessibilityNodeInfo, desc: String): Boolean {
        val nodeDesc = node.contentDescription?.toString() ?: ""
        if (nodeDesc.contains(desc, ignoreCase = true)) {
            if (performClickOnNodeOrParent(node)) {
                Log.i(TAG, "Clicked node by description: '$desc'")
                return true
            }
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            if (searchAndClickByDesc(child, desc)) return true
        }
        return false
    }

    /**
     * Traverses up to find a clickable ancestor if the node itself is not clickable.
     */
    private fun performClickOnNodeOrParent(node: AccessibilityNodeInfo): Boolean {
        var current: AccessibilityNodeInfo? = node
        while (current != null) {
            if (current.isClickable) {
                return current.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
            current = current.parent
        }
        // If not clickable via action, tap its screen bounds center
        val rect = Rect()
        node.getBoundsInScreen(rect)
        if (!rect.isEmpty) {
            tap(rect.centerX().toFloat(), rect.centerY().toFloat())
            return true
        }
        return false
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
}
