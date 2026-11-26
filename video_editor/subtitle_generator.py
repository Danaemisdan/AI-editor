"""
Viral Animated Subtitle Generator
Generates high-retention Advanced SubStation Alpha (.ass) subtitles with:
- Word-by-word dynamic highlighting
- Multiple viral font styles (Impact, Arial Black, Helvetica Neue, Futura, etc.)
- Smart video content placement (OpenCV edge energy detection for Top vs Bottom placement)
- Style presets: Hormozi, MrBeast, TikTok Clean, Cinematic
- Support for custom user-edited lines and timestamps
"""

import os
import re
import logging
from typing import List, Dict, Any, Optional
import cv2
import numpy as np

logger = logging.getLogger(__name__)

PRESETS = {
    "hormozi": {
        "font_name": "Impact",
        "font_size": 52,
        "primary_color": "&H00FFFFFF",    # White
        "highlight_color": "&H0000FFFF",  # Vivid Yellow
        "outline_color": "&H00000000",    # Black
        "outline_width": 4.5,
        "uppercase": True,
        "words_per_batch": 2,
    },
    "mrbeast": {
        "font_name": "Arial Black",
        "font_size": 54,
        "primary_color": "&H0000FFFF",    # Yellow
        "highlight_color": "&H00FFFF00",  # Vivid Cyan
        "outline_color": "&H00000000",    # Heavy Black
        "outline_width": 5.5,
        "uppercase": True,
        "words_per_batch": 1,
    },
    "tiktok": {
        "font_name": "Helvetica Neue",
        "font_size": 46,
        "primary_color": "&H00FFFFFF",    # Pure White
        "highlight_color": "&H00F8BD38",  # Cyan highlight
        "outline_color": "&H00000000",
        "outline_width": 3.0,
        "uppercase": False,
        "words_per_batch": 3,
    },
    "cinematic": {
        "font_name": "Futura",
        "font_size": 42,
        "primary_color": "&H00E4E4E7",    # Off-white
        "highlight_color": "&H0081B910",  # Emerald
        "outline_color": "&H00000000",
        "outline_width": 2.5,
        "uppercase": True,
        "words_per_batch": 3,
    }
}

class SubtitleGenerator:
    def __init__(self, config: Dict[str, Any] = None):
        cfg = (config or {}).get("subtitles", {})
        preset_name = cfg.get("preset", "hormozi").lower()
        base_preset = PRESETS.get(preset_name, PRESETS["hormozi"]).copy()

        self.font_name = cfg.get("font_name") or base_preset["font_name"]
        self.font_size = int(cfg.get("font_size") or base_preset["font_size"])
        self.words_per_batch = int(cfg.get("words_per_batch") or base_preset["words_per_batch"])
        self.primary_color = cfg.get("primary_color") or base_preset["primary_color"]
        self.highlight_color = cfg.get("highlight_color") or base_preset["highlight_color"]
        self.outline_color = cfg.get("outline_color") or base_preset["outline_color"]
        self.outline_width = float(cfg.get("outline_width") or base_preset["outline_width"])
        self.uppercase = cfg.get("uppercase", base_preset.get("uppercase", True))
        self.position = cfg.get("position", "smart")  # "smart", "bottom", "top", "middle"
        self.margin_v = int(cfg.get("margin_v", 260))

    @staticmethod
    def hex_to_ass_color(hex_str: str) -> str:
        """Converts web hex #RRGGBB into ASS &HAABBGGRR."""
        if not hex_str:
            return "&H00FFFFFF"
        clean = hex_str.replace("#", "").strip()
        if len(clean) == 6:
            r = clean[0:2]
            g = clean[2:4]
            b = clean[4:6]
            return f"&H00{b.upper()}{g.upper()}{r.upper()}"
        return "&H00FFFFFF"

    @staticmethod
    def detect_video_caption_placement(video_path: str) -> str:
        """
        Analyzes visual density & edge energy across video frames using OpenCV.
        If the bottom 30% has dense visual action/details (hands, painting, art, UI)
        while the top 30% is clean/open, returns 'top'. Otherwise returns 'bottom'.
        """
        if not os.path.exists(video_path):
            return "bottom"
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                return "bottom"

            top_energy = 0
            bottom_energy = 0
            frames_checked = 0

            while frames_checked < 20:
                ret, frame = cap.read()
                if not ret:
                    break
                h, w, _ = frame.shape
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 100, 200)

                top_slice = edges[0:int(h * 0.30), :]
                bot_slice = edges[int(h * 0.70):h, :]

                top_energy += int(np.sum(top_slice > 0))
                bottom_energy += int(np.sum(bot_slice > 0))
                frames_checked += 1

            cap.release()

            # If bottom is noticeably busier than top (>35% more edge energy), recommend 'top'
            if bottom_energy > top_energy * 1.35:
                return "top"
            return "bottom"
        except Exception as e:
            logger.warning(f"Failed to detect video placement: {e}")
            return "bottom"

    def _format_time(self, seconds: float) -> str:
        """Converts seconds into ASS time format: H:MM:SS.cs"""
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int(round((seconds - int(seconds)) * 100))
        if cs >= 100:
            cs = 99
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def generate_ass(
        self,
        words: List[Dict[str, Any]],
        output_ass_path: str,
        video_width: int = 1080,
        video_height: int = 1920,
        video_path_for_analysis: Optional[str] = None,
        custom_placement: Optional[str] = None,
        custom_lines: Optional[List[Dict[str, Any]]] = None
    ) -> str:
        """
        Creates an .ass file with dynamic word highlight effects for 9:16 vertical shorts.
        """
        chosen_pos = custom_placement or self.position

        # Smart placement analysis via OpenCV
        if chosen_pos == "smart":
            if video_path_for_analysis and os.path.exists(video_path_for_analysis):
                chosen_pos = self.detect_video_caption_placement(video_path_for_analysis)
            else:
                chosen_pos = "bottom"

        # Determine ASS alignment and margin
        if chosen_pos == "top":
            alignment = 8  # Top-center
            margin_v = self.margin_v or 260
        elif chosen_pos == "middle":
            alignment = 5  # Middle-center
            margin_v = 0
        else:
            alignment = 2  # Bottom-center
            margin_v = self.margin_v or 260

        header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{self.font_name},{self.font_size},{self.primary_color},&H000000FF,{self.outline_color},&H80000000,-1,0,0,0,100,100,1,0,1,{self.outline_width},1.5,{alignment},40,40,{margin_v},1
Style: Highlight,{self.font_name},{self.font_size},{self.highlight_color},&H000000FF,{self.outline_color},&H80000000,-1,0,0,0,108,108,1,0,1,{self.outline_width + 1.0},2.0,{alignment},40,40,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

        events = []

        # If user passed custom edited lines, render those
        if custom_lines and len(custom_lines) > 0:
            for item in custom_lines:
                text = item.get("text", "").strip()
                if not text:
                    continue
                start_s = float(item.get("start", 0.0))
                end_s = float(item.get("end", start_s + 1.5))
                if end_s <= start_s:
                    end_s = start_s + 1.5

                if self.uppercase:
                    text = text.upper()

                # Highlight the first or emphasized word
                parts = text.split(" ")
                if len(parts) > 1:
                    formatted = f"{{\\c{self.highlight_color}\\fscx110\\fscy110}}{parts[0]}{{\\r}} " + " ".join([f"{{\\c{self.primary_color}}}{p}{{\\r}}" for p in parts[1:]])
                else:
                    formatted = f"{{\\c{self.highlight_color}\\fscx110\\fscy110}}{text}{{\\r}}"

                events.append(f"Dialogue: 0,{self._format_time(start_s)},{self._format_time(end_s)},Default,,0,0,0,,{formatted}")

        elif words and len(words) > 0:
            # Group words into speech chunks with pause boundary detection (never bridge silent intervals)
            chunks = []
            cur_chunk = []
            for w in words:
                if not cur_chunk:
                    cur_chunk.append(w)
                else:
                    gap = w["start"] - cur_chunk[-1]["end"]
                    if gap > 0.65 or len(cur_chunk) >= self.words_per_batch:
                        chunks.append(cur_chunk)
                        cur_chunk = [w]
                    else:
                        cur_chunk.append(w)
            if cur_chunk:
                chunks.append(cur_chunk)

            for chunk in chunks:
                if not chunk:
                    continue

                chunk_start = chunk[0]["start"]
                chunk_end = chunk[-1]["end"]
                if chunk_end - chunk_start < 0.25:
                    chunk_end = chunk_start + 0.35

                for active_idx, target_word in enumerate(chunk):
                    w_start = target_word["start"]
                    w_end = target_word["end"]
                    frame_start = max(w_start, chunk_start)
                    frame_end = min(w_end, chunk_end)
                    if frame_end <= frame_start:
                        frame_end = frame_start + 0.2

                    text_parts = []
                    for idx, w in enumerate(chunk):
                        raw_w = w["word"].upper() if self.uppercase else w["word"]
                        if idx == active_idx:
                            text_parts.append(f"{{\\c{self.highlight_color}\\fscx112\\fscy112}}{raw_w}{{\\r}}")
                        else:
                            text_parts.append(f"{{\\c{self.primary_color}}}{raw_w}{{\\r}}")

                    formatted_line = " ".join(text_parts)
                    start_str = self._format_time(frame_start)
                    end_str = self._format_time(frame_end)
                    events.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{formatted_line}")

        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write(header + "\n".join(events) + "\n")

        return output_ass_path
