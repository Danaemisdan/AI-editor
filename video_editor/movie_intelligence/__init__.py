"""
CineCut Movie Intelligence Agent — Structured Multimodal Pipeline & Persistent Memory.

Exports the SQLite store, typed schemas, state-machine orchestrator, and 3-movie
benchmark suite.
"""

from .benchmark import BENCHMARK_MOVIES, run_three_movie_benchmark
from .orchestrator import run_movie_intelligence_pipeline
from .schemas import (
    PIPELINE_STAGE_ORDER,
    QUALITY_RUBRIC_WEIGHTS,
    CharacterRecord,
    ClaimCheck,
    ClaimStatus,
    EvaluationReport,
    EventRecord,
    EvidenceRecord,
    EvidenceType,
    FrameObservation,
    IdentityStatus,
    MovieManifest,
    NarrationSegment,
    PipelineStage,
    RelationshipEdgeType,
    RelationshipRecord,
    RetentionScore,
    ReviewStatus,
    ShotRecord,
    SpeakerSegment,
)
from .store import MovieMemoryStore, default_memory_db_path

__all__ = [
    "BENCHMARK_MOVIES",
    "CharacterRecord",
    "ClaimCheck",
    "ClaimStatus",
    "EvaluationReport",
    "EventRecord",
    "EvidenceRecord",
    "EvidenceType",
    "FrameObservation",
    "IdentityStatus",
    "MovieManifest",
    "MovieMemoryStore",
    "NarrationSegment",
    "PIPELINE_STAGE_ORDER",
    "PipelineStage",
    "QUALITY_RUBRIC_WEIGHTS",
    "RelationshipEdgeType",
    "RelationshipRecord",
    "RetentionScore",
    "ReviewStatus",
    "ShotRecord",
    "SpeakerSegment",
    "default_memory_db_path",
    "run_movie_intelligence_pipeline",
    "run_three_movie_benchmark",
]
