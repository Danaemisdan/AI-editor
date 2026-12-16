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
        "font_size": 66,
        "primary_color": "&H00FFFFFF",    # White
        "highlight_color": "&H0000E6FF",  # Vivid Yellow
        "outline_color": "&H00000000",    # Black
        "outline_width": 5.0,
        "uppercase": True,
        "words_per_batch": 3,
    },
    "slumart": {
        "font_name": "Impact",
        "font_size": 64,
        "primary_color": "&H00FFFFFF",    # Crisp White
        "highlight_color": "&H000BB9F5",  # Slum Art Amber Gold (#F5B90B)
        "outline_color": "&H00000000",    # Deep Black outline
        "outline_width": 5.0,
        "uppercase": True,
        "words_per_batch": 3,
    },
    "mrbeast": {
        "font_name": "Arial Black",
        "font_size": 64,
        "primary_color": "&H0000FFFF",    # Yellow
        "highlight_color": "&H00FFFF00",  # Vivid Cyan
        "outline_color": "&H00000000",    # Heavy Black
        "outline_width": 5.5,
        "uppercase": True,
        "words_per_batch": 2,
    },
    "tiktok": {
        "font_name": "Helvetica Neue",
        "font_size": 56,
        "primary_color": "&H00FFFFFF",    # Pure White
        "highlight_color": "&H00F8BD38",  # Cyan highlight
        "outline_color": "&H00000000",
        "outline_width": 3.5,
        "uppercase": False,
        "words_per_batch": 3,
    },
    "cinematic": {
        "font_name": "Futura",
        "font_size": 52,
        "primary_color": "&H00E4E4E7",    # Off-white
        "highlight_color": "&H000B9EF5",  # Warm Amber
        "outline_color": "&H00000000",
        "outline_width": 3.5,
        "uppercase": False,
        "words_per_batch": 4,
    },
    "netflix_bar": {
        "font_name": "Arial",
        "font_size": 54,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H00FFFFFF",
        "outline_color": "&H00000000",
        "back_color": "&H9909090B",
        "border_style": 3,
        "outline_width": 2.5,
        "uppercase": False,
        "words_per_batch": 4,
    },
    "neon_crimson": {
        "font_name": "Impact",
        "font_size": 62,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H004444EF",  # Crimson Red (#EF4444 in BGR)
        "outline_color": "&H00000000",
        "outline_width": 5.5,
        "uppercase": True,
        "words_per_batch": 3,
    },
    "emerald_pulse": {
        "font_name": "Arial Black",
        "font_size": 60,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H0080DE4A",  # Bright Emerald (#4ADE80 in BGR)
        "outline_color": "&H00000000",
        "outline_width": 4.8,
        "uppercase": False,
        "words_per_batch": 3,
    },
    "royal_purple": {
        "font_name": "Impact",
        "font_size": 62,
        "primary_color": "&H00FAF5FF",
        "highlight_color": "&H00F755A8",  # Violet Pop (#A855F7 in BGR)
        "outline_color": "&H0012071F",
        "outline_width": 5.0,
        "uppercase": True,
        "words_per_batch": 3,
    },
    "outline_mono": {
        "font_name": "Helvetica Neue",
        "font_size": 58,
        "primary_color": "&H00FFFFFF",
        "highlight_color": "&H00D4D4D8",
        "outline_color": "&H00000000",
        "outline_width": 6.0,
        "uppercase": False,
        "words_per_batch": 3,
    },
}

# Known ASR phonetic misrecognitions for Slum Art Foundation footage
DOMAIN_WORD_FIXES = {
    "yajora": "Ijora",
    "adora": "Ijora",
    "ijorabadiya": "Ijora Badia",
    "badea": "Badia",
    "badia": "Badia",
    "slamat": "Slum Art",
    "slomart": "Slum Art",
    "anidenle": "Adenle",
    "adenle": "Adenle",
    "adenley": "Adenle",
    "adetunwase": "Adetunwase",
    "adetinoise": "Adetunwase",
    "zayn": "Zain",
    "asha": "Asher",
    "2122": "222",
}

class SubtitleGenerator:
    def __init__(self, config: Dict[str, Any] = None):
        cfg = (config or {}).get("subtitles", {})
        preset_name = cfg.get("preset", "hormozi").lower()
        base_preset = PRESETS.get(preset_name, PRESETS["hormozi"]).copy()

        self.font_name = cfg.get("font_name") or base_preset["font_name"]
        try:
            self.font_scale = max(0.55, min(2.0, float(cfg.get("caption_scale") or cfg.get("font_scale") or 1.0)))
        except (TypeError, ValueError):
            self.font_scale = 1.0
        self.font_size = int(cfg.get("font_size") or base_preset["font_size"])
        self.words_per_batch = int(cfg.get("words_per_batch") or base_preset["words_per_batch"])
        self.primary_color = cfg.get("primary_color") or base_preset["primary_color"]
        self.highlight_color = cfg.get("highlight_color") or base_preset["highlight_color"]
        self.outline_color = cfg.get("outline_color") or base_preset["outline_color"]
        self.outline_width = float(cfg.get("outline_width") or base_preset["outline_width"])
        self.back_color = cfg.get("back_color") or base_preset.get("back_color", "&HC0000000")
        self.border_style = int(cfg.get("border_style") or base_preset.get("border_style", 1))
        self.uppercase = cfg.get("uppercase", base_preset.get("uppercase", True))
        self.position = cfg.get("position", "smart")  # "smart", "bottom", "top", "middle"
        self.margin_v = int(cfg.get("margin_v", 350))

    @staticmethod
    def clean_words(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Applies lightweight domain proper-noun corrections and hyphen/contraction merging
        to ASR word tokens while keeping original timestamps intact.
        """
        if not words:
            return []
        merged: List[Dict[str, Any]] = []
        for raw_w in words:
            w = dict(raw_w)
            txt = w.get("word", "").strip()
            if not txt:
                continue
            # Merge orphan leading hyphens/apostrophe fragments (e.g., "VOICE" + "-less" -> "VOICELESS", "it" + "'s" -> "it's")
            if merged and (txt.startswith("-") or txt.startswith("'")):
                prev = merged[-1]
                frag = txt[1:] if txt.startswith("-") and prev["word"].lower().endswith(("voice", "life", "mind", "self")) else txt
                if prev["word"].lower() == "co" and txt.startswith("-"):
                    frag = txt
                prev["word"] = prev["word"] + frag
                prev["end"] = max(prev["end"], w.get("end", prev["end"]))
                continue
            merged.append(w)

        cleaned = []
        i = 0
        n = len(merged)
        while i < n:
            w = dict(merged[i])
            txt = w.get("word", "").strip()
            low = txt.lower().strip(".,!?।|")
            next_low = merged[i + 1].get("word", "").strip().lower().strip(".,!?।|") if i + 1 < n else ""
            next2_low = merged[i + 2].get("word", "").strip().lower().strip(".,!?।|") if i + 2 < n else ""

            if low == "my" and next_low == "freedom" and next2_low.startswith("day"):
                w_end = merged[i + 2].get("end", w.get("end", 0.0))
                cleaned.append({"word": "#MyFreedomDay", "start": w["start"], "end": w_end})
                i += 3
                continue
            if low == "adit" and next_low == "nwase":
                w_end = merged[i + 1].get("end", w.get("end", 0.0))
                punct = "." if merged[i + 1].get("word", "").strip().endswith(".") else ""
                cleaned.append({"word": f"Adetunwase{punct}", "start": w["start"], "end": w_end})
                i += 2
                continue
            if low == "modern" and next_low == "disability":
                w_end = merged[i + 1].get("end", w.get("end", 0.0))
                cleaned.append({"word": "modern", "start": w["start"], "end": w["end"]})
                cleaned.append({"word": "slavery", "start": merged[i + 1]["start"], "end": w_end})
                i += 2
                continue
            if low == "sending" and next_low == "reporters":
                w_end = merged[i + 1].get("end", w.get("end", 0.0))
                cleaned.append({"word": "CNN", "start": w["start"], "end": w["end"]})
                cleaned.append({"word": "reporters", "start": merged[i + 1]["start"], "end": w_end})
                i += 2
                continue
            if low == "thank" and next_low == "for" and next2_low.startswith("themselves"):
                w["word"] = "fend"
                cleaned.append(w)
                i += 1
                continue
            if low in DOMAIN_WORD_FIXES:
                punct = ""
                if txt and txt[-1] in ".,!?":
                    punct = txt[-1]
                w["word"] = DOMAIN_WORD_FIXES[low] + punct
            cleaned.append(w)
            i += 1
        return cleaned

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

    @staticmethod
    def resolve_indic_font_and_case(
        sample_text: str,
        requested_font: str,
        requested_uppercase: bool,
        language_hint: Optional[str] = None,
    ) -> tuple[str, bool, bool]:
        """
        Ensures Telugu, Hindi (Devanagari), Tamil, Malayalam, and Kannada scripts resolve cleanly to
        installed system fonts (e.g. Kohinoor Telugu / Kohinoor Devanagari / Tamil Sangam MN /
        Malayalam Sangam MN / Kannada Sangam MN) and preserves native casing.
        Returns (effective_font, effective_uppercase, is_indic_script).
        """
        has_telugu = any("\u0c00" <= ch <= "\u0c7f" for ch in sample_text)
        has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in sample_text)
        has_tamil = any("\u0b80" <= ch <= "\u0bff" for ch in sample_text)
        has_malayalam = any("\u0d00" <= ch <= "\u0d7f" for ch in sample_text)
        has_kannada = any("\u0c80" <= ch <= "\u0cff" for ch in sample_text)
        lang_l = (language_hint or "").strip().lower()

        if has_telugu or (not (has_devanagari or has_tamil or has_malayalam or has_kannada) and lang_l in ("te", "telugu") and any(ord(c) > 127 for c in sample_text)):
            return "Kohinoor Telugu", False, True
        if has_tamil or (not (has_telugu or has_devanagari or has_malayalam or has_kannada) and lang_l in ("ta", "tamil") and any(ord(c) > 127 for c in sample_text)):
            return "Tamil Sangam MN", False, True
        if has_malayalam or (not (has_telugu or has_devanagari or has_tamil or has_kannada) and lang_l in ("ml", "malayalam") and any(ord(c) > 127 for c in sample_text)):
            return "Malayalam Sangam MN", False, True
        if has_kannada or (not (has_telugu or has_devanagari or has_tamil or has_malayalam) and lang_l in ("kn", "kannada") and any(ord(c) > 127 for c in sample_text)):
            return "Kannada Sangam MN", False, True
        if has_devanagari or (lang_l in ("hi", "hindi") and any(ord(c) > 127 for c in sample_text)):
            return "Kohinoor Devanagari", False, True
        return requested_font, requested_uppercase, False

    def _append_animated_word_chunks(
        self,
        words: List[Dict[str, Any]],
        events: List[str],
        max_end_time: Optional[float] = None,
        eff_uppercase: Optional[bool] = None,
        is_indic: bool = False,
    ) -> None:
        """Group timed words cleanly and emit flicker-free, non-overlapping ASS Dialogue events."""
        cleaned_words = self.clean_words(words)
        use_upper = self.uppercase if eff_uppercase is None else eff_uppercase
        char_limit = 28 if is_indic else 22
        chunks = []
        cur_chunk = []
        cur_chars = 0
        for w in cleaned_words:
            w_txt = w.get("word", "").strip()
            if not w_txt:
                continue
            if not cur_chunk:
                cur_chunk.append(w)
                cur_chars = len(w_txt)
            else:
                prev_txt = cur_chunk[-1].get("word", "")
                gap = w["start"] - cur_chunk[-1]["end"]
                ends_sentence = prev_txt.endswith((".", "!", "?", "।"))
                ends_clause = prev_txt.endswith((",", ";", ":")) and len(cur_chunk) >= 2
                if (
                    gap > 0.55
                    or ends_sentence
                    or ends_clause
                    or len(cur_chunk) >= self.words_per_batch
                    or (cur_chars + 1 + len(w_txt)) > char_limit
                ):
                    chunks.append(cur_chunk)
                    cur_chunk = [w]
                    cur_chars = len(w_txt)
                else:
                    cur_chunk.append(w)
                    cur_chars += 1 + len(w_txt)
        if cur_chunk:
            chunks.append(cur_chunk)

        prev_event_end = 0.0
        for c_idx, chunk in enumerate(chunks):
            if not chunk:
                continue

            chunk_start = chunk[0]["start"]
            chunk_end = chunk[-1]["end"]
            if chunk_end - chunk_start < 0.25:
                chunk_end = chunk_start + 0.35
            next_chunk_start = chunks[c_idx + 1][0]["start"] if (c_idx + 1 < len(chunks) and chunks[c_idx + 1]) else None

            for active_idx, target_word in enumerate(chunk):
                w_start = target_word["start"]
                w_end = target_word["end"]
                frame_start = max(w_start, chunk_start, prev_event_end)
                if active_idx + 1 < len(chunk):
                    next_start = chunk[active_idx + 1]["start"]
                    frame_end = next_start if (next_start - w_end) <= 0.45 else max(w_end, next_start)
                else:
                    desired_end = max(w_end, chunk_end) + 0.08
                    bound = min([x for x in (next_chunk_start, max_end_time) if x is not None], default=desired_end)
                    frame_end = min(desired_end, bound)
                if frame_end <= frame_start:
                    if next_chunk_start is not None and active_idx + 1 == len(chunk):
                        frame_end = max(frame_start + 0.05, next_chunk_start)
                    else:
                        frame_end = frame_start + 0.15
                prev_event_end = frame_end

                text_parts = []
                for idx, w in enumerate(chunk):
                    raw_w = w["word"].upper() if use_upper else w["word"]
                    if idx == active_idx:
                        scale_tag = "\\fscx108\\fscy108" if is_indic else "\\fscx113\\fscy113"
                        text_parts.append(f"{{\\c{self.highlight_color}{scale_tag}}}{raw_w}{{\\r}}")
                    else:
                        text_parts.append(f"{{\\c{self.primary_color}}}{raw_w}{{\\r}}")

                formatted_line = " ".join(text_parts)
                events.append(
                    f"Dialogue: 0,{self._format_time(frame_start)},{self._format_time(frame_end)},Default,,0,0,0,,{formatted_line}"
                )

    def generate_ass(
        self,
        words: List[Dict[str, Any]],
        output_ass_path: str,
        video_width: int = 1080,
        video_height: int = 1920,
        video_path_for_analysis: Optional[str] = None,
        custom_placement: Optional[str] = None,
        custom_lines: Optional[List[Dict[str, Any]]] = None,
        prefer_custom: bool = False,
        language_hint: Optional[str] = None,
    ) -> str:
        """
        Creates an .ass file with dynamic word highlight effects for 9:16, 1:1, or 16:9 videos.
        Supports English, Telugu, and Hindi scripts alongside live ASR timing or AI-directed lines.
        """
        chosen_pos = custom_placement or self.position

        # Smart placement analysis via OpenCV
        if chosen_pos == "smart":
            if video_path_for_analysis and os.path.exists(video_path_for_analysis):
                chosen_pos = self.detect_video_caption_placement(video_path_for_analysis)
            else:
                chosen_pos = "bottom"

        # Determine ASS alignment and margin scaled gracefully to frame height
        vert_pad = max(110, int(round((self.margin_v or 260) * (video_height / 1920.0))))
        if chosen_pos == "top":
            alignment = 8  # Top-center
            margin_v = vert_pad
        elif chosen_pos == "middle":
            alignment = 5  # Middle-center
            margin_v = 0
        else:
            alignment = 2  # Bottom-center
            margin_v = vert_pad

        combined_sample = " ".join(
            [str(w.get("word", "")) for w in (words or [])]
            + [str(it.get("text", "")) for it in (custom_lines or []) if isinstance(it, dict)]
        )
        eff_font, eff_upper, is_indic = self.resolve_indic_font_and_case(
            combined_sample, self.font_name, self.uppercase, language_hint=language_hint
        )
        eff_font_size = max(26, int(round(self.font_size * (1.06 if is_indic else 1.0) * getattr(self, "font_scale", 1.0))))
        eff_spacing = 0.0 if is_indic else 1.5
        eff_outline = max(6.5, self.outline_width + 1.5) if is_indic else self.outline_width
        eff_shadow = 3.2 if is_indic else 2.2

        header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{eff_font},{eff_font_size},{self.primary_color},&H000000FF,{self.outline_color},{self.back_color},-1,0,0,0,100,100,{eff_spacing},0,{self.border_style},{eff_outline},{eff_shadow},{alignment},72,72,{margin_v},1
Style: Highlight,{eff_font},{eff_font_size},{self.highlight_color},&H000000FF,{self.outline_color},{self.back_color},-1,0,0,0,110,110,{eff_spacing},0,{self.border_style},{eff_outline + 1.2},{eff_shadow + 0.4},{alignment},72,72,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

        events: List[str] = []
        use_custom = bool(custom_lines and len(custom_lines) > 0 and (prefer_custom or not words))

        if use_custom:
            # Expand each custom/AI niche line cleanly on its own boundary without overlap
            valid_items = [it for it in custom_lines if str(it.get("text", "")).strip()]
            for l_idx, item in enumerate(valid_items):
                text = str(item.get("text", "")).strip()
                start_s = max(0.0, float(item.get("start", 0.0)))
                end_s = max(start_s + 0.6, float(item.get("end", start_s + 2.0)))
                next_line_s = float(valid_items[l_idx + 1].get("start", end_s)) if (l_idx + 1 < len(valid_items)) else None
                tokens = [t for t in text.split() if t]
                if not tokens:
                    continue
                step = (end_s - start_s) / len(tokens)
                line_words = [
                    {"word": tok, "start": start_s + idx * step, "end": start_s + (idx + 1) * step}
                    for idx, tok in enumerate(tokens)
                ]
                self._append_animated_word_chunks(line_words, events, max_end_time=next_line_s, eff_uppercase=eff_upper, is_indic=is_indic)
        elif words and len(words) > 0:
            self._append_animated_word_chunks(words, events, eff_uppercase=eff_upper, is_indic=is_indic)

        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write(header + "\n".join(events) + "\n")

        return output_ass_path
