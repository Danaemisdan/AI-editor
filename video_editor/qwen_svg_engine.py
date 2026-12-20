"""
Qwen-SVG Open-World Multimodal Vector & Video Engine (1.5B Harness)
Combines:
  1. Separate Content Moderation (`video_editor.moderation`).
  2. Open-World Visual Research via Qwen2.5-1.5B Query Decomposition + Wikipedia / Bing Image lookup.
  3. OpenCV K-Means Cel-Color Region & Bezier/Ink-Contour Vectorizer -> pure XML `<path>` SVG.
  4. Progressive Live Stroke-by-Stroke Pen-Draw Animation (`stroke-dashoffset` pathLength=1000).
  5. Multi-Beat Arbitrary-Duration MP4 Video Renderer (supports seconds, minutes, or hours).
"""

from __future__ import annotations

import difflib
import html
import io
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from .moderation import check_content_moderation

logger = logging.getLogger("video_editor.qwen_svg")

QWEN_SVG_STYLES: Dict[str, Dict[str, Any]] = {
    "realistic_vector": {
        "label": "Realistic Gradient Vector",
        "bg": ("#0f172a", "#1e293b", "#334155"),
        "accent": ("#f59e0b", "#fbbf24"),
        "highlight": "#fef3c7",
        "stroke": "#0f172a",
        "atmosphere": "volumetric",
        "desc": "Layered multi-stop depth gradients, soft specular rims, & warm lighting.",
    },
    "cinematic_noir": {
        "label": "Cinematic Noir Spotlight",
        "bg": ("#050507", "#0d0d12", "#18181f"),
        "accent": ("#ef4444", "#fb7185"),
        "highlight": "#fafafa",
        "stroke": "#09090b",
        "atmosphere": "noir",
        "desc": "Dramatic film spotlight cones, stark contrast, & thriller mood.",
    },
    "frosted_glass": {
        "label": "21st.dev Frosted Glass",
        "bg": ("#09090b", "#141418", "#1c1c24"),
        "accent": ("#e4e4e7", "#a1a1aa"),
        "highlight": "#ffffff",
        "stroke": "#18181b",
        "atmosphere": "frosted",
        "desc": "Translucent polycarbonate cards, mesh orbs, & hairline specular borders.",
    },
    "anime_cel": {
        "label": "Anime / Mass Cel-Shaded",
        "bg": ("#1b2342", "#283566", "#3b2d7a"),
        "accent": ("#f97316", "#facc15"),
        "highlight": "#fff7ed",
        "stroke": "#09090b",
        "atmosphere": "speedlines",
        "desc": "Bold ink outlines, crisp cel shadow planes, vivid cartoon & anime tones.",
    },
    "minimal_swiss": {
        "label": "Minimal Swiss Editorial",
        "bg": ("#0a0a0c", "#121215", "#18181b"),
        "accent": ("#fafafa", "#d4d4d8"),
        "highlight": "#ffffff",
        "stroke": "#18181b",
        "atmosphere": "grid",
        "desc": "Precision editorial hairlines, crisp editorial contrast & typography.",
    },
    "cyber_neon": {
        "label": "Cyber Neon Bloom",
        "bg": ("#050314", "#110a2e", "#1e1248"),
        "accent": ("#06b6d4", "#ec4899"),
        "highlight": "#e0f2fe",
        "stroke": "#050314",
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


def _fetch_bytes(url: str, timeout: int = 6) -> Optional[bytes]:
    if not url or not url.startswith(("http://", "https://")):
        return None
    is_wiki = ("wikipedia.org" in url or "wikimedia.org" in url)
    ua = (
        "CineCutStudio/1.0 (https://github.com/Danaemisdan/AI-editor)"
        if is_wiki
        else "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return resp.read()
    except Exception as exc:
        logger.debug("Fetch failed for %s: %s", url[:80], exc)
        return None
    return None


_CONTEXT_CACHE: Dict[str, str] = {}
_IMAGE_CACHE: Dict[str, Tuple[Image.Image, str]] = {}

_SEARCH_STOPWORDS = {
    "i", "want", "wanna", "make", "making", "create", "creating", "draw", "drawing",
    "generate", "generating", "show", "showing", "cartoon", "illustration", "vector",
    "picture", "image", "photo", "svg", "art", "artwork", "eating", "eat", "holding",
    "drinking", "riding", "doing", "some", "him", "her", "his", "the", "and", "with", "from", "into",
}

_COOKING_WORDS = {
    "make", "making", "cook", "cooking", "bake", "baking", "fry", "frying", "prepare", "preparing",
    "biryani", "biriyani", "curry", "pasta", "pizza", "pancake", "pancakes", "burger", "ramen",
    "noodles", "coffee", "tea", "soup", "steak", "cake", "dish", "recipe",
}


_SPELL_NORMALIZE = {
    "biriyani": "biryani",
    "briyani": "biryani",
    "birani": "biryani",
    "donut": "doughnut",
    "donuts": "doughnuts",
    "resturant": "restaurant",
    "spagetti": "spaghetti",
    "sandwitch": "sandwich",
}


def _normalize_query_text(text: str) -> str:
    txt = re.sub(r"\bpan\s+cakes?\b", "pancakes", str(text or ""), flags=re.IGNORECASE)
    for bad, good in _SPELL_NORMALIZE.items():
        txt = re.sub(rf"\b{re.escape(bad)}\b", good, txt, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", txt).strip()


def _meaningful_tokens(query: str) -> List[str]:
    norm = _normalize_query_text(query).lower()
    seen = set()
    toks: List[str] = []
    for w in re.findall(r"[a-zA-Z0-9]{3,}", norm):
        if w not in _SEARCH_STOPWORDS and w not in seen:
            seen.add(w)
            toks.append(w)
    return toks


def _title_match_score(title: str, q_tokens: List[str]) -> float:
    """Scores candidate image/page titles against meaningful query tokens (prefers canonical exact articles)."""
    if not title:
        return 0.0
    if not q_tokens:
        return 1.0
    tl = _normalize_query_text(title).lower().strip()
    t_words = re.findall(r"[a-zA-Z0-9]{3,}", tl)
    # Strongly penalize unrelated franchise/restaurant/comic spinoffs when simple nouns are searched
    penalty = 0.0
    if len(q_tokens) <= 2 and any(b in tl for b in ("county", "dunkin", "mcdonald", "restaurant", "episode", "album", "discography")):
        penalty = 3.0
    score = 0.0
    matched = 0
    for tok in q_tokens:
        tok_s = tok.rstrip("s")
        if tok in tl or (len(tok_s) >= 4 and tok_s in tl):
            score += 2.0
            matched += 1
        elif len(tok) >= 5 and tok[:4] in tl:
            score += 1.0
            matched += 1
        elif any(difflib.SequenceMatcher(None, tok, tw).ratio() >= 0.78 for tw in t_words):
            score += 1.5
            matched += 1
    q_joined = " ".join(q_tokens).rstrip("s")
    if tl.rstrip("s") == q_joined or (len(q_tokens) == 1 and t_words and t_words[0].rstrip("s") == q_joined):
        score += 12.0
    elif matched == len(q_tokens) and len(t_words) <= len(q_tokens) + 1:
        score += 4.0
    return max(0.0, score - penalty)


def _openverse_image_lookup(query: str, allow_nsfw: bool = True, prefer_illustration: bool = True) -> Optional[Tuple[Image.Image, str]]:
    """Queries Openverse Creative Commons API preserving token order & fuzzy relevance scoring."""
    q_tokens = _meaningful_tokens(query)
    search_q = " ".join(q_tokens) if q_tokens else _normalize_query_text(query)
    if not search_q:
        return None
    mature_val = "true" if allow_nsfw else "false"
    cats = ("illustration", "") if prefer_illustration else ("", "illustration")
    best_candidates: List[Tuple[float, str, List[str]]] = []
    for cat in cats:
        try:
            url = (
                "https://api.openverse.org/v1/images/?q=" + urllib.parse.quote(search_q)
                + (f"&category={cat}" if cat else "")
                + f"&mature={mature_val}&page_size=8"
            )
            raw = _fetch_bytes(url, timeout=6)
            if not raw:
                continue
            results = json.loads(raw.decode("utf-8", errors="ignore")).get("results") or []
            for r in results[:8]:
                title = str(r.get("title") or "")
                sc = _title_match_score(title, q_tokens)
                if q_tokens and sc <= 0.0:
                    continue
                if cat == "illustration" and prefer_illustration:
                    sc += 0.4
                urls = [str(u) for u in (r.get("thumbnail"), r.get("url")) if u]
                if urls:
                    best_candidates.append((sc, title, urls))
            if best_candidates and cat:
                break
        except Exception as exc:
            logger.debug("Openverse lookup skipped for %r: %s", query, exc)
    best_candidates.sort(key=lambda x: x[0], reverse=True)
    for _sc, title, urls in best_candidates[:5]:
        for img_u in urls:
            b = _fetch_bytes(img_u, timeout=6)
            if b:
                try:
                    im = Image.open(io.BytesIO(b))
                    if min(im.size) >= 80:
                        lbl = f"Openverse: {title[:36] or search_q}"
                        _IMAGE_CACHE[f"ov:{search_q}"] = (im.copy(), lbl)
                        return im, lbl
                except Exception:
                    continue
    return None


def _wiki_image_lookup(query: str, reject_show_logos: bool = False) -> Optional[Tuple[Image.Image, str]]:
    """Queries Wikipedia REST summary to retrieve high-res canonical character/object artwork (strict + fuzzy match)."""
    try:
        q_tokens = _meaningful_tokens(query)
        if not q_tokens:
            return None
        search_q = " ".join(q_tokens)
        ck = f"wk:{int(bool(reject_show_logos))}:{search_q}"
        if ck in _IMAGE_CACHE:
            cached_im, cached_lbl = _IMAGE_CACHE[ck]
            return cached_im.copy(), cached_lbl
        api = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(search_q) + "&srlimit=6&format=json"
        raw = _fetch_bytes(api, timeout=5)
        if not raw:
            return None
        hits = (json.loads(raw.decode("utf-8", errors="ignore")).get("query") or {}).get("search") or []
        scored_hits: List[Tuple[float, str]] = []
        is_char_search = query.lower().endswith(" character")
        for h in hits[:6]:
            title = str(h.get("title") or "").strip()
            tl = title.lower()
            if not title or tl.startswith("list of "):
                continue
            if reject_show_logos and "(" in title and "(" not in query:
                continue
            if ("sorting" in tl or "algorithm" in tl) and "algorithm" not in query.lower():
                continue
            sc = _title_match_score(title, q_tokens)
            if is_char_search:
                sc = max(sc, 1.0)
            if sc > 0.0:
                scored_hits.append((sc, title))
        scored_hits.sort(key=lambda x: x[0], reverse=True)
        for _sc, title in scored_hits[:4]:
            s_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"))
            s_raw = _fetch_bytes(s_url, timeout=5)
            if not s_raw:
                continue
            s_json = json.loads(s_raw.decode("utf-8", errors="ignore"))
            desc_l = (str(s_json.get("description") or "") + " " + str(s_json.get("extract") or "")[:180]).lower()
            if is_char_search and "character" not in desc_l:
                continue
            img_u = ((s_json.get("originalimage") or {}).get("source") or (s_json.get("thumbnail") or {}).get("source") or "")
            if not img_u or img_u.lower().endswith(".svg"):
                continue
            if reject_show_logos and (
                "logo" in img_u.lower() or "wordmark" in img_u.lower()
                or (any(k in desc_l for k in ("animated sitcom", "television series", "tv series", "franchise", "film series")) and "character" not in desc_l)
            ):
                continue
            img_bytes = _fetch_bytes(img_u, timeout=6)
            if img_bytes:
                im = Image.open(io.BytesIO(img_bytes))
                lbl = f"Wikipedia: {title}"
                _IMAGE_CACHE[ck] = (im.copy(), lbl)
                return im, lbl
    except Exception as exc:
        logger.debug("Wikipedia image lookup skipped for %r: %s", query, exc)
    return None


def _commons_image_lookup(query: str) -> Optional[Tuple[Image.Image, str]]:
    """Searches Wikimedia Commons File: namespace with filename relevance verification."""
    try:
        q_tokens = _meaningful_tokens(query)
        search_q = " ".join(q_tokens) if q_tokens else _normalize_query_text(query)
        api = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            "&gsrnamespace=6&gsrsearch=" + urllib.parse.quote(search_q) +
            "&gsrlimit=6&prop=imageinfo&iiprop=url|mime|dimensions&format=json"
        )
        raw = _fetch_bytes(api, timeout=5)
        if not raw:
            return None
        pages = (json.loads(raw.decode("utf-8", errors="ignore")).get("query") or {}).get("pages") or {}
        cands = []
        for p in pages.values():
            title = str(p.get("title") or "")
            ii = (p.get("imageinfo") or [{}])[0]
            mime = str(ii.get("mime") or "")
            url = str(ii.get("url") or "")
            if not url or not mime.startswith("image/") or mime == "image/svg+xml":
                continue
            score = _title_match_score(title, q_tokens)
            if mime == "image/png":
                score += 1.0
            cands.append((score, title, url))
        cands.sort(key=lambda x: x[0], reverse=True)
        for score, title, url in cands[:3]:
            if q_tokens and score <= 0.0:
                continue
            b = _fetch_bytes(url, timeout=6)
            if b:
                im = Image.open(io.BytesIO(b))
                if min(im.size) >= 80:
                    return im, f"Commons: {title.replace('File:', '')[:36]}"
    except Exception as exc:
        logger.debug("Commons image lookup skipped for %r: %s", query, exc)
    return None


def _ddg_image_lookup(query: str, allow_nsfw: bool = True) -> Optional[Tuple[Image.Image, str]]:
    """Title-verified DuckDuckGo web image search fallback when Wikipedia/Commons miss."""
    try:
        u1 = "https://duckduckgo.com/?q=" + urllib.parse.quote(query)
        raw1 = _fetch_bytes(u1, timeout=6)
        if not raw1:
            return None
        m = re.search(r"vqd=[\"\x27]?([0-9-]+)", raw1.decode("utf-8", errors="ignore"))
        if not m:
            return None
        p_flag = "-1" if allow_nsfw else "1"
        u2 = f"https://duckduckgo.com/i.js?l=us-en&o=json&q={urllib.parse.quote(query)}&vqd={m.group(1)}&f=,,,&p={p_flag}"
        req = urllib.request.Request(u2, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://duckduckgo.com/"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            results = (json.loads(resp.read().decode("utf-8", errors="ignore")).get("results") or [])
        q_tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", query)}
        for r in results[:6]:
            title = str(r.get("title") or "")
            img_u = str(r.get("thumbnail") or r.get("image") or "")
            if not img_u:
                continue
            tl = (title + " " + img_u).lower()
            if q_tokens and not any(t in tl for t in q_tokens):
                continue
            b = _fetch_bytes(img_u, timeout=5)
            if b:
                im = Image.open(io.BytesIO(b))
                if min(im.size) >= 64:
                    return im, f"Web Search: {title[:36]}"
    except Exception as exc:
        logger.debug("DDG image lookup skipped for %r: %s", query, exc)
    return None


def _matte_background(im: Image.Image) -> Image.Image:
    """
    Preserves true alpha transparency if PNG already has alpha; otherwise floods uniform
    bright/flat studio background from corners into transparent RGBA so characters float cleanly.
    """
    if im.mode == "RGBA":
        arr = np.array(im)
        if np.any(arr[:, :, 3] < 240):
            return im
    rgb = im.convert("RGB")
    arr = np.array(rgb)
    h, w = arr.shape[:2]
    # Sample 4 corners to check if image has uniform white/light/solid paper background
    corners = np.array([arr[2, 2], arr[2, w - 3], arr[h - 3, 2], arr[h - 3, w - 3]], dtype=np.float32)
    corner_std = float(np.std(corners))
    bg_col = np.mean(corners, axis=0)
    alpha = np.full((h, w), 255, dtype=np.uint8)
    if corner_std < 38.0 and (np.mean(bg_col) > 205 or np.mean(bg_col) < 35):
        # Flood-fill from border seeds matching corner background tolerance
        mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
        tol = (22, 22, 22)
        flags = 4 | (255 << 8) | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        for sx, sy in [(1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2)]:
            cv2.floodFill(bgr.copy(), mask, (sx, sy), (0, 0, 0), tol, tol, flags)
        bg_mask = mask[1:-1, 1:-1] > 0
        # Keep only if doesn't wipe out entire subject (>15% foreground preserved)
        if np.mean(~bg_mask) > 0.14:
            alpha[bg_mask] = 0
    rgba = np.dstack([arr, alpha])
    return Image.fromarray(rgba, mode="RGBA")


def _soft_foreground_oval_if_opaque(rgba: Image.Image) -> Image.Image:
    """If an image has no transparent edges (or messy corner halos), cleanly mask to a rounded dish/center cutout."""
    arr = np.array(rgba)
    h, w = arr.shape[:2]
    # Apply rounded center dish cutout whenever edge corners are opaque (>65% non-transparent border)
    border_alpha = np.concatenate([arr[0, :, 3], arr[-1, :, 3], arr[:, 0, 3], arr[:, -1, 3]])
    if np.mean(border_alpha > 200) < 0.45:
        return rgba
    yy, xx = np.ogrid[:h, :w]
    cy, cx = h * 0.52, w * 0.5
    ry, rx = h * 0.42, w * 0.42
    dist = ((xx - cx) / max(1.0, rx)) ** 2 + ((yy - cy) / max(1.0, ry)) ** 2
    arr[:, :, 3] = np.where(dist <= 1.0, arr[:, :, 3], 0).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _open_contour_to_smooth_svg_d(pts: List[Tuple[float, float]]) -> str:
    """Converts an open ink contour into organic hand-drawn quadratic Bezier curves."""
    n = len(pts)
    if n < 2:
        return ""
    if n == 2:
        return f"M {pts[0][0]:.1f} {pts[0][1]:.1f} L {pts[1][0]:.1f} {pts[1][1]:.1f}"
    parts = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, n - 1):
        cx, cy = pts[i]
        nx, ny = pts[i + 1]
        mx, my = (cx + nx) * 0.5, (cy + ny) * 0.5
        parts.append(f"Q {cx:.1f} {cy:.1f} {mx:.1f} {my:.1f}")
    parts.append(f"L {pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return " ".join(parts)


def _fetch_wikipedia_reality_context(prompt: str) -> str:
    """Retrieves real-world factual context (ingredients, appearance, actions) from Wikipedia to ground the 1.5B director."""
    toks = _meaningful_tokens(prompt)
    if not toks:
        return ""
    search_q = " ".join(toks[:3])
    if search_q in _CONTEXT_CACHE:
        return _CONTEXT_CACHE[search_q]
    snippets: List[str] = []
    try:
        api = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(search_q) + "&srlimit=3&format=json"
        raw = _fetch_bytes(api, timeout=4)
        if raw:
            hits = (json.loads(raw.decode("utf-8", errors="ignore")).get("query") or {}).get("search") or []
            for h in hits[:2]:
                title = str(h.get("title") or "").strip()
                if not title:
                    continue
                s_raw = _fetch_bytes("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")), timeout=4)
                if s_raw:
                    ext = str(json.loads(s_raw.decode("utf-8", errors="ignore")).get("extract") or "").strip()
                    if ext:
                        snippets.append(f"{title}: {ext[:260]}")
    except Exception:
        pass
    out = " | ".join(snippets)[:500]
    _CONTEXT_CACHE[search_q] = out
    return out


def _infer_physics_kind(prompt: str, context_txt: str = "", explicit: str = "") -> str:
    if explicit in ("steam_heat", "sizzle_sparks", "syrup_glaze", "rain_streaks", "speed_lines", "ambient_glow"):
        return explicit
    low = (str(prompt or "") + " " + str(context_txt or "")).lower()
    if any(k in low for k in ("rain", "storm", "wet", "gotham", "noir", "alley")):
        return "rain_streaks"
    if any(k in low for k in ("biryani", "biriyani", "cooking", "cook", "boil", "steam", "soup", "ramen", "coffee", "tea", "curry", "hot ")):
        return "steam_heat"
    if any(k in low for k in ("pancake", "syrup", "butter", "waffle", "donut", "doughnut", "cake")):
        return "syrup_glaze"
    if any(k in low for k in ("fry", "grill", "fire", "flame", "sparks", "roast", "tandoor")):
        return "sizzle_sparks"
    if any(k in low for k in ("chase", "fight", "run", "jump", "punch", "anime", "action", "hero", "fly")):
        return "speed_lines"
    return "ambient_glow"


def _build_physics_and_rig_defs(rig_kind: str, physics_kind: str, dur: float) -> Tuple[str, str]:
    """Builds continuous CSS keyframes for articulated subject/prop rigs and physical environment particles."""
    cycle = max(2.2, min(4.8, float(dur or 3.6)))
    if rig_kind == "lift_bite":
        subj_kf = (
            "@keyframes qsvgRigAction {\n"
            "  0%, 100% { transform: translate(0px, 0px) rotate(0deg) scale(1); }\n"
            "  35% { transform: translate(-4px, 7px) rotate(-3.2deg) scale(1.02); }\n"
            "  55% { transform: translate(2px, 3px) rotate(-1.5deg) scale(1.03); }\n"
            "  78% { transform: translate(4px, -4px) rotate(2deg) scale(1.015); }\n"
            "}"
        )
        prop_kf = (
            "@keyframes qsvgPropAction {\n"
            "  0%, 100% { transform: translateY(0px) scale(1); }\n"
            "  40% { transform: translateY(-7px) scale(1.035); }\n"
            "  70% { transform: translateY(-2px) scale(0.99); }\n"
            "}"
        )
    elif rig_kind == "stir_simmer":
        subj_kf = (
            "@keyframes qsvgRigAction {\n"
            "  0%, 100% { transform: translate(0px, 0px) rotate(0deg) scale(1); }\n"
            "  25% { transform: translate(-3px, -2px) rotate(-1.2deg) scale(1.015); }\n"
            "  50% { transform: translate(3px, 1px) rotate(1.1deg) scale(1.022); }\n"
            "  75% { transform: translate(-2px, 2px) rotate(-0.8deg) scale(1.01); }\n"
            "}"
        )
        prop_kf = (
            "@keyframes qsvgPropAction {\n"
            "  0%, 100% { transform: translateY(0px) rotate(0deg); }\n"
            "  50% { transform: translateY(-4px) rotate(1.8deg); }\n"
            "}"
        )
    elif rig_kind in ("walk_stride", "action_lunge"):
        subj_kf = (
            "@keyframes qsvgRigAction {\n"
            "  0%, 100% { transform: translate(0px, 0px) rotate(0deg) scale(1); }\n"
            "  30% { transform: translate(6px, -6px) rotate(2.5deg) scale(1.025); }\n"
            "  65% { transform: translate(-5px, 3px) rotate(-1.8deg) scale(1.01); }\n"
            "}"
        )
        prop_kf = "@keyframes qsvgPropAction { 0%, 100% { transform: translateY(0px); } 50% { transform: translateY(-4px); } }"
    else:
        subj_kf = (
            "@keyframes qsvgRigAction {\n"
            "  0%, 100% { transform: translateY(0px) scale(1, 1); }\n"
            "  50% { transform: translateY(-5px) scale(1.018, 1.024); }\n"
            "}"
        )
        prop_kf = "@keyframes qsvgPropAction { 0%, 100% { transform: translateY(0px) scale(1); } 50% { transform: translateY(-3px) scale(1.02); } }"

    phys_kf = (
        "@keyframes qsvgSteam { 0% { opacity: 0; transform: translateY(10px) scaleX(0.88); } 35% { opacity: 0.58; } 100% { opacity: 0; transform: translateY(-52px) scaleX(1.18); } }\n"
        "@keyframes qsvgRain { 0% { opacity: 0; transform: translate(18px, -70px); } 25% { opacity: 0.55; } 100% { opacity: 0; transform: translate(-42px, 140px); } }\n"
        "@keyframes qsvgSpark { 0% { opacity: 0; transform: translateY(8px) scale(0.7); } 40% { opacity: 0.9; } 100% { opacity: 0; transform: translate(-10px, -65px) scale(1.2); } }\n"
        "@keyframes qsvgGlint { 0%, 100% { opacity: 0.14; transform: translateX(-18px); } 50% { opacity: 0.48; transform: translateX(18px); } }\n"
        f"#subject-rig {{ transform-box: fill-box; transform-origin: 50% 85%; animation: qsvgRigAction {cycle:.2f}s ease-in-out infinite; }}\n"
        f"#prop-rig {{ transform-box: fill-box; transform-origin: 50% 70%; animation: qsvgPropAction {max(1.8, cycle*0.8):.2f}s ease-in-out infinite; }}\n"
        f"#camera-rig {{ transform-box: view-box; transform-origin: 50% 50%; animation: qsvgCamDrift {max(4.0, cycle*1.6):.2f}s ease-in-out infinite; }}\n"
        "@keyframes qsvgCamDrift { 0%, 100% { transform: scale(1) translate(0px, 0px); } 50% { transform: scale(1.035) translate(0px, -4px); } }\n"
    )
    return subj_kf + "\n" + prop_kf + "\n" + phys_kf, physics_kind


def _build_physics_layer(physics_kind: str, w: int, h: int, pal: Dict[str, Any], anchor_y: float) -> str:
    ac0, ac1 = pal["accent"]
    cx = w * 0.5
    parts: List[str] = []
    if physics_kind == "steam_heat":
        for i, dx in enumerate((-72, -24, 24, 72)):
            dly = i * 0.45
            parts.append(
                f'<path d="M {cx + dx:.1f} {anchor_y:.1f} Q {cx + dx - 18:.1f} {anchor_y - 38:.1f} {cx + dx + 8:.1f} {anchor_y - 76:.1f} '
                f'T {cx + dx - 6:.1f} {anchor_y - 135:.1f}" fill="none" stroke="{pal["highlight"]}" stroke-width="5.5" '
                f'stroke-linecap="round" opacity="0" style="animation: qsvgSteam 2.4s ease-out {dly:.2f}s infinite;" filter="url(#softGlow)"/>'
            )
    elif physics_kind == "sizzle_sparks":
        for i, (dx, dy) in enumerate([(-85, 10), (-30, -15), (22, 5), (68, -20), (-55, -35), (48, 12)]):
            dly = i * 0.3
            parts.append(
                f'<circle cx="{cx + dx:.1f}" cy="{anchor_y + dy:.1f}" r="{3 + (i % 3):.1f}" fill="{ac1}" opacity="0" '
                f'style="animation: qsvgSpark 1.7s ease-out {dly:.2f}s infinite;" filter="url(#softGlow)"/>'
            )
    elif physics_kind == "syrup_glaze":
        parts.append(
            f'<ellipse cx="{cx:.1f}" cy="{h * 0.68:.1f}" rx="{w * 0.22:.1f}" ry="18" fill="{ac1}" opacity="0.25" '
            f'filter="url(#softGlow)" style="animation: qsvgGlint 2.6s ease-in-out infinite;"/>'
        )
        for i, dx in enumerate((-38, 0, 38)):
            parts.append(
                f'<path d="M {cx + dx:.1f} {anchor_y + 20:.1f} Q {cx + dx - 10:.1f} {anchor_y - 18:.1f} {cx + dx + 6:.1f} {anchor_y - 54:.1f}" '
                f'fill="none" stroke="{pal["highlight"]}" stroke-width="3.2" stroke-linecap="round" opacity="0" '
                f'style="animation: qsvgSteam 2.6s ease-out {i * 0.55:.2f}s infinite;"/>'
            )
    elif physics_kind == "rain_streaks":
        for i in range(14):
            rx = (w / 14.0) * i + 24
            ry = h * (0.12 + (i % 4) * 0.16)
            dly = (i % 5) * 0.22
            parts.append(
                f'<line x1="{rx:.1f}" y1="{ry:.1f}" x2="{rx - 22:.1f}" y2="{ry + 68:.1f}" stroke="{pal["highlight"]}" '
                f'stroke-width="1.4" stroke-linecap="round" opacity="0" style="animation: qsvgRain 1.15s linear {dly:.2f}s infinite;"/>'
            )
    elif physics_kind == "speed_lines":
        for i in range(8):
            ang = math.radians(i * 45 + 15)
            r0, r1 = min(w, h) * 0.32, min(w, h) * 0.48
            parts.append(
                f'<line x1="{cx + math.cos(ang)*r0:.1f}" y1="{h*0.44 + math.sin(ang)*r0:.1f}" '
                f'x2="{cx + math.cos(ang)*r1:.1f}" y2="{h*0.44 + math.sin(ang)*r1:.1f}" stroke="{ac1}" '
                f'stroke-width="2.2" stroke-linecap="round" opacity="0.28" style="animation: qsvgGlint 1.8s ease-in-out {i*0.12:.2f}s infinite;"/>'
            )
    else:
        parts.append(
            f'<circle cx="{cx + w*0.14:.1f}" cy="{h*0.32:.1f}" r="5" fill="{ac1}" opacity="0" '
            f'style="animation: qsvgSpark 3.0s ease-in-out infinite;" filter="url(#softGlow)"/>'
        )
    return '<g id="reality-physics">\n    ' + "\n    ".join(parts) + "\n  </g>"


def _contour_to_smooth_svg_d(pts: np.ndarray, offset_x: float, offset_y: float, scale: float) -> str:
    """Converts an OpenCV polygon contour into a smooth rounded cubic-quadratic SVG path string."""
    n = len(pts)
    if n < 3:
        return ""
    coords = [(offset_x + float(p[0][0]) * scale, offset_y + float(p[0][1]) * scale) for p in pts]
    if n == 3:
        return f"M {coords[0][0]:.1f} {coords[0][1]:.1f} L {coords[1][0]:.1f} {coords[1][1]:.1f} L {coords[2][0]:.1f} {coords[2][1]:.1f} Z"
    mid0 = ((coords[-1][0] + coords[0][0]) * 0.5, (coords[-1][1] + coords[0][1]) * 0.5)
    parts = [f"M {mid0[0]:.1f} {mid0[1]:.1f}"]
    for i in range(n):
        cx, cy = coords[i]
        nx, ny = coords[(i + 1) % n]
        mx, my = (cx + nx) * 0.5, (cy + ny) * 0.5
        parts.append(f"Q {cx:.1f} {cy:.1f} {mx:.1f} {my:.1f}")
    parts.append("Z")
    return " ".join(parts)


def _vectorize_image_to_svg_paths(
    im: Image.Image,
    target_box: Tuple[float, float, float, float],
    style_key: str,
    n_colors: int = 11,
    max_fill_paths: int = 65,
    max_ink_paths: int = 42,
    draw_delay_offset: float = 0.0,
    is_cartoon_cutout: Optional[bool] = None,
) -> Tuple[List[str], List[str]]:
    """
    Traces any raster artwork/character reference into genuine layered K-Means cel-shaded
    SVG `<path>` fills + dark ink outline strokes with progressive `stroke-dashoffset` timing.
    """
    bx, by, bw, bh = target_box
    rgba = _matte_background(im)
    # Tight crop to visible alpha bounding box so subject fills target box cleanly
    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    rw, rh = rgba.size
    if rw < 8 or rh < 8:
        return [], []

    # Fit inside target_box preserving aspect ratio
    fit_s = min(bw / float(rw), bh / float(rh))
    draw_w = max(32, int(round(rw * fit_s)))
    draw_h = max(32, int(round(rh * fit_s)))
    # Detect whether original source was an alpha cartoon cutout vs opaque scene/food photograph
    detected_alpha = float(np.mean(np.array(rgba)[:, :, 3] < 90)) > 0.12
    has_transparent_bg = detected_alpha if is_cartoon_cutout is None else bool(is_cartoon_cutout)
    work_max = 320 if has_transparent_bg else 260
    wk_s = min(1.0, work_max / float(max(rw, rh)))
    wk_w, wk_h = max(48, int(round(rw * wk_s))), max(48, int(round(rh * wk_s)))
    small = rgba.resize((wk_w, wk_h), Image.Resampling.LANCZOS)

    arr = np.array(small)
    alpha_mask = (arr[:, :, 3] > 90).astype(np.uint8) * 255
    rgb = arr[:, :, :3]
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    if has_transparent_bg:
        smooth_bgr = cv2.bilateralFilter(bgr, d=7, sigmaColor=55, sigmaSpace=55)
    else:
        # Mean-shift painterly posterization turns real photos into clean cel-shaded vector regions without rice/grain noise
        smooth_bgr = cv2.pyrMeanShiftFiltering(bgr, sp=14, sr=30)
    smooth_rgb = cv2.cvtColor(smooth_bgr, cv2.COLOR_BGR2RGB)

    fg_pixels = smooth_rgb[alpha_mask > 0]
    if len(fg_pixels) < 50:
        return [], []

    eff_k = n_colors if has_transparent_bg else max(n_colors, 18)
    k = min(eff_k, max(4, len(fg_pixels) // 40))
    samples = np.float32(fg_pixels)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 16, 1.0)
    _, labels, centers = cv2.kmeans(samples, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    centers_u8 = np.uint8(np.clip(centers, 0, 255))

    quant_img = np.zeros_like(smooth_rgb)
    quant_img[alpha_mask > 0] = centers_u8[labels.flatten()]

    if style_key == "minimal_swiss":
        gray = cv2.cvtColor(quant_img, cv2.COLOR_RGB2GRAY)
        quant_img = np.stack([gray, gray, gray], axis=-1)

    off_x = bx + (bw - draw_w) * 0.5
    off_y = by + (bh - draw_h) * 0.5
    scale = draw_w / float(wk_w)

    eff_max_fills = max_fill_paths if has_transparent_bg else max(max_fill_paths, 175)
    region_candidates: List[Tuple[float, str, np.ndarray]] = []
    min_area = (wk_w * wk_h) * (0.0009 if has_transparent_bg else 0.0014)
    for ci in range(k):
        c_col = centers_u8[ci]
        c_mask = (np.all(quant_img == c_col, axis=-1) & (alpha_mask > 0)).astype(np.uint8) * 255
        c_mask = cv2.morphologyEx(c_mask, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        contours, _ = cv2.findContours(c_mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        hex_col = f"#{int(c_col[0]):02x}{int(c_col[1]):02x}{int(c_col[2]):02x}"
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < min_area:
                continue
            eps = max(0.85, 0.0055 * cv2.arcLength(cnt, True))
            approx = cv2.approxPolyDP(cnt, eps, True)
            if len(approx) >= 3:
                region_candidates.append((area, hex_col, approx))

    fill_paths: List[str] = []
    sil_contours, _ = cv2.findContours(alpha_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for sc in sil_contours:
        if cv2.contourArea(sc) > min_area * 6:
            s_approx = cv2.approxPolyDP(sc, 1.3, True)
            sd = _contour_to_smooth_svg_d(s_approx, off_x, off_y, scale)
            if sd:
                fill_paths.append(f'<path class="qsvg-fill" d="{sd}" fill="#1e293b" style="animation-delay:{draw_delay_offset + 0.52:.2f}s"/>')

    region_candidates.sort(key=lambda x: x[0], reverse=True)
    for r_idx, (_, hex_col, approx) in enumerate(region_candidates[:eff_max_fills]):
        d = _contour_to_smooth_svg_d(approx, off_x, off_y, scale)
        if d:
            dly = draw_delay_offset + 0.60 + (r_idx / max(1, eff_max_fills)) * 0.90
            fill_paths.append(f'<path class="qsvg-fill" d="{d}" fill="{hex_col}" style="animation-delay:{dly:.2f}s"/>')

    gray_s = cv2.cvtColor(smooth_rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray_s, 95 if has_transparent_bg else 185, 210 if has_transparent_bg else 255)
    sil_border = cv2.morphologyEx(alpha_mask, cv2.MORPH_GRADIENT, np.ones((2, 2), np.uint8))
    combined_ink = cv2.bitwise_or(cv2.bitwise_and(edges, alpha_mask), sil_border)
    ink_contours, _ = cv2.findContours(combined_ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    ink_contours = sorted(ink_contours, key=lambda c: cv2.arcLength(c, False), reverse=True)

    pal_ink = QWEN_SVG_STYLES.get(style_key, QWEN_SVG_STYLES["realistic_vector"])["stroke"]
    if not has_transparent_bg:
        # Subtle dark cel-ink on raster photography (prevents bright white wireframe noise over food/textures)
        pal_ink = "#18181b"
    elif style_key == "cyber_neon":
        pal_ink = "#38bdf8"
    elif style_key == "cinematic_noir":
        pal_ink = "#e4e4e7"

    ink_paths: List[str] = []
    eff_max_inks = max_ink_paths if has_transparent_bg else min(22, max_ink_paths)
    for i_idx, cnt in enumerate(ink_contours[:eff_max_inks]):
        arc = cv2.arcLength(cnt, False)
        if arc < (16 if has_transparent_bg else 44):
            continue
        approx = cv2.approxPolyDP(cnt, 1.35 if has_transparent_bg else 2.2, False)
        if len(approx) < 2:
            continue
        pts = [(off_x + float(p[0][0]) * scale, off_y + float(p[0][1]) * scale) for p in approx]
        d = _open_contour_to_smooth_svg_d(pts)
        dly = draw_delay_offset + (i_idx / max(1, min(len(ink_contours), eff_max_inks))) * 1.15
        ink_opacity = "" if has_transparent_bg else ' stroke-opacity="0.38"'
        ink_paths.append(
            f'<path class="qsvg-ink" pathLength="1000" d="{d}" fill="none" stroke="{pal_ink}" '
            f'stroke-width="{"1.6" if has_transparent_bg else "1.1"}"{ink_opacity} stroke-linecap="round" stroke-linejoin="round" style="animation-delay:{dly:.2f}s"/>'
        )
    return fill_paths, ink_paths


class QwenSVGHarness:
    """
    Open-World Web-Researching & Contour-Vectorizing SVG Harness powered by Qwen2.5-1.5B-Instruct:
      1. Separate Moderation Check (allows creative & NSFW prompts unless blocked by hard safety boundaries).
      2. AI Visual Research Decomposition -> searches Wikipedia / Bing Images for real character/object visuals.
      3. Multi-Tone Contour-Bezier Vectorizer -> crisp layered `<path>`s + live animated ink sketch strokes.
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

    def _decompose_visual_plan(self, prompt: str, style_key: str) -> Dict[str, Any]:
        clean_p = _normalize_query_text(prompt)
        p_low = clean_p.lower()
        palette = QWEN_SVG_STYLES.get(style_key, QWEN_SVG_STYLES["realistic_vector"])

        stripped = " ".join(_meaningful_tokens(clean_p)) or clean_p
        is_cartoon = any(k in p_low for k in ("cartoon", "anime", "family guy", "doraemon", "simpsons", "pokemon", "naruto", "goku", "illustration"))

        reality_ctx = _fetch_wikipedia_reality_context(clean_p)
        phys_kind = _infer_physics_kind(clean_p, reality_ctx)
        rig_kind = "lift_bite" if any(k in p_low for k in ("eating", "eat", "drinking", "drink", "sipping")) else (
            "stir_simmer" if any(k in p_low for k in _COOKING_WORDS) else (
                "action_lunge" if any(k in p_low for k in ("running", "fighting", "flying", "jump", "chase")) else "breath_tilt"
            )
        )

        plan: Dict[str, Any] = {
            "eyebrow": f"QWEN-SVG // {palette['label'].upper()}",
            "title": (stripped[:32] or "CINECUT VISUAL").upper(),
            "subtitle": clean_p[:80],
            "combined_query": stripped,
            "subject_query": "",
            "prop_query": "",
            "reality_context": reality_ctx,
            "physics": phys_kind,
            "rig": rig_kind,
            "prefer_illustration": is_cartoon or style_key == "anime_cel",
            "has_table": any(k in p_low for k in ("eating", "eat", "pancake", "plate", "dinner", "lunch", "breakfast", "table", "coffee")),
            "motion": "float_zoom",
        }

        m_act = re.search(r"(.+?)\b(?:eating|holding|drinking|riding|fighting|next\s+to|with)\b(.+)", p_low)
        if m_act:
            s_q = " ".join(_meaningful_tokens(m_act.group(1)))
            p_q = " ".join(_meaningful_tokens(m_act.group(2)))
            if s_q and p_q and set(p_q.split()) != set(s_q.split()):
                plan["subject_query"] = s_q
                plan["prop_query"] = p_q

        llm = self.llm_director
        has_llm = bool(llm and (llm.ensure_loaded() if hasattr(llm, "ensure_loaded") else getattr(llm, "has_llm", False)))
        if has_llm and hasattr(llm, "generate_chat"):
            try:
                sys_msg = (
                    "You are a Reality-Grounded SVG Animation Director. Using the real-world Wikipedia context below, output ONLY valid JSON.\n"
                    f"Real-World Context: {reality_ctx[:260]}\n"
                    'Example A -> Prompt: "Family guy eating pancakes"\n'
                    'JSON: {"title":"Peter Griffin Pancakes","combined_query":"Peter Griffin pancakes","subject_query":"Peter Griffin","prop_query":"pancakes","has_table":true,"physics":"syrup_glaze","rig":"lift_bite","motion":"float_zoom"}\n'
                    'Example B -> Prompt: "Making chicken biriyani"\n'
                    'JSON: {"title":"Chicken Biryani","combined_query":"chicken biryani","subject_query":"","prop_query":"","has_table":false,"physics":"steam_heat","rig":"stir_simmer","motion":"pulse_glow"}\n'
                    'Example C -> Prompt: "Spiderman in rainy neon city"\n'
                    'JSON: {"title":"Spider-Man Neon City","combined_query":"Spider-Man neon city","subject_query":"Spider-Man","prop_query":"","has_table":false,"physics":"rain_streaks","rig":"action_lunge","motion":"drift_parallax"}\n'
                    "Rules: Fix spellings to standard English; resolve TV/anime characters to their proper full name; "
                    "ONLY fill BOTH subject_query and prop_query when a character interacts with a separate object/food."
                )
                raw = llm.generate_chat(sys_msg, f"Prompt: {clean_p}", max_tokens=200)
                parsed = _extract_json_block(raw)
                bad_placeholders = ("best image query", "complete scene", "specific proper", "concise foreground", "e.g.", "2-4 words")

                def _valid_q(val: Any, limit: int) -> str:
                    s = _normalize_query_text(str(val or ""))[:limit]
                    sl = s.lower()
                    if not s or any(b in sl for b in bad_placeholders):
                        return ""
                    return s

                t_val = _valid_q(parsed.get("title"), 40)
                if t_val:
                    plan["title"] = t_val
                c_val = _valid_q(parsed.get("combined_query"), 90)
                if c_val:
                    plan["combined_query"] = c_val
                s_val = _valid_q(parsed.get("subject_query"), 70)
                p_val = _valid_q(parsed.get("prop_query"), 70)
                if s_val:
                    plan["subject_query"] = s_val
                if p_val:
                    s_toks = set(_meaningful_tokens(plan.get("subject_query") or plan["combined_query"]))
                    p_toks = set(_meaningful_tokens(p_val))
                    # Avoid splitting a single dish/entity into itself + ingredient (e.g. "Chicken Biryani" + "Chicken")
                    if p_toks and not p_toks.issubset(s_toks):
                        plan["prop_query"] = p_val
                    else:
                        plan["prop_query"] = ""
                elif "prop_query" in parsed and not parsed.get("prop_query"):
                    # Keep explicit foreground prop if prompt clearly described "<subject> eating/holding <prop>"
                    if not m_act:
                        plan["prop_query"] = ""
                # Cooking/recipe prompts have no cartoon character protagonist unless named before verb
                if re.match(r"^(?:making|cooking|preparing|baking|frying)\b", p_low):
                    plan["subject_query"] = ""
                    plan["prop_query"] = ""
                if isinstance(parsed.get("has_table"), bool):
                    plan["has_table"] = parsed["has_table"]
                if parsed.get("motion") in ("float_zoom", "pulse_glow", "drift_parallax"):
                    plan["motion"] = parsed["motion"]
                if parsed.get("physics") in ("steam_heat", "sizzle_sparks", "syrup_glaze", "rain_streaks", "speed_lines", "ambient_glow"):
                    plan["physics"] = parsed["physics"]
                if parsed.get("rig") in ("lift_bite", "stir_simmer", "walk_stride", "action_lunge", "breath_tilt"):
                    plan["rig"] = parsed["rig"]
            except Exception as exc:
                logger.debug("Qwen-SVG query planner fallback: %s", exc)
        return plan

    def _research_and_vectorize(
        self,
        plan: Dict[str, Any],
        w: int,
        h: int,
        style_key: str,
        allow_nsfw: bool = True,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> Tuple[str, str, List[str]]:
        """Researches genuine open-world visual references and traces them into layered animated SVG `<path>`s."""
        sources: List[str] = []
        mid_svg_parts: List[str] = []

        if progress_cb:
            progress_cb(25, f"Researching visuals: {plan['combined_query'][:42]}...")

        subj_res: Optional[Tuple[Image.Image, str]] = None
        prop_res: Optional[Tuple[Image.Image, str]] = None
        pref_ill = bool(plan.get("prefer_illustration", False))

        sq = (plan.get("subject_query") or "").strip()
        pq = (plan.get("prop_query") or "").strip()
        comb = (plan.get("combined_query") or plan.get("subtitle") or "").strip()

        if sq and pq:
            subj_res = _wiki_image_lookup(sq, reject_show_logos=True)
            if subj_res is None:
                # Search Wikipedia directly for the show/movie's protagonist character before falling back to LLM
                subj_res = _wiki_image_lookup(f"{sq} character", reject_show_logos=True)
            if subj_res is None:
                llm = self.llm_director
                if llm and hasattr(llm, "generate_chat") and getattr(llm, "has_llm", False):
                    try:
                        c_raw = llm.generate_chat(
                            "Reply ONLY with the 2-3 word full name of the iconic main character. Example: Breaking Bad -> Walter White.",
                            f"Show or title: {sq}",
                            max_tokens=16,
                        )
                        c_name = re.sub(r"[\"'`.\n].*", "", str(c_raw or "")).strip()[:50]
                        if c_name and c_name.lower() != sq.lower():
                            subj_res = _wiki_image_lookup(c_name, reject_show_logos=True)
                    except Exception:
                        pass
            if subj_res is None:
                subj_res = (
                    _wiki_image_lookup(sq)
                    or _openverse_image_lookup(sq, allow_nsfw=allow_nsfw, prefer_illustration=True)
                    or _commons_image_lookup(sq)
                )
            pq_core = re.sub(r"\b(stack|some|plate|of|fresh)\b", " ", pq.lower()).strip() or pq
            prop_res = (
                _wiki_image_lookup(pq_core)
                or _commons_image_lookup(pq_core)
                or _openverse_image_lookup(pq, allow_nsfw=allow_nsfw, prefer_illustration=True)
            )

        if subj_res is None:
            for cand_q in [q for q in (comb, sq, plan.get("subtitle") or "") if str(q).strip()]:
                subj_res = (
                    _wiki_image_lookup(cand_q)
                    or _openverse_image_lookup(cand_q, allow_nsfw=allow_nsfw, prefer_illustration=pref_ill)
                    or _commons_image_lookup(cand_q)
                )
                if subj_res is not None:
                    matted_sub = _matte_background(subj_res[0])
                    orig_cutout = float(np.mean(np.array(matted_sub)[:, :, 3] < 90)) > 0.12
                    subj_res = (_soft_foreground_oval_if_opaque(matted_sub), subj_res[1], orig_cutout)
                    break

        if not subj_res and not prop_res:
            return "", "", sources

        has_table = bool(plan.get("has_table") and prop_res is not None)
        table_y = h * 0.65

        if progress_cb:
            progress_cb(60, "Tracing contours & vector cel layers...")

        subj_fill: List[str] = []
        subj_ink: List[str] = []
        prop_fill: List[str] = []
        prop_ink: List[str] = []

        if subj_res is not None:
            s_img = subj_res[0]
            s_src = subj_res[1]
            s_cutout = subj_res[2] if len(subj_res) > 2 else None
            sources.append(s_src)
            if has_table and prop_res is not None:
                s_box = (w * 0.14, h * 0.13, w * 0.72, h * 0.62)
            else:
                s_box = (w * 0.08, h * 0.12, w * 0.84, h * 0.74)
            subj_fill, subj_ink = _vectorize_image_to_svg_paths(
                s_img, s_box, style_key, n_colors=14, max_fill_paths=105, max_ink_paths=55,
                draw_delay_offset=0.0, is_cartoon_cutout=s_cutout,
            )

        table_layer = ""
        if has_table:
            table_layer = (
                f'<g id="scene-table">\n'
                f'      <path d="M 0 {table_y:.1f} L {w} {table_y:.1f} L {w} {h} L 0 {h} Z" fill="url(#woodTable)" stroke="rgba(255,255,255,0.16)" stroke-width="1.5"/>\n'
                f'      <ellipse cx="{w/2:.1f}" cy="{table_y + 22:.1f}" rx="{w*0.36:.1f}" ry="16" fill="#09090b" opacity="0.28"/>\n'
                f'    </g>\n    '
            )

        if prop_res is not None and (has_table or subj_res is None):
            p_img, p_src = prop_res[0], prop_res[1]
            sources.append(p_src)
            has_orig_alpha = p_img.mode in ("RGBA", "LA") and np.any(np.array(p_img.convert("RGBA"))[:, :, 3] < 220)
            p_rgba = _matte_background(p_img) if has_orig_alpha else _soft_foreground_oval_if_opaque(p_img.convert("RGBA"))
            p_box = (w * 0.25, h * 0.56, w * 0.50, h * 0.24) if has_table else (w * 0.12, h * 0.14, w * 0.76, h * 0.70)
            prop_fill, prop_ink = _vectorize_image_to_svg_paths(
                p_rgba, p_box, style_key, n_colors=12, max_fill_paths=60, max_ink_paths=30,
                draw_delay_offset=0.55, is_cartoon_cutout=bool(has_orig_alpha),
            )

        # Grounded contact cast shadow directly under focal contact plane + articulated rigs + studio 3-tone shading
        shadow_y = (table_y + 8.0) if has_table else (h * 0.84)
        shadow_rx = w * (0.28 if has_table else 0.34)
        cast_shadow = (
            f'<ellipse id="cast-shadow" cx="{w/2:.1f}" cy="{shadow_y:.1f}" rx="{shadow_rx:.1f}" ry="22" '
            f'fill="#09090b" opacity="0.42" filter="url(#softGlow)"/>\n    '
        )
        prop_svg = (
            f'<g id="prop-rig">\n      ' + "\n      ".join(prop_fill + prop_ink) + '\n    </g>'
            if (prop_fill or prop_ink) else ""
        )
        focal_svg = (
            cast_shadow
            + f'<g id="subject-rig">\n      ' + "\n      ".join(subj_fill + subj_ink) + '\n    </g>\n    '
            + table_layer
            + prop_svg
        )
        return "\n    ".join(mid_svg_parts), focal_svg, sources

    def _fallback_procedural_svg(self, prompt: str, w: int, h: int, pal: Dict[str, Any], style_key: str) -> Tuple[str, str]:
        """Minimal offline geometric artwork fallback when internet research is disabled or offline."""
        cx, cy = w / 2.0, h * 0.46
        r_main = min(w, h) * 0.24
        ac0, ac1 = pal["accent"]
        mid_svg = (
            f'<circle cx="{cx - r_main*0.65:.1f}" cy="{cy - 55:.1f}" r="{r_main:.1f}" fill="url(#accentOrb)" opacity="0.48" filter="url(#softGlow)"/>\n'
            f'    <circle cx="{cx + r_main*0.75:.1f}" cy="{cy + 45:.1f}" r="{r_main * 0.88:.1f}" fill="url(#beamGrad)" opacity="0.32" filter="url(#softGlow)"/>'
        )
        focal_svg = (
            f'<g id="offline-vector-fallback">\n'
            f'      <rect class="qsvg-ink" pathLength="1000" x="{cx - r_main:.1f}" y="{cy - r_main:.1f}" width="{r_main*2:.1f}" height="{r_main*2:.1f}" rx="34" fill="url(#glassCard)" stroke="{ac1}" stroke-width="2.4"/>\n'
            f'      <circle class="qsvg-ink" pathLength="1000" cx="{cx:.1f}" cy="{cy:.1f}" r="{r_main*0.58:.1f}" fill="none" stroke="{ac0}" stroke-width="3" style="animation-delay:0.25s"/>\n'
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
        research_web: bool = True,
        progress_cb: Optional[Callable[[int, str], None]] = None,
        override_plan: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Generates a complete open-world researched + volumetric cel-shaded + reality-animated Qwen-SVG document."""
        mod = check_content_moderation(prompt, context="qwen_svg")
        if not mod["allowed"]:
            raise ValueError(mod["reason"] or "Prompt blocked by moderation policy.")

        sk = style_key if style_key in QWEN_SVG_STYLES else "realistic_vector"
        pal = QWEN_SVG_STYLES[sk]
        w, h = _aspect_viewbox(aspect_ratio)
        if progress_cb:
            progress_cb(10, "Consulting reality context & planning visual choreography...")

        plan = dict(override_plan) if override_plan else self._decompose_visual_plan(prompt, sk)
        if title_override.strip():
            plan["title"] = title_override.strip()[:40]
        if subtitle_override.strip():
            plan["subtitle"] = subtitle_override.strip()[:92]

        sources: List[str] = []
        mid_svg, focal_svg = "", ""
        if research_web:
            mid_svg, focal_svg, sources = self._research_and_vectorize(
                plan, w, h, sk, allow_nsfw=True, progress_cb=progress_cb
            )

        if not focal_svg:
            mid_svg, focal_svg = self._fallback_procedural_svg(prompt, w, h, pal, sk)

        bg0, bg1, bg2 = pal["bg"]
        ac0, ac1 = pal["accent"]
        cx, cy = w / 2.0, h * 0.44
        r_main = min(w, h) * 0.24

        ambient_orb = f'<circle cx="{cx:.1f}" cy="{h*0.42:.1f}" r="{min(w,h)*0.36:.1f}" fill="url(#accentOrb)" opacity="0.34" filter="url(#softGlow)"/>'
        mid_svg = ambient_orb + ("\n    " + mid_svg if mid_svg else "")

        if sk == "cyber_neon":
            mid_svg += "\n    " + "\n    ".join(
                f'<line x1="0" y1="{h*0.74 + k*26:.1f}" x2="{w}" y2="{h*0.74 + k*26:.1f}" stroke="{ac0}" stroke-width="1" opacity="{max(0.06, 0.22 - k*0.025):.2f}"/>'
                for k in range(8)
            )
        elif sk == "anime_cel":
            mid_svg += "\n    " + "\n    ".join(
                f'<line x1="{cx + math.cos(math.radians(d))*r_main*1.65:.1f}" y1="{cy + math.sin(math.radians(d))*r_main*1.65:.1f}" x2="{cx + math.cos(math.radians(d))*max(w,h):.1f}" y2="{cy + math.sin(math.radians(d))*max(w,h):.1f}" stroke="{ac1}" stroke-width="1.3" opacity="0.09"/>'
                for d in range(0, 360, 30)
            )

        rig_kind = str(plan.get("rig") or "breath_tilt")
        phys_kind = _infer_physics_kind(prompt, str(plan.get("reality_context") or ""), str(plan.get("physics") or ""))
        rig_css, eff_phys = _build_physics_and_rig_defs(rig_kind, phys_kind, float(duration or 3.6))
        physics_anchor_y = h * (0.52 if plan.get("has_table") else 0.34)
        physics_svg = _build_physics_layer(eff_phys, w, h, pal, anchor_y=physics_anchor_y)

        # Studio upper-left key-light & lower-right shade overlay for 3-tone volumetric depth
        lighting_svg = (
            f'<g id="cel-lighting-overlay" opacity="0.28" style="mix-blend-mode:soft-light; pointer-events:none;">\n'
            f'      <rect width="{w}" height="{h}" fill="url(#celVolumeGrad)"/>\n'
            f'    </g>'
        )

        show_text = self._should_show_text_card(prompt, title_override, subtitle_override)
        typo_svg = ""
        if show_text:
            card_w = w - 84
            card_h = 172 if h >= w else 140
            card_x = 42
            card_y = h - card_h - (68 if h > w else 36)
            title_size = 40 if len(plan["title"]) <= 18 else (30 if len(plan["title"]) <= 28 else 24)
            typo_svg = f'''
  <g id="typography">
    <rect x="{card_x}" y="{card_y}" width="{card_w}" height="{card_h}" rx="20" fill="url(#glassCard)" stroke="rgba(255,255,255,0.2)" stroke-width="1.5"/>
    <text x="{card_x + 28}" y="{card_y + 42}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="13" font-weight="700" letter-spacing="2.2" fill="{ac1}">{html.escape(plan['eyebrow'])}</text>
    <text x="{card_x + 28}" y="{card_y + 92}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="{title_size}" font-weight="800" letter-spacing="-0.8" fill="{pal['highlight']}">{html.escape(plan['title'])}</text>
    <text x="{card_x + 28}" y="{card_y + 132}" font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif" font-size="17" font-weight="500" fill="#d4d4d8" opacity="0.9">{html.escape(plan['subtitle'][:56])}</text>
  </g>'''

        audio_svg = _build_cdct_audio_tag(prompt, sk, duration=duration) if enable_audio_code else ""

        # CSS keyframes make every SVG draw itself live stroke-by-stroke, then sustain articulated rig & physics motion!
        svg_doc = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <defs>
    <style>
      .qsvg-ink {{
        stroke-dasharray: 1000;
        stroke-dashoffset: 1000;
        animation: qsvgDraw 0.9s cubic-bezier(0.22, 1, 0.36, 1) forwards;
      }}
      .qsvg-fill {{
        opacity: 0;
        animation: qsvgFill 0.55s ease-out forwards;
      }}
      @keyframes qsvgDraw {{
        to {{ stroke-dashoffset: 0; }}
      }}
      @keyframes qsvgFill {{
        to {{ opacity: 1; }}
      }}
      {rig_css}
    </style>
    <linearGradient id="skyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg0}"/>
      <stop offset="55%" stop-color="{bg1}"/>
      <stop offset="100%" stop-color="{bg2}"/>
    </linearGradient>
    <linearGradient id="celVolumeGrad" x1="12%" y1="8%" x2="88%" y2="92%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.72"/>
      <stop offset="48%" stop-color="#808080" stop-opacity="0.0"/>
      <stop offset="100%" stop-color="#050507" stop-opacity="0.88"/>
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

  <g id="camera-rig">
    <g id="backdrop">
      <rect width="{w}" height="{h}" fill="url(#skyGrad)"/>
      <rect width="{w}" height="{h}" fill="url(#dotGrid)"/>
    </g>

    <g id="midground-depth">
      {mid_svg}
    </g>

    <g id="focal-subject">
      {focal_svg}
    </g>
    {physics_svg}
    {lighting_svg}
  </g>
{typo_svg}
  {audio_svg}
</svg>'''

        if progress_cb:
            progress_cb(95, "Finalizing live animated vector scene...")
        ET.fromstring(svg_doc)
        return {
            "svg": svg_doc,
            "style": sk,
            "style_label": pal["label"],
            "aspect_ratio": aspect_ratio,
            "width": w,
            "height": h,
            "blueprint": plan,
            "research_sources": sources,
            "moderation": mod,
        }

    def generate_video_storyboard(
        self,
        prompt: str,
        style_key: str = "realistic_vector",
        aspect_ratio: str = "9:16",
        title_override: str = "",
        subtitle_override: str = "",
        duration: float = 10.0,
        enable_audio_code: bool = True,
        research_web: bool = True,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Reality-Grounded Multi-Beat Video Director:
          Plans 2-4 sequential real-world animation beats grounded in Wikipedia reality context,
          assigning distinct visual references, articulated rig motion, and physical atmosphere per beat.
        """
        mod = check_content_moderation(prompt, context="qwen_svg")
        if not mod["allowed"]:
            raise ValueError(mod["reason"] or "Prompt blocked by moderation policy.")

        dur = max(1.5, min(14400.0, float(duration or 8.0)))
        sk = style_key if style_key in QWEN_SVG_STYLES else "realistic_vector"
        base_plan = self._decompose_visual_plan(prompt, sk)
        p_low = _normalize_query_text(prompt).lower()

        if dur <= 3.8 or not research_web:
            single = self.generate_svg(
                prompt, style_key=sk, aspect_ratio=aspect_ratio,
                title_override=title_override, subtitle_override=subtitle_override,
                duration=dur, enable_audio_code=enable_audio_code, research_web=research_web,
                progress_cb=progress_cb, override_plan=base_plan,
            )
            return {
                "beats": [{"beat_label": base_plan["title"], "duration": dur, "svg": single["svg"], "sources": single["research_sources"], "rig": base_plan["rig"], "physics": base_plan["physics"]}],
                "reality_context": base_plan.get("reality_context") or "",
                "moderation": mod,
            }

        # Reality-aware multi-beat choreography (Cooking causality vs Character action vs Open-world progression)
        beat_specs: List[Dict[str, Any]] = []
        is_cooking = (not base_plan.get("subject_query")) and any(k in p_low for k in _COOKING_WORDS)
        if is_cooking:
            dish = re.sub(r"\b(making|cooking|preparing|baking|recipe)\b", "", base_plan["combined_query"], flags=re.IGNORECASE).strip() or base_plan["combined_query"]
            core_noun = dish.split()[-1] if dish.split() else dish
            prep_q, vessel_q = "Indian spices", "Cooking pot"
            llm = self.llm_director
            if llm and hasattr(llm, "generate_chat") and getattr(llm, "has_llm", False):
                try:
                    raw_c = llm.generate_chat(
                        "Reply ONLY JSON array of 2 short culinary Wikipedia nouns (spice blend/marinade bowl, and cooking pot/pan) for preparing this dish. NEVER output live animal names or tiny grain macros. Example: Pizza -> [\"Pizza sauce\", \"Brick oven\"]. Example: Chicken Biryani -> [\"Garam masala\", \"Cooking pot\"].",
                        f"Dish: {dish}\nContext: {(base_plan.get('reality_context') or '')[:180]}",
                        max_tokens=48,
                    )
                    m_c = re.search(r"\[.*\]", str(raw_c or ""), re.DOTALL)
                    if m_c:
                        arr_c = json.loads(m_c.group(0))
                        if isinstance(arr_c, list) and len(arr_c) >= 2:
                            if str(arr_c[0]).strip() and str(arr_c[0]).strip().lower() != "chicken":
                                prep_q = _normalize_query_text(str(arr_c[0]))[:45]
                            if str(arr_c[1]).strip() and str(arr_c[1]).strip().lower() != "rice":
                                vessel_q = _normalize_query_text(str(arr_c[1]))[:45]
                except Exception:
                    pass
            beat_specs = [
                {"label": f"Step 1 · {prep_q[:20]}", "combined_query": prep_q, "subject_query": "", "prop_query": "", "has_table": False, "physics": "sizzle_sparks", "rig": "stir_simmer"},
                {"label": f"Step 2 · {vessel_q[:20]}", "combined_query": vessel_q, "subject_query": "", "prop_query": "", "has_table": False, "physics": "steam_heat", "rig": "stir_simmer"},
                {"label": f"Step 3 · Hot {dish.title()[:18]}", "combined_query": dish, "subject_query": "", "prop_query": "", "has_table": False, "physics": "steam_heat", "rig": "breath_tilt"},
            ]
        elif base_plan.get("subject_query") and base_plan.get("prop_query"):
            sq, pq = base_plan["subject_query"], base_plan["prop_query"]
            beat_specs = [
                {"label": "Beat 1 · Establish Scene", "combined_query": base_plan["combined_query"], "subject_query": sq, "prop_query": pq, "has_table": base_plan["has_table"], "physics": _infer_physics_kind(prompt, "", "steam_heat"), "rig": "breath_tilt"},
                {"label": "Beat 2 · Active Action", "combined_query": base_plan["combined_query"], "subject_query": sq, "prop_query": pq, "has_table": base_plan["has_table"], "physics": base_plan["physics"], "rig": "lift_bite"},
                {"label": "Beat 3 · Satisfied Finish", "combined_query": base_plan["combined_query"], "subject_query": sq, "prop_query": pq, "has_table": base_plan["has_table"], "physics": "syrup_glaze", "rig": "breath_tilt"},
            ]
        else:
            llm = self.llm_director
            parsed_beats: List[Dict[str, Any]] = []
            has_llm = bool(llm and (llm.ensure_loaded() if hasattr(llm, "ensure_loaded") else getattr(llm, "has_llm", False)))
            if has_llm and hasattr(llm, "generate_chat"):
                try:
                    raw_b = llm.generate_chat(
                        "Break this scene into 3 sequential visual storyboard shots grounded in physical reality. Reply ONLY JSON array of 3 objects with keys label, query, physics (steam_heat|rain_streaks|speed_lines|sizzle_sparks|ambient_glow), rig (breath_tilt|walk_stride|action_lunge|stir_simmer).",
                        f"Prompt: {prompt}\nContext: {(base_plan.get('reality_context') or '')[:220]}",
                        max_tokens=220,
                    )
                    m_arr = re.search(r"\[.*\]", str(raw_b or ""), re.DOTALL)
                    if m_arr:
                        loaded = json.loads(m_arr.group(0))
                        if isinstance(loaded, list):
                            parsed_beats = [b for b in loaded[:3] if isinstance(b, dict) and str(b.get("query") or "").strip()]
                except Exception:
                    parsed_beats = []
            if len(parsed_beats) >= 2:
                for idx, pb in enumerate(parsed_beats[:3]):
                    beat_specs.append({
                        "label": str(pb.get("label") or f"Beat {idx + 1}")[:28],
                        "combined_query": _normalize_query_text(str(pb["query"]))[:70],
                        "subject_query": base_plan.get("subject_query") or "",
                        "prop_query": "",
                        "has_table": base_plan["has_table"],
                        "physics": _infer_physics_kind(prompt, "", str(pb.get("physics") or "")),
                        "rig": str(pb.get("rig") or ("action_lunge" if idx == 1 else "breath_tilt")),
                    })
            else:
                beat_specs = [
                    {"label": "Beat 1 · Establishing", "combined_query": base_plan["combined_query"], "subject_query": base_plan.get("subject_query") or "", "prop_query": "", "has_table": base_plan["has_table"], "physics": base_plan["physics"], "rig": "breath_tilt"},
                    {"label": "Beat 2 · Peak Motion", "combined_query": base_plan["combined_query"], "subject_query": base_plan.get("subject_query") or "", "prop_query": "", "has_table": base_plan["has_table"], "physics": base_plan["physics"], "rig": "action_lunge"},
                ]

        n_beats = len(beat_specs)
        beat_dur = max(1.8, dur / float(n_beats))
        out_beats: List[Dict[str, Any]] = []
        for b_idx, bs in enumerate(beat_specs):
            if progress_cb:
                progress_cb(15 + int((b_idx / max(1, n_beats)) * 32), f"Drawing {bs['label']}...")
            b_plan = dict(base_plan)
            b_plan.update({
                "combined_query": bs["combined_query"],
                "subject_query": bs.get("subject_query", ""),
                "prop_query": bs.get("prop_query", ""),
                "has_table": bs.get("has_table", False),
                "physics": bs.get("physics", base_plan["physics"]),
                "rig": bs.get("rig", base_plan["rig"]),
            })
            gen_b = self.generate_svg(
                prompt, style_key=sk, aspect_ratio=aspect_ratio,
                title_override=title_override, subtitle_override=subtitle_override,
                duration=beat_dur, enable_audio_code=enable_audio_code, research_web=research_web,
                override_plan=b_plan,
            )
            out_beats.append({
                "beat_label": bs["label"],
                "duration": round(beat_dur, 2),
                "svg": gen_b["svg"],
                "sources": gen_b.get("research_sources") or [],
                "rig": b_plan["rig"],
                "physics": b_plan["physics"],
            })
        return {
            "beats": out_beats,
            "reality_context": base_plan.get("reality_context") or "",
            "moderation": mod,
        }


def _svg_html_harness(svg_code: str) -> str:
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  html, body {{ width: 100%; height: 100%; overflow: hidden; background: #050507; display: flex; align-items: center; justify-content: center; }}
  svg {{ width: 100vw; height: 100vh; display: block; }}
</style></head>
<body>{svg_code}
<script>
  window.__seek = function(sec) {{
    try {{
      if (document.getAnimations) {{
        document.getAnimations().forEach(function(a) {{
          try {{ a.pause(); a.currentTime = sec * 1000; }} catch(_) {{}}
        }});
      }}
      var s = document.querySelector('svg');
      if (s && typeof s.setCurrentTime === 'function') s.setCurrentTime(sec);
    }} catch (_) {{}}
  }};
</script></body></html>"""


def _capture_chromium_span_to_mp4(page: Any, out_mp4: str, t_start: float, span_dur: float, cap_fps: int, out_fps: int) -> None:
    n_frames = max(6, int(round(span_dur * cap_fps)))
    cmd = [
        "ffmpeg", "-y",
        "-f", "image2pipe", "-vcodec", "png", "-r", str(cap_fps), "-i", "pipe:0",
        "-f", "lavfi", "-t", f"{span_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-vf", f"fps={out_fps}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", f"{span_dur:.3f}", "-shortest",
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for idx in range(n_frames):
        t_sec = t_start + (idx / max(1, n_frames - 1)) * span_dur
        page.evaluate(f"window.__seek && window.__seek({t_sec:.4f});")
        proc.stdin.write(page.screenshot(type="png"))
    proc.stdin.flush()
    proc.stdin.close()
    proc.stdin = None
    _, stderr = proc.communicate(timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg SVG frame capture error: {stderr.decode('utf-8', errors='ignore')[:260]}")


def _render_beat_motion_mp4(page: Any, svg_code: str, out_mp4: str, target_dur: float, tmp_dir: str, prefix: str, out_fps: int = 24) -> None:
    """
    Captures genuine live pen-drawing + articulated Chromium keyframe animation across the beat:
      - `[0 .. 2.2s]`: live stroke-by-stroke pen sketch & color reveal
      - `[2.2s .. 6.2s]`: full 4.0s continuous articulated character/prop rig + steam/physics cycle (seamless loop for longer beats!)
    """
    dur = max(1.5, min(14400.0, float(target_dur or 3.5)))
    page.set_content(_svg_html_harness(svg_code), wait_until="load")

    draw_span = min(dur, 2.2)
    draw_mp4 = os.path.join(tmp_dir, f"{prefix}_draw.mp4")
    _capture_chromium_span_to_mp4(page, draw_mp4, 0.0, draw_span, cap_fps=10, out_fps=out_fps)

    rem_dur = max(0.0, dur - draw_span)
    if rem_dur < 0.2:
        os.replace(draw_mp4, out_mp4)
        return

    # Capture real 3.6s seamless articulated motion cycle after strokes complete (t=2.2s -> 5.8s)
    cycle_span = min(rem_dur, 3.6)
    cycle_mp4 = os.path.join(tmp_dir, f"{prefix}_cycle.mp4")
    _capture_chromium_span_to_mp4(page, cycle_mp4, 2.2, cycle_span, cap_fps=10, out_fps=out_fps)

    if rem_dur <= cycle_span + 0.15:
        tail_mp4 = cycle_mp4
    else:
        tail_mp4 = os.path.join(tmp_dir, f"{prefix}_tail.mp4")
        subprocess.run(
            [
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", cycle_mp4,
                "-f", "lavfi", "-t", f"{rem_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-t", f"{rem_dur:.3f}", "-shortest", tail_mp4,
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
        )

    list_txt = os.path.join(tmp_dir, f"{prefix}_concat.txt")
    with open(list_txt, "w", encoding="utf-8") as fp:
        fp.write(f"file '{draw_mp4}'\nfile '{tail_mp4}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-c", "copy", out_mp4],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
    )


def render_storyboard_to_mp4(
    beats: List[Dict[str, Any]],
    output_mp4: str,
    fps: int = 24,
    aspect_ratio: str = "9:16",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> str:
    """
    Renders one or more reality-choreographed SVG animation beats into a continuous frame-by-frame MP4
    with seamless Chromium keyframe motion, volumetric lighting, physics particles, and smooth xfade cuts.
    """
    from .title_credits_renderer import _viewport_for_aspect
    from playwright.sync_api import sync_playwright

    if not beats:
        raise ValueError("No storyboard beats provided.")
    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    eff_fps = max(15, min(30, int(fps or 24)))
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)

    with tempfile.TemporaryDirectory() as tmpd:
        beat_mp4s: List[str] = []
        n_b = len(beats)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            for idx, b in enumerate(beats):
                if progress_cb:
                    progress_cb(48 + int((idx / max(1, n_b)) * 42), f"Animating frames for {b.get('beat_label') or f'Beat {idx+1}'}...")
                b_out = os.path.join(tmpd, f"beat_{idx}.mp4")
                _render_beat_motion_mp4(
                    page,
                    str(b.get("svg") or ""),
                    b_out,
                    float(b.get("duration") or 3.5),
                    tmpd,
                    f"b{idx}",
                    out_fps=eff_fps,
                )
                beat_mp4s.append(b_out)
            browser.close()

        if len(beat_mp4s) == 1:
            os.replace(beat_mp4s[0], output_mp4)
        else:
            if progress_cb:
                progress_cb(92, "Joining animated storyboard cuts with crossfade transitions...")
            list_txt = os.path.join(tmpd, "story_concat.txt")
            with open(list_txt, "w", encoding="utf-8") as fp:
                for p_mp4 in beat_mp4s:
                    fp.write(f"file '{p_mp4}'\n")
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-c", "copy", output_mp4],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
            )

    if progress_cb:
        progress_cb(97, "Animated SVG Video ready!")
    return output_mp4


def render_svg_to_mp4(
    svg_code: str,
    output_mp4: str,
    duration: float = 3.2,
    fps: int = 24,
    aspect_ratio: str = "9:16",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> str:
    """Renders a single SVG animation into a continuous motion MP4 (supports arbitrary durations up to hours)."""
    return render_storyboard_to_mp4(
        [{"beat_label": "Scene 1", "duration": max(1.5, float(duration or 3.5)), "svg": svg_code}],
        output_mp4,
        fps=fps,
        aspect_ratio=aspect_ratio,
        progress_cb=progress_cb,
    )


def render_svg_to_png(svg_code: str, output_png: str, aspect_ratio: str = "9:16") -> Optional[str]:
    """Renders completed Retina PNG snapshot of any Qwen-SVG document."""
    from .title_credits_renderer import _viewport_for_aspect

    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    html_wrap = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<style>*{{margin:0;padding:0;}} html,body{{width:100%;height:100%;background:#050507;}} svg{{width:100vw;height:100vh;display:block;}}</style></head>
<body>{svg_code}
<script>
  if (document.getAnimations) {{
    document.getAnimations().forEach(function(a) {{ try {{ a.pause(); a.currentTime = 2600; }} catch(_) {{}} }});
  }}
</script></body></html>"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.set_content(html_wrap, wait_until="load")
            page.wait_for_timeout(80)
            page.screenshot(path=output_png, type="png")
            browser.close()
        return output_png if os.path.isfile(output_png) else None
    except Exception as exc:
        logger.debug("Playwright SVG PNG render fallback: %s", exc)
        return None
