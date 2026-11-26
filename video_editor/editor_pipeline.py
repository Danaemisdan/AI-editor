"""
Autonomous Viral Video Editor Pipeline
Integrates:
- Faster-Whisper local speech transcription
- Llama-3.2-3B local AI hook director & retention analysis
- Dynamic animated viral captions with font choices & OpenCV smart placement
- Royalty-free background music auto-mixing with intelligent audio ducking
- Organization watermark / logo badge overlay
- Cinematic blur-ins, fade-ins, fade-outs, and 9:16 punch zooms
"""

import os
import json
import logging
from typing import Dict, Any, Optional, List

from .silence_remover import SilenceRemover
from .audio_transcriber import AudioTranscriber
from .subtitle_generator import SubtitleGenerator
from .llm_director import LLMDirector
from .style_engine import StyleEngine
from .low_spec_optimizer import HardwareOptimizer

logger = logging.getLogger(__name__)

class VideoEditorPipeline:
    def __init__(self, config: Dict[str, Any] = None, style_name: Optional[str] = None):
        self.config = config or {}
        vcfg = self.config.get("video_editor", {})

        if style_name:
            style_file = os.path.join("styles", f"{style_name}.json")
            if os.path.exists(style_file):
                with open(style_file, "r", encoding="utf-8") as f:
                    profile = json.load(f)
                    vcfg.update(profile.get("video_editor", {}))

        self.hw = HardwareOptimizer.get_hardware_profile()
        self.silence_remover = SilenceRemover(
            silence_threshold_db=vcfg.get("silence_threshold_db", -32.0),
            min_silence_sec=vcfg.get("min_silence_duration", 0.35),
            padding_sec=vcfg.get("padding_duration", 0.08)
        )
        self.transcriber = AudioTranscriber(model_size=self.hw["whisper_model"])
        self.subtitle_gen = SubtitleGenerator(vcfg)
        self.llm_director = LLMDirector()
        self.style_engine = StyleEngine(vcfg)

        self.temp_dir = self.config.get("general", {}).get("temp_dir", "temp")
        self.output_dir = self.config.get("general", {}).get("output_dir", "output")
        os.makedirs(self.temp_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

    def process_video(
        self,
        input_video_path: str,
        music_track: Optional[str] = "assets/music/lofi_chill_vibe.mp3",
        watermark_path: Optional[str] = None,
        enable_blur_in: bool = True,
        enable_fades: bool = True,
        caption_preset: Optional[str] = "hormozi",
        caption_font: Optional[str] = "Impact",
        caption_position: Optional[str] = "smart",
        caption_custom_lines: Optional[List[Dict[str, Any]]] = None,
        music_start: float = 0.0,
        music_duration: Optional[float] = None,
        blur_duration: float = 0.45,
        skip_jump_cuts: bool = False,
        detect_existing_music: bool = True,
        enable_watermark: bool = False,
        watermark_position: str = "top_right",
        watermark_width: int = 280,
        watermark_motion: str = "ai_adaptive",
        sfx_cues: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Runs full production render on raw footage with custom captions & smart placement.
        """
        base_name = os.path.splitext(os.path.basename(input_video_path))[0]
        jump_cut_path = os.path.join(self.temp_dir, f"{base_name}_jumpcut.mp4")
        ass_path = os.path.join(self.temp_dir, f"{base_name}_subs.ass")
        output_video_path = os.path.join(self.output_dir, f"{base_name}_viral.mp4")
        metadata_path = os.path.join(self.output_dir, f"{base_name}_meta.json")

        # 1. Silence Cuts (skipped for pre-trimmed multi-clip timelines to prevent stripping b-roll/reveals)
        if skip_jump_cuts:
            print(f"\n[1/5] Multi-clip timeline detected: skipping silence cuts to preserve intentional pacing...")
            cut_video = input_video_path
        else:
            print(f"\n[1/5] Removing pauses & applying jump cuts to {base_name}...")
            cut_video = self.silence_remover.apply_jump_cuts(input_video_path, jump_cut_path)

        # 2. Transcription
        print(f"[2/5] Transcribing speech locally via faster-whisper ({self.hw['whisper_model']})...")
        transcript_data = self.transcriber.transcribe_with_words(cut_video)

        # 3. Local LLM Analysis
        print(f"[3/5] Running local Llama-3.2-3B AI for hook selection & copywriting...")
        ai_insights = self.llm_director.analyze_transcript(
            transcript_data["segments"],
            transcript_data["full_text"]
        )

        # 4. Animated Subtitles with Custom Styles & OpenCV Placement
        print(f"[4/5] Generating dynamic animated subtitles (Preset: {caption_preset}, Placement: {caption_position})...")
        sub_gen = SubtitleGenerator({
            "subtitles": {
                "preset": caption_preset or "hormozi",
                "font_name": caption_font or "Impact",
                "position": caption_position or "smart"
            }
        })
        sub_gen.generate_ass(
            words=transcript_data["words"],
            output_ass_path=ass_path,
            video_path_for_analysis=cut_video,
            custom_placement=caption_position,
            custom_lines=caption_custom_lines
        )

        # 5. Production Rendering
        print(f"[5/5] Mixing background music (auto-ducking), watermark, blur-in & transitions...")
        final_video = self.style_engine.render_pro_video(
            input_video=cut_video,
            output_video=output_video_path,
            ass_subtitle_path=ass_path,
            music_track=music_track,
            watermark_path=watermark_path,
            enable_blur_in=enable_blur_in,
            enable_fades=enable_fades,
            music_start=music_start,
            music_duration=music_duration,
            blur_duration=blur_duration,
            detect_existing_music=detect_existing_music,
            enable_watermark=enable_watermark,
            watermark_position=watermark_position,
            watermark_width=watermark_width,
            watermark_motion=watermark_motion,
            sfx_cues=sfx_cues
        )

        meta = {
            "title": f"Slum Art - {ai_insights.get('hook_text', 'Viral Art')[:35]}",
            "hook_text": ai_insights.get("hook_text", ""),
            "hook_reasoning": ai_insights.get("hook_reasoning", ""),
            "retention_score": ai_insights.get("retention_score", 90),
            "caption": ai_insights.get("caption", "Watch this street art come to life!"),
            "hashtags": ai_insights.get("hashtags", ["#streetart", "#slumart", "#viral", "#shorts"]),
            "video_path": os.path.abspath(final_video),
            "original_video": os.path.abspath(input_video_path),
            "music_track": music_track,
            "transcript": transcript_data["full_text"],
            "caption_preset": caption_preset,
            "caption_placement": caption_position,
            "transcript_segments": transcript_data.get("segments", [])
        }

        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        print(f"Production Render Complete: {final_video}")
        return meta
