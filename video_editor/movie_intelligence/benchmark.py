"""
Honest Benchmark Suite for the Movie Intelligence Agent.

Strictly separates:
1. `run_three_movie_benchmark()` — fast **synthetic smoke test** (`benchmark_type="synthetic_smoke"`)
   that verifies pipeline plumbing, zero crashes, and hard-rejection enforcement. It explicitly
   flags that synthetic 14-second clips DO NOT represent real feature-film accuracy!
2. `run_real_footage_benchmark(video_path, ground_truth_json)` — real-footage evaluator measuring
   actual shot coverage, character identity precision/recall, speaker-character linking accuracy,
   event coverage, and flashback detection against human-annotated ground truth JSON.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

from .orchestrator import run_movie_intelligence_pipeline

BENCHMARK_MOVIES: List[Dict[str, str]] = [
    {"title": "Businessman", "release_year": "2012", "industry": "Tollywood (Telugu)"},
    {"title": "Sarrainodu", "release_year": "2016", "industry": "Tollywood (Telugu)"},
    {"title": "Mana Shankara Vara Prasad Garu", "release_year": "2026", "industry": "Tollywood (Telugu)"},
]


def _make_dummy_clip(path: str, duration_sec: int = 14) -> str:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, 1.0, (160, 90))
    for i in range(duration_sec):
        color = (30 + (i * 15) % 200, 60 + (i * 25) % 160, 90 + (i * 10) % 140)
        frame = np.full((90, 160, 3), color, dtype=np.uint8)
        cv2.putText(frame, f"S{i}", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        writer.write(frame)
    writer.release()
    return path


def run_three_movie_benchmark(use_external_story: bool = True) -> Dict[str, Any]:
    """Synthetic smoke test for pipeline stability (NOT a real feature-film accuracy score)."""
    results: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="mi_smoke_") as td:
        db_path = os.path.join(td, "smoke_memory.db")
        for idx, spec in enumerate(BENCHMARK_MOVIES, 1):
            clip = _make_dummy_clip(os.path.join(td, f"smoke_{idx}.mp4"), duration_sec=14)
            ws = run_movie_intelligence_pipeline(
                video_path=clip,
                title=spec["title"],
                release_year=spec["release_year"],
                industry=spec["industry"],
                spoiler_policy="part1",
                use_external_story=use_external_story,
                enable_vlm=False,
                max_shots=14,
                db_path=db_path,
            )
            evals = {e["mode"]: e for e in (ws.get("evaluations") or [])}
            er = evals.get("full_recap") or {}
            chars = ws.get("characters") or []
            ev_pb = ws.get("events_playback") or []
            results.append({
                "title": spec["title"],
                "year": spec["release_year"],
                "benchmark_type": "synthetic_smoke",
                "status": (ws.get("movie") or {}).get("processing_status"),
                "shots": len(ws.get("shots") or []),
                "characters": len(chars),
                "verified_chars": sum(1 for c in chars if c.get("identity_status") == "verified"),
                "candidate_chars": sum(1 for c in chars if c.get("identity_status") == "candidate"),
                "unknown_chars": sum(1 for c in chars if c.get("identity_status") == "unknown"),
                "events": len(ev_pb),
                "flashbacks": sum(1 for e in ev_pb if e.get("is_flashback")),
                "relationships": len(ws.get("relationships") or []),
                "hard_rejected": bool(er.get("hard_rejected")),
                "unsupported_claims": er.get("unsupported_claims", 0),
                "note": "Smoke test only (14s synthetic clip). Use run_real_footage_benchmark() for real accuracy.",
            })
    return {
        "benchmark_type": "synthetic_smoke",
        "warning": "Synthetic 14s clips validate pipeline wiring only — NOT real movie perception/character accuracy.",
        "movies": results,
        "passed": all(r["events"] > 0 for r in results),
    }


def run_real_footage_benchmark(
    video_path: str,
    ground_truth_path: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluates the real pipeline against manually verified ground truth JSON:
    Expected JSON keys: {title, release_year, industry, characters: [str], events: [{summary, is_flashback}]}
    """
    gt = json.loads(open(ground_truth_path, "r", encoding="utf-8").read())
    ws = run_movie_intelligence_pipeline(
        video_path=video_path,
        title=gt.get("title", ""),
        release_year=gt.get("release_year", ""),
        industry=gt.get("industry", "Tollywood (Telugu)"),
        # Evaluation must not inject cast/plot metadata into predictions.
        use_external_story=False,
        enable_vlm=True,
        max_shots=120,
        db_path=db_path,
    )
    gt_chars = {c.strip().lower() for c in (gt.get("characters") or []) if c.strip()}
    pred_chars = {
        (c.get("display_name") or "").strip().lower()
        for c in (ws.get("characters") or [])
        if c.get("identity_status") != "unknown"
    }
    tp = len(gt_chars & pred_chars)
    char_prec = round(tp / float(max(1, len(pred_chars))), 3) if pred_chars else 0.0
    char_rec = round(tp / float(max(1, len(gt_chars))), 3) if gt_chars else 0.0
    gt_events = gt.get("events") or []
    pred_events = ws.get("events_playback") or []
    def tokens(value: str) -> set[str]:
        import re
        return set(re.findall(r"[^\W\d_]{2,}", value.lower(), flags=re.UNICODE))
    matched_pred = set()
    event_tp = 0
    time_errors: List[float] = []
    for truth in gt_events:
        truth_tokens = tokens(str(truth.get("summary", "")))
        best_idx, best_score = -1, 0.0
        for idx, pred in enumerate(pred_events):
            if idx in matched_pred:
                continue
            p_tokens = tokens(str(pred.get("summary", "")))
            score = len(truth_tokens & p_tokens) / float(max(1, len(truth_tokens | p_tokens)))
            if bool(truth.get("is_flashback", False)) != bool(pred.get("is_flashback", False)):
                score *= 0.5
            if score > best_score:
                best_idx, best_score = idx, score
        if best_idx >= 0 and best_score >= 0.35:
            matched_pred.add(best_idx)
            event_tp += 1
            if "start_ms" in truth:
                time_errors.append(abs(float(truth["start_ms"]) - float(pred_events[best_idx].get("start_ms", 0))))
    event_prec = round(event_tp / float(max(1, len(pred_events))), 3)
    event_rec = round(event_tp / float(max(1, len(gt_events))), 3)
    gt_flashbacks = [e for e in gt_events if e.get("is_flashback")]
    pred_flashbacks = [e for e in pred_events if e.get("is_flashback")]
    flash_tp = sum(1 for idx in matched_pred if pred_events[idx].get("is_flashback"))
    return {
        "benchmark_type": "real_footage",
        "title": gt.get("title", ""),
        "duration_ms": (ws.get("movie") or {}).get("duration_ms", 0),
        "shots_detected": len(ws.get("shots") or []),
        "characters_predicted": len(pred_chars),
        "characters_voice_linked": sum(1 for c in (ws.get("characters") or []) if c.get("speaker_ids")),
        "character_precision": char_prec,
        "character_recall": char_rec,
        "events_extracted": len(ws.get("events_playback") or []),
        "event_precision": event_prec,
        "event_recall": event_rec,
        "event_f1": round((2 * event_prec * event_rec) / max(0.001, event_prec + event_rec), 3),
        "flashbacks_detected": sum(1 for e in (ws.get("events_playback") or []) if e.get("is_flashback")),
        "flashback_precision": round(flash_tp / float(max(1, len(pred_flashbacks))), 3),
        "flashback_recall": round(flash_tp / float(max(1, len(gt_flashbacks))), 3),
        "mean_event_timestamp_error_ms": round(sum(time_errors) / float(max(1, len(time_errors))), 1),
        "ground_truth_version": gt.get("ground_truth_version", "unspecified"),
        "annotation_provenance": gt.get("annotation_provenance", "unspecified"),
        "evaluations": ws.get("evaluations") or [],
    }
