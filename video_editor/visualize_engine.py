"""
CineCut Visualize 3D & Educational Studio Engine (inspired by Aaryan1524/Visualize).
Combines:
  1. Bundled 3D Physical CAD Interactive Lessons (Three.js cutaway engines, optics, aerospace)
     from `assets/visualize_lessons/` with `Dim & Illuminate` camera sweeps + Light/Dark modes.
  2. Dynamic Conceptual & Quantitative Lesson Generator (Qwen2.5-1.5B + Wikipedia Context)
     emitting self-contained Braun/Rams interactive HTML visualizations with `window.__studio`.
  3. Headless Chromium WebGL Video Exporter -> smooth 24fps H.264 MP4 across all guided steps.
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
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("video_editor.visualize")

LESSONS_DIR = os.path.join("assets", "visualize_lessons")

VISUALIZE_PRESETS: List[Dict[str, str]] = [
    {
        "slug": "turbofan-studio",
        "title": "High-Bypass Turbofan Jet Engine",
        "engine": "3D Physical CAD (Engine A)",
        "category": "Aerospace",
        "desc": "Spinning fan blades, 30x core compressor, annular combustor flames, Airliner 8:1 <-> Fighter 1:1 morph.",
    },
    {
        "slug": "raptor-engine",
        "title": "Raptor Full-Flow Staged Rocket Engine",
        "engine": "3D Physical CAD (Engine A)",
        "category": "Propulsion",
        "desc": "Dual turbopumps, methane/LOX preburners, regenerative nozzle cooling, & supersonic shock diamonds.",
    },
    {
        "slug": "asml-euv",
        "title": "ASML EUV Lithography Machine",
        "engine": "3D Optics & Laser (Engine A)",
        "category": "Semiconductors",
        "desc": "50,000 Hz molten tin droplets, dual-pulse CO2 laser plasma, Bragg mirrors, & nanoscale silicon wafer print.",
    },
    {
        "slug": "mechazilla-catch",
        "title": "Mechazilla Super Heavy Booster Catch",
        "engine": "3D Aerospace Simulation (Engine A)",
        "category": "Spaceflight",
        "desc": "Supersonic grid-fin guidance, Raptor gimbal hover slam, & precision chopstick tower catch.",
    },
    {
        "slug": "morphing-evtol",
        "title": "Morphing Tilt-Rotor eVTOL Aircraft",
        "engine": "3D Aerodynamics (Engine A)",
        "category": "Aviation",
        "desc": "Vertical multicopter hover -> transitional wing-borne cruise pitch morph & distributed battery flow.",
    },
    {
        "slug": "nvidia-rubin-nvl72",
        "title": "NVIDIA Rubin NVL72 AI Supercluster",
        "engine": "3D Hardware CAD (Engine A)",
        "category": "AI Hardware",
        "desc": "Liquid-cooled compute trays, NVLink 6 copper backplane, HBM4 stacks & rack-scale all-to-all fabric.",
    },
    {
        "slug": "tesla-roadster-thrusters",
        "title": "Cold-Gas COPV Thruster Propulsion",
        "engine": "3D Mechanics & Fluid (Engine A)",
        "category": "Automotive",
        "desc": "10,000 PSI carbon overwrapped pressure vessel, rapid solenoid valves & supersonic cold-nitrogen thrust.",
    },
]


def list_visualize_presets() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in VISUALIZE_PRESETS:
        fp = os.path.join(LESSONS_DIR, f"{p['slug']}.html")
        out.append({**p, "available": os.path.isfile(fp), "file": fp})
    return out


def _clean_json_array(raw: str) -> List[Dict[str, Any]]:
    txt = str(raw or "").strip()
    m = re.search(r"\[.*\]", txt, re.DOTALL)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return [x for x in arr if isinstance(x, dict)] if isinstance(arr, list) else []
    except Exception:
        return []


def _fetch_wiki_topic(topic: str) -> str:
    import urllib.parse
    import urllib.request

    q = re.sub(r"\b(explain|how|does|work|works|visualize|visualise|what is|why)\b", " ", str(topic or "").lower())
    q = re.sub(r"\s+", " ", q).strip()[:64]
    if not q:
        return ""
    try:
        api = "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(q) + "&srlimit=1&format=json"
        req = urllib.request.Request(api, headers={"User-Agent": "CineCutStudio/1.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            hits = (json.loads(r.read().decode("utf-8", errors="ignore")).get("query") or {}).get("search") or []
        if hits:
            t = str(hits[0].get("title") or "").strip()
            sr = urllib.request.Request("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(t.replace(" ", "_")), headers={"User-Agent": "CineCutStudio/1.0"})
            with urllib.request.urlopen(sr, timeout=4) as r2:
                return f"{t}: {str(json.loads(r2.read().decode('utf-8', errors='ignore')).get('extract') or '')[:360]}"
    except Exception:
        pass
    return ""


def _build_dynamic_educational_steps(topic: str, llm_director: Any = None) -> Tuple[str, List[Dict[str, Any]], str]:
    """Generates 5 deterministic causal steps grounded in Wikipedia + Qwen2.5-1.5B for arbitrary topics."""
    ctx = _fetch_wiki_topic(topic)
    steps: List[Dict[str, Any]] = []
    has_llm = bool(llm_director and (llm_director.ensure_loaded() if hasattr(llm_director, "ensure_loaded") else getattr(llm_director, "has_llm", False)))
    if has_llm and hasattr(llm_director, "generate_chat"):
        try:
            sys_msg = (
                "You are an Educational Visualization Architect (Braun/Rams & 3Blue1Brown style).\n"
                "Break this topic into 5 crisp causal interactive steps.\n"
                f"Reference Context: {ctx[:260]}\n"
                "Return ONLY valid JSON array of 5 objects with keys:\n"
                '  "tab": 1-2 words, "title": 3-6 words, "narration": 1-2 concise causal sentences, '
                '"node": short subsystem name (2 words), "metric_label": short label, "metric_val": short value.'
            )
            raw = llm_director.generate_chat(sys_msg, f"Topic: {topic}", max_tokens=480)
            arr = _clean_json_array(raw)
            for idx, item in enumerate(arr[:6]):
                steps.append({
                    "step": idx,
                    "tab": str(item.get("tab") or f"Stage {idx + 1}")[:18],
                    "title": str(item.get("title") or f"Mechanism Stage {idx + 1}")[:54],
                    "narration": str(item.get("narration") or topic)[:190],
                    "node": str(item.get("node") or f"Stage {idx + 1}")[:20],
                    "metric_label": str(item.get("metric_label") or "Efficiency")[:18],
                    "metric_val": str(item.get("metric_val") or f"{60 + idx * 9}%")[:14],
                })
        except Exception as exc:
            logger.debug("Visualize LLM steps fallback: %s", exc)

    if len(steps) < 3:
        clean_t = re.sub(r"\s+", " ", str(topic or "System Mechanism")).strip()[:48]
        steps = [
            {"step": 0, "tab": "Input", "title": f"System Input & Trigger ({clean_t[:22]})", "narration": f"Energy or signal enters the primary intake stage of {clean_t}.", "node": "Input Intake", "metric_label": "Flow Rate", "metric_val": "1.0x"},
            {"step": 1, "tab": "Process", "title": "Core State Transformation", "narration": "Internal geometry concentrates pressure, signal weights, or mechanical work across stages.", "node": "Core Transform", "metric_label": "Gain", "metric_val": "4.2x"},
            {"step": 2, "tab": "Feedback", "title": "Control & Stability Loop", "narration": "Active modulation balances load fluctuations to keep throughput coherent.", "node": "Feedback Bus", "metric_label": "Stability", "metric_val": "98.4%"},
            {"step": 3, "tab": "Output", "title": "Directed Output Delivery", "narration": "Processed momentum or structured information exits cleanly with minimal waste.", "node": "Final Output", "metric_label": "Yield", "metric_val": "94.1%"},
            {"step": 4, "tab": "Overview", "title": "End-to-End Closed Cycle", "narration": f"All stages operate continuously in sync to power {clean_t}.", "node": "Full System", "metric_label": "Cycle Hz", "metric_val": "60 Hz"},
        ]
    return re.sub(r"\s+", " ", str(topic or "Interactive Concept")).strip()[:58], steps, ctx


def generate_custom_visualize_html(
    topic: str,
    theme: str = "dark",
    llm_director: Any = None,
) -> Dict[str, Any]:
    """Builds a zero-dependency interactive Braun/Rams HTML visualization page implementing `window.__studio`."""
    title, steps, ctx = _build_dynamic_educational_steps(topic, llm_director)
    is_dark = str(theme or "dark").lower() == "dark"
    bg_hex = "#111317" if is_dark else "#f6f5f0"
    ink_hex = "#f4f3ee" if is_dark else "#16171a"
    card_bg = "rgba(24,26,32,0.88)" if is_dark else "rgba(255,255,255,0.88)"
    hair_hex = "rgba(255,255,255,0.14)" if is_dark else "rgba(22,23,26,0.12)"

    steps_json = json.dumps(steps)
    safe_title = html.escape(title)
    safe_ctx = html.escape(ctx or "Synthesized Braun/Rams causal system diagram.")

    doc = f"""<!doctype html>
<html lang="en" data-theme="{html.escape(theme)}">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{safe_title} — Visualize Studio</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
    background: {bg_hex}; color: {ink_hex}; height: 100vh; overflow: hidden;
    display: flex; flex-direction: column;
  }}
  .top-bar {{
    display: flex; justify-content: space-between; align-items: center; padding: 14px 20px;
    border-bottom: 1px solid {hair_hex}; background: {card_bg}; backdrop-filter: blur(14px);
    z-index: 4;
  }}
  .tabs {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .tab {{
    border: 1px solid {hair_hex}; background: transparent; color: {ink_hex}; opacity: 0.68;
    border-radius: 999px; padding: 5px 12px; font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  .tab.active {{ background: #d95a2b; border-color: #d95a2b; color: #fff; opacity: 1; }}
  .stage-wrap {{ position: relative; flex: 1; display: flex; align-items: center; justify-content: center; overflow: hidden; }}
  svg {{ width: 92%; max-width: 980px; height: auto; max-height: 76vh; display: block; }}
  .narration-card {{
    position: absolute; bottom: 22px; left: 22px; right: 22px; max-width: 680px; margin: 0 auto;
    background: {card_bg}; border: 1px solid {hair_hex}; border-radius: 14px; padding: 14px 18px;
    backdrop-filter: blur(14px); box-shadow: 0 18px 48px rgba(0,0,0,0.3);
  }}
  .metric-chip {{
    font-family: ui-monospace, monospace; font-size: 11px; padding: 4px 9px; border-radius: 6px;
    border: 1px solid {hair_hex}; color: #f59e0b;
  }}
</style>
</head>
<body>
  <div class="top-bar">
    <div>
      <div style="font-size:15px; font-weight:700;">{safe_title}</div>
      <div style="font-size:11px; opacity:0.65;">Visualize Engine C &bull; Interactive Tactile Flow</div>
    </div>
    <div class="tabs" id="stepTabs"></div>
    <div class="metric-chip" id="metricChip">Ready</div>
  </div>
  <div class="stage-wrap">
    <svg id="vizSvg" viewBox="0 0 960 440" xmlns="http://www.w3.org/2000/svg"></svg>
    <div class="narration-card">
      <div id="stepTitle" style="font-size:15px; font-weight:700; margin-bottom:4px;"></div>
      <div id="stepNarr" style="font-size:13px; line-height:1.45; opacity:0.86;"></div>
      <div style="margin-top:6px; font-size:10.5px; opacity:0.5;">Source Context: {safe_ctx[:160].rsplit(' ', 1)[0]}</div>
    </div>
  </div>
<script>
  const STEPS = {steps_json};
  let curStep = 0;
  let flowPhase = 0;

  function renderTabs() {{
    const el = document.getElementById('stepTabs');
    el.innerHTML = STEPS.map((s, i) => `<button class="tab ${{i===curStep?'active':''}}" onclick="seekStep(${{i}})">${{i+1}}. ${{s.tab}}</button>`).join('');
  }}

  function renderSvg() {{
    const svg = document.getElementById('vizSvg');
    const n = STEPS.length;
    const isDark = document.documentElement.getAttribute('data-theme') !== 'light';
    const cardStroke = isDark ? 'rgba(255,255,255,0.18)' : 'rgba(22,23,26,0.2)';
    const cardFill = isDark ? '#1a1d24' : '#ffffff';
    const textFill = isDark ? '#f4f3ee' : '#16171a';
    const spacing = 760 / Math.max(1, n);
    let links = '';
    let nodes = '';
    for (let i = 0; i < n; i++) {{
      const cx = 100 + i * spacing + spacing * 0.45;
      const cy = 190 + Math.sin(i * 1.15) * 38;
      const isFocus = (i === curStep || curStep === n - 1);
      const op = isFocus ? 1.0 : 0.28;
      if (i < n - 1) {{
        const nx = 100 + (i + 1) * spacing + spacing * 0.45;
        const ny = 190 + Math.sin((i + 1) * 1.15) * 38;
        const mx = (cx + nx) * 0.5;
        const pathD = `M ${{cx+72}} ${{cy}} C ${{mx}} ${{cy}}, ${{mx}} ${{ny}}, ${{nx-72}} ${{ny}}`;
        const linkOp = (i === curStep || i === curStep - 1 || curStep === n - 1) ? 0.92 : 0.2;
        links += `<path d="${{pathD}}" fill="none" stroke="#d95a2b" stroke-width="${{linkOp>0.5?3.5:2}}" stroke-dasharray="10 7" stroke-dashoffset="${{-flowPhase*4}}" opacity="${{linkOp}}"/>`;
        const pt = ((flowPhase % 40) / 40);
        const px = (cx+72) + (nx-72-(cx+72)) * pt;
        const py = cy + (ny-cy) * pt;
        if (linkOp > 0.5) {{
          links += `<circle cx="${{px.toFixed(1)}}" cy="${{py.toFixed(1)}}" r="5.5" fill="#fbbf24"/>`;
        }}
      }}
      const pulse = (i === curStep) ? (Math.sin(flowPhase * 0.16) * 4) : 0;
      const lbl = String(STEPS[i].node || '').slice(0, 18);
      nodes += `
        <g opacity="${{op}}" transform="translate(${{cx.toFixed(1)}}, ${{(cy + pulse).toFixed(1)}})">
          <rect x="-74" y="-42" width="148" height="84" rx="14" fill="${{cardFill}}" stroke="${{i===curStep?'#d95a2b':cardStroke}}" stroke-width="${{i===curStep?2.6:1.4}}"/>
          <circle cx="-54" cy="-22" r="5" fill="${{i===curStep?'#d95a2b':'#64748b'}}"/>
          <text x="0" y="-4" text-anchor="middle" font-size="11" font-weight="700" fill="${{i===curStep?'#f59e0b':textFill}}" opacity="0.72">STEP ${{i+1}}</text>
          <text x="0" y="18" text-anchor="middle" font-size="${{lbl.length > 14 ? 11.2 : 13}}" font-weight="700" fill="${{textFill}}">${{lbl}}</text>
        </g>`;
    }}
    svg.innerHTML = links + nodes;
  }}

  function seekStep(k) {{
    curStep = Math.max(0, Math.min(STEPS.length - 1, Number(k) || 0));
    const s = STEPS[curStep];
    document.getElementById('stepTitle').textContent = s.title;
    document.getElementById('stepNarr').textContent = s.narration;
    document.getElementById('metricChip').textContent = `${{s.metric_label}}: ${{s.metric_val}}`;
    renderTabs();
    renderSvg();
  }}

  window.__studio = {{
    steps: STEPS,
    get currentStep() {{ return curStep; }},
    seekStep: seekStep,
    setTheme: function(t) {{
      const isL = (t === 'light');
      document.documentElement.setAttribute('data-theme', isL ? 'light' : 'dark');
      document.body.style.background = isL ? '#f6f5f0' : '#111317';
      document.body.style.color = isL ? '#16171a' : '#f4f3ee';
      renderSvg();
    }},
    setMode: function() {{}},
    pause: function() {{}},
    state: function() {{ return {{ currentStep: curStep, mode: 'studio' }}; }}
  }};

  seekStep(0);
  setInterval(() => {{ flowPhase += 1; renderSvg(); }}, 55);
</script>
</body>
</html>"""
    return {"html": doc, "title": title, "steps": steps, "reality_context": ctx}


def resolve_visualize_html(
    preset_slug: str = "turbofan-studio",
    custom_prompt: str = "",
    theme: str = "dark",
    llm_director: Any = None,
) -> Dict[str, Any]:
    """Loads a bundled Aaryan1524/Visualize 3D lesson HTML or generates a custom Engine C interactive HTML."""
    slug = str(preset_slug or "turbofan-studio").strip()
    fp = os.path.join(LESSONS_DIR, f"{slug}.html")
    if slug != "custom" and os.path.isfile(fp):
        meta = next((p for p in VISUALIZE_PRESETS if p["slug"] == slug), {})
        return {
            "mode": "preset",
            "slug": slug,
            "title": meta.get("title") or slug,
            "html": open(fp, "r", encoding="utf-8", errors="ignore").read(),
            "file_path": fp,
        }
    gen = generate_custom_visualize_html(custom_prompt or slug, theme=theme, llm_director=llm_director)
    return {
        "mode": "custom",
        "slug": "custom",
        "title": gen["title"],
        "html": gen["html"],
        "steps": gen["steps"],
        "reality_context": gen["reality_context"],
    }


def render_visualize_lesson_to_mp4(
    html_content_or_path: str,
    output_mp4: str,
    duration: float = 18.0,
    fps: int = 24,
    aspect_ratio: str = "16:9",
    theme: str = "dark",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Drives an interactive Visualize HTML page (`window.__studio`) through every step in headless Chromium
    (WebGL ANGLE + real animation ticks) and encodes an MP4 tour at the requested aspect ratio & duration.
    """
    from playwright.sync_api import sync_playwright
    from .browser_render_helper import launch_headless_browser

    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    dur = max(4.0, min(600.0, float(duration or 18.0)))
    eff_fps = max(15, min(30, int(fps or 24)))
    ar = str(aspect_ratio or "16:9").strip()
    vp_w, vp_h = (540, 960) if ar == "9:16" else ((640, 640) if ar == "1:1" else (960, 540))

    with tempfile.TemporaryDirectory() as tmpd:
        if os.path.isfile(html_content_or_path):
            html_file = html_content_or_path
        else:
            html_file = os.path.join(tmpd, "lesson.html")
            with open(html_file, "w", encoding="utf-8") as fh:
                fh.write(html_content_or_path)

        file_url = "file://" + os.path.abspath(html_file) + f"#mode=studio&mute=1&theme={'dark' if theme == 'dark' else 'light'}"
        cap_fps = 12
        cycle_dur = min(dur, 24.0)
        n_frames = max(24, int(round(cycle_dur * cap_fps)))
        cycle_mp4 = os.path.join(tmpd, "viz_cycle.mp4")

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
        extracted_steps: List[Dict[str, Any]] = []

        with sync_playwright() as p:
            browser = launch_headless_browser(
                p, args=["--enable-webgl", "--ignore-gpu-blocklist", "--use-gl=angle"]
            )
            page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
            page.goto(file_url, wait_until="load")
            page.wait_for_timeout(900)
            page.evaluate(f"""() => {{
                try {{
                    if (window.__studio) {{
                        if (window.__studio.setMode) window.__studio.setMode('studio');
                        if (window.__studio.setTheme) window.__studio.setTheme('{ "dark" if theme == "dark" else "light" }');
                    }}
                }} catch(_) {{}}
            }}""")
            n_steps = page.evaluate("() => (window.__studio && window.__studio.steps) ? window.__studio.steps.length : 5") or 5
            extracted_steps = page.evaluate(
                "() => (window.__studio && window.__studio.steps) ? window.__studio.steps.map(s => ({tab: s.tab || '', title: s.title || '', narration: s.narration || ''})) : []"
            ) or []
            last_step = -1
            for idx in range(n_frames):
                step_idx = min(n_steps - 1, int((idx / max(1, n_frames)) * n_steps))
                if step_idx != last_step:
                    last_step = step_idx
                    page.evaluate(f"() => {{ try {{ window.__studio && window.__studio.seekStep && window.__studio.seekStep({step_idx}); }} catch(_) {{}} }}")
                    page.wait_for_timeout(280)
                    if progress_cb:
                        progress_cb(35 + int((idx / max(1, n_frames)) * 55), f"Capturing Visualize Step {step_idx + 1}/{n_steps}...")
                else:
                    page.wait_for_timeout(55)
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()

        proc.stdin.flush()
        proc.stdin.close()
        proc.stdin = None
        _, stderr = proc.communicate(timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"Visualize FFmpeg error: {stderr.decode('utf-8', errors='ignore')[:260]}")

        if dur <= cycle_dur + 0.25:
            os.replace(cycle_mp4, output_mp4)
        else:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", cycle_mp4,
                    "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-t", f"{dur:.3f}", "-shortest",
                    output_mp4,
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
            )

    if progress_cb:
        progress_cb(98, "Visualize Video ready!")
    return {
        "output_path": output_mp4,
        "duration": dur,
        "steps": extracted_steps,
    }
