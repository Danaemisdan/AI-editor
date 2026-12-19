"""
Persistent embedded SQLite Movie Memory & Evidence Store.

Provides a zero-setup, cross-platform (Windows/macOS/Linux) equivalent of the
proposed PostgreSQL relational + graph + evidence + checkpoint schema.
Uses WAL journaling, foreign keys, idempotent upserts, and never discards raw
observations when derived summaries are regenerated.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

from .schemas import (
    CharacterRecord,
    ClaimCheck,
    EvaluationReport,
    EventRecord,
    EvidenceRecord,
    FrameObservation,
    MovieManifest,
    NarrationSegment,
    RelationshipRecord,
    ShotRecord,
    SpeakerSegment,
)

_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS movies (
    movie_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_path TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    fps REAL NOT NULL DEFAULT 24.0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    audio_tracks_json TEXT NOT NULL DEFAULT '[]',
    subtitle_tracks_json TEXT NOT NULL DEFAULT '[]',
    release_year TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    processing_status TEXT NOT NULL DEFAULT 'project_created',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS media_assets (
    asset_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    asset_type TEXT NOT NULL,
    file_path TEXT NOT NULL,
    start_ms INTEGER NOT NULL DEFAULT 0,
    end_ms INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS shots (
    shot_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    shot_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    sampling_mode TEXT NOT NULL DEFAULT 'normal',
    motion_energy REAL NOT NULL DEFAULT 0.0,
    transition_type TEXT NOT NULL DEFAULT 'cut',
    environment TEXT NOT NULL DEFAULT '',
    detected_entities_json TEXT NOT NULL DEFAULT '[]',
    actions_json TEXT NOT NULL DEFAULT '[]',
    ocr_text TEXT NOT NULL DEFAULT '',
    visual_description TEXT NOT NULL DEFAULT '',
    visual_confidence REAL NOT NULL DEFAULT 0.0,
    keyframe_path TEXT NOT NULL DEFAULT '',
    is_flashback_candidate INTEGER NOT NULL DEFAULT 0,
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS frames (
    frame_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    shot_id TEXT NOT NULL,
    timestamp_ms INTEGER NOT NULL,
    image_path TEXT NOT NULL,
    motion_score REAL NOT NULL DEFAULT 0.0,
    brightness REAL NOT NULL DEFAULT 0.0,
    blur_score REAL NOT NULL DEFAULT 0.0,
    sampling_mode TEXT NOT NULL DEFAULT 'normal',
    is_keyframe INTEGER NOT NULL DEFAULT 0,
    is_ad_or_slate INTEGER NOT NULL DEFAULT 0,
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS speakers (
    speaker_id TEXT NOT NULL,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT '',
    avg_pitch_hz REAL NOT NULL DEFAULT 0.0,
    turn_count INTEGER NOT NULL DEFAULT 0,
    linked_character_id TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (movie_id, speaker_id)
);

CREATE TABLE IF NOT EXISTS dialogue (
    dialogue_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    raw_text TEXT NOT NULL,
    corrected_text TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'en',
    source TEXT NOT NULL DEFAULT 'whisper',
    is_voiceover INTEGER NOT NULL DEFAULT 0,
    is_offscreen INTEGER NOT NULL DEFAULT 0,
    emotion_hint TEXT NOT NULL DEFAULT 'neutral',
    audio_event TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS characters (
    character_id TEXT NOT NULL,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    display_name TEXT NOT NULL,
    identity_status TEXT NOT NULL DEFAULT 'unknown',
    identity_confidence REAL NOT NULL DEFAULT 0.0,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    speaker_ids_json TEXT NOT NULL DEFAULT '[]',
    visual_clusters_json TEXT NOT NULL DEFAULT '[]',
    role_summary TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT 'unknown',
    appearances_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (movie_id, character_id)
);

CREATE TABLE IF NOT EXISTS identity_observations (
    obs_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    character_id TEXT NOT NULL,
    shot_id TEXT NOT NULL,
    timestamp_ms INTEGER NOT NULL,
    signal_type TEXT NOT NULL, -- face | voice | dialogue_ref | clothing | cast_metadata
    signal_value TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.0,
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    playback_order INTEGER NOT NULL,
    story_order INTEGER NOT NULL,
    is_flashback INTEGER NOT NULL DEFAULT 0,
    participants_json TEXT NOT NULL DEFAULT '[]',
    actions_json TEXT NOT NULL DEFAULT '[]',
    visual_observation TEXT NOT NULL DEFAULT '',
    dialogue_fact TEXT NOT NULL DEFAULT '',
    inference TEXT NOT NULL DEFAULT '',
    story_function TEXT NOT NULL DEFAULT 'progression',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS event_participants (
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    event_id TEXT NOT NULL,
    character_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'participant',
    PRIMARY KEY (movie_id, event_id, character_id)
);

CREATE TABLE IF NOT EXISTS relationships (
    rel_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    source_kind TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS story_facts (
    fact_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    fact_text TEXT NOT NULL,
    fact_source TEXT NOT NULL, -- movie_derived | external_metadata | human_verified
    timeline_scope TEXT NOT NULL DEFAULT 'present', -- past | present | future
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    evidence_type TEXT NOT NULL,
    description TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.0,
    is_external INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS narrations (
    segment_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    mode TEXT NOT NULL,
    segment_index INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    section TEXT NOT NULL DEFAULT 'scene',
    language TEXT NOT NULL DEFAULT 'en',
    script_style TEXT NOT NULL DEFAULT 'native',
    narration_text TEXT NOT NULL,
    tts_text TEXT NOT NULL DEFAULT '',
    character_ids_json TEXT NOT NULL DEFAULT '[]',
    story_event_ids_json TEXT NOT NULL DEFAULT '[]',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    story_function TEXT NOT NULL DEFAULT 'progression',
    hook_type TEXT NOT NULL DEFAULT 'none',
    retention_json TEXT NOT NULL DEFAULT '{}',
    quality_status TEXT NOT NULL DEFAULT 'pending_review',
    rejection_reasons_json TEXT NOT NULL DEFAULT '[]',
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS narration_claims (
    claim_id TEXT PRIMARY KEY,
    narration_id TEXT NOT NULL,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    claim_text TEXT NOT NULL,
    claim_type TEXT NOT NULL DEFAULT 'event',
    status TEXT NOT NULL DEFAULT 'unsupported',
    evidence_ids_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS evaluations (
    eval_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    mode TEXT NOT NULL,
    scores_json TEXT NOT NULL,
    total_score REAL NOT NULL,
    hard_rejected INTEGER NOT NULL DEFAULT 0,
    hard_rejection_reasons_json TEXT NOT NULL DEFAULT '[]',
    supported_claims INTEGER NOT NULL DEFAULT 0,
    inferred_claims INTEGER NOT NULL DEFAULT 0,
    unsupported_claims INTEGER NOT NULL DEFAULT 0,
    contradicted_claims INTEGER NOT NULL DEFAULT 0,
    timestamp_error_ms REAL NOT NULL DEFAULT 0.0,
    notes TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    job_id TEXT PRIMARY KEY,
    movie_id TEXT NOT NULL REFERENCES movies(movie_id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    status TEXT NOT NULL, -- pending | running | completed | failed
    checkpoint_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shots_movie ON shots(movie_id, shot_index);
CREATE INDEX IF NOT EXISTS idx_frames_shot ON frames(movie_id, shot_id);
CREATE INDEX IF NOT EXISTS idx_dialogue_movie ON dialogue(movie_id, start_ms);
CREATE INDEX IF NOT EXISTS idx_events_movie ON events(movie_id, playback_order);
CREATE INDEX IF NOT EXISTS idx_evidence_movie ON evidence(movie_id, source_id);
CREATE INDEX IF NOT EXISTS idx_narrations_movie ON narrations(movie_id, mode, segment_index);
CREATE INDEX IF NOT EXISTS idx_claims_narration ON narration_claims(movie_id, narration_id);
"""


def default_memory_db_path() -> str:
    base = os.path.abspath(os.path.join("data", "movie_intelligence"))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "movie_memory.db")


class MovieMemoryStore:
    """Thread-safe SQLite store for all Movie Intelligence Agent artifacts and checkpoints."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = os.path.abspath(db_path or default_memory_db_path())
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # --- Movies & Checkpoints ---
    def upsert_movie(self, manifest: MovieManifest) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO movies (
                    movie_id, title, source_path, duration_ms, fps, width, height,
                    audio_tracks_json, subtitle_tracks_json, release_year, industry,
                    processing_status, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(movie_id) DO UPDATE SET
                    title=excluded.title,
                    duration_ms=excluded.duration_ms,
                    fps=excluded.fps,
                    width=excluded.width,
                    height=excluded.height,
                    audio_tracks_json=excluded.audio_tracks_json,
                    subtitle_tracks_json=excluded.subtitle_tracks_json,
                    release_year=excluded.release_year,
                    industry=excluded.industry,
                    processing_status=excluded.processing_status,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at
                """,
                (
                    manifest.movie_id,
                    manifest.title,
                    manifest.source_path,
                    int(manifest.duration_ms),
                    float(manifest.fps),
                    int(manifest.width),
                    int(manifest.height),
                    json.dumps(manifest.audio_tracks),
                    json.dumps(manifest.subtitle_tracks),
                    manifest.release_year,
                    manifest.industry,
                    manifest.processing_status,
                    json.dumps(manifest.metadata, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            self._conn.commit()

    def set_movie_status(self, movie_id: str, stage: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE movies SET processing_status=?, updated_at=? WHERE movie_id=?",
                (stage, time.time(), movie_id),
            )
            self._conn.commit()

    def record_stage_checkpoint(
        self,
        movie_id: str,
        stage: str,
        status: str = "completed",
        checkpoint: Optional[Dict[str, Any]] = None,
        error: str = "",
    ) -> None:
        job_id = f"{movie_id}::{stage}"
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO processing_jobs (job_id, movie_id, stage, status, checkpoint_json, error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    checkpoint_json=excluded.checkpoint_json,
                    error=excluded.error,
                    updated_at=excluded.updated_at
                """,
                (job_id, movie_id, stage, status, json.dumps(checkpoint or {}, ensure_ascii=False), error, time.time()),
            )
            if status == "completed":
                self._conn.execute(
                    "UPDATE movies SET processing_status=?, updated_at=? WHERE movie_id=?",
                    (stage, time.time(), movie_id),
                )
            self._conn.commit()

    def get_completed_stages(self, movie_id: str) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT stage, status, checkpoint_json, updated_at FROM processing_jobs WHERE movie_id=?",
                (movie_id,),
            ).fetchall()
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            out[r["stage"]] = {
                "status": r["status"],
                "checkpoint": json.loads(r["checkpoint_json"] or "{}"),
                "updated_at": r["updated_at"],
            }
        return out

    def invalidate_from_stage(self, movie_id: str, stages: List[str]) -> None:
        if not stages:
            return
        with self._lock:
            q_marks = ",".join("?" for _ in stages)
            self._conn.execute(
                f"DELETE FROM processing_jobs WHERE movie_id=? AND stage IN ({q_marks})",
                [movie_id, *stages],
            )
            self._conn.commit()

    def list_movies(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT movie_id, title, source_path, duration_ms, fps, width, height, release_year, industry, processing_status, updated_at FROM movies ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_movie(self, movie_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            r = self._conn.execute("SELECT * FROM movies WHERE movie_id=?", (movie_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["audio_tracks"] = json.loads(d.pop("audio_tracks_json", "[]"))
        d["subtitle_tracks"] = json.loads(d.pop("subtitle_tracks_json", "[]"))
        d["metadata"] = json.loads(d.pop("metadata_json", "{}"))
        return d

    # --- Assets ---
    def upsert_asset(
        self,
        asset_id: str,
        movie_id: str,
        asset_type: str,
        file_path: str,
        start_ms: int = 0,
        end_ms: int = 0,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO media_assets (asset_id, movie_id, asset_type, file_path, start_ms, end_ms, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    file_path=excluded.file_path,
                    start_ms=excluded.start_ms,
                    end_ms=excluded.end_ms,
                    metadata_json=excluded.metadata_json
                """,
                (asset_id, movie_id, asset_type, file_path, int(start_ms), int(end_ms), json.dumps(metadata or {}, ensure_ascii=False)),
            )
            self._conn.commit()

    # --- Shots & Frames ---
    def save_shots_and_frames(self, movie_id: str, shots: List[ShotRecord], frames: List[FrameObservation]) -> None:
        with self._lock:
            for sh in shots:
                self._conn.execute(
                    """
                    INSERT INTO shots (
                        shot_id, movie_id, shot_index, start_ms, end_ms, sampling_mode,
                        motion_energy, transition_type, environment, detected_entities_json,
                        actions_json, ocr_text, visual_description, visual_confidence,
                        keyframe_path, is_flashback_candidate, raw_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(shot_id) DO UPDATE SET
                        sampling_mode=excluded.sampling_mode,
                        motion_energy=excluded.motion_energy,
                        transition_type=excluded.transition_type,
                        environment=excluded.environment,
                        detected_entities_json=excluded.detected_entities_json,
                        actions_json=excluded.actions_json,
                        ocr_text=excluded.ocr_text,
                        visual_description=excluded.visual_description,
                        visual_confidence=excluded.visual_confidence,
                        keyframe_path=excluded.keyframe_path,
                        is_flashback_candidate=excluded.is_flashback_candidate,
                        raw_json=excluded.raw_json
                    """,
                    (
                        sh.shot_id, movie_id, sh.shot_index, sh.start_ms, sh.end_ms, sh.sampling_mode,
                        sh.motion_energy, sh.transition_type, sh.environment,
                        json.dumps(sh.detected_entities, ensure_ascii=False),
                        json.dumps(sh.actions, ensure_ascii=False),
                        sh.ocr_text, sh.visual_description, sh.visual_confidence,
                        sh.keyframe_path, int(sh.is_flashback_candidate),
                        json.dumps(sh.raw_json, ensure_ascii=False),
                    ),
                )
            for fr in frames:
                self._conn.execute(
                    """
                    INSERT INTO frames (
                        frame_id, movie_id, shot_id, timestamp_ms, image_path,
                        motion_score, brightness, blur_score, sampling_mode,
                        is_keyframe, is_ad_or_slate, raw_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(frame_id) DO UPDATE SET
                        image_path=excluded.image_path,
                        motion_score=excluded.motion_score,
                        brightness=excluded.brightness,
                        blur_score=excluded.blur_score,
                        is_keyframe=excluded.is_keyframe,
                        is_ad_or_slate=excluded.is_ad_or_slate,
                        raw_json=excluded.raw_json
                    """,
                    (
                        fr.frame_id, movie_id, fr.shot_id, fr.timestamp_ms, fr.image_path,
                        fr.motion_score, fr.brightness, fr.blur_score, fr.sampling_mode,
                        int(fr.is_keyframe), int(fr.is_ad_or_slate),
                        json.dumps(fr.raw_json, ensure_ascii=False),
                    ),
                )
            self._conn.commit()

    def get_shots(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM shots WHERE movie_id=? ORDER BY shot_index ASC",
                (movie_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["detected_entities"] = json.loads(d.pop("detected_entities_json", "[]"))
            d["actions"] = json.loads(d.pop("actions_json", "[]"))
            d["raw"] = json.loads(d.pop("raw_json", "{}"))
            d["is_flashback_candidate"] = bool(d["is_flashback_candidate"])
            out.append(d)
        return out

    # --- Speakers & Dialogue ---
    def save_speakers_and_dialogue(
        self,
        movie_id: str,
        speakers: List[Dict[str, Any]],
        dialogue: List[SpeakerSegment],
    ) -> None:
        with self._lock:
            for sp in speakers:
                self._conn.execute(
                    """
                    INSERT INTO speakers (speaker_id, movie_id, label, avg_pitch_hz, turn_count, linked_character_id, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(movie_id, speaker_id) DO UPDATE SET
                        label=excluded.label,
                        avg_pitch_hz=excluded.avg_pitch_hz,
                        turn_count=excluded.turn_count,
                        linked_character_id=excluded.linked_character_id,
                        confidence=excluded.confidence
                    """,
                    (
                        sp["speaker_id"], movie_id, sp.get("label", sp["speaker_id"]),
                        float(sp.get("avg_pitch_hz", 0.0)), int(sp.get("turn_count", 0)),
                        sp.get("linked_character_id", ""), float(sp.get("confidence", 0.0)),
                    ),
                )
            for dg in dialogue:
                self._conn.execute(
                    """
                    INSERT INTO dialogue (
                        dialogue_id, movie_id, speaker_id, start_ms, end_ms,
                        raw_text, corrected_text, language, source,
                        is_voiceover, is_offscreen, emotion_hint, audio_event, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(dialogue_id) DO UPDATE SET
                        speaker_id=excluded.speaker_id,
                        corrected_text=excluded.corrected_text,
                        is_voiceover=excluded.is_voiceover,
                        is_offscreen=excluded.is_offscreen,
                        emotion_hint=excluded.emotion_hint,
                        audio_event=excluded.audio_event,
                        confidence=excluded.confidence
                    """,
                    (
                        dg.dialogue_id, movie_id, dg.speaker_id, dg.start_ms, dg.end_ms,
                        dg.raw_text, dg.corrected_text, dg.language, dg.source,
                        int(dg.is_voiceover), int(dg.is_offscreen), dg.emotion_hint,
                        dg.audio_event, dg.confidence,
                    ),
                )
            self._conn.commit()

    def get_dialogue(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM dialogue WHERE movie_id=? ORDER BY start_ms ASC",
                (movie_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["is_voiceover"] = bool(d["is_voiceover"])
            d["is_offscreen"] = bool(d["is_offscreen"])
            out.append(d)
        return out

    def get_speakers(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM speakers WHERE movie_id=?", (movie_id,)).fetchall()
        return [dict(r) for r in rows]

    # --- Characters & Identity Observations ---
    def save_characters(
        self,
        movie_id: str,
        characters: List[CharacterRecord],
        observations: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        with self._lock:
            for ch in characters:
                self._conn.execute(
                    """
                    INSERT INTO characters (
                        character_id, movie_id, display_name, identity_status,
                        identity_confidence, aliases_json, speaker_ids_json,
                        visual_clusters_json, role_summary, gender, appearances_json, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(movie_id, character_id) DO UPDATE SET
                        display_name=excluded.display_name,
                        identity_status=excluded.identity_status,
                        identity_confidence=excluded.identity_confidence,
                        aliases_json=excluded.aliases_json,
                        speaker_ids_json=excluded.speaker_ids_json,
                        visual_clusters_json=excluded.visual_clusters_json,
                        role_summary=excluded.role_summary,
                        gender=excluded.gender,
                        appearances_json=excluded.appearances_json,
                        notes=excluded.notes
                    """,
                    (
                        ch.character_id, movie_id, ch.display_name, ch.identity_status,
                        float(ch.identity_confidence),
                        json.dumps(ch.aliases, ensure_ascii=False),
                        json.dumps(ch.speaker_ids, ensure_ascii=False),
                        json.dumps(ch.visual_clusters, ensure_ascii=False),
                        ch.role_summary, ch.gender,
                        json.dumps(ch.appearances, ensure_ascii=False),
                        ch.notes,
                    ),
                )
            for ob in (observations or []):
                self._conn.execute(
                    """
                    INSERT INTO identity_observations (
                        obs_id, movie_id, character_id, shot_id, timestamp_ms,
                        signal_type, signal_value, confidence, raw_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(obs_id) DO UPDATE SET
                        confidence=excluded.confidence,
                        raw_json=excluded.raw_json
                    """,
                    (
                        ob["obs_id"], movie_id, ob["character_id"], ob.get("shot_id", ""),
                        int(ob.get("timestamp_ms", 0)), ob.get("signal_type", "face"),
                        ob.get("signal_value", ""), float(ob.get("confidence", 0.0)),
                        json.dumps(ob.get("raw", {}), ensure_ascii=False),
                    ),
                )
            self._conn.commit()

    def get_characters(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM characters WHERE movie_id=? ORDER BY identity_confidence DESC",
                (movie_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["aliases"] = json.loads(d.pop("aliases_json", "[]"))
            d["speaker_ids"] = json.loads(d.pop("speaker_ids_json", "[]"))
            d["visual_clusters"] = json.loads(d.pop("visual_clusters_json", "[]"))
            d["appearances"] = json.loads(d.pop("appearances_json", "[]"))
            out.append(d)
        return out

    # --- Evidence ---
    def save_evidence(self, movie_id: str, records: List[EvidenceRecord]) -> None:
        with self._lock:
            for ev in records:
                self._conn.execute(
                    """
                    INSERT INTO evidence (
                        evidence_id, movie_id, source_type, source_id, start_ms, end_ms,
                        evidence_type, description, confidence, is_external, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(evidence_id) DO UPDATE SET
                        description=excluded.description,
                        confidence=excluded.confidence,
                        metadata_json=excluded.metadata_json
                    """,
                    (
                        ev.evidence_id, movie_id, ev.source_type, ev.source_id,
                        int(ev.start_ms), int(ev.end_ms), ev.evidence_type,
                        ev.description, float(ev.confidence), int(ev.is_external),
                        json.dumps(ev.metadata, ensure_ascii=False),
                    ),
                )
            self._conn.commit()

    def get_evidence(self, movie_id: str, evidence_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if evidence_id:
                rows = self._conn.execute(
                    "SELECT * FROM evidence WHERE movie_id=? AND evidence_id=?",
                    (movie_id, evidence_id),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM evidence WHERE movie_id=? ORDER BY start_ms ASC",
                    (movie_id,),
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["is_external"] = bool(d["is_external"])
            d["metadata"] = json.loads(d.pop("metadata_json", "{}"))
            out.append(d)
        return out

    # --- Events, Relationships & Story Facts ---
    def save_events(self, movie_id: str, events: List[EventRecord]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM event_participants WHERE movie_id=?", (movie_id,))
            self._conn.execute("DELETE FROM events WHERE movie_id=?", (movie_id,))
            for ev in events:
                self._conn.execute(
                    """
                    INSERT INTO events (
                        event_id, movie_id, event_type, summary, location, start_ms, end_ms,
                        playback_order, story_order, is_flashback, participants_json,
                        actions_json, visual_observation, dialogue_fact, inference,
                        story_function, evidence_ids_json, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev.event_id, movie_id, ev.event_type, ev.summary, ev.location,
                        int(ev.start_ms), int(ev.end_ms), int(ev.playback_order), int(ev.story_order),
                        int(ev.is_flashback),
                        json.dumps(ev.participants, ensure_ascii=False),
                        json.dumps(ev.actions, ensure_ascii=False),
                        ev.visual_observation, ev.dialogue_fact, ev.inference,
                        ev.story_function,
                        json.dumps(ev.evidence_ids, ensure_ascii=False),
                        float(ev.confidence),
                    ),
                )
                for cid in ev.participants:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO event_participants (movie_id, event_id, character_id, role) VALUES (?, ?, ?, ?)",
                        (movie_id, ev.event_id, cid, "participant"),
                    )
            self._conn.commit()

    def get_events(self, movie_id: str, order_by: str = "playback") -> List[Dict[str, Any]]:
        col = "story_order" if order_by == "story" else "playback_order"
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM events WHERE movie_id=? ORDER BY {col} ASC, start_ms ASC",
                (movie_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["participants"] = json.loads(d.pop("participants_json", "[]"))
            d["actions"] = json.loads(d.pop("actions_json", "[]"))
            d["evidence_ids"] = json.loads(d.pop("evidence_ids_json", "[]"))
            d["is_flashback"] = bool(d["is_flashback"])
            out.append(d)
        return out

    def save_relationships(self, movie_id: str, rels: List[RelationshipRecord]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM relationships WHERE movie_id=?", (movie_id,))
            for rel in rels:
                self._conn.execute(
                    """
                    INSERT INTO relationships (
                        rel_id, movie_id, source_kind, source_id, target_kind, target_id,
                        edge_type, description, evidence_ids_json, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rel.rel_id, movie_id, rel.source_kind, rel.source_id,
                        rel.target_kind, rel.target_id, rel.edge_type,
                        rel.description, json.dumps(rel.evidence_ids, ensure_ascii=False),
                        float(rel.confidence),
                    ),
                )
            self._conn.commit()

    def get_relationships(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM relationships WHERE movie_id=?", (movie_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["evidence_ids"] = json.loads(d.pop("evidence_ids_json", "[]"))
            out.append(d)
        return out

    def save_story_facts(self, movie_id: str, facts: List[Dict[str, Any]]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM story_facts WHERE movie_id=?", (movie_id,))
            for f in facts:
                self._conn.execute(
                    """
                    INSERT INTO story_facts (
                        fact_id, movie_id, fact_text, fact_source, timeline_scope, evidence_ids_json, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f["fact_id"], movie_id, f["fact_text"],
                        f.get("fact_source", "movie_derived"),
                        f.get("timeline_scope", "present"),
                        json.dumps(f.get("evidence_ids", []), ensure_ascii=False),
                        float(f.get("confidence", 0.0)),
                    ),
                )
            self._conn.commit()

    def get_story_facts(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM story_facts WHERE movie_id=?", (movie_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["evidence_ids"] = json.loads(d.pop("evidence_ids_json", "[]"))
            out.append(d)
        return out

    # --- Narrations, Claims & Evaluations ---
    def save_narrations(self, movie_id: str, mode: str, segments: List[NarrationSegment]) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute("DELETE FROM narrations WHERE movie_id=? AND mode=?", (movie_id, mode))
            self._conn.execute(
                "DELETE FROM narration_claims WHERE movie_id=? AND narration_id LIKE ?",
                (movie_id, f"{mode}::%"),
            )
            for seg in segments:
                self._conn.execute(
                    """
                    INSERT INTO narrations (
                        segment_id, movie_id, mode, segment_index, start_ms, end_ms,
                        section, language, script_style, narration_text, tts_text,
                        character_ids_json, story_event_ids_json, evidence_ids_json,
                        story_function, hook_type, retention_json, quality_status,
                        rejection_reasons_json, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        seg.segment_id, movie_id, mode, int(seg.segment_index),
                        int(seg.start_ms), int(seg.end_ms), seg.section,
                        seg.language, seg.script_style, seg.narration_text, seg.tts_text,
                        json.dumps(seg.character_ids, ensure_ascii=False),
                        json.dumps(seg.story_event_ids, ensure_ascii=False),
                        json.dumps(seg.evidence_ids, ensure_ascii=False),
                        seg.story_function, seg.hook_type,
                        json.dumps(seg.retention.to_dict() if seg.retention else {}, ensure_ascii=False),
                        seg.quality_status,
                        json.dumps(seg.rejection_reasons, ensure_ascii=False),
                        now,
                    ),
                )
                for cl in seg.claims:
                    self._conn.execute(
                        """
                        INSERT INTO narration_claims (
                            claim_id, narration_id, movie_id, claim_text, claim_type,
                            status, evidence_ids_json, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cl.claim_id, seg.segment_id, movie_id, cl.claim_text,
                            cl.claim_type, cl.status,
                            json.dumps(cl.evidence_ids, ensure_ascii=False),
                            cl.notes,
                        ),
                    )
            self._conn.commit()

    def get_narrations(self, movie_id: str, mode: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if mode:
                rows = self._conn.execute(
                    "SELECT * FROM narrations WHERE movie_id=? AND mode=? ORDER BY segment_index ASC",
                    (movie_id, mode),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM narrations WHERE movie_id=? ORDER BY mode ASC, segment_index ASC",
                    (movie_id,),
                ).fetchall()
            claim_rows = self._conn.execute(
                "SELECT * FROM narration_claims WHERE movie_id=?",
                (movie_id,),
            ).fetchall()
        claims_by_seg: Dict[str, List[Dict[str, Any]]] = {}
        for cr in claim_rows:
            cd = dict(cr)
            cd["evidence_ids"] = json.loads(cd.pop("evidence_ids_json", "[]"))
            claims_by_seg.setdefault(cd["narration_id"], []).append(cd)
        out = []
        for r in rows:
            d = dict(r)
            d["character_ids"] = json.loads(d.pop("character_ids_json", "[]"))
            d["story_event_ids"] = json.loads(d.pop("story_event_ids_json", "[]"))
            d["evidence_ids"] = json.loads(d.pop("evidence_ids_json", "[]"))
            d["retention"] = json.loads(d.pop("retention_json", "{}"))
            d["rejection_reasons"] = json.loads(d.pop("rejection_reasons_json", "[]"))
            d["claims"] = claims_by_seg.get(d["segment_id"], [])
            out.append(d)
        return out

    def update_narration_review(
        self,
        movie_id: str,
        segment_id: str,
        status: str,
        edited_text: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            if edited_text is not None:
                self._conn.execute(
                    "UPDATE narrations SET narration_text=?, quality_status=?, updated_at=? WHERE movie_id=? AND segment_id=?",
                    (edited_text.strip(), status, time.time(), movie_id, segment_id),
                )
            else:
                self._conn.execute(
                    "UPDATE narrations SET quality_status=?, updated_at=? WHERE movie_id=? AND segment_id=?",
                    (status, time.time(), movie_id, segment_id),
                )
            self._conn.commit()
        rows = [n for n in self.get_narrations(movie_id) if n["segment_id"] == segment_id]
        return rows[0] if rows else None

    def save_evaluation(self, report: EvaluationReport) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO evaluations (
                    eval_id, movie_id, mode, scores_json, total_score, hard_rejected,
                    hard_rejection_reasons_json, supported_claims, inferred_claims,
                    unsupported_claims, contradicted_claims, timestamp_error_ms, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(eval_id) DO UPDATE SET
                    scores_json=excluded.scores_json,
                    total_score=excluded.total_score,
                    hard_rejected=excluded.hard_rejected,
                    hard_rejection_reasons_json=excluded.hard_rejection_reasons_json,
                    supported_claims=excluded.supported_claims,
                    inferred_claims=excluded.inferred_claims,
                    unsupported_claims=excluded.unsupported_claims,
                    contradicted_claims=excluded.contradicted_claims,
                    timestamp_error_ms=excluded.timestamp_error_ms,
                    notes=excluded.notes,
                    created_at=excluded.created_at
                """,
                (
                    report.eval_id, report.movie_id, report.mode,
                    json.dumps(report.scores, ensure_ascii=False),
                    float(report.total_score), int(report.hard_rejected),
                    json.dumps(report.hard_rejection_reasons, ensure_ascii=False),
                    int(report.supported_claims), int(report.inferred_claims),
                    int(report.unsupported_claims), int(report.contradicted_claims),
                    float(report.timestamp_error_ms), report.notes, time.time(),
                ),
            )
            self._conn.commit()

    def get_evaluations(self, movie_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM evaluations WHERE movie_id=? ORDER BY created_at DESC",
                (movie_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["scores"] = json.loads(d.pop("scores_json", "{}"))
            d["hard_rejection_reasons"] = json.loads(d.pop("hard_rejection_reasons_json", "[]"))
            d["hard_rejected"] = bool(d["hard_rejected"])
            out.append(d)
        return out

    def export_workspace(self, movie_id: str) -> Dict[str, Any]:
        return {
            "movie": self.get_movie(movie_id),
            "stages": self.get_completed_stages(movie_id),
            "shots": self.get_shots(movie_id),
            "speakers": self.get_speakers(movie_id),
            "dialogue": self.get_dialogue(movie_id),
            "characters": self.get_characters(movie_id),
            "events_playback": self.get_events(movie_id, order_by="playback"),
            "events_story": self.get_events(movie_id, order_by="story"),
            "relationships": self.get_relationships(movie_id),
            "story_facts": self.get_story_facts(movie_id),
            "evidence": self.get_evidence(movie_id),
            "narrations_scene": self.get_narrations(movie_id, mode="scene_by_scene"),
            "narrations_recap": self.get_narrations(movie_id, mode="full_recap"),
            "evaluations": self.get_evaluations(movie_id),
        }
