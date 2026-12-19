"""
Background Headless Chromium Cast & Story Research Worker.

Uses installed `playwright` (Chromium headless) behind the scenes to fetch
cast-to-character mappings and plot references from IMDb/Wikipedia when needed,
with safe timeouts and graceful fallback to `video_editor.story_browser`.
All results are tagged `is_external=True` so external metadata assists identity
resolution without ever overriding contradictory movie footage.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


def _fetch_cast_with_playwright(movie_title: str, release_year: str = "", timeout_ms: int = 12000) -> List[Dict[str, str]]:
    """Uses headless Chromium (Playwright) to grab actor -> character pairs from Wikipedia/IMDb."""
    clean_t = re.sub(r"\s+", " ", (movie_title or "").strip())
    if not clean_t:
        return []
    cast_pairs: List[Dict[str, str]] = []
    try:
        from playwright.sync_api import sync_playwright

        query = f"{clean_t} {release_year} cast wikipedia".strip()
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 Chrome/126.0 Safari/537.36")
                page.set_default_timeout(timeout_ms)
                slug = re.sub(r"\s+", "_", f"{clean_t}")
                urls = [
                    f"https://en.wikipedia.org/wiki/{slug}_({release_year}_film)" if release_year else "",
                    f"https://en.wikipedia.org/wiki/{slug}_(film)",
                    f"https://en.wikipedia.org/wiki/{slug}",
                ]
                for u in [x for x in urls if x]:
                    try:
                        resp = page.goto(u, wait_until="domcontentloaded", timeout=timeout_ms)
                        if not resp or resp.status >= 400:
                            continue
                        items = page.evaluate("""() => {
                            const out = [];
                            const heading = Array.from(document.querySelectorAll('h2, h3'))
                                .find(h => /cast/i.test(h.innerText || ''));
                            if (!heading) return out;
                            let el = heading.parentElement ? heading.parentElement.nextElementSibling : heading.nextElementSibling;
                            let steps = 0;
                            while (el && steps < 6) {
                                if (el.tagName === 'H2' || (el.querySelector && el.querySelector('h2'))) break;
                                if (el.tagName === 'UL') {
                                    el.querySelectorAll('li').forEach(li => out.push((li.innerText || '').trim()));
                                    if (out.length >= 3) break;
                                }
                                el = el.nextElementSibling;
                                steps++;
                            }
                            return out.slice(0, 20);
                        }""")
                        for line in (items or []):
                            m = re.match(r"^([A-Za-z.\s']{2,40}?)\s+as\s+([^,;(.\n]{2,50})", line)
                            if m:
                                cast_pairs.append({
                                    "actor": m.group(1).strip(),
                                    "character": m.group(2).strip(),
                                    "source": u,
                                })
                        if cast_pairs:
                            break
                    except Exception:
                        continue
            finally:
                browser.close()
    except Exception as exc:
        logger.debug("Playwright cast browse unavailable (%s); falling back to story_browser.", exc)
    return cast_pairs


def gather_movie_context_online(
    movie_title: str,
    release_year: str = "",
    industry: str = "Tollywood (Telugu)",
    use_headless_browser: bool = True,
) -> Dict[str, Any]:
    """Combines story_browser plot lookup + optional headless Chromium cast-to-character extraction."""
    story_info: Dict[str, Any] = {}
    try:
        from video_editor.story_browser import browse_story_knowledge
        story_info = browse_story_knowledge(movie_title, release_year, industry) or {}
    except Exception:
        story_info = {}

    cast_pairs: List[Dict[str, str]] = []
    if use_headless_browser and movie_title:
        cast_pairs = _fetch_cast_with_playwright(movie_title, release_year)

    if cast_pairs:
        story_info["cast"] = cast_pairs
        existing_chars = list(story_info.get("characters") or [])
        for cp in cast_pairs:
            ch = cp.get("character", "").strip()
            if ch and len(ch) >= 3 and ch not in existing_chars:
                existing_chars.append(ch)
        story_info["characters"] = existing_chars[:20]

    story_info["is_external"] = True
    return story_info
