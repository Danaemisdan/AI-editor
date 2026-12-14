"""
21st.dev-Style Kinetic Title Card & Bento End-Credits Renderer
Renders AI-Director-authored HTML/CSS/SVG motion graphics at 1080x1920 (9:16 Retina)
using headless Chromium via Playwright and pipes frames directly into FFmpeg MP4 clips.
Zero external network dependency at render time and zero temporary PNG clutter.
"""

import html
import logging
import os
import subprocess
from typing import Any, Dict, List

logger = logging.getLogger("video_editor.title_credits")

DEFAULT_ACCENTS = {
    "amber": ("#f59e0b", "#fbbf24", "rgba(245, 158, 11, 0.24)"),
    "cyan": ("#06b6d4", "#38bdf8", "rgba(56, 189, 248, 0.24)"),
    "crimson": ("#ef4444", "#fb7185", "rgba(239, 68, 68, 0.24)"),
    "emerald": ("#10b981", "#34d399", "rgba(16, 185, 129, 0.24)"),
}


def _resolve_palette(accent_key: str) -> tuple[str, str, str]:
    key = str(accent_key or "amber").strip().lower()
    return DEFAULT_ACCENTS.get(key, DEFAULT_ACCENTS["amber"])


def _contains_indic(text: str) -> bool:
    return any(
        ("\u0c00" <= ch <= "\u0c7f") or ("\u0900" <= ch <= "\u097f") or ("\u0b80" <= ch <= "\u0bff")
        for ch in (text or "")
    )


def _smart_case(text: str, upper: bool = True) -> str:
    if not upper or _contains_indic(text):
        return text
    return text.upper()


def _viewport_for_aspect(aspect_ratio: str) -> tuple[int, int]:
    ar = str(aspect_ratio or "9:16").strip()
    if ar == "1:1":
        return 540, 540
    if ar == "16:9":
        return 960, 540
    return 540, 960


def _pil_fallback_card_frames(
    html_doc: str,
    width: int,
    height: int,
    total_frames: int,
) -> list[bytes]:
    """Deterministic Pillow fallback when Playwright/Chromium is unavailable in bundled builds."""
    import io
    import re
    from PIL import Image, ImageDraw, ImageFont

    cleaned = re.sub(r"<style[^>]*>.*?</style>", " ", html_doc, flags=re.S | re.I)
    cleaned = re.sub(r"<script[^>]*>.*?</script>", " ", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", "\n", cleaned)
    lines = [html.unescape(ln).strip() for ln in cleaned.splitlines() if ln.strip()]
    lines = [ln for ln in lines if len(ln) >= 2][:4] or ["CINECUT STUDIO"]

    base = Image.new("RGBA", (width, height), (8, 10, 15, 255))
    draw = ImageDraw.Draw(base)
    draw.rectangle([48, 48, width - 48, height - 48], outline=(245, 158, 11, 140), width=3)
    font_big = ImageFont.load_default()
    y = int(height * 0.40)
    for idx, line in enumerate(lines):
        snippet = line[:54]
        color = (248, 250, 252, 255) if idx <= 1 else (180, 190, 210, 255)
        draw.text((88, y), snippet, fill=color, font=font_big)
        y += 46

    buf = io.BytesIO()
    base.convert("RGB").save(buf, format="PNG")
    frame_bytes = buf.getvalue()
    return [frame_bytes] * max(1, total_frames)


def _render_html_sequence_to_mp4(
    html_doc: str,
    output_path: str,
    duration: float,
    fps: int = 30,
    aspect_ratio: str = "9:16",
) -> str:
    """Render deterministic 21st.dev CSS/SVG animation frames into a Retina MP4."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    dur = max(1.6, min(6.0, float(duration or 2.8)))
    total_frames = max(24, int(round(dur * fps)))
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "image2pipe", "-vcodec", "png", "-r", str(fps), "-i", "pipe:0",
        "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-t", f"{dur:.3f}", "-shortest",
        output_path,
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": vp_w, "height": vp_h}, device_scale_factor=2)
                page.set_content(html_doc, wait_until="load")
                for idx in range(total_frames):
                    progress = idx / max(1, total_frames - 1)
                    page.evaluate(f"window.__seek && window.__seek({progress:.5f});")
                    png_bytes = page.screenshot(type="png")
                    proc.stdin.write(png_bytes)
                browser.close()
        except Exception as pw_err:
            logger.warning("Playwright unavailable (%s); using Pillow motion card fallback", pw_err)
            for png_bytes in _pil_fallback_card_frames(html_doc, vp_w * 2, vp_h * 2, total_frames):
                proc.stdin.write(png_bytes)
        proc.stdin.flush()
        proc.stdin.close()
        proc.stdin = None
        _, stderr = proc.communicate(timeout=60)
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="ignore")
            raise RuntimeError(f"FFmpeg pipe failed while rendering title/credits card: {err}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise

    logger.info("Rendered 21st.dev motion card: %s (%.2fs @ %dfps)", output_path, dur, fps)
    return output_path


def render_title_card_mp4(
    config: Dict[str, Any],
    output_path: str,
    duration: float = 2.8,
    fps: int = 30,
) -> str:
    """
    Build a 21st.dev Spotlight + Kinetic Lines Intro Title Card MP4 (1080x1920).
    Config fields: eyebrow, headline, accent_word, subtitle, footer_tag, accent.
    """
    aspect_ratio = str(config.get("aspect_ratio") or "9:16")
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    intro_style = str(config.get("intro_style") or "kinetic_spotlight").strip().lower()
    style_accent = str(config.get("accent") or (
        "crimson" if intro_style == "roast_glitch" else ("cyan" if intro_style == "neon_cyber" else "amber")
    ))
    eyebrow = html.escape(_smart_case(str(config.get("eyebrow") or "MINI DOCUMENTARY // ARCHIVE CUT")[:48]))
    headline = str(config.get("headline") or "THE UNTOLD STORY").strip()[:68]
    accent_word = str(config.get("accent_word") or "").strip()
    subtitle = html.escape(str(config.get("subtitle") or "AI-directed visual breakdown with studio audio mastering.")[:110])
    footer_tag = html.escape(_smart_case(str(config.get("footer_tag") or "CURATED BRIEF")[:36]))
    primary, highlight, glow = _resolve_palette(style_accent)
    stage_bg = (
        f"radial-gradient(circle at 20% 25%, rgba(239,68,68,0.28), #07040a 64%)" if intro_style == "roast_glitch"
        else (f"radial-gradient(circle at 80% 25%, rgba(6,182,212,0.24), #030712 65%)" if intro_style == "neon_cyber"
        else (f"linear-gradient(160deg, #0b0d12 0%, #050608 100%)" if intro_style == "cinema_noir"
        else f"radial-gradient(circle at 50% 34%, {glow}, rgba(5,7,12,0.96) 64%)"))
    )

    words = headline.split()
    lines: List[List[str]] = []
    cur: List[str] = []
    for w in words:
        if sum(len(x) + 1 for x in cur) + len(w) > 18 and cur:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)

    line_divs = []
    accent_lower = accent_word.lower()
    indic_headline = _contains_indic(headline)
    for i, w_list in enumerate(lines[:3]):
        rendered_words = []
        for tok in w_list:
            esc_tok = html.escape(tok if indic_headline else tok.upper())
            clean_tok = tok.strip(".,!?:;\"'").lower()
            if accent_lower and (clean_tok == accent_lower or accent_lower in clean_tok):
                rendered_words.append(f'<span class="accent-word">{esc_tok}</span>')
            else:
                rendered_words.append(esc_tok)
        line_divs.append(f'<div class="k-line" data-idx="{i}">{" ".join(rendered_words)}</div>')

    lines_html = "\n".join(line_divs)

    html_doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {vp_w}px; height: {vp_h}px; overflow: hidden;
    background: #05070c; color: #f8fafc;
    font-family: "Kohinoor Telugu", "Kohinoor Devanagari", "Tamil Sangam MN", "Telugu Sangam MN", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Avenir Next", "Helvetica Neue", sans-serif;
  }}
  .stage {{
    position: relative; width: 100%; height: 100%;
    display: flex; flex-direction: column; justify-content: center;
    padding: 72px 46px;
    background: {stage_bg};
  }}
  .grid-overlay {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(to right, rgba(255,255,255,0.035) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(255,255,255,0.035) 1px, transparent 1px);
    background-size: 36px 36px;
    mask-image: radial-gradient(circle at 50% 45%, rgba(0,0,0,0.9), transparent 78%);
    -webkit-mask-image: radial-gradient(circle at 50% 45%, rgba(0,0,0,0.9), transparent 78%);
  }}
  .spotlight {{
    position: absolute; width: 420px; height: 420px; border-radius: 999px;
    background: radial-gradient(circle, {glow} 0%, transparent 70%);
    filter: blur(28px); pointer-events: none;
    left: 60px; top: 180px;
  }}
  .content {{ position: relative; z-index: 2; }}
  .badge {{
    display: inline-flex; align-items: center; gap: 10px;
    padding: 9px 16px; border-radius: 999px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255,255,255,0.12);
    font-size: 12px; font-weight: 700; letter-spacing: 0.16em;
    color: #e2e8f0; margin-bottom: 28px;
  }}
  .badge-dot {{
    width: 8px; height: 8px; border-radius: 999px;
    background: {highlight}; box-shadow: 0 0 12px {primary};
  }}
  .headline-wrap {{ display: flex; flex-direction: column; gap: 6px; margin-bottom: 24px; }}
  .k-line {{
    font-size: 46px; font-weight: 900; line-height: 1.04;
    letter-spacing: -0.025em; color: #ffffff;
    text-shadow: 0 10px 30px rgba(0,0,0,0.55);
  }}
  .accent-word {{
    background: linear-gradient(135deg, {highlight} 0%, {primary} 55%, #fde68a 100%);
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }}
  .hairline {{
    height: 3px; border-radius: 999px; margin-bottom: 22px;
    background: linear-gradient(90deg, {primary}, {highlight}, rgba(255,255,255,0.08));
  }}
  .subtitle {{
    font-size: 18px; line-height: 1.48; font-weight: 500;
    color: #cbd5e1; max-width: 440px;
  }}
  .footer-bar {{
    position: absolute; left: 46px; right: 46px; bottom: 72px; z-index: 2;
    display: flex; align-items: center; justify-content: space-between;
    padding-top: 16px; border-top: 1px solid rgba(255,255,255,0.10);
    font-size: 11px; letter-spacing: 0.18em; color: #94a3b8; font-weight: 600;
  }}
  .progress-track {{
    width: 110px; height: 3px; border-radius: 999px; background: rgba(255,255,255,0.12); overflow: hidden;
  }}
  .progress-fill {{ height: 100%; background: {highlight}; }}
</style>
</head>
<body>
  <div class="stage" id="stage">
    <div class="grid-overlay"></div>
    <div class="spotlight" id="spot"></div>
    <div class="content">
      <div class="badge" id="badge"><span class="badge-dot"></span>{eyebrow}</div>
      <div class="headline-wrap">
        {lines_html}
      </div>
      <div class="hairline" id="hairline"></div>
      <div class="subtitle" id="subtitle">{subtitle}</div>
    </div>
    <div class="footer-bar" id="footer">
      <span>{footer_tag}</span>
      <div class="progress-track"><div class="progress-fill" id="pfill"></div></div>
    </div>
  </div>
  <script>
    const easeOut = (t) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
    window.__seek = function(p) {{
      const spot = document.getElementById('spot');
      spot.style.transform = `translate(${{Math.sin(p * Math.PI) * 56}}px, ${{Math.cos(p * Math.PI) * -28}}px) scale(${{1 + p * 0.14}})`;

      const bP = easeOut(p / 0.22);
      const badge = document.getElementById('badge');
      badge.style.opacity = bP;
      badge.style.transform = `translateY(${{(1 - bP) * 18}}px)`;

      document.querySelectorAll('.k-line').forEach((el, idx) => {{
        const start = 0.08 + idx * 0.09;
        const lp = easeOut((p - start) / 0.26);
        el.style.opacity = lp;
        el.style.transform = `translateY(${{(1 - lp) * 28}}px)`;
        el.style.filter = `blur(${{(1 - lp) * 6}}px)`;
      }});

      const hP = easeOut((p - 0.24) / 0.28);
      const hl = document.getElementById('hairline');
      hl.style.width = `${{hP * 180}}px`;
      hl.style.opacity = hP;

      const sP = easeOut((p - 0.30) / 0.26);
      const sub = document.getElementById('subtitle');
      sub.style.opacity = sP;
      sub.style.transform = `translateY(${{(1 - sP) * 16}}px)`;

      const fP = easeOut((p - 0.18) / 0.25);
      document.getElementById('footer').style.opacity = fP * 0.92;
      document.getElementById('pfill').style.width = `${{Math.min(100, p * 105)}}%`;

      const stage = document.getElementById('stage');
      if (p > 0.88) {{
        const out = (p - 0.88) / 0.12;
        stage.style.opacity = 1 - out * 0.35;
      }} else {{
        stage.style.opacity = 1;
      }}
    }};
    window.__seek(0);
  </script>
</body>
</html>"""

    return _render_html_sequence_to_mp4(html_doc, output_path, duration=duration, fps=fps, aspect_ratio=aspect_ratio)


def render_end_credits_mp4(
    config: Dict[str, Any],
    output_path: str,
    duration: float = 3.4,
    fps: int = 30,
) -> str:
    """
    Build a 21st.dev Glassmorphic Bento End Credits Card MP4 (9:16, 1:1, or 16:9).
    Config fields: eyebrow, title, credits ([{role, name}]), footer_note, accent, aspect_ratio.
    """
    aspect_ratio = str(config.get("aspect_ratio") or "9:16")
    vp_w, vp_h = _viewport_for_aspect(aspect_ratio)
    eyebrow = html.escape(_smart_case(str(config.get("eyebrow") or "END CREDITS // ARCHIVE CUT")[:44]))
    title = html.escape(_smart_case(str(config.get("title") or "CREDITS & ATTRIBUTION")[:38]))
    footer_note = html.escape(str(config.get("footer_note") or "PRODUCED WITH AI STORY DIRECTOR")[:56])
    primary, highlight, glow = _resolve_palette(str(config.get("accent") or "amber"))

    raw_rows = config.get("credits")
    if not isinstance(raw_rows, list) or not raw_rows:
        raw_rows = [
            {"role": "FEATURED STORY", "name": "Documentary Narrative"},
            {"role": "ORIGINAL FOOTAGE", "name": "Source Archive"},
            {"role": "AI DIRECTION & EDIT", "name": "AI Story Director + Stem Mix"},
            {"role": "SOUND & CAPTIONS", "name": "Broadcast Mix & Whisper Timing"},
        ]

    cards_html = []
    for idx, row in enumerate(raw_rows[:5]):
        role = html.escape(_smart_case(str(row.get("role") or "CREDIT")[:28]))
        name = html.escape(str(row.get("name") or "").strip()[:54])
        cards_html.append(
            f"""<div class="bento-card" data-idx="{idx}">
              <div class="card-bar"></div>
              <div class="card-text">
                <div class="card-role">{role}</div>
                <div class="card-name">{name}</div>
              </div>
            </div>"""
        )

    cards_block = "\n".join(cards_html)

    html_doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {vp_w}px; height: {vp_h}px; overflow: hidden;
    background: #05070c; color: #f8fafc;
    font-family: "Kohinoor Telugu", "Kohinoor Devanagari", "Tamil Sangam MN", "Telugu Sangam MN", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Avenir Next", "Helvetica Neue", sans-serif;
  }}
  .stage {{
    position: relative; width: 100%; height: 100%;
    display: flex; flex-direction: column; justify-content: center;
    padding: 64px 40px;
    background: radial-gradient(circle at 50% 65%, {glow}, rgba(5,7,12,0.97) 68%);
  }}
  .grid-overlay {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(to right, rgba(255,255,255,0.03) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(255,255,255,0.03) 1px, transparent 1px);
    background-size: 32px 32px;
    mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.85), transparent 80%);
    -webkit-mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.85), transparent 80%);
  }}
  .wrap {{ position: relative; z-index: 2; }}
  .eyebrow {{
    display: inline-block; padding: 8px 14px; border-radius: 999px;
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.14);
    font-size: 11px; font-weight: 700; letter-spacing: 0.16em;
    color: {highlight}; margin-bottom: 16px;
  }}
  .hdr-title {{
    font-size: 32px; font-weight: 900; letter-spacing: -0.02em;
    color: #ffffff; margin-bottom: 26px;
  }}
  .bento-stack {{ display: flex; flex-direction: column; gap: 14px; }}
  .bento-card {{
    display: flex; align-items: stretch; gap: 16px;
    padding: 18px 20px; border-radius: 16px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.11);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  }}
  .card-bar {{
    width: 4px; border-radius: 999px;
    background: linear-gradient(180deg, {highlight}, {primary});
    flex-shrink: 0;
  }}
  .card-role {{
    font-size: 11px; font-weight: 700; letter-spacing: 0.16em;
    color: #94a3b8; margin-bottom: 5px;
  }}
  .card-name {{
    font-size: 20px; font-weight: 700; color: #f8fafc; line-height: 1.25;
  }}
  .footer-pill {{
    margin-top: 28px; display: flex; align-items: center; justify-content: space-between;
    padding: 14px 18px; border-radius: 14px;
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.10);
    font-size: 12px; font-weight: 600; letter-spacing: 0.10em; color: #cbd5e1;
  }}
  .footer-dot {{
    width: 8px; height: 8px; border-radius: 999px; background: {highlight};
    box-shadow: 0 0 10px {primary};
  }}
</style>
</head>
<body>
  <div class="stage" id="stage">
    <div class="grid-overlay"></div>
    <div class="wrap">
      <div class="eyebrow" id="eyebrow">{eyebrow}</div>
      <div class="hdr-title" id="hdr">{title}</div>
      <div class="bento-stack">
        {cards_block}
      </div>
      <div class="footer-pill" id="fpill">
        <span>{footer_note}</span>
        <span class="footer-dot"></span>
      </div>
    </div>
  </div>
  <script>
    const easeOut = (t) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);
    window.__seek = function(p) {{
      const eP = easeOut(p / 0.20);
      const ey = document.getElementById('eyebrow');
      const hd = document.getElementById('hdr');
      ey.style.opacity = eP;
      ey.style.transform = `translateY(${{(1 - eP) * 14}}px)`;
      hd.style.opacity = easeOut((p - 0.05) / 0.22);
      hd.style.transform = `translateY(${{(1 - easeOut((p - 0.05) / 0.22)) * 18}}px)`;

      document.querySelectorAll('.bento-card').forEach((card, idx) => {{
        const start = 0.12 + idx * 0.08;
        const cp = easeOut((p - start) / 0.25);
        card.style.opacity = cp;
        card.style.transform = `translateY(${{(1 - cp) * 24}}px) scale(${{0.97 + cp * 0.03}})`;
      }});

      const fP = easeOut((p - 0.42) / 0.24);
      const fp = document.getElementById('fpill');
      fp.style.opacity = fP;
      fp.style.transform = `translateY(${{(1 - fP) * 14}}px)`;

      const stage = document.getElementById('stage');
      if (p > 0.88) {{
        const fadeOut = (p - 0.88) / 0.12;
        stage.style.opacity = 1 - fadeOut * 0.55;
      }} else {{
        stage.style.opacity = 1;
      }}
    }};
    window.__seek(0);
  </script>
</body>
</html>"""

    return _render_html_sequence_to_mp4(html_doc, output_path, duration=duration, fps=fps, aspect_ratio=aspect_ratio)


def render_niche_logo_png(
    brand_name: str,
    tagline: str,
    accent: str,
    output_png_path: str,
) -> str:
    """
    Renders a crisp retina 21st.dev glassmorphic corner logo PNG with transparent
    background (RGBA) tailored to any user niche or brand prompt.
    """
    from PIL import Image, ImageDraw, ImageFont
    import io

    os.makedirs(os.path.dirname(os.path.abspath(output_png_path)), exist_ok=True)
    primary, highlight, glow = _resolve_palette(accent)
    clean_brand = html.escape((brand_name or "STUDIO BRIEF").strip()[:28])
    clean_tag = html.escape(_smart_case((tagline or "CURATED SHORTS").strip()[:32]))
    initial = html.escape((brand_name or "S").strip()[:1].upper())

    logo_html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 440px; height: 150px; background: transparent;
    display: flex; align-items: center; justify-content: center;
    font-family: "Kohinoor Telugu", "Kohinoor Devanagari", "Tamil Sangam MN", "Telugu Sangam MN", -apple-system, BlinkMacSystemFont, "SF Pro Display", "Avenir Next", sans-serif;
  }}
  .pill {{
    display: inline-flex; align-items: center; gap: 14px;
    padding: 14px 24px 14px 16px; border-radius: 20px;
    background: rgba(6, 9, 17, 0.88);
    border: 1.5px solid {primary};
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.55), 0 0 18px {glow};
  }}
  .mark {{
    width: 46px; height: 46px; border-radius: 13px;
    display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, {highlight}, {primary});
    color: #05070c; font-weight: 900; font-size: 24px; letter-spacing: -0.02em;
    flex-shrink: 0;
  }}
  .meta {{ display: flex; flex-direction: column; gap: 2px; }}
  .brand {{ font-size: 21px; font-weight: 800; color: #ffffff; letter-spacing: -0.015em; line-height: 1.1; }}
  .tag {{ font-size: 10px; font-weight: 700; color: {highlight}; letter-spacing: 0.16em; line-height: 1.1; }}
</style>
</head>
<body>
  <div class="pill" id="logo">
    <div class="mark">{initial}</div>
    <div class="meta">
      <div class="brand">{clean_brand}</div>
      <div class="tag">{clean_tag}</div>
    </div>
  </div>
</body>
</html>"""

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 440, "height": 150}, device_scale_factor=2)
            page.set_content(logo_html, wait_until="load")
            raw_png = page.locator("#logo").screenshot(type="png", omit_background=True)
            browser.close()
        img = Image.open(io.BytesIO(raw_png)).convert("RGBA")
    except Exception:
        img = Image.new("RGBA", (620, 128), (6, 9, 17, 230))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([4, 4, 615, 123], radius=22, outline=(245, 158, 11, 255), width=3)
        fnt = ImageFont.load_default()
        d.text((28, 34), (brand_name or "STUDIO BRIEF").strip()[:28], fill=(255, 255, 255, 255), font=fnt)
        d.text((28, 72), _smart_case((tagline or "CURATED SHORTS").strip()[:32]), fill=(251, 191, 36, 255), font=fnt)
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    img.save(output_png_path, "PNG")
    logger.info("Rendered custom niche logo PNG: %s (%dx%d)", output_png_path, img.width, img.height)
    return output_png_path
