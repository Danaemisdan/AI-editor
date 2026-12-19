"""
Deterministic State-Machine Orchestrator for the Movie Intelligence Agent.

Runs all 8 stages with persistent SQLite checkpoints so any stage can resume or
rerun downstream dependencies without re-extracting the immutable source video:
  PROJECT_CREATED -> MEDIA_INGESTED -> VISUAL_ANALYSIS_COMPLETE ->
  AUDIO_ANALYSIS_COMPLETE -> CHARACTER_REGISTRY_READY -> EVENT_TIMELINE_READY ->
  STORY_GRAPH_READY -> SCENE_NARRATION_READY -> FULL_RECAP_READY ->
  FACTUAL_VALIDATION -> QUALITY_EVALUATION -> APPROVED / FAILED_REVIEW

Generates TWO outputs from the same verified story graph:
- Mode A (`scene_by_scene`): Timestamped editor narration with evidence & claims.
- Mode B (`full_recap`): Continuous story recap organized by narrative acts + spoiler policy.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional

from .audio_intel import run_audio_intelligence
from .character_intel import run_character_intelligence
from .event_intel import run_event_extraction
from .ingestion import ingest_movie
from .perception import run_visual_perception
from .retention_engine import score_segment_retention
from .schemas import PIPELINE_STAGE_ORDER, MovieManifest, NarrationSegment, PipelineStage, ReviewStatus
from .store import MovieMemoryStore
from .story_engine import run_story_intelligence
from .validation import validate_narrations


def _assign_recap_section(idx: int, total: int, event_type: str, is_flashback: bool) -> str:
    if idx == 0:
        return "setup"
    if idx == 1 and total >= 5:
        return "inciting_incident"
    if event_type == "revelation":
        return "revelation"
    if idx == total - 1:
        return "resolution"
    if idx == total - 2 and total >= 5:
        return "climax"
    if is_flashback:
        return "rising_action"
    return "rising_action"


def _build_scene_narrations(
    manifest: MovieManifest,
    events: List[Dict[str, Any]],
    language: str,
    script_style: str,
) -> List[NarrationSegment]:
    segs: List[NarrationSegment] = []
    prev_texts: List[str] = []
    total = max(1, len(events))
    for i, ev in enumerate(events):
        txt = str(ev.get("summary") or "").strip()
        if not txt:
            continue
        if ev.get("is_flashback") and not any(w in txt.lower() for w in ("earlier", "ago", "past", "months", "years", "before", "flashback")):
            txt = f"Earlier in a flashback, {txt[0].lower() + txt[1:]}"
        ret = score_segment_retention(txt, prev_texts, i, total, is_flashback=bool(ev.get("is_flashback")))
        segs.append(NarrationSegment(
            segment_id=f"scene_by_scene::{manifest.movie_id}_{i + 1:03d}",
            movie_id=manifest.movie_id,
            mode="scene_by_scene",
            segment_index=i + 1,
            start_ms=int(ev["start_ms"]),
            end_ms=int(ev["end_ms"]),
            section="scene",
            language=language,
            script_style=script_style,
            narration_text=txt,
            tts_text=txt,
            character_ids=list(ev.get("participants") or []),
            story_event_ids=[ev["event_id"]],
            evidence_ids=list(ev.get("evidence_ids") or []),
            story_function=str(ev.get("story_function") or "progression"),
            hook_type=ret.hook_type,
            retention=ret,
            quality_status=ReviewStatus.PENDING_REVIEW.value,
        ))
        prev_texts.append(txt)
    return segs


def _build_full_recap_narrations(
    manifest: MovieManifest,
    events: List[Dict[str, Any]],
    language: str,
    script_style: str,
    spoiler_policy: str = "part1",  # part1 | full
) -> List[NarrationSegment]:
    """Builds a continuous recap from the verified story graph (not blind concatenation)."""
    n_ev = len(events)
    if spoiler_policy == "part1" and n_ev >= 8:
        max_idx = max(4, int(round(n_ev * 0.72)))
        # Complete an unresolved subplot if next 1-2 beats finish the reveal/escape
        while max_idx < min(n_ev - 2, max_idx + 3):
            nxt_l = (events[max_idx].get("summary") or "").lower()
            if nxt_l.startswith(("however", "after being", "pandey", "meanwhile")):
                max_idx += 1
            else:
                break
        scoped = events[:max_idx]
    else:
        scoped = events

    segs: List[NarrationSegment] = []
    # Opening hook anchored to the first event's verified premise
    if scoped:
        hook_txt = f"Today we uncover the story of {manifest.title} ({manifest.release_year or 'film'})."
        segs.append(NarrationSegment(
            segment_id=f"full_recap::{manifest.movie_id}_hook",
            movie_id=manifest.movie_id,
            mode="full_recap",
            segment_index=1,
            start_ms=0,
            end_ms=min(5000, max(1000, int(scoped[0]["start_ms"] or 5000))),
            section="opening_hook",
            language=language,
            script_style=script_style,
            narration_text=hook_txt,
            tts_text=hook_txt,
            character_ids=list(scoped[0].get("participants") or []),
            story_event_ids=[scoped[0]["event_id"]],
            evidence_ids=list(scoped[0].get("evidence_ids") or [])[:2],
            story_function="opening_hook",
            hook_type="curiosity",
            quality_status=ReviewStatus.PENDING_REVIEW.value,
        ))

    prev_texts: List[str] = []
    total = max(1, len(scoped))
    for i, ev in enumerate(scoped):
        txt = str(ev.get("summary") or "").strip()
        if not txt:
            continue
        if ev.get("is_flashback") and not any(w in txt.lower() for w in ("earlier", "ago", "past", "months", "years", "before", "flashback")):
            txt = f"Earlier in the story, {txt[0].lower() + txt[1:]}"
        ret = score_segment_retention(txt, prev_texts, i, total, is_flashback=bool(ev.get("is_flashback")))
        # Skip ultra-redundant non-revelation duplicates automatically
        if ret.redundancy >= 0.78 and ev.get("story_function") not in ("revelation", "climax_or_cliffhanger"):
            continue
        segs.append(NarrationSegment(
            segment_id=f"full_recap::{manifest.movie_id}_{len(segs) + 1:03d}",
            movie_id=manifest.movie_id,
            mode="full_recap",
            segment_index=len(segs) + 1,
            start_ms=int(ev["start_ms"]),
            end_ms=int(ev["end_ms"]),
            section=_assign_recap_section(i, total, str(ev.get("event_type") or ""), bool(ev.get("is_flashback"))),
            language=language,
            script_style=script_style,
            narration_text=txt,
            tts_text=txt,
            character_ids=list(ev.get("participants") or []),
            story_event_ids=[ev["event_id"]],
            evidence_ids=list(ev.get("evidence_ids") or []),
            story_function=str(ev.get("story_function") or "progression"),
            hook_type=ret.hook_type,
            retention=ret,
            quality_status=ReviewStatus.PENDING_REVIEW.value,
        ))
        prev_texts.append(txt)

    if scoped:
        cta_txt = (
            "Subscribe now with the bell icon to see what happens next in Part 2."
            if spoiler_policy == "part1"
            else f"That wraps up the complete story of {manifest.title}. Subscribe for more recaps."
        )
        segs.append(NarrationSegment(
            segment_id=f"full_recap::{manifest.movie_id}_cta",
            movie_id=manifest.movie_id,
            mode="full_recap",
            segment_index=len(segs) + 1,
            start_ms=int(scoped[-1]["end_ms"]),
            end_ms=int(scoped[-1]["end_ms"]) + 3000,
            section="cta",
            language=language,
            script_style=script_style,
            narration_text=cta_txt,
            tts_text=cta_txt,
            character_ids=[],
            story_event_ids=[scoped[-1]["event_id"]],
            evidence_ids=list(scoped[-1].get("evidence_ids") or [])[:1],
            story_function="cta",
            hook_type="none",
            quality_status=ReviewStatus.PENDING_REVIEW.value,
        ))
    return segs


def run_movie_intelligence_pipeline(
    video_path: str,
    title: str = "",
    release_year: str = "",
    industry: str = "",
    subtitle_path: Optional[str] = None,
    language: str = "en",
    script_style: str = "native",
    spoiler_policy: str = "part1",
    use_external_story: bool = True,
    enable_vlm: bool = True,
    max_shots: int = 60,
    rerun_from: Optional[str] = None,
    db_path: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Executes or resumes the full 8-stage Movie Intelligence pipeline."""
    store = MovieMemoryStore(db_path=db_path)
    try:
        if progress_cb:
            progress_cb(5, "Stage 0: Ingesting source video immutably...")
        manifest = ingest_movie(
            store=store,
            video_path=video_path,
            title=title,
            release_year=release_year,
            industry=industry,
            subtitle_path=subtitle_path,
            extract_audio=True,
        )
        movie_id = manifest.movie_id

        # Optional selective rerun from a specific stage without re-extracting video
        if rerun_from:
            stage_vals = [s.value for s in PIPELINE_STAGE_ORDER]
            if rerun_from in stage_vals:
                pos = stage_vals.index(rerun_from)
                store.invalidate_from_stage(movie_id, stage_vals[pos:])

        done = store.get_completed_stages(movie_id)

        # Stage 1: Visual Perception
        if PipelineStage.VISUAL_ANALYSIS_COMPLETE.value not in done:
            run_visual_perception(store, manifest, max_shots=max_shots, enable_vlm=enable_vlm, progress_cb=progress_cb)

        # Stage 2: Audio Intelligence
        if PipelineStage.AUDIO_ANALYSIS_COMPLETE.value not in done:
            run_audio_intelligence(store, manifest, language=language, progress_cb=progress_cb)

        # External metadata hint via headless Chromium + Wikipedia/IMDb (tagged external_metadata; never overrides footage)
        external_story_info: Optional[Dict[str, Any]] = None
        if use_external_story and manifest.title:
            try:
                from .browser_intel import gather_movie_context_online
                external_story_info = gather_movie_context_online(
                    manifest.title,
                    manifest.release_year,
                    manifest.industry or "Tollywood (Telugu)",
                    use_headless_browser=True,
                )
            except Exception:
                external_story_info = None

        # Stage 3: Character Intelligence
        if PipelineStage.CHARACTER_REGISTRY_READY.value not in done:
            run_character_intelligence(store, manifest, external_story_info=external_story_info, progress_cb=progress_cb)

        # Stage 4: Event Extraction
        if PipelineStage.EVENT_TIMELINE_READY.value not in done:
            run_event_extraction(store, manifest, external_story_info=external_story_info, progress_cb=progress_cb)

        # Stage 5: Story Intelligence Graph & Dual Timeline
        if PipelineStage.STORY_GRAPH_READY.value not in done:
            run_story_intelligence(store, manifest, progress_cb=progress_cb)

        events_playback = store.get_events(movie_id, order_by="playback")
        characters = store.get_characters(movie_id)
        evidence = store.get_evidence(movie_id)

        # Stage 6A & 6B: Narration Generation (Scene-by-Scene + Full Recap)
        if progress_cb:
            progress_cb(84, "Generating Scene-by-Scene & Continuous Recap narrations...")
        scene_segs = _build_scene_narrations(manifest, events_playback, language=language, script_style=script_style)
        recap_segs = _build_full_recap_narrations(
            manifest, events_playback, language=language, script_style=script_style, spoiler_policy=spoiler_policy
        )
        store.record_stage_checkpoint(movie_id, PipelineStage.SCENE_NARRATION_READY.value, "completed", {"segments": len(scene_segs)})
        store.record_stage_checkpoint(movie_id, PipelineStage.FULL_RECAP_READY.value, "completed", {"segments": len(recap_segs)})

        # Stage 7: Multi-Pass Factual Validation & Quality Scoring
        if progress_cb:
            progress_cb(92, "Running claim-level provenance & hard rejection validation...")
        scene_segs, eval_scene = validate_narrations(movie_id, "scene_by_scene", scene_segs, events_playback, characters, evidence)
        recap_segs, eval_recap = validate_narrations(movie_id, "full_recap", recap_segs, events_playback, characters, evidence)

        store.save_narrations(movie_id, "scene_by_scene", scene_segs)
        store.save_narrations(movie_id, "full_recap", recap_segs)
        store.save_evaluation(eval_scene)
        store.save_evaluation(eval_recap)

        final_stage = (
            PipelineStage.FAILED_REVIEW.value
            if (eval_scene.hard_rejected or eval_recap.hard_rejected)
            else PipelineStage.APPROVED.value
        )
        store.record_stage_checkpoint(movie_id, PipelineStage.FACTUAL_VALIDATION.value, "completed", {
            "scene_hard_rejected": eval_scene.hard_rejected,
            "recap_hard_rejected": eval_recap.hard_rejected,
        })
        store.record_stage_checkpoint(movie_id, PipelineStage.QUALITY_EVALUATION.value, "completed", {
            "scene_score": eval_scene.total_score,
            "recap_score": eval_recap.total_score,
        })
        store.set_movie_status(movie_id, final_stage)

        if progress_cb:
            progress_cb(100, f"Movie Intelligence ready ({len(events_playback)} events, score {eval_recap.total_score}/100)")
        return store.export_workspace(movie_id)
    finally:
        store.close()
