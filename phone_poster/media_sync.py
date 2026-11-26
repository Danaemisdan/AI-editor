"""
Media Sync
Pushes rendered videos from computer to Android storage and notifies Android MediaStore
so the video instantly shows up as the first item in Instagram & YouTube gallery pickers.
"""

import os
import logging
from typing import Optional
from .adb_controller import ADBController

logger = logging.getLogger(__name__)

class MediaSync:
    def __init__(self, adb: ADBController, target_phone_dir: str = "/sdcard/Movies/SlumArt"):
        self.adb = adb
        self.target_phone_dir = target_phone_dir

    def sync_to_phone(self, local_video_path: str) -> Optional[str]:
        """
        Pushes video to phone and triggers Android MediaScanner broadcast.
        Returns the remote file path on phone.
        """
        if not os.path.exists(local_video_path):
            raise FileNotFoundError(f"Local video not found: {local_video_path}")

        # Ensure directory exists on device
        self.adb.run_shell(f"mkdir -p '{self.target_phone_dir}'")

        file_name = os.path.basename(local_video_path)
        remote_path = f"{self.target_phone_dir}/{file_name}"

        logger.info(f"Pushing {local_video_path} to Android: {remote_path}...")
        res = self.adb.run_cmd(["push", local_video_path, remote_path])
        logger.info(f"ADB push result: {res}")

        # Force Android MediaStore to scan and index the new video file
        # This makes it immediately visible in gallery/Reels picker!
        scan_cmd = f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d 'file://{remote_path}'"
        broadcast_res = self.adb.run_shell(scan_cmd)
        logger.info(f"MediaStore scan broadcast: {broadcast_res}")

        # Also touch the file so its modified timestamp is fresh
        self.adb.run_shell(f"touch '{remote_path}'")

        return remote_path
