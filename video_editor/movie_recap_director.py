"""
AI Movie Recap Director
Autonomous full-movie storyline analyzer, OCR title-screen locator,
frame-by-frame subject tracker & two-speaker cut reframer, fast realistic
Telugu/Hindi/Tamil/English AI narrator (Edge TTS), word-synced subtitles,
and progressive-blur Part-1 Cliffhanger + Subscribe/Bell overlay renderer.

Strictly serious storytelling mode (no comedy trolls / memes).
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import math
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from video_editor.low_spec_optimizer import HardwareOptimizer
from video_editor.reframer import (
    _get_yolo_person_detector,
    _get_yunet_detector,
    _pick_best_detection,
)
from video_editor.runtime_paths import is_ad_or_bumper_frame, is_ad_or_bumper_text, run_ffmpeg
from video_editor.subtitle_generator import SubtitleGenerator

logger = logging.getLogger(__name__)

_EASYOCR_READER = None
_EASYOCR_LOCK = __import__("threading").Lock()


def _get_ocr_reader():
    """Lazy-load shared EasyOCR reader for credit/title detection with writable user_network dir."""
    global _EASYOCR_READER
    if _EASYOCR_READER is None:
        import easyocr
        user_net = os.path.abspath(os.path.join("temp", "easyocr_user_net"))
        os.makedirs(user_net, exist_ok=True)
        model_dir = os.path.abspath(os.path.join("assets", "models", "easyocr", "model"))
        kw = {"gpu": False, "verbose": False, "user_network_directory": user_net}
        if os.path.isdir(model_dir) and any(fn.endswith(".pth") for fn in os.listdir(model_dir)):
            kw["model_storage_directory"] = model_dir
            kw["download_enabled"] = False
        _EASYOCR_READER = easyocr.Reader(["en", "ko"], **kw)
    return _EASYOCR_READER


@dataclass
class RecapBeat:
    """One narrative + visual segment of the recap video."""
    index: int
    narration: str
    scene_start: float
    scene_end: float
    shot_mode: str = "scene_wide"  # title_wide | track_pan | two_speaker_cut | scene_wide
    is_title_card: bool = False
    is_cliffhanger: bool = False
    cta_narration: str = ""  # Optional second phase over blur + Subscribe/Bell popup
    chapter_label: str = ""
    tts_narration: str = ""  # Optional native script pronunciation when narration is Romanized Tinglish/Hinglish
    poster_path: str = ""  # Optional local poster backdrop when no embedded title card exists in clip
    audio_path: str = ""
    audio_dur: float = 0.0
    cta_audio_path: str = ""
    cta_audio_dur: float = 0.0
    words: List[Dict[str, Any]] = field(default_factory=list)
    cta_words: List[Dict[str, Any]] = field(default_factory=list)
    hold_pad: float = 0.0


def _ffprobe_info(path: str) -> Dict[str, Any]:
    from video_editor.runtime_paths import probe_media
    return probe_media(path, timeout_sec=15.0)


def _ffprobe_duration(path: str) -> float:
    from video_editor.runtime_paths import probe_duration
    return probe_duration(path, fallback=0.0)


def extract_subtitles_from_movie(
    video_path: str,
    out_srt_path: str,
    preferred_langs: Tuple[str, ...] = ("eng", "en", "kor", "ko", "hin", "hi", "tel", "te"),
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> List[Tuple[float, float, str]]:
    """
    Extracts embedded subtitles via ffmpeg (or falls back to Whisper ASR if none exist)
    and returns parsed [(start_s, end_s, text), ...].
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_srt_path)), exist_ok=True)
    if not os.path.exists(out_srt_path) or os.path.getsize(out_srt_path) < 100:
        info = _ffprobe_info(video_path)
        sub_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "subtitle"]
        chosen_idx = None
        if sub_streams:
            for pref in preferred_langs:
                for st in sub_streams:
                    lang = str((st.get("tags") or {}).get("language", "")).lower()
                    if lang.startswith(pref):
                        chosen_idx = st.get("index")
                        break
                if chosen_idx is not None:
                    break
            if chosen_idx is None:
                chosen_idx = sub_streams[0].get("index")

        if chosen_idx is not None:
            run_ffmpeg(
                ["ffmpeg", "-y", "-i", video_path, "-map", f"0:{chosen_idx}", out_srt_path],
                capture_output=True, check=False,
            )

    if not os.path.exists(out_srt_path) or os.path.getsize(out_srt_path) < 80:
        logger.warning("No embedded subtitle stream found; sampling distributed audio across full video...")
        try:
            from video_editor.audio_transcriber import AudioTranscriber
            tr = AudioTranscriber(model_size=None)
            vid_dur = _ffprobe_duration(video_path)
            cues: List[Tuple[float, float, str]] = []
            if vid_dur > 240.0:
                # Sample evenly spaced 9s dialogue windows across 2%-92% (14 on low-spec CPU, 20 on standard)
                hw_p = HardwareOptimizer.get_hardware_profile()
                n_slices = 18 if str(hw_p.get("hardware_tier")) in ("ultra_low_spec", "low_spec") else 26
                sample_starts = list(np.linspace(max(6.0, vid_dur * 0.02), max(20.0, vid_dur * 0.93 - 12.0), n_slices))
                tmp_slice_dir = os.path.join(os.path.dirname(os.path.abspath(out_srt_path)), "asr_slices")
                os.makedirs(tmp_slice_dir, exist_ok=True)
                _halluc_re = re.compile(
                    r"^(?:thank\s*you(?:\s+for\s+watching)?|thanks(?:\s+for\s+watching)?|see\s+you\s+in\s+the\s+next\s+video|subscribe|amara\.org|subtitles\s+by|captions\s+by|you|the|mbc|applause|music)[.!?\s]*$",
                    re.IGNORECASE,
                )

                def _asr_one_slice(idx_t: Tuple[int, float]) -> List[Tuple[float, float, str]]:
                    s_idx, s_t = idx_t
                    slice_wav = os.path.join(tmp_slice_dir, f"slice_{s_idx:02d}.wav")
                    run_ffmpeg(
                        [
                            "ffmpeg", "-y", "-ss", f"{float(s_t):.2f}", "-i", video_path,
                            "-t", "11.0", "-vn", "-ac", "1", "-ar", "16000",
                            "-af", "highpass=f=80,lowpass=f=7500,volume=1.35",
                            "-c:a", "pcm_s16le", slice_wav,
                        ],
                        capture_output=True, check=False,
                    )
                    if not os.path.isfile(slice_wav) or os.path.getsize(slice_wav) < 4000:
                        return []
                    tx_s = tr.transcribe_with_words(slice_wav, language=None, fast_scan=True, task="translate")
                    try:
                        os.remove(slice_wav)
                    except OSError:
                        pass
                    out_s: List[Tuple[float, float, str]] = []
                    for sg in (tx_s.get("segments") or []):
                        txt_s = re.sub(r"\s+", " ", str(sg.get("text") or "")).strip()
                        if not txt_s or len(txt_s) < 6 or _halluc_re.match(txt_s):
                            continue
                        # Drop degenerate Whisper loops like "no no no no" or "looking at the mirror looking at the mirror"
                        words_s = re.findall(r"[a-z0-9]+", txt_s.lower())
                        if len(words_s) >= 3 and len(set(words_s)) <= 2:
                            continue
                        if len(words_s) >= 6 and len(set(words_s)) <= max(3, int(len(words_s) * 0.45)):
                            continue
                        out_s.append((round(float(s_t) + float(sg.get("start") or 0.0), 2), round(float(s_t) + float(sg.get("end") or 2.0), 2), txt_s))
                    return out_s

                seen_slice_keys: set[str] = set()
                total_sl = max(1, len(sample_starts))
                for i_sl, st_sl in enumerate(sample_starts):
                    if progress_cb:
                        progress_cb(13 + int((i_sl / total_sl) * 26), f"Listening & translating dialogue window {i_sl + 1}/{total_sl}...")
                    for item in _asr_one_slice((i_sl, float(st_sl))):
                        sig = re.sub(r"[^a-z0-9\u0900-\u0d7f]+", "", item[2].lower())[:48]
                        if sig and sig not in seen_slice_keys:
                            seen_slice_keys.add(sig)
                            cues.append(item)
                cues.sort(key=lambda c: c[0])
            else:
                tx = tr.transcribe_with_words(video_path, language=None, fast_scan=True, task="translate")
                segs = tx.get("segments") or []
                if segs:
                    cues = [
                        (float(s.get("start") or 0.0), float(s.get("end") or 2.0), str(s.get("text") or "").strip())
                        for s in segs if str(s.get("text") or "").strip()
                    ]
                else:
                    words = tx.get("words") or []
                    buf, b0, b1 = [], None, None
                    for w in words:
                        if b0 is None:
                            b0 = float(w.get("start") or 0.0)
                        buf.append(str(w.get("word") or ""))
                        b1 = float(w.get("end") or (b0 + 1.0))
                        if len(buf) >= 9 or (b1 - b0 >= 4.0):
                            cues.append((b0, b1, " ".join(buf).strip()))
                            buf, b0, b1 = [], None, None
                    if buf and b0 is not None:
                        cues.append((b0, b1 or b0 + 2.0, " ".join(buf).strip()))

            # Cache extracted ASR cues cleanly to SRT so repeated renders or script->export skip re-transcribing
            if cues:
                try:
                    def _fmt_srt(ts: float) -> str:
                        h = int(ts // 3600)
                        m = int((ts % 3600) // 60)
                        sec = int(ts % 60)
                        ms = int(round((ts - int(ts)) * 1000)) % 1000
                        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"
                    with open(out_srt_path, "w", encoding="utf-8") as sf:
                        for idx_c, (cs, ce, ctxt) in enumerate(cues, 1):
                            sf.write(f"{idx_c}\n{_fmt_srt(max(0.0, cs))} --> {_fmt_srt(max(cs + 0.5, ce))}\n{ctxt}\n\n")
                except OSError:
                    pass
            return cues
        except Exception as e:
            logger.error(f"Subtitle extraction fallback failed: {e}")
            return []

    return parse_srt_file(out_srt_path)


def parse_srt_file(srt_path: str) -> List[Tuple[float, float, str]]:
    """Parses standard SRT timestamp blocks into [(start_s, end_s, clean_text), ...]."""
    with open(srt_path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()

    def _to_sec(t: str) -> float:
        h, m, rest = t.strip().split(":")
        sec, ms = rest.replace(",", ".").split(".")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000.0

    cues: List[Tuple[float, float, str]] = []
    for blk in re.split(r"\n\s*\n", raw.strip()):
        lines = blk.splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            p1, p2 = [x.strip() for x in lines[1].split("-->")[:2]]
            p2 = p2.split(" ")[0]
            txt = re.sub(r"\{[^}]*\}|<[^>]+>", "", " ".join(lines[2:])).strip()
            if txt:
                cues.append((_to_sec(p1), _to_sec(p2), txt))
    return cues


def find_movie_title_card_ocr(
    video_path: str,
    movie_name: str,
    duration_sec: float,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    quick_opening_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Hybrid Multilingual + Graphical Title Screen Detector:
    1) Fast OpenCV visual triage across cold-open (0..12s), opening credits (..480s), and optional closing credits.
    2) Fuzzy ASCII + multi-word EasyOCR matching (tolerates stylized 3D letter artifacts & subtitles/presents text).
    3) Language-agnostic CRAFT typography/logo detection (`reader.detect`) + SmolVLM graphic title verification
       so Telugu/Hindi/Tamil/Korean scripts and 3D graphical title videos are caught accurately.
    """
    import difflib
    from .scene_vision import classify_title_card_candidates

    target_raw = (movie_name or "").strip().lower()
    target_clean = re.sub(r"[^a-z0-9]", "", target_raw)
    target_words = [w for w in re.findall(r"[a-z0-9]+", target_raw) if len(w) >= 3]
    if not target_clean and not target_raw:
        return None

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None

    try:
        reader = _get_ocr_reader()
    except Exception as e:
        logger.warning(f"EasyOCR unavailable ({e}); skipping OCR title search.")
        cap.release()
        return None

    yunet = _get_yunet_detector()
    hw = HardwareOptimizer.get_hardware_profile()
    pct_base = 42 if quick_opening_only else 6

    pure_bumper_tokens = {
        "censor", "certificate", "certification", "dolby", "dts", "cbbfc", "cbfc", "statutory",
        "smoking", "injurious", "tobacco", "cancer", "disclaimer", "copyright", "fictional",
        "allrights", "presents", "banner",
    }
    studio_credit_only = {
        "presents", "productions", "entertainment", "directedby", "producedby", "musicby",
        "starring", "screenplay", "cinematography", "lyrics", "editor", "choreography",
        "banners", "studios", "disclaimer", "smoking", "tobacco", "statutory",
    }

    # Broad scan window covering cold open (1.5s+), delayed post-intro titles (up to 8m), and closing cards
    if duration_sec <= 120.0:
        dense_times = list(np.arange(0.5, max(2.0, duration_sec * 0.88), 1.5))
    else:
        open_end = min(480.0, max(120.0, duration_sec * 0.14))
        open_step = 3.0 if quick_opening_only else 2.2
        dense_times = list(np.arange(1.5, open_end, open_step))
        if duration_sec > 600.0 and not quick_opening_only:
            c_start = max(240.0, duration_sec - 280.0)
            dense_times.extend(list(np.arange(c_start, max(c_start + 10.0, duration_sec - 100.0), 4.0)))

    # 1. Fast OpenCV visual & face triage (<0.6s) to bubble dark/stylized graphic plates to the front!
    scored_times: List[Tuple[float, float]] = []
    if len(dense_times) > 28:
        for ts in dense_times:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
            ok_t, fr_t = cap.read()
            if not ok_t or fr_t is None or is_ad_or_bumper_frame(fr_t):
                continue
            sm = cv2.resize(fr_t, (320, 180), interpolation=cv2.INTER_AREA)
            gr = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gr, 70, 180)
            c_edge = float(edges[36:144, 56:264].mean())
            b_edge = float(edges[:30, :].mean() + edges[-30:, :].mean()) * 0.5
            # Title cards have strong centered graphic contrast vs borders and fewer talking foreground faces
            face_pen = 0.0
            if yunet is not None:
                try:
                    yunet.setInputSize((320, 180))
                    _, fcs = yunet.detect(sm)
                    if fcs is not None and len(fcs) > 0:
                        max_fa = max((float(fc[2] * fc[3]) / (320.0 * 180.0)) for fc in fcs)
                        if max_fa > 0.09:
                            face_pen = 18.0
                except Exception:
                    pass
            dark_plate_bonus = 6.0 if (10.0 <= float(gr.mean()) <= 95.0 and b_edge < max(2.0, c_edge * 0.55)) else 0.0
            vscore = (c_edge - b_edge * 0.9) + dark_plate_bonus - face_pen
            scored_times.append((vscore, float(ts)))
        scored_times.sort(key=lambda x: x[0], reverse=True)
        top_visual = [t for _, t in scored_times[:(16 if quick_opening_only else 22)]]
        anchor_step = max(1, len(dense_times) // 8)
        anchors = [float(dense_times[k]) for k in range(0, len(dense_times), anchor_step)]
        sample_times = sorted({round(t, 2) for t in (top_visual + anchors)})
    else:
        sample_times = [round(float(t), 2) for t in dense_times]

    def _resize_ocr(fr: np.ndarray) -> np.ndarray:
        fh, fw = fr.shape[:2]
        if fw > 480:
            sc = 480.0 / float(fw)
            return cv2.resize(fr, (480, max(96, int(fh * sc))), interpolation=cv2.INTER_AREA)
        return fr

    def _matches_target_text(txt: str, joined_clean: str) -> float:
        """Returns confidence bonus > 0 if text/joined matches movie_name (exact, token, or fuzzy 3D OCR)."""
        t_clean = re.sub(r"[^a-z0-9]", "", (txt or "").lower())
        if not t_clean or not target_clean:
            return 0.0
        if target_clean == t_clean:
            return 1.2
        if len(target_clean) >= 4 and (target_clean in t_clean or target_clean in joined_clean):
            return 1.0
        if target_words and len(target_words) >= 2 and all(w in joined_clean for w in target_words):
            return 0.95
        if len(target_clean) >= 4 and len(t_clean) >= 4:
            sim = difflib.SequenceMatcher(None, target_clean, t_clean).ratio()
            if sim >= 0.72:
                return sim
        return 0.0

    best_hit: Optional[Dict[str, Any]] = None
    best_score = -1.0
    craft_cands: List[Dict[str, Any]] = []
    t_ocr_start = time.time()
    max_ocr_wall_sec = 18.0 if quick_opening_only else 28.0

    for idx, ts in enumerate(sample_times):
        if time.time() - t_ocr_start > max_ocr_wall_sec:
            break
        if progress_cb:
            progress_cb(min(pct_base + 14, pct_base + int((idx / max(1, len(sample_times))) * 14)), f"Scanning title screen ({idx + 1}/{len(sample_times)}) at {int(ts)}s...")
        cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
        ret, frame = cap.read()
        if not ret or frame is None or is_ad_or_bumper_frame(frame):
            continue

        ocr_frame = _resize_ocr(frame)
        oh, ow = ocr_frame.shape[:2]
        with _EASYOCR_LOCK:
            res = reader.readtext(ocr_frame, detail=1)
            det_boxes = []
            try:
                horiz, _ = reader.detect(ocr_frame)
                det_boxes = horiz[0] if (horiz and len(horiz) > 0) else []
            except Exception:
                det_boxes = []

        texts = [r[1].strip() for r in (res or []) if r[1].strip()]
        joined_raw = " ".join(texts)
        if joined_raw and is_ad_or_bumper_text(joined_raw):
            continue
        joined_clean = re.sub(r"[^a-z0-9]", "", joined_raw.lower())
        if any(bt in joined_clean for bt in pure_bumper_tokens):
            continue

        # A. Direct / Fuzzy ASCII Title Match (works even when studio 'Presents' or stylized font twists letters)
        for box, txt, conf in (res or []):
            if is_ad_or_bumper_text(txt):
                continue
            m_conf = _matches_target_text(txt, joined_clean)
            if m_conf <= 0.0:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            area_ratio = ((max(xs) - min(xs)) * (max(ys) - min(ys))) / float(max(1, ow * oh))
            cx_norm = ((min(xs) + max(xs)) / 2.0) / float(max(1, ow))
            center_bonus = 1.0 - abs(cx_norm - 0.5) * 1.2
            score = area_ratio * 10.0 + center_bonus * 0.6 + float(conf) * 0.4 + m_conf * 0.8 + (0.4 if len(texts) <= 3 else 0.0)
            if score > best_score and area_ratio >= 0.014:
                best_score = score
                best_hit = {
                    "peak": float(ts),
                    "text": txt,
                    "area_ratio": round(area_ratio, 4),
                    "score": round(score, 3),
                    "kind": "ocr_text",
                }
        # Fallback if joined_clean across 2 boxes matched target_clean (e.g. stacked 'BUSINESS' + 'MAN')
        if best_hit is None and res and _matches_target_text(joined_raw, joined_clean) >= 0.85:
            xs_all = [p[0] for r in res for p in r[0]]
            ys_all = [p[1] for r in res for p in r[0]]
            area_ratio = ((max(xs_all) - min(xs_all)) * (max(ys_all) - min(ys_all))) / float(max(1, ow * oh))
            if area_ratio >= 0.018:
                score = area_ratio * 8.0 + 0.9
                if score > best_score:
                    best_score = score
                    best_hit = {
                        "peak": float(ts),
                        "text": joined_raw[:80],
                        "area_ratio": round(area_ratio, 4),
                        "score": round(score, 3),
                        "kind": "ocr_joined",
                    }

        # B. Language-Agnostic CRAFT Centered Graphic / Non-English / 3D Video Title Candidate
        if det_boxes and 1 <= len(det_boxes) <= 6 and not any(st in joined_clean for st in studio_credit_only):
            # Reject extreme close-up talking-head shots (>12% frame area), but allow hero freeze-frame title cards!
            has_face = False
            if yunet is not None:
                try:
                    yunet.setInputSize((ow, oh))
                    _, fcs = yunet.detect(ocr_frame)
                    if fcs is not None and any((float(fc[2] * fc[3]) / float(max(1, ow * oh))) > 0.12 for fc in fcs):
                        has_face = True
                except Exception:
                    pass
            if not has_face:
                big_boxes = []
                for bx in det_boxes:
                    x0, x1, y0, y1 = float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])
                    bw_r = (x1 - x0) / float(max(1, ow))
                    bh_r = (y1 - y0) / float(max(1, oh))
                    cx_r = (x0 + x1) * 0.5 / float(max(1, ow))
                    cy_r = (y0 + y1) * 0.5 / float(max(1, oh))
                    if bw_r >= 0.16 and bh_r >= 0.045 and 0.18 <= cx_r <= 0.82 and 0.18 <= cy_r <= 0.80:
                        big_boxes.append((bw_r * bh_r, 1.0 - abs(cx_r - 0.5) - abs(cy_r - 0.5)))
                if big_boxes:
                    tot_area = sum(a for a, _ in big_boxes)
                    best_cen = max(c for _, c in big_boxes)
                    cscore = tot_area * 12.0 + best_cen * 0.8 + (0.4 if float(ts) >= 20.0 else 0.0)
                    craft_cands.append({
                        "peak": float(ts),
                        "text": joined_raw[:60] or "Graphical Title Screen",
                        "area_ratio": round(tot_area, 4),
                        "score": round(cscore, 3),
                        "kind": "craft_graphic",
                        "pil": Image.fromarray(cv2.cvtColor(ocr_frame, cv2.COLOR_BGR2RGB)),
                    })

        if best_hit is not None and best_score >= 1.9:
            break

    # If English OCR missed (e.g. Telugu/Hindi/Tamil script or 3D graphical motion logo), verify top CRAFT/graphic plates strictly via SmolVLM!
    # Never blindly accept unverified disclaimers/credit plates offline as the movie's title screen.
    if best_hit is None and craft_cands:
        craft_cands.sort(key=lambda c: c["score"], reverse=True)
        top_cands = craft_cands[:4]
        vlm_yes = classify_title_card_candidates([c["pil"] for c in top_cands], movie_name=movie_name)
        if vlm_yes:
            pick = top_cands[vlm_yes[0]]
            best_hit = {k: v for k, v in pick.items() if k != "pil"}

    if best_hit is not None:
        peak = best_hit["peak"]
        cap.set(cv2.CAP_PROP_POS_MSEC, peak * 1000.0)
        ok_pk, fr_pk = cap.read()
        pk_hist = None
        if ok_pk and fr_pk is not None:
            hsv_pk = cv2.cvtColor(cv2.resize(fr_pk, (160, 90)), cv2.COLOR_BGR2HSV)
            pk_hist = cv2.calcHist([hsv_pk], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(pk_hist, pk_hist)

        def _same_title_shot(fr_cand: np.ndarray) -> bool:
            if best_hit.get("kind") in ("ocr_text", "ocr_joined"):
                with _EASYOCR_LOCK:
                    texts_c = [r[1].strip() for r in reader.readtext(_resize_ocr(fr_cand), detail=1)]
                jc = re.sub(r"[^a-z0-9]", "", " ".join(texts_c).lower())
                if _matches_target_text(" ".join(texts_c), jc) >= 0.70:
                    return True
            if pk_hist is not None:
                hsv_c = cv2.cvtColor(cv2.resize(fr_cand, (160, 90)), cv2.COLOR_BGR2HSV)
                h_c = cv2.calcHist([hsv_c], [0, 1], None, [16, 16], [0, 180, 0, 256])
                cv2.normalize(h_c, h_c)
                if float(cv2.compareHist(pk_hist, h_c, cv2.HISTCMP_CORREL)) >= 0.76:
                    return True
            return False

        t_start = peak
        for off in np.arange(0.5, 4.5, 0.5):
            probe = max(0.0, peak - float(off))
            cap.set(cv2.CAP_PROP_POS_MSEC, probe * 1000.0)
            ret, fr = cap.read()
            if not ret or fr is None or is_ad_or_bumper_frame(fr):
                break
            if _same_title_shot(fr):
                t_start = probe
            else:
                t_start = max(0.0, probe - 0.5)
                break

        t_end = peak + 1.0
        for off in np.arange(0.5, 4.5, 0.5):
            probe = min(duration_sec - 0.5, peak + float(off))
            cap.set(cv2.CAP_PROP_POS_MSEC, probe * 1000.0)
            ret, fr = cap.read()
            if not ret or fr is None or is_ad_or_bumper_frame(fr):
                break
            if _same_title_shot(fr):
                t_end = probe + 0.5
            else:
                break

        best_hit["start"] = round(max(0.0, t_start), 2)
        best_hit["end"] = round(min(duration_sec, max(t_start + 3.0, t_end)), 2)

    cap.release()
    return best_hit


def _llm_chat_generate(llm_director: Any, system_msg: str, user_msg: str, max_tokens: int = 140) -> str:
    """Formats messages cleanly using cross-platform CineCut Lite AI (MLX on macOS / GGUF on Windows/Linux)."""
    if llm_director is None:
        return ""
    if hasattr(llm_director, "generate_chat"):
        raw = llm_director.generate_chat(system_msg, user_msg, max_tokens=max_tokens)
    elif getattr(llm_director, "ensure_loaded", None) and llm_director.ensure_loaded():
        prompt = (
            "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
            f"{system_msg}\n<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
            f"{user_msg}\n<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
        )
        raw = llm_director._generate_raw(prompt, max_tokens=max_tokens)
    else:
        return ""
    if not raw:
        return ""
    cleaned = re.sub(r"^(?:Here is[^:\n]*:|Translation:|Summary:)\s*", "", raw.strip(), flags=re.IGNORECASE).strip()
    return cleaned.strip('"').strip("'")


def _translate_or_clean_telugu_llm(llm_director: Any, english_line: str, movie_name: str) -> str:
    """Uses local LLMDirector to translate/adapt an English recap beat into crisp Telugu."""
    if llm_director is None:
        return english_line
    try:
        cleaned = _llm_chat_generate(
            llm_director,
            system_msg=f"You are a serious Telugu movie thriller narrator recapping '{movie_name}'. Translate strictly into fluent natural spoken Telugu script (తెలుగు లిపి). Return only 1 Telugu sentence and nothing else.",
            user_msg=english_line,
            max_tokens=140,
        )
        if any("\u0c00" <= ch <= "\u0c7f" for ch in cleaned):
            return (cleaned.splitlines() or [english_line])[0].strip()
    except Exception as e:
        logger.debug(f"LLM Telugu adaptation fallback: {e}")
    return english_line


_PLOT_CACHE: Dict[str, str] = {}
_PLOT_SENTENCES_CACHE: Dict[str, List[str]] = {}


def _fetch_public_plot_sentences(movie_name: str, release_year: str = "", industry: str = "") -> List[str]:
    """Extracts chronological Plot section sentences from Wikipedia (resolving title typos via opensearch/suggestion)."""
    import difflib
    clean_name = re.sub(r"\s+", " ", (movie_name or "").strip())
    if not clean_name or clean_name.lower() in ("movie", "test", "video"):
        return []
    cache_k = f"{clean_name}|{release_year}|{industry}".lower()
    if cache_k in _PLOT_SENTENCES_CACHE:
        return _PLOT_SENTENCES_CACHE[cache_k]

    candidate_titles: List[str] = []
    # 1. Wikipedia opensearch handles spelling mistakes like "Vineya Videya Rama" -> "Vinaya Vidheya Rama"
    for oq in (f"{clean_name} {release_year}".strip(), clean_name):
        if not oq:
            continue
        try:
            ou = "https://en.wikipedia.org/w/api.php?action=opensearch&limit=5&search=" + urllib.parse.quote(oq)
            with urllib.request.urlopen(urllib.request.Request(ou, headers={"User-Agent": "CineCutStudio/1.0"}), timeout=4) as r:
                odata = json.loads(r.read().decode("utf-8"))
            if isinstance(odata, list) and len(odata) >= 2 and isinstance(odata[1], list):
                for t in odata[1]:
                    if str(t) not in candidate_titles:
                        candidate_titles.append(str(t))
        except Exception:
            pass

    # 2. Regular srsearch + searchinfo.suggestion fallback
    for q in (f"{clean_name} {release_year} film", f"{clean_name} film", clean_name):
        try:
            u = "https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=5&format=json&srsearch=" + urllib.parse.quote(q)
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "CineCutStudio/1.0"}), timeout=4) as r:
                qobj = json.loads(r.read().decode("utf-8")).get("query") or {}
            hits = qobj.get("search") or []
            if not hits:
                sugg = str((qobj.get("searchinfo") or {}).get("suggestion") or "").strip()
                if sugg:
                    u_s = "https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=5&format=json&srsearch=" + urllib.parse.quote(sugg)
                    with urllib.request.urlopen(urllib.request.Request(u_s, headers={"User-Agent": "CineCutStudio/1.0"}), timeout=4) as rs:
                        hits = (json.loads(rs.read().decode("utf-8")).get("query") or {}).get("search") or []
            for h in hits:
                t = str(h.get("title") or "")
                if t and t not in candidate_titles:
                    candidate_titles.append(t)
        except Exception:
            pass

    # Rank candidate titles strictly by similarity to movie_name (and exclude soundtracks/albums/novels!)
    _non_film_tokens = ("soundtrack", "discography", "album", "video game", "novel", "franchise", "awards")
    ranked_titles: List[str] = []
    for t in candidate_titles:
        tl = t.lower()
        if any(nf in tl for nf in _non_film_tokens):
            continue
        t_base = re.sub(r"\s*\([^)]*\)\s*", "", t).strip().lower()
        sim = difflib.SequenceMatcher(None, clean_name.lower(), t_base).ratio()
        if clean_name.lower() in t_base or sim >= 0.65:
            bonus = 0.25 if ("film" in tl or (release_year and release_year in tl)) else 0.0
            ranked_titles.append((sim + bonus, t))
    ranked_titles.sort(key=lambda x: x[0], reverse=True)

    for _, title in ranked_titles[:5]:
        try:
            eu = "https://en.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&format=json&titles=" + urllib.parse.quote(title)
            with urllib.request.urlopen(urllib.request.Request(eu, headers={"User-Agent": "CineCutStudio/1.0"}), timeout=5) as er:
                pages = (json.loads(er.read().decode("utf-8")).get("query") or {}).get("pages") or {}
            for p in pages.values():
                raw_ext = str(p.get("extract") or "").strip()
                if len(raw_ext) < 160:
                    continue
                m_plot = re.search(r"==+\s*(?:Plot|Premise|Synopsis|Story)\s*==+\s*(.*?)(?:\n==+[^=]|\Z)", raw_ext, re.DOTALL | re.IGNORECASE)
                # Require a genuine Plot/Synopsis section so album/biography/cast pages are never mistaken for story beats
                if not m_plot:
                    continue
                body = m_plot.group(1)
                body = re.sub(r"\s+", " ", re.sub(r"==+[^=]+==+", " ", body)).strip()
                raw_sents = re.split(r"(?<!\b[A-Z]\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<=[.!?])\s+", body)
                sents: List[str] = []
                for rs in raw_sents:
                    rs_c = re.sub(r"\s+", " ", rs).strip()
                    if len(rs_c) > 180 and "; " in rs_c:
                        parts_sc = [p_sc.strip() for p_sc in rs_c.split("; ") if len(p_sc.strip()) >= 26]
                        sents.extend(parts_sc)
                    else:
                        sents.append(rs_c)
                clean_sents = [
                    s for s in sents
                    if 24 <= len(s) <= 220
                    and "box office" not in s.lower()
                    and "starring" not in s.lower()
                    and "directed by" not in s.lower()
                    and "music was composed" not in s.lower()
                    and "soundtrack album" not in s.lower()
                    and "released on" not in s.lower()
                ]
                if len(clean_sents) >= 4:
                    _PLOT_SENTENCES_CACHE[cache_k] = clean_sents[:60]
                    _PLOT_CACHE[cache_k] = " ".join(clean_sents[:10])[:1100]
                    return _PLOT_SENTENCES_CACHE[cache_k]
        except Exception:
            pass
    # 3. Fallback: iTunes public movie synopsis API for recent/regional releases lacking Wikipedia Plot sections
    try:
        itu = "https://itunes.apple.com/search?entity=movie&limit=5&term=" + urllib.parse.quote(clean_name)
        with urllib.request.urlopen(urllib.request.Request(itu, headers={"User-Agent": "CineCutStudio/1.0"}), timeout=4) as ir:
            res_it = (json.loads(ir.read().decode("utf-8")).get("results") or [])
        for row in res_it:
            tn = str(row.get("trackName") or "").lower()
            desc = re.sub(r"\s+", " ", str(row.get("longDescription") or "")).strip()
            if len(desc) >= 90 and (clean_name.lower() in tn or difflib.SequenceMatcher(None, clean_name.lower(), tn).ratio() >= 0.65):
                it_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", desc) if len(s.strip()) >= 22]
                if len(it_sents) >= 2:
                    _PLOT_SENTENCES_CACHE[cache_k] = it_sents[:20]
                    _PLOT_CACHE[cache_k] = desc[:1100]
                    return _PLOT_SENTENCES_CACHE[cache_k]
    except Exception:
        pass

    _PLOT_SENTENCES_CACHE[cache_k] = []
    return []


def _fetch_public_plot_context(movie_name: str, release_year: str = "", industry: str = "") -> str:
    """Fetches concise verified plot outline from Wikipedia (when online) so LLM grounds characters & arc."""
    sents = _fetch_public_plot_sentences(movie_name, release_year, industry)
    if sents:
        return " ".join(sents[:8])[:900]
    clean_name = re.sub(r"\s+", " ", (movie_name or "").strip())
    cache_k = f"{clean_name}|{release_year}|{industry}".lower()
    return _PLOT_CACHE.get(cache_k, "")


_KEEP_ENGLISH_WORDS = {
    "secret", "secretly", "emergency", "phone", "call", "basement", "room", "office", "police", "agent",
    "monster", "alien", "spaceship", "trap", "escape", "plan", "twist", "climax", "shock",
    "surprise", "evidence", "clue", "clues", "file", "files", "security", "camera", "alarm", "guard",
    "boss", "mission", "hero", "villain", "sniper", "target", "hospital", "doctor", "station",
    "message", "video", "bomb", "bombs", "gun", "knife", "blood", "killer", "murder", "team", "lab",
    "laboratory", "code", "vault", "glass", "window", "corridor", "family", "friend", "friends", "truth",
    "problem", "tension", "fight", "danger", "truck", "car", "airport", "train", "night",
    "suspect", "investigate", "investigation", "warning", "accident", "attack", "robot", "virus",
    "part", "movie", "story", "door", "chase", "follow", "help", "save",
    "mafia", "gang", "gangster", "gangsters", "minister", "mayor", "kidnap", "kidnapped", "scam", "scams",
    "company", "branch", "tax", "crime", "shootout", "arrest", "arrested", "contract", "politician",
    "leader", "bank", "loan", "records", "rob", "rescue", "witness", "deal", "dealings", "control",
    "city", "commissioner", "blackmail", "extortion", "murdered", "assassins", "assassinate", "exports", "imports",
}


def _naturalize_indic_conversational(s: str, language: str = "te", lang_mix: str = "natural_mix") -> str:
    """Polishes stiff machine translation into natural spoken conversational flow across TE/HI/TA/ML/KN."""
    if not s:
        return s
    lang_k = str(language or "te").strip().lower()[:2]
    if lang_k == "te":
        smooth_pairs = [
            ("విచ్ఛిన్నం చేస్తుంది", "పగలగొడుతుంది"),
            ("విచ్ఛిన్నం చేశాడు", "పగలగొట్టాడు"),
            ("విచ్ఛిన్నం చేశారు", "పగలగొట్టారు"),
            ("నివసిస్తున్నాడు", "ఉంటాడు"),
            ("నివసిస్తుంది", "ఉంటుంది"),
            ("నివసిస్తున్నారు", "ఉంటారు"),
            ("చేరుకుంటాడు", "వస్తాడు"),
            ("చేరుకుంటుంది", "వస్తుంది"),
            ("ప్రతిస్పందిస్తాడు", "రియాక్ట్ అవుతాడు"),
            ("దొంగిలింపబడ్డాయి", "దొంగిలించారు"),
            ("గురించి తెలుసుకుంటాడు", "గురించి తెలుసుకుంటాడు"),
            ("బట్టబయలు చేస్తాడు", "బయటపెడతాడు"),
            ("బట్టబయలు చేస్తుంది", "బయటపెడుతుంది"),
            ("విఫలమవుతాడు", "ఫెయిల్ అవుతాడు"),
            ("విజయవంతమవుతాడు", "సక్సెస్ అవుతాడు"),
            ("నియమించుకొని", "రిక్రూట్ చేసుకుని"),
            ("నియమించుకుని", "రిక్రూట్ చేసుకుని"),
            ("నియమించుకుంటాడు", "రిక్రూట్ చేసుకుంటాడు"),
            ("నియమించుకుంటుంది", "రిక్రూట్ చేసుకుంటుంది"),
            (" , ఇంకా ", ", ఇంకా "),
            ("మరియు ", ", ఇంకా "),
            ("అయితే,", "కానీ"),
            ("కాబట్టి,", "అందుకే"),
            ("వినిపించాడు", "వింటాడు"),
            ("గుర్తించాడు", "చూస్తాడు"),
            ("షాడోలు", "నీడలు"),
            ("ఉపరితలాలు", "బయటపడతాయి"),
            ("విక్రయించడానికి", "అమ్మడానికి"),
            ("విక్రయించి", "అమ్మి"),
            ("బాలికపై", "ఒక అమ్మాయిపై"),
            ("బాలిక", "అమ్మాయి"),
            ("చివరికి", "ఫైనల్ గా"),
            # Everyday modern spoken Telugu (replace bookish/olden-days words)
            ("సైద్ధాంతిక చీలిక", "ఆలోచనల గొడవ"),
            ("స్వల్పకాలికం అయింది", "ఎక్కువ రోజులు నిలబడలేదు"),
            ("స్వల్పకాలికం", "ఎక్కువ రోజులు నిలబడలేదు"),
            ("వ్యాపారవేత్త", "బిజినెస్ మ్యాన్"),
            ("శక్తివంతమైన", "పవర్‌ఫుల్"),
            ("అనంతరం", "తర్వాత"),
            ("తదనంతరం", "ఆ తర్వాత"),
            ("ద్వంద్వ లక్ష్యంతో", "రెండు ప్లాన్లతో"),
            ("విమోచించుకోవడానికి", "మంచిగా మారడానికి"),
            ("సంభవించింది", "జరిగింది"),
            ("సంప్రాప్తించింది", "వచ్చింది"),
            ("ప్రవేశిస్తాడు", "ఎంటర్ అవుతాడు"),
            ("నిర్ధారించాడు", "తేల్చేశాడు"),
            ("పరిశోధించి", "చెక్ చేసి"),
            ("వెల్లడించకూడదని", "చెప్పకూడదని"),
            ("అంగీకరించకపోవడంతో", "ఒప్పుకోకపోవడంతో"),
            ("అవమానించడంతో", "ఇన్సల్ట్ చేయడంతో"),
            ("కుమార్తె", "కూతురు"),
            ("కూతురు", "కూతురు"),
            ("ఓ ఒక అమ్మాయిపై", "ఒక అమ్మాయిపై"),
            ("మహిళపై", "ఒక అమ్మాయిపై"),
            ("నెలరోజుల క్రితం", "కొన్ని నెలల క్రితం"),
            ("కొన్ని నెలల క్రితం", "కొన్ని నెలల క్రితం"),
            ("తహతహలాడుతున్నాడు", "చాలా ఆశగా వెయిట్ చేస్తున్నాడు"),
            ("తీవ్రంగా ఎదురుచూస్తున్నాడు", "చాలా ఆశగా వెయిట్ చేస్తున్నాడు"),
            ("బృందం సభ్యులు", "టీమ్ మెంబర్స్"),
            ("పర్యవసానంగా", "దాని వల్ల"),
            ("అనారోగ్యంతో", "ఒంట్లో బాలేక"),
            ("కనుగొంటుంది", "కనిపెట్టేస్తుంది"),
            ("కనుగొంటాడు", "కనిపెడతాడు"),
            ("నిర్ణయం తీసుకున్నాడు", "డిసైడ్ చేశాడు"),
            ("ఇదిలా ఉంటే,", "ఇంతలో,"),
            ("ఇదిలా ఉంటే", "ఇంతలో"),
            ("అదే సమయంలో,", "అదే టైమ్ లో,"),
            ("సంవత్సరాల తర్వాత,", "కొన్నేళ్ళ తర్వాత,"),
            ("సైన్యాన్ని విడిచిపెట్టినందుకు, ఇంకా జీవితంలో లక్ష్యం లేనందుకు", "ఆర్మీ వదిలేసి, లైఫ్ లో ఏ గోల్ లేకుండా ఉన్నందుకు"),
            ("ఊహాత్మక కథ", "కట్టుకథ"),
            ("కేసును తిరస్కరించడంతో", "కేసుని రిజెక్ట్ చేయడంతో"),
            ("పిటిషన్ దాఖలు చేసినప్పుడు", "పిటిషన్ వేసినప్పుడు"),
            ("వివాహం చేసుకుంటాను", "పెళ్లి చేసుకుంటాను"),
            ("వివాహం చేసుకోవాలనే", "పెళ్లి చేసుకోవాలనే"),
            ("వివాహం చేసుకోవడానికి", "పెళ్లి చేసుకోవడానికి"),
            ("వివాహ సన్నాహాలు", "పెళ్లి పనులు"),
            ("వివాహం", "పెళ్లి"),
            ("విడాకులకు", "divorce కి"),
            ("విడాకులు", "divorce"),
            ("తీసుకునేంత వరకు", "తీసుకునేంత దాకా"),
            ("మరోవైపు,", "ఇంకోవైపు,"),
            ("వేగంగా విచ్ఛిన్నమవుతుంది", "తొందరగా చెడిపోతుంది"),
            ("చాలా దారుణంగా మారింది", "చాలా పెద్దదైపోయింది"),
            ("చిక్కులు తలెత్తాయి", "పెద్ద టెన్షన్ మొదలైంది"),
            ("ఆశ్చర్యపోయినప్పటికీ", "షాక్ అయినా సరే"),
            ("ఎంచుకుంటుంది", "డిసైడ్ అవుతుంది"),
            ("కొనసాగిస్తున్నప్పుడు", "కంటిన్యూ చేస్తుండగానే"),
            ("అసలు లక్ష్యం", "అసలు target"),
            ("కాపాడతాడు", "సేవ్ చేస్తాడు"),
            ("నిరాకరించాడు", "నో చెప్పేశాడు"),
            ("నిరాకరించడంతో", "ఒప్పుకోకపోవడంతో"),
            ("ప్రారంభిస్తాడు", "స్టార్ట్ చేస్తాడు"),
            ("ప్రారంభించాడు", "స్టార్ట్ చేశాడు"),
            ("ప్రారంభించింది", "స్టార్ట్ చేసింది"),
            ("ప్రయత్నిస్తాడు", "ట్రై చేస్తాడు"),
            ("ప్రయత్నించాడు", "ట్రై చేశాడు"),
            ("ప్రయత్నించింది", "ట్రై చేసింది"),
            ("ప్రయత్నించారు", "ట్రై చేశారు"),
            ("పాఠశాలలో", "స్కూల్లో"),
            ("ప్రధానంగా", "మెయిన్ గా"),
            ("నిజమైన గుర్తింపును", "అసలు identity ని"),
            ("తప్పుకుంటాడు", "తప్పుకుని సైడ్ అవుతాడు"),
            ("మద్దతు ఇస్తాడు", "సపోర్ట్ చేస్తాడు"),
            ("విఫలం చేశారు", "ఆపేశారు"),
            ("పన్నగాన్ని", "ప్లాన్ ని"),
            ("పన్నాగం చేస్తాడు", "ప్లాన్ వేస్తాడు"),
            ("జైలు పాలయ్యాడు", "జైలుకు వెళ్ళాడు"),
            ("ఆకలితో తిరిగి వస్తాడు", "మళ్ళీ ఎంట్రీ ఇస్తాడు"),
            ("జీవీఆర్", "GVR"),
            ("జివిఆర్", "GVR"),
            ("జెవిఆర్", "GVR"),
            # Additional everyday spoken Telugu (replacing Sanskritized/formal words)
            ("వేగంగా విచ్ఛిన్నమైంది", "తొందరగా బ్రేక్ అయింది"),
            ("విచ్ఛిన్నమైంది", "బ్రేక్ అయింది"),
            ("కుప్పకూలింది", "బ్రేక్ అయింది"),
            ("సైద్ధాంతిక వైరుధ్యం", "ఆలోచనల గొడవ"),
            ("సైద్ధాంతిక", "ఆలోచనల"),
            ("వైరుధ్యం", "గొడవ"),
            ("తీవ్ర ఘర్షణ", "పెద్ద గొడవ"),
            ("చెజిక్కించుకుంటాడు", "దక్కించుకుంటాడు"),
            ("చేజిక్కించుకుంటాడు", "దక్కించుకుంటాడు"),
            ("చెజిక్కించుకుంది", "దక్కించుకుంది"),
            ("చేజిక్కించుకుంది", "దక్కించుకుంది"),
            ("చేజిక్కించుకుని", "ఆ ఛాన్స్ వాడుకుని"),
            ("సన్నిహితంగా ఉండే", "క్లోజ్ గా ఉండే"),
            ("సన్నిహితంగా", "క్లోజ్ గా"),
            ("నకిలీ గుర్తింపును", "ఫేక్ ఐడెంటిటీని"),
            ("నకిలీ గుర్తింపు", "ఫేక్ ఐడెంటిటీ"),
            ("నిజస్వరూపాన్ని", "అసలు నిజాన్ని"),
            ("నిజస్వరూపం", "అసలు నిజం"),
            ("కొనసాగిస్తున్నాడు", "కంటిన్యూ చేస్తున్నాడు"),
            ("కొనసాగిస్తుంది", "కంటిన్యూ చేస్తుంది"),
            ("కొనసాగించడానికి", "కంటిన్యూ చేయడానికి"),
            ("కొనసాగించాడు", "కంటిన్యూ చేశాడు"),
            ("సైన్యాన్ని విడిచిపెట్టినందుకు", "ఆర్మీని వదిలేసినందుకు"),
            ("సైన్యాన్ని విడిచిపెడతాడు", "ఆర్మీని వదిలేస్తాడు"),
            ("సైన్యాన్ని విడిచిపెట్టి", "ఆర్మీ వదిలేసి"),
            ("భారతీయుడు సైన్యం", "ఇండియన్ ఆర్మీ"),
            ("పొరుగు గ్రామంలో", "పక్క ఊర్లో"),
            ("పొరుగు గ్రామానికి", "పక్క ఊరికి"),
            ("పొరుగు గ్రామం", "పక్క ఊరు"),
            ("వృత్తిని", "జాబ్ ని"),
            ("కట్టుకథను", "అబద్ధం"),
            ("ఏర్పాటు చేసిన మ్యాచ్ ని", "చూసిన పెళ్లి సంబంధాన్ని"),
            ("ఆకతాయి పెద్దం", "పొగరుబోతు ఆకతాయి"),
            ("కోపోద్రిక్తుడైన", "ఫుల్ కోపంతో ఉన్న"),
            ("కోపోద్రిక్తుడై", "ఫుల్ కోపంతో"),
            ("ప్రతీకారం తీర్చుకుంటాడు", "రివెంజ్ తీర్చుకుంటాడు"),
            ("ప్రతీకారం తీర్చుకుంటుంది", "రివెంజ్ తీర్చుకుంటుంది"),
            ("ప్రతీకారం తీర్చుకోవడానికి", "రివెంజ్ తీర్చుకోవడానికి"),
            ("అనుచరులు", "మనుషులు"),
            ("అనుచరుడు", "మనిషి"),
            ("రుణ పత్రాలను", "లోన్ పేపర్లను"),
            ("రుణ పత్రాలు", "లోన్ పేపర్లు"),
            ("ధ్వంసం చేశారు", "కాల్చేశారు"),
            ("ధ్వంసం చేశాడు", "నాశనం చేశాడు"),
            ("ప్రశంసించారు", "మెచ్చుకున్నారు"),
            ("ప్రశంసించాడు", "మెచ్చుకున్నాడు"),
            ("తదుపరి", "నెక్స్ట్"),
            ("చేత ఆమోదించబడ్డాడు", "సపోర్ట్ తో నిలబడ్డాడు"),
            ("ఆమోదించబడ్డాడు", "సపోర్ట్ దక్కించుకున్నాడు"),
            ("కుడిచేతి వాటం అయిన", "రైట్ హ్యాండ్ అయిన"),
            ("కుడిచేతి వాటం", "రైట్ హ్యాండ్"),
            ("మార్గదర్శిగా భావించి", "హెల్ప్ చేసేవాళ్ళు అనుకుని"),
            ("మార్గదర్శిగా", "హెల్ప్ చేసేవాళ్ళులా"),
            ("ఫలితంగా", "దాంతో"),
            ("సూసైడ్ కు పాల్పడ్డారు", "సూసైడ్ చేసుకున్నారు"),
            ("ఆత్మహత్యకు పాల్పడ్డారు", "సూసైడ్ చేసుకున్నారు"),
            ("పాల్పడ్డారు", "చేశారు"),
            ("తృటిలో చంపబడిన", "దాదాపు చనిపోయేంత పని అయిన"),
            ("చుక్కలను కనెక్ట్", "క్లూస్ ని కనెక్ట్"),
            ("చుక్కలను కలిపి", "క్లూస్ ని కలిపి"),
            ("మృతదేహాన్ని", "డెడ్ బాడీని"),
            ("మృతదేహం", "డెడ్ బాడీ"),
            ("దుర్వినియోగమైన", "టార్చర్ పెట్టిన"),
            ("లోతైన గాయం", "పాత ట్రామా"),
            ("స్వీయ సందేహాన్ని", "తనమీద తనకు ఉన్న డౌట్ ని"),
            ("గుర్తుతెలియని", "ఎవరో తెలియని"),
            ("మకాం మార్చింది", "షిఫ్ట్ అయింది"),
            ("సరిహద్దు దాటి", "బోర్డర్ దాటి"),
            ("అదృశ్యమైనప్పుడు", "కనిపించకుండా పోయినప్పుడు"),
            ("బస్సులో", "బస్సులో"),
            ("తప్పిపోయిన పిల్లవాడిని", "మిస్ అయిన ఒక బాబుని"),
            ("తప్పిపోయారని", "మిస్ అయ్యారని"),
            ("ఆ అవకాశాన్ని వాడుకుని", "ఆ ఛాన్స్ వాడుకుని"),
            ("బంధం పెంచుకున్నప్పటికీ", "దగ్గరవుతున్న టైమ్ లో"),
            ("బంధం పెంచుకుంటాడు", "దగ్గరవుతాడు"),
            ("బంధం పెంచుకుంటుంది", "దగ్గరవుతుంది"),
            ("మంచిగా మారడానికి తన ప్రయత్నాలను", "మళ్ళీ కలిసిపోవడానికి ట్రై"),
            ("కేంద్ర ప్రభుత్వం", "Central Government"),
            ("సలహాదారుగా", "advisor గా"),
            ("ప్రధాన security అధికారిగా నియమించింది", "main security officer గా పెట్టింది"),
            ("ప్రధాన సెక్యూరిటీ అధికారిగా నియమించింది", "main security officer గా పెట్టింది"),
            ("బెదిరింపు తీవ్రతను గుర్తించిన", "మేటర్ సీరియస్ అవ్వడంతో"),
            ("ఈ ముప్పును ఎదుర్కొనేందుకు", "మేటర్ సీరియస్ అవ్వడంతో"),
            ("ఇబ్బందులకు గురిచేస్తాడు", "పెద్ద తలనొప్పి క్రియేట్ చేస్తాడు"),
            ("కుటుంబ అపార్థాల మధ్య", "ఫ్యామిలీ గొడవల మధ్య"),
            ("ప్రజల ఆగ్రహానికి గురైన", "జనాలు ఫుల్ కోపంతో ఉండడంతో"),
            ("ప్రజల ఆగ్రహం కారణంగా", "జనాలు ఫుల్ కోపంతో ఉండడంతో"),
            ("నిందితుడిని", "వాడిని"),
            ("నిందితులను", "వాళ్ళని"),
            ("దారుణంగా అత్యాచారం చేసి", "ఒక అమ్మాయిని పాడు చేసి"),
            ("అత్యాచారం చేసి", "పాడు చేసి"),
            ("ఖచ్చితమైన ప్రతీకారం తీర్చుకోవడానికి", "రివెంజ్ తీర్చుకోవడానికి"),
            ("ప్రతీకారం తీర్చుకోవడానికి", "రివెంజ్ తీర్చుకోవడానికి"),
            ("పోలీసులచే చంపబడ్డాడు", "పోలీసుల చేతిలో చనిపోయాడు"),
            ("పోలీసులచే చంపబడతాడు", "పోలీసుల చేతిలో చనిపోతాడు"),
            ("భార్యాపిల్లల నుండి విడిపోయిన", "భార్య, పిల్లలకు దూరమైన"),
            ("తన కుటుంబం నుంచి విడిపోయిన", "ఫ్యామిలీకి దూరమైన"),
            ("ఆరేళ్లపాటు", "ఆరేళ్ళుగా"),
            ("చేర్పించారని", "చదువుతున్నారని"),
            ("వారందరికీ", "వాళ్ళకి"),
            ("స్పష్టమైన", "మెయిన్"),
            ("ప్రముఖ", "పెద్ద"),
            ("ఉద్దేశ్యంతో", "ప్లాన్ తో"),
            ("ఒక ఒక", "ఒక"),
            ("గతంలో", "ముందు"),
            ("బయటపెట్టేశాడు", "బయటపెట్టాడు"),
            ("నిర్ధారించి", "కన్ఫర్మ్ చేసి"),
            ("నిర్ధారించాడు", "కన్ఫర్మ్ చేశాడు"),
            # Everyday conversational Telugu grammar (no bookish/translated structure)
            ("సంపన్న కుటుంబానికి చెందిన", "చాలా రిచ్ ఫ్యామిలీ అమ్మాయి"),
            ("విపరీతంగా జీవిస్తుంది", "ఫుల్ లగ్జరీ లైఫ్ ఎంజాయ్ చేస్తుంది"),
            ("విపరీతంగా జీవిస్తాడు", "ఫుల్ లగ్జరీ లైఫ్ ఎంజాయ్ చేస్తాడు"),
            ("అనేక హోటళ్లను కలిగి ఉంది", "చాలా హోటల్స్ ఉన్న"),
            ("కలిగి ఉంది", "ఉంది"),
            ("కలిగి ఉన్నందున", "కావడంతో"),
            ("అనేక ", "చాలా "),
            ("జీవసంబంధమైన", "సొంత"),
            ("అజ్ఞాతంగా", "ఎవరికీ తెలియకుండా"),
            ("రక్తదానం చేసింది", "బ్లడ్ డోనేట్ చేసింది"),
            ("రక్తదానం చేశాడు", "బ్లడ్ డోనేట్ చేసింది"),
            ("రక్తదానం", "బ్లడ్ డోనేట్"),
            ("యాదృచ్ఛికంగా", "అనుకోకుండా"),
            ("బోధించే", "చెప్పే"),
            ("కాలక్రమేణా", "కొన్ని రోజులకి"),
            ("ప్రత్యేకించి", "ముఖ్యంగా"),
            ("విజృంభిస్తున్నందున", "ఎక్కువైపోవడంతో"),
            ("తగ్గించబడ్డాయి", "సింపుల్ గా ప్లాన్ చేశారు"),
            ("ఆమోదించారు", "ఒప్పుకున్నారు"),
            ("చెల్లించవలసి వచ్చాడు", "ఇవ్వాల్సి వచ్చింది"),
            ("చెల్లించవలసి వచ్చింది", "ఇవ్వాల్సి వచ్చింది"),
            ("చెల్లించాల్సి వచ్చింది", "ఇవ్వాల్సి వచ్చింది"),
            ("బంగారు హారంతో", "గోల్డ్ చైన్ ఇచ్చి"),
            ("బంగారు హారం", "గోల్డ్ చైన్"),
            ("జీవనశైలికి తిండికి అయ్యే ఖర్చుతో", "లగ్జరీ లైఫ్, ఫుడ్ ఖర్చులు చూసి"),
            ("అధ్వాన్నమైన పరిస్థితులను", "ఇంట్లో ఉన్న పరిస్థితుల్ని"),
            ("వ్యవహరించాలి", "మేనేజ్ చేయాల్సి వస్తుంది"),
            ("విరోధంగా ఉంటాడు", "ఫుల్ గా వ్యతిరేకిస్తాడు"),
            ("చిక్కాడు", "దొరికాడు"),
            ("జిత్తులమారి", "పిసినారితనం"),
            ("నీచమైన అలవాటు", "పిసినారితనం"),
            ("నీచమైన", "చెత్త"),
            ("అత్యంత చాలా ", "చాలా "),
            ("రిచ్ ఫ్యామిలీ అమ్మాయిది", "రిచ్ ఫ్యామిలీ అమ్మాయి"),
            ("పూర్తి విలాసవంతమైన జీవితాన్ని గడుపుతోంది", "ఫుల్ లగ్జరీ లైఫ్ ఎంజాయ్ చేస్తుంది"),
            ("విలాసవంతమైన జీవితాన్ని గడుపుతోంది", "ఫుల్ లగ్జరీ లైఫ్ ఎంజాయ్ చేస్తుంది"),
            ("విలాసవంతమైన జీవనశైలిని నడిపిస్తుంది", "ఫుల్ లగ్జరీ లైఫ్ ఎంజాయ్ చేస్తుంది"),
            ("విలాసవంతమైన", "లగ్జరీ"),
            ("బహుళ హోటళ్లతో", "చాలా హోటల్స్ ఉన్న"),
            ("సమాచారం ఇవ్వకుండా తెలివిగా", "తెలియకుండా సీక్రెట్ గా"),
            ("అదుపులోకి తీసుకుంది", "పోలీసులకు దొరికిపోయేలా చేసింది"),
            ("ఇవ్వవలసి వచ్చాడు", "ఇవ్వాల్సి వచ్చింది"),
            ("బంగారు గొలుసును", "గోల్డ్ చైన్ ని"),
            ("బంగారు గొలుసు", "గోల్డ్ చైన్"),
            ("కల్పన ", "వింత భ్రమలు "),
            ("సోంత", "సొంత"),
            ("ప్రాణాంతకమైన", "చాలా డేంజరస్"),
            ("ప్రతి ఉపాయాన్ని", "ఏ పనైనా"),
            ("చిన్న చిన్న నేరాలకు పాల్పడి", "చిన్న చిన్న క్రైమ్స్ చేసి"),
            ("నేరాలకు పాల్పడి", "క్రైమ్స్ చేసి"),
            ("నేరాలకు", "క్రైమ్స్ కి"),
            ("జైలుకు వెళ్తాడు", "జైలుకు వెళ్ళిపోతాడు"),
            ("విడుదలైన తర్వాత", "జైలు నుండి రిలీజ్ అయ్యాక"),
            ("నిజాయితీగా జీవించాలని నిర్ణయించుకుని", "హానెస్ట్ గా బతకాలని డిసైడ్ అయి"),
            ("నిజాయితీగా జీవించాలని", "హానెస్ట్ గా బతకాలని"),
            ("నిజాయితీగా", "హానెస్ట్ గా"),
            ("సన్నిహిత సోదరభావాన్ని ఏర్పరుస్తారు", "సొంత బ్రదర్స్ లాగా క్లోజ్ ఫ్రెండ్స్ అవుతారు"),
            ("సోదరభావాన్ని ఏర్పరుస్తారు", "బ్రదర్స్ లాగా ఫ్రెండ్స్ అవుతారు"),
            ("లోతైన సోదరభావాన్ని పంచుకుంటారు", "చాలా స్ట్రాంగ్ బ్రదర్‌హుడ్ తో ఉంటారు"),
            ("సోదరభావాన్ని పంచుకుంటారు", "స్ట్రాంగ్ బాండింగ్ తో ఉంటారు"),
            ("సోదర భావాన్ని పంచుకుంటారు", "స్ట్రాంగ్ బాండింగ్ తో ఉంటారు"),
            ("సోదరభావాన్ని", "బ్రదర్ హుడ్ ని"),
            ("సోదర భావాన్ని", "బ్రదర్ హుడ్ ని"),
            ("రక్తసంబంధం లేనప్పటికీ", "బ్లడ్ రిలేషన్ లేకపోయినా"),
            ("అనాథ బాలలు", "ఆర్ఫన్ కుర్రాళ్ళు"),
            ("అనాథ బాలురు", "ఆర్ఫన్ కుర్రాళ్ళు"),
            ("ప్రింటింగ్ వ్యాపారాన్ని", "ప్రింటింగ్ బిజినెస్ ని"),
            ("వ్యాపారాన్ని", "బిజినెస్ ని"),
            ("వ్యాపారం", "బిజినెస్"),
            ("సుపరిచితమైన జీవనశైలి నుండి తప్పించుకోలేక", "పాత లైఫ్ స్టైల్ వదలలేక"),
            ("సుపరిచితమైన జీవనశైలి", "అలవాటైన లైఫ్ స్టైల్"),
            ("జీవనశైలి", "లైఫ్ స్టైల్"),
            ("తక్షణమే గణనీయమైన మొత్తంలో", "చాలా అర్జెంట్ గా పెద్ద అమౌంట్ లో"),
            ("తన అధికార పరిధిలో లేని", "తన ఏరియా కాకపోయినా"),
            ("అధికార పరిధిని విస్మరించి", "తన పరిధి కాకపోయినా"),
            ("న్యాయపరిధి పరిమితులను", "తన పరిధిని"),
            ("అధికార పరిధి", "ఏరియా"),
            ("కథానాయకుడు", "హీరో"),
            ("కుమారుడికి", "కొడుక్కి"),
            ("తనదైన శైలిలో", "తన స్టైల్ లో"),
            ("సలహా ఇచ్చారు", "వార్నింగ్ ఇస్తాడు"),
            ("బదిలీ చేయబడ్డాడు", "ట్రాన్స్‌ఫర్ అయ్యాడు"),
            ("బదిలీ", "ట్రాన్స్‌ఫర్"),
            ("మరిజువానా సామ్రాజ్యాన్ని", "గంజాయి సామ్రాజ్యాన్ని"),
            ("రాజకీయ వ్యవస్థ మద్దతు ఉన్న", "ఫుల్ పొలిటికల్ సపోర్ట్ ఉన్న"),
            ("రాజకీయ స్థాపన", "పొలిటికల్ లీడర్స్"),
            ("ప్రభుత్వోద్యోగి", "గవర్నమెంట్ ఆఫీసర్"),
            ("కళాశాల విద్యార్థి", "కాలేజ్ స్టూడెంట్"),
            ("ఇంజనీరింగ్ విద్యార్థి", "ఇంజనీరింగ్ స్టూడెంట్"),
            ("విద్యార్థి", "స్టూడెంట్"),
            ("కళాశాల", "కాలేజ్"),
            ("ఆటో డ్రైవర్", "ఆటో డ్రైవర్"),
            ("సుందరమైన", "అందమైన"),
            ("ఉత్సాహవంతులైన", "యాక్టివ్ గా ఉండే"),
            ("అంచనాలకు సవాలుగా", "పెద్ద ఛాలెంజ్ గా"),
            ("సవాలుగా", "ఛాలెంజ్ గా"),
            ("గ్రామాలలో", "విలేజెస్ లో"),
            ("పల్లెటూరి నేపథ్యంలో", "విలేజ్ లో"),
            ("ప్రశాంతమైన", "పీస్ ఫుల్"),
            ("ఉల్లాసమైన", "సరదాగా సాగే"),
            ("జీవితాన్ని అనుసరిస్తుంది", "లైఫ్ ని చూపిస్తుంది"),
            ("నిజాయితీగల", "హానెస్ట్"),
            ("వ్యక్తీకరణ", "ఎక్స్ ప్రెషన్"),
            ("తటస్థంగా", "సైలెంట్ గా"),
            ("భావరహితంగా", "ఎలాంటి ఎక్స్ ప్రెషన్ లేకుండా"),
            ("గంభీరంగా", "సీరియస్ గా"),
            ("గంభీరమైన", "సీరియస్"),
            ("ప్రవర్తనతో", "యాటిట్యూడ్ తో"),
            ("పరిశీలిస్తాడు", "అబ్జర్వ్ చేస్తాడు"),
            ("గమనిస్తున్నప్పుడు", "నోటీస్ చేస్తున్నప్పుడు"),
            ("అమితంగా ప్రేమిస్తాడు", "చాలా లవ్ చేస్తాడు"),
            ("అమితంగా", "చాలా"),
            ("శక్తి మేరకు", "తన వల్ల అయినంత వరకు"),
            ("బాధ్యతాయుతంగా", "రెస్పాన్సిబుల్ గా"),
            ("నిరాశపరచదు", "హర్ట్ చెయ్యదు"),
            ("నిర్లక్ష్యపు", "కేర్ లెస్"),
            ("ఉత్సాహభరితమైన", "ఎనర్జిటిక్"),
            ("ఊహించని", "అన్ ఎక్స్పెక్టెడ్"),
            ("వైదొలిగింది", "దూరంగా వెళ్లిపోయింది"),
            ("కూలదోయగలడు", "కూల్చేయగలడు"),
            ("మున్ముందు", "ముందు ముందు"),
            ("పెద్ద ఘర్షణను ఏర్పాటు చేస్తాడు", "పెద్ద ఫైట్ కి దారి తీస్తుంది"),
            ("పెద్ద ఘర్షణకు దారితీసింది", "పెద్ద ఫైట్ కి దారి తీసింది"),
            ("ఆదేశిస్తాడు", "ఆర్డర్ వేస్తాడు"),
            ("ప్రశ్నిస్తాడు", "క్వశ్చన్ చేస్తాడు"),
            ("ప్రశ్నించింది", "క్వశ్చన్ చేసింది"),
            ("విడిచిపెట్టమని", "వదిలేయమని"),
            ("సంభాషణలో", "మాటల్లో"),
            ("ప్రదర్శిస్తాడు", "చూపిస్తాడు"),
            ("ప్రదర్శించింది", "చూపించింది"),
            ("ఉపయోగిస్తాడు", "యూజ్ చేస్తాడు"),
            ("ప్రారంభించి", "స్టార్ట్ చేసి"),
            ("నిజాయితీ గల", "హానెస్ట్"),
            ("ప్రయాణీకులను వేధిస్తున్న", "ప్యాసింజర్స్ ని టార్చర్ చేస్తున్న"),
            ("ప్రయాణీకులను", "ప్యాసింజర్స్ ని"),
            ("వేధిస్తున్న", "టార్చర్ చేస్తున్న"),
            ("బలవంతంగా తరలించాడు", "ఫోర్స్ చేసి ట్రాన్స్‌ఫర్ చేయించాడు"),
            ("తరలించారు", "ట్రాన్స్‌ఫర్ చేశారు"),
            ("తరలిస్తున్నాడు", "స్మగుల్ చేస్తున్నాడు"),
            ("సాగు చేసి", "పండించి"),
            ("జోక్యం చేసుకుంటాడు", "వెంటనే ఆపడానికి ఎంటర్ అవుతాడు"),
            ("పరిష్కరించడానికి", "సాల్వ్ చేయడానికి"),
            ("సమర్థిస్తూ", "సపోర్ట్ చేస్తూ"),
            ("అందజేస్తాడు", "సప్లై చేస్తాడు"),
            ("నైట్ రైళ్లకు", "నైట్ ట్రైన్స్ లో"),
            ("డబ్బాలను", "బాక్సుల్ని"),
            ("సంచులను", "బ్యాగ్స్ ని"),
            ("రవాణా కాన్వాయ్", "ట్రాన్స్‌పోర్ట్ కాన్వాయ్"),
            ("రవాణా", "ట్రాన్స్‌పోర్ట్"),
            ("ఏరియాకి వెలుపల", "ఏరియా కాకపోయినా"),
            ("గిరిజన ప్రాంతాన్ని", "ట్రైబల్ ఏరియాని"),
            ("పరిసర ప్రాంతాల్లోని", "చుట్టుపక్కల ఏరియాలో ఉన్న"),
            ("అక్రమంగా స్మగుల్", "సీక్రెట్ గా స్మగుల్"),
            ("తక్షణ చర్య తీసుకుంటాడు", "వెంటనే యాక్షన్ తీసుకుంటాడు"),
            ("చర్య తీసుకుంటాడు", "యాక్షన్ తీసుకుంటాడు"),
            ("పాలిస్తాడు", "రూల్ చేస్తాడు"),
            ("సామ్రాజ్యాన్ని అధికారాన్ని పొందేందుకు", "సామ్రాజ్యాన్ని పెంచుకుని, పవర్ లోకి రావడానికి"),
            ("వేదికను ఏర్పాటు చేశాడు", "పెద్ద గొడవకు దారి తీస్తుంది"),
            ("సంఘర్షణకు", "పెద్ద గొడవకు"),
            ("నైపుణ్యాలను", "స్కిల్స్ ని"),
            ("మారుమూల", "దూరంగా ఉన్న"),
            ("సమీపంలోని", "దగ్గర్లోని"),
            ("గణనీయమైన మొత్తంలో", "చాలా పెద్ద అమౌంట్ లో"),
            ("తక్షణమే", "అర్జెంట్ గా"),
            ("అవసరమని గుర్తిస్తారు", "అవసరం పడుతుంది"),
            ("క్రిమినల్ యాక్టివిటీస్ ని కొనసాగిస్తున్నారు", "పాత దందా కంటిన్యూ చేస్తున్నారు"),
            ("పేద గ్రామంలో", "ఓ ఏరియాలో"),
            ("అసహనం వ్యక్తం చేస్తారు", "ఫుల్ ఇరిటేట్ అవుతారు"),
            ("సోదరులయ్యారు", "బ్రదర్స్ లాగా క్లోజ్ ఫ్రెండ్స్ అయ్యారు"),
            ("తమ జీవితాలను కొనసాగిస్తున్నారు", "లైఫ్ సాగిస్తున్నారు"),
            ("రక్త సంబంధీకులు", "బ్లడ్ రిలేషన్"),
            ("సన్నిహిత సోదర బంధాన్ని", "స్ట్రాంగ్ బ్రదర్‌హుడ్ ని"),
            ("చిన్న నేర కార్యకలాపాలకు", "చిన్న చిన్న క్రైమ్స్ కి"),
            ("గుండె శస్త్రచికిత్స నిధులు", "హార్ట్ సర్జరీ మనీ"),
            ("శస్త్రచికిత్స నిధులు", "సర్జరీ మనీ"),
            ("శస్త్రచికిత్స", "సర్జరీ"),
            ("ప్రమాదకరమైన", "రిస్కీ"),
            ("ఆశ్చర్యకరమైన", "సర్ప్రైజింగ్"),
            ("సాహసోపేతమైన చర్య", "బోల్డ్ స్టెప్"),
            ("భూభాగంలోకి", "ఏరియాలోకి"),
            ("ధరను", "ప్రైస్ ని"),
            ("ముగుస్తుంది", "ముగుస్తాడు"),
            ("ఈ తరుణంలో", "ఇంతలో"),
            ("సమాచారం అందించారు", "లీక్ చేశారు"),
            ("అనుమానించాడు", "డౌట్ పడ్డాడు"),
            ("భయపడి", "టెన్షన్ పడి"),
            ("ఉన్నవి", "ఉన్నాయి"),
            ("యొక్క ", ""),
            ("భావజాలం విషయంలో", "ఆలోచనల విషయంలో"),
            ("భావజాలం", "థింకింగ్"),
            ("వైవాహిక జీవితం", "మ్యారేజ్ లైఫ్"),
            ("వివాహ పతనాన్ని వేగవంతం చేశారు", "మ్యారేజ్ తొందరగా బ్రేక్ అయ్యేలా చేశారు"),
            ("వివాహ పతనాన్ని వేగవంతం చేశాడు", "మ్యారేజ్ తొందరగా బ్రేక్ అయ్యేలా చేశాడు"),
            ("పతనాన్ని వేగవంతం", "బ్రేక్ అవ్వడాన్ని ఫాస్ట్"),
            ("తీవ్ర హింసాత్మకంగా", "చాలా సీరియస్ గా"),
            ("హింసాత్మకంగా", "చాలా రచ్చగా"),
            ("అహం ఘర్షణ", "ఈగో క్లాష్"),
            ("లోతైన సాక్షాత్కారానికి దారి తీస్తుంది", "పెద్ద షాక్ ఇస్తుంది"),
            ("సాక్షాత్కారానికి", "నిజం తెలియడానికి"),
            ("విమోచించుకోవడం", "మంచిగా ప్రూవ్ చేసుకోవడం"),
            ("విమోచించుకుంటాడు", "మంచిగా ప్రూవ్ చేసుకుంటాడు"),
            ("బెదిరింపు తీవ్రతను", "త్రెట్ ఎంత సీరియస్ ఉందో"),
            ("తీవ్రతను", "సీరియస్ నెస్ ని"),
            ("సలహాదారుగా", "అడ్వైజర్ గా"),
            ("సలహాదారు", "అడ్వైజర్"),
            ("నియమించారు", "అపాయింట్ చేశారు"),
            ("నియమించాడు", "అపాయింట్ చేశాడు"),
            ("అధిక-స్థాయి ఘర్షణను", "పెద్ద ఫైట్ ని"),
            ("అధిక-స్థాయి ఘర్షణ", "పెద్ద ఫైట్"),
            ("ఘర్షణను", "గొడవను"),
            ("ఘర్షణ", "గొడవ"),
            ("శత్రు నాయకునితో", "విలన్ తో"),
            ("శత్రు నాయకుడితో", "విలన్ తో"),
            ("శత్రు నాయకుడు", "విలన్"),
            ("విరోధిని", "విలన్ ని"),
            ("విరోధి", "విలన్"),
            ("పరిశోధించాడు", "ఇన్వెస్టిగేట్ చేశాడు"),
            ("పరిశోధించింది", "ఇన్వెస్టిగేట్ చేసింది"),
            ("పరిశోధించ", "ఇన్వెస్టిగేట్ చేయ"),
            ("సోదరుడు", "బ్రదర్"),
            ("సోదరుడి", "బ్రదర్"),
            ("ఆరేళ్ళుగా", "6 ఏళ్ళుగా"),
            ("ఆరేళ్లుగా", "6 ఏళ్ళుగా"),
            ("ఇండియన్ ఆర్మీ", "ఇండియన్ ఆర్మీ"),
            ("సాల్వ్ చేయడానికి", "సాల్వ్ చేయడానికి"),
            ("సాల్వ్ చెయ్యడానికి", "సాల్వ్ చేయడానికి"),
            ("డిమాండ్ చేస్తాడు", "అడుగుతాడు"),
            ("నిర్లక్ష్యం చేసి", "పట్టించుకోకుండా"),
            ("తిరస్కరించి", "రిజెక్ట్ చేసి"),
            ("అయినప్పటికీ", "అయినా సరే"),
            ("కలిగి ఉన్న", "ఉన్న"),
            ("చెందిన ", "నుండి వచ్చిన "),
            ("కొనసాగిస్తాడు", "కంటిన్యూ చేస్తాడు"),
            ("కొనసాగిస్తుంది", "కంటిన్యూ చేస్తుంది"),
            ("అంకితమైన", "నిజాయితీగా ఉన్న"),
            ("లోతైన", "పెద్ద"),
            ("నియంత్రణ స్వభావం", "కంట్రోల్ చేసే అలవాటు"),
            ("విచ్ఛిన్నమవుతుంది", "బ్రేక్ అవుతుంది"),
            ("విచ్ఛిన్నం", "బ్రేక్"),
            ("వేడెక్కిన వాదన", "పెద్ద గొడవ"),
            ("భౌతిక వాగ్వాదానికి", "పెద్ద ఫైట్ కి"),
            ("వాగ్వాదానికి", "గొడవకు"),
            ("హృదయవిదారకంగా", "చాలా బాధగా"),
            ("చర్య గురించి", "నెక్స్ట్ స్టెప్ గురించి"),
            ("నెక్స్ట్ చర్య", "నెక్స్ట్ స్టెప్"),
            ("భరించలేనిది", "తట్టుకోలేనిది"),
            ("తనిఖీ చేసి", "చెక్ చేసి"),
            ("కనిపెడతాడు", "కనిపెట్టేస్తాడు"),
            ("కుటుంబ తగాదాల", "ఫ్యామిలీ గొడవల"),
            ("కుటుంబాన్ని", "ఫ్యామిలీని"),
            ("కుటుంబంపై", "ఫ్యామిలీపై"),
            ("కుటుంబం", "ఫ్యామిలీ"),
            ("కుటుంబ", "ఫ్యామిలీ"),
            ("అవకాశం", "ఛాన్స్"),
            ("విడిపోవడం", "దూరమవ్వడం"),
            ("ఆలోచనా భేదాల", "ఆలోచనలు కలవక"),
            ("అహంకారం", "ఈగో"),
            ("విభేదాల", "గొడవల"),
            ("హత్య దాడిని", "మర్డర్ అటాక్ ని"),
            ("దాడిని", "అటాక్ ని"),
            ("దాడి", "అటాక్"),
            ("మహిళ ఫ్యామిలీపై", "ఆ అమ్మాయి ఫ్యామిలీపై"),
            ("మహిళ", "ఆ అమ్మాయి"),
            ("ఒక అమ్మాయిపై పాడు చేసి", "ఒక అమ్మాయిని పాడు చేసి"),
            ("అమ్మాయిపై పాడు చేసి", "అమ్మాయిని పాడు చేసి"),
            ("అమ్మాయిపై ఒక అమ్మాయిని పాడు చేసి", "అమ్మాయిని పాడు చేసి"),
            ("క్రితం ఓ ఒక", "క్రితం ఒక"),
            ("ధైర్యమైన", "బోల్డ్"),
            ("నిర్ణయం", "డిసిషన్"),
            ("నమ్మకం", "ట్రస్ట్"),
            ("సంభాషణ", "మాటలు"),
            ("భావోద్వేగ", "ఎమోషనల్"),
            ("విజయం", "సక్సెస్"),
            ("వేధింపుల", "టార్చర్"),
            ("ప్రేమకథ", "లవ్ స్టోరీ"),
            ("ముక్కలు చేస్తానని", "బ్రేక్ చేస్తానని"),
            ("కోల్పోయి", "పోగొట్టుకుని"),
            ("తొందరగ", "తొందరగా"),
            (", ఇంకా ", ", "),
            ("సంగొడవ", "గొడవ"),
            ("సంఘర్షణను", "గొడవను"),
            ("సంఘర్షణ", "గొడవ"),
            ("విధ్వంసక", "పెద్ద"),
            ("అసమ్మతి", "గొడవ"),
            ("విభజన", "గొడవ"),
            ("కూలిపోతుంది", "బ్రేక్ అవుతుంది"),
            ("కుప్పకూలిన", "బ్రేక్ అయిన"),
            ("కుప్పకూలి", "బ్రేక్ అయి"),
            ("అకస్మాత్తుగా", "సడెన్ గా"),
            ("వైరుధ్యాలు", "డిఫరెన్సెస్"),
            ("వ్యక్తిగత", "పర్సనల్"),
            ("వృత్తిపరమైన", "కెరీర్"),
            ("హైలైట్ చేస్తుంది", "చూపిస్తుంది"),
            ("సంక్లిష్టమైన", "టఫ్"),
            ("నావిగేట్", "హ్యాండిల్"),
            ("కర్తవ్యం", "డ్యూటీ"),
            ("పథకం రచించాడు", "ప్లాన్ వేశాడు"),
            ("బలీయమైన", "పవర్ఫుల్"),
            ("స్వల్పకాలిక", "కొద్దిరోజుల"),
            ("స్వల్పకాల", "కొద్దిరోజుల"),
            ("తనిఖీ", "చెక్"),
            ("ప్రశ్నించాడు", "అడిగాడు"),
            ("ఎదుర్కొంటాడు", "ఫేస్ చేస్తాడు"),
            ("ఓ ఒక", "ఒక"),
            ("కు నుండి", "నుండి"),
            ("నమ్మకాన్ని గెలుచుకోవడానికి", "ట్రస్ట్ గెలవడానికి"),
            ("మన్ననలను", "ఫర్గివ్ నెస్ ని"),
            ("విషాదంలో", "బాధలో"),
            ("విడాకుల", "divorce"),
            ("ప్రవేశించాడు", "ఎంటర్ అయ్యాడు"),
            ("లక్ష్యంగా చేసుకుని", "టార్గెట్ చేసి"),
            ("ముప్పును", "థ్రెట్ ని"),
            ("మాజీ", "ఎక్స్"),
            ("ప్రధాన security అధికారిగా", "మెయిన్ security ఆఫీసర్ గా"),
            ("ఒక అమ్మాయిపై పాడు చేసి", "ఒక అమ్మాయిని పాడు చేసి"),
            ("బాలికపై పాడు చేసి", "ఒక అమ్మాయిని పాడు చేసి"),
            ("మౌనంగా శిక్షణ ఇస్తున్నాడు", "సైలెంట్ గా ట్రైనింగ్ ఇస్తున్నాడు"),
            ("కాన్వాయ్ నుండి", "convoy నుండి"),
            ("అవకాశాన్ని ఉపయోగించి", "ఛాన్స్ వాడుకుని"),
            ("ఉపయోగించుకుంటాడు", "యూజ్ చేసుకుంటాడు"),
            ("అనుకుంటున్నారు", "అనుకుంటారు"),
            ("యూజ్ చేసు", "use చేసు"),
            ("ఫైనల్ గా", "final ga"),
            ("డిమాండ్", "demand"),
            ("సైలెంట్ గా", "silent ga"),
            ("హత్యాచారాన్ని", "మర్డర్ అటాక్ ని"),
            ("హత్యాచారం", "మర్డర్ అటాక్"),
            ("హత్యాచార", "మర్డర్ అటాక్"),
            ("నియమితులయ్యారు", "అపాయింట్ అయ్యారు"),
            ("నియమితులయ్యాడు", "అపాయింట్ అయ్యాడు"),
            ("ప్రధాన security అధికారిగా", "మెయిన్ security ఆఫీసర్ గా"),
            ("ప్రధాన సెక్యూరిటీ అధికారిగా", "మెయిన్ security ఆఫీసర్ గా"),
            ("ప్రధాన ", "మెయిన్ "),
            ("అధికారిగా", "ఆఫీసర్ గా"),
            ("అధికారి", "ఆఫీసర్"),
            ("నిశ్చయించుకున్నాడు", "డిసైడ్ అయ్యాడు"),
            ("నిందించాడు", "బ్లేమ్ చేశాడు"),
            ("కర్ణాటకకు నుండి", "కర్ణాటక నుండి"),
            ("కు నుండి", "నుండి"),
            ("సంప్రదించినట్లు తెలిపారు", "వెళ్లి అడిగాడు"),
            ("సంప్రదించాడు", "వెళ్లి అడిగాడు"),
            ("గత స్నేహాన్ని", "పాత ఫ్రెండ్ షిప్ ని"),
            ("మళ్ళీ కనుగొన్న", "మళ్ళీ గుర్తు చేసుకుని"),
            ("శాంతిని పొందుతారు", "మళ్ళీ క్లోజ్ అవుతారు"),
            ("తీవ్ర నష్టం, వాంఛతో", "చాలా బాధతో"),
            ("అవిశ్రాంతంగా కృషి", "చాలా హార్డ్ వర్క్"),
            ("అమాయకులను", "అందరినీ"),
            ("వాంఛతో", "ఆశగా"),
            ("ఒక అమ్మాయిని పాడు చేసి", "ఒక అమ్మాయిని పాడు చేసి"),
        ]
        for old_w, new_w in sorted(smooth_pairs, key=lambda kv: -len(kv[0])):
            s = s.replace(old_w, new_w)
        s = re.sub(r"\s+,", ",", s)
        if lang_mix in ("natural_mix", "tinglish"):
            loan_pairs = [
                ("నేషనల్ సెక్యూరిటీ గార్డ్", "National Security Guard"),
                ("సెక్యూరిటీ గార్డ్", "Security Guard"),
                ("ఫిజికల్ ట్రైనింగ్", "Physical Training"),
                ("బోర్డింగ్ స్కూల్ లో", "boarding school లో"),
                ("బోర్డింగ్ స్కూల్లో", "boarding school లో"),
                ("బోర్డింగ్ స్కూల్", "boarding school"),
                ("పోలీస్ ఇన్స్పెక్టర్", "Police Inspector"),
                ("పోలీస్ ఇన్‌స్పెక్టర్", "Police Inspector"),
                ("ఇన్స్పెక్టర్", "Inspector"),
                ("ఇన్‌స్పెక్టర్", "Inspector"),
                ("ముఖ్యమంత్రి", "CM"),
                ("ముఖ్య మంత్రి", "CM"),
                ("న్యాయవాది", "lawyer"),
                ("పవర్‌ఫుల్", "powerful"),
                ("పవర్ ఫుల్", "powerful"),
                ("బిజినెస్ మ్యాన్", "businessman"),
                ("ప్రభావవంతమైన", "పెద్ద"),
                ("ఈగో క్లాష్", "ego clash"),
                ("ఈగో", "ego"),
                ("థింకింగ్", "thinking"),
                ("అడ్వైజర్", "advisor"),
                ("అపాయింట్", "appoint"),
                ("ఇన్వెస్టిగేట్", "investigate"),
                ("సీరియస్ నెస్", "seriousness"),
                ("సీరియస్", "serious"),
                ("ఫాస్ట్", "fast"),
                ("విలన్ ని", "villain ని"),
                ("విలన్ తో", "villain తో"),
                ("విలన్", "villain"),
                ("త్రెట్", "threat"),
                ("హీరో", "hero"),
                ("బ్రదర్", "brother"),
                ("మ్యారేజ్", "marriage"),
                ("డివోర్స్", "divorce"),
                ("ఐడెంటిటీని", "identity ని"),
                ("ఐడెంటిటీ", "identity"),
                ("టీమ్ మెంబర్స్", "team members"),
                ("పీటీ", "PT"),
                ("ఆఫీసర్", "officer"),
                ("అడ్వైజర్", "advisor"),
                ("మెంటర్", "mentor"),
                ("మెంటార్", "mentor"),
                ("ఎన్‌కౌంటర్", "encounter"),
                ("బెయిల్ పై", "bail పైన"),
                ("బెయిల్", "bail"),
                ("బంగ్లాలో", "bungalow లో"),
                ("బంగ్లా", "bungalow"),
                ("పిటిషన్", "petition"),
                ("ఫైట్ లలో", "fights లో"),
                ("కర్ణాటకకు", "Karnataka కు"),
                ("కర్ణాటక", "Karnataka"),
                ("ముంబైలో", "Mumbai లో"),
                ("ముంబై", "Mumbai"),
                ("టాలీవుడ్", "Tollywood"),
                ("ఇండియన్ ఆర్మీ", "Indian Army"),
                ("సెక్యూరిటీని", "security ని"),
                ("భీమా ఏజెంట్", "insurance agent"),
                ("బీమా ఏజెంట్", "insurance agent"),
                ("నకిలీ అంబులెన్స్", "fake ambulance"),
                ("నిర్లక్ష్యపు డ్రైవింగ్", "careless driving"),
                ("లాక్ డౌన్", "lockdown"),
                ("బ్లడ్ గ్రూప్", "blood group"),
                ("నైట్ క్లాస్", "night class"),
                ("గోల్డ్ చైన్", "gold chain"),
                ("స్మగ్లింగ్", "smuggling"),
                ("డ్రైవింగ్", "driving"),
                ("అంబులెన్స్", "ambulance"),
                ("ఆంబులెన్స్", "ambulance"),
                ("యాక్సిడెంట్", "accident"),
                ("సెక్యూరిటీ", "security"),
                ("ప్రమాదం", "danger"),
                ("హత్యాయత్నాన్ని", "murder attempt ని"),
                ("హత్యాయత్నం", "murder attempt"),
                ("షాక్ కు", "shock కు"),
                ("షాక్", "shock"),
                ("ట్విస్ట్ని", "twist ని"),
                ("ట్విస్ట్", "twist"),
                ("ఫ్లాష్ బ్యాక్", "flashback"),
                ("సీన్", "scene"),
                ("సరైన సమాధానం", "సరైన ఆన్సర్"),
                ("ధనవంతులైన", "rich"),
                ("దయగల", "kind"),
                ("క్రూరమైన వ్యక్తి", "ruthless person"),
                ("క్రూరమైన", "ruthless"),
                ("స్థానికులూ", "local people"),
                ("స్థానికులను", "local people ని"),
                ("స్థానికులకు", "local people కి"),
                ("స్థానికుల", "local people"),
                ("స్థానికుడు", "local person"),
                ("స్థానికులు", "local people"),
                ("స్థానిక", "local"),
                ("నేర కార్యకలాపాలను", "criminal activities ని"),
                ("నేర కార్యకలాపాలు", "criminal activities"),
                ("నేరస్థులను", "gangsters ని"),
                ("నేరస్తులను", "gangsters ని"),
                ("నేరస్థులు", "gangsters"),
                ("నేరస్తులు", "gangsters"),
                ("నేరాన్ని", "crime ని"),
                ("నేరం", "crime"),
                ("టైమ్ లో", "time లో"),
                ("టైంలో", "time లో"),
                ("బ్రేక్", "break"),
                ("పోలీస్", "police"),
                ("కేసుని", "case ని"),
                ("కేసు", "case"),
                ("రిజెక్ట్", "reject"),
                ("ఇన్సల్ట్", "insult"),
                ("షూటౌట్", "shootout"),
                ("మేజర్", "Major"),
                ("గ్యాంగ్ స్టర్", "gangster"),
                ("సిటీ", "city"),
                ("ఫేక్", "fake"),
                ("బ్యాంక్", "bank"),
                ("హీరోగా", "hero గా"),
                ("సూసైడ్ కు", "suicide కి"),
                ("సూసైడ్", "suicide"),
                ("స్కూల్లో", "school లో"),
                ("స్కూల్ లో", "school లో"),
                ("స్కూల్", "school"),
                ("రైల్వే స్టేషన్", "railway station"),
                ("రైల్వే", "Railway"),
                ("స్టేషన్", "station"),
                ("సస్పెండ్", "suspend"),
                ("ట్రాన్స్‌ఫర్", "transfer"),
                ("ట్రాన్స్ ఫర్", "transfer"),
                ("ఎస్ ఐ", "SI"),
                ("బ్రిడ్జి", "bridge"),
                ("సైరన్లు", "sirens"),
                ("రెడ్ హ్యాండెడ్", "red-handed"),
                ("క్యాష్ బ్యాగ్", "cash bag"),
                ("షాప్", "shop"),
                ("ప్రెస్", "press"),
                ("హైవే", "highway"),
                ("గోదాం", "warehouse"),
                ("లొకేషన్", "location"),
                ("సర్కిల్", "circle"),
                ("బ్రదర్‌హుడ్", "brotherhood"),
                ("బ్రదర్ హుడ్", "brotherhood"),
                ("బ్రదర్స్", "brothers"),
                ("ఫ్రెండ్స్", "friends"),
                ("బాండింగ్", "bonding"),
                ("క్రైమ్స్", "crimes"),
                ("రిలీజ్", "release"),
                ("హానెస్ట్", "honest"),
                ("బిజినెస్", "business"),
                ("లైఫ్ స్టైల్", "lifestyle"),
                ("అర్జెంట్", "urgent"),
                ("అమౌంట్", "amount"),
                ("ఆర్ఫన్", "orphan"),
                ("ఫ్యామిలీకి", "family కి"),
                ("ఫ్యామిలీ", "family"),
                ("క్లోజ్ గా", "close గా"),
                ("లోన్ పేపర్లను", "loan papers ని"),
                ("లోన్ పేపర్లు", "loan papers"),
                ("బ్యాంక్ ఆఫ్", "Bank of"),
                ("కీర్తిస్తారు", "పొగుడుతారు"),
                ("వధువును", "అమ్మాయిని"),
                ("రైట్ హ్యాండ్", "right hand"),
                ("సపోర్ట్", "support"),
                ("నెక్స్ట్", "next"),
                ("గైడ్", "guide"),
                ("ఫుల్", "full"),
                ("రివెంజ్", "revenge"),
                ("వెల్లడించాడు", "reveal chesadu"),
                ("వెల్లడించింది", "reveal chesindi"),
                ("వెల్లడిస్తాడు", "reveal chestadu"),
                ("వెల్లడిస్తుంది", "reveal chestundi"),
                ("బయటపెడతాడు", "expose chestadu"),
                ("బయటపెడుతుంది", "expose chestundi"),
                ("బయటపెట్టాడు", "expose chesadu"),
                ("తిరస్కరించబడింది", "reject అయింది"),
                ("అంగీకరించాడు", "ఒప్పుకున్నాడు"),
                ("అంగీకరిస్తాడు", "ఒప్పుకుంటాడు"),
                ("నిర్ణయించుకున్నాడు", "decide చేశాడు"),
                ("నిర్ణయించుకుంటాడు", "decide చేసుకుంటాడు"),
                ("అభ్యర్థించారు", "request చేశారు"),
                ("అభ్యర్థించాడు", "request చేశాడు"),
                ("అభ్యర్థిని", "candidate ని"),
                ("అభ్యర్థులను", "candidates ని"),
                ("అభ్యర్థులు", "candidates"),
                ("అభ్యర్థి", "candidate"),
                ("రహస్యాన్ని", "secret ని"),
                ("రహస్యమైన", "secret"),
                ("రహస్యంగా", "secret ga"),
                ("రహస్యం", "secret"),
                ("రహస్య", "secret"),
                ("అంగీకరించాడు", "ఒప్పుకున్నాడు"),
                ("అంగీకరిస్తాడు", "ఒప్పుకుంటాడు"),
                ("నిర్ణయించుకున్నాడు", "decide చేశాడు"),
                ("నిర్ణయించుకుంటాడు", "decide చేసుకుంటాడు"),
                ("తల్లిదండ్రులను", "parents ని"),
                ("తల్లిదండ్రులతో", "parents తో"),
                ("తల్లిదండ్రులు", "parents"),
                ("అత్యావసర", "emergency"),
                ("అత్యవసర", "emergency"),
                ("ప్రయోగశాల", "lab"),
                ("ఆసుపత్రిలో", "hospital లో"),
                ("ఆసుపత్రి", "hospital"),
                ("భద్రతకు", "security కి"),
                ("భద్రతా", "security"),
                ("ప్రణాళిక", "plan"),
                ("సందేశం", "message"),
                ("ఆధారం", "clue"),
                ("ఆధారాలు", "clues"),
                ("నిజాన్ని", "truth ని"),
                ("సమస్య", "problem"),
                ("ప్రమాదం", "danger"),
                ("పోలీసుల", "police"),
                ("పోలీసులు", "police"),
                ("పోలీసు", "police"),
                ("నగరంలో", "city లో"),
                ("నగరాన్ని", "city ని"),
                ("నగరం", "city"),
                ("కంపెనీని", "company ని"),
                ("కంపెనీ", "company"),
                ("మంత్రి", "minister"),
                ("మేయర్‌గా", "Mayor ga"),
                ("మేయర్", "mayor"),
                ("ఎన్నికల ప్రచారం", "election campaign"),
                ("ఎన్నికలలో", "elections లో"),
                ("ఎన్నికల", "election"),
                ("ప్రచారం", "campaign"),
                ("నియోజకవర్గానికి", "constituency కి"),
                ("నియోజకవర్గ", "constituency"),
                ("రాజకీయ", "political"),
                ("కిడ్నాప్", "kidnap"),
                ("అరెస్టు", "arrest"),
                ("అరెస్ట్", "arrest"),
                ("కుంభకోణం", "scam"),
                ("కుంభకోణాలను", "scams ని"),
                ("సాక్షిని", "witness ని"),
                ("సాక్షి", "witness"),
                ("దోపిడీ", "extortion"),
                ("హంతకులను", "assassins ని"),
                ("హంతకులు", "assassins"),
                ("మాన్షన్ లో", "mansion లో"),
                ("మాన్షన్", "mansion"),
                ("మెయిన్", "main"),
                ("థ్రెట్", "threat"),
                ("ట్రస్ట్", "trust"),
                ("ఫర్గివ్ నెస్", "forgiveness"),
                ("ఛాన్స్", "chance"),
                ("డిసైడ్", "decide"),
                ("బ్లేమ్", "blame"),
                ("యూజ్", "use"),
                ("ఫ్రెండ్ షిప్", "friendship"),
                ("కర్ణాటక కు నుండి", "Karnataka నుండి"),
                ("Karnataka కు నుండి", "Karnataka నుండి"),
                ("ఎక్స్ ", "ex "),
                ("హత్యాప్రయత్నం", "murder attempt"),
                ("హత్యాయత్నాన్ని", "murder attempt ని"),
                ("హత్యాయత్నం", "murder attempt"),
                ("ఎన్‌కౌంటర్ హత్యలో", "encounter లో"),
                ("హత్య", "murder"),
                ("ప్రతిపాదన", "proposal"),
                ("సహాయకులను", "henchmen ని"),
                ("సహాయకులు", "henchmen"),
                ("సహాయకుడు", "right-hand"),
                ("సహాయాన్ని", "help ని"),
                ("సహాయం", "help"),
                ("సహాయపడతాడు", "help chestadu"),
                ("ప్రశ్నిస్తుంది", "question chestundi"),
                ("మాఫియా", "mafia"),
                ("బ్యాంక్ ఆఫ్ మహారాష్ట్ర", "Bank of Maharashtra"),
                ("బ్యాంకు", "bank"),
                ("బ్యాంక్", "bank"),
                ("గ్యాంగ్‌స్టార్లు", "gangsters"),
                ("గ్యాంగ్‌స్టార్లను", "gangsters ని"),
                ("గ్యాంగ్‌స్టార్", "gangster"),
                ("గ్యాంగ్‌స్టర్లను", "gangsters ని"),
                ("గ్యాంగ్‌స్టర్లు", "gangsters"),
                ("రికార్డులను", "records ని"),
                ("రికార్డులు", "records"),
                ("డాక్యుమెంట్ల", "documents"),
                ("డాక్యుమెంట్లు", "documents"),
                ("కాపీలను", "copies ని"),
                ("ఒరిజినల్", "original"),
                ("ప్లాన్", "plan"),
                ("ట్రాప్", "trap"),
                ("ప్రపోజల్", "proposal"),
                ("బాంబులను", "bombs ని"),
                ("బాంబులు", "bombs"),
                ("బాంబు", "bomb"),
                ("ఆఫీసులను", "offices ని"),
                ("ఆఫీసులు", "offices"),
                ("ఆఫీసు", "office"),
                ("బ్రాంచ్‌", "branch"),
                ("బ్రాంచ్", "branch"),
                ("క్రైమ్", "crime"),
                ("ఫేక్", "fake"),
                ("లాయర్", "lawyer"),
                ("రైతులను", "farmers ని"),
                ("రైతులకు", "farmers కి"),
                ("రైతుల", "farmers"),
                ("రైతులు", "farmers"),
                ("పైపులైన్లు", "pipelines"),
                ("పైపులైన్ల", "pipelines"),
                ("బ్లాక్‌మెయిల్", "blackmail"),
                ("మీడియా", "media"),
                ("కోర్టులో", "court లో"),
                ("కోర్టు", "court"),
                ("గుడిలో", "temple లో"),
                ("ఆత్మహత్య", "suicide"),
                ("ఆపరేషన్", "operation"),
                ("షూటౌట్", "shootout"),
                ("స్టాఫ్", "staff"),
                ("చట్టబద్ధం", "legalize"),
                ("ప్రత్యర్థులు", "rivals"),
                ("ప్రత్యర్థి", "rival"),
                ("వ్యూహాన్ని", "strategy ని"),
                ("రియాక్ట్", "react"),
                ("ఆఫీసుల", "offices"),
                ("గాయపడి", "injury తో"),
            ]
            for old_t, new_e in sorted(loan_pairs, key=lambda kv: -len(kv[0])):
                s = s.replace(old_t, new_e)
        s = re.sub(r"(^|\s)([^\s,.!?]{2,})\s+\2(?=\s|[,.!?]|$)", r"\1\2", s)
    elif lang_k == "hi":
        for old_t, new_e in (
            ("तत्पश्चात", "उसके बाद"), ("परिणामस्वरूप", "इस वजह से"), ("अंततः", "आखिरकार"),
            ("प्रारंभ करता है", "शुरू करता है"), ("प्रारंभ किया", "शुरू किया"),
            ("प्रयास करता है", "कोशिश करता है"), ("प्रयास किया", "कोशिश की"),
            ("संदेह", "शक"), ("षड्यंत्र", "साजिश"), ("विश्वासघात", "धोखा"),
            ("स्वीकार करता है", "मान लेता है"), ("अस्वीकार", "मना"),
            ("निर्दयी", "खतरनाक"), ("अत्यधिक", "काफी ज्यादा"), ("सहायता", "मदद"),
            ("मृत्यु", "मौत"), ("हत्या", "मर्डर"), ("प्रतिक्रिया", "रिऐक्ट"),
        ):
            s = s.replace(old_t, new_e)
        if lang_mix in ("natural_mix", "tinglish"):
            for old_t, new_e in (("आपातकालीन", "emergency"), ("गुप्त", "secret"), ("अस्पताल", "hospital"), ("प्रयोगशाला", "lab"), ("खतरा", "danger"), ("पुलिस", "police"), ("शहर", "city"), ("योजना", "plan"), ("अचानक", "suddenly"), ("दोस्त", "friend")):
                s = s.replace(old_t, new_e)
    elif lang_k == "ta":
        for old_t, new_e in (("இதனால்", "அதனால"), ("பின்னர்", "அப்புறம்"), ("தொடங்குகிறார்", "ஆரம்பிக்கிறான்"), ("முயற்சிக்கிறார்", "ட்ரை பண்றான்"), ("அதிர்ச்சியடைகிறார்", "ஷாக் ஆகுறான்"), ("மிகவும்", "ரொம்ப"), ("தவிர்க்க முடியாத", "பெரிய")):
            s = s.replace(old_t, new_e)
        if lang_mix in ("natural_mix", "tinglish"):
            for old_t, new_e in (("அவசர", "urgent"), ("ரகசிய", "secret"), ("மருத்துவமனை", "hospital"), ("திட்டம்", "plan"), ("சந்தேகம்", "doubt"), ("நெருக்கடி", "tension"), ("காவல்துறை", "police")):
                s = s.replace(old_t, new_e)
    elif lang_k == "ml":
        for old_t, new_e in (("അതിനുശേഷം", "പിന്നെ"), ("തൽഫലമായി", "അതുകൊണ്ട്"), ("ആരംഭിക്കുന്നു", "സ്റ്റാർട്ട് ചെയ്യുന്നു"), ("ശ്രമിക്കുന്നു", "ട്രൈ ചെയ്യുന്നു"), ("അപ്രതീക്ഷിതമായി", "പെട്ടെന്ന്")):
            s = s.replace(old_t, new_e)
        if lang_mix in ("natural_mix", "tinglish"):
            for old_t, new_e in (("അടിയന്തര", "urgent"), ("രഹസ്യ", "secret"), ("ആശുപത്രി", "hospital"), ("പദ്ധതി", "plan"), ("സംശയം", "doubt"), ("പോലീസ്", "police")):
                s = s.replace(old_t, new_e)
    elif lang_k == "kn":
        for old_t, new_e in (("ತದನಂತರ", "ಆಮೇಲೆ"), ("ಪರಿಣಾಮವಾಗಿ", "ಅದಕ್ಕೆ"), ("ಪ್ರಾರಂಭಿಸುತ್ತಾನೆ", "ಸ್ಟಾರ್ಟ್ ಮಾಡ್ತಾನೆ"), ("ಪ್ರಯತ್ನಿಸುತ್ತಾನೆ", "ಟ್ರೈ ಮಾಡ್ತಾನೆ"), ("ಅನಿರೀಕ್ಷಿತವಾಗಿ", "ಸಡನ್ ಆಗಿ")):
            s = s.replace(old_t, new_e)
        if lang_mix in ("natural_mix", "tinglish"):
            for old_t, new_e in (("ತುರ್ತು", "urgent"), ("ರಹಸ್ಯ", "secret"), ("ಆಸ್ಪತ್ರೆ", "hospital"), ("ಯೋಜನೆ", "plan"), ("ಸಂಶಯ", "doubt"), ("ಪೊಲೀಸ್", "police")):
                s = s.replace(old_t, new_e)
    if lang_mix in ("natural_mix", "tinglish"):
        s = re.sub(r"([\u0900-\u0d7f])([A-Za-z])", r"\1 \2", s)
        s = re.sub(r"([A-Za-z])([\u0900-\u0d7f])", r"\1 \2", s)
    return re.sub(r"\s+", " ", s).strip()


_INDIC_BLOCKS = (
    # Telugu (0x0C00), Devanagari (0x0900), Kannada (0x0C80), Malayalam (0x0D00), Tamil (0x0B80)
    (0x0C00, 0x0C7F),
    (0x0900, 0x097F),
    (0x0C80, 0x0CFF),
    (0x0D00, 0x0D7F),
    (0x0B80, 0x0BFF),
)

_TE_VOWELS = {
    0x05: "a", 0x06: "aa", 0x07: "i", 0x08: "ee", 0x09: "u", 0x0A: "oo",
    0x0B: "ru", 0x0E: "e", 0x0F: "e", 0x10: "ai", 0x12: "o", 0x13: "o", 0x14: "au",
}
_TE_CONSONANTS = {
    0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "ng",
    0x1A: "ch", 0x1B: "ch", 0x1C: "j", 0x1D: "jh", 0x1E: "ny",
    0x1F: "t", 0x20: "th", 0x21: "d", 0x22: "dh", 0x23: "n",
    0x24: "t", 0x25: "th", 0x26: "d", 0x27: "dh", 0x28: "n", 0x29: "n",
    0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m",
    0x2F: "y", 0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "l",
    0x35: "v", 0x36: "sh", 0x37: "sh", 0x38: "s", 0x39: "h",
}
_TE_MATRAS = {
    0x3E: "aa", 0x3F: "i", 0x40: "ee", 0x41: "u", 0x42: "oo", 0x43: "ru",
    0x46: "e", 0x47: "e", 0x48: "ai", 0x4A: "o", 0x4B: "o", 0x4C: "au",
    0x02: "m", 0x03: "ha", 0x01: "n",
}


def _transliterate_indic_to_roman(text: str, language: str = "te") -> str:
    """
    Deterministic Unicode Indic-syllable to natural spoken Romanized Tinglish/Hinglish converter
    (preserves all existing English words untouched while making spoken scripts readable to record).
    """
    s = str(text or "").strip()
    if not s:
        return ""
    if all(ord(c) < 256 for c in s):
        return s

    out: List[str] = []
    # Map codepoints normalized to base script offset (Telugu 0x0C00, Devanagari 0x0900, Kannada 0x0C80, Malayalam 0x0D00, Tamil 0x0B80)
    n = len(s)
    i = 0
    while i < n:
        ch = s[i]
        cp = ord(ch)
        base = None
        for b_lo, b_hi in _INDIC_BLOCKS:
            if b_lo <= cp <= b_hi:
                base = b_lo
                break
        if base is None:
            out.append(ch)
            i += 1
            continue
        off = cp - base
        if 0x66 <= off <= 0x6F:
            out.append(str(off - 0x66))
            i += 1
        elif off in _TE_VOWELS:
            out.append(_TE_VOWELS[off])
            i += 1
        elif off in _TE_CONSONANTS:
            cons = _TE_CONSONANTS[off]
            nxt_off = (ord(s[i + 1]) - base) if (i + 1 < n and base <= ord(s[i + 1]) <= base + 0x7F) else -1
            if nxt_off == 0x4D:  # Virama / Halant
                out.append(cons)
                i += 2
            elif nxt_off in _TE_MATRAS and nxt_off not in (0x01, 0x02, 0x03):
                out.append(cons + _TE_MATRAS[nxt_off])
                i += 2
            else:
                # Trim inherent trailing 'a' only at end of non-Te/Devanagari word if short
                end_word = (i + 1 >= n) or (ord(s[i + 1]) < base or ord(s[i + 1]) > base + 0x7F)
                if base == 0x0900 and end_word and len(out) > 0:
                    out.append(cons)
                else:
                    out.append(cons + "a")
                i += 1
        elif off in _TE_MATRAS:
            if off == 0x02:
                # Context-aware anusvara: 'm' before labials (p, b, m) or word end, 'n' before ch/j/t/d/k/g/s
                nxt_ch = ""
                if i + 1 < n and base <= ord(s[i + 1]) <= base + 0x7F:
                    nxt_ch = _TE_CONSONANTS.get(ord(s[i + 1]) - base, "")
                out.append("m" if (not nxt_ch or nxt_ch[0] in ("p", "b", "m")) else "n")
            else:
                out.append(_TE_MATRAS[off])
            i += 1
        elif off == 0x64:  # Danda
            out.append(".")
            i += 1
        else:
            i += 1

    res = "".join(out)
    # Polish natural spoken Hyderabad Tinglish spelling & clean English loanwords
    res = res.replace("oo", "u").replace("maa", "ma").replace("naa", "na").replace("kaa", "ka").replace("taa", "ta")
    for raw_t, clean_t in (
        # Protect English acronym/word tokens before phonetic tweaks
        ("o oka", "oka"),
        ("divorce teesukunenta Vara ku", "divorce teesukunenta varaku"),
        ("teesukunenta Vara ku", "teesukunenta varaku"),
        ("mardarr", "murder"),
        ("bailpai", "bail paina"),
        ("advisorgaa", "advisor ga"),
        ("Prasadnu", "Prasad ni"),
        ("shashirekhe", "Sasirekha ne"),
        ("igo klaash", "ego clash"),
        ("boarding schul", "boarding school"),
        ("ade taim lo", "ade time lo"),
        ("taim lo", "time lo"),
        ("brek", "break"),
        ("shutout", "shootout"),
        ("shipht", "shift"),
        ("bordar", "border"),
        ("daut", "doubt"),
        ("kanpharm", "confirm"),
        ("kamand", "command"),
        ("bheema ejent", "insurance agent"),
        ("laak daun", "lockdown"),
        ("blad grup", "blood group"),
        ("nait klaas", "night class"),
        ("ambulens", "ambulance"),
        ("smagling", "smuggling"),
        ("draiving", "driving"),
        ("chikaakupadataru", "irritate avutaru"),
        ("chikakupadataru", "irritate avutaru"),
        ("vyaapaaraanni", "business ni"),
        ("vyaapaaram", "business"),
        ("jeevanashaili", "lifestyle"),
        ("anathalaina", "orphans aina"),
        ("sodarabhaavaanni", "brotherhood ni"),
        ("takshaname", "urgent gaa"),
        ("gananeeyamaina mottanlo", "pedda amount lo"),
        ("vidudalaina", "release ayina"),
        ("insurens ejent", "insurance agent"),
        ("blad donet", "blood donate"),
        ("blud", "blood"),
        ("menej", "manage"),
        ("setap", "setup"),
        ("simpul", "simple"),
        ("tarchar", "torture"),
        ("laiph", "life"),
        ("shaap", "shop"),
        ("pres", "press"),
        ("hyaanded", "handed"),
        ("kyaash byaag", "cash bag"),
        ("bridji", "bridge"),
        ("haive", "highway"),
        ("sairanlu", "sirens"),
        ("godaam", "warehouse"),
        ("lokeshan", "location"),
        ("sarkil", "circle"),
        ("shodaun", "showdown"),
        ("rileshan", "relation"),
        ("railvesteshan", "railway station"),
        ("railve", "railway"),
        ("steshan", "station"),
        ("saspend", "suspend"),
        ("es ai", "SI"),
        ("traans phar", "transfer"),
        ("kanvaay", "convoy"),
        ("sarjaree", "surgery"),
        ("eriyaaki velupala", "area kakapoyina"),
        ("nait raillaku", "night trains lo"),
        ("sanchulanu", "bags ni"),
        ("dabbaalanu", "boxes ni"),
        ("ravaanaa", "transport"),
        ("paalistadu", "rule chestadu"),
        ("mugustundi", "padatadu"),
        ("phul", "full"),
        ("schul", "school"),
        ("kloj", "close"),
        ("phyaamileeki", "family ki"),
        ("phyaamilee", "family"),
        ("aaph", "of"),
        ("gaid", "guide"),
        (",,", ","),
        ("twistni", "twist ni"),
        ("GVRni", "GVR ni"),
        ("GVRku", "GVR ku"),
        ("skullo", "school lo"),
        ("mentorgaa", "mentor ga"),
        ("aashagaa veyit", "aashaga wait"),
        ("disaid", "decide"),
        ("kantinyu", "continue"),
        ("entar", "enter"),
        ("chek", "check"),
        ("trai", "try"),
        ("Jaanu ni", "Jaanu ni"),
        ("Sasirekha e", "Sasirekha ne"),
        ("GVR", "GVR"), ("jiviaar", "GVR"), ("jeeveeaar", "GVR"),
        ("boarding school lo", "boarding school lo"), ("bording skullo", "boarding school lo"), ("bording skul", "boarding school"),
        ("Physical Training", "Physical Training"), ("phijikal training", "Physical Training"),
        ("National Security Guard", "National Security Guard"), ("neshanal sekyuritee", "National Security"),
        ("Karnataka", "Karnataka"), ("Mumbai", "Mumbai"), ("Dharavi", "Dharavi"),
        ("officer", "officer"), ("aapheesar", "officer"), ("advaijar", "advisor"), ("mentar", "mentor"),
        ("encounter", "encounter"), ("en kauntar", "encounter"), ("Inspector", "Inspector"), ("in spektar", "Inspector"),
        ("bail", "bail"), ("beyil", "bail"), ("divorce", "divorce"), ("bungalow", "bungalow"),
        ("tollywud", "Tollywood"), ("indiyan aarmee", "Indian Army"),
        ("emmelye", "MLA"), ("myaach", "match"), ("phait", "fight"),
        ("drag ovar dos", "drug overdose"), ("blaak meyil", "blackmail"),
        ("aayil paip lain lu", "oil pipelines"), ("paip lain", "pipeline"), ("shaak", "shock"),
        ("cheshaadu", "chesadu"), ("vachchaadu", "vachadu"), ("adugutundi", "aduguthundi"),
        ("chesukunnadu", "chesukuntadu"), ("chesukunnaadu", "chesukuntadu"),
        ("chusthundaa", "chusthunda"), ("velthunnadu", "velthunnadu"),
        ("maphiyaa", "mafia"), ("byaank", "bank"), ("gyaang star", "gangster"), ("gyaang", "gang"),
        ("rikrut", "recruit"), ("shutaut", "shootout"), ("aapareshan", "operation"),
        ("daakyument", "document"), ("orijinal", "original"), ("kapeelanu", "copies ni"),
        ("eks ports", "exports"), ("eksport", "export"), ("im ports", "imports"),
        ("mayorgaa", "mayor ga"), ("lokal", "local"), ("plaan", "plan"), ("traap", "trap"),
        ("sahaayapadatadu", "help chestadu"), ("prashnistundi", "question chestundi"),
        ("velladinchaadu", "reveal chesadu"), ("angeekaristadu", "oppukuntadu"),
        ("nirnayinchukunnadu", "decide chesadu"), ("tiraskarinchabadindi", "reject aindi"),
        ("nijaayiteegala", "honest"), ("saadhaarana", "normal"),
        ("paalistadu", "rule chestadu"), ("saamraajyaanni", "empire ni"),
        ("naipunyaalanu", "skills ni"), ("kol kataku", "Kolkata ku"),
        ("kol katakoo", "Kolkata ku"), ("shivaaki", "Shiva ki"),
        ("madatuto", "support tho"), ("maddatuto", "support tho"),
        ("stail", "style"), ("eriyaalo", "area lo"), ("eriyaani", "area ni"),
        ("eriyaa", "area"), ("traibal", "tribal"), ("vaarning", "warning"),
        ("aayil", "oil"), ("sheelaavati", "Sheelavathi"),
        ("sthaapana", "leaders"), ("pavar", "power"), ("seekret", "secret"),
        ("smagul", "smuggle"), ("rul ", "rule "),
        ("aato draivar", "auto driver"), ("aatodraivar", "auto driver"),
        ("kalaashaala", "college"), ("kalejee", "college"),
        ("vidyaarthi", "student"), ("injineering", "engineering"),
        ("graamalalo", "villages lo"), ("palleturi", "village"),
        ("paikappupai", "roof meeda"), ("leedars", "leaders"),
        ("politikal", "political"), ("es aito", "SI tho"), ("espee", "SP"),
        ("phrem", "frame"), ("seeriyas", "serious"), ("yuniphaam", "uniform"),
        ("tatasthangaa", "silent gaa"), ("bhaavarahitangaa", "no expression tho"),
        ("gambheerangaa", "serious gaa"), ("gambheeramaina", "serious"),
        ("pravartanato", "attitude tho"), ("parisheelistadu", "observe chestadu"),
        ("gamanistunnappudu", "notice chesthunnappudu"), ("amitangaa", "chaala"),
        ("shakti meraku", "thana valla ainantha varaku"),
        ("baadhyatayutangaa", "responsible gaa"), ("niraashaparachadu", "hurt cheyyadu"),
        ("utsaahabharitamaina", "energetic"), ("uhinchani", "unexpected"),
        ("vaidoligindi", "dooram gaa vellipoindi"), ("kuladoyagaladu", "koolcheyagaladu"),
        ("munmundu", "mundu mundu"), ("upayogistadu", "use chestadu"),
        ("vyakteekarana", "expression"), ("sambhaashanalo", "maatallo"),
        ("chekka plaat phaaram", "wooden platform"), ("plaat phaaram", "platform"),
        ("praivet shutar", "private shooter"), ("aadeshistadu", "order vestadu"),
        ("vidichipettamani", "vadileyamani"), ("grahinchina", "artham chesukunna"),
        ("lav chestadu", "love chestadu"), ("gaardugaa", "guard gaa"),
        ("tatastha bhaavanto", "no expression tho"), ("eks preshanlato", "expressions tho"),
        ("eevent", "event"), ("ayomaya", "confused"),
        ("bhaavajaalam", "thinking"), ("bhaavajalam", "thinking"),
        ("unnavi", "unnayi"), ("salahaadaaru", "advisor"), ("salahaadaru", "advisor"),
        ("niyaminchaaru", "appoint chesaru"), ("niyaminchaadu", "appoint chesadu"),
        ("saakshaatkaaraam", "realization"), ("saakshaatkaraam", "realization"),
        ("vimochinchukovadam", "prove chesukuntadu"),
        ("adhika-sthaayi gharshana", "pedda fight"),
        ("shatru nayakunito", "villain tho"), ("shatru nayakudu", "villain"),
        ("virodhini", "villain ni"), ("virodhi", "villain"),
        ("parishodhinchaadu", "investigate chesadu"), ("teevrata", "seriousness"),
        ("saalv", "solve"), ("heero", "hero"), ("dimaand", "demand"),
        ("vivaaha patanaanni vegavantam", "marriage ni tondaraga break"),
        ("aham gharshana", "ego clash"), ("hinsaatmakangaa", "serious ga"),
        ("aarellugaa", "6 years ga"), ("sodarudu", "brother"),
        ("ankitamaina", "honest"), ("gaardu", "guard"), ("kereer", "career"),
        ("tanikhee chesi", "check chesi"), ("shaaking", "shocking"),
        ("hrudayavidaarakangaa", "chala badhaga"), ("bharinchalenidi", "thattukolenidi"),
        ("charya", "step"), ("avakasham", "chance"), ("kutumbaanni", "family ni"),
        ("kutumbam", "family"), ("kutumba", "family"), ("daadi", "attack"),
        ("mardar", "murder"), ("vivaaha", "pelli"),
        ("aalochanala", "thinking"), ("niyantrana", "controlling"), ("svabhaavam", "nature"),
        ("vichchinnamavutundi", "break avutundi"), ("vedekkina vaadana", "pedda godava"),
        ("bhautika vaagvaadaaniki", "pedda fight ki"), ("apaart ment", "apartment"),
        ("sangodava", "godava"), ("vidhvansaka", "pedda"), ("asammati", "godava"),
        ("vibhajana", "godava"), ("kuppakuli", "break ayi"), ("kulipotundi", "break avutundi"),
        ("baleeyamaina", "powerful"), ("kartavyam", "duty"), ("sanklishtamaina", "tough"),
        ("naviget", "handle"), ("pathakam rachinchadu", "plan vesadu"),
        ("udriktatanu hailait chestundi", "tension chupistundi"),
        ("chalaa", "chala"), ("tarvaata", "tarvata"), ("vidipovadam", "dooram avvadam"),
        ("phes chestadu", "face chestadu"), ("manshan", "mansion"), ("(piti)", "(PT)"),
        ("shashirekhala", "Sasirekha"), ("shashirekhe", "Sasirekha"), ("kunundi", "nundi"),
        ("avakashaanni upayoginchi", "chance vaadukuni"), ("upayoginchukuntadu", "use chesukuntadu"),
        ("nammakanni", "trust ni"), ("muppunu", "threat ni"), ("lakshyangaa", "target ga"),
        ("praveshinchaadu", "enter ayyadu"), ("mannanalanu", "forgiveness ni"),
        ("vishaadanlo", "badhalo"), ("vidaakula", "divorce"),
        ("ammayipai paadu", "ammayini paadu"), ("yuj ", "use "), ("phainal gaa", "final ga"),
        ("dimaand", "demand"), ("sailent gaa", "silent ga"), ("muppunu", "threat ni"),
        ("lakshyangaa", "target ga"), ("eks ", "ex "), ("pradhaana", "main"),
        ("adhikarigaa", "officer ga"), ("niyamitulayyaaru", "appoint ayyaru"),
        ("nishchayinchukunnadu", "decide ayyadu"), ("nindinchaadu", "blame chesadu"),
        ("ku nundi", "nundi"), ("gata snehaanni", "paatha friendship ni"),
        ("shaantini pondutaru", "malli friends avutaru"),
        ("mansionlo", "mansion lo"), ("atak", "attack"), ("Prasadku", "Prasad ki"),
        ("sodaruniki", "brother ki"), ("nyayam", "help"), ("nyaayam", "help"),
        ("vipareetamaina", "chala"), ("ottidini", "tension ni"),
        ("avishraantangaa krushi", "chala hard work"), ("amayakulanu", "andarini"),
    ):
        res = re.sub(rf"(?<!\w){re.escape(raw_t)}(?!\w)", clean_t, res, flags=re.IGNORECASE) if len(raw_t) <= 5 else re.sub(re.escape(raw_t), clean_t, res, flags=re.IGNORECASE)
    res = res.replace("paadu", "paadu")
    res = re.sub(r"([aou])\1{2,}", r"\1", res, flags=re.IGNORECASE)
    res = re.sub(
        r"\b(twist|school|shock|plan|ego|trap|target|boss|friend|family|office|police|officer|doctor|hospital|hero|villain|case|bail|murder|divorce|marriage|guard|trigger|bullet|cooler|cancer|liver|career|attack|apartment|chance)(ni|nu|ki|ku|lo|tho|to|ga|gaa|lu)\b",
        r"\1 \2",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(r",\s*,+", ", ", res)
    res = re.sub(r"\s+([,.!?])", r"\1", res)
    res = re.sub(r"\s+", " ", res).strip()
    if res and res[0].islower():
        res = res[0].upper() + res[1:]
    return res


_VISUAL_FILLER_RE = re.compile(
    r"(?:dark night sky|illuminated by streetlights|under (?:the )?streetlights|glowing streetlights|"
    r"against a dark sky|dimly lit room|in a dimly lit|in the shadows|soft lighting|"
    r"night setting|daylight setting|indoor setting|blurry background|close-?up shot|"
    r"wearing a [a-z]+ shirt|standing in front of)",
    re.IGNORECASE,
)


def _strip_visual_furniture(text: str) -> str:
    s = _VISUAL_FILLER_RE.sub("", str(text or "")).strip()
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;-")
    if s and not s.endswith((".", "!", "?")):
        s += "."
    return s


def _naturalize_telugu_conversational(s: str, lang_mix: str = "natural_mix") -> str:
    return _naturalize_indic_conversational(s, language="te", lang_mix=lang_mix)


def _prepare_tts_pronunciation(text: str, language: str = "te", lang_mix: str = "natural_mix") -> str:
    """
    Normalizes Indic Unicode joiners and mixed English words cleanly across TE/HI/TA/ML/KN
    for crystal-clear speech in both Natural Mixed (`natural_mix`) and Pure (`pure_native`) modes.
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    lang_k = str(language or "te").strip().lower()[:2]
    if lang_k == "te":
        s = re.sub(r"\u0c4d[\u200c\u200d]", "\u0c4d ", s)
        s = re.sub(r"[\u200c\u200d]", "", s)
        if lang_mix == "pure_native":
            repls = [
                (r"\bSUBSCRIBE\b", "సబ్ స్క్రైబ్"),
                (r"\bPart[\s\-]*2\b", "పార్ట్ టూ"),
                (r"\bPart[\s\-]*1\b", "పార్ట్ వన్"),
                (r"\bSouth Korea\b", "సౌత్ కొరియా"),
                (r"\bIndia\b", "ఇండియా"),
                (r"\bUSA\b", "యూ ఎస్ ఏ"),
                (r"\bUK\b", "యూ కే"),
            ]
            for pat, rep in repls:
                s = re.sub(pat, rep, s, flags=re.IGNORECASE)
        s = re.sub(r"(\d{4})లో", r"\1 లో", s)
        s = re.sub(r"\.\.\.", ", ", s)
    elif lang_k in ("hi", "ta", "ml", "kn"):
        s = re.sub(r"[\u200c\u200d]", "", s)
        s = re.sub(r"\.\.\.", ", ", s)
    return re.sub(r"\s+", " ", s).strip()


def _ascii_word_to_telugu_phonetic(word: str) -> str:
    """Converts any leftover ASCII English/Indian proper noun into pronounceable Telugu syllables."""
    w = re.sub(r"[^A-Za-z]", "", str(word or ""))
    if not w:
        return word
    wl = w.lower()
    _vowel_init = {"a": "అ", "aa": "ఆ", "i": "ఇ", "ee": "ఈ", "u": "ఉ", "oo": "ఊ", "e": "ఎ", "ae": "ఏ", "ai": "ఐ", "o": "ఒ", "au": "ఔ", "ou": "ఔ"}
    _cons = {
        "bh": "భ", "ch": "చ", "dh": "ధ", "gh": "ఘ", "jh": "ఝ", "kh": "ఖ", "ng": "ంగ్",
        "ph": "ఫ", "sh": "శ", "th": "థ", "zh": "జ", "wh": "వ", "qu": "క్వ",
        "b": "బ", "c": "క", "d": "డ", "f": "ఫ", "g": "గ", "h": "హ", "j": "జ", "k": "క",
        "l": "ల", "m": "మ", "n": "న", "p": "ప", "q": "క", "r": "ర", "s": "స", "t": "ట",
        "v": "వ", "w": "వ", "x": "క్స్", "y": "య", "z": "జ",
    }
    _matra = {"aa": "ా", "a": "", "ee": "ీ", "ea": "ీ", "i": "ి", "y": "ి", "oo": "ూ", "u": "ు", "e": "ె", "ai": "ై", "ei": "ై", "o": "ో", "au": "ౌ", "ou": "ౌ"}
    # Common trailing silent-e adjustment: make final 'e' silent if word >= 4 chars
    if len(wl) >= 4 and wl.endswith("e") and not wl.endswith(("ee", "le", "he", "me")):
        wl = wl[:-1]
    out: List[str] = []
    i = 0
    n = len(wl)
    while i < n:
        # Vowel at current position
        v_hit = next((v for v in ("aa", "ee", "oo", "ai", "au", "ou", "a", "i", "u", "e", "o") if wl.startswith(v, i)), None)
        if v_hit:
            out.append(_vowel_init.get(v_hit, "అ"))
            i += len(v_hit)
            continue
        c_hit = next((c for c in ("bh", "ch", "dh", "gh", "jh", "kh", "ng", "ph", "sh", "th", "zh", "wh", "qu") if wl.startswith(c, i)), None)
        if not c_hit:
            c_hit = wl[i]
        base_c = _cons.get(c_hit, "")
        i += len(c_hit)
        if not base_c:
            continue
        # Soft 'c' before e/i/y -> స, 'nd'/'nt'/'mp' -> anusvara ం, final coda 'sh' -> ష్
        if c_hit == "c" and i < n and wl[i] in ("e", "i", "y"):
            base_c = "స"
        m_hit = next((m for m in ("aa", "ee", "ea", "oo", "ai", "ei", "au", "ou", "a", "i", "u", "e", "o", "y") if wl.startswith(m, i)), None)
        if m_hit:
            mat = _matra[m_hit]
            out.append(base_c + mat)
            i += len(m_hit)
        else:
            if c_hit in ("n", "m") and i < n and wl[i] in ("d", "t", "b", "p", "g", "k", "j", "c"):
                out.append("ం")
            elif base_c.endswith("్"):
                out.append(base_c)
            else:
                out.append(base_c + "్")
    res_te = "".join(out).replace("్్", "్")
    return res_te or word


def _to_telugu_tts_phonetic(text: str, eng_to_native_map: Optional[Dict[str, str]] = None) -> str:
    """
    Rewrites English acronyms, names, and ALL remaining ASCII English words into native Telugu
    phonetic syllables STRICTLY for `tts_narration` so Hima / Mohan / Shruti pronounce every word
    crisply without touching displayed `narration` captions/script.
    """
    s = str(text or "").strip()
    if not s:
        return ""
    # Separate ASCII words glued onto Telugu suffixes (e.g. 'schoolలో', 'mentorగా', 'Bhardwajని')
    s = re.sub(r"([A-Za-z])([\u0c00-\u0c7f])", r"\1 \2", s)
    s = re.sub(r"([\u0c00-\u0c7f])([A-Za-z])", r"\1 \2", s)
    phonetic_pairs = (
        ("Mana Shankara Vara Prasad Garu", "మన శంకర వర ప్రసాద్ గారు"),
        ("National Security Guard", "నేషనల్ సెక్యూరిటీ గార్డ్"),
        ("Physical Training", "ఫిజికల్ ట్రైనింగ్"),
        ("boarding school", "బోర్డింగ్ స్కూల్"),
        ("Welcome to", "వెల్కమ్ టు"),
        ("Police Inspector", "పోలీస్ ఇన్‌స్పెక్టర్"),
        ("railway station", "రైల్వే స్టేషన్"),
        ("railwaystation", "రైల్వే స్టేషన్"),
        ("policeman", "పోలీస్ మ్యాన్"),
        ("railway", "రైల్వే"),
        ("transfer", "ట్రాన్స్ఫర్"),
        ("farmers", "ఫార్మర్స్"),
        ("farmer", "ఫార్మర్"),
        ("Kolkata", "కోల్ కతా"),
        ("inspector", "ఇన్‌స్పెక్టర్"),
        ("SI", "ఎస్ ఐ"),
        ("SP", "ఎస్ పీ"),
        ("CI", "సీ ఐ"),
        ("DSP", "డీ ఎస్ పీ"),
        ("ACP", "ఏ సీ పీ"),
        ("DCP", "డీ సీ పీ"),
        ("Central Government", "సెంట్రల్ గవర్నమెంట్"),
        ("criminal activities", "క్రిమినల్ యాక్టివిటీస్"),
        ("local people", "లోకల్ పీపుల్"),
        ("local person", "లోకల్ పర్సన్"),
        ("drug overdose", "డ్రగ్ ఓవర్ డోస్"),
        ("oil pipelines", "ఆయిల్ పైప్ లైన్స్"),
        ("ruthless person", "రూత్‌లెస్ పర్సన్"),
        ("murder attempt", "మర్డర్ అటెంప్ట్"),
        ("fake identity", "ఫేక్ ఐడెంటిటీ"),
        ("team members", "టీమ్ మెంబర్స్"),
        ("right hand", "రైట్ హ్యాండ్"),
        ("ego clash", "ఈగో క్లాష్"),
        ("security officer", "సెక్యూరిటీ ఆఫీసర్"),
        ("GVR", "జీ వీ ఆర్"),
        ("NSG", "ఎన్ ఎస్ జీ"),
        ("IAS", "ఐ ఏ ఎస్"),
        ("IPS", "ఐ పీ ఎస్"),
        ("MLA", "ఎం ఎల్ ఏ"),
        ("CM", "సీ ఎం"),
        ("PM", "పీ ఎం"),
        ("PT", "పీ టీ"),
        ("IT", "ఐ టీ"),
        ("2%", "టూ పర్సెంట్"),
        ("Tollywood", "టాలీవుడ్"),
        ("Mass", "మాస్"),
        ("Jathara", "జాతర"),
        ("Alluri", "అల్లూరి"),
        ("Warangal", "వరంగల్"),
        ("Indian Army", "ఇండియన్ ఆర్మీ"),
        ("Karnataka", "కర్ణాటక"),
        ("Mumbai", "ముంబై"),
        ("Dharavi", "ధారావి"),
        ("businessman", "బిజినెస్ మ్యాన్"),
        ("business", "బిజినెస్"),
        ("auto driver", "ఆటో డ్రైవర్"),
        ("college", "కాలేజ్"),
        ("student", "స్టూడెంట్"),
        ("engineering", "ఇంజనీరింగ్"),
        ("villages", "విలేజెస్"),
        ("commissioner", "కమీషనర్"),
        ("candidate", "క్యాండిడేట్"),
        ("documents", "డాక్యుమెంట్స్"),
        ("document", "డాక్యుమెంట్"),
        ("original", "ఒరిజినల్"),
        ("political", "పొలిటికల్"),
        ("encounter", "ఎన్‌కౌంటర్"),
        ("assassins", "అసాసిన్స్"),
        ("extortion", "ఎక్స్‌టార్షన్"),
        ("bungalow", "బంగ్లా"),
        ("shootout", "షూటౌట్"),
        ("petition", "పిటిషన్"),
        ("minister", "మినిస్టర్"),
        ("boarding", "బోర్డింగ్"),
        ("identity", "ఐడెంటిటీ"),
        ("gangsters", "గ్యాంగ్‌స్టర్స్"),
        ("gangster", "గ్యాంగ్‌స్టర్"),
        ("continue", "కంటిన్యూ"),
        ("powerful", "పవర్ ఫుల్"),
        ("ruthless", "రూత్‌లెస్"),
        ("evidence", "ఎవిడెన్స్"),
        ("marriage", "మ్యారేజ్"),
        ("Dubai", "దుబాయ్"),
        ("Kerala", "కేరళ"),
        ("Tamil Nadu", "తమిళనాడు"),
        ("missing", "మిస్సింగ్"),
        ("hospital", "హాస్పిటల్"),
        ("election", "ఎలక్షన్"),
        ("daughter", "డాటర్"),
        ("husband", "హస్బెండ్"),
        ("parents", "పేరెంట్స్"),
        ("records", "రికార్డ్స్"),
        ("warning", "వార్నింగ్"),
        ("request", "రిక్వెస్ట్"),
        ("support", "సపోర్ట్"),
        ("promise", "ప్రామిస్"),
        ("protect", "ప్రొటెక్ట్"),
        ("control", "కంట్రోల్"),
        ("captain", "కెప్టెన్"),
        ("advisor", "అడ్వైజర్"),
        ("officer", "ఆఫీసర్"),
        ("security", "సెక్యూరిటీ"),
        ("mentor", "మెంటార్"),
        ("divorce", "డివోర్స్"),
        ("revenge", "రివెంజ్"),
        ("problem", "ప్రాబ్లెమ్"),
        ("family", "ఫ్యామిలీ"),
        ("suicide", "సూసైడ్"),
        ("station", "స్టేషన్"),
        ("village", "విలేజ్"),
        ("company", "కంపెనీ"),
        ("members", "మెంబర్స్"),
        ("mystery", "మిస్టరీ"),
        ("climax", "క్లైమాక్స్"),
        ("command", "కమాండ్"),
        ("confirm", "కన్ఫర్మ్"),
        ("border", "బోర్డర్"),
        ("photos", "ఫోటోస్"),
        ("shift", "షిఫ్ట్"),
        ("doubt", "డౌట్"),
        ("trauma", "ట్రామా"),
        ("phone", "ఫోన్"),
        ("branch", "బ్రాంచ్"),
        ("copies", "కాపీస్"),
        ("copy", "కాపీ"),
        ("guide", "గైడ్"),
        ("loan", "లోన్"),
        ("ego", "ఈగో"),
        ("clash", "క్లాష్"),
        ("thinking", "థింకింగ్"),
        ("appoint", "అపాయింట్"),
        ("investigate", "ఇన్వెస్టిగేట్"),
        ("serious", "సీరియస్"),
        ("villain", "విలన్"),
        ("marriage", "మ్యారేజ్"),
        ("brother", "బ్రదర్"),
        ("threat", "త్రెట్"),
        ("fast", "ఫాస్ట్"),
        ("trigger", "ట్రిగ్గర్"),
        ("bullet", "బుల్లెట్"),
        ("cartel", "కార్టెల్"),
        ("cooler", "కూలర్"),
        ("cancer", "క్యాన్సర్"),
        ("donor", "డోనర్"),
        ("liver", "లివర్"),
        ("deal", "డీల్"),
        ("realize", "రియలైజ్"),
        ("solve", "సాల్వ్"),
        ("interesting", "ఇంట్రెస్టింగ్"),
        ("of", "ఆఫ్"),
        ("career", "కెరీర్"),
        ("apartment", "అపార్ట్మెంట్"),
        ("chance", "ఛాన్స్"),
        ("step", "స్టెప్"),
        ("attack", "అటాక్"),
        ("controlling", "కంట్రోలింగ్"),
        ("shocking", "షాకింగ్"),
        ("guard", "గార్డ్"),
        ("arrest", "అరెస్ట్"),
        ("attack", "అటాక్"),
        ("escape", "ఎస్కేప్"),
        ("insult", "ఇన్సల్ట్"),
        ("reject", "రిజెక్ట్"),
        ("murder", "మర్డర్"),
        ("kidnap", "కిడ్నాప్"),
        ("lawyer", "లాయర్"),
        ("doctor", "డాక్టర్"),
        ("police", "పోలీస్"),
        ("person", "పర్సన్"),
        ("people", "పీపుల్"),
        ("school", "స్కూల్"),
        ("secret", "సీక్రెట్"),
        ("target", "టార్గెట్"),
        ("decide", "డిసైడ్"),
        ("member", "మెంబర్"),
        ("leader", "లీడర్"),
        ("father", "ఫాదర్"),
        ("mother", "మదర్"),
        ("friend", "ఫ్రెండ్"),
        ("danger", "డేంజర్"),
        ("office", "ఆఫీస్"),
        ("fights", "ఫైట్స్"),
        ("break", "బ్రేక్"),
        ("bombs", "బాంబ్స్"),
        ("bomb", "బాంబ్"),
        ("mafia", "మాఫియా"),
        ("mayor", "మేయర్"),
        ("major", "మేజర్"),
        ("court", "కోర్ట్"),
        ("local", "లోకల్"),
        ("rival", "రైవల్"),
        ("proof", "ప్రూఫ్"),
        ("power", "పవర్"),
        ("party", "పార్టీ"),
        ("media", "మీడియా"),
        ("match", "మ్యాచ్"),
        ("money", "మనీ"),
        ("entry", "ఎంట్రీ"),
        ("enter", "ఎంటర్"),
        ("start", "స్టార్ట్"),
        ("shock", "షాక్"),
        ("twist", "ట్విస్ట్"),
        ("check", "చెక్"),
        ("movie", "మూవీ"),
        ("story", "స్టోరీ"),
        ("flashback", "ఫ్లాష్ బ్యాక్"),
        ("insurance", "ఇన్సూరెన్స్"),
        ("ambulance", "ఆంబులెన్స్"),
        ("smuggling", "స్మగ్లింగ్"),
        ("lifestyle", "లైఫ్ స్టైల్"),
        ("accident", "యాక్సిడెంట్"),
        ("lockdown", "లాక్డౌన్"),
        ("driving", "డ్రైవింగ్"),
        ("surgery", "సర్జరీ"),
        ("manager", "మేనేజర్"),
        ("middle-class", "మిడిల్ క్లాస్"),
        ("luxury", "లగ్జరీ"),
        ("hotels", "హోటల్స్"),
        ("hotel", "హోటల్"),
        ("agent", "ఏజెంట్"),
        ("blood", "బ్లడ్"),
        ("group", "గ్రూప్"),
        ("night", "నైట్"),
        ("class", "క్లాస్"),
        ("covid", "కోవిడ్"),
        ("orphan", "ఆర్ఫన్"),
        ("donate", "డోనేట్"),
        ("chain", "చైన్"),
        ("gold", "గోల్డ్"),
        ("brotherhood", "బ్రదర్హుడ్"),
        ("location", "లొకేషన్"),
        ("warehouse", "వేర్హౌస్"),
        ("highway", "హైవే"),
        ("handed", "హ్యాండెడ్"),
        ("bridge", "బ్రిడ్జి"),
        ("sirens", "సైరన్స్"),
        ("circle", "సర్కిల్"),
        ("press", "ప్రెస్"),
        ("shop", "షాప్"),
        ("cash", "క్యాష్"),
        ("bag", "బ్యాగ్"),
        ("red", "రెడ్"),
        ("brothers", "బ్రదర్స్"),
        ("bonding", "బాండింగ్"),
        ("friends", "ఫ్రెండ్స్"),
        ("crimes", "క్రైమ్స్"),
        ("urgent", "అర్జెంట్"),
        ("amount", "అమౌంట్"),
        ("honest", "హానెస్ట్"),
        ("release", "రిలీజ్"),
        ("subscribe", "సబ్స్క్రైబ్"),
        ("bell icon", "బెల్ ఐకాన్"),
        ("press", "ప్రెస్"),
        ("chesadu", "చేశాడు"),
        ("chesindi", "చేసింది"),
        ("chestadu", "చేస్తాడు"),
        ("chestundi", "చేస్తుంది"),
        ("chesaru", "చేశారు"),
        ("cheyandi", "చేయండి"),
        ("katha", "కథ"),
        ("expose", "ఎక్స్పోజ్"),
        ("reveal", "రివీల్"),
        ("truth", "ట్రూత్"),
        ("witness", "విట్నెస్"),
        ("villain", "విలన్"),
        ("hero", "హీరో"),
        ("army", "ఆర్మీ"),
        ("bank", "బ్యాంక్"),
        ("bail", "బెయిల్"),
        ("case", "కేసు"),
        ("city", "సిటీ"),
        ("drug", "డ్రగ్"),
        ("fake", "ఫేక్"),
        ("gang", "గ్యాంగ్"),
        ("girl", "గర్ల్"),
        ("help", "హెల్ప్"),
        ("jail", "జైల్"),
        ("kill", "కిల్"),
        ("life", "లైఫ్"),
        ("main", "మెయిన్"),
        ("plan", "ప్లాన్"),
        ("rich", "రిచ్"),
        ("save", "సేవ్"),
        ("time", "టైమ్"),
        ("trap", "ట్రాప్"),
        ("wait", "వెయిట్"),
        ("work", "వర్క్"),
        ("wife", "వైఫ్"),
        ("try", "ట్రై"),
        ("ga", "గా"),
        ("ni", "ని"),
        ("nu", "ను"),
        ("ki", "కి"),
        ("ku", "కు"),
        ("lo", "లో"),
        ("to", "తో"),
        ("click", "క్లిక్"),
        ("Part 2", "పార్ట్ టూ"),
        ("Part 1", "పార్ట్ వన్"),
        ("Next", "నెక్స్ట్"),
    )
    _phonetic_keys = {k.lower() for k, _ in phonetic_pairs}
    # Apply explicit English-to-Telugu loanwords/acronyms FIRST so dictionary nouns (e.g. Businessman) are never overwritten by literal translations
    for eng_w, tel_w in sorted(phonetic_pairs, key=lambda kv: -len(kv[0])):
        s = re.sub(rf"(?<![A-Za-z]){re.escape(eng_w)}(?![A-Za-z])", tel_w, s, flags=re.IGNORECASE)
    if eng_to_native_map:
        _lit_nouns = {"వ్యాపారవేత్త", "నాయకుడు", "రాజు", "నగరం", "బ్యాంకు", "నదీ", "బ్యాంక్"}
        for eng_k, tel_v in sorted(eng_to_native_map.items(), key=lambda kv: -len(kv[0])):
            if (
                len(eng_k) >= 3
                and eng_k.lower() not in _phonetic_keys
                and tel_v not in _lit_nouns
                and re.search(rf"(?<![A-Za-z]){re.escape(eng_k)}(?![A-Za-z])", s, re.IGNORECASE)
            ):
                s = re.sub(rf"(?<![A-Za-z]){re.escape(eng_k)}(?![A-Za-z])", tel_v, s, flags=re.IGNORECASE)
    # Deterministically convert any leftover ASCII words/names so Hima SentencePiece sees ZERO raw ASCII letters
    s = re.sub(r"(?<![A-Za-z])([A-Za-z]{2,})(?![A-Za-z])", lambda m: _ascii_word_to_telugu_phonetic(m.group(1)), s)
    return _prepare_tts_pronunciation(s, "te", lang_mix="pure_native")


def _clean_english_plot_line(text: str) -> str:
    s = re.sub(r'["`\u201c\u201d]+', "", str(text or "")).strip()
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = re.sub(r"\s*[\u2014\u2013]\s*", ", ", s)
    s = re.sub(r",\s*,+", ", ", s)
    s = re.sub(r"(?:^|\s)'|'(?:\s|$)", " ", s).strip()
    s = re.sub(r"^\s*\[\d+\]\s*", "", s).strip()
    s = re.sub(
        r"^\s*(?:\(|\[)?(?:OPENING HOOK|CHRONOLOGICAL SCENE|PART \d+ CLIFFHANGER|FINAL CLIMAX|TRANSITION|FOLLOWS|LEADS TO|NEXT TURN)[^:\])\n]*[:\])]\s*",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    s = re.sub(r"^(?:VISUAL|DIALOGUE|SCENE|ON SCREEN|TRANSITION|FOLLOWS|SENTENCE|NARRATION|HOOK|OUTPUT)\s*:\s*", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(
        r"^(?:yes\s+madam|yes\s+sir|no\s+sir|yes|no|yeah|ok|okay|hello|hi|hey|wait|please|sorry|thank\s+you|thanks|well|um+|uh+)[.,!:\-\s]+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    s = re.sub(r"[,;:\s]+\b(?:and|but|or|while|as|so|then)\s*\.?$", ".", s, flags=re.IGNORECASE).strip()
    return re.sub(r"\s+", " ", s).strip()


def _simplify_plot_for_narration(text: str, max_words: int = 24) -> str:
    """Rewrites Wikipedia idioms/passives that break in translation into crisp, complete spoken English."""
    s = _clean_english_plot_line(text)
    s = re.sub(r"^[,;\s]+(?:and|but|while)\s+", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(r"^\s*(?:However|Additionally|Furthermore|Moreover),\s*", "", s, flags=re.IGNORECASE).strip()
    if not s:
        return ""
    rewrites = (
        (r"^\s*Past\s*:\s*", "Years earlier, "),
        (r"^\s*Present\s*:\s*", "Back in the present, "),
        (r"^\s*Eventually,\s*", "Finally, "),
        (r"\bfalls?\s+for\s+([A-Z][a-z]+|her|him|them)\b", r"starts liking \1"),
        (r"\bwhile\s+the\s+locals\s+hail\s+him\s+as\s+their\s+savior,\s*", "Locals praise him as a hero, even while "),
        (r"\bbecomes?\s+feared\s+for\s+([^.,;]+)", r"secretly controls the streets through fear and \1"),
        (r"\b(?:is|was)\s+feared\s+for\s+([^.,;]+)", r"controls the area through \1"),
        (r"\b(?:tried|tries)\s+to\s+enlist\s+(?:the\s+)?help\s+(?:of|from)\s+([^.,;]+)", r"begged \1 for help"),
        (r"\bphilanthropist\s+parents\b", "kind-hearted parents"),
        (r"\bwas\s+(?:an?\s+)?American-born\s+Indian\s+whose\b", "grew up happily in childhood until"),
        (r"\bhaving\s+been\s+tipped(?:\s+off)?\s+by\b", "after getting a warning tip from"),
        (r"\bthereby\s+exposing\b", "to expose"),
        (r"\bat\s+his\s+behest\b", "under his orders"),
        (r"\bproposal\s+(?:is|was)\s+turned\s+down\b", "proposal gets rejected"),
        (r"\bin\s+order\s+to\s+", "to "),
        (r"\bfurther\s+helps\b", "also helps"),
        (r"\bhails?\s+from\s+(?:a\s+)?rich\s+family\s+that\s+owns\s+numerous\b", "is from a super rich family with many"),
        (r"\blives?\s+extravagantly\b", "lives a full luxury life"),
        (r"\bextravagantly\b", "lavishly"),
        (r"\bwill\s+do\s+anything\s+to\s+save\s+a\s+little\s+money\b", "tries every trick to save even small money"),
        (r"\bare\s+shocked\s+by\s+his\s+sparse\s+house\b", "get shocked seeing his simple small house"),
        (r"\bbeing\s+particularly\s+antagonistic\s+towards\b", "strongly opposing"),
        (r"\bantagonistic\s+(?:towards|to)\b", "strictly against"),
        (r"\bramps\s+up\b", "increases fast"),
        (r"\bto\s+([A-Z][a-z]+'s)\s+delight\b", r"making \1 very happy"),
        (r"\band\s+poor\s+conditions\s+inside\s+the\s+home\b", "and simple setup at home"),
        (r"\bstinginess\b", "extreme miser habit"),
        (r"\banonymously\b", "secretly without telling anyone"),
        (r"\bdonated\s+her\s+blood\b", "gave her blood"),
        (r"\breciprocates?\s+(?:his|her)\s+love\b", "also falls in love back"),
        (r"\bcoincidentally\s+taught\b", "happened to teach"),
        (r"\brash\s+driving\b", "careless driving"),
        (r"\bhallucinations\b", "weird imaginations"),
        (r"\bfor\s+his\s+gold\s+necklace\b|\bat\s+the\s+cost\s+of\s+his\s+gold\s+necklace\b", "by giving up his gold chain"),
        (r"\bafter\s+setting\s+up\s+a\s+trap,\s*it\s+is\s+revealed\s+that\s+([A-Z][a-z]+)\s+is\s+an\s+orphan\s+who\s+has\s+been\s+living\s+with\s+his\s+friend,\s*who\s+is\s+the\s+biological\s+son\s+of\s+his\s+\"?parents\"?", r"After setting a trap, the real truth comes out. \1 is actually an orphan, and his friend is the real son of those parents"),
        (r"\bbiological\s+son\b", "real own son"),
        (r"\bbiological\s+parents\b", "real own parents"),
        (r"\brebuffs?\b", "harshly rejects"),
        (r"\bwithout\s+a\s+second\s+thought\b", "without thinking twice"),
        (r'"?[A-Z][A-Za-z0-9\s\']{2,32}"?\s+follows\s+the\s+lives\s+of\s+', "The story follows the lives of "),
        (r"\bin\s+the\s+streets\s+of\s+([A-Z][A-Za-z\s]{2,40})", r"in \1"),
        (r"\bthe\s+story\s+takes\s+a\s+turn\s+when\b", "Big trouble begins when"),
        (r"\bin\s+urgent\s+need\s+of\s+(?:a\s+)?large\s+sum\s+of\s+money\b", "desperately needing big money urgently"),
        (r"\bundertake\s+one\s+last\s+operation,?\s*which\s+goes\s+wrong\b", "take on one risky final job that goes badly wrong"),
        (r"\bthis\s+event\s+triggers\s+a\s+series\s+of\s+unforeseen\s+challenges\b", "Because of that mistake, nonstop problems hit them"),
        (r",?\s*(?:makes|forms)\s+(?:up\s+)?(?:the\s+)?rest\s+of\s+the\s+(?:story|film|plot)\b.*", " sets up the major clash ahead."),
        (r"\bin\s+the\s+respective\s+areas\b", "everywhere"),
        (r"\bbends?\s+up\s+([a-z]+ing)\b", r"finally resorts to \1"),
        (r"\bfor\s+the\s+laying\s+down\s+of\s+([^.,;]+)", r"to build \1"),
        (r"\bso\s+that\s+they\s+would\s+not\s+have\s+to\s+", "refusing to let them "),
        (r"\bdue\s+to\s+(?:the\s+)?lack\s+of\s+evidence\s+and\s+(?:the\s+)?embarrassment\s+faced\s+in\s+(?:the\s+)?court,?\s*", "when the court rejects their case and humiliates them, "),
        (r"\b(?:is|was)\s+thrown\s+into\s+an\s+uproar\b", "erupts in shock over those exposed crimes"),
        (r"\bindulge\s+in\s+violence\b", "use violence"),
        (r"\bin\s+the\s+presence\s+of\s+God\b", "inside the temple"),
        (r"\bprospective\s+bride\b", "arranged match"),
        (r"\bbadly\s+injured\b", "seriously wounded"),
        (r"\bseeks?\s+revenge\s+(?:against|on)\b", "comes back to take revenge against"),
        (r"\bcomes\s+back\s+hungry\s+for\s+revenge\s+(?:against|on)\b", "comes back to take revenge against"),
        (r"\bbetween\s+Prasad\s+and\s+his\s+father-in-law,\s*GVR,\s*a\s+powerful\s+and\s+influential\s+businessman\b", "between Prasad and his powerful businessman father-in-law GVR"),
        (r"\bhis\s+father-in-law,\s*([A-Z][A-Za-z]{2,15}),\s*a\s+([^.,;]{4,45})", r"his \2 father-in-law \1"),
        (r"\bis\s+short-lived\s+due\s+to\s+(?:a|an)\s+(?:severe\s+)?ideological\s+(?:rift|clash|differences)\b", "breaks down fast after a major ego clash"),
        (r"\b(?:severe\s+|growing\s+)?ideological\s+(?:rift|clash|differences)\b", "ego clash and thinking differences"),
        (r"\bthe\s+conflict\s+escalates\s+(?:violently\s+)?to\s+the\s+point\s+that\b", "the fight gets so serious that"),
        (r"\bescalates\s+violently\b", "gets super serious"),
        (r"\baccelerates?\s+(?:their\s+)?marriage'?s?\s+downfall\b", "breaks their marriage fast"),
        (r"\bare\s+forced\s+to\s+divorce\b", "end up getting a divorce"),
        (r"\blongs\s+for\s+(?:an|a)\s+opportunity\s+to\s+reunite\s+with\b", "waits for one chance to get back with"),
        (r"\bseizing\s+the\s+chance\s+to\s+reconnect\s+with\b", "using this chance to get close to"),
        (r"\badopts\s+a\s+new\s+identity\s+and\s+secures\s+a\s+position\b", "uses a fake identity and joins"),
        (r"\bdespite\s+her\s+initial\s+shock,\s*", "even though she gets shocked at first, "),
        (r"\bleads?\s+to\s+a\s+deep\s+realization\b", "leaves everyone shocked"),
        (r"\bcontinues?\s+his\s+efforts\s+to\s+redeem\s+himself\b", "tries hard to win their trust back"),
        (r"\blead\s+security\s+advisor\b", "main security officer"),
        (r"\brecognizing\s+the\s+seriousness\s+of\s+the\s+threat,?\s*", "seeing how serious the threat is, "),
        (r"\bappoints?\s+([A-Z][a-z]+)\s+as\b", r"puts \1 as"),
        (r"\bwith\s+the\s+dual\s+aim\s+of\b", "with two clear plans:"),
        (r"\bamid\s+wedding\s+preparations\s+and\s+family\s+misunderstandings,?\s*", "in the middle of wedding plans and family fights, "),
        (r"\bcomplications\s+arise\s+when\b", "just then, big trouble starts when"),
        (r"\binvestigates?\b", "checks into"),
        (r"\bconcludes\s+that\s+the\s+real\s+target\s+was\b", "finds the shocking twist that the real target was"),
        (r"\bsubsequently\s+attacks\b", "comes straight to attack"),
        (r"\bultimately\s+earns\s+the\s+forgiveness\s+of\b", "finally wins back the forgiveness of"),
        (r"\bsubsequently\b", "next"),
        (r"\bultimately\b", "finally"),
        (r"\bantagonist\b|\badversary\b", "villain"),
        (r"\bassassination\s+attempt\b", "murder attack"),
        (r"\bintervenes?\b", "steps in"),
        (r"\breconciles?\b", "makes peace"),
        (r"\bnavigates?\b", "handles"),
        (r"\bcatastrophic\b|\bdevastating\b|\bformidable\b|\bmonumental\b", "big"),
        (r"\bhighlights?\b|\bunderscores?\b|\bexemplifies\b", "shows"),
        (r"\bcomplex\b|\bintricate\b", "tough"),
        (r"\bdelicate\b|\bfragile\b", "shaky"),
        (r"\bconcocts?\b|\bhatches\b|\bdevises?\b", "makes"),
        (r"\bscheme\b", "plan"),
        (r"\bcustody\b", "jail"),
        (r"\bshort-lived\b", "short"),
        (r"\bheated\s+argument\b", "big fight"),
        (r"\bphysical\s+altercation\b", "big fight"),
    )
    for pat, rep in rewrites:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    words = s.split()
    if len(words) > max_words:
        # Trim ONLY at complete grammatical clause boundary (never chop mid-noun/verb!)
        cl_parts = re.split(r";\s+|,\s+(?=(?:where|which|while|resulting in|making|telling|after)\b)", s, maxsplit=1, flags=re.IGNORECASE)
        if cl_parts and 7 <= len(cl_parts[0].split()) <= max_words:
            s = cl_parts[0].rstrip(",; ")
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    if s and not s.endswith((".", "!", "?")):
        s += "."
    return s


_CHAR_TRANSLIT_CACHE: Dict[Tuple[str, str], str] = {}


_SENT_SPLIT_RE = re.compile(r"(?<!\b[A-Z]\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<=[.!?])\s+")


def _translate_google_resilient(lines: List[str], target_lang: str) -> List[str]:
    """Batch-translates lines in compact chunks across clients5 -> gtx -> mymemory with cache & zero 429 overload."""
    out = list(lines)
    if not lines or target_lang in ("", "en", "au"):
        return out
    uncached_idx: List[int] = []
    for i, ln in enumerate(lines):
        ck = (target_lang, ln)
        if ck in _CHAR_TRANSLIT_CACHE:
            out[i] = _CHAR_TRANSLIT_CACHE[ck]
        elif ln.strip():
            uncached_idx.append(i)
    if not uncached_idx:
        return out

    def _call_clients5(chunk: List[str]) -> Optional[List[str]]:
        joined = "\n".join(chunk)
        u = (
            "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl="
            + urllib.parse.quote(target_lang) + "&q=" + urllib.parse.quote(joined)
        )
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=7) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        if isinstance(d, list) and d and isinstance(d[0], str):
            parts = d[0].split("\n")
            if len(parts) == len(chunk):
                return [p.strip() for p in parts]
        return None

    def _call_gtx(chunk: List[str]) -> Optional[List[str]]:
        joined = "\n".join(chunk)
        u = (
            "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl="
            + urllib.parse.quote(target_lang) + "&dt=t&q=" + urllib.parse.quote(joined)
        )
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=7) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        joined_out = "".join(seg[0] for seg in (d[0] or []) if seg and seg[0]).strip()
        parts = joined_out.split("\n")
        if len(parts) == len(chunk):
            return [p.strip() for p in parts]
        return None

    def _call_mymemory(single_txt: str) -> str:
        u = (
            f"https://api.mymemory.translated.net/get?langpair=en|{urllib.parse.quote(target_lang)}&q="
            + urllib.parse.quote(single_txt[:450])
        )
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        return str(((d.get("responseData") or {}).get("translatedText")) or "").strip()

    for b0 in range(0, len(uncached_idx), 7):
        idxs = uncached_idx[b0:b0 + 7]
        chunk = [lines[i].replace("\n", " ").strip() for i in idxs]
        translated_chunk: Optional[List[str]] = None
        for caller in (_call_clients5, _call_gtx):
            try:
                cand_c = caller(chunk)
                if cand_c and all(any(ord(c) > 255 for c in x) for x in cand_c if x):
                    translated_chunk = cand_c
                    break
            except Exception:
                continue
        if not translated_chunk:
            translated_chunk = []
            for s_item in chunk:
                res_one = ""
                for single_fn in (lambda x: (_call_clients5([x]) or [""])[0], lambda x: (_call_gtx([x]) or [""])[0], _call_mymemory):
                    try:
                        cand_s = single_fn(s_item)
                        if cand_s and any(ord(c) > 255 for c in cand_s):
                            res_one = cand_s
                            break
                    except Exception:
                        continue
                translated_chunk.append(res_one)
        for i_orig, tr_val in zip(idxs, translated_chunk):
            if tr_val:
                out[i_orig] = tr_val
                _CHAR_TRANSLIT_CACHE[(target_lang, lines[i_orig])] = tr_val
    return out


def _build_name_restore_map(names: List[str], lang_norm: str, include_suffix_variants: bool = True) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if lang_norm not in ("te", "hi", "ta", "ml", "kn"):
        return out
    _COMMON_INDIC_COLLISIONS = {
        "the", "and", "his", "her", "police", "city", "mayor", "gang", "baby", "wife", "son",
        "king", "queen", "mass", "john", "doe", "animal", "kingdom", "eagle", "businessman",
        "god", "auto", "driver", "village", "maya", "raju", "vara", "garu", "mana", "katha",
        "part", "hero", "zero", "gita", "nila", "kala", "pelli", "prema", "target", "story",
    }
    clean_list: List[str] = []
    for raw_n in names:
        clean_n = re.sub(r"[^A-Za-z0-9\- ]", "", str(raw_n or "")).strip()
        if len(clean_n) >= 3 and clean_n.lower() not in _COMMON_INDIC_COLLISIONS and clean_n not in clean_list:
            clean_list.append(clean_n)
    if clean_list:
        tr_list = _translate_google_resilient(clean_list, lang_norm)
        for clean_n, tr_n in zip(clean_list, tr_list):
            if tr_n and tr_n != clean_n and any(ord(c) > 255 for c in tr_n):
                out[tr_n] = clean_n
                if include_suffix_variants and lang_norm == "te" and clean_n.lower().endswith("u") and len(clean_n) >= 4:
                    stem_u = tr_n[:-1] if tr_n.endswith("డు") else tr_n
                    for suf_v in ("డు", "ని", "డిని", "డికి", "డితో", "ను"):
                        out.setdefault(stem_u + suf_v, clean_n)
    return out


def _translate_texts_batch(
    texts: List[str],
    language: str,
    llm_director: Any = None,
    movie_name: str = "",
    lang_mix: str = "natural_mix",
    keep_names: Optional[List[str]] = None,
    male_names: Optional[List[str]] = None,
    female_names: Optional[List[str]] = None,
) -> List[str]:
    """
    Translates crisp English AI scene summaries into natural target narration (e.g. Telugu+English Mix,
    Complete Tinglish, or Pure Native) in 1-to-1 alignment. Leaves names unmasked during translation so
    masculine/feminine verb agreement stays intact, then restores English character spellings cleanly.
    """
    lang_norm = str(language or "en").strip().lower()[:2]
    mix_norm = "pure_native" if str(lang_mix or "").strip().lower() in ("pure", "pure_native", "pure_telugu") else "natural_mix"
    cleaned_inputs = [_clean_english_plot_line(t) or str(t or "").strip() for t in texts]
    if not cleaned_inputs or lang_norm in ("", "en", "au"):
        return cleaned_inputs

    name_restore: Dict[str, str] = {}
    if lang_norm in ("te", "hi", "ta", "ml", "kn") and mix_norm != "pure_native":
        base_names = list(keep_names or []) + [movie_name, "Mumbai", "Dharavi", "Police", "Mayor"]
        name_restore = _build_name_restore_map(base_names, lang_norm)
        # Longer names first so substrings don't collide
        name_restore = dict(sorted(name_restore.items(), key=lambda kv: -len(kv[0])))

    male_set = {m.lower() for m in (male_names or []) if len(m) >= 3}
    female_set = {f.lower() for f in (female_names or []) if len(f) >= 3}

    # Pre-translate all English inputs cleanly in 1-3 resilient batches (avoids HTTP 429 overload)
    tr_pre_cache: Dict[int, str] = {}
    need_tr_idxs: List[int] = []
    need_tr_queries: List[str] = []
    for idx_k, raw_src in enumerate(cleaned_inputs):
        c_src = _simplify_plot_for_narration(raw_src, max_words=32) if sum(1 for c in str(raw_src or "") if ord(c) < 256) >= len(str(raw_src or "")) * 0.8 else re.sub(r"\s+", " ", str(raw_src or "")).strip()
        if c_src and not (lang_norm in ("te", "hi", "ta", "ml", "kn") and sum(1 for c in c_src if ord(c) > 255) >= 4):
            need_tr_idxs.append(idx_k)
            need_tr_queries.append(c_src)
    if need_tr_queries:
        batch_outs = _translate_google_resilient(need_tr_queries, lang_norm)
        for i_k, q_in, b_out in zip(need_tr_idxs, need_tr_queries, batch_outs):
            if b_out and b_out != q_in and any(ord(ch) > 255 for ch in b_out):
                tr_pre_cache[i_k] = b_out

    def _tr_one(idx_txt: Tuple[int, str]) -> Tuple[int, str]:
        i, src = idx_txt
        clean_src = _simplify_plot_for_narration(src, max_words=32) if sum(1 for c in str(src or "") if ord(c) < 256) >= len(str(src or "")) * 0.8 else re.sub(r"\s+", " ", str(src or "")).strip()
        if not clean_src:
            return i, clean_src
        if lang_norm in ("te", "hi", "ta", "ml", "kn") and sum(1 for c in clean_src if ord(c) > 255) >= 4:
            res = _naturalize_indic_conversational(clean_src, language=lang_norm, lang_mix=mix_norm) if mix_norm != "pure_native" else clean_src
            return i, _prepare_tts_pronunciation(res, lang_norm, lang_mix=mix_norm)

        src_low = clean_src.lower()
        src_words = re.findall(r"[a-z]+", src_low)
        lead_stripped = re.sub(
            r"^(?:after|before|while|when|upon|once|in order to|to|meanwhile,|finally,|at home,|in fear,)\s+(?:[^,]+,\s*)?",
            "",
            src_low,
        ).strip()
        lead_words = re.findall(r"[a-z]+", lead_stripped)
        subj_tok = lead_words[0] if lead_words else (src_words[0] if src_words else "")
        src_starts_male = bool(subj_tok in male_set) or bool(re.match(r"^(?:he)\b", lead_stripped))
        src_starts_fem = bool(subj_tok in female_set) or bool(re.match(r"^(?:she)\b", lead_stripped))
        has_fem_subj = src_starts_fem or bool(re.search(r"\bshe\b", src_low))
        has_fem_cue = bool(re.search(r"\b(?:she|herself|girl|daughter|wife|mother|woman)\b", src_low)) or any(fn in src_words for fn in female_set)
        has_male_cue = (
            src_starts_male
            or bool(re.match(r"^(?:he)\b", lead_stripped))
            or bool(re.search(rf"^(?:{re.escape(subj_tok)})\s+[^.,;]*\bhimself\b", lead_stripped))
        )
        # Keep verb gender strictly aligned with the clause's primary subject (male OR female)
        enforce_masc = (src_starts_male or has_male_cue) and not has_fem_subj and not (subj_tok and subj_tok in female_set)
        enforce_fem = src_starts_fem and not (subj_tok and subj_tok in male_set) and not enforce_masc

        for _attempt in range(2):
            try:
                out = ""
                paren_tag = ""
                if _attempt == 0 and i in tr_pre_cache:
                    out = tr_pre_cache[i]
                else:
                    query_txt = clean_src
                    if _attempt == 1:
                        m_par = re.search(r"\s*(\([^)]{2,40}\))", clean_src)
                        if m_par:
                            paren_tag = m_par.group(1)
                            query_txt = re.sub(r"\s*\([^)]{2,40}\)", "", clean_src).strip()
                    cand_b = _translate_google_resilient([query_txt], lang_norm)
                    out = cand_b[0] if cand_b else ""
                if paren_tag and out:
                    first_tok = query_txt.split()[0] if query_txt.split() else ""
                    if first_tok and first_tok in out:
                        out = out.replace(first_tok, f"{first_tok} {paren_tag}", 1)
                if out and lang_norm in ("te", "hi", "ta", "ml", "kn") and not any(ord(ch) > 255 for ch in out):
                    time.sleep(0.25)
                    continue
                if out:
                    if lang_norm == "te" and enforce_masc:
                        for fem_v, masc_v in (
                            ("చేస్తుంది", "చేస్తాడు"), ("చేసింది", "చేశాడు"),
                            ("వస్తుంది", "వస్తాడు"), ("వచ్చింది", "వచ్చాడు"),
                            ("వెళుతుంది", "వెళతాడు"), ("వెళ్తుంది", "వెళ్తాడు"), ("వెళ్ళింది", "వెళ్ళాడు"),
                            ("ప్రారంభిస్తుంది", "ప్రారంభిస్తాడు"), ("ప్రారంభించింది", "ప్రారంభించాడు"),
                            ("వెల్లడిస్తుంది", "వెల్లడిస్తాడు"), ("వెల్లడించింది", "వెల్లడించాడు"),
                            ("బయటపెడుతుంది", "బయటపెడతాడు"), ("బయటపెట్టింది", "బయటపెట్టాడు"),
                            ("నటిస్తుంది", "నటిస్తాడు"), ("నటించింది", "నటించాడు"),
                            ("బెదిరిస్తుంది", "బెదిరిస్తాడు"), ("బెదిరించింది", "బెదిరించాడు"),
                            ("తెలుసుకుంటుంది", "తెలుసుకుంటాడు"), ("తెలుసుకుంది", "తెలుసుకున్నాడు"),
                            ("నియమిస్తుంది", "నియమిస్తాడు"), ("నియమించింది", "నియమించాడు"),
                            ("అడుగుతుంది", "అడుగుతాడు"), ("అడిగింది", "అడిగాడు"),
                            ("రక్షిస్తుంది", "రక్షిస్తాడు"), ("రక్షించింది", "రక్షించాడు"),
                            ("ప్రయత్నిస్తుంది", "ప్రయత్నిస్తాడు"), ("ప్రయత్నించింది", "ప్రయత్నించాడు"),
                            ("అంగీకరిస్తుంది", "అంగీకరిస్తాడు"), ("అంగీకరించింది", "అంగీకరించాడు"),
                            ("నిర్ణయిస్తుంది", "నిర్ణయిస్తాడు"), ("నిర్ణయించింది", "నిర్ణయించాడు"),
                            ("నియంత్రిస్తుంది", "నియంత్రిస్తాడు"), ("నియంత్రించింది", "నియంత్రించాడు"),
                            ("చూపుతుంది", "చూపుతాడు"), ("చూపింది", "చూపాడు"),
                            ("చేరుతుంది", "చేరుతాడు"), ("పట్టుకుంటుంది", "పట్టుకుంటాడు"),
                            ("వదులుతుంది", "వదులుతాడు"), ("మారుతుంది", "మారుతాడు"),
                        ):
                            out = out.replace(fem_v, masc_v)
                    if lang_norm == "te" and enforce_fem:
                        for masc_v, fem_v in (
                            ("చేస్తాడు", "చేస్తుంది"), ("చేశాడు", "చేసింది"),
                            ("వస్తాడు", "వస్తుంది"), ("వచ్చాడు", "వచ్చింది"),
                            ("ఇస్తాడు", "ఇస్తుంది"), ("ఇచ్చాడు", "ఇచ్చింది"),
                            ("చెప్తాడు", "చెప్తుంది"), ("చెప్పాడు", "చెప్పింది"),
                            ("అవుతాడు", "అవుతుంది"), ("అయ్యాడు", "అయింది"),
                            ("ఉంటాడు", "ఉంటుంది"), ("పెడతాడు", "పెడుతుంది"), ("పెట్టాడు", "పెట్టింది"),
                            ("వెళ్ళాడు", "వెళ్ళింది"), ("వెళ్తాడు", "వెళ్తుంది"),
                            ("చూశాడు", "చూసింది"), ("చూస్తాడు", "చూస్తుంది"),
                            ("తెలుసుకున్నాడు", "తెలుసుకుంది"),
                        ):
                            out = out.replace(masc_v, fem_v)
                    if lang_norm == "te" and not re.search(r"\b(?:kill|killed|murder|murdered|dead|death|die|died|slay)\b", src_low):
                        out = out.replace("చంపేశాడు", "గాయపరిచాడు").replace("చంపాడు", "గాయపరిచాడు")
                    if name_restore:
                        for nat_k, eng_v in name_restore.items():
                            # Match whole native name (optionally followed by Telugu vowel/case suffix), never inside unrelated native words like 'వరకు'
                            out = re.sub(
                                rf"(?<![\u0900-\u0d7f]){re.escape(nat_k)}(?=(?:\u0c3e|\u0c28\u0c3f|\u0c28\u0c41|\u0c15\u0c3f|\u0c15\u0c41|\u0c24\u0c4b|\u0c32\u0c4b|\u0c2a\u0c48)?(?:[^A-Za-z\u0900-\u0d7f]|$))",
                                eng_v,
                                out,
                            )
                    if lang_norm in ("te", "hi", "ta", "ml", "kn"):
                        out = _naturalize_indic_conversational(out, language=lang_norm, lang_mix=mix_norm)
                    if lang_norm == "te" and not any("\u0c00" <= ch <= "\u0c7f" for ch in out):
                        out = f"{out.rstrip('.!?')} ఆఫీసర్ గా పని చేస్తాడు."
                    elif lang_norm == "te" and out.rstrip(".!?").endswith(("Railway Police", "honest", "officer")):
                        out = f"{out.rstrip('.!?')} ఆఫీసర్."
                    return i, _prepare_tts_pronunciation(out, lang_norm, lang_mix=mix_norm)
            except Exception:
                time.sleep(0.35)
        # Never use Qwen2.5-1.5B for raw Telugu script generation (it hallucinates unreadable syllables);
        # fall back cleanly to the grounded conversational English line if offline.
        return i, _prepare_tts_pronunciation(clean_src, lang_norm, lang_mix=mix_norm)

    out_list = list(cleaned_inputs)
    workers = max(1, min(2, len(cleaned_inputs)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, res_txt in pool.map(_tr_one, list(enumerate(cleaned_inputs))):
            out_list[i] = res_txt
    return out_list


def _auto_pick_visual_shot(
    cap: Optional[cv2.VideoCapture],
    yunet: Any,
    yolo: Any,
    sub_cues: List[Tuple[float, float, str]],
    duration_sec: float,
    use_yolo: bool = True,
) -> Tuple[float, float, str]:
    """
    Inspects candidate frames at dramatic dialogue timestamps within a chapter window,
    rejects ads/censor slates/dark/blank shots, detects subjects via YuNet + YOLOv8n, and selects both
    the best scene timestamp and the optimal framing mode (`two_speaker_cut`, `track_pan`, `scene_wide`).
    """
    clean_cues = [c for c in sub_cues if not is_ad_or_bumper_text(c[2])] or sub_cues
    if not clean_cues:
        return 0.0, 6.0, "scene_wide"
    mid_cue = clean_cues[len(clean_cues) // 2]
    best_s, best_e, best_mode = max(0.0, mid_cue[0] - 2.0), min(duration_sec, mid_cue[1] + 5.0), "scene_wide"
    if cap is None or not cap.isOpened():
        return best_s, best_e, best_mode

    tension_words = ("monster", "alien", "shoot", "gun", "dead", "kill", "blood", "run", "ship", "baby", "trap", "help")
    ranked = sorted(
        clean_cues,
        key=lambda c: sum(2 for w in tension_words if w in c[2].lower()) + min(2.0, len(c[2]) * 0.03),
        reverse=True,
    )[:3]

    best_score = -1.0
    best_vis_ctx = "clear scene"
    for c in ranked:
        t_probe = max(0.0, min(duration_sec - 4.0, c[0]))
        cap.set(cv2.CAP_PROP_POS_MSEC, t_probe * 1000.0)
        ret1, f1 = cap.read()
        if not ret1 or f1 is None or is_ad_or_bumper_frame(f1):
            continue
        gray1 = cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
        luma = float(gray1.mean())
        std = float(gray1.std())
        if luma < 22.0 or std < 12.0:
            continue

        cap.set(cv2.CAP_PROP_POS_MSEC, min(duration_sec - 1.0, t_probe + 0.8) * 1000.0)
        ret2, f2 = cap.read()
        mot = 0.0
        if ret2 and f2 is not None:
            mot = float(cv2.absdiff(gray1, cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY)).mean())

        h, w = f1.shape[:2]
        cands: List[Tuple[float, float, float]] = []
        if yunet is not None:
            try:
                det_w = min(w, 480)
                det_h = max(64, int(round(h * (det_w / float(max(1, w))))))
                det_f = cv2.resize(f1, (det_w, det_h), interpolation=cv2.INTER_AREA) if w > 480 else f1
                yunet.setInputSize((det_w, det_h))
                _, faces = yunet.detect(det_f)
                if faces is not None:
                    for fc in faces:
                        cands.append(((float(fc[0]) + float(fc[2]) * 0.5) / det_w, (float(fc[2]) * float(fc[3])) / max(1, det_w * det_h), float(fc[14])))
            except Exception:
                pass
        if use_yolo and not cands and yolo is not None:
            try:
                preds = yolo.predict(f1, classes=[0], conf=0.30, imgsz=320, verbose=False)
                if preds and preds[0].boxes is not None:
                    for box, conf in zip(preds[0].boxes.xyxy.cpu().numpy(), preds[0].boxes.conf.cpu().numpy()):
                        cx = ((float(box[0]) + float(box[2])) * 0.5) / w
                        area = ((float(box[2]) - float(box[0])) * (float(box[3]) - float(box[1]))) / max(1, w * h)
                        cands.append((cx, area, float(conf)))
            except Exception:
                pass

        mode = "scene_wide"
        subject_bonus = 0.0
        if len(cands) >= 2:
            xs = sorted(d[0] for d in cands)
            if (xs[-1] - xs[0]) >= 0.24:
                mode = "two_speaker_cut"
                subject_bonus = 24.0
        elif len(cands) == 1 or mot >= 6.5:
            mode = "track_pan"
            subject_bonus = 18.0

        vis_score = min(85.0, luma * 0.65) + min(45.0, std * 0.8) + min(25.0, mot * 1.2) + subject_bonus
        if vis_score > best_score:
            best_score = vis_score
            best_s = max(0.0, t_probe - 0.5)
            best_e = min(duration_sec, t_probe + 8.5)
            best_mode = mode
            mood = "dark tense setting" if luma < 72.0 else ("bright daylight setting" if luma > 135.0 else "dramatic indoor scene")
            act = "high-energy chase/action" if mot >= 9.0 else ("two-character confrontation" if len(cands) >= 2 else ("intense close reaction" if cands else "wide story reveal"))
            best_vis_ctx = f"{mood}, {act}"

    # Ensure the chosen scene start never walks back into an ad/censor slate or black bumper
    if cap is not None and cap.isOpened():
        probe_s = best_s
        while probe_s < max(best_s + 0.1, best_e - 1.5):
            cap.set(cv2.CAP_PROP_POS_MSEC, probe_s * 1000.0)
            ok_s, fr_s = cap.read()
            if ok_s and fr_s is not None and not is_ad_or_bumper_frame(fr_s):
                best_s = probe_s
                break
            probe_s += 0.5
    return best_s, best_e, best_mode


_STORY_PROP_CLASSES = {
    1: "bicycle", 2: "car", 3: "motorcycle", 4: "airplane", 5: "bus", 6: "train", 7: "truck",
    8: "boat", 16: "dog", 17: "horse", 24: "backpack", 27: "tie", 28: "suitcase",
    43: "knife", 62: "tv", 63: "laptop", 67: "cell phone",
}


def _describe_chapter_visual(
    cap: Optional[cv2.VideoCapture],
    ts: float,
    auto_mode: str,
    yunet: Any = None,
    yolo: Any = None,
    use_yolo: bool = True,
) -> Tuple[str, str]:
    """
    Inspects actual chapter frames via OpenCV luminance/motion, YuNet face detection, and YOLOv8n objects
    to produce BOTH a concise visual observation tag for LLM grounding AND a pixel-grounded fallback sentence.
    """
    if cap is None or not cap.isOpened():
        return "dramatic story moment", "Tension deepens as events push the characters into a harder spot."
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(ts)) * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None:
            return "dramatic story moment", "Tension deepens as events push the characters into a harder spot."

        gray1 = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        luma = float(gray1.mean())
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(ts) + 0.7) * 1000.0)
        ok2, fr2 = cap.read()
        mot = float(cv2.absdiff(gray1, cv2.cvtColor(fr2, cv2.COLOR_BGR2GRAY)).mean()) if (ok2 and fr2 is not None) else 4.0

        h, w = fr.shape[:2]
        n_faces = 0
        if yunet is not None:
            try:
                dw = min(w, 480)
                dh = max(64, int(round(h * (dw / float(max(1, w))))))
                df = cv2.resize(fr, (dw, dh), interpolation=cv2.INTER_AREA) if w > 480 else fr
                yunet.setInputSize((dw, dh))
                _, faces = yunet.detect(df)
                if faces is not None:
                    n_faces = len(faces)
            except Exception:
                pass

        n_people = n_faces
        props: List[str] = []
        if use_yolo and yolo is not None:
            try:
                cls_ids = [0] + list(_STORY_PROP_CLASSES.keys())
                preds = yolo.predict(fr, classes=cls_ids, conf=0.32, imgsz=320, verbose=False)
                if preds and preds[0].boxes is not None:
                    det_people = 0
                    for cid in preds[0].boxes.cls.cpu().numpy().tolist():
                        cid_i = int(cid)
                        if cid_i == 0:
                            det_people += 1
                        elif cid_i in _STORY_PROP_CLASSES:
                            pname = _STORY_PROP_CLASSES[cid_i]
                            if pname not in props:
                                props.append(pname)
                    n_people = max(n_faces, det_people)
            except Exception:
                pass

        subj = f"{n_people} characters" if n_people >= 2 else ("1 character" if n_people == 1 else "scene")
        pace = "high-stakes confrontation" if mot >= 10.0 else ("fast movement" if mot >= 4.5 else "tense exchange")
        prop_txt = f" around a {props[0]}" if props else ""
        vis_tag = f"{subj}, {pace}{prop_txt}"

        # Never fabricate plot/narration lines from YOLO object/person counts ("Two rivals", "Multiple characters collect")
        return vis_tag, ""
    except Exception:
        return "dramatic story moment", ""


def _align_story_beats_to_windows(
    story_beats: List[str],
    cand_specs: List[Dict[str, Any]],
    num_out: int,
    part: int = 1,
    num_parts: int = 2,
    char_names: Optional[List[str]] = None,
) -> List[int]:
    """
    Monotonic Dynamic Programming aligner pairing chronological Story Beats cleanly against
    actual candidate movie video windows (using spoken dialogue + VLM visual action tokens +
    gentle timeline prior) so songs/interludes are skipped and narration stays synced to footage.
    """
    K = len(cand_specs)
    N = max(1, min(num_out, K))
    if not story_beats or K <= N:
        if K <= 1:
            return [0]
        return [min(K - 1, int(round(i * (K - 1) / float(max(1, N - 1))))) for i in range(N)]

    total_sb = len(story_beats)
    if part == 1 and num_parts >= 2 and total_sb >= 6:
        sb_pool = story_beats[: max(3, int(round(total_sb * 0.70)))]
    elif part >= 2 and num_parts >= 2 and total_sb >= 6:
        sb_pool = story_beats[max(0, int(round(total_sb * 0.50))) :]
    else:
        sb_pool = list(story_beats)
    M = len(sb_pool)

    # Sample target storyline beats corresponding to output indices 0..N-1
    target_sb = [sb_pool[min(M - 1, int(round(i * (M - 1) / float(max(1, N - 1)))))] for i in range(N)]
    stop_t = {"the", "and", "with", "that", "this", "from", "into", "for", "his", "her", "their", "they", "then", "when", "after", "before", "where", "while", "who", "whom", "which", "have", "has", "had", "was", "were", "are"}
    char_lows = {c.lower() for c in (char_names or []) if len(c) >= 3}

    def _toks(txt: str) -> set[str]:
        return {w for w in re.findall(r"[a-z]{3,}", (txt or "").lower()) if w not in stop_t}

    sb_toks = [_toks(s) for s in target_sb]
    win_toks = [_toks(f"{sp.get('spoken_clues', '')} {sp.get('vlm_desc', '')} {sp.get('vis_yolo', '')}") for sp in cand_specs]

    # Action / confrontation match score matrix score[i][j]
    neg_inf = -1e9
    dp = [[neg_inf] * K for _ in range(N)]
    parent = [[-1] * K for _ in range(N)]

    def _pair_score(i: int, j: int) -> float:
        sb_l = target_sb[i].lower()
        st = sb_toks[i]
        wt = win_toks[j]
        overlap = len(st & wt)
        char_hits = sum(1.5 for cn in char_lows if cn in sb_l and cn in wt)
        sp_j = cand_specs[j]
        # Match dialogue drama / action energy
        action_hit = 0.0
        if any(k in sb_l for k in ("fight", "attack", "kill", "chase", "shoot", "bomb", "explod", "assass", "rob")) and ("chase" in (sp_j.get("vis_yolo") or "") or "crowd" in (sp_j.get("vis_yolo") or "") or "action" in (sp_j.get("vlm_desc") or "").lower()):
            action_hit += 0.65
        if any(k in sb_l for k in ("talk", "meet", "tell", "ask", "warn", "promi", "blackmail", "confess", "arrest", "request")) and sp_j.get("auto_mode") == "two_speaker_cut":
            action_hit += 0.55
        # Soft chronological prior centered on i/(N-1) vs j/(K-1)
        f_i = i / float(max(1, N - 1))
        f_j = j / float(max(1, K - 1))
        prior = 0.90 * math.exp(-((f_i - f_j) ** 2) / 0.09)
        return overlap * 0.85 + char_hits + action_hit + prior

    for j in range(K - N + 1):
        dp[0][j] = _pair_score(0, j)

    for i in range(1, N):
        max_j = K - (N - i)
        for j in range(i, max_j + 1):
            sc = _pair_score(i, j)
            best_prev = neg_inf
            best_pj = -1
            # Limit lookback step cleanly so alignment covers the timeline without clumping
            min_pj = max(i - 1, j - max(4, (K // max(1, N)) * 3))
            for pj in range(min_pj, j):
                val = dp[i - 1][pj] + sc
                if val > best_prev:
                    best_prev = val
                    best_pj = pj
            dp[i][j] = best_prev
            parent[i][j] = best_pj

    best_end_j = max(range(N - 1, K), key=lambda j: dp[N - 1][j])
    chosen = [0] * N
    cur_j = best_end_j
    for i in range(N - 1, -1, -1):
        chosen[i] = cur_j
        cur_j = parent[i][cur_j]
    return chosen


def generate_recap_beat_plan_from_cues(
    cues: List[Tuple[float, float, str]],
    duration_sec: float,
    movie_name: str,
    industry: str = "South Korea",
    release_year: str = "2026",
    title_hit: Optional[Dict[str, Any]] = None,
    language: str = "te",
    part: int = 1,
    num_parts: int = 2,
    target_duration: float = 265.0,
    llm_director: Any = None,
    video_path: Optional[str] = None,
    script_tone: str = "viral_hook",
    lang_mix: str = "natural_mix",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    story_info: Optional[Dict[str, Any]] = None,
    script_style: str = "native",
    poster_path: str = "",
) -> List[RecapBeat]:
    """
    Hybrid Story-Browser + Video-Scene Bifurcation Director:
    Combines external film/TV storyline & character roles (`story_browser`) with
    monotonic DP scene alignment (SmolVLM + YuNet + YOLOv8n + filtered dialogue)
    to craft gripping, non-repetitive storytelling narration synced to footage.
    """
    from .story_browser import allocate_story_slices_for_chapters, browse_story_knowledge, clean_movie_title

    cleaned_title, inferred_yr = clean_movie_title(movie_name)
    if cleaned_title:
        movie_name = cleaned_title
    if not str(release_year or "").strip() and inferred_yr:
        release_year = inferred_yr
    if story_info is None:
        try:
            story_info = browse_story_knowledge(movie_name, release_year=release_year, industry=industry)
        except Exception:
            story_info = {"found": False, "story_beats": [], "characters": [], "cast": [], "cast_summary": "", "opening_premise": ""}
    has_ready_llm = bool(
        llm_director is not None
        and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False))
    )
    # Deduplicate repetitive dialogue, song lyrics, and noisy filler cues
    _filler_re = re.compile(r"^(?:yes|no|yeah|ok|okay|hello|hi|hey|please|sorry|thank you|thanks|madam|sir|hm+|uh+|ah+|what|why|la+|na+|oh+)[.!?, ]*$", re.IGNORECASE)
    _dialogue_quote_re = re.compile(r"\b(?:i|i'm|i'll|we|we're|our|you|your|you're|my|mine|me|nuvvu|nenu|meeru|manam|mee|naa|please|sir|madam)\b", re.IGNORECASE)
    _song_re = re.compile(r"(?:♪|\b(?:la\s+la|oh\s+oh|na\s+na|hey\s+hey|baby\s+baby)\b)", re.IGNORECASE)
    filtered_cues: List[Tuple[float, float, str]] = []
    prev_toks: set[str] = set()
    seen_cue_text: set[str] = set()
    for cs, ce, ctxt in (cues or []):
        clean_t = re.sub(r"\s+", " ", str(ctxt or "")).strip()
        # ASR can emit emoji/music glyphs as speech tokens. Strip symbol and
        # pictograph categories before they reach scene prompts or narration.
        import unicodedata
        clean_t = "".join(ch for ch in clean_t if unicodedata.category(ch) not in ("So", "Sk"))
        clean_t = re.sub(r"\s+", " ", clean_t).strip()
        if not clean_t or is_ad_or_bumper_text(clean_t) or _filler_re.match(clean_t) or _song_re.search(clean_t) or _dialogue_quote_re.search(clean_t):
            continue
        cue_sig = re.sub(r"[^a-z0-9\u0c00-\u0c7f\u0900-\u097f]+", "", clean_t.lower())
        if cue_sig and cue_sig in seen_cue_text:
            continue
        toks = {w for w in re.findall(r"[a-z0-9\u0c00-\u0c7f\u0900-\u097f\u0b80-\u0bff]+", clean_t.lower()) if len(w) > 2}
        if prev_toks and toks and (len(toks & prev_toks) / float(max(1, len(toks | prev_toks)))) >= 0.72:
            continue
        filtered_cues.append((cs, ce, clean_t))
        if cue_sig:
            seen_cue_text.add(cue_sig)
        if toks:
            prev_toks = toks
    cues = filtered_cues
    if not cues:
        # Silent or music-only video fallback: slice chronological visual scene windows cleanly
        safe_dur = max(6.0, float(duration_sec or 30.0))
        seg_n = max(3, min(16, int(safe_dur / 4.0)))
        seg_w = safe_dur / seg_n
        cues = [(round(k * seg_w, 2), round((k + 1) * seg_w, 2), f"Opening confrontation and key turning point #{k + 1} in {movie_name}") for k in range(seg_n)]

    if cues:
        cues = sorted(cues, key=lambda c: float(c[0]))
    end_guard = max(duration_sec * 0.92, duration_sec - 60.0) if duration_sec > 120.0 else duration_sec
    part1_end = min(end_guard, duration_sec * (0.66 if num_parts >= 2 else 0.96))
    # Always start chronologically near 0:00 (NEVER let late subtitle cues push start_t past end_t and walk backwards!)
    early_cue_t = float(cues[0][0]) if cues else 0.0
    if part == 1 or num_parts <= 1:
        base_start = 10.0 if duration_sec > 180.0 else 0.0
        start_t = max(base_start, early_cue_t) if early_cue_t <= max(30.0, duration_sec * 0.08) else base_start
        end_t = max(start_t + max(30.0, duration_sec * 0.12), part1_end)
    else:
        start_t = max(duration_sec * 0.48, min(end_guard - 60.0, part1_end))
        end_t = max(start_t + max(30.0, duration_sec * 0.12), end_guard)

    # Look for highest-tension twist cue around 58%-70% of full movie for Part 1 ending
    twist_kws = ("alien", "spaceship", "trap", "baby", "secret", "monster", "dead", "kill", "truth", "run")
    if part == 1 and num_parts >= 2 and duration_sec > 90.0:
        cand_cues = [c for c in cues if duration_sec * 0.56 <= c[0] <= duration_sec * 0.70]
        if cand_cues:
            best_c = max(cand_cues, key=lambda c: sum(2 for k in twist_kws if k in c[2].lower()) + len(c[2]) * 0.02)
            end_t = max(start_t + max(30.0, duration_sec * 0.15), min(end_guard, best_c[1] + 25.0))

    min_beats = 4 if target_duration < 45 else max(12, int(round(max(45.0, float(target_duration or 240.0)) / 6.0)) + 2)
    num_beats = max(min_beats, min(160, int(round(float(target_duration or 240.0) / 5.8)) + 3))
    if duration_sec < 90.0:
        num_beats = min(num_beats, max(4, int(duration_sec / 3.5) + 2))
    step = (end_t - start_t) / float(max(1, num_beats - 2))
    beats: List[RecapBeat] = []

    hw = HardwareOptimizer.get_hardware_profile()
    use_yolo = bool(hw.get("use_yolo", True))
    cap = cv2.VideoCapture(video_path) if (video_path and os.path.exists(video_path)) else None
    yunet = _get_yunet_detector() if cap is not None else None
    yolo = _get_yolo_person_detector() if (cap is not None and use_yolo) else None

    if title_hit and float(title_hit.get("start", 0.0)) <= min(duration_sec * 0.20, 900.0):
        title_s, title_e = float(title_hit["start"]), float(title_hit["end"])
    else:
        # Locate clean opening shot at very start of movie (0:02 - 0:45) strictly BEFORE Beat 2!
        t_open = 2.0 if duration_sec > 30.0 else 0.0
        title_s, title_e = t_open, min(duration_sec, t_open + 5.0)
        if cap is not None and cap.isOpened():
            for probe_off in range(0, 44, 4):
                p_t = min(max(0.0, duration_sec - 5.0), t_open + probe_off)
                cap.set(cv2.CAP_PROP_POS_MSEC, p_t * 1000.0)
                ok_p, fr_p = cap.read()
                if ok_p and fr_p is not None and not is_ad_or_bumper_frame(fr_p):
                    title_s, title_e = p_t, min(duration_sec, p_t + 5.5)
                    break
    # Ensure chapter scanning starts strictly AFTER title card so Scene 2 >= Scene 1
    if duration_sec > 120.0:
        start_t = max(start_t, min(duration_sec * 0.25, title_e + 1.0))
        end_t = max(start_t + max(30.0, duration_sec * 0.12), end_t)

    mix_norm = "pure_native" if str(lang_mix or "").strip().lower() in ("pure", "pure_native", "pure_telugu") else "natural_mix"
    use_romanized = (str(script_style or "").strip().lower() == "romanized") or (str(lang_mix or "").strip().lower() == "tinglish")
    yr_str = str(release_year or "").strip()
    ind_str = str(industry or "").strip()
    ind_pure = _prepare_tts_pronunciation(ind_str, language, lang_mix="pure_native")
    en_meta = " ".join(x for x in [yr_str, ind_str] if x)
    en_prefix = f"{en_meta} film " if en_meta else "movie "
    if language == "te" and mix_norm == "natural_mix":
        yr_tag = f"{yr_str} లో " if yr_str else ""
        ind_tag = f"{ind_str} నుండి వచ్చిన " if ind_str else ""
        intro_base = f"ఈరోజు మనం చూడబోయే {yr_tag}{ind_tag}movie, {movie_name}."
    elif language == "te":
        yr_tag = f"{yr_str} లో " if yr_str else ""
        ind_tag = f"{ind_pure} నుండి వచ్చిన " if ind_pure else ""
        intro_base = f"ఈరోజు మనం చెప్పుకోబోతున్న {yr_tag}{ind_tag}సినిమా కథ, {movie_name}."
    elif language == "hi" and mix_norm == "natural_mix":
        intro_base = f"आज हम देखने वाले हैं {en_meta} की जबरदस्त movie story, {movie_name}."
    elif language == "hi":
        intro_base = f"आज हम सुनाने जा रहे हैं {en_meta} फिल्म की कहानी, {movie_name}."
    elif language == "ta" and mix_norm == "natural_mix":
        intro_base = f"இன்னைக்கு நம்ம பார்க்கப் போற {en_meta} movie story, {movie_name}."
    elif language == "ta":
        intro_base = f"இன்று நாம் பார்க்கப்போகும் திரைப்பட கதை, {movie_name}."
    elif language == "ml" and mix_norm == "natural_mix":
        intro_base = f"ഇന്ന് നമ്മൾ കാണാൻ പോകുന്ന {en_meta} movie story, {movie_name}."
    elif language == "ml":
        intro_base = f"ഇന്ന് നമ്മൾ പറയാൻ പോകുന്ന സിനിമയുടെ കഥ, {movie_name}."
    elif language == "kn" and mix_norm == "natural_mix":
        intro_base = f"ಇವತ್ತು ನಾವು ನೋಡೋ {en_meta} movie story, {movie_name}."
    elif language == "kn":
        intro_base = f"ಇಂದು ನಾವು ಹೇಳబోతున్న {movie_name} ಚಿತ್ರದ ಕಥೆ."
    else:
        intro_base = f"Today we dive into the story of {en_prefix}{movie_name}."

    # Build a Claude-style viral cold-open curiosity hook grounded to central dilemma/conflict (so Scene 1 != Scene 2!)
    intro_hook_en = ""
    story_beats_hook = list((story_info or {}).get("story_beats") or [])
    raw_premise = " ".join(str(b) for b in story_beats_hook[:3]).strip()
    if not raw_premise:
        raw_premise = str((story_info or {}).get("opening_premise") or "").strip()
    story_chars = list((story_info or {}).get("characters") or [])
    if raw_premise and has_ready_llm:
        raw_hk = _llm_chat_generate(
            llm_director,
            (
                f"Write a gripping 2-sentence YouTube movie-recap viral cold-open hook (18-26 words total) for '{story_info.get('title_resolved') or movie_name}'. "
                "Start with the hero's REAL job/conflict and urgent dilemma from the facts given to hook viewers immediately. "
                "Keep every character's real job and name 100% accurate, NEVER swap roles or spoil the ending."
            ),
            raw_premise[:520],
            max_tokens=80,
        )
        if raw_hk:
            hk_sents = [s.strip() for s in _SENT_SPLIT_RE.split(raw_hk) if s.strip()][:2]
            cand_hk = _simplify_plot_for_narration(_clean_english_plot_line(" ".join(hk_sents)), max_words=32)
            prem_toks = {w for w in re.findall(r"[a-z]{3,}", raw_premise.lower()) if w not in ("the", "and", "his", "her", "with")}
            hk_toks = {w for w in re.findall(r"[a-z]{3,}", cand_hk.lower()) if w not in ("the", "and", "his", "her", "with")}
            bad_inv = any(w in cand_hk.lower() for w in ("empire", "loyalty", "devotion", "happy union", "secret agent", "king", "traitor", "kingdom", "throne"))
            bad_geo = any(g in cand_hk.lower() and g not in raw_premise.lower() for g in ("village", "small village", "rural", "town"))
            bad_save = ("save" in cand_hk.lower() and "money" in raw_premise.lower() and "money" not in cand_hk.lower())
            bad_flip = any(w in raw_premise.lower() for w in ("never", "respect", "loves", "dotes")) and any(w in cand_hk.lower() for w in ("disrespect", "betray", "disappoint", "ignores", "hates"))
            if not bad_inv and not bad_geo and not bad_save and not bad_flip and len(cand_hk.split()) >= 8 and not cand_hk.rstrip().endswith("?") and len(prem_toks & hk_toks) >= 2:
                intro_hook_en = cand_hk
        if not intro_hook_en:
            premise_first = _simplify_plot_for_narration(_SENT_SPLIT_RE.split(raw_premise)[0], max_words=24)
            if len(premise_first.split()) >= 6 and not premise_first.rstrip().endswith("?"):
                intro_hook_en = f"{premise_first.rstrip('.!?')}, and that is when the real trouble starts."
    char_glossary = ", ".join(story_chars[:6])
    cast_summary = str((story_info or {}).get("cast_summary") or "").strip()
    if cast_summary and len(char_glossary) < 180:
        char_glossary = f"{char_glossary} | Cast: {cast_summary[:220]}".strip(" |")
    name_restore_intro = _build_name_restore_map(story_chars, language[:2], include_suffix_variants=False) if language == "te" else {}
    eng_to_te_intro = {v: k for k, v in name_restore_intro.items()}
    if intro_hook_en:
        hook_loc = _translate_texts_batch([intro_hook_en], language=language, llm_director=llm_director, movie_name=movie_name, lang_mix=mix_norm, keep_names=story_chars)[0]
        intro_raw = hook_loc
    else:
        intro_raw = intro_base
    intro_tts = _to_telugu_tts_phonetic(intro_raw, eng_to_te_intro) if language == "te" else _prepare_tts_pronunciation(intro_raw, language=language, lang_mix=mix_norm)
    intro_disp = _transliterate_indic_to_roman(intro_raw, language=language) if (use_romanized and language != "en") else _prepare_tts_pronunciation(intro_raw, language=language, lang_mix=mix_norm)
    beats.append(RecapBeat(
        index=1,
        narration=intro_disp,
        tts_narration=(intro_tts if intro_disp != intro_tts else ""),
        scene_start=title_s,
        scene_end=title_e,
        shot_mode="title_wide",
        is_title_card=True,
        chapter_label="Title Card & Hook",
        poster_path=(poster_path if (not title_hit and poster_path) else ""),
    ))

    # 1. Sample candidate video windows across the arc, inspect visuals + VLM, then DP-align to Story Beats!
    from .scene_vision import describe_keyframes_batch, extract_clean_chapter_frame

    total_chaps = max(1, num_beats - 2)
    story_beats_list = list((story_info or {}).get("story_beats") or [])
    has_story_beats = bool(story_info and story_info.get("found") and len(story_beats_list) >= 3)
    pre_non_empty: Optional[List[Dict[str, str]]] = None
    min_needed_chaps = max(6, min(145, int(round(max(45.0, float(target_duration or 240.0)) / 6.0)) + 2))
    if has_story_beats:
        if total_chaps < min_needed_chaps and duration_sec > 180.0:
            total_chaps = min_needed_chaps
        pre_alloc = allocate_story_slices_for_chapters(story_info or {}, total_chaps, part=part, num_parts=num_parts)
        non_empty = [a for a in pre_alloc if a.get("plot")]
        real_plot_cnt = len(non_empty)
        # Keep `total_chaps >= min_needed_chaps` so 4-min (240s) and 10-min (600s) targets NEVER collapse to 2m!
        if real_plot_cnt >= min_needed_chaps and total_chaps > real_plot_cnt and float(target_duration or 240.0) <= real_plot_cnt * 7.0:
            total_chaps = max(min_needed_chaps, real_plot_cnt)
            pre_non_empty = non_empty
    elif duration_sec > 180.0 and total_chaps < min_needed_chaps:
        total_chaps = min_needed_chaps
    cand_count = max(total_chaps, min(155, int(round(total_chaps * 1.25)))) if has_story_beats else min(155, int(round(total_chaps * 1.2)))
    cand_step = (end_t - start_t) / float(max(1, cand_count))

    cand_specs: List[Dict[str, Any]] = []
    cand_frames: List[Optional[Any]] = []
    used_cue_sigs: set[str] = set()
    non_generic_cues = [
        c for c in cues
        if "crucial visual confrontation" not in c[2].lower() and "key turning point" not in c[2].lower()
    ]
    for c_idx in range(cand_count):
        w0 = start_t + c_idx * cand_step
        w1 = w0 + cand_step
        sub_cues = [c for c in non_generic_cues if w0 <= c[0] < w1]
        if not sub_cues:
            pts = np.linspace(min(duration_sec - 8.0, w0 + 1.0), min(duration_sec - 4.0, max(w0 + 2.0, w1 - 4.0)), 4)
            sub_cues = [(float(pt), min(duration_sec, float(pt) + 7.5), "") for pt in pts]
        scene_s, scene_e, auto_mode = _auto_pick_visual_shot(cap, yunet, yolo, sub_cues, duration_sec, use_yolo=use_yolo)
        # Keep every candidate window monotonically non-decreasing inside [w0, duration_sec] and after title card
        min_floor = max(title_e + 1.0, (cand_specs[-1]["scene_s"] + 2.0) if cand_specs else w0)
        if scene_s < min_floor:
            span_old = max(4.0, scene_e - scene_s)
            scene_s = min(max(0.0, duration_sec - 5.0), max(w0, min_floor))
            scene_e = min(duration_sec, scene_s + span_old)
        mid_ts = (scene_s + scene_e) * 0.5
        vis_ctx, vis_px_fallback = _describe_chapter_visual(cap, mid_ts, auto_mode, yunet=yunet, yolo=yolo, use_yolo=use_yolo)
        kf_img = extract_clean_chapter_frame(cap, mid_ts, duration_sec)
        cand_frames.append(kf_img)

        scene_cues = [c for c in sub_cues if c[2] and (scene_s - 12.0) <= c[0] <= (scene_e + 12.0)] or [c for c in sub_cues if c[2]]
        cleaned_cues: List[str] = []
        for c in scene_cues:
            cl = _clean_english_plot_line(c[2]) or c[2]
            if not cl or len(cl) < 12 or "|" in cl or cl.startswith(("–", "-", "¿")):
                continue
            csig = re.sub(r"[^a-z0-9\u0900-\u0d7f]+", "", cl.lower())[:40]
            if csig and csig not in used_cue_sigs and cl not in cleaned_cues:
                cleaned_cues.append(cl)
        rich_cues = sorted(cleaned_cues, key=lambda s: len(s), reverse=True)
        for rc in rich_cues[:2]:
            used_cue_sigs.add(re.sub(r"[^a-z0-9\u0900-\u0d7f]+", "", rc.lower())[:40])

        cand_specs.append({
            "cand_idx": c_idx,
            "scene_s": scene_s,
            "scene_e": scene_e,
            "auto_mode": auto_mode,
            "vis_yolo": vis_ctx,
            "vis_px_fallback": vis_px_fallback,
            "spoken_clues": " ".join(cleaned_cues[:4])[:220],
            "scene_cues": rich_cues[:5],
        })

    if cap is not None:
        cap.release()

    if progress_cb:
        progress_cb(69, f"Preparing local Scene Vision analysis for {len(cand_frames)} movie keyframes...")
    vlm_descriptions = describe_keyframes_batch(cand_frames, batch_size=6, progress_cb=progress_cb)
    for sp, vlm_txt in zip(cand_specs, vlm_descriptions):
        sp["vlm_desc"] = _strip_visual_furniture(vlm_txt) if vlm_txt else ""

    # Monotonic DP selection mapping exact chronological plot events onto matching video windows
    if has_story_beats:
        dp_indices = _align_story_beats_to_windows(
            story_beats_list,
            cand_specs,
            total_chaps,
            part=part,
            num_parts=num_parts,
            char_names=story_chars,
        )
    else:
        dp_indices = [min(len(cand_specs) - 1, int(round(i * (len(cand_specs) - 1) / float(max(1, total_chaps - 1))))) for i in range(total_chaps)]

    allocated_slices = (
        pre_non_empty
        if (pre_non_empty is not None and len(pre_non_empty) == len(dp_indices))
        else (
            allocate_story_slices_for_chapters(story_info or {}, len(dp_indices), part=part, num_parts=num_parts)
            if has_story_beats
            else [{"plot": "", "bridge": ""} for _ in dp_indices]
        )
    )
    chapter_specs: List[Dict[str, Any]] = []
    for pos_c, cand_i in enumerate(dp_indices):
        sp = dict(cand_specs[cand_i])
        sp["idx"] = pos_c
        sp["arc_role"] = (
            "OPENING HOOK" if pos_c == 0
            else (("PART 1 CLIFFHANGER" if num_parts >= 2 else "FINAL CLIMAX") if pos_c >= max(1, total_chaps - 1) else "CHRONOLOGICAL SCENE")
        )
        alloc = allocated_slices[pos_c] if pos_c < len(allocated_slices) else {"plot": "", "bridge": ""}
        story_slice = str(alloc.get("plot") or "").strip()
        bridge_hint = str(alloc.get("bridge") or "").strip()
        sp["story_slice"] = story_slice
        sp["story_bridge"] = bridge_hint
        sp["shot_hint"] = f"{sp['arc_role']} [{int(sp['scene_s']//60):02d}:{int(sp['scene_s']%60):02d}]"

        # Prefer unique non-overlapping Plot beat first; never mix unrelated SmolVLM guesses into a verified plot beat
        ev_parts = []
        if story_slice:
            ev_parts.append(f"Plot: {_simplify_plot_for_narration(story_slice, max_words=34)}")
        else:
            if bridge_hint:
                ev_parts.append(f"ActionCue: {bridge_hint[:160]}")
            v_clean = sp.get("vlm_desc") or sp.get("vis_yolo") or ""
            if v_clean and v_clean != "dramatic story moment":
                ev_parts.append(f"Action: {v_clean[:120]}")
            if sp["spoken_clues"]:
                ev_parts.append(f"Said: {sp['spoken_clues'][:130]}")
        sp["snippet"] = " | ".join(ev_parts)[:440] or sp["vis_px_fallback"]
        sp["fallback"] = _simplify_plot_for_narration(story_slice or sp["vlm_desc"] or sp["vis_px_fallback"], max_words=28)
        chapter_specs.append(sp)

    _STOP_WORDS = {
        "the", "a", "an", "in", "on", "at", "to", "of", "for", "with", "and", "or", "but", "as",
        "is", "are", "was", "were", "be", "been", "this", "that", "it", "he", "she", "they", "his",
        "her", "their", "next", "soon", "after", "meanwhile", "suddenly", "later", "moments", "then",
        "hero", "character", "scene", "event", "story", "movie",
    }
    _BANNED_TROPE_PHRASES = (
        "turning point unfolds",
        "crucial visual confrontation",
        "tense confrontation breaks",
        "uncovers a hidden",
        "shocking truth emerges",
        "stakes suddenly escalate",
        "new challenges",
        "new responsibilities",
        "new trials",
        "new journey",
        "new adventure",
        "shift the story",
        "shifts the story",
        "around minute",
        "key plot moment",
        "key plot",
        "path is redefined",
        "tension builds",
        "story events unfold",
        "as events unfold",
        "tension deepens",
        "not here",
        "trying to escape",
        "already inside",
        "stolen artifact",
        "missing artifact",
        "demands the location",
        "detective confronts",
        "detective questions",
        "refusing to answer",
        "face challenges and live with hope",
        "multiple characters",
        "several people clash",
        "two opponents",
        "two rivals",
        "rivals clash",
        "a key character",
        "makes a daring move",
        "shifts focus toward",
        "surprising new target",
        "rival territory",
        "pressure mounting",
        "pressure builds",
        "risky play",
        "dangerous setback",
        "raises the price",
        "suspicions spread",
        "next showdown",
        "refusing to compromise",
        "pushes the plan",
        "makes the rest of the story",
    )

    _CHAR_WORDS = {tok for ch in story_chars for tok in re.findall(r"[a-z]+", ch.lower()) if len(tok) > 2}
    _NON_ACTION_WORDS = _STOP_WORDS | _CHAR_WORDS

    def _is_repetitive(cand: str, prev_lines: List[str], max_overlap: float = 0.56) -> bool:
        clow = (cand or "").lower().strip()
        c_all = re.findall(r"[a-z0-9\u0900-\u0d7f]+", clow)
        if len(c_all) < 3:
            return True
        c_set = {w for w in c_all if len(w) > 2 and w not in _NON_ACTION_WORDS}
        if len(c_set) < 2:
            c_set = {w for w in c_all if len(w) > 2 and w not in _STOP_WORDS}
        if len(c_set) < 2:
            return True
        # Reject vague AI cliché sentences immediately (even on 1st or 2nd use!)
        for trope in _BANNED_TROPE_PHRASES:
            if trope in clow:
                return True
        head3_c = [w for w in c_all if w not in _STOP_WORDS][:3]
        for p in prev_lines:
            p_low = (p or "").lower()
            p_all = re.findall(r"[a-z0-9\u0900-\u0d7f]+", p_low)
            p_head3_c = [w for w in p_all if w not in _STOP_WORDS][:3]
            if head3_c and len(head3_c) >= 2 and head3_c == p_head3_c:
                return True
            p_set = {w for w in p_all if len(w) > 2 and w not in _NON_ACTION_WORDS}
            if len(p_set) < 2:
                p_set = {w for w in p_all if len(w) > 2 and w not in _STOP_WORDS}
            if c_set and p_set and (len(c_set & p_set) / float(max(1, len(c_set | p_set)))) >= max_overlap:
                return True
        return False

    # 2. Combined Story-Arc + Character-Role + Video-Scene Storyteller Pipeline (Qwen2.5-1.5B)
    narrations: Dict[int, str] = {}
    story_bible = str((story_info or {}).get("full_story_arc") or "")[:3400]
    role_card = ""
    male_names: List[str] = []
    female_names: List[str] = []
    if has_ready_llm and chapter_specs:
        if story_bible:
            role_sys = (
                f"Read this synopsis of '{(story_info or {}).get('title_resolved') or movie_name}'. "
                "List ONLY up to 8 human character names from the text with gender (he/she) and brief role in ONE line formatted as: "
                "'Name1 (he, role), Name2 (she, role)'. Do NOT list places, objects, drugs, or invented names."
            )
            raw_role = _llm_chat_generate(llm_director, role_sys, story_bible[:3200], max_tokens=200) or ""
            cand_role = (raw_role.splitlines() or [""])[0].strip()[:480]
            # Drop any entry whose name isn't actually present in story_bible or story_chars
            bible_check_l = (story_bible + " " + " ".join(story_chars)).lower()
            kept_r = []
            for part_r in cand_role.split("),"):
                part_rc = part_r.strip()
                nm_m = re.match(r"^([A-Za-z][A-Za-z\s.'-]{1,28})\s*\(", part_rc)
                if nm_m and nm_m.group(1).strip().split()[0].lower() in bible_check_l:
                    kept_r.append(part_rc if part_rc.endswith(")") else part_rc + ")")
            role_card = ", ".join(kept_r[:8])[:480]
            if role_card:
                for ch_n in story_chars:
                    m_rc = re.search(rf"\b{re.escape(ch_n)}\b\s*\(([^)]+)\)", role_card, re.IGNORECASE)
                    if m_rc:
                        desc_l = m_rc.group(1).lower()
                        if re.search(r"\b(?:she|her|daughter|wife|girl|woman|actress)\b", desc_l):
                            female_names.append(ch_n)
                        elif re.search(r"\b(?:he|his|man|protagonist|hero|minister|commissioner|gangster|ally|rival|boss|father|son)\b", desc_l):
                            male_names.append(ch_n)
    if story_chars and story_bible:
        bible_sents = _SENT_SPLIT_RE.split(story_bible)
        for ch_n in story_chars:
            if ch_n in male_names or ch_n in female_names:
                continue
            ch_low = ch_n.lower()
            m_hits = 0
            f_hits = 0
            for bs in bible_sents:
                bs_l = bs.lower()
                if re.match(rf"^(?:mla|inspector|major|commissioner|minister|doctor)?\s*{re.escape(ch_low)}\b", bs_l):
                    m_hits += len(re.findall(r"\b(?:he|his|him|himself)\b", bs_l))
                    f_hits += len(re.findall(r"\b(?:she|herself)\b", bs_l))
                f_hits += len(re.findall(rf"(?:his\s+|their\s+)?(?:daughter|wife|sister|mother)\s+{re.escape(ch_low)}\b", bs_l))
            if f_hits > m_hits and f_hits >= 1:
                female_names.append(ch_n)
            elif m_hits > f_hits:
                male_names.append(ch_n)
    if has_ready_llm and chapter_specs:
        if not story_bible:
            sample_digest = "\n".join(
                f"[{int(sp['scene_s']//60):02d}:{int(sp['scene_s']%60):02d}] {sp['snippet'][:160]}"
                for sp in chapter_specs[::max(1, len(chapter_specs) // 10)][:10]
            )
            bible_sys = (
                f"You are analyzing '{movie_name}' ({release_year} {industry}) chronologically. "
                "Write a crisp 2-sentence summary of the unfolding story without spoilers."
            )
            story_bible = (_llm_chat_generate(llm_director, bible_sys, sample_digest, max_tokens=140) or "")[:400]

        prev_tail = ""
        glossary_hint = f"CHARACTER ROLES (NEVER swap roles or he/she): {role_card or char_glossary}\n" if (role_card or char_glossary) else ""
        total_chaps_n = max(1, len(chapter_specs))
        for b_start in range(0, total_chaps_n, 2):
            if progress_cb:
                progress_cb(86 + int((b_start / total_chaps_n) * 9), f"Writing scene narration {b_start + 1}-{min(total_chaps_n, b_start + 2)}/{total_chaps_n}...")
            chunk = chapter_specs[b_start:b_start + 2]
            menu = "\n".join(
                f"[{sp['idx']}] {sp['snippet'][:340]}"
                for sp in chunk
            )
            prev_plot_line = chapter_specs[b_start - 1].get("story_slice", "")[:180] if b_start > 0 else ""
            prev_plot_ctx = f"PREVIOUS PLOT EVENT (for pronoun clarity only, do NOT re-narrate it): {prev_plot_line}\n" if prev_plot_line else ""
            prev_ctx = f"{prev_plot_ctx}ALREADY NARRATED (connect smoothly; NEVER repeat these facts or emotions):\n{prev_tail}\n" if prev_tail else prev_plot_ctx
            tone_norm = str(script_tone or "viral_hook").strip().lower()
            tone_guide = (
                "Style (Viral Telugu YouTube Recap Skill): Write like an engaging human storyteller explaining the movie to a friend — "
                "punchy active voice, ultra-simple everyday words, connect cause-and-effect ('because of that...', 'right then...'), "
                "and make viewers eager to see what happens next!"
                if tone_norm == "viral_hook"
                else (
                    "Style (Fast Action Thriller): Crisp 12-17 word punchy active sentences connecting moves, betrayals, and fast turns seamlessly."
                    if tone_norm == "fast_thriller"
                    else "Style (Serious Storyteller): Natural, gripping conversational narrative highlighting character motives and consequences."
                )
            )
            len_rule = (
                "2 crisp spoken sentences, 22-30 words total"
                if float(target_duration or 240.0) >= 180.0
                else ("12-18 words" if tone_norm == "fast_thriller" else "16-24 words")
            )
            sys_p = (
                f"You are an engaging YouTube movie recap storyteller narrating '{(story_info or {}).get('title_resolved') or movie_name}'. {tone_guide}\n"
                "STRICT STORYTELLING RULES:\n"
                f"1. Every [index] line ({len_rule}) MUST use ULTRA-SIMPLE everyday 5th-grade English words ready for casual spoken Telugu/Tinglish — "
                "BANNED words: ideological, navigate, catastrophic, devastating, formidable, highlight, underscore, fragile, delicate, confrontation, tension, short-lived, antagonism, escalation, redemption, reconciliation, scheme, custody.\n"
                "2. Show WHO acts (preserve exact character names and roles), WHAT happens now, and WHY it matters. NEVER invent kings, kingdoms, cats, mats, rooms, tears, or off-screen actor trivia.\n"
                "3. Connect smoothly from ALREADY NARRATED without repeating previous plot facts or emotions, and NEVER use 1st/2nd person ('I', 'you', 'we').\n"
                "4. Start directly with the narration sentence — NEVER write headings, dates, camera terms, or explanations.\n"
                "Output strictly: [index] <your sentence>"
            )
            has_any_plot_in_chunk = any(sp.get("story_slice") for sp in chunk)
            role_note = glossary_hint if has_any_plot_in_chunk else (f"STORY CONTEXT: {raw_premise[:220]}\n" if raw_premise else "")
            usr_p = f"{role_note}{prev_ctx}SCENES TO NARRATE NOW:\n{menu}"
            raw_out = _llm_chat_generate(llm_director, sys_p, usr_p, max_tokens=min(560, 120 * len(chunk)))
            accepted_recent: List[str] = []
            for raw_ln in (raw_out or "").splitlines():
                m_ln = re.match(r"^\s*(?:\[(\d+)\]|(\d+)[\]:.)\-])\s*(.+)$", raw_ln.strip())
                if not m_ln:
                    continue
                idx_v = int(m_ln.group(1) if m_ln.group(1) is not None else m_ln.group(2))
                txt_v = str(m_ln.group(3) or "").strip()
                if not txt_v or set(txt_v) <= {".", " ", '"', "'"}:
                    continue
                sents = [s.strip() for s in _SENT_SPLIT_RE.split(txt_v) if s.strip()]
                _join_two = (len(sents) >= 2 and float(target_duration or 240.0) >= 180.0 and len((sents[0] + " " + sents[1]).split()) <= 36)
                merged_s = f"{sents[0]} {sents[1]}" if _join_two else (sents[0] if sents else txt_v)
                if len(sents) >= 4 or len(merged_s.split()) > 38:
                    continue
                if not _join_two and len(merged_s.split()) < 7 and len(sents) == 2 and len((merged_s + " " + sents[1]).split()) <= 28:
                    merged_s = f"{merged_s.rstrip('.!?')}, and {sents[1][0].lower() + sents[1][1:]}"
                txt_clean = _simplify_plot_for_narration(_strip_visual_furniture(merged_s), max_words=36)
                if txt_clean:
                    narrations[idx_v] = txt_clean
                    accepted_recent.append(txt_clean)
            if not accepted_recent and raw_out:
                try:
                    m_js = re.search(r"\{.*\}", raw_out, re.DOTALL)
                    if m_js:
                        obj = json.loads(m_js.group(0))
                        for item in (obj.get("lines") or []):
                            if isinstance(item, dict) and "i" in item:
                                raw_t = str(item.get("text") or "").strip()
                                if raw_t and set(raw_t) > {".", " "}:
                                    first_sent = _SENT_SPLIT_RE.split(raw_t)[0]
                                    txt_clean = _simplify_plot_for_narration(first_sent, max_words=24)
                                    if txt_clean:
                                        narrations[int(item["i"])] = txt_clean
                                        accepted_recent.append(txt_clean)
                except Exception:
                    pass
            if accepted_recent:
                prev_tail = accepted_recent[-1][:130]

    _BAD_DATE_RE = re.compile(
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+(?:19|20)\d{2}\b|\b\d{1,2}:\d{2}\s*(?:am|pm)\b",
        re.IGNORECASE,
    )

    def _is_clean_story_narration(txt: str) -> bool:
        s = (txt or "").strip()
        low = s.lower()
        if not s or "|" in s or "–" in s or s.startswith("-") or s.endswith("?"):
            return False
        if _BAD_DATE_RE.search(s) and not _BAD_DATE_RE.search(story_bible or ""):
            return False
        if re.search(r"\b(?:scene\s+\d+|chronological scene|opening hook|part \d+ cliffhanger|the film follows|the movie follows|directed by|box office|makes his debut|makes her debut|after proving|teamed up with|reappears on screen|press meet|audio launch|in this frame|the immediate setting|background is blurred)\b", low) or "dramatic story moment" in low or any(lbl in low for lbl in ("visual:", "dialogue:", "plot:", "screen:", "said:", "action:", "actioncue:")):
            return False
        # Reject raw 1st/2nd-person character dialogue fragments & broken single-letter Whisper glitches
        if re.search(r"\b(?:i|i'm|i'll|we|we're|our|you|your|you're|my|mine|me|please|sir|madam)\b", low):
            return False
        if re.search(r"\s[b-hj-z]\s", f" {low} "):
            return False
        # Reject hallucinated fantasy/non-movie sentences (king, cat, mat, dialogue fragments)
        if _halluc_global_re.search(b_low := low) and not _halluc_global_re.search((story_bible or "").lower()):
            return False
        if re.search(r"\b(?:nuvvu|nenu|meeru|manam|cat|mat|mandali|rajadrohi|saikalajist)\b", b_low):
            return False
        toks = re.findall(r"[a-z]{3,}", low)
        if len(s.split()) < 6:
            return False
        # Reject degenerate single-line LLM word loops (e.g. "warehouse by harbor, warehouse at harbor")
        from collections import Counter as _Cnt
        counts = _Cnt(w for w in toks if len(w) >= 4)
        if counts and counts.most_common(1)[0][1] >= 3:
            return False
        non_latin = len(re.findall(r"[\u0400-\u05ff\u0900-\u0d7f\u3040-\u9fff]", s))
        if non_latin >= 2:
            return False
        return True

    def _is_faithful_to_slice(cand_ln: str, slice_txt: str) -> bool:
        sl_low = (slice_txt or "").lower()
        cl_low = (cand_ln or "").lower()
        sl_act = {w for w in re.findall(r"[a-z]{3,}", sl_low) if w not in _NON_ACTION_WORDS}
        cl_act = {w for w in re.findall(r"[a-z]{3,}", cl_low) if w not in _NON_ACTION_WORDS}
        req_ov = 2 if len(sl_act) >= 4 else 1
        if not sl_act or len(sl_act & cl_act) < req_ov:
            return False
        # Must preserve ALL character names & key specific nouns/locations present in the plot slice
        for ch_n in story_chars[:12]:
            c_l = ch_n.lower()
            if re.search(rf"\b{re.escape(c_l)}\b", sl_low) and not re.search(rf"\b{re.escape(c_l)}\b", cl_low):
                return False
        for cap_tok in re.findall(r"(?<!^)\b([A-Z][a-z]{4,})\b", slice_txt or ""):
            if cap_tok.lower() not in sl_act or cap_tok.lower() in cl_low:
                continue
            return False
        _kill_w = re.compile(r"\b(?:kill|killed|murder|murdered|dead|death|die|died)\b", re.IGNORECASE)
        if _kill_w.search(cand_ln) and not _kill_w.search(slice_txt):
            return False
        if "parent" in sl_low and "parent" not in cl_low:
            return False
        # Reject character-swap when slice clearly contrasts `him`/`his` against another named relative (e.g. father-in-law)
        sl_head = sl_low.split(",")[0].strip()
        cl_head = cl_low.split(",")[0].strip()
        if re.search(r"\b(?:him|his)\b", sl_head) and "appearance" in cl_low:
            for m_nm in male_names:
                if f"{m_nm.lower()}'s appearance" in cl_low and f"{m_nm.lower()}'s appearance" not in sl_low:
                    return False
        # Preserve primary subject gender when source clause starts with male hero ('he ...') vs female co-star
        if re.search(r"\b(?:although\s+he|as\s+he|while\s+he|when\s+he|he)\b", sl_head):
            for fn in female_names:
                if re.match(rf"^(?:though|although|while|as|when|soon)?\s*{re.escape(fn.lower())}\b", cl_head):
                    return False
        # Reject hallucinated roles/tropes or invented character names not present in source plot/bible
        bible_low = (story_bible or "").lower()
        known_caps = {c.lower() for c in story_chars} | {w.lower() for w in re.findall(r"\b[A-Z][a-z]{2,}\b", (slice_txt or "") + " " + (story_bible or ""))}
        _safe_caps = {"The", "And", "But", "After", "When", "Before", "While", "Meanwhile", "Later", "Police", "Railway", "District", "Station", "Minister", "Inspector", "Officer", "Mayor", "Army", "Local"}
        cand_hon_norm = re.sub(r"\b(Mr|Mrs|Ms|Dr|Sr|Jr)\.\s+", r"\1 ", cand_ln or "")
        for inv_cap in re.findall(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b", cand_hon_norm):
            if inv_cap not in _safe_caps and inv_cap.lower() not in known_caps:
                return False
        for inv_role in (
            "secret agent", "flying", "spy", "undercover cop", "detective", "artifact", "hope", "challenges",
            "lawyer", "attorney", "doctor", "judge", "to escape", "closer to work", "avoiding",
            "festival", "harvest", "wise old", "farmer", "government's promises",
            "king", "kingdom", "traitor", "council", "execute", "empty apartment", "tears streaming",
            "heart pounding", "fist clenched", "storms off",
        ):
            if inv_role in cl_low and inv_role not in sl_low and inv_role not in bible_low:
                return False
        return True

    # Anti-repetition & visual+speech verification across ALL beats (grounded & non-invented!)
    seen_en: List[str] = ([intro_hook_en] if intro_hook_en else [])
    raw_en_lines: List[str] = []
    kept_specs: List[Dict[str, Any]] = []
    _halluc_global_re = re.compile(r"\b(?:king|kingdom|traitor|council|execute|empty apartment|tears streaming|fist clenched|storms off)\b", re.IGNORECASE)
    _weak_vlm_re = re.compile(
        r"^(?:the frame|it shows|two people|a person|a man|a woman)?\s*(?:is|are)?\s*(?:looking at the camera|standing still|smiling)\.?$",
        re.IGNORECASE,
    )
    for pos, sp in enumerate(chapter_specs):
        cand = ""
        vlm_s = str(sp.get("vlm_desc") or "").strip()
        cue_s = str(sp.get("spoken_clues") or "").strip()
        # Accept either substantive movie dialogue OR specific multimodal visual action (so 4-min films never collapse to 5 beats!)
        has_real_cue = bool(len(cue_s) >= 16)
        has_real_visual = bool(len(vlm_s) >= 18 and vlm_s.lower() != "dramatic story moment." and not _weak_vlm_re.match(vlm_s))
        has_scene_evidence = has_real_cue or has_real_visual
        # 1. Primary: Story + Video LLM continuous storyteller narration (strictly grounded to Plot or real Scene Audio/Video!)
        llm_c = _simplify_plot_for_narration(narrations.get(sp["idx"]) or "", max_words=32)
        if llm_c and _is_clean_story_narration(llm_c) and not _is_repetitive(llm_c, seen_en):
            if _halluc_global_re.search(llm_c) and not _halluc_global_re.search(story_bible or ""):
                llm_c = ""
        if llm_c and _is_clean_story_narration(llm_c) and not _is_repetitive(llm_c, seen_en):
            if sp.get("story_slice"):
                if _is_faithful_to_slice(llm_c, sp["story_slice"]):
                    cand = llm_c
            elif has_scene_evidence and not any(hw in llm_c.lower() for hw in ("detective", "artifact", "museum", "suspect", "rivals clash", "pressure")):
                # Avoid pre-repeating an exact upcoming Wikipedia plot anchor when the Plot beat already exists
                _up_slices = [str(x.get("story_slice") or "").lower() for x in chapter_specs[pos + 1:] if x.get("story_slice")]
                _c_kw = {w for w in re.findall(r"[a-z]{5,}", llm_c.lower()) if w not in _NON_ACTION_WORDS}
                _already_in_later_plot = any(
                    _c_kw and (u_kw := {w for w in re.findall(r"[a-z]{5,}", u) if w not in _NON_ACTION_WORDS})
                    and (len(_c_kw & u_kw) / float(max(1, len(_c_kw | u_kw)))) >= 0.52
                    for u in _up_slices
                )
                if not _already_in_later_plot:
                    cand = llm_c
        # 2. Secondary: Retry single-scene grounded rewrite directly from THIS scene's Plot/Action only
        if not cand and has_ready_llm and (sp.get("story_slice") or has_scene_evidence) and sp.get("snippet"):
            alt_out = _llm_chat_generate(
                llm_director,
                "Rewrite ONLY this single scene answering WHO did WHAT specifically and WHY in ONE concrete active-voice sentence (14-26 words). Preserve every name, location, and event — ZERO dates, ZERO synopsis repetition, ZERO generic filler.",
                f"{sp['snippet']}",
                max_tokens=70,
            )
            if alt_out:
                alt_sents = [s.strip() for s in _SENT_SPLIT_RE.split((alt_out.splitlines() or [""])[0]) if s.strip()]
                alt_first = alt_sents[0] if alt_sents else ""
                alt_ln = _simplify_plot_for_narration(alt_first, max_words=32)
                if alt_ln and len(alt_sents) <= 2 and len(alt_ln.split()) <= 32 and _is_clean_story_narration(alt_ln) and not _is_repetitive(alt_ln, seen_en):
                    if sp.get("story_slice"):
                        if _is_faithful_to_slice(alt_ln, sp["story_slice"]):
                            cand = alt_ln
                    elif not any(hw in alt_ln.lower() for hw in ("detective", "artifact", "museum", "suspect", "rivals clash", "pressure")):
                        cand = alt_ln
        # 3. Direct simplified chronological story slice (NEVER discard a grounded Plot beat into generic bridges!)
        if not cand and sp.get("story_slice"):
            for st_s in _SENT_SPLIT_RE.split(str(sp["story_slice"])):
                ss_c = _simplify_plot_for_narration(st_s, max_words=32)
                if ss_c and _is_clean_story_narration(ss_c):
                    ss_toks = {w for w in re.findall(r"[a-z]{3,}", ss_c.lower()) if w not in _NON_ACTION_WORDS}
                    near_exact = any(
                        ss_toks and ({w for w in re.findall(r"[a-z]{3,}", p.lower()) if w not in _NON_ACTION_WORDS})
                        and (len(ss_toks & {w for w in re.findall(r"[a-z]{3,}", p.lower()) if w not in _NON_ACTION_WORDS}) / float(max(1, len(ss_toks | {w for w in re.findall(r"[a-z]{3,}", p.lower()) if w not in _NON_ACTION_WORDS})))) >= 0.78
                        for p in seen_en
                    )
                    if not near_exact:
                        cand = ss_c
                        break
        # 4. Concrete 3rd-person visual/story progression (NEVER dump raw 1st/2nd-person Whisper quotes verbatim!)
        if not cand and has_scene_evidence:
            vis_part = re.sub(r"^(?:Action|ActionCue|Plot|Visual|Said|Dialogue)\s*:\s*", "", _clean_english_plot_line(vlm_s), flags=re.IGNORECASE).strip()
            if vis_part and len(vis_part.split()) >= 6 and has_ready_llm:
                rewr_v = _llm_chat_generate(
                    llm_director,
                    "Rewrite this visual moment into ONE gripping 3rd-person movie-recap sentence (12-20 words) connecting naturally to the story stakes. ZERO camera words, ZERO first/second person quotes.",
                    f"Previous beat: {(seen_en[-1] if seen_en else raw_premise)[:180]}\nVisual action now: {vis_part[:200]}",
                    max_tokens=55,
                )
                vis_part = _simplify_plot_for_narration(_SENT_SPLIT_RE.split(rewr_v or "")[0] or vis_part, max_words=28)
            vis_best = _simplify_plot_for_narration(vis_part, max_words=28)
            _min_need = max(12, int(round(float(target_duration or 240.0) / 7.5)))
            _ov_tol = 0.68 if len(raw_en_lines) < _min_need else 0.56
            if vis_best and len(vis_best.split()) >= 6 and _is_clean_story_narration(vis_best) and not _is_repetitive(vis_best, seen_en, max_overlap=_ov_tol):
                cand = vis_best
        if not cand:
            continue
        seen_en.append(cand)
        raw_en_lines.append(cand)
        kept_specs.append(sp)
    chapter_specs = kept_specs

    # Spoken duration calibration: if user wants 4m-10m+, pull ONLY genuinely unused chronological beats
    # from `story_beats_list` (never duplicate any slice already mapped into `chapter_specs`!)
    def _est_recap_sec(lines_in: List[str], intro_txt: str) -> float:
        tot_w = len((intro_txt or "").split()) + sum(len((x or "").split()) for x in lines_in)
        return (tot_w / 2.35) + (len(lines_in) * 0.28) + 4.5

    est_now = _est_recap_sec(raw_en_lines, intro_hook_en or intro_base)
    if float(target_duration or 240.0) >= 120.0 and est_now < float(target_duration) * 0.90 and story_beats_list:
        already_used_slices = [str(sp.get("story_slice") or "") for sp in chapter_specs if sp.get("story_slice")]
        for sb_raw in story_beats_list:
            if _est_recap_sec(raw_en_lines, intro_hook_en or intro_base) >= float(target_duration) * 0.96:
                break
            sb_raw_l = str(sb_raw).strip()
            if any(sb_raw_l in u_s or u_s in sb_raw_l for u_s in already_used_slices if u_s):
                continue
            for sub_part in _SENT_SPLIT_RE.split(sb_raw_l):
                sb_c = _simplify_plot_for_narration(sub_part, max_words=32)
                if (
                    sb_c
                    and _is_clean_story_narration(sb_c)
                    and not _is_repetitive(sb_c, seen_en + raw_en_lines + already_used_slices, max_overlap=0.40)
                ):
                    frac = min(0.95, max(0.05, story_beats_list.index(sb_raw) / float(max(1, len(story_beats_list) - 1))))
                    s_pos = max((chapter_specs[-1]["scene_e"] + 1.0) if chapter_specs else start_t, min(end_t - 6.0, start_t + frac * (end_t - start_t)))
                    sp_new = {
                        "scene_s": round(s_pos, 2),
                        "scene_e": round(min(float(duration_sec or 9999.0), s_pos + 8.0), 2),
                        "auto_mode": "dynamic",
                        "idx": len(raw_en_lines),
                        "story_slice": sb_raw_l,
                    }
                    ins_idx = len(chapter_specs)
                    for k_i, k_sp in enumerate(chapter_specs):
                        if k_sp["scene_s"] > sp_new["scene_s"]:
                            ins_idx = k_i
                            break
                    raw_en_lines.insert(ins_idx, sb_c)
                    chapter_specs.insert(ins_idx, sp_new)
                    seen_en.append(sb_c)
                    already_used_slices.append(sb_raw_l)
        cur_floor = title_e + 1.0
        for sp_fix in chapter_specs:
            if sp_fix["scene_s"] < cur_floor:
                sp_fix["scene_s"] = round(cur_floor, 2)
                sp_fix["scene_e"] = round(min(float(duration_sec or 9999.0), sp_fix["scene_s"] + 7.5), 2)
            cur_floor = max(cur_floor, sp_fix["scene_s"] + 1.0)

    # Short-beat depth expansion: if script falls short of `target_duration` (4m/10m) after exhausting unique plots,
    # enrich brief <18-word chronological beats with a vivid 2nd sentence anchored strictly to `story_bible` (ZERO duplicates!)
    est_now = _est_recap_sec(raw_en_lines, intro_hook_en or intro_base)
    if float(target_duration or 240.0) >= 180.0 and est_now < float(target_duration) * 0.90 and has_ready_llm:
        need_w = int(round((float(target_duration) * 0.96 - est_now) * 2.35))
        added_w = 0
        # Spread enrichment evenly across brief chronological beats
        cand_indices = [idx_k for idx_k, ln_k in enumerate(raw_en_lines) if len(ln_k.split()) <= 18]
        for idx_k in cand_indices:
            if added_w >= need_w:
                break
            cur_ln = raw_en_lines[idx_k]
            ctx_slice = str(chapter_specs[idx_k].get("story_slice") or cur_ln)
            next_ln = raw_en_lines[idx_k + 1] if idx_k + 1 < len(raw_en_lines) else ""
            deep_out = _llm_chat_generate(
                llm_director,
                (
                    "Rewrite ONLY this single movie scene cleanly in 2 short everyday spoken sentences (22-28 words total). "
                    "Focus 100% on the action and immediate suspense inside THIS scene only using ALL original character names. "
                    "Use ultra-simple 5th-grade English ONLY, ZERO spoilers of later events, ZERO off-screen actor news."
                ),
                f"Scene fact: {ctx_slice}",
                max_tokens=80,
            )
            if not deep_out:
                continue
            d_sents = [s.strip() for s in _SENT_SPLIT_RE.split(deep_out) if s.strip()][:2]
            if not d_sents:
                continue
            if len(d_sents) == 2 and _is_repetitive(d_sents[1], [d_sents[0]], max_overlap=0.52):
                continue
            d_clean = _simplify_plot_for_narration(" ".join(d_sents), max_words=32)
            if (
                d_clean
                and len(d_clean.split()) > len(cur_ln.split()) + 4
                and _is_clean_story_narration(d_clean)
                and not (_halluc_global_re.search(d_clean) and not _halluc_global_re.search(story_bible or ""))
                and (not ctx_slice or _is_faithful_to_slice(d_clean, ctx_slice))
                and (not next_ln or not _is_repetitive(d_clean, [next_ln], max_overlap=0.45))
            ):
                added_w += len(d_clean.split()) - len(cur_ln.split())
                raw_en_lines[idx_k] = d_clean
    if progress_cb:
        progress_cb(95, f"Translating {len(raw_en_lines)} story scenes to {language.upper()}...")
    _common_caps = {
        "The", "When", "After", "Because", "Seeing", "Meanwhile", "Before", "Just", "Back", "Years",
        "Inside", "While", "City", "Police", "Mayor", "Local", "Despite", "Right", "Instead", "Still",
        "Next", "Soon", "His", "Her", "Him", "She", "They", "Them", "Their", "There", "These", "Those",
        "This", "That", "Then", "Here", "Even", "Though", "Although", "Also", "Both", "Each", "Some",
        "Many", "Most", "Once", "Only", "Until", "Without", "Under", "Over", "Into", "From", "With",
        "Behind", "Forced", "Refusing", "Locals", "Sentence", "Past", "Present", "Due", "Separated",
        "Separating", "Seizing", "Complications", "Months", "Recognizing", "However", "Eventually",
        "Finally", "Subsequently", "Fortunately", "Unfortunately", "National", "Security", "Guard",
        "Physical", "Training", "Officer", "Inspector", "Central", "Government", "Karnataka", "Mumbai",
        "India", "Andhra", "Telangana", "Wedding", "Amid", "Marriage", "During", "Against",
    }
    _acr_skip = {"USA", "UK", "CIA", "FBI", "CBI", "NIA", "NSG", "IAS", "IPS", "PT", "MLA", "MP", "CM", "PM"}
    _title_skip = {t for t in re.findall(r"[A-Za-z]{2,}", movie_name or "") if len(t) <= 5}
    dynamic_names = list(story_chars)
    for ln in raw_en_lines:
        for cap_w in re.findall(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b", ln):
            if cap_w not in _common_caps and cap_w not in _title_skip and cap_w not in dynamic_names:
                dynamic_names.append(cap_w)
        for acr_w in re.findall(r"\b([A-Z]{2,5})\b", ln):
            if acr_w not in _acr_skip and acr_w not in dynamic_names:
                dynamic_names.append(acr_w)
    final_lines = _translate_texts_batch(
        raw_en_lines,
        language=language,
        llm_director=llm_director,
        movie_name=movie_name,
        lang_mix=mix_norm,
        keep_names=dynamic_names,
        male_names=male_names,
        female_names=female_names,
    )

    # Do not export machine-corrupted lines as a finished narration script.
    # ASR and LLM output can contain replacement glyphs, repeated decoding
    # fragments, or untranslated English even when Telugu was requested.
    def _narration_line_issue(line: str) -> str:
        raw = str(line or "").strip()
        if "\ufffd" in raw or "\x00" in raw:
            return "contains invalid text-decoding characters"
        # Reject corrupted multi-syllable LLM decoding hallucinations (words >= 28 chars without hyphens/slashes)
        for tok in re.findall(r"[^\s,.!?;:\"'()\-/]+", raw):
            if len(tok) >= 28:
                return "contains corrupted overlong decoded token"
        words = re.findall(r"[\w\u0c00-\u0c7f]+", raw.lower(), flags=re.UNICODE)
        if len(words) >= 6:
            for width in (1, 2, 3, 4):
                if any(words[i:i + width] == words[i + width:i + width * 2] == words[i + width * 2:i + width * 3]
                       for i in range(max(0, len(words) - width * 3 + 1))):
                    return "contains a repeated decoding/generation fragment"
        if language == "te" and not use_romanized and raw and not re.search(r"[\u0c00-\u0c7f]", raw) and sum(c.isalpha() for c in raw) > 12:
            return "did not produce Telugu script"
        return ""

    for pos, line in enumerate(final_lines):
        # Clean harmless emoji; for actual decoder repetition, retry from the
        # grounded English line after collapsing an exact repeated token group.
        import unicodedata
        cleaned = "".join(ch for ch in str(line or "") if unicodedata.category(ch) not in ("So", "Sk"))
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        issue = _narration_line_issue(cleaned)
        if issue:
            src = raw_en_lines[pos]
            retry = _translate_texts_batch([src], language=language, llm_director=llm_director,
                                           movie_name=movie_name, lang_mix=mix_norm,
                                           keep_names=dynamic_names, male_names=male_names,
                                           female_names=female_names)
            candidate = str(retry[0] if retry else src).strip()
            candidate = "".join(ch for ch in candidate if unicodedata.category(ch) not in ("So", "Sk"))
            candidate = re.sub(r"\s+", " ", candidate).strip()
            # If retry is still malformed, retain the grounded source sentence
            # rather than fail the entire script or export corrupted decoding.
            cleaned = candidate if not _narration_line_issue(candidate) else src
        final_lines[pos] = cleaned

    # Final safety pass: detect & rewrite any post-translation collisions in Indic/English scripts
    def _trigram_set(txt: str) -> set[str]:
        clean = re.sub(r"\s+", " ", (txt or "").lower()).strip()
        if len(clean) < 4:
            return {clean} if clean else set()
        return {clean[i:i + 4] for i in range(len(clean) - 3)}

    seen_final: List[str] = []
    for pos, fl in enumerate(list(final_lines)):
        fl_c = re.sub(r"\s+", " ", str(fl or "")).strip()
        fl_tri = _trigram_set(fl_c)
        is_dup = False
        for pf in seen_final:
            pf_tri = _trigram_set(pf)
            if fl_tri and pf_tri and (len(fl_tri & pf_tri) / float(max(1, len(fl_tri | pf_tri)))) >= 0.56:
                is_dup = True
                break
        if is_dup:
            sp = chapter_specs[pos]
            alt_en = _clean_english_plot_line(sp.get("vlm_desc") or sp.get("vis_px_fallback") or "")
            if alt_en and _is_clean_story_narration(alt_en) and not _is_repetitive(alt_en, seen_en):
                re_tr = _translate_texts_batch([alt_en], language=language, llm_director=llm_director, movie_name=movie_name, lang_mix=mix_norm)
                if re_tr and re_tr[0]:
                    fl_c = re_tr[0]
                    seen_en.append(alt_en)
        final_lines[pos] = fl_c
        seen_final.append(fl_c)

    cta_by_lang = {
        ("te", "natural_mix"): f"ఇక {movie_name} లో దీని తర్వాత ఏం జరుగుతుందో చూడాలంటే, Part 2 కోసం ఇప్పుడే subscribe చేసి bell icon click చేయండి.",
        ("te", "pure_native"): f"ఇక {movie_name} కథలో తర్వాత ఏం జరుగుతుందో చూడాలంటే పార్ట్ టూ కోసం ఇప్పుడే సబ్ స్క్రైబ్ చేసి బెల్ ఐకాన్ నొక్కండి.",
        ("hi", "natural_mix"): "Next क्या होने वाला है ये देखने के लिए Part 2 के लिए अभी subscribe करके bell icon click करें।",
        ("hi", "pure_native"): "आगे क्या होगा यह जानने के लिए भाग दो के लिए अभी सदस्यता लें।",
        ("ta", "natural_mix"): "Next என்ன நடக்கும் என்று பார்க்க, Part 2 க்கு இப்போவே subscribe செய்து bell icon click பண்ணுங்க.",
        ("ta", "pure_native"): "அடுத்து என்ன நடக்கும் என்பதை அறிய இப்போதே குழுசேரவும்.",
        ("ml", "natural_mix"): "Next എന്ത് സംഭവിക്കും എന്ന് കാണാൻ, Part 2 നു വേണ്ടി ഇപ്പോൾ തന്നെ subscribe ചെയ്ത് bell icon click ചെയ്യൂ.",
        ("ml", "pure_native"): "അടുത്തതായി എന്ത് സംഭവിക്കുമെന്ന് കാണാൻ ഉടൻ സബ്സ്ക്രൈബ് ചെയ്യൂ.",
        ("kn", "natural_mix"): "Next ಏನಾಗುತ್ತೆ ಅಂತ ನೋಡೋಕೆ, Part 2 ಗಾಗಿ ಈಗಲೇ subscribe ಮಾಡಿ bell icon click ಮಾಡಿ.",
        ("kn", "pure_native"): "ಮುಂದೆ ಏನಾಗುತ್ತದೆ ಎಂದು ತಿಳಿಯಲು ಈಗಲೇ ಚಂದಾದಾರರಾಗಿ.",
    }
    eng_to_te_script = {v: k for k, v in _build_name_restore_map(dynamic_names, "te", include_suffix_variants=False).items()} if language == "te" else {}
    for pos, sp in enumerate(chapter_specs):
        raw_loc = final_lines[pos] if pos < len(final_lines) else raw_en_lines[pos]
        clean_loc = _prepare_tts_pronunciation(raw_loc, language=language, lang_mix=mix_norm)
        tts_txt = _to_telugu_tts_phonetic(clean_loc, eng_to_te_script) if language == "te" else clean_loc
        disp_txt = _transliterate_indic_to_roman(clean_loc, language=language) if (use_romanized and language != "en") else clean_loc
        is_last = (pos == len(chapter_specs) - 1)
        cta_base = cta_by_lang.get((language, mix_norm)) or cta_by_lang.get((language, "natural_mix")) or "Subscribe now with the bell icon to see what happens in Part 2!"
        cta_tts_val = _to_telugu_tts_phonetic(cta_base, eng_to_te_script) if language == "te" else cta_base
        cta_disp = _transliterate_indic_to_roman(cta_base, language=language) if (use_romanized and language != "en") else cta_base
        beats.append(RecapBeat(
            index=len(beats) + 1,
            narration=disp_txt,
            tts_narration=(tts_txt if tts_txt != disp_txt else ""),
            scene_start=sp["scene_s"],
            scene_end=sp["scene_e"],
            shot_mode=sp["auto_mode"],
            is_cliffhanger=is_last,
            cta_narration=(cta_disp if is_last else ""),
            chapter_label=f"Chapter {sp['idx'] + 1}",
        ))
    return beats


def generate_recap_beat_plan_from_announcer(
    announcer_media_path: str,
    cues: List[Tuple[float, float, str]],
    duration_sec: float,
    movie_name: str,
    industry: str = "South Korea",
    release_year: str = "2026",
    title_hit: Optional[Dict[str, Any]] = None,
    language: str = "te",
    num_parts: int = 2,
    target_duration: float = 265.0,
    llm_director: Any = None,
    video_path: Optional[str] = None,
) -> Tuple[List[RecapBeat], float]:
    """
    Transcribe a human-supplied announcer video/audio track and lock chronological movie
    scenes directly onto what the announcer is speaking sentence by sentence.
    """
    from video_editor.audio_transcriber import AudioTranscriber

    eff_lang = None if not language or language == "auto" else language
    ann_dur = float(_ffprobe_duration(announcer_media_path) or 60.0)
    cap_dur = max(10.0, min(ann_dur or 60.0, float(target_duration or 265.0)))

    tr = AudioTranscriber(model_size="base")
    tx = tr.transcribe_with_words(announcer_media_path, language=eff_lang, max_duration_sec=cap_dur)
    segs = [s for s in (tx.get("segments") or []) if float(s.get("end") or 0) > float(s.get("start") or 0)]
    all_words = list(tx.get("words") or [])

    if not segs:
        segs = [{"start": 0.0, "end": min(cap_dur, 6.0), "text": f"{movie_name} recap"}]

    # Merge short phrases into coherent 3.2s-10.5s beat blocks for smooth visual cuts
    grouped: List[Dict[str, Any]] = []
    for seg in segs:
        s_t = float(seg.get("start") or 0.0)
        e_t = min(cap_dur, float(seg.get("end") or s_t + 2.0))
        txt = str(seg.get("text") or "").strip()
        if s_t >= cap_dur - 0.3 or not txt:
            continue
        if grouped and ((grouped[-1]["end"] - grouped[-1]["start"]) < 3.2 or (e_t - grouped[-1]["start"]) <= 8.5):
            grouped[-1]["end"] = e_t
            grouped[-1]["text"] = (grouped[-1]["text"] + " " + txt).strip()
        else:
            grouped.append({"start": s_t, "end": e_t, "text": txt})

    if not grouped:
        grouped = [{"start": 0.0, "end": min(cap_dur, ann_dur or 15.0), "text": f"{movie_name} recap"}]

    part_end = min(duration_sec - 45.0, duration_sec * (0.68 if num_parts >= 2 else 0.96)) if duration_sec > 90 else duration_sec
    start_t = cues[0][0] if cues else 0.0
    m_low = (movie_name or "").strip().lower()
    cap_cv = cv2.VideoCapture(video_path) if (video_path and os.path.exists(video_path)) else None
    yunet = _get_yunet_detector() if cap_cv is not None else None
    yolo = _get_yolo_person_detector() if cap_cv is not None else None

    beats: List[RecapBeat] = []
    cursor_t = 0.0
    n_grp = len(grouped)
    for idx, g in enumerate(grouped):
        seg_start = float(g["start"])
        next_start = float(grouped[idx + 1]["start"]) if idx + 1 < n_grp else min(cap_dur, float(g["end"]) + 0.65)
        slot_end = max(cursor_t + 1.2, min(cap_dur, next_start))
        slot_dur = round(slot_end - cursor_t, 3)

        txt = g["text"]
        # Collect exact spoken word timestamps within [cursor_t, slot_end]
        beat_words = [
            {"word": str(w.get("word") or "").strip(), "start": float(w["start"]), "end": float(w["end"])}
            for w in all_words
            if cursor_t - 0.15 <= float(w.get("start") or 0.0) < slot_end and str(w.get("word") or "").strip()
        ]
        if not beat_words:
            beat_words = _build_word_timings(txt, slot_dur, start_offset=cursor_t)

        txt_low = txt.lower()
        is_title_mention = idx <= 1 and title_hit and (
            (m_low and len(m_low) >= 2 and m_low in txt_low)
            or any(k in txt_low for k in ("movie name", "సినిమా పేరు", "టైటిల్", "recap", "రీక్యాప్", "film"))
        )
        is_last = idx == (n_grp - 1)
        is_cliff = bool(num_parts >= 2 and is_last)

        if is_title_mention and title_hit:
            scene_s = max(0.0, float(title_hit["start"]))
            scene_e = max(scene_s + 2.0, float(title_hit["end"]))
            shot_mode = "title_wide"
        elif cues:
            # Translate spoken line into concise plot keywords when LLM is loaded for accurate SRT window match
            eng_q = txt
            if llm_director is not None and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False)) and not all(ord(ch) < 128 for ch in txt):
                tr_out = _llm_chat_generate(
                    llm_director,
                    system_msg=f"Translate this movie narration about '{movie_name}' ({release_year} {industry}) to short English plot keywords (max 15 words).",
                    user_msg=txt,
                    max_tokens=45,
                )
                if tr_out:
                    eng_q = (tr_out.splitlines() or [""])[0].strip() or eng_q

            q_toks = {w for w in re.findall(r"[a-z]{3,}", eng_q.lower()) if w not in ("the", "and", "this", "that", "with", "from", "movie", "then")}
            prog = idx / float(max(1, n_grp))
            win_center = start_t + prog * max(10.0, (part_end - start_t))
            win_span = max(90.0, (part_end - start_t) * 0.24)
            cand_cues = [c for c in cues if (win_center - win_span) <= c[0] <= (win_center + win_span)] or cues

            # Pick sub-window inside cand_cues with strongest semantic/keyword alignment to spoken beat
            if q_toks and len(cand_cues) > 4:
                best_ci = 0
                best_sc = -1.0
                for ci, c in enumerate(cand_cues):
                    c_low = c[2].lower()
                    hit_sc = sum(1.0 for qt in q_toks if qt in c_low)
                    prox_sc = max(0.0, 1.0 - abs(c[0] - win_center) / win_span) * 0.35
                    if hit_sc + prox_sc > best_sc:
                        best_sc = hit_sc + prox_sc
                        best_ci = ci
                sub_slice = cand_cues[max(0, best_ci - 2): min(len(cand_cues), best_ci + 4)]
            else:
                slice_idx = int(prog * max(0, len(cand_cues) - 4))
                sub_slice = cand_cues[slice_idx: slice_idx + 5] or cand_cues[:4]

            scene_s, scene_e, shot_mode = _auto_pick_visual_shot(cap_cv, yunet, yolo, sub_slice, duration_sec)
        else:
            prog = idx / float(max(1, n_grp))
            scene_s = max(0.0, min(max(0.0, duration_sec - slot_dur - 1.0), prog * max(1.0, part_end)))
            scene_e = min(duration_sec, scene_s + max(slot_dur, 6.0))
            shot_mode = "track_pan" if idx % 2 == 0 else "scene_wide"

        beats.append(RecapBeat(
            index=idx + 1,
            narration=txt,
            scene_start=scene_s,
            scene_end=scene_e,
            shot_mode=shot_mode,
            is_title_card=bool(is_title_mention),
            is_cliffhanger=is_cliff,
            chapter_label="Title Card" if is_title_mention else f"Announcer Beat {idx + 1}",
            audio_dur=slot_dur,
            words=beat_words,
        ))
        cursor_t = slot_end

    if cap_cv is not None:
        cap_cv.release()
    return beats, round(cursor_t, 3)


def _build_word_timings(text: str, total_dur: float, start_offset: float = 0.0) -> List[Dict[str, Any]]:
    """
    Distributes spoken word timestamps proportionally by character length
    across a beat's verified MP3 duration for tight Telugu/Indic sync.
    """
    raw_words = [w.strip() for w in re.split(r"\s+", (text or "").strip()) if w.strip()]
    if not raw_words:
        return []
    weights = [max(2, len(re.sub(r"[^\w\u0c00-\u0c7f\u0900-\u097f\u0b80-\u0bff]", "", w)) + 1) for w in raw_words]
    w_sum = float(sum(weights) or len(raw_words))
    # Tiny pause cushion at very start & very end
    lead = min(0.06, total_dur * 0.03)
    usable = max(0.25, total_dur - lead - 0.05)
    cursor = start_offset + lead
    out: List[Dict[str, Any]] = []
    for word, wt in zip(raw_words, weights):
        wdur = usable * (wt / w_sum)
        out.append({
            "word": word,
            "start": round(cursor, 3),
            "end": round(cursor + wdur, 3),
        })
        cursor += wdur
    return out


async def _tts_single_sentence_async(
    text: str,
    raw_mp3: str,
    voice: str,
    rate: str,
    pitch: str,
) -> None:
    comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
    await comm.save(raw_mp3)


def _trim_silence_and_measure(raw_mp3: str, clean_wav: str) -> float:
    """Trims leading/trailing dead air cleanly so scene cuts snap tightly to narration."""
    run_ffmpeg(
        [
            "ffmpeg", "-y", "-i", raw_mp3,
            "-af", "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.04,"
                   "areverse,silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.06,areverse",
            "-ar", "44100", "-ac", "2", clean_wav,
        ],
        capture_output=True, check=False,
    )
    if not os.path.exists(clean_wav) or _ffprobe_duration(clean_wav) < 0.35:
        run_ffmpeg(["ffmpeg", "-y", "-i", raw_mp3, "-ar", "44100", "-ac", "2", clean_wav], capture_output=True, check=False)
    return _ffprobe_duration(clean_wav)


VOICE_CATALOG: Dict[str, List[Dict[str, Any]]] = {
    "natural": [
        {"id": "nat_srinivas", "label": "Srinivas (Real Human Male — Natural Spoken)", "voice_by_lang": {"te": "hima_te:Srinivas", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-IN-PrabhatNeural"}, "rate": "+8%", "pitch": "+0Hz"},
        {"id": "nat_bhavana", "label": "Bhavana (Real Human Female — Warm Host)", "voice_by_lang": {"te": "hima_te:Bhavana", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural", "ml": "ml-IN-SobhanaNeural", "kn": "kn-IN-SapnaNeural", "en": "en-IN-NeerjaExpressiveNeural"}, "rate": "+8%", "pitch": "+0Hz"},
        {"id": "nat_karthik", "label": "Karthik (Real Human Male — Calm Storyteller)", "voice_by_lang": {"te": "hima_te:Karthik", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-US-AndrewMultilingualNeural"}, "rate": "+7%", "pitch": "+0Hz"},
        {"id": "nat_lakshmi", "label": "Lakshmi (Real Human Female — Clear Narration)", "voice_by_lang": {"te": "hima_te:Lakshmi", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural", "ml": "ml-IN-SobhanaNeural", "kn": "kn-IN-SapnaNeural", "en": "en-US-AvaMultilingualNeural"}, "rate": "+8%", "pitch": "+0Hz"},
        {"id": "nat_pranay", "label": "Pranay (Real Human Male — Deep Cinema)", "voice_by_lang": {"te": "hima_te:Pranay", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-AU-WilliamMultilingualNeural"}, "rate": "+7%", "pitch": "+0Hz"},
        {"id": "nat_sravani", "label": "Sravani (Real Human Female — Expressive)", "voice_by_lang": {"te": "hima_te:Sravani", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural", "ml": "ml-IN-SobhanaNeural", "kn": "kn-IN-SapnaNeural", "en": "en-IN-NeerjaNeural"}, "rate": "+8%", "pitch": "+0Hz"},
    ],
    "ai_voiceover": [
        {"id": "ai_recap_male", "label": "CineCut AI Recap Male (Mohan Studio)", "voice_by_lang": {"te": "te-IN-MohanNeural", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-US-BrianNeural"}, "rate": "+8%", "pitch": "+0Hz"},
        {"id": "ai_recap_female", "label": "CineCut AI Story Female (Shruti Studio)", "voice_by_lang": {"te": "te-IN-ShrutiNeural", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural", "ml": "ml-IN-SobhanaNeural", "kn": "kn-IN-SapnaNeural", "en": "en-US-AriaNeural"}, "rate": "+8%", "pitch": "+0Hz"},
        {"id": "ai_google_brisk", "label": "CineCut AI Brisk (Google Native)", "voice_by_lang": {"te": "gtts:te", "hi": "gtts:hi", "ta": "gtts:ta", "ml": "gtts:ml", "kn": "gtts:kn", "en": "gtts:en"}, "rate": "+10%", "pitch": "+0Hz"},
        {"id": "ai_thriller_male", "label": "CineCut AI Thriller (Deep Mohan Tone)", "voice_by_lang": {"te": "te-IN-MohanNeural", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-US-AndrewMultilingualNeural"}, "rate": "+7%", "pitch": "-2Hz"},
        {"id": "ai_bright_female", "label": "CineCut AI Spark (Upbeat Shruti Female)", "voice_by_lang": {"te": "te-IN-ShrutiNeural", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural", "ml": "ml-IN-SobhanaNeural", "kn": "kn-IN-SapnaNeural", "en": "en-IN-NeerjaExpressiveNeural"}, "rate": "+9%", "pitch": "+1Hz"},
        {"id": "ai_express_male", "label": "CineCut AI Express (Fast Mohan Recap)", "voice_by_lang": {"te": "te-IN-MohanNeural", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural", "ml": "ml-IN-MidhunNeural", "kn": "kn-IN-GaganNeural", "en": "en-AU-WilliamMultilingualNeural"}, "rate": "+11%", "pitch": "-1Hz"},
    ],
}


def resolve_voice_profile(voice_mode: str = "natural", voice_id: str = "", language: str = "te") -> Tuple[str, str, str]:
    """Resolves (voice_id_or_gtts, rate, pitch) strictly using NATIVE regional speakers per language."""
    mode_norm = "natural" if str(voice_mode or "").strip().lower() in ("natural", "natural_studio", "studio") else "ai_voiceover"
    catalog = VOICE_CATALOG.get(mode_norm) or VOICE_CATALOG["natural"]
    entry = next((v for v in catalog if v["id"] == voice_id), catalog[0])
    lang_k = str(language or "te").strip().lower()[:2]
    v_map = entry["voice_by_lang"]
    tts_voice = v_map.get(lang_k) or v_map.get("en") or "te-IN-MohanNeural"
    return tts_voice, str(entry.get("rate") or "+4%"), str(entry.get("pitch") or "+0Hz")


async def synthesize_single_tts_audio(
    text_str: str,
    mp3_out: str,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    language: str = "te",
) -> None:
    """
    Synthesizes realistic speech cleanly via Offline Hima Human TTS (`hima_te:<Voice>`),
    Google Native TTS (`gtts:<lang>`), or Edge-TTS with automatic native fallbacks.
    """
    import edge_tts

    has_en_mix = any("a" <= ch.lower() <= "z" for ch in str(text_str or ""))
    clean_txt = _prepare_tts_pronunciation(text_str, language=language, lang_mix=("natural_mix" if has_en_mix else "pure_native")) or str(text_str or "").strip()
    if not clean_txt:
        return

    if voice.startswith("hima_te:"):
        h_voice = voice.split(":", 1)[1] or "Srinivas"
        try:
            from video_editor.hima_tts_engine import synthesize_hima_telugu
            ok_h = await asyncio.to_thread(synthesize_hima_telugu, clean_txt, mp3_out, h_voice, rate)
            if ok_h:
                return
        except Exception as exc:
            logger.warning("Hima Human TTS fallback triggered (%s): %s", h_voice, exc)
        voice = "te-IN-MohanNeural" if h_voice in ("Srinivas", "Karthik", "Pranay") else "te-IN-ShrutiNeural"

    def _download_gtts_sync(q_text: str, lang_c: str, out_p: str, rate_str: str) -> bool:
        # Split sentences cleanly at <= 180 chars so Google TTS endpoint never truncates
        chunks: List[str] = []
        cur = ""
        for tok in re.split(r"(?<=[.!?,।\s])\s*", q_text):
            if len(cur) + len(tok) + 1 <= 175:
                cur = f"{cur} {tok}".strip()
            else:
                if cur:
                    chunks.append(cur)
                cur = tok
        if cur:
            chunks.append(cur)
        raw_blobs: List[bytes] = []
        for ch in chunks:
            u = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=" + urllib.parse.quote(lang_c) + "&q=" + urllib.parse.quote(ch)
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=10) as resp:
                b = resp.read()
                if b and len(b) > 200:
                    raw_blobs.append(b)
        if not raw_blobs:
            return False
        tmp_raw = out_p + ".graw.mp3"
        with open(tmp_raw, "wb") as fp:
            for b in raw_blobs:
                fp.write(b)
        # Optional speed adjust (+8% etc.) via ffmpeg atempo
        m_r = re.match(r"([+-]?\d+)%", str(rate_str or "0%"))
        pct = int(m_r.group(1)) if m_r else 0
        tempo = max(0.85, min(1.20, 1.0 + pct / 100.0))
        if abs(tempo - 1.0) > 0.03:
            run_ffmpeg(["ffmpeg", "-y", "-i", tmp_raw, "-af", f"atempo={tempo:.2f}", "-c:a", "libmp3lame", "-b:a", "128k", out_p], capture_output=True, check=False)
            if os.path.exists(tmp_raw):
                os.remove(tmp_raw)
        else:
            os.replace(tmp_raw, out_p)
        return os.path.exists(out_p) and os.path.getsize(out_p) > 256

    lang_k = str(language or "te").strip().lower()[:2]
    native_fallback = {
        "te": "te-IN-MohanNeural",
        "hi": "hi-IN-MadhurNeural",
        "ta": "ta-IN-ValluvarNeural",
        "ml": "ml-IN-MidhunNeural",
        "kn": "kn-IN-GaganNeural",
        "en": "en-US-AndrewMultilingualNeural",
    }.get(lang_k, "te-IN-MohanNeural")

    if voice.startswith("gtts:"):
        g_lang = voice.split(":", 1)[1] or lang_k
        try:
            ok_g = await asyncio.to_thread(_download_gtts_sync, clean_txt, g_lang, mp3_out, rate)
            if ok_g:
                return
        except Exception:
            pass
        voice = native_fallback

    last_exc = None
    for v_cand in (voice, native_fallback):
        try:
            await edge_tts.Communicate(clean_txt, voice=v_cand, rate=rate, pitch=pitch).save(mp3_out)
            if os.path.exists(mp3_out) and os.path.getsize(mp3_out) > 256:
                return
        except Exception as exc:
            last_exc = exc
            continue
    try:
        import sys as _sys
        if _sys.platform == "darwin":
            aiff_tmp = mp3_out + ".aiff"
            subprocess.run(["say", "-o", aiff_tmp, clean_txt], check=True)
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", aiff_tmp, mp3_out], check=True)
            if os.path.exists(aiff_tmp):
                os.remove(aiff_tmp)
            if os.path.exists(mp3_out) and os.path.getsize(mp3_out) > 256:
                return
    except Exception:
        pass
    if last_exc:
        raise last_exc


def beats_to_dicts(beats: List[RecapBeat]) -> List[Dict[str, Any]]:
    return [
        {
            "index": b.index,
            "narration": b.narration,
            "tts_narration": b.tts_narration,
            "scene_start": round(float(b.scene_start), 2),
            "scene_end": round(float(b.scene_end), 2),
            "shot_mode": b.shot_mode,
            "is_title_card": bool(b.is_title_card),
            "is_cliffhanger": bool(b.is_cliffhanger),
            "cta_narration": b.cta_narration,
            "chapter_label": b.chapter_label,
            "poster_path": b.poster_path,
        }
        for b in (beats or [])
    ]


def dicts_to_beats(items: List[Dict[str, Any]]) -> List[RecapBeat]:
    out: List[RecapBeat] = []
    for pos, d in enumerate(items or []):
        out.append(RecapBeat(
            index=int(d.get("index") or (pos + 1)),
            narration=str(d.get("narration") or "").strip(),
            tts_narration=str(d.get("tts_narration") or "").strip(),
            scene_start=float(d.get("scene_start") or 0.0),
            scene_end=float(d.get("scene_end") or 6.0),
            shot_mode=str(d.get("shot_mode") or "scene_wide"),
            is_title_card=bool(d.get("is_title_card", pos == 0)),
            is_cliffhanger=bool(d.get("is_cliffhanger", pos == len(items) - 1)),
            cta_narration=str(d.get("cta_narration") or ""),
            chapter_label=str(d.get("chapter_label") or f"Scene {pos + 1}"),
            poster_path=str(d.get("poster_path") or "").strip(),
        ))
    return out


def generate_recap_script_only(
    movie_video_path: str,
    movie_name: str,
    industry: str = "South Korea",
    release_year: str = "2026",
    language: str = "te",
    part: int = 1,
    num_parts: int = 2,
    target_duration: float = 265.0,
    enable_title_ocr: bool = True,
    llm_director: Any = None,
    temp_dir: str = "temp/script_preview",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    script_tone: str = "viral_hook",
    lang_mix: str = "natural_mix",
    script_style: str = "native",
) -> Dict[str, Any]:
    """Runs Step 2 script generation (multi-source story browse + Whisper + OCR + DP-synced Qwen2.5-1.5B recap)."""
    from .story_browser import browse_story_knowledge, clean_movie_title, download_title_poster

    cleaned_title, inferred_yr = clean_movie_title(movie_name)
    if cleaned_title:
        movie_name = cleaned_title
    if not str(release_year or "").strip() and inferred_yr:
        release_year = inferred_yr
    os.makedirs(temp_dir, exist_ok=True)
    if progress_cb:
        progress_cb(6, f"Browsing film & TV story sources for '{movie_name}'...")
    story_info = browse_story_knowledge(movie_name, release_year=release_year, industry=industry)
    info = _ffprobe_info(movie_video_path)
    movie_dur = float((info.get("format") or {}).get("duration") or _ffprobe_duration(movie_video_path) or 0.0)
    if progress_cb:
        progress_cb(12, f"Extracting subtitles/speech from '{movie_name}'...")
    srt_path = os.path.join(temp_dir, "extracted_script.srt")
    cues = extract_subtitles_from_movie(movie_video_path, srt_path, progress_cb=progress_cb)
    title_hit = None
    if enable_title_ocr:
        if progress_cb:
            progress_cb(41, f"Scanning opening frames for '{movie_name}' title screen...")
        title_hit = find_movie_title_card_ocr(movie_video_path, movie_name, movie_dur, progress_cb=progress_cb, quick_opening_only=True)
    poster_local = ""
    if not title_hit and story_info.get("poster_url"):
        poster_local = download_title_poster(story_info["poster_url"], os.path.join(temp_dir, "title_poster.jpg")) or ""
    if progress_cb:
        progress_cb(60, "Scanning scene keyframes with CineCut AI...")
    beats = generate_recap_beat_plan_from_cues(
        cues=cues,
        duration_sec=movie_dur,
        movie_name=movie_name,
        industry=industry,
        release_year=release_year,
        title_hit=title_hit,
        language=language,
        part=part,
        num_parts=num_parts,
        target_duration=target_duration,
        llm_director=llm_director,
        video_path=movie_video_path,
        script_tone=script_tone,
        lang_mix=lang_mix,
        progress_cb=progress_cb,
        story_info=story_info,
        script_style=script_style,
        poster_path=poster_local,
    )
    if progress_cb:
        progress_cb(100, f"Script ready ({len(beats)} timed scenes)")

    def _srt_ts(sec: float) -> str:
        t = max(0.0, float(sec))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = int(t % 60)
        ms = int(round((t - int(t)) * 1000)) % 1000
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    cast_summary = str(story_info.get("cast_summary") or "").strip()
    lines_txt = [f"{movie_name} ({release_year} {industry}) — Viral Chronological Narration Script ({script_tone})", "=" * 72]
    if cast_summary:
        lines_txt.append(f"Cast & Characters: {cast_summary}")
    lines_txt.append("")
    srt_lines: List[str] = []
    for b in beats:
        ts_str = f"[{int(b.scene_start // 60):02d}:{int(b.scene_start % 60):02d} - {int(b.scene_end // 60):02d}:{int(b.scene_end % 60):02d}]"
        lines_txt.append(f"Scene {b.index:02d} {ts_str} ({b.chapter_label})")
        lines_txt.append(b.narration)
        if b.is_cliffhanger and b.cta_narration:
            lines_txt.append(f"[CLIFFHANGER CTA]: {b.cta_narration}")
        lines_txt.append("")
        srt_lines.append(f"{b.index}\n{_srt_ts(b.scene_start)} --> {_srt_ts(max(b.scene_start + 1.0, b.scene_end))}\n{b.narration}\n")
    est_words = sum(len(str(b.narration or "").split()) for b in beats)
    est_sec = round((est_words / 2.35) + (len(beats) * 0.28), 1)
    return {
        "beats": beats_to_dicts(beats),
        "script_text": "\n".join(lines_txt),
        "srt_text": "\n".join(srt_lines),
        "movie_duration": movie_dur,
        "estimated_duration_sec": est_sec,
        "estimated_words": est_words,
        "title_card_hit": title_hit,
        "story_sources": list(story_info.get("sources_used") or []),
        "resolved_title": str(story_info.get("title_resolved") or movie_name),
        "movie_name": movie_name,
        "cast": list(story_info.get("cast") or []),
        "cast_summary": cast_summary,
    }


def synthesize_beats_voiceover(
    beats: List[RecapBeat],
    temp_dir: str,
    language: str = "te",
    rate: str = "",
    pitch: str = "",
    voice_mode: str = "natural",
    voice_id: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> float:
    """
    Synthesizes realistic Natural Studio or AI-Generated Edge TTS audio for every beat,
    computes exact durations & synced word lists, and returns total timeline length.
    """
    os.makedirs(temp_dir, exist_ok=True)
    voice, prof_rate, prof_pitch = resolve_voice_profile(voice_mode=voice_mode, voice_id=voice_id, language=language)
    rate = rate or prof_rate
    pitch = pitch or prof_pitch

    async def _run_all():
        sem = asyncio.Semaphore(4)
        done_cnt = 0

        async def _synth_one(i: int, beat: RecapBeat) -> None:
            nonlocal done_cnt
            async with sem:
                raw_mp3 = os.path.join(temp_dir, f"vo_raw_{i:02d}.mp3")
                clean_wav = os.path.join(temp_dir, f"vo_{i:02d}.wav")
                spoken_txt = (beat.tts_narration or beat.narration)
                await synthesize_single_tts_audio(spoken_txt, raw_mp3, voice, rate, pitch, language=language)
                dur = await asyncio.to_thread(_trim_silence_and_measure, raw_mp3, clean_wav)
                beat.audio_path = clean_wav
                beat.audio_dur = dur

                if beat.is_cliffhanger and beat.cta_narration:
                    cta_raw = os.path.join(temp_dir, f"vo_cta_raw_{i:02d}.mp3")
                    cta_wav = os.path.join(temp_dir, f"vo_cta_{i:02d}.wav")
                    await synthesize_single_tts_audio(beat.cta_narration, cta_raw, voice, "+8%", pitch, language=language)
                    cta_dur = await asyncio.to_thread(_trim_silence_and_measure, cta_raw, cta_wav)
                    beat.cta_audio_path = cta_wav
                    beat.cta_audio_dur = cta_dur
                done_cnt += 1
                if progress_cb:
                    progress_cb(20 + int((done_cnt / max(1, len(beats))) * 18), f"Synthesizing {language.upper()} VO beat {done_cnt}/{len(beats)}...")

        await asyncio.gather(*(_synth_one(i, b) for i, b in enumerate(beats)))

    asyncio.run(_run_all())

    timeline_cursor = 0.0
    for beat in beats:
        gap = 0.04
        slot_dur = beat.audio_dur + gap
        beat.words = _build_word_timings(beat.narration, beat.audio_dur, start_offset=timeline_cursor)
        timeline_cursor += slot_dur
        if beat.is_cliffhanger and beat.cta_narration and beat.cta_audio_dur > 0:
            cta_gap = 0.45  # Keep crisp final frame hold
            beat.cta_words = _build_word_timings(beat.cta_narration, beat.cta_audio_dur, start_offset=timeline_cursor)
            timeline_cursor += beat.cta_audio_dur + cta_gap
    return round(timeline_cursor, 3)


def _find_bright_scene_window(
    cap: cv2.VideoCapture,
    scene_start: float,
    scene_end: float,
    needed_dur: float,
    movie_dur: float,
) -> Tuple[float, float]:
    """
    Checks sampled frames STRICTLY inside [scene_start, scene_end] so narration never drifts into
    the next scene while avoiding pitch-black opening frames.
    """
    best_t = max(0.0, scene_start)
    best_score = -1.0
    span = max(1.0, scene_end - scene_start)
    search_end_off = max(0.4, min(span * 0.55, span - 1.2))
    for off in np.linspace(0.0, search_end_off, 5):
        probe = max(0.0, min(movie_dur - 1.5, scene_start + float(off)))
        cap.set(cv2.CAP_PROP_POS_MSEC, probe * 1000.0)
        ret, fr = cap.read()
        if not ret or fr is None:
            continue
        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        luma = float(gray.mean())
        contrast = float(gray.std())
        score = luma + contrast * 1.4
        if luma >= 30.0 and contrast >= 16.0:
            return probe, min(movie_dur, probe + max(needed_dur, span))
        if score > best_score:
            best_score = score
            best_t = probe
    return best_t, min(movie_dur, best_t + max(needed_dur, span))


def _analyze_clip_subjects(
    cap: cv2.VideoCapture,
    yunet: Any,
    yolo: Any,
    t0: float,
    dur: float,
    src_w: int,
    src_h: int,
    subject_fps: float = 2.0,
    use_yolo: bool = True,
) -> Dict[str, Any]:
    """
    Analyzes faces & people across [t0, t0 + dur] at adaptive fps using YuNet + optional YOLOv8n
    to drive smooth camera pan tracking OR crisp two-speaker alternation cuts.
    """
    steps = max(4, min(14, int(dur * max(1.0, subject_fps))))
    sample_ts = np.linspace(t0 + 0.15, t0 + max(0.3, dur - 0.15), steps)
    raw_xs: List[Optional[float]] = []
    sal_xs: List[float] = []
    two_speaker_pairs: List[Tuple[float, float]] = []
    prev_cx: Optional[float] = None
    prev_gray = None

    for ts in sample_ts:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
        ret, fr = cap.read()
        if not ret or fr is None:
            raw_xs.append(None)
            continue

        h, w = fr.shape[:2]
        if w > 640:
            sc = 640.0 / float(w)
            det_w, det_h = 640, max(64, int(round(h * sc)))
            det_fr = cv2.resize(fr, (det_w, det_h), interpolation=cv2.INTER_AREA)
        else:
            det_w, det_h = w, h
            det_fr = fr
        det_area = float(max(1, det_w * det_h))
        cands: List[Tuple[float, float, float]] = []

        if yunet is not None:
            try:
                yunet.setInputSize((det_w, det_h))
                _, faces = yunet.detect(det_fr)
                if faces is not None:
                    for f in faces:
                        fx, fy, fw, fh, conf = float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[14])
                        cands.append(((fx + fw * 0.5) / det_w, max(1e-5, (fw * fh) / det_area), conf))
            except Exception:
                pass

        if use_yolo and not cands and yolo is not None:
            try:
                preds = yolo.predict(det_fr, classes=[0], conf=0.30, imgsz=320, verbose=False)
                if preds and preds[0].boxes is not None and len(preds[0].boxes) > 0:
                    xyxy = preds[0].boxes.xyxy.cpu().numpy()
                    confs = preds[0].boxes.conf.cpu().numpy()
                    for box, c in zip(xyxy, confs):
                        bw = max(1.0, float(box[2] - box[0]))
                        bh = max(1.0, float(box[3] - box[1]))
                        cands.append((((float(box[0]) + float(box[2])) * 0.5) / det_w, (bw * bh) / det_area, float(c)))
            except Exception:
                pass

        if len(cands) >= 2:
            s_cands = sorted(cands, key=lambda d: d[0])
            lx, rx = s_cands[0][0], s_cands[-1][0]
            if (rx - lx) >= 0.24:
                two_speaker_pairs.append((lx, rx))

        best = _pick_best_detection(cands, prev_cx) if cands else None
        gray_det = cv2.cvtColor(det_fr, cv2.COLOR_BGR2GRAY)
        if best is not None:
            prev_cx = max(0.08, min(0.92, float(best)))
            raw_xs.append(prev_cx)
        else:
            raw_xs.append(None)
            lap = np.abs(cv2.Laplacian(gray_det, cv2.CV_32F))
            sharp_m = cv2.GaussianBlur(lap, (21, 21), 0)
            mot_m = (
                cv2.GaussianBlur(cv2.absdiff(gray_det, prev_gray).astype(np.float32), (21, 21), 0)
                if (prev_gray is not None and prev_gray.shape == gray_det.shape)
                else np.zeros_like(sharp_m)
            )
            comb = (sharp_m / (sharp_m.max() + 1e-5)) * 0.55 + (mot_m / (mot_m.max() + 1e-5)) * 0.45
            proj = comb.sum(axis=0)
            tot_p = float(proj.sum())
            if tot_p > 0.0:
                sal_cx = (0.5 * float(np.argmax(proj)) + 0.5 * float(np.sum(np.arange(det_w) * proj) / tot_p)) / float(det_w)
                sal_xs.append(max(0.10, min(0.90, sal_cx)))
        prev_gray = gray_det

    # Zero-lag forward+backward smoothing anchored strictly on verified detections or visual motion saliency
    valid_idxs = [i for i, v in enumerate(raw_xs) if v is not None]
    sal_anchor = float(np.median(sal_xs)) if sal_xs else 0.5
    filled = [
        (raw_xs[i] if raw_xs[i] is not None else (raw_xs[min(valid_idxs, key=lambda vi: abs(vi - i))] if valid_idxs else sal_anchor))
        for i in range(len(raw_xs))
    ] or [sal_anchor]
    fwd = list(filled)
    bwd = list(filled)
    for k in range(1, len(filled)):
        fwd[k] = 0.65 * fwd[k] + 0.35 * fwd[k - 1]
    for k in range(len(filled) - 2, -1, -1):
        bwd[k] = 0.65 * bwd[k] + 0.35 * bwd[k + 1]
    smooth_x = [round(max(0.08, min(0.92, 0.5 * (f + b))), 4) for f, b in zip(fwd, bwd)]

    span_x = (max(smooth_x) - min(smooth_x)) if smooth_x else 0.0
    speaker_a = float(np.median([p[0] for p in two_speaker_pairs])) if two_speaker_pairs else None
    speaker_b = float(np.median([p[1] for p in two_speaker_pairs])) if two_speaker_pairs else None
    return {
        "smooth_x": smooth_x,
        "median_x": float(np.median(smooth_x)) if smooth_x else 0.5,
        "span_x": span_x,
        "has_two_speakers": len(two_speaker_pairs) >= max(2, steps // 4),
        "speaker_a_x": speaker_a,
        "speaker_b_x": speaker_b,
    }


def _crop_x_for_focus(focus_x: float, crop_w: int, src_w: int) -> int:
    cx_px = focus_x * src_w
    return int(max(0, min(src_w - crop_w, round(cx_px - crop_w / 2.0))))


def _render_subscribe_bell_overlay_pngs(
    frames_dir: str,
    total_frames: int,
    width: int = 860,
    height: int = 230,
    fps: int = 30,
) -> str:
    """
    Generates crisp 2x supersampled vector RGBA frames for a dark-glass YouTube-style
    Subscribe Pill + Animated Ringing Bell Icon (zero emojis, pure geometric Pillow vector art).
    Returns FFmpeg frame pattern path.
    """
    os.makedirs(frames_dir, exist_ok=True)
    pattern = os.path.join(frames_dir, "sub_%04d.png")
    # Pre-render a smooth 30-frame 1.0s cycle, plus pop-in first 12 frames, and reuse/symlink
    # For blazing speed: render 45 unique frames & loop smoothly after frame 45
    unique_count = min(total_frames, 45)
    S = 2  # Supersampling scale
    W, H = width * S, height * S

    # Load clean sans/Telugu bold font
    font_en = None
    font_sub = None
    for fp in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.exists(fp):
            try:
                font_en = ImageFont.truetype(fp, 44 * S)
                font_sub = ImageFont.truetype(fp, 24 * S)
                break
            except Exception:
                pass
    if font_en is None:
        font_en = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    # Track already rendered first 45 frames
    for idx in range(total_frames):
        frame_path = os.path.join(frames_dir, f"sub_{idx:04d}.png")
        if idx >= unique_count:
            src_idx = 15 + ((idx - 15) % max(1, unique_count - 15))
            src_file = os.path.join(frames_dir, f"sub_{src_idx:04d}.png")
            shutil.copy2(src_file, frame_path)
            continue

        # Pop-in curve over first 12 frames
        if idx < 12:
            t_pop = idx / 11.0
            # Gentle overshoot spring
            scale = 0.55 + 0.45 * (1.0 - math.pow(1.0 - t_pop, 3)) + 0.04 * math.sin(t_pop * math.pi)
            alpha_mul = min(1.0, idx / 6.0)
        else:
            scale = 1.0 + 0.018 * math.sin((idx - 12) * 0.25)
            alpha_mul = 1.0

        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)

        # Pill geometry centered inside (W, H)
        pw = int(780 * S * min(1.05, scale))
        ph = int(156 * S * min(1.05, scale))
        px0 = (W - pw) // 2
        py0 = (H - ph) // 2
        px1 = px0 + pw
        py1 = py0 + ph
        rad = ph // 2

        # Outer crimson-amber glow halo
        glow_a = int((70 + 35 * math.sin(idx * 0.3)) * alpha_mul)
        draw.rounded_rectangle([px0 - 10 * S, py0 - 10 * S, px1 + 10 * S, py1 + 10 * S], radius=rad + 10 * S, fill=(235, 30, 48, glow_a))
        # Main dark glass container + vivid crimson action pill
        draw.rounded_rectangle([px0, py0, px1, py1], radius=rad, fill=(18, 20, 28, int(238 * alpha_mul)), outline=(255, 255, 255, int(75 * alpha_mul)), width=3 * S)

        # Left red SUBSCRIBE button capsule inside container
        btn_pad = 14 * S
        bx0, by0 = px0 + btn_pad, py0 + btn_pad
        bx1, by1 = px1 - int(185 * S * scale), py1 - btn_pad
        draw.rounded_rectangle([bx0, by0, bx1, by1], radius=(by1 - by0) // 2, fill=(228, 22, 42, int(255 * alpha_mul)))

        # Crisp text centered in crimson capsule
        lbl = "SUBSCRIBE"
        sub_lbl = "PART 2 COMING SOON"
        lb_bbox = draw.textbbox((0, 0), lbl, font=font_en)
        sb_bbox = draw.textbbox((0, 0), sub_lbl, font=font_sub)
        lw = lb_bbox[2] - lb_bbox[0]
        sw = sb_bbox[2] - sb_bbox[0]
        bcx = (bx0 + bx1) // 2
        bcy = (by0 + by1) // 2
        draw.text((bcx - lw // 2, bcy - 36 * S), lbl, font=font_en, fill=(255, 255, 255, int(255 * alpha_mul)))
        draw.text((bcx - sw // 2, bcy + 16 * S), sub_lbl, font=font_sub, fill=(255, 232, 165, int(240 * alpha_mul)))

        # Right side: Vector Ringing Bell Icon in circular amber-gold badge
        bell_cx = (bx1 + px1) // 2 - 4 * S
        bell_cy = H // 2
        bell_r = int(54 * S * scale)
        draw.ellipse([bell_cx - bell_r, bell_cy - bell_r, bell_cx + bell_r, bell_cy + bell_r], fill=(245, 180, 32, int(245 * alpha_mul)))

        # Render bell body on temp rotated patch for ultra-clean bell oscillation
        bell_sz = 110 * S
        b_img = Image.new("RGBA", (bell_sz, bell_sz), (0, 0, 0, 0))
        bd = ImageDraw.Draw(b_img)
        bc = bell_sz // 2
        # Bell dome + skirt (dark charcoal for high contrast against amber badge)
        col_dark = (22, 18, 12, int(255 * alpha_mul))
        bd.pieslice([bc - 24 * S, bc - 28 * S, bc + 24 * S, bc + 16 * S], 180, 360, fill=col_dark)
        bd.polygon([(bc - 24 * S, bc - 6 * S), (bc + 24 * S, bc - 6 * S), (bc + 32 * S, bc + 20 * S), (bc - 32 * S, bc + 20 * S)], fill=col_dark)
        bd.rounded_rectangle([bc - 34 * S, bc + 16 * S, bc + 34 * S, bc + 25 * S], radius=4 * S, fill=col_dark)
        # Top handle & bottom clapper
        bd.ellipse([bc - 6 * S, bc - 35 * S, bc + 6 * S, bc - 23 * S], fill=col_dark)
        bd.chord([bc - 11 * S, bc + 20 * S, bc + 11 * S, bc + 36 * S], 0, 180, fill=col_dark)

        ring_deg = 16.0 * math.sin(idx * 0.72) if idx >= 10 else 0.0
        b_rot = b_img.rotate(ring_deg, resample=Image.BICUBIC)
        canvas.alpha_composite(b_rot, (bell_cx - bell_sz // 2, bell_cy - bell_sz // 2))

        # Pulsing ring wave arcs around bell when ringing
        if idx >= 10 and (idx % 12) < 9:
            arc_alpha = int(210 * (1.0 - (idx % 12) / 9.0) * alpha_mul)
            r_arc = bell_r + 12 * S + int((idx % 12) * 2.5 * S)
            draw.arc([bell_cx - r_arc, bell_cy - r_arc, bell_cx + r_arc, bell_cy + r_arc], -35, 35, fill=(255, 224, 90, arc_alpha), width=5 * S)
            draw.arc([bell_cx - r_arc, bell_cy - r_arc, bell_cx + r_arc, bell_cy + r_arc], 145, 215, fill=(255, 224, 90, arc_alpha), width=5 * S)

        out_small = canvas.resize((width, height), Image.LANCZOS)
        out_small.save(frame_path)

    return pattern


def _prepare_recap_clip_plan(
    cap: cv2.VideoCapture,
    video_path: str,
    beat: RecapBeat,
    movie_dur: float,
    src_w: int,
    src_h: int,
    yunet: Any,
    yolo: Any,
    subject_fps: float = 2.0,
    use_yolo: bool = True,
) -> Dict[str, Any]:
    """Computes bright non-ad window + YuNet/YOLO framing plan before parallel FFmpeg rendering."""
    pad_val = max(0.04, float(getattr(beat, "hold_pad", 0.0) or 0.0))
    main_dur = beat.audio_dur + pad_val
    cta_dur = (beat.cta_audio_dur + 0.45) if (beat.is_cliffhanger and beat.cta_audio_dur > 0) else 0.0
    total_dur = main_dur + cta_dur

    if beat.is_title_card:
        span_avail = max(0.5, beat.scene_end - beat.scene_start)
        clip_dur = max(3.5, total_dur)
        clip_t0 = max(0.0, beat.scene_start)
        title_pts_mul = min(1.8, max(1.0, clip_dur / span_avail))
    else:
        clip_t0, _ = _find_bright_scene_window(cap, beat.scene_start, beat.scene_end, main_dur, movie_dur)
        clip_dur = total_dur
        title_pts_mul = 1.0

    sub_info = None
    avg_luma = 80.0
    if not beat.is_title_card:
        sub_info = _analyze_clip_subjects(
            cap, yunet, yolo, clip_t0, min(clip_dur, 12.0), src_w, src_h,
            subject_fps=subject_fps, use_yolo=use_yolo,
        )
        cap.set(cv2.CAP_PROP_POS_MSEC, (clip_t0 + 0.5) * 1000.0)
        r_l, fr_l = cap.read()
        if r_l and fr_l is not None:
            avg_luma = float(cv2.cvtColor(fr_l, cv2.COLOR_BGR2GRAY).mean())

    return {
        "main_dur": main_dur,
        "cta_dur": cta_dur,
        "clip_t0": clip_t0,
        "clip_dur": clip_dur,
        "title_pts_mul": title_pts_mul,
        "sub_info": sub_info,
        "avg_luma": avg_luma,
    }


def _render_single_recap_clip(
    video_path: str,
    beat: RecapBeat,
    clip_out_path: str,
    movie_dur: float,
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    yunet: Any,
    yolo: Any,
    temp_dir: str,
    plan: Optional[Dict[str, Any]] = None,
    fps: int = 30,
) -> None:
    """
    Renders one precision 9:16 cinema-framed visual beat using precomputed subject tracking plan.
    """
    if plan is None:
        cap = cv2.VideoCapture(video_path)
        plan = _prepare_recap_clip_plan(cap, video_path, beat, movie_dur, src_w, src_h, yunet, yolo)
        cap.release()

    main_dur = plan["main_dur"]
    cta_dur = plan["cta_dur"]
    clip_t0 = plan["clip_t0"]
    clip_dur = plan["clip_dur"]
    title_pts_mul = plan["title_pts_mul"]
    sub_info = plan["sub_info"]
    avg_luma = plan["avg_luma"]

    # Clamp end inside movie runtime; for cliffhanger hold the sharp realization frame into CTA blur
    if beat.is_title_card:
        raw_grab_dur = beat.scene_end - beat.scene_start
    elif beat.is_cliffhanger and cta_dur > 0.5:
        raw_grab_dur = main_dur + 0.3
    else:
        raw_grab_dur = clip_dur
    if clip_t0 + raw_grab_dur > movie_dur - 0.5:
        clip_t0 = max(0.0, movie_dur - raw_grab_dur - 1.0)

    from video_editor.low_spec_optimizer import HardwareOptimizer
    enc_args = HardwareOptimizer.get_fast_h264_args(intermediate=True)
    cpu_fallback = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p", "-threads", "0"]

    def _run_enc(cmd_base: list, cmd_tail: list) -> None:
        r = run_ffmpeg([*cmd_base, *enc_args, *cmd_tail], capture_output=True)
        if r.returncode != 0:
            run_ffmpeg([*cmd_base, *cpu_fallback, *cmd_tail], capture_output=True, check=True)

    fg_h = int(round(target_h * 0.60)) // 2 * 2 if not beat.is_title_card else int(round(target_w * (src_h / float(max(1, src_w)))))
    fg_h = max(240, min(target_h - 120, (fg_h // 2) * 2))
    fg_y = max(40, (target_h - fg_h) // 2 - (int(round(target_h * 0.036)) if not beat.is_title_card else int(round(target_h * 0.02))))

    if beat.is_title_card:
        if beat.poster_path and os.path.isfile(beat.poster_path):
            from PIL import ImageFilter as _ImageFilter
            poster_card_out = os.path.join(temp_dir, "title_poster_frame.jpg")
            p_raw = Image.open(beat.poster_path).convert("RGB")
            bg = p_raw.resize((270, 480), Image.BILINEAR).filter(_ImageFilter.GaussianBlur(radius=14)).resize((target_w, target_h), Image.BILINEAR)
            bg = Image.blend(bg, Image.new("RGB", (target_w, target_h), (8, 8, 12)), 0.35)
            pw = int(target_w * 0.78)
            ph = max(220, min(int(target_h * 0.62), int(round(pw * (p_raw.height / float(max(1, p_raw.width)))))))
            p_fg = p_raw.resize((pw, ph), Image.LANCZOS)
            px = (target_w - pw) // 2
            py = max(70, (target_h - ph) // 2 - int(round(target_h * 0.04)))
            draw_c = ImageDraw.Draw(bg)
            draw_c.rounded_rectangle([px - 6, py - 6, px + pw + 6, py + ph + 6], radius=16, fill=(245, 185, 11))
            bg.paste(p_fg, (px, py))
            bg.save(poster_card_out, format="JPEG", quality=92)
            fc_post = (
                f"[0:v]fps={fps},scale={int(target_w*1.08)}:{int(target_h*1.08)}:flags=bilinear,"
                f"crop={target_w}:{target_h}:x='(iw-ow)/2':y='(ih-oh)/2',"
                f"fade=t=in:st=0:d=0.35,format=yuv420p[vout]"
            )
            _run_enc(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-t", f"{clip_dur:.3f}", "-i", poster_card_out, "-filter_complex", fc_post, "-map", "[vout]", "-an", "-t", f"{clip_dur:.3f}"],
                [clip_out_path],
            )
            return

        # Full-width unclipped title card over 4x downscaled blurry backdrop -> 16x faster CPU blur!
        fc = (
            f"[0:v]setpts={title_pts_mul:.3f}*(PTS-STARTPTS),fps={fps},split=2[bg][fg];"
            f"[bg]scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,"
            f"crop=270:480,boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear,eq=brightness=-0.28:saturation=0.8[bgf];"
            f"[fg]scale={target_w}:{fg_h}:flags=bilinear,"
            f"scale=iw*1.06:ih*1.06:flags=bilinear,crop={target_w}:{fg_h}[fgf];"
            f"[bgf][fgf]overlay=0:{fg_y}:shortest=1[base];"
            f"[base]fade=t=in:st=0:d=0.35,format=yuv420p[vout]"
        )
        _run_enc(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{clip_t0:.3f}", "-t", f"{raw_grab_dur + 0.5:.3f}", "-i", video_path, "-filter_complex", fc, "-map", "[vout]", "-an", "-t", f"{clip_dur:.3f}"],
            [clip_out_path],
        )
        return

    # Dynamic framing over widescreen source (single-pass decode + crop + blur)
    if beat.shot_mode == "scene_wide" and not (sub_info and sub_info["has_two_speakers"]):
        crop_w = min(src_w, int(round(src_h * 1.48)) // 2 * 2)
    else:
        crop_w = min(src_w, int(round(src_h * (target_w / float(fg_h)))) // 2 * 2)

    sx = sub_info["smooth_x"] if sub_info else [0.5]
    med_x = sub_info["median_x"] if sub_info else 0.5
    has_two = bool(sub_info and sub_info["has_two_speakers"])
    cut_t = round(main_dur * 0.48, 3)

    if beat.shot_mode == "two_speaker_cut" and has_two:
        x_a = _crop_x_for_focus(sub_info["speaker_a_x"] or 0.30, crop_w, src_w)
        x_b = _crop_x_for_focus(sub_info["speaker_b_x"] or 0.70, crop_w, src_w)
        crop_expr = f"if(lt(t,{cut_t}),{x_a},{x_b})"
    elif beat.shot_mode == "track_pan" and len(sx) >= 2 and abs(sx[-1] - sx[0]) >= 0.04:
        x0 = _crop_x_for_focus(sx[0], crop_w, src_w)
        x_mid = _crop_x_for_focus(sx[len(sx) // 2], crop_w, src_w)
        x1 = _crop_x_for_focus(sx[-1], crop_w, src_w)
        t_mid = max(0.3, round(clip_dur * 0.5, 3))
        crop_expr = (
            f"if(lt(t,{t_mid}),"
            f"{x0}+({x_mid}-{x0})*(t/{t_mid}),"
            f"{x_mid}+({x1}-{x_mid})*min(1,(t-{t_mid})/{max(0.3, clip_dur - t_mid):.3f}))"
        )
    else:
        # Hold dead-on the detected focal center (do not pull frame off-center on steady shots)
        x_base = _crop_x_for_focus(med_x, crop_w, src_w)
        crop_expr = str(x_base)

    # Gentle shadow recovery on dim night/interior shots without washing bright daylight
    fg_grade = "eq=brightness=0.05:gamma=1.14:contrast=1.06" if avg_luma < 56.0 else "null"
    bg_bright = "-0.16" if avg_luma < 56.0 else "-0.22"

    # 4x downscaled boxblur for 16x speed while preserving rich dark cinema ambient aura
    base_vf = (
        f"[0:v]fps={fps},setpts=PTS-STARTPTS,split=2[bg][fg];"
        f"[bg]scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,"
        f"crop=270:480,boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear,eq=brightness={bg_bright}:saturation=0.88[bgf];"
        f"[fg]crop=w={crop_w}:h={src_h}:x='{crop_expr}':y=0,"
        f"scale={target_w}:{fg_h}:flags=bilinear,{fg_grade}[fgf];"
        f"[bgf][fgf]overlay=0:{fg_y}:shortest=1[composed]"
    )

    if beat.is_cliffhanger and cta_dur > 0.5:
        blur_t = round(main_dur, 3)
        cta_frames = max(60, int(round(cta_dur * fps)) + 30)
        ov_dir = os.path.join(temp_dir, "subscribe_ov")
        ov_w = max(480, int(round(target_w * 0.796)) // 2 * 2)
        ov_h = max(140, int(round(ov_w * 0.267)) // 2 * 2)
        ov_y = int(round(target_h * 0.51))
        ov_pattern = _render_subscribe_bell_overlay_pngs(ov_dir, cta_frames, width=ov_w, height=ov_h, fps=fps)

        fc_cliff = (
            f"{base_vf};"
            f"[composed]tpad=stop_mode=clone:stop_duration={cta_dur + 1.0:.2f},split=2[sharp][to_blur];"
            f"[to_blur]scale=270:480:flags=fast_bilinear,boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear,eq=brightness=-0.06:saturation=0.85[blurred];"
            f"[sharp][blurred]blend=all_expr='if(lt(T,{blur_t}),A,if(lt(T,{blur_t + 0.55:.3f}),A*(1-(T-{blur_t})/{0.55})+B*((T-{blur_t})/{0.55}),B))'[blended];"
            f"[1:v]setpts=PTS-STARTPTS+{blur_t:.3f}/TB[subov];"
            f"[blended][subov]overlay=(W-w)/2:{ov_y}:enable='gte(t,{blur_t})':eof_action=repeat,format=yuv420p[vout]"
        )
        _run_enc(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{clip_t0:.3f}", "-t", f"{raw_grab_dur + 0.5:.3f}", "-i", video_path, "-framerate", str(fps), "-i", ov_pattern, "-filter_complex", fc_cliff, "-map", "[vout]", "-an", "-t", f"{clip_dur:.3f}"],
            [clip_out_path],
        )
    else:
        # Dynamic multi-cut pacing inside long (>=4.2s) beats so viewers get snappy ~2.4s-3.0s cuts instead of staring at one static shot
        if clip_dur >= 4.2:
            cut_t1 = round(clip_dur * 0.48, 3)
            punch_expr = (
                f"if(lt(t,{cut_t1}),({crop_expr}),"
                f"max(0,min({src_w - int(crop_w * 0.90)},({crop_expr})+{int(crop_w * 0.05)})))"
            )
            w_expr = f"if(lt(t,{cut_t1}),{crop_w},{max(64, int(crop_w * 0.90) // 2 * 2)})"
            fc_std = (
                f"[0:v]fps={fps},setpts=PTS-STARTPTS,split=2[bg][fg];"
                f"[bg]scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,"
                f"crop=270:480,boxblur=6:2,scale={target_w}:{target_h}:flags=bilinear,eq=brightness={bg_bright}:saturation=0.88[bgf];"
                f"[fg]crop=w='{w_expr}':h={src_h}:x='{punch_expr}':y=0,"
                f"scale={target_w}:{fg_h}:flags=bilinear,{fg_grade}[fgf];"
                f"[bgf][fgf]overlay=0:{fg_y}:shortest=1,format=yuv420p[vout]"
            )
        else:
            fc_std = f"{base_vf};[composed]format=yuv420p[vout]"
        loop_args = ["-stream_loop", "-1"] if raw_grab_dur >= max(1.0, movie_dur - 1.0) else []
        _run_enc(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *loop_args, "-ss", f"{clip_t0:.3f}", "-t", f"{raw_grab_dur + 0.5:.3f}", "-i", video_path, "-filter_complex", fc_std, "-map", "[vout]", "-an", "-t", f"{clip_dur:.3f}"],
            [clip_out_path],
        )


def _generate_recap_ass_subtitles(
    beats: List[RecapBeat],
    ass_out_path: str,
    language: str,
    target_w: int,
    target_h: int,
    caption_preset: str = "slumart",
    caption_position: str = "bottom",
    caption_scale: float = 1.0,
    video_path_for_analysis: Optional[str] = None,
) -> str:
    """
    Generates crisp word-synced subtitles faithfully honoring the user's selected
    preset (colors, font, box/outline, scale) and placement (`bottom`, `top`, `middle`, `smart`),
    plus CliffAboveBlur CTA layer for Part 1 cliffhanger popups.
    """
    standard_words: List[Dict[str, Any]] = []
    cta_words: List[Dict[str, Any]] = []
    for b in beats:
        standard_words.extend(b.words)
        if b.cta_words:
            cta_words.extend(b.cta_words)

    eff_scale = max(0.55, min(2.0, float(caption_scale or 1.0)))
    sub_gen = SubtitleGenerator({
        "subtitles": {
            "preset": caption_preset or "slumart",
            "position": caption_position or "bottom",
            "caption_scale": eff_scale,
            "margin_v": 230,
        }
    })
    tmp_std = ass_out_path + ".std.ass"
    sub_gen.generate_ass(
        words=standard_words,
        output_ass_path=tmp_std,
        video_width=target_w,
        video_height=target_h,
        video_path_for_analysis=video_path_for_analysis,
        custom_placement=caption_position or "bottom",
        language_hint=language,
    )
    with open(tmp_std, "r", encoding="utf-8") as f:
        ass_text = f.read()

    if cta_words:
        scaled_cta_sz = max(34, int(round(66 * eff_scale)))
        combined_cta = " ".join(str(w.get("word") or "") for w in cta_words)
        cta_font, _, _ = SubtitleGenerator.resolve_indic_font_and_case(
            combined_cta, sub_gen.font_name, False, language_hint=language
        )
        style_cta = (
            "Style: CliffAboveBlur,"
            f"{cta_font},{scaled_cta_sz},"
            "&H00FFFFFF,&H0000D4FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,6.5,2.5,2,60,60,1070,1\n"
        )
        ass_text = re.sub(r"(\[Events\])", style_cta + r"\n\1", ass_text, count=1)

        tmp_cta = ass_out_path + ".cta.ass"
        sub_gen.generate_ass(
            words=cta_words,
            output_ass_path=tmp_cta,
            video_width=target_w,
            video_height=target_h,
            custom_placement="middle",
            language_hint=language,
        )
        with open(tmp_cta, "r", encoding="utf-8") as f:
            cta_raw = f.read()
        for line in cta_raw.splitlines():
            if line.startswith("Dialogue:"):
                styled_line = re.sub(r",Default,", ",CliffAboveBlur,", line, count=1)
                ass_text += "\n" + styled_line
        try:
            os.remove(tmp_cta)
        except OSError:
            pass

    with open(ass_out_path, "w", encoding="utf-8") as f:
        f.write(ass_text + "\n")
    try:
        os.remove(tmp_std)
    except OSError:
        pass
    return ass_out_path


def render_movie_recap_video(
    movie_video_path: str,
    movie_name: str,
    industry: str = "South Korea",
    release_year: str = "2026",
    language: str = "te",
    part: int = 1,
    num_parts: int = 2,
    target_duration: float = 265.0,
    aspect_ratio: str = "9:16",
    caption_preset: str = "slumart",
    caption_position: str = "bottom",
    caption_scale: float = 1.0,
    music_track: Optional[str] = "assets/music/hitman.mp3",
    bgm_volume: float = 0.085,
    rate: str = "+15%",
    output_filename: Optional[str] = None,
    llm_director: Any = None,
    custom_beats: Optional[List[RecapBeat]] = None,
    temp_dir: str = "temp/hope_recap",
    output_dir: str = "output",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    narrator_mode: str = "natural",
    voice_id: str = "",
    announcer_media_path: Optional[str] = None,
    control_cb: Optional[Callable[[], str]] = None,
    script_tone: str = "viral_hook",
    lang_mix: str = "natural_mix",
    script_style: str = "native",
) -> Dict[str, Any]:
    """
    Full end-to-end AI Movie Recap Pipeline (Serious Storyteller, Part 1 Cliffhanger + Subscribe Bell):
      1. Probes movie resolution & extracts full subtitle script.
      2. Runs automated EasyOCR across opening & closing credits to pinpoint exact movie title screen.
      3. Generates / aligns full chronological recap beats + scene verification.
      4. Synthesizes crisp, fast Telugu/Hindi/Tamil/English AI narration via Edge TTS.
      5. Renders dynamic tracked + two-person dialogue cut 9:16 clips + cliffhanger Subscribe/Bell blur outro.
      6. Mixes serious thriller BGM cleanly ducked under voiceover & burns legible Kohinoor Telugu captions.
    """
    from video_editor.low_spec_optimizer import HardwareOptimizer
    from .story_browser import clean_movie_title

    cleaned_title, inferred_yr = clean_movie_title(movie_name)
    if cleaned_title:
        movie_name = cleaned_title
    if not str(release_year or "").strip() and inferred_yr:
        release_year = inferred_yr
    t0_wall = time.time()
    os.makedirs(temp_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    hw_prof = HardwareOptimizer.apply_runtime_memory_caps()
    eff_preset = hw_prof.get("ffmpeg_preset", "veryfast")
    eff_crf = hw_prof.get("ffmpeg_crf", "20")
    eff_fps = int(hw_prof.get("target_fps") or 30)

    def _wait_if_paused_or_stop() -> None:
        if not control_cb:
            return
        while True:
            st = str(control_cb() or "running").lower()
            if st in ("cancelled", "canceled", "stop", "stopped"):
                raise RuntimeError("Render cancelled by user.")
            if st == "paused":
                time.sleep(0.45)
                continue
            return

    if aspect_ratio == "16:9":
        target_w, target_h = (1280, 720) if hw_prof.get("downscale_render") else (1920, 1080)
    elif aspect_ratio == "1:1":
        target_w, target_h = (720, 720) if hw_prof.get("downscale_render") else (1080, 1080)
    else:
        target_w = int(hw_prof.get("render_width") or 1080)
        target_h = int(hw_prof.get("render_height") or 1920)

    info = _ffprobe_info(movie_video_path)
    vstream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    src_w = int(vstream.get("width") or 720)
    src_h = int(vstream.get("height") or 300)
    movie_dur = float((info.get("format") or {}).get("duration") or _ffprobe_duration(movie_video_path) or 0.0)

    if progress_cb:
        progress_cb(3, f"Extracting subtitles & probing '{movie_name}'...")
    srt_path = os.path.join(temp_dir, "extracted_movie.srt")
    cues = extract_subtitles_from_movie(movie_video_path, srt_path)

    if progress_cb:
        progress_cb(6, f"Running OCR scan to locate '{movie_name}' title card...")
    _wait_if_paused_or_stop()
    title_hit = find_movie_title_card_ocr(movie_video_path, movie_name, movie_dur, progress_cb=progress_cb)
    logger.info(f"OCR Title Card Discovery for '{movie_name}': {title_hit}")
    _wait_if_paused_or_stop()

    use_uploaded_announcer = bool(announcer_media_path and os.path.exists(announcer_media_path))
    is_teleprompter_only = (str(narrator_mode or "").strip().lower() == "teleprompter_captions")
    padded_wavs: List[str] = []
    master_vo_wav = os.path.join(temp_dir, "master_vo.wav")

    if custom_beats:
        beats = custom_beats
        if title_hit:
            for b in beats:
                if b.is_title_card:
                    b.scene_start = max(0.0, float(title_hit["start"]))
                    b.scene_end = float(title_hit["end"])
                    b.poster_path = ""
        elif beats and beats[0].is_title_card and (not beats[0].poster_path or not os.path.isfile(beats[0].poster_path)):
            try:
                from .story_browser import browse_story_knowledge, download_title_poster
                s_tmp = browse_story_knowledge(movie_name, release_year=release_year, industry=industry)
                if s_tmp.get("poster_url"):
                    p_loc = download_title_poster(s_tmp["poster_url"], os.path.join(temp_dir, "title_poster.jpg"))
                    if p_loc:
                        beats[0].poster_path = p_loc
            except Exception:
                pass
        if use_uploaded_announcer:
            ann_dur = max(6.0, float(_ffprobe_duration(announcer_media_path) or 60.0))
            per_slot = ann_dur / float(max(1, len(beats)))
            cur_t = 0.0
            for b in beats:
                b.audio_dur = max(2.0, per_slot - 0.14)
                b.words = _build_word_timings(b.narration, b.audio_dur, start_offset=cur_t)
                cur_t += per_slot
            total_vo_dur = round(cur_t, 3)
            run_ffmpeg(
                [
                    "ffmpeg", "-y", "-i", announcer_media_path,
                    "-vn", "-t", f"{total_vo_dur:.3f}",
                    "-af", f"apad=whole_dur={total_vo_dur:.3f},acompressor=threshold=-18dB:ratio=2.2:attack=10:release=140:makeup=1.2,loudnorm=I=-15:TP=-1.5:LRA=8",
                    "-ar", "44100", "-ac", "2", master_vo_wav,
                ],
                capture_output=True, check=True,
            )
    elif use_uploaded_announcer:
        if progress_cb:
            progress_cb(16, "Transcribing announcer video/audio & matching movie scenes...")
        beats, total_vo_dur = generate_recap_beat_plan_from_announcer(
            announcer_media_path=announcer_media_path,
            cues=cues,
            duration_sec=movie_dur,
            movie_name=movie_name,
            industry=industry,
            release_year=release_year,
            title_hit=title_hit,
            language=language,
            num_parts=num_parts,
            target_duration=target_duration,
            llm_director=llm_director,
            video_path=movie_video_path,
        )
        run_ffmpeg(
            [
                "ffmpeg", "-y", "-i", announcer_media_path,
                "-vn", "-t", f"{total_vo_dur:.3f}",
                "-af", f"apad=whole_dur={total_vo_dur:.3f},acompressor=threshold=-18dB:ratio=2.2:attack=10:release=140:makeup=1.2,loudnorm=I=-15:TP=-1.5:LRA=8",
                "-ar", "44100", "-ac", "2", master_vo_wav,
            ],
            capture_output=True, check=True,
        )
        logger.info(f"Synced {len(beats)} human announcer beats | Total recap duration: {total_vo_dur:.2f}s")
    else:
        poster_loc = ""
        story_info_ren = None
        try:
            from .story_browser import browse_story_knowledge, download_title_poster
            story_info_ren = browse_story_knowledge(movie_name, release_year=release_year, industry=industry)
            if not title_hit and story_info_ren.get("poster_url"):
                poster_loc = download_title_poster(story_info_ren["poster_url"], os.path.join(temp_dir, "title_poster.jpg")) or ""
        except Exception:
            story_info_ren = None
        beats = generate_recap_beat_plan_from_cues(
            cues=cues,
            duration_sec=movie_dur,
            movie_name=movie_name,
            industry=industry,
            release_year=release_year,
            title_hit=title_hit,
            language=language,
            part=part,
            num_parts=num_parts,
            target_duration=target_duration,
            llm_director=llm_director,
            video_path=movie_video_path,
            script_tone=script_tone,
            lang_mix=lang_mix,
            story_info=story_info_ren,
            script_style=script_style,
            poster_path=poster_loc,
        )

    if not beats:
        raise RuntimeError("Could not extract any dialogue or scene beats from the provided media.")

    if is_teleprompter_only:
        # Captions-only teleprompter video: no AI voiceover, silent beat slots timed for reading cleanly
        cur_t = 0.0
        for i, b in enumerate(beats):
            words_cnt = max(4, len((b.narration or "").split()))
            b.audio_dur = max(2.6, min(6.8, round(words_cnt * 0.44, 2)))
            b.words = _build_word_timings(b.narration, b.audio_dur, start_offset=cur_t)
            cur_t += b.audio_dur + 0.14
        total_vo_dur = round(cur_t, 3)
        run_ffmpeg(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", f"{max(1.0, total_vo_dur):.3f}", "-ar", "44100", "-ac", "2", master_vo_wav,
            ],
            capture_output=True, check=True,
        )
    elif not use_uploaded_announcer:
        total_vo_dur = synthesize_beats_voiceover(
            beats, temp_dir=temp_dir, language=language, rate=(rate if rate != "+15%" else ""),
            voice_mode=narrator_mode, voice_id=voice_id, progress_cb=progress_cb,
        )
        # Never pad beats with multi-second silent captionless holes! Keep only natural <=0.65s inter-beat breath.
        for b in beats[1:]:
            b.hold_pad = 0.25 if len(beats) >= 12 else 0.45
        if float(target_duration or 0.0) >= 20.0 and total_vo_dur < float(target_duration) * 0.92 and len(beats) > 1:
            deficit = float(target_duration) - total_vo_dur
            per_beat_extra = round(min(1.25, max(0.08, deficit / float(len(beats) - 1))), 2)
            for b in beats[1:]:
                b.hold_pad = per_beat_extra
            total_vo_dur += per_beat_extra * (len(beats) - 1)
        logger.info(f"Synthesized {len(beats)} beats | Total recap duration: {total_vo_dur:.2f}s (target={target_duration:.1f}s)")

        # Build concatenated voiceover track synced seamlessly with per-beat exact slots
        concat_audio_txt = os.path.join(temp_dir, "vo_concat.txt")
        with open(concat_audio_txt, "w") as af:
            for i, b in enumerate(beats):
                pad_wav = os.path.join(temp_dir, f"vo_slot_{i:02d}.wav")
                slot_dur = b.audio_dur + max(0.04, float(getattr(b, "hold_pad", 0.0) or 0.0))
                run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-i", b.audio_path,
                        "-af", f"apad=whole_dur={slot_dur:.3f}",
                        "-t", f"{slot_dur:.3f}", "-ar", "44100", "-ac", "2", pad_wav,
                    ],
                    capture_output=True, check=True,
                )
                af.write(f"file '{os.path.abspath(pad_wav)}'\n")
                padded_wavs.append(pad_wav)
                if b.is_cliffhanger and b.cta_audio_path and b.cta_audio_dur > 0:
                    cta_pad = os.path.join(temp_dir, f"vo_cta_slot_{i:02d}.wav")
                    cta_slot_dur = b.cta_audio_dur + 0.45
                    run_ffmpeg(
                        [
                            "ffmpeg", "-y", "-i", b.cta_audio_path,
                            "-af", f"apad=whole_dur={cta_slot_dur:.3f}",
                            "-t", f"{cta_slot_dur:.3f}", "-ar", "44100", "-ac", "2", cta_pad,
                        ],
                        capture_output=True, check=True,
                    )
                    af.write(f"file '{os.path.abspath(cta_pad)}'\n")
                    padded_wavs.append(cta_pad)

        run_ffmpeg(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_audio_txt, "-c", "copy", master_vo_wav],
            capture_output=True, check=True,
        )

    use_yolo = bool(hw_prof.get("use_yolo", True))
    subject_fps = float(hw_prof.get("subject_fps") or 2.0)
    yunet = _get_yunet_detector()
    yolo = _get_yolo_person_detector() if use_yolo else None

    # 1. Run thread-safe OpenCV/YuNet framing analysis cleanly, then encode clips in parallel workers
    clip_jobs: List[Tuple[int, RecapBeat, str, Dict[str, Any]]] = []
    cap_scan = cv2.VideoCapture(movie_video_path)
    for idx, b in enumerate(beats):
        _wait_if_paused_or_stop()
        if progress_cb and idx % 3 == 0:
            progress_cb(40 + int((idx / max(1, len(beats))) * 12), f"Analyzing framing {idx + 1}/{len(beats)} ({b.shot_mode})...")
        c_path = os.path.join(temp_dir, f"clip_{idx:02d}.mp4")
        pl = _prepare_recap_clip_plan(
            cap_scan, movie_video_path, b, movie_dur, src_w, src_h, yunet, yolo,
            subject_fps=subject_fps, use_yolo=use_yolo,
        )
        clip_jobs.append((idx, b, c_path, pl))
    cap_scan.release()
    HardwareOptimizer.release_memory()

    parallel_n = max(1, min(3, int(hw_prof.get("parallel_encodes") or 1)))
    rendered_done = 0

    def _encode_one(item: Tuple[int, RecapBeat, str, Dict[str, Any]]) -> str:
        _, b_it, c_out, pl = item
        _render_single_recap_clip(
            video_path=movie_video_path,
            beat=b_it,
            clip_out_path=c_out,
            movie_dur=movie_dur,
            src_w=src_w,
            src_h=src_h,
            target_w=target_w,
            target_h=target_h,
            yunet=None,
            yolo=None,
            temp_dir=temp_dir,
            plan=pl,
            fps=eff_fps,
        )
        return c_out

    clip_paths: List[str] = []
    with ThreadPoolExecutor(max_workers=parallel_n) as pool:
        for c_out in pool.map(_encode_one, clip_jobs):
            _wait_if_paused_or_stop()
            clip_paths.append(c_out)
            rendered_done += 1
            if progress_cb:
                progress_cb(52 + int((rendered_done / max(1, len(clip_jobs))) * 26), f"Rendered scene {rendered_done}/{len(clip_jobs)} ({eff_fps}fps {target_w}x{target_h})...")

    vid_concat_txt = os.path.join(temp_dir, "vid_concat.txt")
    with open(vid_concat_txt, "w") as vf:
        for c_path in clip_paths:
            vf.write(f"file '{os.path.abspath(c_path)}'\n")

    _wait_if_paused_or_stop()
    HardwareOptimizer.release_memory()

    stitched_vid = os.path.join(temp_dir, "stitched_no_sub.mp4")
    if progress_cb:
        progress_cb(82, "Stitching dynamic scene timeline & mixing thriller score...")
    run_ffmpeg(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", vid_concat_txt, "-c", "copy", stitched_vid],
        capture_output=True, check=True,
    )
    for cp in clip_paths + padded_wavs:
        try:
            os.remove(cp)
        except OSError:
            pass

    burn_captions = (str(caption_preset or "slumart").strip().lower() != "none")
    ass_path = os.path.join(temp_dir, "recap_captions.ass")
    if burn_captions:
        _generate_recap_ass_subtitles(
            beats,
            ass_path,
            language=language,
            target_w=target_w,
            target_h=target_h,
            caption_preset=caption_preset,
            caption_position=caption_position,
            caption_scale=caption_scale,
            video_path_for_analysis=stitched_vid,
        )

    safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", movie_name).strip("_") or "Movie"
    out_name = output_filename or f"{safe_name}_Part{part}_{language.upper()}_Recap.mp4"
    final_out = os.path.join(output_dir, out_name)

    if progress_cb:
        progress_cb(90, "Mastering audio & exporting clean video..." if not burn_captions else "Burning subtitles & mastering audio...")

    use_bgm = bool(music_track and music_track != "none" and os.path.exists(music_track) and bgm_volume > 0.005)
    stitched_abs = os.path.abspath(stitched_vid)
    master_vo_abs = os.path.abspath(master_vo_wav)
    final_abs = os.path.abspath(final_out)
    music_abs = os.path.abspath(music_track) if use_bgm else ""
    ass_name = os.path.basename(ass_path)
    mux_dur = _ffprobe_duration(stitched_abs) or float(total_vo_dur or 0.0)

    v_fin_args = HardwareOptimizer.get_fast_h264_args(intermediate=False)
    if use_bgm:
        # Serious thriller BGM looped smoothly, ducked behind clear voiceover, fading out cleanly (+ optional burned ASS captions)
        fade_out_st = max(1.0, (mux_dur or total_vo_dur) - 1.5)
        v_chain = f"[0:v]ass='{ass_name}'[vout];" if burn_captions else ""
        v_map = "[vout]" if burn_captions else "0:v:0"
        fc_mix = (
            f"{v_chain}"
            f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,acompressor=threshold=-18dB:ratio=2.2:attack=10:release=140:makeup=1.2,volume=1.25[vo];"
            f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={bgm_volume:.3f},"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_st:.2f}:d=1.4[bgm];"
            f"[vo][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
        fin_prefix = [
            "ffmpeg", "-y", "-i", stitched_abs, "-i", master_vo_abs,
            "-stream_loop", "-1", "-i", music_abs, "-filter_complex", fc_mix,
            "-map", v_map, "-map", "[aout]",
        ]
    else:
        fin_prefix = ["ffmpeg", "-y", "-i", stitched_abs, "-i", master_vo_abs]
        if burn_captions:
            fin_prefix.extend(["-vf", f"ass='{ass_name}'"])
        fin_prefix.extend(["-af", "acompressor=threshold=-18dB:ratio=2.2:attack=10:release=140:makeup=1.2,volume=1.2", "-map", "0:v:0", "-map", "1:a:0"])
    fin_tail = ["-c:a", "aac", "-b:a", "192k"]
    if mux_dur > 0.5:
        fin_tail.extend(["-t", f"{mux_dur + 0.10:.3f}"])
    fin_tail.extend(["-shortest", "-movflags", "+faststart", final_abs])

    res_fin = run_ffmpeg([*fin_prefix, *v_fin_args, *fin_tail], capture_output=True, text=True, cwd=temp_dir, check=False)
    if res_fin.returncode != 0:
        res_fin = run_ffmpeg(
            [*fin_prefix, "-c:v", "libx264", "-preset", eff_preset, "-crf", eff_crf, "-pix_fmt", "yuv420p", "-threads", "0", *fin_tail],
            capture_output=True, text=True, cwd=temp_dir, check=False,
        )
    if res_fin.returncode != 0:
        # Resilient CPU fallback without BGM amix or complex audio filter in case BGM/libass hit an edge case
        res_fin = run_ffmpeg(
            [
                "ffmpeg", "-y", "-i", stitched_abs, "-i", master_vo_abs,
                "-vf", f"ass='{ass_name}'", "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", eff_crf, "-pix_fmt", "yuv420p", "-threads", "0",
                *fin_tail,
            ],
            capture_output=True, text=True, cwd=temp_dir, check=False,
        )
    if res_fin.returncode != 0:
        res_fin = run_ffmpeg(
            [
                "ffmpeg", "-y", "-i", stitched_abs, "-i", master_vo_abs,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", final_abs,
            ],
            capture_output=True, text=True, cwd=temp_dir, check=False,
        )
    if res_fin.returncode != 0:
        raise RuntimeError(f"Final recap mux failed: {(res_fin.stderr or '')[-500:]}")

    final_dur = _ffprobe_duration(final_out)
    elapsed = round(time.time() - t0_wall, 1)
    if progress_cb:
        progress_cb(100, f"Recap complete ({final_dur:.1f}s in {elapsed}s)")

    return {
        "output_path": final_out,
        "duration": final_dur,
        "beats_count": len(beats),
        "title_card_hit": title_hit,
        "elapsed_sec": elapsed,
    }
