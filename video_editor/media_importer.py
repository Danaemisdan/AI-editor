"""
Unified Media Importer (Google Drive, YouTube URL / Search, & Direct Video URLs)
Downloads whole raw videos or trimmed clip segments into local workspace directories.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("video_editor.media_importer")


def _parse_yt_vtt_sidecar(vtt_path: str, lang_code: str = "") -> Dict[str, Any]:
    """Parses YouTube WebVTT (including <c> karaoke word timestamps) into deduplicated segments and words."""
    if not os.path.exists(vtt_path):
        return {}
    txt = open(vtt_path, encoding="utf-8", errors="ignore").read()
    blocks = re.split(r"\n\s*\n", txt)
    ts_re = re.compile(r"(\d+:)?(\d+):(\d+\.\d+)\s*-->\s*(\d+:)?(\d+):(\d+\.\d+)")

    def _to_sec(h_s: Optional[str], m_s: str, s_s: str) -> float:
        return (int(h_s[:-1]) if h_s else 0) * 3600.0 + int(m_s) * 60.0 + float(s_s)

    segments: List[Dict[str, Any]] = []
    words: List[Dict[str, Any]] = []
    noise_toks = {"[సంగీతం]", "[music]", "(music)", "[applause]", "[చప్పట్లు]"}

    for b in blocks:
        m = ts_re.search(b)
        if not m:
            continue
        s = _to_sec(m.group(1), m.group(2), m.group(3))
        e = _to_sec(m.group(4), m.group(5), m.group(6))
        if (e - s) < 0.25:
            continue
        lines = [ln for ln in b.splitlines()[1:] if ln.strip()]
        if not lines:
            continue
        raw_line = lines[-1]
        cur_t = s
        seg_words: List[Dict[str, Any]] = []
        for part in re.split(r"(<\d+:\d+:\d+\.\d+>)", raw_line):
            tm = re.match(r"<(\d+:\d+:\d+\.\d+)>", part)
            if tm:
                parts_t = tm.group(1).split(":")
                cur_t = int(parts_t[0]) * 3600.0 + int(parts_t[1]) * 60.0 + float(parts_t[2])
            else:
                clean = re.sub(r"<[^>]+>", "", part).strip()
                if not clean or clean.lower() in noise_toks:
                    continue
                toks = [t for t in clean.split() if t and t.lower() not in noise_toks]
                for ti, tok in enumerate(toks):
                    seg_words.append({"word": tok, "start": round(cur_t + ti * 0.14, 2), "end": round(min(e, cur_t + (ti + 1) * 0.28), 2), "probability": 0.95})

        if not seg_words:
            continue
        for idx, sw in enumerate(seg_words):
            nxt_s = seg_words[idx + 1]["start"] if idx + 1 < len(seg_words) else e
            sw["end"] = round(max(sw["start"] + 0.12, min(e, nxt_s)), 2)

        seg_text = " ".join(sw["word"] for sw in seg_words).strip()
        if not seg_text or (segments and segments[-1]["text"] == seg_text):
            continue
        segments.append({"start": round(s, 2), "end": round(e, 2), "text": seg_text})
        words.extend(seg_words)

    if not segments:
        return {}
    full_t = " ".join(sg["text"] for sg in segments)
    return {
        "language": lang_code or "te",
        "segments": segments,
        "words": words,
        "full_text": full_t,
        "full_transcript": full_t,
        "has_speech": bool(words),
    }


def is_google_drive_url(url: str) -> bool:
    u = (url or "").strip().lower()
    return ("drive.google.com" in u) or ("docs.google.com/file" in u)


def _ffprobe_duration(path: str, fallback: float = 0.0) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
            stderr=subprocess.DEVNULL,
        ).decode("utf-8").strip()
        return round(float(out), 2)
    except Exception:
        return fallback


def download_media_from_url(
    url_or_query: str,
    dest_dir: str,
    prefix: str = "imp",
    start_sec: Optional[float] = None,
    duration_sec: Optional[float] = None,
    max_height: int = 1080,
) -> Dict[str, Any]:
    """
    Downloads a full video or optional trimmed clip from:
    - Google Drive link (via gdown fuzzy=True)
    - YouTube URL or search query (via yt_dlp)
    - Direct MP4/video URL (via yt_dlp / requests)
    Normalizes cleanly into H.264/AAC MP4 inside `dest_dir`.
    """
    os.makedirs(dest_dir, exist_ok=True)
    target = (url_or_query or "").strip()
    if not target:
        raise ValueError("A Google Drive link, YouTube link, or search query is required.")

    ts = int(time.time())
    raw_tmp = os.path.join(dest_dir, f"temp_dl_{prefix}_{ts}")
    out_mp4 = os.path.join(dest_dir, f"{prefix}_{ts}.mp4")

    downloaded_path: Optional[str] = None
    title_label = target[:64]

    if is_google_drive_url(target):
        import gdown
        dl_target = f"{raw_tmp}.mp4"
        res_path = gdown.download(url=target, output=dl_target, quiet=True, fuzzy=True)
        if not res_path or not os.path.exists(res_path):
            raise RuntimeError("Google Drive download failed. Make sure the file link is set to 'Anyone with the link'.")
        downloaded_path = res_path
        title_label = os.path.basename(res_path)
    else:
        import yt_dlp
        is_url = target.startswith(("http://", "https://"))
        query = target if is_url else f"ytsearch1:{target}"
        node_p = shutil.which("node") or ""
        base_opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "format": f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/b[height<={max_height}][ext=mp4]/bv*[height<={max_height}]+ba/b",
            "merge_output_format": "mp4",
            "outtmpl": f"{raw_tmp}.%(ext)s",
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["te-orig", "te", "hi-orig", "hi", "en"],
            "subtitlesformat": "vtt",
            "remote_components": ["ejs:github"],
            "ignoreerrors": True,
        }
        if node_p:
            base_opts["js_runtimes"] = {"node": {"path": node_p}}
        if start_sec is not None and duration_sec is not None and duration_sec > 0:
            s_t = max(0.0, float(start_sec))
            e_t = s_t + max(1.0, float(duration_sec))
            base_opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(s_t, e_t)])

        info = None
        for attempt_cookies in (None, ("chrome",)):
            opts = dict(base_opts)
            if attempt_cookies is not None:
                opts["cookiesfrombrowser"] = attempt_cookies
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(query, download=True)
                    if isinstance(info, dict):
                        if info.get("entries"):
                            info = info["entries"][0]
                        title_label = str(info.get("title") or title_label)[:80]
                for fn in os.listdir(dest_dir):
                    if fn.startswith(f"temp_dl_{prefix}_{ts}.") and not fn.endswith(".vtt"):
                        downloaded_path = os.path.join(dest_dir, fn)
                        break
                if downloaded_path and os.path.exists(downloaded_path):
                    break
            except Exception as dl_exc:
                if attempt_cookies is None:
                    logger.info("Anonymous YT fetch hit gate/error (%s); retrying with Chrome session...", str(dl_exc)[:120])
                    continue
                raise

        vtt_files = sorted(
            os.path.join(dest_dir, fn)
            for fn in os.listdir(dest_dir)
            if fn.startswith(f"temp_dl_{prefix}_{ts}.") and fn.endswith(".vtt")
        )

    if not downloaded_path or not os.path.exists(downloaded_path):
        raise RuntimeError(f"Could not download video from: {target}")

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", title_label).strip("_").lower()[:32] or prefix
    out_name = f"{prefix}_{slug}_{ts}.mp4" if (prefix and prefix != "imported") else f"{slug}_{ts}.mp4"
    out_mp4 = os.path.join(dest_dir, out_name)

    src_dur = _ffprobe_duration(downloaded_path, 0.0)
    needs_trim = (is_google_drive_url(target) and start_sec is not None and float(start_sec) > 0) or (duration_sec is not None and float(duration_sec) > 0)
    copy_ok = False
    if downloaded_path.lower().endswith(".mp4") and not needs_trim and src_dur > 120.0:
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", downloaded_path, "-c", "copy", "-movflags", "+faststart", out_mp4],
                check=True,
            )
            copy_ok = os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 50_000
        except Exception:
            copy_ok = False

    if not copy_ok:
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        if is_google_drive_url(target) and start_sec is not None and float(start_sec) > 0:
            cmd.extend(["-ss", f"{float(start_sec):.2f}"])
        cmd.extend(["-i", downloaded_path])
        if duration_sec is not None and float(duration_sec) > 0:
            cmd.extend(["-t", f"{float(duration_sec):.2f}"])
        cmd.extend([
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            out_mp4,
        ])
        subprocess.run(cmd, check=True)
    if os.path.exists(downloaded_path) and downloaded_path != out_mp4:
        try:
            os.remove(downloaded_path)
        except Exception:
            pass

    # Save parsed VTT caption sidecar (te/hi/en) if downloaded alongside video
    if not is_google_drive_url(target):
        try:
            vtts = sorted(
                os.path.join(dest_dir, fn)
                for fn in os.listdir(dest_dir)
                if fn.startswith(f"temp_dl_{prefix}_{ts}.") and fn.endswith(".vtt")
            )
            if vtts:
                # Prefer original language track (.te-orig / .te / .hi / .en)
                picked_vtt = next((v for v in vtts if ".te" in v), None) or next((v for v in vtts if ".hi" in v), None) or vtts[0]
                inferred_lang = "te" if ".te" in picked_vtt else ("hi" if ".hi" in picked_vtt else "en")
                caps_data = _parse_yt_vtt_sidecar(picked_vtt, lang_code=inferred_lang)
                if caps_data:
                    caps_path = os.path.splitext(out_mp4)[0] + "_caps.json"
                    with open(caps_path, "w", encoding="utf-8") as cf:
                        json.dump(caps_data, cf, ensure_ascii=False)
            for vf in vtts:
                try:
                    os.remove(vf)
                except Exception:
                    pass
        except Exception:
            pass

    return {
        "filename": os.path.basename(out_mp4),
        "path": out_mp4,
        "title": title_label,
        "duration": _ffprobe_duration(out_mp4, 0.0),
    }
