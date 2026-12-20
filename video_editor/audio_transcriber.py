"""
Audio Transcriber with Word-Level Timestamps
Optimized for low-end machines: uses int8 quantization and pre-extracts 16kHz mono WAV
to keep RAM consumption under 150MB.
"""

import os
import subprocess
import logging
from typing import List, Dict, Any, Optional

from .low_spec_optimizer import HardwareOptimizer

logger = logging.getLogger(__name__)
_WHISPER_MODEL_CACHE: Dict[tuple, Any] = {}


class AudioTranscriber:
    def __init__(self, model_size: str = None, device: str = "cpu", compute_type: str = "int8"):
        hw = HardwareOptimizer.get_hardware_profile()
        self.model_size = model_size or hw["whisper_model"]
        self.compute_type = compute_type or hw["compute_type"]
        self.cpu_threads = hw["max_threads"]

        cache_key = (self.model_size, device, self.compute_type)
        if cache_key in _WHISPER_MODEL_CACHE:
            self.model = _WHISPER_MODEL_CACHE[cache_key]
        else:
            model_arg = self.model_size
            # Prefer bundled offline snapshot cleanly if offline / packaged inside assets/models/hf_cache
            bundled_hub = os.path.abspath(os.path.join("assets", "models", "hf_cache", "hub"))
            if os.path.isdir(bundled_hub):
                cand = os.path.join(bundled_hub, f"models--Systran--faster-whisper-{self.model_size}", "snapshots")
                if not os.path.isdir(cand):
                    # Fallback cleanly to bundled multilingual tiny checkpoint if offline
                    cand_tiny = os.path.join(bundled_hub, "models--Systran--faster-whisper-tiny", "snapshots")
                    if os.path.isdir(cand_tiny):
                        cand = cand_tiny
                if os.path.isdir(cand):
                    snaps = sorted(os.listdir(cand))
                    if snaps:
                        model_arg = os.path.join(cand, snaps[-1])
            logger.info(f"Loading faster-whisper '{model_arg}' (quantized: {self.compute_type}, threads: {self.cpu_threads})...")
            from faster_whisper import WhisperModel
            try:
                self.model = WhisperModel(
                    model_arg,
                    device=device,
                    compute_type=self.compute_type,
                    cpu_threads=self.cpu_threads,
                )
            except Exception as exc:
                logger.warning(f"Whisper '{model_arg}' failed ({exc}); falling back to 'tiny'...")
                self.model = WhisperModel(
                    "tiny",
                    device=device,
                    compute_type=self.compute_type,
                    cpu_threads=self.cpu_threads,
                )
            _WHISPER_MODEL_CACHE[cache_key] = self.model

    def extract_clean_wav(self, video_path: str, output_wav: str, max_duration_sec: Optional[float] = None) -> str:
        """
        Pre-extracts lightweight 16kHz mono audio with vocal bandpass and loudness normalization
        so speech stands out clearly above background rumble, music, and sound effects.
        """
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path,
        ]
        if max_duration_sec is not None and float(max_duration_sec) > 0:
            cmd.extend(["-t", f"{float(max_duration_sec):.2f}"])
        cmd.extend([
            "-vn", "-ac", "1", "-ar", "16000",
            "-af", "highpass=f=80,lowpass=f=7500,volume=1.35",
            "-c:a", "pcm_s16le",
            output_wav
        ])
        from video_editor.runtime_paths import run_ffmpeg
        res = run_ffmpeg(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if res.returncode != 0 or not os.path.exists(output_wav) or os.path.getsize(output_wav) == 0:
            # Fallback to direct extraction if audio filter fails
            cmd_fallback = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", video_path,
            ]
            if max_duration_sec is not None and float(max_duration_sec) > 0:
                cmd_fallback.extend(["-t", f"{float(max_duration_sec):.2f}"])
            cmd_fallback.extend([
                "-vn", "-ac", "1", "-ar", "16000",
                "-c:a", "pcm_s16le",
                output_wav
            ])
            run_ffmpeg(cmd_fallback, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return output_wav

    @staticmethod
    def _normalize_language(language: Optional[str]) -> Optional[str]:
        if not language:
            return None
        val = str(language).strip().lower()
        # Auto-detect language cleanly across regional scripts
        mapping = {
            "auto": None,
            "all": None,
            "en": "en",
            "eng": "en",
            "english": "en",
            "te": "te",
            "tel": "te",
            "telugu": "te",
            "tenglish": "te",
            "hi": "hi",
            "hin": "hi",
            "hindi": "hi",
            "hinglish": "hi",
            "ta": "ta",
            "tam": "ta",
            "tamil": "ta",
            "tanglish": "ta",
            "ml": "ml",
            "malayalam": "ml",
            "kn": "kn",
            "kannada": "kn",
        }
        return mapping.get(val, val if len(val) == 2 else None)

    def transcribe_with_words(
        self,
        audio_or_video_path: str,
        language: Optional[str] = None,
        fast_scan: bool = False,
        max_duration_sec: Optional[float] = None,
        task: str = "transcribe",
        vad_filter: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Transcribes speech with sub-second word timestamps in English, Telugu, Hindi, Tamil, or Auto-Detect.
        When fast_scan=True, uses greedy decoding without per-word alignment (~8-10x faster for long raw videos).
        """
        temp_wav = os.path.join("temp", f"whisper_audio_{os.getpid()}_{int(os.times()[4] * 1000)}.wav")
        os.makedirs("temp", exist_ok=True)
        
        # Pre-extract lightweight mono WAV with speech cleanup
        target_audio = self.extract_clean_wav(audio_or_video_path, temp_wav, max_duration_sec=max_duration_sec)
        if not os.path.exists(temp_wav) or os.path.getsize(temp_wav) == 0:
            return {
                "language": self._normalize_language(language) or "en",
                "words": [],
                "segments": [],
                "full_transcript": "",
                "full_text": "",
                "has_speech": False
            }

        whisper_lang = self._normalize_language(language)
        try:
            def _run_decode(lang_arg: Optional[str], use_vad: bool = True) -> tuple[list, list, Any]:
                transcribe_kwargs: Dict[str, Any] = {
                    "word_timestamps": not fast_scan,
                    "beam_size": 1,
                    "condition_on_previous_text": False,
                    "no_speech_threshold": 0.72,
                    "temperature": 0.0,
                    "repetition_penalty": 1.22,
                    "no_repeat_ngram_size": 3,
                    "task": ("translate" if str(task or "").lower() == "translate" else "transcribe"),
                    "vad_filter": bool(use_vad),
                }
                if use_vad:
                    transcribe_kwargs["vad_parameters"] = dict(min_silence_duration_ms=350, threshold=0.25)
                if lang_arg:
                    transcribe_kwargs["language"] = lang_arg

                segments_gen, dec_info = self.model.transcribe(target_audio, **transcribe_kwargs)
                words_out: List[Dict[str, Any]] = []
                segs_out: List[Dict[str, Any]] = []

                hallucination_tokens = [
                    "♪", "[music]", "(music)", "thank you for watching",
                    "thanks for watching", "see you in the next video", "(cheering)", "[applause]",
                    "subscribe to my channel", "subtitles by", "translated by",
                    "you", "thank you.", "music"
                ]

                for seg in segments_gen:
                    text_clean = seg.text.strip()
                    if not text_clean:
                        continue
                    if hasattr(seg, "no_speech_prob") and seg.no_speech_prob > 0.72:
                        continue
                    if hasattr(seg, "avg_logprob") and seg.avg_logprob < -1.80:
                        continue
                    if hasattr(seg, "compression_ratio") and seg.compression_ratio > 2.6:
                        continue

                    lower_text = text_clean.lower()
                    if any(lower_text == t or lower_text.startswith(t) for t in hallucination_tokens if len(t) > 3):
                        continue
                    if set(text_clean) <= {".", ",", "!", "?", "-", " "}:
                        continue

                    segs_out.append({
                        "start": round(seg.start, 2),
                        "end": round(seg.end, 2),
                        "text": text_clean,
                    })

                    if seg.words:
                        for w in seg.words:
                            w_text = w.word.strip()
                            if not w_text or w_text in ["♪", "[Music]", "(Music)"]:
                                continue
                            words_out.append({
                                "word": w_text,
                                "start": round(w.start, 2),
                                "end": round(w.end, 2),
                                "probability": round(w.probability, 2),
                            })
                    else:
                        toks = [t for t in text_clean.split() if t]
                        span = max(0.2, float(seg.end) - float(seg.start))
                        step = span / max(1, len(toks))
                        for ti, w_text in enumerate(toks):
                            words_out.append({
                                "word": w_text,
                                "start": round(float(seg.start) + ti * step, 2),
                                "end": round(float(seg.start) + (ti + 1) * step, 2),
                                "probability": 0.9,
                            })
                return segs_out, words_out, dec_info

            init_vad = True if vad_filter is None else bool(vad_filter)
            full_text_segments, all_words, info = _run_decode(whisper_lang, use_vad=init_vad)
            # Retry without strict Silero VAD when background music masks regional speech (e.g. Telugu/Tamil movies)
            if not full_text_segments and init_vad:
                full_text_segments, all_words, info = _run_decode(whisper_lang, use_vad=False)
            # Fallback to auto-detect if speaker actually spoke a different language (e.g. English on TE template)
            if whisper_lang and not full_text_segments:
                logger.info("No segments matched forced lang '%s'; retrying with auto-detect...", whisper_lang)
                full_text_segments, all_words, info = _run_decode(None, use_vad=False)

            full_text = " ".join([s["text"] for s in full_text_segments])
            has_speech = len(all_words) > 0 and len(full_text.strip()) > 0

            return {
                "language": info.language if hasattr(info, "language") else "en",
                "language_probability": round(info.language_probability, 2) if hasattr(info, "language_probability") else 1.0,
                "duration": round(info.duration, 2) if hasattr(info, "duration") else 0.0,
                "full_text": full_text,
                "full_transcript": full_text,
                "segments": full_text_segments,
                "words": all_words,
                "has_speech": has_speech
            }
        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return {
                "words": [],
                "segments": [],
                "full_transcript": "",
                "full_text": "",
                "has_speech": False
            }
        finally:
            # Clean up temp wav file immediately to preserve disk space
            if os.path.exists(temp_wav):
                try:
                    os.remove(temp_wav)
                except Exception:
                    pass
