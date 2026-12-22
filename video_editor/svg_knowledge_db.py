"""
CineCut SVG Reality Knowledge DB, Volumetric Shading, Physics & Inverse Kinematics Engine.
Provides:
  1. Persistent SQLite Knowledge DB (`data/svg_knowledge.db`) of real-world object anatomies,
     stroke blueprints, color/material schemas, and physical motion laws.
  2. Mathematical physics & articulation solvers (2-bone arm IK, gravity arcs, 3D orbital stirring,
     flame turbulence, buoyancy steam curls, blinking/chewing facial rigs, wheel spin & parallax).
  3. High-craft volumetric SVG frame builders rendered frame-by-frame (zero distorted photo K-Means blobs).
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple


DB_PATH = os.path.join("data", "svg_knowledge.db")


# ---------------------------------------------------------------------------
# 1. Persistent SQLite Stroke & Reality Knowledge DB
# ---------------------------------------------------------------------------

SEED_OBJECTS: List[Tuple[str, str, str, Dict[str, Any]]] = [
    (
        "biryani_cooking",
        "culinary",
        "gravity_drop,orbital_stir,flame_turbulence,buoyancy_steam,lid_dum_seal",
        {
            "stage": "kitchen_counter",
            "vessels": ["copper_handi", "gas_burner", "ladle", "spice_bowl", "serving_platter", "raita_bowl"],
            "ingredients": ["marinated_chicken", "saffron_basmati_rice", "turmeric_chili_spices", "mint_leaves", "fried_onions"],
            "beats": ["spice_chicken_drop", "orbital_stir_dum_steam", "plated_biryani_reveal"],
        },
    ),
    (
        "generic_cooking",
        "culinary",
        "gravity_drop,orbital_stir,flame_turbulence,buoyancy_steam",
        {
            "stage": "kitchen_counter",
            "vessels": ["copper_handi", "gas_burner", "ladle", "serving_platter"],
            "beats": ["ingredient_drop", "simmer_and_stir", "plated_dish_reveal"],
        },
    ),
    (
        "character_eating",
        "character_dining",
        "2bone_ik_arm,jaw_chew,eye_track,eye_blink,buoyancy_steam,syrup_drip,butter_melt",
        {
            "stage": "dining_room",
            "props": ["plate", "pancake_stack", "fork", "butter_pat", "maple_syrup"],
            "beats": ["reach_and_pierce", "lift_and_bite", "chew_and_smile"],
        },
    ),
    (
        "vehicle_chase",
        "vehicle_motion",
        "wheel_spin,suspension_bounce,parallax_city,headlight_beam,rain_fall",
        {
            "stage": "night_city_road",
            "props": ["sports_car", "road_markings", "skyline", "streetlights"],
        },
    ),
    (
        "hero_action",
        "character_action",
        "2bone_ik_arm,cape_wind_sine,parallax_city,speed_lines,pendulum_swing",
        {
            "stage": "night_city_skyline",
            "props": ["skyline", "moon_glow", "motion_ribbons"],
        },
    ),
]


SEED_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "peter_griffin": {
        "label": "Peter Griffin",
        "skin": "#f5bfa6",
        "skin_shade": "#dca187",
        "hair": "#4b2c1a",
        "shirt": "#f8fafc",
        "shirt_shade": "#cbd5e1",
        "pants": "#166534",
        "belt": "#18181b",
        "buckle": "#eab308",
        "glasses": True,
        "cleft_chin": True,
        "build": "round",
    },
    "homer_simpson": {
        "label": "Homer Simpson",
        "skin": "#facc15",
        "skin_shade": "#eab308",
        "hair": "#18181b",
        "shirt": "#f8fafc",
        "shirt_shade": "#cbd5e1",
        "pants": "#2563eb",
        "belt": "#18181b",
        "buckle": "#a1a1aa",
        "stubble": True,
        "build": "round",
    },
    "doraemon": {
        "label": "Doraemon",
        "skin": "#0284c7",
        "skin_shade": "#0369a1",
        "belly": "#ffffff",
        "red_nose": True,
        "collar": "#dc2626",
        "bell": "#facc15",
        "shirt": "#0284c7",
        "shirt_shade": "#0369a1",
        "pants": "#0284c7",
        "build": "round",
    },
    "chef": {
        "label": "Master Chef",
        "skin": "#eab38f",
        "skin_shade": "#c88d68",
        "hair": "#1e293b",
        "shirt": "#ffffff",
        "shirt_shade": "#e2e8f0",
        "pants": "#1e293b",
        "chef_hat": True,
        "build": "medium",
    },
    "spider_hero": {
        "label": "Web Hero",
        "skin": "#dc2626",
        "skin_shade": "#991b1b",
        "hair": "#dc2626",
        "shirt": "#dc2626",
        "shirt_shade": "#1d4ed8",
        "pants": "#1d4ed8",
        "hero_eyes": True,
        "build": "athletic",
    },
    "dark_knight": {
        "label": "Dark Vigilante",
        "skin": "#e5b59d",
        "skin_shade": "#b68872",
        "hair": "#09090b",
        "shirt": "#27272a",
        "shirt_shade": "#09090b",
        "pants": "#18181b",
        "cape": True,
        "cowl": True,
        "build": "athletic",
    },
    "casual": {
        "label": "Animated Character",
        "skin": "#eeb99b",
        "skin_shade": "#cd9476",
        "hair": "#27272a",
        "shirt": "#3b82f6",
        "shirt_shade": "#1d4ed8",
        "pants": "#1e293b",
        "belt": "#0f172a",
        "buckle": "#94a3b8",
        "build": "medium",
    },
}


def init_knowledge_db(db_path: str = DB_PATH) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS object_schemas (
                name TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                physics_tags TEXT NOT NULL,
                schema_json TEXT NOT NULL,
                strokes_svg TEXT NOT NULL DEFAULT '',
                updated_at REAL NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS custom_strokes (
                keyword TEXT PRIMARY KEY,
                svg_fragment TEXT NOT NULL,
                source TEXT NOT NULL,
                updated_at REAL NOT NULL
            )"""
        )
        now = time.time()
        for name, cat, phys, schema in SEED_OBJECTS:
            conn.execute(
                "INSERT OR IGNORE INTO object_schemas (name, category, physics_tags, schema_json, strokes_svg, updated_at) VALUES (?, ?, ?, ?, '', ?)",
                (name, cat, phys, json.dumps(schema), now),
            )
        conn.commit()


def learn_custom_stroke_fragment(keyword: str, svg_fragment: str, source: str = "qwen_1.5b", db_path: str = DB_PATH) -> None:
    clean_k = re.sub(r"[^a-z0-9_ ]", "", str(keyword or "").lower()).strip()[:64]
    if not clean_k or not svg_fragment or "<" not in svg_fragment:
        return
    init_knowledge_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO custom_strokes (keyword, svg_fragment, source, updated_at) VALUES (?, ?, ?, ?)",
            (clean_k, svg_fragment[:12000], source, time.time()),
        )
        conn.commit()


def get_learned_stroke_fragment(keyword: str, db_path: str = DB_PATH) -> str:
    clean_k = re.sub(r"[^a-z0-9_ ]", "", str(keyword or "").lower()).strip()[:64]
    if not clean_k or not os.path.exists(db_path):
        return ""
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT svg_fragment FROM custom_strokes WHERE keyword = ?", (clean_k,)).fetchone()
            return str(row[0]) if row else ""
    except Exception:
        return ""


def query_knowledge_for_prompt(prompt: str, db_path: str = DB_PATH) -> Dict[str, Any]:
    """Matches prompt entities/verbs against the Reality Knowledge DB."""
    init_knowledge_db(db_path)
    low = str(prompt or "").lower()
    archetype = "casual"
    if any(k in low for k in ("family guy", "peter griffin", "griffin")):
        archetype = "peter_griffin"
    elif any(k in low for k in ("simpson", "homer")):
        archetype = "homer_simpson"
    elif "doraemon" in low:
        archetype = "doraemon"
    elif any(k in low for k in ("spiderman", "spider-man", "spider man")):
        archetype = "spider_hero"
    elif any(k in low for k in ("batman", "dark knight", "gotham")):
        archetype = "dark_knight"
    elif any(k in low for k in ("chef", "cook ")) and "biryani" not in low and "biriyani" not in low:
        archetype = "chef"

    food_type = "pancakes"
    if any(k in low for k in ("donut", "doughnut")):
        food_type = "donuts"
    elif any(k in low for k in ("burger", "sandwich")):
        food_type = "burger"
    elif any(k in low for k in ("ramen", "noodle", "soup")):
        food_type = "bowl"
    elif any(k in low for k in ("pizza",)):
        food_type = "pizza"
    elif any(k in low for k in ("biryani", "biriyani", "rice", "curry")):
        food_type = "biryani"

    schema_key = "hero_action"
    if any(k in low for k in ("biryani", "biriyani")) and any(v in low for v in ("make", "making", "cook", "cooking", "prepare", "preparing", "recipe")):
        schema_key = "biryani_cooking"
    elif any(v in low for v in ("making", "cooking", "baking", "frying", "preparing")) and any(f in low for f in ("curry", "pasta", "soup", "ramen", "rice", "steak", "pizza", "egg", "omelette", "chicken", "food")):
        schema_key = "generic_cooking"
    elif any(v in low for v in ("eating", "eat", "breakfast", "dinner", "lunch", "pancake", "donut", "doughnut", "burger")) or archetype in ("peter_griffin", "homer_simpson", "doraemon"):
        schema_key = "character_eating"
    elif any(k in low for k in ("car", "supercar", "driving", "race", "racing", "drift", "highway", "bike", "motorcycle")):
        schema_key = "vehicle_chase"

    schema_obj: Dict[str, Any] = {}
    phys_tags: List[str] = []
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT physics_tags, schema_json FROM object_schemas WHERE name = ?", (schema_key,)).fetchone()
        if row:
            phys_tags = [t.strip() for t in str(row[0]).split(",") if t.strip()]
            schema_obj = json.loads(row[1])

    return {
        "schema_key": schema_key,
        "archetype_key": archetype,
        "archetype": dict(SEED_ARCHETYPES.get(archetype, SEED_ARCHETYPES["casual"])),
        "food_type": food_type,
        "physics_laws": phys_tags,
        "schema": schema_obj,
        "has_rain": any(k in low for k in ("rain", "storm", "wet", "noir", "night")),
    }


# ---------------------------------------------------------------------------
# 2. Pure Mathematical Physics & Kinematics Solvers
# ---------------------------------------------------------------------------

def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def solve_2bone_ik(
    sx: float, sy: float, tx: float, ty: float, l1: float, l2: float, bend_dir: int = 1
) -> Tuple[float, float, float, float]:
    """
    2-Bone Analytical Inverse Kinematics Solver (Law of Cosines).
    Returns exact elbow (ex, ey) and clamped hand/wrist (hx, hy) joints.
    """
    dx = tx - sx
    dy = ty - sy
    dist_raw = math.hypot(dx, dy)
    max_reach = max(4.0, (l1 + l2) * 0.992)
    min_reach = abs(l1 - l2) + 2.0
    dist = clamp(dist_raw, min_reach, max_reach)
    if dist_raw > 1e-4:
        hx = sx + (dx / dist_raw) * dist
        hy = sy + (dy / dist_raw) * dist
    else:
        hx, hy = sx + dist, sy

    cos_a = clamp((l1 * l1 + dist * dist - l2 * l2) / max(1e-5, 2.0 * l1 * dist), -1.0, 1.0)
    angle_to_target = math.atan2(hy - sy, hx - sx)
    bend_angle = math.acos(cos_a) * (1.0 if bend_dir >= 0 else -1.0)
    shoulder_angle = angle_to_target + bend_angle
    ex = sx + l1 * math.cos(shoulder_angle)
    ey = sy + l1 * math.sin(shoulder_angle)
    return ex, ey, hx, hy


def _steam_curl_paths(cx: float, base_y: float, t_sec: float, count: int = 4, height: float = 120.0, opacity: float = 0.55) -> str:
    parts: List[str] = []
    for i in range(count):
        phase = (t_sec * 0.55 + i * 0.27) % 1.0
        ox = cx + (i - (count - 1) * 0.5) * 32.0
        y0 = base_y - phase * height * 0.65
        y1 = y0 - height * 0.35
        y2 = y0 - height * 0.72
        sway = math.sin(t_sec * 3.1 + i * 1.4) * 14.0
        alpha = opacity * math.sin(phase * math.pi)
        if alpha <= 0.03:
            continue
        parts.append(
            f'<path d="M {ox:.1f} {y0:.1f} Q {ox - sway:.1f} {y1:.1f} {ox + sway * 0.8:.1f} {y2:.1f}" '
            f'fill="none" stroke="#f8fafc" stroke-width="{6.0 - phase * 2.5:.1f}" stroke-linecap="round" '
            f'opacity="{alpha:.2f}" filter="url(#softGlow)"/>'
        )
    return "\n    ".join(parts)


def _outlined_hand(hx: float, hy: float, skin: str, ink: str = "#09090b", angle: float = 0.0) -> str:
    """Anatomical cartoon/realistic hand with thumb + three articulated finger knuckles."""
    return (
        f'<g transform="translate({hx:.1f} {hy:.1f}) rotate({angle:.1f})">'
        f'<ellipse cx="0" cy="0" rx="12" ry="10" fill="{skin}" stroke="{ink}" stroke-width="2.1"/>'
        f'<ellipse cx="-7" cy="-8" rx="5.5" ry="4" transform="rotate(-35 -7 -8)" fill="{skin}" stroke="{ink}" stroke-width="1.8"/>'
        f'<ellipse cx="10" cy="-4" rx="5" ry="3.2" fill="{skin}" stroke="{ink}" stroke-width="1.7"/>'
        f'<ellipse cx="11" cy="1" rx="5" ry="3.2" fill="{skin}" stroke="{ink}" stroke-width="1.7"/>'
        f'<ellipse cx="9" cy="6" rx="4.5" ry="3" fill="{skin}" stroke="{ink}" stroke-width="1.7"/>'
        f'</g>'
    )


def _outlined_limb(d_path: str, fill_col: str, width: float, ink_col: str = "#09090b") -> str:
    """Draws an anatomically clean capsule limb with crisp outer ink outline (never a center stripe)."""
    return (
        f'<path d="{d_path}" fill="none" stroke="{ink_col}" stroke-width="{width + 4.5:.1f}" stroke-linecap="round" stroke-linejoin="round"/>\n    '
        f'<path d="{d_path}" fill="none" stroke="{fill_col}" stroke-width="{width:.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def _gas_flame_paths(cx: float, cy: float, width: float, t_sec: float, intensity: float = 1.0) -> str:
    n_tongues = 7
    parts: List[str] = []
    for i in range(n_tongues):
        frac = (i / max(1, n_tongues - 1)) - 0.5
        fx = cx + frac * width
        h_outer = (22.0 + 9.0 * math.sin(t_sec * 16.0 + i * 1.9)) * intensity
        h_inner = h_outer * 0.58
        lean = math.sin(t_sec * 11.0 + i * 2.1) * 4.5
        parts.append(
            f'<path d="M {fx - 10:.1f} {cy:.1f} Q {fx - 4 + lean:.1f} {cy - h_outer:.1f} {fx + lean:.1f} {cy - h_outer - 4:.1f} '
            f'Q {fx + 5 + lean:.1f} {cy - h_outer * 0.6:.1f} {fx + 10:.1f} {cy:.1f} Z" fill="#f97316" opacity="{0.82 * intensity:.2f}"/>'
        )
        parts.append(
            f'<path d="M {fx - 6:.1f} {cy:.1f} Q {fx + lean * 0.5:.1f} {cy - h_inner:.1f} {fx + 6:.1f} {cy:.1f} Z" fill="#38bdf8" opacity="{0.92 * intensity:.2f}"/>'
        )
    return "\n    ".join(parts)


# ---------------------------------------------------------------------------
# 3. High-Craft Volumetric Vector Scene Renderers (Per Frame at Timestamp t)
# ---------------------------------------------------------------------------

def _shared_defs(pal: Dict[str, Any], w: int, h: int) -> str:
    bg0, bg1, bg2 = pal["bg"]
    ac0, ac1 = pal["accent"]
    return f'''<defs>
    <linearGradient id="skyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg0}"/>
      <stop offset="55%" stop-color="{bg1}"/>
      <stop offset="100%" stop-color="{bg2}"/>
    </linearGradient>
    <radialGradient id="accentOrb" cx="50%" cy="42%" r="55%">
      <stop offset="0%" stop-color="{ac1}" stop-opacity="0.72"/>
      <stop offset="55%" stop-color="{ac0}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{bg1}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="copperGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#7c2d12"/>
      <stop offset="28%" stop-color="#ea580c"/>
      <stop offset="48%" stop-color="#fdba74"/>
      <stop offset="76%" stop-color="#c2410c"/>
      <stop offset="100%" stop-color="#431407"/>
    </linearGradient>
    <linearGradient id="steelGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#475569"/>
      <stop offset="35%" stop-color="#e2e8f0"/>
      <stop offset="65%" stop-color="#94a3b8"/>
      <stop offset="100%" stop-color="#334155"/>
    </linearGradient>
    <linearGradient id="woodTable" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#92400e"/>
      <stop offset="30%" stop-color="#78350f"/>
      <stop offset="100%" stop-color="#451a03"/>
    </linearGradient>
    <linearGradient id="pancakeGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#fbbf24"/>
      <stop offset="55%" stop-color="#d97706"/>
      <stop offset="100%" stop-color="#92400e"/>
    </linearGradient>
    <linearGradient id="syrupGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#f59e0b"/>
      <stop offset="100%" stop-color="#78350f"/>
    </linearGradient>
    <linearGradient id="plateGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="65%" stop-color="#e2e8f0"/>
      <stop offset="100%" stop-color="#94a3b8"/>
    </linearGradient>
    <linearGradient id="counterGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#334155"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <linearGradient id="saffronRiceGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#fde047"/>
      <stop offset="45%" stop-color="#f59e0b"/>
      <stop offset="100%" stop-color="#fef3c7"/>
    </linearGradient>
    <linearGradient id="carBodyGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{ac1}"/>
      <stop offset="50%" stop-color="{ac0}"/>
      <stop offset="100%" stop-color="#18181b"/>
    </linearGradient>
    <linearGradient id="glassCard" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#09090b" stop-opacity="0.65"/>
    </linearGradient>
    <linearGradient id="studioBeam" x1="50%" y1="0%" x2="50%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="rimHighlight" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.45"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0.32"/>
    </linearGradient>
    <filter id="softGlow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="10" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <pattern id="dotGrid" width="28" height="28" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1.1" fill="#ffffff" opacity="0.05"/>
    </pattern>
  </defs>'''


def _wrap_svg(
    w: int, h: int, pal: Dict[str, Any], body_svg: str, title: str = "", subtitle: str = "",
    show_card: bool = False, tune_params: Optional[Dict[str, Any]] = None,
) -> str:
    ac1 = pal["accent"][1]
    tp = tune_params or {}
    cam_scale = float(tp.get("scale", 1.0))
    cam_yoff = float(tp.get("y_offset", 0.0))
    rim_op = clamp(float(tp.get("rim_light", 0.42)), 0.15, 0.88)
    cx_w, cy_h = w * 0.5, h * 0.52
    cam_tf = (
        f' transform="translate({cx_w:.1f} {cy_h:.1f}) scale({cam_scale:.3f}) translate({-cx_w:.1f} {-cy_h + cam_yoff:.1f})"'
        if (abs(cam_scale - 1.0) > 0.005 or abs(cam_yoff) > 0.5) else ""
    )
    beam_svg = (
        f'<polygon points="{w*0.26:.1f},0 {w*0.74:.1f},0 {w*0.92:.1f},{h*0.82:.1f} {w*0.08:.1f},{h*0.82:.1f}" '
        f'fill="url(#studioBeam)" opacity="{rim_op * 0.52:.2f}" style="pointer-events:none;"/>'
    )
    card_svg = ""
    if show_card and (title or subtitle):
        cw = w - 84
        ch = 152 if h >= w else 128
        cx, cy = 42, h - ch - 44
        card_svg = f'''
  <g id="typography">
    <rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="18" fill="url(#glassCard)" stroke="rgba(255,255,255,0.22)" stroke-width="1.5"/>
    <text x="{cx + 26}" y="{cy + 40}" font-family="Inter, -apple-system, sans-serif" font-size="12" font-weight="700" letter-spacing="2" fill="{ac1}">REALITY ANIMATION</text>
    <text x="{cx + 26}" y="{cy + 82}" font-family="Inter, -apple-system, sans-serif" font-size="30" font-weight="800" fill="#fafafa">{html.escape(title[:34])}</text>
    <text x="{cx + 26}" y="{cy + 114}" font-family="Inter, -apple-system, sans-serif" font-size="16" fill="#d4d4d8">{html.escape(subtitle[:56])}</text>
  </g>'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  {_shared_defs(pal, w, h)}
  <g id="backdrop">
    <rect width="{w}" height="{h}" fill="url(#skyGrad)"/>
    <rect width="{w}" height="{h}" fill="url(#dotGrid)"/>
    <circle cx="{w*0.5:.1f}" cy="{h*0.42:.1f}" r="{min(w,h)*0.42:.1f}" fill="url(#accentOrb)" opacity="{min(0.85, 0.38 + rim_op*0.45):.2f}" filter="url(#softGlow)"/>
    {beam_svg}
  </g>
  <g id="stage-camera"{cam_tf}>
  {body_svg}
  </g>
  {card_svg}
</svg>'''


def render_culinary_frame(
    w: int, h: int, pal: Dict[str, Any], t_sec: float, total_dur: float, food_type: str = "biryani",
    show_card: bool = False, title: str = "", tune_params: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Frame-by-frame Reality Cooking & Culinary Physics Animation:
      - Beat 1 (0.00..0.32): Gas burner ignites + marinated chicken & golden spices drop cleanly into copper handi under gravity.
      - Beat 2 (0.32..0.68): Ladle stirs along 3D elliptical orbit inside steaming pot + copper dum lid seals heat with rising vapor.
      - Beat 3 (0.68..1.00): Lid reveals aromatic layered saffron basmati biryani plate + mint + raita with curling steam.
    """
    p = clamp(t_sec / max(1.0, total_dur), 0.0, 1.0)
    cx = w * 0.5
    counter_y = h * 0.70
    pot_cx = cx
    pot_cy = counter_y - 68
    pot_w = min(w * 0.48, 340.0)
    pot_rx = pot_w * 0.5
    pot_h = 148.0
    ink = "#18181b"

    # Stage: kitchen wall tile lines + counter
    stage = [
        f'<rect x="0" y="{counter_y:.1f}" width="{w}" height="{h - counter_y:.1f}" fill="url(#counterGrad)" stroke="rgba(255,255,255,0.14)" stroke-width="2"/>',
        f'<rect x="{pot_cx - pot_rx*1.18:.1f}" y="{counter_y - 14:.1f}" width="{pot_rx*2.36:.1f}" height="22" rx="6" fill="#0f172a" stroke="#475569" stroke-width="2"/>',
        f'<ellipse cx="{pot_cx:.1f}" cy="{counter_y + 12:.1f}" rx="{pot_rx*1.05:.1f}" ry="16" fill="#020617" opacity="0.62" filter="url(#softGlow)"/>',
    ]

    # Beat 3 transition: cross-blend from cooking pot to plated steaming Biryani dish
    plate_reveal = smoothstep(0.68, 0.80, p)
    pot_opacity = 1.0 - plate_reveal

    pot_layer: List[str] = []
    if pot_opacity > 0.02:
        flame_intensity = 0.72 + 0.28 * smoothstep(0.05, 0.25, p)
        pot_layer.append(f'<g opacity="{pot_opacity:.2f}">')

        # Pot back interior + handles
        pot_layer.append(f'<ellipse cx="{pot_cx - pot_rx - 14:.1f}" cy="{pot_cy - 32:.1f}" rx="18" ry="12" fill="none" stroke="#ea580c" stroke-width="6"/>')
        pot_layer.append(f'<ellipse cx="{pot_cx + pot_rx + 14:.1f}" cy="{pot_cy - 32:.1f}" rx="18" ry="12" fill="none" stroke="#ea580c" stroke-width="6"/>')
        pot_layer.append(f'<ellipse cx="{pot_cx:.1f}" cy="{pot_cy - 68:.1f}" rx="{pot_rx:.1f}" ry="28" fill="#291206" stroke="#fdba74" stroke-width="2.5"/>')

        # Falling spices & marinated chicken pieces into pot (0.0..0.34)
        fill_level = smoothstep(0.05, 0.34, p)
        if p < 0.38:
            bowl_tilt = -32.0 * math.sin(smoothstep(0.02, 0.32, p) * math.pi)
            bx, by = pot_cx - 110, pot_cy - 220
            pot_layer.append(
                f'<g transform="translate({bx:.1f} {by:.1f}) rotate({bowl_tilt:.1f})">'
                f'<path d="M -52 0 Q 0 58 52 0 Z" fill="url(#steelGrad)" stroke="{ink}" stroke-width="2.2"/>'
                f'<ellipse cx="0" cy="0" rx="52" ry="13" fill="#b45309" stroke="{ink}" stroke-width="2"/>'
                f'</g>'
            )
            for idx in range(12):
                cycle = ((p * 3.8 + idx * 0.09) % 1.0)
                if p > 0.31 and cycle < 0.3:
                    continue
                gx = pot_cx - 55 + (idx % 5) * 26 + math.sin(idx * 2.1) * 10
                gy = (pot_cy - 195) + 0.5 * 360.0 * (cycle ** 2)
                if gy < pot_cy - 56:
                    col = ["#dc2626", "#f59e0b", "#b45309", "#facc15"][idx % 4]
                    r_sz = 9 if idx % 3 == 0 else 5
                    pot_layer.append(f'<circle cx="{gx:.1f}" cy="{gy:.1f}" r="{r_sz}" fill="{col}" stroke="{ink}" stroke-width="1.2"/>')

        # Rising saffron rice & chicken mound inside pot
        rice_y = pot_cy - 56 - fill_level * 12
        pot_layer.append(f'<ellipse cx="{pot_cx:.1f}" cy="{rice_y:.1f}" rx="{pot_rx*0.92:.1f}" ry="22" fill="url(#saffronRiceGrad)"/>')
        for j in range(10):
            ang = t_sec * (1.8 if 0.30 <= p <= 0.58 else 0.25) + j * 0.63
            rx_j = pot_cx + math.cos(ang) * (pot_rx * (0.25 + (j % 3) * 0.22))
            ry_j = rice_y + math.sin(ang) * 11.0
            pot_layer.append(f'<ellipse cx="{rx_j:.1f}" cy="{ry_j:.1f}" rx="14" ry="7" fill="{"#9a3412" if j % 2 == 0 else "#fef08a"}" stroke="{ink}" stroke-width="1.1"/>')

        # Ladle orbital stirring (0.26..0.55)
        if 0.24 <= p <= 0.57:
            stir_ang = t_sec * 4.5
            lx = pot_cx + math.cos(stir_ang) * (pot_rx * 0.52)
            ly = pot_cy - 68 + math.sin(stir_ang) * 14.0
            top_x = pot_cx + math.cos(stir_ang) * 42.0 + 48.0
            top_y = pot_cy - 210.0 + math.sin(stir_ang) * 10.0
            pot_layer.append(
                f'<line x1="{lx:.1f}" y1="{ly:.1f}" x2="{top_x:.1f}" y2="{top_y:.1f}" stroke="url(#steelGrad)" stroke-width="10" stroke-linecap="round"/>'
                f'<line x1="{lx:.1f}" y1="{ly:.1f}" x2="{top_x:.1f}" y2="{top_y:.1f}" stroke="{ink}" stroke-width="1.5" stroke-linecap="round"/>'
            )

        # Copper pot front wall (clips bottom of ingredients/ladle cleanly!)
        pot_layer.append(
            f'<path d="M {pot_cx - pot_rx:.1f} {pot_cy - 68:.1f} '
            f'Q {pot_cx - pot_rx*1.12:.1f} {pot_cy + 16:.1f} {pot_cx - pot_rx*0.84:.1f} {pot_cy + 58:.1f} '
            f'Q {pot_cx:.1f} {pot_cy + 88:.1f} {pot_cx + pot_rx*0.84:.1f} {pot_cy + 58:.1f} '
            f'Q {pot_cx + pot_rx*1.12:.1f} {pot_cy + 16:.1f} {pot_cx + pot_rx:.1f} {pot_cy - 68:.1f} '
            f'Q {pot_cx:.1f} {pot_cy - 38:.1f} {pot_cx - pot_rx:.1f} {pot_cy - 68:.1f} Z" '
            f'fill="url(#copperGrad)" stroke="{ink}" stroke-width="2.4"/>'
        )
        # Gas flames visibly licking bottom curve of the copper pot above stove grate!
        pot_layer.append(_gas_flame_paths(pot_cx, counter_y - 4, pot_rx * 1.32, t_sec, intensity=flame_intensity))
        # Specular shine strip on copper pot
        pot_layer.append(
            f'<path d="M {pot_cx - pot_rx*0.42:.1f} {pot_cy - 44:.1f} Q {pot_cx - pot_rx*0.45:.1f} {pot_cy + 18:.1f} {pot_cx - pot_rx*0.32:.1f} {pot_cy + 56:.1f}" '
            f'fill="none" stroke="#ffedd5" stroke-width="8" stroke-linecap="round" opacity="0.45"/>'
        )

        # Copper Dum Lid descends (0.48..0.67) and gently rattles from steam pressure
        lid_seal = smoothstep(0.46, 0.56, p) * (1.0 - smoothstep(0.64, 0.72, p))
        if lid_seal > 0.01:
            lid_y = (pot_cy - 72.0) - (1.0 - lid_seal) * 165.0 + math.sin(t_sec * 18.0) * 1.5 * lid_seal
            pot_layer.append(
                f'<ellipse cx="{pot_cx:.1f}" cy="{lid_y:.1f}" rx="{pot_rx*1.02:.1f}" ry="24" fill="url(#copperGrad)" stroke="{ink}" stroke-width="2.2"/>'
                f'<ellipse cx="{pot_cx:.1f}" cy="{lid_y - 20:.1f}" rx="18" ry="11" fill="#fdba74" stroke="{ink}" stroke-width="2"/>'
            )

        pot_layer.append(_steam_curl_paths(pot_cx, pot_cy - 88, t_sec, count=5, height=145.0, opacity=0.62))
        pot_layer.append("</g>")

    # Plated Final Steaming Chicken Biryani Dish (0.68..1.00)
    plated_layer: List[str] = []
    if plate_reveal > 0.01:
        pl_w = min(w * 0.62, 410.0)
        pl_rx = pl_w * 0.5
        pl_y = counter_y - 36
        plated_layer.append(f'<g opacity="{plate_reveal:.2f}" transform="translate(0 {(1.0 - plate_reveal)*26:.1f})">')
        # Serving plate
        plated_layer.append(f'<ellipse cx="{cx:.1f}" cy="{pl_y + 10:.1f}" rx="{pl_rx*1.04:.1f}" ry="58" fill="#020617" opacity="0.45"/>')
        plated_layer.append(f'<ellipse cx="{cx:.1f}" cy="{pl_y:.1f}" rx="{pl_rx:.1f}" ry="56" fill="url(#plateGrad)" stroke="{ink}" stroke-width="2.5"/>')
        plated_layer.append(f'<ellipse cx="{cx:.1f}" cy="{pl_y - 2:.1f}" rx="{pl_rx*0.84:.1f}" ry="42" fill="#e2e8f0" stroke="#cbd5e1" stroke-width="1.5"/>')
        # Layered saffron + white basmati rice mound
        plated_layer.append(
            f'<path d="M {cx - pl_rx*0.76:.1f} {pl_y - 4:.1f} Q {cx - pl_rx*0.55:.1f} {pl_y - 128:.1f} {cx:.1f} {pl_y - 134:.1f} '
            f'Q {cx + pl_rx*0.55:.1f} {pl_y - 128:.1f} {cx + pl_rx*0.76:.1f} {pl_y - 4:.1f} Q {cx:.1f} {pl_y + 34:.1f} {cx - pl_rx*0.76:.1f} {pl_y - 4:.1f} Z" '
            f'fill="url(#saffronRiceGrad)" stroke="{ink}" stroke-width="2"/>'
        )
        # Individual crisp rice grain clusters + roasted chicken pieces + fresh mint leaves
        for gi in range(22):
            ang = gi * 2.39
            rad = (gi / 22.0) * (pl_rx * 0.56)
            gx = cx + math.cos(ang) * rad
            gy = pl_y - 46 + math.sin(ang) * (rad * 0.52)
            rcol = "#fffbeb" if gi % 3 == 0 else ("#f97316" if gi % 3 == 1 else "#facc15")
            plated_layer.append(f'<ellipse cx="{gx:.1f}" cy="{gy:.1f}" rx="8" ry="3.2" transform="rotate({(gi*37)%180} {gx:.1f} {gy:.1f})" fill="{rcol}" opacity="0.9"/>')
        for cx_off, cy_off, rot in [(-54, -44, -22), (48, -50, 18), (4, -22, 6)]:
            plated_layer.append(
                f'<g transform="translate({cx + cx_off:.1f} {pl_y + cy_off:.1f}) rotate({rot})">'
                f'<ellipse cx="0" cy="0" rx="28" ry="16" fill="#9a3412" stroke="{ink}" stroke-width="2"/>'
                f'<ellipse cx="-6" cy="-4" rx="14" ry="7" fill="#ea580c" opacity="0.7"/>'
                f'</g>'
            )
        # Mint sprig garnish on peak + Raita bowl beside plate
        plated_layer.append(
            f'<ellipse cx="{cx - 10:.1f}" cy="{pl_y - 126:.1f}" rx="14" ry="7" transform="rotate(-24 {cx - 10:.1f} {pl_y - 126:.1f})" fill="#16a34a" stroke="{ink}" stroke-width="1.6"/>'
            f'<ellipse cx="{cx + 12:.1f}" cy="{pl_y - 126:.1f}" rx="14" ry="7" transform="rotate(22 {cx + 12:.1f} {pl_y - 126:.1f})" fill="#22c55e" stroke="{ink}" stroke-width="1.6"/>'
        )
        rb_x = min(w - 75.0, cx + pl_rx * 0.88)
        rb_y = pl_y + 28
        plated_layer.append(
            f'<ellipse cx="{rb_x:.1f}" cy="{rb_y:.1f}" rx="48" ry="22" fill="url(#steelGrad)" stroke="{ink}" stroke-width="2"/>'
            f'<ellipse cx="{rb_x:.1f}" cy="{rb_y - 4:.1f}" rx="39" ry="15" fill="#f8fafc"/>'
            f'<circle cx="{rb_x - 8:.1f}" cy="{rb_y - 5:.1f}" r="3" fill="#16a34a"/>'
            f'<circle cx="{rb_x + 9:.1f}" cy="{rb_y - 2:.1f}" r="2.5" fill="#16a34a"/>'
        )
        plated_layer.append(_steam_curl_paths(cx, pl_y - 134, t_sec, count=5, height=130.0, opacity=0.6))
        plated_layer.append("</g>")

    title_str = title or f"Making {food_type.title()}"
    return _wrap_svg(w, h, pal, "\n  ".join(stage + pot_layer + plated_layer), title=title_str, subtitle="Step 1 Prep -> Step 2 Dum Simmer -> Step 3 Plated", show_card=show_card, tune_params=tune_params)


def render_character_dining_frame(
    w: int, h: int, pal: Dict[str, Any], t_sec: float, total_dur: float,
    archetype: Dict[str, Any], food_type: str = "pancakes", show_card: bool = False, title: str = "",
    tune_params: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Frame-by-frame Articulated 2-Bone IK Character Eating Animation:
      - Upper body breaths naturally + head tilts subtly during bite & chew.
      - Analytical 2-Bone IK drives shoulder -> elbow -> wrist -> fork between table food and open mouth!
      - Eyes blink & track the fork tip; mouth opens for the bite & chews smoothly.
      - Stack of golden pancakes loses layers per bite while butter melts & syrup streams!
    """
    p = clamp(t_sec / max(1.0, total_dur), 0.0, 1.0)
    cx = w * 0.5
    table_y = h * 0.67
    ink = "#09090b"

    # Eat cycle (~2.6s per full reach->pierce->lift->bite->chew cycle)
    cycle_len = 2.6
    c_num = int(t_sec // cycle_len)
    c_phase = (t_sec % cycle_len) / cycle_len

    # Fork target along cycle: 0..0.28 down on pancakes -> 0.28..0.52 lift to mouth -> 0.52..0.72 bite & pull out -> 0.72..1.0 rest
    plate_x, plate_y = cx + 18.0, table_y + 18.0
    mouth_x, mouth_y = cx + 6.0, table_y - 168.0
    rest_x, rest_y = cx + 96.0, table_y - 36.0

    breath = math.sin(t_sec * 2.4) * 3.5
    head_nod = 0.0
    mouth_open = 0.0
    has_bite_on_fork = False

    if c_phase < 0.25:
        u = smoothstep(0.0, 0.25, c_phase)
        fx = rest_x + (plate_x - rest_x) * u
        fy = rest_y + (plate_y - 26.0 - rest_y) * u
    elif c_phase < 0.50:
        u = smoothstep(0.25, 0.50, c_phase)
        fx = plate_x + (mouth_x - plate_x) * u
        fy = (plate_y - 26.0) + (mouth_y - (plate_y - 26.0)) * u - math.sin(u * math.pi) * 28.0
        has_bite_on_fork = True
        head_nod = 6.0 * smoothstep(0.38, 0.50, c_phase)
        mouth_open = smoothstep(0.36, 0.50, c_phase)
    elif c_phase < 0.72:
        u = smoothstep(0.50, 0.72, c_phase)
        fx = mouth_x + (rest_x - mouth_x) * u
        fy = mouth_y + (rest_y - mouth_y) * u
        head_nod = 6.0 * (1.0 - u) + math.sin((c_phase - 0.55) * 38.0) * 2.5
        mouth_open = 0.35 + 0.35 * abs(math.sin((c_phase - 0.52) * 32.0))
    else:
        fx, fy = rest_x, rest_y
        mouth_open = 0.15 * abs(math.sin(t_sec * 9.0))

    # Stack depletion per completed cycle (loops cleanly every 4 cycles)
    bites_taken = c_num % 4
    pancake_layers = max(1, 4 - bites_taken)

    # Solve 2-Bone IK for Right Arm holding Fork (elbow bends cleanly downward & outward, away from face)
    r_sh_x, r_sh_y = cx + 72.0, table_y - 116.0 + breath * 0.6
    ex, ey, hx, hy = solve_2bone_ik(r_sh_x, r_sh_y, fx, fy, 76.0, 72.0, bend_dir=-1)

    # Left arm resting calmly on table edge
    l_sh_x, l_sh_y = cx - 72.0, table_y - 116.0 + breath * 0.6
    lex, ley, lhx, lhy = solve_2bone_ik(l_sh_x, l_sh_y, cx - 86.0, table_y - 6.0, 72.0, 64.0, bend_dir=1)

    # Eye blink every 2.7s + pupil look at fork
    blink_t = t_sec % 2.7
    eye_sy = 0.12 if (2.52 <= blink_t <= 2.66) else 1.0
    look_dx = clamp((fx - cx) * 0.035, -4.5, 4.5)
    look_dy = clamp((fy - (table_y - 208.0)) * 0.025, -3.5, 3.5)

    # Character layers (behind table!)
    skin = archetype["skin"]
    skin_s = archetype["skin_shade"]
    shirt = archetype["shirt"]
    shirt_s = archetype["shirt_shade"]
    hair = archetype["hair"]
    is_round = archetype.get("build", "round") == "round"
    torso_rx = 88.0 if is_round else 68.0

    char_svg: List[str] = [
        f'<ellipse cx="{cx:.1f}" cy="{table_y - 8:.1f}" rx="{torso_rx*1.15:.1f}" ry="18" fill="#09090b" opacity="0.32" filter="url(#softGlow)"/>',
        # Torso & Collar
        f'<g id="char-torso" transform="translate(0 {breath:.1f})">',
        f'<ellipse cx="{cx:.1f}" cy="{table_y - 42:.1f}" rx="{torso_rx:.1f}" ry="102" fill="{shirt}" stroke="{ink}" stroke-width="2.6"/>',
        f'<path d="M {cx - torso_rx*0.85:.1f} {table_y - 38:.1f} Q {cx:.1f} {table_y + 40:.1f} {cx + torso_rx*0.85:.1f} {table_y - 38:.1f}" fill="{shirt_s}" opacity="0.35"/>',
        # Collar V & buttons
        f'<path d="M {cx - 30:.1f} {table_y - 134:.1f} L {cx:.1f} {table_y - 110:.1f} L {cx + 30:.1f} {table_y - 134:.1f}" fill="none" stroke="{ink}" stroke-width="2.4" stroke-linejoin="round"/>',
        f'<line x1="{cx:.1f}" y1="{table_y - 110:.1f}" x2="{cx:.1f}" y2="{table_y - 10:.1f}" stroke="{ink}" stroke-width="2"/>',
        f'<circle cx="{cx + 6:.1f}" cy="{table_y - 86:.1f}" r="2.8" fill="{ink}"/>',
        f'<circle cx="{cx + 6:.1f}" cy="{table_y - 54:.1f}" r="2.8" fill="{ink}"/>',
        '</g>',
        # Left arm behind/on table
        _outlined_limb(f"M {l_sh_x:.1f} {l_sh_y:.1f} L {lex:.1f} {ley:.1f} L {lhx:.1f} {lhy:.1f}", shirt, 24.0, ink),
        _outlined_hand(lhx, lhy, skin, ink, angle=18.0),
        # Head rig with nod/chew tilt + realistic ears & parted dome hair
        f'<g id="char-head" transform="translate(0 {breath * 0.7:.1f}) rotate({head_nod:.1f} {cx:.1f} {table_y - 148:.1f})">',
        f'<ellipse cx="{cx - 56:.1f}" cy="{table_y - 202:.1f}" rx="10" ry="15" fill="{skin_s}" stroke="{ink}" stroke-width="2.2"/>',
        f'<ellipse cx="{cx + 56:.1f}" cy="{table_y - 202:.1f}" rx="10" ry="15" fill="{skin_s}" stroke="{ink}" stroke-width="2.2"/>',
        f'<ellipse cx="{cx:.1f}" cy="{table_y - 202:.1f}" rx="56" ry="64" fill="{skin}" stroke="{ink}" stroke-width="2.6"/>',
        f'<ellipse cx="{cx:.1f}" cy="{table_y - 202:.1f}" rx="56" ry="64" fill="url(#rimHighlight)" opacity="0.28"/>',
        # Full parted brown swoop hair dome (replaces thin top strip)
        f'<path d="M {cx - 55:.1f} {table_y - 216:.1f} C {cx - 60:.1f} {table_y - 282:.1f} {cx + 60:.1f} {table_y - 282:.1f} {cx + 55:.1f} {table_y - 216:.1f} '
        f'Q {cx + 24:.1f} {table_y - 246:.1f} {cx:.1f} {table_y - 236:.1f} Q {cx - 24:.1f} {table_y - 246:.1f} {cx - 55:.1f} {table_y - 216:.1f} Z" '
        f'fill="{hair}" stroke="{ink}" stroke-width="2.2"/>',
    ]

    if archetype.get("chef_hat"):
        char_svg.append(
            f'<path d="M {cx - 42:.1f} {table_y - 246:.1f} C {cx - 64:.1f} {table_y - 315:.1f} {cx + 64:.1f} {table_y - 315:.1f} {cx + 42:.1f} {table_y - 246:.1f} Z" fill="#ffffff" stroke="{ink}" stroke-width="2.4"/>'
        )
    if archetype.get("cleft_chin"):
        # Iconic twin-ball chin contour + nose
        char_svg.append(
            f'<path d="M {cx - 18:.1f} {table_y - 150:.1f} Q {cx - 8:.1f} {table_y - 134:.1f} {cx:.1f} {table_y - 146:.1f} Q {cx + 8:.1f} {table_y - 134:.1f} {cx + 18:.1f} {table_y - 150:.1f}" fill="{skin}" stroke="{ink}" stroke-width="2.2"/>'
        )
    if archetype.get("red_nose"):
        char_svg.append(f'<circle cx="{cx + 2:.1f}" cy="{table_y - 196:.1f}" r="11" fill="#dc2626" stroke="{ink}" stroke-width="2"/>')

    # Eyes + glasses + animated blinking & pupil fork tracking
    e_y = table_y - 214.0
    for ex_off in (-16.0, 22.0):
        ex_c = cx + ex_off
        char_svg.append(
            f'<g transform="translate({ex_c:.1f} {e_y:.1f}) scale(1 {eye_sy:.2f})">'
            f'<circle cx="0" cy="0" r="14" fill="#ffffff" stroke="{ink}" stroke-width="2.2"/>'
            f'<circle cx="{look_dx:.1f}" cy="{look_dy:.1f}" r="4.5" fill="{ink}"/>'
            f'<circle cx="{look_dx - 1.5:.1f}" cy="{look_dy - 1.5:.1f}" r="1.4" fill="#ffffff"/>'
            f'</g>'
        )
    if archetype.get("glasses"):
        char_svg.append(f'<line x1="{cx - 2:.1f}" y1="{e_y:.1f}" x2="{cx + 8:.1f}" y2="{e_y:.1f}" stroke="{ink}" stroke-width="2.4"/>')
    if not archetype.get("red_nose"):
        char_svg.append(f'<ellipse cx="{cx + 4:.1f}" cy="{table_y - 196:.1f}" rx="9" ry="7" fill="{skin}" stroke="{ink}" stroke-width="2.1"/>')

    # Animated mouth (closed -> wide oval open -> chewing squish)
    m_h = 3.0 + mouth_open * 16.0
    char_svg.append(
        f'<ellipse cx="{mouth_x:.1f}" cy="{mouth_y:.1f}" rx="{16.0 - mouth_open*2:.1f}" ry="{m_h:.1f}" fill="{"#7f1d1d" if mouth_open > 0.25 else skin_s}" stroke="{ink}" stroke-width="2.2"/>'
    )
    if mouth_open > 0.35:
        char_svg.append(f'<ellipse cx="{mouth_x:.1f}" cy="{mouth_y + m_h*0.45:.1f}" rx="9" ry="{m_h*0.35:.1f}" fill="#fb7185"/>')
    char_svg.append("</g>")

    # Table surface (clean perspective foreground!)
    table_svg = [
        f'<rect x="0" y="{table_y:.1f}" width="{w}" height="{h - table_y:.1f}" fill="url(#woodTable)" stroke="{ink}" stroke-width="2.5"/>',
        f'<line x1="0" y1="{table_y + 2:.1f}" x2="{w}" y2="{table_y + 2:.1f}" stroke="#fbbf24" stroke-width="2" opacity="0.28"/>',
        # Plate & shadow on table
        f'<ellipse cx="{plate_x:.1f}" cy="{plate_y + 12:.1f}" rx="126" ry="34" fill="#09090b" opacity="0.38" filter="url(#softGlow)"/>',
        f'<ellipse cx="{plate_x:.1f}" cy="{plate_y:.1f}" rx="120" ry="32" fill="url(#plateGrad)" stroke="{ink}" stroke-width="2.4"/>',
        f'<ellipse cx="{plate_x:.1f}" cy="{plate_y - 2:.1f}" rx="92" ry="22" fill="#e2e8f0" stroke="#94a3b8" stroke-width="1.2"/>',
    ]

    # Stack of Golden Pancakes (drops dynamically from 4 -> 1 as bites are taken!) + Melting Butter & Dripping Syrup
    melt = smoothstep(0.0, 0.9, (t_sec % (cycle_len * 4)) / (cycle_len * 4))
    for li in range(pancake_layers):
        py_disc = plate_y - 4.0 - li * 16.0
        prx = 76.0 - li * 2.5
        table_svg.append(f'<ellipse cx="{plate_x:.1f}" cy="{py_disc:.1f}" rx="{prx:.1f}" ry="20" fill="url(#pancakeGrad)" stroke="{ink}" stroke-width="2"/>')
        table_svg.append(f'<ellipse cx="{plate_x:.1f}" cy="{py_disc - 4:.1f}" rx="{prx*0.92:.1f}" ry="16" fill="#fbbf24" opacity="0.55"/>')

    top_y = plate_y - 4.0 - (pancake_layers - 1) * 16.0 - 10.0
    # Maple syrup gloss pool + drips
    table_svg.append(
        f'<path d="M {plate_x - 44:.1f} {top_y + 4:.1f} Q {plate_x:.1f} {top_y - 8:.1f} {plate_x + 44:.1f} {top_y + 4:.1f} '
        f'Q {plate_x + 56:.1f} {top_y + 18 + melt*14:.1f} {plate_x + 32:.1f} {top_y + 22 + melt*10:.1f} '
        f'Q {plate_x:.1f} {top_y + 14:.1f} {plate_x - 28:.1f} {top_y + 24 + melt*12:.1f} Z" '
        f'fill="url(#syrupGrad)" opacity="0.88" stroke="#451a03" stroke-width="1.2"/>'
    )
    # Melting butter cube
    bh = max(4.0, 14.0 - melt * 7.0)
    bw = 26.0 + melt * 12.0
    table_svg.append(f'<rect x="{plate_x - bw*0.5:.1f}" y="{top_y - bh + 2:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="#fef08a" stroke="{ink}" stroke-width="1.5"/>')

    # Foreground Right 2-Bone IK Arm + Stainless Fork + Pancake Bite
    arm_angle = math.degrees(math.atan2(mouth_y - hy if c_phase < 0.55 else (plate_y - hy), (mouth_x - hx if c_phase < 0.55 else (plate_x - hx))))
    fork_svg = [
        _outlined_limb(f"M {r_sh_x:.1f} {r_sh_y:.1f} L {ex:.1f} {ey:.1f}", shirt, 24.0, ink),
        _outlined_limb(f"M {ex:.1f} {ey:.1f} L {hx:.1f} {hy:.1f}", skin, 20.0, ink),
        # Fork held cleanly at wrist (hx, hy) pointing directly toward plate or mouth
        f'<g transform="translate({hx:.1f} {hy:.1f}) rotate({arm_angle:.1f})">',
        f'<line x1="0" y1="0" x2="36" y2="0" stroke="url(#steelGrad)" stroke-width="5" stroke-linecap="round"/>',
        f'<line x1="36" y1="-4" x2="48" y2="-4" stroke="#e2e8f0" stroke-width="2.1" stroke-linecap="round"/>',
        f'<line x1="36" y1="0" x2="49" y2="0" stroke="#e2e8f0" stroke-width="2.1" stroke-linecap="round"/>',
        f'<line x1="36" y1="4" x2="48" y2="4" stroke="#e2e8f0" stroke-width="2.1" stroke-linecap="round"/>',
        f'<circle cx="47" cy="0" r="{9 if has_bite_on_fork else 0}" fill="#fbbf24" stroke="{ink}" stroke-width="1.5"/>',
        '</g>',
        _outlined_hand(hx, hy, skin, ink, angle=arm_angle),
        _steam_curl_paths(plate_x, top_y - 12, t_sec, count=3, height=90.0, opacity=0.48),
    ]

    title_str = title or f"{archetype['label']} Eating {food_type.title()}"
    return _wrap_svg(w, h, pal, "\n  ".join(char_svg + table_svg + fork_svg), title=title_str, subtitle="2-Bone IK Fork Motion • Jaw Chew • Melting Butter", show_card=show_card, tune_params=tune_params)


def render_open_world_action_frame(
    w: int, h: int, pal: Dict[str, Any], t_sec: float, total_dur: float,
    info: Dict[str, Any], prompt: str, show_card: bool = False, title: str = "",
    tune_params: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Open-World Physics Scene Renderer for Cars, Action Heroes, Night City Chases & Custom DB Props:
      - Scrolling multi-depth city skyline parallax + moon/spotlight.
      - Either spinning-wheel aerodynamic Sports Car (headlights + rain streaks + suspension bounce)
        OR 2-Bone IK Action Hero (flowing cape sine wave + swinging/running legs + speedlines).
      - Optionally layers any custom Qwen-authored SVG prop stored in `svg_knowledge.db`.
    """
    ink = "#09090b"
    ac0, ac1 = pal["accent"]
    schema_key = info["schema_key"]
    arch = info["archetype"]
    road_y = h * 0.72

    # Parallax City Skyline (back & mid tiers scrolling cleanly)
    scroll_speed = 95.0 if schema_key == "vehicle_chase" else 35.0
    skyline: List[str] = [f'<circle cx="{w*0.76:.1f}" cy="{h*0.20:.1f}" r="54" fill="{pal["highlight"]}" opacity="0.22" filter="url(#softGlow)"/>']
    for layer_idx, (col, base_h, mult) in enumerate([("#0f172a", 240, 0.4), ("#1e293b", 170, 0.8)]):
        bw = 78
        offset = (t_sec * scroll_speed * mult) % (bw * 2)
        for bi in range(-2, int(w / bw) + 4):
            bx = bi * bw - offset
            bh = base_h + ((bi * 53 + layer_idx * 31) % 130)
            by = road_y - bh
            skyline.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw - 6}" height="{bh:.1f}" fill="{col}" stroke="rgba(255,255,255,0.08)" stroke-width="1"/>')
            if bi % 2 == 0:
                for wy in range(int(by + 16), int(road_y - 24), 24):
                    skyline.append(f'<rect x="{bx + 12:.1f}" y="{wy}" width="12" height="10" fill="{ac1}" opacity="0.28"/>')
                    skyline.append(f'<rect x="{bx + 36:.1f}" y="{wy}" width="12" height="10" fill="{ac1}" opacity="0.18"/>')

    # Road / Rooftop Ground
    ground: List[str] = [
        f'<rect x="0" y="{road_y:.1f}" width="{w}" height="{h - road_y:.1f}" fill="#09090b" stroke="rgba(255,255,255,0.16)" stroke-width="2"/>',
    ]
    dash_off = (t_sec * scroll_speed * 2.2) % 90.0
    for dx in range(-90, w + 90, 90):
        ground.append(f'<rect x="{dx - dash_off:.1f}" y="{road_y + 42:.1f}" width="46" height="6" rx="3" fill="#facc15" opacity="0.55"/>')

    actors: List[str] = []
    if schema_key == "vehicle_chase":
        cx = w * 0.46 + math.sin(t_sec * 1.4) * 18.0
        bounce = math.sin(t_sec * 14.0) * 2.5
        cy = road_y - 34.0 + bounce
        w_rot = (t_sec * 420.0) % 360.0
        # Headlight beam + car shadow + aerodynamic chassis + glass cabin + spinning wheels
        actors.extend([
            f'<polygon points="{cx + 135:.1f},{cy + 14:.1f} {cx + 420:.1f},{cy - 34:.1f} {cx + 420:.1f},{cy + 62:.1f}" fill="{ac1}" opacity="0.22" filter="url(#softGlow)"/>',
            f'<ellipse cx="{cx:.1f}" cy="{road_y + 10:.1f}" rx="158" ry="16" fill="#000000" opacity="0.65" filter="url(#softGlow)"/>',
            f'<path d="M {cx - 148:.1f} {cy + 26:.1f} L {cx - 134:.1f} {cy - 18:.1f} L {cx - 58:.1f} {cy - 54:.1f} L {cx + 48:.1f} {cy - 54:.1f} L {cx + 138:.1f} {cy - 12:.1f} L {cx + 150:.1f} {cy + 26:.1f} Z" fill="url(#carBodyGrad)" stroke="{ink}" stroke-width="2.8"/>',
            f'<polygon points="{cx - 46:.1f},{cy - 46:.1f} {cx + 42:.1f},{cy - 46:.1f} {cx + 88:.1f},{cy - 16:.1f} {cx - 78:.1f},{cy - 16:.1f}" fill="#bae6fd" opacity="0.68" stroke="{ink}" stroke-width="2"/>',
        ])
        for wx in (cx - 86.0, cx + 88.0):
            wy = cy + 28.0
            actors.append(
                f'<g transform="translate({wx:.1f} {wy:.1f}) rotate({w_rot:.1f})">'
                f'<circle cx="0" cy="0" r="30" fill="#18181b" stroke="#71717a" stroke-width="3"/>'
                f'<circle cx="0" cy="0" r="18" fill="#cbd5e1" stroke="{ink}" stroke-width="2"/>'
                f'<line x1="-16" y1="0" x2="16" y2="0" stroke="#18181b" stroke-width="4"/>'
                f'<line x1="0" y1="-16" x2="0" y2="16" stroke="#18181b" stroke-width="4"/>'
                f'</g>'
            )
    else:
        # Articulated Action Hero with 2-bone IK limbs & dynamic flowing cape
        hx_c = w * 0.5
        stride = math.sin(t_sec * 6.5)
        hy_c = road_y - 124.0 + abs(stride) * -14.0
        if arch.get("cape"):
            flap = math.sin(t_sec * 9.0) * 26.0
            actors.append(
                f'<path d="M {hx_c - 18:.1f} {hy_c - 22:.1f} Q {hx_c - 110:.1f} {hy_c - 10 + flap:.1f} {hx_c - 155:.1f} {hy_c + 64 - flap*0.5:.1f} '
                f'Q {hx_c - 70:.1f} {hy_c + 52:.1f} {hx_c + 12:.1f} {hy_c + 34:.1f} Z" fill="#09090b" stroke="#3f3f46" stroke-width="2"/>'
            )
        # Legs
        for side, ph in ((-14, stride), (14, -stride)):
            actors.append(_outlined_limb(f"M {hx_c + side:.1f} {hy_c + 42:.1f} L {hx_c + side + ph*38:.1f} {road_y:.1f}", arch["pants"], 18.0, ink))
        # Torso + Head
        actors.append(f'<rect x="{hx_c - 28:.1f}" y="{hy_c - 32:.1f}" width="56" height="82" rx="18" fill="{arch["shirt"]}" stroke="{ink}" stroke-width="2.6"/>')
        actors.append(f'<circle cx="{hx_c:.1f}" cy="{hy_c - 64:.1f}" r="32" fill="{arch["skin"]}" stroke="{ink}" stroke-width="2.6"/>')
        # Iconic white hero eyes / cowl ears
        if arch.get("cowl"):
            actors.append(f'<polygon points="{hx_c - 22:.1f},{hy_c - 86:.1f} {hx_c - 26:.1f},{hy_c - 118:.1f} {hx_c - 8:.1f},{hy_c - 92:.1f}" fill="#09090b"/>')
            actors.append(f'<polygon points="{hx_c + 22:.1f},{hy_c - 86:.1f} {hx_c + 26:.1f},{hy_c - 118:.1f} {hx_c + 8:.1f},{hy_c - 92:.1f}" fill="#09090b"/>')
        actors.append(f'<ellipse cx="{hx_c - 10:.1f}" cy="{hy_c - 66:.1f}" rx="7" ry="4" fill="#ffffff" stroke="{ink}" stroke-width="1.5"/>')
        actors.append(f'<ellipse cx="{hx_c + 10:.1f}" cy="{hy_c - 66:.1f}" rx="7" ry="4" fill="#ffffff" stroke="{ink}" stroke-width="1.5"/>')
        # 2-Bone IK swinging arm
        ex, ey, wx, wy = solve_2bone_ik(hx_c + 22, hy_c - 18, hx_c + 85, hy_c - 58 + stride * 34, 48, 44, bend_dir=-1)
        actors.append(_outlined_limb(f"M {hx_c + 22:.1f} {hy_c - 18:.1f} L {ex:.1f} {ey:.1f} L {wx:.1f} {wy:.1f}", arch["shirt"], 15.0, ink))

    # Rain particles when atmospheric conditions call for it
    rain_svg: List[str] = []
    if info.get("has_rain"):
        for ri in range(18):
            rx = ((ri * 83 + t_sec * 160) % (w + 80)) - 40
            ry = ((ri * 149 + t_sec * 540) % (h + 100)) - 60
            rain_svg.append(f'<line x1="{rx:.1f}" y1="{ry:.1f}" x2="{rx - 18:.1f}" y2="{ry + 44:.1f}" stroke="#e0f2fe" stroke-width="1.4" opacity="0.45"/>')

    # Include any custom SVG learned object fragment in DB matching prompt nouns
    custom_frag = ""
    for tok in re.findall(r"[a-zA-Z]{4,}", str(prompt or "").lower()):
        frag = get_learned_stroke_fragment(tok)
        if frag:
            custom_frag = f'<g id="db-custom-object" opacity="0.92">{frag}</g>'
            break

    title_str = title or prompt[:32].title()
    return _wrap_svg(w, h, pal, "\n  ".join(skyline + ground + actors + [custom_frag] + rain_svg), title=title_str, subtitle="Knowledge DB Kinematics & Volumetric Scene", show_card=show_card, tune_params=tune_params)
