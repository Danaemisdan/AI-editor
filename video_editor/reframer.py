import os
import subprocess
import json
import logging
from typing import Dict, Any, Tuple, Optional

logger = logging.getLogger(__name__)

def get_video_dimensions(video_path: str) -> Tuple[int, int]:
    """Returns (width, height) of video file."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        video_path
    ]
    try:
        res = subprocess.check_output(cmd).decode("utf-8").strip()
        parts = res.split("x")
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except Exception:
        pass
    return (1080, 1920)

def detect_subject_target_x(video_path: str) -> float:
    """
    Analyzes video frames with OpenCV face cascade and edge/motion energy
    to detect the horizontal focal center (0.0 = far left, 1.0 = far right, 0.5 = center).
    Runs offline in milliseconds with zero extra dependencies.
    """
    if not os.path.exists(video_path):
        return 0.5

    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.5

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            cap.release()
            return 0.5

        sample_pcts = [0.15, 0.35, 0.50, 0.65, 0.85]
        sample_frames = [max(0, min(total_frames - 1, int(total_frames * p))) for p in sample_pcts]

        # Haar cascade for face detection
        face_cascade = None
        try:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            if os.path.exists(cascade_path):
                face_cascade = cv2.CascadeClassifier(cascade_path)
        except Exception:
            pass

        centers = []

        for f_idx in sample_frames:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ret, frame = cap.read()
            if not ret or frame is None:
                continue

            h, w = frame.shape[:2]
            if w <= 0 or h <= 0:
                continue

            # Step 1: Detect face coordinates if present
            if face_cascade is not None:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(30, 30))
                if len(faces) > 0:
                    largest = max(faces, key=lambda f: f[2] * f[3])
                    fx, fy, fw, fh = largest
                    face_center_x = (fx + fw / 2.0) / w
                    centers.append(face_center_x)
                    continue

            # Step 2: Saliency / high-contrast edge energy distribution
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            edges = cv2.Canny(blurred, 60, 150)
            proj = edges.sum(axis=0)
            total_energy = proj.sum()
            if total_energy > 0:
                weighted_x = sum(i * val for i, val in enumerate(proj)) / total_energy
                centers.append(weighted_x / w)

        cap.release()

        if centers:
            avg_x = sum(centers) / len(centers)
            # Clamp between 0.15 and 0.85 to avoid cropping outside valid video area
            return round(max(0.18, min(0.82, avg_x)), 3)

    except Exception as e:
        logger.debug(f"Target detection error on {video_path}: {e}")

    return 0.5

def build_reframe_filter(
    in_w: int,
    in_h: int,
    target_w: int = 1080,
    target_h: int = 1920,
    reframe_mode: str = "smart_auto",
    zoom_level: float = 1.0,
    target_x: float = 0.5,
    fps: int = 30
) -> str:
    """
    Constructs an FFmpeg video filter chain to reframe and zoom 1080p footage for 9:16 vertical.
    
    Reframe Modes:
      - 'smart_auto': Dynamically positions 9:16 vertical crop centered on detected subject/action.
      - 'center': Crops the central 9:16 section, filling 1080x1920.
      - 'left': Focuses on the left third of the 1080p landscape frame.
      - 'right': Focuses on the right third of the 1080p landscape frame.
      - 'fit_blur': Preserves full wide frame in center with Gaussian blurred background pillarbox.
      
    Zoom Levels:
      - 1.0: Standard 9:16 fill
      - 1.15: Punch-in action zoom (15% closer)
      - 1.30: Close-up focus zoom (30% closer)
      - 'push_in' or -1.0: Dynamic slow Ken Burns push-in from 1.0x to 1.15x over time
    """
    is_landscape = (in_w > in_h)
    zoom = float(zoom_level) if str(zoom_level) != "push_in" and float(zoom_level or 1.0) > 0 else 1.0
    is_push_in = (str(zoom_level) == "push_in" or zoom_level == -1.0)

    if not is_landscape:
        # Already vertical or square
        if is_push_in:
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},"
                f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps={fps},"
                f"setsar=1,fps={fps}"
            )
        elif zoom > 1.02:
            crop_w = int(round(target_w / zoom))
            crop_h = int(round(target_h / zoom))
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={crop_w}:{crop_h}:(in_w-{crop_w})/2:(in_h-{crop_h})/2,"
                f"scale={target_w}:{target_h},setsar=1,fps={fps}"
            )
        else:
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},"
                f"setsar=1,fps={fps}"
            )

    # LANDSCAPE (e.g., 1080p 1920x1080)
    if reframe_mode == "fit_blur":
        # Ambient blurred pillarbox mode
        return (
            f"split[bg][fg];"
            f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},boxblur=25:12,eq=brightness=-0.08[bg_b];"
            f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fg_f];"
            f"[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps}"
        )

    # Full-Bleed Vertical Target Zoom (No black bars, filling entire 9:16 frame)
    # 1. Determine base 9:16 crop window on the original video height
    base_crop_w = int(round(in_h * (target_w / target_h))) # 1080 * 9/16 = 608px
    base_crop_h = in_h

    # Apply zoom level (punch-in closer)
    if is_push_in:
        # Dynamic slow push-in
        # First crop the target horizontal window
        if reframe_mode == "left":
            x_pct = 0.22
        elif reframe_mode == "right":
            x_pct = 0.78
        elif reframe_mode == "smart_auto":
            x_pct = target_x
        else:  # center
            x_pct = 0.50

        x_off = int(round(max(0, min(in_w - base_crop_w, x_pct * in_w - base_crop_w / 2.0))))
        return (
            f"crop={base_crop_w}:{base_crop_h}:{x_off}:0,"
            f"scale={target_w}:{target_h},"
            f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps={fps},"
            f"setsar=1,fps={fps}"
        )

    # Static Zoom (1.0x, 1.15x, 1.30x)
    eff_zoom = max(1.0, min(2.5, zoom))
    eff_crop_w = int(round(base_crop_w / eff_zoom))
    eff_crop_h = int(round(base_crop_h / eff_zoom))

    # Calculate horizontal target offset (x_off)
    if reframe_mode == "left":
        x_pct = 0.22
    elif reframe_mode == "right":
        x_pct = 0.78
    elif reframe_mode == "smart_auto":
        x_pct = target_x
    else:  # center
        x_pct = 0.50

    x_center = x_pct * in_w
    x_off = int(round(max(0, min(in_w - eff_crop_w, x_center - eff_crop_w / 2.0))))
    y_off = int(round((in_h - eff_crop_h) / 2.0))

    return (
        f"crop={eff_crop_w}:{eff_crop_h}:{x_off}:{y_off},"
        f"scale={target_w}:{target_h},"
        f"setsar=1,fps={fps}"
    )
