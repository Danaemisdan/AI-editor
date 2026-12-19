"""
Typed schemas, enums, and state-machine contracts for the Movie Intelligence Agent.

Every worker exchanges structured records instead of raw prose paragraphs so that
visual perception, audio transcription, character identity, event reconstruction,
story graph reasoning, narration generation, and factual validation remain cleanly
isolated and independently testable.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class PipelineStage(str, Enum):
    PROJECT_CREATED = "project_created"
    MEDIA_INGESTED = "media_ingested"
    VISUAL_ANALYSIS_COMPLETE = "visual_analysis_complete"
    AUDIO_ANALYSIS_COMPLETE = "audio_analysis_complete"
    CHARACTER_REGISTRY_READY = "character_registry_ready"
    EVENT_TIMELINE_READY = "event_timeline_ready"
    STORY_GRAPH_READY = "story_graph_ready"
    SCENE_NARRATION_READY = "scene_narration_ready"
    FULL_RECAP_READY = "full_recap_ready"
    FACTUAL_VALIDATION = "factual_validation"
    FAILED_REVIEW = "failed_review"
    QUALITY_EVALUATION = "quality_evaluation"
    APPROVED = "approved"


PIPELINE_STAGE_ORDER: List[PipelineStage] = [
    PipelineStage.PROJECT_CREATED,
    PipelineStage.MEDIA_INGESTED,
    PipelineStage.VISUAL_ANALYSIS_COMPLETE,
    PipelineStage.AUDIO_ANALYSIS_COMPLETE,
    PipelineStage.CHARACTER_REGISTRY_READY,
    PipelineStage.EVENT_TIMELINE_READY,
    PipelineStage.STORY_GRAPH_READY,
    PipelineStage.SCENE_NARRATION_READY,
    PipelineStage.FULL_RECAP_READY,
    PipelineStage.FACTUAL_VALIDATION,
    PipelineStage.QUALITY_EVALUATION,
    PipelineStage.APPROVED,
]


class IdentityStatus(str, Enum):
    UNKNOWN = "unknown"
    CANDIDATE = "candidate"
    PROBABLE = "probable"
    VERIFIED = "verified"
    DISPUTED = "disputed"


class EvidenceType(str, Enum):
    VISUAL_ACTION = "visual_action"
    VISUAL_IDENTITY = "visual_identity"
    AUDIO_IDENTITY = "audio_identity"
    DIALOGUE = "dialogue"
    SUBTITLE = "subtitle"
    OCR_TEXT = "ocr_text"
    EVENT_SEQUENCE = "event_sequence"
    EXTERNAL_METADATA = "external_metadata"
    HUMAN_VERIFIED = "human_verified"


class ClaimStatus(str, Enum):
    SUPPORTED = "supported"
    INFERRED = "inferred"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"


class ReviewStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    HUMAN_EDITED = "human_edited"


class RelationshipEdgeType(str, Enum):
    HAPPENED_BEFORE = "happened_before"
    CAUSED_BY = "caused_by"
    CONTRADICTS = "contradicts"
    REVEALS = "reveals"
    FLASHBACK_OF = "flashback_of"
    ALLY = "ally"
    RIVAL = "rival"
    FAMILY = "family"
    ROMANTIC = "romantic"
    SUBORDINATE = "subordinate"
    UNKNOWN = "unknown"


@dataclass
class MovieManifest:
    movie_id: str
    title: str
    source_path: str
    duration_ms: int
    fps: float
    width: int
    height: int
    audio_tracks: List[str] = field(default_factory=list)
    subtitle_tracks: List[str] = field(default_factory=list)
    release_year: str = ""
    industry: str = ""
    processing_status: str = PipelineStage.MEDIA_INGESTED.value
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FrameObservation:
    frame_id: str
    movie_id: str
    shot_id: str
    timestamp_ms: int
    image_path: str
    motion_score: float = 0.0
    brightness: float = 0.0
    blur_score: float = 0.0
    sampling_mode: str = "normal"  # static | normal | fast_action | transition | dense
    is_keyframe: bool = False
    is_ad_or_slate: bool = False
    raw_json: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ShotRecord:
    shot_id: str
    movie_id: str
    shot_index: int
    start_ms: int
    end_ms: int
    sampling_mode: str = "normal"
    motion_energy: float = 0.0
    transition_type: str = "cut"  # cut | fade | dissolve | start
    environment: str = ""
    detected_entities: List[str] = field(default_factory=list)
    actions: List[str] = field(default_factory=list)
    ocr_text: str = ""
    visual_description: str = ""
    visual_confidence: float = 0.0
    keyframe_path: str = ""
    is_flashback_candidate: bool = False
    raw_json: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SpeakerSegment:
    dialogue_id: str
    movie_id: str
    speaker_id: str
    start_ms: int
    end_ms: int
    raw_text: str
    corrected_text: str = ""
    language: str = "en"
    source: str = "whisper"  # subtitle | whisper | manual
    is_voiceover: bool = False
    is_offscreen: bool = False
    emotion_hint: str = "neutral"
    audio_event: str = ""
    confidence: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CharacterRecord:
    character_id: str
    movie_id: str
    display_name: str
    identity_status: str = IdentityStatus.UNKNOWN.value
    identity_confidence: float = 0.0
    aliases: List[str] = field(default_factory=list)
    speaker_ids: List[str] = field(default_factory=list)
    visual_clusters: List[str] = field(default_factory=list)
    role_summary: str = ""
    gender: str = "unknown"  # male | female | unknown
    appearances: List[Dict[str, Any]] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceRecord:
    evidence_id: str
    movie_id: str
    source_type: str  # video | audio | subtitle | ocr | external | human
    source_id: str  # shot_id / dialogue_id / frame_id / url
    start_ms: int
    end_ms: int
    evidence_type: str  # EvidenceType value
    description: str
    confidence: float = 0.0
    is_external: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EventRecord:
    event_id: str
    movie_id: str
    event_type: str  # setup | dialogue | movement | confrontation | revelation | action | twist | resolution
    summary: str
    location: str
    start_ms: int
    end_ms: int
    playback_order: int
    story_order: int
    is_flashback: bool = False
    participants: List[str] = field(default_factory=list)
    actions: List[Dict[str, str]] = field(default_factory=list)  # [{actor, action, target}]
    visual_observation: str = ""
    dialogue_fact: str = ""
    inference: str = ""
    story_function: str = "progression"
    evidence_ids: List[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RelationshipRecord:
    rel_id: str
    movie_id: str
    source_kind: str  # character | event
    source_id: str
    target_kind: str  # character | event
    target_id: str
    edge_type: str  # RelationshipEdgeType value
    description: str = ""
    evidence_ids: List[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RetentionScore:
    curiosity: float = 0.0
    stakes: float = 0.0
    revelation: float = 0.0
    emotion: float = 0.0
    momentum: float = 0.0
    continuity: float = 0.0
    payoff: float = 0.0
    redundancy: float = 0.0  # lower is better
    overall: float = 0.0
    hook_type: str = "none"  # curiosity | stakes | conflict | twist | emotional | none

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ClaimCheck:
    claim_id: str
    narration_id: str
    movie_id: str
    claim_text: str
    claim_type: str = "event"  # identity | relationship | action | motive | timeline | event
    status: str = ClaimStatus.UNSUPPORTED.value
    evidence_ids: List[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class NarrationSegment:
    segment_id: str
    movie_id: str
    mode: str  # scene_by_scene | full_recap
    segment_index: int
    start_ms: int
    end_ms: int
    section: str = "scene"  # opening_hook | setup | inciting_incident | rising_action | revelation | climax | resolution | cta | scene
    language: str = "en"
    script_style: str = "native"
    narration_text: str = ""
    tts_text: str = ""
    character_ids: List[str] = field(default_factory=list)
    story_event_ids: List[str] = field(default_factory=list)
    evidence_ids: List[str] = field(default_factory=list)
    story_function: str = "progression"
    hook_type: str = "none"
    claims: List[ClaimCheck] = field(default_factory=list)
    retention: Optional[RetentionScore] = None
    quality_status: str = ReviewStatus.PENDING_REVIEW.value
    rejection_reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


QUALITY_RUBRIC_WEIGHTS: Dict[str, int] = {
    "visual_event_accuracy": 20,
    "character_accuracy": 15,
    "story_continuity": 15,
    "claim_factual_support": 15,
    "audience_engagement": 15,
    "natural_narration": 10,
    "timing_pacing": 5,
    "redundancy": 5,
}


@dataclass
class EvaluationReport:
    eval_id: str
    movie_id: str
    mode: str  # scene_by_scene | full_recap
    scores: Dict[str, float]
    total_score: float
    hard_rejected: bool
    hard_rejection_reasons: List[str] = field(default_factory=list)
    supported_claims: int = 0
    inferred_claims: int = 0
    unsupported_claims: int = 0
    contradicted_claims: int = 0
    timestamp_error_ms: float = 0.0
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
