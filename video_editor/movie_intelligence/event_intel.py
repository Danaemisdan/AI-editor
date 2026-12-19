"""
Stage 4 — Structured Event Extraction Worker.

Converts shots, dialogue, and verified story beats into structured events while
strictly separating:
- `visual_observation`: what the camera shows
- `dialogue_fact`: what dialogue/subtitles establish
- `inference`: derived interpretation (explicitly labeled)
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

from .schemas import EventRecord, EvidenceRecord, EvidenceType, MovieManifest, PipelineStage
from .store import MovieMemoryStore

_FLASHBACK_CUE_RE = re.compile(
    r"\b(?:years?\s+(?:earlier|ago)|months?\s+earlier|days?\s+earlier|past\s*:|back\s+then|childhood|in\s+the\s+past|previously|flashback)\b",
    re.IGNORECASE,
)


def _classify_event_type(text: str) -> str:
    low = (text or "").lower()
    if any(w in low for w in ("marry", "wedding", "love", "falls in love", "divorce", "reunite")):
        return "relationship"
    if any(w in low for w in ("reveal", "discovers", "learns", "truth", "concludes", "secretly")):
        return "revelation"
    if any(w in low for w in ("attack", "assassination", "murder", "kill", "fight", "shoot", "encounter", "escape", "raid", "foil")):
        return "action"
    if any(w in low for w in ("confront", "rift", "conflict", "threat", "blackmail", "revenge", "warns", "betray")):
        return "confrontation"
    if any(w in low for w in ("appoint", "plan", "decide", "adopts", "enters", "arrives")):
        return "setup"
    return "dialogue"


def _classify_story_function(idx: int, total: int, event_type: str, is_flashback: bool) -> str:
    if is_flashback:
        return "backstory_flashback"
    if idx == 0:
        return "setup"
    if idx == total - 1:
        return "climax_or_cliffhanger"
    if event_type == "revelation":
        return "revelation"
    if event_type in ("confrontation", "action"):
        return "rising_conflict"
    return "progression"


def _find_participants(text: str, characters: List[Dict[str, Any]]) -> List[str]:
    low = (text or "").lower()
    found: List[str] = []
    for ch in characters:
        if ch.get("identity_status") == "unknown":
            continue
        name = str(ch.get("display_name") or "").strip()
        if len(name) >= 2 and re.search(rf"\b{re.escape(name.lower())}\b", low):
            found.append(ch["character_id"])
    return found


def _extract_location(text: str, fallback: str = "") -> str:
    m = re.search(
        r"\b(?:in|at|inside|to)\s+(?:a|an|the|his|her)?\s*(Mumbai|Hyderabad|Karnataka|Delhi|Dharavi|boarding school|school|temple|court|jail|hospital|office|bungalow|village|house|household|bank)\b",
        text or "",
        re.IGNORECASE,
    )
    return m.group(1).strip() if m else fallback


def run_event_extraction(
    store: MovieMemoryStore,
    manifest: MovieManifest,
    external_story_info: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> List[EventRecord]:
    """Builds structured, evidence-linked events from shots, dialogue, and story beats."""
    if progress_cb:
        progress_cb(66, "Extracting structured events & separating facts from inference...")

    shots = store.get_shots(manifest.movie_id)
    dialogue = store.get_dialogue(manifest.movie_id)
    characters = store.get_characters(manifest.movie_id)
    ext_beats = [str(b).strip() for b in ((external_story_info or {}).get("story_beats") or []) if str(b).strip()]

    events: List[EventRecord] = []
    evidence_rows: List[EvidenceRecord] = []

    if ext_beats:
        # Metadata is a retrieval aid, not footage evidence. Store it as an
        # untimestamped hypothesis and build movie events only from shots/audio.
        for i, beat_txt in enumerate(ext_beats, 1):
            ext_ev_id = f"ev_ext_hyp_{manifest.movie_id}_{i:03d}"
            evidence_rows.append(EvidenceRecord(
                evidence_id=ext_ev_id,
                movie_id=manifest.movie_id,
                source_type="external",
                source_id=f"external_hypothesis_{i:03d}",
                start_ms=0,
                end_ms=0,
                evidence_type=EvidenceType.EXTERNAL_METADATA.value,
                description=beat_txt,
                confidence=0.50,
                is_external=True,
                metadata={"source": "story_synopsis", "authority": "hypothesis", "timestamp_confirmed": False},
            ))
    # Build events directly from detected shots + dialogue in all modes.
    for i, sh in enumerate(shots):
            ev_id = f"{manifest.movie_id}_evt_{i + 1:03d}"
            st_ms, en_ms = int(sh["start_ms"]), int(sh["end_ms"])
            dlg_near = [d for d in dialogue if (st_ms - 3000) <= d["start_ms"] <= (en_ms + 3000)]
            dlg_fact = " ".join((d.get("corrected_text") or d.get("raw_text") or "") for d in dlg_near[:2]).strip()[:260]
            vis_obs = sh.get("visual_description") or ""
            summary = dlg_fact or vis_obs or f"Scene segment {i + 1}"
            ev_type = _classify_event_type(summary)
            is_fb = bool(sh.get("is_flashback_candidate")) or bool(_FLASHBACK_CUE_RE.search(summary))
            ev_ids = [f"ev_vis_{sh['shot_id']}"] + [f"ev_dlg_{d['dialogue_id']}" for d in dlg_near[:2]]
            events.append(EventRecord(
                event_id=ev_id,
                movie_id=manifest.movie_id,
                event_type=ev_type,
                summary=summary,
                location=sh.get("environment") or "",
                start_ms=st_ms,
                end_ms=en_ms,
                playback_order=i + 1,
                story_order=i + 1,
                is_flashback=is_fb,
                participants=_find_participants(summary, characters),
                actions=[],
                visual_observation=vis_obs,
                dialogue_fact=dlg_fact,
                inference="",
                story_function=_classify_story_function(i, len(shots), ev_type, is_fb),
                evidence_ids=ev_ids,
                confidence=0.72 if dlg_near else 0.56,
            ))

    if evidence_rows:
        store.save_evidence(manifest.movie_id, evidence_rows)
    store.save_events(manifest.movie_id, events)
    store.record_stage_checkpoint(
        manifest.movie_id,
        PipelineStage.EVENT_TIMELINE_READY.value,
        "completed",
        checkpoint={"events": len(events), "flashbacks": sum(1 for e in events if e.is_flashback)},
    )
    return events
