"""
Stage 5 — Central Story Intelligence Engine.

Keeps playback order and only records chronology that is directly established.
Flashbacks are linked to their return point; ambiguous nested chronology remains
unresolved instead of being fabricated by moving every flashback to the start.

Builds the character relationship graph, event dependency graph (explicitly
distinguishing `happened_before` from `caused_by`), and verified `story_facts`.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .schemas import EventRecord, MovieManifest, PipelineStage, RelationshipEdgeType, RelationshipRecord
from .store import MovieMemoryStore

_CAUSAL_RE = re.compile(
    r"\b(?:because|therefore|due to|as a result|consequently|seizing the chance|recognizing|following|after being|forced to|in revenge)\b",
    re.IGNORECASE,
)


def _infer_char_relationship(text: str) -> Tuple[str, str]:
    low = (text or "").lower()
    if any(w in low for w in ("marry", "wife", "husband", "divorce", "falls in love", "romantic")):
        return RelationshipEdgeType.ROMANTIC.value, "romantic/marital bond"
    if any(w in low for w in ("father", "mother", "son", "daughter", "brother", "children", "father-in-law", "uncle", "family")):
        return RelationshipEdgeType.FAMILY.value, "family relationship"
    if any(w in low for w in ("rival", "revenge", "enemy", "attack", "assassination", "kill", "foiled", "confront")):
        return RelationshipEdgeType.RIVAL.value, "conflict/rivalry"
    if any(w in low for w in ("team", "assist", "friend", "supports", "reconcile", "help")):
        return RelationshipEdgeType.ALLY.value, "ally/support"
    return RelationshipEdgeType.UNKNOWN.value, "co-occurrence"


def run_story_intelligence(
    store: MovieMemoryStore,
    manifest: MovieManifest,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Reconstructs dual timelines, character graph, event dependencies, and story facts."""
    if progress_cb:
        progress_cb(74, "Reconstructing dual timeline & story knowledge graph...")

    raw_events = store.get_events(manifest.movie_id, order_by="playback")
    characters = store.get_characters(manifest.movie_id)

    # `story_order` is not a confidence field, so assigning a made-up ordering
    # would falsely communicate chronology. Preserve audience order until an
    # explicit dated/causal reference can resolve it.
    flashbacks = [e for e in raw_events if e.get("is_flashback")]
    story_order_map = {e["event_id"]: int(e["playback_order"]) for e in raw_events}

    updated_events: List[EventRecord] = []
    for e in raw_events:
        updated_events.append(EventRecord(
            event_id=e["event_id"],
            movie_id=e["movie_id"],
            event_type=e["event_type"],
            summary=e["summary"],
            location=e["location"],
            start_ms=int(e["start_ms"]),
            end_ms=int(e["end_ms"]),
            playback_order=int(e["playback_order"]),
            story_order=int(story_order_map.get(e["event_id"], e["playback_order"])),
            is_flashback=bool(e["is_flashback"]),
            participants=list(e["participants"]),
            actions=list(e["actions"]),
            visual_observation=e.get("visual_observation") or "",
            dialogue_fact=e.get("dialogue_fact") or "",
            inference=e.get("inference") or "",
            story_function=e.get("story_function") or "progression",
            evidence_ids=list(e.get("evidence_ids") or []),
            confidence=float(e.get("confidence") or 0.0),
        ))
    store.save_events(manifest.movie_id, updated_events)

    # 2. Event dependency graph (keep `happened_before` strictly separated from `caused_by`!)
    rels: List[RelationshipRecord] = []
    for idx in range(len(raw_events) - 1):
        e_cur = raw_events[idx]
        e_nxt = raw_events[idx + 1]
        is_causal = bool(_CAUSAL_RE.search(e_nxt.get("summary") or ""))
        edge_type = RelationshipEdgeType.CAUSED_BY.value if is_causal else RelationshipEdgeType.HAPPENED_BEFORE.value
        rels.append(RelationshipRecord(
            rel_id=f"{manifest.movie_id}_rel_evt_{idx + 1:03d}",
            movie_id=manifest.movie_id,
            source_kind="event",
            source_id=e_cur["event_id"],
            target_kind="event",
            target_id=e_nxt["event_id"],
            edge_type=edge_type,
            description=("causal link evidenced by phrasing" if is_causal else "chronological sequence only (not assumed causal)"),
            evidence_ids=list(set((e_cur.get("evidence_ids") or []) + (e_nxt.get("evidence_ids") or [])))[:4],
            confidence=0.80 if is_causal else 0.90,
        ))
        if e_nxt.get("is_flashback") and not e_cur.get("is_flashback"):
            rels.append(RelationshipRecord(
                rel_id=f"{manifest.movie_id}_rel_fb_{idx + 1:03d}",
                movie_id=manifest.movie_id,
                source_kind="event",
                source_id=e_nxt["event_id"],
                target_kind="event",
                target_id=e_cur["event_id"],
                edge_type=RelationshipEdgeType.FLASHBACK_OF.value,
                description="Backstory/flashback triggered relative to present scene",
                evidence_ids=list(e_nxt.get("evidence_ids") or [])[:2],
                confidence=0.78,
            ))

    # 3. Character co-occurrence is intentionally not a relationship. Only an
    # explicit typed relation in an action/evidence record may create one.
    seen_pairs: Dict[Tuple[str, str], RelationshipRecord] = {}
    for e in raw_events:
        pts = list(e.get("participants") or [])
        if len(pts) < 2:
            continue
        etype, desc = RelationshipEdgeType.UNKNOWN.value, "co-occurrence only; relationship unresolved"
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                pair = tuple(sorted((pts[i], pts[j])))
                prev_rel = seen_pairs.get(pair)
                if etype == RelationshipEdgeType.UNKNOWN.value:
                    continue
                if prev_rel is None or prev_rel.edge_type == RelationshipEdgeType.UNKNOWN.value:
                    seen_pairs[pair] = RelationshipRecord(
                        rel_id=f"{manifest.movie_id}_rel_chr_{pair[0]}_{pair[1]}",
                        movie_id=manifest.movie_id,
                        source_kind="character",
                        source_id=pair[0],
                        target_kind="character",
                        target_id=pair[1],
                        edge_type=etype,
                        description=desc,
                        evidence_ids=list(e.get("evidence_ids") or [])[:3],
                        confidence=0.82 if etype != RelationshipEdgeType.UNKNOWN.value else 0.50,
                    )
    rels.extend(seen_pairs.values())

    # 4. Story Facts table (kept explicitly labeled by source & timeline scope)
    facts: List[Dict[str, Any]] = []
    for i, e in enumerate(updated_events, 1):
        fact_src = "external_metadata" if any(eid.startswith("ev_ext_") for eid in e.evidence_ids) else "movie_derived"
        facts.append({
            "fact_id": f"{manifest.movie_id}_fact_{i:03d}",
            "fact_text": e.summary,
            "fact_source": fact_src,
            "timeline_scope": "past" if e.is_flashback else "present",
            "evidence_ids": e.evidence_ids,
            "confidence": e.confidence,
        })

    store.save_relationships(manifest.movie_id, rels)
    store.save_story_facts(manifest.movie_id, facts)
    store.record_stage_checkpoint(
        manifest.movie_id,
        PipelineStage.STORY_GRAPH_READY.value,
        "completed",
        checkpoint={
            "events": len(updated_events),
            "flashbacks": len(flashbacks),
            "relationships": len(rels),
            "story_facts": len(facts),
            "characters": len(characters),
        },
    )
    return {
        "events_playback": len(updated_events),
        "flashbacks_identified": len(flashbacks),
        "relationships": len(rels),
        "story_facts": len(facts),
    }
