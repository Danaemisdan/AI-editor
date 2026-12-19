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
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple


def _find_node_bin() -> str:
    import glob as _glob
    cand = shutil.which("node") or ""
    if cand and os.path.isfile(cand):
        return cand
    for static_p in ("/opt/homebrew/bin/node", "/usr/local/bin/node", r"C:\Program Files\nodejs\node.exe"):
        if os.path.isfile(static_p):
            return static_p
    for nvm_p in sorted(_glob.glob(os.path.expanduser("~/.nvm/versions/node/*/bin/node")), reverse=True):
        if os.path.isfile(nvm_p):
            return nvm_p
    return ""


def get_ytdlp_cookie_attempts() -> List[Optional[Tuple[str, ...]]]:
    """
    Returns safe browser cookie fallbacks only when cookie-free YouTube clients fail:
    - Always puts None (cookie-free) first so normal public links never touch browser DBs.
    - Prefers Firefox (never locks SQLite or prompts macOS Keychain).
    - Skips Chrome/Safari on macOS (avoids GUI Keychain password prompt hang at 8%),
      and tries Chrome/Edge last on Windows only if Firefox is absent.
    """
    attempts: List[Optional[Tuple[str, ...]]] = [None]
    ff_paths = [
        os.path.expanduser("~/Library/Application Support/Firefox/Profiles"),
        os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Profiles"),
        os.path.expanduser("~/.mozilla/firefox"),
    ]
    if any(p and os.path.isdir(p) for p in ff_paths):
        attempts.append(("firefox",))
    if sys.platform.startswith("win"):
        chrome_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data")
        edge_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data")
        if os.path.isdir(chrome_dir):
            attempts.append(("chrome",))
        if os.path.isdir(edge_dir):
            attempts.append(("edge",))
    elif sys.platform == "darwin" and os.environ.get("CINECUT_ALLOW_BROWSER_KEYCHAIN") == "1":
        attempts.append(("chrome",))
    return attempts


def _get_ytdlp_strategies() -> List[Tuple[Optional[Tuple[str, ...]], List[str]]]:
    """Dual cookie-free mobile/VR clients first (fast, zero Keychain/DB locks), then safe cookie fallbacks."""
    strats: List[Tuple[Optional[Tuple[str, ...]], List[str]]] = [
        (None, ["android_vr", "android_sdkless", "tv_simply"]),
        (None, ["ios", "mweb", "android_vr"]),
    ]
    for ck in get_ytdlp_cookie_attempts():
        if ck is not None:
            strats.append((ck, ["web", "android_vr"]))
    return strats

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
    return ("drive.google.com" in u) or ("docs.google.com/file" in u) or ("drive.usercontent.google.com" in u)


def extract_google_drive_file_id(url: str) -> Optional[str]:
    u = (url or "").strip()
    patterns = (
        r"/file/d/([a-zA-Z0-9_-]{10,})",
        r"/d/([a-zA-Z0-9_-]{10,})",
        r"[?&]id=([a-zA-Z0-9_-]{10,})",
    )
    for pat in patterns:
        m = re.search(pat, u)
        if m:
            return m.group(1)
    return None


def _is_private_drive_html(html_text: str, final_url: str = "") -> bool:
    low_url = (final_url or "").lower()
    if "accounts.google.com" in low_url or "ServiceLogin" in final_url:
        return True
    low = (html_text or "").lower()
    markers = (
        "you need access",
        "request access",
        "sign in to continue to google drive",
        "access denied",
        "accounts.google.com/servicelogin",
        "don't have access",
    )
    return any(mk in low for mk in markers)


def inspect_media_url(url_or_query: str) -> Dict[str, Any]:
    """
    Inspects a media URL before downloading:
    - Public Google Drive links return `is_public=True` + `direct_browser_url`.
    - Private / login-gated Google Drive links raise PermissionError immediately.
    - Private or inaccessible video links raise PermissionError.
    """
    import requests

    target = (url_or_query or "").strip()
    if not target:
        raise ValueError("Please provide a video link.")

    if is_google_drive_url(target):
        if "/folders/" in target.lower():
            raise PermissionError("Google Drive folder links are not supported. Paste a single public Google Drive file link or drag & drop the video files.")
        file_id = extract_google_drive_file_id(target)
        if not file_id:
            raise ValueError("Could not read Google Drive file ID. Copy the file's Share link (/file/d/...).")

        direct_url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
        view_url = f"https://drive.google.com/file/d/{file_id}/view?usp=sharing"
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}

        try:
            resp = requests.get(direct_url, headers=headers, stream=True, allow_redirects=True, timeout=15)
            ctype = (resp.headers.get("content-type") or "").lower()
            sample = ""
            if "text/html" in ctype or resp.status_code in (401, 403):
                for chunk in resp.iter_content(chunk_size=8192):
                    sample = chunk.decode("utf-8", errors="ignore")
                    break
            resp.close()

            if resp.status_code in (401, 403) or _is_private_drive_html(sample, str(resp.url)):
                raise PermissionError(
                    "Rejected: This Google Drive file is private or requires sign-in. Change Drive sharing to 'Anyone with the link' and try again."
                )
            if resp.status_code == 404:
                raise ValueError("Google Drive file not found (404). Check that the link is valid.")
        except PermissionError:
            raise
        except ValueError:
            raise
        except Exception:
            # Fallback check against view page
            try:
                vresp = requests.get(view_url, headers=headers, allow_redirects=True, timeout=12)
                if vresp.status_code in (401, 403) or _is_private_drive_html(vresp.text[:16000], str(vresp.url)):
                    raise PermissionError(
                        "Rejected: This Google Drive file is private or requires sign-in. Change Drive sharing to 'Anyone with the link' and try again."
                    )
            except PermissionError:
                raise
            except Exception:
                pass

        return {
            "is_drive": True,
            "is_public": True,
            "file_id": file_id,
            "direct_browser_url": direct_url,
            "provider": "google_drive",
        }

    is_url = target.startswith(("http://", "https://"))
    return {
        "is_drive": False,
        "is_public": True,
        "direct_browser_url": target if is_url else "",
        "provider": "youtube" if ("youtube.com" in target.lower() or "youtu.be" in target.lower()) else ("direct_url" if is_url else "search"),
    }


def _ffprobe_duration(path: str, fallback: float = 0.0) -> float:
    from video_editor.runtime_paths import probe_duration
    return probe_duration(path, fallback=fallback)


def download_media_from_url(
    url_or_query: str,
    dest_dir: str,
    prefix: str = "imp",
    start_sec: Optional[float] = None,
    duration_sec: Optional[float] = None,
    max_height: int = 720,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    fetch_subtitles: bool = False,
) -> Dict[str, Any]:
    """
    Downloads a full video or optional trimmed clip from Google Drive, YouTube, or Direct URLs.
    Streams live download progress (`progress_cb`), honors abort (`cancel_check`), avoids HTTP 429
    subtitle bursts, and cleans partial `.part` files cleanly on failure/cancellation.
    """
    os.makedirs(dest_dir, exist_ok=True)
    from video_editor.runtime_paths import run_ffmpeg
    target = (url_or_query or "").strip()
    if not target:
        raise ValueError("A Google Drive link, YouTube link, or search query is required.")

    ts = int(time.time())
    raw_tmp = os.path.join(dest_dir, f"temp_dl_{prefix}_{ts}")
    out_mp4 = os.path.join(dest_dir, f"{prefix}_{ts}.mp4")

    def _emit(pct: int, msg: str) -> None:
        if cancel_check and cancel_check():
            raise RuntimeError("Render cancelled by user.")
        if progress_cb:
            try:
                progress_cb(int(pct), msg)
            except Exception:
                pass

    def _cleanup_partial() -> None:
        try:
            for fn in os.listdir(dest_dir):
                if fn.startswith(f"temp_dl_{prefix}_{ts}"):
                    try:
                        os.remove(os.path.join(dest_dir, fn))
                    except Exception:
                        pass
        except Exception:
            pass

    downloaded_path: Optional[str] = None
    title_label = target[:64]

    try:
        if cancel_check and cancel_check():
            raise RuntimeError("Render cancelled by user.")

        if is_google_drive_url(target):
            import requests

            _emit(6, "Probing public Google Drive link...")
            probe = inspect_media_url(target)
            direct_url = probe["direct_browser_url"]
            dl_target = f"{raw_tmp}.mp4"
            headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}

            stream_ok = False
            try:
                with requests.get(direct_url, headers=headers, stream=True, allow_redirects=True, timeout=60) as r:
                    ctype = (r.headers.get("content-type") or "").lower()
                    if r.status_code in (401, 403):
                        raise PermissionError("Rejected: Private Google Drive links are blocked. Set sharing to 'Anyone with the link'.")
                    if r.status_code == 200 and "text/html" not in ctype:
                        total_bytes = int(r.headers.get("content-length") or 0)
                        dl_bytes = 0
                        last_report_ts = 0.0
                        with open(dl_target, "wb") as out_fp:
                            for chunk in r.iter_content(chunk_size=1024 * 256):
                                if cancel_check and cancel_check():
                                    raise RuntimeError("Render cancelled by user.")
                                if chunk:
                                    out_fp.write(chunk)
                                    dl_bytes += len(chunk)
                                    now = time.time()
                                    if now - last_report_ts >= 0.4:
                                        last_report_ts = now
                                        mb = dl_bytes / (1024 * 1024)
                                        if total_bytes > 0:
                                            pct = min(22, 6 + int((dl_bytes / total_bytes) * 16))
                                            tot_mb = total_bytes / (1024 * 1024)
                                            _emit(pct, f"Downloading Drive file {mb:.1f}/{tot_mb:.1f} MB...")
                                        else:
                                            _emit(12, f"Downloading Drive file ({mb:.1f} MB)...")
                        stream_ok = os.path.exists(dl_target) and os.path.getsize(dl_target) > 32_768
                    elif "text/html" in ctype:
                        html_head = r.text[:16000] if hasattr(r, "text") else ""
                        if _is_private_drive_html(html_head, str(r.url)):
                            raise PermissionError("Rejected: Private Google Drive links are blocked. Set sharing to 'Anyone with the link'.")
            except PermissionError:
                _cleanup_partial()
                raise
            except RuntimeError:
                _cleanup_partial()
                raise
            except Exception:
                stream_ok = False

            if not stream_ok:
                import gdown
                import threading as _th
                _emit(10, "Downloading Google Drive media via fallback stream...")
                g_err: List[Optional[Exception]] = [None]
                g_res: List[Optional[str]] = [None]
                g_done = _th.Event()

                def _run_gdown() -> None:
                    try:
                        g_res[0] = gdown.download(url=target, output=dl_target, quiet=True, fuzzy=True)
                    except Exception as exc_g:
                        g_err[0] = exc_g
                    finally:
                        g_done.set()

                _th.Thread(target=_run_gdown, daemon=True).start()
                while not g_done.wait(timeout=0.6):
                    if cancel_check and cancel_check():
                        raise RuntimeError("Render cancelled by user.")
                    if os.path.exists(dl_target):
                        mb_g = os.path.getsize(dl_target) / (1024 * 1024)
                        _emit(min(22, 10 + int(min(12, mb_g / 25.0))), f"Downloading Drive video ({mb_g:.1f} MB)...")
                if g_err[0] is not None:
                    raise g_err[0]
                res_path = g_res[0]
                if not res_path or not os.path.exists(res_path):
                    raise PermissionError(
                        "Google Drive download failed or link is private. Set sharing to 'Anyone with the link' or click 'Download in Browser'."
                    )
                downloaded_path = res_path
            else:
                downloaded_path = dl_target

            with open(downloaded_path, "rb") as chk_fp:
                head_bytes = chk_fp.read(512).lstrip()
            if head_bytes.startswith((b"<!doctype html", b"<html", b"<HTML")):
                txt = open(downloaded_path, "r", encoding="utf-8", errors="ignore").read(8000)
                _cleanup_partial()
                if _is_private_drive_html(txt):
                    raise PermissionError("Rejected: This Google Drive file is private. Set sharing to 'Anyone with the link'.")
                raise RuntimeError("Public Google Drive download returned a confirmation page; click 'Download in Browser' to save the file locally and drag it into Studio.")
            title_label = os.path.basename(downloaded_path)
        else:
            import yt_dlp
            is_url = target.startswith(("http://", "https://"))
            query = target if is_url else f"ytsearch1:{target}"
            node_p = _find_node_bin()

            last_hook_ts = [0.0]

            def _yt_hook(d: Dict[str, Any]) -> None:
                if cancel_check and cancel_check():
                    raise yt_dlp.utils.DownloadCancelled("Render cancelled by user.")
                st = d.get("status")
                if st == "downloading":
                    now = time.time()
                    if now - last_hook_ts[0] < 0.45:
                        return
                    last_hook_ts[0] = now
                    dl_b = float(d.get("downloaded_bytes") or 0.0)
                    tot_b = float(d.get("total_bytes") or d.get("total_bytes_estimate") or 0.0)
                    spd = float(d.get("speed") or 0.0) / (1024 * 1024)
                    mb = dl_b / (1024 * 1024)
                    if tot_b > 0:
                        frac = min(1.0, dl_b / tot_b)
                        pct = min(23, 9 + int(frac * 14))
                        tot_mb = tot_b / (1024 * 1024)
                        spd_str = f" · {spd:.1f} MB/s" if spd > 0.05 else ""
                        _emit(pct, f"Downloading video {int(frac * 100)}% ({mb:.1f}/{tot_mb:.1f} MB{spd_str})...")
                    else:
                        _emit(12, f"Downloading video ({mb:.1f} MB)...")
                elif st == "finished":
                    _emit(23, "Download complete, finalizing stream...")

            _emit(9, f"Resolving media stream (max {max_height}p)...")
            from video_editor.runtime_paths import ffmpeg_exe
            ff_bin = ffmpeg_exe()
            ff_loc = os.path.dirname(ff_bin) if (ff_bin and os.path.isfile(ff_bin)) else ff_bin
            base_opts: Dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "socket_timeout": 20,
                "format": f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/b[height<={max_height}][ext=mp4]/bv*[height<={max_height}]+ba/b",
                "merge_output_format": "mp4",
                "outtmpl": f"{raw_tmp}.%(ext)s",
                "ffmpeg_location": ff_loc,
                "writesubtitles": bool(fetch_subtitles),
                "writeautomaticsub": False,
                "subtitleslangs": ["en", "te"] if fetch_subtitles else [],
                "subtitlesformat": "vtt",
                "extractor_args": {"youtube": {"player_client": ["android_vr", "android_sdkless", "tv_simply"]}},
                "ignoreerrors": False,
                "retries": 3,
                "fragment_retries": 3,
                "progress_hooks": [_yt_hook],
            }
            if node_p:
                base_opts["js_runtimes"] = {"node": {"path": node_p}}
            if start_sec is not None and duration_sec is not None and duration_sec > 0:
                s_t = max(0.0, float(start_sec))
                e_t = s_t + max(1.0, float(duration_sec))
                base_opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(s_t, e_t)])

            info = None
            last_err = None
            cookie_lock_hit = False
            for attempt_cookies, yt_clients in _get_ytdlp_strategies():
                if cancel_check and cancel_check():
                    raise RuntimeError("Render cancelled by user.")
                opts = dict(base_opts)
                opts["extractor_args"] = {"youtube": {"player_client": yt_clients}}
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
                        if fn.startswith(f"temp_dl_{prefix}_{ts}.") and not fn.endswith((".vtt", ".part", ".ytdl")):
                            downloaded_path = os.path.join(dest_dir, fn)
                            break
                    if downloaded_path and os.path.exists(downloaded_path):
                        break
                except Exception as dl_exc:
                    msg_low = str(dl_exc).lower()
                    if "cancelled" in msg_low:
                        raise RuntimeError("Render cancelled by user.")
                    if "could not copy" in msg_low and "cookie database" in msg_low:
                        cookie_lock_hit = True
                        logger.info("Skipping locked browser cookie DB (%s) and trying next...", attempt_cookies)
                        continue
                    last_err = dl_exc
                    if any(k in msg_low for k in ("private video", "this video is private", "members-only")):
                        if attempt_cookies is None:
                            raise PermissionError("Rejected: This video is private or requires channel access.")
                    logger.info("yt_dlp attempt (cookies=%s, clients=%s) note: %s; trying next...", attempt_cookies, yt_clients, str(dl_exc)[:120])
                    continue

            if (not downloaded_path or not os.path.exists(downloaded_path)) and is_url and target.lower().split("?")[0].endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v")):
                try:
                    import requests
                    dl_direct = f"{raw_tmp}.mp4"
                    with requests.get(target, stream=True, allow_redirects=True, timeout=45) as dr:
                        if dr.status_code in (401, 403):
                            raise PermissionError("Rejected: Direct video link returned access denied (401/403).")
                        dr.raise_for_status()
                        total_bytes = int(dr.headers.get("content-length") or 0)
                        dl_bytes = 0
                        last_report_ts = 0.0
                        with open(dl_direct, "wb") as fp:
                            for chunk in dr.iter_content(chunk_size=1024 * 256):
                                if cancel_check and cancel_check():
                                    raise RuntimeError("Render cancelled by user.")
                                if chunk:
                                    fp.write(chunk)
                                    dl_bytes += len(chunk)
                                    now = time.time()
                                    if now - last_report_ts >= 0.4:
                                        last_report_ts = now
                                        mb = dl_bytes / (1024 * 1024)
                                        pct = min(22, 6 + int((dl_bytes / total_bytes) * 16)) if total_bytes > 0 else 12
                                        _emit(pct, f"Downloading direct video ({mb:.1f} MB)...")
                    if os.path.exists(dl_direct) and os.path.getsize(dl_direct) > 32_768:
                        downloaded_path = dl_direct
                except PermissionError:
                    raise
                except RuntimeError:
                    raise
                except Exception:
                    pass
            if (not downloaded_path or not os.path.exists(downloaded_path)) and (last_err is not None or cookie_lock_hit):
                if cookie_lock_hit:
                    raise RuntimeError(
                        "YouTube requested browser verification and your open Chrome/Edge locked its cookies file. "
                        "Close Chrome/Edge once and retry, or upload the MP4/MKV file directly."
                    )
                raise RuntimeError(f"Could not import video link: {last_err}")

        if not downloaded_path or not os.path.exists(downloaded_path):
            raise RuntimeError(f"Could not download video from: {target}")

        if cancel_check and cancel_check():
            raise RuntimeError("Render cancelled by user.")

        slug = re.sub(r"[^a-zA-Z0-9]+", "_", title_label).strip("_").lower()[:32] or prefix
        out_name = f"{prefix}_{slug}_{ts}.mp4" if (prefix and prefix != "imported") else f"{slug}_{ts}.mp4"
        out_mp4 = os.path.join(dest_dir, out_name)

        _emit(24, "Preparing video stream for studio...")
        src_dur = _ffprobe_duration(downloaded_path, 0.0)
        needs_trim = (is_google_drive_url(target) and start_sec is not None and float(start_sec) > 0) or (duration_sec is not None and float(duration_sec) > 0)
        copy_ok = False
        if downloaded_path.lower().endswith(".mp4") and not needs_trim:
            try:
                run_ffmpeg(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", downloaded_path, "-c", "copy", "-movflags", "+faststart", out_mp4],
                    capture_output=True, check=True,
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
                "-threads", "0", "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
                out_mp4,
            ])
            run_ffmpeg(cmd, capture_output=True, check=True)
        if os.path.exists(downloaded_path) and downloaded_path != out_mp4:
            try:
                os.remove(downloaded_path)
            except Exception:
                pass
    except Exception:
        _cleanup_partial()
        raise
    finally:
        # Remove any stray .part / .ytdl leftovers even on success
        try:
            for fn in os.listdir(dest_dir):
                if fn.startswith(f"temp_dl_{prefix}_{ts}") and fn.endswith((".part", ".ytdl")):
                    os.remove(os.path.join(dest_dir, fn))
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
