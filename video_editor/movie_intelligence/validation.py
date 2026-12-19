"""
Stage 7 — Multi-Pass Factual Validation & Quality Scoring Gate.

Implements:
1. Claim extraction per narration segment
2. Evidence matching against SQLite evidence/event records
3. Character identity, gender, and relationship consistency checks
4. Timeline / flashback checks
5. **Hard rejection rules** (override total score!)
6. 100-point weighted quality rubric:
   - visual_event_accuracy: 20
   - character_accuracy: 15
   - story_continuity: 15
   - claim_factual_support: 15
   - audience_engagement: 15
   - natural_narration: 10
   - timing_pacing: 5
   - redundancy: 5
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from .schemas import (
    QUALITY_RUBRIC_WEIGHTS,
    ClaimCheck,
    ClaimStatus,
    EvaluationReport,
    NarrationSegment,
    ReviewStatus,
)

_INVENTED_TROPES_RE = re.compile(
    r"\b(?:secret agent|flying object|undercover spy|alien invasion|mysterious shadow figure|pushes the plan forward)\b",
    re.IGNORECASE,
)


def extract_claims(segment: NarrationSegment) -> List[str]:
    """Splits a narration segment into independently verifiable atomic claim clauses."""
    txt = re.sub(r"\s+", " ", (segment.narration_text or "")).strip()
    if not txt:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|;\s+|,\s+(?=(?:and|but|while|who)\b)", txt) if p.strip()]
    return [p for p in parts if len(p.split()) >= 4][:6] or [txt]


def _content_tokens(text: str) -> set[str]:
    stop = {"the", "a", "an", "to", "in", "on", "at", "of", "for", "and", "or", "but", "with", "that", "this", "his", "her", "their", "was", "were", "are", "who", "from", "into"}
    # Python's Unicode-aware \w preserves Telugu and other Indic words. Keep
    # short tokens too: many names and postpositions are meaningful there.
    return {w for w in re.findall(r"[^\W\d_]{2,}|\d+", (text or "").lower(), flags=re.UNICODE) if w not in stop}


def validate_narrations(
    movie_id: str,
    mode: str,
    segments: List[NarrationSegment],
    events: List[Dict[str, Any]],
    characters: List[Dict[str, Any]],
    evidence: List[Dict[str, Any]],
) -> Tuple[List[NarrationSegment], EvaluationReport]:
    """Runs claim-level provenance checks, hard rejections, and 100-pt rubric scoring."""
    ev_by_id = {e["event_id"]: e for e in events}
    evd_by_id = {r["evidence_id"]: r for r in evidence}
    known_chars = {c["display_name"].lower(): c for c in characters if c.get("identity_status") != "unknown"}

    supported_n = 0
    inferred_n = 0
    unsupported_n = 0
    contradicted_n = 0
    hard_reasons: List[str] = []

    char_violations = 0
    vis_hits = 0
    ret_sum = 0.0
    red_sum = 0.0
    timing_ok = 0
    timestamp_errors: List[float] = []

    for seg in segments:
        seg_rejects: List[str] = []
        raw_claims = extract_claims(seg)
        linked_events = [ev_by_id[eid] for eid in seg.story_event_ids if eid in ev_by_id]
        if linked_events:
            timestamp_errors.append(float(min(abs(seg.start_ms - int(e["start_ms"])) for e in linked_events)))
        corpus_parts = []
        for le in linked_events:
            corpus_parts.extend([le.get("summary", ""), le.get("dialogue_fact", ""), le.get("visual_observation", "")])
        for evd_id in seg.evidence_ids:
            if evd_id in evd_by_id:
                corpus_parts.append(evd_by_id[evd_id].get("description", ""))
        corpus_text = " ".join(corpus_parts)
        corpus_low = corpus_text.lower()
        corpus_toks = _content_tokens(corpus_text)

        # Hard Check 1: Invented generic filler / hallucinated roles not present in evidence
        m_inv = _INVENTED_TROPES_RE.search(seg.narration_text or "")
        if m_inv and m_inv.group(0).lower() not in corpus_low:
            seg_rejects.append(f"Invented/ungrounded trope '{m_inv.group(0)}' not supported by evidence")
            contradicted_n += 1

        # Hard Check 2: Character identity / wrong gender check against registry
        seg_low = (seg.narration_text or "").lower()
        for cname_low, crecord in known_chars.items():
            if len(cname_low) >= 4 and re.search(rf"\b{re.escape(cname_low)}\b", seg_low):
                if crecord.get("gender") == "female" and re.search(rf"\b{re.escape(cname_low)}\b[^.,;]{0,20}\b(?:his own|himself)\b", seg_low):
                    seg_rejects.append(f"Gender mismatch for '{crecord['display_name']}' (female referenced as male)")
                    char_violations += 1
                if crecord.get("gender") == "male" and re.search(rf"\b{re.escape(cname_low)}\b[^.,;]{0,20}\b(?:her own|herself)\b", seg_low):
                    seg_rejects.append(f"Gender mismatch for '{crecord['display_name']}' (male referenced as female)")
                    char_violations += 1

        # Hard Check 3: Flashback event narrated as happening "now" without past/flashback marker
        if any(le.get("is_flashback") for le in linked_events):
            if seg.section not in ("opening_hook", "cta") and not re.search(
                r"\b(?:earlier|ago|past|back then|before|months|years|previously|flashback|had)\b", seg_low
            ):
                seg_rejects.append("Flashback event lacks temporal marker (risk of confusing with present timeline)")

        # Atomic Claim Checks
        seg_claims: List[ClaimCheck] = []
        for ci, ctxt in enumerate(raw_claims, 1):
            c_toks = _content_tokens(ctxt)
            if seg.section in ("opening_hook", "cta"):
                status = ClaimStatus.INFERRED.value
                matched_evs = [eid for eid in seg.evidence_ids if eid in evd_by_id][:2]
                inferred_n += 1
            elif not corpus_toks or not c_toks:
                status = ClaimStatus.UNSUPPORTED.value
                matched_evs = []
                unsupported_n += 1
            else:
                ov_ratio = len(c_toks & corpus_toks) / float(max(1, len(c_toks)))
                if ov_ratio >= 0.45:
                    status = ClaimStatus.SUPPORTED.value
                    # Link only evidence that actually contains this claim's
                    # terms, never arbitrary segment evidence IDs.
                    matched_evs = [eid for eid in seg.evidence_ids if eid in evd_by_id and c_toks & _content_tokens(evd_by_id[eid].get("description", ""))][:3]
                    if not matched_evs:
                        status = ClaimStatus.UNSUPPORTED.value
                        unsupported_n += 1
                        supported_n -= 1
                    supported_n += 1
                elif ov_ratio >= 0.22:
                    status = ClaimStatus.INFERRED.value
                    matched_evs = [eid for eid in seg.evidence_ids if eid in evd_by_id and c_toks & _content_tokens(evd_by_id[eid].get("description", ""))][:2]
                    inferred_n += 1
                else:
                    status = ClaimStatus.UNSUPPORTED.value
                    matched_evs = []
                    unsupported_n += 1

            seg_claims.append(ClaimCheck(
                claim_id=f"{seg.segment_id}_clm_{ci}",
                narration_id=seg.segment_id,
                movie_id=movie_id,
                claim_text=ctxt,
                claim_type="event",
                status=status,
                evidence_ids=matched_evs,
                notes="" if status == ClaimStatus.SUPPORTED.value else "Review against proof frame & dialogue",
            ))
        seg.claims = seg_claims
        seg.rejection_reasons = seg_rejects
        if seg_rejects:
            seg.quality_status = ReviewStatus.REJECTED.value
            hard_reasons.extend([f"{seg.segment_id}: {r}" for r in seg_rejects])
        else:
            if any(c.status == ClaimStatus.UNSUPPORTED.value for c in seg_claims) and seg.section not in ("opening_hook", "cta"):
                seg.quality_status = ReviewStatus.PENDING_REVIEW.value
                hard_reasons.append(f"{seg.segment_id}: contains unsupported factual claim")
            else:
                seg.quality_status = ReviewStatus.APPROVED.value
                vis_hits += 1

        if seg.retention:
            ret_sum += float(seg.retention.overall)
            red_sum += float(seg.retention.redundancy)
        dur_s = max(0.0, (seg.end_ms - seg.start_ms) / 1000.0)
        if 1.0 <= dur_s <= 45.0 or seg.section in ("opening_hook", "cta"):
            timing_ok += 1

    n_seg = max(1, len(segments))
    n_claims = max(1, supported_n + inferred_n + unsupported_n + contradicted_n)
    support_ratio = (supported_n + inferred_n * 0.65) / float(n_claims)

    scores = {
        "visual_event_accuracy": round(QUALITY_RUBRIC_WEIGHTS["visual_event_accuracy"] * (vis_hits / float(n_seg)), 2),
        "character_accuracy": round(QUALITY_RUBRIC_WEIGHTS["character_accuracy"] * max(0.0, 1.0 - char_violations * 0.3), 2),
        "story_continuity": round(QUALITY_RUBRIC_WEIGHTS["story_continuity"] * (0.92 if not any("Flashback" in r for r in hard_reasons) else 0.55), 2),
        "claim_factual_support": round(QUALITY_RUBRIC_WEIGHTS["claim_factual_support"] * support_ratio, 2),
        "audience_engagement": round(QUALITY_RUBRIC_WEIGHTS["audience_engagement"] * min(1.0, (ret_sum / float(n_seg)) * 1.25), 2),
        "natural_narration": round(QUALITY_RUBRIC_WEIGHTS["natural_narration"] * max(0.0, 1.0 - unsupported_n / float(n_claims)), 2),
        "timing_pacing": round(QUALITY_RUBRIC_WEIGHTS["timing_pacing"] * (timing_ok / float(n_seg)), 2),
        "redundancy": round(QUALITY_RUBRIC_WEIGHTS["redundancy"] * max(0.0, 1.0 - (red_sum / float(n_seg))), 2),
    }
    total_score = round(sum(scores.values()), 2)
    report = EvaluationReport(
        eval_id=f"{movie_id}_eval_{mode}",
        movie_id=movie_id,
        mode=mode,
        scores=scores,
        total_score=total_score,
        hard_rejected=bool(hard_reasons),
        hard_rejection_reasons=hard_reasons[:25],
        supported_claims=supported_n,
        inferred_claims=inferred_n,
        unsupported_claims=unsupported_n,
        contradicted_claims=contradicted_n,
        timestamp_error_ms=round(sum(timestamp_errors) / float(max(1, len(timestamp_errors))), 1),
        notes="Hard rejection rules override rubric score." if hard_reasons else "All hard accuracy rules passed.",
    )
    return segments, report
