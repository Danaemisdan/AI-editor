"""
Viral Scout Aggregate Engine
Scouts both YouTube Shorts and Instagram Reels, aggregates viral benchmarks,
and determines the optimal day/time windows for posting.
"""

import json
from typing import Dict, Any, List
from .youtube_scout import YouTubeScout
from .instagram_scout import InstagramScout
from .viral_metrics import ViralMetrics
from .chrome_scout import StealthChromeScout

__all__ = [
    "YouTubeScout",
    "InstagramScout",
    "ViralMetrics",
    "StealthChromeScout",
    "ViralScoutOrchestrator",
]

class ViralScoutOrchestrator:
    def __init__(self, config: Dict[str, Any]):
        self.config = config.get("viral_scout", {})
        self.keywords = self.config.get("keywords", ["#streetart #shorts"])
        self.max_results = self.config.get("max_results_per_query", 20)
        
        self.yt_scout = YouTubeScout(max_results=self.max_results)
        self.ig_scout = InstagramScout(max_results=self.max_results)

    def run_full_scout(self) -> Dict[str, Any]:
        """
        Runs comprehensive scout across all configured keywords and platforms.
        """
        all_videos: List[Dict[str, Any]] = []

        for kw in self.keywords:
            # 1. YouTube Shorts
            yt_res = self.yt_scout.search_viral_shorts(kw)
            all_videos.extend(yt_res)

            # 2. Instagram Reels
            ig_res = self.ig_scout.search_viral_reels(kw)
            all_videos.extend(ig_res)

        # Remove duplicates
        seen_urls = set()
        unique_videos = []
        for v in all_videos:
            if v["url"] not in seen_urls:
                seen_urls.add(v["url"])
                unique_videos.append(v)

        # Sort all by viral velocity
        unique_videos.sort(key=lambda x: x.get("viral_velocity", 0), reverse=True)

        # Analyze optimal posting times based on top performers
        posting_analysis = ViralMetrics.analyze_posting_times(unique_videos)

        # Extract trending hashtags
        all_tags = []
        for v in unique_videos:
            all_tags.extend(v.get("tags", []))
            all_tags.extend(v.get("hashtags", []))

        tag_counts: Dict[str, int] = {}
        for tag in all_tags:
            tag_clean = tag.lower().strip()
            if not tag_clean.startswith("#"):
                tag_clean = f"#{tag_clean}"
            if len(tag_clean) > 2:
                tag_counts[tag_clean] = tag_counts.get(tag_clean, 0) + 1

        top_hashtags = sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[:15]

        report = {
            "total_analyzed": len(unique_videos),
            "top_viral_performers": unique_videos[:10],
            "optimal_posting_times": posting_analysis,
            "top_trending_hashtags": [t[0] for t in top_hashtags],
            "recommendations": {
                "best_days": posting_analysis["best_days"],
                "best_hours_utc": posting_analysis["best_hours_utc"],
                "pacing_notes": "Viral clips maintain an average shot length of 1.2s to 2.4s. The hook must land within 2.5 seconds."
            }
        }

        return report
