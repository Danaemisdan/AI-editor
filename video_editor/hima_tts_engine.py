"""
Offline Human-Grade Telugu Neural TTS Engine (Hima ONNX int8 — 24 kHz).
Supports natural Telugu + English code-mixing across 6 built-in human voices:
Srinivas, Karthik, Pranay (Male) and Bhavana, Lakshmi, Sravani (Female).
"""

import logging
import os
import re
import sys
import threading
import urllib.request
from typing import Any, List, Optional

logger = logging.getLogger(__name__)

HIMA_VOICES = ("Srinivas", "Bhavana", "Karthik", "Lakshmi", "Pranay", "Sravani")
_HIMA_REPO_BASE = "https://huggingface.co/Prahaladha/hima-tts-nano-te-ONNX/resolve/main"
_HIMA_REQUIRED_FILES = (
    "config.yaml",
    "prefix.safetensors",
    "tokenizer.model",
    "hima_onnx/__init__.py",
    "text/indic_languages.py",
    "text/normalize.py",
    "voices/voices.json",
    "voices/voices.safetensors",
    "onnx/decoder_int8.onnx",
    "onnx/voices/frame_int8.onnx",
    "onnx/voices/step_int8.onnx",
)

_HIMA_LOCK = threading.Lock()
_HIMA_INSTANCE: Any = None


def resolve_hima_model_dir() -> str:
    """Finds bundled assets/models/hima_te_int8 or prepares writable directory."""
    candidates = [
        os.path.abspath(os.path.join("assets", "models", "hima_te_int8")),
    ]
    if hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, "assets", "models", "hima_te_int8"))
    for c in candidates:
        if all(os.path.isfile(os.path.join(c, rel)) for rel in _HIMA_REQUIRED_FILES):
            return c
    return candidates[0]


def ensure_hima_model_downloaded(dest_dir: Optional[str] = None) -> str:
    """Downloads compact int8 Hima ONNX assets (~98 MB) cleanly if missing (e.g. after OTA patch)."""
    target = os.path.abspath(dest_dir or resolve_hima_model_dir())
    for rel in _HIMA_REQUIRED_FILES:
        out_p = os.path.join(target, rel)
        if os.path.isfile(out_p) and os.path.getsize(out_p) > 0:
            continue
        os.makedirs(os.path.dirname(out_p), exist_ok=True)
        url = f"{_HIMA_REPO_BASE}/{rel}"
        req = urllib.request.Request(url, headers={"User-Agent": "CineCut-Studio"})
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = resp.read()
        tmp_p = out_p + ".tmp"
        with open(tmp_p, "wb") as fp:
            fp.write(data)
        os.replace(tmp_p, out_p)
    return target


def _get_hima_tts():
    global _HIMA_INSTANCE
    if _HIMA_INSTANCE is not None:
        return _HIMA_INSTANCE
    model_dir = ensure_hima_model_downloaded()
    if model_dir not in sys.path:
        sys.path.insert(0, model_dir)
    from hima_onnx import OnnxTTS

    threads = max(2, min(4, int(os.cpu_count() or 4)))
    _HIMA_INSTANCE = OnnxTTS(model_dir, precision="int8", threads=threads)
    logger.info("Hima Human Telugu TTS (ONNX int8, 24kHz) ready at %s", model_dir)
    return _HIMA_INSTANCE


def synthesize_hima_telugu(
    text: str,
    out_audio_path: str,
    voice_name: str = "Srinivas",
    rate: str = "+13%",
) -> bool:
    """
    Synthesizes realistic human-sounding 24 kHz speech supporting mixed Telugu + English words.
    Defaults to `+13%` brisk conversational recap speed with tight inter-clause pauses.
    """
    from video_editor.runtime_paths import run_ffmpeg

    clean_txt = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean_txt:
        return False
    # Clean stray ZWNJ so Hima tokenizer maps Telugu syllables smoothly
    clean_txt = re.sub(r"\u0c4d[\u200c\u200d]", "\u0c4d ", clean_txt)
    clean_txt = re.sub(r"[\u200c\u200d]", "", clean_txt)
    eff_voice = voice_name if voice_name in HIMA_VOICES else "Srinivas"

    with _HIMA_LOCK:
        tts = _get_hima_tts()
        audio = tts.say(clean_txt, voice=eff_voice, seed=11, pause=0.05)
        raw_wav = out_audio_path + ".hima24k.wav"
        os.makedirs(os.path.dirname(os.path.abspath(out_audio_path)), exist_ok=True)
        tts.save(audio, raw_wav)

    m_r = re.match(r"([+-]?\d+)%", str(rate or "+11%"))
    pct = int(m_r.group(1)) if m_r else 11
    # Natural fluent YouTube storytelling tempo (default 1.11x) without vocal rushing
    tempo = max(0.95, min(1.18, 1.0 + (pct / 100.0)))
    # Smooth transparent studio chain (NO aggressive noise gate chopping soft Telugu consonant tails)
    af_parts = [
        "highpass=f=75",
        "lowpass=f=10500",
        "afftdn=nf=-28:tn=1",
        "equalizer=f=3200:width_type=h:width=1500:g=-1.2",
        "acompressor=threshold=-17dB:ratio=1.8:attack=10:release=140:makeup=1.2",
        "loudnorm=I=-16:TP=-1.5:LRA=8",
    ]
    if abs(tempo - 1.0) >= 0.05:
        af_parts.insert(3, f"atempo={tempo:.2f}")
    af_str = ",".join(af_parts)

    cmd = ["ffmpeg", "-y", "-i", raw_wav, "-af", af_str, "-ar", "44100", "-ac", "2"]
    if out_audio_path.lower().endswith(".mp3"):
        cmd.extend(["-c:a", "libmp3lame", "-b:a", "160k"])
    cmd.append(out_audio_path)
    run_ffmpeg(cmd, capture_output=True, check=False)
    try:
        os.remove(raw_wav)
    except OSError:
        pass
    return os.path.isfile(out_audio_path) and os.path.getsize(out_audio_path) > 512
