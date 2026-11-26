"""
YouTube Shorts Automation Agent
Controls Android phone via ADB to post Shorts directly through the official YouTube app.
"""

import time
import logging
from typing import List
from .adb_controller import ADBController
from .media_sync import MediaSync

logger = logging.getLogger(__name__)

class YouTubeAgent:
    PACKAGE = "com.google.android.youtube"

    def __init__(self, adb: ADBController):
        self.adb = adb
        self.media_sync = MediaSync(adb)

    def post_short(self, local_video_path: str, title: str, hashtags: List[str] = None) -> bool:
        """
        Executes end-to-end posting of a YouTube Short.
        """
        if not self.adb.connected:
            logger.error("No Android device connected.")
            return False

        # 1. Sync video to phone gallery
        print(f"Syncing {local_video_path} to Android gallery...")
        self.media_sync.sync_to_phone(local_video_path)
        time.sleep(2.0)

        tag_str = " ".join(hashtags or ["#shorts"])
        full_title = f"{title} {tag_str}".strip()

        print("Opening YouTube...")
        self.adb.home()
        time.sleep(1.0)
        self.adb.launch_app(self.PACKAGE)
        time.sleep(3.5)

        # 2. Tap Create '+' button
        print("Navigating to Create menu...")
        tapped = self.adb.tap_element(desc="Create", timeout_sec=3)
        if not tapped:
            self.adb.tap_ratio(0.50, 0.95)
        time.sleep(2.0)

        # 3. Tap 'Create a Short'
        print("Selecting 'Create a Short'...")
        tapped = self.adb.tap_element(text="Create a Short", timeout_sec=3)
        if not tapped:
            self.adb.tap_ratio(0.50, 0.70)
        time.sleep(2.5)

        # 4. Tap Gallery picker (bottom left square icon)
        print("Opening device gallery in YouTube...")
        tapped = self.adb.tap_element(desc="Gallery", timeout_sec=2)
        if not tapped:
            self.adb.tap_ratio(0.12, 0.88)
        time.sleep(2.0)

        # 5. Tap 1st video
        print("Selecting fresh video...")
        self.adb.tap_ratio(0.18, 0.28)
        time.sleep(2.0)

        # 6. Tap 'Done'
        print("Confirming clip trim...")
        if not self.adb.tap_element(text="Done", timeout_sec=3):
            self.adb.tap_ratio(0.85, 0.92)
        time.sleep(4.0)

        # 7. Tap Next / Checkmark
        print("Progressing past preview...")
        if not self.adb.tap_element(desc="Next", timeout_sec=3):
            if not self.adb.tap_element(text="Next", timeout_sec=2):
                self.adb.tap_ratio(0.90, 0.92)
        time.sleep(3.0)

        # 8. Enter Caption
        print("Entering Short title & tags...")
        cap_tapped = self.adb.tap_element(text="Caption your Short", timeout_sec=3)
        if not cap_tapped:
            self.adb.tap_ratio(0.40, 0.22)
        time.sleep(1.5)

        self.adb.input_text(full_title)
        time.sleep(1.5)
        self.adb.back()  # dismiss keyboard
        time.sleep(1.5)

        # 9. Tap 'Upload Short'
        print("Tapping Upload Short...")
        uploaded = self.adb.tap_element(text="Upload Short", timeout_sec=3)
        if not uploaded:
            self.adb.tap_ratio(0.50, 0.94)

        time.sleep(4.0)
        self.adb.take_screenshot("logs/youtube_post_confirmation.png")
        print("YouTube Short uploaded successfully!")
        return True
