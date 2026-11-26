"""
Visual Frame & Motion Analyzer
Analyzes video frames with OpenCV to identify peak-action windows, visual sharpness,
motion energy, and high-retention cinematic segments. Eliminates random slicing.
"""

import os
import logging
from typing import Dict, Any, List, Tuple, Optional

logger = logging.getLogger(__name__)

class VisualFrameAnalyzer:
    @staticmethod
    def analyze_clip_segments(video_path: str, desired_duration: float = 3.0, sample_fps: float = 4.0) -> Dict[str, Any]:
        """
        Scans frames across the video file, computing:
        - Motion energy (pixel movement between frames)
        - Visual sharpness (Laplacian variance: filters out blurry frames)
        - Peak action window (finds optimal start_trim and end_trim)
        """
        if not os.path.exists(video_path):
            return {
                "start_trim": 0.0,
                "end_trim": desired_duration,
                "motion_score": 50.0,
                "sharpness_score": 50.0,
                "action_peak_sec": 0.0
            }

        try:
            import cv2
            import numpy as np

            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                return {"start_trim": 0.0, "end_trim": desired_duration, "motion_score": 50.0}

            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / max(1.0, fps)

            if duration <= desired_duration:
                cap.release()
                return {
                    "start_trim": 0.0,
                    "end_trim": round(duration, 2),
                    "motion_score": 75.0,
                    "sharpness_score": 80.0,
                    "action_peak_sec": round(duration / 2.0, 2)
                }

            # Sample frames at sample_fps intervals
            step = max(1, int(fps / sample_fps))
            frame_scores = []  # List of (timestamp_sec, motion, sharpness)

            prev_gray = None
            f_idx = 0

            while f_idx < total_frames:
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                ret, frame = cap.read()
                if not ret or frame is None:
                    break

                # Downscale for ultra-fast processing (< 50ms)
                small = cv2.resize(frame, (320, 180))
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

                # 1. Sharpness / Focus (Laplacian variance)
                sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

                # 2. Motion Energy (Difference from previous sampled frame)
                motion = 0.0
                if prev_gray is not None:
                    diff = cv2.absdiff(gray, prev_gray)
                    motion = float(np.mean(diff))

                prev_gray = gray
                t_sec = f_idx / fps
                frame_scores.append((t_sec, motion, sharpness))
                f_idx += step

            cap.release()

            if not frame_scores:
                return {"start_trim": 0.0, "end_trim": desired_duration, "motion_score": 50.0}

            # Normalize sharpness and motion to 0-100 scales
            max_motion = max((s[1] for s in frame_scores), default=1.0) or 1.0
            max_sharp = max((s[2] for s in frame_scores), default=1.0) or 1.0

            normalized = [
                (t, (m / max_motion) * 60.0 + (sh / max_sharp) * 40.0)
                for t, m, sh in frame_scores
            ]

            # Slide a window of desired_duration to find the highest-energy segment
            best_start = 0.0
            best_window_score = -1.0
            win_dur = float(desired_duration)

            for i, (t_start, _) in enumerate(normalized):
                if t_start + win_dur > duration + 0.1:
                    break
                # Average score in window [t_start, t_start + win_dur]
                win_scores = [score for t, score in normalized if t_start <= t <= t_start + win_dur]
                if win_scores:
                    avg_win = sum(win_scores) / len(win_scores)
                    if avg_win > best_window_score:
                        best_window_score = avg_win
                        best_start = t_start

            best_end = round(min(duration, best_start + win_dur), 2)
            best_start = round(best_start, 2)

            return {
                "start_trim": best_start,
                "end_trim": best_end,
                "motion_score": round(best_window_score, 1),
                "duration": round(best_end - best_start, 2),
                "action_peak_sec": round((best_start + best_end) / 2.0, 2)
            }

        except Exception as e:
            logger.debug(f"Visual frame analysis fallback for {video_path}: {e}")
            return {
                "start_trim": 0.0,
                "end_trim": desired_duration,
                "motion_score": 50.0
            }
