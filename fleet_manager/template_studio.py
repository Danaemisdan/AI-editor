"""
Template Studio & Batch Variation Engine
Manages reusable general + Movie Review/Trolls video templates and generates multi-variation
rendered MP4 batches natively in English, Telugu, Hindi, and Tamil.
"""

import asyncio
import json
import logging
import os
import re
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("template_studio")

TEMPLATES_FILE = os.path.abspath(os.path.join("data", "editor_templates.json"))
TEMPLATES_VAULT_FILE = os.path.abspath(os.path.join("data", "templates_vault.enc"))
LICENSES_VAULT_FILE = os.path.abspath(os.path.join("data", "activated_licenses.enc"))
LICENSES_JSON_FILE = os.path.abspath(os.path.join("data", "activated_licenses.json"))


def _is_sealed_runtime() -> bool:
    return (
        os.environ.get("CINECUT_BUYER_APP") == "1"
        or os.path.exists(os.path.abspath("engine_core.bin"))
    )

ASPECT_DIMENSIONS: Dict[str, Tuple[int, int]] = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}

DEFAULT_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "tpl_movie_recap_telugu",
        "name": "Serious Movie Recap Studio (Part 1/2 + Cliffhanger)",
        "explanation": "Scans full movie subtitles or speech, detects the standalone movie title card via OCR, inspects scenes frame-by-frame for character panning & two-speaker dialogue cuts, narrates a fast serious story via AI (or your uploaded announcer track), and closes Part 1 on a blurred cliffhanger with an animated Subscribe + Bell popup.",
        "description": "4-5m serious story recap: OCR Title Card + Pan/2-Speaker Cuts + AI/Custom VO + Cliffhanger Blur.",
        "template_type": "movie_recap",
        "language": "te",
        "script_style": "native",
        "aspect_ratio": "9:16",
        "caption_preset": "slumart",
        "caption_position": "bottom",
        "caption_mode": "speech_only",
        "pacing_mode": "balanced",
        "target_duration": 265,
        "video_mood": "Serious Thriller Recap",
        "music_preference": "auto_match",
        "music_track": "hitman.mp3",
        "bgm_volume": 0.085,
        "enable_title_card": True,
        "enable_end_credits": False,
        "enable_blur_in": True,
        "enable_fades": True,
        "enable_watermark": False,
        "watermark": "none",
        "watermark_position": "top_right",
        "title_accent": "amber",
        "bg_removal_mode": "none",
        "narrator_mode": "ai_voiceover",
        "intro_style": "none",
        "troll_frequency": "none",
        "sequence_blocks": ["hook", "intro", "review_body", "outro"],
        "custom_intro_clip": "",
        "custom_outro_clip": "",
        "prompt_template": "Strictly serious scene-accurate movie recap, syncing OCR movie title card on announcement and ending on a Part 1 cliffhanger.",
        "variation_axes": ["caption_preset", "music"],
        "is_builtin": True,
    },
    {
        "id": "tpl_movie_review_troll",
        "name": "Troll Movie Review Pro (60s Dialogue Only)",
        "explanation": "Pairs your announcer review video (or generated AI reviewer narration) line-by-line with matching movie/trailer cutaways, removes room background via neural cutout or chroma key, drops emotion-matched troll/reaction clips, and exports a clean 60s short with burned captions.",
        "description": "60s dialogue-only review + cutaways + BG removal + emotion-aware meme drops.",
        "template_type": "movie_review",
        "language": "te",
        "script_style": "native",
        "aspect_ratio": "9:16",
        "caption_preset": "slumart",
        "caption_position": "smart",
        "caption_mode": "speech_only",
        "pacing_mode": "hyper_viral",
        "target_duration": 60,
        "video_mood": "Movie Review & Trolls",
        "music_preference": "no_music",
        "music_track": "none",
        "bgm_volume": 0.0,
        "enable_title_card": False,
        "enable_end_credits": False,
        "enable_blur_in": True,
        "enable_fades": True,
        "enable_watermark": False,
        "watermark": "none",
        "watermark_position": "top_right",
        "title_accent": "amber",
        "bg_removal_mode": "face_cutout",
        "narrator_mode": "uploaded_announcer",
        "intro_style": "none",
        "troll_frequency": "elevate_emotion",
        "sequence_blocks": ["hook", "intro", "review_body", "outro"],
        "custom_intro_clip": "",
        "custom_outro_clip": "",
        "prompt_template": "Analyze every sentence of the review, cut in matching trailer shots, drop fitting trolls, and wrap cleanly in 60 seconds.",
        "variation_axes": ["caption_preset", "bg_removal_mode", "troll_frequency"],
        "is_builtin": True,
    },
    {
        "id": "tpl_qwen_svg_studio",
        "name": "Qwen-SVG AI Motion Graphics",
        "explanation": "Synthesizes pure XML-validated animated vector artwork, poster title cards, frosted glass cards, and kinetic motion clips using our Qwen2.5-1.5B SVG Harness (inspired by QwenLM/Qwen-SVG) with optional C-DCT CodeAudio tones — exports straight to high-DPI MP4.",
        "description": "1.5B SVG Harness: 6 aesthetic styles, SMIL motion, WebAudio C-DCT chime & MP4 render.",
        "template_type": "qwen_svg",
        "language": "te",
        "script_style": "native",
        "aspect_ratio": "9:16",
        "caption_preset": "none",
        "caption_position": "bottom",
        "caption_mode": "none",
        "pacing_mode": "balanced",
        "target_duration": 4,
        "video_mood": "Qwen-SVG Motion Art",
        "music_preference": "no_music",
        "music_track": "none",
        "bgm_volume": 0.0,
        "enable_title_card": False,
        "enable_end_credits": False,
        "enable_blur_in": False,
        "enable_fades": True,
        "enable_watermark": False,
        "watermark": "none",
        "watermark_position": "top_right",
        "title_accent": "amber",
        "bg_removal_mode": "none",
        "narrator_mode": "none",
        "intro_style": "none",
        "troll_frequency": "none",
        "sequence_blocks": ["svg_stage"],
        "custom_intro_clip": "",
        "custom_outro_clip": "",
        "prompt_template": "Cinematic dark thriller movie recap cover with volumetric rim spotlight",
        "variation_axes": ["caption_preset"],
        "is_builtin": True,
    },
    {
        "id": "tpl_visualize_studio",
        "name": "Visualize Interactive 3D & Explainer Studio",
        "explanation": "Builds step-by-step interactive 3D physical CAD cutaways and Braun/Rams tactile explanatory diagrams from engineering presets or any custom topic, and renders clean step-by-step educational videos (MP4).",
        "description": "3D Physical CAD & 2D Braun/Rams Educational Explainer Videos (Turbofan, Raptor, EUV, AI & Custom Topics).",
        "template_type": "visualize",
        "language": "en",
        "script_style": "native",
        "aspect_ratio": "16:9",
        "caption_preset": "none",
        "caption_position": "bottom",
        "caption_mode": "none",
        "pacing_mode": "balanced",
        "target_duration": 18,
        "video_mood": "Interactive Visualize Studio",
        "music_preference": "no_music",
        "music_track": "none",
        "bgm_volume": 0.0,
        "enable_title_card": False,
        "enable_end_credits": False,
        "enable_blur_in": False,
        "enable_fades": True,
        "enable_watermark": False,
        "watermark": "none",
        "watermark_position": "top_right",
        "title_accent": "amber",
        "bg_removal_mode": "none",
        "narrator_mode": "none",
        "intro_style": "none",
        "troll_frequency": "none",
        "sequence_blocks": ["visualize_stage"],
        "custom_intro_clip": "",
        "custom_outro_clip": "",
        "prompt_template": "Explain how transformer self-attention works",
        "variation_axes": ["caption_preset"],
        "is_builtin": True,
    },
]

UNLOCKABLE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    t["id"]: dict(t) for t in DEFAULT_TEMPLATES
}

# Active in-memory batch jobs & live pause/cancel control states
STUDIO_JOBS: Dict[str, Dict[str, Any]] = {}
STUDIO_JOB_CONTROLS: Dict[str, str] = {}
STUDIO_SETTINGS_FILE = os.path.abspath(os.path.join("data", "studio_settings.json"))
SAVED_WORKS_FILE = os.path.abspath(os.path.join("data", "saved_works.json"))


def default_export_dir() -> str:
    return os.path.abspath(os.path.join(os.path.expanduser("~"), "Downloads", "CineCut Studio"))


def get_export_dir() -> str:
    try:
        if os.path.exists(STUDIO_SETTINGS_FILE):
            cfg = json.load(open(STUDIO_SETTINGS_FILE, "r", encoding="utf-8")) or {}
            cand = str(cfg.get("export_dir") or "").strip()
            if cand:
                os.makedirs(cand, exist_ok=True)
                return os.path.abspath(cand)
    except Exception:
        pass
    d = default_export_dir()
    os.makedirs(d, exist_ok=True)
    return d


def set_export_dir(new_dir: str) -> str:
    clean = os.path.abspath(os.path.expanduser((new_dir or "").strip() or default_export_dir()))
    os.makedirs(clean, exist_ok=True)
    os.makedirs(os.path.dirname(STUDIO_SETTINGS_FILE), exist_ok=True)
    cfg = {}
    if os.path.exists(STUDIO_SETTINGS_FILE):
        try:
            cfg = json.load(open(STUDIO_SETTINGS_FILE, "r", encoding="utf-8")) or {}
        except Exception:
            cfg = {}
    cfg["export_dir"] = clean
    with open(STUDIO_SETTINGS_FILE, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, indent=2)
    return clean


def _load_saved_works_raw() -> List[Dict[str, Any]]:
    if not os.path.exists(SAVED_WORKS_FILE):
        return []
    try:
        items = json.load(open(SAVED_WORKS_FILE, "r", encoding="utf-8"))
        return items if isinstance(items, list) else []
    except Exception:
        return []


def list_saved_works() -> List[Dict[str, Any]]:
    out = []
    for item in _load_saved_works_raw():
        sp = str(item.get("saved_path") or "")
        fn = str(item.get("filename") or "")
        fallback_p = os.path.join("output", fn) if fn else ""
        real_p = sp if (sp and os.path.isfile(sp)) else (fallback_p if (fallback_p and os.path.isfile(fallback_p)) else "")
        if real_p:
            rec = dict(item)
            rec["saved_path"] = os.path.abspath(real_p)
            rec["size_mb"] = round(os.path.getsize(real_p) / (1024 * 1024), 2)
            out.append(rec)
    return out


def export_and_register_saved_work(
    src_video_path: str,
    title: str = "",
    template_name: str = "",
    duration: float = 0.0,
    dest_dir_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Copies completed render into user-visible export folder and records Saved Works entry."""
    import shutil
    import time

    src_abs = os.path.abspath(src_video_path)
    fn = os.path.basename(src_abs)
    export_dir = os.path.abspath(dest_dir_override) if dest_dir_override else get_export_dir()
    os.makedirs(export_dir, exist_ok=True)
    dst_path = os.path.join(export_dir, fn)
    if os.path.isfile(src_abs) and os.path.abspath(dst_path) != src_abs:
        shutil.copy2(src_abs, dst_path)
    elif not os.path.isfile(dst_path):
        dst_path = src_abs

    entry = {
        "filename": fn,
        "title": (title or fn)[:90],
        "template_name": template_name or "Studio Render",
        "duration": round(float(duration or 0.0), 1),
        "size_mb": round(os.path.getsize(dst_path) / (1024 * 1024), 2) if os.path.isfile(dst_path) else 0.0,
        "saved_path": os.path.abspath(dst_path),
        "export_dir": export_dir,
        "video_url": f"/media/{fn}",
        "download_url": f"/api/editor/download/{fn}",
        "created_at": int(time.time()),
    }
    items = [x for x in _load_saved_works_raw() if str(x.get("filename")) != fn]
    items.insert(0, entry)
    os.makedirs(os.path.dirname(SAVED_WORKS_FILE), exist_ok=True)
    with open(SAVED_WORKS_FILE, "w", encoding="utf-8") as fp:
        json.dump(items[:100], fp, indent=2)
    return entry


def set_studio_job_control(job_id: str, action: str) -> str:
    act = str(action or "resume").strip().lower()
    if act in ("pause", "paused"):
        STUDIO_JOB_CONTROLS[job_id] = "paused"
    elif act in ("stop", "cancel", "cancelled"):
        STUDIO_JOB_CONTROLS[job_id] = "cancelled"
    else:
        STUDIO_JOB_CONTROLS[job_id] = "running"
    job = STUDIO_JOBS.get(job_id)
    if job and job.get("status") not in ("completed", "failed", "cancelled"):
        if STUDIO_JOB_CONTROLS[job_id] == "paused":
            job["status"] = "paused"
            if not str(job.get("current_step", "")).startswith("Paused"):
                job["current_step"] = f"Paused — {job.get('current_step') or 'waiting to resume'}"
        elif STUDIO_JOB_CONTROLS[job_id] == "cancelled":
            job["status"] = "cancelled"
            job["current_step"] = "Render stopped by user."
            for v in job.get("variations") or []:
                if v.get("status") not in ("completed",):
                    v["status"] = "cancelled"
                    v["error"] = "Cancelled by user."
        else:
            job["status"] = "running"
            cs = str(job.get("current_step") or "")
            if cs.startswith("Paused — "):
                job["current_step"] = cs[9:]
    return STUDIO_JOB_CONTROLS[job_id]


def check_job_control_sync(job_id: str) -> str:
    while True:
        st = STUDIO_JOB_CONTROLS.get(job_id, "running")
        if st == "cancelled":
            return "cancelled"
        if st == "paused":
            time.sleep(0.45)
            continue
        return "running"


def resolve_aspect_dimensions(aspect_ratio: Optional[str]) -> Tuple[int, int]:
    return ASPECT_DIMENSIONS.get(str(aspect_ratio or "9:16").strip(), (1080, 1920))


def _read_buyer_license_pair() -> Tuple[str, str]:
    from .crypto_vault import get_local_hardware_id, unseal_json_for_device, _LIC_MAGIC
    fp = get_local_hardware_id()
    enc_data = unseal_json_for_device("LICENSE_STATE", fp, LICENSES_VAULT_FILE, magic=_LIC_MAGIC)
    if isinstance(enc_data, dict) and enc_data.get("license_key"):
        return str(enc_data["license_key"]), str(enc_data.get("fingerprint") or fp)
    if os.path.exists(LICENSES_JSON_FILE):
        try:
            d = json.load(open(LICENSES_JSON_FILE, "r", encoding="utf-8"))
            if d.get("license_key"):
                return str(d["license_key"]), str(d.get("fingerprint") or fp)
        except Exception:
            pass
    return "", fp


def seal_unlocked_templates_for_buyer(
    template_defs: List[Dict[str, Any]],
    license_key: str,
    fingerprint: str = "",
) -> List[str]:
    """Seals backend-delivered templates strictly to hardware UUID + license key via AES-256-GCM."""
    from .crypto_vault import get_local_hardware_id, seal_json_for_device, _TPL_MAGIC
    fp = (fingerprint or get_local_hardware_id()).strip()
    valid = [dict(t) for t in (template_defs or []) if isinstance(t, dict) and t.get("id")]
    seal_json_for_device(valid, license_key, fp, TEMPLATES_VAULT_FILE, magic=_TPL_MAGIC)
    if _is_sealed_runtime() and os.path.exists(TEMPLATES_FILE):
        try:
            os.remove(TEMPLATES_FILE)
        except OSError:
            pass
    return [str(t.get("name") or t.get("id")) for t in valid]


def _ensure_templates_file() -> List[Dict[str, Any]]:
    if _is_sealed_runtime():
        from .crypto_vault import unseal_json_for_device, _TPL_MAGIC
        lk, fp = _read_buyer_license_pair()
        if not lk:
            return []
        vaulted = unseal_json_for_device(lk, fp, TEMPLATES_VAULT_FILE, magic=_TPL_MAGIC)
        items = [dict(t) for t in vaulted] if isinstance(vaulted, list) else []
        if items and not any(t.get("id") == "tpl_qwen_svg_studio" for t in items):
            svg_tpl = UNLOCKABLE_TEMPLATES.get("tpl_qwen_svg_studio")
            if svg_tpl:
                items.append(dict(svg_tpl))
        if items and not any(t.get("id") == "tpl_visualize_studio" for t in items):
            viz_tpl = UNLOCKABLE_TEMPLATES.get("tpl_visualize_studio")
            if viz_tpl:
                items.append(dict(viz_tpl))
        return items

    os.makedirs(os.path.dirname(TEMPLATES_FILE), exist_ok=True)
    if not os.path.exists(TEMPLATES_FILE):
        with open(TEMPLATES_FILE, "w", encoding="utf-8") as fp:
            json.dump(DEFAULT_TEMPLATES, fp, indent=2, ensure_ascii=False)
        return [dict(t) for t in DEFAULT_TEMPLATES]
    try:
        with open(TEMPLATES_FILE, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if isinstance(data, list) and data:
            legacy_pruned = {"tpl_telugu_story", "tpl_hindi_viral_reel", "tpl_english_doc", "tpl_romanized_creator"}
            cleaned = [t for t in data if t.get("id") not in legacy_pruned]
            existing_ids = {t.get("id") for t in cleaned}
            dirty = (len(cleaned) != len(data))
            for dt in DEFAULT_TEMPLATES:
                if dt["id"] not in existing_ids:
                    cleaned.append(dict(dt))
                    existing_ids.add(dt["id"])
                    dirty = True
            for t in cleaned:
                tid = t.get("id")
                if tid in UNLOCKABLE_TEMPLATES:
                    if not t.get("explanation"):
                        t["explanation"] = UNLOCKABLE_TEMPLATES[tid]["explanation"]
                        dirty = True
                    if not t.get("narrator_mode"):
                        t["narrator_mode"] = UNLOCKABLE_TEMPLATES[tid]["narrator_mode"]
                        dirty = True
            if dirty:
                _save_templates_file(cleaned)
            return cleaned
    except Exception as exc:
        logger.warning("Failed reading editor_templates.json (%s); seeding single default template.", exc)
    with open(TEMPLATES_FILE, "w", encoding="utf-8") as fp:
        json.dump(DEFAULT_TEMPLATES, fp, indent=2, ensure_ascii=False)
    return [dict(t) for t in DEFAULT_TEMPLATES]


def _save_templates_file(templates: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(TEMPLATES_FILE), exist_ok=True)
    with open(TEMPLATES_FILE, "w", encoding="utf-8") as fp:
        json.dump(templates, fp, indent=2, ensure_ascii=False)


def list_templates() -> List[Dict[str, Any]]:
    return _ensure_templates_file()


def get_template(template_id: str) -> Optional[Dict[str, Any]]:
    for tpl in _ensure_templates_file():
        if tpl.get("id") == template_id:
            return tpl
    return None


def _sanitize_template_payload(payload: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    base = dict(existing or {})
    lang = str(payload.get("language", base.get("language", "en"))).strip().lower()
    if lang not in ("auto", "en", "te", "hi", "ta"):
        lang = "en"
    script_style = str(payload.get("script_style", base.get("script_style", "native"))).strip().lower()
    if script_style not in ("native", "romanized"):
        script_style = "native"
    aspect = str(payload.get("aspect_ratio", base.get("aspect_ratio", "9:16"))).strip()
    if aspect not in ASPECT_DIMENSIONS:
        aspect = "9:16"
    tpl_type = str(payload.get("template_type", base.get("template_type", "general"))).strip().lower()
    if tpl_type not in ("general", "movie_review", "movie_recap", "qwen_svg"):
        tpl_type = "general"

    name = str(payload.get("name", base.get("name", "Custom Video Template"))).strip()[:80] or "Custom Video Template"
    axes = payload.get("variation_axes", base.get("variation_axes", ["hooks", "caption_preset", "music"]))
    if not isinstance(axes, list):
        axes = ["hooks", "caption_preset"]

    seq = payload.get("sequence_blocks", base.get("sequence_blocks", ["hook", "intro", "review_body", "outro"]))
    if not isinstance(seq, list) or not seq:
        seq = ["hook", "intro", "review_body", "outro"]

    bg_mode = str(payload.get("bg_removal_mode", base.get("bg_removal_mode", "none"))).strip().lower()
    if bg_mode not in ("none", "face_cutout", "full_frame", "chroma_key"):
        bg_mode = "none"
    troll_freq = str(payload.get("troll_frequency", base.get("troll_frequency", "medium"))).strip().lower()
    if troll_freq not in ("none", "medium", "heavy"):
        troll_freq = "medium"

    return {
        "id": base.get("id") or f"tpl_{uuid.uuid4().hex[:10]}",
        "name": name,
        "explanation": str(payload.get("explanation", base.get("explanation", ""))).strip()[:500],
        "description": str(payload.get("description", base.get("description", ""))).strip()[:240],
        "template_type": tpl_type,
        "language": lang,
        "script_style": script_style,
        "aspect_ratio": aspect,
        "caption_preset": str(payload.get("caption_preset", base.get("caption_preset", "hormozi"))).strip().lower(),
        "caption_position": str(payload.get("caption_position", base.get("caption_position", "smart"))).strip().lower(),
        "caption_mode": str(payload.get("caption_mode", base.get("caption_mode", "speech_only"))).strip().lower(),
        "pacing_mode": str(payload.get("pacing_mode", base.get("pacing_mode", "balanced"))).strip().lower(),
        "target_duration": max(6, min(14400, int(payload.get("target_duration", base.get("target_duration", 24)) or 24))),
        "video_mood": str(payload.get("video_mood", base.get("video_mood", "Cinematic Story"))).strip()[:60],
        "music_preference": str(payload.get("music_preference", base.get("music_preference", "auto_match"))).strip(),
        "music_track": str(payload.get("music_track", base.get("music_track", "auto_smart"))).strip(),
        "bgm_volume": float(payload.get("bgm_volume", base.get("bgm_volume", 0.14)) or 0.14),
        "enable_title_card": bool(payload.get("enable_title_card", base.get("enable_title_card", True))),
        "enable_end_credits": bool(payload.get("enable_end_credits", base.get("enable_end_credits", True))),
        "enable_blur_in": bool(payload.get("enable_blur_in", base.get("enable_blur_in", True))),
        "enable_fades": bool(payload.get("enable_fades", base.get("enable_fades", True))),
        "enable_watermark": bool(payload.get("enable_watermark", base.get("enable_watermark", False))),
        "watermark": str(payload.get("watermark", base.get("watermark", "none"))).strip() or "none",
        "watermark_position": str(payload.get("watermark_position", base.get("watermark_position", "top_right"))).strip(),
        "title_accent": str(payload.get("title_accent", base.get("title_accent", "amber"))).strip(),
        "intro_style": str(payload.get("intro_style", base.get("intro_style", "kinetic_spotlight"))).strip(),
        "bg_removal_mode": bg_mode,
        "chroma_color": str(payload.get("chroma_color", base.get("chroma_color", "auto"))).strip(),
        "chroma_similarity": float(payload.get("chroma_similarity", base.get("chroma_similarity", 0.28)) or 0.28),
        "troll_frequency": troll_freq,
        "sequence_blocks": [str(s).strip().lower() for s in seq[:6]],
        "custom_intro_clip": str(payload.get("custom_intro_clip", base.get("custom_intro_clip", ""))).strip(),
        "custom_outro_clip": str(payload.get("custom_outro_clip", base.get("custom_outro_clip", ""))).strip(),
        "prompt_template": str(payload.get("prompt_template", base.get("prompt_template", ""))).strip()[:400],
        "variation_axes": [str(a) for a in axes[:6]],
        "is_builtin": bool(base.get("is_builtin", False)) and bool(existing is not None),
        "updated_at": int(time.time()),
    }


def create_template(payload: Dict[str, Any]) -> Dict[str, Any]:
    templates = _ensure_templates_file()
    new_tpl = _sanitize_template_payload(payload)
    templates.insert(0, new_tpl)
    _save_templates_file(templates)
    return new_tpl


def update_template(template_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    templates = _ensure_templates_file()
    for idx, tpl in enumerate(templates):
        if tpl.get("id") == template_id:
            updated = _sanitize_template_payload(payload, existing=tpl)
            templates[idx] = updated
            _save_templates_file(templates)
            return updated
    return None


def delete_template(template_id: str) -> bool:
    templates = _ensure_templates_file()
    filtered = [t for t in templates if t.get("id") != template_id]
    if len(filtered) == len(templates):
        return False
    _save_templates_file(filtered)
    return True


def _generate_variation_hooks(
    llm_director: Any,
    topic_prompt: str,
    language: str,
    script_style: str,
    count: int,
) -> List[Dict[str, Any]]:
    """
    Produces `count` genuinely distinct hooks, card headlines, subtitles, and social captions
    in Telugu, Hindi, or English (native script or romanized Tenglish/Hinglish).
    """
    lang_code, lang_instr = llm_director._language_directive(language, script_style)
    base_topic = (topic_prompt or "Inspiring visual story").strip()

    if llm_director is not None and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False)):
        try:
            prompt = (
                "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                "You are an A/B variation copywriter for multilingual short-form videos.\n"
                f"{lang_instr}\n"
                f"Generate {count} DISTINCT creative angles (curiosity hook, bold claim, emotional question, reveal) for the same video footage.\n"
                "Respond ONLY with valid JSON matching this schema:\n"
                '{"variations": [{"angle": "Hook Focus", "headline": "3-6 words", "subtitle": "1 short line", "caption_lines": ["line 1", "line 2", "line 3"], "social_caption": "1 sentence", "hashtags": ["#tag1", "#tag2", "#reels"]}]}\n'
                "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                f"Target Language: {lang_code} ({script_style})\nTopic / Prompt: {base_topic}\nCount: {count}\n"
                "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
            )
            raw = llm_director._generate_raw(prompt, max_tokens=560)
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                parsed = json.loads(m.group(0))
                items = parsed.get("variations") or []
                if isinstance(items, list) and len(items) > 0:
                    clean_items = []
                    for i in range(count):
                        src = items[i % len(items)] if isinstance(items[i % len(items)], dict) else {}
                        clean_items.append({
                            "angle": str(src.get("angle") or f"Take {i + 1}").strip()[:32],
                            "headline": str(src.get("headline") or base_topic).strip()[:64],
                            "subtitle": str(src.get("subtitle") or base_topic).strip()[:100],
                            "caption_lines": [str(x).strip() for x in (src.get("caption_lines") or []) if str(x).strip()][:5],
                            "social_caption": str(src.get("social_caption") or base_topic).strip()[:180],
                            "hashtags": [str(t) for t in (src.get("hashtags") or [])[:5]],
                        })
                    return clean_items
        except Exception as exc:
            logger.debug("Variation LLM hook fallback: %s", exc)

    # Curated multilingual deterministic variation angles fallback
    presets_by_lang = {
        ("te", "native"): [
            ("క్యూరియాసిటీ హుక్", "ఈ కథ మిమ్మల్ని ఆశ్చర్యపరుస్తుంది", "ప్రతి క్షణం ఒక కొత్త అనుభూతి", ["ఈ కథ చూసి ఆగిపోతారు", "ప్రతి దృశ్యంలో కొత్త కోణం", "చివరి వరకు చూడండి"], ["#telugu", "#telugureels", "#storytelling"]),
            ("ఎమోషనల్ కట్", "గుండెను హత్తుకునే నిజమైన కథ", "నిజాయితీతో కూడిన దృశ్యాలు", ["మాటల్లో చెప్పలేని భావం", "ప్రతి అడుగులో ఆశ", "మీ మిత్రులతో షేర్ చేయండి"], ["#telugushorts", "#inspiration", "#tollywood"]),
            ("బోల్డ్ ఓపెనర్", "ఇది మీరు అస్సలు మిస్ అవ్వకూడదు", "వేగవంతమైన విజువల్ ఎడిట్", ["మొదటి సెకను నుంచే ఆసక్తి", "అసలైన దృశ్య రూపం", "ఇప్పుడే పూర్తిగా చూడండి"], ["#viral", "#telugu", "#shorts"]),
            ("రివీల్ ఎడిట్", "చివరి క్షణంలో ఏం జరిగిందో చూడండి", "క్లైమాక్స్ వరకు ఉత్కంఠ", ["ప్రారంభం నుంచే మలుపు", "ప్రతి ఫ్రేమ్‌లో ప్రత్యేకత", "క్లైమాక్స్ మిస్ అవ్వకండి"], ["#trending", "#teluguvideos", "#reels"]),
        ],
        ("te", "romanized"): [
            ("Curiosity Hook", "Ee Katha Miss Avvakandi", "Prati frame lo oka kotha twist", ["Ee katha chusi aagipotaru", "Prati scene lo magic", "Last second varaku chudandi"], ["#telugu", "#tenglish", "#reels"]),
            ("Emotional Cut", "Gundeku Touch Ayye Story", "Real emotions with clean rhythm", ["Maatallo cheppaleni bhavam", "Prati moment lo hope", "Friends ki share cheyyandi"], ["#telugushorts", "#tollywood", "#viral"]),
            ("Bold Opener", "Idi Asalu Miss Cheyyakandi", "Fast paced creator edit", ["First second nundi hype", "Real story chudandi", "Comment lo me opinion cheppandi"], ["#trending", "#teluguviral", "#shorts"]),
            ("Reveal Angle", "Climax Lo Em Jarigindo Chudandi", "Watch till the final transition", ["Twist start ayindi ikkade", "Every cut tells a story", "Climax miss avvakandi"], ["#reels", "#creators", "#tenglish"]),
        ],
        ("hi", "native"): [
            ("जिज्ञासा हुक", "यह कहानी आपका दिल छू लेगी", "हर पल में छुपा एक नया मोड़", ["पहली नज़र में दिल जीत ले", "हर दृश्य में सच्चाई", "अंत तक ज़रूर देखें"], ["#hindi", "#hindishorts", "#reels"]),
            ("भावनात्मक कट", "एक अनकही कहानी की झलक", "दिल से जुड़ी हुई प्रस्तुति", ["शब्द कम और एहसास ज़्यादा", "हर कदम पर एक नई उम्मीद", "अपनों के साथ शेयर करें"], ["#hindistory", "#inspiration", "#shorts"]),
            ("तेज़ रील कट", "इसे देखना बिल्कुल न भूलें", "तेज़ और दमदार एडिट", ["पहले सेकंड से ही ध्यान खींचे", "हर कट में कमाल का असर", "पूरी कहानी अभी देखें"], ["#viral", "#hindireels", "#trending"]),
            ("रिवील एंगल", "आखिरी पल का सच देखें", "क्लाइमेक्स तक बने रहें", ["शुरुआत से ही नया सफर", "हर फ्रेम की खास बात", "आखिरी सीन मिस न करें"], ["#shorts", "#creators", "#hindi"]),
        ],
        ("hi", "romanized"): [
            ("Curiosity Hook", "Yeh Kahani Dil Chhoo Legi", "Har scene mein ek naya twist", ["Pehli nazar mein dil jeet le", "Har pal mein asli emotion", "End tak zaroor dekhein"], ["#hindi", "#hinglish", "#reels"]),
            ("Emotional Cut", "Ek Ankahi Dastan Ki Jhalak", "Real visuals with smooth flow", ["Shabd kam aur ehsaas zyada", "Har frame mein umeed", "Doston ke saath share karein"], ["#hindishorts", "#story", "#viral"]),
            ("Fast Reel Edit", "Ise Dekhna Bilkul Na Bhoolein", "High-tempo punchy sequence", ["First second se high energy", "Har cut ka alag asar", "Comment mein bataiye"], ["#trending", "#reels", "#creators"]),
            ("Reveal Angle", "Aakhri Pal Ka Sach Dekhein", "Stay till the final payoff", ["Yahan se shuru hota hai twist", "Har shot ek nayi baat", "Climax miss mat karna"], ["#shorts", "#hinglish", "#viral"]),
        ],
        ("ta", "native"): [
            ("மாஸ் ஹுక్", "இந்த கதை உங்களை அசத்தும்", "ஒவ்வொரு நொடியும் புது திருப்பம்", ["முதல் நொடியில் இருந்தே சுவாரஸ்யம்", "ஒவ்வொரு காட்சியிலும் மிரட்டல்", "கடைசி வரை பாருங்கள்"], ["#tamil", "#kollywood", "#reels"]),
            ("விமர்சனம் கட்", "உண்மையான திரை விமர்சனம்", "நேர்மையான கருத்து மற்றும் காட்சிகள்", ["படத்தின் உண்மை நிலவரம்", "சிறந்த மற்றும் பலவீன தருணங்கள்", "நண்பர்களுடன் பகிருங்கள்"], ["#tamilreview", "#tamilshorts", "#shorts"]),
        ],
        ("ta", "romanized"): [
            ("Curiosity Hook", "Indha Padam Mass Ah Irruka", "Ovvoru nimishamum twist", ["First second lendhu sema hype", "Indha scene miss pannadheenga", "Kadaisi varai paarunga"], ["#tamil", "#tanglish", "#reels"]),
            ("Roast Cut", "Logic Enga Da Pochi", "Unfiltered honest reaction cut", ["Indha dialogue semma comedy", "Interval block verithanam", "Friends ku share pannunga"], ["#kollywood", "#troll", "#shorts"]),
        ],
    }

    fallback_en = [
        ("Curiosity Hook", "Wait For The Turning Point", "Watch how every frame builds tension", ["Wait for this moment", "Notice every subtle detail", "Watch through the final cut"], ["#storytelling", "#reels", "#shorts"]),
        ("Fast Reel Cut", "Built To Stop The Scroll", "High-tempo pacing with kinetic rhythm", ["Watch what happens next", "Zero filler, pure story", "Save this edit for later"], ["#creators", "#viral", "#shorts"]),
        ("Editorial Brief", "Inside The Unfiltered Story", "Documentary rhythm with clean captions", ["Here is the real story", "Every shot connects cleanly", "Share with someone who cares"], ["#documentary", "#filmmaking", "#reels"]),
        ("Bold Reveal", "Nobody Expected This Ending", "Tight hook-to-payoff structure", ["Start with the strongest frame", "Build momentum on every beat", "The payoff changes everything"], ["#videoediting", "#trending", "#shorts"]),
    ]

    pool = presets_by_lang.get((lang_code, script_style)) or fallback_en
    out: List[Dict[str, Any]] = []
    for i in range(count):
        angle, head, sub, c_lines, tags = pool[i % len(pool)]
        out.append({
            "angle": angle,
            "headline": head,
            "subtitle": sub,
            "caption_lines": list(c_lines),
            "social_caption": f"{head} — {sub}",
            "hashtags": list(tags),
        })
    return out


def build_variation_configs(
    template: Dict[str, Any],
    clip_names: List[str],
    topic_prompt: str,
    variation_count: int,
    variation_axes: List[str],
    language: Optional[str],
    script_style: Optional[str],
    music_dir: str,
    llm_director: Any,
    movie_review_opts: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Builds N distinct render plans derived cleanly from a saved template."""
    count = max(1, min(6, int(variation_count or 2)))
    eff_lang = str(language or template.get("language") or "en").strip().lower()
    eff_script = str(script_style or template.get("script_style") or "native").strip().lower()
    tpl_type = str(template.get("template_type") or "general").strip().lower()
    mr_opts = dict(movie_review_opts or {})
    axes = {str(a).strip().lower() for a in (variation_axes or template.get("variation_axes") or ["hooks", "caption_preset"])}

    all_presets = [
        "slumart", "hormozi", "mrbeast", "tiktok", "cinematic",
        "netflix_bar", "neon_crimson", "emerald_pulse", "royal_purple", "outline_mono",
    ]
    base_preset = str(template.get("caption_preset") or "slumart").strip().lower()
    if base_preset == "none":
        preset_cycle = ["none"]
    else:
        preset_cycle = [base_preset] + [p for p in all_presets if p != base_preset] if base_preset in all_presets else all_presets

    pacing_cycle = [str(template.get("pacing_mode") or "balanced")]
    for p in ("hyper_viral", "balanced", "cinematic"):
        if p not in pacing_cycle:
            pacing_cycle.append(p)

    pos_cycle = [str(template.get("caption_position") or "smart")]
    for pos in ("smart", "bottom", "middle", "top"):
        if pos not in pos_cycle:
            pos_cycle.append(pos)

    bg_base = str(mr_opts.get("bg_removal_mode") or template.get("bg_removal_mode") or "none")
    bg_cycle = [bg_base] + [m for m in ("face_cutout", "full_frame", "none") if m != bg_base]
    troll_base = str(mr_opts.get("troll_frequency") or template.get("troll_frequency") or "elevate_emotion")
    troll_cycle = [troll_base] + [f for f in ("elevate_emotion", "smart_troll", "heavy", "none") if f != troll_base]

    accents = [str(template.get("title_accent") or "amber"), "cyan", "crimson", "emerald"]

    local_tracks = sorted(f for f in os.listdir(music_dir) if f.endswith(".mp3")) if os.path.exists(music_dir) else []
    base_music = str(template.get("music_track") or "auto_smart")
    if base_music in ("none", "no_music") or (template.get("music_preference") == "no_music" and base_music not in ("auto_smart", "keep_original")) or (tpl_type == "movie_review" and base_music == "none"):
        music_cycle = ["none"]
    elif base_music == "keep_original":
        music_cycle = ["keep_original"] + (local_tracks[:3] if "music" in axes and local_tracks else [])
    elif "music" in axes and local_tracks:
        music_cycle = [base_music] + [t for t in local_tracks if t != base_music]
    else:
        music_cycle = [base_music]

    effective_prompt = (topic_prompt or template.get("prompt_template") or template.get("video_mood") or "Visual story").strip()
    hook_variants = _generate_variation_hooks(
        llm_director=llm_director,
        topic_prompt=effective_prompt,
        language=eff_lang,
        script_style=eff_script,
        count=count if "hooks" in axes else 1,
    )

    configs: List[Dict[str, Any]] = []
    for i in range(count):
        h_pack = hook_variants[i % len(hook_variants)] if "hooks" in axes else hook_variants[0]
        v_preset = preset_cycle[i % len(preset_cycle)] if ("caption_preset" in axes or i == 0) else preset_cycle[0]
        v_pacing = pacing_cycle[i % len(pacing_cycle)] if ("pacing" in axes and i > 0) else pacing_cycle[0]
        v_pos = pos_cycle[i % len(pos_cycle)] if ("caption_position" in axes and i > 0) else pos_cycle[0]
        v_music = music_cycle[i % len(music_cycle)] if ("music" in axes and i > 0) else music_cycle[0]
        v_accent = accents[i % len(accents)] if i > 0 else accents[0]
        v_bg = bg_cycle[i % len(bg_cycle)] if ("bg_removal_mode" in axes and i > 0) else bg_base
        v_troll = troll_cycle[i % len(troll_cycle)] if ("troll_frequency" in axes and i > 0) else troll_base

        ordered_clips = list(clip_names)
        if len(ordered_clips) > 1 and i % 2 == 1 and "pacing" in axes:
            ordered_clips = ordered_clips[1:] + ordered_clips[:1]

        lbl = (
            f"V{i + 1}: {v_bg.replace('_', ' ').title()} / {v_troll.upper()} Trolls / {v_preset.upper()}"
            if tpl_type == "movie_review"
            else (f"V{i + 1}: Qwen-SVG ({str(mr_opts.get('svg_style') or 'realistic_vector')})" if tpl_type == "qwen_svg" else f"V{i + 1}: {h_pack['angle']} / {v_preset.upper()}")
        )

        configs.append({
            "index": i + 1,
            "template_type": tpl_type,
            "label": lbl,
            "angle": h_pack["angle"],
            "language": eff_lang,
            "script_style": eff_script,
            "aspect_ratio": str(template.get("aspect_ratio") or "9:16"),
            "caption_preset": v_preset,
            "caption_position": v_pos,
            "caption_scale": float(template.get("caption_scale") or 1.0),
            "caption_mode": ("none" if v_preset == "none" else str(template.get("caption_mode") or "speech_only")),
            "pacing_mode": v_pacing,
            "target_duration": float(template.get("target_duration") or (60.0 if tpl_type == "movie_review" else 24.0)),
            "music_track": v_music,
            "bgm_volume": float(template.get("bgm_volume") or 0.14),
            "enable_title_card": bool(template.get("enable_title_card", True)),
            "enable_end_credits": bool(template.get("enable_end_credits", True)),
            "enable_blur_in": bool(template.get("enable_blur_in", True)),
            "enable_fades": bool(template.get("enable_fades", True)),
            "enable_watermark": bool(template.get("enable_watermark", False)),
            "watermark": str(template.get("watermark") or "none"),
            "watermark_position": str(template.get("watermark_position") or "top_right"),
            "title_accent": v_accent,
            "clips": ordered_clips,
            "headline": h_pack["headline"],
            "subtitle": h_pack["subtitle"],
            "custom_caption_lines": h_pack["caption_lines"],
            "social_caption": h_pack["social_caption"],
            "hashtags": h_pack["hashtags"],
            "topic_prompt": effective_prompt,
            # Movie Review + Trolls settings
            "movie_name": str(mr_opts.get("movie_name") or "").strip(),
            "industry": str(mr_opts.get("industry") or "").strip(),
            "release_year": str(mr_opts.get("release_year") or "").strip(),
            "trailer_url": str(mr_opts.get("trailer_url") or "").strip(),
            "local_trailer_file": str(mr_opts.get("local_trailer_file") or "").strip(),
            "bg_removal_mode": v_bg,
            "chroma_color": str(mr_opts.get("chroma_color") or template.get("chroma_color") or "auto"),
            "chroma_similarity": float(mr_opts.get("chroma_similarity") or template.get("chroma_similarity") or 0.28),
            "intro_style": str(mr_opts.get("intro_style") or template.get("intro_style") or "kinetic_spotlight"),
            "pinned_shot_indices": mr_opts.get("pinned_shot_indices") or [],
            "troll_frequency": v_troll,
            "troll_prefs": mr_opts.get("troll_prefs") or template.get("troll_prefs") or {},
            "sequence_blocks": mr_opts.get("sequence_blocks") or template.get("sequence_blocks") or ["hook", "intro", "review_body", "outro"],
            "custom_intro_clip": str(mr_opts.get("custom_intro_clip") or template.get("custom_intro_clip") or "").strip(),
            "custom_outro_clip": str(mr_opts.get("custom_outro_clip") or template.get("custom_outro_clip") or "").strip(),
            "narrator_mode": str(mr_opts.get("narrator_mode") or template.get("narrator_mode") or ""),
            "voice_id": str(mr_opts.get("voice_id") or template.get("voice_id") or "").strip(),
            "script_tone": str(mr_opts.get("script_tone") or template.get("script_tone") or "viral_hook").strip(),
            "lang_mix": str(mr_opts.get("lang_mix") or template.get("lang_mix") or "natural_mix").strip(),
            "custom_beats": mr_opts.get("custom_beats") or template.get("custom_beats") or None,
            "announcer_clip": str(mr_opts.get("announcer_clip") or template.get("announcer_clip") or "").strip(),
            "part_mode": str(template.get("part_mode") or "part1_cliffhanger"),
            "reframe_mode": str(template.get("reframe_mode") or "dynamic"),
            # Qwen-SVG standalone template settings
            "svg_code": str(mr_opts.get("svg_code") or template.get("svg_code") or ""),
            "svg_prompt": str(mr_opts.get("svg_prompt") or topic_prompt or template.get("prompt_template") or ""),
            "svg_style": str(mr_opts.get("svg_style") or template.get("svg_style") or "realistic_vector"),
            "svg_title": str(mr_opts.get("svg_title") or template.get("svg_title") or ""),
            "svg_subtitle": str(mr_opts.get("svg_subtitle") or template.get("svg_subtitle") or ""),
            "svg_audio": bool(mr_opts.get("svg_audio", True)),
            "svg_research_web": bool(mr_opts.get("svg_research_web", True)),
            "svg_mode": str(mr_opts.get("svg_mode") or "storyboard"),
            # Visualize interactive CAD / educational explainer settings
            "viz_preset": str(mr_opts.get("viz_preset") or template.get("viz_preset") or "turbofan-studio").strip(),
            "viz_topic": str(mr_opts.get("viz_topic") or topic_prompt or "").strip(),
            "viz_theme": str(mr_opts.get("viz_theme") or "dark").strip(),
        })
    return configs


async def run_batch_variation_job(
    job_id: str,
    variation_configs: List[Dict[str, Any]],
    resolve_clip_fn: Any,
    media_info_fn: Any,
    temp_dir: str,
    music_dir: str,
    watermark_dir: str,
) -> None:
    """Executes all variation renders sequentially in background with live progress telemetry."""
    from video_editor.editor_pipeline import VideoEditorPipeline
    from video_editor.multi_clip_composer import MultiClipComposer
    from video_editor.title_credits_renderer import render_title_card_mp4, render_end_credits_mp4
    from video_editor.low_spec_optimizer import HardwareOptimizer
    from main import load_config

    HardwareOptimizer.apply_runtime_memory_caps()
    job = STUDIO_JOBS[job_id]
    STUDIO_JOB_CONTROLS.setdefault(job_id, "running")
    job["status"] = "running"
    total = max(1, len(variation_configs))
    config = load_config()

    for idx, vcfg in enumerate(variation_configs):
        if check_job_control_sync(job_id) == "cancelled":
            job["status"] = "cancelled"
            job["current_step"] = "Render cancelled by user."
            return
        var_rec = job["variations"][idx]
        var_rec["status"] = "rendering"
        job["current_step"] = f"Rendering {vcfg['label']} ({idx + 1}/{total})..."
        job["progress_pct"] = max(int(job.get("progress_pct") or 0), int((idx / total) * 100))

        temp_to_clean: List[str] = []
        try:
            def _ctrl_poll() -> str:
                return STUDIO_JOB_CONTROLS.get(job_id, "running")

            if vcfg.get("template_type") == "movie_review":
                from video_editor.llm_director import LLMDirector
                from video_editor.movie_review_director import render_movie_review_short

                narr_mode_rev = str(vcfg.get("narrator_mode") or "uploaded_announcer").strip().lower()
                review_path = resolve_clip_fn(vcfg["clips"][0]) if vcfg.get("clips") else ""
                if (not review_path or not os.path.exists(review_path)) and narr_mode_rev not in ("natural", "ai_voiceover"):
                    raise FileNotFoundError(f"Review video not found: {(vcfg.get('clips') or [''])[0]}")

                local_tr_path = resolve_clip_fn(vcfg["local_trailer_file"]) if vcfg.get("local_trailer_file") else None
                custom_intro_p = resolve_clip_fn(vcfg["custom_intro_clip"]) if vcfg.get("custom_intro_clip") else None
                custom_outro_p = resolve_clip_fn(vcfg["custom_outro_clip"]) if vcfg.get("custom_outro_clip") else None

                wm_path = None
                if vcfg["enable_watermark"] and vcfg["watermark"] and vcfg["watermark"] != "none":
                    cand_w = os.path.join(watermark_dir, vcfg["watermark"])
                    if os.path.exists(cand_w):
                        wm_path = cand_w

                m_track = vcfg["music_track"]
                eff_music = m_track if m_track in ("keep_original", "auto_smart") else (
                    os.path.join(music_dir, m_track) if (m_track and m_track != "none" and os.path.exists(os.path.join(music_dir, m_track))) else None
                )
                out_name = f"mrev_{job_id}_v{idx + 1}_{vcfg['language']}_{vcfg['caption_preset']}.mp4"

                def _mr_progress(sub_pct: int, msg: str) -> None:
                    base_p = int((idx / total) * 100)
                    span_p = max(1, int(100 / total))
                    job["progress_pct"] = min(98, base_p + int((sub_pct / 100.0) * span_p))
                    job["current_step"] = f"V{idx + 1}/{total}: {msg}"

                mr_res = await asyncio.to_thread(
                    render_movie_review_short,
                    review_video_path=review_path,
                    movie_name=vcfg.get("movie_name") or "",
                    industry=vcfg.get("industry") or "",
                    release_year=vcfg.get("release_year") or "",
                    trailer_url=vcfg.get("trailer_url") or None,
                    language=vcfg["language"],
                    script_style=vcfg["script_style"],
                    aspect_ratio=vcfg["aspect_ratio"],
                    caption_preset=vcfg["caption_preset"],
                    caption_position=vcfg["caption_position"],
                    caption_scale=float(vcfg.get("caption_scale") or 1.0),
                    bg_removal_mode=vcfg.get("bg_removal_mode", "none"),
                    troll_frequency=vcfg.get("troll_frequency", "medium"),
                    sequence_blocks=vcfg.get("sequence_blocks") or ["hook", "intro", "review_body", "outro"],
                    custom_intro_path=custom_intro_p,
                    custom_outro_path=custom_outro_p,
                    music_track=eff_music,
                    bgm_volume=vcfg["bgm_volume"],
                    enable_watermark=bool(wm_path),
                    watermark_path=wm_path,
                    output_filename=out_name,
                    llm_director=LLMDirector(),
                    temp_dir=temp_dir,
                    output_dir="output",
                    local_trailer_path=local_tr_path,
                    chroma_color=vcfg.get("chroma_color", "auto"),
                    chroma_similarity=float(vcfg.get("chroma_similarity", 0.28)),
                    intro_style=vcfg.get("intro_style", "none"),
                    pinned_shot_indices=vcfg.get("pinned_shot_indices") or None,
                    enable_title_card=bool(vcfg.get("enable_title_card", False)),
                    enable_end_credits=bool(vcfg.get("enable_end_credits", False)),
                    progress_cb=_mr_progress,
                    target_duration=float(vcfg.get("target_duration") or 60.0),
                    control_cb=_ctrl_poll,
                    narrator_mode=narr_mode_rev,
                    voice_id=vcfg.get("voice_id") or "",
                    lang_mix=vcfg.get("lang_mix") or "natural_mix",
                    troll_prefs=vcfg.get("troll_prefs") or None,
                )
                if _ctrl_poll() == "cancelled":
                    raise RuntimeError("Render cancelled by user.")
                rendered_file = os.path.basename(mr_res["video_path"])
                saved_rec = export_and_register_saved_work(
                    mr_res["video_path"],
                    title=mr_res.get("hook_text") or vcfg.get("movie_name") or vcfg["headline"],
                    template_name=vcfg.get("label") or "Movie Review + Trolls",
                    duration=mr_res.get("duration", 60.0),
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": rendered_file,
                    "video_url": f"/media/{rendered_file}",
                    "download_url": f"/api/editor/download/{rendered_file}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": mr_res.get("hook_text") or vcfg["headline"],
                    "caption": mr_res.get("caption") or vcfg["social_caption"],
                    "hashtags": mr_res.get("hashtags") or vcfg["hashtags"],
                    "transcript": mr_res.get("transcript", ""),
                    "duration": mr_res.get("duration", 60.0),
                    "trailer_match_note": mr_res.get("trailer_match_note", ""),
                    "trolls_inserted": mr_res.get("trolls_inserted", 0),
                    "music_track": os.path.basename(str(mr_res.get("music_track") or vcfg["music_track"])),
                })
                job["completed_variations"] += 1
                continue

            elif vcfg.get("template_type") == "visualize":
                from video_editor.visualize_engine import resolve_visualize_html, render_visualize_lesson_to_mp4
                from video_editor.llm_director import LLMDirector

                dur = max(4.0, min(1800.0, float(vcfg.get("target_duration") or 18.0)))
                ar = vcfg.get("aspect_ratio") or "16:9"
                viz_preset = str(vcfg.get("viz_preset") or "turbofan-studio").strip()
                viz_topic = str(vcfg.get("viz_topic") or "").strip()
                viz_theme = str(vcfg.get("viz_theme") or "dark").strip()
                out_name = f"viz_{job_id}_v{idx + 1}.mp4"
                out_dir = os.path.abspath("output")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                def _viz_prog(pct: int, msg: str) -> None:
                    job["progress_pct"] = max(1, min(99, int(pct)))
                    job["message"] = msg
                    var_rec["stage"] = msg

                _viz_prog(12, f"Building interactive 3D/Diagram Visualize stage ({viz_preset})...")
                resolved = await asyncio.to_thread(
                    resolve_visualize_html,
                    viz_preset,
                    viz_topic,
                    viz_theme,
                    LLMDirector(),
                )
                src_input = resolved.get("file_path") or resolved.get("html") or ""
                _viz_prog(28, f"Capturing WebGL/SVG steps across {int(dur)}s...")
                await asyncio.to_thread(
                    render_visualize_lesson_to_mp4,
                    src_input,
                    out_path,
                    dur,
                    24,
                    ar,
                    viz_theme,
                    _viz_prog,
                )
                saved_rec = export_and_register_saved_work(
                    out_path,
                    title=(resolved.get("title") or viz_topic or viz_preset or "Visualize Explainer")[:48],
                    template_name="Visualize Interactive 3D & Explainer Studio",
                    duration=dur,
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": out_name,
                    "video_url": f"/media/{out_name}",
                    "download_url": f"/api/editor/download/{out_name}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": resolved.get("title") or "Visualize Explainer",
                    "caption": viz_topic or resolved.get("title") or "Interactive 3D Visualization",
                    "hashtags": "#visualize #3d #educational #cinecut",
                    "duration": dur,
                    "trolls_inserted": 0,
                    "music_track": "Visual Only",
                })
                job["completed_variations"] += 1
                continue

            elif vcfg.get("template_type") == "movie_recap":
                from video_editor.llm_director import LLMDirector
                from video_editor.movie_recap_director import render_movie_recap_video, dicts_to_beats

                resolved_clips = [(c, resolve_clip_fn(c), media_info_fn(resolve_clip_fn(c) or "")) for c in vcfg["clips"] if resolve_clip_fn(c)]
                if not resolved_clips:
                    raise FileNotFoundError(f"Movie file not found: {vcfg['clips'][0]}")

                narr_mode = vcfg.get("narrator_mode") or "natural"
                ann_clip_name = vcfg.get("announcer_clip") or ""
                announcer_path = resolve_clip_fn(ann_clip_name) if ann_clip_name else None

                # If user picked Uploaded / Live Dubbing Announcer Track with 2+ clips without choosing explicitly,
                # treat the shorter/audio track as announcer and the longer video as full movie
                if narr_mode in ("uploaded_announcer", "live_dubbing") and not announcer_path and len(resolved_clips) >= 2:
                    audio_cands = [x for x in resolved_clips if (x[2].get("media_type") == "audio" or str(x[0]).lower().endswith((".mp3", ".wav", ".m4a", ".webm")))]
                    if audio_cands:
                        announcer_path = audio_cands[0][1]
                    else:
                        by_dur = sorted(resolved_clips, key=lambda x: float((x[2] or {}).get("duration") or 0.0))
                        announcer_path = by_dur[0][1]

                movie_cands = [x[1] for x in resolved_clips if x[1] != announcer_path]
                movie_path = movie_cands[0] if movie_cands else resolved_clips[0][1]
                custom_beats_obj = dicts_to_beats(vcfg["custom_beats"]) if vcfg.get("custom_beats") else None

                m_track = vcfg["music_track"]
                eff_music = (
                    os.path.join(music_dir, m_track)
                    if (m_track and m_track not in ("none", "auto_smart", "keep_original") and os.path.exists(os.path.join(music_dir, m_track)))
                    else os.path.join(music_dir, "hitman.mp3")
                )
                out_name = f"mrecap_{job_id}_v{idx + 1}_{vcfg['language']}.mp4"

                def _rc_progress(sub_pct: int, msg: str) -> None:
                    base_p = int((idx / total) * 100)
                    span_p = max(1, int(100 / total))
                    job["progress_pct"] = min(98, base_p + int((sub_pct / 100.0) * span_p))
                    job["current_step"] = f"V{idx + 1}/{total}: {msg}"

                rc_res = await asyncio.to_thread(
                    render_movie_recap_video,
                    movie_video_path=movie_path,
                    movie_name=vcfg.get("movie_name") or vcfg.get("topic_prompt") or "Movie",
                    industry=vcfg.get("industry") or "South Korea",
                    release_year=vcfg.get("release_year") or "2026",
                    language=vcfg["language"],
                    part=1,
                    num_parts=1 if vcfg.get("part_mode") == "full_movie" else 2,
                    target_duration=float(vcfg.get("target_duration") or 265.0),
                    aspect_ratio=vcfg["aspect_ratio"],
                    caption_preset=vcfg.get("caption_preset") or "slumart",
                    caption_position=vcfg.get("caption_position") or "bottom",
                    caption_scale=float(vcfg.get("caption_scale") or 1.0),
                    music_track=None if m_track == "none" else eff_music,
                    bgm_volume=float(vcfg.get("bgm_volume") or 0.085),
                    output_filename=out_name,
                    llm_director=LLMDirector(),
                    custom_beats=custom_beats_obj,
                    temp_dir=os.path.join(temp_dir, f"recap_{job_id}_{idx + 1}"),
                    output_dir="output",
                    progress_cb=_rc_progress,
                    narrator_mode=narr_mode,
                    voice_id=vcfg.get("voice_id") or "",
                    announcer_media_path=announcer_path,
                    control_cb=_ctrl_poll,
                    script_tone=vcfg.get("script_tone") or "viral_hook",
                    lang_mix=vcfg.get("lang_mix") or "natural_mix",
                    script_style=vcfg.get("script_style") or "native",
                )
                rendered_file = os.path.basename(rc_res["output_path"])
                saved_rec = export_and_register_saved_work(
                    rc_res["output_path"],
                    title=f"{vcfg.get('movie_name') or 'Movie'} — Part 1 Recap",
                    template_name="Movie Recap",
                    duration=rc_res.get("duration", 260.0),
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": rendered_file,
                    "video_url": f"/media/{rendered_file}",
                    "download_url": f"/api/editor/download/{rendered_file}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": f"{vcfg.get('movie_name') or 'Movie'} — Part 1 Recap",
                    "caption": vcfg["social_caption"],
                    "hashtags": vcfg["hashtags"],
                    "duration": rc_res.get("duration", 260.0),
                    "trolls_inserted": 0,
                    "music_track": os.path.basename(str(eff_music)) if eff_music else "none",
                })
                job["completed_variations"] += 1
                continue

            elif vcfg.get("template_type") == "visualize":
                from video_editor.visualize_engine import resolve_visualize_html, render_visualize_lesson_to_mp4
                from video_editor.llm_director import LLMDirector

                dur = max(4.0, min(1800.0, float(vcfg.get("target_duration") or 18.0)))
                ar = vcfg.get("aspect_ratio") or "16:9"
                viz_preset = str(vcfg.get("viz_preset") or "turbofan-studio").strip()
                viz_topic = str(vcfg.get("viz_topic") or "").strip()
                viz_theme = str(vcfg.get("viz_theme") or "dark").strip()
                out_name = f"viz_{job_id}_v{idx + 1}.mp4"
                out_dir = os.path.abspath("output")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                def _viz_prog(pct: int, msg: str) -> None:
                    job["progress_pct"] = max(1, min(99, int(pct)))
                    job["message"] = msg
                    var_rec["stage"] = msg

                _viz_prog(12, f"Building interactive 3D/Diagram Visualize stage ({viz_preset})...")
                resolved = await asyncio.to_thread(
                    resolve_visualize_html,
                    viz_preset,
                    viz_topic,
                    viz_theme,
                    LLMDirector(),
                )
                src_input = resolved.get("file_path") or resolved.get("html") or ""
                _viz_prog(28, f"Capturing WebGL/SVG steps across {int(dur)}s...")
                await asyncio.to_thread(
                    render_visualize_lesson_to_mp4,
                    src_input,
                    out_path,
                    dur,
                    24,
                    ar,
                    viz_theme,
                    _viz_prog,
                )
                saved_rec = export_and_register_saved_work(
                    out_path,
                    title=(resolved.get("title") or viz_topic or viz_preset or "Visualize Explainer")[:48],
                    template_name="Visualize Interactive 3D & Explainer Studio",
                    duration=dur,
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": out_name,
                    "video_url": f"/media/{out_name}",
                    "download_url": f"/api/editor/download/{out_name}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": resolved.get("title") or "Visualize Explainer",
                    "caption": viz_topic or resolved.get("title") or "Interactive 3D Visualization",
                    "hashtags": "#visualize #3d #educational #cinecut",
                    "duration": dur,
                    "trolls_inserted": 0,
                    "music_track": "Visual Only",
                })
                job["completed_variations"] += 1
                continue

            elif vcfg.get("template_type") == "qwen_svg":
                from video_editor.llm_director import LLMDirector
                from video_editor.qwen_svg_engine import QwenSVGHarness, render_svg_to_mp4, render_storyboard_to_mp4

                dur = max(1.5, min(14400.0, float(vcfg.get("target_duration") or 5.0)))
                ar = vcfg.get("aspect_ratio") or "9:16"
                svg_code = (vcfg.get("svg_code") or "").strip()
                svg_mode = str(vcfg.get("svg_mode") or "storyboard").strip().lower()
                def _svg_prog(p: int, m: str) -> None:
                    job["progress_pct"] = max(job.get("progress_pct", 0), min(97, int(p)))
                    job["current_step"] = f"V{idx + 1}/{total}: {m}"

                out_name = f"qsvg_{job_id}_v{idx + 1}.mp4"
                out_dir = os.path.abspath("output")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                if svg_mode == "storyboard" and bool(vcfg.get("svg_research_web", True)):
                    _svg_prog(12, "Decomposing prompt -> Knowledge DB objects, IK joints & physics...")
                    harness = QwenSVGHarness(llm_director=LLMDirector())
                    sb = await asyncio.to_thread(
                        harness.generate_video_storyboard,
                        vcfg.get("svg_prompt") or "Creative animated vector art",
                        vcfg.get("svg_style") or "realistic_vector",
                        ar,
                        vcfg.get("svg_title") or "",
                        vcfg.get("svg_subtitle") or "",
                        dur,
                        bool(vcfg.get("svg_audio", True)),
                        True,
                        _svg_prog,
                    )
                    await asyncio.to_thread(render_storyboard_to_mp4, sb["beats"], out_path, 24, ar, _svg_prog)
                else:
                    if "<svg" not in svg_code.lower():
                        _svg_prog(22, "Researching visual references & synthesizing live SVG...")
                        harness = QwenSVGHarness(llm_director=LLMDirector())
                        gen = await asyncio.to_thread(
                            harness.generate_svg,
                            vcfg.get("svg_prompt") or "Creative animated vector art",
                            vcfg.get("svg_style") or "realistic_vector",
                            ar,
                            vcfg.get("svg_title") or "",
                            vcfg.get("svg_subtitle") or "",
                            dur,
                            bool(vcfg.get("svg_audio", True)),
                            bool(vcfg.get("svg_research_web", True)),
                        )
                        svg_code = gen["svg"]
                    await asyncio.to_thread(render_svg_to_mp4, svg_code, out_path, dur, 24, ar, _svg_prog)
                saved_rec = export_and_register_saved_work(
                    out_path,
                    title=(vcfg.get("svg_title") or vcfg.get("svg_prompt") or "Qwen-SVG Motion Art")[:48],
                    template_name="Qwen-SVG AI Motion Graphics",
                    duration=dur,
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": out_name,
                    "video_url": f"/media/{out_name}",
                    "download_url": f"/api/editor/download/{out_name}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": vcfg.get("svg_title") or "Qwen-SVG AI Motion Art",
                    "caption": vcfg.get("svg_prompt") or vcfg["social_caption"],
                    "hashtags": "#qwen #svg #cinecut #ai",
                    "duration": dur,
                    "trolls_inserted": 0,
                    "music_track": "CodeAudio C-DCT",
                })
                job["completed_variations"] += 1
                continue

            elif vcfg.get("template_type") == "visualize":
                from video_editor.visualize_engine import resolve_visualize_html, render_visualize_lesson_to_mp4
                from video_editor.llm_director import LLMDirector

                dur = max(4.0, min(1800.0, float(vcfg.get("target_duration") or 18.0)))
                ar = vcfg.get("aspect_ratio") or "16:9"
                viz_preset = str(vcfg.get("viz_preset") or "turbofan-studio").strip()
                viz_topic = str(vcfg.get("viz_topic") or "").strip()
                viz_theme = str(vcfg.get("viz_theme") or "dark").strip()
                out_name = f"viz_{job_id}_v{idx + 1}.mp4"
                out_dir = os.path.abspath("output")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                def _viz_prog(pct: int, msg: str) -> None:
                    job["progress_pct"] = max(1, min(99, int(pct)))
                    job["message"] = msg
                    var_rec["stage"] = msg

                _viz_prog(12, f"Building interactive 3D/Diagram Visualize stage ({viz_preset})...")
                resolved = await asyncio.to_thread(
                    resolve_visualize_html,
                    viz_preset,
                    viz_topic,
                    viz_theme,
                    LLMDirector(),
                )
                src_input = resolved.get("file_path") or resolved.get("html") or ""
                _viz_prog(28, f"Capturing WebGL/SVG steps across {int(dur)}s...")
                await asyncio.to_thread(
                    render_visualize_lesson_to_mp4,
                    src_input,
                    out_path,
                    dur,
                    24,
                    ar,
                    viz_theme,
                    _viz_prog,
                )
                saved_rec = export_and_register_saved_work(
                    out_path,
                    title=(resolved.get("title") or viz_topic or viz_preset or "Visualize Explainer")[:48],
                    template_name="Visualize Interactive 3D & Explainer Studio",
                    duration=dur,
                )
                var_rec.update({
                    "status": "completed",
                    "output_video": out_name,
                    "video_url": f"/media/{out_name}",
                    "download_url": f"/api/editor/download/{out_name}",
                    "saved_path": saved_rec["saved_path"],
                    "export_dir": saved_rec["export_dir"],
                    "hook_text": resolved.get("title") or "Visualize Explainer",
                    "caption": viz_topic or resolved.get("title") or "Interactive 3D Visualization",
                    "hashtags": "#visualize #3d #educational #cinecut",
                    "duration": dur,
                    "trolls_inserted": 0,
                    "music_track": "Visual Only",
                })
                job["completed_variations"] += 1
                continue

            target_w, target_h = resolve_aspect_dimensions(vcfg["aspect_ratio"])
            clip_paths: List[str] = []
            clip_cfgs: List[Dict[str, Any]] = []
            src_infos: List[Dict[str, Any]] = []

            for clip_idx, fname in enumerate(vcfg["clips"]):
                p = resolve_clip_fn(fname)
                if not p or not os.path.exists(p):
                    raise FileNotFoundError(f"Clip not found: {fname}")
                info = media_info_fn(p)
                src_infos.append({"filename": fname, "path": p, **info})

            # Distribute target_duration evenly across clips cleanly
            main_dur = max(4.0, float(vcfg["target_duration"]))
            per_clip_budget = max(2.2, main_dur / max(1, len(src_infos)))

            for clip_idx, s_info in enumerate(src_infos):
                p = s_info["path"]
                mtype = s_info.get("media_type", "video")
                if mtype == "image":
                    img_out = os.path.join(temp_dir, f"temp_tpl_img_{job_id}_{idx}_{clip_idx}.mp4")
                    filt = (
                        f"split[bg][fg];"
                        f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},boxblur=25:12,eq=brightness=-0.08[bg_b];"
                        f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fg_f];"
                        f"[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30"
                    )
                    cmd = [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-loop", "1", "-i", p,
                        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-t", f"{per_clip_budget:.2f}", "-vf", filt,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest", img_out,
                    ]
                    await asyncio.to_thread(subprocess.run, cmd, check=True)
                    clip_paths.append(img_out)
                    temp_to_clean.append(img_out)
                    clip_dur = per_clip_budget
                else:
                    raw_dur = float(s_info.get("duration") or per_clip_budget)
                    take_dur = min(raw_dur, per_clip_budget)
                    # Offset slightly on alternate variations for multi-take variety when clip has headroom
                    headroom = max(0.0, raw_dur - take_dur)
                    start_off = min(headroom, round(idx * 1.4, 2)) if len(src_infos) == 1 else 0.0
                    if raw_dur > take_dur + 0.3:
                        trim_out = os.path.join(temp_dir, f"temp_tpl_trim_{job_id}_{idx}_{clip_idx}.mp4")
                        cmd = [
                            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                            "-ss", f"{start_off:.2f}", "-t", f"{take_dur:.2f}",
                            "-i", p, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", trim_out,
                        ]
                        res = await asyncio.to_thread(subprocess.run, cmd)
                        if res.returncode == 0 and os.path.exists(trim_out):
                            clip_paths.append(trim_out)
                            temp_to_clean.append(trim_out)
                            clip_dur = take_dur
                        else:
                            clip_paths.append(p)
                            clip_dur = raw_dur
                    else:
                        clip_paths.append(p)
                        clip_dur = raw_dur

                trans_type = "fade" if vcfg["pacing_mode"] == "cinematic" else ("wipeleft" if clip_idx % 2 == 0 else "fadeblack")
                clip_cfgs.append({
                    "reframe_mode": "smart_auto",
                    "zoom_level": 1.05 if vcfg["pacing_mode"] == "hyper_viral" and clip_idx % 2 == 1 else 1.0,
                    "transition_out": {"type": trans_type if clip_idx < len(src_infos) - 1 else "cut", "duration": 0.35},
                    "_duration": clip_dur,
                })

            # Optional 21st.dev Opening Title Card in target language + aspect ratio
            intro_dur = 0.0
            if vcfg["enable_title_card"]:
                tc_dur = 2.4
                tc_path = os.path.join(temp_dir, f"temp_tpl_title_{job_id}_{idx}.mp4")
                tc_cfg = {
                    "eyebrow": f"{vcfg['angle']} // {vcfg['language'].upper()}",
                    "headline": vcfg["headline"],
                    "accent_word": (vcfg["headline"].split()[-1] if vcfg["headline"].split() else ""),
                    "subtitle": vcfg["subtitle"],
                    "footer_tag": f"TEMPLATE VARIATION {vcfg['index']}",
                    "accent": vcfg["title_accent"],
                    "aspect_ratio": vcfg["aspect_ratio"],
                    "intro_style": vcfg.get("intro_style", "kinetic_spotlight"),
                }
                await asyncio.to_thread(render_title_card_mp4, tc_cfg, tc_path, tc_dur, 30)
                clip_paths.insert(0, tc_path)
                clip_cfgs.insert(0, {
                    "reframe_mode": "center_crop",
                    "zoom_level": 1.0,
                    "target_x": 0.5,
                    "transition_out": {"type": "fade", "duration": 0.35},
                    "_duration": tc_dur,
                })
                temp_to_clean.append(tc_path)
                intro_dur = tc_dur

            # Build timed custom caption lines in target language for AI Narrative mode
            timed_caption_lines: Optional[List[Dict[str, Any]]] = None
            raw_lines = vcfg.get("custom_caption_lines") or []
            if vcfg["caption_mode"] in ("ai_narrative", "custom", "continuous") and raw_lines:
                timed_caption_lines = []
                body_span = max(2.0, main_dur - 0.3)
                step = body_span / max(1, len(raw_lines))
                for l_i, line_txt in enumerate(raw_lines):
                    timed_caption_lines.append({
                        "id": l_i,
                        "start": round(l_i * step + 0.1, 2),
                        "end": round((l_i + 1) * step - 0.1, 2),
                        "text": line_txt,
                    })

            # Optional End Credits Card
            if vcfg["enable_end_credits"]:
                ec_dur = 2.8
                ec_path = os.path.join(temp_dir, f"temp_tpl_credits_{job_id}_{idx}.mp4")
                ec_cfg = {
                    "eyebrow": f"TEMPLATE STUDIO // {vcfg['language'].upper()}",
                    "title": vcfg["headline"][:36],
                    "credits": [
                        {"role": "VARIATION ANGLE", "name": vcfg["angle"]},
                        {"role": "CAPTION PRESET", "name": f"{vcfg['caption_preset'].upper()} ({vcfg['script_style']})"},
                        {"role": "SOURCE CLIPS", "name": ", ".join(vcfg["clips"])[:48]},
                    ],
                    "footer_note": vcfg["subtitle"][:52],
                    "accent": vcfg["title_accent"],
                    "aspect_ratio": vcfg["aspect_ratio"],
                }
                await asyncio.to_thread(render_end_credits_mp4, ec_cfg, ec_path, ec_dur, 30)
                if clip_cfgs:
                    clip_cfgs[-1]["transition_out"] = {"type": "fade", "duration": 0.35}
                clip_paths.append(ec_path)
                clip_cfgs.append({
                    "reframe_mode": "center_crop",
                    "zoom_level": 1.0,
                    "target_x": 0.5,
                    "transition_out": {"type": "cut", "duration": 0.0},
                    "_duration": ec_dur,
                })
                temp_to_clean.append(ec_path)

            composer = MultiClipComposer(temp_dir=temp_dir, target_width=target_w, target_height=target_h)
            if len(clip_paths) > 1:
                stitched_path = os.path.join(temp_dir, f"temp_tpl_stitched_{job_id}_{idx}.mp4")
                video_in = await asyncio.to_thread(composer.stitch_clips, clip_paths, stitched_path, clip_cfgs)
                temp_to_clean.append(stitched_path)
            else:
                norm_path = os.path.join(temp_dir, f"temp_tpl_norm_{job_id}_{idx}.mp4")
                video_in = await asyncio.to_thread(composer.normalize_clip, clip_paths[0], norm_path, "smart_auto", 1.0, None)
                temp_to_clean.append(norm_path)

            m_track = vcfg["music_track"]
            if m_track in ("keep_original", "auto_smart"):
                eff_music = m_track
            elif m_track and m_track != "none":
                cand_m = os.path.join(music_dir, m_track)
                eff_music = cand_m if os.path.exists(cand_m) else "auto_smart"
            else:
                eff_music = None

            wm_path = None
            if vcfg["enable_watermark"] and vcfg["watermark"] and vcfg["watermark"] != "none":
                cand_w = os.path.join(watermark_dir, vcfg["watermark"])
                if os.path.exists(cand_w):
                    wm_path = cand_w

            style_map = {"hyper_viral": "viral_hyper", "balanced": "editorial_doc", "cinematic": "cinematic_warm"}
            editor = VideoEditorPipeline(
                config,
                style_name=style_map.get(vcfg["pacing_mode"], "viral_hyper"),
                target_width=target_w,
                target_height=target_h,
            )
            out_name = f"tpl_{job_id}_v{idx + 1}_{vcfg['language']}_{vcfg['caption_preset']}.mp4"

            res = await asyncio.to_thread(
                editor.process_video,
                input_video_path=video_in,
                music_track=eff_music,
                watermark_path=wm_path,
                enable_blur_in=vcfg["enable_blur_in"],
                enable_fades=vcfg["enable_fades"],
                caption_preset=vcfg["caption_preset"],
                caption_font="Impact",
                caption_position=vcfg["caption_position"],
                caption_scale=float(vcfg.get("caption_scale") or 1.0),
                caption_custom_lines=timed_caption_lines,
                skip_jump_cuts=len(clip_paths) > 1,
                detect_existing_music=False,
                enable_watermark=bool(wm_path),
                watermark_position=vcfg["watermark_position"],
                intro_splash_duration=intro_dur,
                bgm_volume=vcfg["bgm_volume"],
                separate_dialogue_music=True,
                caption_mode=vcfg["caption_mode"],
                language=vcfg["language"],
                script_style=vcfg["script_style"],
                output_filename=out_name,
            )

            rendered_file = os.path.basename(res["video_path"])
            rendered_dur = editor.style_engine.get_video_duration(res["video_path"])
            saved_rec = export_and_register_saved_work(
                res["video_path"],
                title=vcfg["headline"] or res.get("hook_text", "") or rendered_file,
                template_name=vcfg.get("label") or "Studio Video",
                duration=round(rendered_dur, 1),
            )
            var_rec.update({
                "status": "completed",
                "output_video": rendered_file,
                "video_url": f"/media/{rendered_file}",
                "download_url": f"/api/editor/download/{rendered_file}",
                "saved_path": saved_rec["saved_path"],
                "export_dir": saved_rec["export_dir"],
                "hook_text": vcfg["headline"] or res.get("hook_text", ""),
                "caption": vcfg["social_caption"] or res.get("caption", ""),
                "hashtags": res.get("hashtags") or vcfg["hashtags"],
                "transcript": res.get("transcript", ""),
                "duration": round(rendered_dur, 1),
                "music_track": os.path.basename(str(res.get("music_track") or vcfg["music_track"])),
            })
            job["completed_variations"] += 1
        except Exception as exc:
            msg_low = str(exc).lower()
            is_cancel = ("cancelled" in msg_low) or (STUDIO_JOB_CONTROLS.get(job_id) == "cancelled")
            if is_cancel:
                logger.info("Template batch variation %s cancelled by user.", idx + 1)
                var_rec["status"] = "cancelled"
                var_rec["error"] = "Cancelled by user."
            else:
                logger.error("Template batch variation %s failed: %s", idx + 1, exc, exc_info=True)
                var_rec["status"] = "failed"
                var_rec["error"] = str(exc)
        finally:
            HardwareOptimizer.release_memory()
            for tp in temp_to_clean:
                if tp and os.path.exists(tp):
                    try:
                        os.remove(tp)
                    except Exception:
                        pass

    completed = job["completed_variations"]
    if STUDIO_JOB_CONTROLS.get(job_id) == "cancelled":
        job["status"] = "cancelled"
        job["current_step"] = "Render cancelled."
    elif completed == total:
        job["status"] = "completed"
        job["progress_pct"] = 100
        job["current_step"] = f"Finished {completed}/{total} variations."
    elif completed > 0:
        job["status"] = "partial"
        job["progress_pct"] = 100
        job["current_step"] = f"Finished {completed}/{total} variations."
    else:
        job["status"] = "failed"
        job["progress_pct"] = 100
        err_msg = next((v.get("error") for v in job.get("variations", []) if v.get("error")), "Render failed")
        job["error"] = err_msg
        job["current_step"] = f"Failed: {err_msg[:120]}"
