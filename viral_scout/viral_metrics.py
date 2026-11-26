"""
Viral Metrics Engine
Calculates viral velocity, engagement momentum, and optimal posting time distributions.
"""

from datetime import datetime, timezone
from typing import Dict, List, Any
import math

class ViralMetrics:
    @staticmethod
    def calculate_velocity(views: int, published_at: datetime, current_time: datetime = None) -> float:
        """
        Calculates views per hour with time decay.
        High velocity in the first 2-72 hours indicates viral algorithmic pickup.
        """
        if current_time is None:
            current_time = datetime.now(timezone.utc)
            
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)

        delta_hours = max((current_time - published_at).total_seconds() / 3600.0, 0.25)
        
        # Velocity with non-linear decay weighting (early hours matter exponentially more)
        # For videos under 48h, standard views/hr. Beyond that, apply decay factor
        raw_vph = views / delta_hours
        decay_factor = 1.0 / (1.0 + math.log1p(delta_hours / 24.0))
        weighted_velocity = raw_vph * decay_factor
        
        return round(weighted_velocity, 2)

    @staticmethod
    def calculate_engagement_rate(views: int, likes: int, comments: int) -> float:
        """Calculates percentage engagement rate."""
        if views <= 0:
            return 0.0
        interactions = (likes or 0) + (comments or 0) * 2  # Comments weighted 2x
        return round((interactions / views) * 100, 2)

    @staticmethod
    def analyze_posting_times(video_records: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyzes historical viral videos to find the statistically highest-performing
        days of the week and hours of the day (Local / UTC).
        """
        day_buckets = {i: {"views": 0, "count": 0, "velocity_sum": 0.0} for i in range(7)}
        hour_buckets = {i: {"views": 0, "count": 0, "velocity_sum": 0.0} for i in range(24)}
        
        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

        for item in video_records:
            pub_date = item.get("published_at")
            if not pub_date:
                continue
                
            views = item.get("views", 0)
            velocity = item.get("viral_velocity", 0.0)
            
            day_idx = pub_date.weekday()
            hour_idx = pub_date.hour
            
            day_buckets[day_idx]["views"] += views
            day_buckets[day_idx]["count"] += 1
            day_buckets[day_idx]["velocity_sum"] += velocity
            
            hour_buckets[hour_idx]["views"] += views
            hour_buckets[hour_idx]["count"] += 1
            hour_buckets[hour_idx]["velocity_sum"] += velocity

        # Rank days
        ranked_days = []
        for d_idx, stats in day_buckets.items():
            if stats["count"] > 0:
                avg_velocity = stats["velocity_sum"] / stats["count"]
                ranked_days.append({
                    "day": day_names[d_idx],
                    "day_index": d_idx,
                    "count": stats["count"],
                    "avg_velocity": round(avg_velocity, 2)
                })
        ranked_days.sort(key=lambda x: x["avg_velocity"], reverse=True)

        # Rank hours
        ranked_hours = []
        for h_idx, stats in hour_buckets.items():
            if stats["count"] > 0:
                avg_velocity = stats["velocity_sum"] / stats["count"]
                ranked_hours.append({
                    "hour": f"{h_idx:02d}:00",
                    "hour_index": h_idx,
                    "count": stats["count"],
                    "avg_velocity": round(avg_velocity, 2)
                })
        ranked_hours.sort(key=lambda x: x["avg_velocity"], reverse=True)

        top_days = [d["day"] for d in ranked_days[:3]] if ranked_days else ["Friday", "Saturday", "Sunday"]
        top_hours = [h["hour"] for h in ranked_hours[:3]] if ranked_hours else ["18:00", "20:00", "12:00"]

        return {
            "best_days": top_days,
            "best_hours_utc": top_hours,
            "day_rankings": ranked_days,
            "hour_rankings": ranked_hours
        }
