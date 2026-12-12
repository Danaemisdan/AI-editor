"""
AI Audio Stem Separator (Dialogue vs. Music)
Uses torchaudio HDEMUCS_HIGH_MUSDB_PLUS on Apple Silicon MPS (or CPU) to separate
raw video audio into isolated human dialogue (vocals stem) and background music/score
(drums + bass + other), enabling clean music replacement without clashing tracks.
"""

import os
import subprocess
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

_CACHED_MODEL = None
_CACHED_DEVICE = None
_CACHED_SR = 44100


def _get_hdemucs_model():
    """Lazy-loads and caches HDEMUCS model singleton on best available device."""
    global _CACHED_MODEL, _CACHED_DEVICE, _CACHED_SR
    if _CACHED_MODEL is not None:
        return _CACHED_MODEL, _CACHED_DEVICE, _CACHED_SR

    import torch
    import torchaudio

    bundle = torchaudio.pipelines.HDEMUCS_HIGH_MUSDB_PLUS
    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    logger.info(f"Loading HDEMUCS vocal/music stem separator on {device}...")
    model = bundle.get_model().to(device)
    model.eval()
    _CACHED_MODEL = model
    _CACHED_DEVICE = device
    _CACHED_SR = int(getattr(bundle, "sample_rate", 44100))
    return _CACHED_MODEL, _CACHED_DEVICE, _CACHED_SR


class AudioSeparator:
    def __init__(self, temp_dir: str = "temp"):
        self.temp_dir = temp_dir
        os.makedirs(self.temp_dir, exist_ok=True)

    def separate_dialogue_and_music(
        self,
        media_path: str,
        output_prefix: Optional[str] = None,
        segment_sec: float = 10.0,
        overlap_sec: float = 1.0,
    ) -> Dict[str, Any]:
        """
        Extracts 44.1kHz stereo audio from media_path and runs chunked HDEMUCS source
        separation to return:
          - vocals_path: isolated human dialogue WAV (background score removed)
          - music_path: separated original music/accompaniment WAV
          - sample_rate: 44100
        Falls back gracefully if source has no audio stream.
        """
        base = output_prefix or os.path.splitext(os.path.basename(media_path))[0]
        raw_wav = os.path.join(self.temp_dir, f"{base}_stem_raw.wav")
        vocals_wav = os.path.join(self.temp_dir, f"{base}_stem_vocals.wav")
        music_wav = os.path.join(self.temp_dir, f"{base}_stem_music.wav")

        extract_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", media_path,
            "-vn", "-ac", "2", "-ar", "44100",
            "-c:a", "pcm_s16le",
            raw_wav,
        ]
        res = subprocess.run(extract_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode != 0 or not os.path.exists(raw_wav) or os.path.getsize(raw_wav) < 4096:
            return {"vocals_path": None, "music_path": None, "separated": False}

        try:
            import torch
            import torchaudio

            model, device, sr = _get_hdemucs_model()
            wav, file_sr = torchaudio.load(raw_wav)
            if file_sr != sr:
                wav = torchaudio.functional.resample(wav, file_sr, sr)
            if wav.shape[0] == 1:
                wav = wav.repeat(2, 1)
            elif wav.shape[0] > 2:
                wav = wav[:2]

            total_samples = wav.shape[1]
            seg_samples = int(segment_sec * sr)
            ov_samples = int(overlap_sec * sr)
            step = max(1, seg_samples - ov_samples)

            # Determine vocal index dynamically from bundle sources ['drums', 'bass', 'other', 'vocals']
            sources = list(getattr(model, "sources", ["drums", "bass", "other", "vocals"]))
            v_idx = sources.index("vocals") if "vocals" in sources else 3

            vocals_acc = torch.zeros_like(wav)
            music_acc = torch.zeros_like(wav)
            weight_acc = torch.zeros(total_samples)

            with torch.no_grad():
                pos = 0
                while pos < total_samples:
                    end = min(total_samples, pos + seg_samples)
                    chunk = wav[:, pos:end]
                    chunk_len = chunk.shape[1]

                    # Pad very short tail segments to avoid conv kernel mismatch
                    min_len = int(sr * 1.5)
                    pad_amt = max(0, min_len - chunk_len)
                    if pad_amt > 0:
                        chunk = torch.nn.functional.pad(chunk, (0, pad_amt))

                    ref = chunk.mean(0)
                    mean = ref.mean()
                    std = ref.std() + 1e-8
                    norm_chunk = (chunk - mean) / std

                    preds = model(norm_chunk.unsqueeze(0).to(device))[0].cpu()
                    preds = preds * std + mean
                    if pad_amt > 0:
                        preds = preds[:, :, :chunk_len]

                    v_chunk = preds[v_idx]
                    m_chunk = sum(preds[idx] for idx in range(len(sources)) if idx != v_idx)

                    # Linear crossfade window over overlaps so chunk boundaries have zero clicks
                    win = torch.ones(chunk_len)
                    if pos > 0:
                        fade_in = min(ov_samples, chunk_len // 2)
                        if fade_in > 0:
                            win[:fade_in] = torch.linspace(0.0, 1.0, fade_in)
                    if end < total_samples:
                        fade_out = min(ov_samples, chunk_len // 2)
                        if fade_out > 0:
                            win[-fade_out:] = torch.linspace(1.0, 0.0, fade_out)

                    vocals_acc[:, pos:end] += v_chunk * win
                    music_acc[:, pos:end] += m_chunk * win
                    weight_acc[pos:end] += win

                    if end >= total_samples:
                        break
                    pos += step

            weight_safe = weight_acc.clamp(min=1e-6)
            vocals_out = vocals_acc / weight_safe
            music_out = music_acc / weight_safe

            vocals_rms = float(torch.sqrt(torch.mean(vocals_out ** 2)).item())
            music_rms = float(torch.sqrt(torch.mean(music_out ** 2)).item())
            vocals_db = float(20.0 * torch.log10(torch.tensor(max(vocals_rms, 1e-7))).item())
            music_db = float(20.0 * torch.log10(torch.tensor(max(music_rms, 1e-7))).item())
            has_meaningful_music = (music_db > -28.5) and ((vocals_db - music_db) < 22.0)

            torchaudio.save(vocals_wav, vocals_out, sr)
            torchaudio.save(music_wav, music_out, sr)
            logger.info(
                f"Stem separation complete: vocals={vocals_wav} ({vocals_db:.1f}dB), "
                f"music={music_wav} ({music_db:.1f}dB, present={has_meaningful_music})"
            )
            return {
                "vocals_path": vocals_wav,
                "music_path": music_wav,
                "vocals_rms_db": round(vocals_db, 2),
                "music_rms_db": round(music_db, 2),
                "has_meaningful_music": bool(has_meaningful_music),
                "sample_rate": sr,
                "separated": True,
            }
        except Exception as e:
            logger.warning(f"Audio stem separation fallback ({e}); using original audio stream.")
            return {"vocals_path": None, "music_path": None, "has_meaningful_music": False, "separated": False}
        finally:
            if os.path.exists(raw_wav):
                try:
                    os.remove(raw_wav)
                except Exception:
                    pass

    def analyze_source_audio(self, media_path: str, probe_sec: float = 14.0) -> Dict[str, Any]:
        """
        Quickly probes a short middle slice of media_path via HDEMUCS to measure whether
        meaningful background music already exists beneath spoken dialogue.
        """
        probe_wav = os.path.join(self.temp_dir, f"probe_src_{os.getpid()}.wav")
        try:
            dur_res = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", media_path],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            dur = float(dur_res.stdout.strip() or 20.0)
            start_s = max(0.0, min(max(0.0, dur - probe_sec), dur * 0.25))
            subprocess.run([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{start_s:.2f}", "-t", f"{probe_sec:.2f}",
                "-i", media_path, "-vn", "-ac", "2", "-ar", "44100",
                "-c:a", "pcm_s16le", probe_wav
            ], check=True)
            res = self.separate_dialogue_and_music(probe_wav, output_prefix=f"probe_{os.getpid()}")
            for k in ("vocals_path", "music_path"):
                if res.get(k) and os.path.exists(res[k]):
                    os.remove(res[k])
            return {
                "has_meaningful_music": bool(res.get("has_meaningful_music", False)),
                "music_rms_db": float(res.get("music_rms_db", -60.0)),
                "vocals_rms_db": float(res.get("vocals_rms_db", -60.0)),
            }
        except Exception as e:
            logger.debug(f"Source audio probe skipped: {e}")
            return {"has_meaningful_music": False, "music_rms_db": -60.0, "vocals_rms_db": -60.0}
        finally:
            if os.path.exists(probe_wav):
                try:
                    os.remove(probe_wav)
                except Exception:
                    pass
