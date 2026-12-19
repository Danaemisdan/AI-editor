"""
Stage 0 — Immutable Movie Ingestion Worker.

Probes video metadata (duration, fps, resolution, audio/subtitle streams),
creates a deterministic `movie_id`, extracts immutable reference metadata without
ever modifying the source video file, and writes the project manifest into SQLite.
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Dict, List, Optional

import cv2

from video_editor.runtime_paths import probe_duration, run_ffmpeg

from .schemas import MovieManifest, PipelineStage
from .store import MovieMemoryStore


def _compute_movie_id(source_path: str, title: str = "") -> str:
    abs_p = os.path.abspath(source_path)
    st = os.stat(abs_p) if os.path.exists(abs_p) else None
    sig = f"{os.path.basename(abs_p)}|{st.st_size if st else 0}|{title.strip().lower()}"
    return "mov_" + hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]


def _extract_audio_16k_mono(video_path: str, out_wav: str) -> bool:
    if os.path.isfile(out_wav) and os.path.getsize(out_wav) > 1024:
        return True
    try:
        os.makedirs(os.path.dirname(out_wav), exist_ok=True)
        res = run_ffmpeg([
            "-y", "-i", video_path,
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", out_wav,
        ], timeout=180)
        return res.returncode == 0 and os.path.isfile(out_wav) and os.path.getsize(out_wav) > 512
    except Exception:
        return False


def _detect_subtitle_files(video_path: str, explicit_srt: Optional[str] = None) -> List[str]:
    found: List[str] = []
    if explicit_srt and os.path.isfile(explicit_srt):
        found.append(os.path.abspath(explicit_srt))
    base_no_ext = os.path.splitext(os.path.abspath(video_path))[0]
    for ext in (".srt", ".vtt", ".ass"):
        cand = base_no_ext + ext
        if os.path.isfile(cand) and cand not in found:
            found.append(cand)
    return found


def ingest_movie(
    store: MovieMemoryStore,
    video_path: str,
    title: str = "",
    release_year: str = "",
    industry: str = "",
    subtitle_path: Optional[str] = None,
    work_dir: Optional[str] = None,
    extract_audio: bool = True,
) -> MovieManifest:
    """Ingests a movie immutably and stores manifest + extracted asset references."""
    abs_video = os.path.abspath(video_path)
    if not os.path.isfile(abs_video):
        raise FileNotFoundError(f"Source movie not found: {abs_video}")

    clean_title = (title or re.sub(r"[_\-.]+", " ", os.path.splitext(os.path.basename(abs_video))[0])).strip()
    movie_id = _compute_movie_id(abs_video, clean_title)

    # Probe via OpenCV + existing ffprobe-free duration helper
    fps = 24.0
    width = 0
    height = 0
    frame_count = 0
    cap = cv2.VideoCapture(abs_video)
    if cap.isOpened():
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.release()
    if fps <= 0.1 or fps > 240.0:
        fps = 24.0

    dur_sec = float(probe_duration(abs_video) or 0.0)
    if dur_sec <= 0.0 and frame_count > 0 and fps > 0:
        dur_sec = frame_count / fps
    duration_ms = int(round(dur_sec * 1000.0))

    assets_dir = os.path.abspath(work_dir or os.path.join("data", "movie_intelligence", movie_id))
    os.makedirs(assets_dir, exist_ok=True)

    audio_tracks: List[str] = []
    audio_wav = os.path.join(assets_dir, "audio_16k.wav")
    if extract_audio and duration_ms > 0 and _extract_audio_16k_mono(abs_video, audio_wav):
        audio_tracks.append(audio_wav)

    subtitle_tracks = _detect_subtitle_files(abs_video, subtitle_path)

    manifest = MovieManifest(
        movie_id=movie_id,
        title=clean_title,
        source_path=abs_video,
        duration_ms=duration_ms,
        fps=round(fps, 3),
        width=width,
        height=height,
        audio_tracks=audio_tracks,
        subtitle_tracks=subtitle_tracks,
        release_year=str(release_year or "").strip(),
        industry=str(industry or "").strip(),
        processing_status=PipelineStage.MEDIA_INGESTED.value,
        metadata={"assets_dir": assets_dir, "frame_count": frame_count},
    )
    # Persist parent movie row first to satisfy SQLite foreign key constraints
    store.upsert_movie(manifest)

    for idx, aw in enumerate(audio_tracks):
        store.upsert_asset(
            asset_id=f"{movie_id}_audio_{idx}",
            movie_id=movie_id,
            asset_type="audio_wav_16k",
            file_path=aw,
            start_ms=0,
            end_ms=duration_ms,
        )
    for idx, sp in enumerate(subtitle_tracks):
        store.upsert_asset(
            asset_id=f"{movie_id}_sub_{idx}",
            movie_id=movie_id,
            asset_type="subtitle",
            file_path=sp,
            start_ms=0,
            end_ms=duration_ms,
        )
    store.upsert_asset(
        asset_id=f"{movie_id}_video_src",
        movie_id=movie_id,
        asset_type="source_video",
        file_path=abs_video,
        start_ms=0,
        end_ms=duration_ms,
        metadata={"immutable": True, "size_bytes": os.path.getsize(abs_video)},
    )
    store.record_stage_checkpoint(
        movie_id,
        PipelineStage.MEDIA_INGESTED.value,
        "completed",
        checkpoint={"duration_ms": duration_ms, "audio_tracks": len(audio_tracks), "subtitle_tracks": len(subtitle_tracks)},
    )
    return manifest
