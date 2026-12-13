"""
Online Royalty-Free Music Scout & Downloader
Searches Creative Commons and copyright-free background music online by vibe/mood,
and downloads the audio track directly into the local assets/music library.
"""

import os
import re
import time
import logging
from typing import List, Dict, Any, Optional
import yt_dlp

logger = logging.getLogger(__name__)

MUSIC_DIR = os.path.abspath("assets/music")
try:
    if os.path.islink(os.path.abspath("assets")) and not os.path.exists(os.path.abspath("assets")):
        os.unlink(os.path.abspath("assets"))
    os.makedirs(MUSIC_DIR, exist_ok=True)
except OSError:
    MUSIC_DIR = os.path.abspath("temp/music")
    os.makedirs(MUSIC_DIR, exist_ok=True)

class MusicScout:
    def __init__(self, output_dir: str = MUSIC_DIR):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def search_online_music(self, vibe: str = "chill lofi beat", max_results: int = 5) -> List[Dict[str, Any]]:
        """
        Searches copyright-free/royalty-free music online matching the requested mood.
        """
        search_query = f"ytsearch{max_results}:{vibe} no copyright royalty free"
        ydl_opts = {
            'extract_flat': 'in_playlist',
            'quiet': True,
            'no_warnings': True,
            'skip_download': True
        }

        results = []
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(search_query, download=False)
                if not info or 'entries' not in info:
                    return []

                for e in info['entries']:
                    if not e:
                        continue
                    duration_sec = e.get('duration') or 0
                    # Filter out 10-hour loops: keep tracks under 8 minutes (480s)
                    if duration_sec > 480 or duration_sec < 30:
                        continue

                    vid_id = e.get('id')
                    raw_title = e.get('title', 'Royalty-Free Track')
                    # Clean up title
                    clean_title = re.sub(r"\[.*?\]|\(.*?\)|(FREE|NO COPYRIGHT|ROYALTY FREE)", "", raw_title, flags=re.IGNORECASE).strip()

                    minutes = int(duration_sec // 60)
                    seconds = int(duration_sec % 60)
                    duration_str = f"{minutes}:{seconds:02d}"

                    results.append({
                        "id": vid_id,
                        "title": clean_title or raw_title,
                        "raw_title": raw_title,
                        "duration": duration_str,
                        "duration_sec": duration_sec,
                        "uploader": e.get('uploader', 'Audio Library'),
                        "url": f"https://www.youtube.com/watch?v={vid_id}"
                    })

            return results
        except Exception as e:
            logger.error(f"Music search error: {e}")
            return []

    def download_music_track(self, video_url_or_id: str, title: Optional[str] = None) -> Dict[str, Any]:
        """
        Downloads the audio stream and converts to MP3 in assets/music/.
        """
        if not video_url_or_id.startswith("http"):
            url = f"https://www.youtube.com/watch?v={video_url_or_id}"
            track_id = video_url_or_id
        else:
            url = video_url_or_id
            m = re.search(r"v=([A-Za-z0-9_-]+)", url)
            track_id = m.group(1) if m else f"track_{int(time.time())}"

        clean_slug = re.sub(r"[^a-zA-Z0-9_-]", "_", title.lower()) if title else track_id
        output_template = os.path.join(self.output_dir, f"{clean_slug}.%(ext)s")
        final_mp3 = os.path.join(self.output_dir, f"{clean_slug}.mp3")

        # If already exists, return
        if os.path.exists(final_mp3):
            return {
                "id": f"{clean_slug}.mp3",
                "filename": f"{clean_slug}.mp3",
                "path": final_mp3,
                "status": "ready"
            }

        dl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': output_template,
            'quiet': True,
            'no_warnings': True,
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
        }

        try:
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                ydl.download([url])

            return {
                "id": f"{clean_slug}.mp3",
                "filename": f"{clean_slug}.mp3",
                "path": final_mp3,
                "status": "downloaded"
            }
        except Exception as e:
            logger.error(f"Failed to download audio track: {e}")
            raise RuntimeError(f"Music download error: {e}")
