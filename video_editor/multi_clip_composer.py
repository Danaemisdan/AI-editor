"""
Multi-Clip Composer
Stitches multiple raw video clips into a single normalized 9:16 vertical sequence.
Standardizes resolution, framerate, and audio sample rate to prevent desync or distortion.
"""

import os
import time
import shutil
import subprocess
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import List, Tuple, Dict, Any, Optional
from video_editor.reframer import build_reframe_filter, detect_subject_target_x, detect_subject_trajectory

logger = logging.getLogger(__name__)

class MultiClipComposer:
    def __init__(self, temp_dir: str = "temp", target_width: int = 1080, target_height: int = 1920):
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)
        self.target_width = int(target_width or 1080)
        self.target_height = int(target_height or 1920)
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
        target_x: Optional[float] = None,
        target_trajectory: Optional[List[Tuple[float, float]]] = None,
    ) -> str:
        """
        Normalizes any clip to 1080x1920 30fps vertical with 44.1kHz stereo audio.
        Supports Target-Aware Smart Reframing and continuous YuNet/YOLOv8 person tracking.
        Adds silent audio track if clip has no audio to prevent concat desync.
        """
        has_audio = self.has_audio_stream(input_clip)
        w, h = self.get_clip_dimensions(input_clip)

        traj = target_trajectory
        if reframe_mode == "smart_auto" and w > h and traj is None:
            traj = detect_subject_trajectory(input_clip)
            if target_x is None:
                if traj:
                    sorted_xs = sorted(x for _, x in traj)
                    target_x = sorted_xs[len(sorted_xs) // 2]
                else:
                    target_x = detect_subject_target_x(input_clip)
        elif target_x is None:
            target_x = 0.5

        filter_chain = build_reframe_filter(
            in_w=w,
            in_h=h,
            target_w=self.target_width,
            target_h=self.target_height,
            reframe_mode=reframe_mode,
            zoom_level=zoom_level,
            target_x=target_x,
            fps=self.fps,
            target_trajectory=traj,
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

    def get_clip_duration(self, video_path: str) -> float:
        try:
            cmd = [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "format=duration:stream=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", video_path
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for line in res.stdout.strip().split("\n"):
                line = line.strip()
                if line:
                    try:
                        val = float(line)
                        if val > 0:
                            return val
                    except ValueError:
                        pass
        except Exception as e:
            logger.warning(f"Failed to probe duration for {video_path}: {e}")
        return 3.0

    def stitch_clips(
        self,
        clip_paths: List[str],
        output_stitched_path: str,
        clip_configs: Optional[List[Dict[str, Any]]] = None
    ) -> str:
        """
        Takes multiple clip paths, normalizes them with target reframing & zoom, and stitches them sequentially.
        Supports seamless cinematic transitions (xfade + acrossfade) when specified in clip_configs:
          - 'cut': Instantaneous cut (demuxer fast path if all cuts are hard cuts)
          - 'fade': Cross dissolve
          - 'wipeleft', 'wiperight', 'slideleft', 'slideright', 'zoomin', 'fadewhite', 'fadeblack', 'circlecrop', 'pixelize'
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
            def _prepare_norm_clip(idx_clip):
                idx, clip = idx_clip
                cfg = clip_configs[idx] if clip_configs and idx < len(clip_configs) else {}
                if cfg.get("already_normalized"):
                    return clip, False  # False => do not delete caller's source clip here
                reframe_mode = cfg.get("reframe_mode", "smart_auto")
                zoom_level = cfg.get("zoom_level", 1.0)
                target_x = cfg.get("target_x", None)
                norm_out = os.path.join(self.temp_dir, f"norm_clip_{idx}_{os.getpid()}_{int(time.time() * 1000) % 1000000}.mp4")
                self.normalize_clip(clip, norm_out, reframe_mode=reframe_mode, zoom_level=zoom_level, target_x=target_x)
                return norm_out, True

            max_w = min(4, max(1, len(clip_paths)))
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                prepared = list(pool.map(_prepare_norm_clip, enumerate(clip_paths)))
            normalized_clips = [p for p, _ in prepared]
            owned_norms = [p for p, is_owned in prepared if is_owned]

            # Probe durations of normalized clips
            durations = [self.get_clip_duration(c) for c in normalized_clips]

            # Inspect transition requests
            VALID_TRANSITIONS = {
                "fade", "wipeleft", "wiperight", "wipeup", "wipedown",
                "slideleft", "slideright", "slideup", "slidedown",
                "circlecrop", "dissolve", "fadeblack", "fadewhite",
                "smoothleft", "smoothright", "zoomin", "pixelize", "hlslice"
            }

            has_active_transitions = False
            parsed_transitions = []
            for idx in range(len(normalized_clips) - 1):
                cfg = clip_configs[idx] if clip_configs and idx < len(clip_configs) else {}
                t_raw = cfg.get("transition_out")
                if isinstance(t_raw, dict):
                    t_type = str(t_raw.get("type", "cut")).strip().lower()
                    t_dur = float(t_raw["duration"]) if ("duration" in t_raw and t_raw["duration"] is not None) else 0.4
                elif isinstance(t_raw, str):
                    t_type = t_raw.strip().lower()
                    t_dur = 0.4
                else:
                    t_type = "cut"
                    t_dur = 0.0

                if t_type in ("crossfade", "cross_dissolve", "dissolve"):
                    t_type = "fade"
                elif t_type in ("whip_left", "pan_left"):
                    t_type = "slideleft"
                elif t_type in ("whip_right", "pan_right"):
                    t_type = "slideright"
                elif t_type in ("flash_white", "white_flash"):
                    t_type = "fadewhite"
                elif t_type in ("dip_black", "black_dip"):
                    t_type = "fadeblack"
                elif t_type in ("zoom_push", "push_in"):
                    t_type = "zoomin"
                elif t_type in ("glitch",):
                    t_type = "pixelize"

                if t_type in VALID_TRANSITIONS and t_dur > 0.05:
                    has_active_transitions = True
                    parsed_transitions.append({"type": t_type, "duration": t_dur})
                else:
                    parsed_transitions.append({"type": "cut", "duration": 0.0})

            def _run_fast_concat() -> str:
                nonlocal concat_list_path
                concat_list_path = os.path.join(self.temp_dir, f"concat_list_{os.getpid()}_{int(time.time() * 1000) % 1000000}.txt")
                with open(concat_list_path, "w", encoding="utf-8") as f:
                    for n_clip in normalized_clips:
                        f.write(f"file '{os.path.abspath(n_clip)}'\n")

                cmd_c = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0",
                    "-i", concat_list_path,
                    "-c", "copy",
                    output_stitched_path,
                ]
                res_c = subprocess.run(cmd_c, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if res_c.returncode != 0:
                    # Fallback safe re-encode concat if stream timebases or profiles ever differ slightly
                    logger.warning("Fast concat copy retry with encode: %s", res_c.stderr.decode("utf-8", errors="ignore")[:240])
                    cmd_e = [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "concat", "-safe", "0",
                        "-i", concat_list_path,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                        output_stitched_path,
                    ]
                    res_e = subprocess.run(cmd_e, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    if res_e.returncode != 0:
                        logger.error(f"Concat encode failed: {res_e.stderr.decode('utf-8', errors='ignore')}")
                        raise RuntimeError("Failed to stitch clips with concat demuxer")
                return output_stitched_path

            concat_list_path = None
            # Large multi-beat sequences (>12 clips) use fast concat to avoid slow/fragile N-input xfade graphs
            if not has_active_transitions or len(normalized_clips) > 12:
                return _run_fast_concat()

            # Transition path: Multi-input FFmpeg xfade + acrossfade filter complex
            logger.info(f"Applying cinematic transitions across {len(normalized_clips)} clips: {parsed_transitions}")
            cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            for n_clip in normalized_clips:
                cmd.extend(["-i", n_clip])

            cur_v = "0:v"
            cur_a = "0:a"
            accum_dur = durations[0]
            filter_parts = []

            for i in range(len(normalized_clips) - 1):
                next_v = f"{i+1}:v"
                next_a = f"{i+1}:a"
                t = parsed_transitions[i]
                t_type = t["type"]
                t_dur = t["duration"]

                if t_type == "cut" or t_dur <= 0.05:
                    # Clean 1-frame hard cut in xfade stream
                    eff_type = "fade"
                    eff_dur = 0.034
                else:
                    eff_type = t_type
                    # Guard max transition duration so it cannot exceed 45% of either clip
                    eff_dur = min(t_dur, min(durations[i], durations[i+1]) * 0.45)
                    eff_dur = max(0.08, eff_dur)

                offset = max(0.0, accum_dur - eff_dur)
                out_v = f"v_t_{i}"
                out_a = f"a_t_{i}"

                filter_parts.append(
                    f"[{cur_v}][{next_v}]xfade=transition={eff_type}:duration={eff_dur:.3f}:offset={offset:.3f}[{out_v}]"
                )
                filter_parts.append(
                    f"[{cur_a}][{next_a}]acrossfade=d={eff_dur:.3f}[{out_a}]"
                )

                cur_v = out_v
                cur_a = out_a
                accum_dur = accum_dur + durations[i+1] - eff_dur

            filter_complex = ";".join(filter_parts)
            cmd.extend([
                "-filter_complex", filter_complex,
                "-map", f"[{cur_v}]", "-map", f"[{cur_a}]",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                output_stitched_path
            ])

            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode != 0:
                logger.warning(f"Xfade transition stitching failed; falling back to fast concat: {res.stderr.decode('utf-8', errors='ignore')[:240]}")
                return _run_fast_concat()

            return output_stitched_path

        finally:
            # Cleanup intermediate normalized clips created by this call
            for n_clip in (locals().get("owned_norms") or []):
                if os.path.exists(n_clip):
                    try:
                        os.remove(n_clip)
                    except Exception:
                        pass
            if locals().get("concat_list_path") and os.path.exists(locals()["concat_list_path"]):
                try:
                    os.remove(concat_list_path)
                except Exception:
                    pass
