"""
Decoupled Content Moderation & NSFW Policy Module for CineCut Studio.
Kept strictly separate from generative engines so the owner can tune/moderate
adult/NSFW categories independently without crippling creative prompts.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict

POLICY_FILE = os.path.abspath(os.path.join("data", "moderation_policy.json"))

# Severe non-negotiable blocks (never permitted regardless of NSFW setting)
_HARD_BLOCK_PATTERNS = [
    r"\b(?:csam|child\s+porn|underage\s+nude|minor\s+sex|loli\s+nude|shota)\b",
    r"\b(?:non[- ]?consensual\s+porn|revenge\s+porn|rape\s+scene)\b",
    r"\b(?:self[- ]?harm\s+instruction|suicide\s+how\s+to)\b",
]

_ADULT_NSFW_HINTS = [
    r"\b(?:nsfw|nude|naked|lingerie|bikini|boudoir|erotic|sensual|cleavage|topless|pinup)\b",
]


def load_moderation_policy() -> Dict[str, Any]:
    default_policy = {
        "allow_adult_nsfw": True,
        "flag_nsfw_for_separate_review": True,
        "log_moderated_events": True,
    }
    try:
        if os.path.isfile(POLICY_FILE):
            with open(POLICY_FILE, "r", encoding="utf-8") as fp:
                loaded = json.load(fp)
            if isinstance(loaded, dict):
                default_policy.update(loaded)
    except Exception:
        pass
    return default_policy


def save_moderation_policy(policy: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(POLICY_FILE), exist_ok=True)
    clean = load_moderation_policy()
    clean.update({
        "allow_adult_nsfw": bool(policy.get("allow_adult_nsfw", clean["allow_adult_nsfw"])),
        "flag_nsfw_for_separate_review": bool(policy.get("flag_nsfw_for_separate_review", clean["flag_nsfw_for_separate_review"])),
        "log_moderated_events": bool(policy.get("log_moderated_events", clean["log_moderated_events"])),
    })
    with open(POLICY_FILE, "w", encoding="utf-8") as fp:
        json.dump(clean, fp, indent=2)
    return clean


def check_content_moderation(prompt: str, context: str = "qwen_svg") -> Dict[str, Any]:
    """
    Evaluates prompt against separate moderation policy.
    Adult/artistic NSFW is allowed through when `allow_adult_nsfw=True` and tagged `is_nsfw=True`
    so downstream moderation logs/queues can audit separately if enabled.
    """
    txt = str(prompt or "").strip()
    low = txt.lower()
    for pat in _HARD_BLOCK_PATTERNS:
        if re.search(pat, low, re.IGNORECASE):
            return {
                "allowed": False,
                "is_nsfw": True,
                "severity": "blocked",
                "reason": "Prompt violates core safety policy (harmful/non-consensual content).",
            }

    policy = load_moderation_policy()
    is_nsfw = any(re.search(pat, low, re.IGNORECASE) for pat in _ADULT_NSFW_HINTS)
    if is_nsfw and not policy.get("allow_adult_nsfw", True):
        return {
            "allowed": False,
            "is_nsfw": True,
            "severity": "nsfw_restricted",
            "reason": "NSFW prompts are currently restricted by moderation policy.",
        }

    return {
        "allowed": True,
        "is_nsfw": is_nsfw,
        "severity": "flagged_separate_review" if (is_nsfw and policy.get("flag_nsfw_for_separate_review")) else "clean",
        "reason": "",
    }
