"""
Multi-Clip Composer
Stitches multiple raw video clips into a single normalized 9:16 vertical sequence.
Standardizes resolution, framerate, and audio sample rate to prevent desync or distortion.
"""

import os
import subprocess
import logging
from typing import List, Tuple, Dict, Any, Optional
from video_editor.reframer import build_reframe_filter, detect_subject_target_x

logger = logging.getLogger(__name__)

class MultiClipComposer:
    def __init__(self, temp_dir: str = "temp"):
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)
        self.target_width = 1080
        self.target_height = 1920
        self.fps = 30

    def has_audio_stream(self, video_path: str) -> bool:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_name",
            "-of", "default=noprint_wrappers=1:nokey=1", video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return bool(res.stdout.strip())

    def get_clip_dimensions(self, video_path: str):
        try:
            cmd = [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "default=noprint_wrappers=1:nokey=1", video_path
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            lines = [l.strip() for l in res.stdout.strip().split("\n") if l.strip()]
            if len(lines) >= 2:
                return int(lines[0]), int(lines[1])
        except Exception:
            pass
        return (1080, 1920)

    def normalize_clip(
        self,
        input_clip: str,
        output_clip: str,
        reframe_mode: str = "smart_auto",
        zoom_level: float = 1.0,
        target_x: Optional[float] = None
    ) -> str:
        """
        Normalizes any clip to 1080x1920 30fps vertical with 44.1kHz stereo audio.
        Supports Target-Aware Smart Reframing and Action Zooming for 1080p landscape clips:
          - 'smart_auto': Detects subject center X (face + motion energy) and crops 9:16 around it.
          - 'center': Full-bleed 9:16 crop centered on video.
          - 'left': Full-bleed 9:16 crop focused on left third.
          - 'right': Full-bleed 9:16 crop focused on right third.
          - 'fit_blur': Ambient Gaussian blur background pillarbox.
        Adds silent audio track if clip has no audio to prevent concat desync.
        """
        has_audio = self.has_audio_stream(input_clip)
        w, h = self.get_clip_dimensions(input_clip)

        if target_x is None:
            if reframe_mode == "smart_auto" and w > h:
                target_x = detect_subject_target_x(input_clip)
            else:
                target_x = 0.5

        filter_chain = build_reframe_filter(
            in_w=w,
            in_h=h,
            target_w=self.target_width,
            target_h=self.target_height,
            reframe_mode=reframe_mode,
            zoom_level=zoom_level,
            target_x=target_x,
            fps=self.fps
        )

        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", input_clip]

        if not has_audio:
            # Generate silent audio source
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
            cmd.extend([
                "-vf", filter_chain,
                "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                output_clip
            ])
        else:
            cmd.extend([
                "-vf", filter_chain,
                "-map", "0:v", "-map", "0:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                output_clip
            ])

        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0:
            logger.error(f"Failed to normalize clip {input_clip}: {res.stderr.decode('utf-8', errors='ignore')}")
            raise RuntimeError(f"Clip normalization failed: {input_clip}")

        return output_clip

    def stitch_clips(
        self,
        clip_paths: List[str],
        output_stitched_path: str,
        clip_configs: Optional[List[Dict[str, Any]]] = None
    ) -> str:
        """
        Takes multiple clip paths, normalizes them with target reframing & zoom, and stitches them sequentially.
        """
        if not clip_paths:
            raise ValueError("No clips provided for stitching.")
        if len(clip_paths) == 1:
            cfg = clip_configs[0] if clip_configs else {}
            reframe_mode = cfg.get("reframe_mode", "smart_auto")
            zoom_level = cfg.get("zoom_level", 1.0)
            target_x = cfg.get("target_x", None)
            return self.normalize_clip(clip_paths[0], output_stitched_path, reframe_mode, zoom_level, target_x)

        logger.info(f"Stitching {len(clip_paths)} clips into {output_stitched_path}...")
        normalized_clips = []

        try:
            for idx, clip in enumerate(clip_paths):
                cfg = clip_configs[idx] if clip_configs and idx < len(clip_configs) else {}
                reframe_mode = cfg.get("reframe_mode", "smart_auto")
                zoom_level = cfg.get("zoom_level", 1.0)
                target_x = cfg.get("target_x", None)

                norm_out = os.path.join(self.temp_dir, f"norm_clip_{idx}_{os.getpid()}.mp4")
                self.normalize_clip(clip, norm_out, reframe_mode=reframe_mode, zoom_level=zoom_level, target_x=target_x)
                normalized_clips.append(norm_out)

            # Create concat list file
            concat_list_path = os.path.join(self.temp_dir, f"concat_list_{os.getpid()}.txt")
            with open(concat_list_path, "w", encoding="utf-8") as f:
                for n_clip in normalized_clips:
                    f.write(f"file '{os.path.abspath(n_clip)}'\n")

            # Execute concat demuxer
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0",
                "-i", concat_list_path,
                "-c", "copy",
                output_stitched_path
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode != 0:
                logger.error(f"Concat failed: {res.stderr.decode('utf-8', errors='ignore')}")
                raise RuntimeError("Failed to stitch clips with concat demuxer")

            return output_stitched_path

        finally:
            # Cleanup intermediate normalized clips
            for n_clip in normalized_clips:
                if os.path.exists(n_clip):
                    try:
                        os.remove(n_clip)
                    except Exception:
                        pass
            if 'concat_list_path' in locals() and os.path.exists(concat_list_path):
                try:
                    os.remove(concat_list_path)
                except Exception:
                    pass
