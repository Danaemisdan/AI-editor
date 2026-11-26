"""
Instagram Reels Scout
Discovers high-performing Instagram reels in the targeted genre via public explore
and search indexing, analyzing caption structure, viral hashtags, and posting velocity.
"""

import logging
import re
from datetime import datetime, timezone
from typing import List, Dict, Any
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

from .viral_metrics import ViralMetrics

logger = logging.getLogger(__name__)

class InstagramScout:
    def __init__(self, max_results: int = 15):
        self.max_results = max_results
        self.ddgs = DDGS()

    def search_viral_reels(self, query: str) -> List[Dict[str, Any]]:
        """
        Finds trending Instagram Reels indexed in the given art / visual genre.
        """
        search_term = f"site:instagram.com/reel/ {query}"
        results = []

        try:
            raw_results = self.ddgs.text(search_term, max_results=self.max_results)
            current_time = datetime.now(timezone.utc)

            for item in raw_results:
                url = item.get("href", "")
                title = item.get("title", "")
                snippet = item.get("body", "")

                # Must be an Instagram reel
                if "/reel/" not in url:
                    continue

                # Extract reel ID
                match = re.search(r"/reel/([A-Za-z0-9_-]+)", url)
                reel_id = match.group(1) if match else "unknown"

                # Extract hashtags from snippet
                hashtags = re.findall(r"#\w+", snippet + " " + title)

                # Heuristic engagement extraction if present in snippet (e.g. "1.2M views", "45K likes")
                view_match = re.search(r"(\d+(\.\d+)?)[MK]?\s+views", snippet, re.IGNORECASE)
                views = 10000  # Baseline fallback
                if view_match:
                    num = float(view_match.group(1))
                    if 'M' in view_match.group(0).upper():
                        views = int(num * 1_000_000)
                    elif 'K' in view_match.group(0).upper():
                        views = int(num * 1_000)
                    else:
                        views = int(num)

                # Estimated velocity calculation
                velocity = ViralMetrics.calculate_velocity(views, current_time)

                results.append({
                    "platform": "Instagram Reels",
                    "id": reel_id,
                    "title": title.replace(" - Instagram", ""),
                    "url": url,
                    "snippet": snippet,
                    "views": views,
                    "viral_velocity": velocity,
                    "hashtags": list(set(hashtags)),
                    "published_at": current_time
                })

            return results

        except Exception as e:
            logger.warning(f"Instagram scout search encountered error: {e}")
            return []
