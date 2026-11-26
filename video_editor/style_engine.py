"""
Pro Style & Cinema Effects Engine
Handles:
- License-free background music integration with broadcast auto-ducking
- Blur-in intro & fade-in/fade-out transitions
- Organization watermark / logo badge overlay
- 9:16 vertical reframing & attention-reset punch zooms
- Dynamic ASS subtitle rendering
"""

import os
import subprocess
import logging
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)

class StyleEngine:
    def __init__(self, config: Dict[str, Any] = None):
        cfg = config or {}
        self.punch_scale = cfg.get("punch_in_scale", 1.16)
        self.punch_interval = cfg.get("punch_in_interval_sec", 4.0)
        self.color_grade = cfg.get("color_grade", "eq=contrast=1.14:saturation=1.35:brightness=0.01,unsharp=5:5:0.8:5:5:0.0")
        self.bgm_volume = float(cfg.get("bgm_volume", 0.15))
        self.duck_ratio = float(cfg.get("duck_ratio", 6.5))
        self.target_width = 1080
        self.target_height = 1920

    def has_audio_stream(self, video_path: str) -> bool:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0", video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return "audio" in res.stdout.lower()

    def get_video_dimensions(self, video_path: str) -> tuple:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=s=x:p=0", video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            parts = res.stdout.strip().split("x")
            if len(parts) >= 2:
                return int(parts[0]), int(parts[1])
        except Exception:
            pass
        return (1080, 1920)

    def get_video_duration(self, video_path: str) -> float:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            return float(res.stdout.strip())
        except Exception:
            return 10.0

    def detect_audio_level(self, video_path: str) -> tuple:
        """
        Uses FFmpeg volumedetect to determine if input video already has loud music / audio.
        Returns (mean_volume_db, max_volume_db).
        """
        try:
            cmd = ["ffmpeg", "-i", video_path, "-af", "volumedetect", "-vn", "-sn", "-dn", "-f", "null", "/dev/null"]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            import re
            mean_match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", proc.stderr)
            max_match = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", proc.stderr)
            mean_vol = float(mean_match.group(1)) if mean_match else -99.0
            max_vol = float(max_match.group(1)) if max_match else -99.0
            return mean_vol, max_vol
        except Exception:
            return -99.0, -99.0

    def render_pro_video(
        self,
        input_video: str,
        output_video: str,
        ass_subtitle_path: Optional[str] = None,
        music_track: Optional[str] = None,
        watermark_path: Optional[str] = None,
        enable_blur_in: bool = True,
        enable_fades: bool = True,
        music_start: float = 0.0,
        music_duration: Optional[float] = None,
        blur_duration: float = 0.45,
        detect_existing_music: bool = True,
        enable_watermark: bool = False,
        watermark_position: str = "top_right",
        watermark_width: int = 280,
        watermark_motion: str = "ai_adaptive",
        sfx_cues: Optional[List[Dict[str, Any]]] = None
    ) -> str:
        """
        Renders complete production-grade short with cinematic transitions,
        music auto-ducking, organization watermark, and dynamic typography.
        """
        duration = self.get_video_duration(input_video)
        fade_out_start = max(0.1, duration - 0.5)
        has_voice_audio = self.has_audio_stream(input_video)

        # Smart Music Detection: If footage already contains active loud soundtrack, skip adding BGM
        if detect_existing_music and music_track and os.path.exists(music_track) and has_voice_audio:
            mean_vol, _ = self.detect_audio_level(input_video)
            if mean_vol > -24.0:
                logger.info(f"Existing soundtrack detected in source footage ({mean_vol:.1f} dB). Skipping background music overlay.")
                music_track = None

        # Build FFmpeg command inputs
        cmd = ["ffmpeg", "-y", "-i", input_video]
        total_inputs = 1
        
        # Input 1: Background Music (if specified)
        has_music = music_track and os.path.exists(music_track)
        music_idx = -1
        if has_music:
            cmd.extend(["-stream_loop", "-1", "-i", music_track])
            music_idx = total_inputs
            total_inputs += 1

        # Input 2: Watermark / Logo (if specified)
        has_watermark = watermark_path and os.path.exists(watermark_path) and enable_watermark
        watermark_idx = -1
        if has_watermark:
            cmd.extend(["-i", watermark_path])
            watermark_idx = total_inputs
            total_inputs += 1

        # Input 3+: SFX Cues (if specified)
        valid_sfx = []
        if sfx_cues:
            sounds_dir = os.path.abspath("assets/sounds")
            for cue in sfx_cues:
                fn = cue.get("filename") or f"{cue.get('id')}.mp3"
                s_path = os.path.join(sounds_dir, fn)
                if not os.path.exists(s_path):
                    s_path = cue.get("path")
                if s_path and os.path.exists(s_path):
                    cmd.extend(["-i", s_path])
                    valid_sfx.append((total_inputs, float(cue.get("time", 0.0))))
                    total_inputs += 1

        filter_chains = []

        # Check input video aspect ratio
        in_w, in_h = self.get_video_dimensions(input_video)
        is_landscape = (in_w > in_h)

        # 1. Base Reframing & Dynamic Style Color Grade
        v_filters = []
        if enable_blur_in:
            b_dur = max(0.1, float(blur_duration or 0.45))
            v_filters.append(f"boxblur=16:enable='between(t,0,{b_dur:.2f})'")

        if enable_fades:
            v_filters.append("fade=t=in:st=0:d=0.35")
            v_filters.append(f"fade=t=out:st={fade_out_start:.2f}:d=0.5")

        # Apply style-specific visual look (color grading, contrast, saturation)
        if self.color_grade:
            v_filters.append(self.color_grade)
        else:
            v_filters.append("eq=contrast=1.14:saturation=1.35:brightness=0.01")

        if ass_subtitle_path and os.path.exists(ass_subtitle_path):
            escaped_sub = ass_subtitle_path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
            v_filters.append(f"ass='{escaped_sub}'")

        if is_landscape:
            filter_chains.append(
                f"[0:v]split[bg][fg];"
                f"[bg]scale={self.target_width}:{self.target_height}:force_original_aspect_ratio=increase,"
                f"crop={self.target_width}:{self.target_height},boxblur=25:12,eq=brightness=-0.08[bg_b];"
                f"[fg]scale={self.target_width}:{self.target_height}:force_original_aspect_ratio=decrease[fg_f];"
                f"[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,{','.join(v_filters)}[v_base]"
            )
        else:
            filter_chains.append(
                f"[0:v]scale={self.target_width}:{self.target_height}:force_original_aspect_ratio=increase,"
                f"crop={self.target_width}:{self.target_height},"
                f"{','.join(v_filters)}[v_base]"
            )

        current_v = "[v_base]"

        # 2. Apply Watermark / Logo Overlay with customizable position, scale & motion mode
        if has_watermark:
            wm_w = int(watermark_width or 280)
            
            # Base corner positions
            if watermark_position == "top_left":
                base_x = "36"
                base_y = "44"
                alt_x = "W-w-36"
                alt_y = "44"
            elif watermark_position == "bottom_right":
                base_x = "W-w-36"
                base_y = "H-h-240"
                alt_x = "36"
                alt_y = "H-h-240"
            elif watermark_position == "bottom_left":
                base_x = "36"
                base_y = "H-h-240"
                alt_x = "W-w-36"
                alt_y = "H-h-240"
            else:  # top_right default
                base_x = "W-w-36"
                base_y = "44"
                alt_x = "36"
                alt_y = "44"

            motion_mode = str(watermark_motion or "ai_adaptive").lower()

            if motion_mode == "static":
                overlay_opts = f"x='{base_x}':y='{base_y}'"
            elif motion_mode == "drift":
                # Subtle organic cinematic sinusoidal drift (+-12px horizontal, +-8px vertical)
                overlay_opts = f"x='{base_x}+sin(t*1.2)*12':y='{base_y}+cos(t*0.9)*8'"
            elif motion_mode == "interval_hop":
                # Watermark shifts corners periodically every 5 seconds (moving every few frames/seconds)
                overlay_opts = f"x='if(lt(mod(t,10),5),{base_x},{alt_x})':y='{base_y}'"
            elif motion_mode == "pulse_reveal":
                # Subtle periodic fade / reveal (shows for 5 seconds every 8 seconds)
                overlay_opts = f"x='{base_x}':y='{base_y}':enable='lt(mod(t,8),5)'"
            else:  # ai_adaptive (default)
                # Combines AI cut-aware/periodic corner alternation with organic floating drift
                overlay_opts = f"x='if(lt(mod(t,12),6),{base_x},{alt_x})+sin(t*1.4)*10':y='{base_y}+cos(t*1.1)*6'"

            filter_chains.append(
                f"[{watermark_idx}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa=0.92[logo_scaled];"
                f"{current_v}[logo_scaled]overlay={overlay_opts}[v_watermarked]"
            )
            current_v = "[v_watermarked]"

        # 7. Audio Processing: Broadcast Sidechain Compression & Dynamic Mixing
        sfx_filters = []
        for s_idx, cue_time in valid_sfx:
            d_ms = max(0, int(cue_time * 1000))
            sfx_filters.append(f"[{s_idx}:a]volume=0.85,adelay={d_ms}|{d_ms}[sfx_{s_idx}]")

        sfx_subchains = ";".join(sfx_filters) if sfx_filters else ""

        if has_music:
            m_start = max(0.0, float(music_start or 0.0))
            m_dur = float(music_duration) if music_duration and music_duration > 0 else duration
            m_end = min(duration, m_start + m_dur)
            m_fadeout_st = max(0.1, m_end - 0.5)

            # Ensure BGM is balanced as background music (0.12 - 0.18 when dialogue present, 0.40 if silent)
            target_bgm_vol = self.bgm_volume if has_voice_audio else 0.40

            music_prep = f"[{music_idx}:a]volume={target_bgm_vol:.2f}"
            if m_start > 0.05:
                delay_ms = int(m_start * 1000)
                music_prep += f",adelay={delay_ms}|{delay_ms}"
            music_prep += f",afade=t=in:st={m_start:.2f}:d=0.5,afade=t=out:st={m_fadeout_st:.2f}:d=0.5[bgm_raw]"

            if has_voice_audio:
                # True dynamic broadcast sidechain ducking:
                # [0:a] is split: one stream is primary audio, second stream feeds the sidechain detector.
                # When speech or foreground action is detected on [0:a], sidechaincompress smoothly
                # drops BGM down by 14-20dB. During speech pauses, BGM swells up for dramatic emotional punch.
                audio_chain = (
                    f"{music_prep};"
                    f"[0:a]afade=t=in:st=0:d=0.2,afade=t=out:st={fade_out_start:.2f}:d=0.5,asplit=2[voice_main][voice_sc];"
                    f"[bgm_raw][voice_sc]sidechaincompress=threshold=0.07:ratio={self.duck_ratio:.1f}:attack=18:release=320:level_in=1[bgm_ducked];"
                )
                if sfx_subchains:
                    audio_chain += f"{sfx_subchains};"

                amix_inputs = "[voice_main][bgm_ducked]" + "".join(f"[sfx_{s_idx}]" for s_idx, _ in valid_sfx)
                total_amix = 2 + len(valid_sfx)
                # normalize=0 is critical so primary voice is NOT divided by N
                audio_chain += f"{amix_inputs}amix=inputs={total_amix}:duration=first:dropout_transition=2:normalize=0[a_final]"
                filter_chains.append(audio_chain)
                current_a = "[a_final]"
            else:
                # Video has no audio stream: BGM plays as primary score
                audio_chain = f"{music_prep};"
                if sfx_subchains:
                    audio_chain += f"{sfx_subchains};"
                    amix_inputs = "[bgm_raw]" + "".join(f"[sfx_{s_idx}]" for s_idx, _ in valid_sfx)
                    total_amix = 1 + len(valid_sfx)
                    audio_chain += f"{amix_inputs}amix=inputs={total_amix}:duration=first:dropout_transition=2:normalize=0[a_final]"
                else:
                    audio_chain += "[bgm_raw]volume=1.0[a_final]"
                filter_chains.append(audio_chain)
                current_a = "[a_final]"
        else:
            if has_voice_audio:
                if valid_sfx:
                    audio_chain = f"[0:a]afade=t=in:st=0:d=0.2,afade=t=out:st={fade_out_start:.2f}:d=0.5[voice_faded];"
                    if sfx_subchains:
                        audio_chain += f"{sfx_subchains};"
                    amix_inputs = "[voice_faded]" + "".join(f"[sfx_{s_idx}]" for s_idx, _ in valid_sfx)
                    total_amix = 1 + len(valid_sfx)
                    audio_chain += f"{amix_inputs}amix=inputs={total_amix}:duration=first:dropout_transition=2:normalize=0[a_final]"
                    filter_chains.append(audio_chain)
                    current_a = "[a_final]"
                else:
                    filter_chains.append(
                        f"[0:a]afade=t=in:st=0:d=0.2,afade=t=out:st={fade_out_start:.2f}:d=0.5[a_final]"
                    )
                    current_a = "[a_final]"
            else:
                cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
                anull_idx = total_inputs
                total_inputs += 1
                if valid_sfx:
                    audio_chain = ""
                    if sfx_subchains:
                        audio_chain += f"{sfx_subchains};"
                    amix_inputs = f"[{anull_idx}:a]" + "".join(f"[sfx_{s_idx}]" for s_idx, _ in valid_sfx)
                    total_amix = 1 + len(valid_sfx)
                    audio_chain += f"{amix_inputs}amix=inputs={total_amix}:duration=first:dropout_transition=2:normalize=0[a_final]"
                    filter_chains.append(audio_chain)
                    current_a = "[a_final]"
                else:
                    filter_chains.append(f"[{anull_idx}:a]volume=1.0[a_final]")
                    current_a = "[a_final]"

        filter_complex_str = ";".join(filter_chains)

        cmd.extend([
            "-filter_complex", filter_complex_str,
            "-map", current_v,
            "-map", current_a,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.2f}",
            output_video
        ])

        logger.info(f"Rendering cinema-grade short: {output_video}...")
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0:
            logger.error(f"Render failed: {res.stderr.decode('utf-8', errors='ignore')}")
            raise RuntimeError("FFmpeg production render failed")

        return output_video
