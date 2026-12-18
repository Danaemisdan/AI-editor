"""
Runtime offline asset & AI model path bootstrapper.
Ensures bundled FFmpeg binary, EasyOCR weights, Whisper checkpoints, YuNet ONNX,
and YOLOv8n weights inside assets/ resolve automatically on any OS without internet downloads,
and provides ffprobe-free media probing via ffmpeg + OpenCV fallback on clean Windows/macOS machines.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, List


_NO_CONSOLE_GUARD_INSTALLED = False


def install_windows_no_console_guard() -> None:
    """Guarantees zero flashing cmd/console windows on Windows for ALL child processes (including 3rd-party libs)."""
    global _NO_CONSOLE_GUARD_INSTALLED
    if _NO_CONSOLE_GUARD_INSTALLED or not sys.platform.startswith("win"):
        return
    _NO_CONSOLE_GUARD_INSTALLED = True
    try:
        orig_init = subprocess.Popen.__init__
        if getattr(orig_init, "_cinecut_no_console", False):
            return

        def _silent_popen_init(self, *args, **kwargs):
            flags = int(kwargs.get("creationflags") or 0)
            # Only inject CREATE_NO_WINDOW if caller didn't explicitly ask for CREATE_NEW_CONSOLE/DETACHED_PROCESS
            if not (flags & (0x00000010 | 0x00000008)):
                kwargs["creationflags"] = flags | 0x08000000
            if kwargs.get("startupinfo") is None:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0
                kwargs["startupinfo"] = si
            return orig_init(self, *args, **kwargs)

        _silent_popen_init._cinecut_no_console = True
        subprocess.Popen.__init__ = _silent_popen_init
    except Exception:
        pass


install_windows_no_console_guard()


def _ensure_bin_dir(root_dir: str = "") -> str:
    base = os.path.abspath(root_dir or os.getcwd())
    cand = os.path.join(base, "assets", "bin")
    try:
        os.makedirs(cand, exist_ok=True)
        probe_f = os.path.join(cand, ".wprobe")
        with open(probe_f, "w", encoding="utf-8") as fp:
            fp.write("1")
        os.remove(probe_f)
        return cand
    except OSError:
        fallback = os.path.join(base, "temp", "bin")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def _provision_ffmpeg_alias(bin_dir: str) -> str:
    """Copies/links imageio-ffmpeg static executable as `ffmpeg(.exe)` inside writable bin_dir."""
    exe_name = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    target = os.path.join(bin_dir, exe_name)
    if os.path.isfile(target) and os.path.getsize(target) > 100000:
        return target
    existing = shutil.which("ffmpeg")
    if existing and os.path.isfile(existing):
        return existing
    try:
        import imageio_ffmpeg
        src = imageio_ffmpeg.get_ffmpeg_exe()
        if src and os.path.isfile(src):
            shutil.copy2(src, target)
            if not sys.platform.startswith("win"):
                os.chmod(target, 0o755)
            return target
    except Exception:
        pass
    return ""


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    bin_dir = _ensure_bin_dir(os.environ.get("CINECUT_DATA_DIR") or os.getcwd())
    cand = _provision_ffmpeg_alias(bin_dir)
    if cand and bin_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    return cand or "ffmpeg"


def ffprobe_exe() -> str:
    return shutil.which("ffprobe") or ""


def run_ffmpeg(cmd: List[str], **kwargs) -> subprocess.CompletedProcess:
    """
    Runs FFmpeg reliably across Windows/macOS/Linux without console/Ctrl signal 15 crashes:
    always passes `-nostdin`, `stdin=DEVNULL`, Windows `CREATE_NO_WINDOW`, and UTF-8 decoding.
    """
    args = list(cmd)
    if args and os.path.basename(args[0]).lower() in ("ffmpeg", "ffmpeg.exe"):
        args[0] = ffmpeg_exe()
    if "-nostdin" not in args:
        args.insert(1, "-nostdin")
    if "stdin" not in kwargs:
        kwargs["stdin"] = subprocess.DEVNULL
    if sys.platform.startswith("win") and "creationflags" not in kwargs:
        kwargs["creationflags"] = 0x08000000
    if kwargs.get("text"):
        kwargs.setdefault("encoding", "utf-8")
        kwargs.setdefault("errors", "replace")
    return subprocess.run(args, **kwargs)


_AD_BUMPER_TOKENS = (
    "central board", "film certification", "cbfc", "censor", "adults only",
    "theatrical release", "certificate", "valid for", "1xbet", "melbet",
    "fairplay", "parimatch", "mostbet", "stake.com", "linebet", "megapari",
    "4rabet", "t.me/", "telegram", "movierulz", "ibomma", "tamilrockers",
    "bappam", "hdhub4u", "vegamovies", "filmyzilla", "paid promotion",
    "sponsored by", "promo code", "welcome bonus", "register now", "bet now",
    "http://", "https://", "www.", ".com/", ".cc/", ".vip",
)


def is_ad_or_bumper_text(txt: str) -> bool:
    """Detects censor certificates, betting/gambling promos, piracy watermarks, and sponsor slates."""
    low = (txt or "").strip().lower()
    if not low:
        return False
    return any(tok in low for tok in _AD_BUMPER_TOKENS)


def is_ad_or_bumper_frame(frame: Any) -> bool:
    """
    Fast visual filter rejecting black slates, bright white paper censor certificates,
    and flat solid promo cards before running heavy AI models or picking scenes.
    """
    if frame is None:
        return True
    try:
        import cv2
        import numpy as np
        h, w = frame.shape[:2]
        if h <= 0 or w <= 0:
            return True
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA) if w > 160 else frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mean_l = float(gray.mean())
        std_l = float(gray.std())
        if mean_l < 20.0 or std_l < 8.5:
            return True
        # White/cream paper documents / CBFC censor certificates (accounts for TV-range YUV 16-235 white ~190-235)
        white_frac = float(np.mean(gray > 185))
        if white_frac > 0.38 and mean_l > 160.0:
            return True
        # Flat solid graphic slates (extremely high peak histogram concentration on 1 color bin)
        hist = cv2.calcHist([gray], [0], None, [16], [0, 256]).ravel()
        if float(hist.max()) / max(1.0, float(hist.sum())) > 0.90 and std_l < 14.0:
            return True
        return False
    except Exception:
        return False


def _parse_ffmpeg_stderr(stderr_txt: str) -> Dict[str, Any]:
    dur = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr_txt or "")
    if m_dur:
        dur = int(m_dur.group(1)) * 3600.0 + int(m_dur.group(2)) * 60.0 + float(m_dur.group(3))

    w, h = 0, 0
    v_codec = ""
    has_audio = False
    a_codec = ""
    streams: List[Dict[str, Any]] = []

    for line in (stderr_txt or "").splitlines():
        m_st = re.search(r"Stream\s+#0:(\d+)(?:\(([^)]+)\))?(?:\[[^\]]+\])?:\s*(Video|Audio|Subtitle):\s*(.+)", line)
        if not m_st:
            continue
        idx = int(m_st.group(1))
        lang = (m_st.group(2) or "").strip()
        kind = m_st.group(3).lower()
        rest = m_st.group(4).strip()
        codec_tok = re.split(r"[\s,(]+", rest)[0].lower() if rest else ""
        if kind == "video":
            v_codec = v_codec or codec_tok
            m_dim = re.search(r"(\d{2,5})x(\d{2,5})", rest)
            sw = int(m_dim.group(1)) if m_dim else 0
            sh = int(m_dim.group(2)) if m_dim else 0
            if sw > 0 and sh > 0 and w == 0:
                w, h = sw, sh
            streams.append({"index": idx, "codec_type": "video", "codec_name": codec_tok, "width": sw, "height": sh})
        elif kind == "audio":
            has_audio = True
            a_codec = a_codec or codec_tok
            streams.append({"index": idx, "codec_type": "audio", "codec_name": codec_tok, "tags": {"language": lang} if lang else {}})
        elif kind == "subtitle":
            streams.append({"index": idx, "codec_type": "subtitle", "codec_name": codec_tok, "tags": {"language": lang} if lang else {}})

    return {
        "duration": round(dur, 2),
        "width": w,
        "height": h,
        "has_audio": has_audio,
        "audio_codec": a_codec,
        "video_codec": v_codec,
        "streams": streams,
        "format": {"duration": str(round(dur, 3))} if dur > 0 else {},
    }


def probe_media(path: str, timeout_sec: float = 15.0) -> Dict[str, Any]:
    """Probes video/audio/MKV metadata cleanly via ffprobe -> ffmpeg -i -> OpenCV fallback."""
    out: Dict[str, Any] = {
        "duration": 0.0,
        "width": 1080,
        "height": 1920,
        "has_audio": False,
        "audio_codec": "",
        "video_codec": "",
        "streams": [],
        "format": {},
    }
    if not path or not os.path.exists(path):
        return out

    kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
    fp = ffprobe_exe()
    if fp:
        try:
            res = subprocess.run(
                [fp, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", path],
                capture_output=True, text=True, timeout=timeout_sec, **kw,
            )
            if res.returncode == 0 and (res.stdout or "").strip():
                data = json.loads(res.stdout)
                fmt = data.get("format") or {}
                streams = data.get("streams") or []
                dur = float(fmt.get("duration") or 0.0)
                w, h = 0, 0
                has_audio, a_codec, v_codec = False, "", ""
                for s in streams:
                    ctype = str(s.get("codec_type") or "").lower()
                    if ctype == "video" and w == 0:
                        w = int(s.get("width") or 0)
                        h = int(s.get("height") or 0)
                        v_codec = str(s.get("codec_name") or "")
                        if dur <= 0.0:
                            dur = float(s.get("duration") or 0.0)
                    elif ctype == "audio":
                        has_audio = True
                        a_codec = a_codec or str(s.get("codec_name") or "")
                out.update({
                    "duration": round(dur, 2),
                    "width": w or 1080,
                    "height": h or 1920,
                    "has_audio": has_audio,
                    "audio_codec": a_codec,
                    "video_codec": v_codec,
                    "streams": streams,
                    "format": fmt,
                })
                if dur > 0.0:
                    return out
        except Exception:
            pass

    ff = ffmpeg_exe()
    try:
        res = subprocess.run(
            [ff, "-hide_banner", "-i", path],
            capture_output=True, text=True, timeout=timeout_sec, **kw,
        )
        parsed = _parse_ffmpeg_stderr(res.stderr or "")
        if parsed["duration"] > 0.0 or parsed["streams"]:
            out["duration"] = parsed["duration"] or out["duration"]
            if parsed["width"] > 0:
                out["width"] = parsed["width"]
            if parsed["height"] > 0:
                out["height"] = parsed["height"]
            out["has_audio"] = parsed["has_audio"]
            out["audio_codec"] = parsed["audio_codec"]
            out["video_codec"] = parsed["video_codec"]
            out["streams"] = parsed["streams"]
            out["format"] = parsed["format"]
            if out["duration"] > 0.0:
                return out
    except Exception:
        pass

    try:
        import cv2
        cap = cv2.VideoCapture(path)
        if cap.isOpened():
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
            cw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            ch = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            cap.release()
            if fps > 0 and frames > 0:
                out["duration"] = round(frames / fps, 2)
                out["format"] = {"duration": str(out["duration"])}
            if cw > 0 and ch > 0:
                out["width"] = cw
                out["height"] = ch
    except Exception:
        pass
    return out


def probe_duration(path: str, fallback: float = 0.0) -> float:
    dur = float(probe_media(path).get("duration") or 0.0)
    return round(dur, 2) if dur > 0.0 else fallback


def configure_bundled_ai_environment(root_dir: str = "") -> None:
    base = os.path.abspath(root_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # 1. Prepend bundled/writable FFmpeg binary folder AND ensure real `ffmpeg(.exe)` alias exists
    bin_dir = _ensure_bin_dir(base)
    _provision_ffmpeg_alias(bin_dir)
    if bin_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")

    static_bin = os.path.join(base, "assets", "bin")
    if os.path.isdir(static_bin) and static_bin not in os.environ.get("PATH", ""):
        os.environ["PATH"] = static_bin + os.pathsep + os.environ.get("PATH", "")

    # Fallback: add imageio-ffmpeg folder cleanly if bundled binary missing
    try:
        import imageio_ffmpeg
        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if ff_exe and os.path.exists(ff_exe):
            ff_dir = os.path.dirname(ff_exe)
            if ff_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = ff_dir + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass

    # 2. Point EasyOCR to bundled offline weights if packaged under assets/models/easyocr
    easyocr_dir = os.path.join(base, "assets", "models", "easyocr")
    if os.path.isdir(easyocr_dir):
        os.environ.setdefault("EASYOCR_MODULE_PATH", easyocr_dir)

    # 3. Point HuggingFace / Faster-Whisper cache to bundled offline snapshot store if present
    whisper_hf = os.path.join(base, "assets", "models", "hf_cache")
    if os.path.isdir(whisper_hf):
        os.environ.setdefault("HF_HOME", whisper_hf)
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
