"""
Phone Poster Orchestrator
Coordinates cross-platform social media distribution to Instagram Reels and YouTube Shorts.
"""

import os
import json
import logging
from typing import Dict, Any, List, Optional
from .adb_controller import ADBController
from .instagram_agent import InstagramAgent
from .youtube_agent import YouTubeAgent

logger = logging.getLogger(__name__)

class PosterOrchestrator:
    def __init__(self, config: Dict[str, Any] = None):
        self.config = config or {}
        pcfg = self.config.get("phone_poster", {})

        self.serial = pcfg.get("device_serial", "auto")
        self.adb = ADBController(device_serial=self.serial)
        self.ig_agent = InstagramAgent(self.adb)
        self.yt_agent = YouTubeAgent(self.adb)

        self.platforms = pcfg.get("platforms", {
            "instagram": {"enabled": True},
            "youtube": {"enabled": True}
        })

    def check_phone_status(self) -> Dict[str, Any]:
        """Verifies ADB connection and screen status."""
        connected = self.adb.connected
        devices = self.adb.run_cmd(["devices"])
        return {
            "connected": connected,
            "serial": self.adb.serial,
            "devices_raw": devices
        }

    def publish_video(self, video_path: str, caption: str, hashtags: List[str] = None, title: Optional[str] = None) -> Dict[str, bool]:
        """
        Distributes video across enabled platforms.
        """
        results = {}

        if not self.adb.connected:
            print("Cannot post: Android device not connected via ADB.")
            return {"instagram": False, "youtube": False, "error": "device_disconnected"}

        # 1. Instagram Reels
        if self.platforms.get("instagram", {}).get("enabled", True):
            print("\n>>> Launching Instagram Reels Posting Flow...")
            try:
                ok = self.ig_agent.post_reel(video_path, caption, hashtags)
                results["instagram"] = ok
            except Exception as e:
                logger.error(f"Instagram posting error: {e}", exc_info=True)
                results["instagram"] = False

        # 2. YouTube Shorts
        if self.platforms.get("youtube", {}).get("enabled", True):
            print("\n>>> Launching YouTube Shorts Posting Flow...")
            try:
                short_title = title or caption[:50]
                ok = self.yt_agent.post_short(video_path, short_title, hashtags)
                results["youtube"] = ok
            except Exception as e:
                logger.error(f"YouTube posting error: {e}", exc_info=True)
                results["youtube"] = False

        return results

    def publish_from_metadata(self, metadata_path: str) -> Dict[str, bool]:
        """Publishes directly using a generated _meta.json file."""
        with open(metadata_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        return self.publish_video(
            video_path=data["video_path"],
            caption=data.get("caption", ""),
            hashtags=data.get("hashtags", []),
            title=data.get("title", "")
        )
