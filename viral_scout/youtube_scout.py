"""
YouTube Shorts Viral Scout
Searches YouTube Shorts for niche keywords, extracts view counts, upload dates,
and computes viral velocity to discover trending creative formats.
"""

import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import yt_dlp

from .viral_metrics import ViralMetrics

logger = logging.getLogger(__name__)

class YouTubeScout:
    def __init__(self, max_results: int = 25):
        self.max_results = max_results
        self.ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',
            'skip_download': True,
            'ignoreerrors': True,
        }

    def search_viral_shorts(self, query: str) -> List[Dict[str, Any]]:
        """
        Searches YouTube Shorts matching query and ranks them by viral velocity.
        """
        search_query = f"ytsearch{self.max_results}:{query}"
        results = []

        try:
            with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
                info = ydl.extract_info(search_query, download=False)
                if not info or 'entries' not in info:
                    logger.warning(f"No results found for query: {query}")
                    return []

                current_time = datetime.now(timezone.utc)

                for entry in info['entries']:
                    if not entry:
                        continue
                    
                    duration = entry.get('duration')
                    # Keep only short-form videos (<= 65 seconds)
                    if duration and duration > 65:
                        continue

                    # Parse upload date
                    pub_str = entry.get('upload_date')
                    published_at = None
                    if pub_str:
                        try:
                            published_at = datetime.strptime(pub_str, "%Y%m%d").replace(tzinfo=timezone.utc)
                        except Exception:
                            pass

                    if not published_at:
                        timestamp = entry.get('timestamp')
                        if timestamp:
                            published_at = datetime.fromtimestamp(timestamp, timezone.utc)
                        else:
                            published_at = current_time

                    views = entry.get('view_count') or 0
                    likes = entry.get('like_count') or 0
                    comments = entry.get('comment_count') or 0

                    velocity = ViralMetrics.calculate_velocity(views, published_at, current_time)
                    engagement = ViralMetrics.calculate_engagement_rate(views, likes, comments)

                    video_id = entry.get('id')
                    video_url = f"https://www.youtube.com/shorts/{video_id}" if video_id else entry.get('url')

                    results.append({
                        "platform": "YouTube Shorts",
                        "id": video_id,
                        "title": entry.get('title', ''),
                        "url": video_url,
                        "channel": entry.get('uploader', ''),
                        "channel_url": entry.get('uploader_url', ''),
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "duration": duration,
                        "published_at": published_at,
                        "viral_velocity": velocity,
                        "engagement_rate": engagement,
                        "tags": entry.get('tags', [])
                    })

            # Rank by viral velocity descending
            results.sort(key=lambda x: x["viral_velocity"], reverse=True)
            return results

        except Exception as e:
            logger.error(f"Error during YouTube search: {e}", exc_info=True)
            return []

    def download_reference_audio(self, video_url: str, output_path: str) -> Optional[str]:
        """Downloads audio of a viral reference video for pacing/style analysis."""
        dl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': output_path,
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
                ydl.download([video_url])
            return output_path if output_path.endswith('.mp3') else f"{output_path}.mp3"
        except Exception as e:
            logger.error(f"Failed to download audio reference: {e}")
            return None
