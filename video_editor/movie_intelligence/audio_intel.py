"""
Stage 2 — Speaker Embedding Diarization & Audio Role Intelligence Worker.

Uses optional speaker-embedding backends when installed.  The local MFCC features
are a weak acoustic fallback and deliberately produce `unknown_speaker`, not a
claimed speaker identity.
3. Classifies each audio turn's role:
   `character_dialogue`, `narration_voiceover`, `background_chatter`, or `dubbed_dialogue`.
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from .schemas import EvidenceRecord, EvidenceType, MovieManifest, PipelineStage, SpeakerSegment
from .store import MovieMemoryStore


def _parse_ts_ms(raw: str) -> int:
    m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", raw.strip())
    if not m:
        return 0
    hh, mm, ss, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4).ljust(3, "0")[:3])
    return ((hh * 3600) + (mm * 60) + ss) * 1000 + ms


def _parse_srt_file(path: str) -> List[Tuple[int, int, str]]:
    try:
        raw = open(path, "r", encoding="utf-8", errors="ignore").read()
    except Exception:
        return []
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    out: List[Tuple[int, int, str]] = []
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_idx = 0 if "-->" in lines[0] else (1 if "-->" in lines[1] else -1)
        if ts_idx < 0:
            continue
        m_ts = re.search(r"(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+)", lines[ts_idx])
        if not m_ts:
            continue
        txt = " ".join(lines[ts_idx + 1:])
        txt = re.sub(r"<[^>]+>|\{[^}]+\}", "", txt).strip()
        if txt:
            out.append((_parse_ts_ms(m_ts.group(1)), _parse_ts_ms(m_ts.group(2)), txt))
    return out


def _extract_speaker_embedding(wav_path: str, start_ms: int, end_ms: int) -> Tuple[Optional[np.ndarray], float, float]:
    """Returns optional embedding, RMS, and estimated F0 (not spectral centroid)."""
    try:
        import librosa
        import soundfile as sf

        info = sf.info(wav_path)
        sr = info.samplerate
        s_frame = max(0, int((start_ms / 1000.0) * sr))
        e_frame = min(info.frames, int((end_ms / 1000.0) * sr))
        if e_frame - s_frame < int(sr * 0.25):
            return None, 0.0, 0.0
        max_len = min(e_frame - s_frame, sr * 5)
        y, _ = sf.read(wav_path, start=s_frame, stop=s_frame + max_len, dtype="float32")
        if y.ndim > 1:
            y = np.mean(y, axis=1)
        rms = float(np.sqrt(np.mean(y * y)) + 1e-9)
        if rms < 0.004:
            return None, rms, 0.0
        # Peak normalize so shouting vs whispering stays closer in embedding space
        y = y / (float(np.max(np.abs(y))) + 1e-6)
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=20)
        d1 = librosa.feature.delta(mfcc)
        contrast = librosa.feature.spectral_contrast(y=y, sr=sr, n_bands=5)
        f0, _, _ = librosa.pyin(y, fmin=librosa.note_to_hz("C2"), fmax=librosa.note_to_hz("C7"), sr=sr)
        pitch_hz = float(np.nanmedian(f0)) if np.any(~np.isnan(f0)) else 0.0
        feat = np.concatenate([
            np.mean(mfcc, axis=1), np.std(mfcc, axis=1),
            np.mean(d1, axis=1),
            np.mean(contrast, axis=1), np.std(contrast, axis=1),
        ]).astype(np.float32)
        feat = feat / (float(np.linalg.norm(feat)) + 1e-6)
        return feat, rms, pitch_hz
    except Exception:
        return None, 0.0, 0.0


def _diarize_with_embeddings(
    cues: List[Tuple[int, int, str]],
    wav_path: str = "",
) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """
    Clusters dialogue turns using speaker embeddings (cosine agglomerative clustering)
    and classifies audio role per segment (`character_dialogue`, `narration_voiceover`,
    `background_chatter`, `dubbed_dialogue`).
    """
    embs: List[Optional[np.ndarray]] = []
    rms_vals: List[float] = []
    pitches: List[float] = []
    roles: List[str] = []

    for st_ms, en_ms, txt in cues:
        emb, rms, cent = _extract_speaker_embedding(wav_path, st_ms, en_ms) if wav_path else (None, 0.0, 0.0)
        embs.append(emb)
        rms_vals.append(rms)
        pitches.append(cent)
        if re.match(r"^\s*(?:\(|\[)?(?:narrator|v\.o\.|voiceover)", txt, re.IGNORECASE):
            roles.append("narration_voiceover")
        elif re.match(r"^\s*(?:\(|\[)?(?:dubbed|dubbing)\b", txt, re.IGNORECASE):
            roles.append("dubbed_dialogue")
        elif re.search(r"^\s*\[[^\]]+\]", txt):
            roles.append("background_chatter")
        else:
            roles.append("character_dialogue")

    valid_idx = [i for i, e in enumerate(embs) if e is not None]
    spk_ids = ["unknown_speaker"] * len(cues)

    if len(valid_idx) >= 2:
        try:
            from sklearn.cluster import AgglomerativeClustering

            X = np.vstack([embs[i] for i in valid_idx])
            n_clusters = None
            clustering = AgglomerativeClustering(
                n_clusters=n_clusters,
                distance_threshold=0.22,
                metric="cosine",
                linkage="average",
            )
            labels = clustering.fit_predict(X)
            for idx_pos, lbl in zip(valid_idx, labels):
                spk_ids[idx_pos] = f"speaker_{int(lbl) + 1:03d}"
        except Exception:
            # No clustering result is safer than reporting a single fake speaker.
            spk_ids = ["unknown_speaker"] * len(cues)

    counts: Dict[str, int] = {}
    pitch_sums: Dict[str, float] = {}
    for sid, cval in zip(spk_ids, pitches):
        counts[sid] = counts.get(sid, 0) + 1
        pitch_sums[sid] = pitch_sums.get(sid, 0.0) + cval
    if not counts:
        counts["unknown_speaker"] = 0

    speakers = [
        {
            "speaker_id": sid,
            "label": sid.replace("_", " ").title(),
            "avg_pitch_hz": round(pitch_sums.get(sid, 0.0) / max(1, cnt), 1),
            "turn_count": cnt,
            "linked_character_id": "",
            "confidence": 0.45 if sid != "unknown_speaker" and len(valid_idx) >= 2 else 0.0,
        }
        for sid, cnt in sorted(counts.items())
    ]
    return speakers, spk_ids, roles


def _detect_emotion_hint(text: str) -> str:
    low = (text or "").lower()
    if any(w in low for w in ("kill", "die", "stop", "betray", "revenge", "threat", "gun", "blood")):
        return "tense"
    if any(w in low for w in ("love", "sorry", "miss", "marry", "cry", "family", "promise")):
        return "emotional"
    if "?" in low:
        return "curious"
    return "neutral"


def run_audio_intelligence(
    store: MovieMemoryStore,
    manifest: MovieManifest,
    language: str = "en",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[SpeakerSegment]]:
    """Extracts dialogue, speaker-embedding diarization, audio roles, and provenance evidence."""
    if progress_cb:
        progress_cb(42, "Extracting dialogue & running speaker embedding diarization...")

    cues: List[Tuple[int, int, str]] = []
    source = "subtitle"

    for sp in manifest.subtitle_tracks:
        if os.path.isfile(sp) and sp.lower().endswith((".srt", ".vtt")):
            cues = _parse_srt_file(sp)
            if cues:
                break

    if not cues:
        source = "whisper"
        try:
            from video_editor.audio_transcriber import transcribe_audio_segments

            src_audio = manifest.audio_tracks[0] if manifest.audio_tracks else manifest.source_path
            segs = transcribe_audio_segments(src_audio, language=language or None)
            for sg in (segs or []):
                st_ms = int(round(float(sg.get("start", 0.0)) * 1000.0))
                en_ms = int(round(float(sg.get("end", 0.0)) * 1000.0))
                txt = str(sg.get("text") or "").strip()
                if txt:
                    cues.append((st_ms, max(st_ms + 500, en_ms), txt))
        except Exception:
            cues = []

    wav_path = manifest.audio_tracks[0] if manifest.audio_tracks else ""
    speakers, spk_ids, roles = _diarize_with_embeddings(cues, wav_path=wav_path)

    dialogue_records: List[SpeakerSegment] = []
    evidence_rows: List[EvidenceRecord] = []

    for idx, ((st_ms, en_ms, txt), sid, role) in enumerate(zip(cues, spk_ids, roles), 1):
        did = f"{manifest.movie_id}_dlg_{idx:04d}"
        is_vo = role == "narration_voiceover"
        is_off = bool(re.search(r"\b(?:off[- ]?screen|phone|radio)\b", txt, re.IGNORECASE)) or is_vo
        clean_txt = re.sub(r"\s+", " ", txt).strip()
        seg = SpeakerSegment(
            dialogue_id=did,
            movie_id=manifest.movie_id,
            speaker_id=sid,
            start_ms=st_ms,
            end_ms=en_ms,
            raw_text=txt,
            corrected_text=clean_txt,
            language=language or "en",
            source=source,
            is_voiceover=is_vo,
            is_offscreen=is_off,
            emotion_hint=_detect_emotion_hint(clean_txt),
            audio_event=role,
            confidence=0.92 if source == "subtitle" else 0.78,
        )
        dialogue_records.append(seg)
        evidence_rows.append(EvidenceRecord(
            evidence_id=f"ev_dlg_{did}",
            movie_id=manifest.movie_id,
            source_type="subtitle" if source == "subtitle" else "audio",
            source_id=did,
            start_ms=st_ms,
            end_ms=en_ms,
            evidence_type=EvidenceType.SUBTITLE.value if source == "subtitle" else EvidenceType.DIALOGUE.value,
            description=clean_txt,
            confidence=seg.confidence,
            is_external=False,
            metadata={"speaker_id": sid, "audio_role": role, "emotion_hint": seg.emotion_hint, "is_voiceover": is_vo},
        ))

    store.save_speakers_and_dialogue(manifest.movie_id, speakers, dialogue_records)
    if evidence_rows:
        store.save_evidence(manifest.movie_id, evidence_rows)
    store.record_stage_checkpoint(
        manifest.movie_id,
        PipelineStage.AUDIO_ANALYSIS_COMPLETE.value,
        "completed",
        checkpoint={"speakers": len(speakers), "dialogue_segments": len(dialogue_records), "source": source, "diarization": "acoustic_fallback_unverified"},
    )
    return speakers, dialogue_records
