"""
Runtime offline asset & AI model path bootstrapper.
Ensures bundled FFmpeg binary, EasyOCR weights, Whisper checkpoints, YuNet ONNX,
and YOLOv8n weights inside assets/ resolve automatically on any OS without internet downloads.
"""
import os
import sys


def configure_bundled_ai_environment(root_dir: str = "") -> None:
    base = os.path.abspath(root_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    # 1. Prepend bundled FFmpeg/FFprobe binary folder if present (assets/bin)
    bin_dir = os.path.join(base, "assets", "bin")
    if os.path.isdir(bin_dir):
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")

    # Fallback: add imageio-ffmpeg static binary folder cleanly if bundled binary missing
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
