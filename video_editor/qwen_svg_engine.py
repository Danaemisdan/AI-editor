"""
CineCut Qwen-SVG Open-World Reality Animation Engine (1.5B + Knowledge DB).
Pipeline:
  1. Separate Content Moderation (`video_editor.moderation`).
  2. Prompt Breakdown + Reality Context (`Wikipedia` extract) + Knowledge DB schema lookup
     (`video_editor.svg_knowledge_db`: objects, anatomies, joints, volumetric gradients, physics).
  3. Custom Geometric Stroke Authoring via Qwen2.5-1.5B for novel objects (saved to `data/svg_knowledge.db`).
  4. True Frame-by-Frame Vector Evaluation (`frame_k = f(t_k)`) rendered via a single
     persistent headless Chromium DOM mount -> 24fps H.264 MP4 (arbitrary duration).
"""

from __future__ import annotations

import html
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

from .moderation import check_content_moderation
from .svg_critique import optimize_scene_parameters
from .svg_knowledge_db import (
    get_learned_stroke_fragment,
    learn_custom_stroke_fragment,
    query_knowledge_for_prompt,
    render_character_dining_frame,
    render_culinary_frame,
    render_open_world_action_frame,
)

logger = logging.getLogger("video_editor.qwen_svg")

QWEN_SVG_STYLES: Dict[str, Dict[str, Any]] = {
    "realistic_vector": {
        "label": "Realistic Gradient Vector",
        "bg": ("#0f172a", "#1e293b", "#334155"),
        "accent": ("#f59e0b", "#fbbf24"),
        "highlight": "#fef3c7",
        "stroke": "#0f172a",
        "desc": "Volumetric lighting gradients, specular rims, & grounded studio depth.",
    },
    "cinematic_noir": {
        "label": "Cinematic Noir Spotlight",
        "bg": ("#050507", "#0d0d12", "#18181f"),
        "accent": ("#ef4444", "#fb7185"),
        "highlight": "#fafafa",
        "stroke": "#09090b",
        "desc": "Dramatic overhead spotlight, rain physics, & thriller contrast.",
    },
    "frosted_glass": {
        "label": "21st.dev Frosted Glass",
        "bg": ("#09090b", "#18181b", "#27272a"),
        "accent": ("#e4e4e7", "#ffffff"),
        "highlight": "#ffffff",
        "stroke": "#27272a",
        "desc": "Translucent polycarbonate cards, soft orbs, & hairline borders.",
    },
    "anime_cel": {
        "label": "Anime / Mass Cel-Shaded",
        "bg": ("#1b2342", "#283566", "#3b2d7a"),
        "accent": ("#f97316", "#facc15"),
        "highlight": "#fff7ed",
        "stroke": "#09090b",
        "desc": "Bold ink outlines, cel shadow planes, & expressive cartoon physics.",
    },
    "minimal_swiss": {
        "label": "Minimal Swiss Editorial",
        "bg": ("#0a0a0c", "#121215", "#18181b"),
        "accent": ("#fafafa", "#d4d4d8"),
        "highlight": "#ffffff",
        "stroke": "#18181b",
        "desc": "Precision editorial hairlines & high-contrast typography.",
    },
    "cyber_neon": {
        "label": "Cyber Neon Bloom",
        "bg": ("#050314", "#110a2e", "#1e1248"),
        "accent": ("#06b6d4", "#ec4899"),
        "highlight": "#e0f2fe",
        "stroke": "#050314",
        "desc": "Glowing skyline windows, chromatic neon rim, & wet road reflections.",
    },
}

_CONTEXT_CACHE: Dict[str, str] = {}


def _aspect_viewbox(aspect_ratio: str) -> Tuple[int, int]:
    ar = str(aspect_ratio or "9:16").strip()
    if ar == "1:1":
        return 720, 720
    if ar == "16:9":
        return 1280, 720
    return 720, 1280


def _viewport_for_aspect(aspect_ratio: str) -> Tuple[int, int]:
    from .title_credits_renderer import _viewport_for_aspect as _vp
    return _vp(aspect_ratio)


def _fetch_reality_context(prompt: str) -> str:
    """Retrieves real-world Wikipedia factual summary to inform object characterization & actions."""
    toks = [w for w in re.findall(r"[a-zA-Z0-9]{3,}", str(prompt or "").lower())
            if w not in {"make", "making", "create", "draw", "eating", "cooking", "with", "some", "cartoon", "video", "from"}]
    key = " ".join(toks[:3])
    if not key:
        return ""
    if key in _CONTEXT_CACHE:
        return _CONTEXT_CACHE[key]
    out = ""
    try:
        api = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(key) + "&srlimit=2&format=json"
        req = urllib.request.Request(api, headers={"User-Agent": "CineCutStudio/1.0 (https://github.com/Danaemisdan/AI-editor)"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            hits = (json.loads(resp.read().decode("utf-8", errors="ignore")).get("query") or {}).get("search") or []
        if hits:
            title = str(hits[0].get("title") or "").strip()
            s_url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"))
            s_req = urllib.request.Request(s_url, headers={"User-Agent": "CineCutStudio/1.0 (https://github.com/Danaemisdan/AI-editor)"})
            with urllib.request.urlopen(s_req, timeout=4) as s_resp:
                sj = json.loads(s_resp.read().decode("utf-8", errors="ignore"))
                ext = str(sj.get("extract") or "").strip()
                if ext:
                    out = f"{title}: {ext[:280]}"
    except Exception:
        pass
    _CONTEXT_CACHE[key] = out
    return out


def _synthesize_custom_object_if_needed(llm: Any, prompt: str, info: Dict[str, Any], w: int, h: int) -> None:
    """When an open-world noun isn't covered by core presets, ask Qwen2.5-1.5B to author clean vector `<g>` and cache in DB."""
    if info["schema_key"] != "hero_action":
        return
    if any(k in prompt.lower() for k in ("spiderman", "spider-man", "batman", "superman", "hero", "ninja", "run", "running", "walk", "city")):
        return
    toks = [w_tok for w_tok in re.findall(r"[a-zA-Z]{4,}", prompt.lower()) if w_tok not in {"make", "making", "draw", "create", "video", "realistic", "cartoon", "with"}]
    if not toks:
        return
    noun = toks[0]
    if get_learned_stroke_fragment(noun):
        return
    if not (llm and hasattr(llm, "generate_chat") and getattr(llm, "has_llm", False)):
        return
    try:
        sys_msg = (
            f"Write clean SVG shapes inside ONE <g>...</g> representing '{noun}' centered around x={w/2:.0f}, y={h*0.48:.0f} "
            f"(fit within ~260px box inside viewBox 0 0 {w} {h}). "
            "Use ONLY <circle>, <ellipse>, <rect>, <polygon>, <path> with vivid fill colors and stroke='#09090b' stroke-width='2'. No <svg> wrapper."
        )
        raw = llm.generate_chat(sys_msg, f"Object: {prompt}", max_tokens=260)
        m = re.search(r"<g\b[^>]*>.*?</g>", str(raw or ""), re.DOTALL | re.IGNORECASE)
        if m:
            frag = m.group(0)
            ET.fromstring(f"<svg xmlns='http://www.w3.org/2000/svg'>{frag}</svg>")
            learn_custom_stroke_fragment(noun, frag, source="qwen_1.5b")
    except Exception:
        pass


class QwenSVGHarness:
    """
    Knowledge-DB + Physics-Driven Frame-by-Frame SVG Video Director.
    """

    def __init__(self, llm_director: Any = None) -> None:
        self.llm_director = llm_director

    def _should_show_card(self, prompt: str, title_override: str, subtitle_override: str) -> bool:
        if (title_override or "").strip() or (subtitle_override or "").strip():
            return True
        p_low = str(prompt or "").lower()
        return any(k in p_low for k in ("title card", "poster", "chapter", "bumper", "end card", "thumbnail"))

    def _analyze_prompt(self, prompt: str, style_key: str) -> Dict[str, Any]:
        mod = check_content_moderation(prompt, context="qwen_svg")
        if not mod["allowed"]:
            raise ValueError(mod["reason"] or "Prompt blocked by moderation policy.")
        sk = style_key if style_key in QWEN_SVG_STYLES else "realistic_vector"
        pal = QWEN_SVG_STYLES[sk]
        info = query_knowledge_for_prompt(prompt)
        ctx = _fetch_reality_context(prompt)

        llm = self.llm_director
        has_llm = bool(llm and (llm.ensure_loaded() if hasattr(llm, "ensure_loaded") else getattr(llm, "has_llm", False)))
        if has_llm and hasattr(llm, "generate_chat"):
            _synthesize_custom_object_if_needed(llm, prompt, info, 720, 1280)

        analysis: Dict[str, Any] = {
            "style_key": sk,
            "palette": pal,
            "knowledge": info,
            "reality_context": ctx,
            "moderation": mod,
            "tune_params": {"scale": 1.0, "y_offset": 0.0, "rim_light": 0.45},
            "critique_report": {},
        }
        return analysis

    def _run_critique_refinement(self, analysis: Dict[str, Any], prompt: str, aspect_ratio: str, total_dur: float) -> None:
        """Runs multi-pass visual self-critique & reference comparison, tuning scene parameters before render."""
        tuned, report = optimize_scene_parameters(
            prompt,
            render_fn=lambda tp: self.render_frame_at_time(
                {**analysis, "tune_params": tp}, prompt, aspect_ratio, min(total_dur * 0.42, 3.2), total_dur
            ),
            render_png_fn=lambda svg_c, png_p: render_svg_to_png(svg_c, png_p, aspect_ratio=aspect_ratio),
            base_params=analysis.get("tune_params"),
            max_passes=3,
        )
        analysis["tune_params"] = tuned
        analysis["critique_report"] = report

    def render_frame_at_time(
        self,
        analysis: Dict[str, Any],
        prompt: str,
        aspect_ratio: str,
        t_sec: float,
        total_dur: float,
        title_override: str = "",
        subtitle_override: str = "",
    ) -> str:
        w, h = _aspect_viewbox(aspect_ratio)
        pal = analysis["palette"]
        info = analysis["knowledge"]
        tp = analysis.get("tune_params")
        show_card = self._should_show_card(prompt, title_override, subtitle_override)
        title_str = (title_override or "").strip() or prompt[:34]

        sk = info["schema_key"]
        if sk in ("biryani_cooking", "generic_cooking"):
            svg_doc = render_culinary_frame(
                w, h, pal, t_sec, total_dur, food_type=info["food_type"], show_card=show_card, title=title_str, tune_params=tp
            )
        elif sk == "character_eating":
            svg_doc = render_character_dining_frame(
                w, h, pal, t_sec, total_dur, archetype=info["archetype"], food_type=info["food_type"], show_card=show_card, title=title_str, tune_params=tp
            )
        else:
            svg_doc = render_open_world_action_frame(
                w, h, pal, t_sec, total_dur, info=info, prompt=prompt, show_card=show_card, title=title_str, tune_params=tp
            )
        return svg_doc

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
        """Generates a real-time multi-frame SVG preview sequence (`frames_svg`) + representative SVG for the live stage."""
        if progress_cb:
            progress_cb(15, "Querying Knowledge DB, object anatomy & physics laws...")
        analysis = self._analyze_prompt(prompt, style_key)
        w, h = _aspect_viewbox(aspect_ratio)
        eff_dur = max(4.0, min(30.0, float(duration or 8.0)))
        if progress_cb:
            progress_cb(35, "Checking parameters against original reference image (multi-pass)...")
        self._run_critique_refinement(analysis, prompt, aspect_ratio, eff_dur)

        # Generate 18 real evenly-spaced keyframe SVGs so UI Live Vector Stage plays genuine smooth motion!
        if progress_cb:
            progress_cb(60, "Solving 2-bone IK & physical particle trajectories...")
        preview_frames: List[str] = []
        n_preview = 18
        for idx in range(n_preview):
            t_k = (idx / float(n_preview)) * eff_dur
            preview_frames.append(
                self.render_frame_at_time(analysis, prompt, aspect_ratio, t_k, eff_dur, title_override, subtitle_override)
            )

        info = analysis["knowledge"]
        cr = analysis.get("critique_report") or {}
        sources = [
            f"KnowledgeDB: {info['schema_key']}",
            f"Audit: {cr.get('passes_run', 1)} passes • Fidelity {cr.get('fidelity_score', 0)}/100 ({cr.get('reference_source', 'Baseline')})",
        ]
        if analysis["reality_context"]:
            sources.append(f"Wikipedia: {analysis['reality_context'].split(':', 1)[0]}")

        if progress_cb:
            progress_cb(95, "Live frame-by-frame sequence ready!")

        rep_svg = preview_frames[min(len(preview_frames) - 1, 6)]
        ET.fromstring(rep_svg)
        return {
            "svg": rep_svg,
            "frames_svg": preview_frames,
            "style": analysis["style_key"],
            "style_label": analysis["palette"]["label"],
            "aspect_ratio": aspect_ratio,
            "width": w,
            "height": h,
            "blueprint": {
                "title": (title_override or prompt[:34]).upper(),
                "schema_key": info["schema_key"],
                "archetype": info["archetype"]["label"],
                "physics_laws": info["physics_laws"],
                "rig": info["schema_key"],
                "physics": ", ".join(info["physics_laws"][:2]),
                "reality_context": analysis["reality_context"],
                "critique_report": cr,
            },
            "critique_report": cr,
            "research_sources": sources,
            "moderation": analysis["moderation"],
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
        """Generates a continuous Frame-by-Frame SVG Animation Blueprint verified against original reference pictures."""
        if progress_cb:
            progress_cb(12, "Decomposing prompt -> Objects, Joints & Physics Laws...")
        analysis = self._analyze_prompt(prompt, style_key)
        dur = max(1.5, min(14400.0, float(duration or 10.0)))
        info = analysis["knowledge"]
        if progress_cb:
            progress_cb(20, "Running multi-pass reference visual critique & parameter auto-tuning...")
        self._run_critique_refinement(analysis, prompt, aspect_ratio, min(dur, 12.0))

        # Cycle duration for long multi-minute renders while preserving full multi-beat story inside <= 16s unique capture
        cycle_dur = min(dur, 12.0)
        cap_fps = 12
        n_frames = max(18, int(round(cycle_dur * cap_fps)))
        if progress_cb:
            progress_cb(28, f"Computing {n_frames} frame-by-frame vector kinematics frames...")

        frames_svg: List[str] = []
        for idx in range(n_frames):
            t_k = (idx / max(1, n_frames - 1)) * cycle_dur
            frames_svg.append(
                self.render_frame_at_time(analysis, prompt, aspect_ratio, t_k, cycle_dur, title_override, subtitle_override)
            )

        return {
            "beats": [
                {
                    "beat_label": f"{info['schema_key']} ({len(frames_svg)} vector frames)",
                    "duration": dur,
                    "cycle_duration": cycle_dur,
                    "cap_fps": cap_fps,
                    "frames_svg": frames_svg,
                    "svg": frames_svg[0],
                    "sources": [f"KnowledgeDB: {info['schema_key']}"],
                    "rig": info["schema_key"],
                    "physics": ", ".join(info["physics_laws"][:3]),
                }
            ],
            "reality_context": analysis["reality_context"],
            "moderation": analysis["moderation"],
        }


def render_storyboard_to_mp4(
    beats: List[Dict[str, Any]],
    output_mp4: str,
    fps: int = 24,
    aspect_ratio: str = "9:16",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> str:
    """
    Renders true frame-by-frame `frames_svg` sequences through ONE persistent Chromium DOM mount,
    piped straight to FFmpeg H.264 MP4 cleanly (looping seamlessly for multi-minute/hour videos).
    """
    from playwright.sync_api import sync_playwright

    if not beats:
        raise ValueError("No animation frames provided.")
    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    eff_fps = max(15, min(30, int(fps or 24)))
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)

    b0 = beats[0]
    frames_svg = b0.get("frames_svg") or [str(b0.get("svg") or "")]
    target_dur = max(1.5, min(14400.0, sum(float(b.get("duration") or 3.5) for b in beats)))
    cap_fps = int(b0.get("cap_fps") or 12)
    cycle_dur = float(b0.get("cycle_duration") or (len(frames_svg) / float(max(1, cap_fps))))

    shell_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        "<style>*{margin:0;padding:0;}html,body{width:100%;height:100%;overflow:hidden;background:#050507;}"
        "#mount{width:100vw;height:100vh;display:flex;align-items:center;justify-content:center;}"
        "svg{width:100vw;height:100vh;display:block;}</style></head>"
        "<body><div id='mount'></div></body></html>"
    )

    with tempfile.TemporaryDirectory() as tmpd:
        cycle_mp4 = os.path.join(tmpd, "cycle.mp4")
        cmd = [
            "ffmpeg", "-y",
            "-f", "image2pipe", "-vcodec", "png", "-r", str(cap_fps), "-i", "pipe:0",
            "-f", "lavfi", "-t", f"{cycle_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-vf", f"fps={eff_fps}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-t", f"{cycle_dur:.3f}", "-shortest",
            cycle_mp4,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        total_f = len(frames_svg)
        from .browser_render_helper import launch_headless_browser
        with sync_playwright() as p:
            browser = launch_headless_browser(p)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.set_content(shell_html, wait_until="load")
            for idx, svg_code in enumerate(frames_svg):
                if progress_cb and idx % 10 == 0:
                    pct = 45 + int((idx / max(1, total_f)) * 45)
                    progress_cb(pct, f"Rendering SVG frame {idx + 1}/{total_f}...")
                page.evaluate("([s]) => { document.getElementById('mount').innerHTML = s; }", [svg_code])
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()
        proc.stdin.flush()
        proc.stdin.close()
        proc.stdin = None
        _, stderr = proc.communicate(timeout=90)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg SVG frame render error: {stderr.decode('utf-8', errors='ignore')[:260]}")

        if target_dur <= cycle_dur + 0.25:
            os.replace(cycle_mp4, output_mp4)
        else:
            if progress_cb:
                progress_cb(92, f"Extending seamless animated loop to {target_dur:.1f}s...")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", cycle_mp4,
                    "-f", "lavfi", "-t", f"{target_dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-t", f"{target_dur:.3f}", "-shortest",
                    output_mp4,
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
            )

    if progress_cb:
        progress_cb(98, "Frame-by-frame SVG Video ready!")
    return output_mp4


def render_svg_to_mp4(
    svg_code: str,
    output_mp4: str,
    duration: float = 3.2,
    fps: int = 24,
    aspect_ratio: str = "9:16",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> str:
    return render_storyboard_to_mp4(
        [{"duration": max(1.5, float(duration or 3.5)), "frames_svg": [svg_code], "cap_fps": 1, "cycle_duration": min(4.0, float(duration or 3.5))}],
        output_mp4,
        fps=fps,
        aspect_ratio=aspect_ratio,
        progress_cb=progress_cb,
    )


def render_svg_to_png(svg_code: str, output_png: str, aspect_ratio: str = "9:16") -> Optional[str]:
    from playwright.sync_api import sync_playwright

    os.makedirs(os.path.dirname(os.path.abspath(output_png)), exist_ok=True)
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    html_wrap = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>*{{margin:0;padding:0;}}html,body{{width:100%;height:100%;background:#050507;}}"
        f"svg{{width:100vw;height:100vh;display:block;}}</style></head><body>{svg_code}</body></html>"
    )
    try:
        from .browser_render_helper import launch_headless_browser
        with sync_playwright() as p:
            browser = launch_headless_browser(p)
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.set_content(html_wrap, wait_until="load")
            page.screenshot(path=output_png, type="png")
            browser.close()
        return output_png if os.path.isfile(output_png) else None
    except Exception as exc:
        logger.debug("Playwright SVG PNG render fallback: %s", exc)
        return None
