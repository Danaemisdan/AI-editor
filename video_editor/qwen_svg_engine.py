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


def _wiki_image_lookup(query: str) -> Optional[Tuple[Image.Image, str]]:
    """Queries Wikipedia REST summary to retrieve high-res canonical character/object artwork."""
    try:
        api = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(query) + "&srlimit=4&format=json"
        raw = _fetch_bytes(api, timeout=5)
        if not raw:
            return None
        hits = (json.loads(raw.decode("utf-8", errors="ignore")).get("query") or {}).get("search") or []
        q_tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", query)}
        for h in hits[:4]:
            title = str(h.get("title") or "").strip()
            if not title:
                continue
            s_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"))
            s_raw = _fetch_bytes(s_url, timeout=5)
            if not s_raw:
                continue
            s_json = json.loads(s_raw.decode("utf-8", errors="ignore"))
            # Verify article relevance & skip algorithm/diagram articles unless asked
            summary_txt = f"{title} {s_json.get('extract', '')}".lower()
            if q_tokens and not any(tok in summary_txt for tok in q_tokens):
                continue
            if ("sorting" in title.lower() or "algorithm" in summary_txt) and "algorithm" not in query.lower():
                continue
            img_u = ((s_json.get("originalimage") or {}).get("source") or (s_json.get("thumbnail") or {}).get("source") or "")
            if not img_u or img_u.lower().endswith(".svg"):
                continue
            img_bytes = _fetch_bytes(img_u, timeout=6)
            if img_bytes:
                im = Image.open(io.BytesIO(img_bytes))
                return im, f"Wikipedia: {title}"
    except Exception as exc:
        logger.debug("Wikipedia image lookup skipped for %r: %s", query, exc)
    return None


def _commons_image_lookup(query: str) -> Optional[Tuple[Image.Image, str]]:
    """Searches Wikimedia Commons File: namespace with filename relevance verification."""
    try:
        api = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            "&gsrnamespace=6&gsrsearch=" + urllib.parse.quote(query) +
            "&gsrlimit=6&prop=imageinfo&iiprop=url|mime|dimensions&format=json"
        )
        raw = _fetch_bytes(api, timeout=5)
        if not raw:
            return None
        pages = (json.loads(raw.decode("utf-8", errors="ignore")).get("query") or {}).get("pages") or {}
        q_tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", query)}
        cands = []
        for p in pages.values():
            title = str(p.get("title") or "")
            ii = (p.get("imageinfo") or [{}])[0]
            mime = str(ii.get("mime") or "")
            url = str(ii.get("url") or "")
            if not url or not mime.startswith("image/") or mime == "image/svg+xml":
                continue
            tl = title.lower()
            score = sum(1 for tok in q_tokens if tok in tl)
            if mime == "image/png":
                score += 2
            cands.append((score, title, url))
        cands.sort(key=lambda x: x[0], reverse=True)
        for score, title, url in cands[:3]:
            if q_tokens and score == 0:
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
    work_max = 300
    wk_s = min(1.0, work_max / float(max(rw, rh)))
    wk_w, wk_h = max(48, int(round(rw * wk_s))), max(48, int(round(rh * wk_s)))
    small = rgba.resize((wk_w, wk_h), Image.Resampling.LANCZOS)

    arr = np.array(small)
    alpha_mask = (arr[:, :, 3] > 90).astype(np.uint8) * 255
    rgb = arr[:, :, :3]
    # Gentle bilateral smoothing preserves crisp cartoon borders & skin edges cleanly
    smooth_bgr = cv2.bilateralFilter(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), d=7, sigmaColor=55, sigmaSpace=55)
    smooth_rgb = cv2.cvtColor(smooth_bgr, cv2.COLOR_BGR2RGB)

    # Smoothly quantize and preserve crisp small bright features (eyes/buttons)
    fg_pixels = smooth_rgb[alpha_mask > 0]
    if len(fg_pixels) < 50:
        return [], []

    k = min(n_colors, max(4, len(fg_pixels) // 40))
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

    region_candidates: List[Tuple[float, str, np.ndarray]] = []
    min_area = (wk_w * wk_h) * 0.0009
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
                fill_paths.append(f'<path class="qsvg-fill" d="{sd}" fill="#f8fafc" style="animation-delay:{draw_delay_offset + 0.52:.2f}s"/>')

    region_candidates.sort(key=lambda x: x[0], reverse=True)
    for r_idx, (_, hex_col, approx) in enumerate(region_candidates[:max_fill_paths]):
        d = _contour_to_smooth_svg_d(approx, off_x, off_y, scale)
        if d:
            dly = draw_delay_offset + 0.60 + (r_idx / max(1, max_fill_paths)) * 0.90
            fill_paths.append(f'<path class="qsvg-fill" d="{d}" fill="{hex_col}" style="animation-delay:{dly:.2f}s"/>')

    # Clean fine ink lines (high threshold prevents muddy black blobs inside eyes/glasses)
    gray_s = cv2.cvtColor(smooth_rgb, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray_s, 95, 210)
    sil_border = cv2.morphologyEx(alpha_mask, cv2.MORPH_GRADIENT, np.ones((2, 2), np.uint8))
    combined_ink = cv2.bitwise_or(cv2.bitwise_and(edges, alpha_mask), sil_border)
    ink_contours, _ = cv2.findContours(combined_ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    ink_contours = sorted(ink_contours, key=lambda c: cv2.arcLength(c, False), reverse=True)

    pal_ink = QWEN_SVG_STYLES.get(style_key, QWEN_SVG_STYLES["realistic_vector"])["stroke"]
    if style_key == "cyber_neon":
        pal_ink = "#38bdf8"
    elif style_key == "cinematic_noir":
        pal_ink = "#e4e4e7"

    ink_paths: List[str] = []
    for i_idx, cnt in enumerate(ink_contours[:max_ink_paths]):
        arc = cv2.arcLength(cnt, False)
        if arc < 16:
            continue
        approx = cv2.approxPolyDP(cnt, 1.35, False)
        if len(approx) < 2:
            continue
        pts = [(off_x + float(p[0][0]) * scale, off_y + float(p[0][1]) * scale) for p in approx]
        d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {px:.1f} {py:.1f}" for px, py in pts[1:])
        dly = draw_delay_offset + (i_idx / max(1, min(len(ink_contours), max_ink_paths))) * 1.15
        ink_paths.append(
            f'<path class="qsvg-ink" pathLength="1000" d="{d}" fill="none" stroke="{pal_ink}" '
            f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" style="animation-delay:{dly:.2f}s"/>'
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
        clean_p = re.sub(r"\s+", " ", str(prompt or "")).strip()
        p_low = clean_p.lower()
        palette = QWEN_SVG_STYLES.get(style_key, QWEN_SVG_STYLES["realistic_vector"])

        # Sensible heuristic extraction prior to 1.5B refinement
        stripped = re.sub(r"\b(i\s+want\s+to|i\s+wanna|want\s+to|make|create|draw|generate|svg|cartoon|of|him|her|it|some|the|a|an|from|with|on)\b", " ", p_low)
        stripped = re.sub(r"\s+", " ", stripped).strip()

        plan: Dict[str, Any] = {
            "eyebrow": f"QWEN-SVG // {palette['label'].upper()}",
            "title": (stripped[:32] or "CINECUT VISUAL").upper(),
            "subtitle": clean_p[:80],
            "combined_query": f"{stripped} cartoon illustration" if stripped else clean_p,
            "subject_query": "",
            "prop_query": "",
            "has_table": any(k in p_low for k in ("eating", "eat", "pancake", "plate", "dinner", "lunch", "breakfast", "table", "food", "cup", "coffee")),
            "motion": "float_zoom",
        }

        # Split "<subject> eating/holding <prop>" cleanly so both character and prop can be researched if needed
        m_act = re.search(r"(.+?)\b(?:eating|holding|drinking|riding|fighting|next\s+to|with)\b(.+)", stripped)
        if m_act:
            s_q = m_act.group(1).strip()
            p_q = m_act.group(2).strip()
            if s_q:
                plan["subject_query"] = s_q
            if p_q:
                plan["prop_query"] = p_q

        llm = self.llm_director
        has_llm = bool(llm and (llm.ensure_loaded() if hasattr(llm, "ensure_loaded") else getattr(llm, "has_llm", False)))
        if has_llm and hasattr(llm, "generate_chat"):
            try:
                sys_msg = (
                    "Break this visual prompt into JSON search queries for an open-world SVG illustrator.\n"
                    "Important: if a TV show/movie/anime is named (like 'Family Guy'), resolve `subject_query` to the iconic main character's full proper name (like 'Peter Griffin').\n"
                    "Return ONLY valid JSON with keys:\n"
                    '  "title": 2-4 words,\n'
                    '  "combined_query": "best image query for complete scene",\n'
                    '  "subject_query": "specific proper character/subject name (e.g. Peter Griffin)",\n'
                    '  "prop_query": "concise foreground object/food noun phrase (e.g. stack of pancakes)",\n'
                    '  "has_table": true or false,\n'
                    '  "motion": "float_zoom"|"pulse_glow"|"drift_parallax".'
                )
                raw = llm.generate_chat(sys_msg, f"Prompt: {clean_p}", max_tokens=200)
                parsed = _extract_json_block(raw)
                if parsed.get("title"):
                    plan["title"] = str(parsed["title"]).strip()[:40]
                if parsed.get("combined_query"):
                    plan["combined_query"] = str(parsed["combined_query"]).strip()[:90]
                if parsed.get("subject_query"):
                    plan["subject_query"] = str(parsed["subject_query"]).strip()[:70]
                if parsed.get("prop_query"):
                    plan["prop_query"] = str(parsed["prop_query"]).strip()[:70]
                if isinstance(parsed.get("has_table"), bool):
                    plan["has_table"] = parsed["has_table"]
                if parsed.get("motion") in ("float_zoom", "pulse_glow", "drift_parallax"):
                    plan["motion"] = parsed["motion"]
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
        fill_all: List[str] = []
        ink_all: List[str] = []

        if progress_cb:
            progress_cb(25, f"Researching visuals: {plan['combined_query'][:42]}...")

        subj_res: Optional[Tuple[Image.Image, str]] = None
        prop_res: Optional[Tuple[Image.Image, str]] = None

        sq = (plan.get("subject_query") or "").strip()
        pq = (plan.get("prop_query") or "").strip()
        if sq and pq:
            subj_res = _wiki_image_lookup(sq) or _commons_image_lookup(sq) or _ddg_image_lookup(sq, allow_nsfw=allow_nsfw)
            pq_core = re.sub(r"\b(stack|some|plate|of|fresh)\b", " ", pq.lower()).strip() or pq
            prop_res = _commons_image_lookup(pq) or _commons_image_lookup(pq_core) or _wiki_image_lookup(pq_core) or _ddg_image_lookup(pq, allow_nsfw=allow_nsfw)

        if subj_res is None:
            comb = plan.get("combined_query") or plan.get("subtitle") or ""
            subj_res = _wiki_image_lookup(comb) or _commons_image_lookup(comb) or _ddg_image_lookup(comb, allow_nsfw=allow_nsfw)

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
            s_img, s_src = subj_res
            sources.append(s_src)
            if has_table and prop_res is not None:
                s_box = (w * 0.14, h * 0.13, w * 0.72, h * 0.62)
            else:
                s_box = (w * 0.08, h * 0.12, w * 0.84, h * 0.74)
            subj_fill, subj_ink = _vectorize_image_to_svg_paths(s_img, s_box, style_key, n_colors=14, max_fill_paths=105, max_ink_paths=55, draw_delay_offset=0.0)

        table_layer = ""
        if has_table:
            table_layer = (
                f'<g id="scene-table">\n'
                f'      <path d="M 0 {table_y:.1f} L {w} {table_y:.1f} L {w} {h} L 0 {h} Z" fill="url(#woodTable)" stroke="rgba(255,255,255,0.16)" stroke-width="1.5"/>\n'
                f'      <ellipse cx="{w/2:.1f}" cy="{table_y + 22:.1f}" rx="{w*0.36:.1f}" ry="16" fill="#09090b" opacity="0.28"/>\n'
                f'    </g>\n    '
            )

        if prop_res is not None:
            p_img, p_src = prop_res
            sources.append(p_src)
            p_rgba = _soft_foreground_oval_if_opaque(_matte_background(p_img))
            p_box = (w * 0.25, h * 0.56, w * 0.50, h * 0.24)
            prop_fill, prop_ink = _vectorize_image_to_svg_paths(p_rgba, p_box, style_key, n_colors=12, max_fill_paths=60, max_ink_paths=30, draw_delay_offset=0.55)

        focal_svg = (
            f'<g id="subject-behind-table">\n      ' + "\n      ".join(subj_fill + subj_ink) + '\n    </g>\n    '
            + table_layer
            + f'<g id="prop-on-table">\n      ' + "\n      ".join(prop_fill + prop_ink) + '\n    </g>'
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
    ) -> Dict[str, Any]:
        """Generates a complete open-world researched + live-drawing animated Qwen-SVG document."""
        mod = check_content_moderation(prompt, context="qwen_svg")
        if not mod["allowed"]:
            raise ValueError(mod["reason"] or "Prompt blocked by moderation policy.")

        sk = style_key if style_key in QWEN_SVG_STYLES else "realistic_vector"
        pal = QWEN_SVG_STYLES[sk]
        w, h = _aspect_viewbox(aspect_ratio)
        if progress_cb:
            progress_cb(10, "Planning visual queries via Qwen2.5-1.5B...")

        plan = self._decompose_visual_plan(prompt, sk)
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

        motion = plan["motion"]
        loop_dur = max(3.0, min(8.0, float(duration or 3.5)))
        if motion == "pulse_glow":
            anim_tag = f'<animateTransform attributeName="transform" type="scale" additive="sum" values="1 1; 1.015 1.015; 1 1" keyTimes="0;0.5;1" dur="{loop_dur:.1f}s" repeatCount="indefinite"/>'
        elif motion == "drift_parallax":
            anim_tag = f'<animateTransform attributeName="transform" type="translate" values="-4 0; 4 0; -4 0" keyTimes="0;0.5;1" dur="{loop_dur + 1.0:.1f}s" repeatCount="indefinite"/>'
        else:
            anim_tag = f'<animateTransform attributeName="transform" type="translate" values="0 3; 0 -4; 0 3" keyTimes="0;0.5;1" dur="{loop_dur:.1f}s" repeatCount="indefinite"/>'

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

        # CSS keyframes make every SVG draw itself live stroke-by-stroke then fade in cel colors!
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
    </style>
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


def _render_single_svg_intro_and_still(
    svg_code: str,
    intro_mp4: str,
    still_png: str,
    intro_dur: float,
    aspect_ratio: str,
    fps: int = 24,
) -> None:
    """
    Captures live CSS stroke-by-stroke draw-in sequence (`intro_dur`, ~2.4s) via real
    Chromium wall-clock ticks, plus saves high-DPI completed final frame `still_png`
    for smooth zero-wait extension up to any target video length.
    """
    from .title_credits_renderer import _viewport_for_aspect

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

    cap_fps = 10
    cap_frames = max(8, int(round(intro_dur * cap_fps)))
    cmd = [
        "ffmpeg", "-y",
        "-f", "image2pipe", "-vcodec", "png", "-r", str(cap_fps), "-i", "pipe:0",
        "-f", "lavfi", "-t", f"{intro_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-vf", f"fps={fps}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", f"{intro_dur:.3f}", "-shortest",
        intro_mp4,
    ]
    from playwright.sync_api import sync_playwright

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
        page.set_content(html_wrap, wait_until="load")
        for idx in range(cap_frames):
            t_sec = (idx / max(1, cap_frames - 1)) * intro_dur
            page.evaluate(f"window.__seek && window.__seek({t_sec:.4f});")
            png_b = page.screenshot(type="png")
            proc.stdin.write(png_b)
        # Final completed frame after all strokes & fills finish (t = 2.6s)
        page.evaluate("window.__seek && window.__seek(2.6);")
        page.screenshot(path=still_png, type="png")
        browser.close()
    proc.stdin.flush()
    proc.stdin.close()
    proc.stdin = None
    _, stderr = proc.communicate(timeout=45)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg SVG draw capture error: {stderr.decode('utf-8', errors='ignore')[:260]}")


def render_svg_to_mp4(
    svg_code: str,
    output_mp4: str,
    duration: float = 3.2,
    fps: int = 24,
    aspect_ratio: str = "9:16",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> str:
    """
    Renders live pen-drawn SVG animation into an MP4 of ANY timestamp duration (from 1.5s to hours!):
      - First 2.2s (or full clip if <=3.5s): live stroke-by-stroke pen-sketch & color reveal.
      - Remaining duration up to target timestamp: silky Ken Burns cinema drift across the crisp Retina canvas!
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    dur = max(1.5, min(14400.0, float(duration or 3.5)))
    eff_fps = max(15, min(30, int(fps or 24)))
    intro_dur = min(dur, 2.4)
    tail_dur = max(0.0, dur - intro_dur)

    with tempfile.TemporaryDirectory() as tmpd:
        intro_mp4 = os.path.join(tmpd, "draw_intro.mp4")
        still_png = os.path.join(tmpd, "final_still.png")
        if progress_cb:
            progress_cb(45, "Capturing live stroke-by-stroke SVG drawing...")
        _render_single_svg_intro_and_still(svg_code, intro_mp4, still_png, intro_dur, aspect_ratio, fps=eff_fps)

        if tail_dur < 0.25:
            os.replace(intro_mp4, output_mp4)
            return output_mp4

        # Smooth camera push-in / drift on completed artwork to fill exact arbitrary target duration
        if progress_cb:
            progress_cb(75, f"Extending kinetic camera motion to {dur:.1f}s...")
        tail_mp4 = os.path.join(tmpd, "motion_tail.mp4")
        w, h = _aspect_viewbox(aspect_ratio)
        # Render at 1080 scale cleanly matching intro dimensions
        from .title_credits_renderer import _viewport_for_aspect
        vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
        out_w, out_h = vp_w * 2, vp_h * 2
        tail_frames = max(2, int(round(tail_dur * eff_fps)))
        # Gentle 1.0 -> 1.06 subtle breathing zoom across remaining duration
        tail_cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", still_png,
            "-f", "lavfi", "-t", f"{tail_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-vf", (
                f"scale={out_w}:{out_h},"
                f"zoompan=z='1.0+0.05*sin(in/{max(20, tail_frames)}*3.14159)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={tail_frames}:s={out_w}x{out_h}:fps={eff_fps}"
            ),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-t", f"{tail_dur:.3f}", "-shortest",
            tail_mp4,
        ]
        subprocess.run(tail_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)

        list_txt = os.path.join(tmpd, "concat.txt")
        with open(list_txt, "w", encoding="utf-8") as fp:
            fp.write(f"file '{intro_mp4}'\nfile '{tail_mp4}'\n")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-c", "copy", output_mp4],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
        )
    if progress_cb:
        progress_cb(96, "SVG Video ready!")
    return output_mp4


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
