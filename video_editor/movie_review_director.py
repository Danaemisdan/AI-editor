"""
Movie Review + Trolls AI Director & Sequence Assembler
- Searches or downloads exact official Movie Trailer / Movie footage using movie_name, industry, year, or explicit link.
- Analyzes trailer shots & full long-form review transcript beat-by-beat.
- Compresses long reviews into a <=60s high-retention short following template sequences
  (e.g. Hook -> Intro -> Review Body -> Outro, with custom intro/outro clip support).
- Matches spoken beats to actual trailer frames, person/face background-removal cutouts over the trailer,
  and emotion-matched Troll Library clips, finishing with crisp TE/HI/TA/EN subtitles.
"""

import json
import logging
import os
import re
import subprocess
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import cv2
import numpy as np

from .background_remover import composite_person_over_background
from .multi_clip_composer import MultiClipComposer
from .reframer import build_reframe_filter
from .runtime_paths import is_ad_or_bumper_frame, is_ad_or_bumper_text, run_ffmpeg
from .title_credits_renderer import render_end_credits_mp4, render_title_card_mp4
from .troll_library import ensure_targeted_troll_clip, match_troll_for_beat, resolve_troll_video_path

logger = logging.getLogger("video_editor.movie_review")

MOVIE_CACHE_DIR = os.path.abspath(os.path.join("temp", "movie_cache"))

# Multilingual keyword signals for deterministic beat classification & troll triggering
ROAST_KEYWORDS = (
    "boring", "slow", "drag", "lag", "cringe", "logic", "physics", "worst", "bad", "flop", "disaster",
    "overacting", "weak", "pain", "headache", "skip", "waste", "nonsense", "sleep", "roast", "torture",
    "absurd", "absurdity", "mind blank", "over the top", "ridiculous", "disaster",
    "చెత్త", "బోర్", "లాగ్", "తలనొప్పి", "బకవాస్", "రోస్ట్", "అబ్సర్డ్", "వైలెంట్", "ట్రామా", "దారుణం",
    "నమ్మలేం", "విచిత్రం", "అతి", "ఓవర్", "లాజిక్", "ఫిజిక్స్", "జియోగ్రఫీ", "సైంటిఫిక్", "మ్యాచ్",
    "बोरिंग", "बकवास", "फ्लॉप", "खराब", "सिरदर्द", "मोक्कै",
    "மொக்கை", "போர்", "கிரிஞ்ச்", "வேஸ்ட்",
)
LOGIC_KEYWORDS = (
    "logic", "physics", "gravity", "impossible", "geography", "scientific", "theory", "science", "train",
    "లాజిక్", "ఫిజిక్స్", "జియోగ్రఫీ", "సైంటిఫిక్", "థియరీ", "ట్రైన్", "రైల్వే", "అసాధ్యం", "బ్రెయిన్", "మాథ్స్",
    "लॉजिक", "फिजिक्स", "असंभव",
)
HYPE_KEYWORDS = (
    "goosebumps", "mass", "fire", "amazing", "masterpiece", "blockbuster", "bgm", "interval",
    "elevation", "entry", "climax", "blast", "craze",
    "భారీ", "మాస్", "బ్లాక్", "క్లైమాక్స్", "ఎలివేషన్", "అద్దిరిపోయే", "బ్యాక్గ్రౌండ్ స్కోర్",
    "धमाका", "बवाल", "गूजबम्प्स", "मास", "क्लाइमैक्स",
    "மிரட்டல்", "மாஸ்", "தெறி", "வெறித்தனம்",
)
VISUAL_REF_KEYWORDS = (
    "scene", "trailer", "shot", "frame", "visual", "vfx", "cgi", "cinematography", "action",
    "fight", "hero", "heroine", "villain", "character", "song", "dance", "set", "look", "costume",
    "opening", "first half", "second half", "climax", "interval", "dialogue", "movie", "film",
    "ఆర్మీ", "సెక్యూరిటీ", "సామ్రాజ్యం", "పోలీస్", "బడ్జెట్", "షర్ట్", "వైలెన్స్",
    "సీన్", "ట్రైలర్", "హీరో", "విలన్", "యాక్షన్", "ఫైట్", "పాట", "సినిమా", "సీక్వెన్స్", "స్టేషన్", "ఫ్యామిలీ",
    "सीन", "ट्रेलर", "हीरो", "फिल्म", "गाना",
    "காட்சி", "ட்ரெய்லர்", "படம்", "சண்டை", "பாடல்",
)
WHOLESOME_KEYWORDS = (
    "heart", "touching", "emotional", "beautiful", "wholesome", "respect", "salute", "love", "sweet", "tears", "cry", "family",
    "అద్భుతం", "మనసు", "ప్రేమ", "సెంటిమెంట్", "ఎమోషనల్", "ఫ్యామిలీ", "అన్నదమ్ములు", "ఇమోషనల్", "प्यार", "दिल", "अच्छा",
)
COMEDY_KEYWORDS = (
    "funny", "joke", "comedy", "laugh", "hilarious", "punch", "sarcasm", "meme", "dialogue", "irony",
    "కామెడీ", "నవ్వు", "ఫన్నీ", "ఐరనీ", "కౌంటర్", "సెటైర్", "సరదా", "मजाक", "कॉमेडी", "हंसी",
)
CONFUSION_KEYWORDS = (
    "wait", "what", "confused", "confusion", "mystery", "unexpected", "unbelievable", "shocked", "wtf",
    "ఏంటి", "ఎందుకు", "ఎలా", "ఎక్కడ", "ఎవరు", "చూసారా", "ఏమైనా", "అసలు", "क्या", "कैसे",
)


def _ffprobe_duration(path: str, fallback: float = 0.0) -> float:
    from video_editor.runtime_paths import probe_duration
    return probe_duration(path, fallback=fallback)


def acquire_movie_footage(
    movie_name: str,
    industry: str = "",
    release_year: str = "",
    trailer_url: Optional[str] = None,
    local_trailer_path: Optional[str] = None,
    fallback_local_path: Optional[str] = None,
    progress_cb: Optional[Any] = None,
    cancel_check: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Resolves movie or official trailer video either from a local file, an explicit link,
    or disambiguated YouTube search scored by movie_name + release_year + industry.
    Falls back cleanly to `fallback_local_path` when no movie_name or trailer link is supplied.
    """
    os.makedirs(MOVIE_CACHE_DIR, exist_ok=True)

    if local_trailer_path and os.path.exists(local_trailer_path):
        return {
            "path": os.path.abspath(local_trailer_path),
            "title": movie_name or os.path.basename(local_trailer_path),
            "source_url": "local",
            "duration": _ffprobe_duration(local_trailer_path, 90.0),
            "match_note": "Using uploaded/selected local trailer or movie footage.",
        }

    url_clean = (trailer_url or "").strip()
    name_clean = (movie_name or "").strip()
    if not url_clean and not name_clean:
        if fallback_local_path and os.path.exists(fallback_local_path):
            return {
                "path": os.path.abspath(fallback_local_path),
                "title": os.path.basename(fallback_local_path),
                "source_url": "local_review",
                "is_self_fallback": True,
                "duration": _ffprobe_duration(fallback_local_path, 30.0),
                "match_note": "No separate trailer link entered; using uploaded clip directly.",
            }
        raise ValueError("Provide a Movie Name, Trailer URL, or local clip.")

    cache_key_raw = url_clean or f"{name_clean}_{industry}_{release_year}"
    cache_slug = re.sub(r"[^a-z0-9]+", "_", cache_key_raw.lower()).strip("_")[:56] or f"movie_{int(time.time())}"
    cached_mp4 = os.path.join(MOVIE_CACHE_DIR, f"{cache_slug}.mp4")

    if os.path.exists(cached_mp4) and os.path.getsize(cached_mp4) > 100_000:
        return {
            "path": cached_mp4,
            "title": f"{movie_name} ({release_year})".strip(),
            "source_url": url_clean or "cached_search",
            "duration": _ffprobe_duration(cached_mp4, 90.0),
            "match_note": "Loaded cached verified trailer footage.",
        }

    import shutil
    import yt_dlp
    from .media_importer import download_media_from_url, get_ytdlp_cookie_attempts, is_google_drive_url

    chosen_url = url_clean
    if chosen_url and is_google_drive_url(chosen_url):
        dl = download_media_from_url(chosen_url, MOVIE_CACHE_DIR, prefix=cache_slug, max_height=1080)
        return {
            "path": dl["path"],
            "title": dl["title"] or movie_name or "Drive Movie Footage",
            "source_url": chosen_url,
            "channel": "Google Drive",
            "duration": dl["duration"] or 90.0,
            "match_note": f"Downloaded movie footage from Google Drive ({dl['filename']}).",
        }

    def _search_best_trailer() -> tuple[str, str, str]:
        if not movie_name.strip():
            raise ValueError("Provide either a movie_name or an explicit trailer_url.")
        query = f"ytsearch8:{movie_name.strip()} official trailer {release_year.strip()} {industry.strip()}".strip()
        ydl_probe_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "extract_flat": False,
        }
        with yt_dlp.YoutubeDL(ydl_probe_opts) as ydl:
            info = ydl.extract_info(query, download=False)
        entries = (info or {}).get("entries") or []

        name_tokens = [t.lower() for t in re.split(r"[^a-zA-Z0-9]+", movie_name) if len(t) >= 2]
        yr_str = str(release_year or "").strip()
        ind_tokens = [t.lower() for t in re.split(r"[^a-zA-Z0-9]+", industry or "") if len(t) >= 3]
        ind_synonyms = {
            "tollywood": ["telugu", "tollywood", "mythri", "sri venkateswara", "geetha", "haarika", "sithara", "aditya", "sony music south"],
            "bollywood": ["hindi", "bollywood", "t-series", "yrf", "dharma", "red chillies", "pen", "zee", "viacom18"],
            "kollywood": ["tamil", "kollywood", "sun tv", "red giant", "lyca", "think music", "sony music"],
            "hollywood": ["english", "hollywood", "warner", "universal", "sony pictures", "marvel", "paramount", "20th century", "netflix", "a24"],
        }
        expanded_ind = list(ind_tokens)
        for k, vals in ind_synonyms.items():
            if any(t in k or k in t for t in ind_tokens):
                expanded_ind.extend(vals)

        bad_words = ("review", "reaction", "explained", "roast", "spoof", "troll", "fan made", "fan-made", "parody", "full movie", "lyrical", "making")
        best_score = -999.0
        best_entry = None

        for ent in entries:
            if not isinstance(ent, dict):
                continue
            title_l = str(ent.get("title") or "").lower()
            chan_l = str(ent.get("channel") or ent.get("uploader") or "").lower()
            desc_l = str(ent.get("description") or "").lower()[:300]
            dur = float(ent.get("duration") or 0.0)
            up_date = str(ent.get("upload_date") or "")

            score = 0.0
            for nt in name_tokens:
                score += 6.0 if nt in title_l else -3.5

            if "trailer" in title_l:
                score += 8.0
            elif "teaser" in title_l:
                score += 4.5
            if "official" in title_l:
                score += 5.0

            if yr_str:
                if yr_str in title_l or yr_str in up_date or yr_str in desc_l:
                    score += 6.0
                else:
                    try:
                        y_int = int(yr_str)
                        if up_date and len(up_date) >= 4 and abs(int(up_date[:4]) - y_int) <= 1:
                            score += 3.0
                    except Exception:
                        pass

            for itok in expanded_ind:
                if itok in title_l or itok in chan_l or itok in desc_l:
                    score += 3.5

            if any(bw in title_l for bw in bad_words):
                score -= 18.0
            if 45.0 <= dur <= 280.0:
                score += 5.0
            elif dur > 420.0 or dur < 20.0:
                score -= 10.0

            if score > best_score:
                best_score = score
                best_entry = ent

        if not best_entry or not best_entry.get("webpage_url"):
            raise RuntimeError(f"Could not find an accurate trailer for '{movie_name}' ({release_year} {industry}).")

        return (
            best_entry["webpage_url"],
            best_entry.get("title") or (movie_name or "Movie Trailer"),
            best_entry.get("channel") or best_entry.get("uploader") or "",
        )

    chosen_title = movie_name or "Movie Trailer"
    chosen_channel = ""
    fallback_used = False

    if not chosen_url:
        chosen_url, chosen_title, chosen_channel = _search_best_trailer()

    # Prefer fast MP4 H.264 stream <= 720p for trailers/movies
    raw_out = os.path.join(MOVIE_CACHE_DIR, f"{cache_slug}_dl.%(ext)s")
    node_p = shutil.which("node") or ""
    last_tr_ts = [0.0]

    def _tr_hook(d: Dict[str, Any]) -> None:
        if cancel_check and cancel_check():
            raise yt_dlp.utils.DownloadCancelled("Render cancelled by user.")
        if d.get("status") == "downloading":
            now = time.time()
            if now - last_tr_ts[0] < 0.5:
                return
            last_tr_ts[0] = now
            dl_b = float(d.get("downloaded_bytes") or 0.0)
            tot_b = float(d.get("total_bytes") or d.get("total_bytes_estimate") or 0.0)
            spd = float(d.get("speed") or 0.0) / (1024 * 1024)
            if progress_cb:
                if tot_b > 0:
                    frac = min(1.0, dl_b / tot_b)
                    progress_cb(10 + int(frac * 12), f"Downloading trailer {int(frac * 100)}% ({spd:.1f} MB/s)...")
                else:
                    progress_cb(14, f"Downloading trailer ({dl_b / (1024 * 1024):.1f} MB)...")

    dl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bv*[height<=720][vcodec^=avc]+ba[ext=m4a]/bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/bv*[height<=720]+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": raw_out,
        "writesubtitles": False,
        "writeautomaticsub": False,
        "remote_components": ["ejs:github"],
        "ignoreerrors": False,
        "progress_hooks": [_tr_hook],
    }
    if node_p:
        dl_opts["js_runtimes"] = {"node": {"path": node_p}}
    try:
        dl_ok = False
        for attempt_cookies in get_ytdlp_cookie_attempts():
            opts_try = dict(dl_opts)
            if attempt_cookies is not None:
                opts_try["cookiesfrombrowser"] = attempt_cookies
            try:
                with yt_dlp.YoutubeDL(opts_try) as ydl:
                    dl_info = ydl.extract_info(chosen_url, download=True)
                    if dl_info:
                        chosen_title = dl_info.get("title") or chosen_title
                if any(fn.startswith(f"{cache_slug}_dl.") and not fn.endswith(".vtt") for fn in os.listdir(MOVIE_CACHE_DIR)):
                    dl_ok = True
                    break
            except Exception:
                continue
        if not dl_ok:
            raise RuntimeError("No video stream downloaded")
    except Exception as exc:
        if url_clean and movie_name.strip():
            logger.warning(f"Explicit trailer URL unavailable ({exc}); auto-searching official trailer for '{movie_name}'...")
            chosen_url, chosen_title, chosen_channel = _search_best_trailer()
            fallback_used = True
            opts_fb = dict(dl_opts, cookiesfrombrowser=("chrome",))
            with yt_dlp.YoutubeDL(opts_fb) as ydl:
                dl_info = ydl.extract_info(chosen_url, download=True)
                chosen_title = dl_info.get("title") or chosen_title
        else:
            raise

    downloaded = os.path.join(MOVIE_CACHE_DIR, f"{cache_slug}_dl.mp4")
    if not os.path.exists(downloaded):
        for fn in os.listdir(MOVIE_CACHE_DIR):
            if fn.startswith(f"{cache_slug}_dl."):
                downloaded = os.path.join(MOVIE_CACHE_DIR, fn)
                break

    if not os.path.exists(downloaded):
        raise RuntimeError(f"Trailer download failed for {chosen_url}")

    # Parse optional downloaded VTT captions alongside the movie into {cache_slug}_caps.json for semantic scene matching
    caps_json_path = os.path.join(MOVIE_CACHE_DIR, f"{cache_slug}_caps.json")
    try:
        vtt_cands = [os.path.join(MOVIE_CACHE_DIR, fn) for fn in sorted(os.listdir(MOVIE_CACHE_DIR)) if fn.startswith(f"{cache_slug}_dl.") and fn.endswith(".vtt")]
        if vtt_cands:
            cues = _parse_vtt_cues(vtt_cands[0])
            if cues:
                with open(caps_json_path, "w", encoding="utf-8") as cf:
                    json.dump(cues, cf, ensure_ascii=False)
        for vf in vtt_cands:
            try:
                os.remove(vf)
            except Exception:
                pass
    except Exception:
        pass

    src_dur = _ffprobe_duration(downloaded, 90.0)
    remux_ok = False
    if src_dur > 240.0:
        # Never re-encode full 1-3h movies (.mp4/.mkv/.webm): stream-copy to mp4 or use original directly
        try:
            run_ffmpeg(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", downloaded, "-c", "copy", "-movflags", "+faststart", cached_mp4],
                check=True,
            )
            remux_ok = os.path.exists(cached_mp4) and os.path.getsize(cached_mp4) > 100_000
        except Exception:
            remux_ok = False
        if not remux_ok and os.path.exists(downloaded) and os.path.getsize(downloaded) > 100_000:
            return downloaded

    if not remux_ok:
        run_ffmpeg(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", downloaded,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
                cached_mp4,
            ],
            check=True,
        )
    if downloaded != cached_mp4 and os.path.exists(downloaded):
        try:
            os.remove(downloaded)
        except Exception:
            pass

    return {
        "path": cached_mp4,
        "title": chosen_title,
        "source_url": chosen_url,
        "channel": chosen_channel,
        "duration": _ffprobe_duration(cached_mp4, 90.0),
        "match_note": f"{'URL unavailable — auto-matched' if fallback_used else 'Matched'} '{chosen_title}' ({chosen_channel or industry}).",
    }


def _parse_vtt_cues(vtt_path: str) -> List[Dict[str, Any]]:
    """Parses a WebVTT file into compact [(start, end, text)] dicts for scene-to-explanation alignment."""
    if not os.path.exists(vtt_path):
        return []
    cues: List[Dict[str, Any]] = []
    time_re = re.compile(r"(\d+:)?(\d+):(\d+\.\d+)\s*-->\s*(\d+:)?(\d+):(\d+\.\d+)")

    def _to_sec(h_s: Optional[str], m_s: str, s_s: str) -> float:
        h = int(h_s[:-1]) if h_s else 0
        return h * 3600.0 + int(m_s) * 60.0 + float(s_s)

    with open(vtt_path, "r", encoding="utf-8", errors="ignore") as fp:
        cur_s, cur_e = None, None
        buf: List[str] = []
        for raw_line in fp:
            line = raw_line.strip()
            m = time_re.search(line)
            if m:
                if cur_s is not None and buf:
                    clean_t = re.sub(r"<[^>]+>", "", " ".join(buf)).strip()
                    if clean_t and (not cues or cues[-1]["text"] != clean_t):
                        cues.append({"start": round(cur_s, 2), "end": round(cur_e, 2), "text": clean_t})
                cur_s = _to_sec(m.group(1), m.group(2), m.group(3))
                cur_e = _to_sec(m.group(4), m.group(5), m.group(6))
                buf = []
            elif line and not line.startswith(("WEBVTT", "Kind:", "Language:")) and cur_s is not None:
                buf.append(line)
        if cur_s is not None and buf:
            clean_t = re.sub(r"<[^>]+>", "", " ".join(buf)).strip()
            if clean_t:
                cues.append({"start": round(cur_s, 2), "end": round(cur_e, 2), "text": clean_t})
    return cues


def _detect_letterbox_crop(video_path: str, probe_t: float = 1.0) -> Optional[Dict[str, Any]]:
    """Detects baked-in black cinemascope/letterbox bars so active video fills cleanly without black bars."""
    if not os.path.exists(video_path):
        return None
    try:
        cap = cv2.VideoCapture(video_path)
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()
        if src_w <= 0 or src_h <= 0:
            return None
        dur = tot / max(1.0, fps)
        t_pos = min(max(0.2, probe_t), max(0.2, dur * 0.4))
        out = run_ffmpeg(
            ["ffmpeg", "-y", "-ss", f"{t_pos:.2f}", "-t", "1.2", "-i", video_path, "-vf", "cropdetect=24:16:0", "-f", "null", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        matches = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", out.stderr or "")
        if not matches:
            return None
        cw, ch, cx, cy = [int(v) for v in matches[-1]]
        if cw >= 200 and ch >= 160 and (ch < int(src_h * 0.88) or cw < int(src_w * 0.90)):
            return {
                "expr": f"crop={cw}:{ch}:{cx}:{cy}",
                "w": cw, "h": ch, "x": cx, "y": cy,
                "src_w": src_w, "src_h": src_h,
            }
    except Exception:
        pass
    return None


def _build_cinema_vf_expr(tw: int, th: int, focus_x: float, crop_info: Optional[Dict[str, Any]]) -> str:
    """Builds bar-free 9:16 cinema filter: Gaussian ambient blur + focus_x centered active foreground for ultra-wide sources."""
    if crop_info and crop_info.get("expr"):
        cw = float(crop_info["w"] or 1280)
        ch = float(crop_info["h"] or 528)
        aspect = cw / max(1.0, ch)
        if aspect > 1.45:
            fg_h = int(round(th * 0.60))
            if fg_h % 2 != 0:
                fg_h += 1
            return (
                f"[0:v]{crop_info['expr']},setsar=1,split=2[bg][fg];"
                f"[bg]scale=270:480:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=270:480,boxblur=6:2,scale={tw}:{th}:flags=bilinear,eq=brightness=-0.22[bg_blur];"
                f"[fg]scale=-2:{fg_h}:force_original_aspect_ratio=increase,crop=min(iw\\,{tw}):{fg_h}:x='max(0,min(iw-ow,iw*{focus_x:.3f}-ow/2))':y=0[fg_fit];"
                f"[bg_blur][fg_fit]overlay=(W-w)/2:(H-h)/2,fps=30"
            )
        return (
            f"[0:v]{crop_info['expr']},scale={tw}:{th}:force_original_aspect_ratio=increase,"
            f"crop={tw}:{th}:x='max(0,min(iw-ow,iw*{focus_x:.3f}-ow/2))':y='(ih-oh)/2',setsar=1,fps=30"
        )
    return (
        f"[0:v]scale={tw}:{th}:force_original_aspect_ratio=increase,"
        f"crop={tw}:{th}:x='max(0,min(iw-ow,iw*{focus_x:.3f}-ow/2))':y='(ih-oh)/2',setsar=1,fps=30"
    )


def _merge_words_and_segments_to_sentences(
    words: List[Dict[str, Any]],
    segments: List[Dict[str, Any]],
    total_dur: float,
) -> List[Dict[str, Any]]:
    """
    Merges ASR/VTT tokens or short subtitle fragments strictly along grammatical sentence endings
    and natural breath pauses so narration is never chopped mid-sentence and memes drop cleanly.
    """
    if words and len(words) >= 12:
        sents: List[Dict[str, Any]] = []
        cur_w: List[Dict[str, Any]] = []
        n_w = len(words)
        for idx, w in enumerate(words):
            wt = str(w.get("word") or "").strip()
            if not wt:
                continue
            cur_w.append(w)
            nxt_s = float(words[idx + 1]["start"]) if idx + 1 < n_w else min(total_dur, float(w["end"]) + 0.8)
            gap = nxt_s - float(w["end"])
            span = float(cur_w[-1]["end"]) - float(cur_w[0]["start"])
            ends_punct = wt.endswith((".", "?", "!", "।")) and not wt[:-1].isdigit()
            if ends_punct or (gap >= 0.45 and span >= 2.2) or (span >= 16.0 and wt.endswith((",", ";"))):
                pad_after = min(0.14, max(0.02, gap - 0.02)) if gap > 0.04 else 0.02
                start_t = round(max(0.0, float(cur_w[0]["start"]) - 0.04), 2)
                end_t = round(min(total_dur, max(start_t + 0.8, float(w["end"]) + pad_after)), 2)
                sents.append({
                    "start": start_t,
                    "end": end_t,
                    "text": " ".join(str(x.get("word", "")).strip() for x in cur_w),
                    "ends_sentence": bool(ends_punct or gap >= 0.35),
                    "gap_after": round(max(0.0, gap), 2),
                })
                cur_w = []
        if cur_w:
            start_t = round(max(0.0, float(cur_w[0]["start"]) - 0.04), 2)
            end_t = round(min(total_dur, max(start_t + 0.8, float(cur_w[-1]["end"]) + 0.14)), 2)
            sents.append({
                "start": start_t,
                "end": end_t,
                "text": " ".join(str(x.get("word", "")).strip() for x in cur_w),
                "ends_sentence": True,
                "gap_after": 1.0,
            })
        if sents:
            return sents

    # Fallback: merge segment dicts cleanly when word list isn't populated
    clean_segs = [
        {"start": float(s["start"]), "end": min(total_dur, float(s["end"])), "text": str(s.get("text") or "").strip()}
        for s in (segments or [])
        if str(s.get("text") or "").strip() and (float(s["end"]) - float(s["start"])) >= 0.4
    ]
    merged: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for idx, s in enumerate(clean_segs):
        if cur is None:
            cur = dict(s)
        else:
            gap = s["start"] - cur["end"]
            span = cur["end"] - cur["start"]
            ends_punct = cur["text"].endswith((".", "?", "!", "।"))
            if ends_punct or gap >= 0.45 or (span >= 14.0 and cur["text"].endswith((",", ";"))):
                cur["ends_sentence"] = bool(ends_punct or gap >= 0.35)
                cur["gap_after"] = round(max(0.0, gap), 2)
                merged.append(cur)
                cur = dict(s)
            else:
                cur["end"] = max(cur["end"], s["end"])
                cur["text"] = (cur["text"] + " " + s["text"]).strip()
    if cur:
        cur["ends_sentence"] = True
        cur["gap_after"] = 1.0
        merged.append(cur)
    return merged


def index_trailer_shots(
    trailer_path: str,
    num_windows: int = 24,
    save_thumbs_dir: Optional[str] = None,
    crop_info: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Scans the trailer or full movie across evenly spaced shot windows, rejects dark/empty/static frames,
    and classifies each window by motion intensity, brightness/mood, YuNet face center, and subtitle context.
    """
    if save_thumbs_dir:
        os.makedirs(save_thumbs_dir, exist_ok=True)
    cap = cv2.VideoCapture(trailer_path)
    if not cap.isOpened():
        return [{"idx": 0, "start": 0.0, "end": 4.0, "tag": "balanced", "motion": 0.3, "focus_x": 0.5}]

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
    dur = max(4.0, total_frames / max(1.0, fps))
    if dur > 900.0:
        eff_windows = min(max(num_windows, 42), 48)
        usable_start = dur * 0.03
        usable_end = dur * 0.94
    else:
        eff_windows = num_windows
        usable_start = 3.0 if dur > 22.0 else 0.0
        usable_end = max(usable_start + 3.0, dur - (3.5 if dur > 25.0 else 0.0))
    span = max(3.0, usable_end - usable_start)
    count = max(6, min(eff_windows, int(span / 1.8)))

    # Active crop coordinates so black bars don't skew brightness/contrast/face detection
    ay0 = int(crop_info["y"]) if crop_info else 0
    ay1 = int(crop_info["y"] + crop_info["h"]) if crop_info else src_h
    ax0 = int(crop_info["x"]) if crop_info else 0
    ax1 = int(crop_info["x"] + crop_info["w"]) if crop_info else src_w
    ay0, ay1 = max(0, ay0), min(src_h, ay1 if ay1 > ay0 + 40 else src_h)
    ax0, ax1 = max(0, ax0), min(src_w, ax1 if ax1 > ax0 + 40 else src_w)

    caps_cues: List[Dict[str, Any]] = []
    caps_cand = os.path.splitext(trailer_path)[0] + "_caps.json"
    if os.path.exists(caps_cand):
        try:
            with open(caps_cand, "r", encoding="utf-8") as cf:
                caps_cues = json.load(cf) or []
        except Exception:
            caps_cues = []

    yunet_path = os.path.abspath(os.path.join("assets", "models", "face_detection_yunet_2023mar.onnx"))
    det = cv2.FaceDetectorYN.create(yunet_path, "", (320, 320), 0.42, 0.3, 8) if os.path.exists(yunet_path) else None

    shots: List[Dict[str, Any]] = []
    step = span / float(count)

    for i in range(count):
        base_t0 = usable_start + i * step
        chosen_entry = None
        for nudge in (0.0, 1.8, 3.6):
            t0 = min(usable_end - 2.5, base_t0 + nudge)
            t1 = min(usable_end, t0 + max(2.4, min(4.5, step + 0.8)))
            mid_t = (t0 + t1) / 2.0
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t0 * fps))
            ret1, fr1 = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(mid_t * fps))
            ret2, fr2 = cap.read()
            if not ret1 or not ret2:
                continue

            act1 = fr1[ay0:ay1, ax0:ax1]
            act2 = fr2[ay0:ay1, ax0:ax1]
            if act1.size == 0 or act2.size == 0:
                continue
            small1 = cv2.resize(act1, (320, 180))
            small2 = cv2.resize(act2, (320, 180))
            gray1 = cv2.cvtColor(small1, cv2.COLOR_BGR2GRAY)
            gray2 = cv2.cvtColor(small2, cv2.COLOR_BGR2GRAY)
            motion = float(np.mean(np.abs(gray2.astype(np.float32) - gray1.astype(np.float32)))) / 255.0
            brightness = float(np.mean(gray2)) / 255.0
            contrast_std = float(np.std(gray2))

            faces = 0
            focus_x = 0.5
            if det is not None:
                try:
                    det.setInputSize((320, 180))
                    _, det_res = det.detect(small2)
                    if det_res is not None and len(det_res) > 0:
                        faces = len(det_res)
                        best_face = max(det_res, key=lambda r: float(r[14]) * max(1.0, float(r[2]) * float(r[3])))
                        fx_c = (float(best_face[0]) + float(best_face[2]) * 0.5) / 320.0
                        focus_x = max(0.16, min(0.84, fx_c))
                except Exception:
                    pass

            # Reject ads, censor certificates, empty/dark/overexposed/static blank frames cleanly
            if is_ad_or_bumper_frame(act2):
                continue
            if contrast_std < 22.0 or brightness < 0.08 or brightness > 0.90:
                continue
            if faces == 0 and motion < 0.014:
                continue

            if faces == 0:
                try:
                    diff_m = np.abs(gray2.astype(np.float32) - gray1.astype(np.float32))
                    proj_x = diff_m.sum(axis=0)
                    tot_x = float(proj_x.sum())
                    if tot_x > 1.0:
                        cx_m = float(np.sum(np.arange(320) * proj_x) / tot_x) / 320.0
                        focus_x = max(0.20, min(0.80, cx_m))
                except Exception:
                    focus_x = 0.5

            if motion > 0.14:
                tag = "action_fast"
            elif faces >= 1 and brightness < 0.36:
                tag = "dark_intense"
            elif faces >= 1:
                tag = "closeup_face"
            elif brightness < 0.28:
                tag = "dark_intense"
            elif brightness > 0.56:
                tag = "bright_vibrant"
            else:
                tag = "wide_cinematic"

            thumb_name = ""
            if save_thumbs_dir:
                thumb_name = f"shot_{i:02d}.jpg"
                cv2.imwrite(os.path.join(save_thumbs_dir, thumb_name), small2, [int(cv2.IMWRITE_JPEG_QUALITY), 86])

            scene_words = " ".join(
                c["text"] for c in caps_cues if c.get("end", 0) >= t0 - 8.0 and c.get("start", 0) <= t1 + 8.0
            )[:240]
            if is_ad_or_bumper_text(scene_words):
                continue

            chosen_entry = {
                "idx": len(shots),
                "start": round(t0, 2),
                "end": round(t1, 2),
                "tag": tag,
                "motion": round(motion, 3),
                "brightness": round(brightness, 3),
                "faces": faces,
                "focus_x": round(focus_x, 3),
                "thumb": thumb_name,
                "scene_text": scene_words,
            }
            break
        if chosen_entry:
            shots.append(chosen_entry)

    cap.release()
    return shots or [{"idx": 0, "start": 0.0, "end": 4.0, "tag": "wide_cinematic", "motion": 0.2, "focus_x": 0.5}]


def _pick_trailer_shot(
    shots: List[Dict[str, Any]],
    desired_tag: str,
    used_indices: Set[int],
    progress_ratio: float,
    beat_text: str = "",
) -> Dict[str, Any]:
    """Selects an unused movie shot matching desired energy, bilingual caption keywords, and narrative arc."""
    txt_l = (beat_text or "").lower()
    beat_tokens = {w for w in re.split(r"[^a-zA-Z0-9\u0c00-\u0c7f\u0900-\u097f]+", txt_l) if len(w) >= 3}
    # Cross-script semantic anchors so Hindi/English explainers match Telugu full-movie WebVTT captions
    concept_groups = [
        ("brother", "brothers", "family", "orphan", "बच्चे", "भाई", "परिवार", "अनाथ", "తమ్ముడు", "అన్న", "అన్నా", "కుటుంబం"),
        ("train", "station", "railway", "ట్రైన్", "స్టేషన్", "రైలు", "ट्रेन", "स्टेशन", "रेलवे", "कबाड़"),
        ("fight", "action", "beat", "kill", "sword", "mar", "fight", "मार", "लड़ाई", "खून", "फाइट", "కొట్టు", "చంపు", "యుద్ధం"),
        ("wedding", "marriage", "bride", "heroine", "love", "शादी", "लड़की", "प्यार", "పెళ్లి", "ప్రేమ", "అమ్మాయి"),
        ("villain", "king", "bihar", "don", "minister", "गुंडा", "विलेन", "बिहार", "राज", "విలన్", "రాజా", "బీహార్"),
        ("sad", "cry", "dead", "die", "death", "रो", "मर", "मौत", "ఏడు", "చావు", "బాధ"),
    ]
    matched_concepts = [grp for grp in concept_groups if any(tok in txt_l for tok in grp)]
    best = shots[0]
    best_score = -999.0
    for s in shots:
        sc = 0.0
        if s["idx"] in used_indices:
            sc -= 8.0
        if s["tag"] == desired_tag:
            sc += 5.5
        if s.get("scene_text"):
            s_low = s["scene_text"].lower()
            hits = sum(1 for tok in beat_tokens if tok in s_low)
            for grp in matched_concepts:
                if any(tok in s_low for tok in grp):
                    hits += 1
            sc += min(10.0, hits * 3.0)
        # Follow full-movie story arc from opening -> mid -> climax across explainer progression
        shot_ratio = s["idx"] / float(max(1, len(shots) - 1))
        sc -= abs(shot_ratio - progress_ratio) * 3.5
        if sc > best_score:
            best_score = sc
            best = s
    used_indices.add(best["idx"])
    return best


def _condense_segments_to_budget(
    segments: List[Dict[str, Any]],
    total_dur: float,
    target_speech_budget: float = 47.0,
    words: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Merges raw fragments into complete sentences and selects an unbroken opening hook plus
    a chronological sequence of complete sentences fitting cleanly inside target_speech_budget
    with zero mid-sentence chops.
    """
    clean_segs = _merge_words_and_segments_to_sentences(words or [], segments or [], total_dur)
    if not clean_segs:
        # Fallback uniform chunking spanning the full explainer when Whisper yields sparse words
        chunk_d = min(6.0, max(3.6, total_dur / 36.0))
        synth = []
        t = 0.0
        while t < min(total_dur, target_speech_budget + chunk_d):
            e = min(total_dur, t + chunk_d)
            if e - t >= 1.2:
                synth.append({"start": round(t, 2), "end": round(e, 2), "text": "", "ends_sentence": True, "gap_after": 0.5})
            t += chunk_d
        hook_seg = synth[0] if synth else {"start": 0.0, "end": min(3.0, total_dur), "text": "", "ends_sentence": True, "gap_after": 0.5}
        body_segs = synth[1:] if len(synth) > 1 else synth
        return hook_seg, body_segs

    # Score every complete sentence for story/roast relevance
    def score_seg(seg: Dict[str, Any], idx: int) -> float:
        txt = seg["text"].lower()
        dur = seg["end"] - seg["start"]
        sc = min(4.0, len(txt.split()) * 0.25)
        if any(k in txt for k in ROAST_KEYWORDS + LOGIC_KEYWORDS + HYPE_KEYWORDS + COMEDY_KEYWORDS):
            sc += 6.0
        if 2.2 <= dur <= 12.0:
            sc += 3.0
        if idx < 3 or idx > len(clean_segs) - 4:
            sc += 2.5
        return sc

    # Opening hook = first complete sentence/opening cluster (2.0..9.5s) so video opens cleanly
    first_d = clean_segs[0]["end"] - clean_segs[0]["start"]
    if len(clean_segs) >= 2 and first_d < 3.5 and (clean_segs[1]["end"] - clean_segs[0]["start"]) <= 11.5:
        hook_seg = {
            "start": clean_segs[0]["start"],
            "end": clean_segs[1]["end"],
            "text": (clean_segs[0]["text"] + " " + clean_segs[1]["text"]).strip(),
            "ends_sentence": clean_segs[1].get("ends_sentence", True),
            "gap_after": clean_segs[1].get("gap_after", 0.3),
        }
        candidates = clean_segs[2:]
    else:
        hook_seg = dict(clean_segs[0])
        candidates = clean_segs[1:]

    if not candidates:
        return hook_seg, [hook_seg]

    total_cand_dur = sum(s["end"] - s["start"] for s in candidates)
    if total_cand_dur <= target_speech_budget:
        return hook_seg, candidates

    # Rank complete sentences while preserving natural narrative order (never truncating mid-sentence!)
    ranked_indices = sorted(range(len(candidates)), key=lambda i: score_seg(candidates[i], i), reverse=True)
    chosen_idxs: List[int] = []
    acc = 0.0
    for idx in ranked_indices:
        d = candidates[idx]["end"] - candidates[idx]["start"]
        if acc + d <= target_speech_budget + 1.5:
            chosen_idxs.append(idx)
            acc += d
        if acc >= target_speech_budget - 2.0:
            break

    if not chosen_idxs:
        chosen_idxs = [0]
    chosen_idxs.sort()
    return hook_seg, [dict(candidates[idx]) for idx in chosen_idxs]


def _parse_cue_time_sec(when_str: str) -> Optional[float]:
    s = str(when_str or "").strip().lower()
    if not s:
        return None
    m_hms = re.search(r"(\d+):(\d{2})(?::(\d{2}))?", s)
    if m_hms:
        if m_hms.group(3) is not None:
            return float(int(m_hms.group(1)) * 3600 + int(m_hms.group(2)) * 60 + int(m_hms.group(3)))
        return float(int(m_hms.group(1)) * 60 + int(m_hms.group(2)))
    m_sec = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\b", s)
    if m_sec:
        return float(m_sec.group(1))
    m_min = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)\b", s)
    if m_min:
        return float(m_min.group(1)) * 60.0
    return None


def _generate_ai_review_voiceover_track(
    trailer_path: str,
    movie_name: str,
    industry: str,
    release_year: str,
    language: str,
    lang_mix: str,
    narrator_mode: str,
    voice_id: str,
    target_duration: float,
    troll_frequency: str,
    troll_prefs: Optional[Dict[str, Any]],
    llm_director: Any,
    temp_dir: str,
    run_tag: str,
) -> Tuple[str, Dict[str, Any], List[str]]:
    """
    Generates an AI/Natural Human-Voiced Movie Review + Trolls narration track paired
    with exact word & segment timings when the creator does not supply an announcer video.
    """
    import asyncio
    from .movie_recap_director import _translate_texts_batch, resolve_voice_profile, synthesize_single_tts_audio

    lang_k = str(language or "te").strip().lower()[:2]
    if lang_k in ("au", ""):
        lang_k = "te"
    mix_norm = "pure_native" if str(lang_mix or "").strip().lower() in ("pure", "pure_native", "pure_telugu") else "natural_mix"
    prefs = troll_prefs or {}
    t_type = str(prefs.get("troll_type") or "all").replace("_", " ").strip()
    t_celeb = str(prefs.get("troll_celeb") or "").strip()
    t_sit = str(prefs.get("troll_situation") or "").strip()
    custom_cues = [c for c in (prefs.get("custom_troll_cues") or []) if isinstance(c, dict)]

    n_lines = max(4, min(10, int(round(max(25.0, float(target_duration or 60.0)) / 9.0))))
    meta_str = " ".join(x for x in (movie_name or "This film", release_year, industry) if x).strip()

    en_lines: List[str] = []
    has_ready_llm = bool(
        llm_director is not None
        and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False))
    )
    if has_ready_llm:
        try:
            prompt = (
                "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                "You write punchy, entertaining, crisp spoken Movie Review & Trolls reel scripts.\n"
                f"Write exactly {n_lines} short standalone reaction/review sentences for a {int(target_duration)}s video.\n"
                "Cover opening hook, trailer action visuals, hero entry mass hype, logic fail / comedy roast moment, "
                "and final theatre watch verdict. Keep each line under 16 words.\n"
                "Respond ONLY as a JSON array of actual spoken review sentences (NEVER output placeholder text like 'line 1' or 'line 2').\n"
                "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                f"Movie: {meta_str}\nTroll style: {t_type} | Meme context: {t_celeb} {t_sit}\n"
                "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
            )
            raw = llm_director._generate_raw(prompt, max_tokens=700)
            m = re.search(r"\[.*\]", raw, re.DOTALL)
            if m:
                arr = json.loads(m.group(0))
                if isinstance(arr, list):
                    en_lines = [
                        str(x).strip() for x in arr
                        if str(x).strip() and len(str(x).strip().split()) >= 4 and not re.match(r"^line\s*\d+$", str(x).strip(), re.I)
                    ][:n_lines]
        except Exception as exc:
            logger.debug("AI review script LLM fallback: %s", exc)

    if len(en_lines) < n_lines:
        base_pool = [
            f"Wait until you see the crazy trailer breakdown and twists in {movie_name or 'this movie'}!",
            f"From the very first frame, the visual intensity and background score set high expectations.",
            "Wait a second, did you seriously notice what just happened to logic and gravity right there?",
            "Hold on, some sequences bring pure goosebumps and theatre mass elevation!",
            "Meanwhile the over-the-top villain confrontation turns completely hilarious in this scene.",
            f"And if {t_sit or 'the climax twist'} hits like this on screen, fans are in for a rollercoaster!",
            "First half pacing tests your patience a bit, yet the dramatic interval punch saves the momentum.",
            f"Overall, {movie_name or 'this film'} delivers crazy comedy moments, shocks, and solid entertainment — drop your rating below!",
        ]
        while len(en_lines) < n_lines:
            en_lines.append(base_pool[len(en_lines) % len(base_pool)])

    # Inject any user custom situation prompt smoothly into the middle line so matched trolls trigger cleanly
    if t_sit and len(en_lines) >= 3:
        en_lines[min(2, len(en_lines) - 1)] = f"Look at this scene where {t_sit} — total comedy and shock!"
    for ci, cue in enumerate(custom_cues[:3]):
        when_s = str(cue.get("when") or "").strip()
        if when_s and not re.match(r"^\d+:\d+", when_s):
            idx_t = min(len(en_lines) - 1, 1 + ci)
            en_lines[idx_t] = f"Watch closely right when {when_s} happens in {movie_name or 'this film'}!"

    translated = _translate_texts_batch(en_lines, language=lang_k, llm_director=llm_director, movie_name=movie_name, lang_mix=mix_norm)
    voice_str, rate_str, pitch_str = resolve_voice_profile(narrator_mode, voice_id, lang_k)

    async def _synth_all() -> List[Tuple[str, str]]:
        out_pairs: List[Tuple[str, str]] = []
        for idx, line in enumerate(translated):
            mp3_p = os.path.join(temp_dir, f"temp_{run_tag}_aisp_{idx}.mp3")
            await synthesize_single_tts_audio(line, mp3_p, voice=voice_str, rate=rate_str, pitch=pitch_str, language=lang_k)
            if os.path.exists(mp3_p) and os.path.getsize(mp3_p) > 256:
                out_pairs.append((mp3_p, line))
        return out_pairs

    pairs = asyncio.run(_synth_all())
    if not pairs:
        raise RuntimeError("Could not synthesize narrator audio for Movie Review + Trolls.")

    created_temps: List[str] = [p for p, _ in pairs]
    wav_segs: List[str] = []
    segs_meta: List[Dict[str, Any]] = []
    words_meta: List[Dict[str, Any]] = []
    cursor_t = 0.0
    for idx, (mp3_p, text_ln) in enumerate(pairs):
        wav_p = os.path.join(temp_dir, f"temp_{run_tag}_aiw_{idx}.wav")
        run_ffmpeg(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", mp3_p, "-ar", "44100", "-ac", "2", wav_p], check=True)
        created_temps.append(wav_p)
        d = max(0.6, _ffprobe_duration(wav_p, 2.5))
        wav_segs.append(wav_p)
        s_t = round(cursor_t, 2)
        e_t = round(cursor_t + d, 2)
        segs_meta.append({"start": s_t, "end": e_t, "text": text_ln})
        toks = [w for w in text_ln.split() if w.strip()]
        if toks:
            dt = d / float(len(toks))
            for wi, tok in enumerate(toks):
                ws = round(s_t + wi * dt, 2)
                we = round(max(ws + 0.08, s_t + (wi + 1) * dt), 2)
                words_meta.append({"word": tok, "start": ws, "end": we, "probability": 0.99})
        cursor_t = e_t

    concat_list = os.path.join(temp_dir, f"temp_{run_tag}_aiconcat.txt")
    with open(concat_list, "w", encoding="utf-8") as cf:
        for wp in wav_segs:
            safe_wp = wp.replace("'", "'\\''")
            cf.write(f"file '{safe_wp}'\n")
    full_wav = os.path.join(temp_dir, f"temp_{run_tag}_aifull.wav")
    run_ffmpeg(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", concat_list, "-c", "copy", full_wav], check=True)
    created_temps.extend([concat_list, full_wav])

    # Wrap cleanly in a dark 720p MP4 with synthesized narration audio so downstream pipeline handles it identically
    rev_mp4 = os.path.join(temp_dir, f"temp_{run_tag}_aireview_src.mp4")
    total_audio_d = max(2.0, cursor_t)
    run_ffmpeg(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c=black:s=720x1280:r=30:d={total_audio_d:.2f}",
            "-i", full_wav,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", "-shortest", rev_mp4,
        ],
        check=True,
    )
    created_temps.append(rev_mp4)
    full_txt = " ".join(s["text"] for s in segs_meta)
    tx = {
        "language": lang_k,
        "duration": round(total_audio_d, 2),
        "segments": segs_meta,
        "words": words_meta,
        "full_text": full_txt,
        "full_transcript": full_txt,
        "has_speech": True,
    }
    return rev_mp4, tx, created_temps


def _classify_beats_for_trailer_and_trolls(
    body_beats: List[Dict[str, Any]],
    movie_name: str,
    language: str,
    bg_removal_mode: str,
    troll_frequency: str,
    llm_director: Any,
    target_duration: float = 60.0,
    troll_prefs: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Decides per spoken beat: visual cutaway mode, true underlying emotion, and whether a meme/troll
    clip should be inserted according to meme_mode and targeted `troll_prefs` (type/era/celeb/movie/cues).
    """
    mode = (troll_frequency or "elevate_emotion").strip().lower()
    if mode == "medium":
        mode = "elevate_emotion"
    prefs = troll_prefs or {}
    t_type = str(prefs.get("troll_type") or "").strip().lower()
    custom_cues = [c for c in (prefs.get("custom_troll_cues") or []) if isinstance(c, dict) and (c.get("query") or c.get("celeb") or c.get("when"))]

    llm_decisions: Dict[int, Dict[str, Any]] = {}
    has_ready_llm = bool(
        llm_director is not None
        and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False))
    )
    if has_ready_llm and body_beats and any(b["text"] for b in body_beats):
        try:
            beats_menu = "\n".join(f"{i}: \"{b['text'][:100]}\"" for i, b in enumerate(body_beats[:28]))
            prompt = (
                "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                "You are an expert Video Editor for Telugu, Hindi, Tamil & English reviews and reels.\n"
                "For each numbered spoken line, classify its emotion and meme suitability:\n"
                '- "visual": "trailer" (when referencing movie scenes, acting, songs, fights, VFX, visuals) or "speaker" (personal narration/verdict).\n'
                '- "shot_type": "action_fast" | "closeup_face" | "dark_intense" | "bright_vibrant" | "wide_cinematic".\n'
                '- "emotion": "cringe" | "boring" | "logic_fail" | "mass_hype" | "mind_blown" | "wholesome" | "sad_emotional" | "laugh" | "sarcasm" | "confusion" | "shocked" | "neutral".\n'
                '- "needs_troll": true ONLY if the speaker is criticizing, mocking, calling out cringe/lag/illogical flaws; false for praise/neutral narration.\n'
                '- "elevates_emotion": true if inserting a meme/reaction/joke enhances humor, hype, heart, shock, sadness, or critique.\n'
                "Respond ONLY with valid JSON: {\"beats\": [{\"i\": 0, \"visual\": \"trailer\", \"shot_type\": \"action_fast\", \"emotion\": \"mass_hype\", \"needs_troll\": false, \"elevates_emotion\": true}]}\n"
                "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                f"Movie: {movie_name} | Language: {language}\nLines:\n{beats_menu}\n"
                "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
            )
            raw = llm_director._generate_raw(prompt, max_tokens=1200)
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                for item in (parsed.get("beats") or []):
                    if isinstance(item, dict) and "i" in item:
                        llm_decisions[int(item["i"])] = item
        except Exception as exc:
            logger.debug("Beat classification LLM fallback: %s", exc)

    dur_scale = max(1.0, float(target_duration or 60.0) / 60.0)
    if mode == "none":
        max_trolls = 0
    elif mode == "heavy":
        max_trolls = max(4, min(14, int(round(3.2 * dur_scale))))
    else:
        max_trolls = max(2, min(9, int(round(2.0 * dur_scale))))
    candidates: List[Dict[str, Any]] = []

    for i, b in enumerate(body_beats):
        txt_l = b["text"].lower()
        dec = llm_decisions.get(i, {})

        is_roast = any(k in txt_l for k in ROAST_KEYWORDS)
        is_hype = any(k in txt_l for k in HYPE_KEYWORDS)
        is_wholesome = any(k in txt_l for k in WHOLESOME_KEYWORDS)
        is_comedy = any(k in txt_l for k in COMEDY_KEYWORDS)
        is_conf = any(k in txt_l for k in CONFUSION_KEYWORDS)
        is_vis = any(k in txt_l for k in VISUAL_REF_KEYWORDS)

        visual_choice = str(dec.get("visual") or ("trailer" if (is_vis or i % 2 == 1) else "speaker")).lower()
        if visual_choice == "trailer" or (bg_removal_mode in ("full_frame", "face_cutout", "chroma_key") and (i % 2 == 1)):
            visual_mode = "cutout_over_trailer" if bg_removal_mode in ("full_frame", "face_cutout", "chroma_key") else "trailer_cutaway"
        else:
            visual_mode = "reviewer_face"

        shot_tag = str(dec.get("shot_type") or (
            "action_fast" if is_hype else ("dark_intense" if is_roast else ("closeup_face" if i % 2 == 0 else "wide_cinematic"))
        ))

        emo = str(dec.get("emotion") or dec.get("troll_emotion") or "").lower().strip()
        is_logic = any(w in txt_l for w in LOGIC_KEYWORDS)
        if not emo or emo == "neutral":
            if is_logic:
                emo = "logic_fail"
            elif any(w in txt_l for w in ("boring", "slow", "drag", "lag", "sleep", "బోర్", "లాగ్", "बोरिंग", "போர்")):
                emo = "boring"
            elif is_comedy:
                emo = "laugh"
            elif is_roast:
                emo = "cringe"
            elif is_wholesome:
                emo = "sad_emotional" if any(k in txt_l for k in ("ట్రామా", "బాధ", "సెంటిమెంట్", "cry", "tears")) else "wholesome"
            elif is_hype:
                emo = "mass_hype"
            elif is_conf:
                emo = "shocked"
            else:
                emo = "laugh" if i % 2 == 0 else "sarcasm"

        llm_troll_flag = bool(dec.get("needs_troll") or (dec.get("insert_troll") and emo in ("cringe", "boring", "logic_fail", "roast")))
        llm_elevate_flag = bool(dec.get("elevates_emotion") or dec.get("insert_troll"))

        # Score how strongly this beat genuinely merits a troll vs emotional elevation
        roast_score = (2.5 if (is_roast or is_logic) else 0.0) + (1.5 if llm_troll_flag else 0.0)
        emo_score = roast_score + (2.0 if (is_hype or is_wholesome or is_comedy or is_conf) else 0.0) + (1.5 if llm_elevate_flag else 0.0)
        if not b.get("ends_sentence", True):
            roast_score = -99.0
            emo_score = -99.0

        candidates.append({
            **b,
            "visual_mode": visual_mode,
            "shot_tag": shot_tag,
            "insert_troll": False,
            "troll_emotion": emo,
            "troll_only": (mode == "smart_troll"),
            "_roast_score": roast_score,
            "_emo_score": emo_score,
        })

    # Evenly distribute triggered trolls/memes ONLY after complete sentences across temporal buckets
    n_beats = len(candidates)
    if max_trolls > 0 and n_beats > 0:
        bucket_count = min(max_trolls, n_beats)
        last_picked = -99
        for b_idx in range(bucket_count):
            lo = int((b_idx * n_beats) / bucket_count)
            hi = max(lo + 1, int(((b_idx + 1) * n_beats) / bucket_count))
            win = [
                idx for idx in range(lo, hi)
                if candidates[idx].get("ends_sentence", True) and (idx - last_picked >= 2 or n_beats <= bucket_count + 1)
            ]
            if not win:
                win = [idx for idx in range(lo, hi) if candidates[idx].get("ends_sentence", True)]
            if not win:
                continue
            if mode == "smart_troll":
                best_i = max(win, key=lambda idx: candidates[idx]["_roast_score"])
                if candidates[best_i]["_roast_score"] >= 1.5:
                    candidates[best_i]["insert_troll"] = True
                    last_picked = best_i
            else:
                best_i = max(win, key=lambda idx: candidates[idx]["_emo_score"])
                if candidates[best_i]["_emo_score"] >= 1.0:
                    candidates[best_i]["insert_troll"] = True
                    last_picked = best_i

    # Map explicit user "Add Troll Here" cues (timestamp or situational match) directly onto target beats
    type_default_emo = {
        "comedy_punch": "laugh",
        "sarcasm_roast": "sarcasm",
        "shock_twist": "shocked",
        "mass_elevation": "mass_hype",
        "sad_irony": "boring",
    }.get(t_type, "")
    for idx_c, item in enumerate(candidates):
        if type_default_emo and item.get("troll_emotion") in ("neutral", "laugh", "sarcasm"):
            item["troll_emotion"] = type_default_emo

    if custom_cues and candidates:
        for cue in custom_cues:
            q_txt = str(cue.get("query") or "").strip()
            when_txt = str(cue.get("when") or "").strip()
            target_t = _parse_cue_time_sec(when_txt)
            chosen_idx = None
            if target_t is not None:
                chosen_idx = min(
                    range(len(candidates)),
                    key=lambda idx_b: abs(((candidates[idx_b]["start"] + candidates[idx_b]["end"]) * 0.5) - target_t),
                )
            elif when_txt:
                w_toks = [w for w in re.split(r"[\s,;]+", when_txt.lower()) if len(w) >= 3]
                scored = [
                    (sum(1 for wt in w_toks if wt in str(c.get("text") or "").lower()), i)
                    for i, c in enumerate(candidates)
                ]
                scored.sort(reverse=True)
                if scored and scored[0][0] > 0:
                    chosen_idx = scored[0][1]
            if chosen_idx is None:
                chosen_idx = min(len(candidates) - 1, max(0, len(candidates) // 2))
            candidates[chosen_idx]["insert_troll"] = True
            if cue.get("emotion"):
                candidates[chosen_idx]["troll_emotion"] = str(cue["emotion"]).strip().lower()
            if q_txt or cue.get("celeb") or when_txt:
                candidates[chosen_idx]["forced_troll_cue"] = cue

    for item in candidates:
        item.pop("_roast_score", None)
        item.pop("_emo_score", None)
    return candidates


def render_movie_review_short(
    review_video_path: str,
    movie_name: str,
    industry: str,
    release_year: str,
    trailer_url: Optional[str],
    language: str,
    script_style: str,
    aspect_ratio: str,
    caption_preset: str,
    caption_position: str,
    bg_removal_mode: str,
    troll_frequency: str,
    sequence_blocks: List[str],
    custom_intro_path: Optional[str],
    custom_outro_path: Optional[str],
    music_track: Optional[str],
    bgm_volume: float,
    enable_watermark: bool,
    watermark_path: Optional[str],
    output_filename: str,
    llm_director: Any,
    temp_dir: str = "temp",
    output_dir: str = "output",
    local_trailer_path: Optional[str] = None,
    chroma_color: str = "auto",
    chroma_similarity: float = 0.28,
    intro_style: str = "kinetic_spotlight",
    pinned_shot_indices: Optional[List[int]] = None,
    enable_title_card: bool = False,
    enable_end_credits: bool = False,
    progress_cb: Optional[Any] = None,
    target_duration: float = 60.0,
    caption_scale: float = 1.0,
    control_cb: Optional[Any] = None,
    narrator_mode: str = "uploaded_announcer",
    voice_id: str = "",
    lang_mix: str = "natural_mix",
    troll_prefs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Full autonomous assembly of a configurable-length (60s or 4-min explainer) Movie Review + Trolls video.
    """
    from .editor_pipeline import VideoEditorPipeline
    from .audio_transcriber import AudioTranscriber
    from .subtitle_generator import SubtitleGenerator
    from .low_spec_optimizer import HardwareOptimizer
    from .background_remover import _detect_video_speaker_box
    from main import load_config

    hw_prof = HardwareOptimizer.apply_runtime_memory_caps()
    target_cap = max(15.0, min(14400.0, float(target_duration or 60.0)))
    os.makedirs(temp_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    if hw_prof.get("downscale_render"):
        dims = {"9:16": (int(hw_prof.get("render_width") or 720), int(hw_prof.get("render_height") or 1280)), "1:1": (720, 720), "16:9": (1280, 720)}
    else:
        dims = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
    tw, th = dims.get(aspect_ratio or "9:16", (int(hw_prof.get("render_width") or 1080), int(hw_prof.get("render_height") or 1920)))
    run_tag = f"mrev_{int(time.time())}_{os.getpid()}"
    temps_to_clean: List[str] = []

    def _report(pct: int, msg: str) -> None:
        if control_cb:
            while str(control_cb() or "running").lower() == "paused":
                time.sleep(0.45)
            if str(control_cb() or "running").lower() in ("cancelled", "canceled", "stop", "stopped"):
                raise RuntimeError("Render cancelled by user.")
        if progress_cb:
            try:
                progress_cb(int(pct), msg)
            except Exception:
                pass

    def _is_cancelled() -> bool:
        return bool(control_cb and str(control_cb() or "running").lower() in ("cancelled", "canceled", "stop", "stopped"))

    try:
        # 1. Acquire verified movie trailer / movie footage
        _report(10, "Resolving movie trailer / visual cutaways...")
        orig_clip_p = review_video_path if (review_video_path and os.path.exists(review_video_path)) else None
        trailer_info = acquire_movie_footage(
            movie_name=movie_name,
            industry=industry,
            release_year=release_year,
            trailer_url=trailer_url,
            local_trailer_path=local_trailer_path or (orig_clip_p if str(narrator_mode or "") in ("natural", "ai_voiceover") else None),
            fallback_local_path=orig_clip_p,
            progress_cb=_report,
            cancel_check=_is_cancelled,
        )
        trailer_path = trailer_info["path"]
        same_source_as_announcer = bool(
            orig_clip_p
            and os.path.exists(orig_clip_p)
            and os.path.exists(trailer_path)
            and (
                os.path.abspath(trailer_path) == os.path.abspath(orig_clip_p)
                or bool(trailer_info.get("is_self_fallback"))
            )
            and str(narrator_mode or "uploaded_announcer").strip().lower() not in ("natural", "ai_voiceover")
        )
        trailer_crop = _detect_letterbox_crop(trailer_path, probe_t=300.0 if _ffprobe_duration(trailer_path, 90.0) > 600.0 else 5.0)
        trailer_shots = index_trailer_shots(trailer_path, num_windows=24, crop_info=trailer_crop)

        # 2. Resolve Voiceover / Explainer Audio (AI/Natural Voice Synth OR Uploaded Announcer Transcribe)
        eff_lang = None if not language or language == "auto" else str(language).strip().lower()
        full_tx: Dict[str, Any] = {}
        use_synth_narr = str(narrator_mode or "uploaded_announcer").strip().lower() in ("natural", "ai_voiceover") or not orig_clip_p
        if use_synth_narr:
            _report(22, "Writing & voicing Movie Review + Trolls narration...")
            synth_rev_p, full_tx, ai_temps = _generate_ai_review_voiceover_track(
                trailer_path=trailer_path,
                movie_name=movie_name,
                industry=industry,
                release_year=release_year,
                language=eff_lang or "te",
                lang_mix=lang_mix or "natural_mix",
                narrator_mode="ai_voiceover" if str(narrator_mode or "") == "ai_voiceover" else "natural",
                voice_id=voice_id or "",
                target_duration=target_cap,
                troll_frequency=troll_frequency,
                troll_prefs=troll_prefs,
                llm_director=llm_director,
                temp_dir=temp_dir,
                run_tag=run_tag,
            )
            temps_to_clean.extend(ai_temps)
            review_video_path = synth_rev_p
            bg_removal_mode = "none"
            scan_cap = max(180.0, target_cap * 2.0)
        else:
            _report(24, "Transcribing explanation audio...")
            scan_cap = max(180.0, min(720.0, target_cap * 2.4))
            sidecar_caps = os.path.splitext(review_video_path)[0] + "_caps.json"
            if os.path.exists(sidecar_caps):
                try:
                    with open(sidecar_caps, "r", encoding="utf-8") as cf:
                        sc_data = json.load(cf) or {}
                    sc_segs = sc_data.get("segments") or []
                    if len(sc_segs) >= 8:
                        full_tx = {
                            "language": eff_lang or sc_data.get("language") or "te",
                            "segments": [s for s in sc_segs if float(s.get("end", 0)) <= scan_cap],
                            "words": [w for w in (sc_data.get("words") or []) if float(w.get("end", 0)) <= scan_cap],
                            "full_text": sc_data.get("full_text") or " ".join(s.get("text", "") for s in sc_segs),
                            "has_speech": True,
                        }
                        logger.info("Using clean VTT sidecar captions for explainer (%d segments, lang=%s).", len(full_tx["segments"]), full_tx["language"])
                except Exception:
                    full_tx = {}
            if not full_tx:
                asr_model = None if eff_lang in ("hi", "te", "ta", "ml", "kn") else "base"
                transcriber = AudioTranscriber(model_size=asr_model)
                full_tx = transcriber.transcribe_with_words(
                    review_video_path,
                    language=eff_lang,
                    fast_scan=True,
                    max_duration_sec=scan_cap,
                )
        detected_lang = eff_lang or full_tx.get("language") or "en"
        review_dur = min(scan_cap, _ffprobe_duration(review_video_path, full_tx.get("duration") or 30.0))

        # 3. Sequence time budgeting to fit target_cap (60s short or 240s 4-min explainer)
        _report(40, f"Planning {int(round(target_cap))}s beats, scenes & trolls...")
        seq = [s.lower() for s in (sequence_blocks or ["hook", "review_body"])]
        has_custom_intro = bool(custom_intro_path and os.path.exists(custom_intro_path))
        has_custom_outro = bool(custom_outro_path and os.path.exists(custom_outro_path))
        want_gen_intro = bool(enable_title_card and (intro_style or "").lower() not in ("none", "skip"))
        want_gen_outro = bool(enable_end_credits)

        has_hook = "hook" in seq
        has_intro = ("intro" in seq) and (has_custom_intro or want_gen_intro)
        has_outro = ("outro" in seq) and (has_custom_outro or want_gen_outro)

        intro_dur = 2.4 if has_intro else 0.0
        outro_dur = 2.4 if has_outro else 0.0
        if has_custom_intro:
            intro_dur = min(5.0, _ffprobe_duration(custom_intro_path, 2.5))
        if has_custom_outro:
            outro_dur = min(5.0, _ffprobe_duration(custom_outro_path, 2.5))

        if has_custom_intro and "intro" not in seq:
            seq.insert(1 if has_hook else 0, "intro")
        if has_custom_outro and "outro" not in seq:
            seq.append("outro")

        dur_mult = max(1.0, target_cap / 60.0)
        troll_budget = 0.0 if troll_frequency == "none" else (9.0 * dur_mult if troll_frequency == "heavy" else 4.2 * dur_mult)
        hook_reserve = min(10.5, review_dur * 0.15) if has_hook else 0.0
        speech_budget = max(14.0, (target_cap - 3.0) - intro_dur - outro_dur - troll_budget - hook_reserve)

        hook_seg, body_segs = _condense_segments_to_budget(
            full_tx.get("segments") or [],
            review_dur,
            target_speech_budget=speech_budget,
            words=full_tx.get("words") or [],
        )
        # Pre-scout targeted celeb/movie/era/dialogue troll clips when specified in troll_prefs
        t_prefs = dict(troll_prefs or {})
        if troll_frequency != "none" and any(t_prefs.get(k) for k in ("troll_celeb", "troll_movie", "troll_situation", "custom_troll_cues")):
            _report(36, "Scouting matching meme & troll clips for your criteria...")
            eff_tlang = str(t_prefs.get("troll_language") or detected_lang or "all")
            if any(t_prefs.get(k) for k in ("troll_celeb", "troll_movie", "troll_situation")):
                main_scout = ensure_targeted_troll_clip(
                    query_hint=str(t_prefs.get("troll_situation") or ""),
                    emotion="laugh",
                    language=eff_tlang,
                    celeb=str(t_prefs.get("troll_celeb") or ""),
                    movie=str(t_prefs.get("troll_movie") or ""),
                    era=str(t_prefs.get("troll_era") or ""),
                    situation=str(t_prefs.get("troll_situation") or ""),
                    troll_type=str(t_prefs.get("troll_type") or ""),
                )
                if main_scout and main_scout.get("id"):
                    t_prefs["forced_main_troll_id"] = main_scout["id"]
            for tc_cue in (t_prefs.get("custom_troll_cues") or [])[:6]:
                if isinstance(tc_cue, dict) and (tc_cue.get("query") or tc_cue.get("celeb") or tc_cue.get("when")):
                    sc_entry = ensure_targeted_troll_clip(
                        query_hint=str(tc_cue.get("query") or tc_cue.get("when") or ""),
                        emotion=str(tc_cue.get("emotion") or "laugh"),
                        language=eff_tlang,
                        celeb=str(tc_cue.get("celeb") or t_prefs.get("troll_celeb") or ""),
                        movie=str(t_prefs.get("troll_movie") or ""),
                        era=str(t_prefs.get("troll_era") or ""),
                        situation=str(tc_cue.get("when") or ""),
                        troll_type=str(t_prefs.get("troll_type") or ""),
                    )
                    if sc_entry and sc_entry.get("id"):
                        tc_cue["forced_troll_id"] = sc_entry["id"]

        beat_plan = _classify_beats_for_trailer_and_trolls(
            body_segs,
            movie_name=movie_name,
            language=detected_lang,
            bg_removal_mode=bg_removal_mode,
            troll_frequency=troll_frequency,
            llm_director=llm_director,
            target_duration=target_cap,
            troll_prefs=t_prefs,
        )

        # Generate multilingual movie review titles / credits via LLMDirector
        lang_code, _ = llm_director._language_directive(detected_lang, script_style)
        raw_transcript_summary = full_tx.get("full_text") or (hook_seg["text"] if hook_seg else movie_name)
        tc_meta = llm_director.generate_title_and_credits(
            source_name=movie_name or "Movie Review",
            mood="Movie Review & Trolls",
            transcript=raw_transcript_summary,
            hook_text=(hook_seg["text"] if hook_seg and hook_seg.get("text") else f"{movie_name} Review"),
            language=lang_code,
            script_style=script_style,
        )

        # Helper to trim review video with smooth 45ms audio fade envelope + balanced loudness
        def trim_review(s_t: float, e_t: float, out_p: str) -> str:
            dur_tr = max(0.5, e_t - s_t)
            fade_out_st = max(0.08, dur_tr - 0.06)
            run_ffmpeg(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{s_t:.2f}", "-t", f"{dur_tr:.2f}",
                    "-i", review_video_path,
                    "-af", f"dynaudnorm=f=150:g=11:p=0.85:m=6,afade=t=in:st=0:d=0.04,afade=t=out:st={fade_out_st:.2f}:d=0.06",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                    out_p,
                ],
                check=True,
            )
            temps_to_clean.append(out_p)
            return out_p

        raw_words = full_tx.get("words") or []
        raw_segs = full_tx.get("segments") or []
        timeline_words: List[Dict[str, Any]] = []
        timeline_segments: List[Dict[str, Any]] = []

        def _append_timeline_speech(clip_p: str, cfg: Dict[str, Any], raw_s: Optional[float] = None, raw_e: Optional[float] = None, fallback_d: float = 2.5) -> float:
            actual_d = _ffprobe_duration(clip_p, fallback_d)
            tl_start = running_time
            timeline_pieces.append((clip_p, cfg))
            if raw_s is not None and raw_e is not None and raw_e > raw_s:
                for w in raw_words:
                    ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
                    if we > raw_s and ws < raw_e:
                        mapped_s = tl_start + max(0.0, ws - raw_s)
                        mapped_e = tl_start + min(actual_d, max(ws - raw_s + 0.05, we - raw_s))
                        if mapped_e > mapped_s:
                            timeline_words.append({**w, "start": round(mapped_s, 2), "end": round(mapped_e, 2)})
                for sg in raw_segs:
                    ss, se = float(sg.get("start", 0.0)), float(sg.get("end", 0.0))
                    if se > raw_s and ss < raw_e:
                        ms = tl_start + max(0.0, ss - raw_s)
                        me = tl_start + min(actual_d, max(ss - raw_s + 0.1, se - raw_s))
                        if me > ms:
                            timeline_segments.append({"start": round(ms, 2), "end": round(me, 2), "text": sg.get("text", "")})
            return actual_d

        # Helper to prepare trailer clip with reviewer voice (optionally with background removal cutout!)
        used_shots: Set[int] = set()
        used_trolls: Set[str] = set()
        troll_sfx_cues: List[Dict[str, Any]] = []
        timeline_pieces: List[Tuple[str, Dict[str, Any]]] = []  # (path, clip_cfg)

        # Detect static/slide-based explainers (like NotebookLM presentations) so we never show white slides over movie scenes
        is_slide_explainer = False
        try:
            cap_sl = cv2.VideoCapture(review_video_path)
            if cap_sl.isOpened():
                fps_sl = cap_sl.get(cv2.CAP_PROP_FPS) or 25.0
                n_fr_sl = int(cap_sl.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                diffs = []
                for frac in (0.12, 0.25, 0.40, 0.55, 0.72, 0.86):
                    f0 = max(0, min(n_fr_sl - 15, int(n_fr_sl * frac)))
                    cap_sl.set(cv2.CAP_PROP_POS_FRAMES, f0)
                    r1, im1 = cap_sl.read()
                    cap_sl.set(cv2.CAP_PROP_POS_FRAMES, f0 + int(max(4, fps_sl * 0.35)))
                    r2, im2 = cap_sl.read()
                    if r1 and r2:
                        g1 = cv2.cvtColor(cv2.resize(im1, (160, 90)), cv2.COLOR_BGR2GRAY)
                        g2 = cv2.cvtColor(cv2.resize(im2, (160, 90)), cv2.COLOR_BGR2GRAY)
                        diffs.append(float(np.mean(np.abs(g2.astype(np.float32) - g1.astype(np.float32)))))
                cap_sl.release()
                if diffs and float(np.median(diffs)) < 4.5:
                    is_slide_explainer = True
                    logger.info("Detected slide/static explainer visuals (median_diff=%.2f); forcing 100%% movie footage visuals.", float(np.median(diffs)))
        except Exception:
            is_slide_explainer = False

        def build_hook_clip() -> Tuple[str, Dict[str, Any], float, float]:
            h_s = hook_seg["start"] if hook_seg else 0.0
            h_e = hook_seg["end"] if hook_seg else min(3.0, review_dur)
            raw_hook = trim_review(h_s, h_e, os.path.join(temp_dir, f"temp_{run_tag}_hook_raw.mp4"))
            hook_trans = {"type": "cut", "duration": 0.0} if target_cap > 90.0 else {"type": "fadeblack", "duration": 0.25}
            if is_slide_explainer and trailer_shots:
                h_shot = _pick_trailer_shot(trailer_shots, "action_fast", used_shots, 0.04, beat_text=hook_seg["text"] if hook_seg else "")
                h_dur = max(1.0, _ffprobe_duration(raw_hook, max(1.2, h_e - h_s)))
                h_fx = float(h_shot.get("focus_x") or 0.5)
                tr_hk = os.path.join(temp_dir, f"temp_{run_tag}_hook_tr.mp4")
                comp_hk = os.path.join(temp_dir, f"temp_{run_tag}_hook_comp.mp4")
                hk_vf = _build_cinema_vf_expr(tw, th, h_fx, trailer_crop)
                run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{h_shot['start']:.2f}", "-t", f"{h_dur:.2f}",
                        "-i", trailer_path,
                        "-filter_complex", hk_vf,
                        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
                        tr_hk,
                    ],
                    check=True,
                )
                run_ffmpeg(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", tr_hk, "-i", raw_hook,
                        "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                        "-shortest", comp_hk,
                    ],
                    check=True,
                )
                temps_to_clean.extend([tr_hk, comp_hk])
                return comp_hk, {"reframe_mode": "center_crop", "zoom_level": 1.0, "already_normalized": True, "transition_out": hook_trans}, h_s, h_e
            return raw_hook, {"reframe_mode": "smart_auto", "zoom_level": 1.08, "transition_out": hook_trans}, h_s, h_e

        def build_intro_clip() -> Tuple[str, Dict[str, Any]]:
            if custom_intro_path and os.path.exists(custom_intro_path):
                return custom_intro_path, {"reframe_mode": "center_crop", "zoom_level": 1.0, "transition_out": {"type": "fade", "duration": 0.30}}
            intro_p = os.path.join(temp_dir, f"temp_{run_tag}_intro.mp4")
            tc = dict(tc_meta.get("title_card") or {})
            tc.update({
                "eyebrow": f"{(industry or 'CINEMA').upper()} // {release_year or 'REVIEW'}",
                "headline": movie_name[:50] or tc.get("headline", "MOVIE REVIEW"),
                "accent_word": (movie_name.split()[0] if movie_name.split() else ""),
                "subtitle": tc.get("subtitle") or "60-Second Verdict + Trailer Breakdown & Trolls",
                "footer_tag": f"{(release_year or '').strip()} REVIEW & TROLL CUT".strip(),
                "aspect_ratio": aspect_ratio,
                "intro_style": intro_style or "kinetic_spotlight",
            })
            render_title_card_mp4(tc, intro_p, duration=intro_dur, fps=30)
            temps_to_clean.append(intro_p)
            return intro_p, {"reframe_mode": "center_crop", "zoom_level": 1.0, "transition_out": {"type": "wipeleft", "duration": 0.28}}

        def build_outro_clip() -> Tuple[str, Dict[str, Any]]:
            if custom_outro_path and os.path.exists(custom_outro_path):
                return custom_outro_path, {"reframe_mode": "center_crop", "zoom_level": 1.0, "transition_out": {"type": "cut", "duration": 0.0}}
            outro_p = os.path.join(temp_dir, f"temp_{run_tag}_outro.mp4")
            ec = dict(tc_meta.get("end_credits") or {})
            ec.update({
                "eyebrow": f"VERDICT & CREDITS // {(industry or 'FILM').upper()}",
                "title": f"{movie_name} ({release_year})".strip()[:38],
                "credits": [
                    {"role": "MOVIE & TRAILER", "name": trailer_info.get("title", movie_name)[:48]},
                    {"role": "LANGUAGE & CAPTIONS", "name": f"{detected_lang.upper()} ({script_style})"},
                    {"role": "TROLL & BG CUTOUT", "name": f"AI Matched ({bg_removal_mode.replace('_', ' ').title()})"},
                ],
                "footer_note": "SUBSCRIBE FOR MORE 60S REVIEWS & TROLLS",
                "aspect_ratio": aspect_ratio,
            })
            render_end_credits_mp4(ec, outro_p, duration=outro_dur, fps=30)
            temps_to_clean.append(outro_p)
            return outro_p, {"reframe_mode": "center_crop", "zoom_level": 1.0, "transition_out": {"type": "cut", "duration": 0.0}}

        pinned_queue = [s for s in trailer_shots if s["idx"] in set(pinned_shot_indices or [])]
        pin_cursor = 0

        running_time = 0.0
        time_ceiling = target_cap - 1.5
        for block in seq:
            if block == "hook":
                p, cfg, h_s, h_e = build_hook_clip()
                d = _ffprobe_duration(p, 2.8)
                if running_time + d <= time_ceiling:
                    actual_d = _append_timeline_speech(p, cfg, h_s, h_e, d)
                    running_time += actual_d
            elif block == "intro":
                if not has_intro:
                    continue
                p, cfg = build_intro_clip()
                d = _ffprobe_duration(p, intro_dur)
                if running_time + d <= time_ceiling:
                    timeline_pieces.append((p, cfg))
                    running_time += d
            elif block == "review_body":
                _report(55, "Compositing matching movie scenes, cutouts & trolls...")
                n_beats = max(1, len(beat_plan))
                has_speaker_cam = not is_slide_explainer
                if has_speaker_cam and bg_removal_mode in ("full_frame", "face_cutout"):
                    # Check whether explainer video has a real speaker on camera vs voiceover slides
                    has_speaker_cam = (_detect_video_speaker_box(review_video_path) is not None)

                for b_idx, beat in enumerate(beat_plan):
                    if running_time >= target_cap - 3.0:
                        break
                    b_s, b_e = beat["start"], beat["end"]
                    b_dur = max(0.8, b_e - b_s)
                    if running_time + b_dur > time_ceiling:
                        b_e = round(b_s + (time_ceiling - running_time), 2)
                        b_dur = max(0.8, b_e - b_s)
                    rev_seg = trim_review(b_s, b_e, os.path.join(temp_dir, f"temp_{run_tag}_b{b_idx}_rev.mp4"))

                    mode = beat["visual_mode"]
                    # Prevent compositing/cutting the announcer over their own video when no distinct Clip 2 / Trailer exists!
                    if same_source_as_announcer and mode in ("cutout_over_trailer", "trailer_cutaway"):
                        mode = "speaker_full"
                    # Force pure movie visual cutaways when narrator is synthesized AI/Human audio (no webcam speaker)
                    elif use_synth_narr or is_slide_explainer or (not has_speaker_cam and bg_removal_mode in ("full_frame", "face_cutout")):
                        mode = "trailer_cutaway"

                    if mode in ("trailer_cutaway", "cutout_over_trailer"):
                        if pinned_queue:
                            shot = pinned_queue[pin_cursor % len(pinned_queue)]
                            pin_cursor += 1
                            sub_shots = [(b_dur, shot)]
                        else:
                            # Long unbroken sentences cycle cleanly through 2-3 matching movie scenes (~3.8s each) under continuous host audio
                            n_sub = max(1, min(4, int(round(b_dur / 3.8)))) if mode == "trailer_cutaway" else 1
                            sub_shots = []
                            base_prog = b_idx / float(n_beats)
                            sent_toks = beat.get("text", "").split()
                            for s_i in range(n_sub):
                                sub_d = round(b_dur / float(n_sub), 2)
                                if s_i == n_sub - 1:
                                    sub_d = round(max(0.8, b_dur - sum(d for d, _ in sub_shots)), 2)
                                lo_tok = int((s_i * len(sent_toks)) / n_sub)
                                hi_tok = max(lo_tok + 1, int(((s_i + 1) * len(sent_toks)) / n_sub))
                                sub_txt = " ".join(sent_toks[lo_tok:hi_tok]) or beat.get("text", "")
                                sh = _pick_trailer_shot(
                                    trailer_shots,
                                    beat["shot_tag"],
                                    used_shots,
                                    min(0.98, base_prog + (s_i * 0.015)),
                                    beat_text=sub_txt,
                                )
                                sub_shots.append((sub_d, sh))

                        tr_seg = os.path.join(temp_dir, f"temp_{run_tag}_b{b_idx}_tr.mp4")
                        use_bar_blur = (mode == "trailer_cutaway")
                        sub_files: List[str] = []
                        for s_i, (sub_d, sh) in enumerate(sub_shots):
                            sf_p = tr_seg if len(sub_shots) == 1 else os.path.join(temp_dir, f"temp_{run_tag}_b{b_idx}_sub{s_i}.mp4")
                            focus_x = float(sh.get("focus_x") or 0.5)
                            xf_pad = 0.20 if (len(sub_shots) > 1 and s_i < len(sub_shots) - 1) else 0.0
                            vf_str = _build_cinema_vf_expr(tw, th, focus_x, trailer_crop) if use_bar_blur else (
                                f"[0:v]{(trailer_crop['expr'] + ',') if trailer_crop else ''}scale={tw}:{th}:force_original_aspect_ratio=increase,"
                                f"crop={tw}:{th}:x='max(0,min(iw-ow,iw*{focus_x:.3f}-ow/2))':y='(ih-oh)/2',setsar=1,fps=30"
                            )
                            run_ffmpeg(
                                [
                                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                                    "-ss", f"{sh['start']:.2f}", "-t", f"{sub_d + xf_pad:.2f}",
                                    "-i", trailer_path,
                                    "-filter_complex", vf_str,
                                    "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
                                    sf_p,
                                ],
                                check=True,
                            )
                            temps_to_clean.append(sf_p)
                            sub_files.append(sf_p)

                        if len(sub_files) > 1:
                            # Gentle 0.18s cross-dissolve between sub-shots inside this unbroken sentence
                            cmd_xf = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
                            for sf_p in sub_files:
                                cmd_xf.extend(["-i", sf_p])
                            xf_parts = []
                            cur_v = "0:v"
                            acc_d = _ffprobe_duration(sub_files[0], sub_shots[0][0])
                            for xi in range(len(sub_files) - 1):
                                off = max(0.2, acc_d - 0.18)
                                ov = f"xv{xi}"
                                xf_parts.append(f"[{cur_v}][{xi+1}:v]xfade=transition=fade:duration=0.18:offset={off:.3f}[{ov}]")
                                cur_v = ov
                                acc_d += _ffprobe_duration(sub_files[xi+1], sub_shots[xi+1][0]) - 0.18
                            cmd_xf.extend([
                                "-filter_complex", ";".join(xf_parts),
                                "-map", f"[{cur_v}]", "-an",
                                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
                                tr_seg,
                            ])
                            res_xf = run_ffmpeg(cmd_xf, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                            if res_xf.returncode != 0:
                                tr_seg = sub_files[0]
                            else:
                                temps_to_clean.append(tr_seg)

                        combined_seg = os.path.join(temp_dir, f"temp_{run_tag}_b{b_idx}_comp.mp4")
                        if mode == "cutout_over_trailer" and bg_removal_mode in ("full_frame", "face_cutout", "chroma_key"):
                            try:
                                composite_person_over_background(
                                    foreground_video=rev_seg,
                                    background_video=tr_seg,
                                    output_path=combined_seg,
                                    mode=bg_removal_mode,
                                    target_width=tw,
                                    target_height=th,
                                    position="bottom_center",
                                    fps=30,
                                    seg_stride=6 if bg_removal_mode in ("full_frame", "face_cutout") else 2,
                                    chroma_color=chroma_color,
                                    chroma_similarity=chroma_similarity,
                                )
                            except Exception as bg_err:
                                logger.warning("Cutout composite fallback to pure trailer cutaway: %s", bg_err)
                                mode = "trailer_cutaway"

                        if mode == "trailer_cutaway":
                            run_ffmpeg(
                                [
                                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                                    "-i", tr_seg, "-i", rev_seg,
                                    "-map", "0:v:0", "-map", "1:a:0",
                                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                                    "-shortest", combined_seg,
                                ],
                                check=True,
                            )
                        temps_to_clean.append(combined_seg)
                        actual_seg_d = _append_timeline_speech(
                            combined_seg,
                            {"reframe_mode": "center_crop", "zoom_level": 1.0, "already_normalized": True, "transition_out": {"type": "cut", "duration": 0.0}},
                            b_s, b_e, b_dur,
                        )
                    else:
                        actual_seg_d = _append_timeline_speech(
                            rev_seg,
                            {"reframe_mode": "smart_auto", "zoom_level": 1.0, "transition_out": {"type": "cut", "duration": 0.0}},
                            b_s, b_e, b_dur,
                        )

                    running_time += actual_seg_d

                    # Drop matched Troll/Meme clip immediately after beat when triggered & under ceiling
                    if beat.get("insert_troll") and running_time < (target_cap - 3.5):
                        forced_cue = beat.get("forced_troll_cue") or {}
                        beat_prefs = dict(t_prefs)
                        if forced_cue:
                            beat_prefs = {
                                **t_prefs,
                                "forced_troll_id": str(forced_cue.get("forced_troll_id") or ""),
                                "troll_celeb": str(forced_cue.get("celeb") or t_prefs.get("troll_celeb") or ""),
                                "troll_situation": str(forced_cue.get("query") or forced_cue.get("when") or t_prefs.get("troll_situation") or ""),
                            }
                        elif t_prefs.get("forced_main_troll_id") and t_prefs["forced_main_troll_id"] not in used_trolls:
                            beat_prefs = {**t_prefs, "forced_troll_id": str(t_prefs["forced_main_troll_id"])}
                        troll = match_troll_for_beat(
                            beat["text"],
                            beat["troll_emotion"],
                            detected_lang,
                            used_trolls,
                            troll_only=bool(beat.get("troll_only")),
                            troll_prefs=beat_prefs,
                        )
                        if troll:
                            used_trolls.add(troll["id"])
                            troll_src = resolve_troll_video_path(troll)
                            troll_d = min(3.2, float(troll.get("duration") or 2.2))
                            if running_time + troll_d <= (target_cap - 1.0):
                                troll_cut = os.path.join(temp_dir, f"temp_{run_tag}_b{b_idx}_troll.mp4")
                                meme_crop = _detect_letterbox_crop(troll_src, probe_t=0.4)
                                meme_vf = _build_cinema_vf_expr(tw, th, 0.50, meme_crop)
                                fade_tr_out = max(0.15, troll_d - 0.06)
                                cmd_troll = [
                                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                                    "-i", troll_src, "-t", f"{troll_d:.2f}",
                                    "-filter_complex", meme_vf,
                                    "-af", f"dynaudnorm=f=150:g=11:p=0.85:m=6,afade=t=in:st=0:d=0.04,afade=t=out:st={fade_tr_out:.2f}:d=0.06",
                                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
                                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                                    troll_cut,
                                ]
                                run_ffmpeg(cmd_troll, check=True)
                                temps_to_clean.append(troll_cut)
                                troll_sfx_cues.append({"id": troll.get("sfx") or "vine_boom", "time": round(running_time, 2), "gain": 0.25})
                                timeline_pieces.append((troll_cut, {"reframe_mode": "center_crop", "zoom_level": 1.0, "already_normalized": True, "transition_out": {"type": "cut", "duration": 0.0}}))
                                running_time += _ffprobe_duration(troll_cut, troll_d)
            elif block == "outro":
                if not has_outro:
                    continue
                p, cfg = build_outro_clip()
                d = _ffprobe_duration(p, outro_dur)
                timeline_pieces.append((p, cfg))
                running_time += d

        if not timeline_pieces:
            raise RuntimeError("No timeline segments could be generated from the review video.")

        _report(75, "Stitching timeline sequence...")

        clip_paths = [p for p, _ in timeline_pieces]
        clip_cfgs = [c for _, c in timeline_pieces]

        composer = MultiClipComposer(temp_dir=temp_dir, target_width=tw, target_height=th)
        if len(clip_paths) > 1:
            stitched = os.path.join(temp_dir, f"temp_{run_tag}_stitched.mp4")
            assembled = composer.stitch_clips(clip_paths, stitched, clip_cfgs)
            temps_to_clean.append(stitched)
        else:
            normed = os.path.join(temp_dir, f"temp_{run_tag}_norm.mp4")
            assembled = composer.normalize_clip(clip_paths[0], normed, "smart_auto", 1.0, None)
            temps_to_clean.append(normed)

        # Enforce crisp hard ceiling <= target_cap
        if _ffprobe_duration(assembled, running_time) > target_cap:
            capped = os.path.join(temp_dir, f"temp_{run_tag}_cap.mp4")
            run_ffmpeg(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", assembled, "-t", f"{max(10.0, target_cap - 0.2):.1f}",
                    "-c:v", "copy", "-c:a", "copy",
                    capped,
                ],
                check=True,
            )
            temps_to_clean.append(capped)
            assembled = capped

        # 4. Run final multilingual subtitle burn-in (TE / HI / TA / EN) with pure dialogue audio unless music explicitly selected
        _report(85, "Burning subtitles & finalizing MP4...")
        eff_music = None if (not music_track or str(music_track).strip().lower() in ("none", "no_music", "dialogue_only")) else music_track
        cfg = load_config()
        editor = VideoEditorPipeline(cfg, style_name="viral_hyper", target_width=tw, target_height=th)
        mapped_tx = {
            "language": detected_lang,
            "words": timeline_words,
            "segments": timeline_segments,
            "full_text": " ".join(s.get("text", "") for s in timeline_segments),
            "full_transcript": " ".join(s.get("text", "") for s in timeline_segments),
            "has_speech": len(timeline_words) > 0,
        } if (timeline_words or timeline_segments) else None

        eff_cp = str(caption_preset or "hormozi").strip().lower()
        final_res = editor.process_video(
            input_video_path=assembled,
            music_track=eff_music,
            watermark_path=watermark_path,
            enable_blur_in=True,
            enable_fades=True,
            caption_preset=("hormozi" if eff_cp == "none" else eff_cp),
            caption_font="Impact",
            caption_position=caption_position or "smart",
            caption_scale=float(caption_scale or 1.0),
            skip_jump_cuts=True,
            detect_existing_music=False,
            enable_watermark=bool(enable_watermark and watermark_path),
            sfx_cues=troll_sfx_cues,
            bgm_volume=0.0 if eff_music is None else (bgm_volume or 0.12),
            separate_dialogue_music=bool(eff_music is not None),
            caption_mode=("none" if eff_cp == "none" else "speech_only"),
            language=detected_lang,
            script_style=script_style,
            output_filename=output_filename,
            precomputed_transcript=mapped_tx,
        )

        final_path = final_res["video_path"]
        final_dur = round(_ffprobe_duration(final_path, running_time), 1)
        return {
            **final_res,
            "duration": final_dur,
            "trailer_title": trailer_info.get("title", movie_name),
            "trailer_url": trailer_info.get("source_url", ""),
            "trailer_match_note": trailer_info.get("match_note", ""),
            "trolls_inserted": len(used_trolls),
            "bg_removal_mode": bg_removal_mode,
            "sequence_used": seq,
        }
    finally:
        for tp in temps_to_clean:
            if tp and os.path.exists(tp):
                try:
                    os.remove(tp)
                except Exception:
                    pass
