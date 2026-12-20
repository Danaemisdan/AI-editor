"""
Qwen-SVG Multimodal Pure-Code Engine & 1.5B Spatial Scene-Graph Harness
Inspired by QwenLM/Qwen-SVG: unifies Vision (<path>/<linearGradient>/<g>),
Motion (<animateTransform>), Language (<text>), and CodeAudio (<cosine>/<band>)
inside a clean XML-validated SVG document — powered by local Qwen2.5-1.5B-Instruct
structured spatial decomposition + procedural vector compilation.
"""

from __future__ import annotations

import html
import json
import logging
import math
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("video_editor.qwen_svg")

QWEN_SVG_STYLES: Dict[str, Dict[str, Any]] = {
    "realistic_vector": {
        "label": "Realistic Gradient Vector",
        "bg": ("#0f172a", "#1e293b", "#334155"),
        "accent": ("#f59e0b", "#fbbf24"),
        "highlight": "#fef3c7",
        "stroke": "rgba(255,255,255,0.22)",
        "atmosphere": "volumetric",
        "desc": "Layered multi-stop depth gradients, soft specular rims, & warm lighting.",
    },
    "cinematic_noir": {
        "label": "Cinematic Noir Spotlight",
        "bg": ("#050507", "#0d0d12", "#18181f"),
        "accent": ("#ef4444", "#fb7185"),
        "highlight": "#fafafa",
        "stroke": "rgba(255,255,255,0.16)",
        "atmosphere": "noir",
        "desc": "Dramatic film spotlight cones, stark contrast, & thriller mood.",
    },
    "frosted_glass": {
        "label": "21st.dev Frosted Glass",
        "bg": ("#09090b", "#141418", "#1c1c24"),
        "accent": ("#e4e4e7", "#a1a1aa"),
        "highlight": "#ffffff",
        "stroke": "rgba(255,255,255,0.26)",
        "atmosphere": "frosted",
        "desc": "Translucent polycarbonate cards, mesh orbs, & hairline specular borders.",
    },
    "anime_cel": {
        "label": "Anime / Mass Cel-Shaded",
        "bg": ("#1b2342", "#283566", "#3b2d7a"),
        "accent": ("#f97316", "#facc15"),
        "highlight": "#fff7ed",
        "stroke": "#0f172a",
        "atmosphere": "speedlines",
        "desc": "Bold ink outlines, crisp cel shadow planes, vivid cartoon & anime tones.",
    },
    "minimal_swiss": {
        "label": "Minimal Swiss Editorial",
        "bg": ("#0a0a0c", "#121215", "#18181b"),
        "accent": ("#fafafa", "#d4d4d8"),
        "highlight": "#ffffff",
        "stroke": "rgba(250,250,250,0.18)",
        "atmosphere": "grid",
        "desc": "Precision editorial hairlines, Bauhaus geometry, & high-contrast typography.",
    },
    "cyber_neon": {
        "label": "Cyber Neon Bloom",
        "bg": ("#050314", "#110a2e", "#1e1248"),
        "accent": ("#06b6d4", "#ec4899"),
        "highlight": "#e0f2fe",
        "stroke": "rgba(6,182,212,0.5)",
        "atmosphere": "grid_horizon",
        "desc": "Glowing cyber grid horizon, chromatic double-rim neon, & synth bloom.",
    },
}


def _aspect_viewbox(aspect_ratio: str) -> Tuple[int, int]:
    ar = str(aspect_ratio or "9:16").strip()
    if ar == "1:1":
        return 720, 720
    if ar == "16:9":
        return 1280, 720
    return 720, 1280


def _extract_json_block(raw: str) -> Dict[str, Any]:
    txt = str(raw or "").strip()
    m = re.search(r"\{.*\}", txt, re.DOTALL)
    if not m:
        return {}
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _build_cdct_audio_tag(prompt: str, style_key: str, duration: float = 3.0) -> str:
    """Encodes lightweight Qwen-SVG CodeAudio metadata (<cosine> + <band>) playable in UI via WebAudio."""
    mood_freqs = {
        "realistic_vector": [220.0, 277.18, 329.63, 440.0],
        "cinematic_noir": [110.0, 130.81, 164.81, 220.0],
        "frosted_glass": [261.63, 329.63, 392.00, 493.88],
        "anime_cel": [293.66, 369.99, 440.00, 587.33],
        "minimal_swiss": [196.00, 246.94, 293.66, 392.00],
        "cyber_neon": [146.83, 220.00, 293.66, 349.23],
    }
    freqs = mood_freqs.get(style_key, mood_freqs["realistic_vector"])
    notes = "".join(f'<cosine t="{idx * 0.22:.2f}" dur="0.75" f="{freq:.2f}" a="0.18" />' for idx, freq in enumerate(freqs))
    cos_vals = " ".join(f"{math.cos(idx * 0.65) * 0.45:.3f}" for idx in range(8))
    return (
        f'<g id="qwen-svg-audio" data-duration="{duration:.1f}" data-style="{html.escape(style_key)}">\n'
        f'    {notes}\n'
        f'    <band type="ambient-air" gain="0.08" cutoff="1200" coeffs="{cos_vals}" />\n'
        f'  </g>'
    )


class QwenSVGHarness:
    """
    2-stage Qwen2.5-1.5B-Instruct Spatial Scene-Graph -> Vector Compiler Harness:
      Stage 1: Qwen2.5-1.5B decomposes any prompt into an explicit Spatial Scene Graph JSON
               (character morphology, colors, pose, table/surface, foreground food/objects, mood).
      Stage 2: Compiles the Scene Graph into proportional, multi-layer vector SVG geometry
               (faces, expressions, hands, plates, food, vehicles, buildings, nature, glow & SMIL).
    """

    def __init__(self, llm_director: Any = None) -> None:
        self.llm_director = llm_director

    def _should_show_text_card(self, prompt: str, title_override: str, subtitle_override: str) -> bool:
        if (title_override or "").strip() or (subtitle_override or "").strip():
            return True
        p_low = str(prompt or "").lower()
        return any(k in p_low for k in (
            "title card", "poster", "chapter", "bumper", "end card", "thumbnail",
            "intro card", "banner", "recap cover", "quote", "logo",
        ))

    def _plan_scene_graph(self, prompt: str, style_key: str, aspect_ratio: str) -> Dict[str, Any]:
        clean_p = re.sub(r"\s+", " ", str(prompt or "Cinematic Film Scene")).strip()
        p_low = clean_p.lower()
        palette = QWEN_SVG_STYLES.get(style_key, QWEN_SVG_STYLES["realistic_vector"])
        words = [w for w in re.findall(r"[A-Za-z0-9\u0c00-\u0c7f\u0900-\u097f']+", clean_p) if w.lower() not in ("i", "want", "make", "create", "generate", "draw", "svg", "an", "a", "the", "from", "his", "her")]
        default_title = " ".join(words[:4]).upper() if words else "CINECUT VISUAL"

        sg: Dict[str, Any] = {
            "eyebrow": f"QWEN-SVG // {palette['label'].upper()}",
            "title": default_title[:36],
            "subtitle": clean_p[:84],
            "motion": "float_zoom",
            "surface": "none",
            "subject_kind": "none",
            "primary_color": palette["accent"][0],
            "secondary_color": "#ffffff",
            "prop_kind": "none",
            "ear_style": "none",
            "has_whiskers": False,
            "has_collar_bell": False,
            "backdrop_motif": "abstract",
        }

        # Deterministic semantic hints as guardrail alongside 1.5B reasoning
        if any(k in p_low for k in ("doraemon", "robot cat", "cat robot", "cat", "kitty", "neko")):
            sg["subject_kind"] = "round_cat_robot" if any(k in p_low for k in ("doraemon", "robot", "cat")) else "cute_character"
            sg["primary_color"] = "#1E90FF" if "doraemon" in p_low else "#f59e0b"
            sg["secondary_color"] = "#FFFDF9"
            sg["ear_style"] = "none" if "doraemon" in p_low else "cat"
            sg["has_whiskers"] = True
            sg["has_collar_bell"] = ("doraemon" in p_low or "collar" in p_low or "bell" in p_low)
        elif any(k in p_low for k in ("bunny", "rabbit", "bear", "panda", "dog", "puppy", "character", "boy", "girl", "hero", "person", "man", "woman", "cartoon", "chibi", "anime")):
            sg["subject_kind"] = "cute_character" if any(k in p_low for k in ("bunny", "rabbit", "bear", "panda", "dog", "puppy", "cartoon", "chibi")) else "hero_silhouette"
            if "bunny" in p_low or "rabbit" in p_low:
                sg["ear_style"] = "bunny"
                sg["primary_color"] = "#f4f4f5"
            elif "panda" in p_low:
                sg["ear_style"] = "round"
                sg["primary_color"] = "#f4f4f5"
            elif "bear" in p_low or "dog" in p_low:
                sg["ear_style"] = "round"
                sg["primary_color"] = "#d97706"

        if any(k in p_low for k in ("pancake", "waffle", "cake", "burger", "pizza", "breakfast", "dorayaki")):
            sg["prop_kind"] = "pancake_plate"
            sg["surface"] = "table"
        elif any(k in p_low for k in ("plate", "food", "eat", "eating", "dinner", "lunch", "meal", "rice", "noodle")):
            sg["prop_kind"] = "plate_food"
            sg["surface"] = "table"
        elif any(k in p_low for k in ("coffee", "tea", "cup", "mug", "drink")):
            sg["prop_kind"] = "cup_drink"
            sg["surface"] = "table"

        if any(k in p_low for k in ("car", "chase", "road", "highway", "drive", "race")):
            sg["subject_kind"] = "sports_car"
            sg["surface"] = "road"
            sg["backdrop_motif"] = "highway_chase"
        elif any(k in p_low for k in ("city", "skyline", "building", "mumbai", "tokyo", "street")):
            sg["backdrop_motif"] = "city_skyline"
        elif any(k in p_low for k in ("mountain", "sunrise", "sunset", "ocean", "forest", "river")):
            sg["backdrop_motif"] = "landscape_rays"
        elif any(k in p_low for k in ("camera", "cinema", "film", "lens", "studio")):
            sg["backdrop_motif"] = "cinema_aperture"

        # 1.5B LLM enriches spatial scene graph attributes cleanly
        llm = self.llm_director
        has_llm = bool(llm and (llm.ensure_loaded() if hasattr(llm, "ensure_loaded") else getattr(llm, "has_llm", False)))
        if has_llm and hasattr(llm, "generate_chat"):
            try:
                sys_msg = (
                    "Convert the user's illustration request into a JSON spatial scene graph.\n"
                    "Return ONLY JSON with keys:\n"
                    '  "title": 2-4 words,\n'
                    '  "subject_kind": "round_cat_robot"|"cute_character"|"hero_silhouette"|"sports_car"|"none",\n'
                    '  "primary_color": "#hex",\n'
                    '  "prop_kind": "pancake_plate"|"plate_food"|"cup_drink"|"none",\n'
                    '  "surface": "table"|"road"|"none",\n'
                    '  "ear_style": "none"|"cat"|"round"|"bunny",\n'
                    '  "has_whiskers": true|false,\n'
                    '  "has_collar_bell": true|false,\n'
                    '  "backdrop_motif": "abstract"|"city_skyline"|"landscape_rays"|"cinema_aperture"|"highway_chase",\n'
                    '  "motion": "float_zoom"|"pulse_glow"|"drift_parallax".'
                )
                raw = llm.generate_chat(sys_msg, f"Request: {clean_p}\nStyle: {palette['label']}", max_tokens=200)
                parsed = _extract_json_block(raw)
                if parsed.get("title"):
                    sg["title"] = str(parsed["title"]).strip()[:40]
                if parsed.get("subject_kind") in ("round_cat_robot", "cute_character", "hero_silhouette", "sports_car"):
                    if sg["subject_kind"] == "none":
                        sg["subject_kind"] = parsed["subject_kind"]
                if isinstance(parsed.get("primary_color"), str) and re.match(r"^#[0-9a-fA-F]{3,6}$", parsed["primary_color"].strip()):
                    if sg["primary_color"] == palette["accent"][0]:
                        sg["primary_color"] = parsed["primary_color"].strip()
                if parsed.get("prop_kind") in ("pancake_plate", "plate_food", "cup_drink") and sg["prop_kind"] == "none":
                    sg["prop_kind"] = parsed["prop_kind"]
                    sg["surface"] = "table"
                if parsed.get("surface") in ("table", "road", "none") and sg["surface"] == "none":
                    sg["surface"] = parsed["surface"]
                if parsed.get("backdrop_motif") in ("abstract", "city_skyline", "landscape_rays", "cinema_aperture", "highway_chase") and sg["backdrop_motif"] == "abstract":
                    sg["backdrop_motif"] = parsed["backdrop_motif"]
                if parsed.get("motion") in ("float_zoom", "pulse_glow", "drift_parallax"):
                    sg["motion"] = parsed["motion"]
            except Exception as exc:
                logger.debug("Qwen-SVG scene graph LLM fallback: %s", exc)
        return sg

    def _draw_character_and_props(self, sg: Dict[str, Any], w: int, h: int, pal: Dict[str, Any], style_key: str, duration: float) -> Tuple[str, str]:
        """Compiles structured scene graph actors, expressions, tables, plates & food into crisp SVG."""
        cx = w / 2.0
        ink = "#0f172a" if style_key == "anime_cel" else ("rgba(255,255,255,0.28)" if style_key != "minimal_swiss" else "#e4e4e7")
        ink_w = 3.2 if style_key == "anime_cel" else 2.0
        ac0, ac1 = pal["accent"]
        pcol = sg["primary_color"]
        scol = sg["secondary_color"]
        has_table = (sg["surface"] == "table")
        table_y = h * 0.63

        mid_parts: List[str] = []
        focal_parts: List[str] = []

        # Warm ambient backdrop orb behind character
        mid_parts.append(f'<circle cx="{cx:.1f}" cy="{h*0.42:.1f}" r="{min(w,h)*0.34:.1f}" fill="url(#accentOrb)" opacity="0.45" filter="url(#softGlow)"/>')

        # Dining / wooden table surface when eating/food/drink props present
        if has_table:
            mid_parts.append(
                f'<g id="table-surface">\n'
                f'      <path d="M 0 {table_y:.1f} L {w} {table_y:.1f} L {w} {h} L 0 {h} Z" fill="url(#woodTable)" stroke="{ink}" stroke-width="2"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{table_y + 18:.1f}" rx="{w*0.36:.1f}" ry="16" fill="#09090b" opacity="0.28"/>\n'
                f'      <rect x="0" y="{table_y:.1f}" width="{w}" height="10" fill="#f59e0b" opacity="0.18"/>\n'
                f'    </g>'
            )

        # Character / Subject geometry
        subj = sg["subject_kind"]
        if subj in ("round_cat_robot", "cute_character"):
            body_cy = (table_y + 18) if has_table else (h * 0.54)
            head_cy = body_cy - 155
            hr = min(w, h) * 0.165
            # Ears behind head if bunny/cat/round
            if sg["ear_style"] == "bunny":
                focal_parts.append(
                    f'<g id="ears">'
                    f'<ellipse cx="{cx - hr*0.42:.1f}" cy="{head_cy - hr*1.18:.1f}" rx="22" ry="62" transform="rotate(-10 {cx - hr*0.42:.1f} {head_cy - hr*1.18:.1f})" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>'
                    f'<ellipse cx="{cx + hr*0.42:.1f}" cy="{head_cy - hr*1.18:.1f}" rx="22" ry="62" transform="rotate(10 {cx + hr*0.42:.1f} {head_cy - hr*1.18:.1f})" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>'
                    f'<ellipse cx="{cx - hr*0.42:.1f}" cy="{head_cy - hr*1.16:.1f}" rx="10" ry="42" transform="rotate(-10 {cx - hr*0.42:.1f} {head_cy - hr*1.16:.1f})" fill="#fda4af"/>'
                    f'<ellipse cx="{cx + hr*0.42:.1f}" cy="{head_cy - hr*1.16:.1f}" rx="10" ry="42" transform="rotate(10 {cx + hr*0.42:.1f} {head_cy - hr*1.16:.1f})" fill="#fda4af"/>'
                    f'</g>'
                )
            elif sg["ear_style"] in ("cat", "round"):
                focal_parts.append(
                    f'<g id="ears">'
                    f'<circle cx="{cx - hr*0.72:.1f}" cy="{head_cy - hr*0.72:.1f}" r="32" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>'
                    f'<circle cx="{cx + hr*0.72:.1f}" cy="{head_cy - hr*0.72:.1f}" r="32" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>'
                    f'</g>'
                )

            # Shoulders / Torso + 4D Pocket
            focal_parts.append(
                f'<g id="character-body">\n'
                f'      <ellipse cx="{cx:.1f}" cy="{body_cy - 10:.1f}" rx="{hr*0.92:.1f}" ry="{hr*0.78:.1f}" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{body_cy - 4:.1f}" rx="{hr*0.66:.1f}" ry="{hr*0.56:.1f}" fill="{scol}" stroke="{ink}" stroke-width="{ink_w * 0.7}"/>\n'
                f'      <path d="M {cx - hr*0.42:.1f} {body_cy - 6:.1f} A {hr*0.42:.1f} {hr*0.36:.1f} 0 0 0 {cx + hr*0.42:.1f} {body_cy - 6:.1f} Z" fill="#ffffff" stroke="{ink}" stroke-width="2"/>\n'
                f'    </g>'
            )

            # Head + White Face Mask + Happy Eyes + Blush + Red Nose + Open Happy Mouth + Whiskers
            focal_parts.append(
                f'<g id="character-head">\n'
                f'      <circle cx="{cx:.1f}" cy="{head_cy:.1f}" r="{hr:.1f}" fill="{pcol}" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{head_cy + hr*0.18:.1f}" rx="{hr*0.84:.1f}" ry="{hr*0.74:.1f}" fill="{scol}" stroke="{ink}" stroke-width="{ink_w * 0.7}"/>\n'
                f'      <ellipse cx="{cx - hr*0.21:.1f}" cy="{head_cy - hr*0.30:.1f}" rx="22" ry="28" fill="#ffffff" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx + hr*0.21:.1f}" cy="{head_cy - hr*0.30:.1f}" rx="22" ry="28" fill="#ffffff" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <path d="M {cx - hr*0.30:.1f} {head_cy - hr*0.28:.1f} Q {cx - hr*0.20:.1f} {head_cy - hr*0.44:.1f} {cx - hr*0.10:.1f} {head_cy - hr*0.28:.1f}" fill="none" stroke="{ink}" stroke-width="4.5" stroke-linecap="round"/>\n'
                f'      <path d="M {cx + hr*0.10:.1f} {head_cy - hr*0.28:.1f} Q {cx + hr*0.20:.1f} {head_cy - hr*0.44:.1f} {cx + hr*0.30:.1f} {head_cy - hr*0.28:.1f}" fill="none" stroke="{ink}" stroke-width="4.5" stroke-linecap="round"/>\n'
                f'      <circle cx="{cx - hr*0.50:.1f}" cy="{head_cy + hr*0.04:.1f}" r="14" fill="#fb7185" opacity="0.45"/>\n'
                f'      <circle cx="{cx + hr*0.50:.1f}" cy="{head_cy + hr*0.04:.1f}" r="14" fill="#fb7185" opacity="0.45"/>\n'
                f'      <circle cx="{cx:.1f}" cy="{head_cy - hr*0.06:.1f}" r="15" fill="#ef4444" stroke="{ink}" stroke-width="{ink_w * 0.8}"/>\n'
                f'      <circle cx="{cx - 5:.1f}" cy="{head_cy - hr*0.10:.1f}" r="4.5" fill="#ffffff" opacity="0.88"/>\n'
                f'      <line x1="{cx:.1f}" y1="{head_cy + hr*0.06:.1f}" x2="{cx:.1f}" y2="{head_cy + hr*0.24:.1f}" stroke="{ink}" stroke-width="2.6"/>\n'
                f'      <path d="M {cx - hr*0.46:.1f} {head_cy + hr*0.22:.1f} Q {cx:.1f} {head_cy + hr*0.86:.1f} {cx + hr*0.46:.1f} {head_cy + hr*0.22:.1f} Z" fill="#be123c" stroke="{ink}" stroke-width="{ink_w * 0.8}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{head_cy + hr*0.46:.1f}" rx="{hr*0.28:.1f}" ry="{hr*0.13:.1f}" fill="#fda4af"/>\n'
                f'    </g>'
            )

            # Red Collar + Golden Bell in front of chin seam
            if sg["has_collar_bell"]:
                focal_parts.append(
                    f'<g id="collar-bell">\n'
                    f'      <rect x="{cx - hr*0.64:.1f}" y="{head_cy + hr*0.82:.1f}" width="{hr*1.28:.1f}" height="17" rx="8.5" fill="#ef4444" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                    f'      <circle cx="{cx:.1f}" cy="{head_cy + hr*1.02:.1f}" r="18" fill="#facc15" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                    f'      <line x1="{cx - 14:.1f}" y1="{head_cy + hr*0.99:.1f}" x2="{cx + 14:.1f}" y2="{head_cy + hr*0.99:.1f}" stroke="{ink}" stroke-width="2.5"/>\n'
                    f'      <circle cx="{cx:.1f}" cy="{head_cy + hr*1.08:.1f}" r="4.5" fill="{ink}"/>\n'
                    f'    </g>'
                )

            # Whiskers
            if sg["has_whiskers"]:
                wy = head_cy + hr * 0.04
                focal_parts.append(
                    f'<g id="whiskers" stroke="{ink}" stroke-width="2.4" stroke-linecap="round">\n'
                    f'      <line x1="{cx - hr*0.32:.1f}" y1="{wy - 14:.1f}" x2="{cx - hr*0.86:.1f}" y2="{wy - 24:.1f}"/>\n'
                    f'      <line x1="{cx - hr*0.32:.1f}" y1="{wy:.1f}" x2="{cx - hr*0.90:.1f}" y2="{wy:.1f}"/>\n'
                    f'      <line x1="{cx - hr*0.32:.1f}" y1="{wy + 14:.1f}" x2="{cx - hr*0.86:.1f}" y2="{wy + 24:.1f}"/>\n'
                    f'      <line x1="{cx + hr*0.32:.1f}" y1="{wy - 14:.1f}" x2="{cx + hr*0.86:.1f}" y2="{wy - 24:.1f}"/>\n'
                    f'      <line x1="{cx + hr*0.32:.1f}" y1="{wy:.1f}" x2="{cx + hr*0.90:.1f}" y2="{wy:.1f}"/>\n'
                    f'      <line x1="{cx + hr*0.32:.1f}" y1="{wy + 14:.1f}" x2="{cx + hr*0.86:.1f}" y2="{wy + 24:.1f}"/>\n'
                    f'    </g>'
                )

            # White cartoon paws reaching toward the plate / fork
            hand_y = table_y + 8 if has_table else body_cy + 12
            focal_parts.append(
                f'<g id="arms-hands">\n'
                f'      <path d="M {cx - hr*0.78:.1f} {body_cy - 32:.1f} Q {cx - hr*1.12:.1f} {body_cy + 10:.1f} {cx - hr*0.66:.1f} {hand_y:.1f}" fill="none" stroke="{pcol}" stroke-width="28" stroke-linecap="round"/>\n'
                f'      <path d="M {cx + hr*0.78:.1f} {body_cy - 32:.1f} Q {cx + hr*1.12:.1f} {body_cy + 10:.1f} {cx + hr*0.66:.1f} {hand_y:.1f}" fill="none" stroke="{pcol}" stroke-width="28" stroke-linecap="round"/>\n'
                f'      <circle cx="{cx - hr*0.66:.1f}" cy="{hand_y:.1f}" r="22" fill="#ffffff" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'      <circle cx="{cx + hr*0.66:.1f}" cy="{hand_y:.1f}" r="22" fill="#ffffff" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'    </g>'
            )

        # Foreground Plate + Pancakes + Maple Syrup + Melting Butter + Fork!
        prop = sg["prop_kind"]
        if prop in ("pancake_plate", "plate_food"):
            py = table_y + 66 if has_table else h * 0.66
            focal_parts.append(
                f'<g id="plate-and-pancakes">\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py + 16:.1f}" rx="158" ry="44" fill="#09090b" opacity="0.28"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py + 8:.1f}" rx="152" ry="42" fill="#e2e8f0" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py:.1f}" rx="144" ry="38" fill="#ffffff" stroke="{ink}" stroke-width="{ink_w * 0.7}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py + 2:.1f}" rx="108" ry="25" fill="#f1f5f9" stroke="#cbd5e1" stroke-width="1.5"/>\n'
                f'      <!-- Fork beside plate -->\n'
                f'      <rect x="{cx + 152:.1f}" y="{py - 46:.1f}" width="8" height="82" rx="4" transform="rotate(14 {cx + 156:.1f} {py - 5:.1f})" fill="#cbd5e1" stroke="{ink}" stroke-width="2"/>\n'
                f'      <!-- Golden Stacked Pancakes -->\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 4:.1f}" rx="88" ry="22" fill="#d97706" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 10:.1f}" rx="88" ry="22" fill="#f59e0b" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 22:.1f}" rx="84" ry="21" fill="#d97706" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 28:.1f}" rx="84" ry="21" fill="#fbbf24" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 40:.1f}" rx="80" ry="20" fill="#d97706" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 46:.1f}" rx="80" ry="20" fill="#fcd34d" stroke="{ink}" stroke-width="{ink_w * 0.85}"/>\n'
                f'      <!-- Glossy Maple Syrup Drizzle -->\n'
                f'      <path d="M {cx - 56:.1f} {py - 48:.1f} C {cx - 64:.1f} {py - 28:.1f}, {cx - 44:.1f} {py - 18:.1f}, {cx - 48:.1f} {py - 4:.1f} C {cx - 40:.1f} {py - 16:.1f}, {cx - 22:.1f} {py - 30:.1f}, {cx - 10:.1f} {py - 12:.1f} C {cx + 4:.1f} {py - 26:.1f}, {cx + 22:.1f} {py - 28:.1f}, {cx + 34:.1f} {py - 8:.1f} C {cx + 48:.1f} {py - 22:.1f}, {cx + 64:.1f} {py - 32:.1f}, {cx + 56:.1f} {py - 48:.1f} Q {cx:.1f} {py - 64:.1f} {cx - 56:.1f} {py - 48:.1f} Z" fill="#92400e" opacity="0.92" stroke="{ink}" stroke-width="1.6"/>\n'
                f'      <!-- Pat of Melting Butter on Top -->\n'
                f'      <rect x="{cx - 20:.1f}" y="{py - 64:.1f}" width="40" height="16" rx="5" fill="#fef08a" stroke="{ink}" stroke-width="2"/>\n'
                f'      <!-- Gentle animated steam wisps -->\n'
                f'      <g opacity="0.55">\n'
                f'        <animateTransform attributeName="transform" type="translate" values="0 4; 0 -10; 0 4" keyTimes="0;0.5;1" dur="{duration:.1f}s" repeatCount="indefinite"/>\n'
                f'        <path d="M {cx - 32:.1f} {py - 76:.1f} Q {cx - 42:.1f} {py - 96:.1f} {cx - 28:.1f} {py - 114:.1f}" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>\n'
                f'        <path d="M {cx + 26:.1f} {py - 78:.1f} Q {cx + 38:.1f} {py - 98:.1f} {cx + 22:.1f} {py - 116:.1f}" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>\n'
                f'      </g>\n'
                f'    </g>'
            )
        elif prop == "cup_drink":
            py = table_y + 52 if has_table else h * 0.65
            focal_parts.append(
                f'<g id="cup-prop">\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py + 30:.1f}" rx="72" ry="18" fill="#09090b" opacity="0.28"/>\n'
                f'      <rect x="{cx - 42:.1f}" y="{py - 36:.1f}" width="84" height="68" rx="14" fill="#f8fafc" stroke="{ink}" stroke-width="{ink_w}"/>\n'
                f'      <path d="M {cx + 42:.1f} {py - 20:.1f} C {cx + 68:.1f} {py - 20:.1f}, {cx + 68:.1f} {py + 18:.1f}, {cx + 42:.1f} {py + 18:.1f}" fill="none" stroke="#f8fafc" stroke-width="8"/>\n'
                f'      <ellipse cx="{cx:.1f}" cy="{py - 36:.1f}" rx="40" ry="10" fill="#78350f"/>\n'
                f'    </g>'
            )

        return "\n    ".join(mid_parts), "\n    ".join(focal_parts)

    def _render_motif_layers(self, motif: str, w: int, h: int, pal: Dict[str, Any], style_key: str) -> Tuple[str, str]:
        cx = w / 2.0
        cy = h * 0.44
        r_main = min(w, h) * 0.24
        ac0, ac1 = pal["accent"]
        stroke_col = pal["stroke"]

        if motif == "city_skyline":
            bw = w / 9.0
            heights = [0.22, 0.34, 0.28, 0.44, 0.38, 0.48, 0.31, 0.40, 0.25]
            rects = [
                f'<rect x="{idx * bw - 4:.1f}" y="{h * 0.72 - h * hf:.1f}" width="{bw + 6:.1f}" height="{h * hf + 120:.1f}" rx="4" fill="url(#depthGrad)" opacity="{0.35 + (idx % 3) * 0.14:.2f}" stroke="{stroke_col}" stroke-width="1"/>'
                for idx, hf in enumerate(heights)
            ]
            mid_svg = "\n    ".join(rects)
            focal_svg = (
                f'<circle cx="{cx:.1f}" cy="{cy - 40:.1f}" r="{r_main * 0.82:.1f}" fill="url(#accentOrb)" opacity="0.88" filter="url(#softGlow)"/>\n'
                f'    <path d="M {cx - r_main*1.3:.1f} {h*0.72:.1f} L {cx - r_main*0.28:.1f} {h*0.36:.1f} L {cx + r_main*0.28:.1f} {h*0.36:.1f} L {cx + r_main*1.3:.1f} {h*0.72:.1f} Z" fill="url(#beamGrad)" opacity="0.24"/>\n'
                f'    <path d="M 0 {h*0.72:.1f} L {w} {h*0.72:.1f}" stroke="{ac1}" stroke-width="2" opacity="0.55"/>'
            )
        elif motif == "highway_chase":
            mid_svg = (
                f'<path d="M {cx - 24:.1f} {cy:.1f} L -60 {h} L {w + 60} {h} L {cx + 24:.1f} {cy:.1f} Z" fill="url(#depthGrad)" opacity="0.65"/>\n'
                f'    <path d="M {cx:.1f} {cy + 20:.1f} L {cx:.1f} {h}" stroke="{ac1}" stroke-width="4" stroke-dasharray="18 22" opacity="0.72"/>\n'
                f'    <circle cx="{cx:.1f}" cy="{cy - 30:.1f}" r="{r_main * 0.95:.1f}" fill="url(#accentOrb)" opacity="0.78"/>'
            )
            focal_svg = (
                f'<g filter="url(#softGlow)">\n'
                f'      <path d="M {cx - 115:.1f} {h*0.64:.1f} Q {cx - 70:.1f} {h*0.56:.1f} {cx:.1f} {h*0.56:.1f} Q {cx + 70:.1f} {h*0.56:.1f} {cx + 115:.1f} {h*0.64:.1f} L {cx + 128:.1f} {h*0.69:.1f} L {cx - 128:.1f} {h*0.69:.1f} Z" fill="url(#glassCard)" stroke="{ac0}" stroke-width="2"/>\n'
                f'      <circle cx="{cx - 76:.1f}" cy="{h*0.65:.1f}" r="14" fill="{ac1}"/>\n'
                f'      <circle cx="{cx + 76:.1f}" cy="{h*0.65:.1f}" r="14" fill="{ac1}"/>\n'
                f'    </g>'
            )
        elif motif == "hero_silhouette":
            mid_svg = (
                f'<circle cx="{cx:.1f}" cy="{cy - 18:.1f}" r="{r_main * 1.18:.1f}" fill="url(#accentOrb)" opacity="0.75" filter="url(#softGlow)"/>\n'
                f'    <circle cx="{cx:.1f}" cy="{cy - 18:.1f}" r="{r_main * 1.48:.1f}" fill="none" stroke="{stroke_col}" stroke-width="1.5" stroke-dasharray="6 10"/>'
            )
            focal_svg = (
                f'<g>\n'
                f'      <circle cx="{cx:.1f}" cy="{cy - 54:.1f}" r="{r_main * 0.34:.1f}" fill="url(#heroGrad)" stroke="{ac1}" stroke-width="2"/>\n'
                f'      <path d="M {cx - r_main*0.85:.1f} {cy + r_main*1.15:.1f} C {cx - r_main*0.82:.1f} {cy + r_main*0.12:.1f}, {cx + r_main*0.82:.1f} {cy + r_main*0.12:.1f}, {cx + r_main*0.85:.1f} {cy + r_main*1.15:.1f} Z" fill="url(#heroGrad)" stroke="{ac0}" stroke-width="1.8"/>\n'
                f'    </g>'
            )
        elif motif == "landscape_rays":
            mid_svg = (
                f'<circle cx="{cx:.1f}" cy="{cy - 20:.1f}" r="{r_main * 0.92:.1f}" fill="url(#accentOrb)" opacity="0.92" filter="url(#softGlow)"/>\n'
                f'    <path d="M -20 {h*0.68:.1f} L {w*0.26:.1f} {h*0.42:.1f} L {w*0.54:.1f} {h*0.62:.1f} L {w*0.80:.1f} {h*0.38:.1f} L {w+20} {h*0.68:.1f} L {w+20} {h} L -20 {h} Z" fill="url(#depthGrad)" opacity="0.88"/>'
            )
            focal_svg = (
                f'<path d="M -20 {h*0.72:.1f} Q {w*0.30:.1f} {h*0.67:.1f} {cx:.1f} {h*0.72:.1f} T {w+20} {h*0.72:.1f} L {w+20} {h} L -20 {h} Z" fill="url(#beamGrad)" opacity="0.34"/>\n'
                f'    <path d="M 40 {h*0.77:.1f} Q {cx:.1f} {h*0.75:.1f} {w-40} {h*0.77:.1f}" stroke="{ac1}" stroke-width="2" fill="none" opacity="0.5"/>'
            )
        elif motif == "cinema_aperture":
            mid_svg = (
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_main * 1.45:.1f}" fill="url(#accentOrb)" opacity="0.28" filter="url(#softGlow)"/>\n'
                f'    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_main * 1.15:.1f}" fill="none" stroke="{stroke_col}" stroke-width="1.5" stroke-dasharray="10 8"/>'
            )
            focal_svg = (
                f'<g>\n'
                f'      <rect x="{cx - r_main:.1f}" y="{cy - r_main:.1f}" width="{r_main*2:.1f}" height="{r_main*2:.1f}" rx="36" fill="url(#glassCard)" stroke="{ac1}" stroke-width="2.2"/>\n'
                f'      <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_main * 0.56:.1f}" fill="none" stroke="{ac0}" stroke-width="3"/>\n'
                f'      <polygon points="{cx - 18:.1f},{cy - 24:.1f} {cx + 28:.1f},{cy:.1f} {cx - 18:.1f},{cy + 24:.1f}" fill="{ac1}"/>\n'
                f'    </g>'
            )
        else:
            mid_svg = (
                f'<circle cx="{cx - r_main*0.7:.1f}" cy="{cy - 60:.1f}" r="{r_main * 1.05:.1f}" fill="url(#accentOrb)" opacity="0.48" filter="url(#softGlow)"/>\n'
                f'    <circle cx="{cx + r_main*0.8:.1f}" cy="{cy + 40:.1f}" r="{r_main * 0.90:.1f}" fill="url(#beamGrad)" opacity="0.32" filter="url(#softGlow)"/>'
            )
            focal_svg = (
                f'<g>\n'
                f'      <rect x="{cx - r_main*1.1:.1f}" y="{cy - r_main*0.75:.1f}" width="{r_main*2.2:.1f}" height="{r_main*1.5:.1f}" rx="22" transform="rotate(-5 {cx:.1f} {cy:.1f})" fill="url(#glassCard)" stroke="{stroke_col}" stroke-width="1.6"/>\n'
                f'      <rect x="{cx - r_main*1.1:.1f}" y="{cy - r_main*0.75:.1f}" width="{r_main*2.2:.1f}" height="{r_main*1.5:.1f}" rx="22" fill="url(#glassCard)" stroke="{ac1}" stroke-width="2"/>\n'
                f'    </g>'
            )
        return mid_svg, focal_svg

    def generate_svg(
        self,
        prompt: str,
        style_key: str = "realistic_vector",
        aspect_ratio: str = "9:16",
        title_override: str = "",
        subtitle_override: str = "",
        duration: float = 3.2,
        enable_audio_code: bool = True,
    ) -> Dict[str, Any]:
        """Builds a complete Qwen-SVG pure-code animated document via Spatial Scene-Graph compilation."""
        sk = style_key if style_key in QWEN_SVG_STYLES else "realistic_vector"
        pal = QWEN_SVG_STYLES[sk]
        w, h = _aspect_viewbox(aspect_ratio)
        sg = self._plan_scene_graph(prompt, sk, aspect_ratio)
        if title_override.strip():
            sg["title"] = title_override.strip()[:40]
        if subtitle_override.strip():
            sg["subtitle"] = subtitle_override.strip()[:92]

        bg0, bg1, bg2 = pal["bg"]
        ac0, ac1 = pal["accent"]

        if sg["subject_kind"] in ("round_cat_robot", "cute_character") or sg["prop_kind"] in ("pancake_plate", "plate_food", "cup_drink"):
            mid_svg, focal_svg = self._draw_character_and_props(sg, w, h, pal, sk, duration)
        elif sg["subject_kind"] == "sports_car":
            mid_svg, focal_svg = self._render_motif_layers("highway_chase", w, h, pal, sk)
        elif sg["subject_kind"] == "hero_silhouette":
            mid_svg, focal_svg = self._render_motif_layers("hero_silhouette", w, h, pal, sk)
        else:
            mid_svg, focal_svg = self._render_motif_layers(sg["backdrop_motif"], w, h, pal, sk)

        cx, cy = w / 2.0, h * 0.44
        r_main = min(w, h) * 0.24
        if sk == "cyber_neon":
            mid_svg += "\n    " + "\n    ".join(
                f'<line x1="0" y1="{h*0.74 + k*26:.1f}" x2="{w}" y2="{h*0.74 + k*26:.1f}" stroke="{ac0}" stroke-width="1" opacity="{max(0.06, 0.24 - k*0.025):.2f}"/>'
                for k in range(8)
            )
        elif sk == "anime_cel":
            mid_svg += "\n    " + "\n    ".join(
                f'<line x1="{cx + math.cos(math.radians(d))*r_main*1.65:.1f}" y1="{cy + math.sin(math.radians(d))*r_main*1.65:.1f}" x2="{cx + math.cos(math.radians(d))*max(w,h):.1f}" y2="{cy + math.sin(math.radians(d))*max(w,h):.1f}" stroke="{ac1}" stroke-width="1.4" opacity="0.10"/>'
                for d in range(0, 360, 30)
            )

        motion = sg["motion"]
        if motion == "pulse_glow":
            anim_tag = f'<animateTransform attributeName="transform" type="scale" additive="sum" values="1 1; 1.015 1.015; 1 1" keyTimes="0;0.5;1" dur="{duration:.1f}s" repeatCount="indefinite"/>'
        elif motion == "drift_parallax":
            anim_tag = f'<animateTransform attributeName="transform" type="translate" values="-5 0; 5 0; -5 0" keyTimes="0;0.5;1" dur="{duration + 1.0:.1f}s" repeatCount="indefinite"/>'
        else:
            anim_tag = f'<animateTransform attributeName="transform" type="translate" values="0 3; 0 -4; 0 3" keyTimes="0;0.5;1" dur="{duration:.1f}s" repeatCount="indefinite"/>'

        show_text = self._should_show_text_card(prompt, title_override, subtitle_override)
        typo_svg = ""
        if show_text:
            card_w = w - 84
            card_h = 176 if h >= w else 142
            card_x = 42
            card_y = h - card_h - (76 if h > w else 38)
            title_size = 42 if len(sg["title"]) <= 18 else (32 if len(sg["title"]) <= 28 else 26)
            typo_svg = f'''
  <g id="typography">
    <rect x="{card_x}" y="{card_y}" width="{card_w}" height="{card_h}" rx="20" fill="url(#glassCard)" stroke="{pal['stroke']}" stroke-width="1.5"/>
    <text x="{card_x + 28}" y="{card_y + 42}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="13" font-weight="700" letter-spacing="2.2" fill="{ac1}">{html.escape(sg['eyebrow'])}</text>
    <text x="{card_x + 28}" y="{card_y + 94}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="{title_size}" font-weight="800" letter-spacing="-0.8" fill="{pal['highlight']}">{html.escape(sg['title'])}</text>
    <text x="{card_x + 28}" y="{card_y + 134}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="17" font-weight="500" fill="#d4d4d8" opacity="0.9">{html.escape(sg['subtitle'][:56])}</text>
  </g>'''

        audio_svg = _build_cdct_audio_tag(prompt, sk, duration=duration) if enable_audio_code else ""

        svg_doc = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <defs>
    <linearGradient id="skyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg0}"/>
      <stop offset="55%" stop-color="{bg1}"/>
      <stop offset="100%" stop-color="{bg2}"/>
    </linearGradient>
    <radialGradient id="accentOrb" cx="50%" cy="45%" r="55%">
      <stop offset="0%" stop-color="{ac1}" stop-opacity="0.95"/>
      <stop offset="55%" stop-color="{ac0}" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="{bg1}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="woodTable" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#b45309"/>
      <stop offset="100%" stop-color="#78350f"/>
    </linearGradient>
    <linearGradient id="accentGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{ac0}"/>
      <stop offset="100%" stop-color="{ac1}"/>
    </linearGradient>
    <linearGradient id="depthGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#09090b" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#050507" stop-opacity="0.96"/>
    </linearGradient>
    <linearGradient id="heroGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#18181b"/>
      <stop offset="100%" stop-color="#050507"/>
    </linearGradient>
    <linearGradient id="beamGrad" x1="50%" y1="0%" x2="50%" y2="100%">
      <stop offset="0%" stop-color="{ac1}" stop-opacity="0.75"/>
      <stop offset="100%" stop-color="{ac0}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="glassCard" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#09090b" stop-opacity="0.62"/>
    </linearGradient>
    <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="14" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <pattern id="dotGrid" width="28" height="28" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1.1" fill="#ffffff" opacity="0.06"/>
    </pattern>
  </defs>

  <g id="backdrop">
    <rect width="{w}" height="{h}" fill="url(#skyGrad)"/>
    <rect width="{w}" height="{h}" fill="url(#dotGrid)"/>
  </g>

  <g id="midground-depth">
    {mid_svg}
  </g>

  <g id="focal-subject">
    {anim_tag}
    {focal_svg}
  </g>
{typo_svg}
  {audio_svg}
</svg>'''

        ET.fromstring(svg_doc)
        return {
            "svg": svg_doc,
            "style": sk,
            "style_label": pal["label"],
            "aspect_ratio": aspect_ratio,
            "width": w,
            "height": h,
            "blueprint": sg,
        }


def render_svg_to_mp4(
    svg_code: str,
    output_mp4: str,
    duration: float = 3.2,
    fps: int = 24,
    aspect_ratio: str = "9:16",
) -> str:
    """Fast high-DPI animated SVG -> MP4 renderer via Chromium keyframe pipe + FFmpeg interpolation."""
    from .title_credits_renderer import _viewport_for_aspect, _render_html_sequence_to_mp4

    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    dur = max(1.2, min(20.0, float(duration or 3.2)))
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    html_wrap = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  html, body {{ width: 100%; height: 100%; overflow: hidden; background: #050507; display: flex; align-items: center; justify-content: center; }}
  svg {{ width: 100vw; height: 100vh; display: block; }}
</style></head>
<body>{svg_code}
<script>
  window.__seek = function(p) {{
    var s = document.querySelector('svg');
    if (s && typeof s.setCurrentTime === 'function') {{
      try {{ s.setCurrentTime(Math.max(0, p * {dur:.3f})); }} catch (_) {{}}
    }}
  }};
</script></body></html>"""

    cap_fps = 6
    cap_frames = max(6, min(28, int(round(dur * cap_fps))))
    cmd = [
        "ffmpeg", "-y",
        "-f", "image2pipe", "-vcodec", "png", "-r", str(cap_fps), "-i", "pipe:0",
        "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-vf", f"fps={max(15, int(fps or 24))}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", f"{dur:.3f}", "-shortest",
        output_mp4,
    ]
    try:
        from playwright.sync_api import sync_playwright

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.set_content(html_wrap, wait_until="load")
            for idx in range(cap_frames):
                progress = idx / max(1, cap_frames - 1)
                page.evaluate(f"window.__seek && window.__seek({progress:.5f});")
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()
        proc.stdin.flush()
        proc.stdin.close()
        proc.stdin = None
        _, stderr = proc.communicate(timeout=45)
        if proc.returncode == 0 and os.path.exists(output_mp4) and os.path.getsize(output_mp4) > 512:
            return output_mp4
        logger.warning("Fast Qwen-SVG FFmpeg pipe fallback: %s", stderr.decode("utf-8", errors="ignore")[:240])
    except Exception as exc:
        logger.warning("Fast Qwen-SVG Playwright capture fallback: %s", exc)

    return _render_html_sequence_to_mp4(html_wrap, output_mp4, duration=dur, fps=12, aspect_ratio=aspect_ratio)


def render_svg_to_png(svg_code: str, output_png: str, aspect_ratio: str = "9:16") -> Optional[str]:
    """Renders a static Retina PNG thumbnail of any Qwen-SVG document."""
    from .title_credits_renderer import _viewport_for_aspect

    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    html_wrap = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>*{{margin:0;padding:0;}} html,body{{width:100%;height:100%;background:#050507;}} svg{{width:100vw;height:100vh;display:block;}}</style></head>
<body>{svg_code}</body></html>"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.set_content(html_wrap, wait_until="load")
            page.wait_for_timeout(100)
            page.screenshot(path=output_png, type="png")
            browser.close()
        return output_png if os.path.isfile(output_png) else None
    except Exception as exc:
        logger.debug("Playwright SVG PNG render fallback: %s", exc)
        return None
