"""
Audio Transcriber with Word-Level Timestamps
Optimized for low-end machines: uses int8 quantization and pre-extracts 16kHz mono WAV
to keep RAM consumption under 150MB.
"""

import os
import subprocess
import logging
from typing import List, Dict, Any
from faster_whisper import WhisperModel

from .low_spec_optimizer import HardwareOptimizer

logger = logging.getLogger(__name__)

class AudioTranscriber:
    def __init__(self, model_size: str = None, device: str = "cpu", compute_type: str = "int8"):
        hw = HardwareOptimizer.get_hardware_profile()
        self.model_size = model_size or hw["whisper_model"]
        self.compute_type = compute_type or hw["compute_type"]
        self.cpu_threads = hw["max_threads"]

        logger.info(f"Loading faster-whisper '{self.model_size}' (quantized: {self.compute_type}, threads: {self.cpu_threads})...")
        self.model = WhisperModel(
            self.model_size,
            device=device,
            compute_type=self.compute_type,
            cpu_threads=self.cpu_threads
        )

    def extract_clean_wav(self, video_path: str, output_wav: str) -> str:
        """
        Pre-extracts lightweight 16kHz mono audio so Whisper doesn't decode heavy video frames into RAM.
        Keeps RAM footprint < 50MB.
        """
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path,
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le",
            output_wav
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return output_wav

    def transcribe_with_words(self, audio_or_video_path: str) -> Dict[str, Any]:
        """
        Transcribes speech with sub-second word timestamps.
        """
        temp_wav = os.path.join("temp", f"whisper_audio_{os.getpid()}.wav")
        os.makedirs("temp", exist_ok=True)
        
        # Pre-extract lightweight mono WAV to conserve RAM
        target_audio = self.extract_clean_wav(audio_or_video_path, temp_wav)
        if not os.path.exists(temp_wav) or os.path.getsize(temp_wav) == 0:
            return {
                "words": [],
                "segments": [],
                "full_transcript": ""
            }

        try:
            segments, info = self.model.transcribe(
                target_audio,
                word_timestamps=True,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=350)
            )

            all_words: List[Dict[str, Any]] = []
            full_text_segments: List[Dict[str, Any]] = []

            for seg in segments:
                full_text_segments.append({
                    "start": seg.start,
                    "end": seg.end,
                    "text": seg.text.strip()
                })
                if seg.words:
                    for w in seg.words:
                        all_words.append({
                            "word": w.word.strip(),
                            "start": round(w.start, 2),
                            "end": round(w.end, 2),
                            "probability": round(w.probability, 2)
                        })

            full_text = " ".join([s["text"] for s in full_text_segments])

            return {
                "language": info.language,
                "language_probability": info.language_probability,
                "duration": round(info.duration, 2),
                "full_text": full_text,
                "segments": full_text_segments,
                "words": all_words
            }
        finally:
            # Clean up temp wav file immediately to preserve disk space
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
