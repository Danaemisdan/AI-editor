"""
Person & Face Background Removal Engine
Uses cached rembg (u2net) + OpenCV YuNet face tracking to isolate either:
1. Full speaker body / person frame (`full_frame`)
2. Tight face & upper-torso floating cutout (`face_cutout`)
Composites the background-removed speaker smoothly over any movie trailer or backdrop video
while keeping original reviewer voice audio synced at 30fps.
"""

import logging
import os
import subprocess
from typing import Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger("video_editor.bg_remover")

_REMBG_SESSION = None
_YUNET_PATH = os.path.abspath(os.path.join("assets", "models", "face_detection_yunet_2023mar.onnx"))
_YUNET_DETECTOR = None


def _get_rembg_session():
    global _REMBG_SESSION
    if _REMBG_SESSION is not None:
        return _REMBG_SESSION
    from rembg import new_session
    _REMBG_SESSION = new_session("u2net")
    return _REMBG_SESSION


def _get_yunet():
    global _YUNET_DETECTOR
    if _YUNET_DETECTOR is not None:
        return _YUNET_DETECTOR
    if os.path.exists(_YUNET_PATH):
        try:
            _YUNET_DETECTOR = cv2.FaceDetectorYN.create(_YUNET_PATH, "", (320, 320), 0.45, 0.3, 10)
        except Exception as exc:
            logger.debug("YuNet init skipped: %s", exc)
    return _YUNET_DETECTOR


def _detect_primary_face_box(
    frame_bgr: np.ndarray,
    prev_cx: Optional[int] = None,
    motion_gray: Optional[np.ndarray] = None,
) -> Optional[Tuple[int, int, int, int]]:
    """
    Returns (cx, cy, bw, bh) centered symmetrically on the live speaker's face.
    Uses confidence, optional motion energy map (to ignore static movie posters),
    and prev_cx continuity.
    """
    h, w = frame_bgr.shape[:2]
    det = _get_yunet()
    if det is None:
        return None
    try:
        det.setInputSize((w, h))
        _, faces = det.detect(frame_bgr)
        if faces is None or len(faces) == 0:
            return None

        def _score_face(f) -> float:
            conf = float(f[14])
            fx, fy, fw, fh = max(0, int(f[0])), max(0, int(f[1])), max(16, int(f[2])), max(16, int(f[3]))
            area = float(fw * fh)
            sc = (conf ** 2.2) * (area ** 0.20)
            fcx = fx + fw * 0.5
            if motion_gray is not None and len(faces) > 1:
                rx1, ry1 = max(0, fx), max(0, fy)
                rx2, ry2 = min(w, fx + fw), min(h, fy + fh)
                if rx2 > rx1 and ry2 > ry1:
                    mot = float(np.mean(motion_gray[ry1:ry2, rx1:rx2]))
                    sc *= (0.30 + min(3.0, mot / 3.5))
            if prev_cx is not None:
                dist_norm = abs(fcx - float(prev_cx)) / float(max(1, w))
                sc *= max(0.25, 1.35 - dist_norm * 1.6)
            return sc

        best = max(faces, key=_score_face)
        fx, fy, fw, fh = int(best[0]), int(best[1]), int(best[2]), int(best[3])
        cx = fx + fw // 2
        cy = fy + int(fh * 0.58)
        bw = max(280, int(fw * 3.8))
        bh = max(300, int(fh * 3.6))
        return (cx, cy, bw, bh)
    except Exception:
        return None


def _detect_video_speaker_box(video_path: str) -> Optional[Tuple[int, int, int, int]]:
    """
    Samples multiple frames across a clip and uses inter-frame face motion to lock
    onto the actual talking speaker rather than static background movie posters.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    samples = []
    if total > 4:
        idxs = sorted({min(total - 2, max(0, int(total * r))) for r in (0.12, 0.30, 0.50, 0.72, 0.88)})
    else:
        idxs = [0]

    boxes = []
    for f_idx in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
        r1, fr1 = cap.read()
        r2, fr2 = cap.read()
        if not r1 or fr1 is None:
            continue
        mot = None
        if r2 and fr2 is not None and fr2.shape == fr1.shape:
            g1 = cv2.cvtColor(fr1, cv2.COLOR_BGR2GRAY)
            g2 = cv2.cvtColor(fr2, cv2.COLOR_BGR2GRAY)
            mot = cv2.absdiff(g1, g2)
        b = _detect_primary_face_box(fr1, motion_gray=mot)
        if b is not None:
            boxes.append(b)
    cap.release()
    if not boxes:
        return None
    return (
        int(np.median([b[0] for b in boxes])),
        int(np.median([b[1] for b in boxes])),
        int(np.median([b[2] for b in boxes])),
        int(np.median([b[3] for b in boxes])),
    )


def _crop_centered_on_face(frame_bgr: np.ndarray, cx: int, cy: int, bw: int, bh: int) -> Tuple[np.ndarray, np.ndarray]:
    """
    Extracts a (bh x bw) patch centered horizontally at cx while staying flush within
    vertical bounds (no bottom stretch artifacts). Returns (patch_bgr, valid_mask_hw1)
    where padded out-of-frame horizontal regions have valid_mask = 0.
    """
    h, w = frame_bgr.shape[:2]
    eff_bh = min(bh, h)
    y1 = max(0, min(h - eff_bh, cy - eff_bh // 2))
    y2 = y1 + eff_bh

    half_w = bw // 2
    x1 = cx - half_w
    x2 = x1 + bw

    pad_l = max(0, -x1)
    pad_r = max(0, x2 - w)
    sx1, sx2 = max(0, x1), min(w, x2)
    patch = frame_bgr[y1:y2, sx1:sx2]
    valid = np.ones((eff_bh, max(1, sx2 - sx1)), dtype=np.float32)

    if pad_l or pad_r:
        patch = cv2.copyMakeBorder(patch, 0, 0, pad_l, pad_r, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        valid = cv2.copyMakeBorder(valid, 0, 0, pad_l, pad_r, cv2.BORDER_CONSTANT, value=0.0)
    return patch, valid[:, :, None]


def _feather_cutout_borders(alpha: np.ndarray, margin_px: int = 16) -> np.ndarray:
    """Softly fades left/right/top cutout borders so a hard vertical crop line never slices a person."""
    h, w = alpha.shape[:2]
    m = min(margin_px, max(4, w // 10), max(4, h // 10))
    if m <= 1:
        return alpha
    out = alpha.copy()
    ramp = np.linspace(0.0, 1.0, m, dtype=np.float32)
    out[:, :m, 0] *= ramp[None, :]
    out[:, w - m:, 0] *= ramp[::-1][None, :]
    out[:m, :, 0] *= ramp[:, None]
    return out


def _compute_alpha_mask(frame_bgr: np.ndarray, max_side: int = 384) -> np.ndarray:
    """Computes smooth [0..1] float32 foreground alpha mask using cached rembg u2net."""
    from PIL import Image
    from rembg import remove

    h, w = frame_bgr.shape[:2]
    scale = min(1.0, float(max_side) / float(max(h, w)))
    if scale < 0.99:
        sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
        small_rgb = cv2.cvtColor(cv2.resize(frame_bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    else:
        small_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

    pil_in = Image.fromarray(small_rgb)
    rgba = np.array(remove(pil_in, session=_get_rembg_session(), only_mask=True))
    if rgba.ndim == 3:
        mask_u8 = rgba[:, :, 0]
    else:
        mask_u8 = rgba

    if mask_u8.shape[0] != h or mask_u8.shape[1] != w:
        mask_u8 = cv2.resize(mask_u8, (w, h), interpolation=cv2.INTER_LINEAR)

    # Smooth cutout halo edges slightly
    mask_u8 = cv2.GaussianBlur(mask_u8, (5, 5), 0)
    return (mask_u8.astype(np.float32) / 255.0)[:, :, None]


def _compute_chroma_alpha_mask(
    frame_bgr: np.ndarray,
    chroma_color: str = "auto",
    similarity: float = 0.28,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Fast HSV/Lab Chroma Key segmentation (green screen, blue screen, custom hex, or auto corner key).
    Returns (alpha_float32_hw1, despill_frame_bgr).
    """
    h, w = frame_bgr.shape[:2]
    c_str = (chroma_color or "auto").strip().lower()
    if c_str in ("green", "#00ff00"):
        key_bgr = np.array([0, 220, 0], dtype=np.float32)
    elif c_str in ("blue", "#0000ff"):
        key_bgr = np.array([220, 0, 0], dtype=np.float32)
    elif c_str.startswith("#") and len(c_str) == 7:
        r, g, b = int(c_str[1:3], 16), int(c_str[3:5], 16), int(c_str[5:7], 16)
        key_bgr = np.array([b, g, r], dtype=np.float32)
    else:
        # Auto-sample dominant top-left / top-right corner background tone
        tl = frame_bgr[4:24, 4:24].reshape(-1, 3)
        tr = frame_bgr[4:24, max(0, w - 24):max(1, w - 4)].reshape(-1, 3)
        corners = np.vstack([tl, tr])
        key_bgr = np.median(corners, axis=0).astype(np.float32)

    lab_frame = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2Lab).astype(np.float32)
    key_lab = cv2.cvtColor(np.clip(key_bgr, 0, 255).astype(np.uint8).reshape(1, 1, 3), cv2.COLOR_BGR2Lab).astype(np.float32).reshape(1, 1, 3)

    # Color distance in perceptual CIELAB chrominance (a, b weighted strongly to ignore shadows)
    dL = (lab_frame[:, :, 0] - key_lab[:, :, 0]) * 0.35
    da = (lab_frame[:, :, 1] - key_lab[:, :, 1])
    db = (lab_frame[:, :, 2] - key_lab[:, :, 2])
    dist = np.sqrt(dL * dL + da * da + db * db) / 140.0

    thresh = max(0.08, min(0.65, float(similarity or 0.28)))
    feather = max(0.05, thresh * 0.35)
    alpha = np.clip((dist - thresh) / feather, 0.0, 1.0).astype(np.float32)
    alpha = cv2.GaussianBlur(alpha, (5, 5), 0)

    # Mild green/blue edge spill suppression on semi-transparent boundary pixels
    work = frame_bgr.astype(np.float32)
    if key_bgr[1] > key_bgr[0] + 25 and key_bgr[1] > key_bgr[2] + 25:
        avg_rb = (work[:, :, 0] + work[:, :, 2]) * 0.5
        work[:, :, 1] = np.minimum(work[:, :, 1], avg_rb * 1.08 + 8.0)

    return alpha[:, :, None], np.clip(work, 0, 255).astype(np.uint8)


def _sample_single_frame(path: str, sample_time: float = 1.0) -> Optional[np.ndarray]:
    if not path or not os.path.exists(path):
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        return cv2.imread(path)
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    idx = min(max(0, total - 1), int(round(max(0.0, sample_time) * fps))) if total > 0 else 0
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ret, fr = cap.read()
    cap.release()
    return fr if ret else None


def render_cutout_preview_png(
    foreground_video: str,
    background_media: Optional[str],
    output_png_path: str,
    mode: str = "face_cutout",
    chroma_color: str = "auto",
    chroma_similarity: float = 0.28,
    target_width: int = 1080,
    target_height: int = 1920,
    position: str = "bottom_center",
) -> str:
    """Renders an instant 1-frame composite PNG showing Review FG cutout / chroma key over Movie BG."""
    os.makedirs(os.path.dirname(os.path.abspath(output_png_path)), exist_ok=True)
    fg_frame = _sample_single_frame(foreground_video, 1.5)
    if fg_frame is None:
        raise RuntimeError("Could not read a sample frame from the review video.")

    bg_frame = _sample_single_frame(background_media, 2.0) if background_media else None
    if bg_frame is None:
        bg_frame = np.zeros((target_height, target_width, 3), dtype=np.uint8)
        bg_frame[:, :] = (28, 18, 12)
        cv2.putText(bg_frame, "MOVIE BACKGROUND PREVIEW", (90, target_height // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (90, 180, 210), 3)

    canvas = _cover_resize(bg_frame, target_width, target_height).astype(np.float32)

    fg_work = fg_frame
    valid_mask = None
    if mode == "face_cutout":
        box = _detect_video_speaker_box(foreground_video) if not foreground_video.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) else None
        if box is None:
            box = _detect_primary_face_box(fg_work)
        if box is not None:
            cx, cy, bw, bh = box
            fg_work, valid_mask = _crop_centered_on_face(fg_work, cx, cy, bw, bh)

    fh_orig, fw_orig = fg_work.shape[:2]
    scale_r = 0.56 if mode == "face_cutout" else 0.68
    overlay_w = max(240, int(round(target_width * scale_r)))
    overlay_h = max(240, int(round(fh_orig * (overlay_w / float(max(1, fw_orig))))))
    max_h = int(target_height * (0.46 if mode == "face_cutout" else 0.58))
    if overlay_h > max_h:
        overlay_h = max_h
        overlay_w = max(180, int(round(fw_orig * (overlay_h / float(max(1, fh_orig))))))

    fg_scaled = cv2.resize(fg_work, (overlay_w, overlay_h), interpolation=cv2.INTER_LINEAR)

    if mode == "none":
        alpha = np.ones((overlay_h, overlay_w, 1), dtype=np.float32)
    elif mode == "chroma_key":
        alpha, fg_scaled = _compute_chroma_alpha_mask(fg_scaled, chroma_color=chroma_color, similarity=chroma_similarity)
    else:
        alpha = _feather_cutout_borders(_compute_alpha_mask(fg_scaled, max_side=384), margin_px=16)
    if valid_mask is not None:
        vm_s = cv2.resize(valid_mask[:, :, 0], (overlay_w, overlay_h), interpolation=cv2.INTER_LINEAR)[:, :, None]
        alpha = alpha * vm_s

    if position == "bottom_center":
        ox, oy = max(0, (target_width - overlay_w) // 2), max(0, target_height - overlay_h)
    elif position == "bottom_left":
        ox, oy = 20, max(0, target_height - overlay_h)
    else:
        ox, oy = max(0, target_width - overlay_w - 18), max(0, target_height - overlay_h)

    x2, y2 = min(target_width, ox + overlay_w), min(target_height, oy + overlay_h)
    cw, ch = x2 - ox, y2 - oy
    if cw > 0 and ch > 0:
        canvas[oy:y2, ox:x2] = fg_scaled[:ch, :cw].astype(np.float32) * alpha[:ch, :cw] + canvas[oy:y2, ox:x2] * (1.0 - alpha[:ch, :cw])

    cv2.imwrite(output_png_path, np.clip(canvas, 0, 255).astype(np.uint8))
    return output_png_path


def remove_image_background(input_image_path: str, output_png_path: str) -> str:
    """Removes background cleanly from a person/face photo and saves RGBA PNG."""
    from PIL import Image
    from rembg import remove

    os.makedirs(os.path.dirname(os.path.abspath(output_png_path)), exist_ok=True)
    img = Image.open(input_image_path).convert("RGBA")
    out = remove(img, session=_get_rembg_session())
    out.save(output_png_path, "PNG")
    return output_png_path


def _cover_resize(frame_bgr: np.ndarray, tw: int, th: int) -> np.ndarray:
    ih, iw = frame_bgr.shape[:2]
    if iw == tw and ih == th:
        return frame_bgr
    scale = max(tw / float(iw), th / float(ih))
    nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0 = max(0, (nw - tw) // 2)
    y0 = max(0, (nh - th) // 2)
    return resized[y0:y0 + th, x0:x0 + tw]


def composite_person_over_background(
    foreground_video: str,
    background_video: str,
    output_path: str,
    mode: str = "full_frame",
    target_width: int = 1080,
    target_height: int = 1920,
    fg_scale_ratio: float = 0.62,
    position: str = "bottom_center",
    fps: int = 30,
    seg_stride: int = 2,
    chroma_color: str = "auto",
    chroma_similarity: float = 0.28,
) -> str:
    """
    Extracts foreground speaker cutout (`full_frame`, `face_cutout` via u2net, or `chroma_key`) from
    `foreground_video` and composites seamlessly over `background_video`
    (e.g. movie trailer footage), preserving original `foreground_video` audio.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fg_cap = cv2.VideoCapture(foreground_video)
    bg_cap = cv2.VideoCapture(background_video)

    if not fg_cap.isOpened() or not bg_cap.isOpened():
        raise RuntimeError("Could not open foreground or background video for cutout compositing.")

    src_fps = fg_cap.get(cv2.CAP_PROP_FPS) or float(fps)
    total_fg_frames = int(fg_cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    est_dur = (total_fg_frames / max(1.0, src_fps)) if total_fg_frames > 0 else 4.0
    out_frame_count = max(1, int(round(est_dur * fps)))

    # Probe audio presence on foreground video cleanly
    has_audio = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name", "-of", "default=noprint_wrappers=1:nokey=1", foreground_video],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ).stdout.strip() != ""

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{target_width}x{target_height}", "-r", str(fps), "-i", "pipe:0",
    ]
    if has_audio:
        cmd.extend([
            "-i", foreground_video,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        ])
    else:
        cmd.extend([
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        ])

    cmd.extend([
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-shortest", output_path,
    ])

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    cached_alpha: Optional[np.ndarray] = None
    locked_face_box: Optional[Tuple[int, int, int, int]] = _detect_video_speaker_box(foreground_video) if mode == "face_cutout" else None
    last_fg: Optional[np.ndarray] = None
    prev_fg_gray: Optional[np.ndarray] = None

    try:
        for out_idx in range(out_frame_count):
            # Sync foreground frame timestamp to fixed 30fps output timeline
            t_sec = out_idx / float(fps)
            fg_idx_target = min(max(0, total_fg_frames - 1), int(round(t_sec * src_fps))) if total_fg_frames > 0 else out_idx
            cur_pos = int(fg_cap.get(cv2.CAP_PROP_POS_FRAMES) or 0)
            while cur_pos <= fg_idx_target:
                ret_f, frame_f = fg_cap.read()
                if not ret_f:
                    break
                last_fg = frame_f
                cur_pos += 1
            if last_fg is None:
                ret_f, frame_f = fg_cap.read()
                if not ret_f:
                    break
                last_fg = frame_f

            ret_b, bg_frame = bg_cap.read()
            if not ret_b:
                bg_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret_b, bg_frame = bg_cap.read()
                if not ret_b:
                    bg_frame = np.zeros((target_height, target_width, 3), dtype=np.uint8)

            canvas = _cover_resize(bg_frame, target_width, target_height).astype(np.float32)

            fg_work = last_fg
            valid_mask = None
            cur_gray = cv2.cvtColor(fg_work, cv2.COLOR_BGR2GRAY)
            mot_gray = cv2.absdiff(cur_gray, prev_fg_gray) if (prev_fg_gray is not None and prev_fg_gray.shape == cur_gray.shape) else None
            prev_fg_gray = cur_gray

            if mode == "face_cutout":
                if out_idx % 4 == 0 or locked_face_box is None:
                    prev_anchor_cx = locked_face_box[0] if locked_face_box is not None else None
                    box = _detect_primary_face_box(fg_work, prev_cx=prev_anchor_cx, motion_gray=mot_gray)
                    if box is not None:
                        if locked_face_box is None:
                            locked_face_box = box
                        else:
                            lx, ly, lw, lh = locked_face_box
                            nx, ny, nw, nh = box
                            locked_face_box = (
                                int(round(0.45 * nx + 0.55 * lx)),
                                int(round(0.45 * ny + 0.55 * ly)),
                                int(round(0.35 * nw + 0.65 * lw)),
                                int(round(0.35 * nh + 0.65 * lh)),
                            )
                if locked_face_box is not None:
                    cx, cy, bw, bh = locked_face_box
                    fg_work, valid_mask = _crop_centered_on_face(fg_work, cx, cy, bw, bh)

            # Scale cutout cleanly centered horizontally at bottom without slicing faces
            fh_orig, fw_orig = fg_work.shape[:2]
            overlay_w = max(240, int(round(target_width * (0.56 if mode == "face_cutout" else fg_scale_ratio))))
            overlay_h = max(240, int(round(fh_orig * (overlay_w / float(max(1, fw_orig))))))
            max_h = int(target_height * (0.46 if mode == "face_cutout" else 0.56))
            if overlay_h > max_h:
                overlay_h = max_h
                overlay_w = max(180, int(round(fw_orig * (overlay_h / float(max(1, fh_orig))))))

            fg_scaled = cv2.resize(fg_work, (overlay_w, overlay_h), interpolation=cv2.INTER_LINEAR)

            if mode == "chroma_key":
                alpha, fg_scaled = _compute_chroma_alpha_mask(
                    fg_scaled, chroma_color=chroma_color, similarity=chroma_similarity
                )
            else:
                if cached_alpha is None or (out_idx % max(1, seg_stride) == 0) or cached_alpha.shape[:2] != (overlay_h, overlay_w):
                    cached_alpha = _feather_cutout_borders(_compute_alpha_mask(fg_scaled, max_side=320), margin_px=16)
                alpha = cached_alpha
            if valid_mask is not None:
                vm_s = cv2.resize(valid_mask[:, :, 0], (overlay_w, overlay_h), interpolation=cv2.INTER_LINEAR)[:, :, None]
                alpha = alpha * vm_s
            if position == "bottom_center":
                ox = max(0, (target_width - overlay_w) // 2)
                oy = max(0, target_height - overlay_h)
            elif position == "bottom_left":
                ox = 20
                oy = max(0, target_height - overlay_h)
            else:
                ox = max(0, target_width - overlay_w - 18)
                oy = max(0, target_height - overlay_h)

            x2 = min(target_width, ox + overlay_w)
            y2 = min(target_height, oy + overlay_h)
            cw = x2 - ox
            ch = y2 - oy
            if cw > 0 and ch > 0:
                roi_bg = canvas[oy:y2, ox:x2]
                roi_fg = fg_scaled[:ch, :cw].astype(np.float32)
                roi_a = alpha[:ch, :cw]
                canvas[oy:y2, ox:x2] = roi_fg * roi_a + roi_bg * (1.0 - roi_a)

            proc.stdin.write(np.clip(canvas, 0, 255).astype(np.uint8).tobytes())

        proc.stdin.flush()
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore")
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg cutout composite failed: {stderr_out[:240]}")
        return output_path
    finally:
        fg_cap.release()
        bg_cap.release()
