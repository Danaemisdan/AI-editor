"""
Troll & Reaction Clip Library
Maintains a persistent catalog of uploaded or YouTube-clipped troll / meme reaction videos
plus starter reaction stingers, tagged by emotion, reaction beat, and language (EN/TE/HI/TA).
Used automatically by the Movie Review + Trolls template engine to drop matching troll cuts
at roast, shock, logic-fail, boring, and hype moments.
"""

import json
import logging
import os
import re
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("video_editor.troll_library")

TROLLS_DIR = os.path.abspath(os.path.join("assets", "trolls"))
TROLL_REGISTRY_PATH = os.path.abspath(os.path.join("data", "troll_library.json"))

STARTER_TROLL_ARCHETYPES: List[Dict[str, Any]] = [
    {
        "id": "troll_shocked_what",
        "title": "Shocked Twist Reaction",
        "filename": "starter_shocked_what.mp4",
        "emotion": "shocked",
        "tags": ["shocked", "twist", "what", "unbelievable", "wtf", "surprise", "mindblown", "shook"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "WAIT... WHAT?!",
        "subline": "EVEN THE EDITOR FROZE AT THAT SCENE",
        "accent": "amber",
        "sfx": "vine_boom",
        "is_starter": True,
    },
    {
        "id": "troll_cringe_roast",
        "title": "Cringe & Overacting Alert",
        "filename": "starter_cringe_roast.mp4",
        "emotion": "cringe",
        "tags": ["cringe", "roast", "bad", "flop", "awful", "worst", "pathetic", "overacting", "weak", "disappointed"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "MY EYES!! WHY?!",
        "subline": "ZERO LOGIC DETECTED IN THIS SCENE",
        "accent": "crimson",
        "sfx": "record_scratch",
        "is_starter": True,
    },
    {
        "id": "troll_sleeping_boring",
        "title": "Sleeping Through Slow First Half",
        "filename": "starter_sleeping_boring.mp4",
        "emotion": "boring",
        "tags": ["boring", "slow", "sleep", "dragging", "lag", "dull", "lengthy", "tired", "skip"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "WAKE ME UP LATER",
        "subline": "FIRST HALF PACING TESTED EVERYONE",
        "accent": "cyan",
        "sfx": "whoosh_deep",
        "is_starter": True,
    },
    {
        "id": "troll_logic_missing",
        "title": "Physics & Logic Left The Chat",
        "filename": "starter_logic_missing.mp4",
        "emotion": "logic_fail",
        "tags": ["logic", "physics", "gravity", "impossible", "silly", "stupid", "nonsense", "Plot hole"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "LOGIC LEFT THE CHAT",
        "subline": "NEWTON CHECKED OUT OF THIS SEQUENCE",
        "accent": "crimson",
        "sfx": "vine_boom",
        "is_starter": True,
    },
    {
        "id": "troll_mass_hype",
        "title": "Theatre Eruption / Goosebumps",
        "filename": "starter_mass_hype.mp4",
        "emotion": "mass_hype",
        "tags": ["mass", "fire", "goosebumps", "peak", "blockbuster", "bgm", "elevation", "epic", "amazing", "masterpiece"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "PURE THEATRE MADNESS",
        "subline": "THEATRE SOUND SYSTEM SURVIVED THIS ELEVATION",
        "accent": "emerald",
        "sfx": "bass_drop",
        "is_starter": True,
    },
    {
        "id": "troll_laughing_hard",
        "title": "Comedy Gold / Laughing Fit",
        "filename": "starter_laughing_hard.mp4",
        "emotion": "laugh",
        "tags": ["laugh", "funny", "comedy", "hilarious", "joke", "punch", "meme", "smile"],
        "language": "all",
        "insertion_style": "full_cut",
        "duration": 1.6,
        "headline": "WAIT FOR THE PUNCHLINE",
        "subline": "UNINTENTIONAL COMEDY HIT HARDER",
        "accent": "amber",
        "sfx": "pop_click",
        "is_starter": True,
    },
]


def _get_media_duration(path: str, fallback: float = 2.0) -> float:
    from video_editor.runtime_paths import probe_duration
    val = probe_duration(path, fallback=fallback)
    return round(max(0.4, val), 2) if val > 0.0 else fallback


def _render_starter_stinger_clip(spec: Dict[str, Any], out_path: str) -> str:
    """Renders a sleek vertical reaction stinger card using Playwright+FFmpeg only if asset file does not exist yet."""
    if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
        return out_path
    from video_editor.title_credits_renderer import render_title_card_mp4
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    cfg = {
        "eyebrow": f"REACTION CUT // {spec['emotion'].upper()}",
        "headline": spec["headline"],
        "accent_word": spec["headline"].split()[-1],
        "subtitle": spec["subline"],
        "footer_tag": "TROLL LIBRARY STINGER",
        "accent": spec.get("accent", "amber"),
        "aspect_ratio": "9:16",
    }
    return render_title_card_mp4(cfg, out_path, duration=float(spec.get("duration", 1.6)), fps=30)


def _ensure_registry() -> List[Dict[str, Any]]:
    os.makedirs(TROLLS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(TROLL_REGISTRY_PATH), exist_ok=True)
    if not os.path.exists(TROLL_REGISTRY_PATH):
        items = []
        for s in STARTER_TROLL_ARCHETYPES:
            entry = {
                "id": s["id"],
                "title": s["title"],
                "filename": s["filename"],
                "url": f"/trolls/{s['filename']}",
                "emotion": s["emotion"],
                "tags": list(s["tags"]),
                "language": s["language"],
                "insertion_style": s["insertion_style"],
                "duration": s["duration"],
                "sfx": s.get("sfx", "vine_boom"),
                "headline": s["headline"],
                "subline": s["subline"],
                "accent": s["accent"],
                "is_starter": True,
                "created_at": int(time.time()),
            }
            items.append(entry)
        with open(TROLL_REGISTRY_PATH, "w", encoding="utf-8") as fp:
            json.dump(items, fp, indent=2, ensure_ascii=False)
        return items

    try:
        with open(TROLL_REGISTRY_PATH, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if isinstance(data, list):
            return data
    except Exception as exc:
        logger.warning("Failed reading troll_library.json (%s)", exc)
    return []


def _save_registry(items: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(TROLL_REGISTRY_PATH), exist_ok=True)
    with open(TROLL_REGISTRY_PATH, "w", encoding="utf-8") as fp:
        json.dump(items, fp, indent=2, ensure_ascii=False)


def list_trolls(
    emotion: Optional[str] = None,
    language: Optional[str] = None,
    q: Optional[str] = None,
    include_vault_media: bool = False,
) -> List[Dict[str, Any]]:
    items = _ensure_registry()
    out: List[Dict[str, Any]] = []
    q_low = (q or "").strip().lower()
    emo_low = (emotion or "").strip().lower()
    lang_low = (language or "").strip().lower()

    for it in items:
        if emo_low and emo_low != "all" and str(it.get("emotion", "")).lower() != emo_low:
            continue
        it_lang = str(it.get("language", "all")).lower()
        if lang_low and lang_low != "all" and it_lang not in ("all", lang_low):
            continue
        if q_low:
            hay = " ".join([str(it.get("title", "")), str(it.get("emotion", "")), " ".join(it.get("tags") or [])]).lower()
            if q_low not in hay:
                continue
        item_copy = dict(it)
        fn = item_copy.get("filename", "")
        item_copy["file_ready"] = bool(fn and os.path.exists(os.path.join(TROLLS_DIR, fn)))
        item_copy["source_vault"] = "starter" if item_copy.get("is_starter") else "troll_vault"
        out.append(item_copy)

    if include_vault_media:
        registered_fns = {it.get("filename") for it in items}
        for folder_name, dir_path in (("Media Bin", os.path.abspath("assets/media")), ("Imported / Clips", os.path.abspath("temp"))):
            if not os.path.exists(dir_path):
                continue
            for fn in sorted(os.listdir(dir_path)):
                if fn in registered_fns or fn.startswith(("temp_", "norm_", "conv_", "stitched_", "tpl_", "mrev_")):
                    continue
                if os.path.splitext(fn)[1].lower() not in (".mp4", ".mov", ".mkv", ".webm", ".m4v"):
                    continue
                if q_low and q_low not in fn.lower():
                    continue
                fp = os.path.join(dir_path, fn)
                dur = _get_media_duration(fp, 0.0)
                if dur <= 0.2 or dur > 45.0:
                    continue
                out.append({
                    "id": f"vault_{fn}",
                    "title": os.path.splitext(fn)[0].replace("_", " "),
                    "filename": fn,
                    "url": f"/media/{fn}",
                    "emotion": "laugh",
                    "tags": ["vault_clip"],
                    "language": "all",
                    "insertion_style": "full_cut",
                    "duration": dur,
                    "is_starter": False,
                    "source_vault": folder_name,
                    "can_promote": True,
                })
    return out


def add_uploaded_troll(
    file_bytes: bytes,
    original_filename: str,
    title: str,
    tags: List[str],
    emotion: str = "funny",
    language: str = "all",
    insertion_style: str = "full_cut",
    sfx: str = "vine_boom",
) -> Dict[str, Any]:
    """Saves an uploaded video/meme clip directly into assets/trolls and registers it."""
    items = _ensure_registry()
    ext = os.path.splitext(original_filename or "troll.mp4")[1].lower() or ".mp4"
    if ext not in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".gif"):
        ext = ".mp4"
    slug = re.sub(r"[^a-z0-9]+", "_", (title or "troll").lower()).strip("_")[:28] or "troll"
    tid = f"troll_{uuid.uuid4().hex[:8]}"
    raw_name = f"raw_{tid}{ext}"
    final_name = f"{slug}_{tid}.mp4"
    raw_path = os.path.join(TROLLS_DIR, raw_name)
    final_path = os.path.join(TROLLS_DIR, final_name)

    with open(raw_path, "wb") as fp:
        fp.write(file_bytes)

    # Normalize cleanly into H.264/AAC MP4
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", raw_path,
                "-t", "8.0",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
                final_path,
            ],
            check=True,
        )
        if raw_path != final_path and os.path.exists(raw_path):
            os.remove(raw_path)
    except Exception:
        os.rename(raw_path, final_path)

    dur = _get_media_duration(final_path, 2.0)
    clean_tags = [str(t).strip().lower() for t in tags if str(t).strip()]
    entry = {
        "id": tid,
        "title": (title or "Custom Troll").strip()[:80],
        "filename": final_name,
        "url": f"/trolls/{final_name}",
        "emotion": (emotion or "laugh").strip().lower(),
        "tags": clean_tags or [emotion.lower()],
        "language": (language or "all").strip().lower(),
        "insertion_style": insertion_style if insertion_style in ("full_cut", "pip_corner") else "full_cut",
        "duration": min(6.0, dur),
        "sfx": sfx or "vine_boom",
        "is_starter": False,
        "created_at": int(time.time()),
    }
    items.insert(0, entry)
    _save_registry(items)
    return entry


def import_youtube_troll(
    url_or_query: str,
    title: str,
    tags: List[str],
    emotion: str = "laugh",
    language: str = "all",
    start_sec: float = 0.0,
    duration_sec: float = 2.5,
    insertion_style: str = "full_cut",
) -> Dict[str, Any]:
    """Downloads a short troll/reaction segment via YouTube or Google Drive into the Troll Library."""
    from .media_importer import download_media_from_url

    items = _ensure_registry()
    target = (url_or_query or "").strip()
    if not target:
        raise ValueError("YouTube link, Google Drive link, or search query required")

    tid = f"troll_{uuid.uuid4().hex[:8]}"
    slug = re.sub(r"[^a-z0-9]+", "_", (title or target).lower()).strip("_")[:28] or "troll"
    start_t = max(0.0, float(start_sec or 0.0))
    dur_t = max(1.0, min(8.0, float(duration_sec or 2.5)))

    dl = download_media_from_url(
        url_or_query=target,
        dest_dir=TROLLS_DIR,
        prefix=f"{slug}_{tid}",
        start_sec=start_t,
        duration_sec=dur_t,
        max_height=720,
    )
    final_name = dl["filename"]
    actual_dur = dl["duration"] or dur_t

    clean_tags = [str(t).strip().lower() for t in tags if str(t).strip()]
    entry = {
        "id": tid,
        "title": (title or dl["title"] or target)[:80],
        "filename": final_name,
        "url": f"/trolls/{final_name}",
        "emotion": (emotion or "laugh").strip().lower(),
        "tags": clean_tags or [emotion.lower()],
        "language": (language or "all").strip().lower(),
        "insertion_style": insertion_style if insertion_style in ("full_cut", "pip_corner") else "full_cut",
        "duration": round(actual_dur, 2),
        "sfx": "vine_boom",
        "is_starter": False,
        "created_at": int(time.time()),
    }
    items.insert(0, entry)
    _save_registry(items)
    return entry


def delete_troll(troll_id: str) -> bool:
    items = _ensure_registry()
    remaining = []
    deleted = False
    for it in items:
        if it.get("id") == troll_id:
            deleted = True
            fn = it.get("filename", "")
            if fn:
                fp = os.path.join(TROLLS_DIR, fn)
                if os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
        else:
            remaining.append(it)
    if deleted:
        _save_registry(remaining)
    return deleted


def resolve_troll_video_path(troll_entry: Dict[str, Any]) -> str:
    """Ensures the troll entry has a playable MP4 on disk (renders starter stinger if needed)."""
    fn = str(troll_entry.get("filename") or "")
    target_path = os.path.join(TROLLS_DIR, fn) if fn else ""
    if target_path and os.path.exists(target_path) and os.path.getsize(target_path) > 5000:
        return target_path

    if troll_entry.get("is_starter"):
        spec = {
            "emotion": troll_entry.get("emotion", "shocked"),
            "headline": troll_entry.get("headline", troll_entry.get("title", "REACTION")),
            "subline": troll_entry.get("subline", "MOVIE REVIEW REACTION"),
            "accent": troll_entry.get("accent", "amber"),
            "duration": float(troll_entry.get("duration", 1.6)),
        }
        return _render_starter_stinger_clip(spec, target_path)

    raise FileNotFoundError(f"Troll video file missing on disk: {fn}")


TROLL_ROAST_EMOTIONS = {"cringe", "boring", "logic_fail", "roast", "disappointed"}
EMOTION_RELATIVES = {
    "wholesome": {"mass_hype", "laugh"},
    "mind_blown": {"mass_hype", "shocked"},
    "sad_emotional": {"boring", "wholesome"},
    "confusion": {"shocked", "logic_fail"},
    "sarcasm": {"laugh", "cringe"},
    "relatable": {"laugh", "boring", "sad_emotional"},
    "mass_hype": {"wholesome", "mind_blown", "shocked"},
    "laugh": {"sarcasm", "relatable", "wholesome"},
}


TROLL_TYPE_EMOTION_MAP = {
    "comedy_punch": {"laugh", "sarcasm", "relatable"},
    "sarcasm_roast": {"cringe", "roast", "logic_fail", "sarcasm"},
    "shock_twist": {"shocked", "mind_blown", "confusion"},
    "mass_elevation": {"mass_hype", "wholesome"},
    "sad_irony": {"boring", "sad_emotional", "disappointed"},
}

LANG_DISPLAY_NAMES = {
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
    "ml": "Malayalam",
    "kn": "Kannada",
    "en": "English",
}


def build_troll_search_query(
    query_hint: str = "",
    celeb: str = "",
    movie: str = "",
    era: str = "",
    situation: str = "",
    troll_type: str = "",
    language: str = "all",
) -> str:
    """Builds a crisp targeted YouTube meme/troll clip search query from structured criteria."""
    parts: List[str] = []
    if celeb.strip():
        parts.append(celeb.strip())
    if movie.strip():
        parts.append(movie.strip())
    if query_hint.strip():
        parts.append(query_hint.strip())
    elif situation.strip():
        parts.append(situation.strip()[:70])
    if era.strip() and era.strip().lower() not in ("any", "all"):
        parts.append(era.strip())
    if troll_type.strip() and troll_type.strip().lower() not in ("all", "any"):
        t_clean = troll_type.replace("_", " ").strip()
        parts.append(t_clean)
    lang_k = str(language or "").strip().lower()[:2]
    if lang_k in LANG_DISPLAY_NAMES:
        parts.append(LANG_DISPLAY_NAMES[lang_k])
    parts.append("comedy meme reaction clip")
    return " ".join(p for p in parts if p)[:140].strip()


def ensure_targeted_troll_clip(
    query_hint: str = "",
    emotion: str = "laugh",
    language: str = "all",
    celeb: str = "",
    movie: str = "",
    era: str = "",
    situation: str = "",
    troll_type: str = "",
    duration_sec: float = 2.6,
) -> Optional[Dict[str, Any]]:
    """
    Reuses an existing Troll Vault clip matching celeb/movie/era/dialogue/situation if present,
    or downloads & caches a short targeted YouTube meme clip directly into `assets/trolls/`
    without blocking or raising on offline environments.
    """
    raw_terms = " ".join(x for x in (query_hint, celeb, movie, situation) if x).strip().lower()
    if not raw_terms:
        return None
    items = _ensure_registry()
    lang_l = (language or "all").strip().lower()[:2] if language else "all"
    era_l = (era or "").strip().lower()
    celeb_l = (celeb or "").strip().lower()
    movie_l = (movie or "").strip().lower()

    for it in items:
        if it.get("is_starter"):
            continue
        hay = " ".join([
            str(it.get("title") or ""),
            str(it.get("celeb") or ""),
            str(it.get("movie") or ""),
            str(it.get("era") or ""),
            str(it.get("situation") or ""),
            " ".join(str(t) for t in (it.get("tags") or [])),
        ]).lower()
        toks = list(dict.fromkeys(w for w in re.split(r"[\s,;|]+", raw_terms) if len(w) >= 3))
        if celeb_l and celeb_l not in hay:
            continue
        if movie_l and movie_l not in hay:
            continue
        hits = sum(1 for w in toks if w in hay)
        if celeb_l and celeb_l in hay:
            hits += 2
        if movie_l and movie_l in hay:
            hits += 2
        if era_l and era_l not in ("any", "all") and era_l in hay:
            hits += 1
        fn = str(it.get("filename") or "")
        if hits >= max(2, min(3, len(toks))) and fn and os.path.exists(os.path.join(TROLLS_DIR, fn)):
            return it

    search_q = build_troll_search_query(
        query_hint=query_hint,
        celeb=celeb,
        movie=movie,
        era=era,
        situation=situation,
        troll_type=troll_type,
        language=lang_l if lang_l != "au" else "all",
    )
    if not search_q:
        return None
    title_lbl = " · ".join(x.strip() for x in (celeb, movie, query_hint or situation) if x and x.strip())[:75] or "Targeted Meme"
    tags = [w.lower() for w in re.split(r"[\s,;|]+", " ".join([celeb, movie, era, troll_type, query_hint, situation])) if len(w) >= 2]
    if emotion:
        tags.append(emotion.lower())
    try:
        entry = import_youtube_troll(
            url_or_query=search_q,
            title=title_lbl,
            tags=list(dict.fromkeys(tags))[:16],
            emotion=emotion or "laugh",
            language=lang_l if lang_l not in ("", "auto", "au") else "all",
            start_sec=0.0,
            duration_sec=max(1.5, min(3.5, float(duration_sec or 2.6))),
        )
        items2 = _ensure_registry()
        for row in items2:
            if row.get("id") == entry.get("id"):
                if celeb:
                    row["celeb"] = celeb.strip()
                if movie:
                    row["movie"] = movie.strip()
                if era and era.lower() not in ("any", "all"):
                    row["era"] = era.strip()
                if situation:
                    row["situation"] = situation.strip()
                if troll_type:
                    row["troll_type"] = troll_type.strip()
                _save_registry(items2)
                return row
        return entry
    except Exception as exc:
        logger.debug("Targeted troll scout fallback (%s): %s", search_q, exc)
        return None


def match_troll_for_beat(
    beat_text: str,
    emotion_hint: str = "",
    language: str = "all",
    used_ids: Optional[Set[str]] = None,
    troll_only: bool = False,
    troll_prefs: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Finds the best-fitting meme or troll reaction clip for a spoken beat.
    Supports targeted filtering/boosting by `troll_type`, `troll_era`, `troll_celeb`,
    `troll_movie`, `troll_situation`, and `troll_language`, while avoiding repeats.
    """
    items = _ensure_registry()
    if not items:
        return None
    used = used_ids or set()
    prefs = troll_prefs or {}
    text_l = (beat_text or "").lower()
    hint_l = (emotion_hint or "").lower()
    pref_lang = str(prefs.get("troll_language") or "").strip().lower()
    eff_lang_raw = pref_lang if (pref_lang and pref_lang not in ("auto", "default")) else str(language or "all")
    lang_l = eff_lang_raw.strip().lower()[:2] if eff_lang_raw not in ("all", "") else "all"
    related_hints = EMOTION_RELATIVES.get(hint_l, set())

    pref_type = str(prefs.get("troll_type") or "").strip().lower()
    pref_era = str(prefs.get("troll_era") or "").strip().lower()
    pref_celeb = str(prefs.get("troll_celeb") or "").strip().lower()
    pref_movie = str(prefs.get("troll_movie") or "").strip().lower()
    pref_sit = str(prefs.get("troll_situation") or prefs.get("custom_query") or "").strip().lower()
    forced_id = str(prefs.get("forced_troll_id") or "").strip()
    type_emos = TROLL_TYPE_EMOTION_MAP.get(pref_type, set())

    pref_tokens = [
        tok for tok in re.split(r"[\s,;|/]+", " ".join([pref_celeb, pref_movie, pref_sit, pref_era]))
        if len(tok) >= 3 and tok not in ("any", "all")
    ]

    best_score = -10.0
    best_item = None
    for it in items:
        score = 0.0
        if forced_id and it.get("id") == forced_id:
            return it
        if not it.get("is_starter", False):
            score += 6.0
        if it.get("id") in used:
            score -= 35.0
        it_lang = str(it.get("language", "all")).lower()
        if lang_l == "all":
            score += 1.0
        elif it_lang == lang_l:
            score += 4.5
        elif it_lang == "all":
            score += 0.5
        elif lang_l in ("te", "hi", "ta", "ml", "kn"):
            score -= 12.0

        emo = str(it.get("emotion", "")).lower()
        if troll_only and emo not in TROLL_ROAST_EMOTIONS:
            score -= 5.0 if emo in ("wholesome", "mass_hype") else 1.5

        if emo and (emo == hint_l or emo in hint_l):
            score += 7.5
        elif emo and emo in related_hints:
            score += 4.0

        if type_emos and emo in type_emos:
            score += 5.0

        hay = " ".join([
            str(it.get("title") or ""),
            str(it.get("celeb") or ""),
            str(it.get("movie") or ""),
            str(it.get("era") or ""),
            str(it.get("situation") or ""),
            " ".join(str(t) for t in (it.get("tags") or [])),
        ]).lower()

        if pref_celeb and pref_celeb in hay:
            score += 12.0
        if pref_movie and pref_movie in hay:
            score += 10.0
        if pref_era and pref_era not in ("any", "all") and pref_era in hay:
            score += 6.0
        for ptok in pref_tokens:
            if ptok in hay:
                score += 4.5

        for tag in (it.get("tags") or []):
            t_l = str(tag).lower()
            if t_l and t_l in text_l:
                score += 4.5
            if t_l and t_l in hint_l:
                score += 3.0

        if score > best_score:
            best_score = score
            best_item = it

    return best_item
