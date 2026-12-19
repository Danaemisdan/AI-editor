"""
Stage 6 — Dedicated Retention & Pacing Intelligence Evaluator.

Scores each scene independently from the narration writer across curiosity, stakes,
revelation, emotion, momentum, continuity, payoff, and redundancy, and classifies
spoiler-safe narrative section boundaries.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .schemas import RetentionScore

_CURIOSITY_W = ("secret", "mystery", "unknown", "discovers", "learns", "hidden", "truth", "real target", "who", "why", "unfolds")
_STAKES_W = ("kill", "murder", "assassination", "divorce", "imprisoned", "threat", "blackmail", "revenge", "danger", "escape", "attack")
_REV_W = ("revealed", "real target", "discovers", "concludes", "true identity", "actually", "exposes", "confesses")
_EMOTION_W = ("love", "marry", "reunite", "family", "children", "forgiveness", "shock", "longs", "betray", "friend", "parents")


def _tok_set(text: str) -> set[str]:
    stop = {"the", "a", "an", "to", "in", "on", "at", "of", "for", "and", "or", "but", "is", "was", "his", "her", "their", "with", "that", "this"}
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in stop}


def score_segment_retention(
    text: str,
    prev_texts: List[str],
    index: int,
    total: int,
    is_flashback: bool = False,
) -> RetentionScore:
    low = (text or "").lower()
    curiosity = min(1.0, 0.25 + 0.25 * sum(1 for w in _CURIOSITY_W if w in low))
    stakes = min(1.0, 0.20 + 0.22 * sum(1 for w in _STAKES_W if w in low))
    revelation = min(1.0, 0.15 + 0.30 * sum(1 for w in _REV_W if w in low))
    emotion = min(1.0, 0.20 + 0.25 * sum(1 for w in _EMOTION_W if w in low))
    momentum = 0.85 if any(w in low for w in ("immediately", "meanwhile", "then", "later", "enters", "arrives", "seizing", "attacks", "intervenes")) else 0.58
    continuity = 0.88 if index == 0 or any(w in low for w in ("however", "despite", "following", "after", "while", "later", "meanwhile", "because")) else 0.65
    payoff = 0.88 if (index >= max(1, total - 2) or any(w in low for w in ("foiled", "killed", "reconcile", "forgiveness", "reunion", "exposed"))) else 0.35

    cur_toks = _tok_set(text)
    max_ov = 0.0
    for p in prev_texts[-6:]:
        pt = _tok_set(p)
        if cur_toks and pt:
            ov = len(cur_toks & pt) / float(max(1, len(cur_toks | pt)))
            if ov > max_ov:
                max_ov = ov
    redundancy = round(min(1.0, max_ov), 3)

    if revelation >= 0.70:
        hook_type = "twist"
    elif stakes >= 0.72:
        hook_type = "stakes"
    elif curiosity >= 0.68:
        hook_type = "curiosity"
    elif emotion >= 0.68:
        hook_type = "emotional"
    elif is_flashback:
        hook_type = "curiosity"
    else:
        hook_type = "none"

    overall = (
        curiosity * 0.18
        + stakes * 0.18
        + revelation * 0.16
        + emotion * 0.14
        + momentum * 0.12
        + continuity * 0.12
        + payoff * 0.10
        - redundancy * 0.28
    )
    return RetentionScore(
        curiosity=round(curiosity, 2),
        stakes=round(stakes, 2),
        revelation=round(revelation, 2),
        emotion=round(emotion, 2),
        momentum=round(momentum, 2),
        continuity=round(continuity, 2),
        payoff=round(payoff, 2),
        redundancy=redundancy,
        overall=round(max(0.0, min(1.0, overall)), 3),
        hook_type=hook_type,
    )
