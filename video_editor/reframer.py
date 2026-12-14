import os
import subprocess
import logging
from typing import Dict, Any, Tuple, Optional, List

logger = logging.getLogger(__name__)

_YUNET_MODEL_PATH = os.path.abspath(os.path.join("assets", "models", "face_detection_yunet_2023mar.onnx"))
_YOLO_MODEL_PATH = os.path.abspath(os.path.join("assets", "models", "yolov8n.pt"))

_CACHED_YUNET = None
_CACHED_YOLO = None


def _get_yunet_detector():
    """Lazy-loads and caches OpenCV YuNet deep face detector."""
    global _CACHED_YUNET
    if _CACHED_YUNET is not None:
        return _CACHED_YUNET
    if not os.path.exists(_YUNET_MODEL_PATH):
        return None
    try:
        import cv2
        _CACHED_YUNET = cv2.FaceDetectorYN.create(_YUNET_MODEL_PATH, "", (320, 320), 0.36, 0.3, 50)
        return _CACHED_YUNET
    except Exception as e:
        logger.debug(f"YuNet load skipped: {e}")
        return None


def _get_yolo_person_detector():
    """Lazy-loads and caches lightweight YOLOv8n COCO person detector."""
    global _CACHED_YOLO
    if _CACHED_YOLO is not None:
        return _CACHED_YOLO
    if not os.path.exists(_YOLO_MODEL_PATH):
        return None
    try:
        from ultralytics import YOLO
        _CACHED_YOLO = YOLO(_YOLO_MODEL_PATH)
        return _CACHED_YOLO
    except Exception as e:
        logger.debug(f"YOLOv8n load skipped: {e}")
        return None


def get_video_dimensions(video_path: str) -> Tuple[int, int]:
    """Returns (width, height) of video file."""
    from video_editor.runtime_paths import probe_media
    pm = probe_media(video_path)
    return int(pm.get("width") or 1080), int(pm.get("height") or 1920)


def _pick_best_detection(
    candidates: List[Tuple[float, float, float]],
    prev_x: Optional[float],
) -> Optional[float]:
    """
    Chooses the strongest candidate (cx, box_area_norm, conf) while avoiding wild
    back-and-forth jumps between background bystanders and the primary speaker.
    """
    if not candidates:
        return None
    best_cx = candidates[0][0]
    best_score = -1.0
    for cx, area_norm, conf in candidates:
        base = (conf ** 2.2) * (area_norm ** 0.25)
        if prev_x is not None:
            dist = abs(cx - prev_x)
            # Strong continuity lock so split-screen movie screenshots don't pull camera away from speaker
            base *= max(0.30, 1.30 - dist * 1.4)
        if base > best_score:
            best_score = base
            best_cx = cx
    return float(best_cx)


def detect_subject_trajectory(
    video_path: str,
    start_trim: float = 0.0,
    end_trim: Optional[float] = None,
    max_samples: int = 24,
) -> List[Tuple[float, float]]:
    """
    Detects per-timestamp horizontal focal centers [(t_rel, x_pct), ...] across the clip
    using YuNet neural face detection + YOLOv8n human person detection, with scene-cut
    re-locking and smooth continuous pan stabilization.
    """
    if not os.path.exists(video_path):
        return [(0.0, 0.5)]

    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return [(0.0, 0.5)]

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            cap.release()
            return [(0.0, 0.5)]

        start_sec = max(0.0, float(start_trim or 0.0))
        start_frame = max(0, min(total_frames - 1, int(round(start_sec * fps))))
        end_frame = total_frames - 1
        if end_trim is not None and end_trim > start_sec:
            end_frame = max(start_frame + 1, min(total_frames - 1, int(round(end_trim * fps))))

        span_frames = max(1, end_frame - start_frame)
        clip_dur = span_frames / max(1.0, fps)
        n_samples = max(6, min(max_samples, int(round(clip_dur / 0.35)) + 1))

        yunet = _get_yunet_detector()
        yolo = _get_yolo_person_detector()

        raw_points: List[Tuple[float, Optional[float], bool]] = []  # (t_rel, cx_or_None, is_scene_cut)
        saliency_points: List[Tuple[float, Optional[float], bool]] = []
        prev_hist = None
        prev_gray = None
        prev_tracked_x: Optional[float] = None

        cur_pos = -1
        for i in range(n_samples):
            frac = i / max(1, n_samples - 1)
            f_idx = max(start_frame, min(end_frame, start_frame + int(round(span_frames * frac))))
            t_rel = round(frac * clip_dur, 3)

            if cur_pos < 0 or f_idx < cur_pos or (f_idx - cur_pos) > 90:
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                ret, frame = cap.read()
                cur_pos = f_idx + 1
            else:
                while cur_pos < f_idx:
                    cap.grab()
                    cur_pos += 1
                ret, frame = cap.read()
                cur_pos += 1
            if not ret or frame is None:
                continue

            h, w = frame.shape[:2]
            if w <= 0 or h <= 0:
                continue

            # Check histogram correlation for mid-clip scene cuts
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
            is_cut = False
            if prev_hist is not None:
                corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
                if corr < 0.52:
                    is_cut = True
            prev_hist = hist

            frame_area = float(w * h)
            detected_cx: Optional[float] = None
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            frame_motion = cv2.absdiff(gray, prev_gray) if (prev_gray is not None and prev_gray.shape == gray.shape) else None

            # 1. YuNet Neural Face Detection on 640px-normalized proxy for 4x speed
            if yunet is not None:
                try:
                    if w > 640:
                        det_scale = 640.0 / w
                        det_w, det_h = 640, max(64, int(round(h * det_scale)))
                        det_frame = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_AREA)
                    else:
                        det_w, det_h = w, h
                        det_frame = frame
                    yunet.setInputSize((det_w, det_h))
                    _, faces = yunet.detect(det_frame)
                    if faces is not None and len(faces) > 0:
                        face_cands = []
                        det_area = float(det_w * det_h)
                        for f in faces:
                            fx, fy, fw, fh = float(f[0]), float(f[1]), float(f[2]), float(f[3])
                            conf = float(f[14])
                            area_norm = max(1e-5, (fw * fh) / det_area)
                            cx = (fx + fw * 0.5) / det_w
                            # Check face motion vs static background movie posters when multiple faces exist
                            live_boost = 1.0
                            if frame_motion is not None and len(faces) > 1:
                                scale_x, scale_y = w / float(det_w), h / float(det_h)
                                rx1 = max(0, int(fx * scale_x))
                                ry1 = max(0, int(fy * scale_y))
                                rx2 = min(w, int((fx + fw) * scale_x))
                                ry2 = min(h, int((fy + fh) * scale_y))
                                if rx2 > rx1 and ry2 > ry1:
                                    mot_val = float(frame_motion[ry1:ry2, rx1:rx2].mean())
                                    live_boost = 0.25 + min(3.0, mot_val / 3.5)
                            face_cands.append((cx, area_norm, conf * live_boost))
                        detected_cx = _pick_best_detection(face_cands, None if is_cut else prev_tracked_x)
                except Exception:
                    pass

            # 2. YOLOv8n Human Person Detection (secondary when faces are turned away / wide shot)
            if detected_cx is None and yolo is not None:
                try:
                    preds = yolo.predict(frame, classes=[0], conf=0.30, imgsz=384, verbose=False)
                    if preds and preds[0].boxes is not None and len(preds[0].boxes) > 0:
                        xyxy = preds[0].boxes.xyxy.cpu().numpy()
                        confs = preds[0].boxes.conf.cpu().numpy()
                        person_cands = []
                        for box, c in zip(xyxy, confs):
                            bw = max(1.0, float(box[2] - box[0]))
                            bh = max(1.0, float(box[3] - box[1]))
                            cx = ((float(box[0]) + float(box[2])) * 0.5) / w
                            area_norm = (bw * bh) / frame_area
                            person_cands.append((cx, area_norm, float(c)))
                        detected_cx = _pick_best_detection(person_cands, None if is_cut else prev_tracked_x)
                except Exception:
                    pass

            # 3. Sharpness + motion saliency cached cleanly so non-face action shots also track subject movement per-shot
            sal_cx: Optional[float] = None
            if detected_cx is None:
                lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
                mask_border = np.ones_like(lap)
                mask_border[int(h * 0.72):, :int(w * 0.25)] = 0.0
                sharp_map = cv2.GaussianBlur(lap * mask_border, (25, 25), 0)
                motion_map = np.zeros_like(sharp_map)
                if prev_gray is not None and prev_gray.shape == gray.shape:
                    motion_map = cv2.GaussianBlur(cv2.absdiff(gray, prev_gray).astype(np.float32) * mask_border, (25, 25), 0)
                combined = (sharp_map / (sharp_map.max() + 1e-5)) * 0.55 + (motion_map / (motion_map.max() + 1e-5)) * 0.45
                proj = combined.sum(axis=0)
                tot = proj.sum()
                if tot > 0:
                    w_x = float(np.sum(np.arange(w) * proj) / tot)
                    p_x = float(np.argmax(proj))
                    sal_cx = round(max(0.08, min(0.92, (0.5 * p_x + 0.5 * w_x) / w)), 3)
            else:
                prev_tracked_x = detected_cx

            prev_gray = gray
            raw_points.append((t_rel, detected_cx, is_cut))
            saliency_points.append((t_rel, sal_cx, is_cut))

        cap.release()

        # Frame 0 lacks a prior frame for live-motion disambiguation; if frame 1 locked onto
        # a high-motion speaker within the same continuous shot, align frame 0 immediately.
        if len(raw_points) >= 2 and raw_points[1][1] is not None and not raw_points[1][2]:
            if raw_points[0][1] is None or abs(raw_points[0][1] - raw_points[1][1]) >= 0.12:
                raw_points[0] = (raw_points[0][0], raw_points[1][1], raw_points[0][2])

        # Split strictly by scene cuts so coordinates never bleed across cuts, and apply zero-lag smoothing inside each shot
        any_valid = [idx for idx, (_, cx, _) in enumerate(raw_points) if cx is not None]
        active_points = raw_points if any_valid else saliency_points

        shot_groups: List[List[Tuple[float, Optional[float]]]] = []
        for t_rel, cx, is_cut in active_points:
            if not shot_groups or is_cut:
                shot_groups.append([])
            shot_groups[-1].append((t_rel, cx))

        smoothed: List[Tuple[float, float]] = []
        fallback_anchor = 0.5
        for shot in shot_groups:
            valid_in_shot = [idx for idx, (_, cx) in enumerate(shot) if cx is not None]
            if not valid_in_shot:
                # Hold nearest prior anchor cleanly only if shot lacks detections; avoid future bleeding across cuts
                shot_anchor = smoothed[-1][1] if smoothed else fallback_anchor
                for t_rel, _ in shot:
                    smoothed.append((t_rel, shot_anchor))
                continue

            filled_shot: List[float] = []
            for idx, (_, cx) in enumerate(shot):
                if cx is None:
                    nearest_idx = min(valid_in_shot, key=lambda vi: abs(vi - idx))
                    cx = float(shot[nearest_idx][1])
                filled_shot.append(max(0.08, min(0.92, float(cx))))

            # Zero-phase forward + backward EMA inside continuous shot (zero tracking lag!)
            fwd = list(filled_shot)
            bwd = list(filled_shot)
            for k in range(1, len(filled_shot)):
                fwd[k] = 0.65 * fwd[k] + 0.35 * fwd[k - 1]
            for k in range(len(filled_shot) - 2, -1, -1):
                bwd[k] = 0.65 * bwd[k] + 0.35 * bwd[k + 1]
            for (t_rel, _), f_val, b_val in zip(shot, fwd, bwd):
                centered = 0.5 * (f_val + b_val)
                smoothed.append((t_rel, round(max(0.08, min(0.92, centered)), 3)))

        return smoothed

    except Exception as e:
        logger.debug(f"Trajectory detection error on {video_path}: {e}")
        return [(0.0, 0.5)]


def detect_subject_target_x(
    video_path: str,
    start_trim: float = 0.0,
    end_trim: Optional[float] = None,
    max_samples: int = 6,
) -> float:
    """
    Returns primary median horizontal focal center (0.16..0.84) using YuNet neural
    face detection + YOLOv8n human person detection.
    """
    import numpy as np
    traj = detect_subject_trajectory(video_path, start_trim=start_trim, end_trim=end_trim, max_samples=max_samples)
    if not traj:
        return 0.5
    med_x = float(np.median([x for _, x in traj]))
    return round(max(0.08, min(0.92, med_x)), 3)


def _build_piecewise_x_expr(
    traj: List[Tuple[float, float]],
    in_w: int,
    crop_w: int,
) -> str:
    """
    Converts normalized [(t_rel, x_pct), ...] keypoints into a compact piecewise-linear
    FFmpeg filter expression for smooth dynamic human tracking inside crop=.
    """
    max_off = max(0, in_w - crop_w)
    if not traj or max_off == 0:
        return str(max_off // 2)

    # Downsample cleanly to at most 8 knots while preserving scene jumps
    if len(traj) > 8:
        idxs = [int(round(i * (len(traj) - 1) / 7.0)) for i in range(8)]
        knots = [traj[k] for k in idxs]
    else:
        knots = list(traj)

    px_knots = [
        (round(t, 3), int(round(max(0.0, min(float(max_off), xp * in_w - crop_w / 2.0)))))
        for t, xp in knots
    ]
    expr = str(px_knots[-1][1])
    for i in range(len(px_knots) - 2, -1, -1):
        t0, x0 = px_knots[i]
        t1, x1 = px_knots[i + 1]
        dt = max(0.05, t1 - t0)
        if abs(x1 - x0) <= 2:
            seg_expr = str(x0)
        else:
            seg_expr = f"{x0}+({x1 - x0})*(t-{t0:.3f})/{dt:.3f}"
        expr = f"if(lt(t,{t1:.3f}),{seg_expr},{expr})"

    return f"'round(clip({expr},0,{max_off}))'"


def build_reframe_filter(
    in_w: int,
    in_h: int,
    target_w: int = 1080,
    target_h: int = 1920,
    reframe_mode: str = "smart_auto",
    zoom_level: float = 1.0,
    target_x: float = 0.5,
    fps: int = 30,
    target_trajectory: Optional[List[Tuple[float, float]]] = None,
) -> str:
    """
    Constructs an FFmpeg video filter chain to reframe 16:9 / arbitrary footage into 9:16 vertical.
    Supports continuous person/face pan tracking via target_trajectory when reframe_mode='smart_auto'.
    """
    is_landscape = (in_w > in_h)
    zoom = float(zoom_level) if str(zoom_level) != "push_in" and float(zoom_level or 1.0) > 0 else 1.0
    is_push_in = (str(zoom_level) == "push_in" or zoom_level == -1.0)

    # For square (1:1) or landscape (16:9) targets, scale & crop cleanly to target dimensions
    if target_w >= target_h:
        if target_w > target_h and in_h > in_w and reframe_mode == "fit_blur":
            return (
                f"split[bg][fg];"
                f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},boxblur=25:12,eq=brightness=-0.08[bg_b];"
                f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fg_f];"
                f"[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps}"
            )
        if zoom > 1.02:
            crop_w = int(round(target_w / zoom))
            crop_h = int(round(target_h / zoom))
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={crop_w}:{crop_h}:(in_w-{crop_w})/2:(in_h-{crop_h})/2,"
                f"scale={target_w}:{target_h},setsar=1,fps={fps}"
            )
        return (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},"
            f"setsar=1,fps={fps}"
        )

    if not is_landscape:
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

    if reframe_mode == "fit_blur":
        return (
            f"split[bg][fg];"
            f"[bg]scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,"
            f"crop=270:480,boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear,eq=brightness=-0.08[bg_b];"
            f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fg_f];"
            f"[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps}"
        )

    base_crop_w = int(round(in_h * (target_w / target_h)))
    base_crop_h = in_h

    if is_push_in:
        if reframe_mode == "left":
            x_pct = 0.22
        elif reframe_mode == "right":
            x_pct = 0.78
        elif reframe_mode == "smart_auto":
            x_pct = target_x
        else:
            x_pct = 0.50

        x_off = int(round(max(0, min(in_w - base_crop_w, x_pct * in_w - base_crop_w / 2.0))))
        return (
            f"crop={base_crop_w}:{base_crop_h}:{x_off}:0,"
            f"scale={target_w}:{target_h},"
            f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={target_w}x{target_h}:fps={fps},"
            f"setsar=1,fps={fps}"
        )

    eff_zoom = max(1.0, min(2.5, zoom))
    eff_crop_w = int(round(base_crop_w / eff_zoom))
    eff_crop_h = int(round(base_crop_h / eff_zoom))
    y_off = int(round((in_h - eff_crop_h) / 2.0))

    # Use dynamic piecewise-linear trajectory when person/camera shifts across clip
    if reframe_mode == "smart_auto" and target_trajectory and len(target_trajectory) >= 2:
        xs = [x for _, x in target_trajectory]
        if max(xs) - min(xs) >= 0.032:
            x_expr = _build_piecewise_x_expr(target_trajectory, in_w, eff_crop_w)
            return (
                f"crop={eff_crop_w}:{eff_crop_h}:{x_expr}:{y_off},"
                f"scale={target_w}:{target_h},"
                f"setsar=1,fps={fps}"
            )

    if reframe_mode == "left":
        x_pct = 0.22
    elif reframe_mode == "right":
        x_pct = 0.78
    elif reframe_mode == "smart_auto":
        x_pct = target_x
    else:
        x_pct = 0.50

    x_center = x_pct * in_w
    x_off = int(round(max(0, min(in_w - eff_crop_w, x_center - eff_crop_w / 2.0))))

    return (
        f"crop={eff_crop_w}:{eff_crop_h}:{x_off}:{y_off},"
        f"scale={target_w}:{target_h},"
        f"setsar=1,fps={fps}"
    )
