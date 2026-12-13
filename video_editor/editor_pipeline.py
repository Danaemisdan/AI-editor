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
    def __init__(
        self,
        config: Dict[str, Any] = None,
        style_name: Optional[str] = None,
        target_width: Optional[int] = None,
        target_height: Optional[int] = None,
    ):
        self.config = config or {}
        vcfg = dict(self.config.get("video_editor", {}))

        if style_name:
            style_file = os.path.join("styles", f"{style_name}.json")
            if os.path.exists(style_file):
                with open(style_file, "r", encoding="utf-8") as f:
                    profile = json.load(f)
                    vcfg.update(profile.get("video_editor", {}))

        if target_width:
            vcfg["target_width"] = int(target_width)
        if target_height:
            vcfg["target_height"] = int(target_height)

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
        sfx_cues: Optional[List[Dict[str, Any]]] = None,
        intro_splash_duration: float = 0.0,
        logo_fade_in: float = 1.0,
        logo_fade_out: float = 0.6,
        logo_delay: float = 0.25,
        bgm_volume: Optional[float] = None,
        separate_dialogue_music: bool = True,
        caption_mode: str = "speech_only",
        language: Optional[str] = None,
        script_style: str = "native",
        output_filename: Optional[str] = None,
        precomputed_transcript: Optional[Dict[str, Any]] = None,
        caption_scale: float = 1.0,
    ) -> Dict[str, Any]:
        """
        Runs full production render on raw footage with custom captions, multilingual AI (EN/TE/HI), & smart placement.
        """
        base_name = os.path.splitext(os.path.basename(input_video_path))[0]
        out_stem = os.path.splitext(os.path.basename(output_filename))[0] if output_filename else f"{base_name}_viral"
        jump_cut_path = os.path.join(self.temp_dir, f"{out_stem}_jumpcut.mp4")
        ass_path = os.path.join(self.temp_dir, f"{out_stem}_subs.ass")
        output_video_path = os.path.join(self.output_dir, f"{out_stem}.mp4")
        metadata_path = os.path.join(self.output_dir, f"{out_stem}_meta.json")

        # 1. Silence Cuts (skipped for pre-trimmed multi-clip timelines to prevent stripping b-roll/reveals)
        if skip_jump_cuts:
            print(f"\n[1/5] Multi-clip timeline detected: skipping silence cuts to preserve intentional pacing...")
            cut_video = input_video_path
        else:
            print(f"\n[1/5] Removing pauses & applying jump cuts to {base_name}...")
            cut_video = self.silence_remover.apply_jump_cuts(input_video_path, jump_cut_path)

        # 1b. AI Stem Separation: Isolate dialogue vocals and inspect existing background music stem
        isolated_vocals_wav = None
        separated_music_wav = None
        sep_res: Dict[str, Any] = {}
        should_separate = bool(separate_dialogue_music and self.style_engine.has_audio_stream(cut_video))
        if should_separate:
            try:
                from .audio_separator import AudioSeparator
                sep = AudioSeparator(temp_dir=self.temp_dir)
                sep_res = sep.separate_dialogue_and_music(cut_video, output_prefix=base_name)
                if sep_res.get("separated") and sep_res.get("vocals_path"):
                    isolated_vocals_wav = sep_res["vocals_path"]
                    separated_music_wav = sep_res.get("music_path")
                    logger.info(
                        "AI-isolated dialogue stem ready (%s); source music stem %.1fdB (present=%s).",
                        isolated_vocals_wav,
                        sep_res.get("music_rms_db", -60.0),
                        sep_res.get("has_meaningful_music", False),
                    )
            except Exception as sep_err:
                logger.warning(f"Audio stem separation skipped ({sep_err}); continuing with original audio.")

        # Resolve effective music bed: keep & remaster authentic source score when requested or auto-detected cleanly
        effective_music_track = None if music_track in (None, "", "none", "no_music") else music_track
        if music_track in ("keep_original", "auto_smart"):
            if separated_music_wav and sep_res.get("has_meaningful_music"):
                effective_music_track = separated_music_wav
                logger.info("Preserving & sidechain-remastering original source soundtrack stem (%s).", separated_music_wav)
            else:
                # Dry source footage: pick a varied downloaded soundtrack instead of staying silent
                music_dir = os.path.abspath(os.path.join("assets", "music"))
                candidates = [f for f in sorted(os.listdir(music_dir)) if f.endswith(".mp3")] if os.path.exists(music_dir) else []
                effective_music_track = os.path.join(music_dir, candidates[0]) if candidates else None

        try:
            # 2. Transcription (reuse mapped timeline transcript when supplied, else faster-whisper)
            transcribe_src = isolated_vocals_wav or cut_video
            eff_lang = None if (not language or str(language).strip().lower() == "auto") else str(language).strip().lower()
            if precomputed_transcript and (precomputed_transcript.get("segments") or precomputed_transcript.get("words")):
                print(f"[2/5] Using timeline-mapped transcript cleanly (skipping duplicate ASR pass)...")
                transcript_data = precomputed_transcript
            else:
                print(f"[2/5] Transcribing speech locally via faster-whisper ({self.hw['whisper_model']}, lang={eff_lang or 'auto'})...")
                transcript_data = self.transcriber.transcribe_with_words(transcribe_src, language=eff_lang)
            detected_lang = eff_lang or transcript_data.get("language") or "en"

            # 3. Local LLM Analysis
            print(f"[3/5] Running local Llama-3.2-3B AI for hook selection & copywriting ({detected_lang})...")
            ai_insights = self.llm_director.analyze_transcript(
                transcript_data["segments"],
                transcript_data["full_text"],
                language=detected_lang,
                script_style=script_style,
            )

            # 4. Animated Subtitles with Custom Styles & OpenCV Placement
            print(f"[4/5] Generating dynamic animated subtitles (Preset: {caption_preset}, Placement: {caption_position}, Mode: {caption_mode}, Lang: {detected_lang})...")
            sub_gen = SubtitleGenerator({
                "subtitles": {
                    "preset": caption_preset or "hormozi",
                    "font_name": caption_font or "Impact",
                    "position": caption_position or "smart",
                    "caption_scale": float(caption_scale or 1.0),
                }
            })
            eff_caption_mode = (caption_mode or "speech_only").strip().lower()
            if eff_caption_mode == "none":
                eff_words = []
                eff_custom_lines = None
                prefer_custom = False
            else:
                eff_words = transcript_data["words"]
                prefer_custom = eff_caption_mode in ("ai_narrative", "custom", "continuous")
                eff_custom_lines = caption_custom_lines
                if eff_custom_lines and intro_splash_duration > 0.3:
                    # Shift prompt-generated caption lines past the opening 21st.dev title card cleanly
                    splash_shift = max(0.0, float(intro_splash_duration) - 0.35)
                    shifted_lines = []
                    for cl in eff_custom_lines:
                        if isinstance(cl, dict):
                            nc = dict(cl)
                            nc["start"] = round(float(nc.get("start", 0.0)) + splash_shift, 2)
                            nc["end"] = round(float(nc.get("end", 1.5)) + splash_shift, 2)
                            shifted_lines.append(nc)
                    eff_custom_lines = shifted_lines

            sub_gen.generate_ass(
                words=eff_words,
                output_ass_path=ass_path,
                video_width=self.style_engine.target_width,
                video_height=self.style_engine.target_height,
                video_path_for_analysis=cut_video,
                custom_placement=caption_position,
                custom_lines=eff_custom_lines,
                prefer_custom=prefer_custom,
                language_hint=detected_lang,
            )

            # 5. Production Rendering
            print(f"[5/5] Mixing background music (auto-ducking), watermark, blur-in & transitions...")
            final_video = self.style_engine.render_pro_video(
                input_video=cut_video,
                output_video=output_video_path,
                ass_subtitle_path=ass_path,
                music_track=effective_music_track,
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
                sfx_cues=sfx_cues,
                intro_splash_duration=intro_splash_duration,
                logo_fade_in=logo_fade_in,
                logo_fade_out=logo_fade_out,
                logo_delay=logo_delay,
                bgm_volume=bgm_volume,
                voice_audio_path=isolated_vocals_wav
            )
        finally:
            for tmp_wav in (isolated_vocals_wav, separated_music_wav):
                if tmp_wav and os.path.exists(tmp_wav):
                    try:
                        os.remove(tmp_wav)
                    except Exception:
                        pass

        is_slum_art = "slum" in (transcript_data["full_text"] + input_video_path).lower()
        default_tags = ["#reels", "#shorts"]
        title_prefix = "Slum Art - " if is_slum_art else ""
        meta = {
            "title": f"{title_prefix}{ai_insights.get('hook_text', base_name)[:42]}",
            "hook_text": ai_insights.get("hook_text", ""),
            "hook_reasoning": ai_insights.get("hook_reasoning", ""),
            "retention_score": ai_insights.get("retention_score", 90),
            "caption": ai_insights.get("caption", "Watch the full story."),
            "hashtags": ai_insights.get("hashtags", default_tags),
            "video_path": os.path.abspath(final_video),
            "original_video": os.path.abspath(input_video_path),
            "music_track": "keep_original (remastered source stem)" if effective_music_track == separated_music_wav else effective_music_track,
            "transcript": transcript_data["full_text"],
            "caption_preset": caption_preset,
            "caption_placement": caption_position,
            "transcript_segments": transcript_data.get("segments", [])
        }

        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

        print(f"Production Render Complete: {final_video}")
        return meta
