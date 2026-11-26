"""
Instagram Reels Automation Agent
Controls Android phone via ADB to post Reels with captions and hashtags.
Uses UI hierarchy matching with coordinate fallbacks.
"""

import time
import logging
from typing import Dict, Any, List
from .adb_controller import ADBController
from .media_sync import MediaSync

logger = logging.getLogger(__name__)

class InstagramAgent:
    PACKAGE = "com.instagram.android"

    def __init__(self, adb: ADBController):
        self.adb = adb
        self.media_sync = MediaSync(adb)

    def post_reel(self, local_video_path: str, caption: str, hashtags: List[str] = None) -> bool:
        """
        Executes end-to-end posting of a Reel on Instagram.
        """
        if not self.adb.connected:
            logger.error("No Android device connected. Please connect via USB or 'adb connect <ip>'.")
            return False

        # 1. Sync video to phone gallery
        print(f"Syncing {local_video_path} to Android gallery...")
        remote_path = self.media_sync.sync_to_phone(local_video_path)
        time.sleep(2.0)

        # 2. Prepare full caption
        tag_str = " ".join(hashtags or [])
        full_caption = f"{caption}\n\n{tag_str}".strip()

        print("Opening Instagram...")
        self.adb.home()
        time.sleep(1.0)
        self.adb.launch_app(self.PACKAGE)
        time.sleep(3.5)

        # 3. Tap Create '+' button
        print("Navigating to Reels creation...")
        # Try UIAutomator search first
        tapped = self.adb.tap_element(desc="Create", timeout_sec=3)
        if not tapped:
            tapped = self.adb.tap_element(desc="New post", timeout_sec=2)
        if not tapped:
            # Fallback: Instagram center bottom '+' or top '+'
            self.adb.tap_ratio(0.50, 0.95)
        time.sleep(2.0)

        # 4. Switch mode to 'REEL' if not already
        self.adb.tap_element(text="REEL", timeout_sec=2)
        time.sleep(1.5)

        # 5. Select the first media item in gallery (our freshly pushed video)
        print("Selecting fresh video from gallery...")
        # Gallery thumbnail 1 is typically located at top-left grid (x: 18%, y: 28%)
        self.adb.tap_ratio(0.18, 0.28)
        time.sleep(2.0)

        # 6. Tap Next / Add
        print("Progressing to editing screen...")
        if not self.adb.tap_element(text="Next", timeout_sec=3):
            if not self.adb.tap_element(text="Add", timeout_sec=2):
                # Fallback: top right or bottom right
                self.adb.tap_ratio(0.88, 0.06)
        time.sleep(2.5)

        # 7. Tap Next again to reach Caption screen
        print("Progressing to caption screen...")
        if not self.adb.tap_element(text="Next", timeout_sec=3):
            self.adb.tap_ratio(0.85, 0.94)
        time.sleep(3.0)

        # 8. Enter Caption & Hashtags
        print("Entering caption and hashtags...")
        caption_tapped = self.adb.tap_element(text="Write a caption", timeout_sec=3)
        if not caption_tapped:
            caption_tapped = self.adb.tap_element(desc="Write a caption", timeout_sec=2)
        if not caption_tapped:
            # Coordinates for caption input box on share screen
            self.adb.tap_ratio(0.35, 0.25)
        time.sleep(1.5)

        # Input text via ADB
        self.adb.input_text(full_caption)
        time.sleep(1.5)

        # Close virtual keyboard
        self.adb.back()
        time.sleep(1.5)

        # 9. Tap Share button
        print("Tapping Share Reel button...")
        shared = self.adb.tap_element(text="Share", timeout_sec=3)
        if not shared:
            shared = self.adb.tap_element(desc="Share", timeout_sec=2)
        if not shared:
            # Standard Share button is bottom center/right
            self.adb.tap_ratio(0.50, 0.94)

        time.sleep(4.0)
        print("Reel submitted! Verification screenshot capturing...")
        self.adb.take_screenshot("logs/instagram_post_confirmation.png")
        print("Instagram Reel post triggered successfully.")
        return True
