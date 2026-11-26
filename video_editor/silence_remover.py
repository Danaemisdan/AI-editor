"""
Silence & Dead Air Remover
Analyzes audio using FFmpeg silencedetect, cuts dead pauses and hesitation,
and splices speech into punchy, high-retention viral jump cuts.
"""

import os
import re
import subprocess
import logging
from typing import List, Tuple

logger = logging.getLogger(__name__)

class SilenceRemover:
    def __init__(self, silence_threshold_db: float = -32.0, min_silence_sec: float = 0.35, padding_sec: float = 0.08):
        self.threshold_db = silence_threshold_db
        self.min_silence_sec = min_silence_sec
        self.padding_sec = padding_sec

    def detect_silence(self, input_video: str) -> List[Tuple[float, float]]:
        """
        Runs FFmpeg silencedetect to find all silent intervals [(start, end), ...].
        """
        cmd = [
            "ffmpeg", "-hide_banner", "-i", input_video,
            "-af", f"silencedetect=noise={self.threshold_db}dB:d={self.min_silence_sec}",
            "-f", "null", "-"
        ]
        
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stderr = proc.stderr

        silence_starts = []
        silence_ends = []
        for line in stderr.splitlines():
            if "silence_start:" in line:
                m = re.search(r"silence_start:\s*([0-9.]+)", line)
                if m:
                    silence_starts.append(float(m.group(1)))
            elif "silence_end:" in line:
                m = re.search(r"silence_end:\s*([0-9.]+)", line)
                if m:
                    silence_ends.append(float(m.group(1)))

        intervals = []
        for start, end in zip(silence_starts, silence_ends):
            if end > start:
                intervals.append((start, end))

        return intervals

    def get_video_duration(self, input_video: str) -> float:
        """Gets video duration in seconds via ffprobe."""
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", input_video
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            return float(res.stdout.strip())
        except Exception:
            return 0.0

    def compute_keep_segments(self, silences: List[Tuple[float, float]], total_duration: float) -> List[Tuple[float, float]]:
        """
        Inverts silence intervals into speech intervals to keep, applying padding.
        """
        if not silences:
            return [(0.0, total_duration)]

        keep = []
        cursor = 0.0

        for s_start, s_end in silences:
            # Speech chunk ends slightly into silence for natural breath
            speech_end = min(s_start + self.padding_sec, total_duration)
            if speech_end - cursor > 0.15:  # Keep chunks longer than 150ms
                keep.append((cursor, speech_end))
            # Next speech starts slightly before silence ends
            cursor = max(s_end - self.padding_sec, 0.0)

        if total_duration - cursor > 0.15:
            keep.append((cursor, total_duration))

        return keep

    def apply_jump_cuts(self, input_video: str, output_video: str) -> str:
        """
        Cuts dead space and reassembles audio/video.
        """
        duration = self.get_video_duration(input_video)
        if duration <= 0:
            logger.warning("Could not determine duration, skipping silence cuts.")
            return input_video

        silences = self.detect_silence(input_video)
        keep_segments = self.compute_keep_segments(silences, duration)

        if len(keep_segments) <= 1:
            logger.info("No significant silence detected. Keeping original cut.")
            return input_video

        logger.info(f"Cutting {len(silences)} pauses. Splicing {len(keep_segments)} speech segments...")

        # Build FFmpeg filter_complex
        filter_parts = []
        concat_inputs = []

        for idx, (start, end) in enumerate(keep_segments):
            filter_parts.append(
                f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{idx}];"
                f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{idx}];"
            )
            concat_inputs.append(f"[v{idx}][a{idx}]")

        filter_str = "".join(filter_parts) + "".join(concat_inputs) + f"concat=n={len(keep_segments)}:v=1:a=1[outv][outa]"

        cmd = [
            "ffmpeg", "-y", "-i", input_video,
            "-filter_complex", filter_str,
            "-map", "[outv]", "-map", "[outa]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            output_video
        ]

        logger.info(f"Executing jump-cut rendering to {output_video}...")
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0:
            logger.error(f"FFmpeg jump cut failed: {res.stderr.decode('utf-8', errors='ignore')}")
            return input_video

        return output_video
