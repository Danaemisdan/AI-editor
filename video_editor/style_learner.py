"""
AI Style Learner
Extracts the editing DNA from any viral reference video:
- Average shot length (cut frequency via scene change detection)
- Speech velocity (Words-Per-Minute & pause duration)
- Audio energy profile
- Subtitle rhythm and pacing
Saves learned styles into reusable style profile JSONs.
"""

import os
import re
import json
import subprocess
import logging
from typing import Dict, Any

from .audio_transcriber import AudioTranscriber
from .silence_remover import SilenceRemover

logger = logging.getLogger(__name__)

class StyleLearner:
    def __init__(self, styles_dir: str = "styles"):
        self.styles_dir = styles_dir
        os.makedirs(self.styles_dir, exist_ok=True)
        self.transcriber = AudioTranscriber(model_size="tiny") # lightweight model
        self.silence_remover = SilenceRemover()

    def detect_scene_cuts(self, video_path: str) -> Dict[str, Any]:
        """
        Runs scene detection via FFmpeg to calculate cut frequency and shot pacing.
        """
        cmd = [
            "ffmpeg", "-hide_banner", "-i", video_path,
            "-filter_complex", "select='gt(scene,0.25)',showinfo",
            "-f", "null", "-"
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        
        timestamps = []
        for line in proc.stderr.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:\s*([0-9.]+)", line)
                if m:
                    timestamps.append(float(m.group(1)))

        total_duration = self.silence_remover.get_video_duration(video_path)
        num_cuts = len(timestamps)

        # Average Shot Length (ASL)
        asl = round(total_duration / max(1, num_cuts), 2) if num_cuts > 0 else 3.5

        return {
            "total_cuts": num_cuts,
            "duration": total_duration,
            "average_shot_length_sec": max(1.2, min(5.0, asl)),
            "cut_timestamps": timestamps[:20]  # sample of first 20 cuts
        }

    def learn_style_from_video(self, reference_video: str, style_name: str) -> Dict[str, Any]:
        """
        Analyzes reference video and outputs a custom style profile.
        """
        print(f"\n[1/3] Learning visual cut cadence from {reference_video}...")
        scene_info = self.detect_scene_cuts(reference_video)
        asl = scene_info["average_shot_length_sec"]

        print(f"[2/3] Analyzing speech velocity and pause intervals...")
        transcript = self.transcriber.transcribe_with_words(reference_video)
        
        total_words = len(transcript["words"])
        duration = transcript["duration"] or 1.0
        words_per_minute = round((total_words / duration) * 60, 1)

        # Measure pause durations between words
        pauses = []
        words = transcript["words"]
        for i in range(len(words) - 1):
            gap = words[i+1]["start"] - words[i]["end"]
            if gap > 0.15:
                pauses.append(gap)

        avg_pause = round(sum(pauses) / len(pauses), 2) if pauses else 0.35
        # Set silence cut threshold slightly tighter than reference's average pause
        recommended_silence_threshold = max(0.25, min(0.45, avg_pause * 0.9))

        print(f"[3/3] Synthesizing learned style profile: '{style_name}'...")
        
        # Build style profile
        profile = {
            "style_name": style_name,
            "reference_file": os.path.basename(reference_video),
            "derived_metrics": {
                "words_per_minute": words_per_minute,
                "average_shot_length_sec": asl,
                "average_pause_sec": avg_pause
            },
            "video_editor": {
                # Tightness of jump cuts learned from reference
                "silence_threshold_db": -32.0,
                "min_silence_duration": round(recommended_silence_threshold, 2),
                "padding_duration": 0.06,

                # Visual punch-in zoom frequency matching reference cut cadence
                "punch_in_scale": 1.16 if asl <= 2.5 else 1.12,
                "punch_in_interval_sec": round(max(2.5, min(4.5, asl)), 1),
                
                # Subtitle typography
                "subtitles": {
                    "enabled": True,
                    "font_name": "Arial",
                    "font_size": 44 if words_per_minute > 150 else 40,
                    "words_per_batch": 2 if words_per_minute > 140 else 3,
                    "primary_color": "&H00FFFFFF",
                    "highlight_color": "&H0000FFFF",  # Vivid yellow
                    "outline_color": "&H00000000",
                    "outline_width": 3.5,
                    "uppercase": True,
                    "position_vertical_percent": 72
                }
            }
        }

        output_path = os.path.join(self.styles_dir, f"{style_name}.json")
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(profile, f, indent=2)

        print(f"✨ Learned Style Profile Saved to: {output_path}")
        return profile
